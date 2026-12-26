"""Runs a job from start to finish, with a pause for the member's yes before anything is drafted.

One agent does both kinds of job. Its steps are a LangGraph graph, in graph.py. This file starts the
graph, keeps it while it waits, and turns what comes out into an answer.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from langsmith import tracing_context
from openai import AsyncOpenAI

from nora.agent import graph, prompts
from nora.agent.job import Job, JobReply, JobRequest, JobResult, JobStep
from nora.agent.model import CarefulModel, OpenAIStepModel, StepModel
from nora.agent.tools import make_tools
from nora.answers.engine import UNVERIFIED, AnswerEngine, get_help, known_card
from nora.answers.schemas import CODES, Answer, Citation, ModelAnswer, Status, Support
from nora.answers.support import SupportChecker, Unchecked, only_quotes
from nora.answers.verify import Known, check
from nora.appeals import AppealWriter
from nora.appointments import plan_in_words
from nora.config import Settings
from nora.crisis import language_of_crisis
from nora.deadlines import in_words, long_date, today_in, too_late_to_keep
from nora.handbook.models import Handbook
from nora.held import Held
from nora.openai_client import AssistantError
from nora.spending import Budget
from nora.tracing import step

log = logging.getLogger(__name__)

GONE = (
    "That question is no longer waiting, so nothing was drafted. It waits 15 minutes, and ends if "
    "Nora restarts. Please ask again."
)
STUCK = "Nora could not finish that job. Please try again."
JOB_TIME_S = 120


# Far more steps than the limit on model calls allows, so only a mistake in the graph can reach it.
MAX_STEPS = 50


@dataclass
class Checked:
    """What the check made of the agent's last message."""

    text: str
    citations: list[Citation]
    problems: list[str]
    support: Support


class JobRunner:
    """Starts jobs, keeps the paused ones, and checks what comes out."""

    def __init__(
        self,
        client: AsyncOpenAI,
        handbook: Handbook,
        settings: Settings,
        engine: AnswerEngine,
        writer: AppealWriter,
        budget: Budget | None = None,
        model: StepModel | None = None,
    ):
        """Keep what every job needs, and a place for the ones that wait."""
        self._handbook = handbook
        self._settings = settings
        self._support = SupportChecker(client, handbook, settings, budget)
        careful = CarefulModel(model or OpenAIStepModel(client, settings), settings, budget)
        self._graph = graph.build(careful, make_tools(engine, writer), self._check)
        self._waiting: Held[Job] = Held(settings.job_waits_s, per_owner=2, limit=200)

    async def start(
        self, request: JobRequest, owner: str, emit: Callable[[JobStep], None]
    ) -> JobResult:
        """Begin a job. `owner` is the signed-in browser, the only one that may go on with it."""
        said = [turn.text for turn in request.history if turn.role == "user"]
        job = Job(
            kind=request.kind,
            question=request.question.strip(),
            words=" ".join([*said, request.question]),
            language=request.language,
            letter=request.letter,
            today=today_in(self._settings.timezone),
            emit=emit,
            history=[f"{turn.role}: {turn.text}" for turn in request.history],
        )
        with step("Do a job", "CHAIN") as trace:
            job.place = trace.place
            trace.note(job=job.kind.value)
            trace.content(given=job.question)
            if danger := language_of_crisis(job.question):
                trace.note(crisis=True)
                return self._help(job, danger)
            told = known_card(job.letter, job.today)
            message = prompts.first_message(job.kind, job.question, job.history, job.letter, told)
            # Each job saves its place in a memory of its own. Forgetting the job forgets that too.
            job.run = self._graph.compile(checkpointer=InMemorySaver())
            begin = {
                "items": [{"role": "user", "content": message}],
                "asked": None,
                "fixing": False,
            }
            return await self._go(job, begin, owner, trace)

    async def reply(
        self, reply: JobReply, owner: str, emit: Callable[[JobStep], None]
    ) -> JobResult:
        """Go on after the member's yes, no or change. Each pause can be answered only once."""
        job = self._waiting.take(owner, reply.id)
        if job is None:
            raise AssistantError(GONE, 409)
        job.emit = emit
        with step("Go on after the member's reply", "CHAIN", under=job.place) as trace:
            trace.note(job=job.kind.value, reply=reply.reply)
            trace.content(given=reply.words)
            if danger := language_of_crisis(reply.words):
                trace.note(crisis=True)
                return self._help(job, danger)
            said = Command(resume=reply.model_dump(include={"reply", "words"}))
            return await self._go(job, said, owner, trace)

    def forget(self, owner: str) -> None:
        """Drop what is waiting for someone who left or started again."""
        self._waiting.drop(owner)

    @staticmethod
    async def _run(job: Job, given) -> bool:
        """Run the graph until it waits or ends. True if it waits for the member."""
        try:
            # LangGraph would send every word to LangSmith if this computer were set up for that.
            # This switch wins over any setting outside Nora.
            with tracing_context(enabled=False):
                async with asyncio.timeout(JOB_TIME_S):
                    result = await job.run.ainvoke(
                        given,
                        {"configurable": {"thread_id": "job"}, "recursion_limit": MAX_STEPS},
                        context=job,
                        durability="exit",  # save once, at the pause, not after every step
                        version="v2",
                    )
        except AssistantError:
            raise
        except TimeoutError as error:
            raise AssistantError(STUCK, 504) from error
        except Exception as error:
            # Its text can hold the member's words, so only the kind is logged.
            log.error("job_failed type=%s", type(error).__name__)
            raise AssistantError(STUCK) from error
        return bool(result.interrupts)

    async def _go(self, job: Job, given, owner: str, trace) -> JobResult:
        """Run, then either wait for the member or give the result."""
        try:
            if await self._run(job, given):
                trace.note(waiting_for_member=True)
                return JobResult(
                    state="waiting",
                    id=self._waiting.put(owner, job),
                    proposal=job.proposal,
                    answer=self._cards(job, Status.NEEDS_DETAIL, "", "en"),
                    steps=job.steps,
                )
            return self._finish(job)
        finally:
            trace.note(model_calls=job.model_calls)

    def _finish(self, job: Job) -> JobResult:
        """Show the last message if it passed the check, and only the dates and draft if not."""
        if job.appeal and job.appeal.crisis:
            return self._help(job, CODES[job.language] if job.language else "en")
        reply, checked = job.reply, job.checked
        if reply.status == "emergency":
            return self._help(job, reply.language)
        if checked.problems:
            log.error("job_answer_rejected problems=%d", len(checked.problems))
            answer = self._cards(job, Status.NOT_IN_HANDBOOK, UNVERIFIED, reply.language)
            answer.verified = False
        else:
            text = checked.text
            if checked.support == Support.CHECKED:
                job.did("check")
            else:
                log.warning("job_answer_not_compared shown=%s", checked.support.value)
            if checked.support == Support.QUOTES_ONLY:
                text = only_quotes(checked.citations)
            answer = self._cards(job, Status(reply.status), text, reply.language)
            answer.citations, answer.support = checked.citations, checked.support
        return JobResult(
            state="done", proposal=job.agreed, answer=answer, appeal=job.appeal, steps=job.steps
        )

    async def _check(self, job: Job) -> list[str]:
        """The same checks that every answer goes through, by code and then sentence by sentence.

        Returns what is wrong, for the agent to fix. The rest is kept on the job.
        """
        reply = job.reply
        dates = [long_date(job.today)]
        if job.card:
            dates += [job.card.letter_date_text, in_words(job.card)]
        if job.appointment:
            dates.append(plan_in_words(job.appointment))
        known = Known(
            member=job.words,
            letter=job.letter.reading if job.letter else "",
            dates=" ".join(dates),
            too_late_to_keep=too_late_to_keep(job.card),
        )
        draft = ModelAnswer(
            # No quote is required here: a due date or a finished draft is proof of its own.
            status=Status.NEEDS_DETAIL,
            answer=reply.answer,
            language=reply.language,
            citations=reply.citations,
            letter=None,
            event=None,
            job=None,
            web_query=None,
            may_keep_service=False,  # the due dates on screen already say it
            follow_ups=[],
        )
        with step("Check quotes and details", "GUARDRAIL") as trace:
            text, citations, problems = check(draft, self._handbook, known)
            trace.note(citations=len(citations), problems=len(problems))
            if problems:
                trace.fail("the draft failed the check")
        support = Support.CHECKED
        if not problems:
            try:
                doubts = await self._support.doubts(text, citations, known.facts)
                # Only a real contradiction is worth another turn of the agent, which is slow.
                problems = [str(d) for d in doubts if d.serious]
            except Unchecked:
                # Jobs are about appeals and visits, so a statement is always risky. A question to
                # the member isn't one, and without it the job could not go on.
                asking = reply.status == "needs_detail"
                support = Support.UNCHECKED if asking else Support.QUOTES_ONLY
        job.checked = Checked(text, citations, problems, support)
        return problems

    @staticmethod
    def _cards(job: Job, status: Status, text: str, language: str) -> Answer:
        """An answer with the dates that code worked out during the job."""
        return Answer(
            status=status,
            answer=text,
            language=language,
            citations=[],
            verified=True,
            deadlines=job.card,
            about_someone_else=job.someone_else,
            appointment=job.appointment,
        )

    @staticmethod
    def _help(job: Job, language: str) -> JobResult:
        """Where to get help now. It comes before any job."""
        answer = get_help(language, job.language)
        return JobResult(state="done", answer=answer, appeal=job.appeal, steps=job.steps)

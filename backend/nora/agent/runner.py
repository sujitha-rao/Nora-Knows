"""Runs a job from start to finish, with a pause for the member's yes before anything is drafted.

One agent does both kinds of job. It uses the OpenAI Agents SDK, whose own tracing is switched off
because it would send members' words to OpenAI's dashboard.
"""

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Literal

from agents import Agent, ModelSettings, RunConfig, Runner, set_tracing_disabled
from agents.exceptions import AgentsException, MaxTurnsExceeded
from agents.models.interface import Model
from agents.models.openai_responses import OpenAIResponsesModel
from openai import AsyncOpenAI
from openai.types.shared import Reasoning
from pydantic import BaseModel, ConfigDict

from nora.agent import prompts
from nora.agent.job import (
    MAX_MODEL_CALLS,
    Job,
    JobReply,
    JobRequest,
    JobResult,
    JobStep,
    Proposal,
)
from nora.agent.model import TOO_MANY_STEPS, CarefulModel
from nora.agent.tools import make_tools, proposal_for
from nora.answers.engine import UNVERIFIED, AnswerEngine, get_help, known_card
from nora.answers.prompts import fix_request
from nora.answers.schemas import CODES, Answer, ModelAnswer, ModelCitation, Status, Support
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

# The library sends every prompt and reply to OpenAI's trace viewer unless told not to.
set_tracing_disabled(True)

GONE = (
    "That question is no longer waiting, so nothing was drafted. It waits 15 minutes, and ends if "
    "Nora restarts. Please ask again."
)
STUCK = "Nora could not finish that job. Please try again."
JOB_TIME_S = 120


class AgentReply(BaseModel):
    """The agent's last message, before it is checked."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["answered", "needs_detail", "emergency"]
    answer: str
    language: str
    citations: list[ModelCitation]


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
        model: Model | None = None,
    ):
        """Keep what every job needs, and a place for the ones that wait."""
        self._handbook = handbook
        self._settings = settings
        self._budget = budget
        self._model = model or OpenAIResponsesModel(settings.answer_model, client)
        self._support = SupportChecker(client, handbook, settings, budget)
        self._tools = make_tools(engine, writer)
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
            return await self._go(job, message, owner, trace)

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
            state = job.state
            for asked in state.get_interruptions():
                if reply.reply == "yes":
                    job.agreed = job.proposal
                    state.approve(asked)
                elif reply.reply == "change" and reply.words.strip():
                    # A correction replaces earlier dates, so only it may back up a new one.
                    job.words = f"{job.words} {reply.words}"
                    state.reject(asked, rejection_message=prompts.change_note(reply.words))
                else:
                    state.reject(asked, rejection_message=prompts.SAID_NO)
            return await self._go(job, state, owner, trace)

    def forget(self, owner: str) -> None:
        """Drop what is waiting for someone who left or started again."""
        self._waiting.drop(owner)

    def _agent(self, job: Job) -> Agent[Job]:
        """The one agent, with its limits."""
        return Agent(
            name="Nora",
            instructions=prompts.instructions(job.today, job.language),
            tools=self._tools,
            model=CarefulModel(self._model, self._settings, self._budget, job),
            model_settings=ModelSettings(
                store=False,  # OpenAI keeps no copy
                parallel_tool_calls=False,
                reasoning=Reasoning(effort=self._settings.reasoning_effort),
                verbosity="low",
                max_tokens=self._settings.max_output_tokens,
            ),
            output_type=AgentReply,
        )

    async def _run(self, job: Job, given):
        """Run the agent until it pauses or finishes, and turn its failures into plain words."""
        try:
            async with asyncio.timeout(JOB_TIME_S):
                return await Runner.run(
                    self._agent(job),
                    given,
                    context=job,
                    max_turns=MAX_MODEL_CALLS,
                    run_config=RunConfig(tracing_disabled=True, trace_include_sensitive_data=False),
                )
        except AssistantError:
            raise
        except MaxTurnsExceeded as error:
            raise AssistantError(TOO_MANY_STEPS) from error
        except TimeoutError as error:
            raise AssistantError(STUCK, 504) from error
        except AgentsException as error:
            # Its text can hold the member's words, so only the kind is logged.
            cause = error.__cause__
            log.error("job_failed type=%s", type(cause or error).__name__)
            if isinstance(cause, AssistantError):
                raise cause from error
            raise AssistantError(STUCK) from error

    async def _go(self, job: Job, given, owner: str, trace) -> JobResult:
        """Run, then either wait for the member or check the last message."""
        try:
            result = await self._run(job, given)
            if result.interruptions:
                job.state = result.to_state()
                job.proposal = self._proposal(job, result.interruptions)
                trace.note(waiting_for_member=True)
                return JobResult(
                    state="waiting",
                    id=self._waiting.put(owner, job),
                    proposal=job.proposal,
                    answer=self._cards(job, Status.NEEDS_DETAIL, "", "en"),
                    steps=job.steps,
                )
            return await self._finish(job, result)
        finally:
            trace.note(model_calls=job.model_calls)

    @staticmethod
    def _proposal(job: Job, interruptions) -> Proposal:
        """What the agent wants to draft, for the member to agree to. One call at a time."""
        wanted = json.loads(interruptions[0].arguments)
        return proposal_for(job, wanted["service"], wanted["reason"], wanted["keep_services"])

    async def _finish(self, job: Job, result) -> JobResult:
        """Check the last message like any other answer, with one chance to fix it."""
        if job.appeal and job.appeal.crisis:
            return self._help(job, CODES[job.language] if job.language else "en")
        reply: AgentReply = result.final_output
        text, citations, problems, support = await self._check(job, reply)
        if problems and reply.status != "emergency" and job.model_calls < MAX_MODEL_CALLS:
            log.warning("job_retry problems=%d", len(problems))
            again = [*result.to_input_list(), {"role": "user", "content": fix_request(problems)}]
            result = await self._run(job, again)
            if not result.interruptions:  # a correction must not turn into a new draft
                reply = result.final_output
                text, citations, problems, support = await self._check(job, reply)
        if reply.status == "emergency":
            return self._help(job, reply.language)
        if problems:
            log.error("job_answer_rejected problems=%d", len(problems))
            answer = self._cards(job, Status.NOT_IN_HANDBOOK, UNVERIFIED, reply.language)
            answer.verified = False
        else:
            if support == Support.CHECKED:
                job.did("check")
            else:
                log.warning("job_answer_not_compared shown=%s", support.value)
            if support == Support.QUOTES_ONLY:
                text = only_quotes(citations)
            answer = self._cards(job, Status(reply.status), text, reply.language)
            answer.citations, answer.support = citations, support
        return JobResult(
            state="done", proposal=job.agreed, answer=answer, appeal=job.appeal, steps=job.steps
        )

    async def _check(self, job: Job, reply: AgentReply):
        """The same checks that every answer goes through, by code and then sentence by sentence."""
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
        return text, citations, problems, support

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

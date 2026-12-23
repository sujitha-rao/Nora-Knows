"""Answer a question from the whole handbook, then check the answer before returning it."""

import asyncio
import json
import logging
import time
from datetime import date

from openai import AsyncOpenAI

from nora.answers import prompts
from nora.answers.schemas import (
    CODES,
    Answer,
    Citation,
    Language,
    LetterFacts,
    MemberLetter,
    ModelAnswer,
    Passage,
    Status,
    Turn,
)
from nora.answers.verify import Known, check, too_long
from nora.config import Settings
from nora.crisis import HELP, language_of_crisis
from nora.deadlines import (
    COUNTED_FROM_RECEIPT,
    DeadlineCard,
    DeadlineError,
    calculate,
    in_words,
    long_date,
    today_in,
)
from nora.handbook.models import Handbook
from nora.openai_client import AssistantError, ask_model
from nora.spending import Budget
from nora.tracing import Step, step

log = logging.getLogger(__name__)

UNVERIFIED = (
    "I couldn't confirm an answer to that in the handbook, so I won't guess. "
    "Member Services can help at 1-866-329-4701 (TTY: 711)."
)
CRISIS_WAIT_S = 12  # longer than almost every answer takes
ASK_DATE = "What date is printed on the letter? Please give the month and the day."
ASK_RECEIVED = "What day did you get the Dismissal Notice? Please give the month and the day."


class AnswerEngine:
    """Asks the model, checks its answer, and gives it one chance to fix mistakes."""

    def __init__(
        self,
        client: AsyncOpenAI,
        handbook: Handbook,
        settings: Settings,
        budget: Budget | None = None,
    ):
        self._client = client
        self._handbook = handbook
        self._settings = settings
        self._budget = budget
        self._prefix = {
            "role": "developer",
            "content": [
                {
                    "type": "input_text",
                    "text": prompts.cached_prefix(handbook.as_prompt()),
                    # Everything up to here is identical on every request, so OpenAI reuses it.
                    "prompt_cache_breakpoint": {"mode": "explicit"},
                }
            ],
        }

    async def ask(
        self,
        question: str,
        history: list[Turn],
        passage: Passage | None = None,
        language: Language | None = None,
        letter: MemberLetter | None = None,
    ) -> Answer:
        """Return a checked answer, or say plainly that none could be confirmed."""
        with step("Answer a question", "CHAIN") as trace:
            asked = prompts.with_passage(question, passage)
            trace.note(
                highlighted=passage is not None,
                history_turns=len(history),
                language=language.value if language else "automatic",
            )
            trace.content(given=asked)
            danger = language_of_crisis(question)
            try:
                # Someone in danger must not be kept waiting for a slow reply.
                async with asyncio.timeout(CRISIS_WAIT_S if danger else None):
                    answer = await self._answer(asked, history, language, letter, trace)
            except (AssistantError, TimeoutError):
                if not danger:
                    raise
                log.error("crisis_help_without_model")
                answer = _get_help(danger, language)
            if danger and not answer.verified and answer.status != Status.EMERGENCY:
                answer = _get_help(danger, language)
            withheld = not answer.verified and answer.status != Status.EMERGENCY
            trace.note(
                status=answer.status.value, citations=len(answer.citations), withheld=withheld
            )
            trace.content(gave=answer.answer)
            if withheld:
                trace.fail("withheld: the quote check failed twice")
            return answer

    async def _answer(
        self,
        asked: str,
        history: list[Turn],
        language: Language | None,
        letter: MemberLetter | None,
        trace: Step,
    ) -> Answer:
        """Draft, add due dates if they change the wording, check, and allow one correction."""
        today = today_in(self._settings.timezone)
        told = known_card(letter, today)  # due dates the model sees from the start
        conversation = [
            self._prefix,
            {"role": "developer", "content": f"Today is {long_date(today)}."},
            *({"role": turn.role, "content": turn.text} for turn in history),
            *prompts.reply_in(language),
            {"role": "user", "content": prompts.about_letter(letter, told) + asked},
        ]
        trace.note(attempts=1)
        draft = await self._draft(conversation)

        card, date_problem = _deadline_card(draft.letter, letter, today)
        if date_problem:
            return Answer(
                status=Status.NEEDS_DETAIL,
                answer=date_problem,
                language=draft.language,
                citations=[],
                verified=True,
            )
        if card and card != told and any(d.status != "open" for d in card.deadlines):
            # The draft was written before the dates were known, so it may call a late step open,
            # or not say that today is the last day.
            conversation += [
                {"role": "assistant", "content": draft.model_dump_json()},
                {"role": "developer", "content": prompts.dates_note(card)},
            ]
            draft = await self._draft(conversation, "Add the due dates")

        known = Known(
            member=" ".join([asked, *(turn.text for turn in history if turn.role == "user")]),
            letter=letter.reading if letter else "",
            dates=" ".join(
                [long_date(today)]
                + [f"{c.letter_date_text} {in_words(c)}" for c in (told, card) if c]
            ),
        )
        text, citations, problems = self._check(draft, known)
        if to_fix := problems + too_long(draft):
            # Show the model exactly what failed and let it try once more.
            log.warning("answer_retry problems=%d", len(to_fix))
            conversation += [
                {"role": "assistant", "content": draft.model_dump_json()},
                {"role": "developer", "content": prompts.fix_request(to_fix)},
            ]
            trace.note(attempts=2)
            draft = await self._draft(conversation, "Fix the draft")
            text, citations, problems = self._check(draft, known)
        # Advice to call 911 is always shown, even if a quote with it could not be confirmed.
        if problems and draft.status != Status.EMERGENCY:
            log.error("answer_rejected problems=%d", len(problems))
            return Answer(
                status=Status.NOT_IN_HANDBOOK,
                answer=UNVERIFIED,
                language=draft.language,  # the page translates our own fixed messages
                citations=[],
                verified=False,
            )
        return Answer(
            status=draft.status,
            answer=text,
            language=draft.language,
            citations=citations,
            verified=not problems,
            deadlines=card,
            about_someone_else=bool(card and draft.letter and draft.letter.someone_else),
            follow_ups=draft.follow_ups[:3],
        )

    def _check(self, draft: ModelAnswer, known: Known) -> tuple[str, list[Citation], list[str]]:
        """Compare a draft with the handbook, and record how many problems there were."""
        with step("Check quotes and details", "GUARDRAIL") as trace:
            text, citations, problems = check(draft, self._handbook, known)
            trace.note(citations=len(citations), problems=len(problems))
            trace.content(given=draft.model_dump_json(), gave="\n".join(problems) or "No problems")
            if problems:
                trace.fail("the draft failed the check")
            return text, citations, problems

    async def _draft(self, conversation: list[dict], name: str = "Draft an answer") -> ModelAnswer:
        """Make one call to the model. The reply always has the shape of ModelAnswer."""
        started = time.perf_counter()
        with step(name, "LLM") as trace:
            trace.model(self._settings.answer_model)
            # The handbook comes first and never changes, so only what follows it is worth keeping.
            trace.content(given=json.dumps(conversation[1:], ensure_ascii=False))
            response = await ask_model(
                self._client,
                self._settings,
                self._budget,
                "answer questions",
                model=self._settings.answer_model,
                input=conversation,
                text_format=ModelAnswer,
                reasoning={"effort": self._settings.reasoning_effort},
                text={"verbosity": "low"},
                max_output_tokens=self._settings.max_output_tokens,
                prompt_cache_options={"mode": "explicit"},
                store=False,  # OpenAI keeps no copy of the conversation
            )
            trace.model(self._settings.answer_model, response.usage)
            if response.output_parsed:
                trace.content(gave=response.output_parsed.model_dump_json())
        usage = response.usage
        if usage:
            log.info(
                "answer_drafted ms=%d input=%d cached=%d output=%d",
                (time.perf_counter() - started) * 1000,
                usage.input_tokens,
                usage.input_tokens_details.cached_tokens,
                usage.output_tokens,
            )
        if response.output_parsed is None:
            log.error("answer_empty status=%s", response.status)
            raise AssistantError("Nora could not finish that answer. Please rephrase it.")
        return response.output_parsed


def _get_help(danger: str, language: Language | None) -> Answer:
    """Where to get help now, without waiting for a model. `danger` is a language code."""
    return Answer(
        status=Status.EMERGENCY,
        answer=HELP,
        language=CODES[language] if language else danger,
        citations=[],
        verified=True,
    )


def known_card(letter: MemberLetter | None, today: date) -> DeadlineCard | None:
    """Due dates for the letter the conversation is about, if it starts any."""
    if letter is None or letter.letter_type is None or letter.favorable:
        return None
    try:
        return calculate(letter.letter_type, letter.letter_date, today, letter.waiver_services)
    except DeadlineError:
        return None  # the card on screen already explains what is wrong with the date


def _deadline_card(
    facts: LetterFacts | None, letter: MemberLetter | None, today: date
) -> tuple[DeadlineCard | None, str | None]:
    """Due dates for the letter in the answer, or a question about its date."""
    if facts is None:
        return None, None
    if letter and letter.someone_else != facts.someone_else:
        letter = None  # what is known of one person's letter says nothing about another's
    same = letter is not None and letter.letter_type == facts.letter_type
    if same and letter.favorable:
        return None, None  # the member won, so there is nothing to file
    ask = ASK_RECEIVED if facts.letter_type in COUNTED_FROM_RECEIPT else ASK_DATE
    try:
        letter_date = date.fromisoformat(facts.letter_date)
    except ValueError:
        return None, ask
    if not facts.date_is_stated and not (letter and letter.letter_date == letter_date):
        return None, ask  # "last Tuesday" could be off by a week, and so would every due date
    # A waiver already known stays known, even if this question didn't mention it.
    waiver = facts.waiver_services or (same and letter.waiver_services)
    try:
        return calculate(facts.letter_type, letter_date, today, waiver), None
    except DeadlineError as error:
        return None, str(error)

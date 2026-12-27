"""Answer a question from the whole handbook, then check the answer before returning it."""

import asyncio
import json
import logging
import time
from collections.abc import Collection
from datetime import date

from openai import AsyncOpenAI

from nora import headsups
from nora.answers import prompts
from nora.answers.early import EarlyCheck
from nora.answers.keeping import with_warning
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
    Support,
    Turn,
    WebOffer,
)
from nora.answers.support import (
    SupportChecker,
    Unchecked,
    loses_facts,
    only_quotes,
    pages_about,
    without_disputed_items,
)
from nora.answers.verify import Known, check, too_long
from nora.config import Settings
from nora.crisis import HELP, language_of_crisis
from nora.dates import is_stated
from nora.deadlines import (
    COUNTED_FROM_RECEIPT,
    DeadlineCard,
    DeadlineError,
    LetterType,
    calculate,
    in_words,
    long_date,
    today_in,
    too_late_to_keep,
)
from nora.handbook.models import Handbook
from nora.openai_client import AssistantError, ask_model, load_prompt, speed
from nora.spending import Budget
from nora.tracing import Step, step

log = logging.getLogger(__name__)

UNVERIFIED = (
    "I couldn't confirm an answer to that in the handbook, so I won't guess. "
    "Member Services can help at 1-866-329-4701 (TTY: 711)."
)
# OpenAI keeps the handbook for at least 30 minutes after each use. This leaves some room.
LOADED_FOR_S = 25 * 60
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
        """Keep the services, and build the part of the prompt that never changes."""
        self._client = client
        self._handbook = handbook
        self._settings = settings
        self._budget = budget
        self._support = SupportChecker(client, handbook, settings, budget)
        self._loaded_until = 0.0  # when OpenAI may have forgotten the handbook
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

    async def load_handbook(self) -> None:
        """Have OpenAI load the handbook now, so that the next question needn't wait for it.

        The next question would have paid for the load anyway. Nothing is sent if the handbook was
        used a short while ago, so many sign-ins or reloads cost no more than one.
        """
        if not self._settings.load_early or time.monotonic() < self._loaded_until:
            return
        self._used_handbook()  # at once, so that two sign-ins together don't both load it
        request = self._request([self._prefix])
        request["prompt_cache_options"] = {**request["prompt_cache_options"], "prewarm": True}
        started = time.perf_counter()
        if await load_prompt(self._client, self._settings, self._budget, **request):
            log.info("handbook_loaded ms=%d", (time.perf_counter() - started) * 1000)
        else:
            self._loaded_until = 0.0  # the next sign-in may try again

    def _used_handbook(self) -> None:
        """Note that OpenAI has just read the handbook, which it then keeps for a while."""
        self._loaded_until = time.monotonic() + LOADED_FOR_S

    def _request(self, conversation: list[dict]) -> dict:
        """A request for an answer. All of this must match for OpenAI to reuse the handbook."""
        return {
            "model": self._settings.answer_model,
            "input": conversation,
            "text_format": ModelAnswer,
            "reasoning": {"effort": self._settings.reasoning_effort},
            "text": {"verbosity": "low"},
            "max_output_tokens": self._settings.max_output_tokens,
            "prompt_cache_options": {"mode": "explicit"},
            "store": False,  # OpenAI keeps no copy of the conversation
            **speed(self._settings),  # the two speeds don't share what they have loaded
        }

    async def ask(
        self,
        question: str,
        history: list[Turn],
        passage: Passage | None = None,
        language: Language | None = None,
        letter: MemberLetter | None = None,
        shown: Collection[str] = (),
        plain: bool = False,
        check_support: bool = True,
    ) -> Answer:
        """Return a checked answer, or say plainly that none could be confirmed.

        `shown` lists the heads-ups already given. `plain` is for a job's own questions: they get
        an answer and nothing more, so a job can never start another. A job also turns
        `check_support` off, because its own last reply is compared with the quotes instead.
        """
        with step("Answer a question", "CHAIN") as trace:
            asked = prompts.with_passage(question, passage)
            trace.note(
                highlighted=passage is not None,
                history_turns=len(history),
                language=language.value if language else "automatic",
            )
            trace.content(given=asked)
            danger = language_of_crisis(question)
            early = EarlyCheck(
                self._support,
                lambda draft, known: check(draft, self._handbook, known),
                pages_about(passage, self._handbook),
                enabled=check_support and self._settings.early_check,
            )
            try:
                # Someone in danger must not be kept waiting for a slow reply.
                async with asyncio.timeout(CRISIS_WAIT_S if danger else None):
                    with early:
                        answer = await self._answer(
                            asked,
                            history,
                            language,
                            letter,
                            trace,
                            shown,
                            plain,
                            check_support,
                            early,
                        )
            except Exception as error:  # whatever broke, someone in danger still gets help
                if not danger:
                    raise
                log.error("crisis_help_without_model type=%s", type(error).__name__)
                answer = get_help(danger, language)
            if danger and answer.status != Status.EMERGENCY:
                if answer.job or not answer.verified:
                    answer = get_help(danger, language)
                # Someone who may be in danger gets no extras.
                answer = answer.model_copy(update={"heads_up": None, "web": None})
            withheld = not answer.verified and answer.status != Status.EMERGENCY
            trace.note(
                status=answer.status.value,
                citations=len(answer.citations),
                withheld=withheld,
                support=answer.support.value,
                heads_up=answer.heads_up.key if answer.heads_up else None,
                job=answer.job.value if answer.job else None,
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
        shown: Collection[str],
        plain: bool,
        check_support: bool,
        early: EarlyCheck,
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
        early.known = _known(asked, history, letter, today, told)
        trace.note(attempts=1)
        draft = await self._draft(conversation, early)

        if draft.job and not plain and draft.status != Status.EMERGENCY:
            # Several steps are needed, so the agent takes over and this draft is dropped.
            return Answer(
                status=Status.ANSWERED,
                answer="",
                language=draft.language,
                citations=[],
                verified=True,
                job=draft.job,
            )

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
            draft = await self._draft(conversation, early, "Add the due dates")

        known = early.known = _known(asked, history, letter, today, told, card)
        self._fit_to_letter(draft, letter)
        text, citations, problems = self._check(draft, known)
        retried = False
        if to_fix := problems + too_long(draft):
            retried = True
            draft = await self._fix(conversation, draft, to_fix, trace, letter, early)
            text, citations, problems = self._check(draft, known)
        support = Support.CHECKED
        if not problems and check_support:
            draft, text, citations, problems, support = await self._compare(
                conversation,
                draft,
                text,
                citations,
                known,
                trace,
                letter,
                early,
                may_fix=not retried,
            )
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
        if support != Support.CHECKED:
            log.warning("answer_not_compared shown=%s", support.value)
        answer = Answer(
            status=draft.status,
            answer=only_quotes(citations) if support == Support.QUOTES_ONLY else text,
            language=draft.language,
            citations=citations,
            verified=not problems,
            support=support,
            deadlines=card,
            about_someone_else=bool(card and draft.letter and draft.letter.someone_else),
            follow_ups=draft.follow_ups[:3],
        )
        if not plain:
            answer.heads_up = _heads_up(draft, answer, known.member, shown, today)
            if draft.status == Status.NOT_IN_HANDBOOK and draft.web_query:
                # Only words so far. main.py turns it into an offer if the setting allows it.
                answer.web = WebOffer(id="", query=draft.web_query)
        return answer

    @staticmethod
    def _fit_to_letter(draft: ModelAnswer, letter: MemberLetter | None) -> None:
        """Correct what the model couldn't know from what is known of the member's letter."""
        if letter and not letter.reading and draft.status == Status.FROM_LETTER:
            # Only its date is known, and code worked out the rest. The quotes are the handbook's.
            draft.status = Status.ANSWERED
        # Only a denial can be appealed with the service kept.
        if letter and (letter.favorable or letter.letter_type not in (None, LetterType.DENIAL)):
            draft.may_keep_service = False

    async def _fix(
        self,
        conversation: list[dict],
        draft: ModelAnswer,
        problems: list[str],
        trace: Step,
        letter: MemberLetter | None,
        early: EarlyCheck,
    ) -> ModelAnswer:
        """Show the model exactly what failed, and let it write the answer once more."""
        log.warning("answer_retry problems=%d", len(problems))
        conversation += [
            {"role": "assistant", "content": draft.model_dump_json()},
            {"role": "developer", "content": prompts.fix_request(problems)},
        ]
        trace.note(attempts=2)
        fixed = await self._draft(conversation, early, "Fix the draft")
        self._fit_to_letter(fixed, letter)
        return fixed

    async def _compare(
        self,
        conversation: list[dict],
        draft: ModelAnswer,
        text: str,
        citations: list[Citation],
        known: Known,
        trace: Step,
        letter: MemberLetter | None,
        early: EarlyCheck,
        may_fix: bool,
    ) -> tuple[ModelAnswer, str, list[Citation], list[str], Support]:
        """Compare each sentence with its quotes, and fix the draft once if some go too far.

        Something the handbook contradicts is never shown. A remark that only goes a little beyond
        it may be, because the small model can be wrong about those. If the check can't run, a
        risky answer gives way to its quotes.
        """
        if draft.status != Status.ANSWERED:
            return draft, text, citations, [], Support.CHECKED
        try:
            doubts = await early.doubts(text, citations)
        except Unchecked:
            return draft, text, citations, [], await self._support.when_unchecked(text)
        if doubts and may_fix:
            fixed = await self._fix(
                conversation, draft, [str(d) for d in doubts], trace, letter, early
            )
            new_text, new_citations, problems = self._check(fixed, known)
            serious = any(d.serious for d in doubts)
            if not problems and not serious and loses_facts(text, new_text, doubts):
                log.info("rewrite_dropped_a_fact")  # the first draft is better
            elif not problems:
                second = await self._compare(
                    conversation,
                    fixed,
                    new_text,
                    new_citations,
                    known,
                    trace,
                    letter,
                    early,
                    may_fix=False,
                )
                if serious and second[4] != Support.CHECKED:
                    # The first draft was wrong, and nothing shows that this one isn't.
                    return *second[:4], Support.QUOTES_ONLY
                if serious or (not second[3] and second[4] == Support.CHECKED):
                    return second
                log.info("first_draft_kept")
            # The new draft is worse. The first one will do, unless it said something untrue.
        problems = [str(d) for d in doubts if d.serious]
        if problems and (rest := without_disputed_items(text, citations, doubts)):
            log.info("disputed_items_left_out")
            # What is left may still need the warning about paying for a kept service.
            text, citations = with_warning(
                rest[0], rest[1], rest[1], draft.language, self._handbook
            )
            problems = []
        return draft, text, citations, problems, Support.CHECKED

    def _check(self, draft: ModelAnswer, known: Known) -> tuple[str, list[Citation], list[str]]:
        """Compare a draft with the handbook, and record how many problems there were."""
        with step("Check quotes and details", "GUARDRAIL") as trace:
            text, citations, problems = check(draft, self._handbook, known)
            trace.note(citations=len(citations), problems=len(problems))
            trace.content(given=draft.model_dump_json(), gave="\n".join(problems) or "No problems")
            if problems:
                trace.fail("the draft failed the check")
            return text, citations, problems

    async def _draft(
        self, conversation: list[dict], early: EarlyCheck, name: str = "Draft an answer"
    ) -> ModelAnswer:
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
                on_text=early.watch(),
                **self._request(conversation),
            )
            self._used_handbook()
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


def _known(
    asked: str,
    history: list[Turn],
    letter: MemberLetter | None,
    today: date,
    *cards: DeadlineCard | None,
) -> Known:
    """What besides the handbook may back up a detail. The last due dates given count."""
    given = [card for card in cards if card]
    dates = [long_date(today), *(f"{c.letter_date_text} {in_words(c)}" for c in given)]
    if letter and letter.letter_date:
        # An approval has no due dates, but its own date is still real.
        dates.append(long_date(letter.letter_date))
    return Known(
        member=" ".join([asked, *(turn.text for turn in history if turn.role == "user")]),
        letter=letter.reading if letter else "",
        dates=" ".join(dates),
        too_late_to_keep=too_late_to_keep(given[-1] if given else None),
    )


def get_help(danger: str, language: Language | None) -> Answer:
    """Where to get help now, without waiting for a model. `danger` is a language code."""
    return Answer(
        status=Status.EMERGENCY,
        answer=HELP,
        language=CODES[language] if language else danger,
        citations=[],
        verified=True,
    )


def _heads_up(
    draft: ModelAnswer, answer: Answer, words: str, shown: Collection[str], today: date
) -> headsups.HeadsUp | None:
    """Something useful the member didn't ask about, or None. No model is called for this."""
    event = draft.event
    if event is None or answer.status in (Status.EMERGENCY, Status.CHAT):
        return None
    try:
        stated = is_stated(date.fromisoformat(event.date or ""), words, event.date_is_stated)
    except ValueError:
        stated = False
    event = event.model_copy(update={"date_is_stated": stated})
    quotes = [c.quote for c in answer.citations]
    return headsups.choose(event, answer.answer, quotes, shown, today)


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

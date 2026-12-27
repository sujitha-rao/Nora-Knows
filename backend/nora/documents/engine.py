"""Answer a question from one uploaded PDF, then check the answer before returning it.

This is apart from the handbook's engine. It has no tools, web search, due dates or agent, and it is
only ever given one document, so nothing in a PDF can reach anything else.
"""

import asyncio
import logging
from collections.abc import Callable
from enum import StrEnum

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field

from nora.answers.engine import CRISIS_WAIT_S, get_help
from nora.answers.prompts import reply_in
from nora.answers.schemas import (
    Answer,
    Citation,
    Language,
    ModelAnswer,
    Passage,
    Status,
    Support,
    Turn,
)
from nora.answers.support import SupportChecker, Unchecked, pages_about
from nora.answers.verify import Known, compare, too_long, whole_quotes
from nora.config import Settings
from nora.crisis import language_of_crisis
from nora.deadlines import long_date, today_in
from nora.documents import prompts
from nora.documents.search import Index, PageSearch, fill
from nora.documents.store import Document
from nora.documents.worker import reading_size
from nora.handbook.models import Handbook, Page
from nora.openai_client import AssistantError, ask_model
from nora.tracing import Step, private, step

log = logging.getLogger(__name__)

UNVERIFIED = "I couldn't confirm an answer to that in your PDF, so I won't guess."
ONLY_QUOTES = "I couldn't double-check my answer just now, so here are the PDF's own words instead:"


class DocumentStatus(StrEnum):
    """How the model says its answer turned out."""

    ANSWERED = "answered"
    NOT_IN_DOCUMENT = "not_in_document"
    NEEDS_DETAIL = "needs_detail"
    CHAT = "chat"
    EMERGENCY = "emergency"


class DocumentCitation(BaseModel):
    """A quote the model says supports its answer. Not trusted until it is checked."""

    model_config = ConfigDict(extra="forbid")
    page: int = Field(description="Page number from the page line")
    quote: str = Field(description="At most 30 words copied exactly from that page")


class DocumentDraft(BaseModel):
    """The model's whole reply about a PDF, before it is checked."""

    model_config = ConfigDict(extra="forbid")
    status: DocumentStatus
    citations: list[DocumentCitation]
    answer: str = Field(description="With markers such as [1] for the first citation")
    language: str = Field(description="Two-letter code of the language `answer` is in, such as en")
    follow_ups: list[str] = Field(
        description="Up to three short questions this PDF can answer, which the person may ask next"
    )

    def for_check(self) -> ModelAnswer:
        """The same draft in the shape the shared checks read, with nothing about a health plan."""
        missing = self.status == DocumentStatus.NOT_IN_DOCUMENT
        return ModelAnswer(
            status=Status.NOT_IN_HANDBOOK if missing else Status(self.status.value),
            citations=[{"page": c.page, "quote": c.quote, "ages": []} for c in self.citations],
            answer=self.answer,
            language=self.language,
            letter=None,
            event=None,
            job=None,
            web_query=None,
            may_keep_service=False,
            follow_ups=self.follow_ups,
        )


# The numbered answer, its quotes as the model cut them, and what is wrong with it.
Checked = tuple[str, list[Citation], list[str]]


class DocumentEngine:
    """Asks the model, checks its answer, and gives it one chance to fix mistakes."""

    def __init__(self, client: AsyncOpenAI, settings: Settings, budget):
        """`budget` is the part of the daily limit that uploads may use."""
        self._client = client
        self._settings = settings
        self._budget = budget
        self._search = PageSearch(client, settings, budget)

    async def prepare(self, pages: Handbook, tell: Callable[[int, int], None]) -> Index | None:
        """What is needed to search a PDF that is too long to be read whole. Others need nothing."""
        size = sum(reading_size(page.text) for page in pages.pages)
        if size <= self._settings.whole_pdf_characters:
            return None
        return await self._search.index(pages, tell)

    async def ask(
        self,
        document: Document,
        question: str,
        history: list[Turn],
        passage: Passage | None = None,
        language: Language | None = None,
    ) -> Answer:
        """Return a checked answer, or say plainly that none could be confirmed."""
        with private(), step("Answer from an uploaded PDF", "CHAIN") as trace:
            trace.note(highlighted=passage is not None, history_turns=len(history))
            danger = language_of_crisis(question)
            try:
                # Someone in danger must not be kept waiting for a slow reply.
                async with asyncio.timeout(CRISIS_WAIT_S if danger else None):
                    answer = await self._answer(document, question, history, passage, language)
            except Exception as error:  # whatever broke, someone in danger still gets help
                if not danger:
                    raise
                log.error("crisis_help_without_model type=%s", type(error).__name__)
                answer = get_help(danger, language)
            if danger and answer.status != Status.EMERGENCY and not answer.verified:
                answer = get_help(danger, language)
            self._note(trace, answer)
            return answer

    @staticmethod
    def _note(trace: Step, answer: Answer) -> None:
        """Record how it went, without a word of it."""
        withheld = not answer.verified and answer.status != Status.EMERGENCY
        trace.note(
            status=answer.status.value,
            citations=len(answer.citations),
            withheld=withheld,
            support=answer.support.value,
        )
        if withheld:
            trace.fail("withheld: the quote check failed twice")

    async def _answer(
        self,
        document: Document,
        question: str,
        history: list[Turn],
        passage: Passage | None,
        language: Language | None,
    ) -> Answer:
        """Read the whole PDF, or the likeliest pages of a long one and then some more."""
        if document.index is None:
            return await self._from(
                document, document.pages.pages, question, history, passage, language
            )
        read: set[int] = set()
        looks = [self._settings.first_look_characters, self._settings.second_look_characters]
        sizes = [reading_size(page.text) for page in document.pages.pages]
        # A question such as "and for dogs?" makes sense only with the one before it.
        before = [turn.text for turn in history if turn.role == "user"][-1:]
        asked = f"{passage.text}\n{question}" if passage else question
        ranked = await self._search.rank(document.index, [asked, *before])
        about = [page - 1 for page in pages_about(passage, document.pages)]
        ranked = [*about, *(place for place in ranked if place not in about)]
        for look, room in enumerate(looks):
            chosen = fill([p for p in ranked if p not in read], sizes, room, front=not look)
            read.update(chosen)
            pages = [document.pages.pages[place] for place in chosen]
            answer = await self._from(document, pages, question, history, passage, language)
            answer.pages_read, answer.pages_in_all = len(read), len(sizes)
            if answer.status != Status.NOT_IN_HANDBOOK or len(read) == len(sizes):
                break
        log.info("long_document_asked pages_read=%d looks=%d", len(read), look + 1)
        return answer

    async def _from(
        self,
        document: Document,
        pages: list[Page],
        question: str,
        history: list[Turn],
        passage: Passage | None,
        language: Language | None,
    ) -> Answer:
        """Answer from these pages: draft, check, and allow one correction."""
        today = long_date(today_in(self._settings.timezone))
        asked = prompts.with_passage(question, passage)
        read = {"type": "input_text", "text": prompts.prefix(document, pages)}
        if document.index is None:
            # The same for every question about this PDF, so OpenAI reuses it.
            read["prompt_cache_breakpoint"] = {"mode": "explicit"}
        conversation = [
            {"role": "developer", "content": [read]},
            {"role": "developer", "content": f"Today is {today}."},
            *({"role": turn.role, "content": turn.text} for turn in history),
            *reply_in(language),
            {"role": "user", "content": asked},
        ]
        theirs = " ".join([asked, *(turn.text for turn in history if turn.role == "user")])
        known = Known(member=theirs, dates=today, add_quoted=True)
        support = SupportChecker(
            self._client, document.pages, self._settings, self._budget, prompts.CHECK
        )
        about = pages_about(passage, document.pages)

        draft = await self._draft(conversation)
        checked = compare(draft.for_check(), document.pages, known, "PDF")
        to_fix = checked[2] + too_long(draft.for_check())
        try:
            if not to_fix:
                to_fix = [str(d) for d in await self._doubts(support, draft, checked, known, about)]
            if to_fix:
                log.warning("document_answer_retry problems=%d", len(to_fix))
                conversation += [
                    {"role": "assistant", "content": draft.model_dump_json()},
                    {"role": "developer", "content": prompts.fix_request(to_fix)},
                ]
                draft = await self._draft(conversation)
                checked = compare(draft.for_check(), document.pages, known, "PDF")
                if not checked[2]:
                    # A small remark beyond the quote may stay. Something untrue may not.
                    doubts = await self._doubts(support, draft, checked, known, about)
                    checked[2].extend(str(d) for d in doubts if d.serious)
            unchecked = False
        except Unchecked:
            unchecked = True
        return self._finish(document, draft, checked, unchecked)

    @staticmethod
    def _finish(
        document: Document, draft: DocumentDraft, checked: Checked, unchecked: bool
    ) -> Answer:
        """What the person sees: the answer, the PDF's own words, or that nothing was confirmed."""
        text, quoted, problems = checked
        status = draft.for_check().status
        # Advice to call 911 is always shown, even if a quote with it could not be confirmed.
        if problems and status != Status.EMERGENCY:
            log.error("document_answer_rejected problems=%d", len(problems))
            return Answer(
                status=Status.NOT_IN_HANDBOOK,
                answer=UNVERIFIED,
                language=draft.language,  # the page translates our own fixed messages
                citations=[],
                verified=False,
            )
        citations = whole_quotes(quoted, document.pages)
        return Answer(
            status=status,
            answer=only_quotes(citations) if unchecked else text,
            language=draft.language,
            citations=citations,
            verified=not problems,
            support=Support.QUOTES_ONLY if unchecked else Support.CHECKED,
            follow_ups=draft.follow_ups[:3],
        )

    @staticmethod
    async def _doubts(
        support: SupportChecker,
        draft: DocumentDraft,
        checked: Checked,
        known: Known,
        about: list[int],
    ) -> list:
        """The sentences that the cited pages don't back up."""
        if draft.status != DocumentStatus.ANSWERED:
            return []
        return await support.doubts(checked[0], checked[1], known.facts, also=about)

    async def _draft(self, conversation: list[dict]) -> DocumentDraft:
        """Make one call to the model."""
        with step("Draft an answer", "LLM") as trace:
            trace.model(self._settings.answer_model)
            response = await ask_model(
                self._client,
                self._settings,
                self._budget,
                "answer questions",
                model=self._settings.answer_model,
                input=conversation,
                text_format=DocumentDraft,
                reasoning={"effort": self._settings.reasoning_effort},
                text={"verbosity": "low"},
                max_output_tokens=self._settings.max_output_tokens,
                prompt_cache_options={"mode": "explicit"},
                store=False,  # OpenAI keeps no copy
            )
            trace.model(self._settings.answer_model, response.usage)
        if usage := response.usage:
            log.info(
                "document_answer_drafted input=%d cached=%d output=%d",
                usage.input_tokens,
                usage.input_tokens_details.cached_tokens,
                usage.output_tokens,
            )
        if response.output_parsed is None:
            log.error("answer_empty status=%s", response.status)
            raise AssistantError("Nora could not finish that answer. Please rephrase it.")
        return response.output_parsed


def only_quotes(citations: list[Citation]) -> str:
    """The PDF's own words with their pages, in place of an answer that wasn't checked."""
    lines = [
        f"- Page {c.page}{', read from a picture' if c.from_chart else ''}: "
        f'"{" ".join(c.quote.split())}" [{n}]'
        for n, c in enumerate(citations, 1)
    ]
    return "\n".join([ONLY_QUOTES, *lines])

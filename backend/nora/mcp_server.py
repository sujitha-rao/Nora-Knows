"""Lets Claude, ChatGPT and other AI apps ask Nora. Run: python -m nora.mcp_server

It speaks the Model Context Protocol (MCP) over standard input and output. The AI app starts it on
the same computer, so no port is opened. The tools only read and calculate, and every answer goes
through the same checks as on the page. See docs/ai-apps.md for how to connect one.
"""

import logging
import sys
from datetime import date
from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from nora import tracing
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Status, Support
from nora.answers.verify import without_markers
from nora.config import Settings, get_settings
from nora.deadlines import DeadlineError, LetterType, calculate, today_in
from nora.handbook.models import Handbook
from nora.openai_client import AssistantError, make_client
from nora.spending import Budget

NO_KEY = "Nora needs an OpenAI key. Add OPENAI_API_KEY to the .env file, then restart this app."

INSTRUCTIONS = """\
Nora answers questions about one document, the Aetna Better Health of Illinois member handbook. She
is an independent demo, not Aetna. When you pass on an answer, give its page numbers and keep its
numbers, dates and phone numbers exactly as they are. If the status is not_in_handbook, say that the
handbook has no answer instead of filling the gap. Leave out names, member numbers and birth dates.
"""

# Tells the app that a tool changes nothing, so it can ask for permission less often.
READS_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)


class Quote(BaseModel):
    """The handbook's own words, and where they are."""

    page: int | None = Field(description="Printed page number. Null on the cover pages")
    section: str
    text: str


class HandbookAnswer(BaseModel):
    """An answer that was checked against the handbook."""

    status: Status
    answer: str
    quotes: list[Quote]
    verified: bool = Field(description="False if no answer could be confirmed")
    support: Support = Field(
        description="checked: each sentence was compared with its quote. unchecked: that check "
        "could not run, so say so when you pass it on. quotes_only: it could not run, so the "
        "answer is only the handbook's own words. Pass them on as they are"
    )


class HandbookPage(BaseModel):
    """One page as text."""

    page: int
    section: str
    text: str


class DueDate(BaseModel):
    """One step that can follow a letter."""

    step: str
    due: date
    days_left: int
    status: Literal["open", "today", "passed"]
    page: int
    quote: str


class DueDates(BaseModel):
    """Every step that can follow a letter, soonest first."""

    due_dates: list[DueDate]
    caution: str


def build(handbook: Handbook, settings: Settings, engine: AnswerEngine | None) -> MCPServer:
    """Make the server. Tests pass a made-up handbook and a stand-in for OpenAI."""
    server = MCPServer("nora-knows", title="Nora Knows", instructions=INSTRUCTIONS, log_level=None)

    @server.tool(annotations=READS_ONLY)
    async def ask_handbook(
        question: Annotated[str, Field(min_length=1, max_length=1000)],
    ) -> HandbookAnswer:
        """Ask the member handbook one complete question, in any language.

        Nothing is remembered between questions. The answer comes with word-for-word quotes and
        their pages, and is withheld if the handbook doesn't back it up.
        """
        if engine is None:
            raise ToolError(NO_KEY)
        try:
            answer = await engine.ask(question.strip(), [], plain=True)
        except AssistantError as error:
            raise ToolError(str(error)) from error
        return HandbookAnswer(
            status=answer.status,
            answer=without_markers(answer.answer),
            quotes=[Quote(page=c.page, section=c.section, text=c.quote) for c in answer.citations],
            verified=answer.verified,
            support=answer.support,
        )

    @server.tool(annotations=READS_ONLY)
    async def read_handbook_page(page: Annotated[int, Field(ge=1, le=999)]) -> HandbookPage:
        """Read one page of the handbook, by the number printed on it."""
        found = handbook.by_printed_page.get(page)
        if found is None:
            raise ToolError(
                f"There is no page {page}. The last one is {max(handbook.by_printed_page)}."
            )
        return HandbookPage(page=page, section=found.section, text=found.text)

    @server.tool(annotations=READS_ONLY)
    async def appeal_due_dates(
        letter_type: LetterType, letter_date: date, waiver_services: bool = False
    ) -> DueDates:
        """Work out the due dates that follow from a letter. Fixed rules do this, not a model.

        Args:
            letter_type: adverse_benefit_determination for a service that was denied, reduced or
                stopped, appeal_decision_notice for the result of an appeal, or
                hearing_dismissal_notice for a missed hearing.
            letter_date: The date printed on the letter. For a hearing_dismissal_notice, the day it
                arrived instead. Ask for the exact date if it isn't known.
            waiver_services: True if the service is under a waiver or the Home Services Program.
        """
        try:
            card = calculate(letter_type, letter_date, today_in(settings.timezone), waiver_services)
        except DeadlineError as error:
            raise ToolError(str(error)) from error
        return DueDates(
            due_dates=[
                DueDate(
                    step=d.title,
                    due=d.due,
                    days_left=d.days_left,
                    status=d.status,
                    page=d.page,
                    quote=d.quote,
                )
                for d in card.deadlines
            ],
            caution=card.caution,
        )

    return server


def main() -> None:
    """Start the server, and stop when the AI app closes it."""
    # Standard output carries the protocol, so everything else must go to standard error.
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, force=True)
    from nora.main import load_handbook  # noqa: PLC0415 (it builds the web app, so only here)

    settings = get_settings()
    logging.getLogger().setLevel(logging.WARNING)
    handbook = load_handbook(settings)
    client = make_client(settings)
    engine = AnswerEngine(client, handbook, settings, Budget(settings)) if client else None
    tracing.start(settings)
    try:
        build(handbook, settings, engine).run("stdio")
    finally:
        tracing.stop()


if __name__ == "__main__":
    main()

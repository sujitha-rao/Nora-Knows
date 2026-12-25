"""What the agent can do: look things up, work out dates and draft. Nothing can send or change.

Every tool wraps code that the rest of Nora already uses, and checks for itself what it is given.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from openai import pydantic_function_tool
from pydantic import BaseModel, Field

from nora.agent.job import Job, Proposal
from nora.answers.engine import AnswerEngine
from nora.answers.prompts import about_letter
from nora.answers.verify import without_markers
from nora.appeals import AppealRequest, AppealWriter
from nora.appointments import AppointmentError, plan, plan_in_words
from nora.dates import is_stated
from nora.deadlines import DeadlineError, LetterType, calculate, in_words

MAX_LOOKUPS = 2
NOT_STATED = "That is not an exact date from the member. Ask for the month and the day."


def _date(text: str) -> date | None:
    """A real date, or None."""
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


class LetterFacts(BaseModel):
    """What was read from the member's own letter, with any date they corrected."""


class LookUp(BaseModel):
    """Ask the handbook one complete question. Returns a checked answer with its quotes."""

    question: str


class AppealDates(BaseModel):
    """Work out the due dates that follow from a letter."""

    letter_type: LetterType = Field(
        description="adverse_benefit_determination for a service that was denied, reduced or\n"
        "stopped, appeal_decision_notice for the result of an appeal, or\n"
        "hearing_dismissal_notice for a missed hearing."
    )
    letter_date: str = Field(
        description="YYYY-MM-DD, as printed on the letter. For a hearing_dismissal_notice, the\n"
        "day the member received it."
    )
    date_is_stated: bool = Field(
        description="True only if the member or the letter gave the month and day."
    )
    waiver_services: bool = Field(
        description="True if the service is under a waiver or the Home Services Program."
    )
    someone_else: bool = Field(
        description="True if the letter was sent to another person, not to the member."
    )


class AppointmentDates(BaseModel):
    """Work out when to book a ride and by when to cancel, for one appointment."""

    appointment_date: str = Field(description="YYYY-MM-DD.")
    date_is_stated: bool = Field(description="True only if the member gave the month and the day.")


class DraftAppeal(BaseModel):
    """Draft an appeal letter for the member to check and send. The member is asked first."""

    service: str = Field(description="What was denied, reduced or stopped, in a few words.")
    reason: str | None = Field(
        description="Why the member disagrees, only in what they said. Null if they gave no reason."
    )
    keep_services: bool = Field(
        description="True only if the member asked for their services to go on meanwhile."
    )


@dataclass(frozen=True)
class Tool:
    """One tool: what the model must give it, and the code that does the work."""

    given: type[BaseModel]
    run: Callable[[Job, Any], Awaitable[str]]

    def offer(self, name: str) -> dict:
        """The tool as OpenAI wants to see it. The model may not leave out or add an argument.

        Even a label here changes what the model asks for, so run evals/run.py after a change.
        """
        offered = pydantic_function_tool(self.given, name=name)["function"]
        shape = offered["parameters"]
        shape.pop("description", None)  # the same words are already beside the name
        shape["title"] = f"{name}_args"
        return {"type": "function", **offered}


def proposal_for(job: Job, given: DraftAppeal) -> Proposal:
    """What the member would be agreeing to. The date comes from code, never from the model."""
    return Proposal(
        letter_date=job.card.letter_date,
        service=" ".join(given.service.split())[:400],
        reason=(given.reason or "").strip()[:1500],
        keep_services=given.keep_services and job.can_keep_services(),
        someone_else=job.someone_else,
    )


def why_not_draft(job: Job, given: DraftAppeal) -> str | None:
    """Why no letter can be drafted now, or None if it can. Then the member is asked first."""
    if job.appeal is not None:
        return "The letter is already drafted. Do not draft it again."
    if not job.appeal_open():
        return "This can't be drafted: there is no denial letter with time left to appeal."
    if not given.service.strip():
        return "Ask the member which service was denied."
    return None


def make_tools(engine: AnswerEngine, writer: AppealWriter) -> dict[str, Tool]:
    """The five tools, tied to the services they use. A failure stops the job, not just the tool."""

    async def letter_facts(job: Job, _: LetterFacts) -> str:
        """Give what was read from the letter."""
        if job.letter is None:
            return "No letter has been shown. Use what the member said about it."
        job.did("letter")
        return about_letter(job.letter, None)

    async def look_up(job: Job, given: LookUp) -> str:
        """Ask the same engine that answers typed questions, at most twice in a job."""
        if job.lookups >= MAX_LOOKUPS:
            return "You have looked up enough. Use what you have."
        job.lookups += 1
        answer = await engine.ask(given.question[:1000], [], plain=True, check_support=False)
        for cited in answer.citations:
            job.did("handbook", cited.page)
        quotes = "\n".join(f'- page {c.page or 0}: "{c.quote}"' for c in answer.citations)
        return f"{without_markers(answer.answer)}\nQuotes:\n{quotes or 'none'}"

    async def appeal_dates(job: Job, given: AppealDates) -> str:
        """Count the days, but only from a date that the member or the letter really gave."""
        day, someone_else = _date(given.letter_date), given.someone_else
        known = job.letter if job.letter and job.letter.someone_else == someone_else else None
        if known and known.favorable and known.letter_type == given.letter_type:
            return "This was decided in the member's favor. There is nothing to appeal."
        from_letter = known is not None and day is not None and known.letter_date == day
        if day is None or not (from_letter or is_stated(day, job.words, given.date_is_stated)):
            return NOT_STATED
        waiver = given.waiver_services or (known is not None and known.waiver_services)
        try:
            card = calculate(given.letter_type, day, job.today, waiver)
        except DeadlineError as error:
            return str(error)
        job.card, job.someone_else = card, someone_else
        job.did("dates")
        return in_words(card)

    async def appointment_dates(job: Job, given: AppointmentDates) -> str:
        """Count back from a date that the member really gave."""
        day = _date(given.appointment_date)
        if day is None or not is_stated(day, job.words, given.date_is_stated):
            return NOT_STATED
        try:
            card = plan(day, job.today)
        except AppointmentError as error:
            return str(error)
        job.appointment = card
        job.did("appointment")
        return plan_in_words(card)

    async def draft_appeal(job: Job, given: DraftAppeal) -> str:
        """Write the letter, if the member said yes to exactly this."""
        if refused := why_not_draft(job, given):
            return refused
        wanted = proposal_for(job, given)
        if job.agreed != wanted:  # the graph asked first, and this makes sure of it
            return "The member has not agreed to this."
        job.appeal = await writer.write(
            AppealRequest(
                letter_date=wanted.letter_date,
                service=wanted.service,
                reason=wanted.reason,
                keep_services=wanted.keep_services,
            ),
            job.today,
        )
        job.did("draft")
        return "The letter is drafted and on the member's screen, with [blanks] to fill in."

    return {
        "letter_facts": Tool(LetterFacts, letter_facts),
        "look_up": Tool(LookUp, look_up),
        "appeal_dates": Tool(AppealDates, appeal_dates),
        "appointment_dates": Tool(AppointmentDates, appointment_dates),
        "draft_appeal": Tool(DraftAppeal, draft_appeal),
    }

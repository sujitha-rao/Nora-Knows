"""What the agent can do: look things up, work out dates and draft. Nothing can send or change.

Every tool wraps code that the rest of Nora already uses, and checks for itself what it is given.
"""

from datetime import date

from agents import FunctionTool, RunContextWrapper, function_tool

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


def proposal_for(job: Job, service: str, reason: str | None, keep_services: bool) -> Proposal:
    """What the member would be agreeing to. The date comes from code, never from the model."""
    return Proposal(
        letter_date=job.card.letter_date,
        service=" ".join(service.split())[:400],
        reason=(reason or "").strip()[:1500],
        keep_services=keep_services and job.can_keep_services(),
        someone_else=job.someone_else,
    )


async def needs_yes(context: RunContextWrapper[Job], arguments: dict, _call: str) -> bool:
    """Ask the member before every draft. If none is possible there is nothing to agree to."""
    job = context.context
    return job.appeal is None and job.appeal_open() and bool(arguments["service"].strip())


def make_tools(engine: AnswerEngine, writer: AppealWriter) -> list[FunctionTool]:
    """The five tools, tied to the services they use. A failure stops the job, not just the tool."""

    @function_tool(failure_error_function=None)
    async def letter_facts(context: RunContextWrapper[Job]) -> str:
        """What was read from the member's own letter, with any date they corrected."""
        job = context.context
        if job.letter is None:
            return "No letter has been shown. Use what the member said about it."
        job.did("letter")
        return about_letter(job.letter, None)

    @function_tool(failure_error_function=None)
    async def look_up(context: RunContextWrapper[Job], question: str) -> str:
        """Ask the handbook one complete question. Returns a checked answer with its quotes."""
        job = context.context
        if job.lookups >= MAX_LOOKUPS:
            return "You have looked up enough. Use what you have."
        job.lookups += 1
        answer = await engine.ask(question[:1000], [], plain=True, check_support=False)
        for cited in answer.citations:
            job.did("handbook", cited.page)
        quotes = "\n".join(f'- page {c.page or 0}: "{c.quote}"' for c in answer.citations)
        return f"{without_markers(answer.answer)}\nQuotes:\n{quotes or 'none'}"

    @function_tool(failure_error_function=None)
    async def appeal_dates(
        context: RunContextWrapper[Job],
        letter_type: LetterType,
        letter_date: str,
        date_is_stated: bool,
        waiver_services: bool,
        someone_else: bool,
    ) -> str:
        """Work out the due dates that follow from a letter.

        Args:
            letter_type: adverse_benefit_determination for a service that was denied, reduced or
                stopped, appeal_decision_notice for the result of an appeal, or
                hearing_dismissal_notice for a missed hearing.
            letter_date: YYYY-MM-DD, as printed on the letter. For a hearing_dismissal_notice, the
                day the member received it.
            date_is_stated: True only if the member or the letter gave the month and day.
            waiver_services: True if the service is under a waiver or the Home Services Program.
            someone_else: True if the letter was sent to another person, not to the member.
        """
        job, day = context.context, _date(letter_date)
        known = job.letter if job.letter and job.letter.someone_else == someone_else else None
        if known and known.favorable and known.letter_type == letter_type:
            return "This was decided in the member's favor. There is nothing to appeal."
        from_letter = known is not None and day is not None and known.letter_date == day
        if day is None or not (from_letter or is_stated(day, job.words, date_is_stated)):
            return NOT_STATED
        waiver = waiver_services or (known is not None and known.waiver_services)
        try:
            card = calculate(letter_type, day, job.today, waiver)
        except DeadlineError as error:
            return str(error)
        job.card, job.someone_else = card, someone_else
        job.did("dates")
        return in_words(card)

    @function_tool(failure_error_function=None)
    async def appointment_dates(
        context: RunContextWrapper[Job], appointment_date: str, date_is_stated: bool
    ) -> str:
        """Work out when to book a ride and by when to cancel, for one appointment.

        Args:
            appointment_date: YYYY-MM-DD.
            date_is_stated: True only if the member gave the month and the day.
        """
        job, day = context.context, _date(appointment_date)
        if day is None or not is_stated(day, job.words, date_is_stated):
            return NOT_STATED
        try:
            card = plan(day, job.today)
        except AppointmentError as error:
            return str(error)
        job.appointment = card
        job.did("appointment")
        return plan_in_words(card)

    @function_tool(failure_error_function=None, needs_approval=needs_yes)
    async def draft_appeal(
        context: RunContextWrapper[Job], service: str, reason: str | None, keep_services: bool
    ) -> str:
        """Draft an appeal letter for the member to check and send. The member is asked first.

        Args:
            service: What was denied, reduced or stopped, in a few words.
            reason: Why the member disagrees, only in what they said. Null if they gave no reason.
            keep_services: True only if the member asked for their services to go on meanwhile.
        """
        job = context.context
        if job.appeal is not None:
            return "The letter is already drafted. Do not draft it again."
        if not job.appeal_open():
            return "This can't be drafted: there is no denial letter with time left to appeal."
        if not service.strip():
            return "Ask the member which service was denied."
        wanted = proposal_for(job, service, reason, keep_services)
        if job.agreed != wanted:  # the library asked first, and this makes sure of it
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

    return [letter_facts, look_up, appeal_dates, appointment_dates, draft_appeal]

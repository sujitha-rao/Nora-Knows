"""Appeal deadlines, calculated in code so a model never does date arithmetic.

Each rule carries the handbook sentence it came from. A test checks every sentence
against the real handbook, so a new edition that changes a rule fails loudly.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from pydantic import BaseModel


class LetterType(StrEnum):
    """The two letters that start a deadline."""

    DENIAL = "adverse_benefit_determination"
    APPEAL_DECISION = "appeal_decision_notice"


@dataclass(frozen=True)
class Rule:
    """One deadline, and the handbook sentence that sets it."""

    key: str
    letter: LetterType
    title: str
    days: int
    page: int
    quote: str
    note: str = ""
    excludes_waiver_services: bool = False


RULES: tuple[Rule, ...] = (
    Rule(
        key="appeal_keep_services",
        letter=LetterType.DENIAL,
        title="Appeal and ask to keep your services",
        days=10,
        page=44,
        quote="you must file your appeal no later than ten (10) calendar days from the date on "
        "our Adverse Benefit Determination letter",
        note="You must say you want your services to stay the same. You may have to pay for "
        "them if the appeal is not decided in your favor.",
    ),
    Rule(
        key="appeal",
        letter=LetterType.DENIAL,
        title="File an appeal",
        days=60,
        page=44,
        quote="You may appeal within sixty (60) calendar days of the date on our Adverse "
        "Benefit Determination letter.",
    ),
    Rule(
        key="hearing_keep_services",
        letter=LetterType.APPEAL_DECISION,
        title="Ask for a State Fair Hearing and keep your services",
        days=10,
        page=47,
        quote="you must ask for a State Fair Hearing Appeal within ten (10) calendar days of "
        "the date on the Decision Notice if you want to continue your health care services",
        note="You may have to pay for the services if you do not win.",
    ),
    Rule(
        key="external_review",
        letter=LetterType.APPEAL_DECISION,
        title="Ask for an External Independent Review",
        days=30,
        page=49,
        quote="Within thirty (30) calendar days after the date on the Aetna Better Health of "
        "Illinois appeal Decision Notice, you may choose to ask for a review by someone "
        "outside of Aetna Better Health of Illinois.",
        note="For medical services only. Not available for services received through a waiver "
        "or the Home Services Program.",
        excludes_waiver_services=True,
    ),
    Rule(
        key="hearing",
        letter=LetterType.APPEAL_DECISION,
        title="Ask for a State Fair Hearing",
        days=120,
        page=47,
        quote="you can ask for a State Fair Hearing Appeal within one hundred-twenty (120) "
        "calendar days of the date on the Decision Notice",
    ),
)


class Deadline(BaseModel):
    """A rule applied to the member's own letter."""

    key: str
    title: str
    due: date
    due_text: str
    days_left: int
    status: str  # "open", "today" or "passed"
    falls_on_weekend: bool
    rule_days: int
    page: int
    quote: str
    note: str


class DeadlineCard(BaseModel):
    """Everything the page needs to show the due dates for one letter."""

    letter_type: LetterType
    letter_date: date
    letter_date_text: str
    today: date
    deadlines: list[Deadline]
    caution: str


class DeadlineError(ValueError):
    """The date given cannot be a letter date."""


def long_date(value: date) -> str:
    """Write a date in full, such as Friday, February 13, 2027."""
    return f"{value:%A, %B} {value.day}, {value.year}"


def today_in(timezone: str) -> date:
    """Today in Illinois, wherever the server is."""
    return datetime.now(ZoneInfo(timezone)).date()


def calculate(
    letter_type: LetterType, letter_date: date, today: date, waiver_services: bool = False
) -> DeadlineCard:
    """Apply every rule that fits the letter, soonest deadline first."""
    if letter_date > today:
        raise DeadlineError("That letter date is in the future. Please check the date.")
    if letter_date < today - timedelta(days=5 * 365):
        raise DeadlineError("That letter date is more than five years ago. Please check the date.")

    deadlines = []
    for rule in RULES:
        if rule.letter != letter_type or (waiver_services and rule.excludes_waiver_services):
            continue
        # Calendar days, so weekends and holidays count.
        due = letter_date + timedelta(days=rule.days)
        left = (due - today).days
        deadlines.append(
            Deadline(
                key=rule.key,
                title=rule.title,
                due=due,
                due_text=long_date(due),
                days_left=left,
                status="open" if left > 0 else "today" if left == 0 else "passed",
                falls_on_weekend=due.weekday() >= 5,
                rule_days=rule.days,
                page=rule.page,
                quote=rule.quote,
                note=rule.note,
            )
        )
    return DeadlineCard(
        letter_type=letter_type,
        letter_date=letter_date,
        letter_date_text=long_date(letter_date),
        today=today,
        deadlines=sorted(deadlines, key=lambda d: d.due),
        caution="Counted in calendar days from the date printed on the letter. Your letter "
        "controls if it gives a different date. Call Member Services at 1-866-329-4701 "
        "(TTY: 711) to confirm.",
    )

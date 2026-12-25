"""Dates around a doctor's appointment, worked out in code so a model never does it.

Like the appeal deadlines, each rule carries its handbook sentence, and a test checks them all.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel

from nora.deadlines import long_date
from nora.tracing import step


@dataclass(frozen=True)
class AppointmentRule:
    """One thing to do before an appointment, and the handbook sentence that says so."""

    key: str
    title: str
    days: int
    business_days: bool
    page: int
    quote: str
    note: str = ""


# Page 15 says "two (2) days" for rides and page 34 says "two (2) business days". The stricter one
# is used, because booking early costs nothing and booking late can cost the ride.
RIDE = AppointmentRule(
    key="ride",
    title="Call to book a free ride",
    days=2,
    business_days=True,
    page=34,
    quote="please call us at 1-866-329-4701 (TTY: 711) at least two (2) business days in advance",
    note="Weekends are skipped, but holidays are not. Call earlier if one falls in between.",
)
CANCEL = AppointmentRule(
    key="cancel",
    title="Last day to tell your doctor if you can't go",
    days=1,
    business_days=False,
    page=15,
    quote="Please call your PCP at least one day ahead of time if you can't keep your appointment.",
)
BRING = AppointmentRule(
    key="appointment",
    title="Your appointment",
    days=0,
    business_days=False,
    page=15,
    quote="Take your Aetna Better Health of Illinois ID card and Illinois Medicaid ID card with "
    "you to your appointment.",
    note="Bring both ID cards: Aetna Better Health of Illinois and Illinois Medicaid.",
)
RULES = (RIDE, CANCEL, BRING)

PAST = "That appointment date has already passed. Please check the date."
TOO_FAR = "That appointment date is more than two years away. Please check the date."


class DatedStep(BaseModel):
    """Something to do by a date."""

    key: str
    title: str
    due: date
    days_left: int
    status: Literal["open", "today", "passed"]
    page: int
    quote: str
    note: str = ""


class AppointmentCard(BaseModel):
    """Everything the page needs to show the dates around one appointment."""

    date: date
    steps: list[DatedStep]


class AppointmentError(ValueError):
    """The date given cannot be an appointment to plan for."""


def before(day: date, count: int, business_days: bool) -> date:
    """The day that is `count` days earlier. Business days leave out weekends, not holidays."""
    while count:
        day -= timedelta(days=1)
        if not business_days or day.weekday() < 5:
            count -= 1
    return day


def status_of(due: date, today: date) -> Literal["open", "today", "passed"]:
    """Is there still time?"""
    return "open" if due > today else "today" if due == today else "passed"


def dated(rule: AppointmentRule, day: date, today: date) -> DatedStep:
    """Apply one rule to an appointment."""
    due = before(day, rule.days, rule.business_days)
    return DatedStep(
        key=rule.key,
        title=rule.title,
        due=due,
        days_left=(due - today).days,
        status=status_of(due, today),
        page=rule.page,
        quote=rule.quote,
        note=rule.note,
    )


@step("Work out appointment dates", "TOOL")
def plan(day: date, today: date) -> AppointmentCard:
    """Every date around an appointment, soonest first."""
    if day < today:
        raise AppointmentError(PAST)
    if day > today + timedelta(days=2 * 365):
        raise AppointmentError(TOO_FAR)
    return AppointmentCard(date=day, steps=[dated(rule, day, today) for rule in RULES])


def plan_in_words(card: AppointmentCard) -> str:
    """The dates as text for a model, which must say so when one has passed."""
    states = {"open": "by", "today": "TODAY is the last day,", "passed": "PASSED on"}
    lines = [f"The appointment is on {long_date(card.date)}."]
    for item in card.steps[:-1]:
        lines.append(f"- {item.title}: {states[item.status]} {long_date(item.due)}. {item.note}")
    return "\n".join([*lines, f"- On the day: {BRING.note}"])

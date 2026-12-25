"""Useful things Nora mentions without being asked, chosen by code.

The model only reports what the member said is happening, such as a new baby. This table then picks
at most one heads-up, and never one that was shown before or that the answer already covers.
Each carries its handbook sentence, and a test checks every one against the real handbook.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from nora.appointments import RIDE, DatedStep, dated, status_of
from nora.handbook.models import normalize


class EventKind(StrEnum):
    """What a member can mention that the handbook has something useful about."""

    APPOINTMENT = "appointment"
    NEW_BABY = "new_baby"
    PREGNANCY = "pregnancy"
    CHILD = "child"
    EMERGENCY_VISIT = "emergency_visit"
    RENEWAL_LETTER = "renewal_letter"
    PLAN_CHANGE_LETTER = "plan_change_letter"
    CONDITION = "condition"
    COST_WORRY = "cost_worry"


class MemberEvent(BaseModel):
    """What the member said is happening. Filled in by the model, so every field is required."""

    model_config = ConfigDict(extra="forbid")
    kind: EventKind
    date: str | None = Field(
        description="YYYY-MM-DD of the coming appointment or the baby's birth. Null if not given"
    )
    date_is_stated: bool = Field(
        description="True only if the member gave the month and day. False if you worked it out "
        "from words such as tomorrow or next Tuesday"
    )
    child_age: int | None = Field(description="For child: the age in whole years. Otherwise null")


@dataclass(frozen=True)
class HeadsUpRule:
    """One heads-up, and the handbook sentence behind it."""

    key: str
    event: EventKind
    text: str  # fixed words, translated in phrases.json
    page: int
    quote: str
    covered: str  # a pattern that shows the answer already says this, in any language
    ages: range | None = None  # for children only


CALL = "Call Member Services at 1-866-329-4701 (TTY: 711)"

# In the order they are offered. Time limits come before extras.
RULES: tuple[HeadsUpRule, ...] = (
    HeadsUpRule(
        key="ride",
        event=EventKind.APPOINTMENT,
        text="If you need a free ride, call Member Services at 1-866-329-4701 (TTY: 711) at least "
        "2 business days before your appointment.",
        page=RIDE.page,
        quote=RIDE.quote,
        covered=r"\b2\)? business|two business|two \(2\)",
    ),
    HeadsUpRule(
        key="bring_cards",
        event=EventKind.APPOINTMENT,
        text="Bring both ID cards to your appointment: Aetna Better Health of Illinois and "
        "Illinois Medicaid. If you can't go, call your doctor at least one day ahead.",
        page=15,
        quote="Take your Aetna Better Health of Illinois ID card and Illinois Medicaid ID card "
        "with you to your appointment.",
        covered=r"medicaid id card|both (id )?cards",
    ),
    HeadsUpRule(
        key="add_baby",
        event=EventKind.NEW_BABY,
        text="Add your baby to your medical card within 45 days of birth. Bills can't be paid "
        "until then. Ask the hospital, or call 1-800-843-6154 (TTY: 1-800-447-6404).",
        page=25,
        quote="recommends that you add your baby to your medical card within 45 days of birth",
        covered=r"\b45\b",
    ),
    HeadsUpRule(
        key="baby_checkups",
        event=EventKind.NEW_BABY,
        text="Babies need a checkup at 3 to 5 days old, then at 1, 2, 4, 6, 9 and 12 months.",
        page=22,
        quote="Infants and toddlers need several visits per year",
        covered=r"3 to 5 days|several visits",
    ),
    HeadsUpRule(
        key="diapers",
        event=EventKind.NEW_BABY,
        text="You may be able to get a voucher of up to $45 a month for diapers. "
        f"{CALL} to ask if you qualify.",
        page=35,
        quote="Eligible members can receive a voucher for up to $45 a month to spend on diapers",
        covered=r"\$45",
    ),
    HeadsUpRule(
        key="pregnancy_dental",
        event=EventKind.PREGNANCY,
        text="You may be able to get extra dental care, but only before your baby is born. "
        f"{CALL} to ask if you qualify.",
        page=30,
        quote="Eligible pregnant women can get these additional dental services BEFORE the birth "
        "of their babies",
        covered=r"additional dental|extra dental|teeth cleaning",
    ),
    HeadsUpRule(
        key="baby_essentials",
        event=EventKind.PREGNANCY,
        text="You may be able to get a car seat, highchair or play yard, plus a diaper bag. "
        f"{CALL} to ask if you qualify.",
        page=35,
        quote="Eligible pregnant members can get a choice of a car seat, or highchair or play "
        "yard, plus a diaper bag.",
        covered=r"car seat",
    ),
    HeadsUpRule(
        key="toddler_checkups",
        event=EventKind.CHILD,
        text="Children under 3 need several checkups a year. Your child's doctor can help you "
        "keep to the schedule.",
        page=22,
        quote="Infants and toddlers need several visits per year",
        covered=r"several (visits|checkups)|18 months|24 months",
        ages=range(0, 3),
    ),
    HeadsUpRule(
        key="child_checkups",
        event=EventKind.CHILD,
        text="Children from 3 to 20 need a checkup every year, even when they are well. Your "
        "child's doctor can help you book it.",
        page=22,
        quote="children between the ages of 3 to 20 need just one visit per year",
        covered=r"one visit per year|every year from age 3"
        r"|(yearly|annual|well.child) (checkup|visit)|(checkup|visit)s? (every|once a|each) year",
        ages=range(3, 21),
    ),
    HeadsUpRule(
        key="kids_clothing",
        event=EventKind.CHILD,
        text="Your child may be able to get a gift card for clothing each year. "
        f"{CALL} to ask if they qualify.",
        page=35,
        quote="Eligible members in grades K through 12 (ages 5 through 18) can get a gift card "
        "for clothing each year.",
        covered=r"gift card",
        ages=range(5, 19),
    ),
    HeadsUpRule(
        key="er_visit",
        event=EventKind.EMERGENCY_VISIT,
        text="Call the plan within 48 hours of emergency care: 1-866-329-4701 (TTY: 711).",
        page=17,
        quote="you should call us within 48 hours of your emergency care",
        covered=r"\b48\b",
    ),
    HeadsUpRule(
        key="renewal",
        event=EventKind.RENEWAL_LETTER,
        text="Don't wait to renew. If you don't renew, you lose your coverage. For help, call "
        "Member Services at 1-866-329-4701 (TTY: 711).",
        page=5,
        quote="When you get a renewal letter, please don't wait.",
        covered=r"don.t wait|no longer have coverage",
    ),
    HeadsUpRule(
        key="open_enrollment",
        event=EventKind.PLAN_CHANGE_LETTER,
        text="You have 60 days during open enrollment to change plans, and you can change only "
        "once. Call 1-877-912-8880. After that you stay in the plan for 12 months.",
        page=9,
        quote="You'll have 60 days during your open enrollment to change plans by calling CES at "
        "1-877-912-8880.",
        covered=r"\b60\b",
    ),
    HeadsUpRule(
        key="condition_program",
        event=EventKind.CONDITION,
        text="There are free programs for diabetes, asthma and heart disease. Call Member Services "
        "at 1-866-329-4701 (TTY: 711) to join.",
        page=39,
        quote="please call Aetna Better Health of Illinois so we can enroll you in our disease or "
        "health management programs. These programs are free to our members.",
        covered=r"(asthma|diabetes|heart disease|management) programs?",
    ),
    HeadsUpRule(
        key="care_coordinator",
        event=EventKind.CONDITION,
        text="You can ask for a care coordinator to help manage your care. "
        "Call Member Services at 1-866-329-4701 (TTY: 711).",
        page=38,
        quote="you can work with a care coordinator to help manage your health care needs",
        covered=r"care coordinator",
    ),
    HeadsUpRule(
        key="otc_allowance",
        event=EventKind.COST_WORRY,
        text="Your household gets $25 a month to spend on over-the-counter health items.",
        page=33,
        quote="a monthly allowance of $25 per household to spend on Over-the-Counter (OTC) health "
        "care products",
        covered=r"\$25",
    ),
    HeadsUpRule(
        key="free_phone",
        event=EventKind.COST_WORRY,
        text=f"You may be able to get free monthly calls, text and data. {CALL} to ask if you "
        "qualify.",
        page=37,
        quote="You may qualify for Assurance Wireless Lifeline service if you are on certain "
        "public assistance programs, like Medicaid",
        covered=r"lifeline|assurance wireless",
    ),
    HeadsUpRule(
        key="rewards",
        event=EventKind.COST_WORRY,
        text="You can earn rewards for healthy activities such as wellness exams, immunizations "
        "and cancer screenings.",
        page=36,
        quote="a program that lets you earn rewards for completing healthy activities",
        covered=r"rewards",
    ),
)
KEYS = frozenset(rule.key for rule in RULES)

# Said instead when the member gave a real date. {date} is filled in by the page.
RIDE_BY = (
    "If you need a free ride, call Member Services at 1-866-329-4701 (TTY: 711) by {date}. Rides "
    "need 2 business days' notice. Holidays aren't counted here, so call earlier if one falls in "
    "between."
)
RIDE_TODAY = (
    "If you need a free ride, today is the last day to book it. Call Member Services at "
    "1-866-329-4701 (TTY: 711)."
)
RIDE_LATE = (
    "Free rides need 2 business days' notice, and that day was {date}. If you need one, call "
    "Member Services now at 1-866-329-4701 (TTY: 711) to ask what is possible."
)
BABY_BY = (
    "Add your baby to your medical card by {date}, which is 45 days after birth. Bills can't be "
    "paid until then. Ask the hospital, or call 1-800-843-6154 (TTY: 1-800-447-6404)."
)
BABY_LATE = (
    "The 45 days to add your baby to your medical card ended on {date}. If you haven't done it, "
    "call 1-800-843-6154 (TTY: 1-800-447-6404) now."
)
BABY_TITLE = "Add your baby to your medical card"


class HeadsUp(BaseModel):
    """A heads-up, ready to show."""

    key: str
    text: str  # may hold {date}, which the page writes in the member's language
    page: int
    quote: str
    step: DatedStep | None = None  # its date, if the member gave one to count from


def _real_date(event: MemberEvent) -> date | None:
    """The date in the event, only if the member stated it and it exists."""
    try:
        return date.fromisoformat(event.date or "") if event.date_is_stated else None
    except ValueError:
        return None


def _with_date(rule: HeadsUpRule, day: date, today: date) -> tuple[str, DatedStep | None]:
    """The heads-up's words and date, counted from the day the member gave."""
    if rule.key == "ride" and today <= day <= today + timedelta(days=2 * 365):
        ride = dated(RIDE, day, today)
        return {"open": RIDE_BY, "today": RIDE_TODAY, "passed": RIDE_LATE}[ride.status], ride
    if rule.key == "add_baby" and today - timedelta(days=365) <= day <= today:
        due = day + timedelta(days=45)
        baby = DatedStep(
            key=rule.key,
            title=BABY_TITLE,
            due=due,
            days_left=(due - today).days,
            status=status_of(due, today),
            page=rule.page,
            quote=rule.quote,
        )
        return BABY_LATE if baby.status == "passed" else BABY_BY, baby
    return rule.text, None


def _covers(rule: HeadsUpRule, answer: str, quotes: list[str]) -> bool:
    """Does the answer, or a quote under it, already say this?"""
    ours, theirs = normalize(rule.quote), [normalize(q) for q in quotes]
    if any(q in ours or ours in q for q in theirs if len(q) > 20):
        return True
    return bool(re.search(rule.covered, normalize(" ".join([answer, *quotes])), re.I))


def choose(
    event: MemberEvent | None, answer: str, quotes: list[str], shown: Collection[str], today: date
) -> HeadsUp | None:
    """The first heads-up that fits, is new to this conversation, and adds something."""
    if event is None:
        return None
    for rule in RULES:
        if rule.event != event.kind or rule.key in shown:
            continue
        if rule.ages and event.child_age not in rule.ages:
            continue
        if _covers(rule, answer, quotes):
            continue
        day = _real_date(event)
        text, dated_step = _with_date(rule, day, today) if day else (rule.text, None)
        return HeadsUp(key=rule.key, text=text, page=rule.page, quote=rule.quote, step=dated_step)
    return None

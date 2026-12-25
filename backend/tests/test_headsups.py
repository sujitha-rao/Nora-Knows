"""Heads-ups and appointment dates: chosen and worked out by code, from checked sentences."""

from datetime import date

import pytest
from nora import appointments
from nora.answers.engine import AnswerEngine
from nora.answers.schemas import Turn
from nora.appointments import AppointmentError, before, plan
from nora.dates import is_stated
from nora.headsups import BABY_LATE, RIDE_BY, RIDE_LATE, RIDE_TODAY, RULES, MemberEvent, choose

from tests.conftest import draft

TODAY = date(2026, 12, 24)  # a Thursday


def event(kind, day=None, stated=True, age=None) -> MemberEvent:
    """What the model reports about the member."""
    return MemberEvent(kind=kind, date=day, date_is_stated=stated, child_age=age)


def pick(reported, answer="", quotes=(), shown=()):
    """The heads-up for an event, on a fixed day."""
    return choose(reported, answer, list(quotes), shown, TODAY)


@pytest.mark.parametrize("rule", [*RULES, *appointments.RULES], ids=lambda r: f"{r.key}-{r.page}")
def test_every_sentence_is_in_the_handbook(rule, real_handbook):
    """Fails if a new edition changes something Nora says without being asked."""
    assert real_handbook.find_quote(rule.quote, near=rule.page).printed_page == rule.page


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.key)
def test_every_number_said_is_on_its_page(rule, real_handbook):
    """A phone number, an amount or a time limit must come from the page that is shown."""
    import re

    # Member Services' number and TTY are on page 1. The rest must be beside the quote.
    near = [p.text for p in real_handbook.pages if p.printed_page in (1, rule.page, rule.page + 1)]
    text = " ".join(near)
    numbers = {"0": "zero", "2": "two", "3": "three", "12": "twelve"}
    for number in re.findall(r"\$?\d[\d-]*\d|\d", rule.text):
        assert number in text or numbers.get(number, "?") in text.lower(), number


def test_benefits_with_conditions_are_never_promised():
    """ "Eligible members" and "may qualify" have to reach the member."""
    for rule in RULES:
        if "ligible" in rule.quote or "may qualify" in rule.quote:
            assert "may be able to get" in rule.text and "1-866-329-4701" in rule.text, rule.key


@pytest.mark.parametrize(
    ("day", "text", "due"),
    [
        ("2027-01-12", RIDE_BY, date(2027, 1, 8)),  # Tuesday, so back over a weekend
        ("2026-12-28", RIDE_TODAY, TODAY),
        ("2026-12-25", RIDE_LATE, date(2026, 12, 23)),
    ],
)
def test_a_ride_counts_back_in_business_days(day, text, due):
    """The page writes the date in the member's language, so the words only hold a place for it."""
    found = pick(event("appointment", day))
    assert (found.key, found.text, found.step.due) == ("ride", text, due)


def test_only_a_stated_date_is_counted_from():
    """ "Next Tuesday" could be off by a week, so then only the rule is given."""
    found = pick(event("appointment", "2026-12-29", stated=False))
    assert found.key == "ride" and found.step is None and "{date}" not in found.text
    assert pick(event("appointment", "2026-02-30")).step is None
    assert pick(event("appointment", "2020-01-01")).step is None


def test_a_new_baby_counts_45_days():
    """Late is said as late."""
    assert pick(event("new_baby", "2026-12-20")).step.due == date(2027, 2, 3)
    assert pick(event("new_baby", "2026-10-01")).text == BABY_LATE


def test_nothing_is_said_twice():
    """Not in one conversation, and not if the answer or its quote already says it."""
    baby = event("new_baby")
    assert pick(baby).key == "add_baby"
    assert pick(baby, shown=["add_baby"]).key == "baby_checkups"
    assert pick(baby, answer="Do it within 45 days.").key == "baby_checkups"
    quote = "add your baby to your medical card within 45 days of birth"
    assert pick(baby, quotes=[quote]).key == "baby_checkups"
    assert pick(baby, shown=[rule.key for rule in RULES]) is None


@pytest.mark.parametrize(
    ("age", "key"), [(0, "toddler_checkups"), (3, "child_checkups"), (20, "child_checkups")]
)
def test_checkups_depend_on_age(age, key):
    """A 20-year-old and a baby have different rules."""
    assert pick(event("child", age=age)).key == key


def test_no_age_or_a_grown_up_child_gets_nothing():
    """Guessing an age could give the wrong rule."""
    assert pick(event("child")) is None and pick(event("child", age=21)) is None
    assert pick(None) is None


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2027, 1, 12), date(2027, 1, 8)),  # Tuesday to Friday
        (date(2027, 1, 11), date(2027, 1, 7)),  # Monday to Thursday
        (date(2027, 1, 15), date(2027, 1, 13)),  # Friday to Wednesday
        (date(2027, 1, 16), date(2027, 1, 14)),  # Saturday to Thursday
        (date(2027, 1, 17), date(2027, 1, 14)),  # Sunday to Thursday
        (date(2028, 3, 1), date(2028, 2, 28)),  # over a leap day
    ],
)
def test_two_business_days_before(day, expected):
    """Weekends never count."""
    assert before(day, 2, business_days=True) == expected


def test_an_appointment_plan():
    """Soonest first, with what has passed marked."""
    card = plan(date(2026, 12, 25), TODAY)
    assert [(s.key, s.due.day, s.status) for s in card.steps] == [
        ("ride", 23, "passed"),
        ("cancel", 24, "today"),
        ("appointment", 25, "open"),
    ]
    assert "holidays" in card.steps[0].note
    words = appointments.plan_in_words(card)
    assert "PASSED on Wednesday, December 23, 2026" in words and "TODAY is the last day" in words
    for wrong in (date(2026, 12, 23), date(2029, 1, 1)):
        with pytest.raises(AppointmentError):
            plan(wrong, TODAY)


@pytest.mark.parametrize(
    ("words", "claimed", "expected"),
    [
        ("It is on January 12", True, True),
        ("It is on January 12", False, True),  # code can see it, whatever the model says
        ("on 1/12/2027", True, True),
        ("on the 12th of January", True, True),
        ("It is on January 13", True, False),
        ("next Tuesday", True, False),
        ("in two weeks", True, False),
        ("el 12 de enero", True, True),  # another language, so the model is believed
        ("el 12 de enero", False, False),
        ("一月十二日", True, True),
        ("January twelfth", True, True),
        ("My husband was denied too", True, False),  # no date at all, whatever the model says
    ],
)
def test_what_counts_as_a_stated_date(words, claimed, expected):
    """A date the member never gave must not turn into a due date."""
    assert is_stated(date(2027, 1, 12), words, claimed) == expected


@pytest.fixture
def engine(fake_openai, small_handbook, settings, monkeypatch):
    """The answer engine on a fixed day."""
    monkeypatch.setattr("nora.answers.engine.today_in", lambda _: TODAY)
    return AnswerEngine(fake_openai, small_handbook, settings)


VISIT = {"kind": "appointment", "date": "2027-01-12", "date_is_stated": True}
SHORT = {"answer": "You get a $25 monthly allowance.",
         "citations": [{"page": 1, "quote": "You get a $25 monthly allowance"}]}  # fmt: skip


async def test_an_answer_carries_one_heads_up_without_another_call(engine, fake_openai):
    """The model only reports. Code picks, and nothing more is paid for."""
    fake_openai.queue = [draft(**SHORT, event=VISIT)]
    answer = await engine.ask("I see my doctor on January 12. My allowance?", [])
    assert answer.heads_up.key == "ride" and answer.heads_up.step.due == date(2027, 1, 8)
    assert len(fake_openai.requests) == 1


async def test_the_models_claim_about_a_date_is_checked(engine, fake_openai):
    """The member said Tuesday, so the date is the model's own guess."""
    fake_openai.queue = [draft(**SHORT, event=VISIT)]
    answer = await engine.ask("I see my doctor on Tuesday. My allowance?", [])
    assert answer.heads_up.step is None


async def test_a_date_from_earlier_still_counts(engine, fake_openai):
    """The member should not have to repeat it."""
    fake_openai.queue = [draft(**SHORT, event=VISIT)]
    before = [Turn(role="user", text="My appointment is January 12")]
    assert (await engine.ask("My allowance?", before)).heads_up.step


async def test_heads_ups_already_shown_are_skipped(engine, fake_openai):
    """The page says which."""
    fake_openai.queue = [draft(**SHORT, event=VISIT)]
    answer = await engine.ask("January 12?", [], shown=["ride", "bring_cards"])
    assert answer.heads_up is None


@pytest.mark.parametrize(
    ("question", "changes"),
    [
        ("I'm bleeding", {"status": "emergency", "answer": "Call 911 now."}),
        ("Hello", {"status": "chat", "answer": "Hello!", "citations": []}),
        ("I want to die. My ride?", SHORT),
        ("My allowance?", {"answer": "Call 1-900-555-9999."}),  # withheld
    ],
)
async def test_no_heads_up_at_the_wrong_time(engine, fake_openai, question, changes):
    """Not in danger, not in small talk, and not under an answer that was withheld."""
    fake_openai.queue = [draft(**{**changes, "event": VISIT})] * 2
    assert (await engine.ask(question, [])).heads_up is None

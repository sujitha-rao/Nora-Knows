"""The six deadline rules, their edge cases, and their source sentences."""

from datetime import date

import pytest
from nora.deadlines import RULES, DeadlineError, LetterType, calculate

TODAY = date(2026, 12, 23)


def due(card):
    """Each rule on the card with its due date."""
    return {d.key: d.due for d in card.deadlines}


def test_denial_letter():
    """A denial starts the 10-day and 60-day clocks."""
    card = calculate(LetterType.DENIAL, date(2026, 12, 15), TODAY)
    assert due(card) == {
        "appeal_keep_services": date(2026, 12, 25),
        "appeal": date(2027, 2, 13),
    }
    assert [d.days_left for d in card.deadlines] == [2, 52]
    assert card.deadlines[1].falls_on_weekend


def test_appeal_decision_never_shows_the_60_day_appeal():
    """An appeal that is already decided has different next steps."""
    card = calculate(LetterType.APPEAL_DECISION, date(2026, 12, 1), TODAY)
    assert due(card) == {
        "hearing_keep_services": date(2026, 12, 11),
        "external_review": date(2026, 12, 31),
        "hearing": date(2027, 3, 31),
    }
    assert card.deadlines[0].status == "passed"


def test_waiver_services_have_no_external_review():
    """The handbook rules this out for waiver services."""
    card = calculate(LetterType.APPEAL_DECISION, date(2026, 12, 1), TODAY, waiver_services=True)
    assert "external_review" not in due(card)


def test_last_day_counts_as_today_and_leap_years_work():
    """The due date itself is not late, and February 29 is counted."""
    assert calculate(LetterType.DENIAL, date(2026, 12, 13), TODAY).deadlines[0].status == "today"
    leap = calculate(LetterType.DENIAL, date(2028, 2, 20), date(2028, 2, 21))
    assert leap.deadlines[0].due == date(2028, 3, 1)


def test_a_missed_hearing_counts_from_the_day_the_notice_came():
    """Without that day there are no due dates, rather than wrong ones."""
    card = calculate(LetterType.HEARING_DISMISSAL, None, TODAY)
    assert card.deadlines == [] and card.counted_from == "received"
    card = calculate(LetterType.HEARING_DISMISSAL, date(2026, 12, 16), TODAY)
    assert due(card) == {"reschedule_hearing": date(2026, 12, 26)}


def test_the_card_remembers_a_waiver():
    """The page sends it back when the date is corrected."""
    kind = LetterType.APPEAL_DECISION
    assert calculate(kind, date(2026, 12, 1), TODAY, waiver_services=True).waiver_services


@pytest.mark.parametrize("bad", [date(2026, 12, 24), date(2019, 1, 1)])
def test_unlikely_dates_are_refused(bad):
    """Dates in the future or years ago are probably mistakes."""
    with pytest.raises(DeadlineError):
        calculate(LetterType.DENIAL, bad, TODAY)


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.key)
def test_every_rule_matches_the_handbook(rule, real_handbook):
    """Fails if a new edition changes a rule we depend on."""
    assert real_handbook.find_quote(rule.quote, near=rule.page).printed_page == rule.page
    assert f"({rule.days})" in rule.quote

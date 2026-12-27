"""Answers: checking quotes, retrying, withholding, and adding dates."""

from datetime import date

import httpx2
import openai
import pytest
from nora.answers.engine import ASK_DATE, AnswerEngine
from nora.answers.prompts import about_letter
from nora.answers.schemas import Language, MemberLetter, Passage, Turn
from nora.answers.verify import Known, check, unsupported_details, without_markers
from nora.handbook.models import Handbook, Page
from nora.openai_client import AssistantError

from tests.conftest import draft


@pytest.fixture
def engine(fake_openai, small_handbook, settings):
    """The answer engine with a stand-in for OpenAI."""
    return AnswerEngine(fake_openai, small_handbook, settings)


async def test_good_answer_is_verified_with_its_page(engine, fake_openai):
    """A quote that is in the handbook is accepted the first time."""
    fake_openai.queue = [draft()]
    answer = await engine.ask("How do I get a ride?", [])
    assert answer.verified
    assert (answer.citations[0].page, answer.citations[0].pdf_page) == (1, 2)


async def test_wrong_page_number_is_corrected(engine, fake_openai):
    """The page shown is where the quote really is, not where the model said."""
    fake_openai.queue = [draft(citations=[{"page": 2, "quote": "You get a $25 monthly allowance"}])]
    assert (await engine.ask("Allowance?", [])).citations[0].page == 1


async def test_invented_quote_is_retried_then_accepted(engine, fake_openai):
    """The model gets one chance to replace a quote we cannot find."""
    fake_openai.queue = [draft(citations=[{"page": 1, "quote": "Rides are always free"}]), draft()]
    answer = await engine.ask("Ride?", [])
    assert answer.verified and len(fake_openai.requests) == 2
    assert "Rides are always free" in fake_openai.requests[1]["input"][-1]["content"]


async def test_answer_that_fails_twice_is_withheld(engine, fake_openai):
    """Better no answer than one we cannot back up."""
    bad = draft(answer="Call 1-800-999-9999.")
    fake_openai.queue = [bad, bad]
    answer = await engine.ask("Ride?", [])
    assert not answer.verified
    assert "999-9999" not in answer.answer


async def test_emergency_advice_is_never_withheld(engine, fake_openai):
    """Advice to call 911 must appear even when a quote fails."""
    urgent = draft(
        status="emergency", answer="Call 911 now.", citations=[{"page": 1, "quote": "x"}]
    )
    fake_openai.queue = [urgent, urgent]
    assert (await engine.ask("chest pain", [])).answer == "Call 911 now."


async def test_code_adds_the_dates(engine, fake_openai):
    """The model reports the letter date, and our code works out what is due."""
    letter = {
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-01-02",
        "waiver_services": False,
    }
    fake_openai.queue = [draft(letter=letter)] * 2  # both dates have passed, so it is reworded
    card = (await engine.ask("My letter is dated January 2, 2026", [])).deadlines
    assert [str(d.due) for d in card.deadlines] == ["2026-01-12", "2026-03-03"]


async def test_impossible_letter_date_asks_again(engine, fake_openai):
    """A date in the future is questioned, not calculated from."""
    letter = {
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-02-31",
        "waiver_services": False,
    }
    fake_openai.queue = [draft(letter=letter)]
    answer = await engine.ask("February 31", [])
    assert answer.status == "needs_detail" and answer.deadlines is None


async def test_handbook_comes_first_and_nothing_is_stored(engine, fake_openai):
    """This order lets OpenAI reuse its cache, and store=False protects privacy."""
    fake_openai.queue = [draft(), draft()]
    await engine.ask("One?", [])
    await engine.ask("Two?", [])
    first, second = fake_openai.requests
    assert first["input"][0] == second["input"][0]  # the same prefix, so the cache is reused
    assert "Rides" in first["input"][0]["content"][0]["text"]
    assert first["store"] is False


async def test_openai_failure_becomes_a_plain_message(engine, fake_openai):
    """Members never see a technical error."""
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    fake_openai.queue = [
        openai.AuthenticationError(
            "bad key sk-secret", response=httpx2.Response(401, request=request), body=None
        )
    ]
    with pytest.raises(AssistantError) as caught:
        await engine.ask("Ride?", [])
    assert "sk-secret" not in str(caught.value) and caught.value.status == 503


def test_details_missing_from_the_handbook_are_found(small_handbook):
    """Invented phone numbers, amounts and emails are caught."""
    text = "Call (800) 555-0100 or 1-800-555-0199 about $25 or $40, or email a@b.com"
    assert unsupported_details(text, small_handbook) == ["1-800-555-0199", "$40", "a@b.com"]


async def test_highlighted_words_reach_the_model(engine, fake_openai):
    """The model is told what "this" means, and on which page."""
    fake_openai.queue = [draft()]
    await engine.ask("What does this mean?", [], Passage(page=34, text="Curb-to-curb service"))
    sent = fake_openai.requests[0]["input"][-1]["content"]
    assert 'on="page 34"' in sent and "Curb-to-curb service" in sent
    assert sent.endswith("What does this mean?")


async def test_a_chosen_language_is_passed_on_without_breaking_the_cache(engine, fake_openai):
    """The language goes after the handbook, because the cached start must never change."""
    fake_openai.queue = [draft(language="pl"), draft()]
    answer = await engine.ask("Rides?", [], language=Language.POLISH)
    await engine.ask("Rides?", [])
    chosen, automatic = (r["input"] for r in fake_openai.requests)
    assert answer.language == "pl"
    assert any("in Polish" in str(m["content"]) for m in chosen[1:])
    assert not any("Polish" in str(m["content"]) for m in automatic[1:])
    assert chosen[0] == automatic[0]


DENIAL = "adverse_benefit_determination"


async def test_a_passed_deadline_goes_back_to_the_model(engine, fake_openai):
    """The first draft can't know the due date, so it might call a late appeal open."""
    letter = {"letter_type": DENIAL, "letter_date": "2026-10-10", "waiver_services": False}
    late = "No. The 60 days ended Wednesday, December 9, 2026 [1]."
    fake_openai.queue = [
        draft(answer="Yes, you can appeal [1].", letter=letter),
        draft(answer=late, letter=letter),
    ]
    answer = await engine.ask("My denial is dated October 10. Can I still appeal?", [])
    assert answer.answer == "No. The 60 days ended Wednesday, December 9, 2026[1]."
    assert "PASSED on Wednesday, December 9" in fake_openai.requests[1]["input"][-1]["content"]


async def test_a_known_letter_is_told_up_front_and_needs_no_second_call(engine, fake_openai):
    """The date the member corrected on the card is the one that counts."""
    letter = MemberLetter(letter_type=DENIAL, letter_date="2026-10-10", reading="Therapy stopped.")
    facts = {"letter_type": DENIAL, "letter_date": "2026-10-10", "waiver_services": False}
    fake_openai.queue = [draft(letter=facts)]
    old = [Turn(role="user", text="My letter is dated September 1")]
    answer = await engine.ask("So can I appeal?", old, letter=letter)
    told = fake_openai.requests[0]["input"][-1]["content"]
    assert "October 10, 2026" in told and "PASSED" in told and "Therapy stopped." in told
    assert len(fake_openai.requests) == 1 and str(answer.deadlines.letter_date) == "2026-10-10"


async def test_a_vague_date_is_asked_about_not_guessed(engine, fake_openai):
    """A word like "last Tuesday" could be a week off, and so would every due date."""
    letter = {
        "letter_type": DENIAL,
        "letter_date": "2026-12-22",
        "date_is_stated": False,
        "waiver_services": False,
    }
    fake_openai.queue = [draft(letter=letter, language="es")]
    answer = await engine.ask("My letter dated last Tuesday", [])
    assert (answer.status, answer.answer, answer.language) == ("needs_detail", ASK_DATE, "es")
    assert answer.deadlines is None


async def test_a_won_appeal_starts_no_deadlines(engine, fake_openai):
    """There is nothing left to fight."""
    kind = "appeal_decision_notice"
    letter = MemberLetter(letter_type=kind, letter_date="2026-12-01", favorable=True)
    facts = {"letter_type": kind, "letter_date": "2026-12-01", "waiver_services": False}
    fake_openai.queue = [draft(letter=facts)]
    answer = await engine.ask("What now?", [], letter=letter)
    assert answer.deadlines is None
    assert "in the member's favor" in fake_openai.requests[0]["input"][-1]["content"]


async def test_a_waiver_is_remembered(engine, fake_openai):
    """Outside review is closed to waiver services, whatever the next question mentions."""
    kind = "appeal_decision_notice"
    letter = MemberLetter(letter_type=kind, letter_date="2026-12-20", waiver_services=True)
    facts = {"letter_type": kind, "letter_date": "2026-12-22", "waiver_services": False}
    fake_openai.queue = [draft(letter=facts)] * 2
    card = (await engine.ask("It says December 22", [], letter=letter)).deadlines
    assert card.waiver_services and "external_review" not in [d.key for d in card.deadlines]


async def test_an_answer_can_come_from_the_letter_itself(engine, fake_openai):
    """A renewal letter isn't in the handbook, but Nora has just read it."""
    reply = draft(status="from_letter", answer="Reply by January 31.", citations=[])
    fake_openai.queue = [reply]
    letter = MemberLetter(reading="Medicaid renewal. Return the form by January 31, 2027.")
    answer = await engine.ask("What do I need to do?", [], letter=letter)
    assert answer.verified and answer.status == "from_letter"
    # Without a letter the same reply has nothing behind it.
    fake_openai.queue = [reply, reply]
    assert not (await engine.ask("What do I need to do?", [])).verified


async def test_a_greeting_needs_no_quote_but_cannot_hide_facts(engine, fake_openai):
    """Thanks once came with unrelated quotes. The way round that must stay narrow."""
    fake_openai.queue = [draft(status="chat", answer="You're welcome!")]
    answer = await engine.ask("thank you!", [])
    assert answer.verified and answer.citations == [] and answer.answer == "You're welcome!"
    long = draft(status="chat", answer="word " * 60, citations=[])
    fake_openai.queue = [long, long]
    assert not (await engine.ask("hi", [])).verified


@pytest.mark.parametrize(
    ("answer", "accepted"),
    [
        ("$200 minus $25 leaves $175.", True),
        ("Your share is $120.", False),  # not a sum of what was typed and quoted
        ("You pay $200.", True),
    ],
)
def test_only_sums_that_code_can_confirm_are_allowed(small_handbook, answer, accepted):
    """Member's number and quoted allowance only, so the model can't make up a total."""
    cited = [{"page": 1, "quote": "You get a $25 monthly allowance"}]
    known = Known(member="It costs $200")
    problems = check(draft(answer=answer, citations=cited), small_handbook, known)[2]
    assert (problems == []) is accepted


def test_dates_need_something_behind_them(small_handbook):
    """The model may repeat a date it was given, never one it worked out."""
    known = Known(member="dated 12/5", dates="Wednesday, December 9, 2026")
    text = "From December 5 to December 9, not January 4. You may 30 times."
    assert unsupported_details(text, small_handbook, known) == ["January 4"]


def test_markers_follow_reading_order_and_point_at_real_quotes(small_handbook):
    """The numbers on screen must match the quotes, even after one is dropped or repeated."""
    ride, allowance = "at least two business days", "You get a $25 monthly allowance"
    cited = [{"page": 1, "quote": q} for q in (ride, allowance, ride, "Apply for a new medical")]
    text = "You get $25 [2]. Call first [1, 3]. Nothing here [9]."
    answer, citations, _ = check(draft(answer=text, citations=cited), small_handbook)
    assert answer == "You get $25[1]. Call first[2]. Nothing here.[3]"
    # Each quote also runs on to the end of its sentence.
    starts = [allowance, ride, "Apply for a new medical card within 45 days"]
    assert all(c.quote.startswith(s) for c, s in zip(citations, starts, strict=True))
    assert without_markers(answer) == "You get $25. Call first. Nothing here."


async def test_a_quote_that_is_far_too_long_is_shortened(engine, fake_openai, small_handbook):
    """One ran to 25 lines and buried the answer."""
    page = small_handbook.pages[1]
    wordy = Page(**{**page.model_dump(), "text": page.text + " rides are covered." * 40})
    engine._handbook = Handbook(title="", sha256="", pages=[wordy])
    long = draft(citations=[{"page": 1, "quote": "rides are covered. " * 30}])
    fake_openai.queue = [long, long]
    answer = await engine.ask("Ride?", [])
    assert len(fake_openai.requests) == 2 and answer.verified
    assert len(answer.citations[0].quote.split()) <= 45


async def test_a_letter_known_only_by_its_date_needs_no_second_draft(engine, fake_openai):
    """The page can know a letter's date without its words. The rewrite once lost the due date."""
    letter = MemberLetter(letter_type=DENIAL, letter_date=date(2026, 12, 1))
    fake_openai.queue = [draft(status="from_letter", answer="Call two business days ahead [1].")]
    answer = await engine.ask("What can I do?", [], letter=letter)
    assert answer.verified and answer.status == "answered" and len(fake_openai.requests) == 1


async def test_the_date_of_an_approval_letter_is_known(engine, fake_openai):
    """An approval starts no deadline, so its own date was once taken for an invented one."""
    letter = MemberLetter(
        letter_type="appeal_decision_notice",
        letter_date=date(2026, 12, 10),
        favorable=True,
        reading="Your knee brace is now approved.",
    )
    words = "Your knee brace was approved. Check your letter of December 10, 2026."
    fake_openai.queue = [draft(status="from_letter", answer=words, citations=[])]
    answer = await engine.ask("What can I do now?", [], letter=letter)
    assert answer.verified and "December 10" in answer.answer and len(fake_openai.requests) == 1


def test_chart_rows_match_the_ages_in_the_answer(real_handbook):
    """Only a row the conversation is about may be marked, and never a guess."""

    def rows(ages, answer, member=""):
        """The ages of the rows that get marked."""
        quote = "Vision screening: at ages 3, 4, 5, 6, 8, 10, 12 and 15."
        reply = draft(answer=answer, citations=[{"page": 24, "quote": quote, "ages": ages}])
        cited = check(reply, real_handbook, Known(member=member))[1][0]
        assert cited.from_chart and cited.page == 24
        return [r.age for r in cited.rows]

    assert rows([15], "Your 15-year-old needs a vision screening.") == [15]
    assert rows([12, 15], "At 12 and 15.") == [12, 15]
    assert rows([], "Vision screening is on the chart.") == []
    assert rows([40, 9], "Your child needs it.") == []  # no such row, and nobody said 9


async def test_a_reply_that_never_comes_is_given_up(small_handbook, settings, fake_openai):
    """A stuck call once kept a member waiting for three minutes."""
    import asyncio

    async def stuck(**_):
        """A call that never answers in time."""
        await asyncio.sleep(60)

    fake_openai.responses.parse = stuck
    quick = settings.model_copy(update={"openai_timeout_s": 0.05})
    with pytest.raises(AssistantError, match="too long") as caught:
        await AnswerEngine(fake_openai, small_handbook, quick).ask("Ride?", [])
    assert caught.value.status == 504


async def test_a_reply_that_was_cut_short_is_explained(engine, fake_openai):
    """OpenAI can stop part-way, which leaves broken data."""
    from nora.answers.schemas import ModelAnswer
    from pydantic import ValidationError

    try:
        ModelAnswer.model_validate_json('{"status": "answ')
    except ValidationError as error:
        fake_openai.queue = [error]
    with pytest.raises(AssistantError, match="cut short"):
        await engine.ask("Everything about rides?", [])


async def test_the_covers_are_part_of_what_the_model_reads(real_handbook, settings, fake_openai):
    """The year is printed only on the cover."""
    engine = AnswerEngine(fake_openai, real_handbook, settings)
    quote = "2026 Member Handbook for HealthChoice Illinois"
    fake_openai.queue = [draft(answer="2026 [1].", citations=[{"page": 0, "quote": quote}])]
    answer = await engine.ask("What year is this handbook for?", [])
    assert quote in fake_openai.requests[0]["input"][0]["content"][0]["text"]
    assert (answer.citations[0].page, answer.citations[0].pdf_page) == (None, 1)


async def test_the_last_day_goes_back_to_the_model(engine, fake_openai, monkeypatch):
    """The first draft can't know that a deadline is today, so it is written again."""
    monkeypatch.setattr("nora.answers.engine.today_in", lambda _: date(2026, 12, 23))
    facts = {
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-12-13",
        "waiver_services": False,
    }
    fake_openai.queue = [draft(letter=facts), draft(letter=facts)]
    answer = await engine.ask("Denied December 13. Can I keep my services?", [])
    assert "TODAY" in fake_openai.requests[1]["input"][-1]["content"]
    assert answer.deadlines.deadlines[0].status == "today"


async def test_a_relatives_letter_stays_apart(engine, fake_openai):
    """His letter must not take over her waiver or her win, and the page must know whose it is."""
    mine = MemberLetter(
        letter_type="adverse_benefit_determination", letter_date="2026-12-14", favorable=True
    )
    facts = {
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-10-01",
        "waiver_services": False,
        "someone_else": True,
    }
    fake_openai.queue = [draft(letter=facts), draft(letter=facts)]
    answer = await engine.ask("My husband's is dated October 1. When is his due?", [], letter=mine)
    assert answer.about_someone_else
    assert str(answer.deadlines.letter_date) == "2026-10-01"


@pytest.mark.parametrize(
    ("asked", "answer", "accepted"),
    [
        ("I have three kids in diapers", "3 x $45 is $135 a month.", True),
        ("How much is that in a whole year?", "12 x $45 is $540 a year.", True),
        ("I have twins. How much a year?", "2 x $45 x 12 is $1,080.", True),
        ("I have two kids", "That is $135 a month.", False),
        ("I was born in 1990", "That is $89,550.", False),
    ],
)
def test_only_totals_from_a_quoted_amount_are_allowed(small_handbook, asked, answer, accepted):
    """The count must be the member's own, or the twelve months of a year."""
    found = unsupported_details(answer, small_handbook, Known(member=asked), ["up to $45 a month"])
    # $45 itself is not in the small handbook, so leave it out.
    assert (not [d for d in found if d != "$45"]) == accepted


@pytest.mark.parametrize(
    ("asked", "answer", "accepted"),
    [
        ("I have three kids and each needs $120 glasses", "3 x $20 is $60 in all.", True),
        ("Three kids, 120 dollar glasses each", "$360 minus $300 is $60.", True),
        ("My twins picked $150 frames", "2 x $50 is $100. That is 100 dollars.", True),
        ("One pair is $110 and the other $150", "$10 plus $50 is $60 in all.", True),
        ("Me and my 2 kids each want $120 glasses", "3 x $20 is $60 in all.", True),
        ("Mis 3 hijos necesitan lentes de $120", "Pagarías 60 dólares en total.", True),
        # A wrong sum is refused however it is written.
        ("I have three kids and each needs $120 glasses", "You pay $80 in all.", False),
        ("I have three kids and each needs $120 glasses", "You pay 80 dollars in all.", False),
        ("One pair is $110 and the other $150", "You pay $70 in all.", False),
    ],
)
def test_a_total_after_an_allowance_is_worked_out_by_code(small_handbook, asked, answer, accepted):
    """Three kids' $120 glasses were refused, or slipped past the check as "60 dollars"."""
    quote = "Use a $100 allowance toward eyeglasses"
    found = unsupported_details(answer, small_handbook, Known(member=asked), [quote])
    assert (found == []) == accepted


def test_two_quoted_amounts_are_added_only_for_a_pdf(small_handbook):
    """Rent and a late fee add up. The handbook's allowances are for glasses or contacts."""
    quotes = ["The rent is $950 a month", "A late fee of $35 is added"]
    own = Known(add_quoted=True)
    assert unsupported_details("You owe $985.", small_handbook, own, quotes) == []
    assert unsupported_details("You owe $1,020.", small_handbook, own, quotes) == ["$1,020"]
    assert unsupported_details("You owe $985.", small_handbook, Known(), quotes) == ["$985"]


def test_a_typed_date_still_needs_a_quote():
    """With no photo read, the model must quote the handbook, or its first draft always fails."""
    typed = MemberLetter(letter_type=DENIAL, letter_date=date(2026, 12, 1))
    assert "from_letter can't be used" in about_letter(typed, None)
    read = typed.model_copy(update={"reading": "Therapy stopped."})
    assert "from_letter can't be used" not in about_letter(read, None)

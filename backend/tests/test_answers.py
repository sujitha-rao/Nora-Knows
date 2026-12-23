import httpx2
import openai
import pytest
from nora.answers.engine import AnswerEngine
from nora.answers.verify import unsupported_details
from nora.openai_client import AssistantError

from tests.conftest import draft


@pytest.fixture
def engine(fake_openai, small_handbook, settings):
    return AnswerEngine(fake_openai, small_handbook, settings)


async def test_good_answer_is_verified_with_its_page(engine, fake_openai):
    fake_openai.queue = [draft()]
    answer = await engine.ask("How do I get a ride?", [])
    assert answer.verified
    assert (answer.citations[0].page, answer.citations[0].pdf_page) == (1, 2)


async def test_wrong_page_number_is_corrected(engine, fake_openai):
    fake_openai.queue = [draft(citations=[{"page": 2, "quote": "You get a $25 monthly allowance"}])]
    assert (await engine.ask("Allowance?", [])).citations[0].page == 1


async def test_invented_quote_is_retried_then_accepted(engine, fake_openai):
    fake_openai.queue = [draft(citations=[{"page": 1, "quote": "Rides are always free"}]), draft()]
    answer = await engine.ask("Ride?", [])
    assert answer.verified and len(fake_openai.requests) == 2
    assert "Rides are always free" in fake_openai.requests[1]["input"][-1]["content"]


async def test_answer_that_fails_twice_is_withheld(engine, fake_openai):
    bad = draft(answer="Call 1-800-999-9999.")
    fake_openai.queue = [bad, bad]
    answer = await engine.ask("Ride?", [])
    assert not answer.verified
    assert "999-9999" not in answer.answer


async def test_emergency_advice_is_never_withheld(engine, fake_openai):
    urgent = draft(
        status="emergency", answer="Call 911 now.", citations=[{"page": 1, "quote": "x"}]
    )
    fake_openai.queue = [urgent, urgent]
    assert (await engine.ask("chest pain", [])).answer == "Call 911 now."


async def test_code_adds_the_dates(engine, fake_openai):
    letter = {
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-01-02",
        "waiver_services": False,
    }
    fake_openai.queue = [draft(letter=letter)]
    card = (await engine.ask("My letter is dated January 2, 2026", [])).deadlines
    assert [str(d.due) for d in card.deadlines] == ["2026-01-12", "2026-03-03"]


async def test_impossible_letter_date_asks_again(engine, fake_openai):
    letter = {
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-02-31",
        "waiver_services": False,
    }
    fake_openai.queue = [draft(letter=letter)]
    answer = await engine.ask("February 31", [])
    assert answer.status == "needs_detail" and answer.deadlines is None


async def test_handbook_comes_first_and_nothing_is_stored(engine, fake_openai):
    fake_openai.queue = [draft(), draft()]
    await engine.ask("One?", [])
    await engine.ask("Two?", [])
    first, second = fake_openai.requests
    assert first["input"][0] == second["input"][0]  # the same prefix, so the cache is reused
    assert "Rides" in first["input"][0]["content"][0]["text"]
    assert first["store"] is False


async def test_openai_failure_becomes_a_plain_message(engine, fake_openai):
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
    text = "Call (800) 555-0100 or 1-800-555-0199 about $25 or $40, or email a@b.com"
    assert unsupported_details(text, small_handbook) == ["1-800-555-0199", "$40", "a@b.com"]

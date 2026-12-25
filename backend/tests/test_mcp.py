"""Other AI apps asking Nora, through the real protocol but without a real app."""

import json

import pytest
from mcp import Client
from nora.answers.engine import AnswerEngine
from nora.answers.support import SentenceCheck, SupportReport, Verdict
from nora.mcp_server import build

from tests.conftest import draft


@pytest.fixture
def server(fake_openai, small_handbook, settings):
    """The server with the made-up handbook and a stand-in for OpenAI."""
    return build(small_handbook, settings, AnswerEngine(fake_openai, small_handbook, settings))


async def test_it_offers_three_tools_that_change_nothing(server):
    """An app must be able to see that it is safe to call them."""
    async with Client(server) as client:
        tools = (await client.list_tools()).tools
    assert {t.name for t in tools} == {"ask_handbook", "read_handbook_page", "appeal_due_dates"}
    assert all(t.annotations.read_only_hint for t in tools)


async def test_an_answer_comes_with_its_quote_and_page(server, fake_openai):
    """The other app needs these to show where an answer comes from."""
    fake_openai.queue = [draft(answer="Call two business days ahead [1].")]
    async with Client(server) as client:
        result = await client.call_tool("ask_handbook", {"question": "Ride?"})
    found = result.structured_content
    assert found["support"] == "checked"
    assert found["verified"] and found["answer"] == "Call two business days ahead."
    assert found["quotes"][0]["page"] == 1 and "business days" in found["quotes"][0]["text"]


async def test_a_wrong_answer_is_withheld_here_too(server, fake_openai):
    """Every way in goes through the same checks."""
    wrong = SentenceCheck(sentence=1, evidence="two business days", verdict=Verdict.WRONG)
    fake_openai.queue = [draft(answer="Call two hours ahead [1].")] * 2
    fake_openai.support_queue = [SupportReport(checks=[wrong])] * 2
    async with Client(server) as client:
        result = await client.call_tool("ask_handbook", {"question": "Ride?"})
    assert not result.structured_content["verified"]
    assert "two hours" not in json.dumps(result.structured_content)


async def test_pages_and_due_dates_need_no_model(small_handbook, settings):
    """They work even without a key, and mistakes are explained in plain words."""
    letter = {"letter_type": "adverse_benefit_determination", "letter_date": "2026-01-02"}
    async with Client(build(small_handbook, settings, None)) as client:
        page = await client.call_tool("read_handbook_page", {"page": 1})
        dates = await client.call_tool("appeal_due_dates", letter)
        missing = await client.call_tool("read_handbook_page", {"page": 99})
        future = await client.call_tool("appeal_due_dates", letter | {"letter_date": "2999-01-02"})
        no_key = await client.call_tool("ask_handbook", {"question": "Ride?"})
    assert "monthly allowance" in page.structured_content["text"]
    due = [d["due"] for d in dates.structured_content["due_dates"]]
    assert due == ["2026-01-12", "2026-03-03"]
    assert missing.is_error and "no page 99" in missing.content[0].text
    assert future.is_error and no_key.is_error
    assert "OPENAI_API_KEY" in no_key.content[0].text

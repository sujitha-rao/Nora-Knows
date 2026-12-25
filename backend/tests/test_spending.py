"""The daily limit on what Nora can spend."""

from datetime import date
from types import SimpleNamespace

import pytest
from nora.openai_client import AssistantError
from nora.spending import LIMIT_REACHED, Budget

from tests.conftest import draft, sign_in


def usage(new=0, cached=0, saved=0, out=0):
    """Token counts in the shape OpenAI sends them."""
    return SimpleNamespace(
        input_tokens=new + cached + saved,
        output_tokens=out,
        total_tokens=new + cached + saved + out,
        input_tokens_details=SimpleNamespace(cached_tokens=cached, cache_write_tokens=saved),
        output_tokens_details=SimpleNamespace(reasoning_tokens=0),
    )


def test_tokens_are_priced_by_kind(settings):
    """A million of each kind at the price in spending.py."""
    budget = Budget(settings)
    million = 1_000_000
    budget.add_tokens("gpt-6.2-sol", usage(million, million, million, million))
    assert budget.spent == pytest.approx(2.00 + 0.10 + 2.50 + 10.00)


def test_a_new_day_starts_from_zero(settings, monkeypatch):
    """The limit is daily, in the handbook's own time zone."""
    budget = Budget(settings)
    monkeypatch.setattr("nora.spending.today_in", lambda _: date(2026, 12, 23))
    budget.add_call()
    assert budget.spent == pytest.approx(0.35)  # five minutes with the camera on
    monkeypatch.setattr("nora.spending.today_in", lambda _: date(2026, 12, 24))
    assert budget.spent == 0


def test_everything_stops_at_the_limit(settings, fake_openai, monkeypatch):
    """Questions, letters, appeals and calls share one limit."""
    from fastapi.testclient import TestClient
    from nora.handbook.ingest import ingest
    from nora.main import create_app

    from tests.test_api import photo

    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    settings = settings.model_copy(update={"daily_budget_usd": 0.30})
    with TestClient(create_app(settings, fake_openai)) as api:
        sign_in(api)
        offer = {"sdp": "v=0 a long enough offer"}
        assert api.post("/api/live", json=offer).status_code == 200  # counts as $0.35
        replies = [
            api.post("/api/live", json=offer),
            api.post("/api/ask", json={"question": "Rides?"}),
            api.post("/api/letter", content=photo()),
            api.post("/api/appeal", json={"letter_date": "2026-12-01", "reason": "I need it"}),
        ]
    assert {r.status_code for r in replies} == {503}
    assert {r.json()["detail"] for r in replies} == {LIMIT_REACHED}
    assert fake_openai.requests == []


def test_no_limit_means_no_limit(settings):
    """Zero switches it off."""
    budget = Budget(settings.model_copy(update={"daily_budget_usd": 0}))
    budget.add_call()
    budget.check()
    tight = Budget(settings.model_copy(update={"daily_budget_usd": 0.01}))
    tight.add_call()
    with pytest.raises(AssistantError):
        tight.check()


def test_answers_are_counted(api, fake_openai):
    """A normal question adds to the total."""
    fake_openai.queue = [draft()]
    budget = api.app.state.engine._budget
    original, fake_openai.responses.parse = fake_openai.responses.parse, None

    async def priced(**request):
        """The usual reply, with tokens to pay for."""
        reply = await original(**request)
        reply.usage = usage(new=1000, out=100)
        return reply

    fake_openai.responses.parse = priced
    api.post("/api/ask", json={"question": "Rides?"})
    # The answer, and then the small model's check of it.
    assert budget.spent == pytest.approx(0.003 + 0.00015)

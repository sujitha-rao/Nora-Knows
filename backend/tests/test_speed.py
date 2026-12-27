"""Getting the handbook ready at sign-in, and OpenAI's Fast mode. No test here calls OpenAI."""

from types import SimpleNamespace

import openai
import pytest
from fastapi.testclient import TestClient
from nora import openai_client
from nora.answers import engine as engine_module
from nora.answers.engine import LOADED_FOR_S, AnswerEngine
from nora.handbook.ingest import ingest
from nora.main import create_app
from nora.spending import Budget

from tests.conftest import draft, sign_in
from tests.test_models import refusal
from tests.test_spending import usage


@pytest.fixture(autouse=True)
def forget(monkeypatch):
    """What is learned about a model in one test must not reach the next."""
    monkeypatch.setattr(openai_client, "_refused", {})


@pytest.fixture
def clock(monkeypatch):
    """A clock for the engine that a test can move. It starts at a time like a real one."""
    now = SimpleNamespace(value=1_000_000.0)
    monkeypatch.setattr(
        engine_module,
        "time",
        SimpleNamespace(monotonic=lambda: now.value, perf_counter=lambda: now.value),
    )
    return now


@pytest.fixture
def engine(fake_openai, small_handbook, settings, clock):
    """An engine that loads the handbook early, with a budget of its own."""
    settings = settings.model_copy(update={"load_early": True})
    return AnswerEngine(fake_openai, small_handbook, settings, Budget(settings))


def loaded(tier: str = "default"):
    """OpenAI's reply to a load: no words, and a million tokens saved for later."""
    return SimpleNamespace(
        output=[], output_parsed=None, usage=usage(saved=1_000_000), service_tier=tier
    )


async def test_the_load_matches_the_question_that_follows(engine, fake_openai):
    """OpenAI reuses the handbook only if everything about the two requests is the same."""
    fake_openai.queue = [loaded(), draft()]
    await engine.load_handbook()
    await engine.ask("Rides?", [])
    load, question = fake_openai.requests
    assert load["prompt_cache_options"] == {"mode": "explicit", "prewarm": True}
    assert question["prompt_cache_options"] == {"mode": "explicit"}
    assert load["input"] == question["input"][:1]  # the handbook, and nothing about the member
    for one in (load, question):
        del one["input"], one["prompt_cache_options"]
    assert load == question


async def test_many_sign_ins_pay_for_one_load(engine, fake_openai, clock):
    """Reloading the page must not run up the bill. After a long break it loads again."""
    fake_openai.queue = [loaded(), draft(), loaded()]
    for _ in range(5):
        await engine.load_handbook()
    assert len(fake_openai.requests) == 1
    assert engine._budget.spent == pytest.approx(2.50)  # counted toward the daily limit
    clock.value += LOADED_FOR_S - 1
    await engine.ask("Rides?", [])  # a question keeps the handbook loaded for longer
    clock.value += LOADED_FOR_S - 1
    await engine.load_handbook()
    assert len(fake_openai.requests) == 2
    clock.value += 2
    await engine.load_handbook()
    assert len(fake_openai.requests) == 3


async def test_a_load_that_fails_is_tried_at_the_next_sign_in(engine, fake_openai):
    """Nobody waits for it, so an error stays in the log."""
    fake_openai.queue = [refusal(openai.BadRequestError, 400, "prompt_cache_options"), loaded()]
    await engine.load_handbook()
    assert engine._budget.spent == 0
    await engine.load_handbook()
    assert len(fake_openai.requests) == 2


async def test_nothing_is_loaded_when_it_should_not_be(engine, fake_openai, monkeypatch):
    """Not over the daily limit, not for a model without this option, and not if switched off."""
    engine._budget.add_searches(1_000)  # $10, over the limit of $5
    await engine.load_handbook()
    engine._budget._spent = 0
    model = engine._settings.answer_model
    monkeypatch.setitem(openai_client._refused, model, {"prompt_cache_options"})
    await engine.load_handbook()
    monkeypatch.setitem(openai_client._refused, model, set())
    engine._settings = engine._settings.model_copy(update={"load_early": False})
    await engine.load_handbook()
    assert fake_openai.requests == []


def test_only_someone_signed_in_starts_a_load(settings, fake_openai, monkeypatch):
    """A stranger who opens the sign-in page, or gets the password wrong, costs nothing."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    settings = settings.model_copy(update={"load_early": True})
    with TestClient(create_app(settings, fake_openai)) as api:
        fake_openai.queue = [loaded()]
        api.get("/api/session")
        api.post("/api/session", json={"username": "demo", "password": "wrong"})
        assert fake_openai.requests == []
        sign_in(api)
        api.get("/api/session")  # the page is reloaded
        api.get("/api/health")
        assert len(fake_openai.requests) == 1
        api.app.state.engine._loaded_until = 0  # as after a long break
        fake_openai.queue = [loaded()]
        api.get("/api/session")
        api.get("/api/health")
        assert len(fake_openai.requests) == 2


async def test_fast_mode_covers_the_answer_and_its_check(engine, fake_openai):
    """It is off unless the owner chose it, and then the load must be fast too."""
    fake_openai.queue = [draft()]
    await engine.ask("Rides?", [])
    sent = [*fake_openai.requests, *fake_openai.support_requests]
    assert len(sent) == 2 and not any("service_tier" in request for request in sent)

    fast = engine._settings.model_copy(update={"fast_mode": True, "daily_budget_usd": 0})
    engine = AnswerEngine(fake_openai, engine._handbook, fast, Budget(fast))
    fake_openai.queue = [loaded("fast"), draft()]
    await engine.load_handbook()
    await engine.ask("Rides?", [])
    sent = [*fake_openai.requests[1:], *fake_openai.support_requests[1:]]
    assert [request["service_tier"] for request in sent] == ["fast"] * 3
    assert engine._budget.spent == pytest.approx(5.00)  # twice the usual $2.50


@pytest.mark.parametrize(
    ("tier", "times"), [("fast", 2), ("priority", 2), ("default", 1), (None, 1)]
)
def test_fast_replies_cost_twice_as_much(settings, tier, times):
    """OpenAI charges the usual price when it was too busy to be fast."""
    million = 1_000_000
    cost = Budget(settings).add_tokens("gpt-6.2-sol", usage(million, out=million), tier)
    assert cost == pytest.approx(12.00 * times)

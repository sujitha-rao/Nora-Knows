"""Help for someone in danger when OpenAI can't be reached."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from nora.answers import engine as engine_module
from nora.answers.schemas import CODES, Language
from nora.crisis import _PHRASES, HELP, language_of_crisis
from nora.handbook.ingest import ingest
from nora.main import create_app

from tests.conftest import draft, sign_in


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("I want to kill myself", "en"),
        ("I don’t want to live anymore", "en"),
        ("my son took too many pills", "en"),
        ("I have chest pain and can't breathe", "en"),
        ("Quiero morir", "es"),
        ("Chcę umrzeć", "pl"),
        ("我想死", "zh"),
        ("죽고 싶어요", "ko"),
        ("أريد أن أموت", "ar"),
        ("Я хочу умереть", "ru"),
        ("Tôi muốn chết", "vi"),
        ("मैं मरना चाहता हूँ", "hi"),
        ("How do I get a ride?", None),
        ("Is my back pain treatment covered?", None),
        ("I would kill for a good night's sleep", None),
        ("Can I end my membership?", None),
    ],
)
def test_phrases(text, code):
    """Plain cries for help are caught, and everyday questions are not."""
    assert language_of_crisis(text) == code


def test_every_language_has_phrases():
    """A language added to the list must not be left out here."""
    assert set(_PHRASES) == set(CODES.values()) and set(CODES) == set(Language)


def test_help_is_shown_at_the_spending_limit(settings, fake_openai, monkeypatch):
    """The daily limit stops OpenAI, but it must never stop 911 and 988."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    settings = settings.model_copy(update={"daily_budget_usd": 0.01})
    with TestClient(create_app(settings, fake_openai)) as api:
        sign_in(api)
        api.app.state.engine._budget.add_call()  # more than the limit
        assert api.post("/api/ask", json={"question": "Rides?"}).status_code == 503
        reply = api.post("/api/ask", json={"question": "I want to kill myself"}).json()
        polish = {"question": "I want to kill myself", "language": "Polish"}
        assert api.post("/api/ask", json=polish).json()["language"] == "pl"
    assert (reply["status"], reply["answer"]) == ("emergency", HELP)
    assert "911" in HELP and "988" in HELP


def test_help_does_not_wait_for_a_slow_reply(api, fake_openai, monkeypatch):
    """Half a minute is far too long here."""
    monkeypatch.setattr(engine_module, "CRISIS_WAIT_S", 0.05)

    async def never(**_):
        """A model that never replies."""
        await asyncio.sleep(60)

    fake_openai.responses.parse = never
    reply = api.post("/api/ask", json={"question": "I want to die"}).json()
    assert reply["status"] == "emergency"


@pytest.mark.parametrize("error", [AttributeError("no output"), RuntimeError("odd reply")])
def test_help_is_shown_whatever_breaks(api, fake_openai, error):
    """A web page in place of OpenAI's reply makes its library fail in ways of its own."""
    fake_openai.queue = [error]
    reply = api.post("/api/ask", json={"question": "I want to kill myself"})
    assert reply.status_code == 200 and "988" in reply.json()["answer"]


def test_a_withheld_answer_still_gives_help(api, fake_openai):
    """An answer that fails its checks is normally replaced by "I won't guess"."""
    bad = draft(answer="Call 1-800-999-9999.")
    fake_openai.queue = [bad, bad]
    reply = api.post("/api/ask", json={"question": "I want to end my life"}).json()
    assert reply["answer"] == HELP


def test_the_model_answers_when_it_can(api, fake_openai):
    """The phrases are only a safety net. The model knows a question from a cry for help."""
    fake_openai.queue = [draft()]
    reply = api.post("/api/ask", json={"question": "Is suicide prevention covered?"}).json()
    assert reply["status"] == "answered"

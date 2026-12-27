"""Traces: what they show, and above all what they must never hold."""

import json
from types import SimpleNamespace

import httpx2
import openai
import pytest
from fastapi.testclient import TestClient
from nora import tracing
from nora.appeals import ModelReason
from nora.config import Settings
from nora.documents.engine import DocumentDraft
from nora.handbook.ingest import ingest
from nora.letters.reader import ModelLetter
from nora.main import create_app
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tests import uploads
from tests.conftest import draft, sign_in
from tests.test_api import photo

SECRET = "zebra-secret"  # stands for anything a member says
CHAT = "3f0c8a52-7f0e-4c0e-9d0a-0a4c1f1f6b11"
CALL = {"seconds": 60, "camera_seconds": 30, "ended_by": "member", "input_tokens": 900}


@pytest.fixture
def traced(settings, fake_openai, monkeypatch):
    """Start the app with tracing on, and give back a function that reads the finished steps."""
    exporter = InMemorySpanExporter()
    real_start = tracing.start
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    monkeypatch.setattr(tracing, "start", lambda s: real_start(s, exporter=exporter))
    opened = []

    def start(**changes):
        """Start the app with tracing on, and sign in."""
        client = TestClient(
            create_app(settings.model_copy(update={"tracing": True, **changes}), fake_openai)
        )
        client.headers["X-Nora-Conversation"] = CHAT
        opened.append(client.__enter__())
        sign_in(client)

        def steps() -> list:
            """Every step recorded so far."""
            tracing._provider.force_flush()
            return list(exporter.get_finished_spans())

        return client, steps

    yield start
    for client in opened:
        client.__exit__(None, None, None)


def use_everything(client, fake) -> None:
    """Call every traced route with the secret in every place a member's words can go."""
    fake.queue = [
        draft(answer=f"Call 1-900-555-9999 {SECRET}"),
        draft(answer=f"Call two days ahead {SECRET}"),
        ModelLetter(
            readable=True,
            letter_type="adverse_benefit_determination",
            letter_date="2026-12-01",
            date_as_printed=SECRET,
            decision=SECRET,
            to_do=SECRET,
            favorable=None,
            waiver_services=False,
            asks_for_money=False,
        ),
        ModelReason(crisis=False, number_words=[], service=SECRET, paragraph=SECRET),
        ValueError(SECRET),
    ]
    turn = {"role": "user", "text": SECRET}
    ask = {"question": SECRET, "history": [turn], "passage": {"page": 1, "text": SECRET}}
    client.post("/api/ask", json=ask)
    client.post("/api/letter", content=photo())
    client.post(
        "/api/appeal", json={"letter_date": "2026-12-01", "service": SECRET, "reason": SECRET}
    )
    client.post("/api/live", json={"sdp": f"v=0 {SECRET}", "history": [turn]})
    client.post("/api/live/ended", json=CALL)
    client.post("/api/ask", json=ask)  # fails with the secret in the error message


def test_traces_hold_no_words_by_default(traced, fake_openai):
    """The privacy guide promises this, so it covers every route and an unexpected error."""
    client, steps = traced()
    use_everything(client, fake_openai)
    found = steps()
    assert {s.name for s in found} >= {
        "Answer a question", "Draft an answer", "Fix the draft", "Check quotes and details",
        "Read a letter", "Read the photo", "Work out due dates", "Write an appeal letter",
        "Tidy the reason", "Start a voice call", "Voice call",
    }  # fmt: skip
    everything = " ".join(s.to_json() for s in found)
    assert SECRET not in everything and "1-900-555-9999" not in everything
    assert "ValueError" in everything  # the kind of error is kept, its message is not


def test_content_can_be_kept_for_made_up_data_but_photos_never(traced, fake_openai):
    """Words are recorded only when asked for, and even then no picture is."""
    client, steps = traced(trace_content=True)
    use_everything(client, fake_openai)
    everything = " ".join(s.to_json() for s in steps())
    assert SECRET in everything
    assert "base64" not in everything


def test_a_pdf_letter_is_traced_without_its_pages(traced, fake_openai):
    """How many pages it has is kept, and no picture of them."""
    client, steps = traced(trace_content=True)
    fake_openai.queue = [ValueError(SECRET)]
    client.post("/api/letter", content=uploads.lease())
    found = {s.name: s.to_json() for s in steps()}
    assert "Read the pages" in found and '"nora.pages": 2' in found["Read the pages"]
    assert "base64" not in " ".join(found.values())


def test_an_uploaded_pdf_is_never_recorded(traced, fake_openai):
    """Someone's own document stays out of the traces, even when content is kept."""
    client, steps = traced(trace_content=True)
    key = client.post("/api/document", content=uploads.lease()).json()["id"]
    fake_openai.queue = [
        DocumentDraft(
            status="answered",
            answer=f"The rent is $950 a month {SECRET} [1].",
            citations=[{"page": 1, "quote": "The rent is $950 a month"}],
            language="en",
            follow_ups=[SECRET],
        ),
        ValueError(SECRET),
    ]
    for _ in range(2):  # the second fails with the secret in the error message
        client.post(f"/api/document/{key}/ask", json={"question": f"What is the rent? {SECRET}"})
    found = steps()
    assert len(found) > 2  # the work itself is still recorded
    everything = " ".join(s.to_json() for s in found)
    assert SECRET not in everything and "$950" not in everything and "Sample" not in everything


def test_words_never_go_to_another_computer(traced, fake_openai, caplog):
    """Both settings together must not send members' words away."""
    client, steps = traced(trace_content=True, trace_url="https://example.com/v1/traces")
    use_everything(client, fake_openai)
    assert SECRET not in " ".join(s.to_json() for s in steps())
    assert "trace_content_off" in caplog.text


def test_a_withheld_answer_is_red_and_its_steps_are_nested(traced, fake_openai):
    """This is the case the dashboard most needs to show."""
    client, steps = traced()
    fake_openai.queue = [draft(answer="Call 1-900-555-9999")] * 2
    client.post("/api/ask", json={"question": "Rides?"})
    found = steps()
    root = next(s for s in found if s.parent is None)
    assert root.attributes["nora.withheld"] is True and root.attributes["nora.attempts"] == 2
    assert not root.status.is_ok
    inside = [s.name for s in found if s.parent and s.parent.span_id == root.context.span_id]
    check = "Check quotes and details"
    assert inside == ["Draft an answer", check, "Fix the draft", check]
    assert {s.attributes["session.id"] for s in found} == {CHAT}


def test_model_steps_carry_token_counts(traced, fake_openai, monkeypatch):
    """Phoenix works out the cost from these names."""
    client, steps = traced()
    usage = SimpleNamespace(
        input_tokens=100,
        output_tokens=20,
        total_tokens=120,
        input_tokens_details=SimpleNamespace(cached_tokens=90, cache_write_tokens=0),
        output_tokens_details=SimpleNamespace(reasoning_tokens=5),
    )

    async def parse(**_):
        """A good answer, with its token counts."""
        return SimpleNamespace(output_parsed=draft(), usage=usage, status="completed")

    monkeypatch.setattr(fake_openai.responses, "parse", parse)
    client.post("/api/ask", json={"question": "Rides?"})
    model = next(s for s in steps() if s.name == "Draft an answer").attributes
    assert model["llm.model_name"] == "gpt-6.2-sol"
    assert model["llm.token_count.prompt"] == 100
    assert model["llm.token_count.prompt_details.cache_read"] == 90


def test_an_openai_failure_is_named(traced, fake_openai):
    """The step says what kind of failure it was, not just that Nora apologized."""
    client, steps = traced()
    fake_openai.queue = [openai.APITimeoutError(httpx2.Request("POST", "https://example.com"))]
    assert client.post("/api/ask", json={"question": "Rides?"}).status_code == 504
    assert {s.status.description for s in steps()} == {"APITimeoutError"}


def test_a_call_is_timed_and_priced(traced):
    """One minute with half a minute of camera, at the prices in tracing.py."""
    client, steps = traced()
    assert client.post("/api/live/ended", json=CALL).status_code == 204
    call = next(s for s in steps() if s.name == "Voice call")
    assert call.attributes["nora.estimated_voice_cost_usd"] == 0.06
    assert round((call.end_time - call.start_time) / 1e9) == 60
    assert client.post("/api/live/ended", json={**CALL, "said": SECRET}).status_code == 422


def test_an_id_that_is_not_random_is_ignored(traced, fake_openai):
    """A page can't put a name or a note in the conversation id."""
    client, steps = traced()
    fake_openai.queue = [draft()]
    client.post("/api/ask", json={"question": "Hi"}, headers={"X-Nora-Conversation": SECRET})
    assert all("session.id" not in s.attributes for s in steps())


def test_new_facts_must_be_approved():
    """Even with tracing off, so the mistake shows up in any test."""
    with pytest.raises(ValueError, match="question"):
        tracing.Step().note(question=SECRET)


def test_tracing_is_off_by_default(api, fake_openai):
    """Nora works the same, and records nothing."""
    assert Settings(_env_file=None).tracing is False
    fake_openai.queue = [draft()]
    assert api.post("/api/ask", json={"question": "Rides?"}).status_code == 200
    assert tracing._tracer is None


def test_nora_starts_without_the_tracing_packages(settings, monkeypatch, caplog):
    """They are optional, so asking for tracing without them only logs how to fix it."""
    monkeypatch.setitem(__import__("sys").modules, "opentelemetry.sdk.trace", None)
    assert tracing.start(settings.model_copy(update={"tracing": True})) is False
    assert "not_installed" in caplog.text


def test_the_dashboard_is_private():
    """It listens on this computer only and contacts nobody."""
    from nora.dashboard import PRIVATE

    assert PRIVATE["PHOENIX_HOST"] == "127.0.0.1"
    assert PRIVATE["PHOENIX_TELEMETRY_ENABLED"] == "false"
    assert PRIVATE["PHOENIX_ALLOW_EXTERNAL_RESOURCES"] == "false"
    assert json.loads(PRIVATE["PHOENIX_DEFAULT_RETENTION_POLICY_DAYS"]) == 7

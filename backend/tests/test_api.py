import io
import logging

import pytest
from fastapi.testclient import TestClient
from nora.letters.reader import ModelLetter, clean_image
from nora.main import create_app
from nora.openai_client import AssistantError
from PIL import Image

from tests.conftest import draft


def photo(kind="JPEG", **save) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(out, kind, **save)
    return out.getvalue()


def letter(**changes) -> ModelLetter:
    base = {
        "readable": True,
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-01-02",
        "date_as_printed": "January 2, 2026",
        "decision": "The plan denied physical therapy.",
        "waiver_services": False,
    }
    return ModelLetter.model_validate({**base, **changes})


def test_ask(api, fake_openai):
    fake_openai.queue = [draft()]
    body = api.post("/api/ask", json={"question": "Ride?"}).json()
    assert body["verified"] and body["citations"][0]["page"] == 1


@pytest.mark.parametrize("question", ["", "x" * 1001])
def test_ask_refuses_bad_input(api, question):
    assert api.post("/api/ask", json={"question": question}).status_code == 422


def test_letter_returns_facts_and_dates(api, fake_openai):
    fake_openai.queue = [letter()]
    body = api.post("/api/letter", files={"photo": ("l.jpg", photo())}).json()
    assert body["letter"]["letter_date"] == "2026-01-02"
    assert body["deadlines"]["deadlines"][0]["due"] == "2026-01-12"


def test_unreadable_date_gives_no_deadlines(api, fake_openai):
    fake_openai.queue = [letter(readable=False, letter_date=None)]
    body = api.post("/api/letter", files={"photo": ("l.jpg", photo())}).json()
    assert body["deadlines"] is None


def test_letter_dated_in_the_future_is_questioned(api, fake_openai):
    fake_openai.queue = [letter(letter_date="2999-01-01")]
    body = api.post("/api/letter", files={"photo": ("l.jpg", photo())}).json()
    assert body["deadlines"] is None and "future" in body["problem"]


def test_letter_refuses_other_files(api):
    assert api.post("/api/letter", files={"photo": ("l.jpg", b"%PDF-1.7")}).status_code == 415


def test_letter_refuses_large_files(api, settings):
    files = {"photo": ("l.jpg", b"0" * (settings.max_image_bytes + 1))}
    assert api.post("/api/letter", files=files).status_code == 413


def test_photo_location_is_removed():
    exif = Image.Exif()
    exif[0x010E] = "home address"
    assert b"home address" in photo(exif=exif)
    assert b"home address" not in clean_image(photo(exif=exif))


def test_clean_image_rejects_junk():
    with pytest.raises(AssistantError):
        clean_image(b"junk")


def test_live_session_locks_down_the_browser(api, fake_openai):
    body = {"sdp": "v=0 a long enough offer", "history": [{"role": "assistant", "text": "Hi"}]}
    assert api.post("/api/live", json=body).json() == {"sdp": "v=0 answer", "max_seconds": 300}
    session = fake_openai.live_requests[0]["session"]
    assert "session.update" not in session["client"]["data_channel"]["allowed_client_events"]
    assert session["store"] is False
    tools = [t["name"] for t in session["delegation"]["responses"]["tools"]]
    assert tools == ["ask_handbook", "read_letter", "calculate_deadlines"]


def test_other_sites_are_refused(api):
    headers = {"Origin": "https://evil.example"}
    assert api.post("/api/ask", json={"question": "x"}, headers=headers).status_code == 403


def test_rate_limit(api, fake_openai, settings):
    fake_openai.queue = [draft() for _ in range(settings.asks_per_minute)]
    codes = [
        api.post("/api/ask", json={"question": "Ride?"}).status_code
        for _ in range(settings.asks_per_minute + 1)
    ]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}


def test_missing_key_is_explained(settings, monkeypatch):
    from nora.handbook.ingest import ingest

    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    monkeypatch.setattr("nora.main.make_client", lambda _: None)
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").json()["ready"] is False
        reply = client.post("/api/ask", json={"question": "Ride?"})
        assert reply.status_code == 503 and ".env" in reply.json()["detail"]
        body = {"letter_type": "appeal_decision_notice", "letter_date": "2026-01-02"}
        assert client.post("/api/deadlines", json=body).status_code == 200


def test_member_words_are_not_logged(api, fake_openai, caplog):
    caplog.set_level(logging.DEBUG, logger="nora")
    fake_openai.queue = [draft()]
    api.post("/api/ask", json={"question": "my secret condition"})
    assert "path=/api/ask" in caplog.text and "secret condition" not in caplog.text


def test_security_headers(api):
    headers = api.get("/api/health").headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"

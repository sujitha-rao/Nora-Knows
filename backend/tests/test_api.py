"""The API as the browser uses it, including its limits and safety checks."""

import io
import json
import logging
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from nora.answers.schemas import Language
from nora.config import ROOT
from nora.letters.reader import ModelLetter, clean_image
from nora.main import API_VERSION, create_app, load_handbook
from nora.openai_client import AssistantError
from PIL import Image

from tests.conftest import draft, sign_in


def photo(kind="JPEG", **save) -> bytes:
    """A small picture in the given format."""
    out = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(out, kind, **save)
    return out.getvalue()


def letter(**changes) -> ModelLetter:
    """What the model reads from a denial letter, with any fields changed."""
    base = {
        "readable": True,
        "letter_type": "adverse_benefit_determination",
        "letter_date": "2026-01-02",
        "date_as_printed": "January 2, 2026",
        "decision": "The plan denied physical therapy.",
        "to_do": None,
        "favorable": None,
        "waiver_services": False,
        "asks_for_money": False,
    }
    return ModelLetter.model_validate({**base, **changes})


def test_ask(api, fake_openai):
    """A question comes back with a checked citation."""
    fake_openai.queue = [draft()]
    body = api.post("/api/ask", json={"question": "Ride?"}).json()
    assert body["verified"] and body["citations"][0]["page"] == 1


@pytest.mark.parametrize("question", ["", "x" * 1001])
def test_ask_refuses_bad_input(api, question):
    """Empty and very long questions are turned away."""
    assert api.post("/api/ask", json={"question": question}).status_code == 422


def test_letter_returns_facts_and_dates(api, fake_openai):
    """A readable letter gives its facts and due dates together."""
    fake_openai.queue = [letter()]
    body = api.post("/api/letter", content=photo()).json()
    assert body["letter"]["letter_date"] == "2026-01-02"
    assert body["deadlines"]["deadlines"][0]["due"] == "2026-01-12"


def test_unreadable_date_gives_no_deadlines(api, fake_openai):
    """With no date there is nothing to count from, so no dates are shown."""
    fake_openai.queue = [letter(readable=False, letter_date=None)]
    body = api.post("/api/letter", content=photo()).json()
    assert body["deadlines"] is None


def test_letter_dated_in_the_future_is_questioned(api, fake_openai):
    """The photo was probably misread, so ask the member to check."""
    fake_openai.queue = [letter(letter_date="2999-01-01")]
    body = api.post("/api/letter", content=photo()).json()
    assert body["deadlines"] is None and "future" in body["problem"]


def test_letter_refuses_other_files(api):
    """Only photos and PDFs are accepted. The PDFs have a file of tests of their own."""
    assert api.post("/api/letter", content=b"PK\x03\x04 a Word file").status_code == 415


def test_letter_refuses_large_files(api, settings):
    """Photos over the size limit are turned away."""
    refused = api.post("/api/letter", content=b"0" * (settings.max_image_bytes + 1))
    assert refused.status_code == 413 and "photo under 8 MB" in refused.json()["detail"]


def test_a_huge_upload_stops_early_and_never_touches_the_disk(api, settings, monkeypatch):
    """A request of unknown size is cut off at the limit, not after the last byte."""
    sent = []

    def endless():
        """A 300 MB upload that doesn't say how big it is."""
        for _ in range(300):
            sent.append(1)
            yield b"0" * 1024 * 1024

    def no_files(*_, **__):
        """Fail if anything tries to write a file."""
        raise AssertionError("a photo was written to the disk")

    monkeypatch.setattr("tempfile.SpooledTemporaryFile", no_files)
    monkeypatch.setattr("tempfile.TemporaryFile", no_files)
    assert api.post("/api/letter", content=endless()).status_code == 413
    assert api.post("/api/ask", content=b"0" * (settings.max_json_bytes + 1)).status_code == 413


def test_a_photo_over_one_megabyte_stays_in_memory(api, fake_openai, monkeypatch):
    """Upload forms wrote these to a temporary file, against the promise in the privacy page."""
    import os

    def no_files(*_, **__):
        """Fail if anything tries to write a file."""
        raise AssertionError("a photo was written to the disk")

    big = io.BytesIO()
    Image.frombytes("RGB", (800, 700), os.urandom(800 * 700 * 3)).save(big, "PNG")
    assert len(big.getvalue()) > 1024 * 1024
    monkeypatch.setattr("tempfile.SpooledTemporaryFile", no_files)
    monkeypatch.setattr("tempfile.TemporaryFile", no_files)
    fake_openai.queue = [letter()]
    assert api.post("/api/letter", content=big.getvalue()).status_code == 200


def test_a_hearing_dismissal_waits_for_the_day_it_arrived(api, fake_openai):
    """Its 10 days count from when it was received, so the printed date gives no due date."""
    fake_openai.queue = [letter(letter_type="hearing_dismissal_notice", letter_date="2026-12-14")]
    card = api.post("/api/letter", content=photo()).json()["deadlines"]
    assert card["deadlines"] == [] and card["letter_date"] is None
    assert card["counted_from"] == "received"
    body = {"letter_type": "hearing_dismissal_notice", "letter_date": "2026-12-16"}
    due = api.post("/api/deadlines", json=body).json()["deadlines"]
    assert [d["due"] for d in due] == ["2026-12-26"]


@pytest.mark.parametrize("kind", [None, "appeal_decision_notice"])
def test_no_dates_for_other_letters_or_a_won_appeal(api, fake_openai, kind):
    """A letter without a rule, or one that needs no fight, must not show deadlines."""
    fake_openai.queue = [letter(letter_type=kind, favorable=True, to_do="Reply by January 31.")]
    body = api.post("/api/letter", content=photo()).json()
    assert body["deadlines"] is None
    assert body["letter"]["to_do"] == "Reply by January 31."


def test_a_letter_is_read_in_the_chosen_language(api, fake_openai):
    """The summary is written by the model, so the model must know the language."""
    fake_openai.queue = [letter(), letter()]
    api.post("/api/letter?language=Spanish", content=photo())
    api.post("/api/letter", content=photo())
    first, second = (r["input"][0]["content"] for r in fake_openai.requests)
    assert "in Spanish" in first and "in English" in second


def test_a_call_given_up_while_connecting_is_closed(api, fake_openai):
    """Otherwise it would stay open at OpenAI until the time limit."""
    closed = []

    class Connection:
        """OpenAI's side of the server's own link to a call."""

        async def __aenter__(self):
            """Nothing to open."""
            return self

        async def __aexit__(self, *_):
            """Nothing to close."""
            return None

        async def send(self, event):
            """Record the kind of event that was sent."""
            closed.append(event["type"])

        async def __aiter__(self):
            """Say at once that the call has closed."""
            yield SimpleNamespace(type="session.closed")

    fake_openai.live.sideband = SimpleNamespace(connect=lambda session_id: Connection())
    call = api.post("/api/live", json={"sdp": "v=0 a long enough offer"}).json()
    assert api.post("/api/live/end", json={"id": "someone-elses"}).status_code == 204
    assert closed == []
    assert api.post("/api/live/end", json={"id": call["id"]}).status_code == 204
    assert closed == ["session.close"]


def test_an_unexpected_error_does_not_log_the_members_words(api, fake_openai, caplog):
    """Error messages can quote what was sent."""
    fake_openai.queue = [ValueError("my secret condition")]
    assert api.post("/api/ask", json={"question": "Hi"}).status_code == 500
    assert "type=ValueError" in caplog.text and "secret condition" not in caplog.text


def test_the_words_in_pictures_are_sent(real_handbook, api):
    """The browser needs to know where each picture is, and what it says."""
    api.app.state.handbook = real_handbook
    front, back, months, years = api.get("/api/handbook/pictures").json()
    assert [p["pdf_page"] for p in (front, back, months, years)] == [10, 10, 25, 26]
    assert "RxBIN: 610591" in front["lines"] and "Payer ID: 68024" in back["lines"]
    assert any("Lead screening" in line for line in months["lines"])


def test_the_letter_goes_with_a_spoken_conversation(api, fake_openai):
    """A corrected date must be known by voice too, with its due dates."""
    facts = {"letter_type": "adverse_benefit_determination", "letter_date": "2026-10-10"}
    api.post("/api/live", json={"sdp": "v=0 a long enough offer", "letter": facts})
    told = str(fake_openai.live_requests[0]["session"]["input"])
    assert "October 10, 2026" in told and "PASSED on Wednesday, December 9, 2026" in told


def test_photo_location_is_removed():
    """Hidden GPS data never leaves the server."""
    exif = Image.Exif()
    exif[0x010E] = "home address"
    assert b"home address" in photo(exif=exif)
    assert b"home address" not in clean_image(photo(exif=exif))


def test_clean_image_rejects_junk():
    """A file that only claims to be a photo is refused."""
    with pytest.raises(AssistantError):
        clean_image(b"junk")


def test_live_session_locks_down_the_browser(api, fake_openai):
    """The browser cannot change the prompts, the model or the tools."""
    body = {"sdp": "v=0 a long enough offer", "history": [{"role": "assistant", "text": "Hi"}]}
    started = api.post("/api/live", json=body).json()
    assert started == {"id": "live_test", "sdp": "v=0 answer", "max_seconds": 300}
    session = fake_openai.live_requests[0]["session"]
    assert "session.update" not in session["client"]["data_channel"]["allowed_client_events"]
    assert session["store"] is False
    tools = [t["name"] for t in session["delegation"]["responses"]["tools"]]
    assert tools == ["ask_handbook", "read_letter", "calculate_deadlines", "start_job"]


def test_other_sites_are_refused(api):
    """Another website cannot spend the owner's credit."""
    headers = {"Origin": "https://evil.example"}
    assert api.post("/api/ask", json={"question": "x"}, headers=headers).status_code == 403


def test_rate_limit(api, fake_openai, settings):
    """Too many questions in a minute are refused with a time to wait."""
    fake_openai.queue = [draft() for _ in range(settings.asks_per_minute)]
    codes = [
        api.post("/api/ask", json={"question": "Ride?"}).status_code
        for _ in range(settings.asks_per_minute + 1)
    ]
    assert codes[-1] == 429 and set(codes[:-1]) == {200}


def test_missing_key_is_explained(settings, monkeypatch):
    """Without a key Nora starts, and says what to do."""
    from nora.handbook.ingest import ingest

    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    monkeypatch.setattr("nora.main.make_client", lambda _: None)
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        assert client.get("/api/health").json()["ready"] is False
        reply = client.post("/api/ask", json={"question": "Ride?"})
        assert reply.status_code == 503 and ".env" in reply.json()["detail"]
        body = {"letter_type": "appeal_decision_notice", "letter_date": "2026-01-02"}
        assert client.post("/api/deadlines", json=body).status_code == 200


def test_member_words_are_not_logged(api, fake_openai, caplog):
    """Questions may be about health, so they stay out of the logs."""
    caplog.set_level(logging.DEBUG, logger="nora")
    fake_openai.queue = [draft()]
    api.post("/api/ask", json={"question": "my secret condition"})
    assert "path=/api/ask" in caplog.text and "secret condition" not in caplog.text


def test_security_headers(api):
    """Every reply carries the browser protections."""
    headers = api.get("/api/health").headers
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_sections(api):
    """The drop-down list gets the headings in order."""
    assert [s["title"] for s in api.get("/api/handbook/sections").json()] == ["Rides", "Babies"]


def test_ask_accepts_a_highlight_but_not_a_whole_book(api, fake_openai):
    """Highlights have a size limit."""
    fake_openai.queue = [draft()]
    body = {"question": "What is this?", "passage": {"page": 1, "text": "business days"}}
    assert api.post("/api/ask", json=body).status_code == 200
    body["passage"]["text"] = "x" * 2001
    assert api.post("/api/ask", json=body).status_code == 422


def test_a_saved_handbook_in_an_older_format_is_rebuilt(settings, small_handbook):
    """An upgrade needs no manual step, and only the first start after it is slower."""
    old = small_handbook.model_dump(mode="json", exclude={"format", "sections"})
    settings.handbook_json.write_text(json.dumps(old))
    settings.chart_transcripts.write_text('{"handbook_sha256": "", "pages": {}}')
    assert load_handbook(settings).sections
    settings.handbook_pdf = ROOT / "no.pdf"  # so only the saved file is left
    assert load_handbook(settings).sections
    assert [p.name for p in settings.handbook_json.parent.glob("*.tmp")] == []


def test_page_and_server_agree_on_the_version(api):
    """The page refuses a server of another version, so both numbers must change together."""
    page = (ROOT / "frontend" / "src" / "lib" / "api.ts").read_text()
    assert f"API_VERSION = {API_VERSION};" in page
    assert api.get("/api/health").json()["version"] == API_VERSION


def test_unknown_fields_are_refused_not_ignored(api):
    """Dropping a field silently once made Nora answer the wrong question."""
    body = {"question": "What is this?", "something_new": "important"}
    assert api.post("/api/ask", json=body).status_code == 422


def test_languages_match_the_page_and_reach_live_sessions(api, fake_openai):
    """Both lists must hold the same languages, and spoken answers follow the choice too."""
    page = (ROOT / "frontend" / "src" / "lib" / "languages.ts").read_text()
    assert re.findall(r'name: "(\w+)"', page) == [language.value for language in Language]
    api.post("/api/live", json={"sdp": "v=0 offer from page", "language": "Spanish"})
    assert "speak Spanish" in str(fake_openai.live_requests[0]["session"]["input"])

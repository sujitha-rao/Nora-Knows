"""A letter that is a PDF: opened safely, seen page by page, and read like a photo."""

import base64
import re
import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from nora.config import ROOT
from nora.documents import limits
from nora.documents.limits import Limits, Refused
from nora.documents.reader import Reader
from nora.handbook.ingest import ingest
from nora.main import create_app
from nora.users import Users
from PIL import Image

from tests import uploads
from tests.conftest import sign_in
from tests.test_api import letter, photo

DENIAL = ["January 2, 2026", "We denied 12 physical therapy visits."]


def opener(**changes) -> Reader:
    """Opens PDFs as the server does."""
    return Reader(Limits(**{"pages": 100, "characters": 5000, "seconds": 20, **changes}))


def picture(drawing: str) -> Image.Image:
    """One drawn page, as the model would get it."""
    return Image.open(BytesIO(base64.b64decode(drawing)))


def pictures_sent(request: dict) -> list[str]:
    """The pictures in one request to OpenAI."""
    return [part["image_url"] for part in request["input"][1]["content"]]


async def test_every_page_is_drawn_in_order():
    """A letter runs on, and its due dates may be on the last page."""
    drawings = await opener().draw(uploads.pdf(DENIAL, [], ["Call us."] * 30), 12)
    ink = [sum(picture(d).convert("L").histogram()[:128]) for d in drawings]
    assert len(drawings) == 3
    assert ink[1] < ink[0] < ink[2]  # the page with least on it is second, the fullest is last


async def test_a_scan_is_drawn_too():
    """Many letters are only pictures of paper."""
    drawings = await opener().draw(uploads.scanned(uploads.pdf(DENIAL)), 12)
    assert len(drawings) == 1 and picture(drawings[0]).convert("L").getextrema()[0] < 60


async def test_print_nobody_can_see_is_not_drawn():
    """White words could be orders to the model, so the page looks the same without them."""

    def hide(page) -> None:
        """Write an order in white."""
        page.setFillGray(1)
        page.drawString(72, 300, uploads.ORDER)

    plain, tricky = uploads.pdf(DENIAL), uploads.pdf(DENIAL, extra=hide)
    assert await opener().draw(plain, 12) == await opener().draw(tricky, 12)


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"PK\x03\x04 a Word file", "not_a_pdf"),
        (b"%PDF-1.7 and then nothing useful", "damaged"),
        (uploads.pdf(["Secret"], locked="made-up"), "locked"),
        (uploads.pdf(["Hello there"], repeat=4), "too_many_pages"),
    ],
)
async def test_a_pdf_that_cannot_be_used_says_why(data, reason):
    """Never a silent guess from part of a letter."""
    with pytest.raises(Refused) as refused:
        await opener().draw(data, 3)
    assert refused.value.reason == reason
    assert "{" not in str(refused.value)


@pytest.mark.parametrize(
    "data",
    [*(uploads.endless(where) for where in uploads.LOOPS), uploads.slow_to_unpack()],
    ids=[*uploads.LOOPS, "slow to unpack"],
)
async def test_a_pdf_made_to_hang_does_no_harm(data):
    """It may be drawn, because a different library does that, or stopped. It never hangs Nora."""
    started = time.monotonic()
    try:
        await opener(seconds=3).draw(data, 12)
    except Refused as refused:
        assert refused.reason in ("too_slow", "damaged")
    assert time.monotonic() - started < 8
    assert len(await opener().draw(uploads.pdf(DENIAL), 12)) == 1


def test_a_pdf_gives_the_same_facts_and_dates_as_a_photo(api, fake_openai):
    """So the due date card, corrections and the appeal work the same way."""
    fake_openai.queue = [letter(), letter()]
    from_photo = api.post("/api/letter", content=photo()).json()
    from_pdf = api.post("/api/letter", content=uploads.pdf(DENIAL, ["Page two."])).json()
    assert from_pdf == from_photo
    assert from_pdf["deadlines"]["deadlines"][0]["due"] == "2026-01-12"


def test_all_pages_go_in_one_request_and_never_the_pdf(api, fake_openai):
    """The model compares the pages, and nothing else in the file reaches it."""
    fake_openai.queue = [letter(), letter()]
    api.post("/api/letter?language=Spanish", content=uploads.pdf(DENIAL, ["Two"], ["Three"]))
    api.post("/api/letter", content=photo())
    pdf, one_photo = fake_openai.requests
    sent = pictures_sent(pdf)
    assert len(sent) == 3 and all(url.startswith("data:image/jpeg;base64,") for url in sent)
    assert pdf["store"] is False
    assert "in Spanish" in pdf["input"][0]["content"]
    # Photos are read with the prompt they were tested with.
    assert "every page of one PDF" in pdf["input"][0]["content"]
    assert "PDF" not in one_photo["input"][0]["content"] and len(pictures_sent(one_photo)) == 1


def test_a_letter_that_is_too_long_costs_nothing(api, fake_openai, settings):
    """Reading only the first pages could miss the decision, so none are sent."""
    pages = settings.max_letter_pages + 1
    refused = api.post("/api/letter", content=uploads.pdf(["Hello"], repeat=pages))
    assert refused.status_code == 422
    assert refused.json()["detail"] == limits.TOO_MANY_PAGES.format(
        pages=pages, n=settings.max_letter_pages
    )
    assert fake_openai.requests == []


def test_a_pdf_may_be_larger_than_a_photo_but_not_endless(api, settings):
    """A scan of several pages is large. The size is checked while it arrives."""
    data = b"%PDF-1.7" + b"0" * settings.max_image_bytes
    assert api.post("/api/letter", content=data).status_code == 422  # let in, but it is damaged
    data += b"0" * (settings.max_letter_pdf_bytes - settings.max_image_bytes)
    refused = api.post("/api/letter", content=data)
    assert refused.status_code == 413 and "PDF of up to 20 MB" in refused.json()["detail"]


def test_a_pdf_letter_never_touches_the_disk(api, fake_openai, monkeypatch):
    """The privacy page promises it."""

    def no_files(*_, **__):
        """Fail if anything tries to write a file."""
        raise AssertionError("a letter was written to the disk")

    monkeypatch.setattr("tempfile.SpooledTemporaryFile", no_files)
    monkeypatch.setattr("tempfile.TemporaryFile", no_files)
    fake_openai.queue = [letter()]
    assert api.post("/api/letter", content=uploads.pdf(DENIAL)).status_code == 200


def test_a_hosted_copy_without_uploads_still_reads_photos(
    settings, fake_openai, agent, monkeypatch
):
    """Opening strangers' PDFs is the owner's choice, whichever button they come through."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    changes = {"hosted": True, "demo_account": False, "uploads": None}
    users = Users(settings.users_file)
    users.set_up()
    users.add("Sam", "made-up-words")
    with TestClient(create_app(settings.model_copy(update=changes), fake_openai, agent)) as client:
        sign_in(client, "Sam", "made-up-words")
        refused = client.post("/api/letter", content=uploads.pdf(DENIAL))
        assert refused.status_code == 403
        assert refused.json()["detail"] == limits.SWITCHED_OFF
        fake_openai.queue = [letter()]
        assert client.post("/api/letter", content=photo()).status_code == 200


def test_the_page_states_the_servers_limit(settings):
    """The page checks the size before it sends anything."""
    page = (ROOT / "frontend" / "src" / "lib" / "pdf.ts").read_text()
    most = int(re.search(r"MAX_LETTER_MB = (\d+)", page)[1])
    assert most * 1024 * 1024 == settings.max_letter_pdf_bytes

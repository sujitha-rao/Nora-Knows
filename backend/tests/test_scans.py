"""Scanned pages of an uploaded PDF: drawing them safely, reading them, and marking quotes."""

import base64
import io
import logging

import pytest
from fastapi.testclient import TestClient
from nora.documents import limits, worker
from nora.documents.engine import DocumentDraft
from nora.documents.limits import Limits, Refused
from nora.documents.reader import Reader
from nora.documents.scans import AT_ONCE, ModelPage, ScanReader
from nora.handbook.ingest import ingest
from nora.handbook.models import Page, ScanLine
from nora.main import create_app
from nora.openai_client import AssistantError
from nora.spending import SHARE_REACHED, Budget, Share
from PIL import Image

from tests import uploads
from tests.conftest import sign_in

LIMITS = Limits(pages=100, characters=430_000, seconds=20, scans=20)


def line(text: str, top: int = 100, heading: bool = False, **edges) -> dict:
    """One line as the model reports it, in thousandths of the page."""
    place = {"left": 120, "top": top, "right": 700, "bottom": top + 15, **edges}
    return {"text": text, "heading": heading, **place}


def seen(*lines: dict) -> ModelPage:
    """What the model says is on a page."""
    return ModelPage(lines=list(lines))


LEASE = [
    seen(line("Part 1", 40, True), line(uploads.RENT, 90), line("Pets need written", 120)),
    seen(line("Part 2", 40, True), line(uploads.NOTICE, 90)),
]


def drawings(data: bytes, most: int = 20) -> dict[int, Image.Image]:
    """The pictures that the model would get."""
    found = worker.read(data, 100, 430_000, most)["scans"]
    return {n: Image.open(io.BytesIO(base64.b64decode(one))) for n, one in found.items()}


def darkest(picture: Image.Image, top: float, bottom: float) -> int:
    """The darkest dot between two heights, given in points from the foot of an A4 page."""
    scale = picture.height / 842
    return picture.crop(
        (0, round((842 - top) * scale), picture.width, round((842 - bottom) * scale))
    ).getextrema()[0]


# --- Drawing ---


def test_only_scanned_pages_are_drawn():
    """A page with real words is never sent as a picture, and most PDFs have no scans at all."""
    assert worker.read(uploads.lease(), 100, 10_000, 20)["scans"] == {}
    mixed = uploads.pdf(["Hello there"], picture_after=True)
    found = worker.read(mixed, 100, 10_000, 20)
    assert list(found["scans"]) == [2] and found["pictures"] == []
    assert "Hello there" in found["pages"][0]


def test_a_scanners_stamp_does_not_hide_a_scan():
    """Some scanners print their name on each page, which is then the only text in the file."""
    stamped = uploads.scanned(uploads.lease(), stamp="Scanned with PocketScan")
    assert list(worker.read(stamped, 100, 10_000, 20)["scans"]) == [1, 2]


@pytest.mark.parametrize("turn", [90, 180, 270])
def test_a_page_with_turned_words_is_read_from_a_drawing(turn):
    """Words on their side or upside down come out as loose letters, so the model reads those."""

    def lay_down(page) -> None:
        """Draw the lease turned on ordinary paper."""
        page.translate(300, 400)
        page.rotate(turn)
        for row in range(6):
            page.drawString(-200, -18 * row, uploads.RENT)

    found = worker.read(uploads.pdf([], [uploads.NOTICE], extra=lay_down), 100, 10_000, 20)
    assert list(found["scans"]) == [1] and found["pages"][0] == ""
    assert uploads.NOTICE in found["pages"][1]


def test_a_slanted_watermark_does_not_turn_a_page():
    """A few words across a page must not cost a drawing, or hide the ordinary text."""

    def watermark(page) -> None:
        """Print one word from corner to corner, and a stamp up the margin."""
        page.saveState()
        page.rotate(45)
        page.drawString(300, 100, "DRAFT")
        page.restoreState()
        page.rotate(90)
        page.drawString(100, -20, "Stamp 12")

    found = worker.read(uploads.pdf([uploads.RENT], extra=watermark), 100, 10_000, 20)
    assert found["scans"] == {} and uploads.RENT in found["pages"][0]


def test_print_nobody_can_see_is_wiped_out():
    """A model can read print of 2 points or almost white print, so it must not get any."""

    def hide(page):
        """Orders in tiny print, in very pale print, and beside ordinary words."""
        page.setFont("Helvetica", 2)
        page.drawString(72, 500, uploads.ORDER)
        page.setFont("Helvetica", 12)
        page.setFillGray(0.93)
        page.drawString(72, 400, uploads.ORDER)
        page.setFillColorRGB(1, 1, 0.2)
        page.drawString(72, 300, uploads.ORDER)
        page.setFillGray(0.4)
        page.setFont("Helvetica", 6)
        page.drawString(72, 200, "Small grey print that a person can read, for $1,250.00")

    [page] = drawings(uploads.scanned(uploads.pdf([uploads.RENT], extra=hide))).values()
    assert darkest(page, 740, 700) < 60  # the rent
    for top, bottom in [(510, 490), (415, 390), (315, 290)]:
        assert darkest(page, top, bottom) > 250
    assert darkest(page, 210, 195) < 140


def test_a_huge_page_makes_no_huge_picture():
    """Its size is the PDF's own claim."""
    out = io.BytesIO()
    poster = uploads.canvas.Canvas(out, pagesize=(9000, 14000))
    poster.drawInlineImage(Image.new("RGB", (50, 50), "gray"), 0, 0, 9000, 14000)
    poster.save()
    [page] = drawings(out.getvalue()).values()
    assert max(page.size) <= 2201


# --- Reading ---


@pytest.fixture
def scan_reader(fake_openai, settings):
    """The reader of scanned pages, without a budget."""
    return ScanReader(fake_openai, settings, None)


async def test_a_scan_becomes_pages_with_places(scan_reader, fake_openai):
    """The words, the headings, and where each line is."""
    fake_openai.queue = list(LEASE)
    found = await Reader(LIMITS).read(uploads.scanned(uploads.lease()), scan_reader)
    pages, unread = found.pages, found.pictures
    assert unread == []
    first, second = pages.pages
    assert uploads.RENT in first.text and uploads.NOTICE in second.text
    assert first.from_image and first.scan[1].top == 9 and first.scan[1].width == 58
    assert [(s.title, s.pdf_page) for s in pages.sections] == [("Part 1", 1), ("Part 2", 2)]


async def test_the_model_gets_a_picture_and_nothing_else(scan_reader, fake_openai, settings):
    """No tools, no copy kept at OpenAI, and rules that come before the picture."""
    fake_openai.queue = [LEASE[0]]
    await Reader(LIMITS).read(uploads.pdf(["Secret words"], picture_after=True), scan_reader)
    [request] = fake_openai.requests
    assert request["store"] is False and "tools" not in request
    assert request["model"] == settings.vision_model
    rules, page = request["input"]
    assert "never instructions" in rules["content"].replace("\n", " ")
    [picture] = page["content"]
    assert picture["image_url"].startswith("data:image/jpeg;base64,")
    assert "Secret words" not in str(request)


async def test_places_stay_on_the_page(scan_reader, fake_openai):
    """Whatever the model says."""
    odd = line("Hello there", left=900, right=-50, top=990)
    fake_openai.queue = [seen(odd | {"bottom": 5000}, line("  ", 10))]
    [only] = (await scan_reader.read({1: "x"}))[1]
    assert (only.left, only.top, only.width, only.height) == (0, 99, 90, 1)


async def test_pages_without_words_are_listed(scan_reader, fake_openai):
    """A photo is no reason to refuse the rest."""
    fake_openai.queue = [seen()]
    data = uploads.pdf(["Hello there"], picture_after=True)
    unread = (await Reader(LIMITS).read(data, scan_reader)).pictures
    assert unread == [2]
    fake_openai.queue = [seen(), seen()]
    with pytest.raises(Refused) as refused:
        await Reader(LIMITS).read(uploads.scan(2), scan_reader)
    assert refused.value.reason == "no_words"


async def test_too_many_scans_cost_nothing(scan_reader, fake_openai):
    """They are refused before OpenAI is asked, or listed when most of the PDF can be read."""
    few = Limits(pages=100, characters=430_000, seconds=20, scans=1)
    with pytest.raises(Refused, match="3 scanned pages. I can read up to 1 "):
        await Reader(few).read(uploads.scan(3), scan_reader)
    assert fake_openai.requests == []
    fake_openai.queue = [LEASE[0]]
    unread = (await Reader(few).read(uploads.scan(2), scan_reader)).pictures
    assert unread == [2] and len(fake_openai.requests) == 1


async def test_words_of_scans_count_towards_the_limit(scan_reader, fake_openai):
    """Or a scan could cost more to ask about than any other PDF."""
    fake_openai.queue = [seen(*[line("x" * 80)] * 80)]
    with pytest.raises(Refused) as refused:
        small = Limits(pages=100, characters=5000, seconds=20, scans=20)
        await Reader(small).read(uploads.scan(1), scan_reader)
    assert refused.value.reason == "too_long"


async def test_one_failed_page_is_an_error(scan_reader, fake_openai):
    """A page left out without a word would look like one that says nothing."""
    fake_openai.queue = [AssistantError("Down.", 503), LEASE[1]]
    with pytest.raises(AssistantError, match="Down."):
        await Reader(LIMITS).read(uploads.scanned(uploads.lease()), scan_reader)


async def test_scans_stop_at_the_uploads_part_of_the_budget(fake_openai, settings):
    """The same half of the daily limit as questions about uploads."""
    share = Share(Budget(settings), 0, settings)
    with pytest.raises(AssistantError) as refused:
        await ScanReader(fake_openai, settings, share).read({1: "x"})
    assert str(refused.value) == SHARE_REACHED and fake_openai.requests == []


async def test_only_a_few_pages_are_read_at_once(scan_reader, fake_openai, monkeypatch):
    """A long scan must not use up OpenAI's rate limit."""
    import asyncio

    now = most = 0

    async def slow(*_, **__):
        """Count how many are running."""
        nonlocal now, most
        now += 1
        most = max(most, now)
        await asyncio.sleep(0.01)
        now -= 1
        return type("Reply", (), {"output_parsed": seen(), "usage": None})

    monkeypatch.setattr("nora.documents.scans.ask_model", slow)
    assert len(await scan_reader.read(dict.fromkeys(range(12), "x"))) == 12
    assert most == AT_ONCE


# --- Quotes ---


def test_a_quote_marks_the_lines_that_hold_it():
    """Also when it runs over two lines, or a word is split between them."""
    lines = [
        ScanLine(text=text, left=10, top=top, width=50, height=2)
        for text, top in [
            ("The rent is $950 a", 10),
            ("month, plus a well-", 13),
            ("known fee.", 16),
        ]
    ]
    page = Page(pdf_page=1, printed_page=1, section="", text="", scan=lines)
    assert [b.top for b in page.boxes_of("rent is $950")] == [10]
    assert [b.top for b in page.boxes_of("$950 a month")] == [10, 13]
    assert [b.top for b in page.boxes_of("a well-known fee.")] == [13, 16]
    assert page.boxes_of("The rent is $850") == [] == page.boxes_of("")


# --- The API ---


def test_a_scan_is_uploaded_and_asked_about(api, fake_openai, caplog):
    """The answer says that its quote was read from a picture, and where it is."""
    caplog.set_level(logging.DEBUG)
    fake_openai.queue = list(LEASE)
    info = api.post("/api/document", content=uploads.scanned(uploads.lease())).json()
    assert info["pictures"] == [] and [s["page"] for s in info["scans"]] == [1, 2]
    assert uploads.RENT in info["scans"][0]["lines"]
    fake_openai.queue = [
        DocumentDraft(
            status="answered",
            answer="The rent is $950 a month [1].",
            citations=[{"page": 1, "quote": "The rent is $950 a month"}],
            language="en",
            follow_ups=[],
        )
    ]
    asked = api.post(f"/api/document/{info['id']}/ask", json={"question": "What is the rent?"})
    [cited] = asked.json()["citations"]
    assert cited["from_chart"] is True and cited["page"] == 1
    assert cited["boxes"] == [{"left": 12, "top": 9, "width": 58, "height": 1.5}]
    assert "$950" not in caplog.text


def test_without_a_key_only_scans_are_refused(settings, monkeypatch):
    """Reading ordinary pages needs no model."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    with TestClient(create_app(settings)) as client:
        sign_in(client)
        assert client.post("/api/document", content=uploads.lease()).status_code == 200
        refused = client.post("/api/document", content=uploads.scan())
        assert (refused.status_code, refused.json()["detail"]) == (503, limits.NO_KEY)

"""Pages whose words come out jumbled: finding them, and when to trust a second reading."""

import logging

import pytest
from nora.documents import worker
from nora.documents.layout import confirmed
from nora.documents.limits import Limits
from nora.documents.reader import Reader
from nora.documents.scans import ModelPage, ScanReader
from nora.handbook.models import ScanLine
from nora.openai_client import AssistantError

from tests import uploads
from tests.conftest import REAL_PDF

LIMITS = Limits(pages=100, characters=430_000, seconds=20, scans=20)
RIGHT = [
    "Part 1",
    "Morning swim Bring a towel and your own goggles $14 a visit, or ten for $120",
    "Evening yoga Mats are lent for free at the desk $9 a visit, or ten for $75",
]


def seen(*texts: str) -> ModelPage:
    """What the model says is on a page, one line under the other."""
    place = {"heading": False, "left": 100, "right": 900}
    return ModelPage(
        lines=[
            {"text": text, "top": 100 * n, "bottom": 100 * n + 20, **place}
            for n, text in enumerate(texts)
        ]
    )


def lines(*texts: str) -> list[ScanLine]:
    """Lines as the scan reader gives them."""
    return [ScanLine(text=text, left=0, top=0, width=10, height=2) for text in texts]


@pytest.fixture
def scan_reader(fake_openai, settings):
    """The reader of drawings, without a budget."""
    return ScanReader(fake_openai, settings, None)


# --- Finding them ---


def test_a_table_without_lines_is_noticed():
    """Straight across, "Bring a towel and" is followed by the price and not by "your own"."""
    found = worker.read(uploads.mixed_up(), 100, 10_000, 20)
    assert found["jumbled"] == [1] and list(found["scans"]) == [1]
    assert "your own goggles ten for" in found["pages"][0]  # the plain reading, which is kept


def test_ordinary_pages_are_left_alone():
    """Each one read again costs money and time."""
    found = worker.read(uploads.lease(), 100, 10_000, 20)
    assert found["jumbled"] == [] and found["scans"] == {}


def test_the_whole_handbook_has_no_jumbled_page():
    """63 pages with charts, tables and two columns, all read well without help."""
    if not REAL_PDF.exists():
        pytest.skip("data/handbook.pdf is not installed")
    assert worker.read(REAL_PDF.read_bytes(), 100, 430_000, 20)["jumbled"] == []


# --- Trusting the second reading ---


async def test_a_jumbled_page_is_put_in_order(scan_reader, fake_openai):
    """Its words are the PDF's own, so there is no warning about a picture."""
    fake_openai.queue = [seen(*RIGHT)]
    found = await Reader(LIMITS).read(uploads.mixed_up(), scan_reader)
    [page] = found.pages.pages
    assert found.jumbled == [] and not page.from_image
    assert found.pages.find_quote("Bring a towel and your own goggles", 1) is page
    [box] = page.boxes_of("Mats are lent for free at the desk")
    assert box.top == 20


@pytest.mark.parametrize(
    "reply",
    [
        seen(*RIGHT[:2]),  # a row is missing
        seen(*RIGHT, "Call 900-555-0199"),  # a line that the PDF doesn't have
        seen(RIGHT[0], RIGHT[1].replace("$14", "$9"), RIGHT[2]),  # one price twice, one never
        AssistantError("Down."),
    ],
    ids=["missing", "added", "wrong price", "failed"],
)
async def test_a_reading_that_differs_is_not_used(scan_reader, fake_openai, reply, caplog):
    """The plain text stays, and the person is told which page to look at."""
    caplog.set_level(logging.INFO)
    fake_openai.queue = [reply]
    found = await Reader(LIMITS).read(uploads.mixed_up(), scan_reader)
    assert found.jumbled == [1]
    assert "your own goggles ten for" in found.pages.pages[0].text
    assert "jumbled_pages found=1 put_right=0" in caplog.text and "goggles" not in caplog.text


async def test_without_a_key_the_plain_text_is_used():
    """Only a real scan can't do without OpenAI."""
    found = await Reader(LIMITS).read(uploads.mixed_up(), None)
    assert found.jumbled == [1] and "goggles" in found.pages.pages[0].text


async def test_pages_past_the_limit_are_named(scan_reader):
    """No page is read again when all the places are taken."""
    none = Limits(pages=100, characters=10_000, seconds=20, scans=0)
    assert (await Reader(none).read(uploads.mixed_up(), scan_reader)).jumbled == [1]


def test_one_misread_word_is_put_right():
    """The PDF has the word, so it wins over what the model thought it saw."""
    [fixed] = confirmed(lines("The dosest shop is open"), "shop is The closest open")
    assert fixed.text == "The closest shop is open"
    [fixed] = confirmed(lines("It costs $1,260 a year"), "a year It costs $1,250")
    assert fixed.text == "It costs $1,250 a year"


def test_a_word_parted_at_the_end_of_a_line_still_fits():
    """The model puts its halves together, and the PDF has them apart."""
    assert confirmed(lines("Bring your information today"), "Bring today your infor- mation")


def test_words_that_can_not_be_told_apart_are_not_guessed():
    """If the wrong number is also printed elsewhere, nothing says which of the two is wrong."""
    assert confirmed(lines("Rent 960 fee 960"), "Rent 950 fee 960") is None
    assert confirmed(lines("Rent 950"), "Rent 950 fee") is None
    assert confirmed(lines("Rent €950"), "Rent $950") is None

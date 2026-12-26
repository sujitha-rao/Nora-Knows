"""Reading the PDF: pages, columns, sections, and finding quotes."""

import json
import re
from pathlib import Path

import pytest
from nora.handbook.ingest import IngestError, ingest
from nora.handbook.models import normalize


def test_pages_sections_and_numbers(small_handbook):
    """Each page knows its printed number and section."""
    assert [(p.printed_page, p.section) for p in small_handbook.pages] == [
        (None, "Sample Plan"),
        (1, "Rides"),
        (2, "Babies"),
    ]


def test_columns_are_read_one_at_a_time(small_handbook):
    """Side-by-side columns must not be mixed into one sentence."""
    page = small_handbook.by_printed_page[2]
    assert "add your baby to your medical card within 45 days of birth" in page.normalized
    assert "apply for a new medical card within 45 days of birth" in page.normalized


def test_find_quote_corrects_the_page(small_handbook):
    """A quote is found even when the page number is wrong."""
    assert small_handbook.find_quote("You get a $25 monthly allowance", near=2).printed_page == 1
    assert small_handbook.find_quote("You get a $99 monthly allowance", near=1) is None


def test_very_short_quotes_do_not_count(small_handbook):
    """A few common letters are not evidence."""
    assert small_handbook.find_quote("a", near=1) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("You’ll  need\n“this”", 'you\'ll need "this"'),
        ("out-\nof-network", "out-of-network"),
        ("1‐866‐329", "1-866-329"),
        ("• First • Second", "first second"),
    ],
)
def test_normalize(raw, expected):
    """Differences in spacing, case and punctuation do not hide a match."""
    assert normalize(raw) == expected


def test_missing_pdf_explains_itself(tmp_path):
    """The error says where to get the file."""
    with pytest.raises(IngestError, match="README"):
        ingest(tmp_path / "nothing.pdf")


def test_transcripts_for_another_edition_are_ignored(small_pdf, tmp_path):
    """Old chart text must not be mixed with a new handbook."""
    path = tmp_path / "charts.json"
    path.write_text(json.dumps({"handbook_sha256": "other", "pages": {"2": ["wrong"]}}))
    assert "wrong" not in ingest(small_pdf, path).as_prompt()


# The real handbook, when it is installed.


def test_real_handbook_is_complete(real_handbook):
    """Every page of Aetna's handbook was read."""
    assert len(real_handbook.pages) == 63
    assert list(real_handbook.by_printed_page) == list(range(1, 62))
    assert all(p.text for p in real_handbook.by_printed_page.values())
    assert [p.printed_page for p in real_handbook.pages if p.from_image] == [23, 24]


@pytest.mark.parametrize(
    ("page", "text"),
    [
        (25, "add your baby to your medical card within 45 days of birth"),
        (31, "allowance toward eyeglasses at a retail store. if the eyeglasses you choose"),
        (34, "at least two (2) business days in advance"),
        (23, "lead screening, standard: at 12 and 24 months"),
    ],
)
def test_real_handbook_reads_in_order(real_handbook, page, text):
    """Sentences on the trickiest pages come out whole."""
    assert text in real_handbook.by_printed_page[page].normalized


def test_sections_point_to_their_pages(small_handbook):
    """Each heading leads to the page it is printed on."""
    found = [(s.title, s.level, s.printed_page, s.pdf_page) for s in small_handbook.sections]
    assert found == [("Rides", 1, 1, 2), ("Babies", 1, 2, 3)]


def test_real_sections(real_handbook):
    """Headings of every size in Aetna's handbook are found, in reading order."""
    pages = {(s.title, s.level): s.printed_page for s in real_handbook.sections}
    assert pages[("Dental services", 1)] == 30
    assert pages[("Over-the-Counter benefit", 2)] == 33
    assert pages[("State Fair Hearing", 2)] == 47
    wrapped = "Early and Periodic Screening, Diagnostic and Treatment program"
    assert pages[(wrapped, 1)] == 21
    order = [(s.pdf_page, s.top) for s in real_handbook.sections]
    assert order == sorted(order)


def test_the_sample_card_can_be_quoted(real_handbook):
    """The words on the sample ID card are a picture, so they are kept apart from the page's own."""
    page = real_handbook.by_printed_page[8]
    assert real_handbook.find_quote("RxBIN: 610591", near=1) is page
    assert page.picture_with("RxBIN: 610591").title == "Sample Member ID card, front"
    assert page.picture_with("Payer ID: 68024").title == "Sample Member ID card, back"
    assert page.picture_with("You should always carry your card with you.") is None
    # What we say about it is for the model to read, and never the handbook's own words.
    assert real_handbook.find_quote("Your own card shows yours", near=8) is None
    assert "610591" not in page.text and 'title="Sample Member ID card, front"' in page.as_prompt()


def test_real_tables_are_read_as_tables(real_handbook):
    """Each label comes before its own entry, and lists side by side are not mixed."""
    visits = real_handbook.by_printed_page[16].normalized
    assert "routine visit within five (5) weeks for infants under age 6 months" in visits
    assert "second trimester every week third trimester" in visits
    checkups = real_handbook.by_printed_page[22].normalized
    assert "6 months 9 months 1 to 3 years old 12 months" in checkups
    assert "3 to 20 years old annually" in checkups


def test_a_page_with_a_table_keeps_the_rest_of_its_words(real_handbook):
    """Reading a table apart must not lose or repeat anything else."""
    page = real_handbook.by_printed_page[22]
    assert page.text.startswith("How often should my child receive")
    assert page.normalized.count("what will the doctor do") == 1
    assert "blood lead screening test" in page.normalized


def test_sign_in_picture_quotes_the_handbook(real_handbook):
    """The picture on the first page shows two sentences as proof, so they must be on that page."""
    scene = Path(__file__).parents[2] / "frontend/src/components/Scene.tsx"
    story = scene.read_text().split("const HANDBOOK")[1].split("const OWN_PDF")[0]
    quotes = re.findall(r'"([^"]+)"', story.split("quotes:")[1].split("answer:")[0])
    page = int(re.search(r"page: (\d+)", story)[1])
    assert len(quotes) == 2
    words = " ".join(real_handbook.by_printed_page[page].text.split())
    assert all(quote in words for quote in quotes)

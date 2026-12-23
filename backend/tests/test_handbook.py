import json

import pytest
from nora.handbook.ingest import IngestError, ingest
from nora.handbook.models import normalize


def test_pages_sections_and_numbers(small_handbook):
    assert [(p.printed_page, p.section) for p in small_handbook.pages] == [
        (None, "Sample Plan"),
        (1, "Rides"),
        (2, "Babies"),
    ]


def test_columns_are_read_one_at_a_time(small_handbook):
    page = small_handbook.by_printed_page[2]
    assert "add your baby to your medical card within 45 days of birth" in page.normalized
    assert "apply for a new medical card within 45 days of birth" in page.normalized


def test_find_quote_corrects_the_page(small_handbook):
    assert small_handbook.find_quote("You get a $25 monthly allowance", near=2).printed_page == 1
    assert small_handbook.find_quote("You get a $99 monthly allowance", near=1) is None


def test_very_short_quotes_do_not_count(small_handbook):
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
    assert normalize(raw) == expected


def test_missing_pdf_explains_itself(tmp_path):
    with pytest.raises(IngestError, match="README"):
        ingest(tmp_path / "nothing.pdf")


def test_transcripts_for_another_edition_are_ignored(small_pdf, tmp_path):
    path = tmp_path / "charts.json"
    path.write_text(json.dumps({"handbook_sha256": "other", "pages": {"2": ["wrong"]}}))
    assert "wrong" not in ingest(small_pdf, path).as_prompt()


# The real handbook, when it is installed.


def test_real_handbook_is_complete(real_handbook):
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
    assert text in real_handbook.by_printed_page[page].normalized

"""The drafted appeal letter: what code fills in, and what the model may not change."""

import pytest
from nora.appeals import ADDRESS, EMAIL, FAX, SEND_PAGE, ModelReason, adds_numbers

BODY = {
    "letter_date": "2026-12-01",
    "service": "12 physical therapy visits",
    "reason": "i cant climb stairs, need 12 visits",
    "keep_services": True,
}


def test_letter_has_the_facts_and_leaves_personal_details_blank(api, fake_openai):
    """Dates and requests come from code, and names are never asked for."""
    fake_openai.queue = [ModelReason(paragraph="I cannot climb stairs, so I need 12 visits.")]
    letter = api.post("/api/appeal", json=BODY).json()
    for part in ("Tuesday, December 1, 2026", "12 physical therapy visits", "[your full name]"):
        assert part in letter["text"]
    assert "I cannot climb stairs, so I need 12 visits." in letter["text"]
    assert "stay the same while you review" in letter["text"]
    assert fake_openai.requests[0]["store"] is False


def test_an_invented_number_brings_back_the_members_own_words(api, fake_openai):
    """A made-up detail in an appeal could hurt the member, so it is dropped."""
    fake_openai.queue = [ModelReason(paragraph="I have had 3 surgeries and need 12 visits.")]
    text = api.post("/api/appeal", json=BODY).json()["text"]
    assert "surgeries" not in text and BODY["reason"] in text


def test_an_empty_form_still_gives_a_letter_without_calling_openai(api, fake_openai):
    """The blanks show the member what to add."""
    text = api.post("/api/appeal", json={"letter_date": "2026-12-01"}).json()["text"]
    assert "[why you disagree]" in text and "stay the same" not in text
    assert fake_openai.requests == []


@pytest.mark.parametrize(
    ("rewrite", "original", "expected"),
    [("I need 12 visits", "need 12", False), ("I need 3 visits", "need some", True)],
)
def test_adds_numbers(rewrite, original, expected):
    """Only numbers the member did not give count as added."""
    assert adds_numbers(rewrite, original) is expected


def test_where_to_send_it_matches_the_handbook(real_handbook):
    """Fails if a new edition changes the address, fax or email."""
    page = real_handbook.by_printed_page[SEND_PAGE].text
    assert "\n".join(ADDRESS) in page
    assert FAX in page and EMAIL in page

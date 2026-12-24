"""The drafted appeal letter: what code fills in, and what the model may not change."""

import pytest
from nora.appeals import ADDRESS, EMAIL, FAX, SEND_PAGE, ModelReason, NumberWord, numbers_in

BODY = {
    "letter_date": "2026-12-01",
    "service": "12 physical therapy visits",
    "reason": "i cant climb stairs, need 12 visits",
    "keep_services": True,
}


def tidied(**changes) -> ModelReason:
    """What the model gives back, with any fields changed."""
    base = {
        "crisis": False,
        "number_words": [],
        "service": "12 physical therapy visits",
        "paragraph": "I cannot climb stairs, so I need 12 visits.",
    }
    return ModelReason.model_validate({**base, **changes})


def test_letter_has_the_facts_and_leaves_personal_details_blank(api, fake_openai):
    """Dates and requests come from code, and names are never asked for."""
    fake_openai.queue = [tidied()]
    letter = api.post("/api/appeal", json=BODY).json()
    for part in ("Tuesday, December 1, 2026", "12 physical therapy visits", "[your full name]"):
        assert part in letter["text"]
    assert "I cannot climb stairs, so I need 12 visits." in letter["text"]
    assert "stay the same while you review" in letter["text"]
    assert letter["crisis"] is False
    assert fake_openai.requests[0]["store"] is False


def test_an_invented_number_brings_back_the_members_own_words(api, fake_openai):
    """A made-up detail in an appeal could hurt the member, so it is dropped."""
    fake_openai.queue = [tidied(paragraph="I have had 3 surgeries and need 12 visits.")]
    text = api.post("/api/appeal", json=BODY).json()["text"]
    assert "surgeries" not in text and BODY["reason"] in text


def test_an_empty_form_still_gives_a_letter_without_calling_openai(api, fake_openai):
    """The blanks show the member what to add."""
    text = api.post("/api/appeal", json={"letter_date": "2026-12-01"}).json()["text"]
    assert "[why you disagree]" in text and "stay the same" not in text
    assert fake_openai.requests == []


def test_both_boxes_are_put_into_english(api, fake_openai):
    """The people who decide the appeal may not read the member's language."""
    fake_openai.queue = [tidied(service="Knee surgery", paragraph="I fell 3 weeks ago.")]
    body = {"letter_date": "2026-12-01", "service": "膝盖手术", "reason": "我三周前摔倒了"}
    text = api.post("/api/appeal", json=body).json()["text"]
    assert "Knee surgery" in text and "I fell 3 weeks ago." in text
    assert text.isascii()


@pytest.mark.parametrize("paragraph", [None, "I still need this care.", "I need it 9 times."])
def test_a_threat_of_self_harm_is_flagged_and_kept_out(api, fake_openai, paragraph):
    """Help comes first, and the threat must not reach the plan, even when a check fails."""
    fake_openai.queue = [tidied(crisis=True, paragraph=paragraph)]
    body = {**BODY, "reason": "if you dont approve this im going to kill myself"}
    letter = api.post("/api/appeal", json=body).json()
    assert letter["crisis"] is True
    assert "kill" not in letter["text"]


@pytest.mark.parametrize(
    ("text", "words", "expected"),
    [
        ("need 12", [], {12}),
        ("三周前", [], {3}),
        ("hace tres semanas", [NumberWord(word="tres", value=3)], {3}),
        ("I need some", [NumberWord(word="nine", value=9)], set()),
    ],
)
def test_numbers_in(text, words, expected):
    """A number word counts only if the member really wrote it."""
    assert numbers_in(text, words) == expected


def test_where_to_send_it_matches_the_handbook(real_handbook):
    """Fails if a new edition changes the address, fax or email."""
    page = real_handbook.by_printed_page[SEND_PAGE].text
    assert "\n".join(ADDRESS) in page
    assert FAX in page and EMAIL in page

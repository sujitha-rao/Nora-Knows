"""Promises about appeal answers: whole quotes, how to keep a service, and what it may cost."""

import pytest
from nora.answers.engine import AnswerEngine
from nora.answers.keeping import (
    APPEAL_PAGE,
    APPEAL_QUOTE,
    HEARING_PAGE,
    HEARING_QUOTE,
    OFFER,
    OFFER_PAGE,
    OFFER_QUOTE,
    WARNING,
)
from nora.answers.quotes import MAX_QUOTE_WORDS, _with_positions, complete
from nora.answers.schemas import CODES, MemberLetter
from nora.handbook.models import Handbook, Page, normalize

from tests.conftest import draft

# The layout of the real pages, line breaks included.
APPEALS = """\
Appeals
You may appeal within sixty (60) calendar days of the date on our Adverse
Benefit Determination letter. If you want your services to stay the same while you appeal,
you must say so when you appeal, and you must file your appeal no later than ten (10)
calendar days from the date on our Adverse Benefit Determination letter. The list below
includes examples of when you might want to file an appeal.
\u2022 Not approving or paying for a service
\u2022 Stopping a service that was approved before, or that your doctor asked for in the
last month
Phone: 1-866-329-4701
Office hours
We are open from 8 a.m. to 5 p.m. on weekdays, and Dr. Example answers calls about all of it."""
REVIEW = """\
If the decision does not change,
you may have to pay for the cost of the services you got during the appeal review."""
HEARINGS = """\
You can ask for a State Fair Hearing Appeal within one hundred-twenty
(120) calendar days of the date on the Decision Notice, but you must ask for a State Fair
Hearing Appeal within ten (10) calendar days of the date on the Decision Notice if you
want to continue your health care services. If you don\u2019t win your appeal, you may be
responsible for paying for the services provided to you during the appeal process."""
CUT = "you must file your appeal no later than ten (10) calendar days from the date"
WHOLE = f"{CUT} on our Adverse Benefit Determination letter."


def page(text: str, number: int = 44, **more) -> Page:
    """One made-up page."""
    return Page(pdf_page=number + 2, printed_page=number, section="Appeals", text=text, **more)


@pytest.fixture
def engine(fake_openai, settings):
    """The engine, with a handbook of three pages."""
    pages = [page(APPEALS), page(REVIEW, 46), page(HEARINGS, 47)]
    return AnswerEngine(fake_openai, Handbook(title="", sha256="", pages=pages), settings)


def cites(*quotes, at=44) -> list[dict]:
    """Citations as the model returns them."""
    return [{"page": at, "quote": q} for q in quotes]


# --- Whole quotes ---


async def test_a_quote_cut_short_is_finished(engine, fake_openai):
    """The highlight once stopped at "from the date", before saying which date."""
    fake_openai.queue = [draft(answer="You have 10 days [1].", citations=cites(CUT))]
    answer = await engine.ask("My service was denied. What can I do?", [])
    assert answer.citations[0].quote == WHOLE


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        (WHOLE, WHOLE),
        (WHOLE[:-1], WHOLE[:-1]),  # only the full stop is missing
        ("Not approving or paying", "Not approving or paying for a service"),  # one bullet only
        (
            "Stopping a service that was approved before",
            "Stopping a service that was approved before, or that your doctor asked for in the "
            "last month",
        ),
        ("Phone: 1-866-329-4701", "Phone: 1-866-329-4701"),  # not the heading below it
        (
            "We are open from 8 a.m.",
            "We are open from 8 a.m. to 5 p.m. on weekdays, and Dr. Example answers calls about "
            "all of it.",
        ),
        ("words that are not there", "words that are not there"),
    ],
)
def test_where_a_quote_ends(quote, expected):
    """Bullets, table rows, headings and short forms are not run together."""
    assert complete(quote, page(APPEALS), []) == expected


def test_a_highlight_does_not_cover_another():
    """The 120 days and the 10 days are one sentence, but two highlights."""
    first = "within one hundred-twenty (120) calendar days of the date on the Decision Notice"
    second = "within ten (10) calendar days of the date on the Decision Notice"
    assert complete(first, page(HEARINGS), [second]) == first


def test_a_quote_is_never_made_too_long():
    """A sentence that goes on and on is followed only to the next comma, or not at all."""
    more = "word " * 60
    text = page(f"Ask us for a ride at least two days ahead, and {more}.")
    assert complete("Ask us for a ride", text, []).endswith("at least two days ahead")
    assert complete("Ask us for a ride", page(f"Ask us for a ride {more}."), []) == (
        "Ask us for a ride"
    )


def test_charts_and_unfinished_pages_are_left_alone():
    """A chart has no sentences, and a highlight can't go onto the next page."""
    chart = page("At age 7 years: Vision. Hearing.", from_image=True)
    assert complete("At age 7 years", chart, []) == "At age 7 years"
    assert complete("this sentence goes", page("Here this sentence goes on"), []) == (
        "this sentence goes"
    )


def test_every_real_page_is_indexed_as_it_is_searched(real_handbook):
    """A letter out of place here would put the end of a quote in the wrong spot."""
    for real in real_handbook.pages:
        assert _with_positions(real.text)[0].strip() == normalize(real.text), real.pdf_page


def test_a_finished_quote_is_always_the_handbooks_own_words(real_handbook):
    """Cut every page at many places. Whatever comes back is on that page, and not too long."""
    for real in real_handbook.pages:
        words = real.text.split()
        for start in range(0, len(words) - 8, 5):
            cut = " ".join(words[start : start + 8])
            whole = complete(cut, real, [])
            assert normalize(whole) in real.normalized, (real.pdf_page, cut)
            assert len(whole.split()) <= MAX_QUOTE_WORDS


# --- What keeping a service may cost ---

KEEP = "File within 10 days to keep your visits going during the appeal [1]."


async def test_the_warning_is_added_without_a_second_call(engine, fake_openai):
    """The model said nothing about paying, so the code does, with the page that says it."""
    fake_openai.queue = [draft(answer=KEEP, citations=cites(WHOLE))]
    answer = await engine.ask("Can I keep my visits?", [])
    assert answer.verified and len(fake_openai.requests) == 1
    assert answer.answer.endswith(f"{WARNING['en']}[2]")
    assert answer.citations[1].page == APPEAL_PAGE


async def test_a_warning_already_given_is_not_repeated(engine, fake_openai):
    """The model's own words are better, when it has them."""
    said = f"{KEEP} You may have to pay for them if you lose [2]."
    both = cites(WHOLE) + cites(APPEAL_QUOTE, at=46)
    fake_openai.queue = [draft(answer=said, citations=both)]
    answer = await engine.ask("Can I keep my visits?", [])
    assert WARNING["en"] not in answer.answer and len(answer.citations) == 2


async def test_a_warning_without_its_page_gets_one(engine, fake_openai):
    """Said, but not backed up."""
    said = f"{KEEP} You may have to pay for them if you lose."
    fake_openai.queue = [draft(answer=said, citations=cites(WHOLE))]
    answer = await engine.ask("Can I keep my visits?", [])
    assert WARNING["en"] not in answer.answer
    assert [c.page for c in answer.citations] == [44, 46] and answer.answer.endswith("[2]")


async def test_the_warning_for_a_hearing(engine, fake_openai):
    """A State Fair Hearing has its own sentence, on its own page."""
    quote = "within ten (10) calendar days of the date on the Decision Notice"
    fake_openai.queue = [
        draft(answer="Ask within 10 days to keep your care [1].", citations=cites(quote, at=47))
    ]
    answer = await engine.ask("Can I keep my care during a hearing?", [])
    assert WARNING["en"] in answer.answer
    assert answer.citations[-1].quote == HEARING_QUOTE


async def test_the_warning_in_another_language(engine, fake_openai):
    """The English quotes show what a Spanish answer is about."""
    fake_openai.queue = [
        draft(
            answer="Pida en 10 d\u00edas que sigan sus servicios [1].",
            citations=cites(WHOLE),
            language="es",
        )
    ]
    answer = await engine.ask("\u00bfPuedo seguir con mis servicios?", [])
    assert WARNING["es"] in answer.answer


@pytest.mark.parametrize(
    ("text", "quote", "at"),
    [
        ("You have 60 days to appeal [1].", "You may appeal within sixty (60) calendar days", 44),
        (
            "You have 120 days to ask for a hearing [1].",
            "within one hundred-twenty (120) calendar days of the date on the Decision Notice",
            47,
        ),
    ],
)
async def test_other_appeal_answers_get_no_warning(engine, fake_openai, text, quote, at):
    """How long someone has to appeal says nothing about keeping a service."""
    fake_openai.queue = [draft(answer=text, citations=cites(quote, at=at))]
    answer = await engine.ask("How long do I have?", [])
    assert WARNING["en"] not in answer.answer and len(answer.citations) == 1


async def test_no_warning_once_it_is_too_late(engine, fake_openai):
    """After the 10 days a service can't be kept this way, so there is nothing to warn about."""
    letter = {"letter_type": "adverse_benefit_determination", "letter_date": "2026-01-02"}
    late = draft(
        answer="The 10 days to keep your services have passed [1].",
        citations=cites(WHOLE),
        letter={**letter, "waiver_services": False},
    )
    fake_openai.queue = [late, late]
    answer = await engine.ask("My letter is dated January 2, 2026. Can I keep my care?", [])
    assert WARNING["en"] not in answer.answer


# --- Telling someone whose service was denied that they can ask to keep it ---

APPEAL = "You can appeal within 60 days [1]."
SIXTY = "You may appeal within sixty (60) calendar days"


def denied(**changes):
    """A reply that forgot the 10 days, to someone who should hear about them."""
    return draft(
        **{"answer": APPEAL, "citations": cites(SIXTY), "may_keep_service": True, **changes}
    )


async def test_the_ten_days_are_added_with_the_warning(engine, fake_openai):
    """The shortest limit is never left out, and the cost always comes with it."""
    fake_openai.queue = [denied()]
    answer = await engine.ask("My service was denied. What can I do?", [])
    assert len(fake_openai.requests) == 1
    assert answer.answer.endswith(f"{OFFER['en']}[2] {WARNING['en']}[3]")
    assert [c.page for c in answer.citations] == [44, OFFER_PAGE, APPEAL_PAGE]


async def test_the_ten_days_are_not_said_twice(engine, fake_openai):
    """The model's own sentence is enough."""
    said = f"{APPEAL} {KEEP.replace('[1]', '[2]')}"
    fake_openai.queue = [denied(answer=said, citations=cites(SIXTY, WHOLE))]
    answer = await engine.ask("My service was denied. What can I do?", [])
    assert OFFER["en"] not in answer.answer and WARNING["en"] in answer.answer


async def test_the_ten_days_in_another_language(engine, fake_openai):
    """Both sentences come in the language of the answer."""
    fake_openai.queue = [denied(answer="Puede apelar en 60 d\u00edas [1].", language="es")]
    answer = await engine.ask("Me negaron un servicio", [])
    assert OFFER["es"] in answer.answer and WARNING["es"] in answer.answer


@pytest.mark.parametrize(
    "letter",
    [
        {"letter_type": "adverse_benefit_determination", "letter_date": "2026-01-02"},  # too late
        {"letter_type": "adverse_benefit_determination", "favorable": True},
        {"letter_type": "appeal_decision_notice"},  # that one leads to a hearing
    ],
)
async def test_no_ten_days_when_the_letter_rules_it_out(engine, fake_openai, letter):
    """What is known of their letter beats what the model thinks."""
    fake_openai.queue = [denied()]
    answer = await engine.ask("What can I do?", [], letter=MemberLetter(**letter))
    assert OFFER["en"] not in answer.answer and WARNING["en"] not in answer.answer


async def test_no_ten_days_unless_the_model_says_they_fit(engine, fake_openai):
    """A denied claim, or a service nobody was getting, has nothing to keep."""
    fake_openai.queue = [denied(may_keep_service=False)]
    answer = await engine.ask("My claim was denied. What can I do?", [])
    assert OFFER["en"] not in answer.answer


def test_the_real_handbook_says_it(real_handbook):
    """A new edition that changes these words must fail here."""
    for number, quote in (
        (APPEAL_PAGE, APPEAL_QUOTE),
        (HEARING_PAGE, HEARING_QUOTE),
        (OFFER_PAGE, OFFER_QUOTE),
    ):
        assert real_handbook.find_quote(quote, near=number).printed_page == number


def test_every_language_has_the_warning():
    """One for each language on the list."""
    assert WARNING.keys() == OFFER.keys() == set(CODES.values())

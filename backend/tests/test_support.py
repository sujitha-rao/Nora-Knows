"""Comparing each sentence of an answer with its quotes, and what happens when one goes too far."""

import pytest
import yaml
from nora.answers.engine import AnswerEngine
from nora.answers.keeping import OFFER
from nora.answers.schemas import Citation, Passage
from nora.answers.support import (
    ONLY_QUOTES,
    RISKY,
    SentenceCheck,
    SupportReport,
    Verdict,
    only_quotes,
    pages_about,
    sentences,
)
from nora.config import ROOT
from nora.openai_client import AssistantError

from tests.conftest import draft


@pytest.fixture
def engine(fake_openai, small_handbook, settings):
    """The answer engine with a stand-in for OpenAI."""
    return AnswerEngine(fake_openai, small_handbook, settings)


def report(verdict: Verdict, sentence: int = 1) -> SupportReport:
    """The small model's reply about one sentence."""
    check = SentenceCheck(sentence=sentence, evidence="two business days", verdict=verdict)
    return SupportReport(checks=[check])


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Rides are free[1]. Call us.", ["Rides are free[1].", "Call us."]),
        ("Call by 5 p.m. on Monday. Then wait.", ["Call by 5 p.m. on Monday.", "Then wait."]),
        ("Open to 5 p.m. Monday[1].", ["Open to 5 p.m. Monday[1]."]),
        ("Rides are free.[1] Call us.", ["Rides are free.[1]", "Call us."]),
        ("- One[1]\n- Two", ["One[1]", "Two"]),
        ("Sí. ¿Necesita más?", ["Sí.", "¿Necesita más?"]),
        ("", []),
    ],
)
def test_an_answer_is_split_into_sentences(answer, expected):
    """Each one keeps its markers, and short forms don't end it."""
    assert sentences(answer) == expected


async def test_a_backed_up_answer_needs_no_second_draft(engine, fake_openai):
    """The usual case: one draft and one small check."""
    fake_openai.queue = [draft()]
    assert (await engine.ask("Ride?", [])).verified
    assert (len(fake_openai.requests), len(fake_openai.support_requests)) == (1, 1)
    sent = fake_openai.support_requests[0]
    assert sent["store"] is False and "before your visit" in sent["input"][1]["content"]


async def test_a_contradicted_sentence_is_fixed(engine, fake_openai):
    """The model is told which sentence was wrong and what the handbook says."""
    fake_openai.queue = [draft(answer="Call two hours ahead."), draft()]
    fake_openai.support_queue = [report(Verdict.WRONG)]
    answer = await engine.ask("Ride?", [])
    assert answer.verified and "business days" in answer.answer
    told = fake_openai.requests[1]["input"][-1]["content"]
    assert "Call two hours ahead" in told and "two business days" in told


async def test_an_answer_contradicted_twice_is_withheld(engine, fake_openai):
    """It must never reach the member."""
    fake_openai.queue = [draft(answer="Call two hours ahead.")] * 2
    fake_openai.support_queue = [report(Verdict.WRONG)] * 2
    answer = await engine.ask("Ride?", [])
    assert not answer.verified and "two hours" not in answer.answer
    assert len(fake_openai.requests) == 2


async def test_a_remark_beyond_the_quote_gets_one_try_but_is_not_withheld(engine, fake_openai):
    """The small model can be wrong about these, so they don't cost the member an answer."""
    fake_openai.queue = [draft(), draft()]
    fake_openai.support_queue = [report(Verdict.NOT_STATED)] * 2
    assert (await engine.ask("Ride?", [])).verified
    assert len(fake_openai.requests) == 2


async def test_a_worse_second_draft_does_not_replace_a_good_first_one(engine, fake_openai):
    """If the fix breaks a quote, the first answer stands, unless it was contradicted."""
    broken = draft(citations=[{"page": 1, "quote": "words that are nowhere in it"}])
    for verdict, kept in ((Verdict.NOT_STATED, True), (Verdict.WRONG, False)):
        fake_openai.queue = [draft(), broken]
        fake_openai.support_queue = [report(verdict)]
        assert (await engine.ask("Ride?", [])).verified is kept


DOWN = AssistantError("down")


@pytest.mark.parametrize("error", [DOWN, TimeoutError()])
async def test_a_failed_check_is_tried_again(engine, fake_openai, error):
    """One slow reply must not cost the member an answer, or let a wrong one through."""
    fake_openai.queue = [draft()]
    fake_openai.support_queue = [error]
    answer = await engine.ask("Ride?", [])
    assert (answer.support, len(fake_openai.support_requests)) == ("checked", 2)
    assert fake_openai.claim_requests == []  # asked only when the check can't run
    fake_openai.queue = [draft(answer="Call two hours ahead."), draft()]
    fake_openai.support_queue = [error, report(Verdict.WRONG)]
    assert "business days" in (await engine.ask("Ride?", [])).answer


@pytest.mark.parametrize(
    "claims", [[one] for one in sorted(RISKY)] + [["contact", "cost"], [], DOWN]
)
async def test_a_risky_answer_that_was_not_checked_gives_way_to_its_quotes(
    engine, fake_openai, caplog, claims
):
    """It counts as risky too if nobody can say what kinds of fact it states."""
    fake_openai.queue = [draft(answer="Zebra: call two hours ahead.")]
    fake_openai.claims = claims
    fake_openai.support_queue = [DOWN, DOWN]
    answer = await engine.ask("Ride?", [])
    assert (answer.support, answer.verified) == ("quotes_only", True)
    assert answer.answer == (
        f'{ONLY_QUOTES}\n- Page 1: "at least two business days before your visit" [1]'
    )
    assert answer.citations[0].page == 1
    assert "answer_not_compared shown=quotes_only" in caplog.text and "Zebra" not in caplog.text


async def test_another_answer_that_was_not_checked_says_so(engine, fake_openai):
    """A phone number was already compared by code, so it can be shown with a notice."""
    fake_openai.queue = [draft()]
    fake_openai.claims = ["contact"]
    fake_openai.support_queue = [DOWN, DOWN]
    answer = await engine.ask("Ride?", [])
    assert answer.support == "unchecked" and answer.answer.startswith("Call 1-800-555-0100")


async def test_a_corrected_answer_that_was_not_checked_gives_way_to_its_quotes(engine, fake_openai):
    """The first draft was wrong, so the second needs proof whatever it is about."""
    fake_openai.queue = [draft(answer="Call two hours ahead."), draft()]
    fake_openai.claims = ["contact"]
    fake_openai.support_queue = [report(Verdict.WRONG), DOWN, DOWN]
    assert (await engine.ask("Ride?", [])).support == "quotes_only"


async def test_a_checked_first_draft_beats_an_unchecked_second_one(engine, fake_openai):
    """A small doubt is better than no check at all."""
    fake_openai.queue = [draft(answer="Call two business days ahead."), draft()]
    fake_openai.support_queue = [report(Verdict.NOT_STATED), DOWN, DOWN]
    answer = await engine.ask("Ride?", [])
    assert (answer.support, answer.answer) == ("checked", "Call two business days ahead.[1]")


def test_quotes_say_where_they_are_from():
    """A cover has no number, and the words of a picture are our transcript."""
    cited = Citation(page=None, pdf_page=1, section="Cover", quote="Sample\nPlan")
    chart = Citation(page=23, pdf_page=25, section="Kids", quote="At 1 month.", from_chart=True)
    assert only_quotes([cited, chart]).splitlines()[1:] == [
        '- Cover: "Sample Plan" [1]',
        '- Page 23, read from a picture: "At 1 month." [2]',
    ]


async def test_it_leaves_help_alone_and_can_be_switched_off(fake_openai, small_handbook, settings):
    """An emergency must not wait for it, and the owner can turn it off."""
    fake_openai.queue = [draft(status="emergency", answer="Call 911 now."), draft()]
    await AnswerEngine(fake_openai, small_handbook, settings).ask("chest pain", [])
    off = settings.model_copy(update={"support_check": False})
    await AnswerEngine(fake_openai, small_handbook, off).ask("Ride?", [])
    assert fake_openai.support_requests == []


async def test_a_sentence_number_that_does_not_exist_is_ignored(engine, fake_openai):
    """The small model's reply is not trusted either."""
    fake_openai.queue = [draft()]
    fake_openai.support_queue = [report(Verdict.WRONG, sentence=9)]
    assert (await engine.ask("Ride?", [])).verified


async def test_the_log_holds_no_words(engine, fake_openai, caplog):
    """A sentence can repeat what the member said."""
    fake_openai.queue = [draft(answer="Zebra two hours ahead.")] * 2
    fake_openai.support_queue = [report(Verdict.WRONG)] * 2
    await engine.ask("Ride?", [])
    assert "support_check wrong=1" in caplog.text and "Zebra" not in caplog.text


def test_every_pair_quotes_its_page(real_handbook):
    """The accuracy cases must rest on real quotes, and hold some that were never tuned on."""
    cases = yaml.safe_load((ROOT / "evals" / "support.yaml").read_text())
    for case in cases:
        found = real_handbook.find_quote(case["quote"], near=case["page"])
        assert found and found.printed_page == case["page"], case["quote"]
    assert sum(bool(case.get("held_out")) for case in cases) >= 10


async def test_our_own_fixed_sentences_are_not_judged(engine, fake_openai):
    """Code adds them, so a new draft could not fix them."""
    fake_openai.queue = [draft()]
    checker, cited = engine._support, (await engine.ask("Ride?", [])).citations
    await checker.doubts(f"Rides are free[1]. {OFFER['es']}[1]", cited)
    sent = fake_openai.support_requests[-1]["input"][1]["content"]
    assert "Rides are free[1]." in sent and "Si ya recibe" not in sent


TWO_FACTS = "Call two business days ahead. The allowance is $25 a month."


async def test_a_rewrite_that_drops_a_true_fact_is_not_used(engine, fake_openai):
    """One doubtful remark once cost a summary its 120 days, which nobody had doubted."""
    fake_openai.queue = [draft(answer=TWO_FACTS), draft(answer="Call two business days ahead.")]
    fake_openai.support_queue = [report(Verdict.NOT_STATED)]
    answer = await engine.ask("Ride?", [])
    assert answer.verified and "$25" in answer.answer


async def test_a_rewrite_may_drop_what_was_doubted(engine, fake_openai):
    """Leaving out the doubtful sentence is what was asked for."""
    fake_openai.queue = [draft(answer=TWO_FACTS), draft(answer="Call two business days ahead.")]
    fake_openai.support_queue = [report(Verdict.NOT_STATED, sentence=2)]
    assert "$25" not in (await engine.ask("Ride?", [])).answer


async def test_something_untrue_goes_even_if_the_rewrite_drops_a_fact(engine, fake_openai):
    """A missing fact is better than a false one."""
    fake_openai.queue = [draft(answer=TWO_FACTS), draft(answer="Call ahead.")]
    fake_openai.support_queue = [report(Verdict.WRONG)]
    assert "Call ahead" in (await engine.ask("Ride?", [])).answer


async def test_a_summary_is_compared_with_its_whole_section(engine, fake_openai):
    """It says more than a few quotes can prove, so the check needs every page it is about."""
    fake_openai.queue = [draft()]
    words = 'The whole section "Rides", from page 1 to page 2.'
    await engine.ask("Summarize this section.", [], Passage(page=1, text=words))
    material = fake_openai.support_requests[0]["input"][1]["content"]
    assert "before your visit" in material and "Add your baby" in material


async def test_only_the_highlighted_page_is_added(engine, fake_openai):
    """A few highlighted words bring in their own page, and nothing else."""
    fake_openai.queue = [draft()]
    await engine.ask("What is this?", [], Passage(page=2, text="Add your baby to your"))
    material = fake_openai.support_requests[0]["input"][1]["content"]
    assert "Add your baby" in material


def test_a_section_with_impossible_pages_is_harmless(small_handbook):
    """The words come from the browser, so they could say anything."""
    text = 'The whole section "x", from page 1 to page 999.'
    assert len(pages_about(Passage(page=1, text=text), small_handbook)) == 2


RIDE = {"page": 1, "quote": "at least two business days before your visit"}
MONEY = {"page": 1, "quote": "You get a $25 monthly allowance"}
BABY = {"page": 2, "quote": "Add your baby to your medical card within 45 days of birth."}
LISTED = "- Call two hours ahead [1].\n- You get $25 a month [2].\n- Add a baby in 45 days [3]."


async def test_one_disputed_item_does_not_cost_the_whole_list(engine, fake_openai):
    """A correct summary was once withheld because of one of its lines. Only that line goes."""
    fake_openai.queue = [draft(answer=LISTED, citations=[RIDE, MONEY, BABY])] * 2
    fake_openai.support_queue = [report(Verdict.WRONG)] * 2
    answer = await engine.ask("Summarize.", [])
    assert answer.verified and "two hours" not in answer.answer
    assert answer.answer == "- You get $25 a month[1].\n- Add a baby in 45 days[2]."
    assert [c.page for c in answer.citations] == [1, 2]


@pytest.mark.parametrize(
    "text",
    [
        "Call two hours ahead [1]. You get $25 a month [2].",  # the rest may lean on it
        "- Call two hours ahead [1].\n- You get $25 a month [2].",  # too little would be left
    ],
)
async def test_other_disputed_answers_are_still_withheld(engine, fake_openai, text):
    """Taking a sentence out of a paragraph could change what the others mean."""
    fake_openai.queue = [draft(answer=text, citations=[RIDE, MONEY])] * 2
    fake_openai.support_queue = [report(Verdict.WRONG)] * 2
    assert not (await engine.ask("Ride?", [])).verified

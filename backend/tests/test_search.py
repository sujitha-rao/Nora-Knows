"""Very long PDFs: finding the pages that matter, and saying what was and wasn't looked at."""

import json

import pytest
from fastapi.testclient import TestClient
from nora.answers.schemas import Passage, Turn
from nora.documents.engine import DocumentEngine
from nora.documents.search import PageSearch, fill
from nora.documents.store import Documents
from nora.handbook.models import Handbook, Page, Section
from nora.main import STEPS, create_app
from nora.openai_client import AssistantError
from nora.spending import SHARE_REACHED, Budget, Share

from tests import uploads
from tests.conftest import sign_in
from tests.test_documents import reply

FACTS = {
    30: "Dogs must wear a red collar in the garden.",
    45: "Lockers cost $18 a month.",
}


@pytest.fixture
def small(settings):
    """Settings that treat a PDF of 60 short pages as a very long one."""
    return settings.model_copy(
        update={
            "whole_pdf_characters": 2000,
            "first_look_characters": 600,
            "second_look_characters": 1200,
        }
    )


@pytest.fixture
def book() -> Handbook:
    """60 pages about nothing much, with a fact on two of them."""
    pages = [
        Page(
            pdf_page=n,
            printed_page=n,
            section=f"Chapter {n}",
            text=FACTS.get(n, f"Notes from week {n} about the weather and the harbor lights."),
        )
        for n in range(1, 61)
    ]
    sections = [
        Section(title=p.section, level=1, pdf_page=p.pdf_page, printed_page=p.pdf_page, top=0)
        for p in pages
    ]
    return Handbook(title="", sha256="", pages=pages, sections=sections)


@pytest.fixture
def engine(fake_openai, small):
    """The engine for uploads, without a budget."""
    return DocumentEngine(fake_openai, small, None)


async def opened(engine: DocumentEngine, book: Handbook):
    """The PDF as the server keeps it."""
    index = await engine.prepare(book, lambda done, of: None)
    return Documents(60).add("me", book, index)


def sent_pages(document, request: dict) -> list[int]:
    """Which pages the model was given."""
    text = request["input"][0]["content"][0]["text"]
    mark = f"{document.fence} page "
    return [int(part.split("\n")[0]) for part in text.split(mark)[1:]]


# --- Choosing pages ---


async def test_a_pdf_that_fits_is_not_searched(fake_openai, settings, book):
    """It is still read whole, which can't miss anything."""
    engine = DocumentEngine(fake_openai, settings, None)
    assert await engine.prepare(book, lambda *_: None) is None and fake_openai.embedded == []
    fake_openai.queue = [reply(answer="$18 [1].", citations=[{"page": 45, "quote": FACTS[45]}])]
    document = Documents(60).add("me", book)
    answer = await engine.ask(document, "What does a locker cost?", [])
    assert answer.pages_read is None and answer.verified
    [request] = fake_openai.requests
    assert len(sent_pages(document, request)) == 60
    assert "prompt_cache_breakpoint" in request["input"][0]["content"][0]
    assert "Only a part of the PDF" not in json.dumps(request["input"])


async def test_the_right_page_is_found(engine, fake_openai, book):
    """The page with the answer goes along, and most others don't."""
    fake_openai.queue = [reply(answer="$18 [1].", citations=[{"page": 45, "quote": FACTS[45]}])]
    document = await opened(engine, book)
    answer = await engine.ask(document, "What do lockers cost?", [])
    [request] = fake_openai.requests
    sent = sent_pages(document, request)
    assert 45 in sent and {1, 2, 44, 46} <= set(sent) and len(sent) < 15
    assert sent == sorted(sent)
    assert (answer.pages_read, answer.pages_in_all) == (len(sent), 60)
    content = request["input"][0]["content"][0]
    assert f"This PDF has 60 pages. You see the {len(sent)}" in content["text"]
    assert "Chapter 60 (page 60)" in content["text"]  # the list of sections names them all
    assert "prompt_cache_breakpoint" not in content  # other pages next time, so nothing to reuse


async def test_more_pages_are_read_before_saying_no(engine, fake_openai, book):
    """A page that the first look missed must not turn into "the PDF doesn't say"."""
    missing = reply(status="not_in_document", answer="I did not find it.", citations=[])
    fake_openai.queue = [missing, missing]
    document = await opened(engine, book)
    answer = await engine.ask(document, "Is there a piano?", [])
    first, second = (set(sent_pages(document, r)) for r in fake_openai.requests)
    assert not first & second and len(second) > len(first)
    assert answer.status == "not_in_handbook" and answer.pages_read == len(first | second)


async def test_the_second_look_can_answer(engine, fake_openai, book):
    """And its answer is checked like any other."""
    fake_openai.queue = [
        reply(status="not_in_document", answer="I did not find it.", citations=[]),
        reply(answer="It is red [1].", citations=[{"page": 30, "quote": FACTS[30]}]),
    ]
    answer = await engine.ask(await opened(engine, book), "What color?", [])
    assert answer.verified and answer.citations[0].pdf_page == 30


async def test_the_question_before_helps(engine, fake_openai, book):
    """ "And how much?" is only clear with what was asked before it."""
    fake_openai.queue = [reply(answer="$18 [1].", citations=[{"page": 45, "quote": FACTS[45]}])]
    document = await opened(engine, book)
    before = [Turn(role="user", text="Are there lockers?"), Turn(role="assistant", text="Yes.")]
    await engine.ask(document, "And how much?", before)
    assert 45 in sent_pages(document, fake_openai.requests[0])


async def test_a_highlighted_page_is_always_read(engine, fake_openai, book):
    """Even if the question has nothing to do with it."""
    fake_openai.queue = [reply(status="chat", answer="It is about the weather.", citations=[])]
    document = await opened(engine, book)
    await engine.ask(document, "What is this?", [], Passage(page=17, text="harbor lights"))
    assert 17 in sent_pages(document, fake_openai.requests[0])


async def test_without_meanings_the_words_are_enough(engine, fake_openai, book, caplog):
    """The key may not allow that model, or it may be down."""
    fake_openai.no_meanings = AssistantError("Down.")
    document = await opened(engine, book)
    assert document.index.pieces == [] and "search_by_words_only" in caplog.text
    fake_openai.queue = [reply(answer="$18 [1].", citations=[{"page": 45, "quote": FACTS[45]}])]
    assert (await engine.ask(document, "What do lockers cost?", [])).verified


async def test_long_pages_are_searched_to_their_end(fake_openai, settings):
    """Every part of a page goes along, and none is longer than the model takes."""
    text = " ".join(f"word{n}" for n in range(2000))
    book = Handbook(
        title="", sha256="", pages=[Page(pdf_page=1, printed_page=1, section="", text=text)]
    )
    await PageSearch(fake_openai, settings, None).index(book)
    [pieces] = fake_openai.embedded
    assert "word1999" in pieces[-1] and max(map(len, pieces)) <= 1201


async def test_the_search_counts_toward_the_limit(fake_openai, settings, book):
    """When the share for uploads is used up, the search goes by words and costs nothing."""
    budget = Budget(settings)
    share = Share(budget, 0.5, settings)
    await PageSearch(fake_openai, settings, share).index(book)
    assert 0 < budget.spent == share.spent
    share.add_tokens("unknown", None)
    share._spent = 99
    with pytest.raises(AssistantError, match=SHARE_REACHED[:20]):
        share.check()
    assert (await PageSearch(fake_openai, settings, share).index(book)).pieces == []


def test_pages_fill_the_room_there_is():
    """The likeliest first, and always at least one."""
    sizes = [10] * 20
    assert fill([9, 5, 14], sizes, 30, front=False) == [5, 9, 14]
    assert fill([9, 5, 14], sizes, 20, front=False) == [5, 9]
    assert fill([9, 5], sizes, 60) == [0, 1, 5, 8, 9, 10]
    assert fill([3], [1, 1, 1, 500], 10) == [3]
    assert fill([], sizes, 10, front=False) == []


# --- How it is going ---


def test_the_page_hears_how_it_is_going(small, fake_openai, agent, monkeypatch, small_handbook):
    """Each step arrives on a line of its own, and the result is last."""
    monkeypatch.setattr("nora.main.ingest", lambda *_: small_handbook)
    changed = small.model_copy(update={"whole_pdf_characters": 50})
    with TestClient(create_app(changed, fake_openai, agent)) as client:
        sign_in(client)
        reply = client.post("/api/document", content=uploads.lease(), headers={"Accept": STEPS})
        lines = [json.loads(line) for line in reply.text.splitlines()]
        steps = [line["step"] for line in lines[:-1]]
        assert steps == [
            {"doing": "pages", "done": 0, "of": 2},
            {"doing": "pages", "done": 1, "of": 2},
            {"doing": "search", "done": 0, "of": 1},
            {"doing": "search", "done": 1, "of": 1},
        ]
        assert lines[-1]["type"] == "result" and lines[-1]["result"]["pages"] == 2
        refused = client.post("/api/document", content=b"no", headers={"Accept": STEPS})
        [line] = [json.loads(line) for line in refused.text.splitlines()]
        assert (line["type"], line["status"]) == ("error", 422) and "isn't a PDF" in line["detail"]

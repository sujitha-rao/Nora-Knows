"""Starting the sentence check early, and which draft is shown when a rewrite goes wrong."""

import asyncio
from types import SimpleNamespace

import pytest
from nora.answers import engine as engine_module
from nora.answers.engine import AnswerEngine
from nora.answers.support import SupportReport, Verdict
from nora.openai_client import AssistantError

from tests.conftest import draft
from tests.test_support import report


class Stream:
    """A reply that arrives in pieces. `on_end` runs just before the last one."""

    def __init__(self, reply, on_end):
        """Keep the reply, and what to do before it ends."""
        self._reply, self._on_end = reply, on_end

    async def __aenter__(self):
        """Nothing to open."""
        return self

    async def __aexit__(self, *_):
        """Nothing to close."""

    async def __aiter__(self):
        """The reply as text, cut where the answer is finished."""
        text = self._reply.model_dump_json()
        cut = text.index('"letter":')
        yield SimpleNamespace(type="response.output_text.delta", delta=text[:cut])
        await asyncio.sleep(0.02)  # the rest of the reply takes a while
        self._on_end()
        yield SimpleNamespace(type="response.output_text.delta", delta=text[cut:])

    async def get_final_response(self):
        """The whole reply."""
        return SimpleNamespace(output_parsed=self._reply, usage=None, status="completed")


@pytest.fixture
def streamed(fake_openai, small_handbook, settings):
    """An engine whose drafts arrive in pieces, and the checks begun before each one ended."""
    begun = []

    def stream(**request):
        """Send the next queued draft in pieces."""
        fake_openai.requests.append(request)
        reply = fake_openai.queue.pop(0)
        return Stream(reply, lambda: begun.append(len(fake_openai.support_requests)))

    fake_openai.responses.stream = stream
    changed = settings.model_copy(update={"early_check": True})
    return AnswerEngine(fake_openai, small_handbook, changed), begun


async def test_the_check_starts_before_the_draft_ends(streamed, fake_openai):
    """It is asked for once, while the rest of the reply still arrives."""
    engine, begun = streamed
    fake_openai.queue = [draft()]
    assert (await engine.ask("Ride?", [])).verified
    assert begun == [1] and len(fake_openai.support_requests) == 1


async def test_an_early_result_still_sends_a_wrong_answer_back(streamed, fake_openai):
    """An early check is as strict as a late one, and the second draft is checked early too."""
    engine, begun = streamed
    fake_openai.queue = [draft(answer="Call five days ahead [1]."), draft()]
    fake_openai.support_queue = [report(Verdict.WRONG)]
    answer = await engine.ask("Ride?", [])
    assert "five" not in answer.answer and begun == [1, 2]


async def test_an_early_result_is_dropped_if_the_answer_changed(streamed, fake_openai, monkeypatch):
    """Code may still add to an answer. Then the check of the shorter one proves nothing."""
    engine, _ = streamed
    real, seen = engine_module.check, []

    def check(one, *rest):
        """The real check, which finds a little more text the second time."""
        seen.append(one)
        text, citations, problems = real(one, *rest)
        return text + (" More." if len(seen) > 1 else ""), citations, problems

    monkeypatch.setattr(engine_module, "check", check)
    fake_openai.queue = [draft()]
    fake_openai.support_queue = [SupportReport(checks=[]), SupportReport(checks=[])]
    await engine.ask("Ride?", [])
    assert "More." in fake_openai.support_requests[-1]["input"][1]["content"]


async def test_nothing_is_left_running(streamed, fake_openai):
    """A question that turns into a job drops its draft, so the check of it must stop."""
    engine, _ = streamed
    never = asyncio.Event()
    parse = fake_openai.responses.parse

    async def slow(**request):
        """A small model that never replies."""
        await parse(**request)
        await never.wait()

    fake_openai.responses.parse = slow
    before = asyncio.all_tasks()
    fake_openai.queue = [draft(job="appeal")]
    assert (await engine.ask("Help me fight this.", [])).job == "appeal"
    await asyncio.sleep(0)
    assert asyncio.all_tasks() == before


async def test_a_doubtful_first_draft_beats_a_withheld_answer(
    fake_openai, small_handbook, settings
):
    """A rewrite was once judged wrong for repeating what was only doubted before."""
    engine = AnswerEngine(fake_openai, small_handbook, settings)
    fake_openai.queue = [
        draft(answer="Call ahead in writing [1]."),
        draft(answer="Write first [1]."),
    ]
    fake_openai.support_queue = [report(Verdict.NOT_STATED), report(Verdict.WRONG)]
    answer = await engine.ask("Ride?", [])
    assert answer.verified and "Call ahead in writing" in answer.answer


async def test_an_untrue_first_draft_is_never_brought_back(fake_openai, small_handbook, settings):
    """If both drafts say something the handbook contradicts, neither is shown."""
    engine = AnswerEngine(fake_openai, small_handbook, settings)
    fake_openai.queue = [draft(answer="Call five days ahead [1]."), draft(answer="Call six [1].")]
    fake_openai.support_queue = [report(Verdict.WRONG), report(Verdict.WRONG)]
    assert not (await engine.ask("Ride?", [])).verified


async def test_an_early_check_that_fails_is_noticed(streamed, fake_openai):
    """It must not count as a pass, and it already had its second try."""
    engine, _ = streamed
    fake_openai.queue = [draft()]
    fake_openai.support_queue = [AssistantError("down")] * 2
    assert (await engine.ask("Ride?", [])).support == "quotes_only"
    assert len(fake_openai.support_requests) == 2

"""The agent: its steps, its pause, its limits, and what it must never do."""

import asyncio
import gc
import json
import logging
import socket
import threading
import time
import weakref
from datetime import timedelta
from types import SimpleNamespace

import httpx2
import langsmith
import openai
import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, StateGraph
from nora.agent import runner as runner_module
from nora.agent.graph import build
from nora.agent.job import MAX_MODEL_CALLS, JobRequest
from nora.agent.model import TOO_MANY_STEPS, OpenAIStepModel
from nora.agent.runner import GONE, STUCK
from nora.agent.tools import make_tools
from nora.appeals import ModelReason
from nora.config import ROOT
from nora.crisis import HELP
from nora.deadlines import long_date, today_in
from nora.main import create_app, stream
from nora.openai_client import AssistantError
from nora.spending import LIMIT_REACHED

from tests.conftest import draft, sign_in
from tests.scripted import call, last_words

TODAY = today_in("America/Chicago")
LETTER_DAY = TODAY - timedelta(days=5)
SENT = {
    "letter_type": "adverse_benefit_determination",
    "letter_date": LETTER_DAY.isoformat(),
    "reading": "The plan stopped your physical therapy.",
}
RIDE = (1, "at least two business days before your visit")


def dates(day=LETTER_DAY, stated=True, kind="adverse_benefit_determination", other=False):
    """The model asks for the due dates."""
    return call(
        "appeal_dates",
        letter_type=kind,
        letter_date=day.isoformat(),
        date_is_stated=stated,
        waiver_services=False,
        someone_else=other,
    )


def write(service="physical therapy", reason=None, keep=False):
    """The model asks to draft."""
    return call("draft_appeal", service=service, reason=reason, keep_services=keep)


REASON = ModelReason(crisis=False, number_words=[], service=None, paragraph=None)
END = last_words("Your draft is ready. Check every line, then send it yourself.")


def lines(reply) -> list[dict]:
    """What a job sent, one object to a line."""
    assert reply.status_code == 200, reply.text
    return [json.loads(line) for line in reply.text.splitlines()]


def begin(api, question="Help me fight this", kind="appeal", letter=SENT, **more) -> dict:
    """Start a job and give back its last line."""
    body = {"kind": kind, "question": question, "letter": letter, **more}
    return lines(api.post("/api/job", json=body))[-1]


def answer_pause(api, waiting: dict, reply: str, words="") -> dict:
    """Reply to a pause and give back the last line."""
    body = {"id": waiting["result"]["id"], "reply": reply, "words": words}
    return lines(api.post("/api/job/reply", json=body))[-1]


def paused(api, agent) -> dict:
    """A job that has got as far as asking the member."""
    agent.queue = [call("letter_facts"), dates(), write()]
    waiting = begin(api)
    assert waiting["result"]["state"] == "waiting"
    return waiting


def test_an_appeal_from_start_to_finish(api, agent, fake_openai):
    """Read, count, ask, draft, check. Nothing is drafted before the yes."""
    waiting = paused(api, agent)["result"]
    assert waiting["proposal"] == {
        "letter_date": LETTER_DAY.isoformat(),
        "service": "physical therapy",
        "reason": "",
        "keep_services": False,
        "someone_else": False,
    }
    assert [s["key"] for s in waiting["steps"]] == ["letter", "dates"]
    assert waiting["appeal"] is None and waiting["answer"]["deadlines"]["deadlines"]
    assert fake_openai.requests == []
    agent.queue = [
        call("look_up", question="How do I send an appeal?"),
        last_words("Your draft is ready. Call two business days ahead [1].", RIDE),
    ]
    fake_openai.queue = [REASON, draft()]
    done = answer_pause(api, {"result": waiting}, "yes")["result"]
    assert done["state"] == "done" and done["answer"]["verified"]
    assert long_date(LETTER_DAY) in done["appeal"]["text"]
    assert "physical therapy" in done["appeal"]["text"]
    assert done["answer"]["citations"][0]["page"] == 1
    assert [(s["key"], s["page"]) for s in done["steps"]] == [
        ("letter", None),
        ("dates", None),
        ("draft", None),
        ("handbook", 1),
        ("check", None),
    ]


def test_steps_arrive_one_by_one(api, agent):
    """The page can show each as it is done."""
    agent.queue = [call("letter_facts"), dates(), write()]
    sent = lines(api.post("/api/job", json={"kind": "appeal", "question": "Go", "letter": SENT}))
    assert [line["type"] for line in sent] == ["step", "step", "result"]


def test_no_means_no_draft(api, agent):
    """And it is said back to the agent, which then only gives the dates."""
    waiting = paused(api, agent)
    agent.queue = [last_words("That is fine. Your due dates are on the screen.")]
    done = answer_pause(api, waiting, "no")["result"]
    assert done["appeal"] is None and done["answer"]["deadlines"]


def test_a_correction_changes_the_date_and_asks_again(api, agent, fake_openai):
    """Only the date from the member's own words is used, and a second yes is needed."""
    waiting = paused(api, agent)
    other = LETTER_DAY - timedelta(days=3)
    agent.queue = [dates(other), write()]
    words = f"The date is wrong. It says {other:%B} {other.day}."
    again = answer_pause(api, waiting, "change", words)
    assert again["result"]["proposal"]["letter_date"] == other.isoformat()
    assert again["result"]["id"] != waiting["result"]["id"]
    agent.queue, fake_openai.queue = [END], [REASON]
    done = answer_pause(api, again, "yes")["result"]
    assert long_date(other) in done["appeal"]["text"]
    assert long_date(LETTER_DAY) not in done["appeal"]["text"]


def test_a_second_yes_cannot_draft_twice(api, agent, fake_openai):
    """A double click, or a repeated request."""
    waiting = paused(api, agent)
    agent.queue, fake_openai.queue = [END, END], [REASON, REASON]
    assert answer_pause(api, waiting, "yes")["result"]["appeal"]
    assert answer_pause(api, waiting, "yes") == {"type": "error", "detail": GONE}
    assert len(agent.queue) == len(fake_openai.queue) == 1


def test_the_agent_cannot_draft_again_after_a_yes(api, agent, fake_openai):
    """One yes covers one draft."""
    waiting = paused(api, agent)
    agent.queue, fake_openai.queue = [write(service="something else"), END], [REASON]
    done = answer_pause(api, waiting, "yes")["result"]
    assert "something else" not in done["appeal"]["text"]
    assert "already drafted" in str(agent.requests[-1]["input"])


def test_waiting_does_not_write_a_letter(api, agent, fake_openai):
    """LangGraph runs a paused step again from its start, so the writer must not be in it."""
    waiting = paused(api, agent)
    assert fake_openai.requests == []
    agent.queue, fake_openai.queue = [END], [REASON, REASON]
    assert answer_pause(api, waiting, "yes")["result"]["appeal"]
    assert len(fake_openai.requests) == 1


def test_a_correction_to_the_last_message_is_not_a_new_draft(api, agent, fake_openai):
    """The member said no, so a failed check must not open the question again."""
    waiting = paused(api, agent)
    agent.queue = [last_words("Call 1-900-555-9999."), write()]
    done = answer_pause(api, waiting, "no")["result"]
    assert done["state"] == "done" and done["appeal"] is None
    assert done["answer"]["verified"] is False and "900" not in done["answer"]["answer"]


def test_a_paused_job_is_kept_in_memory_only(api, agent):
    """The graph saves the conversation once, at the pause, and it goes when the job goes."""
    paused(api, agent)
    kept = [value for _, _, value in api.app.state.jobs._waiting._kept.values()]
    saver = kept[0].run.checkpointer
    assert type(saver) is InMemorySaver and len(list(saver.list(None))) == 1
    held = weakref.ref(saver)
    del saver, kept
    api.delete("/api/job")
    gc.collect()
    assert held() is None


def test_every_way_to_a_draft_is_guarded():
    """The picture in docs/agent.md is drawn from the graph, so it can't be out of date."""
    drawn = build(None, make_tools(None, None), None).compile().get_graph()
    assert drawn.draw_mermaid().strip() in (ROOT / "docs" / "agent.md").read_text()
    assert [e.source for e in drawn.edges if e.target == "draft_appeal"] == ["ask_member"]


def test_a_paused_job_belongs_to_one_browser(api, agent, fake_openai):
    """The id alone is worth nothing, even with the same account."""
    waiting = paused(api, agent)
    mine = dict(api.cookies)
    api.cookies.clear()
    sign_in(api)
    assert answer_pause(api, waiting, "yes")["detail"] == GONE
    # And being refused did not use it up.
    api.cookies.clear()
    api.cookies.update(mine)
    agent.queue, fake_openai.queue = [END], [REASON]
    assert answer_pause(api, waiting, "yes")["result"]["appeal"]


@pytest.mark.parametrize("leave", ["sign out", "new conversation"])
def test_leaving_forgets_a_paused_job(api, agent, leave):
    """Nothing about the letter stays behind."""
    waiting = paused(api, agent)
    if leave == "sign out":
        api.delete("/api/session")
    else:
        assert api.delete("/api/job").status_code == 204
    assert len(api.app.state.jobs._waiting) == 0
    if leave == "new conversation":
        assert answer_pause(api, waiting, "yes")["detail"] == GONE


def test_a_paused_job_runs_out(api, agent, settings, monkeypatch):
    """After 15 minutes, with a plain message."""
    waiting = paused(api, agent)
    later = time.monotonic() + settings.job_waits_s + 1
    monkeypatch.setattr("nora.held.time.monotonic", lambda: later)
    assert answer_pause(api, waiting, "yes")["detail"] == GONE
    assert "nothing was drafted" in GONE


@pytest.mark.parametrize(
    "extra", [{"state": {}}, {"service": "x"}, {"proposal": {}}, {"letter_date": "2026-01-01"}]
)
def test_the_browser_cannot_send_state_or_arguments(api, agent, extra):
    """The page sends only yes, no or words."""
    body = {"id": "x", "reply": "yes", **extra}
    assert api.post("/api/job/reply", json=body).status_code == 422
    body = {"kind": "appeal", "question": "Go", **extra}
    assert api.post("/api/job", json=body).status_code == 422


def test_a_date_the_member_never_gave_is_refused(api, agent):
    """The agent has to ask instead."""
    agent.queue = [
        dates(stated=True),
        write(),
        last_words("What date is on the letter?", status="needs_detail"),
    ]
    done = begin(api, "My letter came last Tuesday. Appeal it.", letter=None)["result"]
    assert done["state"] == "done" and done["proposal"] is None
    assert done["answer"]["deadlines"] is None and done["appeal"] is None


def test_a_passed_or_won_case_is_never_drafted(api, agent):
    """Code decides this, so the agent can't be talked into it."""
    old = {**SENT, "letter_date": (TODAY - timedelta(days=90)).isoformat()}
    agent.queue = [dates(TODAY - timedelta(days=90)), write(), last_words("The time has passed.")]
    done = begin(api, letter=old)["result"]
    assert done["state"] == "done" and done["appeal"] is None
    agent.queue = [dates(), write(), last_words("You won, so there is nothing to appeal.")]
    done = begin(api, letter={**SENT, "favorable": True})["result"]
    assert done["state"] == "done" and done["appeal"] is None
    assert done["answer"]["deadlines"] is None


def test_someone_elses_letter_is_kept_apart(api, agent):
    """The member's own letter must not supply the date for a husband's."""
    agent.queue = [dates(other=True), last_words("What is the date?", status="needs_detail")]
    assert begin(api, "My husband was denied too")["result"]["answer"]["deadlines"] is None
    words = f"My husband's denial is dated {LETTER_DAY:%B} {LETTER_DAY.day}"
    agent.queue = [dates(other=True), write()]
    waiting = begin(api, words)["result"]
    assert waiting["proposal"]["someone_else"] and waiting["answer"]["about_someone_else"]


def test_an_appointment(api, agent):
    """No pause, because nothing is drafted."""
    day = TODAY + timedelta(days=20)
    agent.queue = [
        call("appointment_dates", appointment_date=day.isoformat(), date_is_stated=True),
        last_words("Your dates are on the screen."),
    ]
    question = f"Help me get ready for my visit on {day:%B} {day.day}"
    done = begin(api, question, "appointment", None)["result"]
    assert done["answer"]["appointment"]["date"] == day.isoformat()
    assert [s["key"] for s in done["steps"]] == ["appointment", "check"]


def test_the_last_message_is_checked_and_fixed_once(api, agent):
    """Quotes, numbers and dates go through the same check as any answer."""
    agent.queue = [last_words("Call 1-900-555-9999."), last_words("Call us.")]
    done = begin(api)["result"]
    assert done["answer"]["answer"] == "Call us." and done["answer"]["verified"]
    assert "1-900-555-9999" in str(agent.requests[-1]["input"][-1])


def test_a_last_message_that_fails_twice_is_withheld(api, agent):
    """The dates that code worked out can still be shown."""
    bad = last_words("It says so [1].", (1, "Rides are always free"))
    agent.queue = [dates(), bad, bad]
    done = begin(api)["result"]
    assert done["answer"]["verified"] is False and "won't guess" in done["answer"]["answer"]
    assert done["answer"]["deadlines"]
    assert "check" not in [s["key"] for s in done["steps"]]


def test_a_last_message_that_was_not_checked_gives_way_to_its_quotes(api, agent, fake_openai):
    """A job is about an appeal or a visit, so its statements are always risky."""
    fake_openai.support_queue = [AssistantError("down")] * 2
    agent.queue = [dates(), last_words("Zebra [1].", (1, "at least two business days"))]
    done = begin(api)["result"]
    assert done["answer"]["support"] == "quotes_only" and "Zebra" not in done["answer"]["answer"]
    assert done["answer"]["deadlines"]  # code worked these out
    assert "check" not in [s["key"] for s in done["steps"]]


def test_a_question_from_the_agent_is_still_asked(api, agent, fake_openai):
    """The job can't go on without it."""
    fake_openai.support_queue = [AssistantError("down")] * 2
    quote = (1, "at least two business days")
    agent.queue = [last_words("What day is it? [1]", quote, status="needs_detail")]
    answer = begin(api, "Get me ready", "appointment", None)["result"]["answer"]
    assert answer["support"] == "unchecked" and "What day" in answer["answer"]


def test_danger_comes_before_the_job(api, agent):
    """At the start and at a pause, without any model."""
    done = begin(api, "Help me appeal or I will kill myself")["result"]
    assert (done["answer"]["status"], done["answer"]["answer"]) == ("emergency", HELP)
    waiting = paused(api, agent)
    asked = len(agent.requests)
    done = answer_pause(api, waiting, "change", "I want to die")["result"]
    assert done["answer"]["answer"] == HELP and len(agent.requests) == asked


def test_danger_in_a_reason_stops_the_draft(api, agent, fake_openai):
    """The letter writer notices what the phrase list may not."""
    agent.queue = [dates(), write(reason="I can't go on")]
    waiting = begin(api)
    agent.queue = [END]
    fake_openai.queue = [ModelReason(crisis=True, number_words=[], service=None, paragraph=None)]
    assert answer_pause(api, waiting, "yes")["result"]["answer"]["status"] == "emergency"


def test_the_number_of_steps_is_limited(api, agent):
    """A confused model can't run up a bill."""
    agent.queue = [call("letter_facts") for _ in range(20)]
    assert begin(api) == {"type": "error", "detail": TOO_MANY_STEPS}
    assert len(agent.requests) == MAX_MODEL_CALLS


def test_the_limit_covers_pauses_too(api, agent):
    """Asking for one change after another does not start a new count."""
    waiting = paused(api, agent)
    for _ in range(MAX_MODEL_CALLS - 3):
        agent.queue = [write()]
        waiting = answer_pause(api, waiting, "change", "Something else")
    agent.queue = [write()]
    assert answer_pause(api, waiting, "change", "And more") == {
        "type": "error",
        "detail": TOO_MANY_STEPS,
    }


def test_the_budget_covers_every_step(api, agent):
    """It is checked before each call, not only at the start."""

    async def spend():
        """Use up the day while the agent is working."""
        api.app.state.engine._budget.add_searches(10_000)
        return call("letter_facts")

    agent.queue = [spend, END]
    assert begin(api) == {"type": "error", "detail": LIMIT_REACHED}
    assert len(agent.requests) == 1


def test_an_openai_failure_is_explained(api, agent, caplog):
    """In plain words, without the member's in the log."""
    agent.queue = [openai.APITimeoutError(httpx2.Request("POST", "https://example.com"))]
    assert "too long" in begin(api, "my zebra secret")["detail"]
    agent.queue = [ValueError("zebra secret")]
    assert begin(api, "my zebra secret")["type"] == "error"
    assert "zebra" not in caplog.text


def test_a_slow_job_is_stopped(api, agent, monkeypatch):
    """The member is not left waiting."""

    async def slow():
        """Never answer."""
        await asyncio.sleep(60)

    monkeypatch.setattr(runner_module, "JOB_TIME_S", 0.05)
    agent.queue = [slow]
    assert begin(api)["detail"] == STUCK


def test_it_can_only_look_up_calculate_and_draft(api, agent):
    """Nothing it holds can send, book, pay or search the web."""
    agent.queue = [END]
    begin(api)
    sent = agent.requests[0]
    assert sent["tools"] == [
        "letter_facts",
        "look_up",
        "appeal_dates",
        "appointment_dates",
        "draft_appeal",
    ]


async def test_openai_keeps_no_copy(settings, fake_openai):
    """And it is asked for one tool at a time, with every argument filled in."""
    fake_openai.queue = [SimpleNamespace(output=[], usage=None)]
    tools = [tool.offer(name) for name, tool in make_tools(None, None).items()]
    await OpenAIStepModel(fake_openai, settings).next_step("Rules", [], tools)
    sent = fake_openai.requests[0]
    assert sent["store"] is False and sent["parallel_tool_calls"] is False
    for tool in sent["tools"]:
        shape = tool["parameters"]
        assert tool["strict"] and shape["additionalProperties"] is False
        assert shape["required"] == list(shape["properties"])


def test_a_lookup_cannot_start_a_job_or_an_offer(api, agent, fake_openai):
    """A job must not lead to another job, and never to a web search."""
    agent.queue = [call("look_up", question="Help me appeal"), last_words("Done.")]
    fake_openai.queue = [
        draft(status="not_in_handbook", citations=[], answer="No.", job="appeal", web_query="x y z")
    ]
    done = begin(api)["result"]
    assert done["answer"]["job"] is None and done["answer"]["web"] is None


@pytest.fixture
def langsmith_on(monkeypatch):
    """A computer that is set up to send everything to LangSmith. Notes what would be sent."""
    seen = []
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.setenv(name, "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "made-up")
    for name in ("create_run", "update_run"):
        monkeypatch.setattr(langsmith.Client, name, lambda *_, **__: seen.append("sent"))
    langsmith.utils.get_env_var.cache_clear()  # it remembers the settings from before
    yield seen
    monkeypatch.undo()
    langsmith.utils.get_env_var.cache_clear()


def test_nothing_goes_to_langsmith(api, agent, fake_openai, langsmith_on):
    """Even where the computer's settings ask for it. It would hold members' words."""
    waiting = paused(api, agent)
    agent.queue, fake_openai.queue = [END], [REASON]
    assert answer_pause(api, waiting, "yes")["result"]["appeal"]
    assert langsmith_on == []


async def test_langsmith_would_see_a_graph_without_the_switch(langsmith_on):
    """Shows that the test above can fail."""
    graph = StateGraph(dict).add_node("a", lambda _: {}).add_edge(START, "a").compile()
    await graph.ainvoke({})
    assert langsmith_on


def test_the_library_logs_no_words(api, agent, caplog):
    """Even with every log message on."""
    caplog.set_level(logging.DEBUG)
    agent.queue = [dates(), write(service="zebra care", reason="zebra reason")]
    begin(api, "Fight my zebra denial")
    assert "zebra" not in caplog.text


def test_jobs_are_limited_per_visitor(api, agent, settings):
    """One visitor can't use up the day for everyone."""
    agent.queue = [END] * settings.jobs_per_hour
    for _ in range(settings.jobs_per_hour):
        begin(api)
    body = {"kind": "appeal", "question": "Go"}
    assert api.post("/api/job", json=body).status_code == 429


def test_a_question_can_hand_over_to_the_agent(api, fake_openai):
    """The first answer only names the job. A simple question stays a single call."""
    fake_openai.queue = [draft(job="appeal"), draft()]
    handed = api.post("/api/ask", json={"question": "Help me fight this"}).json()
    assert (handed["job"], handed["answer"], handed["citations"]) == ("appeal", "", [])
    assert api.post("/api/ask", json={"question": "Ride?"}).json()["job"] is None
    assert len(fake_openai.requests) == 2


def test_danger_is_never_handed_over(api, fake_openai):
    """Help comes first, and the job is dropped."""
    fake_openai.queue = [draft(job="appeal")]
    reply = api.post("/api/ask", json={"question": "I want to die, appeal this"}).json()
    assert (reply["status"], reply["job"]) == ("emergency", None)


async def test_stopping_the_request_stops_the_work():
    """The page's Cancel button closes the connection."""
    stopped = asyncio.Event()

    async def work(emit):
        """Take one step, then wait for something that never comes."""
        emit(runner_module.JobStep(key="letter"))
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            stopped.set()
            raise

    sent = stream(work)
    assert "letter" in await anext(sent)
    await sent.aclose()
    await asyncio.wait_for(stopped.wait(), 1)


def test_cancel_works_over_a_real_connection(settings, fake_openai, agent, monkeypatch):
    """The test client can't hang up half-way, so this uses a real server."""
    import httpx
    import uvicorn
    from nora.handbook.ingest import ingest

    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    thinking, stopped = threading.Event(), threading.Event()

    async def hang():
        """A model that is still thinking when the member cancels."""
        thinking.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            stopped.set()
            raise

    agent.queue = [call("letter_facts"), hang]
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    config = uvicorn.Config(
        create_app(settings, fake_openai, agent), "127.0.0.1", port, log_level="error"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.02)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as browser:
            browser.post("/api/session", json={"username": "demo", "password": "demo"})
            body = {"kind": "appeal", "question": "Go", "letter": SENT}
            with browser.stream("POST", "/api/job", json=body) as reply:
                sent = reply.iter_lines()  # kept, because dropping it hangs up
                assert "letter" in next(sent)
                assert thinking.wait(3) and not stopped.is_set()
        assert stopped.wait(3)
    finally:
        server.should_exit = True
        thread.join(5)


async def test_the_runner_needs_no_page(small_handbook, settings, fake_openai, agent):
    """The accuracy check runs jobs this way."""
    app = create_app(settings, fake_openai, agent)
    del app
    from nora.agent.runner import JobRunner
    from nora.answers.engine import AnswerEngine
    from nora.appeals import AppealWriter

    engine = AnswerEngine(fake_openai, small_handbook, settings)
    writer = AppealWriter(fake_openai, settings)
    jobs = JobRunner(fake_openai, small_handbook, settings, engine, writer, model=agent)
    agent.queue = [END]
    done = await jobs.start(JobRequest(kind="appeal", question="Go"), "me", lambda _: None)
    assert done.state == "done"
    with pytest.raises(AssistantError):
        await jobs.reply(runner_module.JobReply(id="x", reply="yes"), "me", lambda _: None)


def test_steps_are_traced_without_words(settings, fake_openai, agent, monkeypatch):
    """The whole job is one tree, with the pause inside it, and nothing the member said."""
    from nora import tracing
    from nora.handbook.ingest import ingest
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter, real = InMemorySpanExporter(), tracing.start
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    monkeypatch.setattr(tracing, "start", lambda s: real(s, exporter=exporter))
    traced = settings.model_copy(update={"tracing": True})
    with TestClient(create_app(traced, fake_openai, agent)) as api:
        sign_in(api)
        agent.queue = [
            dates(),
            write(service="zebra care", reason="zebra reason"),
        ]
        waiting = begin(api, "zebra", letter={**SENT, "reading": "zebra"})
        agent.queue = [call("look_up", question="zebra?"), last_words("zebra")]
        fake_openai.queue = [REASON, draft(answer="Call zebra.")]
        answer_pause(api, waiting, "yes")
        tracing._provider.force_flush()
        spans = exporter.get_finished_spans()
    names = {s.name: s for s in spans}
    root = names["Do a job"]
    assert root.parent is None and root.attributes["nora.waiting_for_member"] is True
    assert names["Go on after the member's reply"].parent.span_id == root.context.span_id
    assert {s.context.trace_id for s in spans} == {root.context.trace_id}
    assert {"Decide the next step", "Work out due dates", "Answer a question"} <= set(names)
    assert "zebra" not in " ".join(s.to_json() for s in spans)

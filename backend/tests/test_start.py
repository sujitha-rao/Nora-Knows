"""Starting Nora from the Run button. Nothing here opens a browser or a real server."""

import signal
from types import SimpleNamespace

import pytest
from nora import __main__ as start


@pytest.fixture
def calls(monkeypatch):
    """Record what would be started and stopped, instead of doing it."""
    seen = {"started": [], "stopped": []}
    monkeypatch.setattr(start.uvicorn, "run", lambda *a, **k: seen["started"].append(a))
    monkeypatch.setattr(start.os, "kill", lambda pid, how: seen["stopped"].append((pid, how)))
    monkeypatch.setattr(start.sys, "argv", ["nora"])
    monkeypatch.setattr(start.download, "ensure", lambda *_: None)
    monkeypatch.setattr(start, "open_when_ready", lambda: None)
    monkeypatch.setattr(start, "listener_pids", lambda: [4321])
    return seen


def test_a_running_copy_is_replaced(calls, monkeypatch):
    """An old copy would answer with old code, so it must not be kept."""
    monkeypatch.setattr(start, "nora_is_up", lambda: True)
    monkeypatch.setattr(start, "port_is_taken", lambda: False)
    start.main()
    assert calls["stopped"] == [(4321, signal.SIGTERM)]
    assert calls["started"] == [("nora.main:app",)]


def test_a_copy_that_will_not_stop_is_explained(calls, monkeypatch):
    """Say how to stop it by hand, and don't start a second one."""
    monkeypatch.setattr(start, "STOP_SECONDS", 0)
    monkeypatch.setattr(start, "nora_is_up", lambda: True)
    monkeypatch.setattr(start, "port_is_taken", lambda: True)
    with pytest.raises(SystemExit, match="Control"):
        start.main()
    assert calls["started"] == []


def test_another_program_on_the_port_is_left_alone(calls, monkeypatch):
    """Only a copy of Nora may be stopped."""
    monkeypatch.setattr(start, "nora_is_up", lambda: False)
    monkeypatch.setattr(start, "port_is_taken", lambda: True)
    with pytest.raises(SystemExit, match="Another program"):
        start.main()
    assert calls["stopped"] == []


def test_a_free_port_starts_nora(calls, monkeypatch):
    """The usual case."""
    monkeypatch.setattr(start, "nora_is_up", lambda: False)
    monkeypatch.setattr(start, "port_is_taken", lambda: False)
    start.main()
    assert calls["started"] == [("nora.main:app",)]


def test_trace_starts_the_dashboard_and_closes_it_after(calls, monkeypatch):
    """The dashboard belongs to this run, so it must not be left behind."""
    phoenix = SimpleNamespace(terminate=lambda: calls["stopped"].append("phoenix"))
    monkeypatch.setattr(start, "nora_is_up", lambda: False)
    monkeypatch.setattr(start, "port_is_taken", lambda: False)
    monkeypatch.setattr(start.sys, "argv", ["nora", "--trace"])
    monkeypatch.setattr(start.dashboard, "launch", lambda: phoenix)
    monkeypatch.setattr(start.webbrowser, "open", lambda _: None)
    monkeypatch.setattr(start.signal, "signal", lambda *_: None)
    monkeypatch.setenv("NORA_TRACING", "false")
    start.main()
    assert start.os.environ["NORA_TRACING"] == "true"
    assert calls["started"] == [("nora.main:app",)]
    assert calls["stopped"] == ["phoenix"]

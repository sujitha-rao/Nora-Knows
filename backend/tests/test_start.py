import pytest

from nora import __main__ as start


@pytest.fixture
def calls(monkeypatch):
    seen = {"opened": [], "started": []}
    monkeypatch.setattr(start.webbrowser, "open", seen["opened"].append)
    monkeypatch.setattr(start.uvicorn, "run", lambda *a, **k: seen["started"].append(a))
    monkeypatch.setattr(start, "open_when_ready", lambda: None)
    return seen


def test_a_running_copy_is_opened_not_duplicated(calls, monkeypatch):
    monkeypatch.setattr(start, "nora_is_up", lambda: True)
    start.main()
    assert calls == {"opened": [start.SITE], "started": []}


def test_another_program_on_the_port_is_explained(calls, monkeypatch):
    monkeypatch.setattr(start, "nora_is_up", lambda: False)
    monkeypatch.setattr(start, "port_is_taken", lambda: True)
    with pytest.raises(SystemExit, match="Another program"):
        start.main()


def test_a_free_port_starts_nora(calls, monkeypatch):
    monkeypatch.setattr(start, "nora_is_up", lambda: False)
    monkeypatch.setattr(start, "port_is_taken", lambda: False)
    start.main()
    assert calls["started"] == [("nora.main:app",)]

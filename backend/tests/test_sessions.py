"""Signing in, with and without an access code."""

import pytest
from fastapi.testclient import TestClient
from nora import sessions
from nora.handbook.ingest import ingest
from nora.main import create_app
from pydantic import SecretStr

CODE = "made-up-code-for-tests"
HOSTED = "https://nora.example"


@pytest.fixture
def locked(settings, fake_openai, monkeypatch):
    """Nora with an access code set."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    changes = {"access_code": SecretStr(CODE), "allowed_origins": [HOSTED]}
    settings = settings.model_copy(update=changes)
    with TestClient(create_app(settings, fake_openai)) as client:
        yield client


def test_every_route_but_two_needs_the_code(locked, fake_openai):
    """Listed from the app itself, so a new route can't be forgotten."""
    routes = [
        (method, route.path)
        for route in locked.app.routes
        for method in getattr(route, "methods", None) or []
        if route.path not in sessions.OPEN_PATHS
    ]
    assert {"/api/ask", "/api/live", "/api/handbook.pdf"} <= {path for _, path in routes}
    for method, path in routes:
        assert locked.request(method, path, json={}).status_code == 401, path
    assert locked.get("/api/health").status_code == 200
    assert fake_openai.requests == fake_openai.live_requests == []


def test_the_right_code_lets_someone_in_until_they_sign_out(locked):
    """A copied cookie must stop working too."""
    assert locked.get("/api/session").json() == {
        "signed_in": False,
        "needs_code": True,
        "member": "Sam Sample",
    }
    assert locked.post("/api/session", json={"code": CODE}).json()["signed_in"] is True
    assert locked.get("/api/handbook/sections").status_code == 200
    copy = locked.cookies[sessions.COOKIE]
    assert locked.delete("/api/session").json()["signed_in"] is False
    assert sessions.COOKIE not in locked.cookies
    locked.cookies.set(sessions.COOKIE, copy)
    assert locked.get("/api/handbook/sections").status_code == 401


def test_wrong_codes_are_refused_and_limited(locked):
    """Guessing has to be slow. The right code waits its turn as well."""
    replies = [locked.post("/api/session", json={"code": f"guess é {n}"}) for n in range(5)]
    assert {r.status_code for r in replies} == {403}
    assert CODE not in replies[0].text
    assert locked.post("/api/session", json={"code": CODE}).status_code == 429
    assert sessions.COOKIE not in locked.cookies


def test_a_session_runs_out(locked, monkeypatch):
    """Someone who walks away is signed out in the end."""
    locked.post("/api/session", json={"code": CODE})
    later = sessions.time.monotonic() + sessions.LASTS_S + 1
    monkeypatch.setattr(sessions.time, "monotonic", lambda: later)
    assert locked.get("/api/handbook/sections").status_code == 401


def test_the_cookie_is_locked_down(locked):
    """Scripts can't read it, other sites can't send it, and HTTPS keeps it on HTTPS."""
    plain = locked.post("/api/session", json={"code": CODE}).headers["set-cookie"].lower()
    assert "httponly" in plain and "samesite=strict" in plain
    assert "secure" not in plain  # or Safari would drop it on http://localhost
    reply = locked.post("/api/session", json={"code": CODE}, headers={"origin": HOSTED})
    assert "secure" in reply.headers["set-cookie"].lower()


def test_without_a_code_the_demo_button_is_enough(api):
    """And everything works as before for someone running Nora on their own computer."""
    assert api.get("/api/session").json()["needs_code"] is False
    assert api.get("/api/handbook/sections").status_code == 200
    assert api.post("/api/session", json={}).json()["signed_in"] is True
    assert api.get("/api/session").json()["signed_in"] is True


def test_another_site_cannot_sign_anyone_out(api):
    """DELETE changes something, so it gets the same check as POST."""
    reply = api.delete("/api/session", headers={"origin": "https://evil.example"})
    assert reply.status_code == 403

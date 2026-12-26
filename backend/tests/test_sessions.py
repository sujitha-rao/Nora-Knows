"""Signing in with a username and password, with and without an access code."""

import json

import pytest
from fastapi.testclient import TestClient
from nora import sessions
from nora.handbook.ingest import ingest
from nora.main import create_app
from nora.users import Users
from pydantic import SecretStr

from tests.conftest import sign_in

CODE = "made-up-code-for-tests"
HOSTED = "https://nora.example"
SAM = {"username": "Sam Sample", "password": "made-up-words"}


@pytest.fixture
def people(settings):
    """The test's own users file, with the demo account and two made-up people."""
    users = Users(settings.users_file)
    users.set_up()
    users.add(SAM["username"], SAM["password"])
    users.add("Alex", "other-made-up-words")
    return users


@pytest.fixture
def start(settings, people, fake_openai, agent, monkeypatch):
    """Start Nora with changed settings, with nobody signed in."""
    monkeypatch.setattr("nora.main.ingest", lambda pdf, _: ingest(pdf))
    opened = []

    def run(**changes) -> TestClient:
        """Start the app with these settings changed."""
        changed = settings.model_copy(update=changes)
        client = TestClient(create_app(changed, fake_openai, agent))
        opened.append(client.__enter__())
        return client

    yield run
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def out(start):
    """Nora as someone first sees her."""
    return start()


@pytest.fixture
def locked(start):
    """A hosted copy with an access code."""
    return start(access_code=SecretStr(CODE), allowed_origins=[HOSTED])


def test_every_route_but_two_needs_a_sign_in(out, fake_openai):
    """Listed from the app itself, so a new route can't be forgotten."""
    routes = [
        (method, route.path)
        for route in out.app.routes
        for method in getattr(route, "methods", None) or []
        if route.path not in sessions.OPEN_PATHS
    ]
    wanted = {"/api/ask", "/api/live", "/api/job", "/api/job/reply", "/api/web"}
    assert wanted <= {path for _, path in routes}
    for method, path in routes:
        assert out.request(method, path, json={}).status_code == 401, path
    assert out.get("/api/health").status_code == 200
    assert fake_openai.requests == fake_openai.live_requests == []


def test_the_right_password_works_until_sign_out(out):
    """A copied cookie must stop working too."""
    assert out.get("/api/session").json() == {
        "signed_in": False,
        "needs_code": False,
        "demo_account": True,
        "member": "",
        "member_id": "",
        "shared_account": False,
        "uploads": False,
        "uploads_offered": True,
        "demo_uploads": True,
    }
    # Spaces around a name and capital letters in it don't matter.
    state = sign_in(out, "  sam sample ", SAM["password"])
    assert (state["member"], state["shared_account"]) == ("Sam Sample", False)
    assert out.get("/api/session").json() == state
    assert out.get("/api/handbook/sections").status_code == 200
    copy = out.cookies[sessions.COOKIE]
    assert out.delete("/api/session").json()["signed_in"] is False
    assert sessions.COOKIE not in out.cookies
    out.cookies.set(sessions.COOKIE, copy)
    assert out.get("/api/handbook/sections").status_code == 401


def test_the_demo_account_says_it_is_shared(out):
    """The page must not offer to keep one visitor's dates for the next."""
    assert sign_in(out)["shared_account"] is True


@pytest.mark.parametrize(
    "tried",
    [
        {**SAM, "password": "Made-up-words"},
        {**SAM, "password": "made-up-words "},
        {**SAM, "username": "nobody-here"},
        {**SAM, "username": "Alex"},
    ],
)
def test_every_wrong_try_gets_the_same_reply(out, tried):
    """The reply can't be used to find out which names exist."""
    reply = out.post("/api/session", json=tried)
    assert (reply.status_code, reply.json()) == (403, {"detail": sessions.WRONG})
    assert sessions.COOKIE not in out.cookies


def test_an_unknown_name_takes_the_same_work(people, monkeypatch):
    """Counted instead of timed, so the test never depends on a busy computer."""
    done = []
    real = people.check.__globals__["_scramble"]

    def counted(password, salt, *cost):
        """Scramble as usual, and note that it was done."""
        done.append(cost)
        return real(password, salt, *cost)

    monkeypatch.setattr("nora.users._scramble", counted)
    people.check(SAM["username"], "wrong")
    people.check("nobody-here", "wrong")
    assert len(done) == 2


def test_long_and_empty_input_is_refused_early(out):
    """A huge password would keep the server busy."""
    for bad in ({**SAM, "password": "x" * 129}, {**SAM, "username": "x" * 41}, {}):
        assert out.post("/api/session", json=bad).status_code == 422


def test_a_visitor_can_only_try_a_few_times(out, settings):
    """The right password waits its turn as well."""
    wrong = {**SAM, "password": "guess"}
    for _ in range(settings.sign_ins_per_minute):
        assert out.post("/api/session", json=wrong).status_code == 403
    assert out.post("/api/session", json=SAM).status_code == 429


def test_a_name_can_only_be_tried_a_few_times_from_anywhere(start, monkeypatch):
    """Many computers can't guess together, and the wait is short so nobody is locked out."""
    out = start(sign_ins_per_minute=1000)
    for n in range(sessions.NAME_TRIES):
        assert out.post("/api/session", json={**SAM, "password": f"g{n}"}).status_code == 403
    refused = out.post("/api/session", json=SAM)
    assert refused.status_code == 429 and refused.headers["retry-after"] == "60"
    # A name that doesn't exist runs out in the same way, and other names still work.
    for n in range(sessions.NAME_TRIES):
        out.post("/api/session", json={"username": "nobody", "password": f"g{n}"})
    nobody = {"username": "nobody", "password": "x"}
    assert out.post("/api/session", json=nobody).status_code == 429
    sign_in(out)
    later = sessions.time.monotonic() + sessions.NAME_WAIT_S + 1
    monkeypatch.setattr(sessions.time, "monotonic", lambda: later)
    assert out.post("/api/session", json=SAM).status_code == 200


def test_each_sign_in_gets_a_new_session(out):
    """An old cookie can't be planted and then used."""
    sign_in(out)
    first = out.cookies[sessions.COOKIE]
    sign_in(out, **{"name": SAM["username"], "password": SAM["password"]})
    assert out.cookies[sessions.COOKIE] != first
    out.cookies.clear()
    out.cookies.set(sessions.COOKIE, first)
    assert out.get("/api/session").json()["signed_in"] is False


def test_a_session_runs_out(out, monkeypatch):
    """Someone who walks away is signed out in the end."""
    sign_in(out)
    later = sessions.time.monotonic() + sessions.LASTS_S + 1
    monkeypatch.setattr(sessions.time, "monotonic", lambda: later)
    assert out.get("/api/handbook/sections").status_code == 401


def test_removing_someone_or_a_new_password_signs_them_out(out, people):
    """At once, and without a restart. Everyone else stays."""
    sign_in(out, SAM["username"], SAM["password"])
    people.change_password(SAM["username"], "new-made-up-words")
    assert out.get("/api/handbook/sections").status_code == 401
    sign_in(out, SAM["username"], "new-made-up-words")
    people.remove("Alex")
    assert out.get("/api/handbook/sections").status_code == 200
    people.remove(SAM["username"])
    assert out.get("/api/handbook/sections").status_code == 401


def test_the_code_is_asked_for_as_well(locked):
    """It does not replace the password, and neither one is enough alone."""
    assert locked.get("/api/session").json()["needs_code"] is True
    refused = locked.post("/api/session", json=SAM)
    assert (refused.status_code, refused.json()["detail"]) == (403, sessions.WRONG_CODE)
    assert CODE not in refused.text
    wrong = {**SAM, "password": "x", "code": CODE}
    assert locked.post("/api/session", json=wrong).status_code == 403
    assert locked.post("/api/session", json={**SAM, "code": "guess é"}).status_code == 403
    sign_in(locked, SAM["username"], SAM["password"], code=CODE)


def test_the_cookie_is_locked_down(locked):
    """Scripts can't read it, other sites can't send it, and HTTPS keeps it on HTTPS."""
    body = {**SAM, "code": CODE}
    plain = locked.post("/api/session", json=body).headers["set-cookie"].lower()
    assert "httponly" in plain and "samesite=strict" in plain
    assert "secure" not in plain  # or Safari would drop it on http://localhost
    reply = locked.post("/api/session", json=body, headers={"origin": HOSTED})
    assert "secure" in reply.headers["set-cookie"].lower()


def test_the_demo_account_can_be_turned_off(start):
    """For a hosted copy. The page then hides the button too."""
    out = start(demo_account=False)
    assert out.get("/api/session").json()["demo_account"] is False
    demo = {"username": "demo", "password": "demo"}
    assert out.post("/api/session", json=demo).status_code == 403
    assert out.post("/api/session", json=SAM).status_code == 200


@pytest.mark.parametrize(
    "changes",
    [
        {},  # on the owner's own computer
        {"allowed_origins": [HOSTED], "demo_account": False},
        {"hosted": True, "access_code": SecretStr(CODE)},
    ],
)
def test_a_safe_copy_starts(start, changes):
    """Local use needs no extra settings."""
    assert start(**changes).get("/api/health").status_code == 200


@pytest.mark.parametrize(
    "changes",
    [
        {"allowed_origins": [HOSTED]},
        {"hosted": True},  # its web address was never set, but the Docker image says so
        {"hosted": True, "access_code": SecretStr("short")},
    ],
)
def test_an_open_hosted_copy_does_not_start(start, changes):
    """Anyone who knows the demo account could spend the owner's credit."""
    with pytest.raises(sessions.UnsafeSettings, match="NORA_DEMO_ACCOUNT=false"):
        start(**changes)


def test_a_short_password_stops_working_when_hosted(start, settings, people, caplog):
    """It was fine on the owner's computer. The visitor learns nothing, but the log says why."""
    people.add("Kim", "short")
    kim = {"username": "Kim", "password": "short"}
    assert start().post("/api/session", json=kim).status_code == 200
    out = start(hosted=True, demo_account=False)
    reply = out.post("/api/session", json=kim)
    assert (reply.status_code, reply.json()["detail"]) == (403, sessions.WRONG)
    assert "password_too_short_for_hosting" in caplog.text
    assert "Kim" not in caplog.text and "kim" not in caplog.text
    assert out.post("/api/session", json=SAM).status_code == 200


def test_the_demo_account_works_behind_an_access_code(start):
    """Its short password is public anyway. The code is what keeps strangers out."""
    sign_in(start(hosted=True, access_code=SecretStr(CODE)), code=CODE)


def test_a_damaged_file_lets_nobody_in(start, settings, people, caplog):
    """It is never replaced, because it may only need a small repair."""
    settings.users_file.write_text('{"users": {"demo": {"name": "secret-remains"')
    out = start()
    reply = out.post("/api/session", json={"username": "demo", "password": "demo"})
    assert (reply.status_code, reply.json()["detail"]) == (503, sessions.UNREADABLE)
    assert "users_file_unreadable" in caplog.text and "secret-remains" not in caplog.text
    assert "secret-remains" in settings.users_file.read_text()


def test_a_deleted_file_signs_everyone_out(out, settings):
    """And it comes back with only the demo account at the next start."""
    sign_in(out)
    settings.users_file.unlink()
    assert out.get("/api/handbook/sections").status_code == 401


def test_names_and_passwords_are_never_logged(out, caplog):
    """Right or wrong, neither belongs in a log."""
    caplog.set_level("DEBUG")
    out.post("/api/session", json=SAM)
    out.post("/api/session", json={"username": "zebra-name", "password": "zebra-word"})
    out.post("/api/session", json={"username": "zebra-name", "password": "zebra" * 99})
    logged = caplog.text.lower()
    assert "/api/session" in logged
    assert not any(w in logged for w in ("zebra", "sam sample", "made-up-words"))


def test_a_refused_sign_in_does_not_repeat_the_password(out):
    """Error replies can end up in a browser's or a proxy's log."""
    reply = out.post("/api/session", json={**SAM, "password": "zebra" * 99})
    assert "zebra" not in reply.text


def test_another_site_cannot_sign_anyone_out(api):
    """DELETE changes something, so it gets the same check as POST."""
    reply = api.delete("/api/session", headers={"origin": "https://evil.example"})
    assert reply.status_code == 403


def test_the_file_is_the_only_place_users_are_kept(out, settings):
    """And what the page is given holds no hash."""
    saved = json.loads(settings.users_file.read_text())["users"]
    state = json.dumps(sign_in(out, SAM["username"], SAM["password"]))
    assert saved["sam sample"]["hash"] not in state and saved["sam sample"]["salt"] not in state

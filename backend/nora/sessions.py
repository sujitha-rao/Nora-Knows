"""Signing in with a username and password, and remembering it with a cookie.

The list of users is in users.py. A shared access code can be asked for as well.
"""

import asyncio
import hmac
import logging
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from nora.config import MIN_HOSTED_PASSWORD, Settings
from nora.users import DEMO, MAX_NAME, MAX_PASSWORD, User, Users, UsersError, tidy

log = logging.getLogger(__name__)

COOKIE = "nora_session"
LASTS_S = 12 * 60 * 60
# What a page may do before anyone signs in: check the version, sign in and sign out.
OPEN_PATHS = frozenset({"/api/health", "/api/session"})

# One message for every reason, so it can't be used to find out which names exist.
WRONG = "That didn't match. Please check the username and password."
WRONG_CODE = "That code isn't right. Please check it and try again."
TOO_MANY = "Too many tries. Please wait a minute, then try again."
UNREADABLE = "Nora can't check sign-ins right now. Her owner can find the reason in the log."

NAME_TRIES, NAME_WAIT_S = 10, 60  # short, so a stranger can't lock anyone out for long
CHECKS_AT_ONCE = 2  # each password check needs about 32 MB for a moment


class SignIn(BaseModel):
    """What the sign-in page sends. The code is empty when the owner has not set one."""

    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=MAX_NAME)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD)
    code: str = Field(default="", max_length=200)


class SessionState(BaseModel):
    """What the page needs to know to show the sign-in page or the conversation."""

    signed_in: bool
    needs_code: bool
    demo_account: bool  # offer the one-click way in
    member: str = ""  # the signed-in name
    member_id: str = ""  # random, for keeping saved dates apart in one browser
    shared_account: bool = False  # the demo account, which anyone may use
    uploads: bool = False  # may this person ask about a PDF of their own?
    uploads_offered: bool = False  # uploading is switched on here, for some accounts at least
    demo_uploads: bool = False  # the demo account may upload too


@dataclass(frozen=True)
class _Session:
    """One signed-in browser."""

    ends: float
    name: str
    hash: str  # of the password at the time, so changing it ends the session


class Sessions:
    """Who is signed in, held in memory. A restart signs everyone out."""

    def __init__(self, settings: Settings, users: Users):
        """Start with nobody signed in."""
        self._code = settings.access_code.get_secret_value().strip()
        self._users = users
        self._demo_account = settings.demo_account
        self._uploads = settings.uploads_on
        self._hosted = settings.is_hosted
        self._sessions: dict[str, _Session] = {}
        self._wrong: dict[str, deque[float]] = defaultdict(deque)  # wrong tries for each name
        self._checking = asyncio.Semaphore(CHECKS_AT_ONCE)

    async def check(self, given: SignIn) -> User:
        """The user who is signing in, or a refusal that gives nothing away."""
        code = given.code.strip().encode()
        if self._code and not hmac.compare_digest(code, self._code.encode()):
            raise HTTPException(403, WRONG_CODE)
        name = tidy(given.username)
        wrong = self._recent(name)
        if len(wrong) >= NAME_TRIES:
            raise HTTPException(429, TOO_MANY, {"Retry-After": str(NAME_WAIT_S)})
        # Counted before the slow check, so many tries at once can't slip past the limit.
        now = time.monotonic()
        wrong.append(now)
        try:
            async with self._checking:
                user = await asyncio.to_thread(self._users.check, given.username, given.password)
        except UsersError:
            log.error("users_file_unreadable")
            raise HTTPException(503, UNREADABLE) from None
        if user is None:
            raise HTTPException(403, WRONG)
        self._wrong.pop(name, None)
        return user

    def _recent(self, name: str) -> deque[float]:
        """This name's wrong tries in the last minute. Older ones are forgotten."""
        since = time.monotonic() - NAME_WAIT_S
        for key in [k for k, tries in self._wrong.items() if not tries or tries[-1] <= since]:
            del self._wrong[key]
        tries = self._wrong[name]
        while tries and tries[0] <= since:
            tries.popleft()
        return tries

    def user(self, request: Request) -> User | None:
        """Who sent this request, if they are signed in and still on the list."""
        session = self._sessions.get(request.cookies.get(COOKIE, ""))
        if session is None or session.ends <= time.monotonic():
            return None
        try:
            user = self._users.find(session.name)
        except UsersError:
            return None
        return user if user and user.hash == session.hash else None

    def owner(self, request: Request) -> str:
        """This browser's session token. What is held for it belongs to nobody else."""
        return request.cookies.get(COOKIE, "") if self.user(request) else ""

    def allows(self, request: Request) -> bool:
        """May this request go ahead?"""
        path = request.url.path
        if not path.startswith("/api/") or path in OPEN_PATHS:
            return True
        return self.user(request) is not None

    def start(self, user: User, request: Request, response: Response) -> None:
        """Sign this browser in, with a cookie that scripts can't read and other sites can't use."""
        now = time.monotonic()
        self.end(request, response)  # a new token every time, and never two for one browser
        self._sessions = {token: s for token, s in self._sessions.items() if s.ends > now}
        token = secrets.token_urlsafe(32)
        self._sessions[token] = _Session(now + LASTS_S, tidy(user.name), user.hash)
        # Behind a proxy the request arrives as plain HTTP, but the browser's Origin says HTTPS.
        secure = "https" in (request.url.scheme, request.headers.get("origin", "").split(":")[0])
        response.set_cookie(
            COOKIE, token, max_age=LASTS_S, httponly=True, samesite="strict", secure=secure
        )

    def end(self, request: Request, response: Response) -> None:
        """Sign this browser out. The old cookie is useless even if someone kept a copy."""
        self._sessions.pop(request.cookies.get(COOKIE, ""), None)
        response.delete_cookie(COOKIE, httponly=True, samesite="strict")

    def may_upload(self, user: User | None) -> bool:
        """May this person upload PDFs? Not on a hosted demo account, which strangers could use."""
        if user is None or not self._uploads:
            return False
        return self._demo_may_upload if tidy(user.name) == DEMO else True

    @property
    def uploads_on(self) -> bool:
        """Is uploading switched on here, for some accounts at least?"""
        return self._uploads

    @property
    def _demo_may_upload(self) -> bool:
        """Only on a copy that nobody else can reach, because everyone knows its password."""
        return self._uploads and not self._hosted

    def state(self, user: User | None) -> SessionState:
        """Describe this for the page."""
        shared = user is not None and tidy(user.name) == DEMO
        return SessionState(
            signed_in=user is not None,
            needs_code=bool(self._code),
            demo_account=self._demo_account,
            member=user.name if user else "",
            member_id=user.id if user else "",
            shared_account=shared,
            uploads=self.may_upload(user),
            uploads_offered=self._uploads,
            demo_uploads=self._demo_may_upload,
        )


class UnsafeSettings(RuntimeError):
    """These settings would let anyone in, so Nora must not start."""


def refuse_if_open(settings: Settings) -> None:
    """Stop a copy that others can reach from starting while everyone knows a way in."""
    code = settings.access_code.get_secret_value().strip()
    if settings.is_hosted and settings.demo_account and len(code) < MIN_HOSTED_PASSWORD:
        log.error("refused_to_start reason=demo_account_is_public")
        raise UnsafeSettings(
            "Nora did not start: others can reach this copy, and everyone knows the demo "
            f"account's password. Set NORA_DEMO_ACCOUNT=false, or set NORA_ACCESS_CODE to at "
            f"least {MIN_HOSTED_PASSWORD} characters. Only trying the Docker image on your own "
            "computer? Set NORA_HOSTED=false."
        )

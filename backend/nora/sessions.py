"""Signing in. There are no accounts: one made-up demo member, and an optional shared code.

Nora never asks for a member ID, a password or anything else about a real person.
"""

import hmac
import secrets
import time

from fastapi import Request, Response
from pydantic import BaseModel, ConfigDict, Field

from nora.config import Settings

COOKIE = "nora_session"
LASTS_S = 12 * 60 * 60
DEMO_MEMBER = "Sam Sample"
# What a page may do before anyone signs in: check the version, sign in and sign out.
OPEN_PATHS = frozenset({"/api/health", "/api/session"})


class SignIn(BaseModel):
    """What the sign-in page sends. The code is empty when the owner has not set one."""

    model_config = ConfigDict(extra="forbid")
    code: str = Field(default="", max_length=200)


class SessionState(BaseModel):
    """What the page needs to know to show the sign-in page or the conversation."""

    signed_in: bool
    needs_code: bool
    member: str = DEMO_MEMBER


class Sessions:
    """Who is signed in, held in memory. A restart signs everyone out."""

    def __init__(self, settings: Settings):
        self._code = settings.access_code.get_secret_value().strip()
        self._ends: dict[str, float] = {}  # each session's token, and when it stops working

    @property
    def needs_code(self) -> bool:
        """Has the owner set an access code?"""
        return bool(self._code)

    def accepts(self, code: str) -> bool:
        """Is this the right code? Takes as long for a near miss as for a wild guess."""
        return not self._code or hmac.compare_digest(code.strip().encode(), self._code.encode())

    def signed_in(self, request: Request) -> bool:
        """Does this request come with a session that is still good?"""
        return self._ends.get(request.cookies.get(COOKIE, ""), 0) > time.monotonic()

    def allows(self, request: Request) -> bool:
        """May this request go ahead? Without a code there is nothing to protect."""
        path = request.url.path
        if not self._code or not path.startswith("/api/") or path in OPEN_PATHS:
            return True
        return self.signed_in(request)

    def start(self, request: Request, response: Response) -> None:
        """Sign this browser in, with a cookie that scripts can't read and other sites can't use."""
        now = time.monotonic()
        self.end(request, response)  # never two for one browser
        self._ends = {token: end for token, end in self._ends.items() if end > now}
        token = secrets.token_urlsafe(32)
        self._ends[token] = now + LASTS_S
        # Behind a proxy the request arrives as plain HTTP, but the browser's Origin says HTTPS.
        secure = "https" in (request.url.scheme, request.headers.get("origin", "").split(":")[0])
        response.set_cookie(
            COOKIE, token, max_age=LASTS_S, httponly=True, samesite="strict", secure=secure
        )

    def end(self, request: Request, response: Response) -> None:
        """Sign this browser out. The old cookie is useless even if someone kept a copy."""
        self._ends.pop(request.cookies.get(COOKIE, ""), None)
        response.delete_cookie(COOKIE, httponly=True, samesite="strict")

    def state(self, signed_in: bool) -> SessionState:
        """Describe this for the page."""
        return SessionState(signed_in=signed_in, needs_code=self.needs_code)

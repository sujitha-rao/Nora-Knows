"""Web safety: rate limits, origin checks, security headers and request logs."""

import logging
import time
import traceback
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers

from nora import tracing
from nora.config import Settings
from nora.documents.limits import TOO_BIG
from nora.sessions import Sessions

log = logging.getLogger("nora.request")

# The page may load only its own files and talk only to its own server.
CONTENT_POLICY = "; ".join(
    [
        "default-src 'self'",
        "img-src 'self' data: blob:",
        "media-src 'self' blob:",
        "style-src 'self' 'unsafe-inline'",
        "font-src 'self' data:",
        "worker-src 'self' blob:",
        "connect-src 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "base-uri 'none'",
    ]
)


SOMETHING_WRONG = "Something went wrong. Please try again."
TOO_LARGE = "That file is too large. Please use a photo under 8 MB."


class BodyLimit:
    """Stops a request that is too big while it is still arriving, and keeps it off the disk."""

    def __init__(self, app, settings: Settings):
        """Keep the limits."""
        self._app = app
        self._settings = settings

    async def __call__(self, scope, receive, send) -> None:
        """Refuse by the stated size at once, or by counting if the size was not stated."""
        if scope["type"] != "http":
            return await self._app(scope, receive, send)
        settings = self._settings
        limit, refusal = {
            # The most a PDF may have. The route itself holds a photo to its smaller limit.
            "/api/letter": (
                settings.max_letter_pdf_bytes,
                TOO_BIG.format(n=settings.max_letter_pdf_bytes // 1024**2),
            ),
            "/api/document": (
                settings.max_pdf_bytes,
                TOO_BIG.format(n=settings.max_pdf_bytes // 1024**2),
            ),
        }.get(scope["path"], (settings.max_json_bytes, TOO_LARGE))
        stated = Headers(scope=scope).get("content-length", "")
        if stated.isdigit() and int(stated) > limit:
            return await JSONResponse({"detail": refusal}, 413)(scope, receive, send)
        arrived = 0

        async def counted() -> dict:
            """Pass on each part of the request, until there are too many."""
            nonlocal arrived
            message = await receive()
            arrived += len(message.get("body", b""))
            if arrived > limit:
                raise HTTPException(413, refusal)
            return message

        await self._app(scope, counted, send)


class RateLimiter:
    """Sliding window per visitor, held in memory. Use Redis if you run several workers."""

    def __init__(self, limit: int, seconds: float):
        """Keep the limits."""
        self._limit = limit
        self._seconds = seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def __call__(self, request: Request) -> None:
        """Count this request, or refuse it with the number of seconds to wait."""
        now = time.monotonic()
        visitor = request.client.host if request.client else "unknown"
        # Forget visitors with no recent requests, so memory does not grow.
        for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self._seconds]:
            del self._hits[key]
        hits = self._hits[visitor]
        while hits and hits[0] <= now - self._seconds:
            hits.popleft()
        if len(hits) >= self._limit:
            wait = int(hits[0] + self._seconds - now) + 1
            raise HTTPException(
                429, "That's a lot at once. Please wait a moment.", {"Retry-After": str(wait)}
            )
        hits.append(now)


def _conversation(request: Request) -> str | None:
    """The page's random id for this conversation. Anything that isn't a UUID is ignored."""
    try:
        return str(uuid.UUID(request.headers.get("x-nora-conversation", "")))
    except ValueError:
        return None


def install(app: FastAPI, settings: Settings, sessions: Sessions) -> None:
    """Wrap every request in the checks, headers and logging below."""
    app.add_middleware(BodyLimit, settings=settings)

    @app.exception_handler(RequestValidationError)
    async def bad_input(_: Request, error: RequestValidationError) -> JSONResponse:
        """Say what was wrong without repeating it, since it may be a password or a letter."""
        problems = [{key: e[key] for key in ("type", "loc", "msg")} for e in error.errors()]
        return JSONResponse({"detail": problems}, 422)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Browsers send Origin with a change, so another site cannot spend the owner's credit.
        """Refuse other sites, then handle and log the request."""
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        tracing.request_id.set(request_id)
        tracing.conversation_id.set(_conversation(request))
        origin = request.headers.get("origin")
        if (
            request.method not in ("GET", "HEAD")
            and origin
            and origin not in settings.allowed_origins
        ):
            response = JSONResponse({"detail": "This site may not call Nora."}, 403)
        elif not sessions.allows(request):  # checked here so that no route can forget to
            response = JSONResponse({"detail": "Please sign in first."}, 401)
        else:
            try:
                response = await call_next(request)
            except Exception as error:
                # An error's message can quote the member, so log its kind and place, not its text.
                place = traceback.extract_tb(error.__traceback__)[-1]
                log.error(
                    "unhandled id=%s path=%s type=%s at=%s:%s",
                    request_id,
                    request.url.path,
                    type(error).__name__,
                    place.filename,
                    place.lineno,
                )
                response = JSONResponse({"detail": SOMETHING_WRONG}, 500)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
        response.headers["Content-Security-Policy"] = CONTENT_POLICY
        if request.url.path.startswith("/api/") and "pdf" not in request.url.path:
            response.headers["Cache-Control"] = "no-store"
        elif response.headers.get("content-type", "").startswith("text/html"):
            # Always ask for the newest page. Its scripts have new names after every build.
            response.headers["Cache-Control"] = "no-cache"
        # Paths and timings only. Questions, answers and letters are never logged.
        log.info(
            "request id=%s method=%s path=%s status=%d ms=%d",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            (time.perf_counter() - started) * 1000,
        )
        return response

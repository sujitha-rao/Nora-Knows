"""Web safety: rate limits, origin checks, security headers and request logs."""

import logging
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from nora.config import Settings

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


class RateLimiter:
    """Sliding window per visitor, held in memory. Use Redis if you run several workers."""

    def __init__(self, limit: int, seconds: float):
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


def install(app: FastAPI, settings: Settings) -> None:
    """Wrap every request in the checks, headers and logging below."""

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Browsers send Origin with a POST, so another site cannot spend the owner's credit.
        request_id = uuid.uuid4().hex[:12]
        started = time.perf_counter()
        origin = request.headers.get("origin")
        if request.method == "POST" and origin and origin not in settings.allowed_origins:
            response = JSONResponse({"detail": "This site may not call Nora."}, 403)
        else:
            try:
                response = await call_next(request)
            except Exception:
                log.exception("unhandled id=%s path=%s", request_id, request.url.path)
                response = JSONResponse({"detail": "Something went wrong. Please try again."}, 500)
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

"""Web safety: rate limits, origin checks, security headers and request logs."""

import logging
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from nora.config import Settings

log = logging.getLogger("nora.request")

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
        now = time.monotonic()
        visitor = request.client.host if request.client else "unknown"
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
    @app.middleware("http")
    async def guard(request: Request, call_next):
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

"""Request size and rate limits (feature 31; brief F: oversized and excessive
requests are rejected).

- Size: at most JSON_LIMIT bytes per request (UPLOAD_LIMIT on upload
  routes). The declared Content-Length is checked first, and the bytes are
  also counted as they arrive, so a request that lies about its size, or
  streams without declaring one, is still cut off.
- Rate: at most RATE_LIMIT requests per client IP per minute (sliding
  window, in memory). Over the limit → 429 with Retry-After, and one `abuse`
  security event per IP per window.

Limitation: the rate window lives in this process's memory, so it resets on
restart and is per process; behind several API instances it would move to
a shared store (e.g. Redis or Cloud Armor on GCP).
"""

import re
from collections import defaultdict, deque
from datetime import timedelta

from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core import clock
from app.core.db import SessionLocal
from app.models import MAX_UPLOAD_BYTES
from app.services import security_event_service, throttle_service

JSON_LIMIT = 1024 * 1024
UPLOAD_LIMIT = MAX_UPLOAD_BYTES + 64 * 1024
UPLOAD_PATH = re.compile(r"^/lessons/[^/]+/files$")
RATE_LIMIT = 300
WINDOW = timedelta(minutes=1)

SWEEP_EVERY = 1000  # requests between sweeps of idle clients

# Sliding-window state, per client IP (module level so tests can reset it).
HITS: dict[str, deque] = defaultdict(deque)
REPORTED: dict[str, object] = {}
REQUESTS_SINCE_SWEEP = 0


def reset() -> None:
    global REQUESTS_SINCE_SWEEP
    HITS.clear()
    REPORTED.clear()
    REQUESTS_SINCE_SWEEP = 0


def sweep(now) -> None:
    """Forget clients with no request inside the window, so memory cannot grow
    without bound (e.g. many spoofed addresses) (3.17 E5)."""
    for ip in [ip for ip, hits in HITS.items() if not hits or now - hits[-1] >= WINDOW]:
        del HITS[ip]
        REPORTED.pop(ip, None)


class BodySizeLimit:
    """Pure ASGI middleware, so it can count bytes as they are received."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = UPLOAD_LIMIT if UPLOAD_PATH.match(scope["path"]) else JSON_LIMIT
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            return await JSONResponse({"detail": "request too large"}, status_code=413)(scope, receive, send)
        received, answered = 0, False

        async def counting_receive():
            nonlocal received, answered
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit and not answered:
                    answered = True  # answer 413 ourselves, then tell the app the client is gone
                    await JSONResponse({"detail": "request too large"}, status_code=413)(scope, receive, send)
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message):
            if not answered:  # once we have answered, the app's own response is dropped
                await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except Exception:
            if not answered:
                raise  # a real error, not the cut-off body


class RateLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        global REQUESTS_SINCE_SWEEP
        ip = throttle_service.clean_ip(scope["client"][0] if scope.get("client") else None) or "unknown"
        now = clock.now()
        REQUESTS_SINCE_SWEEP += 1
        if REQUESTS_SINCE_SWEEP >= SWEEP_EVERY:
            sweep(now)
            REQUESTS_SINCE_SWEEP = 0
        window = HITS[ip]
        while window and now - window[0] >= WINDOW:
            window.popleft()
        if len(window) >= RATE_LIMIT:
            if REPORTED.get(ip) != window[0]:  # one event per IP per window
                REPORTED[ip] = window[0]
                with SessionLocal() as db:
                    security_event_service.record(db, "abuse", "rate_limited", now,
                                                  ip=None if ip == "unknown" else ip,
                                                  target=Request(scope).url.path)
                    db.commit()
            retry = int((WINDOW - (now - window[0])).total_seconds()) + 1
            response = JSONResponse({"detail": "too many requests"}, status_code=429,
                                    headers={"Retry-After": str(retry)})
            return await response(scope, receive, send)
        window.append(now)
        await self.app(scope, receive, send)

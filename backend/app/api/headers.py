"""Middleware applied to every request: no-cache headers (feature 7) and the
privacy-safe access log (feature 19)."""

import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

access_log = logging.getLogger("biki.access")


class NoStoreMiddleware(BaseHTTPMiddleware):
    """`Cache-Control: no-store` on every response.

    Every API response is personal (a child's records, a session's identity),
    so neither the browser nor any proxy may keep a copy. On a shared school
    computer (INC-006), the back button or the browser cache must not show
    the previous child's data after they sign out.
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"  # for old HTTP/1.0 caches
        return response


class AccessLogMiddleware(BaseHTTPMiddleware):
    """One line per request: method, path, status, duration. Never the query
    string, body, cookies or headers (they can carry personal data)."""

    async def dispatch(self, request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        access_log.info("%s %s %s %dms", request.method, request.url.path, response.status_code,
                        (time.perf_counter() - start) * 1000)
        return response

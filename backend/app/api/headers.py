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


API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# Swagger/ReDoc pages need their scripts and styles from the CDN.
DOCS_CSP = ("default-src 'none'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
            "connect-src 'self'; frame-ancestors 'none'")
DOCS_PATHS = ("/docs", "/redoc")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Feature 28: headers that stop the browser from misusing API responses.

    - nosniff: a response is only ever treated as its declared type, so a
      JSON body containing markup can never be run as HTML or script;
    - Content-Security-Policy: API responses may load nothing and may not be
      framed (the React app sets its own policy for its pages);
    - frame-ancestors / X-Frame-Options: no clickjacking;
    - Referrer-Policy: URLs with record ids are not leaked to other sites.
    HSTS is left out: the sandbox runs on plain http://localhost.
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            DOCS_CSP if request.url.path.startswith(DOCS_PATHS) else API_CSP)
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

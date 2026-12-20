"""Response headers applied to every API response (feature 7)."""

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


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

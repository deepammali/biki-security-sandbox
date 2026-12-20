"""Request-level checks shared by every route."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core import clock
from app.core.db import get_db
from app.models import AuthSession, User
from app.services import auth_service, authz_service
from app.services.policy import Actor

COOKIE_NAME = "biki_session"
CSRF_HEADER = "X-BIKI-CSRF"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def require_csrf_header(request: Request) -> None:
    """CSRF check for cookie sessions (DESIGN_DECISIONS 2.2, 3.1 D10).

    A plain cross-site form or link cannot add a custom header, and a
    cross-site script that tries is blocked by CORS. So any state-changing
    request without it is refused, together with SameSite=Strict.
    """
    if request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status_code=403, detail="missing CSRF header")


def current_session(request: Request, db: Session = Depends(get_db)) -> tuple[AuthSession, User]:
    """The caller's valid session, or 401. Identity comes only from here."""
    try:
        return auth_service.authenticate(db, request.cookies.get(COOKIE_NAME), clock.now())
    except auth_service.NotAuthenticated:
        raise HTTPException(status_code=401, detail="not signed in")


def current_actor(db: Session = Depends(get_db),
                  auth: tuple[AuthSession, User] = Depends(current_session)) -> Actor:
    """The caller as the permission check sees them: role plus school, classes
    or verified children, all loaded from the database (feature 8)."""
    _session, user = auth
    return authz_service.load_actor(db, user, clock.now())

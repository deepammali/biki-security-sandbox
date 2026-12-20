"""Routes for login, logout and "who am I" (features 1, 6)."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import COOKIE_NAME, current_session
from app.api.schemas import Identity, LoginRequest
from app.core import clock, config
from app.core.db import get_db
from app.models import AuthSession, User
from app.services import auth_service, throttle_service

router = APIRouter(prefix="/auth", tags=["auth"])

# One message for every failure, so responses don't reveal which accounts exist.
LOGIN_FAILED = "invalid email or password"
LOGIN_THROTTLED = "too many attempts, try again later"


def set_session_cookie(response: Response, token: str, max_age: int) -> None:
    response.set_cookie(COOKIE_NAME, token, max_age=max_age, httponly=True,
                        secure=config.COOKIE_SECURE, samesite="strict", path="/")


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=config.COOKIE_SECURE,
                           samesite="strict", path="/")


@router.post("/login", response_model=Identity)
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = throttle_service.clean_ip(request.client.host if request.client else None)
    try:
        result = auth_service.login(db, body.email, body.password,
                                    request.cookies.get(COOKIE_NAME), ip, clock.now())
    except auth_service.LoginFailed:
        raise HTTPException(status_code=401, detail=LOGIN_FAILED)
    except auth_service.LoginThrottled:
        retry = int(throttle_service.WINDOW.total_seconds())
        raise HTTPException(status_code=429, detail=LOGIN_THROTTLED, headers={"Retry-After": str(retry)})
    set_session_cookie(response, result.token, int(result.lifetime.total_seconds()))
    return Identity(id=result.user.id, role=result.user.role)


@router.get("/me", response_model=Identity)
def me(auth: tuple[AuthSession, User] = Depends(current_session)):
    """The frontend learns the role from the server, never stores it."""
    _session, user = auth
    return Identity(id=user.id, role=user.role)


@router.post("/logout", status_code=204)
def logout(response: Response, db: Session = Depends(get_db),
           auth: tuple[AuthSession, User] = Depends(current_session)):
    session, _user = auth
    auth_service.logout(db, session, clock.now())
    clear_session_cookie(response)


@router.post("/logout-all", status_code=204)
def logout_all(response: Response, db: Session = Depends(get_db),
               auth: tuple[AuthSession, User] = Depends(current_session)):
    """Sign out everywhere: ends this user's sessions on every device."""
    _session, user = auth
    auth_service.revoke_all_sessions(db, user.id, clock.now())
    clear_session_cookie(response)

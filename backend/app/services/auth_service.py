"""Login, session checks and logout (features 1, 2, 6).

Server-side sessions (DESIGN_DECISIONS 1.14, 2.2, 1.29 C16): the browser
holds a random token; the database holds only its SHA-256 hash. A session
is valid while it is not revoked, not past its absolute lifetime, not idle
longer than the idle timeout, and its user is still active.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.passwords import verify_password
from app.models import AuthSession, User
from app.repositories import sessions as session_repo
from app.repositories import users as user_repo
from app.services import throttle_service

# role -> (absolute lifetime, idle timeout). Fixed in code like the RBAC
# mapping (1.13, 1.14).
SESSION_POLICY: dict[str, tuple[timedelta, timedelta]] = {
    "student": (timedelta(hours=8), timedelta(minutes=30)),
    "teacher": (timedelta(hours=3), timedelta(minutes=30)),
    "guardian": (timedelta(hours=1), timedelta(minutes=30)),
    "school_admin": (timedelta(hours=1), timedelta(minutes=30)),
    "platform_admin": (timedelta(hours=1), timedelta(minutes=30)),
}


class LoginFailed(Exception):
    """Wrong email, wrong password, or an account that may not sign in."""


class LoginThrottled(Exception):
    """Too many recent failures for this account + IP, or this IP (feature 3)."""


class NotAuthenticated(Exception):
    """No valid session."""


@dataclass
class LoginResult:
    user: User
    token: str  # goes to the browser; never stored
    lifetime: timedelta


def hash_token(token: str) -> bytes:
    # A fast hash is fine here: the token is 32 random bytes, not a guessable
    # password.
    return hashlib.sha256(token.encode()).digest()


def _active(db: Session, token: str, now: datetime) -> tuple[AuthSession, User] | None:
    found = session_repo.get_with_user(db, hash_token(token))
    if found is None:
        return None
    session, user = found
    _lifetime, idle = SESSION_POLICY[user.role]
    if (session.revoked_at is not None
            or now >= session.expires_at
            or now - session.last_seen_at >= idle
            or user.status != "active"):
        return None
    return session, user


def login(db: Session, email: str, password: str, previous_token: str | None,
          ip: str | None, now: datetime) -> LoginResult:
    user = user_repo.get_by_email(db, email)

    # Throttled attempts are refused before the password is checked, so they
    # tell an attacker nothing about the password.
    if throttle_service.is_throttled(db, email, ip, now):
        throttle_service.record(db, "login_throttled", email, ip, user, now)
        db.commit()
        raise LoginThrottled

    # Always run the password check (against a dummy hash if the email is
    # unknown) so timing does not reveal whether the account exists.
    password_ok = verify_password(user.password_hash if user else None, password)
    if user is None or not password_ok or user.status != "active":
        throttle_service.record_failure(db, email, ip, user, now)
        db.commit()
        raise LoginFailed
    throttle_service.record(db, "login_succeeded", email, ip, user, now)

    # Shared browser (INC-006): signing in revokes whatever session this
    # browser was holding, even if it belonged to someone else.
    if previous_token:
        previous = _active(db, previous_token, now)
        if previous:
            previous[0].revoked_at = now

    token = secrets.token_urlsafe(32)
    lifetime, _idle = SESSION_POLICY[user.role]
    session_repo.add(db, AuthSession(token_hash=hash_token(token), user_id=user.id, created_at=now,
                                     last_seen_at=now, expires_at=now + lifetime))
    db.commit()
    return LoginResult(user=user, token=token, lifetime=lifetime)


def authenticate(db: Session, token: str | None, now: datetime) -> tuple[AuthSession, User]:
    """The caller's valid session. Activity resets the idle timer only."""
    found = _active(db, token, now) if token else None
    if found is None:
        raise NotAuthenticated
    session, _user = found
    session.last_seen_at = now
    db.commit()
    return found


def logout(db: Session, session: AuthSession, now: datetime) -> None:
    if session.revoked_at is None:
        session.revoked_at = now
    db.commit()


def revoke_all_sessions(db: Session, user_id: str, now: datetime) -> int:
    """End every session of a user, on every device (feature 2).

    Used by "sign out everywhere" now; account disable (feature 5) and
    incident containment (Level 2, part I) reuse it.
    """
    count = session_repo.revoke_all_for_user(db, user_id, now)
    db.commit()
    return count

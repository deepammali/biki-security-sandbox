"""Queries on login sessions."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import AuthSession, User


def add(db: Session, session: AuthSession) -> None:
    db.add(session)


def get_with_user(db: Session, token_hash: bytes) -> tuple[AuthSession, User] | None:
    """The session with this token hash and its user, whatever their state."""
    row = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.token_hash == token_hash)
    ).first()
    return (row[0], row[1]) if row else None


def revoke_all_for_user(db: Session, user_id: str, now: datetime) -> int:
    """Revoke every not-yet-revoked session of a user; returns how many."""
    result = db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return result.rowcount


def revoke_everything(db: Session, now: datetime) -> int:
    """After a restore nobody keeps a session from before the incident."""
    return db.execute(update(AuthSession).where(AuthSession.revoked_at.is_(None))
                      .values(revoked_at=now).execution_options(synchronize_session=False)).rowcount

"""Queries on login sessions."""

from sqlalchemy import select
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

"""Queries on accounts."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User


def get(db: Session, user_id: str) -> User | None:
    return db.get(User, user_id)


def get_by_email(db: Session, email: str) -> User | None:
    """Case-insensitive match (backed by the unique index on lower(email))."""
    return db.scalars(select(User).where(func.lower(User.email) == email.lower())).first()


def add(db: Session, user: User) -> None:
    db.add(user)
    db.flush()  # the profile row's foreign key needs the user row first

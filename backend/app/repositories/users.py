"""Queries on accounts."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User


def get_by_email(db: Session, email: str) -> User | None:
    """Case-insensitive match (backed by the unique index on lower(email))."""
    return db.scalars(select(User).where(func.lower(User.email) == email.lower())).first()

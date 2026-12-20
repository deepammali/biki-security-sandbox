"""Queries on schools."""

from sqlalchemy.orm import Session

from app.models import School


def get(db: Session, school_id: str) -> School | None:
    return db.get(School, school_id)

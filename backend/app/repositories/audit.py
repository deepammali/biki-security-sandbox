"""Queries on the audit log (append-only: insert and read only)."""

from sqlalchemy.orm import Session

from app.models import AuditLog


def add(db: Session, entry: AuditLog) -> None:
    db.add(entry)

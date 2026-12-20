"""Queries on security events (append-only: insert and read only)."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SecurityEvent


def add(db: Session, event: SecurityEvent) -> None:
    db.add(event)


def count_since(db: Session, event_type: str, since: datetime, *,
                identifier_hash: str | None = None, ip_address: str | None = None) -> int:
    """How many events of this type since `since`, optionally for one
    identifier and/or one IP address."""
    query = select(func.count()).select_from(SecurityEvent).where(
        SecurityEvent.event_type == event_type, SecurityEvent.observed_at > since)
    if identifier_hash is not None:
        query = query.where(SecurityEvent.identifier_hash == identifier_hash)
    if ip_address is not None:
        query = query.where(SecurityEvent.ip_address == ip_address)
    return db.scalar(query)

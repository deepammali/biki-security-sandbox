"""Queries on the audit log (append-only: insert and read only)."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog

BREAK_GLASS_GRANTED = "break_glass.granted"


def add(db: Session, entry: AuditLog) -> None:
    db.add(entry)


def break_glass_targets_since(db: Session, actor_id: str, since: datetime) -> set[str]:
    """Students this actor holds a break-glass grant for, granted after `since`.
    The grant itself is the audit entry, so it cannot be edited or removed by
    the app (append-only, 1.16)."""
    return set(db.scalars(
        select(AuditLog.target_id).where(AuditLog.action == BREAK_GLASS_GRANTED,
                                         AuditLog.actor_id == actor_id,
                                         AuditLog.occurred_at > since)
    ))


def latest(db: Session, action: str, target_id: str, since: datetime) -> AuditLog | None:
    """The most recent entry of this action for this target after `since`."""
    return db.scalars(select(AuditLog).where(AuditLog.action == action, AuditLog.target_id == target_id,
                                             AuditLog.occurred_at > since)
                      .order_by(AuditLog.id.desc()).limit(1)).first()

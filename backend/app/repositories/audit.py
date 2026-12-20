"""Queries on the audit log (append-only for the app role: insert and read)."""

from datetime import datetime

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core import audit_chain
from app.models import AuditLog

BREAK_GLASS_GRANTED = "break_glass.granted"
CHAIN_LOCK = 7242001  # advisory lock id: one chain append at a time


def add(db: Session, entry: AuditLog) -> None:
    """Append to the HMAC chain (5.1). The advisory lock (held until the
    transaction ends) serialises appends, so two writers can never pick the
    same previous hash and fork the chain. The entry is flushed at once so
    the next append in the same transaction chains onto it."""
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": CHAIN_LOCK})
    prev = db.scalar(select(AuditLog.entry_hash).order_by(AuditLog.id.desc()).limit(1)) or audit_chain.GENESIS
    entry.prev_hash = prev
    entry.entry_hash = audit_chain.entry_hash(prev, entry)
    db.add(entry)
    db.flush()


def all_in_order(db: Session) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).order_by(AuditLog.id)))


def head(db: Session) -> tuple[int, str] | None:
    row = db.execute(select(AuditLog.id, AuditLog.entry_hash).order_by(AuditLog.id.desc()).limit(1)).first()
    return (row[0], row[1]) if row else None


def count(db: Session) -> int:
    return len(db.scalars(select(AuditLog.id)).all())


def for_target(db: Session, target_type: str, target_id: str, school_id: str | None) -> list[AuditLog]:
    query = select(AuditLog).where(AuditLog.target_type == target_type, AuditLog.target_id == target_id)
    if school_id is not None:
        query = query.where(AuditLog.school_id == school_id)
    return list(db.scalars(query.order_by(AuditLog.id)))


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


def after_id(db: Session, last_id: int, actions: tuple[str, ...]) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).where(AuditLog.id > last_id, AuditLog.action.in_(actions))
                           .order_by(AuditLog.id)))


def max_id(db: Session) -> int:
    return db.scalar(select(func.coalesce(func.max(AuditLog.id), 0)))

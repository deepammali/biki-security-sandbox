"""Queries for detection and incidents (Level 2 I)."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Incident, SecurityEvent


def events_since(db: Session, since: datetime, source: str) -> list[SecurityEvent]:
    return list(db.scalars(select(SecurityEvent).where(SecurityEvent.observed_at > since,
                                                       SecurityEvent.source == source)
                           .order_by(SecurityEvent.observed_at, SecurityEvent.id)))


def seed_observations(db: Session) -> list[SecurityEvent]:
    return list(db.scalars(select(SecurityEvent).where(SecurityEvent.source == "seed_observation")
                           .order_by(SecurityEvent.observed_at, SecurityEvent.id)))


def corrections_since(db: Session, since: datetime) -> list[AuditLog]:
    return list(db.scalars(select(AuditLog).where(AuditLog.action == "submission.corrected",
                                                  AuditLog.occurred_at > since)))


def open_for_subject(db: Session, subject_id: str) -> Incident | None:
    return db.scalars(select(Incident).where(Incident.subject_user_id == subject_id,
                                             Incident.status != "closed")).first()


def add(db: Session, incident: Incident) -> None:
    db.add(incident)
    db.flush()


def get(db: Session, incident_id: int) -> Incident | None:
    return db.get(Incident, incident_id)


def listing(db: Session, school_id: str | None) -> list[Incident]:
    query = select(Incident).order_by(Incident.opened_at.desc(), Incident.id.desc())
    if school_id is not None:
        query = query.where(Incident.school_id == school_id)
    return list(db.scalars(query))


def timeline(db: Session, subject_id: str, since: datetime) -> list[tuple[datetime, str, str]]:
    """(time, kind, description) for the subject's security events and audit
    entries since `since`, oldest first — for reconstructing an incident."""
    rows = [(e.observed_at, "security_event", f"{e.category}/{e.event_type} {e.target_ref or ''}".strip())
            for e in db.scalars(select(SecurityEvent).where(SecurityEvent.actor_id == subject_id,
                                                            SecurityEvent.observed_at >= since))]
    rows += [(a.occurred_at, "audit", f"{a.action} {a.target_type}:{a.target_id}")
             for a in db.scalars(select(AuditLog).where(AuditLog.actor_id == subject_id,
                                                        AuditLog.occurred_at >= since))]
    return sorted(rows, key=lambda r: r[0])

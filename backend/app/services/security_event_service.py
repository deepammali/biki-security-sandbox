"""Recording security events (feature 33).

Categories (C19) tell failures apart: authentication (logins), authorisation
(access denied), integrity (conflicting or stale writes, attempt limits),
abuse (rate limits, throttling) and privacy (exports). Events hold ids and
counts only — no message content, no passwords, no plain emails.
"""

from datetime import datetime

from sqlalchemy.orm import Session

from app.models import SecurityEvent
from app.repositories import security_events as event_repo


def record(db: Session, category: str, event_type: str, now: datetime, *, actor_id: str | None = None,
           ip: str | None = None, target: str | None = None, school_id: str | None = None,
           count: int = 1) -> None:
    """Stage an event; the caller's transaction commits it."""
    event_repo.add(db, SecurityEvent(source="live", observed_at=now, category=category, event_type=event_type,
                                     actor_id=actor_id, ip_address=ip, target_ref=target, school_id=school_id,
                                     observed_count=count))

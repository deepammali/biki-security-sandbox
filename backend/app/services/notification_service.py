"""Simulated emails (DESIGN_DECISIONS 1.24).

Nothing is ever sent. Each notification is a `notifications` row (template
name and ids only, no message body) plus a log line with ids only.
"""

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Notification
from app.repositories import notifications as notification_repo

log = logging.getLogger("biki.notifications")


def notify(db: Session, recipient_id: str, template: str, subject_user_id: str | None,
           now: datetime) -> None:
    """Stage a notification; the caller's transaction commits it."""
    notification_repo.add(db, Notification(recipient_id=recipient_id, template=template,
                                           subject_user_id=subject_user_id, created_at=now))
    log.info("simulated email template=%s recipient=%s subject=%s",
             template, recipient_id, subject_user_id)

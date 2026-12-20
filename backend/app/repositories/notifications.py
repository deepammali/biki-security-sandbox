"""Queries on simulated email notifications."""

from sqlalchemy.orm import Session

from app.models import Notification


def add(db: Session, notification: Notification) -> None:
    db.add(notification)

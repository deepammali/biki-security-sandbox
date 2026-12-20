"""Queries on messages and safeguarding events (Level 2 G)."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Message, SafeguardingEvent, User


def add(db: Session, message: Message) -> None:
    db.add(message)


def for_user(db: Session, user_id: str) -> list[Message]:
    return list(db.scalars(select(Message).where(or_(Message.sender_id == user_id, Message.recipient_id == user_id))
                           .order_by(Message.created_at, Message.id)))


def for_student(db: Session, student_id: str) -> list[Message]:
    return list(db.scalars(select(Message).where(Message.student_id == student_id)
                           .order_by(Message.created_at, Message.id)))


def add_event(db: Session, event: SafeguardingEvent) -> None:
    db.add(event)


def get_event(db: Session, event_id: int) -> SafeguardingEvent | None:
    return db.get(SafeguardingEvent, event_id)


def events_for_school(db: Session, school_id: str) -> list[SafeguardingEvent]:
    return list(db.scalars(select(SafeguardingEvent).where(SafeguardingEvent.school_id == school_id)
                           .order_by(SafeguardingEvent.occurred_at, SafeguardingEvent.id)))


def escalated_events(db: Session) -> list[SafeguardingEvent]:
    return list(db.scalars(select(SafeguardingEvent).where(SafeguardingEvent.status == "escalated")
                           .order_by(SafeguardingEvent.occurred_at, SafeguardingEvent.id)))


def platform_admin_ids(db: Session) -> list[str]:
    return list(db.scalars(select(User.id).where(User.role == "platform_admin", User.status == "active")))

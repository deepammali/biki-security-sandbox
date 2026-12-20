"""Login throttling (feature 3, DESIGN_DECISIONS 1.21, 3.3).

Failed logins are recorded in `security_events`. Before a password is even
checked, recent failures are counted:

- per account + IP: after ACCOUNT_LIMIT failures within WINDOW, further
  attempts are throttled;
- per IP across all accounts: after IP_LIMIT failures within WINDOW,
  further attempts are throttled (one machine guessing many accounts).

A successful login starts the per-account count again. There is no
permanent lock: once old failures leave the window, attempts are allowed again, so nobody can lock a child out for good. Throttled
attempts are logged as `login_throttled` and do not count as failures, so
waiting is enough to recover.

The attempted email is stored only as an HMAC (keyed hash) and the rule
works the same for unknown emails, so throttling reveals nothing about
which accounts exist.
"""

import hashlib
import hmac
import ipaddress
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core import config
from app.models import SecurityEvent, User
from app.repositories import guardians as guardian_repo
from app.repositories import security_events as event_repo
from app.services import notification_service

WINDOW = timedelta(minutes=15)
ACCOUNT_LIMIT = 5   # failures per account + IP within WINDOW
IP_LIMIT = 20       # failures per IP, all accounts, within WINDOW


def identifier_hash(email: str) -> str:
    return hmac.new(config.log_hmac_key(), email.strip().lower().encode(), hashlib.sha256).hexdigest()


def clean_ip(host: str | None) -> str | None:
    """The socket's peer address, if it is a valid IP. Forwarded-for headers
    are ignored: a client can set them to anything."""
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def _account_window_start(db: Session, ident: str, ip: str | None, now: datetime) -> datetime:
    """Failures count from 15 minutes ago, or from this account's last
    successful login on this IP if that is more recent (3.17 E2)."""
    since = now - WINDOW
    last_success = event_repo.latest_time(db, "login_succeeded", ident, ip)
    return max(since, last_success) if last_success else since


def is_throttled(db: Session, email: str, ip: str | None, now: datetime) -> bool:
    ident = identifier_hash(email)
    per_account = event_repo.count_since(db, "login_failed", _account_window_start(db, ident, ip, now),
                                         identifier_hash=ident, ip_address=ip)
    per_ip = event_repo.count_since(db, "login_failed", now - WINDOW, ip_address=ip) if ip else 0
    return per_account >= ACCOUNT_LIMIT or per_ip >= IP_LIMIT


def record(db: Session, event_type: str, email: str, ip: str | None, user: User | None,
           now: datetime) -> None:
    event_repo.add(db, SecurityEvent(
        source="live", observed_at=now, category="authentication", event_type=event_type,
        actor_id=user.id if user else None, identifier_hash=identifier_hash(email), ip_address=ip))


def record_failure(db: Session, email: str, ip: str | None, user: User | None, now: datetime) -> None:
    """Log a failed login; if this failure starts a cooldown for a student,
    tell the student's verified guardians (1.21)."""
    record(db, "login_failed", email, ip, user, now)
    db.flush()
    ident = identifier_hash(email)
    failures = event_repo.count_since(db, "login_failed", _account_window_start(db, ident, ip, now),
                                      identifier_hash=ident, ip_address=ip)
    if failures == ACCOUNT_LIMIT and user is not None and user.role == "student":
        for guardian_id in guardian_repo.verified_guardian_ids(db, user.id):
            notification_service.notify(db, guardian_id, "login_cooldown", user.id, now)

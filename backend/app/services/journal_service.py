"""The external recovery journal (Level 2 J; DESIGN_DECISIONS 1.17e, 5.4).

Every change that REDUCES rights or data is already an audit entry, written
in the same transaction as the change (consent changes, erasures, account
disables, role changes, rejected guardian claims, containment, purpose
data deletion). The worker copies those entries, with their HMAC, to an
append-only file outside the database. After restoring an older backup the
journal is replayed, so nothing restrictive is undone by the restore.

Residual risk: an entry committed less than a minute before the database is
lost may not have been copied yet.
"""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.core import config
from app.repositories import audit as audit_repo

JOURNAL_FILE = "recovery-journal.jsonl"
RESTRICTIVE = ("consent.changed", "erasure.completed", "user.disabled", "user.role_changed",
               "guardian_link.rejected", "incident.contained", "purpose_data.deleted")


def journal_path() -> Path:
    return Path(config.JOURNAL_DIR) / JOURNAL_FILE


def read() -> list[dict]:
    path = journal_path()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def export(db: Session) -> int:
    """Append restrictive audit entries not yet in the journal; returns how many."""
    existing = read()
    last_id = existing[-1]["id"] if existing else 0
    entries = audit_repo.after_id(db, last_id, RESTRICTIVE)
    if not entries:
        return 0
    path = journal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps({"id": e.id, "occurred_at": e.occurred_at.isoformat(), "actor_id": e.actor_id,
                                "action": e.action, "target_type": e.target_type, "target_id": e.target_id,
                                "school_id": e.school_id, "reason": e.reason, "before": e.before,
                                "after": e.after, "prev_hash": e.prev_hash, "entry_hash": e.entry_hash}) + "\n")
    return len(entries)

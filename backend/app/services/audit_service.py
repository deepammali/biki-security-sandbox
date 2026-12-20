"""Verifying and reading the tamper-evident audit log (feature 38,
DESIGN_DECISIONS 5.1; INC-009).

Verification walks the chain in id order and reports:
- `modified`    — an entry's content no longer matches its HMAC;
- `broken_link` — an entry's prev_hash is not the previous entry's hash
                  (an entry before it was deleted, inserted or reordered);
- `truncated`   — the external checkpoint names a newer chain head than the
                  database holds (newest entries removed, or the database
                  rolled back).

Threat model (what this does and does not prove):
- Detects edits, deletions, insertions and reordering by anyone who does not
  hold AUDIT_HMAC_KEY — including someone with full database-owner access.
- Truncation is detected only back to the latest checkpoint; entries written
  after it could be removed without trace.
- Not detected: an attacker who holds the key AND can rewrite the checkpoint
  file, or a rollback of both the database and the checkpoint file together.
  That is why the key and the checkpoints live outside the database (the
  independent trust boundary: environment / secret manager, separate volume
  / write-once storage on GCP).
"""

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.core import audit_chain, config
from app.models import AuditLog
from app.repositories import audit as audit_repo
from app.services.authz_service import authorize, require_role
from app.services.policy import Actor, Resource

CHECKPOINT_FILE = "audit-checkpoints.jsonl"


@dataclass
class Verification:
    ok: bool
    entries: int
    head_id: int | None
    problems: list[dict] = field(default_factory=list)


def checkpoint_path() -> Path:
    return Path(config.JOURNAL_DIR) / CHECKPOINT_FILE


def write_checkpoint(db: Session, now: datetime) -> bool:
    """Append the current chain head to the external checkpoint file if it
    changed. Returns True if a line was written."""
    head = audit_repo.head(db)
    if head is None:
        return False
    path = checkpoint_path()
    last = read_checkpoints()[-1:] or [None]
    if last[0] and last[0]["id"] == head[0] and last[0]["entry_hash"] == head[1]:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": now.isoformat(), "id": head[0], "entry_hash": head[1]}) + "\n")
    return True


def read_checkpoints() -> list[dict]:
    path = checkpoint_path()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def verify_chain(entries: list[AuditLog], checkpoints: list[dict]) -> Verification:
    problems: list[dict] = []
    prev = audit_chain.GENESIS
    by_id = {}
    for entry in entries:
        if entry.prev_hash != prev:
            problems.append({"kind": "broken_link", "id": entry.id})
        if audit_chain.entry_hash(entry.prev_hash, entry) != entry.entry_hash:
            problems.append({"kind": "modified", "id": entry.id})
        by_id[entry.id] = entry.entry_hash
        prev = entry.entry_hash
    if checkpoints:
        latest = checkpoints[-1]
        if by_id.get(latest["id"]) != latest["entry_hash"]:
            problems.append({"kind": "truncated", "id": latest["id"]})
    head_id = entries[-1].id if entries else None
    return Verification(ok=not problems, entries=len(entries), head_id=head_id, problems=problems)


def verify(db: Session, actor: Actor | None, now: datetime) -> Verification:
    """actor None = an operator tool; otherwise only the platform admin."""
    if actor is not None:
        require_role(db, actor, "verify_audit", now)
    return verify_chain(audit_repo.all_in_order(db), read_checkpoints())


def for_target(db: Session, actor: Actor, target_type: str, target_id: str, now: datetime) -> list[AuditLog]:
    """Incident reconstruction: every audit entry about one record.
    School admins see their school's entries; the platform admin sees all."""
    authorize(db, actor, "view_audit_logs", Resource("audit", f"{target_type}:{target_id}",
                                                     school_id=actor.school_id), now)
    school = None if actor.role == "platform_admin" else actor.school_id
    return audit_repo.for_target(db, target_type, target_id, school)

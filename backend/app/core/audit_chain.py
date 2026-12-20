"""The audit HMAC chain (feature 38, DESIGN_DECISIONS 5.1).

entry_hash = HMAC-SHA256(AUDIT_HMAC_KEY, prev_hash + canonical(entry))

- canonical(entry) is a fixed JSON form of the entry's content (sorted keys,
  UTC timestamps), so the same entry always gives the same bytes;
- the first entry's prev_hash is GENESIS;
- without the key, nobody — including the database owner — can produce a
  valid hash for an edited, inserted or reordered entry.
"""

import hashlib
import hmac
import json
from datetime import timezone

from app.core import config

GENESIS = "0" * 64


def canonical(entry) -> bytes:
    content = {
        "occurred_at": entry.occurred_at.astimezone(timezone.utc).isoformat(),
        "actor_id": entry.actor_id,
        "action": entry.action,
        "target_type": entry.target_type,
        "target_id": entry.target_id,
        "school_id": entry.school_id,
        "reason": entry.reason,
        "before": entry.before,
        "after": entry.after,
    }
    return json.dumps(content, sort_keys=True, separators=(",", ":"), default=str).encode()


def entry_hash(prev_hash: str, entry) -> str:
    return hmac.new(config.audit_hmac_key(), prev_hash.encode() + canonical(entry), hashlib.sha256).hexdigest()

"""Daily retention purge, app-role part (feature 21; DESIGN_DECISIONS 1.17d).

Runs in the worker once a day. Every run writes one `retention.purged` audit
entry with counts only.

| Data                                   | Removed after                         |
|----------------------------------------|---------------------------------------|
| sessions                               | 30 days after expiry or revocation    |
| finished jobs (done/cancelled/failed)  | 30 days                               |
| notifications                          | 90 days                               |
| unverified guardian claims             | 14 days                               |
| AI conversations                       | older than the previous academic year |
| erased account's consents and links    | 1 year after erasure                  |

Security events (180 days) can only be purged by the owner role
(`tools/purge_logs.py`), because the app role cannot delete log rows (1.16).
Audit entries are kept (append-only); see the limitation in 1.17d / 3.14.
"""

from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.academic import academic_year, academic_year_start
from app.models import AuditLog
from app.repositories import audit as audit_repo
from app.repositories import retention as retention_repo


def previous_academic_year_start(now: datetime) -> datetime:
    """Start (1 April, IST) of the academic year before the current one."""
    current_start_year = int(academic_year(now)[:4])
    return academic_year_start(f"{current_start_year - 1}-00")


def run(db: Session, now: datetime) -> dict[str, int]:
    counts = {
        "sessions": retention_repo.old_sessions(db, now - timedelta(days=30)),
        "jobs": retention_repo.finished_jobs(db, now - timedelta(days=30)),
        "notifications": retention_repo.old_notifications(db, now - timedelta(days=90)),
        "unverified_claims": retention_repo.stale_unverified_claims(db, now - timedelta(days=14)),
        "ai_interactions": retention_repo.ai_interactions_before(db, previous_academic_year_start(now)),
        "erasure_proof": retention_repo.erasure_proof(
            db, retention_repo.students_erased_before(db, now - timedelta(days=365))),
    }
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=None, action="retention.purged",
                                target_type="system", target_id="daily", after=counts))
    db.commit()
    return counts

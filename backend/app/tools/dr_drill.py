"""Disaster-recovery drill for INC-012, on disposable copies only:

    docker compose run --rm tools python -m app.tools.dr_drill

1. `biki_drill` = fresh copy of the seeded baseline (the "production" copy).
2. Encrypted backup of it.
3. After the backup, real changes happen:
   - restrictive (journaled): GRD-001 withdraws STU-001's tutoring consent;
     ADM-001 exports then erases STU-002; ADM-001 disables TCH-002;
   - ordinary (not journaled): STU-004 submits a new attempt.
   The journal is exported and an audit checkpoint written.
4. Corruption: School 1's submissions deleted and consents overwritten.
5. Restore the backup into the isolated `biki_drill_restored`, replay the
   journal, verify, and measure the time. `biki_drill` is kept as evidence.
Writes the result to evidence/dr-drill.json (repository mounted at /repo
when available).
"""

import json
import os
import time
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core import clock, config
from app.core.db import SessionLocal, init_engine
from app.models import User
from app.services import (account_service, audit_service, authz_service, consent_service, erasure_service,
                          export_service, journal_service, recovery_service, submission_service)
from app.tools import backup
from app.tools.setup_db import admin_connection, copy_database

DRILL, RESTORED = "biki_drill", "biki_drill_restored"


def actor(db, user_id):
    return authz_service.load_actor(db, db.get(User, user_id), clock.now())


def scalar(database, sql):
    engine = create_engine(config.owner_db_url(database))
    with engine.connect() as conn:
        value = conn.execute(text(sql)).scalar()
    engine.dispose()
    return value


def main() -> dict:
    config.JOURNAL_DIR = str(Path(config.BACKUP_DIR) / f"drill-journal-{int(time.time())}")
    engine, conn = admin_connection()
    with conn:
        copy_database(conn, DRILL)
    engine.dispose()

    made = backup.create(DRILL)                                           # 2. backup
    manifest_path = Path(config.BACKUP_DIR) / made["file"].replace(".enc", ".manifest.json")

    init_engine(config.owner_db_url(DRILL))                               # 3. changes after the backup
    now = clock.now()
    with SessionLocal() as db:
        consent_service.update(db, actor(db, "GRD-001"), "STU-001",
                               {"tutoring": "withdrawn", "assessment_processing": "granted",
                                "learning_analytics": "granted"}, now)
    with SessionLocal() as db:
        export_service.official_record(db, actor(db, "ADM-001"), "STU-002", now)
        erasure_service.erase(db, actor(db, "ADM-001"), "STU-002", "drill: family request", now)
    with SessionLocal() as db:
        account_service.disable_user(db, actor(db, "ADM-001"), "TCH-002", "drill: left the school", now)
    with SessionLocal() as db:
        submission_service.submit(db, actor(db, "STU-004"), "ASM-003", "REQ-DRILL", {"ASM-003-Q1": "A"}, now)
    with SessionLocal() as db:
        journaled = journal_service.export(db)
        audit_service.write_checkpoint(db, now)

    engine = create_engine(config.owner_db_url(DRILL))                    # 4. corruption
    with engine.begin() as c:
        c.execute(text("DELETE FROM submissions WHERE school_id = 'SCH-001'"))
        c.execute(text("UPDATE consents SET tutoring = 'granted', assessment_processing = 'granted', "
                       "learning_analytics = 'granted'"))
    engine.dispose()
    corrupted = {"sch001_submissions": scalar(DRILL, "SELECT count(*) FROM submissions WHERE school_id='SCH-001'")}

    started = time.perf_counter()                                         # 5. recovery
    restored = backup.restore(made["file"], RESTORED)
    init_engine(config.owner_db_url(RESTORED))
    with SessionLocal() as db:
        replay = recovery_service.replay(db, journal_service.read(),
                                         json.loads(manifest_path.read_text())["audit_head_id"], clock.now())
    with SessionLocal() as db:
        audit_check = audit_service.verify(db, None, None)
    recovery_seconds = round(time.perf_counter() - started, 3)

    checks = {
        "sch001_submissions_restored": scalar(RESTORED, "SELECT count(*) FROM submissions WHERE school_id='SCH-001'"),
        "stu002_still_erased": scalar(RESTORED, "SELECT status FROM users WHERE id='STU-002'") == "erased",
        "stu002_submissions": scalar(RESTORED, "SELECT count(*) FROM submissions WHERE student_id='STU-002'"),
        "con001_tutoring": scalar(RESTORED, "SELECT tutoring FROM consents WHERE id='CON-001'"),
        "tch002_status": scalar(RESTORED, "SELECT status FROM users WHERE id='TCH-002'"),
        "open_sessions": scalar(RESTORED, "SELECT count(*) FROM sessions WHERE revoked_at IS NULL"),
        "stale_reports": scalar(RESTORED, "SELECT count(*) FROM learning_reports WHERE is_stale"),
        "lost_ordinary_change_REQ_DRILL": scalar(RESTORED, "SELECT count(*) FROM submissions "
                                                           "WHERE logical_request_id='REQ-DRILL'") == 0,
        "audit_chain_problems": [p["kind"] for p in audit_check.problems],
    }
    result = {"backup": made, "journal_entries_exported": journaled, "after_corruption": corrupted,
              "restore": restored, "replay": replay.__dict__, "checks": checks,
              "measured_recovery_seconds": recovery_seconds,
              "evidence_kept": f"{DRILL} (corrupted copy) and {RESTORED} (recovered copy)"}
    repo = os.environ.get("REPO_ROOT")
    if repo and os.access(Path(repo) / "evidence", os.W_OK):
        (Path(repo) / "evidence" / "dr-drill.json").write_text(json.dumps(result, indent=2, default=str))
    return result


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, default=str))

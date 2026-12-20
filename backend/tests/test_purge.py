"""Feature 21: retention purge (DESIGN_DECISIONS 1.17d)."""

from datetime import datetime, timezone

from app.core import db as app_db
from app.services import purge_service
from app.tools.purge_logs import purge_security_events
from tests.conftest import as_user

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)


def purge(now=NOW):
    with app_db.SessionLocal() as db:
        return purge_service.run(db, now)


def test_old_operational_rows_go_recent_ones_stay(client, sql, fake_clock):
    as_user(client, "STU-001")                                   # a fresh session (kept)
    sql("INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES "
        "('\\x01', 'STU-002', '2026-10-01', '2026-10-01', '2026-10-01 08:00+00')")  # expired 2.5 months ago
    sql("INSERT INTO notifications (recipient_id, template, created_at) VALUES "
        "('GRD-001', 'login_cooldown', '2026-08-01'), ('GRD-001', 'login_cooldown', '2026-12-01')")
    sql("INSERT INTO jobs (student_id, kind, purpose, status, run_after, created_at, updated_at) VALUES "
        "('STU-001', 'recompute_report', 'learning_analytics', 'done', '2026-10-01', '2026-10-01', '2026-10-01'),"
        "('STU-002', 'recompute_report', 'learning_analytics', 'done', '2026-12-10', '2026-12-10', '2026-12-10')")
    sql("INSERT INTO guardian_students (guardian_id, student_id, claimed_at) VALUES "
        "('GRD-001', 'STU-002', '2026-11-01'), ('GRD-001', 'STU-003', '2026-12-15')")

    counts = purge()
    assert (counts["sessions"], counts["notifications"], counts["jobs"], counts["unverified_claims"]) == (1, 1, 1, 1)
    assert sql("SELECT user_id FROM sessions") == [("STU-001",)]
    assert sql("SELECT count(*) FROM notifications")[0][0] == 1
    assert sql("SELECT guardian_id, student_id FROM guardian_students WHERE verified_at IS NULL "
               "ORDER BY student_id") == [("GRD-017", "STU-001"),   # INC-010 fixture, claimed 1 day ago: kept
                                          ("GRD-001", "STU-003")]
    assert sql("SELECT action, after->>'sessions' FROM audit_logs WHERE action = 'retention.purged'") == \
        [("retention.purged", "1")]


def test_ai_conversations_kept_for_current_and_previous_academic_year(client, sql, fake_clock):
    seeded = sql("SELECT count(*) FROM ai_interactions")[0][0]
    assert purge(NOW)["ai_interactions"] == 0                  # Nov 2026 = current year 2026-27
    later = datetime(2028, 5, 1, tzinfo=timezone.utc)          # year 2028-29: 2026-27 is now too old
    assert purge(later)["ai_interactions"] == seeded
    assert sql("SELECT count(*) FROM ai_interactions")[0][0] == 0


def test_erasure_proof_removed_one_year_after_erasure(client, sql, fake_clock):
    as_user(client, "ADM-001")
    client.get("/exports/students/STU-001/official-record")
    client.post("/admin/students/STU-001/erase", json={"reason": "family moving abroad"})
    assert purge(NOW)["erasure_proof"] == 0                    # within the year: proof kept
    a_year_later = datetime(2027, 12, 19, tzinfo=timezone.utc)
    assert purge(a_year_later)["erasure_proof"] == 2           # 1 consent + 1 guardian link
    assert sql("SELECT count(*) FROM consents WHERE student_id = 'STU-001'")[0][0] == 0
    assert sql("SELECT count(*) FROM guardian_students WHERE student_id = 'STU-001'")[0][0] == 0


def test_security_events_purged_after_180_days_by_owner_only(database, sql):
    assert sql("SELECT count(*) FROM security_events")[0][0] == 100  # seed, observed 2026-12-17
    assert purge_security_events(database, datetime(2027, 3, 1, tzinfo=timezone.utc)) == 0
    assert purge_security_events(database, datetime(2027, 7, 1, tzinfo=timezone.utc)) == 100

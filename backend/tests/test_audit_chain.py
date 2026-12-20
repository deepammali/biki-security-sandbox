"""Level 2 part H / INC-009: tamper-evident audit log (DESIGN_DECISIONS 5.1).

The tampering steps run as the database OWNER (full privileges, bypassing
the app's append-only grants), on a disposable copy, to show that even a
privileged actor cannot hide a change without being detected.
"""

from sqlalchemy import create_engine, text

from app.core import config
from app.core import db as app_db
from app.services import audit_service
from tests.conftest import as_user

FIX = {"official_score": 60, "reason": "Q3 key was ambiguous", "expected_version": 1}


def owner(database):
    """Run SQL as the database owner (simulating a privileged insider)."""
    engine = create_engine(config.owner_db_url(database))

    def run(statement, **params):
        with engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.all() if result.returns_rows else []
    return run


def verify():
    with app_db.SessionLocal() as db:
        return audit_service.verify(db, None, None)


def checkpoint():
    with app_db.SessionLocal() as db:
        return audit_service.write_checkpoint(db, __import__("datetime").datetime.now())


def kinds(result):
    return sorted({p["kind"] for p in result.problems})


def test_seeded_and_new_entries_form_an_intact_chain(client, fake_clock):
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections", json=FIX)
    result = verify()
    assert result.ok and result.entries >= 24 and result.problems == []


def test_inc009_editing_a_record_and_its_audit_entry_is_detected(client, database, fake_clock):
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections", json=FIX)
    run = owner(database)
    run("UPDATE submissions SET official_score = 92 WHERE id = 'SUB-001'")                    # the cover-up…
    run("UPDATE audit_logs SET after = '{\"official_score\": 92, \"version\": 2}' "           # …and the evidence
        "WHERE action = 'submission.corrected'")
    result = verify()
    assert not result.ok and kinds(result) == ["modified"]


def test_deleting_an_audit_entry_is_detected(client, database, fake_clock):
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections", json=FIX)
    client.post("/submissions/SUB-006/corrections", json={**FIX, "reason": "second legitimate fix"})
    owner(database)("DELETE FROM audit_logs WHERE action = 'submission.corrected' AND target_id = 'SUB-001'")
    assert kinds(verify()) == ["broken_link"]


def test_reordering_audit_entries_is_detected(client, database, fake_clock):
    run = owner(database)
    first, second = [r[0] for r in run("SELECT id FROM audit_logs ORDER BY id LIMIT 2")]
    run("UPDATE audit_logs SET id = -1 WHERE id = :a", a=first)          # swap the two rows' positions
    run("UPDATE audit_logs SET id = :a WHERE id = :b", a=first, b=second)
    run("UPDATE audit_logs SET id = :b WHERE id = -1", b=second)
    assert "broken_link" in kinds(verify())


def test_recomputing_hashes_without_the_key_does_not_help(client, database, fake_clock):
    """A DB owner who rewrites entry_hash with a plain SHA-256 still fails."""
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections", json=FIX)
    owner(database)("UPDATE audit_logs SET reason = 'forged', entry_hash = encode(sha256(reason::bytea), 'hex') "
                    "WHERE action = 'submission.corrected'")
    assert "modified" in kinds(verify())


def test_truncating_the_newest_entries_is_detected_by_the_checkpoint(client, database, fake_clock):
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections", json=FIX)
    assert checkpoint() is True                         # external head: the correction entry
    owner(database)("DELETE FROM audit_logs WHERE action = 'submission.corrected'")  # newest entry removed
    result = verify()
    assert kinds(result) == ["truncated"]               # the chain itself still looks fine; the checkpoint does not


def test_legitimate_correction_can_be_traced(client, fake_clock):
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections", json=FIX)
    as_user(client, "ADM-001")
    trail = client.get("/admin/audit-logs", params={"target_type": "submission", "target_id": "SUB-001"}).json()
    assert [(e["actor_id"], e["action"], e["reason"], e["before"], e["after"]) for e in trail] == [
        ("TCH-001", "submission.corrected", "Q3 key was ambiguous",
         {"official_score": 40, "version": 1}, {"official_score": 60, "version": 2})]


def test_audit_access_is_restricted(client, fake_clock):
    params = {"target_type": "submission", "target_id": "SUB-001"}
    for user in ("TCH-001", "STU-001", "GRD-001"):
        as_user(client, user)
        assert client.get("/admin/audit-logs", params=params).status_code == 404
        assert client.get("/admin/audit/verify").status_code == 403
    as_user(client, "ADM-002")                                   # other school: sees none of School 1's entries
    as_user(client, "TCH-001")
    client.post("/submissions/SUB-001/corrections", json=FIX)
    as_user(client, "ADM-002")
    assert client.get("/admin/audit-logs", params=params).json() == []
    as_user(client, "PLT-001")
    assert client.get("/admin/audit/verify").json()["ok"] is True

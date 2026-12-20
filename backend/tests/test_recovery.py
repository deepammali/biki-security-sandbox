"""Level 2 part J / INC-012: encrypted backup, restore into an isolated
database, and journal replay so restrictive changes survive a restore
(DESIGN_DECISIONS 1.17e, 5.4)."""

import json
import secrets
import uuid
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core import backup_crypto, config
from app.core import db as app_db
from app.services import journal_service, recovery_service
from app.tools import backup
from app.tools.setup_db import admin_connection, copy_database, drop_database
from tests.conftest import as_user

ALL = {"tutoring": "granted", "assessment_processing": "granted", "learning_analytics": "granted"}


@pytest.fixture
def backup_env(tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_KEY", secrets.token_hex(32))
    monkeypatch.setattr(config, "BACKUP_DIR", str(tmp_path / "backups"))


@pytest.fixture
def spare_db():
    """Another disposable database name, dropped afterwards."""
    name = f"biki_restore_{uuid.uuid4().hex[:8]}"
    yield name
    engine, conn = admin_connection()
    with conn:
        drop_database(conn, name)
    engine.dispose()


def q(database, sql):
    engine = create_engine(config.owner_db_url(database))
    with engine.connect() as conn:
        value = conn.execute(text(sql)).scalar()
    engine.dispose()
    return value


def test_backup_encryption_detects_any_change():
    key = bytes.fromhex(secrets.token_hex(32))
    blob = backup_crypto.encrypt(b"pg_dump bytes", key, "biki-1.dump")
    assert b"pg_dump" not in blob                                             # confidential
    assert backup_crypto.decrypt(blob, key, "biki-1.dump") == b"pg_dump bytes"
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    for bad in ((tampered, key, "biki-1.dump"), (blob, key, "biki-2.dump"),
                (blob, bytes.fromhex(secrets.token_hex(32)), "biki-1.dump")):
        with pytest.raises(InvalidTag):
            backup_crypto.decrypt(*bad)


def test_backup_and_restore_into_an_isolated_database(database, backup_env, spare_db):
    made = backup.create(database)
    assert made["audit_head_id"] > 0 and Path(config.BACKUP_DIR, made["file"]).exists()
    assert b"Demo Learner" not in Path(config.BACKUP_DIR, made["file"]).read_bytes()   # encrypted at rest
    restored = backup.restore(made["file"], spare_db)
    assert restored["restored_into"] == spare_db
    for table in ("users", "submissions", "consents", "audit_logs"):
        assert q(spare_db, f"SELECT count(*) FROM {table}") == q(database, f"SELECT count(*) FROM {table}")


def test_a_corrupted_or_tampered_backup_is_never_restored(database, backup_env, spare_db):
    made = backup.create(database)
    path = Path(config.BACKUP_DIR, made["file"])
    data = bytearray(path.read_bytes())
    data[100] ^= 0xFF
    path.write_bytes(bytes(data))
    with pytest.raises(backup.BackupRejected, match="checksum mismatch"):
        backup.restore(made["file"], spare_db)
    # an attacker who also fixes the checksum is stopped by the GCM tag
    Path(f"{path}.sha256").write_text(__import__("hashlib").sha256(bytes(data)).hexdigest() + "\n")
    with pytest.raises(backup.BackupRejected, match="decryption failed"):
        backup.restore(made["file"], spare_db)


def make_restrictive_changes(client):
    as_user(client, "GRD-001")
    client.put("/students/STU-001/consent", json={**ALL, "tutoring": "withdrawn"})
    as_user(client, "ADM-001")
    client.get("/exports/students/STU-002/official-record")
    client.post("/admin/students/STU-002/erase", json={"reason": "family request"})
    client.post("/admin/users/TCH-002/disable", json={"reason": "left the school"})


def test_inc012_replay_keeps_withdrawals_and_erasures_after_restore(client, sql, database, spare_db, fake_clock):
    backup_point = sql("SELECT max(id) FROM audit_logs")[0][0]                # the "backup" = baseline state
    make_restrictive_changes(client)
    with app_db.SessionLocal() as db:
        assert journal_service.export(db) >= 3
    journal = journal_service.read()
    assert {line["action"] for line in journal if line["id"] > backup_point} >= \
        {"consent.changed", "erasure.completed", "user.disabled"}

    engine, conn = admin_connection()                                        # "restore" the baseline copy
    with conn:
        copy_database(conn, spare_db)
    engine.dispose()
    assert q(spare_db, "SELECT status FROM users WHERE id='STU-002'") == "active"   # resurrected by the restore…
    restored_engine = create_engine(config.owner_db_url(spare_db))
    with Session(restored_engine) as db:
        report = recovery_service.replay(db, journal, backup_point, fake_clock.now())
    restored_engine.dispose()

    assert q(spare_db, "SELECT status FROM users WHERE id='STU-002'") == "erased"   # …and erased again by replay
    assert q(spare_db, "SELECT count(*) FROM submissions WHERE student_id='STU-002'") == 0
    assert q(spare_db, "SELECT tutoring FROM consents WHERE id='CON-001'") == "withdrawn"
    assert q(spare_db, "SELECT status FROM users WHERE id='TCH-002'") == "disabled"
    assert q(spare_db, "SELECT count(*) FROM sessions WHERE revoked_at IS NULL") == 0
    assert q(spare_db, "SELECT bool_and(is_stale) FROM learning_reports") is True
    assert report.reports_requeued > 0 and not report.skipped


def test_a_forged_journal_line_stops_the_replay(client, sql, spare_db, fake_clock):
    backup_point = sql("SELECT max(id) FROM audit_logs")[0][0]
    make_restrictive_changes(client)
    with app_db.SessionLocal() as db:
        journal_service.export(db)
    journal = journal_service.read()
    forged = [dict(line) for line in journal]
    for line in forged:
        if line["action"] == "user.disabled":
            line["target_id"] = "ADM-001"                                       # try to lock out an admin instead
    engine, conn = admin_connection()
    with conn:
        copy_database(conn, spare_db)
    engine.dispose()
    restored_engine = create_engine(config.owner_db_url(spare_db))
    with Session(restored_engine) as db, pytest.raises(recovery_service.JournalTampered):
        recovery_service.replay(db, forged, backup_point, fake_clock.now())
    restored_engine.dispose()
    assert q(spare_db, "SELECT status FROM users WHERE id='ADM-001'") == "active"
    assert q(spare_db, "SELECT status FROM users WHERE id='STU-002'") == "active"   # nothing applied at all


def test_journal_holds_restrictive_events_only_and_no_content(client, sql, fake_clock):
    make_restrictive_changes(client)
    as_user(client, "STU-004")
    client.post("/assessments/ASM-003/submissions", json={"logical_request_id": "R", "answers": {"ASM-003-Q1": "A"}})
    with app_db.SessionLocal() as db:
        journal_service.export(db)
    text_ = journal_service.journal_path().read_text()
    assert {json.loads(l)["action"] for l in text_.splitlines()} <= set(journal_service.RESTRICTIVE)
    assert "answers" not in text_ and "learner02@" not in text_

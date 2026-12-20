"""Schema generation, database permissions and the seed import."""

import copy
import os

import pytest
import sqlalchemy.exc

from app.tools.schema_dump import SCHEMA_FILE, generate
from app.tools.seed import SeedError, load_dataset, validate


def test_schema_sql_matches_models():
    """Drift check: sql/schema.sql must be regenerated whenever models change."""
    assert SCHEMA_FILE.read_text() == generate()


def test_seed_counts_match_dataset(sql):
    """45 dataset accounts + GRD-017, the INC-010 fixture (unverified adult)."""
    counts = {table: sql(f"SELECT count(*) FROM {table}")[0][0] for table in (
        "schools", "classes", "subjects", "users", "students", "teachers", "guardians",
        "school_admins", "platform_admins", "assessments", "submissions",
        "ai_interactions", "learning_reports", "consents", "security_events")}
    assert counts == {
        "schools": 2, "classes": 4, "subjects": 6, "users": 46, "students": 20, "teachers": 6,
        "guardians": 17, "school_admins": 2, "platform_admins": 1, "assessments": 12,
        "submissions": 100, "ai_interactions": 150, "learning_reports": 20, "consents": 20,
        "security_events": 100}
    assert sql("SELECT count(*) FROM assessment_item_answer_keys")[0][0] == 60


def test_baseline_score_preserved(sql):
    """INC-003 baseline: SUB-001's official score is 40."""
    assert sql("SELECT official_score FROM submissions WHERE id = 'SUB-001'")[0][0] == 40


def test_withdrawn_consent_imported_for_every_purpose(sql):
    row = sql("SELECT tutoring, assessment_processing, learning_analytics FROM consents WHERE id = 'CON-003'")
    assert row[0] == ("withdrawn", "withdrawn", "withdrawn")


def test_app_role_cannot_alter_or_delete_audit_logs(sql):
    """Append-only logs (1.16): the app role may insert and read, nothing more."""
    with pytest.raises(sqlalchemy.exc.ProgrammingError, match="permission denied"):
        sql("UPDATE audit_logs SET reason = 'tampered'")
    with pytest.raises(sqlalchemy.exc.ProgrammingError, match="permission denied"):
        sql("DELETE FROM security_events")


def test_id_sequences_continue_after_seed(sql):
    assert sql("SELECT nextval('sub_id_seq')")[0][0] == 101


def test_validation_rejects_inconsistent_dataset():
    data = load_dataset(os.environ["DATASET_PATH"])
    validate(data)  # the supplied dataset is consistent

    bad = copy.deepcopy(data)
    bad["submissions"][0]["official_score"] = 92  # INC-003-style tampering
    with pytest.raises(SeedError, match="SUB-001"):
        validate(bad)

    bad = copy.deepcopy(data)
    bad["students"][0]["school_id"] = "SCH-002"  # school disagrees with class
    with pytest.raises(SeedError, match="STU-001"):
        validate(bad)

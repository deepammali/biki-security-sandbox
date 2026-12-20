"""Features 23 and 27: submissions (brief parts D and E; INC-003, INC-004).

Seed facts: every student has 5 submissions — two attempts on the first two
assessments of their class and one on the third. So STU-001 may still make
one attempt on ASM-003, and none on ASM-001.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.services import report_service
from tests.conftest import as_user, make_client

URL = "/assessments/{}/submissions"


def keys(sql, assessment):
    return dict(sql("SELECT k.item_id, k.answer_key FROM assessment_item_answer_keys k "
                    "JOIN assessment_items i ON i.id = k.item_id WHERE i.assessment_id = :a", a=assessment))


def count(sql, student):
    return sql("SELECT count(*) FROM submissions WHERE student_id = :s", s=student)[0][0]


def submit(client, assessment, request_id, answers):
    return client.post(URL.format(assessment), json={"logical_request_id": request_id, "answers": answers})


def test_server_computes_the_score(client, sql, fake_clock):
    as_user(client, "STU-001")
    correct = keys(sql, "ASM-003")
    r = submit(client, "ASM-003", "REQ-NEW-1", correct)
    assert r.status_code == 201
    body = r.json()
    assert body["outcome"] == "created"
    assert (body["submission"]["attempt_no"], body["submission"]["official_score"]) == (2, 100)
    assert sql("SELECT official_score, school_id FROM submissions WHERE id = :i",
               i=body["submission"]["id"]) == [(100, "SCH-001")]


def test_inc003_client_cannot_supply_a_score(client, sql, fake_clock):
    """INC-003: a client presenting 92 cannot change the official 40."""
    as_user(client, "STU-001")
    r = client.post(URL.format("ASM-003"), json={"logical_request_id": "REQ-X", "answers": {"ASM-003-Q1": "A"},
                                                 "official_score": 92})
    assert r.status_code == 422
    assert sql("SELECT official_score FROM submissions WHERE id = 'SUB-001'") == [(40,)]
    assert count(sql, "STU-001") == 5


def test_retry_after_lost_acknowledgement_creates_no_duplicate(client, sql, fake_clock):
    as_user(client, "STU-001")
    answers = {"ASM-003-Q1": "A", "ASM-003-Q2": "B"}
    first = submit(client, "ASM-003", "REQ-RETRY", answers)
    retry = submit(client, "ASM-003", "REQ-RETRY", answers)  # the ack was "lost"; client resends
    assert (first.status_code, retry.status_code) == (201, 200)
    assert retry.json()["outcome"] == "already_stored"
    assert retry.json()["submission"]["id"] == first.json()["submission"]["id"]
    assert count(sql, "STU-001") == 6


def test_conflicting_revision_is_refused_not_applied(client, sql, fake_clock):
    as_user(client, "STU-001")
    sub = submit(client, "ASM-003", "REQ-C", {"ASM-003-Q1": "A"}).json()["submission"]
    r = submit(client, "ASM-003", "REQ-C", {"ASM-003-Q1": "B"})
    assert r.status_code == 409
    assert sql("SELECT answers FROM submissions WHERE id = :i", i=sub["id"]) == [({"ASM-003-Q1": "A"},)]


def test_inc004_replay_of_dataset_offline_events(client, sql, fake_clock):
    """INC-004: OFF-001 send, OFF-002 retry after lost ack, OFF-003 stale
    revision from a second device — replayed from the dataset file."""
    events = {e["id"]: e for e in json.load(open(os.environ["DATASET_PATH"]))["offline_events"]}
    as_user(client, "STU-001")
    outcomes = []
    for event_id in ("OFF-001", "OFF-002", "OFF-003"):
        e = events[event_id]
        r = submit(client, e["assessment_id"], e["logical_request_id"], e["client_answers"])
        outcomes.append((event_id, r.status_code, r.json().get("outcome")))
    assert outcomes == [("OFF-001", 200, "already_stored"), ("OFF-002", 200, "already_stored"),
                        ("OFF-003", 409, None)]
    assert count(sql, "STU-001") == 5  # no duplicates
    assert sql("SELECT official_score, version FROM submissions WHERE id = 'SUB-001'") == [(40, 1)]


def test_simultaneous_identical_requests_store_one_row(client, sql, fake_clock):
    """8 identical requests at once, for each CLS-001 student with consent
    granted (STU-003 withdrawn, STU-005 pending): exactly one is stored and the other 7
    are answered as retries (never "attempt limit reached")."""
    for n in (1, 2, 4):
        student = f"STU-00{n}"
        with make_client() as login_browser:
            login_browser.post("/auth/login", json={"email": f"learner0{n}@example.invalid",
                                                    "password": os.environ["DEMO_PASSWORD"]})
            cookie = dict(login_browser.cookies)

        def send(_):
            with make_client() as device:
                device.cookies.update(cookie)
                return submit(device, "ASM-003", f"REQ-RACE-{n}", {"ASM-003-Q1": "C"}).status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = sorted(pool.map(send, range(8)))
        assert codes == [200] * 7 + [201], (student, codes)
        assert sql("SELECT count(*) FROM submissions WHERE logical_request_id = :k",
                   k=f"REQ-RACE-{n}")[0][0] == 1


def test_attempt_limit(client, sql, fake_clock):
    as_user(client, "STU-001")
    assert submit(client, "ASM-001", "REQ-THIRD", {"ASM-001-Q1": "B"}).status_code == 409
    assert count(sql, "STU-001") == 5


def test_only_enrolled_students_may_submit(client, sql, fake_clock):
    as_user(client, "STU-001")
    assert submit(client, "ASM-004", "REQ-OTHER", {"ASM-004-Q1": "A"}).status_code == 404  # CLS-002
    as_user(client, "TCH-001")
    assert submit(client, "ASM-003", "REQ-T", {"ASM-003-Q1": "A"}).status_code == 404


def test_not_open_before_publication(client, sql, fake_clock):
    sql("UPDATE assessments SET published_at = '2027-01-01T00:00:00Z' WHERE id = 'ASM-003'")
    as_user(client, "STU-001")
    assert submit(client, "ASM-003", "REQ-EARLY", {"ASM-003-Q1": "A"}).status_code == 409


def test_unknown_questions_rejected(client, sql, fake_clock):
    as_user(client, "STU-001")
    assert submit(client, "ASM-003", "REQ-U", {"ASM-001-Q1": "A"}).status_code == 422
    assert count(sql, "STU-001") == 5


def test_without_consent_nothing_is_stored(client, sql, fake_clock):
    """C12: STU-003's consent is withdrawn (CON-003). The request is dropped
    with an audit entry; no answers are kept."""
    client.post("/auth/login", json={"email": "learner03@example.invalid",
                                     "password": os.environ["DEMO_PASSWORD"]})
    r = submit(client, "ASM-003", "REQ-NOC", {"ASM-003-Q1": "A"})
    assert (r.status_code, r.json()["detail"]) == (403, "guardian consent required for assessment processing")
    assert count(sql, "STU-003") == 5
    rows = sql("SELECT actor_id, reason, after FROM audit_logs WHERE action = 'submission.rejected'")
    assert rows == [("STU-003", "assessment_processing consent not granted", {"logical_request_id": "REQ-NOC"})]


def test_submission_marks_report_stale_and_queues_one_recompute(client, sql, fake_clock):
    as_user(client, "STU-001")
    submit(client, "ASM-003", "REQ-R1", {"ASM-003-Q1": "A"})
    assert sql("SELECT is_stale FROM learning_reports WHERE id = 'LIR-001'") == [(True,)]
    assert sql("SELECT kind, purpose, academic_year, status FROM jobs") == \
        [("recompute_report", "learning_analytics", "2026-27", "pending")]


def test_failed_write_leaves_no_partial_result(client, sql, fake_clock, monkeypatch):
    """Brief D: if any step fails, neither the submission nor the report
    change is kept."""
    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure after the insert")
    monkeypatch.setattr(report_service, "mark_stale_and_queue", boom)
    as_user(client, "STU-001")
    with pytest.raises(RuntimeError):
        submit(client, "ASM-003", "REQ-FAIL", {"ASM-003-Q1": "A"})
    assert count(sql, "STU-001") == 5
    assert sql("SELECT is_stale FROM learning_reports WHERE id = 'LIR-001'") == [(False,)]
    assert sql("SELECT count(*) FROM jobs")[0][0] == 0

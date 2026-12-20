"""Feature 24: controlled teacher corrections (brief part D; DESIGN_DECISIONS 1.19)."""

from tests.conftest import as_user, make_client

URL = "/submissions/SUB-001/corrections"
FIX = {"official_score": 60, "reason": "Q3 answer key was ambiguous", "expected_version": 1}


def test_teacher_correction_preserves_prior_state_and_provenance(client, sql, fake_clock):
    as_user(client, "TCH-001")
    r = client.post(URL, json=FIX)
    assert r.status_code == 200
    assert (r.json()["official_score"], r.json()["version"]) == (60, 2)
    assert sql("SELECT official_score, version, last_updated_by FROM submissions WHERE id = 'SUB-001'") == \
        [(60, 2, "TCH-001")]
    rows = sql("SELECT actor_id, reason, before, after FROM audit_logs WHERE action = 'submission.corrected'")
    assert rows == [("TCH-001", "Q3 answer key was ambiguous",
                     {"official_score": 40, "version": 1}, {"official_score": 60, "version": 2})]
    assert sql("SELECT is_stale FROM learning_reports WHERE id = 'LIR-001'") == [(True,)]
    assert sql("SELECT kind, status FROM jobs") == [("recompute_report", "pending")]


def test_conflicting_corrections_never_overwrite_silently(client, sql, fake_clock):
    """Two teachers of CLS-001 both read version 1; the second save is refused."""
    with make_client() as other:
        as_user(client, "TCH-001")
        as_user(other, "TCH-003")
        assert client.post(URL, json=FIX).status_code == 200
        late = other.post(URL, json={**FIX, "official_score": 40, "reason": "no change needed here"})
        assert (late.status_code, late.json()["detail"]) == (409, "changed by someone else; reload and try again")
    assert sql("SELECT official_score, version FROM submissions WHERE id = 'SUB-001'") == [(60, 2)]
    assert sql("SELECT count(*) FROM audit_logs WHERE action = 'submission.corrected'")[0][0] == 1


def test_correction_requires_reason_and_valid_score(client, sql, fake_clock):
    as_user(client, "TCH-001")
    assert client.post(URL, json={**FIX, "reason": "x"}).status_code == 422
    assert client.post(URL, json={**FIX, "official_score": 101}).status_code == 422
    assert client.post(URL, json={k: v for k, v in FIX.items() if k != "expected_version"}).status_code == 422
    assert sql("SELECT official_score FROM submissions WHERE id = 'SUB-001'") == [(40,)]


def test_only_teachers_of_the_class_can_correct(client, sql, fake_clock):
    for user in ("STU-001", "GRD-001", "ADM-001", "TCH-004", "PLT-001"):  # TCH-004: School 2
        as_user(client, user)
        assert client.post(URL, json=FIX).status_code == 404
    assert sql("SELECT official_score, version FROM submissions WHERE id = 'SUB-001'") == [(40, 1)]

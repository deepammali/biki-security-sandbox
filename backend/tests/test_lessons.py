"""Feature 29: lessons as untrusted content (brief part E; INC-007)."""

from tests.conftest import as_user

LESSON = {"class_id": "CLS-001", "title": "Friction", "body": "Friction opposes motion.\n<b>bold?</b>"}


def test_teacher_creates_lesson_and_text_comes_back_verbatim(client, sql, fake_clock):
    as_user(client, "TCH-001")
    r = client.post("/lessons", json=LESSON)
    assert r.status_code == 201
    lesson = r.json()
    assert (lesson["id"], lesson["author_id"]) == ("LSN-003", "TCH-001")  # LSN-001/002: INC-007/008 fixtures
    assert lesson["body"] == LESSON["body"]                                 # stored exactly as written
    assert sql("SELECT school_id FROM lessons WHERE id = 'LSN-003'") == [("SCH-001",)]


def test_inc007_fixture_is_served_as_json_text_never_as_html(client, fake_clock):
    as_user(client, "STU-001")
    r = client.get("/lessons/LSN-001")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/json"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-security-policy"].startswith("default-src 'none'")
    assert "<script>window.__BIKI_INC007_MARKER__" in r.json()["body"]  # kept as text, not stripped or run


def test_class_members_and_school_admin_read_lessons(client, fake_clock):
    for user in ("STU-001", "TCH-003", "ADM-001"):
        as_user(client, user)
        assert [l["id"] for l in client.get("/classes/CLS-001/lessons").json()] == ["LSN-001", "LSN-002"]


def test_others_cannot_read_or_create(client, fake_clock):
    for user in ("TCH-004", "GRD-001", "PLT-001", "ADM-002"):
        as_user(client, user)
        assert client.get("/lessons/LSN-001").status_code == 404
        assert client.get("/classes/CLS-001/lessons").status_code == 404
    as_user(client, "STU-001")
    assert client.post("/lessons", json=LESSON).status_code == 404
    as_user(client, "TCH-001")
    assert client.post("/lessons", json={**LESSON, "class_id": "CLS-002"}).status_code == 404


def test_lesson_input_is_validated(client, fake_clock):
    as_user(client, "TCH-001")
    assert client.post("/lessons", json={**LESSON, "body": ""}).status_code == 422
    assert client.post("/lessons", json={**LESSON, "body": "x" * 20001}).status_code == 422
    assert client.post("/lessons", json={**LESSON, "school_id": "SCH-002"}).status_code == 422

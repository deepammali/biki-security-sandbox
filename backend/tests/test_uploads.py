"""Feature 30: validated uploads and safe downloads (brief F: oversized and
unsafe uploads; DESIGN_DECISIONS 1.20)."""

import hashlib
import io
import zipfile
from pathlib import Path

from app.core import config
from tests.conftest import as_user

URL = "/lessons/LSN-001/files"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
PDF = b"%PDF-1.4\n% synthetic test file\n"


def office(folder="word/", extra=None, content_types="<Types/>"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr(f"{folder}document.xml", "<doc/>")
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


def upload(client, name, data):
    return client.post(URL, files={"file": (name, data, "application/octet-stream")})


def test_teacher_uploads_allowed_types(client, sql, fake_clock):
    as_user(client, "TCH-001")
    for name, data, mime in (("diagram.png", PNG, "image/png"), ("notes.pdf", PDF, "application/pdf"),
                             ("worksheet.docx", office(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
                             ("slides.pptx", office("ppt/"), "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
                             ("marks.xlsx", office("xl/"), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")):
        r = upload(client, name, data)
        assert r.status_code == 201, name
        assert r.json()["content_type"] == mime
    stored = sql("SELECT stored_name, sha256 FROM lesson_files WHERE original_name = 'diagram.png'")[0]
    assert len(stored[0]) == 32 and (Path(config.UPLOAD_DIR) / stored[0]).read_bytes() == PNG
    assert stored[1] == hashlib.sha256(PNG).hexdigest()


def test_disguised_and_mismatched_files_are_refused(client, sql, fake_clock):
    as_user(client, "TCH-001")
    for name, data in (("photo.png", b"<html><script>alert(1)</script></html>"),  # HTML named .png
                       ("notes.png", PDF),                                         # PDF named .png
                       ("tool.exe", b"MZ\x90\x00"),                               # not an allowed type
                       ("page.html", b"<html></html>"),
                       ("broken.docx", b"PK\x03\x04 not really a zip"),
                       ("empty.pdf", b"")):
        r = upload(client, name, data)
        assert r.status_code == 415, name
    assert sql("SELECT count(*) FROM lesson_files")[0][0] == 0


def test_macros_and_zip_bombs_are_refused(client, sql, fake_clock):
    as_user(client, "TCH-001")
    assert upload(client, "macro.docx", office(extra={"word/vbaProject.bin": b"\x00" * 10})).status_code == 415
    assert upload(client, "macro2.docx", office(content_types="<Types>macroEnabled</Types>")).status_code == 415
    bomb = office(extra={"word/padding.bin": b"\x00" * (101 * 1024 * 1024)})  # ~100 KB that unpacks to 101 MB
    assert len(bomb) < 1024 * 1024
    assert upload(client, "bomb.docx", bomb).status_code == 415
    assert sql("SELECT count(*) FROM lesson_files")[0][0] == 0


def test_oversized_upload_is_refused(client, sql, fake_clock):
    as_user(client, "TCH-001")
    r = upload(client, "huge.pdf", b"%PDF-" + b"0" * (15 * 1024 * 1024))
    assert (r.status_code, r.json()["detail"]) == (413, "file too large (limit 15 MB)")
    assert sql("SELECT count(*) FROM lesson_files")[0][0] == 0


def test_path_traversal_name_is_display_text_only(client, sql, fake_clock):
    as_user(client, "TCH-001")
    r = upload(client, "../../etc/passwd.pdf", PDF)
    assert r.status_code == 201 and r.json()["original_name"] == "passwd.pdf"
    stored = sql("SELECT stored_name FROM lesson_files")[0][0]
    assert (Path(config.UPLOAD_DIR) / stored).exists() and "/" not in stored


def test_download_is_an_attachment_for_class_members_only(client, fake_clock):
    as_user(client, "TCH-001")
    file_id = upload(client, "diagram.png", PNG).json()["id"]
    as_user(client, "STU-001")
    r = client.get(f"/files/{file_id}")
    assert r.status_code == 200 and r.content == PNG
    assert r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert [f["id"] for f in client.get("/lessons/LSN-001/files").json()] == [file_id]
    for user in ("TCH-004", "GRD-001", "PLT-001"):
        as_user(client, user)
        assert client.get(f"/files/{file_id}").status_code == 404


def test_only_teachers_of_the_class_upload(client, sql, fake_clock):
    for user in ("STU-001", "ADM-001", "TCH-004"):
        as_user(client, user)
        assert upload(client, "notes.pdf", PDF).status_code == 404
    assert sql("SELECT count(*) FROM lesson_files")[0][0] == 0

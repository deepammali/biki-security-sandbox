"""Validated lesson-file uploads and safe downloads (feature 30; DESIGN_DECISIONS
1.20, 1.29 C15; brief F: oversized and unsafe uploads).

Checks, in order, before anything is stored:
1. size: read at most MAX_UPLOAD_BYTES + 1 bytes; more → too large;
2. name: only the last path component is kept (no `../`), cleaned and
   shortened; it is display text only and never used as a path;
3. type from the CONTENT, not the name or the browser's claim:
   PDF (%PDF-), PNG (PNG signature), DOCX / PPTX / XLSX (a ZIP whose
   contents are those of that Office format) — and the file extension must
   match what the content is;
4. Office files: no macros (vbaProject.bin or macro-enabled content types),
   at most MAX_ZIP_ENTRIES entries and MAX_UNPACKED_BYTES when unpacked
   (zip-bomb guard). Nothing is ever extracted to disk.
Stored under a random name in UPLOAD_DIR, with its SHA-256.
Downloads are always attachments, so a browser never displays or runs them.
"""

import hashlib
import io
import re
import uuid
import zipfile
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core import config
from app.models import MAX_UPLOAD_BYTES, LessonFile
from app.repositories import lessons as lesson_repo
from app.repositories.ids import next_id
from app.services.authz_service import RecordNotFound, authorize
from app.services.lesson_service import lesson_resource
from app.services.policy import Actor

MAX_ZIP_ENTRIES = 1000
MAX_UNPACKED_BYTES = 100 * 1024 * 1024

PDF, PNG = "application/pdf", "image/png"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EXTENSIONS = {".pdf": PDF, ".png": PNG, ".docx": DOCX, ".pptx": PPTX, ".xlsx": XLSX}
OFFICE_FOLDER = {DOCX: "word/", PPTX: "ppt/", XLSX: "xl/"}


class FileTooLarge(Exception):
    pass


class UnsupportedFile(Exception):
    """Not an allowed type, extension and content disagree, macros, or a zip bomb."""


def read_limited(stream: BinaryIO) -> bytes:
    data = stream.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise FileTooLarge
    if not data:
        raise UnsupportedFile
    return data


def clean_name(name: str | None) -> str:
    base = PureWindowsPath(name or "").name  # handles both / and \\ separators
    base = re.sub(r"[^\w.\- ]", "_", base).strip(" .")[:120]
    return base or "file"


def _office_type(data: bytes, expected: str) -> bool:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return False
    entries = archive.infolist()
    if len(entries) > MAX_ZIP_ENTRIES or sum(e.file_size for e in entries) > MAX_UNPACKED_BYTES:
        return False  # zip bomb guard: judged from the archive's directory, nothing extracted
    names = [e.filename for e in entries]
    if "[Content_Types].xml" not in names or not any(n.startswith(OFFICE_FOLDER[expected]) for n in names):
        return False
    if any(n.lower().endswith("vbaproject.bin") for n in names):
        return False  # macros
    content_types = archive.read("[Content_Types].xml").decode("utf-8", "replace").lower()
    return "macroenabled" not in content_types


def detect_type(data: bytes, filename: str) -> str:
    expected = EXTENSIONS.get(Path(filename).suffix.lower())
    if expected == PDF and data.startswith(b"%PDF-"):
        return PDF
    if expected == PNG and data.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if expected in OFFICE_FOLDER and data.startswith(b"PK\x03\x04") and _office_type(data, expected):
        return expected
    raise UnsupportedFile


def upload(db: Session, actor: Actor, lesson_id: str, filename: str | None, stream: BinaryIO,
           now: datetime) -> LessonFile:
    lesson = lesson_repo.get(db, lesson_id)
    if lesson is None:
        raise RecordNotFound
    authorize(db, actor, "create_lesson", lesson_resource(lesson), now)  # teachers of the class
    data = read_limited(stream)
    name = clean_name(filename)
    content_type = detect_type(data, name)

    stored_name = uuid.uuid4().hex
    path = Path(config.UPLOAD_DIR) / stored_name
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as f:  # "x": never overwrite an existing file
        f.write(data)
    try:
        row = LessonFile(id=next_id(db, "FIL"), lesson_id=lesson.id, school_id=lesson.school_id,
                         uploaded_by=actor.user_id, original_name=name, stored_name=stored_name,
                         content_type=content_type, size_bytes=len(data),
                         sha256=hashlib.sha256(data).hexdigest(), created_at=now)
        lesson_repo.add_file(db, row)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)  # no orphaned file if the database write fails
        raise
    return row


def for_download(db: Session, actor: Actor, file_id: str, now: datetime) -> tuple[LessonFile, Path]:
    row = lesson_repo.get_file(db, file_id)
    lesson = lesson_repo.get(db, row.lesson_id) if row else None
    if row is None or lesson is None:
        raise RecordNotFound
    authorize(db, actor, "view_lesson", lesson_resource(lesson), now)
    return row, Path(config.UPLOAD_DIR) / row.stored_name


def list_files(db: Session, actor: Actor, lesson_id: str, now: datetime) -> list[LessonFile]:
    lesson = lesson_repo.get(db, lesson_id)
    if lesson is None:
        raise RecordNotFound
    authorize(db, actor, "view_lesson", lesson_resource(lesson), now)
    return lesson_repo.files_for_lesson(db, lesson_id)

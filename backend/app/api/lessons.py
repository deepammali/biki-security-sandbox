"""Routes for lessons (feature 29) and lesson files (feature 30)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import CreateLessonRequest, LessonFileOut, LessonOut
from app.core import clock
from app.core.db import get_db
from app.models import MAX_UPLOAD_BYTES
from app.services import lesson_service, upload_service
from app.services.policy import Actor

router = APIRouter(tags=["lessons"])

ClassId = Annotated[str, Path(pattern=r"^CLS-[0-9]{3,}$")]
LessonId = Annotated[str, Path(pattern=r"^LSN-[0-9]{3,}$")]
FileId = Annotated[str, Path(pattern=r"^FIL-[0-9]{3,}$")]
MULTIPART_OVERHEAD = 64 * 1024  # room for the multipart headers around the file


@router.post("/lessons", status_code=201, response_model=LessonOut)
def create_lesson(body: CreateLessonRequest, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return lesson_service.create(db, actor, body.class_id, body.title, body.body, clock.now())


@router.get("/classes/{class_id}/lessons", response_model=list[LessonOut])
def list_lessons(class_id: ClassId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return lesson_service.list_for_class(db, actor, class_id, clock.now())


@router.get("/lessons/{lesson_id}", response_model=LessonOut)
def get_lesson(lesson_id: LessonId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return lesson_service.get(db, actor, lesson_id, clock.now())


@router.post("/lessons/{lesson_id}/files", status_code=201, response_model=LessonFileOut)
def upload_file(lesson_id: LessonId, file: UploadFile, request: Request, db: Session = Depends(get_db),
                actor: Actor = Depends(current_actor)):
    """Teachers of the class. PDF, PNG, DOCX, PPTX, XLSX under 15 MB, checked by content."""
    declared = int(request.headers.get("content-length") or 0)
    if declared > MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD:
        raise HTTPException(status_code=413, detail="file too large (limit 15 MB)")
    try:
        return upload_service.upload(db, actor, lesson_id, file.filename, file.file, clock.now())
    except upload_service.FileTooLarge:
        raise HTTPException(status_code=413, detail="file too large (limit 15 MB)")
    except upload_service.UnsupportedFile:
        raise HTTPException(status_code=415, detail="file type not allowed (PDF, PNG, DOCX, PPTX, XLSX)")


@router.get("/lessons/{lesson_id}/files", response_model=list[LessonFileOut])
def list_files(lesson_id: LessonId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    return upload_service.list_files(db, actor, lesson_id, clock.now())


@router.get("/files/{file_id}")
def download_file(file_id: FileId, db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Always a download (Content-Disposition: attachment) with nosniff, so the
    browser never displays or runs the file."""
    row, path = upload_service.for_download(db, actor, file_id, clock.now())
    return FileResponse(path, media_type=row.content_type, filename=row.original_name,
                        content_disposition_type="attachment")

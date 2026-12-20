"""Routes for account administration (features 4, 5, 12)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import current_actor
from app.api.schemas import (AssignClassRequest, AuditEntryOut, AuditVerificationOut, BreakGlassGrant,
                             BreakGlassRequest, ChangeRoleRequest, CreateSchoolAdminRequest, CreateStudentRequest,
                             CreateTeacherRequest, DisableRequest, NewAccountResponse)
from app.core import clock
from app.core.db import get_db
from app.services import account_service, audit_service, break_glass_service
from app.services.account_service import NewAccount
from app.services.policy import Actor

router = APIRouter(prefix="/admin", tags=["admin"])

TeacherId = Annotated[str, Path(pattern=r"^TCH-[0-9]{3,}$")]
UserId = Annotated[str, Path(pattern=r"^(STU|TCH|GRD|ADM|PLT)-[0-9]{3,}$")]


def created(account: NewAccount) -> NewAccountResponse:
    return NewAccountResponse(id=account.user.id, role=account.user.role,
                              temporary_password=account.temporary_password)


def email_in_use() -> HTTPException:
    return HTTPException(status_code=409, detail="email already in use")


@router.post("/students", status_code=201, response_model=NewAccountResponse)
def create_student(body: CreateStudentRequest, db: Session = Depends(get_db),
                   actor: Actor = Depends(current_actor)):
    try:
        return created(account_service.create_student(db, actor, body.email, body.display_name,
                                                      body.class_id, body.age_band, clock.now()))
    except account_service.EmailInUse:
        raise email_in_use()


@router.post("/teachers", status_code=201, response_model=NewAccountResponse)
def create_teacher(body: CreateTeacherRequest, db: Session = Depends(get_db),
                   actor: Actor = Depends(current_actor)):
    try:
        return created(account_service.create_teacher(db, actor, body.email, body.display_name, clock.now()))
    except account_service.EmailInUse:
        raise email_in_use()


@router.post("/teachers/{teacher_id}/classes", status_code=204)
def assign_class(teacher_id: TeacherId, body: AssignClassRequest, db: Session = Depends(get_db),
                 actor: Actor = Depends(current_actor)):
    account_service.assign_teacher_class(db, actor, teacher_id, body.class_id, clock.now())


@router.post("/school-admins", status_code=201, response_model=NewAccountResponse)
def create_school_admin(body: CreateSchoolAdminRequest, db: Session = Depends(get_db),
                        actor: Actor = Depends(current_actor)):
    try:
        return created(account_service.create_school_admin(db, actor, body.email, body.school_id, clock.now()))
    except account_service.EmailInUse:
        raise email_in_use()


@router.post("/users/{user_id}/disable", status_code=204)
def disable_user(user_id: UserId, body: DisableRequest, db: Session = Depends(get_db),
                 actor: Actor = Depends(current_actor)):
    account_service.disable_user(db, actor, user_id, body.reason, clock.now())


@router.post("/users/{user_id}/role", status_code=204)
def change_role(user_id: UserId, body: ChangeRoleRequest, db: Session = Depends(get_db),
                actor: Actor = Depends(current_actor)):
    """Platform admin only: switch an account between teacher and school admin."""
    try:
        account_service.change_role(db, actor, user_id, body.role, body.reason, body.display_name,
                                    clock.now())
    except account_service.StillOwnsContent:
        raise HTTPException(status_code=409, detail="teacher still owns lessons")


@router.post("/break-glass", status_code=201, response_model=BreakGlassGrant)
def break_glass(body: BreakGlassRequest, db: Session = Depends(get_db),
                actor: Actor = Depends(current_actor)):
    """Platform admin only: 30 minutes of read-only access to one student's
    records, justified and audited; the student's school admins are told."""
    return break_glass_service.request_grant(db, actor, body.student_id, body.justification,
                                             body.incident_ref, clock.now())


@router.get("/audit-logs", response_model=list[AuditEntryOut])
def audit_logs(target_type: str = Query(pattern=r"^[a-z_]{1,30}$"),
               target_id: str = Query(pattern=r"^[A-Za-z0-9:_-]{1,60}$"),
               db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Incident reconstruction: every audit entry about one record (H)."""
    return audit_service.for_target(db, actor, target_type, target_id, clock.now())


@router.get("/audit/verify", response_model=AuditVerificationOut)
def verify_audit(db: Session = Depends(get_db), actor: Actor = Depends(current_actor)):
    """Platform admin: check the HMAC chain and the external checkpoint (INC-009)."""
    return audit_service.verify(db, actor, clock.now())

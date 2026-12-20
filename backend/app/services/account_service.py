"""Account provisioning and disabling (features 4, 5).

Restricted provisioning (brief A):
- school admins create students and teachers in their own school, and
  assign their teachers to their classes;
- the platform admin creates school admins;
- there is no self-registration endpoint at all, so nobody can create an
  account or a role for themselves.

The new account's school always comes from server-side facts (the admin's
school, or the class's school), never from the request.

Every change writes an audit entry with ids only (no emails).
"""

import secrets
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.core.passwords import hash_password
from app.models import AuditLog, Guardian, PlatformAdmin, SchoolAdmin, Student, Teacher, TeacherClass, User
from app.repositories import audit as audit_repo
from app.repositories import profiles as profile_repo
from app.repositories import schools as school_repo
from app.repositories import sessions as session_repo
from app.repositories import users as user_repo
from app.repositories.ids import next_id
from app.services.authz_service import RecordNotFound, authorize, forbid, require_role
from app.services.policy import Actor, Resource

# Which account roles each admin role may disable (feature 5).
DISABLE_TARGETS = {
    "school_admin": {"student", "teacher"},
    "platform_admin": {"student", "teacher", "guardian", "school_admin", "platform_admin"},
}
ID_PREFIX = {"student": "STU", "teacher": "TCH", "school_admin": "ADM"}


class EmailInUse(Exception):
    """Another account already has this email."""


class ProfileRoleMismatch(Exception):
    """A profile row for a different role than the account's (decision 1.13b)."""


PROFILE_FOR_ROLE = {"student": Student, "teacher": Teacher, "guardian": Guardian,
                    "school_admin": SchoolAdmin, "platform_admin": PlatformAdmin}


def add_profile(db: Session, user: User, profile) -> None:
    """The only way profiles are created (seed included): the profile's table
    must match users.role, so a teacher can never get a students row (1.13b)."""
    if not isinstance(profile, PROFILE_FOR_ROLE[user.role]) or profile.user_id != user.id:
        raise ProfileRoleMismatch
    profile_repo.add(db, profile)


@dataclass
class NewAccount:
    user: User
    temporary_password: str  # shown once to the admin; only its hash is stored


def _create_user(db: Session, role: str, email: str, now: datetime) -> NewAccount:
    if user_repo.get_by_email(db, email) is not None:
        raise EmailInUse
    temporary_password = secrets.token_urlsafe(12)
    user = User(id=next_id(db, ID_PREFIX[role]), email=email, role=role,
                password_hash=hash_password(temporary_password), created_at=now)
    user_repo.add(db, user)
    return NewAccount(user, temporary_password)


def _audit(db: Session, actor: Actor, action: str, target_id: str, school_id: str | None,
           now: datetime, *, reason: str | None = None, before: dict | None = None,
           after: dict | None = None) -> None:
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action=action,
                                target_type="user", target_id=target_id, school_id=school_id,
                                reason=reason, before=before, after=after))


def create_student(db: Session, actor: Actor, email: str, display_name: str, class_id: str,
                   age_band: str, now: datetime) -> NewAccount:
    require_role(db, actor, "create_student_account", now)
    school_class = profile_repo.get_class(db, class_id)
    if school_class is None:
        raise RecordNotFound
    authorize(db, actor, "create_student_account",
              Resource("class", class_id, school_id=school_class.school_id, class_id=class_id), now)

    account = _create_user(db, "student", email, now)
    add_profile(db, account.user, Student(user_id=account.user.id, school_id=school_class.school_id,
                                 class_id=class_id, display_name=display_name, age_band=age_band))
    _audit(db, actor, "user.created", account.user.id, school_class.school_id, now,
           after={"role": "student", "class_id": class_id})
    db.commit()
    return account


def create_teacher(db: Session, actor: Actor, email: str, display_name: str, now: datetime) -> NewAccount:
    require_role(db, actor, "create_teacher_account", now)
    school_id = actor.school_id  # the admin's own school, never the request's
    authorize(db, actor, "create_teacher_account", Resource("school", school_id or "-", school_id=school_id), now)

    account = _create_user(db, "teacher", email, now)
    add_profile(db, account.user, Teacher(user_id=account.user.id, school_id=school_id, display_name=display_name))
    _audit(db, actor, "user.created", account.user.id, school_id, now, after={"role": "teacher"})
    db.commit()
    return account


def assign_teacher_class(db: Session, actor: Actor, teacher_id: str, class_id: str, now: datetime) -> None:
    require_role(db, actor, "assign_teacher_class", now)
    teacher = profile_repo.teacher(db, teacher_id)
    school_class = profile_repo.get_class(db, class_id)
    if teacher is None or school_class is None:
        raise RecordNotFound
    authorize(db, actor, "assign_teacher_class",
              Resource("teacher", teacher_id, school_id=teacher.school_id), now)
    authorize(db, actor, "assign_teacher_class",
              Resource("class", class_id, school_id=school_class.school_id, class_id=class_id), now)
    if profile_repo.teacher_has_class(db, teacher_id, class_id):
        return  # already assigned: repeating the request changes nothing
    profile_repo.add_teacher_class(db, TeacherClass(teacher_id=teacher_id, class_id=class_id,
                                                    school_id=teacher.school_id))
    _audit(db, actor, "teacher.class_assigned", teacher_id, teacher.school_id, now,
           after={"class_id": class_id})
    db.commit()


def create_school_admin(db: Session, actor: Actor, email: str, school_id: str, now: datetime) -> NewAccount:
    require_role(db, actor, "create_school_admin", now)
    if school_repo.get(db, school_id) is None:
        raise RecordNotFound
    account = _create_user(db, "school_admin", email, now)
    add_profile(db, account.user, SchoolAdmin(user_id=account.user.id, school_id=school_id))
    _audit(db, actor, "user.created", account.user.id, school_id, now, after={"role": "school_admin"})
    db.commit()
    return account


def disable_user(db: Session, actor: Actor, target_id: str, reason: str, now: datetime) -> None:
    """Feature 5: block the account and end all its sessions at once."""
    require_role(db, actor, "disable_account", now)
    target = user_repo.get(db, target_id)
    if target is None or target.status == "erased":
        raise RecordNotFound
    school_id = profile_repo.school_of(db, target)
    authorize(db, actor, "disable_account", Resource("user", target_id, school_id=school_id), now)
    if target.id == actor.user_id or target.role not in DISABLE_TARGETS.get(actor.role, set()):
        # never yourself; school admins only students and teachers
        forbid(db, actor, "disable_account", f"user:{target_id}", now)
    if target.status == "disabled":
        return  # already disabled: repeating the request changes nothing

    target.status = "disabled"
    session_repo.revoke_all_for_user(db, target.id, now)
    _audit(db, actor, "user.disabled", target.id, school_id, now, reason=reason,
           before={"status": "active"}, after={"status": "disabled"})
    db.commit()


STAFF_ROLES = {"teacher", "school_admin"}


class StillOwnsContent(Exception):
    """The teacher still authors lessons, so the teacher profile cannot be removed."""


def change_role(db: Session, actor: Actor, target_id: str, new_role: str, reason: str,
                display_name: str | None, now: datetime) -> None:
    """Switch an account between teacher and school_admin within its school
    (DESIGN_DECISIONS 3.9). Only the platform admin; never their own account;
    student and guardian roles never change."""
    require_role(db, actor, "change_role", now)
    target = user_repo.get(db, target_id)
    if target is None or target.status == "erased":
        raise RecordNotFound
    if target.id == actor.user_id or target.role not in STAFF_ROLES or new_role not in STAFF_ROLES:
        forbid(db, actor, "change_role", f"user:{target_id}", now)
    if target.role == new_role:
        return  # nothing to change

    school_id = profile_repo.school_of(db, target)
    if new_role == "school_admin" and profile_repo.teacher_lesson_count(db, target.id) > 0:
        raise StillOwnsContent
    old_role, target.role = target.role, new_role
    if new_role == "school_admin":  # teacher -> school admin
        profile_repo.remove_teacher(db, target.id)
        add_profile(db, target, SchoolAdmin(user_id=target.id, school_id=school_id))
    else:  # school admin -> teacher (no classes until a school admin assigns them)
        profile_repo.remove_school_admin(db, target.id)
        add_profile(db, target, Teacher(user_id=target.id, school_id=school_id, display_name=display_name))
    session_repo.revoke_all_for_user(db, target.id, now)  # new privileges need a fresh login
    _audit(db, actor, "user.role_changed", target.id, school_id, now, reason=reason,
           before={"role": old_role}, after={"role": new_role})
    db.commit()

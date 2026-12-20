"""The permission check `can(actor, action, resource)` (feature 8).

Implements docs/PERMISSIONS.md. Two layers must both allow (1.13):

- RBAC: the role must have the action in PERMISSIONS (fixed in code).
- ABAC: the scope attached to that role+action must match the resource,
  using only server-side facts (session and database), never request data.

Pure functions: no database, no HTTP. Anything not listed is denied.
"""

from dataclasses import dataclass, field

# Scope words (see PERMISSIONS.md "How to read it")
OWN = "own"              # the record is the student's own
OWN_CLASS = "own_class"  # the record belongs to the student's current class
CLASS = "class"          # the record belongs to one of the teacher's classes
CHILD = "child"          # the student is the guardian's verified child
SCHOOL = "school"        # the record belongs to the admin's school
ANY = "any"              # no record restriction (platform-level actions)
BREAK_GLASS = "break_glass"  # a student with an active break-glass grant (feature 12)

# role -> action -> scope. Mirrors the tables in docs/PERMISSIONS.md.
PERMISSIONS: dict[str, dict[str, str]] = {
    "student": {
        "view_student_profile": OWN,
        "view_assessment": OWN_CLASS,
        "submit_assessment": OWN_CLASS,
        "view_submission_answers": OWN,
        "view_scores": OWN,
        "view_report": OWN,
        "use_tutor": OWN,
        "view_ai_conversations": OWN,
        "view_lesson": OWN_CLASS,
        "view_consent": OWN,
    },
    "teacher": {
        "view_student_profile": CLASS,
        "view_assessment": CLASS,
        "view_answer_keys": CLASS,
        "view_submission_answers": CLASS,
        "view_scores": CLASS,
        "correct_mark": CLASS,
        "view_report": CLASS,
        "create_lesson": CLASS,
        "view_lesson": CLASS,
        "view_consent": CLASS,
        "export_class_minimal": CLASS,  # minimal fields only (P7, export_service)
    },
    "guardian": {
        "view_student_profile": CHILD,
        "view_scores": CHILD,
        "view_report": CHILD,
        "view_consent": CHILD,
        "change_consent": CHILD,
        "request_erasure": CHILD,
        "claim_guardian_link": ANY,
        "view_guardian_summary": ANY,  # each child inside is checked again with `child`
    },
    "school_admin": {
        "view_student_profile": SCHOOL,
        "view_assessment": SCHOOL,
        "view_submission_answers": SCHOOL,
        "view_scores": SCHOOL,
        "view_report": SCHOOL,
        "view_lesson": SCHOOL,
        "verify_guardian_link": SCHOOL,
        "view_consent": SCHOOL,
        "create_student_account": SCHOOL,
        "create_teacher_account": SCHOOL,
        "assign_teacher_class": SCHOOL,
        "disable_account": SCHOOL,
        "revoke_user_sessions": SCHOOL,
        "export_official_record": SCHOOL,
        "erase_student": SCHOOL,
        "view_audit_logs": SCHOOL,
        "view_security_events": SCHOOL,
        "view_school_messages": SCHOOL,
        "review_safeguarding": SCHOOL,
        "view_incidents": SCHOOL,
    },
    "platform_admin": {
        "view_student_profile": BREAK_GLASS,
        "view_submission_answers": BREAK_GLASS,
        "view_scores": BREAK_GLASS,
        "view_report": BREAK_GLASS,
        "view_ai_conversations": BREAK_GLASS,
        "request_break_glass": ANY,
        "create_school_admin": ANY,
        "change_role": ANY,
        "disable_account": ANY,
        "revoke_user_sessions": ANY,
        "view_audit_logs": ANY,
        "view_security_events": ANY,
        "verify_audit": ANY,
        "view_safeguarding": ANY,  # escalated events only (messaging_service)
        "manage_incidents": ANY,
    },
}


@dataclass(frozen=True)
class Actor:
    """Who is asking, built from the session and the database (never the request)."""
    user_id: str
    role: str
    school_id: str | None = None          # student, teacher, school admin
    class_id: str | None = None           # student: current class
    class_ids: frozenset[str] = field(default_factory=frozenset)  # teacher: assigned classes
    child_ids: frozenset[str] = field(default_factory=frozenset)  # guardian: verified children
    break_glass_student_ids: frozenset[str] = field(default_factory=frozenset)  # platform admin: active grants


@dataclass(frozen=True)
class Resource:
    """The record being acted on, described by its server-side attributes."""
    kind: str                    # e.g. "student", "submission", "report"
    id: str
    school_id: str | None = None
    class_id: str | None = None
    student_id: str | None = None


def _scope_matches(scope: str, actor: Actor, resource: Resource) -> bool:
    if scope == ANY:
        return True
    if scope == OWN:
        return resource.student_id is not None and resource.student_id == actor.user_id
    if scope == OWN_CLASS:
        return resource.class_id is not None and resource.class_id == actor.class_id
    if scope == CLASS:
        return resource.class_id is not None and resource.class_id in actor.class_ids
    if scope == CHILD:
        return resource.student_id is not None and resource.student_id in actor.child_ids
    if scope == SCHOOL:
        return resource.school_id is not None and resource.school_id == actor.school_id
    if scope == BREAK_GLASS:
        # Only students with an active, justified grant (DESIGN_DECISIONS 3.10).
        return resource.student_id is not None and resource.student_id in actor.break_glass_student_ids
    return False


def role_allows(actor: Actor, action: str) -> bool:
    """RBAC layer only: does the role have this action at all?"""
    return action in PERMISSIONS.get(actor.role, {})


def can(actor: Actor, action: str, resource: Resource) -> bool:
    """Both layers: the role has the action AND its scope matches the record."""
    scope = PERMISSIONS.get(actor.role, {}).get(action)
    return scope is not None and _scope_matches(scope, actor, resource)

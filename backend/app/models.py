"""The database schema: single source of truth (DESIGN_DECISIONS 2.4).

`sql/schema.sql` is generated from this file (`python -m app.tools.schema_dump`)
and a test fails if the two differ. Database permissions live separately in
`sql/grants.sql`.

There are no `relationship()` attributes on purpose: every join is written
explicitly in a query, so nothing is ever loaded implicitly. If one is added
later it must use lazy="raise".
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    Sequence,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable, readable constraint names in the generated schema.
NAMING = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


TS = DateTime(timezone=True)

ROLES = ("student", "teacher", "guardian", "school_admin", "platform_admin")
CONSENT_STATES = ("pending", "granted", "withdrawn")
PURPOSES = ("tutoring", "assessment_processing", "learning_analytics")
UPLOAD_TYPES = (
    "application/pdf",
    "image/png",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
MAX_UPLOAD_BYTES = 15 * 1024 * 1024 - 1  # under 15 MB (DESIGN_DECISIONS 1.29 C15)

# Readable ids (1.29 C1): one sequence per prefix; app.repositories.ids.next_id formats them.
ID_PREFIXES = ("STU", "TCH", "GRD", "ADM", "PLT", "SCH", "CLS", "SUBJ", "ASM",
               "SUB", "LIR", "CON", "AI", "LSN", "FIL", "MSG")
ID_SEQUENCES = [Sequence(f"{p.lower()}_id_seq", metadata=Base.metadata) for p in ID_PREFIXES]


def one_of(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{v}'" for v in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


def id_format(pattern: str) -> CheckConstraint:
    return CheckConstraint(f"id ~ '{pattern}'", name="id_format")


def prefixed_id(prefix: str) -> CheckConstraint:
    return id_format(f"^{prefix}-[0-9]{{3,}}$")


# ---------------------------------------------------------------- accounts


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        id_format("^(STU|TCH|GRD|ADM|PLT)-[0-9]{3,}$"),
        one_of("role", ROLES, "role"),
        one_of("status", ("active", "disabled", "erased"), "status"),
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    created_at: Mapped[datetime] = mapped_column(TS)
    # Containment (Level 2 I): exports blocked until a person lifts it.
    exports_restricted: Mapped[bool] = mapped_column(server_default="false")


class Student(Base):
    __tablename__ = "students"
    __table_args__ = (
        ForeignKeyConstraint(["class_id", "school_id"], ["classes.id", "classes.school_id"]),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"))
    class_id: Mapped[str] = mapped_column(Text)
    display_name: Mapped[str] = mapped_column(Text)
    age_band: Mapped[str] = mapped_column(Text)


class Teacher(Base):
    __tablename__ = "teachers"
    __table_args__ = (UniqueConstraint("user_id", "school_id"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"))
    display_name: Mapped[str] = mapped_column(Text)


class Guardian(Base):
    __tablename__ = "guardians"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    display_name: Mapped[str] = mapped_column(Text)


class SchoolAdmin(Base):
    __tablename__ = "school_admins"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"))


class PlatformAdmin(Base):
    __tablename__ = "platform_admins"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)


# ----------------------------------------------------------------- schools


class School(Base):
    __tablename__ = "schools"
    __table_args__ = (prefixed_id("SCH"),)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    tenant_code: Mapped[str] = mapped_column(Text, unique=True)


class SchoolClass(Base):
    __tablename__ = "classes"
    __table_args__ = (
        prefixed_id("CLS"),
        CheckConstraint("grade BETWEEN 1 AND 12", name="grade"),
        UniqueConstraint("school_id", "grade", "section"),
        UniqueConstraint("id", "school_id"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"))
    grade: Mapped[int] = mapped_column(Integer)
    section: Mapped[str] = mapped_column(Text)


class Subject(Base):
    __tablename__ = "subjects"
    __table_args__ = (prefixed_id("SUBJ"),)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


# ------------------------------------------------------------------- links


class TeacherClass(Base):
    __tablename__ = "teacher_classes"
    __table_args__ = (
        ForeignKeyConstraint(["teacher_id", "school_id"], ["teachers.user_id", "teachers.school_id"]),
        ForeignKeyConstraint(["class_id", "school_id"], ["classes.id", "classes.school_id"]),
    )
    teacher_id: Mapped[str] = mapped_column(Text, primary_key=True)
    class_id: Mapped[str] = mapped_column(Text, primary_key=True)
    school_id: Mapped[str] = mapped_column(Text)


class GuardianStudent(Base):
    __tablename__ = "guardian_students"
    __table_args__ = (
        CheckConstraint("verified_by IS NULL OR verified_at IS NOT NULL", name="verifier_needs_time"),
    )
    guardian_id: Mapped[str] = mapped_column(ForeignKey("guardians.user_id"), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.user_id"), primary_key=True)
    claimed_at: Mapped[datetime] = mapped_column(TS)
    verified_at: Mapped[datetime | None] = mapped_column(TS)
    verified_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


# ----------------------------------------------------------------- consent


class Consent(Base):
    __tablename__ = "consents"
    __table_args__ = (
        prefixed_id("CON"),
        *(one_of(p, CONSENT_STATES, p) for p in PURPOSES),
        UniqueConstraint("student_id", "guardian_id"),
        ForeignKeyConstraint(
            ["guardian_id", "student_id"],
            ["guardian_students.guardian_id", "guardian_students.student_id"],
        ),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    student_id: Mapped[str] = mapped_column(Text)
    guardian_id: Mapped[str] = mapped_column(Text)
    tutoring: Mapped[str] = mapped_column(Text)
    assessment_processing: Mapped[str] = mapped_column(Text)
    learning_analytics: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(TS)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


# ------------------------------------------------------------- assessments


class Assessment(Base):
    __tablename__ = "assessments"
    __table_args__ = (
        prefixed_id("ASM"),
        CheckConstraint("max_score > 0", name="max_score"),
        ForeignKeyConstraint(["class_id", "school_id"], ["classes.id", "classes.school_id"]),
        UniqueConstraint("id", "school_id"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    school_id: Mapped[str] = mapped_column(Text)
    class_id: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[str] = mapped_column(ForeignKey("subjects.id"))
    title: Mapped[str] = mapped_column(Text)
    max_score: Mapped[int] = mapped_column(Integer)
    published_at: Mapped[datetime] = mapped_column(TS)


class AssessmentItem(Base):
    __tablename__ = "assessment_items"
    __table_args__ = (
        id_format("^ASM-[0-9]{3,}-Q[0-9]+$"),
        CheckConstraint("position > 0", name="position"),
        CheckConstraint("points > 0", name="points"),
        UniqueConstraint("assessment_id", "position"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    assessment_id: Mapped[str] = mapped_column(ForeignKey("assessments.id"))
    position: Mapped[int] = mapped_column(Integer)
    prompt: Mapped[str] = mapped_column(Text)
    points: Mapped[int] = mapped_column(Integer)


class AssessmentItemAnswerKey(Base):
    """Read only by the marking code (DESIGN_DECISIONS 1.18)."""

    __tablename__ = "assessment_item_answer_keys"
    item_id: Mapped[str] = mapped_column(ForeignKey("assessment_items.id"), primary_key=True)
    answer_key: Mapped[str] = mapped_column(Text)


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        prefixed_id("SUB"),
        CheckConstraint("attempt_no BETWEEN 1 AND 2", name="attempt_no"),
        CheckConstraint("official_score BETWEEN 0 AND 100", name="official_score"),
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint("char_length(logical_request_id) BETWEEN 1 AND 100", name="logical_request_id"),
        UniqueConstraint("student_id", "assessment_id", "attempt_no"),
        UniqueConstraint("student_id", "logical_request_id"),
        ForeignKeyConstraint(["assessment_id", "school_id"], ["assessments.id", "assessments.school_id"]),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    school_id: Mapped[str] = mapped_column(Text)
    assessment_id: Mapped[str] = mapped_column(Text)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.user_id"))
    attempt_no: Mapped[int] = mapped_column(Integer)
    logical_request_id: Mapped[str] = mapped_column(Text)
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB)
    official_score: Mapped[int] = mapped_column(Integer)
    submitted_at: Mapped[datetime] = mapped_column(TS)
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    last_updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(TS)


class LearningReport(Base):
    __tablename__ = "learning_reports"
    __table_args__ = (
        prefixed_id("LIR"),
        CheckConstraint("academic_year ~ '^[0-9]{4}-[0-9]{2}$'", name="academic_year"),
        CheckConstraint("version >= 1", name="version"),
        UniqueConstraint("student_id", "academic_year"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.user_id"))
    academic_year: Mapped[str] = mapped_column(Text)
    mean_score: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    summary: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    computed_at: Mapped[datetime] = mapped_column(TS)
    is_stale: Mapped[bool] = mapped_column(server_default="false")
    stale_since: Mapped[datetime | None] = mapped_column(TS)


# ---------------------------------------------------------------- learning


class AiInteraction(Base):
    __tablename__ = "ai_interactions"
    __table_args__ = (
        prefixed_id("AI"),
        one_of("mode", ("learn", "challenge", "research"), "mode"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"))
    student_id: Mapped[str] = mapped_column(ForeignKey("students.user_id"))
    conversation_id: Mapped[str] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text)
    student_message: Mapped[str] = mapped_column(Text)
    tutor_message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS)


class Lesson(Base):
    __tablename__ = "lessons"
    __table_args__ = (
        prefixed_id("LSN"),
        ForeignKeyConstraint(["class_id", "school_id"], ["classes.id", "classes.school_id"]),
        UniqueConstraint("id", "school_id"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    school_id: Mapped[str] = mapped_column(Text)
    class_id: Mapped[str] = mapped_column(Text)
    author_id: Mapped[str] = mapped_column(ForeignKey("teachers.user_id"))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)  # untrusted: always shown as plain text
    created_at: Mapped[datetime] = mapped_column(TS)


class LessonFile(Base):
    __tablename__ = "lesson_files"
    __table_args__ = (
        prefixed_id("FIL"),
        one_of("content_type", UPLOAD_TYPES, "content_type"),
        CheckConstraint(f"size_bytes BETWEEN 1 AND {MAX_UPLOAD_BYTES}", name="size_bytes"),
        ForeignKeyConstraint(["lesson_id", "school_id"], ["lessons.id", "lessons.school_id"]),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    lesson_id: Mapped[str] = mapped_column(Text)
    school_id: Mapped[str] = mapped_column(Text)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    original_name: Mapped[str] = mapped_column(Text)  # display only, never a path
    stored_name: Mapped[str] = mapped_column(Text, unique=True)
    content_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TS)


# ------------------------------------------------- messaging (Level 2 G)


class Message(Base):
    """Adult-child messages between verified pairs only (5.2); visible to the
    student's school admin."""

    __tablename__ = "messages"
    __table_args__ = (
        prefixed_id("MSG"),
        CheckConstraint("char_length(body) BETWEEN 1 AND 2000", name="body"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"))
    student_id: Mapped[str] = mapped_column(ForeignKey("students.user_id"))  # the child involved
    sender_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    recipient_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Text)  # untrusted text, shown as text
    created_at: Mapped[datetime] = mapped_column(TS)


class SafeguardingEvent(Base):
    """A blocked or worrying adult-child contact, for a human to review.
    Minimal evidence: who, which child, when, what kind — never the message."""

    __tablename__ = "safeguarding_events"
    __table_args__ = (
        one_of("kind", ("blocked_contact",), "kind"),
        one_of("status", ("open", "reviewed", "escalated"), "status"),
        Index(None, "school_id", "status"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(TS)
    kind: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    student_id: Mapped[str] = mapped_column(ForeignKey("students.user_id"))
    school_id: Mapped[str] = mapped_column(ForeignKey("schools.id"))
    status: Mapped[str] = mapped_column(Text, server_default="open")
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(TS)
    notes: Mapped[str | None] = mapped_column(Text)


# ------------------------------------------- detection (Level 2 I)


class Incident(Base):
    """A detected pattern of security events about one account (5.3)."""

    __tablename__ = "incidents"
    __table_args__ = (
        one_of("severity", ("low", "medium", "high"), "severity"),
        one_of("status", ("open", "contained", "closed"), "status"),
        Index(None, "subject_user_id", "status"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    opened_at: Mapped[datetime] = mapped_column(TS)
    subject_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    school_id: Mapped[str | None] = mapped_column(ForeignKey("schools.id"))
    rules: Mapped[list[str]] = mapped_column(JSONB)          # which detection rules fired
    severity: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="open")
    summary: Mapped[str] = mapped_column(Text)               # neutral wording, ids only
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB)  # counts and event ids, no content
    actions: Mapped[list[str]] = mapped_column(JSONB)        # containment actions taken
    closed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(TS)
    resolution: Mapped[str | None] = mapped_column(Text)


# -------------------------------------------------------------- operations


class AuthSession(Base):
    """A login session. Only the SHA-256 of the token is stored (1.29 C16)."""

    __tablename__ = "sessions"
    __table_args__ = (Index(None, "user_id"),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(TS)
    last_seen_at: Mapped[datetime] = mapped_column(TS)
    expires_at: Mapped[datetime] = mapped_column(TS)
    revoked_at: Mapped[datetime | None] = mapped_column(TS)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        one_of("kind", ("recompute_report", "deletion_notice", "delete_purpose_data"), "kind"),
        one_of("purpose", PURPOSES, "purpose"),
        one_of("status", ("pending", "running", "done", "cancelled", "failed"), "status"),
        # At most one pending job per student / kind / purpose / year (C17).
        Index(
            "uq_jobs_one_pending",
            "student_id", "kind", "purpose", "academic_year",
            unique=True,
            postgresql_where=text("status = 'pending'"),
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_jobs_due", "run_after", postgresql_where=text("status = 'pending'")),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    student_id: Mapped[str] = mapped_column(ForeignKey("students.user_id"))
    academic_year: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    purpose: Mapped[str] = mapped_column(Text)  # the consent this job needs
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    run_after: Mapped[datetime] = mapped_column(TS)
    created_at: Mapped[datetime] = mapped_column(TS)
    updated_at: Mapped[datetime] = mapped_column(TS)


class Notification(Base):
    """A simulated email: template + ids only, no message body (C18)."""

    __tablename__ = "notifications"
    __table_args__ = (one_of("template", ("login_cooldown", "deletion_notice", "break_glass_access", "erasure_request",
                            "safeguarding_alert", "incident_opened"), "template"),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    recipient_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    template: Mapped[str] = mapped_column(Text)
    subject_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(TS)


# -------------------------------------------- logs (append-only, grants.sql)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index(None, "target_type", "target_id"),)
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(TS)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))  # empty = system
    action: Mapped[str] = mapped_column(Text)
    target_type: Mapped[str] = mapped_column(Text)
    target_id: Mapped[str] = mapped_column(Text)
    school_id: Mapped[str | None] = mapped_column(ForeignKey("schools.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Tamper evidence (DESIGN_DECISIONS 5.1): HMAC of the previous entry's
    # hash + this entry, with a key that never enters the database.
    prev_hash: Mapped[str] = mapped_column(Text)
    entry_hash: Mapped[str] = mapped_column(Text)


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        one_of("source", ("live", "seed_observation"), "source"),
        one_of("category", ("authentication", "authorisation", "integrity", "abuse", "privacy"), "category"),
        Index(None, "event_type", "identifier_hash", "observed_at"),
        Index(None, "event_type", "ip_address", "observed_at"),
    )
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(TS)
    category: Mapped[str] = mapped_column(Text)
    event_type: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    actor_ref: Mapped[str | None] = mapped_column(Text)
    identifier_hash: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(INET)
    school_id: Mapped[str | None] = mapped_column(ForeignKey("schools.id"))
    target_ref: Mapped[str | None] = mapped_column(Text)
    correlation_id: Mapped[str | None] = mapped_column(Text)
    observed_count: Mapped[int] = mapped_column(Integer, server_default="1")

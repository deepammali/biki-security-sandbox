"""Request and response shapes.

Requests extend StrictRequest: an unknown field (e.g. "role", "school_id",
"official_score") is rejected with 422, never silently ignored (feature 11).

Responses list exactly the fields a caller may see (feature 10). Emails,
age bands, answer keys and password hashes appear in no response model, so
they cannot leak by accident; answers appear only in SubmissionDetail, which
guardians cannot reach (P2).
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------------------------------------------- auth

class LoginRequest(StrictRequest):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class Identity(ResponseModel):
    id: str
    role: str


# ------------------------------------------------------------- accounts

# Sandbox rule: only synthetic example.invalid addresses (no real people).
SandboxEmail = Annotated[str, Field(max_length=254, pattern=r"^[A-Za-z0-9._%+-]+@example\.invalid$")]
DisplayName = Annotated[str, Field(min_length=1, max_length=100)]


class CreateStudentRequest(StrictRequest):
    email: SandboxEmail
    display_name: DisplayName
    class_id: str = Field(pattern=r"^CLS-[0-9]{3,}$")
    age_band: str = Field(pattern=r"^[0-9]{1,2}[–-][0-9]{1,2}$")


class CreateTeacherRequest(StrictRequest):
    email: SandboxEmail
    display_name: DisplayName


class CreateSchoolAdminRequest(StrictRequest):
    email: SandboxEmail
    school_id: str = Field(pattern=r"^SCH-[0-9]{3,}$")


class AssignClassRequest(StrictRequest):
    class_id: str = Field(pattern=r"^CLS-[0-9]{3,}$")


class DisableRequest(StrictRequest):
    reason: str = Field(min_length=5, max_length=500)


class ChangeRoleRequest(StrictRequest):
    """Staff roles only (3.9). A display name is needed when becoming a teacher."""
    role: Literal["teacher", "school_admin"]
    reason: str = Field(min_length=5, max_length=500)
    display_name: DisplayName | None = None

    @model_validator(mode="after")
    def teacher_needs_name(self):
        if self.role == "teacher" and not self.display_name:
            raise ValueError("display_name is required when the new role is teacher")
        return self


class BreakGlassRequest(StrictRequest):
    student_id: str = Field(pattern=r"^STU-[0-9]{3,}$")
    justification: str = Field(min_length=20, max_length=500)
    incident_ref: str = Field(pattern=r"^[A-Z]{2,10}-[0-9]{1,6}$")


class BreakGlassGrant(ResponseModel):
    student_id: str
    expires_at: datetime


class NewAccountResponse(ResponseModel):
    id: str
    role: str
    temporary_password: str  # shown once; hand it to the user out of band


# -------------------------------------------------------------- records

class StudentSummary(ResponseModel):
    id: str = Field(validation_alias="user_id")
    display_name: str
    school_id: str
    class_id: str


class ResultItem(ResponseModel):
    """Official score of one attempt — no answers."""
    id: str
    assessment_id: str
    attempt_no: int
    official_score: int
    submitted_at: datetime
    version: int


class SubmissionDetail(ResultItem):
    """Adds the student's answers (not the answer keys)."""
    answers: dict[str, str]


class Report(ResponseModel):
    id: str
    student_id: str
    academic_year: str
    mean_score: float
    summary: str
    version: int
    computed_at: datetime
    is_stale: bool
    stale_since: datetime | None


# ------------------------------------------------------ guardians, consent

StudentRef = Annotated[str, Field(pattern=r"^STU-[0-9]{3,}$")]
GuardianRef = Annotated[str, Field(pattern=r"^GRD-[0-9]{3,}$")]
ConsentChoice = Literal["granted", "withdrawn"]  # a guardian cannot set "pending"


class ClaimLinkRequest(StrictRequest):
    student_id: StudentRef


class LinkRequest(StrictRequest):
    guardian_id: GuardianRef
    student_id: StudentRef


class PendingClaim(ResponseModel):
    guardian_id: str
    student_id: str
    claimed_at: datetime


class ConsentUpdate(StrictRequest):
    """All three purposes, stated explicitly every time (unbundled consent)."""
    tutoring: ConsentChoice
    assessment_processing: ConsentChoice
    learning_analytics: ConsentChoice


class ConsentStates(ResponseModel):
    tutoring: str
    assessment_processing: str
    learning_analytics: str


class GuardianConsent(ConsentStates):
    guardian_id: str
    updated_at: datetime


class ConsentResponse(ResponseModel):
    student_id: str
    effective: ConsentStates
    by_guardian: list[GuardianConsent] | None = None  # omitted for students and teachers


# ------------------------------------------------------------ assessments

class AssessmentSummary(ResponseModel):
    id: str
    title: str
    subject_id: str
    class_id: str
    max_score: int
    published_at: datetime


class AssessmentItemOut(ResponseModel):
    """A question for display: no answer key field exists here (1.18)."""
    id: str
    position: int
    prompt: str
    points: int


class AssessmentDetailOut(AssessmentSummary):
    items: list[AssessmentItemOut]


# ------------------------------------------------------------ submissions

AnswerChoice = Annotated[str, Field(pattern=r"^[A-Z]$")]


class SubmitRequest(StrictRequest):
    """No score field exists: marks are computed on the server (INC-003)."""
    logical_request_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$")
    answers: dict[Annotated[str, Field(max_length=40)], AnswerChoice] = Field(min_length=1, max_length=50)


class SubmitResponse(ResponseModel):
    outcome: Literal["created", "already_stored"]
    submission: ResultItem


class CorrectionRequest(StrictRequest):
    official_score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=10, max_length=500)
    expected_version: int = Field(ge=1)  # the version the teacher saw


class ChildSummaryOut(ResponseModel):
    """Approved summary for a guardian: no answers, no AI conversations."""
    student: StudentSummary
    reports: list[Report]
    results: list[ResultItem]
    consent: ConsentStates


# ---------------------------------------------------------------- exports

class ClassExportRequest(StrictRequest):
    """Fields are checked by the service so that asking for unnecessary ones
    (email, age band, answers…) is refused and recorded, not just ignored."""
    class_id: str = Field(pattern=r"^CLS-[0-9]{3,}$")
    fields: list[Annotated[str, Field(max_length=40)]] = Field(min_length=1, max_length=20)


# ---------------------------------------------------------------- erasure

class ErasureRequest(StrictRequest):
    reason: str = Field(min_length=5, max_length=500)


# ---------------------------------------------------------------- lessons

class CreateLessonRequest(StrictRequest):
    class_id: str = Field(pattern=r"^CLS-[0-9]{3,}$")
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20000)  # untrusted text, stored as written


class LessonOut(ResponseModel):
    """`body` is plain text: clients must display it as text, never as HTML."""
    id: str
    class_id: str
    author_id: str
    title: str
    body: str
    created_at: datetime


class LessonFileOut(ResponseModel):
    id: str
    lesson_id: str
    original_name: str
    content_type: str
    size_bytes: int
    created_at: datetime


# ------------------------------------------------------------------ tutor

class TutorRequest(StrictRequest):
    message: str = Field(min_length=1, max_length=1000)
    mode: Literal["learn", "challenge", "research"] = "learn"
    conversation_id: str | None = Field(default=None, pattern=r"^CONV-[A-Za-z0-9]{1,40}$")


class AiInteractionOut(ResponseModel):
    id: str
    conversation_id: str
    mode: str
    student_message: str
    tutor_message: str
    created_at: datetime


# ------------------------------------------------------------------ audit

class AuditEntryOut(ResponseModel):
    id: int
    occurred_at: datetime
    actor_id: str | None
    action: str
    target_type: str
    target_id: str
    reason: str | None
    before: dict | None
    after: dict | None
    entry_hash: str


class AuditVerificationOut(ResponseModel):
    ok: bool
    entries: int
    head_id: int | None
    problems: list[dict]


# ------------------------------------------------- messaging, safeguarding

class SendMessageRequest(StrictRequest):
    recipient_id: str = Field(pattern=r"^(STU|TCH|GRD|ADM|PLT)-[0-9]{3,}$")
    body: str = Field(min_length=1, max_length=2000)


class MessageOut(ResponseModel):
    """`body` is untrusted text: shown as text, never as HTML."""
    id: str
    student_id: str
    sender_id: str
    recipient_id: str
    body: str
    created_at: datetime


class SafeguardingEventOut(ResponseModel):
    id: int
    occurred_at: datetime
    kind: str
    actor_id: str
    student_id: str
    school_id: str
    status: str
    reviewed_by: str | None
    notes: str | None


class ReviewRequest(StrictRequest):
    outcome: Literal["reviewed", "escalated"]
    notes: str = Field(min_length=5, max_length=1000)


# -------------------------------------------------------------- incidents

class IncidentOut(ResponseModel):
    id: int
    opened_at: datetime
    subject_user_id: str
    school_id: str | None
    rules: list[str]
    severity: str
    status: str
    summary: str
    evidence: dict
    actions: list[str]
    closed_by: str | None
    resolution: str | None


class TimelineEntry(BaseModel):
    at: datetime
    kind: str
    description: str


class IncidentDetailOut(BaseModel):
    incident: IncidentOut
    timeline: list[TimelineEntry]


class CloseIncidentRequest(StrictRequest):
    resolution: str = Field(min_length=5, max_length=1000)
    lift_restrictions: bool = False

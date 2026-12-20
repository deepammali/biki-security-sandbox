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

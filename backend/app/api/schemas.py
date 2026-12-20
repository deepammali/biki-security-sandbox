"""Request and response shapes.

Requests extend StrictRequest: an unknown field (e.g. "role", "school_id",
"official_score") is rejected with 422, never silently ignored (feature 11).

Responses list exactly the fields a caller may see (feature 10). Emails,
age bands, answer keys and password hashes appear in no response model, so
they cannot leak by accident; answers appear only in SubmissionDetail, which
guardians cannot reach (P2).
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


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

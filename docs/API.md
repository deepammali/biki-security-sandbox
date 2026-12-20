# API reference

Generated from the FastAPI OpenAPI schema by `app/tools/api_docs.py`; the live, interactive
version is at `http://localhost:8000/docs` (`/openapi.json`). Through the frontend the same
routes are reached at `/api/...` (same-origin proxy).

## Conventions

- **Session:** `POST /auth/login` sets an HttpOnly, Secure, SameSite=Strict cookie; the token
  is stored only as a SHA-256 hash on the server.
- **CSRF:** every `POST`/`PUT` needs the header `X-BIKI-CSRF: 1`.
- **Bodies:** JSON, unknown fields refused (422), size-limited (413); errors never echo input.
- **Caching:** every API response is `Cache-Control: no-store`.
- **Status codes:** 400 bad input · 401 not signed in · 403 role may never do this ·
  404 missing *or not yours* · 409 conflict (stale version, retry-key misuse) · 413 too large ·
  422 validation · 429 rate limited / cooling down · 500 opaque error with an id.

Authorisation is decided on the server for every call (`services/policy.py`,
[PERMISSIONS.md](PERMISSIONS.md)); the client never chooses its role or school.
A record the caller may not see answers **404** (the same as a missing one) and
is recorded as an `access_denied` security event; an action the role may never
take answers **403**.

## Endpoints

### admin

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/admin/audit-logs` | Incident reconstruction: every audit entry about one record (H). | — | 200 list of `AuditEntryOut` |
| GET | `/admin/audit/verify` | Platform admin: check the HMAC chain and the external checkpoint (INC-009). | — | 200 `AuditVerificationOut` |
| POST | `/admin/break-glass` | Platform admin only: 30 minutes of read-only access to one student's | `BreakGlassRequest` | 201 `BreakGlassGrant` |
| POST | `/admin/school-admins` | Create School Admin | `CreateSchoolAdminRequest` | 201 `NewAccountResponse` |
| POST | `/admin/students` | Create Student | `CreateStudentRequest` | 201 `NewAccountResponse` |
| POST | `/admin/teachers` | Create Teacher | `CreateTeacherRequest` | 201 `NewAccountResponse` |
| POST | `/admin/teachers/{teacher_id}/classes` | Assign Class | `AssignClassRequest` | 204  |
| POST | `/admin/users/{user_id}/disable` | Disable User | `DisableRequest` | 204  |
| POST | `/admin/users/{user_id}/role` | Platform admin only: switch an account between teacher and school admin. | `ChangeRoleRequest` | 204  |

### assessments

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/assessments` | List Assessments | — | 200 list of `AssessmentSummary` |
| GET | `/assessments/{assessment_id}` | Get Assessment | — | 200 `AssessmentDetailOut` |
| GET | `/assessments/{assessment_id}/answer-keys` | Teachers of the class only. | — | 200 `object` |
| POST | `/assessments/{assessment_id}/submissions` | Explicit outcomes for the offline queue (feature 27): 201 created, | `SubmitRequest` | 201 `SubmitResponse` |

### auth

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| POST | `/auth/login` | Login | `LoginRequest` | 200 `Identity` |
| POST | `/auth/logout` | Logout | — | 204  |
| POST | `/auth/logout-all` | Sign out everywhere: ends this user's sessions on every device. | — | 204  |
| GET | `/auth/me` | The frontend learns the role from the server, never stores it. | — | 200 `Identity` |

### exports

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| POST | `/exports/class` | Teacher of the class: student id, display name, official scores — nothing more. | `ClassExportRequest` | 200  |
| GET | `/exports/students/{student_id}/official-record` | School admin: the official academic record, downloaded as a file and | — | 200  |

### guardians and consent

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/admin/guardian-links/pending` | Pending Links | — | 200 list of `PendingClaim` |
| POST | `/admin/guardian-links/reject` | Reject Link | `LinkRequest` | 204  |
| POST | `/admin/guardian-links/verify` | Verify Link | `LinkRequest` | 204  |
| POST | `/admin/students/{student_id}/erase` | School admin, after exporting the official record (1.17b). | `ErasureRequest` | 200  |
| POST | `/guardian/links` | A guardian claims a child. Always 202: the answer never reveals whether | `ClaimLinkRequest` | 202  |
| GET | `/guardian/summary` | Feature 17: one approved summary per verified child. | — | 200 list of `ChildSummaryOut` |
| GET | `/students/{student_id}/consent` | Get Consent | — | 200 `ConsentResponse` |
| PUT | `/students/{student_id}/consent` | A verified guardian states all three purposes (granted or withdrawn). | `ConsentUpdate` | 200 `ConsentResponse` |
| POST | `/students/{student_id}/erasure-request` | P8: a verified guardian asks the school to erase their child's data. | `ErasureRequest` | 202  |

### incidents

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/admin/incidents` | Platform admin: all; school admin: their school's (read only). | — | 200 list of `IncidentOut` |
| GET | `/admin/incidents/{incident_id}` | The incident plus a reconstructed timeline of the account's events. | — | 200 `IncidentDetailOut` |
| POST | `/admin/incidents/{incident_id}/close` | Platform admin: close after review; optionally lift the export restriction. | `CloseIncidentRequest` | 200 `IncidentOut` |

### lessons

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/classes/{class_id}/lessons` | List Lessons | — | 200 list of `LessonOut` |
| GET | `/files/{file_id}` | Always a download (Content-Disposition: attachment) with nosniff, so the | — | 200  |
| POST | `/lessons` | Create Lesson | `CreateLessonRequest` | 201 `LessonOut` |
| GET | `/lessons/{lesson_id}` | Get Lesson | — | 200 `LessonOut` |
| GET | `/lessons/{lesson_id}/files` | List Files | — | 200 list of `LessonFileOut` |
| POST | `/lessons/{lesson_id}/files` | Teachers of the class. PDF, PNG, DOCX, PPTX, XLSX under 15 MB, checked by content. | `Body_upload_file_lessons__lesson_id__files_post` | 201 `LessonFileOut` |

### messaging

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/admin/messages` | School admin: every message involving one of their students. | — | 200 list of `MessageOut` |
| GET | `/admin/safeguarding` | Safeguarding | — | 200 list of `SafeguardingEventOut` |
| POST | `/admin/safeguarding/{event_id}/review` | A person decides; nothing punitive happens automatically. | `ReviewRequest` | 200 `SafeguardingEventOut` |
| GET | `/messages` | My Messages | — | 200 list of `MessageOut` |
| POST | `/messages` | Verified pairs only; any other adult → child attempt is blocked (404) | `SendMessageRequest` | 201 `MessageOut` |

### records

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/reports/{report_id}` | Get Report | — | 200 `Report` |
| GET | `/students` | Only the students the caller may see (own / class / children / school). | — | 200 list of `StudentSummary` |
| GET | `/students/{student_id}` | Get Student | — | 200 `StudentSummary` |
| GET | `/students/{student_id}/reports` | List Reports | — | 200 list of `Report` |
| GET | `/students/{student_id}/results` | List Results | — | 200 list of `ResultItem` |
| GET | `/submissions/{submission_id}` | Get Submission | — | 200 `SubmissionDetail` |
| POST | `/submissions/{submission_id}/corrections` | Feature 24: a teacher of the class corrects an official score, with a | `CorrectionRequest` | 200 `ResultItem` |

### tutor

| Method | Path | What it does | Body | Success response |
|---|---|---|---|---|
| GET | `/students/{student_id}/ai-interactions` | Ai History | — | 200 list of `AiInteractionOut` |
| POST | `/tutor` | Students only; needs tutoring consent; 5 per minute, 100 per day. | `TutorRequest` | 201 `AiInteractionOut` |

## Schemas

Field-level definitions of every request and response model:

<details><summary>OpenAPI components (JSON)</summary>

```json
{
 "schemas": {
  "AiInteractionOut": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "conversation_id": {
     "type": "string",
     "title": "Conversation Id"
    },
    "mode": {
     "type": "string",
     "title": "Mode"
    },
    "student_message": {
     "type": "string",
     "title": "Student Message"
    },
    "tutor_message": {
     "type": "string",
     "title": "Tutor Message"
    },
    "created_at": {
     "type": "string",
     "format": "date-time",
     "title": "Created At"
    }
   },
   "type": "object",
   "required": [
    "id",
    "conversation_id",
    "mode",
    "student_message",
    "tutor_message",
    "created_at"
   ],
   "title": "AiInteractionOut"
  },
  "AssessmentDetailOut": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "title": {
     "type": "string",
     "title": "Title"
    },
    "subject_id": {
     "type": "string",
     "title": "Subject Id"
    },
    "class_id": {
     "type": "string",
     "title": "Class Id"
    },
    "max_score": {
     "type": "integer",
     "title": "Max Score"
    },
    "published_at": {
     "type": "string",
     "format": "date-time",
     "title": "Published At"
    },
    "items": {
     "items": {
      "$ref": "#/components/schemas/AssessmentItemOut"
     },
     "type": "array",
     "title": "Items"
    }
   },
   "type": "object",
   "required": [
    "id",
    "title",
    "subject_id",
    "class_id",
    "max_score",
    "published_at",
    "items"
   ],
   "title": "AssessmentDetailOut"
  },
  "AssessmentItemOut": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "position": {
     "type": "integer",
     "title": "Position"
    },
    "prompt": {
     "type": "string",
     "title": "Prompt"
    },
    "points": {
     "type": "integer",
     "title": "Points"
    }
   },
   "type": "object",
   "required": [
    "id",
    "position",
    "prompt",
    "points"
   ],
   "title": "AssessmentItemOut",
   "description": "A question for display: no answer key field exists here (1.18)."
  },
  "AssessmentSummary": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "title": {
     "type": "string",
     "title": "Title"
    },
    "subject_id": {
     "type": "string",
     "title": "Subject Id"
    },
    "class_id": {
     "type": "string",
     "title": "Class Id"
    },
    "max_score": {
     "type": "integer",
     "title": "Max Score"
    },
    "published_at": {
     "type": "string",
     "format": "date-time",
     "title": "Published At"
    }
   },
   "type": "object",
   "required": [
    "id",
    "title",
    "subject_id",
    "class_id",
    "max_score",
    "published_at"
   ],
   "title": "AssessmentSummary"
  },
  "AssignClassRequest": {
   "properties": {
    "class_id": {
     "type": "string",
     "pattern": "^CLS-[0-9]{3,}$",
     "title": "Class Id"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "class_id"
   ],
   "title": "AssignClassRequest"
  },
  "AuditEntryOut": {
   "properties": {
    "id": {
     "type": "integer",
     "title": "Id"
    },
    "occurred_at": {
     "type": "string",
     "format": "date-time",
     "title": "Occurred At"
    },
    "actor_id": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "title": "Actor Id"
    },
    "action": {
     "type": "string",
     "title": "Action"
    },
    "target_type": {
     "type": "string",
     "title": "Target Type"
    },
    "target_id": {
     "type": "string",
     "title": "Target Id"
    },
    "reason": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "title": "Reason"
    },
    "before": {
     "anyOf": [
      {
       "additionalProperties": true,
       "type": "object"
      },
      {
       "type": "null"
      }
     ],
     "title": "Before"
    },
    "after": {
     "anyOf": [
      {
       "additionalProperties": true,
       "type": "object"
      },
      {
       "type": "null"
      }
     ],
     "title": "After"
    },
    "entry_hash": {
     "type": "string",
     "title": "Entry Hash"
    }
   },
   "type": "object",
   "required": [
    "id",
    "occurred_at",
    "actor_id",
    "action",
    "target_type",
    "target_id",
    "reason",
    "before",
    "after",
    "entry_hash"
   ],
   "title": "AuditEntryOut"
  },
  "AuditVerificationOut": {
   "properties": {
    "ok": {
     "type": "boolean",
     "title": "Ok"
    },
    "entries": {
     "type": "integer",
     "title": "Entries"
    },
    "head_id": {
     "anyOf": [
      {
       "type": "integer"
      },
      {
       "type": "null"
      }
     ],
     "title": "Head Id"
    },
    "problems": {
     "items": {
      "additionalProperties": true,
      "type": "object"
     },
     "type": "array",
     "title": "Problems"
    }
   },
   "type": "object",
   "required": [
    "ok",
    "entries",
    "head_id",
    "problems"
   ],
   "title": "AuditVerificationOut"
  },
  "Body_upload_file_lessons__lesson_id__files_post": {
   "properties": {
    "file": {
     "type": "string",
     "format": "binary",
     "contentMediaType": "application/octet-stream",
     "title": "File"
    }
   },
   "type": "object",
   "required": [
    "file"
   ],
   "title": "Body_upload_file_lessons__lesson_id__files_post"
  },
  "BreakGlassGrant": {
   "properties": {
    "student_id": {
     "type": "string",
     "title": "Student Id"
    },
    "expires_at": {
     "type": "string",
     "format": "date-time",
     "title": "Expires At"
    }
   },
   "type": "object",
   "required": [
    "student_id",
    "expires_at"
   ],
   "title": "BreakGlassGrant"
  },
  "BreakGlassRequest": {
   "properties": {
    "student_id": {
     "type": "string",
     "pattern": "^STU-[0-9]{3,}$",
     "title": "Student Id"
    },
    "justification": {
     "type": "string",
     "maxLength": 500,
     "minLength": 20,
     "title": "Justification"
    },
    "incident_ref": {
     "type": "string",
     "pattern": "^[A-Z]{2,10}-[0-9]{1,6}$",
     "title": "Incident Ref"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "student_id",
    "justification",
    "incident_ref"
   ],
   "title": "BreakGlassRequest"
  },
  "ChangeRoleRequest": {
   "properties": {
    "role": {
     "type": "string",
     "enum": [
      "teacher",
      "school_admin"
     ],
     "title": "Role"
    },
    "reason": {
     "type": "string",
     "maxLength": 500,
     "minLength": 5,
     "title": "Reason"
    },
    "display_name": {
     "anyOf": [
      {
       "type": "string",
       "maxLength": 100,
       "minLength": 1
      },
      {
       "type": "null"
      }
     ],
     "title": "Display Name"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "role",
    "reason"
   ],
   "title": "ChangeRoleRequest",
   "description": "Staff roles only (3.9). A display name is needed when becoming a teacher."
  },
  "ChildSummaryOut": {
   "properties": {
    "student": {
     "$ref": "#/components/schemas/StudentSummary"
    },
    "reports": {
     "items": {
      "$ref": "#/components/schemas/Report"
     },
     "type": "array",
     "title": "Reports"
    },
    "results": {
     "items": {
      "$ref": "#/components/schemas/ResultItem"
     },
     "type": "array",
     "title": "Results"
    },
    "consent": {
     "$ref": "#/components/schemas/ConsentStates"
    }
   },
   "type": "object",
   "required": [
    "student",
    "reports",
    "results",
    "consent"
   ],
   "title": "ChildSummaryOut",
   "description": "Approved summary for a guardian: no answers, no AI conversations."
  },
  "ClaimLinkRequest": {
   "properties": {
    "student_id": {
     "type": "string",
     "pattern": "^STU-[0-9]{3,}$",
     "title": "Student Id"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "student_id"
   ],
   "title": "ClaimLinkRequest"
  },
  "ClassExportRequest": {
   "properties": {
    "class_id": {
     "type": "string",
     "pattern": "^CLS-[0-9]{3,}$",
     "title": "Class Id"
    },
    "fields": {
     "items": {
      "type": "string",
      "maxLength": 40
     },
     "type": "array",
     "maxItems": 20,
     "minItems": 1,
     "title": "Fields"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "class_id",
    "fields"
   ],
   "title": "ClassExportRequest",
   "description": "Fields are checked by the service so that asking for unnecessary ones\n(email, age band, answers\u2026) is refused and recorded, not just ignored."
  },
  "CloseIncidentRequest": {
   "properties": {
    "resolution": {
     "type": "string",
     "maxLength": 1000,
     "minLength": 5,
     "title": "Resolution"
    },
    "lift_restrictions": {
     "type": "boolean",
     "title": "Lift Restrictions",
     "default": false
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "resolution"
   ],
   "title": "CloseIncidentRequest"
  },
  "ConsentResponse": {
   "properties": {
    "student_id": {
     "type": "string",
     "title": "Student Id"
    },
    "effective": {
     "$ref": "#/components/schemas/ConsentStates"
    },
    "by_guardian": {
     "anyOf": [
      {
       "items": {
        "$ref": "#/components/schemas/GuardianConsent"
       },
       "type": "array"
      },
      {
       "type": "null"
      }
     ],
     "title": "By Guardian"
    }
   },
   "type": "object",
   "required": [
    "student_id",
    "effective"
   ],
   "title": "ConsentResponse"
  },
  "ConsentStates": {
   "properties": {
    "tutoring": {
     "type": "string",
     "title": "Tutoring"
    },
    "assessment_processing": {
     "type": "string",
     "title": "Assessment Processing"
    },
    "learning_analytics": {
     "type": "string",
     "title": "Learning Analytics"
    }
   },
   "type": "object",
   "required": [
    "tutoring",
    "assessment_processing",
    "learning_analytics"
   ],
   "title": "ConsentStates"
  },
  "ConsentUpdate": {
   "properties": {
    "tutoring": {
     "type": "string",
     "enum": [
      "granted",
      "withdrawn"
     ],
     "title": "Tutoring"
    },
    "assessment_processing": {
     "type": "string",
     "enum": [
      "granted",
      "withdrawn"
     ],
     "title": "Assessment Processing"
    },
    "learning_analytics": {
     "type": "string",
     "enum": [
      "granted",
      "withdrawn"
     ],
     "title": "Learning Analytics"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "tutoring",
    "assessment_processing",
    "learning_analytics"
   ],
   "title": "ConsentUpdate",
   "description": "All three purposes, stated explicitly every time (unbundled consent)."
  },
  "CorrectionRequest": {
   "properties": {
    "official_score": {
     "type": "integer",
     "maximum": 100.0,
     "minimum": 0.0,
     "title": "Official Score"
    },
    "reason": {
     "type": "string",
     "maxLength": 500,
     "minLength": 10,
     "title": "Reason"
    },
    "expected_version": {
     "type": "integer",
     "minimum": 1.0,
     "title": "Expected Version"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "official_score",
    "reason",
    "expected_version"
   ],
   "title": "CorrectionRequest"
  },
  "CreateLessonRequest": {
   "properties": {
    "class_id": {
     "type": "string",
     "pattern": "^CLS-[0-9]{3,}$",
     "title": "Class Id"
    },
    "title": {
     "type": "string",
     "maxLength": 200,
     "minLength": 1,
     "title": "Title"
    },
    "body": {
     "type": "string",
     "maxLength": 20000,
     "minLength": 1,
     "title": "Body"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "class_id",
    "title",
    "body"
   ],
   "title": "CreateLessonRequest"
  },
  "CreateSchoolAdminRequest": {
   "properties": {
    "email": {
     "type": "string",
     "maxLength": 254,
     "pattern": "^[A-Za-z0-9._%+-]+@example\\.invalid$",
     "title": "Email"
    },
    "school_id": {
     "type": "string",
     "pattern": "^SCH-[0-9]{3,}$",
     "title": "School Id"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "email",
    "school_id"
   ],
   "title": "CreateSchoolAdminRequest"
  },
  "CreateStudentRequest": {
   "properties": {
    "email": {
     "type": "string",
     "maxLength": 254,
     "pattern": "^[A-Za-z0-9._%+-]+@example\\.invalid$",
     "title": "Email"
    },
    "display_name": {
     "type": "string",
     "maxLength": 100,
     "minLength": 1,
     "title": "Display Name"
    },
    "class_id": {
     "type": "string",
     "pattern": "^CLS-[0-9]{3,}$",
     "title": "Class Id"
    },
    "age_band": {
     "type": "string",
     "pattern": "^[0-9]{1,2}[\u2013-][0-9]{1,2}$",
     "title": "Age Band"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "email",
    "display_name",
    "class_id",
    "age_band"
   ],
   "title": "CreateStudentRequest"
  },
  "CreateTeacherRequest": {
   "properties": {
    "email": {
     "type": "string",
     "maxLength": 254,
     "pattern": "^[A-Za-z0-9._%+-]+@example\\.invalid$",
     "title": "Email"
    },
    "display_name": {
     "type": "string",
     "maxLength": 100,
     "minLength": 1,
     "title": "Display Name"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "email",
    "display_name"
   ],
   "title": "CreateTeacherRequest"
  },
  "DisableRequest": {
   "properties": {
    "reason": {
     "type": "string",
     "maxLength": 500,
     "minLength": 5,
     "title": "Reason"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "reason"
   ],
   "title": "DisableRequest"
  },
  "ErasureRequest": {
   "properties": {
    "reason": {
     "type": "string",
     "maxLength": 500,
     "minLength": 5,
     "title": "Reason"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "reason"
   ],
   "title": "ErasureRequest"
  },
  "GuardianConsent": {
   "properties": {
    "tutoring": {
     "type": "string",
     "title": "Tutoring"
    },
    "assessment_processing": {
     "type": "string",
     "title": "Assessment Processing"
    },
    "learning_analytics": {
     "type": "string",
     "title": "Learning Analytics"
    },
    "guardian_id": {
     "type": "string",
     "title": "Guardian Id"
    },
    "updated_at": {
     "type": "string",
     "format": "date-time",
     "title": "Updated At"
    }
   },
   "type": "object",
   "required": [
    "tutoring",
    "assessment_processing",
    "learning_analytics",
    "guardian_id",
    "updated_at"
   ],
   "title": "GuardianConsent"
  },
  "HTTPValidationError": {
   "properties": {
    "detail": {
     "items": {
      "$ref": "#/components/schemas/ValidationError"
     },
     "type": "array",
     "title": "Detail"
    }
   },
   "type": "object",
   "title": "HTTPValidationError"
  },
  "Identity": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "role": {
     "type": "string",
     "title": "Role"
    }
   },
   "type": "object",
   "required": [
    "id",
    "role"
   ],
   "title": "Identity"
  },
  "IncidentDetailOut": {
   "properties": {
    "incident": {
     "$ref": "#/components/schemas/IncidentOut"
    },
    "timeline": {
     "items": {
      "$ref": "#/components/schemas/TimelineEntry"
     },
     "type": "array",
     "title": "Timeline"
    }
   },
   "type": "object",
   "required": [
    "incident",
    "timeline"
   ],
   "title": "IncidentDetailOut"
  },
  "IncidentOut": {
   "properties": {
    "id": {
     "type": "integer",
     "title": "Id"
    },
    "opened_at": {
     "type": "string",
     "format": "date-time",
     "title": "Opened At"
    },
    "subject_user_id": {
     "type": "string",
     "title": "Subject User Id"
    },
    "school_id": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "title": "School Id"
    },
    "rules": {
     "items": {
      "type": "string"
     },
     "type": "array",
     "title": "Rules"
    },
    "severity": {
     "type": "string",
     "title": "Severity"
    },
    "status": {
     "type": "string",
     "title": "Status"
    },
    "summary": {
     "type": "string",
     "title": "Summary"
    },
    "evidence": {
     "additionalProperties": true,
     "type": "object",
     "title": "Evidence"
    },
    "actions": {
     "items": {
      "type": "string"
     },
     "type": "array",
     "title": "Actions"
    },
    "closed_by": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "title": "Closed By"
    },
    "resolution": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "title": "Resolution"
    }
   },
   "type": "object",
   "required": [
    "id",
    "opened_at",
    "subject_user_id",
    "school_id",
    "rules",
    "severity",
    "status",
    "summary",
    "evidence",
    "actions",
    "closed_by",
    "resolution"
   ],
   "title": "IncidentOut"
  },
  "LessonFileOut": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "lesson_id": {
     "type": "string",
     "title": "Lesson Id"
    },
    "original_name": {
     "type": "string",
     "title": "Original Name"
    },
    "content_type": {
     "type": "string",
     "title": "Content Type"
    },
    "size_bytes": {
     "type": "integer",
     "title": "Size Bytes"
    },
    "created_at": {
     "type": "string",
     "format": "date-time",
     "title": "Created At"
    }
   },
   "type": "object",
   "required": [
    "id",
    "lesson_id",
    "original_name",
    "content_type",
    "size_bytes",
    "created_at"
   ],
   "title": "LessonFileOut"
  },
  "LessonOut": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "class_id": {
     "type": "string",
     "title": "Class Id"
    },
    "author_id": {
     "type": "string",
     "title": "Author Id"
    },
    "title": {
     "type": "string",
     "title": "Title"
    },
    "body": {
     "type": "string",
     "title": "Body"
    },
    "created_at": {
     "type": "string",
     "format": "date-time",
     "title": "Created At"
    }
   },
   "type": "object",
   "required": [
    "id",
    "class_id",
    "author_id",
    "title",
    "body",
    "created_at"
   ],
   "title": "LessonOut",
   "description": "`body` is plain text: clients must display it as text, never as HTML."
  },
  "LinkRequest": {
   "properties": {
    "guardian_id": {
     "type": "string",
     "pattern": "^GRD-[0-9]{3,}$",
     "title": "Guardian Id"
    },
    "student_id": {
     "type": "string",
     "pattern": "^STU-[0-9]{3,}$",
     "title": "Student Id"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "guardian_id",
    "student_id"
   ],
   "title": "LinkRequest"
  },
  "LoginRequest": {
   "properties": {
    "email": {
     "type": "string",
     "maxLength": 254,
     "minLength": 3,
     "title": "Email"
    },
    "password": {
     "type": "string",
     "maxLength": 256,
     "minLength": 1,
     "title": "Password"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "email",
    "password"
   ],
   "title": "LoginRequest"
  },
  "MessageOut": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "student_id": {
     "type": "string",
     "title": "Student Id"
    },
    "sender_id": {
     "type": "string",
     "title": "Sender Id"
    },
    "recipient_id": {
     "type": "string",
     "title": "Recipient Id"
    },
    "body": {
     "type": "string",
     "title": "Body"
    },
    "created_at": {
     "type": "string",
     "format": "date-time",
     "title": "Created At"
    }
   },
   "type": "object",
   "required": [
    "id",
    "student_id",
    "sender_id",
    "recipient_id",
    "body",
    "created_at"
   ],
   "title": "MessageOut",
   "description": "`body` is untrusted text: shown as text, never as HTML."
  },
  "NewAccountResponse": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "role": {
     "type": "string",
     "title": "Role"
    },
    "temporary_password": {
     "type": "string",
     "title": "Temporary Password"
    }
   },
   "type": "object",
   "required": [
    "id",
    "role",
    "temporary_password"
   ],
   "title": "NewAccountResponse"
  },
  "PendingClaim": {
   "properties": {
    "guardian_id": {
     "type": "string",
     "title": "Guardian Id"
    },
    "student_id": {
     "type": "string",
     "title": "Student Id"
    },
    "claimed_at": {
     "type": "string",
     "format": "date-time",
     "title": "Claimed At"
    }
   },
   "type": "object",
   "required": [
    "guardian_id",
    "student_id",
    "claimed_at"
   ],
   "title": "PendingClaim"
  },
  "Report": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "student_id": {
     "type": "string",
     "title": "Student Id"
    },
    "academic_year": {
     "type": "string",
     "title": "Academic Year"
    },
    "mean_score": {
     "type": "number",
     "title": "Mean Score"
    },
    "summary": {
     "type": "string",
     "title": "Summary"
    },
    "version": {
     "type": "integer",
     "title": "Version"
    },
    "computed_at": {
     "type": "string",
     "format": "date-time",
     "title": "Computed At"
    },
    "is_stale": {
     "type": "boolean",
     "title": "Is Stale"
    },
    "stale_since": {
     "anyOf": [
      {
       "type": "string",
       "format": "date-time"
      },
      {
       "type": "null"
      }
     ],
     "title": "Stale Since"
    }
   },
   "type": "object",
   "required": [
    "id",
    "student_id",
    "academic_year",
    "mean_score",
    "summary",
    "version",
    "computed_at",
    "is_stale",
    "stale_since"
   ],
   "title": "Report"
  },
  "ResultItem": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "assessment_id": {
     "type": "string",
     "title": "Assessment Id"
    },
    "attempt_no": {
     "type": "integer",
     "title": "Attempt No"
    },
    "official_score": {
     "type": "integer",
     "title": "Official Score"
    },
    "submitted_at": {
     "type": "string",
     "format": "date-time",
     "title": "Submitted At"
    },
    "version": {
     "type": "integer",
     "title": "Version"
    }
   },
   "type": "object",
   "required": [
    "id",
    "assessment_id",
    "attempt_no",
    "official_score",
    "submitted_at",
    "version"
   ],
   "title": "ResultItem",
   "description": "Official score of one attempt \u2014 no answers."
  },
  "ReviewRequest": {
   "properties": {
    "outcome": {
     "type": "string",
     "enum": [
      "reviewed",
      "escalated"
     ],
     "title": "Outcome"
    },
    "notes": {
     "type": "string",
     "maxLength": 1000,
     "minLength": 5,
     "title": "Notes"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "outcome",
    "notes"
   ],
   "title": "ReviewRequest"
  },
  "SafeguardingEventOut": {
   "properties": {
    "id": {
     "type": "integer",
     "title": "Id"
    },
    "occurred_at": {
     "type": "string",
     "format": "date-time",
     "title": "Occurred At"
    },
    "kind": {
     "type": "string",
     "title": "Kind"
    },
    "actor_id": {
     "type": "string",
     "title": "Actor Id"
    },
    "student_id": {
     "type": "string",
     "title": "Student Id"
    },
    "school_id": {
     "type": "string",
     "title": "School Id"
    },
    "status": {
     "type": "string",
     "title": "Status"
    },
    "reviewed_by": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "title": "Reviewed By"
    },
    "notes": {
     "anyOf": [
      {
       "type": "string"
      },
      {
       "type": "null"
      }
     ],
     "title": "Notes"
    }
   },
   "type": "object",
   "required": [
    "id",
    "occurred_at",
    "kind",
    "actor_id",
    "student_id",
    "school_id",
    "status",
    "reviewed_by",
    "notes"
   ],
   "title": "SafeguardingEventOut"
  },
  "SendMessageRequest": {
   "properties": {
    "recipient_id": {
     "type": "string",
     "pattern": "^(STU|TCH|GRD|ADM|PLT)-[0-9]{3,}$",
     "title": "Recipient Id"
    },
    "body": {
     "type": "string",
     "maxLength": 2000,
     "minLength": 1,
     "title": "Body"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "recipient_id",
    "body"
   ],
   "title": "SendMessageRequest"
  },
  "StudentSummary": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "display_name": {
     "type": "string",
     "title": "Display Name"
    },
    "school_id": {
     "type": "string",
     "title": "School Id"
    },
    "class_id": {
     "type": "string",
     "title": "Class Id"
    }
   },
   "type": "object",
   "required": [
    "id",
    "display_name",
    "school_id",
    "class_id"
   ],
   "title": "StudentSummary"
  },
  "SubmissionDetail": {
   "properties": {
    "id": {
     "type": "string",
     "title": "Id"
    },
    "assessment_id": {
     "type": "string",
     "title": "Assessment Id"
    },
    "attempt_no": {
     "type": "integer",
     "title": "Attempt No"
    },
    "official_score": {
     "type": "integer",
     "title": "Official Score"
    },
    "submitted_at": {
     "type": "string",
     "format": "date-time",
     "title": "Submitted At"
    },
    "version": {
     "type": "integer",
     "title": "Version"
    },
    "answers": {
     "additionalProperties": {
      "type": "string"
     },
     "type": "object",
     "title": "Answers"
    }
   },
   "type": "object",
   "required": [
    "id",
    "assessment_id",
    "attempt_no",
    "official_score",
    "submitted_at",
    "version",
    "answers"
   ],
   "title": "SubmissionDetail",
   "description": "Adds the student's answers (not the answer keys)."
  },
  "SubmitRequest": {
   "properties": {
    "logical_request_id": {
     "type": "string",
     "maxLength": 100,
     "minLength": 1,
     "pattern": "^[A-Za-z0-9_.:-]+$",
     "title": "Logical Request Id"
    },
    "answers": {
     "additionalProperties": {
      "type": "string",
      "pattern": "^[A-Z]$"
     },
     "propertyNames": {
      "maxLength": 40
     },
     "type": "object",
     "maxProperties": 50,
     "minProperties": 1,
     "title": "Answers"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "logical_request_id",
    "answers"
   ],
   "title": "SubmitRequest",
   "description": "No score field exists: marks are computed on the server (INC-003)."
  },
  "SubmitResponse": {
   "properties": {
    "outcome": {
     "type": "string",
     "enum": [
      "created",
      "already_stored"
     ],
     "title": "Outcome"
    },
    "submission": {
     "$ref": "#/components/schemas/ResultItem"
    }
   },
   "type": "object",
   "required": [
    "outcome",
    "submission"
   ],
   "title": "SubmitResponse"
  },
  "TimelineEntry": {
   "properties": {
    "at": {
     "type": "string",
     "format": "date-time",
     "title": "At"
    },
    "kind": {
     "type": "string",
     "title": "Kind"
    },
    "description": {
     "type": "string",
     "title": "Description"
    }
   },
   "type": "object",
   "required": [
    "at",
    "kind",
    "description"
   ],
   "title": "TimelineEntry"
  },
  "TutorRequest": {
   "properties": {
    "message": {
     "type": "string",
     "maxLength": 1000,
     "minLength": 1,
     "title": "Message"
    },
    "mode": {
     "type": "string",
     "enum": [
      "learn",
      "challenge",
      "research"
     ],
     "title": "Mode",
     "default": "learn"
    },
    "conversation_id": {
     "anyOf": [
      {
       "type": "string",
       "pattern": "^CONV-[A-Za-z0-9]{1,40}$"
      },
      {
       "type": "null"
      }
     ],
     "title": "Conversation Id"
    }
   },
   "additionalProperties": false,
   "type": "object",
   "required": [
    "message"
   ],
   "title": "TutorRequest"
  },
  "ValidationError": {
   "properties": {
    "loc": {
     "items": {
      "anyOf": [
       {
        "type": "string"
       },
       {
        "type": "integer"
       }
      ]
     },
     "type": "array",
     "title": "Location"
    },
    "msg": {
     "type": "string",
     "title": "Message"
    },
    "type": {
     "type": "string",
     "title": "Error Type"
    },
    "input": {
     "title": "Input"
    },
    "ctx": {
     "type": "object",
     "title": "Context"
    }
   },
   "type": "object",
   "required": [
    "loc",
    "msg",
    "type"
   ],
   "title": "ValidationError"
  }
 }
}
```

</details>


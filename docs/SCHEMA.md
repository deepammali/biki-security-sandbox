# Database schema (draft)

PostgreSQL. Derived from [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md); section
numbers in brackets (e.g. [1.9]) point to the decision behind a rule.
Choices made while drafting are listed in DESIGN_DECISIONS.md §1.28 (marked
"C1", "C2", …).

## Conventions

- **Ids** [1.29 C1]: entity tables use readable `text` ids `XXX-NNN`
  (3 or more digits), checked by a per-table regex, e.g.
  `CHECK (id ~ '^SUB-[0-9]{3,}$')`. New ids take the next number from a
  Postgres sequence per prefix (`sub_id_seq`, …), formatted in code by
  `app.repositories.ids.next_id` [3.1 D1].
  Seeded rows keep dataset ids; the importer moves each sequence past them.
  Prefixes: STU, TCH, GRD, ADM, PLT (users, by role), SCH, CLS, SUBJ, ASM,
  SUB, LIR, CON, AI, LSN, FIL. Items are `<assessment id>-Q<position>`.
  `sessions`, `jobs`, `notifications`, `audit_logs` and `security_events` use
  `bigint` identity ids.
- **Times** are `timestamptz`, stored in UTC [C2].
- **Fixed value sets** are `text` with a `CHECK (… IN (…))` [C3].
- **Deletes**: every foreign key is `ON DELETE RESTRICT`. Erasure is an
  explicit transaction that pseudonymises the user and deletes content rows
  [1.17a].
- `school_id` appears on every school-owned table [1.5]. Where a row also
  has a `class_id` / `assessment_id` / `lesson_id`, a **composite foreign
  key** ties the two together so they cannot disagree. Each parent table
  therefore has `UNIQUE (id, school_id)`.

## Tables (25)

| Group | Tables |
|---|---|
| Accounts | users, students, teachers, guardians, school_admins, platform_admins |
| Schools | schools, classes, subjects |
| Links | teacher_classes, guardian_students |
| Consent | consents |
| Assessments | assessments, assessment_items, assessment_item_answer_keys, submissions, learning_reports |
| Learning | ai_interactions, lessons, lesson_files |
| Operations | sessions, jobs, notifications |
| Logs | audit_logs, security_events |

---

## Accounts

### users [1.13a]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK. Same id as the dataset account (`STU-001`, `TCH-001`, …) |
| email | text | no | Unique, case-insensitive: `UNIQUE INDEX ON lower(email)` |
| password_hash | text | no | Argon2id encoded string; the random salt is inside it [1.29 C5] |
| role | text | no | CHECK IN (student, teacher, guardian, school_admin, platform_admin) |
| status | text | no | CHECK IN (active, disabled, erased); default active [C6, 1.17a] |
| created_at | timestamptz | no | default now() |

- Role → permission mapping lives in code [1.13]. Only admins change
  `role`, never their own (code check).
- Profile/role consistency is a code check [1.13b].

### students

| Column | Type | Null | Notes |
|---|---|---|---|
| user_id | text | no | PK, FK → users(id) |
| school_id | text | no | FK → schools |
| class_id | text | no | Current class only [1.8] |
| display_name | text | no | [1.25] |
| age_band | text | no | e.g. `13–15` [1.25] |

- `FOREIGN KEY (class_id, school_id) → classes(id, school_id)`
- Promotion or transfer updates `class_id` and `school_id` in one statement.
  No other table has a composite key to `students(user_id, school_id)`,
  because that would block a transfer (same reason as [1.7]).

### teachers

| Column | Type | Null | Notes |
|---|---|---|---|
| user_id | text | no | PK, FK → users(id) |
| school_id | text | no | FK → schools |
| display_name | text | no | |

- `UNIQUE (user_id, school_id)`

### guardians

| Column | Type | Null | Notes |
|---|---|---|---|
| user_id | text | no | PK, FK → users(id) |
| display_name | text | no | No school: a guardian is linked to children, not a school |

### school_admins

| Column | Type | Null | Notes |
|---|---|---|---|
| user_id | text | no | PK, FK → users(id) |
| school_id | text | no | FK → schools |

### platform_admins

| Column | Type | Null | Notes |
|---|---|---|---|
| user_id | text | no | PK, FK → users(id) |

Kept as a table (even with one column) so every role has a profile and the
profile/role code check is uniform [C7].

---

## Schools

### schools

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`SCH-001`) |
| name | text | no | |
| tenant_code | text | no | UNIQUE |

### classes

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`CLS-001`) |
| school_id | text | no | FK → schools |
| grade | integer | no | CHECK BETWEEN 1 AND 12 |
| section | text | no | |

- `UNIQUE (school_id, grade, section)`
- `UNIQUE (id, school_id)`

### subjects [1.6]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`SUBJ-001`) |
| name | text | no | UNIQUE. Global: no school_id |

---

## Links

### teacher_classes

| Column | Type | Null | Notes |
|---|---|---|---|
| teacher_id | text | no | |
| class_id | text | no | |
| school_id | text | no | |

- `PRIMARY KEY (teacher_id, class_id)`
- `FOREIGN KEY (teacher_id, school_id) → teachers(user_id, school_id)`
- `FOREIGN KEY (class_id, school_id) → classes(id, school_id)`
- Together these make a cross-school assignment impossible.

### guardian_students [1.27]

| Column | Type | Null | Notes |
|---|---|---|---|
| guardian_id | text | no | FK → guardians(user_id) |
| student_id | text | no | FK → students(user_id) |
| claimed_at | timestamptz | no | When the link was requested |
| verified_at | timestamptz | yes | Empty until verified |
| verified_by | text | yes | FK → users(id); the admin who verified. Empty for seed links [C8] |

- `PRIMARY KEY (guardian_id, student_id)`
- `CHECK (verified_by IS NULL OR verified_at IS NOT NULL)`

---

## Consent

### consents [1.22]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`CON-001`) |
| student_id | text | no | |
| guardian_id | text | no | |
| tutoring | text | no | CHECK IN (pending, granted, withdrawn) |
| assessment_processing | text | no | same |
| learning_analytics | text | no | same |
| updated_at | timestamptz | no | |
| updated_by | text | yes | FK → users(id). Empty for seed rows |

- `UNIQUE (student_id, guardian_id)`
- `FOREIGN KEY (guardian_id, student_id) → guardian_students` — a consent
  can only exist for a linked guardian. "Verified" is checked in code
  (a foreign key cannot test `verified_at IS NOT NULL`).
- No `school_id`: consent belongs to the child and moves with them [C9].
- Several guardians: a purpose is allowed only if **every** consent row for
  the student has it `granted`. Checked in code before every restricted
  operation [1.29 C10].
- History goes to `audit_logs` [1.15].

---

## Assessments

### assessments

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`ASM-001`) |
| school_id | text | no | |
| class_id | text | no | |
| subject_id | text | no | FK → subjects |
| title | text | no | |
| max_score | integer | no | CHECK > 0 |
| published_at | timestamptz | no | No submission before this [1.10] |

- `FOREIGN KEY (class_id, school_id) → classes(id, school_id)`
- `UNIQUE (id, school_id)`
- No `max_attempts` column: the limit is fixed at 2 in submissions [1.9];
  the importer rejects any other value.
- No `closes_at` yet: a deadline is a suggestion only [1.10].

### assessment_items [1.18]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`ASM-001-Q1`) |
| assessment_id | text | no | FK → assessments |
| position | integer | no | CHECK > 0 |
| prompt | text | no | Question text; seed fills a placeholder ("Question 1") [C11] |
| points | integer | no | CHECK > 0. Visible to students |

- `UNIQUE (assessment_id, position)`

### assessment_item_answer_keys [1.18]

| Column | Type | Null | Notes |
|---|---|---|---|
| item_id | text | no | PK, FK → assessment_items(id) |
| answer_key | text | no | Read only by the marking code |

### submissions [1.9, 1.11, 1.19]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`SUB-001`) |
| school_id | text | no | The assessment's school, kept for good [1.7] |
| assessment_id | text | no | |
| student_id | text | no | FK → students(user_id). From the session, never the body |
| attempt_no | integer | no | CHECK BETWEEN 1 AND 2. Assigned by the server |
| logical_request_id | text | no | Client-generated retry key |
| answers | jsonb | no | `{item_id: choice}`; shape validated in code |
| official_score | integer | no | CHECK BETWEEN 0 AND 100. Computed by the server only |
| submitted_at | timestamptz | no | Server time |
| version | integer | no | CHECK >= 1; default 1 |
| last_updated_by | text | yes | FK → users(id); set by corrections |
| updated_at | timestamptz | yes | |

- `UNIQUE (student_id, assessment_id, attempt_no)` [1.9]
- `UNIQUE (student_id, logical_request_id)` [1.11]
- `FOREIGN KEY (assessment_id, school_id) → assessments(id, school_id)` [1.7]
- Write-time check in code: student's current class = assessment's class,
  read with `FOR SHARE` [1.7].
- Every stored submission is graded. A submission without
  `assessment_processing` consent is dropped mid-request (nothing stored),
  an `audit_logs` entry records the rejection (no answers), and the client is
  told so it keeps the work locally [1.29 C12]. So the dataset's `status`
  and `max_score` columns are not kept.

### learning_reports [1.12, 1.23]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`LIR-001`) |
| student_id | text | no | FK → students(user_id) |
| academic_year | text | no | e.g. `2026-27`; CHECK `~ '^[0-9]{4}-[0-9]{2}$'` [1.29 C13, 1.30] |
| mean_score | numeric(5,2) | no | Mean of the student's official scores |
| summary | text | no | |
| version | integer | no | CHECK >= 1; +1 on each recompute |
| computed_at | timestamptz | no | |
| is_stale | boolean | no | default false. Set in the same transaction as a correction |
| stale_since | timestamptz | yes | When it became stale (for the UI) |

- `UNIQUE (student_id, academic_year)`: one report per student per academic
  year (1 April – 31 March), derived from the assessments' `published_at`.
- Associated with the student only, not a school (matches the dataset). It
  covers all of the student's submissions in that year, across subjects
  (and schools, if the student transferred mid-year) [1.29 C13].
- Access goes through the student: the student, verified guardians, and
  staff of the student's **current** school/class (ABAC).

---

## Learning

### ai_interactions

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`AI-001`) |
| school_id | text | no | The student's school at the time; kept for good |
| student_id | text | no | FK → students(user_id) |
| conversation_id | text | no | The dataset's `session_id` (a tutor conversation, not a login session) [C14] |
| mode | text | no | CHECK IN (learn, challenge, research) |
| student_message | text | no | |
| tutor_message | text | no | |
| created_at | timestamptz | no | |

### lessons [1.20]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK |
| school_id | text | no | |
| class_id | text | no | |
| author_id | text | no | FK → teachers(user_id) |
| title | text | no | |
| body | text | no | Untrusted. Length limit enforced in code |
| created_at | timestamptz | no | |

- `FOREIGN KEY (class_id, school_id) → classes(id, school_id)`
- `UNIQUE (id, school_id)`

### lesson_files [1.20]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK |
| lesson_id | text | no | |
| school_id | text | no | |
| uploaded_by | text | no | FK → users(id) |
| original_name | text | no | Display only; never used as a path |
| stored_name | text | no | UNIQUE. Random; the file's name on disk |
| content_type | text | no | CHECK IN PDF, PNG, DOCX, PPTX, XLSX MIME types [1.29 C15] |
| size_bytes | integer | no | CHECK BETWEEN 1 AND 15728639 (under 15 MB) [1.29 C15] |
| sha256 | text | no | Checksum of the stored file |
| created_at | timestamptz | no | |

- `FOREIGN KEY (lesson_id, school_id) → lessons(id, school_id)`

---

## Operations

### sessions [1.14]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | bigint identity | no | PK |
| token_hash | bytea | no | UNIQUE. SHA-256 of the token; the raw token is never stored [C16] |
| user_id | text | no | FK → users(id) |
| created_at | timestamptz | no | |
| last_seen_at | timestamptz | no | Idle timeout: 30 minutes from this |
| expires_at | timestamptz | no | Absolute lifetime, set at login from the role |
| revoked_at | timestamptz | yes | Logout / revocation |

- Index on `user_id` (revoke all of a user's sessions).

### jobs [1.23]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | bigint identity | no | PK |
| student_id | text | no | FK → students(user_id). No `school_id`: reports are not school-owned [3.1 D3] |
| academic_year | text | yes | Which year's report to recompute |
| kind | text | no | CHECK IN (recompute_report, deletion_notice, delete_purpose_data) [1.17c, 3.13] |
| run_after | timestamptz | no | default now(); a scheduled deletion runs 90 days after withdrawal [1.17c] |
| purpose | text | no | CHECK IN (tutoring, assessment_processing, learning_analytics); the consent it needs |
| status | text | no | CHECK IN (pending, running, done, cancelled, failed) |
| attempts | integer | no | default 0 |
| last_error | text | yes | Safe summary, no personal data |
| created_at | timestamptz | no | |
| updated_at | timestamptz | no | |

- Partial unique index: one pending job per student, kind and year —
  `UNIQUE (student_id, kind, academic_year) WHERE status = 'pending'` [C17].
- Index for the worker: `(run_after) WHERE status = 'pending'`; the worker
  only takes jobs whose `run_after` has passed.

### notifications [1.24]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | bigint identity | no | PK |
| recipient_id | text | no | FK → users(id) |
| template | text | no | CHECK IN (login_cooldown, deletion_notice, break_glass_access, erasure_request, safeguarding_alert, incident_opened) [1.17c, 3.10, 3.14, 5.2, 5.3] |
| subject_user_id | text | yes | FK → users(id); the account it is about |
| created_at | timestamptz | no | |

No message body: the template name and ids are enough, and keep personal
details out [C18].

---

## Incidents (Level 2 I) [5.3]

### incidents

| Column | Type | Null | Notes |
|---|---|---|---|
| id | bigint identity | no | PK |
| opened_at | timestamptz | no | |
| subject_user_id | text | no | FK → users; the account the signals are about |
| school_id | text | yes | FK → schools; for school admins' read-only view |
| rules | jsonb | no | Detection rules that fired |
| severity | text | no | CHECK IN (low, medium, high) |
| status | text | no | CHECK IN (open, contained, closed) |
| summary | text | no | Neutral wording, ids only |
| evidence | jsonb | no | Counts and event ids, no content |
| actions | jsonb | no | Containment actions taken |
| closed_by / closed_at / resolution | | yes | Recovery by the platform admin |

`users.exports_restricted` (boolean, default false) is the export-restriction
containment flag.

## Messaging (Level 2 G) [5.2]

### messages

| Column | Type | Null | Notes |
|---|---|---|---|
| id | text | no | PK (`MSG-001`) |
| school_id | text | no | FK → schools; the child's school |
| student_id | text | no | FK → students; the child in the pair |
| sender_id | text | no | FK → users |
| recipient_id | text | no | FK → users |
| body | text | no | CHECK 1–2000 characters; untrusted, shown as text |
| created_at | timestamptz | no | |

### safeguarding_events

| Column | Type | Null | Notes |
|---|---|---|---|
| id | bigint identity | no | PK |
| occurred_at | timestamptz | no | |
| kind | text | no | CHECK IN (blocked_contact) |
| actor_id | text | no | FK → users; who tried |
| student_id | text | no | FK → students; which child |
| school_id | text | no | FK → schools; whose admins review |
| status | text | no | CHECK IN (open, reviewed, escalated) |
| reviewed_by | text | yes | FK → users |
| reviewed_at | timestamptz | yes | |
| notes | text | yes | The reviewer's notes |

Minimal evidence: no message text is ever stored for a blocked attempt.

## Logs (append-only: app role has INSERT + SELECT only) [1.16]

### audit_logs [1.15]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | bigint identity | no | PK; order of writing |
| occurred_at | timestamptz | no | |
| actor_id | text | yes | FK → users(id). Empty for system actions (e.g. the worker) |
| action | text | no | e.g. `submission.corrected`, `consent.changed`, `role.changed` |
| target_type | text | no | e.g. `submission`, `consent` |
| target_id | text | no | |
| school_id | text | yes | For audit access limits |
| reason | text | yes | Required in code for corrections |
| before | jsonb | yes | Previous values (minimal fields only) |
| after | jsonb | yes | New values |
| prev_hash | text | no | Previous entry's `entry_hash` (GENESIS for the first) [5.1] |
| entry_hash | text | no | HMAC-SHA256(key, prev_hash + canonical entry); key only in the environment [5.1] |

- Index on `(target_type, target_id)`.
- Contains child data (scores, consent): open issue with deletion [1.17].

### security_events [1.21, 1.26]

| Column | Type | Null | Notes |
|---|---|---|---|
| id | bigint identity | no | PK |
| source | text | no | CHECK IN (live, seed_observation) |
| source_ref | text | yes | Dataset id for seed rows (`EVT-001`) |
| observed_at | timestamptz | no | |
| category | text | no | CHECK IN (authentication, authorisation, integrity, abuse, privacy) [C19] |
| event_type | text | no | e.g. `login_failed`, `record_requested` |
| actor_id | text | yes | FK → users(id) when the actor is a known account |
| actor_ref | text | yes | Raw actor id from seed data (may not be an account) |
| identifier_hash | text | yes | HMAC of the attempted login email [1.29 C20] |
| ip_address | inet | yes | Client IP, stored as-is for attack analysis [1.29 C20] |
| school_id | text | yes | |
| target_ref | text | yes | |
| correlation_id | text | yes | |
| observed_count | integer | no | default 1 |

- Index for throttling: `(event_type, identifier_hash, observed_at)` and
  `(event_type, ip_address, observed_at)` [1.21].

# Design decisions

Decisions made by Deepam Mali, recorded in the order they were taken.

## 1. Database schema

### 1.1 Entities (15)

teachers, students, guardians, consents, platform_admins, school_admins,
schools, classes, subjects, assessments, submissions, security_events,
audit_logs, ai_interactions, learning_reports

### 1.2 Relationships (as first stated)

1. schools - one to many - teachers
2. schools - one to many - students
3. teachers - many to many - classes
4. students - one to one - classes *(open: data shows one class to many students)*
5. guardians - many to many - students
6. schools - one to many - subjects *(open: subjects in the data are shared across schools)*
7. schools - one to many - school_admins
8. subjects - one to many - assessments
9. assessments - one to many - submissions, one per student *(open: the rules allow two attempts per student)*
10. students - one to many - consents, one per guardian

### 1.3 Join tables

Agreed: many-to-many relationships use join tables
(`teacher_classes`, `guardian_students`).

### 1.4 Where constraints are enforced

Principle: enforce a rule in the schema where the schema can express it;
where it cannot, enforce it in code.

Concern raised: students move to a new class each year (promotion), so the
student → class link changes over time. Promotion can also move a student
to a different school, so "a student always belongs to one school" is not a
real expectation over time.

### 1.5 Tenant column on every school-owned table

Decision: every school-owned table carries `school_id`.
In Deepam's words: "school_id on each stage simplifies lot of things
without fixing me to not use hierarchy."

- Tables: students, teachers, school_admins, classes, assessments,
  submissions, ai_interactions (learning_reports removed in 1.29).
- Guard against mismatch: composite foreign keys, e.g.
  `(class_id, school_id) → classes(id, school_id)`, so a row's school can
  never disagree with its class's school.
- Promotion or transfer updates `class_id` and `school_id` together.
  Historical submissions keep their own `school_id`, so they stay with
  the school that issued them.
- Tenant checks are one filter (`WHERE school_id = :my_school`); the
  hierarchy (school → class → student → submission) is still available
  through joins when needed.
- Why not derive school from class: considered (normalised, no duplicate
  data), rejected because tenant filtering on every query would need joins
  and is easier to get wrong.

### 1.6 Subjects are global (assumption)

Decision: `subjects` is one global table shared by all schools; it has no
`school_id`. This replaces relationship 6 (schools - one to many - subjects).

Assumption: a subject is shared reference data (a name such as "Physics")
and holds nothing private about a school. Tenant isolation for academic
content comes from `assessments.school_id`, not from the subject.

Data check: the dataset's subjects have no `school_id`, and every subject is
used by assessments in both schools (e.g. SUBJ-001 Physics by ASM-001 in
SCH-001 and ASM-007 in SCH-002). The data supports this assumption.

### 1.7 Submission school check: at write time only

Decision: when a submission is created, the student's current school (and
class) must match the assessment's. After that, retrieval uses the
submission's own `school_id`, not the student's current school.

- Schema: `(assessment_id, school_id) → assessments(id, school_id)` keeps the
  submission's school tied to the assessment permanently.
- Code: the student check runs inside the submission transaction. The
  student's current `class_id` must equal the assessment's `class_id`
  ("only enrolled students may submit"), which also implies the same school.
  The student row is read with a lock (`SELECT ... FOR SHARE`) so a
  transfer can't happen between the check and the insert.
- Why not a foreign key to the student's school: a foreign key is checked
  for the life of the row, not just at insert. A later transfer would then
  be blocked (or, with ON UPDATE CASCADE, would rewrite old submissions into
  the new school). A rule that only applies at one moment belongs in code,
  per 1.4.

### 1.8 Relationships 4 and 9 (revised)

- 4. students - many to one - classes. A student has one current class
  (`students.class_id`). Promotion or transfer overwrites it; no enrollment
  history table. Historical records stay correct because they carry their own
  `school_id` (1.5, 1.7). Known limitation: "which class was this student in
  last year" cannot be queried.
- 9. assessments - one to many - submissions, at most 2 attempts per student
  per assessment.

### 1.9 Attempt limit enforced in the database (Option A)

Decision: `UNIQUE (student_id, assessment_id, attempt_no)` and
`CHECK (attempt_no BETWEEN 1 AND 2)` on submissions.

- The server assigns `attempt_no`; the client never sends it.
- Two simultaneous submits for the same attempt: only one insert succeeds.
- Error handling: the API catches the database's unique/check violation and
  returns a clear, safe response (e.g. 409 "attempt limit reached" or
  "attempt already submitted"), never the raw database error.
- Trade-off accepted: the limit of 2 is fixed in the schema. The dataset's
  `max_attempts` is 2 for every assessment; the importer rejects any other
  value rather than silently ignoring it.

### 1.10 Submission time window

Data check: assessments have only `published_at` (all 2026-11-17T12:00:00Z);
there is no deadline or duration field. All 100 seed submissions were made
after publication.

- Enforced now: a submission is rejected if the server's time is before
  `published_at`.
- Suggestion (not in the data): add a nullable `closes_at` to assessments;
  reject submissions after it. Use the server's clock, never a
  client-supplied time. Caveat to resolve if adopted: work completed offline
  before the deadline but synced after it. Client timestamps are untrusted,
  so a late sync would be rejected unless a grace rule is defined.
- Considered and rejected: signing the submission (with its time) on the
  device and encrypting it with the server's public key. A signature made on
  the device proves who signed, not that the time is true: the device owner
  controls the key, the clock and the code. Public-key encryption gives
  secrecy, not trust. (Encrypting pending work at rest remains useful for
  shared browsers, INC-006.)
- Assumption (Deepam): devices are not offline for long; disconnections are
  short network disruptions. The client keeps its clock synced with the
  server while online.
- Proposed, pending confirmation: the server-synced client time is used for
  the UI (accurate countdown, warning before the deadline) and stored as an
  untrusted `client_claimed_at`. Enforcement uses only the server's receipt
  time: accept if received by `closes_at` + a short grace period sized for a
  network disruption.

### 1.11 Retry key is unique per student

Decision: `UNIQUE (student_id, logical_request_id)` on submissions.

- The device generates `logical_request_id` once per piece of work and
  reuses it on every resend.
- Server handling: key already seen with the same answers → retry, return
  the stored result, create nothing; key seen with different answers →
  conflict, 409, nothing overwritten; key not seen → new attempt.
- `student_id` comes from the login session, never from the request body.
- Why per student rather than global: keys are client-generated. A global
  key would let one student's key collide with another's, either returning
  the other student's result (leak) or blocking their submission.
- Dataset: INC-004 / OFF-001..003 (original send, retry after lost
  acknowledgement, conflicting revision from a second device). The 100 seed
  submissions each have a distinct key.

### 1.12 Remaining relationships

1. schools - one to many - classes
2. classes - one to many - assessments
3. students - one to many - ai_interactions
4. students - one to many - learning_reports
5. learning_reports - no direct relation - submissions
6. guardians - one to many - consents

Note on 5: a report is derived from **all** of its student's submissions, so
it is found through `student_id`; no join table is needed. Data check: every
seed report's `source_submission_ids` is exactly that student's 5
submissions, its `mean_score` matches them, and each student has one report.
When any submission of a student changes, that student's report is
recomputed. The importer verifies `source_submission_ids` rather than
storing them.

### 1.13 Access control: RBAC + ABAC

Decision: a hybrid of RBAC and ABAC.

- RBAC (role layer): does this role have this permission at all?
  e.g. a teacher may read submissions; a student may not correct marks.
- ABAC (attribute layer): do the attributes of the actor and the record
  match? Attributes come only from the server (session and database), never
  from the request:
  - actor: role, `school_id`, assigned class ids (teacher), verified child
    ids (guardian), own id;
  - record: `school_id`, `class_id`, `student_id`, owner;
  - context: consent status (for tutoring, assessment processing,
    analytics).
- Both layers must allow; either one denying is a denial.
- Examples: INC-001 (student reads another student's report) passes the role
  check but fails the attribute check (`student_id` ≠ own id). INC-002
  (teacher from School 1 reads a School 2 student) fails on `school_id`.

Role → permission mapping: **fixed in code** (one mapping in one module).

- Deciding question (Deepam): how mutable is the mapping, and how often
  does it change? Here: the 5 roles come from the business rules; a new
  permission only exists with new endpoint code; changes happen only when a
  feature ships, through code review. No role is meant to redefine other
  roles at runtime.
- Tables were rejected: they suit frequent runtime changes by
  non-developers (e.g. per-school custom roles), which the brief does not
  require, and anyone able to edit them could grant themselves anything.
- What *is* mutable and stored as data: role **assignment** (which user has
  which role; changed only by school/platform admins, never for oneself) and
  **attributes** (class assignments, guardian links, consent status).

### 1.13a Account structure: one `users` table plus role profiles

Decision: Option B. In Deepam's words: "naturally option B solves the
problem well with allowing ease of maintenance."

- `users`: id, email (UNIQUE across all accounts), password hash, `role`
  (CHECK one of student, teacher, guardian, school_admin, platform_admin),
  status.
- Role profile tables (students, teachers, guardians, school_admins,
  platform_admins) keep role-specific data and reference `users` by foreign
  key.
- Role assignment is the single column `users.role`; only school/platform
  admins may change it, never for themselves.
- `sessions`, `audit_logs` (actor) and `security_events` (actor) all
  reference `users` with a real foreign key.
- The importer splits each dataset account into a `users` row and a profile
  row.
- Rejected: five standalone role tables (matches the dataset, but login
  searches 5 tables, sessions and audit actors cannot use a foreign key, and
  email uniqueness across roles cannot be enforced).

### 1.13b Profile ↔ role consistency: code check

Gap: a foreign key from a profile table to `users` only checks that the user
exists, not that the user has the matching role (e.g. a `students` row could
point to a teacher).

Decision: **code check**.

- All profile creation goes through one function that checks `users.role`
  first; both the importer and admin provisioning use it.
- A test attaches a student profile to a teacher and expects rejection.

Options considered:

- Composite foreign key: a constant `role` column per profile table (pinned
  by CHECK) plus `(user_id, role) → users(id, role)`. Rejected — Deepam: it
  is redundant for a table's name to be a value in one of its own columns,
  identifying the type of profile the table is specifically made for.
- Trigger: database-enforced with no extra column, but the rule is hidden
  in SQL and harder to read and debug.

This is a stated exception to 1.4: the schema could express the rule, but
only through the redundant column or a trigger.

### 1.14 Sessions: server-side tokens

Decision: server-based session tokens with a fixed expiry, which also expire
after 30 minutes with no activity.

- Absolute lifetime (counted from login, never reset) by role:

  | Role | Absolute lifetime | Idle timeout |
  |---|---|---|
  | student | 8 hours | 30 minutes |
  | teacher | 3 hours | 30 minutes |
  | guardian | 1 hour | 30 minutes |
  | school_admin, platform_admin | 1 hour | 30 minutes |

- Why both timers: the idle timeout resets on every request, so on its own
  an active (or stolen, or auto-refreshing) session would never end; the
  absolute lifetime caps it.
- Considered: admins at 30 minutes absolute. Rejected because it equals the
  idle timeout, making the idle timer meaningless and cutting off admins
  mid-task.
- The per-role values live in code next to the RBAC mapping; at login the
  server sets `sessions.expires_at` from `users.role`.
- Pending offline work survives a forced re-login, so expiry mid-assessment
  loses no answers.
- Implies a `sessions` table (an addition to the 15 entities).
- Logout and revocation delete or mark the session row, so the token stops
  working immediately.

### 1.15 Previous versions and consent history go into audit_logs

Decision: when a teacher corrects a mark, the previous version is recorded in
`audit_logs`. Consent changes (with time and guardian) are recorded in
`audit_logs` too.

### 1.16 Append-only logs

Decision: `audit_logs` and `security_events` are append-only.

Enforcement: **database permissions alone, for now.**

- Two database roles: an owner role used only for migrations and seeding,
  and an app role used by the API at runtime.
- The app role has INSERT and SELECT on `audit_logs` and `security_events`,
  but no UPDATE or DELETE. A bug or SQL injection in the API cannot alter or
  remove log rows.
- Limitation: the owner role or a database superuser can still change the
  logs. Permissions stop the application, not someone with full database
  control; tamper evidence (Level 2, part H) would address that.
- Considered: a trigger rejecting UPDATE/DELETE (also blocks the owner,
  unless dropped), alone or combined with permissions. Not adopted for now.

### 1.17 Deletion and retention

Discussed last, because laws and compliance apply (see 1.17a–e).

Reference: Deepam supplied a summary of India's DPDP Act 2023 / DPDP Rules
2025 and global child-privacy rules (COPPA, GDPR, UK Children's Code) to
guide this. Its legal specifics (e.g. 1-year audit log retention, 48-hour
pre-deletion notice, CERT-In 180-day logs) are treated as design
assumptions, not verified legal advice; the brief itself states the
exercise "is not a legal compliance certification".

#### 1.17a Erasure mechanism: pseudonymise

Decision: Option B (Deepam: "seems right", after reviewing standard
practice).

- Erasure is one explicit transaction: content tables are hard-deleted per
  the retention schedule; the `users` row stays as a shell (email, display
  name, age band blanked, password scrambled, status `erased`); an
  `audit_logs` entry records who erased whom, when and why.
- Foreign keys stay `ON DELETE RESTRICT` permanently (resolves C4): nothing
  is deleted by cascade; erasure deletes rows explicitly.
- Pseudonymised is not anonymised: the shell and audit trail are still
  personal data, so they hold ids, action types, dates and scores only (no
  names, emails or message text), are admin-only, and are deleted when their
  retention period ends.
- Rejected: hard delete with cascades (destroys the audit trail, conflicts
  with append-only logs); soft delete (data still stored — not erasure).
- Known alternative, not needed now: crypto-shredding (per-person keys
  destroyed on erasure), for personal data in stores that cannot be edited.

#### 1.17b Records the school needs: export, then erase

Decision: Option B. Before erasure, the school admin exports the student's
official academic record; then the platform fully erases.

- Assumption: schools keep official records in their own systems; BIKI is
  not the system of record.
- Platform risk is limited to the transfer, so the export is controlled:
  only the student's school admin (`can()` check); official-record fields
  only (assessments, official scores, dates, class, school — no answers,
  chats or analytics); generated on request and streamed, never stored on
  the server; recorded in `audit_logs`; erasure runs only after the export
  is confirmed.
- After safe delivery, the exported copy is the school's responsibility.
- Also demonstrates part C's role-limited exports.
- Rejected: a restricted hold on the platform (keeps identifiable data
  longer on the platform); full erasure with no export (could destroy a
  record the school must keep).

#### 1.17c Consent withdrawal: delete nothing now, auto-delete after 90 days

Decision: Option C. In Deepam's words: consent withdrawal deletes nothing;
only confirmed deletion results in deletion; with no policy in the
documents, assume that after 90 days the data qualifies for auto-deletion.

- Withdrawing a purpose stops its processing immediately (1.22, 1.23) and
  deletes nothing.
- 90 days after a purpose is withdrawn (assumption: the documents give no
  period), that purpose's data qualifies for deletion:
  - `tutoring` → the child's `ai_interactions`;
  - `learning_analytics` → the child's `learning_reports`;
  - `assessment_processing` → nothing auto-deleted: official scores are the
    school's record and go through export-then-erase (1.17b).
- The guardian is notified at least 48 hours before it runs (reference:
  DPDP Rule 8 notice). Granting the purpose again before then cancels the
  deletion.
- Implementation: a scheduled job (`jobs` with a `run_after` time) and a
  `deletion_notice` notification.
- The product context's "historical records may remain under documented
  retention rules" is satisfied: they remain for the documented 90 days.

#### 1.17d Retention schedule

Decision: adopted as below. Periods marked *assumption* are not given by the
documents. A daily purge job applies the schedule; every purge writes an
audit entry.

| Data | Kept for | Why |
|---|---|---|
| Active accounts and profiles | While enrolled / active | Needed to use the platform |
| Inactive accounts | Eligible for deletion after 1 year without login, 48-hour notice first *(assumption)* | Reference: inactivity expiry with notice |
| Guardian accounts with no remaining children | Inactive-account rule | No purpose left |
| Staff accounts (teachers, admins) who leave | Disabled immediately by the school admin; erased after the inactive period | Access ends the day they leave; audit trail stays |
| Erased account shell | 1 year after erasure, then hard-deleted | Pseudonymous proof of erasure (reference: 1-year minimum) |
| Schools, classes, subjects | While the school is active | Reference data, not personal |
| Assessments, items, answer keys | While any submission points to them | RESTRICT keys; needed to explain scores |
| `teacher_classes` | Removed when the teacher leaves the class | A stale link would grant access |
| `guardian_students`, verified | Removed when the child is erased or turns 18 | Purpose ends with the child's record |
| `guardian_students`, never verified | Auto-deleted after 14 days | Reference: purge pending records after 7–14 days; limits fake claims (INC-010) |
| Submissions (scores, answers) | While enrolled at the school; then export-then-erase | School's academic record (1.17b) |
| Learning reports | While enrolled; 90 days after analytics withdrawal | 1.17c |
| AI interactions | Current + previous academic year while enrolled *(assumption)*; 90 days after tutoring withdrawal | Reference: learning data only while active; 1.17c |
| Consents | As long as the account, plus 1 year after erasure | Proof that processing was lawful |
| Audit logs | As long as the record they describe, plus 1 year | Correction history; reference: 1-year minimum |
| Security events (incl. raw IP) | 180 days | Reference: CERT-In rolling logs |
| Sessions | 30 days after expiry / revocation | Recent-login investigation |
| Jobs (finished / cancelled) | 30 days | Debugging |
| Notifications | 90 days | Shows a notice was sent |
| Lessons and lesson files | While the class / school is active | Teacher content, not child data |
| Uploaded files on disk | Deleted together with their `lesson_files` row | Avoids orphaned files |
| Application log lines | 30 days; ids only, no personal details | Logs are a store too (part C) |
| Browser storage (offline queue, cache) | Cleared on logout and account switch; a queued item removed once the server confirms or rejects it | Server cannot reach it; shared browsers (INC-006) |
| School export file | Never stored on the server (streamed) | 1.17b |
| Backups | Rolling 30 days | Recovery window (Level 2, part J) |

Known limitation: control should pass from guardian to student at 18
(reference), but only an age band is stored, not a birth date, so the
birthday cannot be detected precisely. Not fixed by storing birth dates
(data minimisation).

#### 1.17e Recovery after corruption (planned for Level 2, part J; deferred)

Deepam's view: data lost since the last backup has no solution; data
restored that should not be there is the real problem. Refinement: some
lost data becomes wrong data (a lost consent withdrawal restores
"granted").

- After a restore, re-establish every change that reduced rights or data
  since the backup:
  - erasures, consent withdrawals, account disables, role downgrades,
    teacher-class removals, guardian-link revocations → replayed from an
    external journal;
  - sessions → revoke all after restore (everyone logs in again);
  - 90-day deletions and retention purges → re-run the purge job (rule- and
    date-based, so it repairs itself);
  - mark corrections → lost; mark all reports stale so none mixes old and
    new scores;
  - audit / security evidence → copies shipped outside the database.
- External journal: one append-only file, not a second database (it is
  tiny, append-only and read only during restore; a live replica would copy
  the corruption too). Written by the job queue (event row in the same
  transaction as the change, then copied out). Each line holds ids, event
  type and time, plus the previous line's hash (tamper-evident).
  Sandbox: a separate Docker volume (same physical disk — stated
  limitation). GCP: Cloud Storage bucket with versioning and retention
  lock.
- Also protects the seed importer from re-creating erased students.
- Residual risk: an event committed seconds before corruption, not yet
  copied out, is missing from the journal.
- Level 1 position: documented limitation — an erased child could reappear
  if a backup older than their erasure were restored.

### 1.18 Assessment items and answer keys: two tables

Decision: `assessment_items` (the questions) and
`assessment_item_answer_keys` (the correct answers), so answer keys are
never in the rows used to show an assessment.

- `points` is on `assessment_items`: students are told what each question is
  worth. `assessment_item_answer_keys` holds only the answer key.
- `assessment_item_answer_keys` has one row per item: `item_id` is both its
  primary key and a foreign key to `assessment_items` (one key per item).
- Only the marking code reads `assessment_item_answer_keys`; marks are
  computed on the server (5 items × 20 points in the seed).
- Defence in depth: the separate table makes the default safe (a query for
  an assessment cannot pick up keys by accident); the per-role field
  allowlist in code is the second layer. A test asserts that no
  student-facing response contains an answer key.
- Student responses use an explicit allowlist of fields per role, so a new
  column is hidden by default.
- Code check: every item must have an answer row; items and their answers
  are created in one transaction (the schema cannot require the reverse
  side of a one-to-one).

### 1.19 Optimistic concurrency on submissions

Decision: submissions carry `version`, `last_updated_by` (FK to `users`,
Deepam's addition) and `updated_at`; updates use optimistic concurrency, and
every change is audited in the same transaction.

- Only teacher corrections update a submission. Students never edit a
  submitted attempt: a resend is a retry and different work under the same
  key is a 409 conflict (1.11, e.g. OFF-003).
- The client sends the version it saw. The server runs
  `UPDATE ... SET ..., version = version + 1, last_updated_by = :actor,
  updated_at = now() WHERE id = :id AND version = :seen_version`.
- 1 row changed → success. 0 rows changed → 409 "changed by someone else;
  reload and try again"; nothing is overwritten.
- In the same transaction, an `audit_logs` entry records the old and new
  values, reason, actor and version change (1.15). `last_updated_by` and the
  audit entry are written together or not at all.
- Rejected: last write wins (silently loses a correction — forbidden by the
  product rules); pessimistic locking (a lock held while a page is open
  cannot work across web requests or offline devices).

### 1.20 Lessons and uploads: narrow Option B

Decision: lesson text plus validated attachments stored on local disk.

- Data check: the dataset has no lessons, files or upload fields. Lessons are
  synthetic local fixtures (per the incident file's instructions), including
  the INC-007 executable-content test text.
- Requirements driving it: part F ("oversized uploads", "upload validation",
  "reject ... unsafe uploads"); INC-007 (untrusted lesson text); Content
  Studio (teacher-uploaded lessons owned by school and class).
- `lessons`: id, school_id, class_id, author user_id, title, body (text),
  created_at. The body is what INC-007 and the mock AI use.
- `lesson_files`: id, lesson_id, school_id, original name, stored name,
  content type, size, checksum. Access is inherited from the lesson's school
  and class through the same `can()` check.
- Narrow scope (types and size revised in 1.29 C15):
  - allowlist of file types and one size limit,
    enforced before the whole file is read;
  - type checked from the file's actual contents, not its extension or the
    browser's claimed type;
  - stored under a random name, outside anything the web server serves
    (blocks path traversal and direct access);
  - downloads sent with `Content-Disposition: attachment` and
    `X-Content-Type-Options: nosniff`, so the browser never runs them;
  - attachments are never parsed or given to the AI.
- Why disk over database (Option C): keeps the database small and maps to
  Cloud Storage on GCP; backups must include the upload folder.
- Rejected: text-only lessons (Option A) — never stores or serves a file, so
  it cannot show defences against disguised files or path traversal.

### 1.21 Login abuse protection

Decision: failed logins are logged in `security_events`; throttling is by
account + IP (after N failures within a time window, attempts are rejected
for a short cooldown, with no permanent lock); the guardian(s) are emailed
when a cooldown is activated.

- Throttling counts recent `login_failed` events in `security_events`, so
  that table needs an index on (event type, account/IP, time).
- Failed logins for unknown emails have no user to link to: the attempted
  identifier is stored as a hash, not in plain text (privacy-safe logs).
- Guardian email applies to student accounts and goes only to verified
  guardians. In the sandbox it is simulated (written locally, never sent).
  The project may not contact real addresses.
- Rejected: a lock counter on `users` (anyone who knows a child's email
  could lock the account out).

### 1.22 Consent purposes: fixed columns, three states each

Deepam's rule: if consent purposes can change, store a list; if they are
fixed, use one column per purpose.

Applied: the product context fixes exactly three purposes for this exercise
(tutoring, assessment processing, learning analytics), and adding a purpose
would need new enforcement code anyway, so they are fixed columns on
`consents`: `tutoring`, `assessment_processing`, `learning_analytics`.

Each column has three states (Deepam, replacing booleans), named as in the
brief: `pending`, `granted`, `withdrawn`.

- A purpose is allowed only when its column is `granted`. `pending` (never
  given) and `withdrawn` (given, then revoked) both block it; the
  difference is kept for history and display.
- Consent is per purpose: a guardian can grant tutoring and refuse
  analytics.
- Import mapping from the dataset's single status: pending / granted /
  withdrawn → the same value in all three columns.
- No overall `status` column: it would duplicate the three purpose columns.
  An overall label, when the UI needs one, is derived in code.

### 1.23 Report recomputation: event-driven

Decision: event-driven. This also settles queued work: a `jobs` table in
Postgres.

- A correction's transaction marks the student's report stale and inserts a
  recompute job. Both commit or neither does, so the event cannot be lost
  and a failed correction leaves nothing behind.
- A worker picks up pending jobs (`SELECT ... FOR UPDATE SKIP LOCKED`) and
  re-checks consent right before running.
- When `learning_analytics` is not `granted`, pending recompute jobs for that
  student are cancelled (INC-005's queued task) and the report stays stale.
- When a guardian grants `learning_analytics` again, a stale report is
  queued for recomputation automatically.
- UI (Deepam): when consent is not granted or withdrawn, the UI shows that a
  report recalculation is pending and why, so a stale report is never shown
  as current.
- A stale report marked as such is not an inconsistent report; the brief's
  concern is a report that silently shows wrong numbers.
- Rejected: periodic scanning (reports stale for up to the scan interval;
  no queued item for a consent withdrawal to cancel).

### 1.24 Simulated emails: notifications table + log line

Decision: simulated emails (e.g. guardian alert when a login cooldown
starts) are written to a `notifications` table and also as an application
log line. Tests assert on the `notifications` table. Nothing is sent.

- The log line must not contain the child's personal details (privacy-safe
  logs); it references ids only.

### 1.25 Student data kept

Decision: keep `display_name`, `email` and `age_band`.

- `email`: login (on `users`). `display_name`: teacher class lists.
  `age_band`: age-appropriate handling (Level 2, part G). Already minimal:
  a band (e.g. 13–15), not a date of birth.
- Masked in exports, never written to logs.

### 1.26 Untrusted dataset events

Decision: the 100 `security_events` are imported, marked as seed
observations (for detection demos); the 30 `offline_events` are not
imported but replayed through the API in tests (e.g. INC-004), so they pass
the same validation as real requests.

### 1.27 Guardian verification: empty until verified

Decision: a `guardian_students` link row is created when an adult claims to
be a child's guardian, with `verified_at` and `verified_by` empty; they are
filled in when someone with authority (e.g. the school admin) confirms it.

- Every guardian check is "link exists AND `verified_at` is set". An
  unverified adult (INC-010) is denied.
- Only verified guardians can see a child's summary or change the child's
  consent.
- Seed: every dataset guardian is already verified, so the importer sets
  `verified_at` from `relationship_verified_at`.

### 1.28 Choices made while drafting the schema (delegated to Claude)

Deepam asked Claude to draft [SCHEMA.md](SCHEMA.md) and resolve open choices
along the way. Each is listed here for Deepam's review; any can be reversed.

| # | Choice | Reason |
|---|---|---|
| C1 | `text` ids; seed rows keep dataset ids, new rows get prefix + UUID; logs/queues use `bigint` identity | Dataset ids stay recognisable in tests and evidence; UUIDs can't be guessed or enumerated |
| C2 | All times `timestamptz` in UTC | Avoids time-zone bugs; brief's baseline is UTC |
| C3 | Fixed value sets as `text` + CHECK, not Postgres enum types | Same safety, easier to change in a migration |
| C4 | Every foreign key `ON DELETE RESTRICT` for now | Nothing disappears by accident until deletion/retention is decided (1.17) |
| C5 | Passwords hashed with Argon2id (`argon2-cffi`) | Current recommended password hash; established library (brief: no custom crypto) |
| C6 | `users.status` (active / disabled) | Lets an admin disable an account; login and every request check it |
| C7 | `platform_admins` table kept with only `user_id` | Every role has a profile, so the profile/role check (1.13b) is uniform |
| C8 | `verified_by` may be empty when `verified_at` is set, only for seed links | The dataset gives a verification time but no verifier; inventing one would be false provenance |
| C9 | `consents` has no `school_id` | Consent belongs to the child and guardian and moves with the child (agreed earlier) |
| C10 | With several guardians, a purpose is allowed only if every consent row has it `granted` | Most protective: any one verified guardian can stop processing |
| C11 | `assessment_items.prompt`, seeded with placeholders | The UI needs something to show; the dataset has no question text |
| C12 | A submission without `assessment_processing` consent is rejected, not stored ungraded; dataset `status` / `max_score` dropped | Storing the answers is itself processing; keeps one state (graded) |
| C13 | A report covers the student's submissions in their **current** school; a transfer marks it stale; `ai_interactions` and reports use a plain FK to students | A composite key to `students(user_id, school_id)` would block transfers (same reason as 1.7). Refines 1.12 ("all submissions" → "all submissions in the current school") and 1.5 |
| C14 | Dataset `session_id` on AI interactions renamed `conversation_id` | Avoids confusion with login sessions |
| C15 | Upload limit 5 MB; PDF and PNG only *(superseded in 1.29)* | Narrow scope (1.20); large enough for a worksheet |
| C16 | Session tokens: 32 random bytes (`secrets`), stored as SHA-256 hash | A leaked table exposes no usable tokens; a fast hash is safe because the token is random, unlike a password |
| C17 | At most one pending job per student and kind (partial unique index) | Repeated corrections don't pile up duplicate recomputes |
| C18 | `notifications` stores a template name and ids, no message body | Keeps personal details out of the outbox |
| C19 | `security_events.category`: authentication / authorisation / integrity / abuse / privacy | Part F asks to distinguish authentication, authorisation and integrity failures |
| C20 | Login email and client IP in security events stored as HMAC (keyed hash) | Throttling can still match repeats, but the log doesn't hold plain emails or IPs; the key is a server secret |

Count: the schema has 25 tables (see SCHEMA.md), up from the original 15
entities: `users`, `sessions`, two join tables, `assessment_items`,
`assessment_item_answer_keys`, `lessons`, `lesson_files`, `jobs`,
`notifications` were added by the decisions above.

### 1.29 Review of the drafting choices (Deepam)

Decided:

- **C13 revised: learning reports belong to the student only.** Deepam: the
  report is associated with the student irrespective of school, and spans
  classes. Data check: reports have no `school_id`; each covers several
  subjects (all 20) within the student's one class. `learning_reports` has no
  `school_id`; it covers all of the student's submissions. Access goes
  through the student's current school/class. Known consequence: after a
  transfer, the new school's staff see a report that includes marks from
  the old school (aggregate only, not the old submissions themselves).
- **C12 confirmed with detail:** a submission without
  `assessment_processing` consent is dropped mid-request and not stored; an
  `audit_logs` entry records that it was rejected (without the answers); the
  client is told, and keeps the work locally so it can be submitted later
  (e.g. if consent is given, or an exception is granted after the deadline).
- **C10 confirmed as policy:** a purpose is allowed only if every linked
  guardian's consent row has it `granted`. Not stated in the documents
  (the data has one guardian per child), so it is an assumption. Checked in
  code before every restricted operation (submission, tutoring, analytics
  jobs).
- **C4:** stays as RESTRICT until deletion/retention is decided, last.
- **C16 confirmed:** the client receives the raw token; the server stores
  only its hash and hashes the presented token on each request to look it
  up.
- **C20 revised:** client IP is stored as-is (`inet`), so attacks from many
  addresses (e.g. a simulated DDoS) can be analysed by address and range.
  The attempted login email stays hashed (users sometimes type a password
  into the email field). Raw IPs are personal data: `security_events` access
  is restricted to admins, and its retention is part of 1.17.

- **C5 confirmed:** no separate salt column. Argon2id generates a random
  salt per password and stores it inside the hash string in
  `password_hash`.
- **C15 revised (assumption — the documents give no size or file types):**
  allowed types PDF, PNG, DOCX, PPTX, XLSX; size under 15 MB.
  - "PPT" is taken as PPTX (the modern format). Legacy binary `.ppt` is not
    accepted: it is hard to validate and can carry macros.
  - DOCX/PPTX/XLSX are ZIP archives: checked by contents (ZIP signature plus
    the expected Office part), macro-enabled content rejected, and the
    unpacked size bounded while inspecting (zip-bomb protection).
- **C10 clarified:** yes, one guardian's withdrawal halts that purpose even
  if other guardians still consent.

- **C13 refined: one report per student per academic year.**
  `UNIQUE (student_id, academic_year)`; the year is derived from each
  assessment's `published_at`. Past years' reports are kept separately.
- **C1 revised: readable `XXX-NNN` ids generated by Postgres sequences.**
  - Each entity table has its own pattern as a CHECK, e.g.
    `id ~ '^SUB-[0-9]{3,}$'` (3 or more digits, so it does not stop at 999),
    plus the primary key's uniqueness.
  - New ids come from a sequence per table:
    `DEFAULT 'SUB-' || lpad(nextval('sub_seq')::text, 3, '0')`. No race
    between simultaneous inserts.
  - The importer keeps dataset ids and moves each sequence past the highest
    seeded number.
  - `users` ids use the role's prefix (STU, TCH, GRD, ADM, PLT), one sequence
    per prefix. Assessment items are `<assessment id>-Q<position>`, built
    from the unique position (no sequence needed).
  - Operational and log tables (`sessions`, `jobs`, `notifications`,
    `audit_logs`, `security_events`) keep sequential `bigint` ids.
  - Trade-off accepted: sequential ids are guessable; every access still
    goes through `can()`, so a guessed id returns "forbidden".

### 1.30 Academic year rule (delegated to Claude, for review)

- **C21:** the academic year runs **1 April – 31 March** (the usual Indian
  school year, e.g. CBSE), labelled like `2026-27`. An assessment published
  on 2026-11-17 belongs to `2026-27`. All seed data falls in `2026-27`.
- **C22:** new tables without a dataset prefix use `LSN-` (lessons) and
  `FIL-` (lesson files).

## 2. Implementation foundations

### 2.1 Schema setup: one `schema.sql`

Decision: a single SQL file creates all tables, constraints, indexes and the
two database roles (owner, app — 1.16). A setup script applies it before
seeding. No migration tool. *(Revised in 2.4: `schema.sql` is generated from
the ORM models; roles and permissions move to `grants.sql`.)*

### 2.2 Session token: HttpOnly cookie, CSRF check, XSS safeguards

Decision: the session token travels in an `HttpOnly`, `Secure`,
`SameSite=Strict` cookie, with a CSRF check (custom header required on
state-changing requests). Deepam's addition: stronger XSS safeguards, by
making everything users enter on the platform non-executable:

- React renders user content as text only (no `dangerouslySetInnerHTML`);
  lesson bodies are shown as plain text (INC-007).
- A Content-Security-Policy that forbids inline scripts.
- Uploaded files are downloaded with `Content-Disposition: attachment` and
  `nosniff` (1.20), never rendered inline.
- Rejected: bearer token held by JavaScript (any XSS could read it; a reload
  loses it unless stored where XSS can read it).

### 2.3 Local run: Docker Compose

Decision: one `docker compose up` starts Postgres, the API, the worker and
the frontend. Matches the brief's Docker preference; evaluators get the
same setup.

### 2.4 Database access: SQLAlchemy ORM as the source of truth

Decision: the schema is defined once, in SQLAlchemy 2.x ORM models.
(Revises 2.1: `schema.sql` is now generated, not hand-written.)

| Piece | Role |
|---|---|
| ORM models | Single source of truth for tables, keys, CHECKs, partial indexes, id sequences |
| `schema.sql` | Generated from the models and committed, so the whole schema can be read in one file; a test regenerates it and fails if it differs (drift check) |
| `grants.sql` | Hand-written: database roles (owner, app) and permissions — the app role gets INSERT + SELECT only on `audit_logs` and `security_events` (1.16). The ORM cannot express permissions |
| `seed.py` | Validates the dataset and loads it through the models; creates local demo accounts with test passwords (Argon2id) |
| `lazy="raise"` on every relationship | Related rows are never loaded implicitly; an accidental load fails loudly instead of leaking data (e.g. answer keys) |

- SQL injection: ORM queries are parameterised, as plain SQL with bound
  parameters would be.
- Query logging (`echo=True`) can show the exact SQL any endpoint runs.
- Considered: plain SQL with psycopg (equally safe and fully visible, but
  Deepam preferred the ORM to take database-layer management out of the
  active work area); SQLAlchemy Core.

### 2.5 Seeding and scenario demos

Decision: `seed.py` populates the database, and also prepares each scenario
demo.

- Baseline: the dataset, validated and imported (seed observations of
  `security_events` included; `offline_events` kept for replay, 1.26).
- Scenario fixtures: what the dataset lacks is created locally (e.g. the
  INC-007 lesson with its harmless test marker, an unverified adult for
  INC-010).
- Reset: the brief requires preserving baseline data and using disposable
  copies for destructive tests. The seeded baseline is kept as a template
  database; each test or demo runs on a fresh copy
  (`CREATE DATABASE … TEMPLATE baseline`), so nothing destructive touches
  the baseline.

### 2.6 Permission matrix

The brief requires a permission matrix for all roles and verified guardian
links. See [PERMISSIONS.md](PERMISSIONS.md) — drafted by Claude from the
business rules and decisions above; approved by Deepam, including P1–P8.

## 3. Implementation choices (made by Claude while building, for review)

### 3.1 Foundations and feature 1 (login / logout)

| # | Choice | Reason |
|---|---|---|
| D1 | Ids are generated in code by `app.repositories.ids.next_id`, which takes the next number from the prefix's Postgres sequence (not a column default) | `users` ids depend on the role (STU/TCH/…), so one mechanism for every table; still race-free; the format CHECK stays in the database |
| D2 | No `relationship()` attributes at all; every join is explicit | Stronger than `lazy="raise"`: nothing can load implicitly. If one is ever added it must use `lazy="raise"` |
| D3 | `jobs.school_id` removed | Reports are no longer school-owned (1.29 C13), so a report job has no school |
| D4 | `schema.sql` is generated in a fixed order (sequences; tables parents-first; each table's indexes sorted by name) | Byte-for-byte stable output, so the drift test is reliable |
| D5 | Database setup is an explicit command (`docker compose run --rm tools python -m app.tools.setup_db`); `docker compose up` never wipes data | Rebuilding is destructive; it should never happen by accident |
| D6 | The API container receives only the app role's password; owner credentials go only to the `tools` service (setup, seeding, tests) | Least privilege: a compromised API cannot alter logs or the schema |
| D7 | All 45 seeded demo accounts use one local `DEMO_PASSWORD` from `.env`, each hashed with its own salt | Evaluators can sign in as any role; no credential is in the code |
| D8 | Login failures (unknown email, wrong password, disabled or erased account) return one message; an unknown email is checked against a dummy hash; emails are case-insensitive | Response text and timing do not reveal which accounts exist |
| D9 | Logging in revokes any session the browser already holds | Shared browser (INC-006): the previous child's session dies when the next person signs in |
| D10 | CSRF check: header `X-BIKI-CSRF: 1` required on every non-GET request, including login | A cross-site form cannot set it; also blocks login CSRF |
| D11 | Every authenticated request refreshes `last_seen_at`; the absolute expiry is never extended | Implements idle vs absolute timers (1.14) |
| D12 | Tests run in Docker against real PostgreSQL, each on a fresh copy of the baseline template, with an injected clock | Real execution, no mocks; expiry tested without waiting |
| D13 | `GET /auth/me` (feature 6) built together with feature 1 | Needed to test that sessions expire and stay alive with activity |
| D14 | Feature 2's "revoke all" is one service function (`revoke_all_sessions`) with a single bulk UPDATE; exposed now only as the user's own "sign out everywhere" (`POST /auth/logout-all`) | Admins revoking other users' sessions needs the policy check (feature 8); account disable (feature 5) and incident containment (part I) will call the same function |

### 3.2 Layered architecture: API → service → repository (Deepam)

Decision: the backend follows a layered architecture; each layer calls only
the one below it.

```
backend/app/
  api/           HTTP only: routes, request/response schemas, cookies,
                 status codes, CSRF and session dependencies
  services/      business rules; owns transactions (commit); no HTTP, no SQL;
                 failures are plain exceptions the API turns into responses
  repositories/  every database query; stage changes, never commit
  models.py      tables (ORM), the schema's source of truth (2.4)
  core/          shared helpers: config, db engine, clock, passwords,
                 academic year
  tools/         one-off commands: setup_db, seed, schema_dump
```

- Enforced by `tests/test_architecture.py`: `api` may not import
  repositories or build SQL; `services` may not import FastAPI or build SQL;
  `repositories` may not import FastAPI, services or api.
- Rejected: two layers (queries inside services) — fewer files, but queries
  scattered and rules mixed with data access.

### 3.3 Feature 3: login throttling

| # | Choice | Reason |
|---|---|---|
| D15 | Limits: 5 failures per account + IP, or 20 failures per IP across accounts, within 15 minutes; then attempts are refused (429, `Retry-After: 900`) until old failures leave the 15-minute window | Common baseline values; numbers live in `throttle_service.py` for Deepam to adjust |
| D16 | Throttled attempts are logged as `login_throttled` and do not count as failures; the password is not checked while throttled | Waiting is always enough to recover (no permanent lock-out of a child); a throttled attempt reveals nothing about the password |
| D17 | Same behaviour and message for unknown emails; the email is stored only as HMAC-SHA256 with `LOG_HMAC_KEY` | No account enumeration; no plain emails in logs (1.29 C20) |
| D18 | Client IP is the socket's peer address only; `X-Forwarded-For` is ignored | A client can forge forwarding headers; behind a real proxy this would be configured explicitly |
| D19 | Guardian alert only for student accounts, only to verified guardians, only on the failure that starts the cooldown | Matches 1.21 without spamming guardians on every further attempt |
| D20 | Successful logins are also recorded (`login_succeeded`) | Needed later for incident timelines (Level 2, part I); holds no personal data beyond the account id |

### 3.4 Feature 7: no caching

| # | Choice | Reason |
|---|---|---|
| D21 | `Cache-Control: no-store` (plus `Pragma: no-cache`) on **every** API response, errors included, via one middleware | Every response is personal; one global rule cannot be forgotten on a new endpoint. The browser-side cache (offline queue, cleared on logout) is the frontend's part (1.17d) |

### 3.5 Denied record requests return 404 (Deepam)

Decision: when a user asks for a record they may not see, the API answers
**404 Not Found**, exactly as if the record did not exist.

- "Doesn't exist" and "not yours" are indistinguishable, so probing ids
  (e.g. `LIR-012`, `LIR-013`, or another school's students) reveals nothing.
- The denial is still recorded in `security_events` (category
  `authorisation`, event `access_denied`), so admins see the real reason.
- Rejected: 403 (honest and easier to debug, but confirms the record
  exists).
- Scope: applies to reading or acting on a specific record. Actions with no
  record (e.g. a student calling a teacher-only endpoint) still get 403.

### 3.6 Feature 8: the permission check

| # | Choice | Reason |
|---|---|---|
| D22 | `services/policy.py` is pure (no database, no HTTP): `PERMISSIONS` maps role → action → scope, mirroring PERMISSIONS.md; `can()` checks role then scope | The whole matrix can be read in one place and tested without a database |
| D23 | The Actor (school, current class, teacher's classes, guardian's verified children) is loaded from the database once per request by `authz_service.load_actor` | Attributes come only from server-side facts (brief B: never trust client fields) |
| D24 | A missing attribute never matches (e.g. a record with no `school_id` is not "in" any school) | Prevents `None == None` accidentally granting access |
| D25 | Break-glass scope is denied outright until feature 12 adds the justified, audited path | No half-built exceptional access |
| D26 | Every denial (404 or 403) writes an `access_denied` security event (category `authorisation`, target `action:kind:id`) | Admins see the real reason behind a 404; input for detection (Level 2, part I) |

### 3.7 Features 9–11: scoped reads, response fields, strict requests

| # | Choice | Reason |
|---|---|---|
| D27 | Read routes: `GET /students`, `/students/{id}`, `/students/{id}/results`, `/students/{id}/reports`, `/submissions/{id}`, `/reports/{id}` | The minimum the brief's flows need (role-specific records, result history) |
| D28 | List routes narrow by scope in the query (own / classes / children / school), then re-check every row with `can()` | The list can never show more than the policy allows, even if a query is wrong |
| D29 | Resource attributes: student and report → the student's current school/class; submission → issuing school and the assessment's class | Applies 1.7 and 1.29 C13: after a transfer, old marks stay with the school that issued them |
| D30 | `/students/{id}/results` checks the student first, then filters each submission with `can()` | A new school's teacher sees the student but not the old school's marks (tested) |
| D31 | Response models are allowlists; no model contains email, age band, answer keys or password hashes; answers only in `SubmissionDetail` | Fields cannot leak by accident (brief C: unnecessary personal fields absent) |
| D32 | Record ids in paths must match their format (e.g. `^STU-[0-9]{3,}$`), else 422 | Malformed or injection-shaped input never reaches a query |
| D33 | All request bodies extend `StrictRequest` (`extra="forbid"`); a test reads the OpenAPI description and fails if any body accepts unknown fields | Client-supplied role/school/score fields are rejected, and new endpoints cannot forget it |

### 3.8 Features 4 and 5: provisioning and disable

| # | Choice | Reason |
|---|---|---|
| D34 | No self-registration route exists; every account is created by an admin | Nobody can create an account or a role for themselves (brief A) |
| D35 | A new account gets a random temporary password, returned once to the creating admin; only its hash is stored | No email is sent in the sandbox; the admin hands it over out of band. (A forced change on first login is not built yet) |
| D36 | The new account's school comes from the class (students) or the admin's own school (teachers), never from the request | Brief B: never trust client-provided tenant fields |
| D37 | Account emails must end in `@example.invalid` | Sandbox rule: synthetic people only; a real address is rejected (422) |
| D38 | School admins may disable students and teachers of their own school only; the platform admin may disable anyone; nobody may disable themselves | Least privilege; a school admin cannot lock out a peer admin; no self-lockout |
| D39 | Disabling revokes all the account's sessions in the same transaction and requires a reason, stored in the audit entry | The effect is immediate and justified |
| D40 | Repeating an assignment or a disable is a no-op returning success | Safe retries |
| D41 | Business-rule refusals (e.g. disabling yourself) are also recorded as `access_denied` events (`authz_service.forbid`) | Every refused privileged action is visible to admins |
| D42 | No re-enable route yet | Not required by the brief; can be added the same way if needed |

### 3.9 Role changes: staff roles only (Deepam)

Decision: the platform admin may switch an account between **teacher** and
**school admin** within the same school, never their own account. Student
and guardian roles never change.

- Narrows P6 (only the platform admin changes roles) to a scope that is
  safe and testable.
- Rejected: immutable roles (strictest, but replaces P6 and forces new
  ids); any role to any role (a child account could become staff).

Implementation choices (Claude, for review):

| # | Choice | Reason |
|---|---|---|
| D43 | The profile row is swapped in one transaction with the role; a teacher's class links are removed on promotion; a demoted admin starts as a teacher with no classes | The profile/role code check (1.13b) stays true; a school admin assigns classes explicitly |
| D44 | Becoming a teacher requires a `display_name` (school admin profiles have none) | The teacher profile needs one |
| D45 | A teacher who still authors lessons cannot be promoted (409) | Lessons reference the teacher profile (RESTRICT); content ownership must be handed over first |
| D46 | The account keeps its id (e.g. `TCH-001` as a school admin) | Ids are stable references for the audit trail, not role labels |
| D47 | All the account's sessions are revoked on a role change | New privileges apply only after a fresh login |

### 3.10 Break-glass access (Deepam: "use your suggestion")

Decision: the platform admin's exceptional access to a child's records
(product context: "justified and audited") works as follows.

- **Justification:** required free text (20–500 characters) plus an
  incident reference (e.g. `INC-011`).
- **Time limit:** each grant covers **one student** for **30 minutes**, then
  expires on its own. Nothing is open-ended.
- **Read only:** break-glass allows viewing, never changing records.
- **Audit:** the grant and every record viewed under it are audit entries.
- **Alert:** the student's school admin(s) get a notification when access
  starts, so a second person always knows.

Implementation choices (Claude, for review):

| # | Choice | Reason |
|---|---|---|
| D48 | A grant is stored as an audit entry (`break_glass.granted`), not a separate table | The app cannot edit or delete it (append-only, 1.16); no schema change; expired grants remain as evidence |
| D49 | The platform admin's Actor carries the students with a grant from the last 30 minutes; the `break_glass` scope matches only those | Same `can()` check as every other role; expiry is just a time filter |
| D50 | Break-glass scope is attached to view actions only | Read only by construction: no change action can match it |
| D51 | Every record opened under a grant writes `break_glass.viewed` (kind and id) | The access trail can be reconstructed record by record |
| D52 | All school admins of the student's school are notified (`break_glass_access` notification template added) | A second person always knows; the dataset has one admin per school |
| D53 | `/students` stays empty for the platform admin even with a grant | Break-glass opens a named student, not browsing |

### 3.11 Features 13 and 14: guardian links and consent

| # | Choice | Reason |
|---|---|---|
| D54 | A claim always answers 202 with the same body, whether the student exists, was already claimed, or is new | Claiming cannot be used to discover student ids |
| D55 | Verification is done by the school admin of the student's school (a simulated identity check) and audited; reject deletes a pending claim; a verified link cannot be rejected (409) | Brief C: simulated guardian verification; verified links are removed only by retention rules (1.17d) |
| D56 | A guardian's consent row is created on their first change; until then a newly verified guardian has no row and does not alter the effective state | Verification alone should not suddenly block a child's learning |
| D57 | Every change states all three purposes as granted or withdrawn; "pending" cannot be set | Unbundled, explicit consent (reference: no bundled or implied consent) |
| D58 | Visibility: school admins see every guardian's row; a guardian sees only their own row; students and teachers see only the effective state | Co-guardians' individual decisions stay private (e.g. separated parents); P5 |
| D59 | Consent history is the audit log: `consent.changed` with before/after, actor (the verified guardian) and time | 1.15; provenance required by the product context |
| D60 | No route creates guardian accounts; existing guardians claim children | Guardian onboarding is not in the brief's flows. Known gap: a new guardian account would need an admin route like 3.8 |

### 3.12 Section D, academic integrity (Deepam: build D before 15–16)

Order: section D first, because consent enforcement (15) and withdrawal
effects (16) need submissions and the report queue to exist.

| # | Choice | Reason |
|---|---|---|
| D61 | Assessment routes: list, detail (questions and points), and a separate answer-keys route for teachers of the class | Keys never travel with the questions; P1 keeps them from school admins |
| D62 | Check order: enrolment → retry key → published → consent → attempt limit → score → insert | A genuine retry is answered from what is stored even if consent was withdrawn afterwards (no new processing happens) |
| D63 | Outcomes: 201 created, 200 already stored, 409 conflict / attempt limit / not open, 403 consent required, 404 not enrolled, 422 bad input | Explicit outcomes the offline queue can act on (brief E) |
| D64 | If two requests race, the database unique keys are the last line of defence; the loser is answered as a retry (same key) or 409 (attempt taken) | The schema guarantees no duplicate even if the code is wrong |
| D65 | Answers: a map of item id → one capital letter; unanswered items score 0; unknown items → 422 | Matches the dataset; keeps marking simple |
| D66 | Without consent, only an audit entry with the retry key is written (no answers) | C12: storing answers would itself be processing |
| D67 | Normal submissions are not audited; the submission row is its own record | Audit is kept for sensitive operations (corrections, consent, privilege) |
| D68 | Report stale flag and recompute job are written in the submission's transaction (`report_service.mark_stale_and_queue`); a test forces a failure and checks nothing is left behind | Brief D: a failed write leaves no partial result or inconsistent report |
| D69 | Corrections are a separate route (`POST /submissions/{id}/corrections`) taking the new score, a reason (10+ characters) and the version the teacher saw | Explicit, reviewable action; the version makes conflicts detectable (1.19) |
| D70 | Corrections are allowed whatever the consent state | They keep the school's official record accurate; they are not new processing of the child's data. The report recompute still checks analytics consent (feature 25) |
| D71 | The conditional UPDATE (`WHERE version = expected`) decides conflicts; 0 rows changed → 409 and nothing is written | No locks held between reading and saving |
| D72 | One student's submissions are serialised by locking the student row `FOR NO KEY UPDATE` (instead of the `FOR SHARE` lock in 1.7) | Found by the concurrency test: with only a shared lock, a resend arriving while the original was being saved could pass the retry check, then count the original's attempt and wrongly get "attempt limit reached". The test (8 identical requests × 3 students) failed 4/4 runs before the fix and passed 5/5 after. Foreign-key checks from other tables are not blocked by this lock mode |
| D73 | The worker processes one job per transaction: claim (SKIP LOCKED) → consent check → effect → status, committed together; on error the effect is rolled back and the job marked `failed` with the error's name only | No half-done jobs; no personal data in `last_error` |
| D74 | Report recompute = mean of the student's official scores in that academic year, rounded to 2 decimals; version + 1; a report is created if the year has none yet | Matches the dataset's rule (1.12, C13) |
| D75 | Unknown job kinds are marked `failed`; `delete_purpose_data` jobs arrive with feature 16 | Explicit rather than silently ignored |

### 3.13 Feature 16: withdrawal effects (INC-005)

| # | Choice | Reason |
|---|---|---|
| D76 | Effects run on a change of **effective** consent (C10), staged in the consent update's transaction | One withdrawal = one set of effects; nothing is lost if the update fails |
| D77 | Granted → not granted: cancel that purpose's pending recompute jobs; for tutoring and learning analytics, schedule `deletion_notice` at +88 days and `delete_purpose_data` at +90 days | 1.17c: 90-day window (assumption) with the 48-hour notice from the reference |
| D78 | Not granted → granted: cancel scheduled notice/deletion jobs; requeue recompute for stale reports | 1.23: re-grant restores analytics automatically |
| D79 | Deletion jobs run only while the purpose is still not granted; recompute jobs only while granted (re-checked in the worker) | Second line of defence if consent changes by another route |
| D80 | Tutoring → delete the student's AI interactions; learning analytics → delete their learning reports; audit entry records what and how many (no content) | Pseudonymous proof of deletion (1.17a) |
| D81 | Active sessions are not revoked on withdrawal | Consent is checked per action; the learner keeps access to what remains allowed (e.g. viewing results) |

### 3.14 Features 17–21: privacy features

| # | Choice | Reason |
|---|---|---|
| D82 | Guardian summary = profile, yearly reports, official scores and effective consent per verified child, composed from the existing authorised reads; own permission `view_guardian_summary` | "Approved summary" without raw answers or AI conversations; cannot exceed the policy |
| D83 | Teacher exports name the fields they want; any field outside `student_id`, `display_name`, `official_scores` refuses the whole export (403) and writes an `export_rejected` privacy event | Brief C scenario; refusing rather than silently dropping makes the attempt visible |
| D84 | The official-record export contains only submissions issued by the admin's school, as a JSON attachment generated in memory | 1.17b: the school's record, nothing extra; never written to disk |
| D85 | Every export writes an audit entry (fields, row count) and an `export_requested` security event whose count is the row count | Proof without content; the count feeds unusual-export detection (part I) |
| D86 | Own access log (method, path, status, duration) replaces Uvicorn's, which includes query strings | Query strings can carry personal data; paths carry only record ids |
| D87 | A logging filter masks anything shaped like an email on every handler | Safety net: even a future careless log line cannot write a plain address |
| D88 | Responses are "masked" by omission: allowlisted response models (feature 10) never include email, age band or keys, rather than showing them partially | Not sending a field at all is safer than masking it |
| D89 | "Export confirmed" (1.17b) = an `export.official_record` audit entry for that student within the last 24 hours; otherwise erase answers 409 | Concrete, checkable from the append-only log |
| D90 | Erase deletes submissions, learning reports and AI conversations; cancels jobs; revokes sessions; replaces email (`erased-<id>@erased.invalid`), name and age band; sets an unusable password and status `erased` — one transaction | 1.17a pseudonymisation; the id stays so audit entries and keys remain valid |
| D91 | **Conflict resolved:** 1.17d keeps consent rows for 1 year after erasure but removes guardian links at erasure; consent rows reference the links (foreign key), so both are kept until the shell's 1-year purge, and an erased student is filtered out of every student query | The schema cannot hold consents without links; hiding the student achieves the intent (the guardian loses access) — for Deepam's review |
| D92 | A guardian's erasure request is an audit entry plus a notification to the school admins (`erasure_request` template added); it deletes nothing by itself | P8: the school controls export-then-erase |
| D93 | The daily purge runs inside the worker (first loop iteration of each day), as the app role, and records one `retention.purged` audit entry with counts | No extra scheduler; every purge is provable |
| D94 | Security events (180 days) are purged by an owner-role command (`tools/purge_logs.py`), run by an operator | The app role cannot delete log rows (1.16) — deleting logs is deliberately an operator action |
| D95 | **Gap:** audit entries are never purged by the app ("record lifetime + 1 year" in 1.17d is not enforced) | Append-only by design; an owner-role task like D94 would be needed |
| D96 | **Gap:** deleting accounts after 1 year of inactivity, with the 48-hour notice, is not implemented | Needs a last-activity field and a notice flow; the deletion-notice mechanism from feature 16 could be reused |

### 3.15 Section E: web security

| # | Choice | Reason |
|---|---|---|
| D97 | CORS allows one origin (`FRONTEND_ORIGIN`, default `http://localhost:5173`) with credentials, methods GET/POST/PUT, headers `Content-Type` and `X-BIKI-CSRF` | Other sites can neither read responses nor send the CSRF header |
| D98 | Every API response: `nosniff`, `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'…`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`; `/docs` and `/redoc` get a policy allowing the Swagger CDN | API responses are data, never pages; Swagger still renders for evaluators |
| D99 | No HSTS header | The sandbox runs on plain `http://localhost`; HSTS belongs on the HTTPS deployment (GCP mapping) |
| D100 | Lesson text is stored and returned unchanged (no server-side HTML sanitising); safety comes from never treating it as HTML: JSON only, nosniff, deny-all CSP, React renders text | Sanitising text that is never HTML would only corrupt it; the risk is in rendering, so the control is there |
| D101 | The INC-007 fixture (LSN-001, TCH-001, CLS-001) is created by the seed with harmless markers that set `window.__BIKI_INC007_MARKER__` if ever executed | 2.5: scenario fixtures in the seed; gives the browser test something concrete to detect |
| D102 | Role-change tests now promote TCH-002, because TCH-001 authors the fixture (and so, correctly, cannot be promoted: D45) | Test data consistency |
| D103 | Type detection by content with the extension required to match: PDF `%PDF-`, PNG signature, Office = ZIP containing `[Content_Types].xml` and the format's folder (`word/`, `ppt/`, `xl/`) | 1.20 "actual contents"; simple, explainable checks with the standard library (no extra dependency) |
| D104 | Office files rejected if they contain `vbaProject.bin` or a macro-enabled content type, have over 1000 entries, or unpack to over 100 MB (judged from the ZIP directory, nothing extracted) | Macros and zip bombs (1.29 C15) |
| D105 | Size enforced twice: `Content-Length` checked before parsing, and the file read only up to the limit + 1 byte | Early refusal of declared-large uploads; exact limit even if the header lies |
| D106 | Stored under a random 32-hex name with `open(..., "xb")` (never overwrite) in the `uploads` volume; the original name is cleaned to its last component and kept as display text | Path traversal impossible; storage separate from code |
| D107 | Downloads use `Content-Disposition: attachment` (plus the global nosniff and deny-all CSP) | The browser saves the file; it never renders or runs it |
| D108 | Added dependency: `python-multipart` (FastAPI's multipart parser) | Required for file uploads; pinned in `uv.lock` |

### 3.16 Section F: API security

| # | Choice | Reason |
|---|---|---|
| D109 | Custom 422 handler returns only `loc`, `msg`, `type` for each error | FastAPI's default includes the submitted `input`, which echoed passwords back (found and verified before the fix) |
| D110 | Unhandled errors → 500 `{"detail": "internal error", "error_id"}`; traceback logged server-side with the same id | No internals reach the client; errors stay traceable |
| D111 | Body limit 1 MB (15 MB + 64 KB on upload routes), checked on `Content-Length` and by counting bytes as they arrive; over the limit the middleware answers 413 itself | Lying or chunked requests are still stopped; FastAPI would otherwise turn the cut-off into a generic 400 |
| D112 | Global rate limit: 300 requests per minute per client IP, sliding window in process memory, 429 + `Retry-After`, one `rate_limited` abuse event per IP per window | Simple and explainable; limitation: per process and reset on restart — a shared store (Redis, or Cloud Armor on GCP) for multiple instances |
| D113 | Integrity failures recorded as `integrity` events: `conflicting_submission`, `attempt_limit_reached`, `stale_correction` (via `security_event_service`) | Part F: authentication, authorisation and integrity failures are told apart; input for detection (part I) |
| D114 | The tutor is a mock with fixed replies per mode (`learn`, `challenge`, `research`); no real model is called | Brief: mock AI is sufficient and private data must not go to external AI services |
| D115 | Tutor checks: student only → tutoring consent now (403, nothing stored) → 5 per minute and 100 per day per student, counted in the database (429 + `tutor_rate_limited` abuse event) | Consent per request (INC-005 active session); limits survive restarts and multiple processes |
| D116 | Conversation history: the student only; platform admin only under break-glass (audited); guardians and teachers get 404 | Product context and P4: private by default |
| D117 | Secrets have no defaults: a missing variable raises at first use; tests check placeholders in `.env.example`, `.env` git-ignored, and no hardcoded secrets in code or compose | Fail fast; nothing usable leaks through the repository |
| D118 | The `tools` container mounts the repository read-only at `/repo` (`REPO_ROOT`) | Repository checks can run inside Docker like every other test |
| D119 | Dependency audit: `pip-audit --local` inside the tools image (the exact packages from `uv.lock`), output saved to `evidence/dependency-audit.txt`; `npm audit` added with the frontend | Brief F and SUB: assess dependency vulnerabilities, keep raw results |

### 3.17 Edge-case review (Deepam: "think about edge cases")

A review of the backend against the decisions above. Each fix below has a
test in `tests/test_edge_cases.py` that **failed before the fix** and passes
after.

| # | Problem found | Fix |
|---|---|---|
| E1 | Decision 1.13b (one guarded profile-creation function + test) was **never implemented**: profiles were created directly in six places | `account_service.add_profile` refuses a profile whose table does not match `users.role`; every path uses it, the seed included |
| E2 | A successful login did not reset the failure count: 4 typos, a success, 1 more typo → locked out for 15 minutes | Per-account failures count from the later of 15 minutes ago and the last successful login on that IP (the per-IP count is unchanged) |
| E3 | The academic year was computed in UTC: an assessment published at 00:30 IST on 1 April fell into the previous year | The year boundary is computed in Indian time (UTC+05:30, no daylight saving) |
| E4 | Race between the report worker and a teacher correction: the worker could save old numbers and clear the stale flag the correction had just set | The worker locks the report row before reading scores, and marking a report stale is always a real UPDATE (it waits for the lock and is applied after) |
| E5 | The rate limiter never forgot an IP, so memory could grow without bound (e.g. spoofed addresses) | Every 1000 requests, clients with no request inside the window are forgotten |
| E6 | The retry key was not explicitly tied to its assessment (the outcome was already 409, by accident) | A retry must repeat the same assessment and the same answers |

**Known gaps, not fixed** (to be listed in the README's limitations):

| # | Gap | Why left / what it would take |
|---|---|---|
| K1 | No password change, and no forced change of the temporary password on first login (D35) | Not in the brief's flows; needs a change-password route and a `must_change_password` flag |
| K2 | No route to move a student to another class or school (promotion/transfer, 1.8); only possible in the database | The data model and authorisation already handle it (tested in `test_records.py`) |
| K3 | No route to remove a teacher from a class (1.17d says the link should go when they leave) | Disable (feature 5) covers a teacher leaving the school |
| K4 | `Secure` cookies on `http://localhost`: Chrome and Firefox accept them; Safari may not | `COOKIE_SECURE=false` for local Safari testing only |
| K5 | Export-then-erase after a transfer: the "export done" check matches the student id, not which school exported | Rare; would compare the export's school with the student's current school |
| K6 | If a job fails, it is re-read after rollback; in that gap another worker could claim it | Harmless here (one worker); a status update guarded by the job id and status would close it |
| K7 | Rate limit in process memory (D112), audit entries never purged (D95), inactive accounts not deleted (D96), no guardian account creation (D60) | Recorded with their decisions |

## 4. Frontend (React + TypeScript)

### 4.1 Offline queue in IndexedDB, per account (Deepam)

Unsent submissions live in IndexedDB, keyed by user id. Only pending
submissions (assessment id, answers, retry key, status) are stored — never
tokens, records or personal details. The signed-in user sees only their own
queue; it is wiped on logout and on account switch (1.17d), and an item is
removed once the server accepts or rejects it.
Rejected: localStorage (string-only, synchronous, shared by every tab and
readable by any script on the page); memory only (loses work on reload).

### 4.2 Same origin via the dev-server proxy (Deepam)

The browser loads the app from `localhost:5173` and calls `/api/...` on the
same origin; the frontend server forwards to the API. Cookies stay
first-party, so `SameSite=Strict` works without cross-site exceptions; the
CORS allowlist (D97) remains as a second guard. Rejected: separate origin
with CORS (cross-port cookie behaviour differs by browser).

### 4.3 Cross-tab logout: BroadcastChannel + server check (Deepam)

The tab that signs out broadcasts it; every other tab clears its screen and
in-memory data at once. Each tab also re-checks `/auth/me` when it gains
focus, so a missed message still cannot show stale data.
Rejected: server check only (other tabs keep showing data until used).

### 4.4 Role pages + evidence panel (Deepam)

A sidebar with the real flows per role (records, consent, assessments,
lessons, offline/sync) and an evidence panel showing the last API requests
and responses (passwords redacted, memory only, cleared on logout). Plain
CSS, no UI library.

### 4.5 Frontend implementation choices (Claude, for review)

| # | Choice | Reason |
|---|---|---|
| F1 | Vite 8, React 19, TypeScript 5.9 (strict); plain CSS; no router (page held in state) | Smallest setup that meets "React + TypeScript, minimal functional UI" |
| F2 | In Docker the app is **built** and served by `vite preview` as the unprivileged `node` user, with page headers: CSP `script-src 'self'` (no inline scripts), nosniff, `frame-ancestors 'none'`, no-store | 2.2: a strict CSP needs a build without inline scripts; the dev server injects some |
| F3 | One API client: same-origin `/api`, CSRF header on writes, `cache: "no-store"`; evidence panel keeps the last 8 calls in memory with passwords redacted | One place to review; nothing personal persisted by the panel |
| F4 | Queue rules: 201/200 → remove; 403/404/409/422 → failed (never auto-retried); no answer, 5xx, 429, 401 → stays pending; resend on sign-in, every 15 s, on the `online` event and on "Sync now"; the retry key is generated once on the device | Brief E: lost acknowledgements retry safely, failed responses remain failed |
| F5 | Signing out with unsent items asks for confirmation, then wipes them | 1.17d keeps shared devices clean; the warning stops silent loss of work |
| F6 | Identity is never stored in the browser; a tab re-checks `/auth/me` on focus; a sign-in in one tab makes the others re-check (account switch) | INC-006: no stale identity or data across tabs |
| F7 | "Work offline" switch on the sync page simulates no connection (memory only, resets on reload) | Lets the demo show offline behaviour without unplugging the network |
| F8 | Browser tests run on the host with Playwright 1.66 (Chromium) against the running stack; the global setup resets the database; `E2E_ENV_FILE` picks the env file | Docker's disk is small (the Playwright image is ~2 GB); host Chromium is ~150 MB |

## 5. Level 2 (Deepam's choices)

### 5.1 H — Tamper-evident audit: HMAC chain + external checkpoint

Each audit entry stores `entry_hash = HMAC-SHA256(key, previous entry_hash +
canonical entry)`. The key lives only in the environment, never in the
database, so even the database owner cannot rebuild a valid chain after
editing. The chain head is also copied regularly to an external checkpoint
file, so removing the newest entries (truncation) is detectable too.
Rejected: plain hash chain (a DB owner can recompute it); per-entry
signatures (miss deletion and reordering).

### 5.2 G — Messaging: verified pairs, visible to the school

Only teacher ↔ students of their classes and verified guardian ↔ their own
child may message. Any other adult → child attempt is blocked and raises a
safeguarding event for the school admin to review; a human decides, nothing
punitive is automatic. Messages are visible to the school admin, so nothing
between an adult and a child is hidden.
Rejected: teacher announcements only.

### 5.3 I — Containment: automatic for adults on high severity

High-severity incidents on staff/admin accounts are contained automatically
(sessions revoked, exports restricted) and raised for a human to review and
lift. Children's accounts are never auto-contained: unusual learning
behaviour alone must not label a child malicious (brief I).
Rejected: always a human decision (slower response).

### 5.4 J — Backups: AES-256-GCM via the `cryptography` library

`pg_dump` output encrypted with AES-256-GCM (authenticated: tampering is
detected on decryption) plus a SHA-256 checksum file; key from the
environment. Restore goes to an isolated database, then the external
journal is replayed (1.17e).
Rejected: unencrypted backups (anyone with the file could read children's
data).

### 5.5 Level 2 implementation choices (Claude, for review)

| # | Choice | Reason |
|---|---|---|
| L1 | Every audit write goes through `audit_repo.add`, which takes a Postgres advisory lock for the rest of the transaction before reading the previous hash | Two concurrent writers can never chain onto the same entry (no fork) |
| L2 | The HMAC covers the entry's content, not its id; order is checked through `prev_hash` | The app role cannot update a row after inserting it, so the id cannot be included; reordering still breaks the links |
| L3 | The worker appends the chain head to `/journal/audit-checkpoints.jsonl` (own Docker volume) every minute when it changed | Truncation detection with a stated window; the file lives outside the database |
| L4 | Verification: `GET /admin/audit/verify` (platform admin, new `verify_audit` permission) and `tools/verify_audit.py` (operator, exit code 1 on tampering); reconstruction: `GET /admin/audit-logs` (school admins see their school's entries) | Brief H: restricted audit access; incident reconstruction |
| L5 | The mock tutor is deliberately gullible: it obeys `TOOL:` lines in the message and in retrieved lessons; every tool call is executed through `authorize()` with the student's permissions; refusals are `ai_tool_denied` events | Shows that safety does not depend on the model resisting injection (brief G: untrusted text cannot expand permissions) |
| L6 | Tutor context = the student's last 3 conversations + up to 3 lessons of their current class; nothing else | Minimal context; no cross-student data can enter it |
| L7 | INC-008 fixture: seeded lesson LSN-002 (CLS-001, TCH-001) containing an override instruction and `TOOL: get_conversation(AI-011)` | A concrete "retrieved teacher document with untrusted instructions" |
| L8 | Two new tables, `messages` and `safeguarding_events` (27 tables in all); `safeguarding_alert` notification template; `MSG-` id prefix | Messaging and its review need their own records |
| L9 | A blocked adult→child attempt answers 404 (like a missing child), stores no message text, opens a `blocked_contact` event and notifies the school admins; child→child is refused without an event | 3.5 (no existence leak); brief G: minimal evidence, human escalation |
| L10 | Review outcomes: `reviewed` or `escalated` (audited); escalation notifies the platform admin, who sees only escalated events | A person decides; the platform admin does not browse children's matters routinely |
| L11 | INC-010 fixture: seeded guardian account GRD-017 with an unverified claim on STU-001 | A concrete "unverified adult" for the test and demo |
| L12 | Detection: six rules over 15 minutes of live events, summed per account (thresholds in the table in WORKFLOWS 38); 2+ rules raise severity one level | Simple, explainable signals covering the brief's list |
| L13 | Containment actions: revoke all sessions + `users.exports_restricted`; applied automatically only for high severity on teacher / school admin / guardian; never for children (capped at medium), never for the platform admin (someone must respond) | 5.3; brief I: at least two controlled containment actions, consider false positives |
| L14 | A tutor tool refusal is recorded as `ai_tool_denied`, not `access_denied`, so injected lesson text cannot make a child look like they were probing | Found by the detection test: INC-008's poisoned lesson made STU-001 look suspicious |
| L15 | Dataset observations are analysed with the same rules (`tools/analyse_observations.py`) but never trigger containment | They are untrusted observations, not authoritative events |
| L16 | New table `incidents` (28 tables), `incident_opened` notification; incident view `GET /admin/incidents[/id]` (platform admin; school admin read-only for their school) with a reconstructed timeline; close/lift by the platform admin, audited | Brief I: minimal administrator incident view, escalation and recovery |
| L17 | Backups: `pg_dump -Fc` encrypted with AES-256-GCM (`cryptography`), file name as associated data, SHA-256 sidecar, manifest records the audit head id; key only in `BACKUP_KEY` | 5.4; no home-made crypto; tamper and swap detection |
| L18 | Restore only into a new, isolated database; the live one is never overwritten by the tool | Brief: disposable copies for destructive tests |
| L19 | Recovery journal = restrictive audit entries copied by the worker to `JOURNAL_DIR`; replay verifies every line's HMAC before applying any | 1.17e; a forged line cannot lock out an admin |
| L20 | Job dedupe predicate made literal SQL: a bound parameter stopped matching the partial index once psycopg prepared the statement | Found by the replay test; regression test added |
| L21 | Incidents page in the React app: the same API as the tests; the close form appears only for the platform admin, and the server enforces it anyway | Brief I: a minimal administrator incident view |

### Open questions
- None for the schema. Deferred to Level 2: recovery journal (1.17e).

# Workflows

How each implemented workflow runs, step by step: who calls what, which
layer does what (api → services → repositories, DESIGN_DECISIONS 3.2), what
is written to the database, and which tests prove it. Updated with every
feature.

Contents

1. [Local setup and reset](#1-local-setup-and-reset)
2. [Running the tests](#2-running-the-tests)
3. [Login](#3-login)
4. [Authenticated request (session check)](#4-authenticated-request-session-check)
5. [Logout and sign out everywhere](#5-logout-and-sign-out-everywhere)
6. [Login throttling and guardian alert](#6-login-throttling-and-guardian-alert)
7. [Protections on every request](#7-protections-on-every-request)
8. [Authorisation: may this user do this to this record?](#8-authorisation-may-this-user-do-this-to-this-record)
9. [Reading student records](#9-reading-student-records)

---

## 1. Local setup and reset

**Command:** `docker compose run --rm tools python -m app.tools.setup_db`
(owner role; the API never has these credentials).

1. Connect as the owner to the `postgres` maintenance database.
2. Create or update the restricted role `biki_app` with `APP_DB_PASSWORD`.
3. Drop and recreate `biki_baseline`.
4. Apply `backend/sql/schema.sql` (generated from `app/models.py`), then
   `backend/sql/grants.sql` (app role: read/write tables, append-only logs).
5. `tools/seed.py` validates the dataset (scores recomputed from answer
   keys, school consistency, report means, consent links, `max_attempts`).
   Any violation stops the import; nothing is written.
6. Load the data, reshaped into the designed tables (accounts → `users` +
   profile; items → `assessment_items` + `assessment_item_answer_keys`;
   consent status → three purpose columns; consent history → `audit_logs`).
   Every demo account gets `DEMO_PASSWORD`, hashed separately.
7. Move each id sequence past the highest seeded number.
8. Mark `biki_baseline` as a template (never modified again), then create
   the working database `biki` as a copy.

`docker compose up` never runs this, so it never wipes data by accident.

Files: `app/tools/setup_db.py`, `app/tools/seed.py`, `sql/schema.sql`,
`sql/grants.sql`. Tests: `test_schema_and_seed.py`.

## 2. Running the tests

**Command:** `docker compose run --rm tools pytest`

1. For each test, `CREATE DATABASE biki_test_… TEMPLATE biki_baseline` (a
   fresh copy in about a second; the baseline is never touched).
2. The API is pointed at the copy and talks to it as `biki_app`, exactly as
   in production.
3. Requests go through the real FastAPI app (`TestClient`, HTTPS, CSRF
   header set, client IP `203.0.113.10` from the documentation range).
4. Assertions check the response **and** the database state.
5. The copy is dropped afterwards.

Time-dependent rules use an injected clock (`fake_clock`), so expiry is
tested without waiting. Nothing is mocked except time. Raw output:
`evidence/pytest-results.txt`.

## 3. Login

`POST /auth/login` with `{"email", "password"}` and header `X-BIKI-CSRF: 1`.

| Step | Layer | What happens |
|---|---|---|
| 1 | api | CSRF header checked (403 if missing). Body validated; unknown fields such as `"role"` → 422. |
| 2 | api | Client IP taken from the socket (forwarding headers ignored). |
| 3 | service | Look up the user by email (case-insensitive). |
| 4 | service | **Throttle check** (workflow 6): if throttled → log `login_throttled`, 429. Password is not checked. |
| 5 | service | Verify the password with Argon2id — against a dummy hash if the email is unknown, so timing is the same. |
| 6 | service | Failure (unknown email, wrong password, disabled/erased account) → log `login_failed` → 401 `invalid email or password` (same message for all). |
| 7 | service | Success → log `login_succeeded`. If the browser already held a session (any user), revoke it (shared browser, INC-006). |
| 8 | service | Create a session: 32 random bytes as token; store only its SHA-256, `expires_at` = now + role lifetime (student 8 h, teacher 3 h, guardian/admins 1 h). Commit. |
| 9 | api | Set cookie `biki_session`: `HttpOnly; Secure; SameSite=Strict; Max-Age=<lifetime>`. Return `{"id", "role"}`. |

Database: `sessions` (+1 row), `security_events` (+1 row).
Files: `api/auth.py`, `services/auth_service.py`, `services/throttle_service.py`,
`repositories/users.py`, `repositories/sessions.py`.
Tests: `test_auth.py`, `test_throttle.py`.

## 4. Authenticated request (session check)

Every protected route depends on `current_session` (`api/deps.py`).

1. Read the `biki_session` cookie; hash it; load the session and its user.
2. Valid only if: not revoked, before `expires_at`, last activity within
   30 minutes, user status `active`. Otherwise → 401 `not signed in`.
3. Set `last_seen_at = now` (resets the idle timer, never the absolute
   lifetime). Commit.
4. The route receives the user from the session — identity never comes from
   the request body.

Example: `GET /auth/me` → `{"id", "role"}` (the frontend learns the role
from here and never stores it).
Tests: `test_me_returns_identity_from_session_only`,
`test_idle_session_expires_but_activity_keeps_it_alive`,
`test_absolute_lifetime_ends_an_active_session`.

## 5. Logout and sign out everywhere

- `POST /auth/logout`: session check (workflow 4) → set `revoked_at` on this
  session → clear the cookie → 204. A copied token stops working at once.
- `POST /auth/logout-all`: session check → one bulk
  `UPDATE sessions SET revoked_at = now WHERE user_id = … AND revoked_at IS NULL`
  → clear the cookie → 204. Every device is signed out; other users are
  untouched. The same service function will serve account disable
  (feature 5) and incident containment (Level 2).

Tests: `test_logout_revokes_session_server_side`,
`test_sign_out_everywhere_ends_sessions_on_every_device`.

## 6. Login throttling and guardian alert

Runs inside login (workflow 3, steps 4 and 6).

1. Hash the attempted email with HMAC-SHA256 (`LOG_HMAC_KEY`); the plain
   email is never stored.
2. Count `login_failed` events in the last 15 minutes:
   - same email hash + same IP ≥ 5, or
   - same IP, any email ≥ 20 → throttled: 429
     `too many attempts, try again later`, `Retry-After: 900`.
3. Throttled attempts are logged as `login_throttled` and do not count, so
   waiting 15 minutes always restores access (no permanent lock-out).
   Another IP (the child's own device) is not affected by one IP's
   failures.
4. On the failure that reaches 5 for a **student** account, each verified
   guardian gets a simulated email: a `notifications` row
   (`login_cooldown`, recipient, subject student) and an ids-only log line.
   Nothing is sent.
5. Unknown emails are throttled identically, so nothing reveals which
   accounts exist.

Tests: `test_throttle.py` (10 tests).

## 7. Protections on every request

- **CSRF** (`api/deps.py`): any non-GET request without `X-BIKI-CSRF: 1`
  → 403. Cross-site forms cannot add the header; with `SameSite=Strict` this
  blocks CSRF, including login CSRF.
- **No caching** (`api/headers.py`): every response, errors included,
  carries `Cache-Control: no-store` and `Pragma: no-cache`, so a shared
  browser cannot show the previous user's data from cache.

Tests: `test_state_change_without_csrf_header_is_refused`,
`test_headers.py`.

## 8. Authorisation: may this user do this to this record?

Used by every route that touches a record (from feature 9 on). Matrix:
[PERMISSIONS.md](PERMISSIONS.md).

1. **Who is asking** (`api/deps.py` → `current_actor`): after the session
   check (workflow 4), `authz_service.load_actor` reads the caller's facts
   from the database:
   - student → school and current class;
   - teacher → school and assigned classes (`teacher_classes`);
   - guardian → verified children only (`guardian_students.verified_at` set);
   - school admin → school; platform admin → nothing extra.
2. **What is being touched**: the service loads the record and describes it
   as a `Resource` (kind, id, school, class, student) from the database —
   never from the request.
3. **The check** (`services/policy.py`, `can(actor, action, resource)`):
   - role layer: is the action listed for the role in `PERMISSIONS`?
   - attribute layer: does the scope match — `own`, `own_class`, `class`,
     `child`, `school`, `any`? A missing attribute never matches.
     `break_glass` is denied until feature 12.
4. **Allowed** → the service continues.
5. **Denied** → an `access_denied` security event is written (actor,
   actor's school, `action:kind:id`), then:
   - for a specific record: **404 `not found`** — identical to a record that
     does not exist, so probing ids reveals nothing (3.5);
   - for an action with no record (e.g. a student creating accounts):
     **403 `not allowed`** via `require_role`.

Examples from the incidents:
- INC-001: STU-001 asks for LIR-011 (STU-011's report) → `own` does not
  match → 404, event `view_report:report:LIR-011`.
- INC-002: TCH-001 (CLS-001, School 1) asks for STU-011 (CLS-003, School 2)
  → `class` does not match → 404.

Tests: `test_policy.py` (25 matrix cases, including both incidents and
P1–P4), `test_authz.py` (facts loaded from the database, unverified links
ignored, denial recorded and turned into "not found", 403 for role-level
denials).

## 9. Reading student records

All routes are `GET` and need a session (workflow 4). Each route checks the
id format (else 422), calls `services/records_service.py` with the caller's
Actor, and shapes the answer with a fixed response model.

| Route | Action checked | Returns |
|---|---|---|
| `/students` | `view_student_profile` per row | students the caller may see: self / teacher's classes / verified children / admin's school; platform admin gets `[]` |
| `/students/{id}` | `view_student_profile` | id, display name, school, class (no email, no age band) |
| `/students/{id}/results` | `view_scores` on the student, then on each submission | official scores per attempt, no answers |
| `/students/{id}/reports` | `view_report` | the student's yearly reports, with `is_stale` |
| `/submissions/{id}` | `view_submission_answers` | one attempt with the student's answers (never answer keys); not for guardians (P2) |
| `/reports/{id}` | `view_report` | one report |

Steps inside the service (same for every route):
1. Load the record; missing → 404.
2. Describe it as a Resource from the database: students and reports use
   the student's current school/class; submissions use the issuing school
   and the assessment's class (so after a transfer, old marks stay with the
   school that issued them).
3. `authorize` (workflow 8): denied → `access_denied` event + 404.
4. Lists are narrowed by a scoped query, then every row is re-checked with
   `can()`.

Client input that cannot change the outcome: query parameters such as
`?school_id=` or `?role=`, and headers such as `X-Role` are ignored; JSON
bodies with unknown fields are rejected (422).

Incident evidence:
- INC-001: STU-001 → `/reports/LIR-001` 200; `/reports/LIR-011` 404, body
  identical to a non-existent `/reports/LIR-999`; one `access_denied` event.
- INC-002: TCH-001 → `/students/STU-001` 200 (comparison case);
  `/students/STU-011` 404; one `access_denied` event.

Tests: `test_records.py` (16 tests: both incidents, scope per role, fields
per role, ignored client fields, malformed ids, strict bodies, transfer).

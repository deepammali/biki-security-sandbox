# Backend features expected by the documents

Sources: brief section letter (A–J), PC = product context, INC = incident,
SUB = submission instructions, REF = frontend reference image. Numbers in
the form 1.x point to [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md).

Status: `todo` / `doing` / `done`.

Build order (Deepam): by dependency, not by number — 3, 7, then 8 (the
`can()` policy check), then 9–11, then 4, 5, 12, then C → D → E → F as
listed. Features 4 and 5 need `can()`, so building them first would mean
rewriting their checks later. Each feature ships with its tests before it
is committed.

## Level 1 (mandatory)

### A. Identity and sessions

| # | Feature | Source | Status |
|---|---|---|---|
| 1 | Login (email + password hash); logout revokes the session immediately | A | done |
| 2 | Session check on every request: absolute + idle expiry per role; revoke one / all sessions of a user | A, 1.14 | done (`POST /auth/logout-all`; admin-triggered revoke comes with features 5 and 8) |
| 3 | Login throttling by account + IP, cooldown, guardian notification | A, 1.21 | done |
| 4 | Restricted provisioning: school admin creates teachers/students in own school; platform admin creates school admins; no self-registration into staff roles; role change by admins only, never self | A | done (`/admin/students`, `/admin/teachers`, `/admin/teachers/{id}/classes`, `/admin/school-admins`, `/admin/users/{id}/role`) |
| 5 | Account disable | A | done (`POST /admin/users/{id}/disable`) |
| 6 | "Who am I" endpoint (role comes from the server) | A, B | done (`GET /auth/me`) |
| 7 | `Cache-Control: no-store` on protected responses | A, INC-006 | done (every API response) |

### B. Tenant authorisation

| # | Feature | Source | Status |
|---|---|---|---|
| 8 | One policy check `can(actor, action, record)` (role + attributes) on every endpoint | B, 1.13 | done (`services/policy.py`; used by every record endpoint from feature 9 on) |
| 9 | Scoped reads per role (own data / own classes / verified children / own school / no routine child content for platform admin) | B, PC, INC-001, INC-002 | done (`/students`, `/students/{id}`, `/students/{id}/results`, `/students/{id}/reports`, `/submissions/{id}`, `/reports/{id}`) |
| 10 | Field-level filtering via per-role response models | B, 1.18 | done |
| 11 | Reject client-supplied role / school / ownership fields (unknown fields rejected) | B, F | done |
| 12 | Exceptional platform-admin access: justification required, audited | PC | done (`POST /admin/break-glass`) |

### C. Privacy and consent

| # | Feature | Source | Status |
|---|---|---|---|
| 13 | Guardian link claim + verification by school admin (simulated) | C, 1.27 | done (`/guardian/links`, `/admin/guardian-links/...`) |
| 14 | Per-purpose consent view / update by verified guardians; history in audit log | C, PC, 1.22 | done (`GET`/`PUT /students/{id}/consent`) |
| 15 | Consent checked before tutoring, submissions, analytics; jobs re-check | C, INC-005 | done (submissions, jobs, tutoring) |
| 16 | Withdrawal effects: cancel pending jobs, block sessions on next request, schedule 90-day deletion with 48-hour notice | C, 1.17c | done (INC-005) |
| 17 | Guardian summary view (approved summaries, not raw AI chats) | PC | done (`GET /guardian/summary`) |
| 18 | Role-limited exports; school-admin export of the official record | C, 1.17b | done (`POST /exports/class`, `GET /exports/students/{id}/official-record`) |
| 19 | Masking in responses; privacy-safe logs | C | done (allowlisted responses since 10; access log + masking filter) |
| 20 | Erasure (pseudonymise) and export-then-erase | C, 1.17a–b | done (`POST /students/{id}/erasure-request`, `POST /admin/students/{id}/erase`) |
| 21 | Daily retention purge job | C, 1.17d | done (worker, daily; owner tool for security events) — inactive-account deletion and audit purge not implemented |

### D. Academic integrity

| # | Feature | Source | Status |
|---|---|---|---|
| 22 | Assessment view for students (items, no keys) | D, 1.18 | done (`/assessments`, `/assessments/{id}`, `/assessments/{id}/answer-keys`) |
| 23 | Submit: server marking, enrolment, 2 attempts, not before `published_at`, consent, retry key, 409 on conflict, one transaction | D, INC-003, INC-004 | done (`POST /assessments/{id}/submissions`) |
| 24 | Teacher correction: reason, version check, audit, report stale + job | D, 1.19 | done (`POST /submissions/{id}/corrections`) |
| 25 | Report recompute worker; one report per year; staleness shown | D, 1.23 | done (compose service `worker`) |
| 26 | Result history for students and guardians | PC | done (`/students/{id}/results`, `/students/{id}/reports`, built with feature 9) |

### E. Web and sync (backend side)

| # | Feature | Source | Status |
|---|---|---|---|
| 27 | Retry-safe submission with explicit outcomes (created / already stored / conflict / rejected) | E, INC-004 | done (backend + React offline queue, browser-tested) |
| 28 | CSRF protection (if cookie sessions), CORS allowlist, security headers (CSP, nosniff) | E | done |
| 29 | Lessons: teacher creates for own class; class members read; body returned as plain text | E, INC-007 | done (browser test: markup shown as text, never runs) |
| 30 | Uploads with validation; authorised download with safe headers | F, 1.20 | done (`POST /lessons/{id}/files`, `GET /files/{id}`) |

### F. API security

| # | Feature | Source | Status |
|---|---|---|---|
| 31 | Strict schema validation, request size limit, rate limits (login, tutor) | F | done |
| 32 | Safe errors; 401 authentication / 403 authorisation / 409–422 integrity | F | done |
| 33 | Security event recording by category, no personal details | F, C19 | done |
| 34 | Secrets from environment; `.env.example` | F, SUB | done |
| 35 | Mock AI tutor endpoint, consent-gated and rate-limited | F, PC | done (`POST /tutor`, `GET /students/{id}/ai-interactions`) |
| 36 | Dependency vulnerability scans (`pip-audit`, `npm audit`) — evidence | F, SUB | done (pip-audit: 60 packages, npm audit: 55 packages, 0 known vulnerabilities — `evidence/dependency-audit.txt`) |

## Level 2 (optional)

| # | Feature | Source | Status |
|---|---|---|---|
| 37 | G: AI context limited to own data, injection resistance, tool authorisation, verified adult–child messaging, safeguarding escalation | G, INC-008, INC-010 | done |
| 38 | H: hash-chained audit log, verification, restricted access, incident reconstruction | H, INC-009 | done |
| 39 | I: detection rules, severity, two containment actions, admin incident view | I, INC-011 | done (API; UI page next) |
| 40 | J: encrypted + checksummed backup/restore, journal replay, measured RPO/RTO, GCP mapping | J, INC-012 | done (GCP mapping doc pending) |

Schema note: Level 1 features are covered by [SCHEMA.md](SCHEMA.md).
Level 2 would add tables not yet designed (e.g. messages and safeguarding
events for G, incidents for I, the recovery journal for J).

## Cross-cutting

| # | Feature | Source | Status |
|---|---|---|---|
| 41 | Seed importer: validates the data and creates local demo accounts with test passwords | SUB, PC | todo |
| 42 | Dev-only demo / evidence view of requests and stored state | REF | done (evidence panel in the React app) |
| 43 | API documentation (OpenAPI) | SUB | todo |
| 44 | ≥ 18 Level 1 tests (+8 for Level 2), one through the real React → API path | Brief p.7 | done (216 backend + 8 browser tests) |

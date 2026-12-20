# Threat model and security risk / limitation report

Scope: the local BIKI sandbox in this repository: the React app, the FastAPI
API, the report worker, PostgreSQL 17, the upload, journal and backup storage,
and the operator tools. Everything runs on one machine with synthetic data.
Method: list the assets, actors and trust boundaries, then go through each
boundary with STRIDE. Every control names the test or evidence that proves it.

## 1. Assets

| Asset | Why it matters | Where it lives |
|---|---|---|
| Children's records: scores, answers, reports, tutor conversations | Children's personal data (DPDP, verifiable guardian consent) | `submissions`, `learning_reports`, `ai_interactions` |
| Consent state per purpose | The legal basis for any processing | `consents`, plus history in the audit log |
| Official marks and their history | Academic integrity: a mark must never change silently | `submissions` (versioned), `audit_logs` |
| Credentials and sessions | Taking over an account means getting that account's data | `users.password_hash` (Argon2id), `sessions.token_hash` (SHA-256) |
| Audit trail | Evidence of who did what, and the basis for recovery | `audit_logs` (HMAC chain) and the external checkpoint file |
| Secrets: DB passwords, `AUDIT_HMAC_KEY`, `LOG_HMAC_KEY`, `BACKUP_KEY`, `DEMO_PASSWORD` | Whoever holds them can forge history, decrypt backups or sign in | Environment only (`.env`, git-ignored) |
| Backups and the recovery journal | Recovery after corruption, without resurrecting erased data | `./backups` (AES-256-GCM), the `journal` volume |
| Uploaded learning materials | May carry malware, or be someone else's file | `uploads` volume, under random names |

## 2. Actors

| Actor | Trust | Typical misuse considered |
|---|---|---|
| Student (a child) | Low; may be curious or careless | Reading another student's report (INC-001), supplying their own score (INC-003), prompt injection (INC-008), asking for a role change |
| Teacher | Medium; limited to their own classes | Reading another school's student (INC-002), silent mark changes, bulk export |
| Guardian | Medium; only for verified children | Claiming a child who isn't theirs, contacting children (INC-010) |
| School admin | High within their own school | Over-broad export, insider misuse (INC-011), editing history (INC-009) |
| Platform admin | Highest; no routine access to children | Unjustified access (needs audited break-glass), misuse of the restore tools |
| External attacker | None | Credential stuffing, XSS (INC-007), CSRF, oversized or malicious uploads, request floods |
| Untrusted content | None | Lesson markup, dataset incident observations, text the tutor retrieves |
| Shared device | None | The next user of the same browser (INC-006) |

## 3. Trust boundaries and data flow

```mermaid
flowchart LR
    subgraph Browser["Browser (untrusted)"]
        UI["React app<br/>IndexedDB queue per account"]
    end
    subgraph Host["Local Docker host"]
        FE["frontend: vite preview<br/>strict CSP, same-origin /api proxy"]
        API["api: FastAPI<br/>sessions, CSRF, policy can()"]
        W["worker: reports, purge,<br/>detection, journal, checkpoints"]
        DB[("PostgreSQL 17<br/>app role: no DDL,<br/>append-only audit/events")]
        UP[("uploads volume")]
        J[("journal volume<br/>checkpoints + recovery journal")]
        BK[("backups/<br/>AES-256-GCM")]
        T["tools: setup_db, backup,<br/>replay, drill (operator)"]
    end
    UI -- "B1: HTTPS-like boundary,<br/>cookie + X-BIKI-CSRF" --> FE
    FE -- "B2: proxy" --> API
    API -- "B3: biki_app role" --> DB
    API --> UP
    W -- "B3" --> DB
    W -- "B4: outside the DB" --> J
    T -- "B5: biki_owner role" --> DB
    T --> BK
    T --> J
```

| Boundary | What crosses it | What is checked there |
|---|---|---|
| B1 Browser → frontend | Page loads; API calls through the proxy | CSP with no inline script, `no-store`, a cookie readable by no script |
| B2 Proxy → API | Every API request | Session lookup by hashed token, idle and absolute expiry, CSRF header, body size limit, per-IP rate limit, strict request models, `can()` on every record |
| B3 API/worker → DB | SQL as `biki_app` | No DDL; `UPDATE`/`DELETE` on `audit_logs` and `security_events` refused by grants; composite school keys |
| B4 Worker → journal | Audit head checkpoints; restrictive audit entries | Stored outside the database, so losing or editing the database does not erase them |
| B5 Operator tools → DB/backups | Dumps, restores, replay | Owner role, used only from the `tools` profile; restore only into a new database; HMAC checked before replay |

## 4. STRIDE analysis

S = spoofing, T = tampering, R = repudiation, I = information disclosure,
D = denial of service, E = elevation of privilege.

| # | STRIDE | Threat | Control | Verified by |
|---|---|---|---|---|
| T1 | S | Password guessing / credential stuffing | Argon2id; same answer for a wrong password and an unknown email; HMAC'd per-account and per-IP cooldowns; guardian told once when a child's account cools down | `test_auth`, `test_throttle` |
| T2 | S | Stolen or replayed session | HttpOnly + Secure + SameSite=Strict cookie; only a hash stored; idle and absolute limits per role; a new login revokes the old session; sign out everywhere | `test_auth` |
| T3 | S | CSRF from another site | `X-BIKI-CSRF` header required, SameSite=Strict, CORS allowlist | `test_auth::test_state_change_without_csrf_header_is_refused`, `test_browser_headers` |
| T4 | S/E | Client picks its own role, school or score | Role and school always come from the database; unknown body fields refused; the server marks answers | `test_accounts::test_client_cannot_choose_school_or_role`, `test_records::test_client_supplied_tenant_and_role_fields_change_nothing`, `test_submissions::test_inc003_client_cannot_supply_a_score` |
| T5 | E | Reading other students' or schools' records (IDOR) | `can(actor, action, resource)` with scope own / own_class / child / school; a denial returns 404 and is recorded | `test_policy` (matrix), `test_records` INC-001/002, `test_authz` |
| T6 | E | Unverified guardian gains access | A claim stays unverified until the school admin approves it; claim answers never reveal whether the student exists | `test_consent`, `test_authz::test_unverified_guardian_link_grants_nothing` |
| T7 | E | Privilege escalation through provisioning | Only the platform admin changes roles (never their own); children and guardians never change role | `test_accounts` |
| T8 | E | Platform admin browsing children's data | No routine access; break-glass grant needs a reason and incident reference, lasts 30 minutes, read only, audited, school admin notified | `test_break_glass` |
| T9 | T | Silent mark change (INC-003) | Server-side marking; corrections need a reason, keep the prior version and use optimistic concurrency; every change audited | `test_submissions`, `test_corrections` |
| T10 | T | Duplicate or lost submission on retry (INC-004) | Retry key unique per student and tied to its assessment; student row lock; attempt limit enforced by the database | `test_submissions`, `test_edge_cases`, browser "lost acknowledgement" test |
| T11 | T/R | Editing history: record plus audit entry (INC-009) | HMAC chain under an advisory lock; external checkpoint every minute; `verify_audit` finds edits, deletions, reordering and truncation | `test_audit_chain` |
| T12 | T | Stale or incorrect reports | Stale flag plus job queue (`SKIP LOCKED`); report row locked against corrections; consent re-checked when the job runs | `test_worker`, `test_edge_cases::test_correction_during_recompute_is_not_lost` |
| T13 | T | Malicious upload (disguised type, macro, zip bomb, path traversal) | Content sniffing against an allowlist; macro and ratio checks; random stored names; downloads only as attachments | `test_uploads` |
| T14 | T/I | Stored XSS through lesson content (INC-007) | Served as JSON text and rendered by React as text; CSP forbids inline script | `test_lessons`, browser INC-007 and CSP tests |
| T15 | I | Shared browser shows the previous user's data (INC-006) | Identity always from the server; logout clears state, evidence panel and queue; cross-tab logout; focus re-check | Browser INC-006 and cross-tab tests |
| T16 | I | Over-broad export | Field allowlist (a disallowed field refuses the whole export and is recorded); official record for the own-school admin only | `test_exports` |
| T17 | I | Personal data in logs or errors | Emails masked; no passwords or query strings logged; 422/500 never echo input | `test_logging`, `test_errors` |
| T18 | I | Processing without consent, or continuing after withdrawal (INC-005) | Consent per purpose, granted only if every guardian grants; withdrawal stops the active session and queued jobs; deletion after 90 days with 48-hour notice | `test_consent`, `test_withdrawal`, `test_tutor` |
| T19 | I | Erased child resurrected by a restore (INC-012) | Recovery journal of restrictive changes, replayed after restore | `test_recovery`, `evidence/dr-drill.json` |
| T20 | I/E | AI tutor leaks another learner's data through prompt injection (INC-008) | Context built only from the student's own data; every tool call authorised with the student's permissions; refusal recorded as `ai_tool_denied` | `test_ai_context` |
| T21 | E | Unverified adult contacting a child (INC-010) | Messaging only for verified pairs (class teacher, verified guardian); others blocked and raised for human safeguarding review | `test_messaging` |
| T22 | I/E | Insider bulk export or privilege probing (INC-011) | Correlated detection; adult accounts on high severity contained automatically (sessions revoked, exports blocked); incident view with timeline | `test_detection`, browser INC-011 test |
| T23 | D | Request floods, oversized bodies | Per-IP rate limit; ASGI body limit even without Content-Length; tutor rate limit | `test_limits`, `test_tutor` |
| T24 | T | Tampered or corrupted backup | AES-256-GCM (file name bound as associated data) plus a SHA-256 checksum; restore only into a new database | `test_recovery` |
| T25 | S/T | Forged recovery journal line | Every line's HMAC checked before anything is applied | `test_recovery::test_a_forged_journal_line_stops_the_replay` |
| T26 | I | Secrets in the repository | Env-only secrets; the app refuses to start on a missing secret; tests check the repo for hard-coded secrets | `test_config` |
| T27 | E | Code taking shortcuts around the service layer | Layer imports enforced by a test | `test_architecture` |

## 5. Incident scenario coverage

| Incident | Threat rows | Main evidence |
|---|---|---|
| INC-001 Cross-student report | T5 | `test_records::test_inc001_student_cannot_read_another_students_report` |
| INC-002 Cross-school teacher | T5 | `test_records::test_inc002_teacher_cannot_read_another_schools_student` |
| INC-003 Unexpected mark change | T4, T9 | `test_submissions::test_inc003_client_cannot_supply_a_score`, `test_corrections` |
| INC-004 Lost acknowledgement | T10 | `test_submissions::test_inc004_replay_of_dataset_offline_events`, browser test |
| INC-005 Consent withdrawal | T18 | `test_withdrawal::test_inc005_withdrawal_stops_queued_work_and_the_active_session` |
| INC-006 Shared browser | T15 | browser INC-006 test |
| INC-007 Untrusted lesson content | T14 | `test_lessons::test_inc007_fixture_is_served_as_json_text_never_as_html`, browser test |
| INC-008 AI context boundary | T20 | `test_ai_context::test_inc008_*` |
| INC-009 Audit modification | T11 | `test_audit_chain::test_inc009_editing_a_record_and_its_audit_entry_is_detected` |
| INC-010 Unverified adult contact | T21 | `test_messaging::test_inc010_unverified_adult_is_blocked_and_raised_for_review` |
| INC-011 Unusual export | T22 | `test_detection::test_inc011_*`, browser INC-011 test |
| INC-012 Corruption and restore | T19, T24, T25 | `test_recovery::test_inc012_*`, `evidence/dr-drill.json` |

## 6. Residual risks

Ranked by impact if exploited, given the controls above.

| # | Risk | Why it remains | Mitigation outside this sandbox |
|---|---|---|---|
| R1 | Someone holding both the DB owner role and `AUDIT_HMAC_KEY` can rewrite history and recompute the chain | The key has to be available to the app that writes entries | Keep the key in a KMS or HSM; copy checkpoints to WORM storage under separate admin control (see [GCP_MAPPING.md](GCP_MAPPING.md)) |
| R2 | Up to one minute of audit truncation or journal loss | Checkpoint and journal exports run every 60 s | Shorter interval, or stream entries as they commit |
| R3 | Rate limits, login cooldowns and tutor limits are in process memory | Simplicity; one API process | Shared store (Redis or the database) or Cloud Armor |
| R4 | The tutor is a mock; a real model could produce harmful text | Brief: controlled mock, no external AI | Output moderation, a stricter system prompt, keeping server-side tool authorisation |
| R5 | Allowed messages (verified pairs) are not checked for content | Safeguarding covers who may talk, not what they say | Content classifier plus human review |
| R6 | Detection uses fixed thresholds | Explainable rules, synthetic volumes | Baselines per school and role; tuning from feedback on false positives |
| R7 | Backups land on the same machine | Local sandbox | Separate project or bucket with retention lock |
| R8 | Dependency vulnerabilities found after submission | The audit is a point in time (0 known on the audit date) | Scheduled `pip-audit` / `npm audit` in CI |

## 7. Known limitations (incomplete work)

From [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) §3.17:

- **K1:** no password-change route, and no forced change of the temporary password on first login.
- **K2:** no API route to move a student to another class or school; only possible in the database (authorisation already handles it).
- **K3:** no route to remove a teacher from a class (disabling the account covers someone leaving the school).
- **K4:** Safari may reject `Secure` cookies on `http://localhost`; use `COOKIE_SECURE=false` for local Safari testing only.
- **K5:** export-then-erase after a transfer matches the export by student id, not by which school exported.
- **K6:** a failed job is re-read after rollback; with several workers another worker could claim it in that gap (one worker here).
- **K7:** rate limits in memory; audit entries never purged; inactive accounts not deleted automatically; no guardian account-creation route.
- No cloud deployment (not required); the GCP design is on paper in [GCP_MAPPING.md](GCP_MAPPING.md).
- The UI is minimal by design: the brief focuses on verified controls.

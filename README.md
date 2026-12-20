# BIKI — Cybersecurity & Data Integrity Engineering Sandbox

Candidate: **Deepam Mali**

A local, synthetic-only prototype of the BIKI learning platform built for the
BIKI Cybersecurity & Data Integrity Engineering technical assessment.

- **Frontend:** React 19 + TypeScript + Vite
- **Backend:** Python 3.12 + FastAPI + SQLAlchemy
- **Database:** PostgreSQL 17 (restricted app role; append-only audit/log grants)
- **Tests:** pytest (real FastAPI app + real PostgreSQL copies) and Playwright
- **AI tutor:** controlled local mock; no external AI service is called

All data is synthetic. The sandbox never contacts AIRMAN/BIKI production
systems, real schools, real users or third-party services.

## Quick start

Prerequisites: Docker with Compose, and Node 22 + npm for the browser tests.

```bash
cp .env.example .env       # fill every placeholder; .env is git-ignored
# keys: python3 -c "import secrets; print(secrets.token_hex(32))" (BACKUP_KEY must be 64 hex chars)
docker compose run --rm tools python -m app.tools.setup_db
docker compose up -d --build
```

`setup_db` validates the supplied dataset
(`BIKI_Cybersecurity_Candidate_Kit_Deepam_Mali/02_BIKI_Synthetic_Dataset.json`),
imports it into the seeded baseline, creates the working database `biki`, and
creates the demo accounts. `docker compose up` does not wipe data.

- UI: http://localhost:5173
- API: http://localhost:8000
- OpenAPI / Swagger docs: http://localhost:8000/docs (`/openapi.json`)

Re-running `setup_db` resets the local sandbox. `docker compose down -v`
removes the local volumes.

If `setup_db` fails with `password authentication failed for user
"biki_owner"`, an existing `biki_dbdata` volume was initialised with an older
PostgreSQL password. For this local synthetic sandbox, reset the volumes and
re-seed:

```bash
docker compose down -v        # deletes local db, uploads and journal volumes
docker compose run --rm tools python -m app.tools.setup_db
docker compose up -d --build
```

Host files in `evidence/` and `backups/` are not removed. Also make sure
`.env` uses the keys from `.env.example` (for example `BACKUP_KEY`, not the
older `BACKUP_ENCRYPTION_KEY`).

## Demo accounts

Every seeded account uses `DEMO_PASSWORD` from `.env`; no production
credential is stored in the repository. Sign in with the **email**, not the
account ID. Some examples:

| Role | ID | Email |
|---|---|---|
| Student | STU-001 | `learner01@example.invalid` |
| Teacher | TCH-001 | `teacher1@example.invalid` |
| Guardian | GRD-001 | `guardian1@example.invalid` |
| School admin | ADM-001 | `schooladmin1@example.invalid` |
| Platform admin | PLT-001 | `platformadmin@example.invalid` |

The seed also creates scenario fixtures, including the unverified adult
`GRD-017` (INC-010) and the poisoned lesson `LSN-002` (INC-008). State-changing
API calls need the `X-BIKI-CSRF: 1` header and the session cookie. Positive,
negative and incident reproductions are documented in
[docs/WORKFLOWS.md](docs/WORKFLOWS.md) and exercised in
`backend/tests/` and `frontend/e2e/`.

## Tests and evidence

| Check | Command | Result | Raw evidence |
|---|---|---|---|
| Backend (unit/integration, real DB) | `docker compose run --rm tools pytest` | 251 passed (227 test functions; parametrised rows counted separately) | [evidence/pytest-results.txt](evidence/pytest-results.txt) |
| Browser (React → proxy → API → DB) | `docker compose up -d --build`, then `cd frontend && npm ci && npx playwright install chromium && npx playwright test` | 9 passed | [evidence/e2e-results.json](evidence/e2e-results.json) |
| Dependency audit | `docker compose run --rm tools pip-audit --local`; `cd frontend && npm audit` | 0 known vulnerabilities | [evidence/dependency-audit.txt](evidence/dependency-audit.txt) |
| Audit-chain verification | `docker compose run --rm tools python -m app.tools.verify_audit` | intact / detects tampering | `backend/app/tools/verify_audit.py`, `backend/tests/test_audit_chain.py` |
| Disaster-recovery drill | `docker compose run --rm -e BACKUP_KEY=<64 hex> tools python -m app.tools.dr_drill` | isolated restore + journal replay | [evidence/dr-drill.json](evidence/dr-drill.json) |
| Case-by-case report | `python3 scripts/test_report.py` (reads the raw results) | 66 cases, all pass | [docs/TEST_REPORT.md](docs/TEST_REPORT.md) |
| API reference | `docker compose run --rm -T tools python -m app.tools.api_docs > docs/API.md` | generated from OpenAPI | [docs/API.md](docs/API.md) |

Backend tests run against disposable PostgreSQL copies using the restricted
app role; only time is mocked (`fake_clock`). Browser tests use the real
React build, API and database, intercepting only the network where offline or
lost-acknowledgement behaviour is simulated. The AI tutor is a local mock.

## Documentation map

| Assignment area | Documentation |
|---|---|
| Architecture and data-flow diagrams | [docs/WORKFLOWS.md](docs/WORKFLOWS.md) §0 and each workflow; [docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) §3.2 |
| Database schema | [docs/SCHEMA.md](docs/SCHEMA.md), [backend/sql/schema.sql](backend/sql/schema.sql), [backend/app/models.py](backend/app/models.py) |
| Permission matrix | [docs/PERMISSIONS.md](docs/PERMISSIONS.md), implemented in [backend/app/services/policy.py](backend/app/services/policy.py) |
| API documentation | [docs/API.md](docs/API.md) (generated); runtime OpenAPI at `/docs`; endpoint workflows in [docs/WORKFLOWS.md](docs/WORKFLOWS.md) |
| Security decisions and rationale | [docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) |
| Feature-to-rubric mapping | [docs/FEATURES.md](docs/FEATURES.md) |
| Incident scenarios (INC-001–INC-012) | [docs/WORKFLOWS.md](docs/WORKFLOWS.md) (§9, §16–§20, §26, §35–§39) and test files referencing each INC ID |
| Threat model, residual risks, limitations | [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) (summary below) |
| Test report (ID, actor, state, operation, expected, actual, pass/fail) | [docs/TEST_REPORT.md](docs/TEST_REPORT.md) |
| Cloud mapping (GCP, not deployed) | [docs/GCP_MAPPING.md](docs/GCP_MAPPING.md) |
| AI usage declaration | [docs/AI_USAGE.md](docs/AI_USAGE.md) |
| Raw results | [evidence/](evidence/) |

### Threat model summary

| Area | Main threats | Implemented controls (verified by) | Residual risk / limitation |
|---|---|---|---|
| Identity / authorisation | Impersonation, privilege escalation, cross-school/object access | Argon2id credentials, server-side sessions with expiry/revocation, login throttling, restricted provisioning, central `can()` policy, tenant composite keys, field-filtered responses (`test_auth`, `test_accounts`, `test_policy`, `test_authz`) | Throttle/rate-limit state is in process memory |
| Child privacy | Consent bypass, unnecessary exports, shared devices, log leakage | Per-purpose consent lifecycle, withdrawal cancels active processing and queued jobs, minimal exports, masked responses, privacy-safe logs, export-then-erase, retention purge (`test_consent`, `test_withdrawal`, `test_exports`, `test_erasure`, `test_purge`) | Audit entries not purged; inactive accounts not auto-deleted; no guardian account-creation route |
| Academic integrity | Unauthorised mark changes, replay/races, stale reports | Server-side marking, DB attempt limit, retry keys/idempotency, versioned corrections with reason and audit, transactional writes, stale-report worker (`test_submissions`, `test_corrections`, `test_worker`) | Single-worker assumption for job-claim race; export-then-erase after transfer matches student id only |
| Browser / API | XSS, CSRF, CORS, cache exposure, injection, abuse, upload attacks | CSP and security headers, `no-store`, CSRF header, SameSite cookies, CORS allowlist, lessons rendered as plain text, body/rate limits, upload validation, safe errors (`sandbox.spec.ts`, `test_headers`, `test_lessons`, `test_uploads`, `test_limits`, `test_errors`, `test_tutor`) | Rate limits are per process; `Secure` cookies may not work in local Safari (`COOKIE_SECURE=false` for local testing only) |
| AI / safeguarding | Untrusted instructions, context leakage, unauthorised adult–child contact | Mock tutor, all tool calls authorised server-side, minimised student context, verified adult–child messaging, safeguarding events with human review (`test_ai_context`, `test_messaging`) | Mock model only; no content moderation of allowed messages; real-model prompt/moderation limits documented in [docs/WORKFLOWS.md](docs/WORKFLOWS.md) §36–§37 |
| Detection / response | Insider bulk export, privilege probing, brute force | Correlated rules over 15 minutes; adult accounts on high severity contained automatically (sessions revoked, exports blocked); Incidents page with timeline, close and lift (`test_detection`, browser INC-011 test) | Fixed thresholds; children never contained, so a person must review |
| Infrastructure / insiders | Secret exposure, privileged misuse, audit tampering, backup corruption | Env-only secrets, restricted DB role, append-only HMAC audit chain with external checkpoints, AES-256-GCM encrypted backups with checksum and journal replay (`test_audit_chain`, `test_recovery`, DR drill) | DB owner + HMAC key compromise can forge history; checkpoint truncation window is one minute; backups on the same host (cloud design in GCP_MAPPING) |

### Known limitations

Recorded in [docs/DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) §3.17 (K1–K7):
no password-change route or forced temporary-password change; no API route for
student transfer or removing a teacher from a class; local Safari `Secure`
cookie caveat; export-then-erase transfer edge case; single-worker job-claim
race; in-memory rate limits; audit entries never purged; inactive accounts not
automatically deleted; no guardian account-creation route. No public cloud
deployment was performed (the design is in [docs/GCP_MAPPING.md](docs/GCP_MAPPING.md)).
The AI tutor is a controlled mock. The full list, with residual risks, is in
[docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) §6–§7.

## AI usage declaration

AI-assisted development was used (Claude Code). The candidate made the design
decisions and reviewed the result; tools, contributions, verification and what
data the assistant saw are in [docs/AI_USAGE.md](docs/AI_USAGE.md).

## Scope and safety

Use only this isolated local sandbox and the supplied synthetic dataset. Do not
commit `.env`, real personal data, secrets or production code. No external
scanning or testing of live infrastructure is authorised.

Demo video: add the submitted video URL here.

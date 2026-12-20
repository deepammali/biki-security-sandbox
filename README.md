# BIKI — Secure Learning Platform Sandbox

Candidate: **Deepam Mali** · BIKI Cybersecurity & Data Integrity technical assessment

A local prototype of the BIKI learning platform, built around verified security
controls. **Levels 1 and 2 are complete; all 12 incident scenarios are reproduced and covered by tests.**

React 19 + TypeScript · FastAPI (Python 3.12) · PostgreSQL 17 · Docker.
Synthetic data only. The AI tutor is a local mock; no external service is called.

## Run it

Needs Docker, and Node 22 for the browser tests.

```bash
cp .env.example .env    # replace every placeholder
docker compose run --rm tools python -m app.tools.setup_db   # import dataset, create demo accounts
docker compose up -d --build
```

Generate keys with `python3 -c "import secrets; print(secrets.token_hex(32))"`.

- UI: http://localhost:5173
- API docs: http://localhost:8000/docs

Re-running `setup_db` resets everything to the seeded baseline.

**Demo accounts** all use `DEMO_PASSWORD` from your `.env`, and you sign in with the email:

| Role | Email |
|---|---|
| Student STU-001 | `learner01@example.invalid` |
| Teacher TCH-001 | `teacher1@example.invalid` |
| Guardian GRD-001 | `guardian1@example.invalid` |
| School admin ADM-001 | `schooladmin1@example.invalid` |
| Platform admin PLT-001 | `platformadmin@example.invalid` |

## Tests

| Suite | Command | Result |
|---|---|---|
| Backend (real PostgreSQL, only time mocked) | `docker compose run --rm tools pytest` | 251 passed |
| Browser (React → proxy → API → DB) | `cd frontend && npm ci && npx playwright install chromium && npx playwright test` | 9 passed |
| Disaster-recovery drill | `docker compose run --rm -e BACKUP_KEY=<64 hex> tools python -m app.tools.dr_drill` | restore + replay verified |
| Dependency audit | `pip-audit` / `npm audit` | 0 known vulnerabilities |

Raw output is in [evidence/](evidence/). The case-by-case report is [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## What is protected, and how

| Area | Key controls | Incidents |
|---|---|---|
| Identity | Argon2id passwords; HttpOnly SameSite=Strict session cookie stored only as a hash; per-role expiry; login throttling; CSRF header | — |
| Authorisation | One central `can()` policy (RBAC + ABAC) with school, class and verified-guardian scope; denied records return 404 and are logged | INC-001, INC-002 |
| Academic integrity | Server-side marking; attempt limit in the database; retry keys and row locks prevent duplicates; versioned, audited corrections | INC-003, INC-004 |
| Child privacy | Consent per purpose; withdrawal stops live work; minimal exports; export-then-erase; retention purge; masked logs | INC-005 |
| Browser | Strict CSP; content rendered as text; shared-device and cross-tab logout; offline queue per account | INC-006, INC-007 |
| AI tutor | Context limited to the student's own data; every tool call checked with the student's permissions | INC-008 |
| Audit | HMAC-chained log plus an external checkpoint: edits, deletions and truncation are detected | INC-009 |
| Safeguarding | Adult–child messaging only for verified pairs; blocked attempts go to human review | INC-010 |
| Detection | Correlated rules; adult accounts automatically contained on high severity; Incidents page | INC-011 |
| Recovery | AES-256-GCM backups; restore into an isolated database; journal replay keeps erasures and withdrawals | INC-012 |

## Known limitations

- No password-change route.
- No API routes for student transfer or removing a teacher from a class.
- Rate limits are held in memory.
- Audit entries are never purged.
- Inactive accounts are not deleted automatically.
- No cloud deployment; there is a design on paper.

Full list and residual risks: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) §6–7.

## Documentation

| Document | Contents |
|---|---|
| [THREAT_MODEL.md](docs/THREAT_MODEL.md) | Assets, trust boundaries, STRIDE threats with the test for each, residual risks |
| [PERMISSIONS.md](docs/PERMISSIONS.md) | Permission matrix |
| [SCHEMA.md](docs/SCHEMA.md) | Database schema |
| [WORKFLOWS.md](docs/WORKFLOWS.md) | Architecture and every workflow as a diagram |
| [API.md](docs/API.md) | Every endpoint (generated from OpenAPI) |
| [TEST_REPORT.md](docs/TEST_REPORT.md) | 66 cases: actor, state, operation, expected, actual, pass/fail |
| [DESIGN_DECISIONS.md](docs/DESIGN_DECISIONS.md) | Each decision and the reason for it |
| [GCP_MAPPING.md](docs/GCP_MAPPING.md) | How this would run on Google Cloud |
| [AI_USAGE.md](docs/AI_USAGE.md) | AI usage declaration |

## AI usage

Built with Claude Code. I made the design decisions; the assistant wrote most
of the code to them, and every claim is backed by the tests above. Details are in
[docs/AI_USAGE.md](docs/AI_USAGE.md).

## Safety

This is a local sandbox only. Never commit `.env`. No live systems were tested.

**Demo video:** _add link_

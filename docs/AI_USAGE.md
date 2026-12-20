# AI usage declaration

> Draft prepared with the AI assistant for the candidate to review and edit.
> It is the candidate's own declaration.

## Tools used

| Tool | Used for |
|---|---|
| Claude Code (Anthropic, model Claude Opus 5.5) in the Claude desktop app | Discussing design options, writing code, tests and documentation, running commands in the local sandbox |
| Mermaid CLI (`@mermaid-js/mermaid-cli`, run locally) | Checking every diagram renders; no diagram was sent to an online service |
| pip-audit, npm audit | Dependency vulnerability checks ([evidence/dependency-audit.txt](../evidence/dependency-audit.txt)) |

No AI service is called by the application: the tutor is a local mock model
(`backend/app/services/ai_context_service.py`).

## Who did what

**The candidate:**
- Made every design decision. For each choice the assistant laid out 2–3
  options with trade-offs, and the candidate chose. The decisions are
  recorded in [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) §1–§2 and §4–§5.1–5.4,
  in the candidate's words. Examples: the schema and its constraints, the
  attempt limit, the retry key per student, RBAC+ABAC, session lifetimes,
  404 for denied records, the consent and withdrawal rules, export-then-erase,
  the retention schedule, and the Level 2 choices (HMAC chain with a
  checkpoint, verified messaging pairs, auto-containment for adults, AES-GCM
  backups).
- Set the working rules: layered architecture, tests written with each
  feature, atomic commits, every workflow documented with a diagram.
- Reviewed the work as it went and asked for an edge-case review, which
  found six bugs (E1–E6, §3.17), all fixed.

**The AI assistant (Claude Code):**
- Wrote most of the code, tests and documentation to those decisions.
- Proposed the smaller implementation choices, marked as such in
  [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) §3 (D1–D119), §4.5 (F1–F8) and
  §5.5 (L1–L21).
- Ran the test suites, the dependency audit and the disaster-recovery drill
  locally, and fixed failures they found.

## Verification

Nothing was accepted on the assistant's word alone:

- 227 backend test functions and 9 browser tests, run locally against real
  PostgreSQL and the real React build ([TEST_REPORT.md](TEST_REPORT.md),
  raw output in [evidence/](../evidence/)).
- Bug fixes were proven by a test that failed before the fix and passed after
  it (for example the submission race and E1–E6).
- Schema drift test, permission-matrix test, layer-import test, and a check
  that no secrets are committed.
- Disaster-recovery drill on disposable databases ([evidence/dr-drill.json](../evidence/dr-drill.json)).
- The candidate reads and can explain the code for the live discussion.

## Data shared with the AI service

Only the repository code and the **synthetic** assessment kit (dataset,
incident scenarios, brief) were visible to the assistant. No real personal
data, no real credentials and no production code were shared. The real
`.env` file was never opened; the sandbox runs with the placeholder
`.env.example`.

## Incomplete tasks and residual risks

See [THREAT_MODEL.md](THREAT_MODEL.md) §6 (residual risks) and §7 (known
limitations K1–K7).

## Shareable links

None. Conversations with the assistant were not published.

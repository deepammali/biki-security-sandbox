# AI usage declaration

**Tool:** Claude Code (Anthropic, Claude Opus 5.5), used in the Claude desktop app.
Mermaid diagrams were checked with the Mermaid CLI, run locally.

**My part:**
- I made every design decision. The assistant laid out the options and I chose.
  These are recorded in [DESIGN_DECISIONS.md](DESIGN_DECISIONS.md) §1–2 and §4–5.
- I set the working rules: layered code, tests with each feature, atomic commits, and documented workflows.
- I reviewed the work and asked for the edge-case review, which found six bugs. All are fixed.

**The assistant's part:**
- Wrote most of the code, tests and documentation to those decisions.
- Proposed the smaller implementation choices, marked D/F/L in DESIGN_DECISIONS §3, §4.5 and §5.5.
- Ran the tests, the audits and the recovery drill locally.

**Verification:**
- 251 backend and 9 browser test results, run against a real database and the real UI ([TEST_REPORT.md](TEST_REPORT.md)).
- Each bug fix is proven by a test that failed before the fix.
- A disaster-recovery drill and a dependency audit, with results in [evidence/](../evidence/).

**Data:** the assistant saw only this code and the synthetic assessment kit.
No real personal data or credentials were shared, and the real `.env` was never opened.
The app itself calls no AI service; the tutor is a local mock.

**Incomplete work and risks:** [THREAT_MODEL.md](THREAT_MODEL.md) §6–7.

# BIKI — Cybersecurity & Data Integrity Engineering
**Candidate:** Deepam Mali  
**Window:** 72 hours from receipt. Level 1 mandatory (60); Level 2 optional (40).

## Kit
- `01_BIKI_Cybersecurity_Technical_Assessment.pdf` — controlling brief and rubric.
- `02_BIKI_Synthetic_Dataset.json` — 489 top-level collection records.
- `03_BIKI_Product_Context.pdf` — business rules and data semantics.
- `04_BIKI_Security_Incident_Scenarios.json` — 12 observations to reproduce.
- `05_BIKI_Frontend_Reference.png` — illustrative React interface.
- This file — packaging and submission.

## Submission
1. Submit accessible GitHub repository URL and demo video URL (maximum five minutes) through the recruitment channel provided by AIRMAN.
2. Include README, local setup commands, dependency lock files, example environment variables without secrets, and reproducible dataset import/seed. Use React + TypeScript, Python/FastAPI and PostgreSQL.
3. Include architecture/data-flow diagrams, database schema, permission matrix, threat model, API docs, and security risk/limitation report.
4. Include automated tests, raw results, and a case-by-case report (ID, actor, state, operation, expected, actual, pass/fail). Minimum 18 Level 1 tests and 8 additional tests if attempting Level 2. Distinguish local execution and mocks.
5. Include AI usage declaration, tools and contributions, verification, and shareable links if available. Clearly identify incomplete tasks and residual risks.
6. Document how evaluators can create demo accounts and reproduce positive/negative cases locally. No hardcoded production credentials.

## Safety and scope
- Test only your own isolated sandbox. No scanning, accessing, or testing live AIRMAN/BIKI infrastructure, real schools, real users, or third-party systems.
- Use only supplied or invented synthetic data. Do not transmit private information to external AI services. Use a controlled mock for AI if desired.
- Do not publish secrets, real personal data, or production code. Do not implement cryptography from scratch.
- No actual cloud deployment or paid API required. Minimal functional UI; focus on verified controls.
- Preserve baseline data and use disposable copies for destructive tests. Incident observations are not authorised updates or answer keys.
- Candidate must independently explain, debug and modify the implementation during a 45–60 minute technical discussion.

The assessment PDF governs in case of ambiguity.

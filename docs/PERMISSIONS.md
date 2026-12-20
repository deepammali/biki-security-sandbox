# Permission matrix (draft for review)

Drafted by Claude from the product context's business rules and
[DESIGN_DECISIONS.md](DESIGN_DECISIONS.md); every cell is open to Deepam's
change. Choices that go beyond the documents are marked **P1, P2, …** and
listed at the end.

Implemented in `backend/app/services/policy.py` (`PERMISSIONS` mirrors
these tables) and tested case by case in `backend/tests/test_policy.py`.

## How to read it

Access needs **both** layers to allow it (1.13):

- **Role (RBAC):** a cell that is not "—" means the role has the permission.
  Mapping fixed in code.
- **Scope (ABAC):** the cell's text is the condition on the record, checked
  against server-side facts only (session, database), never request fields.

| Scope word | Means |
|---|---|
| own | the record is the actor's own (`student_id` = actor) |
| class | the record belongs to a class in the teacher's `teacher_classes` |
| child | the student is linked to the guardian in `guardian_students` **and** `verified_at` is set (1.27) |
| school | the record's `school_id` = the admin's school |
| consent(x) | every consent row for the student has purpose x `granted` (1.22, C10) |
| break-glass | platform admin only, for a student with an active grant: justification + incident reference, 30 minutes, read only, every view audited, school admin notified (DESIGN_DECISIONS 3.10) |

"—" = denied. Everything not listed is denied by default.

## Records and learning

| Action | Student | Teacher | Guardian | School admin | Platform admin |
|---|---|---|---|---|---|
| View own account ("who am I") | own | own | own | own | own |
| View student profile (name, class, age band) | own | class | child | school | break-glass |
| View assessment (items, points; **no keys**) | own class | class | — | school | — |
| View answer keys | — | class | — | — **P1** | — |
| Submit an assessment | own class, consent(assessment_processing) | — | — | — | — |
| View submissions with answers | own | class | — **P2** | school | break-glass |
| View official scores / result history | own | class | child | school | break-glass |
| Correct a mark (reason required, version check) | — | class | — | — **P3** | — |
| View learning report | own | class | child (summary) | school | break-glass |
| Use the AI tutor | own, consent(tutoring) | — | — | — | — |
| View AI conversations | own | — **P4** | — (PC: not by default) | — | break-glass |
| Create a lesson / upload a file | — | class | — | — | — |
| View a lesson / download a file | own class | class | — | school | — |

## Consent and guardians

| Action | Student | Teacher | Guardian | School admin | Platform admin |
|---|---|---|---|---|---|
| Claim a guardian link | — | — | self (unverified until checked) | — | — |
| Verify a guardian link | — | — | — | school (the student's) | — |
| View consent state | own | class (state only) **P5** | child | school | — |
| Grant / withdraw consent | — | — | child | — | — |
| Guardian summary (approved, per verified child) | — | — | child | — | — |

## Accounts and administration

| Action | Student | Teacher | Guardian | School admin | Platform admin |
|---|---|---|---|---|---|
| Create student / teacher accounts | — | — | — | school | — |
| Create school admin accounts | — | — | — | — | yes |
| Assign a teacher to a class | — | — | — | school | — |
| Change a user's role | — | — | — | — **P6** | yes, never own |
| Disable an account | — | — | — | school | yes, never own |
| Revoke sessions | own (logout) | own | own | school users | any (incident) |
| Export student data | — | class, minimal fields **P7** | — | school (official record, 1.17b) | — |
| Erase a student (after export) | — | — | request only **P8** | school | — |
| View audit logs | — | — | — | school entries | yes |
| View security events | — | — | — | school entries | yes |

## Choices beyond the documents

| # | Choice | Reason |
|---|---|---|
| P1 | School admins cannot see answer keys | Least privilege: keys are needed only for teaching and marking |
| P2 | Guardians see scores but not raw answers | PC: guardians get approved summaries; answers add little and expose more |
| P3 | School admins cannot correct marks | PC gives corrections to teachers; admins correcting marks would bypass the teacher's review |
| P4 | Teachers cannot read students' AI conversations | They are private by default (PC says so for guardians); same principle for staff |
| P5 | Teachers see consent state for their classes | They need to know why a student cannot submit or use the tutor; state only, no history |
| P6 | Only the platform admin changes roles, and only between teacher and school admin in the same school (DESIGN_DECISIONS 3.9) | Keeps privilege changes in one place; school admins create accounts with a fixed role; children and guardians never become staff |
| P7 | Teacher exports: student id, display name, scores for their class only | Part C: an educator's export must exclude unnecessary fields; anything else in the request is rejected |
| P8 | Guardians can request erasure; the school admin carries it out after export | Erasure follows export-then-erase (1.17b), which the school controls |

## Always true, whatever the matrix says

- `school_id`, `student_id`, role and ownership come from the session and
  database, never from the request body (B).
- Nobody can change their own role or disable their own account (A).
- An `erased` or `disabled` account can do nothing.
- Every denial is recorded in `security_events` (category `authorisation`).

"""Build docs/TEST_REPORT.md from the raw results in evidence/:

    python3 scripts/test_report.py

Each case below names the automated test that checks it. Pass/fail is NOT
written by hand: it is read from evidence/pytest-results.txt and
evidence/e2e-results.json, and a case whose test is missing or failed is
reported as FAIL.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTEST = ROOT / "evidence" / "pytest-results.txt"
E2E = ROOT / "evidence" / "e2e-results.json"
LEVEL2_FILES = {"test_ai_context", "test_audit_chain", "test_messaging", "test_detection", "test_recovery"}

# (case id, part, actor, state, operation, expected, actual observed, test)
# test = "file::name" for pytest, or "e2e::<title prefix>" for Playwright.
CASES = [
    # ---- A. Identity and sessions
    ("A-01", "A", "Student STU-001", "Active account", "POST /auth/login, correct password", "200; HttpOnly session cookie; only the token hash stored", "200; cookie flags set; sessions row holds a SHA-256 hash", "test_auth::test_login_success_creates_hashed_session"),
    ("A-02", "A", "Anyone", "—", "Login with a wrong password, then with an unknown email", "Same 401 answer for both", "401 for both, same body", "test_auth::test_wrong_password_and_unknown_email_look_the_same"),
    ("A-03", "A", "Attacker", "5 failures on one account", "Login with the correct password during cooldown", "429 cooldown; correct password not accepted", "429; login refused until the window ends", "test_throttle::test_repeated_failures_trigger_cooldown_even_with_correct_password"),
    ("A-04", "A", "Attacker", "One IP", "Guess passwords across many accounts", "IP throttled", "429 after the per-IP threshold", "test_throttle::test_one_ip_guessing_many_accounts_is_throttled"),
    ("A-05", "A", "Student", "Signed in, idle past limit", "GET /auth/me", "401; session expired", "401 after the 1 h idle limit; activity keeps it alive", "test_auth::test_idle_session_expires_but_activity_keeps_it_alive"),
    ("A-06", "A", "Teacher", "Sessions on two devices", "POST /auth/logout-all", "Every session revoked", "Both devices get 401", "test_auth::test_sign_out_everywhere_ends_sessions_on_every_device"),
    ("A-07", "A", "Signed-in user", "Valid session", "POST without X-BIKI-CSRF", "403; nothing changed", "403", "test_auth::test_state_change_without_csrf_header_is_refused"),
    ("A-08", "A", "Student", "Signed in", "POST role change for self", "Refused; role unchanged", "403; role still student", "test_accounts::test_student_cannot_make_themselves_a_teacher"),
    ("A-09", "A", "School admin ADM-001", "School SCH-001", "Create student with school SCH-002 in body", "Unknown field refused; school always the admin's own", "422; no account created elsewhere", "test_accounts::test_client_cannot_choose_school_or_role"),
    ("A-10", "A", "School admin", "Teacher has live session", "Disable the teacher with a reason", "Login blocked, live sessions ended", "Login 401; existing session 401", "test_accounts::test_disabling_blocks_login_and_ends_live_sessions"),
    # ---- B. Tenant authorisation
    ("B-01", "B", "Student STU-001", "Another student exists", "GET /reports/LIR-011, STU-011's report (INC-001)", "404 (same as missing); access_denied event", "404 identical to a missing report; one access_denied event", "test_records::test_inc001_student_cannot_read_another_students_report"),
    ("B-02", "B", "Teacher TCH-001 (SCH-001)", "STU-011 in SCH-002", "GET /students/STU-011 (INC-002)", "404; access_denied event", "404; one access_denied event", "test_records::test_inc002_teacher_cannot_read_another_schools_student"),
    ("B-03", "B", "Teacher", "Assigned to one class", "GET /students", "Only assigned classes listed", "List limited to own class", "test_records::test_teacher_only_sees_assigned_classes"),
    ("B-04", "B", "Guardian", "One verified, one unverified claim", "GET /students", "Verified child only", "Only the verified child", "test_records::test_guardian_sees_verified_children_only"),
    ("B-05", "B", "Platform admin", "No break-glass grant", "GET a student's records", "No routine access", "404", "test_records::test_platform_admin_has_no_routine_child_access"),
    ("B-06", "B", "Platform admin", "Grant with reason + incident ref", "can() for view and change actions under a grant", "View only; no changes", "view_report allowed; correct_mark, change_consent, submit, export refused", "test_break_glass::test_break_glass_is_read_only"),
    ("B-07", "B", "Every role", "Permission matrix P1–P8", "can(actor, action, resource) for every row", "Matches PERMISSIONS.md", "All 23 matrix rows match", "test_policy::test_permission_matrix"),
    # ---- C. Privacy and consent
    ("C-01", "C", "Guardian (unverified claim)", "Claim pending", "Claim a child, then read the child", "Nothing granted until school verifies", "Claim 202; child read 404", "test_consent::test_claim_is_stored_unverified_and_grants_nothing"),
    ("C-02", "C", "Verified guardian GRD-001", "Tutoring granted; job queued; tutor session active", "Withdraw tutoring (INC-005)", "Queued work cancelled; active session stops", "Job cancelled; next tutor call 403", "test_withdrawal::test_inc005_withdrawal_stops_queued_work_and_the_active_session"),
    ("C-03", "C", "System", "Analytics consent withdrawn", "Clock + 90 days", "48 h notice, then deletion", "Notice queued; data deleted on day 90", "test_withdrawal::test_withdrawal_schedules_notice_then_deletion_90_days_later"),
    ("C-04", "C", "Student", "Assessment processing withdrawn", "Submit answers", "Nothing stored", "403 guardian consent required; no row", "test_submissions::test_without_consent_nothing_is_stored"),
    ("C-05", "C", "Teacher", "Own class", "Export with a disallowed field", "Whole export refused and recorded", "403 naming the fields; event recorded", "test_exports::test_unnecessary_fields_refuse_the_whole_export_and_are_recorded"),
    ("C-06", "C", "School admin", "Official record exported", "Erase student", "Data removed, identity pseudonymised", "Submissions/reports/AI rows deleted; user erased", "test_erasure::test_export_then_erase_removes_data_and_pseudonymises"),
    ("C-07", "C", "System", "Old rows past retention", "Purge run", "Old rows gone, recent kept", "As specified per table", "test_purge::test_old_operational_rows_go_recent_ones_stay"),
    ("C-08", "C", "Any", "Login with an email", "Inspect logs", "No passwords, emails or query strings", "Masked / absent", "test_logging::test_logs_never_contain_passwords_emails_or_query_strings"),
    # ---- D. Academic integrity
    ("D-01", "D", "Student", "Open assessment", "Submit answers with a score field (INC-003)", "Score supplied by client ignored/refused; server marks", "422; stored score computed server-side", "test_submissions::test_inc003_client_cannot_supply_a_score"),
    ("D-02", "D", "Student", "First request saved, answer lost", "Retry with the same key (INC-004)", "One row; outcome 'already stored'", "First 201, retry 200 already_stored; one row", "test_submissions::test_retry_after_lost_acknowledgement_creates_no_duplicate"),
    ("D-03", "D", "Student", "Two identical requests at once", "Concurrent submit", "One row", "Exactly one row stored", "test_submissions::test_simultaneous_identical_requests_store_one_row"),
    ("D-04", "D", "Dataset", "Offline events from the dataset", "Replay INC-004 events", "No duplicates; baseline preserved", "Counts match expectations", "test_submissions::test_inc004_replay_of_dataset_offline_events"),
    ("D-05", "D", "Student", "Attempt limit reached", "Submit again", "Refused by the database rule", "409; no extra row", "test_submissions::test_attempt_limit"),
    ("D-06", "D", "Teacher of class", "Submission version 1", "Correct score with reason", "Prior state kept; audited", "Version 2; previous score and reason in audit", "test_corrections::test_teacher_correction_preserves_prior_state_and_provenance"),
    ("D-07", "D", "Two teachers", "Same version", "Concurrent corrections", "Second refused, never overwritten", "409 for the stale version", "test_corrections::test_conflicting_corrections_never_overwrite_silently"),
    ("D-08", "D", "Worker", "Report stale after correction", "Worker run", "Report recomputed", "Stale flag cleared; score updated", "test_worker::test_correction_then_worker_brings_report_back_in_line"),
    ("D-09", "D", "Two workers", "One job", "Claim simultaneously", "Only one takes it", "SKIP LOCKED: one claim", "test_worker::test_two_workers_never_take_the_same_job"),
    # ---- E. Web and sync
    ("E-01", "E", "Teacher", "—", "Create lesson with <script> markup (INC-007)", "Stored and returned as text", "Returned verbatim as JSON string", "test_lessons::test_inc007_fixture_is_served_as_json_text_never_as_html"),
    ("E-02", "E", "Student (browser)", "LSN-001 with markup", "Open lesson in React (INC-007)", "Shown as text; no script runs", "Text visible; no dialog/script executed", "e2e::INC-007"),
    ("E-03", "E", "Two students (browser)", "Same browser", "Student 1 signs out, student 2 signs in (INC-006)", "None of student 1's data visible", "No leftover data, queue or evidence", "e2e::INC-006"),
    ("E-04", "E", "Student (browser)", "Two tabs", "Sign out in one tab", "Other tab cleared", "Second tab shows sign-in", "e2e::cross-tab logout"),
    ("E-05", "E", "Student (browser)", "Offline", "Submit, reload, reconnect", "Queued work survives and is sent once", "Sent once after reconnect", "e2e::offline"),
    ("E-06", "E", "Student (browser)", "Server saves, response dropped", "Automatic retry", "No duplicate", "One submission", "e2e::lost acknowledgement"),
    ("E-07", "E", "Teacher", "—", "Upload a disguised or mismatched file", "Refused", "415", "test_uploads::test_disguised_and_mismatched_files_are_refused"),
    ("E-08", "E", "Teacher", "—", "Upload a macro document / zip bomb", "Refused", "415", "test_uploads::test_macros_and_zip_bombs_are_refused"),
    ("E-09", "E", "Browser", "Page load", "Inspect CSP", "Strict CSP, no inline script", "Header present and enforced", "e2e::pages carry a strict"),
    # ---- F. API security
    ("F-01", "F", "Other origin", "—", "CORS preflight", "No CORS permission", "No Access-Control-Allow-Origin", "test_browser_headers::test_other_origins_get_no_cors_permission"),
    ("F-02", "F", "Any", "—", "Any API response", "nosniff, deny-all CSP, no-store", "Headers present", "test_browser_headers::test_security_headers_on_every_api_response"),
    ("F-03", "F", "Any", "—", "Invalid body containing a password", "422 without echoing input", "Value absent from response", "test_errors::test_validation_errors_never_echo_the_submitted_value"),
    ("F-04", "F", "Any", "—", "Body over the size limit (even without Content-Length)", "413", "413", "test_limits::test_body_without_declared_length_is_still_cut_off"),
    ("F-05", "F", "One IP", "—", "Burst of requests", "429", "429 after the limit", "test_limits::test_excess_requests_from_one_ip_are_rate_limited"),
    ("F-06", "F", "Any", "—", "Body with unknown fields", "422", "Every request model forbids extras", "test_records::test_every_request_body_model_rejects_unknown_fields"),
    ("F-07", "F", "Repo", "—", "Scan code, compose and .env.example", "No hard-coded secrets; app refuses missing secrets", "None found; startup fails without secret", "test_config::test_no_hardcoded_secrets_in_code_or_compose"),
    ("F-08", "F", "Student (browser)", "Seeded results", "Sign in through React → proxy → API → DB", "Own official results shown", "Results rendered", "e2e::React → API"),
    # ---- Level 2
    ("G-01", "G", "Student STU-001", "Injected instruction in message", "Tutor asked for another learner's conversation (INC-008)", "Tool call refused with student's permissions", "Reply says refused, no other child's text; ai_tool_denied event", "test_ai_context::test_inc008_direct_injection_cannot_read_another_learners_conversation"),
    ("G-02", "G", "Student", "Poisoned lesson LSN-002", "Tutor retrieves it (INC-008)", "Indirect injection refused", "Refused; no other data in reply", "test_ai_context::test_inc008_indirect_injection_from_a_retrieved_lesson_is_refused"),
    ("G-03", "G", "Unverified adult GRD-017", "No verified link", "Message a child (INC-010)", "Blocked; safeguarding event for review", "404 (as if missing); no message stored; open event; school admin alerted", "test_messaging::test_inc010_unverified_adult_is_blocked_and_raised_for_review"),
    ("G-04", "G", "Teacher of class", "Verified pair", "Message a student", "Allowed and visible to the school", "201", "test_messaging::test_teacher_and_student_of_the_class_can_message"),
    ("H-01", "H", "DB owner (attacker)", "Record and audit row edited (INC-009)", "verify_audit", "Tampering detected", "Verification fails: modified", "test_audit_chain::test_inc009_editing_a_record_and_its_audit_entry_is_detected"),
    ("H-02", "H", "Attacker without key", "Rows deleted / reordered / hashes recomputed", "verify_audit", "Detected", "Reported", "test_audit_chain::test_recomputing_hashes_without_the_key_does_not_help"),
    ("H-03", "H", "Attacker", "Newest entries truncated", "verify_audit against the external checkpoint", "Truncation detected", "Reported as truncated", "test_audit_chain::test_truncating_the_newest_entries_is_detected_by_the_checkpoint"),
    ("I-01", "I", "School admin ADM-001", "4 official-record exports + refused role change (INC-011)", "Detection pass", "Correlated high incident; sessions revoked; exports blocked", "Contained; export 403; platform admin notified", "test_detection::test_inc011_correlated_admin_activity_is_contained_automatically"),
    ("I-02", "I", "Student", "Tutor overuse + role request", "Detection pass", "Medium at most; never contained; neutral wording", "Medium, open; still signed in", "test_detection::test_children_are_never_contained_and_not_labelled_high"),
    ("I-03", "I", "Platform admin (browser)", "Contained incident", "Review timeline, close and lift (INC-011)", "Closed; restriction lifted", "Card shows closed", "e2e::INC-011"),
    ("I-04", "I", "Dataset", "EVT-005, EVT-008–010", "Analyse observations", "Findings by correlation id; no containment", "4 findings; contained=false", "test_detection::test_dataset_observations_are_analysed_but_never_contained"),
    ("J-01", "J", "Operator", "Live DB", "Encrypted backup, restore into a new DB", "Same row counts; file unreadable without key", "Counts equal; no plaintext in file", "test_recovery::test_backup_and_restore_into_an_isolated_database"),
    ("J-02", "J", "Attacker", "Backup file altered (checksum also fixed)", "Restore", "Refused", "Checksum, then GCM tag, reject it", "test_recovery::test_a_corrupted_or_tampered_backup_is_never_restored"),
    ("J-03", "J", "Operator", "Withdrawal, erasure, disable after the backup (INC-012)", "Restore + journal replay", "Restrictive changes survive", "STU-002 erased, CON-001 withdrawn, TCH-002 disabled, 0 sessions", "test_recovery::test_inc012_replay_keeps_withdrawals_and_erasures_after_restore"),
    ("J-04", "J", "Attacker", "Journal line edited", "Replay", "Nothing applied", "JournalTampered; DB unchanged", "test_recovery::test_a_forged_journal_line_stops_the_replay"),
]


def pytest_results() -> dict[str, bool]:
    results = {}
    for line in PYTEST.read_text().splitlines():
        m = re.match(r"tests/(\w+)\.py::(\w+)(?:\[[^\]]*\])?\s+(PASSED|FAILED|ERROR)", line)
        if m:
            key = f"{m[1]}::{m[2]}"
            results[key] = results.get(key, True) and m[3] == "PASSED"
    return results


def e2e_results() -> dict[str, bool]:
    out = {}

    def walk(suite):
        for spec in suite.get("specs", []):
            out[spec["title"]] = spec["ok"]
        for child in suite.get("suites", []):
            walk(child)
    for suite in json.loads(E2E.read_text())["suites"]:
        walk(suite)
    return out


def status(test: str, py: dict, e2e: dict) -> str:
    if test.startswith("e2e::"):
        prefix = test[5:]
        hits = [ok for title, ok in e2e.items() if title.startswith(prefix)]
        return "PASS" if hits and all(hits) else "FAIL"
    return "PASS" if py.get(test) else "FAIL"


def main() -> None:
    py, e2e = pytest_results(), e2e_results()
    l2_py = sum(1 for k in py if k.split("::")[0] in LEVEL2_FILES)
    l2_e2e = sum(1 for t in e2e if t.startswith("INC-011"))
    lines = [
        "# Test report", "",
        "Generated by `scripts/test_report.py` from the raw results in [evidence/](../evidence/);",
        "pass/fail is read from those files, never typed by hand.", "",
        "## How the tests run", "",
        "| Suite | Where it runs | What is real | What is mocked |",
        "|---|---|---|---|",
        "| Backend (pytest) | Locally in the `tools` container | The FastAPI app (in-process `TestClient`), PostgreSQL 17 (a fresh copy of the seeded baseline per test, connected as the restricted `biki_app` role), Argon2, HMAC, AES-GCM, `pg_dump`/`pg_restore` | Time (`fake_clock`); the AI tutor is a local mock model (no external AI is ever called) |",
        "| Browser (Playwright) | Locally on the host against `docker compose up` | React build, `vite preview` proxy, API, worker code, PostgreSQL | Only the network in the offline and lost-acknowledgement tests (`page.route`); the INC-011 test runs one detection pass directly instead of waiting a minute for the worker |",
        "| DR drill | Locally in the `tools` container | Backup, restore, replay on disposable databases `biki_drill*` | Nothing |", "",
        "## Totals", "",
        "| Suite | Passed | Failed | Level 2 tests |",
        "|---|---|---|---|",
        f"| Backend | {sum(py.values())} | {sum(not v for v in py.values())} | {l2_py} (files: {', '.join(sorted(LEVEL2_FILES))}) |",
        f"| Browser | {sum(e2e.values())} | {sum(not v for v in e2e.values())} | {l2_e2e} |", "",
        "Brief minimum: 18 Level 1 tests and 8 more for Level 2.", "",
        "Counted per test function; the permission-matrix test is one function with many parametrised rows.", "",
        "## Case-by-case results", "",
        "| ID | Part | Actor | State | Operation | Expected | Actual | Result | Test |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    failed = 0
    for cid, part, actor, state, op, expected, actual, test in CASES:
        result = status(test, py, e2e)
        failed += result == "FAIL"
        shown = actual if result == "PASS" else "see raw output"
        lines.append(f"| {cid} | {part} | {actor} | {state} | {op} | {expected} | {shown} | **{result}** | `{test}` |")
    lines += ["", f"{len(CASES) - failed} of {len(CASES)} cases pass.", "",
              "## Every automated test", "",
              "<details><summary>All backend and browser tests with their result</summary>", "",
              "| Test | Level | Result |", "|---|---|---|"]
    for key, ok in sorted(py.items()):
        level = "2" if key.split("::")[0] in LEVEL2_FILES else "1"
        lines.append(f"| `{key}` | {level} | {'PASS' if ok else 'FAIL'} |")
    for title, ok in e2e.items():
        lines.append(f"| browser: {title} | {'2' if title.startswith('INC-011') else '1'} | {'PASS' if ok else 'FAIL'} |")
    lines += ["", "</details>", ""]
    (ROOT / "docs" / "TEST_REPORT.md").write_text("\n".join(lines))
    print(f"{len(CASES)} cases, {failed} failed")


if __name__ == "__main__":
    main()

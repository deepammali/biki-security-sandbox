"""Feature 19: privacy-safe logs and masking (brief C)."""

import logging
import os

from app.core.logging_setup import RedactEmails, mask_emails
from tests.conftest import as_user, login

STUDENT = "learner01@example.invalid"


def test_mask_emails():
    assert mask_emails("contact learner01@example.invalid now") == "contact l***@example.invalid now"
    assert mask_emails("no address here") == "no address here"


def test_filter_masks_emails_in_any_log_record():
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "user %s failed", (STUDENT,), None)
    RedactEmails().filter(record)
    assert record.getMessage() == "user l***@example.invalid failed"


def test_logs_never_contain_passwords_emails_or_query_strings(client, caplog, fake_clock):
    caplog.set_level(logging.INFO)
    login(client, STUDENT, "wrong-password-123")
    for _ in range(4):
        login(client, STUDENT, "wrong-password-123")  # 5th failure starts a cooldown -> guardian alert
    login(client, STUDENT)
    as_user(client, "TCH-001")
    client.get("/students/STU-001", params={"note": "learner01@example.invalid"})
    # Server-side logs only: `httpx` is the test client's own logger, not the API's.
    text = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("httpx"))
    assert "GET /students/STU-001 200" in text           # the access log line exists
    assert "note=" not in text                           # query strings are not logged
    assert "wrong-password-123" not in text and os.environ["DEMO_PASSWORD"] not in text
    assert STUDENT not in text                           # no plain email anywhere
    assert "simulated email template=login_cooldown recipient=GRD-001 subject=STU-001" in text  # ids only

"""Privacy-safe logging (feature 19; brief C: unnecessary personal fields
are absent from logs).

- Our access log records method, path, status and duration only: no query
  string, no body, no cookies, no headers.
- A filter on every handler masks anything shaped like an email address
  (`learner01@example.invalid` -> `l***@example.invalid`), as a safety net
  in case some message ever includes one.
- Passwords, tokens and request bodies are never logged by our code.
"""

import logging
import re

EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")


def mask_emails(text: str) -> str:
    return EMAIL.sub(r"\1***@\2", text)


class RedactEmails(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_emails(record.getMessage())
        record.args = ()
        return True


def configure() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    handler.addFilter(RedactEmails())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True

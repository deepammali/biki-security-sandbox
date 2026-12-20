"""The one place the app reads the current time.

Tests replace `now` to simulate expiry without waiting (the brief asks for
injected clocks in expiry tests).
"""

from datetime import datetime, timezone


def now() -> datetime:
    return datetime.now(timezone.utc)

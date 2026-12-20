"""Test setup: every test gets its own fresh copy of the seeded baseline.

Run inside Docker (real PostgreSQL, nothing mocked):
    docker compose run --rm tools pytest
"""

import logging
import os
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.main  # noqa: F401  (imports the app, which binds the default engine)
from app.core import clock, config
from app.core import db as app_db
from app.api import limits
from app.api.deps import CSRF_HEADER
from app.tools.setup_db import admin_connection, copy_database, drop_database

DEMO_PASSWORD = os.environ["DEMO_PASSWORD"]
logging.getLogger("httpx").setLevel(logging.WARNING)  # the test client's own request log
CLIENT_IP = "203.0.113.10"  # documentation range (RFC 5737), never a real host


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    """Every test starts with an empty rate-limit window."""
    limits.reset()


@pytest.fixture(autouse=True)
def own_journal(tmp_path, monkeypatch):
    """Every test gets its own external journal folder (audit checkpoints)."""
    monkeypatch.setattr(config, "JOURNAL_DIR", str(tmp_path / "journal"))


@pytest.fixture
def database():
    """A disposable copy of the baseline; the API talks to it as biki_app."""
    name = f"biki_test_{uuid.uuid4().hex[:10]}"
    engine, conn = admin_connection()
    copy_database(conn, name)
    app_db.init_engine(config.app_db_url(name))
    yield name
    app_db.engine.dispose()
    drop_database(conn, name)
    conn.close()
    engine.dispose()


@pytest.fixture
def client(database):
    """HTTPS (so the Secure cookie is sent back) and the CSRF header set."""
    with TestClient(app.main.app, base_url="https://testserver", headers={CSRF_HEADER: "1"},
                    client=(CLIENT_IP, 50000)) as c:
        yield c


@pytest.fixture
def sql(database):
    """Run SQL against the test database as the app role, for state assertions."""
    def run(statement: str, **params):
        with app_db.engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.all() if result.returns_rows else []
    return run


class FakeClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 18, 9, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.current

    def advance(self, **delta) -> None:
        from datetime import timedelta
        self.current += timedelta(**delta)


@pytest.fixture
def fake_clock(monkeypatch):
    """Injected clock (the brief asks for this in expiry tests)."""
    fake = FakeClock()
    monkeypatch.setattr(clock, "now", fake.now)
    return fake


def make_client(ip: str = CLIENT_IP) -> TestClient:
    """An extra browser/device, optionally from another IP address."""
    return TestClient(app.main.app, base_url="https://testserver", headers={CSRF_HEADER: "1"},
                      client=(ip, 50000))


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


# Seed accounts used across tests (all synthetic, example.invalid).
EMAIL = {
    "STU-001": "learner01@example.invalid",
    "STU-002": "learner02@example.invalid",
    "STU-004": "learner04@example.invalid",
    "TCH-001": "teacher1@example.invalid",
    "TCH-002": "teacher2@example.invalid",
    "TCH-003": "teacher3@example.invalid",
    "TCH-004": "teacher4@example.invalid",
    "GRD-001": "guardian1@example.invalid",
    "GRD-003": "guardian3@example.invalid",
    "GRD-017": "unverified.adult@example.invalid",
    "ADM-001": "schooladmin1@example.invalid",
    "ADM-002": "schooladmin2@example.invalid",
    "PLT-001": "platformadmin@example.invalid",
}


def as_user(client: TestClient, user_id: str) -> TestClient:
    """Sign the client in as a seed account."""
    assert login(client, EMAIL[user_id]).status_code == 200
    return client

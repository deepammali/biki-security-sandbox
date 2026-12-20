"""Feature 34: secrets only from the environment; fail fast without them (brief F)."""

import os
import re
from pathlib import Path

import pytest

from app.core import config

REPO = Path(os.environ.get("REPO_ROOT", Path(__file__).resolve().parents[2]))


def test_missing_secret_stops_the_app_instead_of_using_a_default(monkeypatch):
    monkeypatch.delenv("APP_DB_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="missing required environment variable APP_DB_PASSWORD"):
        config.app_db_url()
    monkeypatch.delenv("LOG_HMAC_KEY", raising=False)
    with pytest.raises(RuntimeError, match="LOG_HMAC_KEY"):
        config.log_hmac_key()


def test_env_example_holds_placeholders_only():
    values = dict(line.split("=", 1) for line in (REPO / ".env.example").read_text().splitlines()
                  if line and not line.startswith("#"))
    for name in ("POSTGRES_PASSWORD", "APP_DB_PASSWORD", "DEMO_PASSWORD", "LOG_HMAC_KEY", "AUDIT_HMAC_KEY"):
        assert values[name].startswith("replace-with"), name


def test_real_env_file_is_git_ignored():
    assert ".env" in (REPO / ".gitignore").read_text().splitlines()


def test_no_hardcoded_secrets_in_code_or_compose():
    pattern = re.compile(r"(password|secret|hmac_key)\s*[:=]\s*['\"][^'\"$]{6,}['\"]", re.IGNORECASE)
    assert pattern.search('password = "hunter22"') and pattern.search("secret: 'abcdefgh'")  # the check works
    files = list((REPO / "backend" / "app").rglob("*.py")) + [REPO / "docker-compose.yml"]
    assert len(files) > 30
    offenders = [str(f) for f in files if pattern.search(f.read_text())]
    assert offenders == []

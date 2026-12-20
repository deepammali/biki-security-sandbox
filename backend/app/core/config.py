"""Settings, read from environment variables only (no secrets in code)."""

import os

APP_DB_USER = "biki_app"  # fixed: backend/sql/grants.sql grants to this role
BASELINE_DB = "biki_baseline"  # seeded template; never modified after setup


def _env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"missing required environment variable {name}")
    return value


DB_HOST = _env("DB_HOST", "localhost")
DB_PORT = _env("DB_PORT", "5432")
DB_NAME = _env("DB_NAME", "biki")
COOKIE_SECURE = _env("COOKIE_SECURE", "true").lower() == "true"
# The only browser origin allowed to call the API with credentials (feature 28).
FRONTEND_ORIGIN = _env("FRONTEND_ORIGIN", "http://localhost:5173")
# Where uploaded lesson files are stored: outside anything served directly (1.20).
UPLOAD_DIR = _env("UPLOAD_DIR", "/tmp/biki-uploads")


# External, append-only files outside the database (audit checkpoints, recovery journal).
JOURNAL_DIR = _env("JOURNAL_DIR", "/tmp/biki-journal")


BACKUP_DIR = _env("BACKUP_DIR", "/tmp/biki-backups")


def backup_key() -> bytes:
    """AES-256 key for backups (5.4): 64 hex characters, only in the environment."""
    key = bytes.fromhex(_env("BACKUP_KEY"))
    if len(key) != 32:
        raise RuntimeError("BACKUP_KEY must be 64 hex characters (32 bytes)")
    return key


def audit_hmac_key() -> bytes:
    """Key for the audit HMAC chain (5.1). Only in the environment, never in the database."""
    return _env("AUDIT_HMAC_KEY").encode()


def log_hmac_key() -> bytes:
    """Key for hashing login identifiers in security events (1.29 C20)."""
    return _env("LOG_HMAC_KEY").encode()


def db_url(user: str, password: str, database: str) -> str:
    return f"postgresql+psycopg://{user}:{password}@{DB_HOST}:{DB_PORT}/{database}"


def app_db_url(database: str = DB_NAME) -> str:
    """URL for the restricted app role (used by the API)."""
    return db_url(APP_DB_USER, _env("APP_DB_PASSWORD"), database)


def owner_db_url(database: str) -> str:
    """URL for the owner role (setup, seeding and tests only)."""
    return db_url(_env("POSTGRES_USER"), _env("POSTGRES_PASSWORD"), database)

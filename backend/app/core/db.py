"""Database engine and per-request sessions."""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

SessionLocal = sessionmaker(expire_on_commit=False)
engine: Engine | None = None


def init_engine(url: str) -> None:
    """Point the app at a database (called at startup, and by tests)."""
    global engine
    if engine is not None:
        engine.dispose()
    engine = create_engine(url, pool_pre_ping=True)
    SessionLocal.configure(bind=engine)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one database session per request."""
    with SessionLocal() as db:
        yield db

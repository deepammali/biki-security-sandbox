"""Build the databases from scratch (owner role only).

    docker compose run --rm tools python -m app.tools.setup_db

1. Ensure the restricted app role exists with the configured password.
2. Rebuild `biki_baseline`: schema.sql + grants.sql + validated seed data.
   It is then marked as a template and never modified again.
3. Recreate the working database `biki` as a copy of the baseline.

Tests and scenario demos also copy the baseline (DESIGN_DECISIONS 2.5), so
nothing destructive ever touches it.
"""

import os
from pathlib import Path

from psycopg import sql
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core import config
from app.tools.seed import load_dataset, seed

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def admin_connection():
    """Autocommit connection to the maintenance database, for CREATE/DROP DATABASE."""
    engine = create_engine(config.owner_db_url("postgres"), isolation_level="AUTOCOMMIT")
    return engine, engine.connect()


def ensure_app_role(conn) -> None:
    exists = conn.exec_driver_sql(
        "SELECT 1 FROM pg_roles WHERE rolname = %s", (config.APP_DB_USER,)
    ).first()
    verb = "ALTER" if exists else "CREATE"
    statement = sql.SQL("{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
        sql.SQL(verb), sql.Identifier(config.APP_DB_USER), sql.Literal(os.environ["APP_DB_PASSWORD"])
    )
    conn.connection.dbapi_connection.execute(statement)


def drop_database(conn, name: str) -> None:
    exists = conn.exec_driver_sql("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).first()
    if exists:
        conn.exec_driver_sql(f'ALTER DATABASE "{name}" IS_TEMPLATE false')  # templates can't be dropped
        conn.exec_driver_sql(f'DROP DATABASE "{name}" WITH (FORCE)')


def copy_database(conn, name: str, template: str = config.BASELINE_DB) -> None:
    """Fresh database as a copy of the seeded baseline (used by tests too)."""
    drop_database(conn, name)
    conn.exec_driver_sql(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')


def build_baseline(conn) -> None:
    drop_database(conn, config.BASELINE_DB)
    conn.exec_driver_sql(f'CREATE DATABASE "{config.BASELINE_DB}"')

    engine = create_engine(config.owner_db_url(config.BASELINE_DB))
    with engine.begin() as baseline:
        baseline.exec_driver_sql((SQL_DIR / "schema.sql").read_text())
        baseline.exec_driver_sql((SQL_DIR / "grants.sql").read_text())
    with Session(engine) as db, db.begin():
        seed(db, load_dataset(os.environ["DATASET_PATH"]), os.environ["DEMO_PASSWORD"])
    engine.dispose()  # a template must have no open connections

    conn.exec_driver_sql(f'ALTER DATABASE "{config.BASELINE_DB}" IS_TEMPLATE true')


def main() -> None:
    engine, conn = admin_connection()
    with conn:
        ensure_app_role(conn)
        build_baseline(conn)
        copy_database(conn, config.DB_NAME)
    engine.dispose()
    print(f"ready: {config.BASELINE_DB} (template) and {config.DB_NAME} (working copy)")


if __name__ == "__main__":
    main()

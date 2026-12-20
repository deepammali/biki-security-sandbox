"""Readable record ids such as SUB-101 (DESIGN_DECISIONS 1.29 C1).

Numbers come from a Postgres sequence per prefix, so two simultaneous
requests can never get the same id. The format is also checked by a CHECK
constraint on each table.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import ID_PREFIXES


def next_id(db: Session, prefix: str) -> str:
    if prefix not in ID_PREFIXES:
        raise ValueError(f"unknown id prefix {prefix}")
    number = db.execute(text(f"SELECT nextval('{prefix.lower()}_id_seq')")).scalar_one()
    return f"{prefix}-{number:03d}"

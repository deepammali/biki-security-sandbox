"""Operator check of the audit chain (INC-009):

    docker compose run --rm tools python -m app.tools.verify_audit

Exit code 0 = chain intact; 1 = tampering detected (problems printed).
"""

import json
import sys

from app.core import clock, config
from app.core.db import SessionLocal, init_engine
from app.services import audit_service


def main() -> None:
    init_engine(config.owner_db_url(config.DB_NAME))
    with SessionLocal() as db:
        result = audit_service.verify(db, None, clock.now())
    print(json.dumps(result.__dict__, indent=2))
    sys.exit(0 if result.ok else 1)


if __name__ == "__main__":
    main()

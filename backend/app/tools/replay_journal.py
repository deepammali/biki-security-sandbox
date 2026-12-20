"""Replay the recovery journal onto a restored database (INC-012):

    python -m app.tools.replay_journal <target_database> <manifest.json>
"""

import json
import sys
from pathlib import Path

from app.core import clock, config
from app.core.db import SessionLocal, init_engine
from app.services import journal_service, recovery_service

if __name__ == "__main__":
    target, manifest = sys.argv[1], json.loads(Path(sys.argv[2]).read_text())
    init_engine(config.owner_db_url(target))
    with SessionLocal() as db:
        report = recovery_service.replay(db, journal_service.read(), manifest["audit_head_id"], clock.now())
    print(json.dumps(report.__dict__, indent=2))

"""Background worker: docker compose runs it as the `worker` service.
Runs queued jobs, the retention purge once a day, and writes an audit
checkpoint to the external journal and runs threat detection every minute.

    python -m app.tools.worker

Connects as the restricted app role, like the API.
"""

import time

from app.core import clock, config
from app.core.db import SessionLocal, init_engine
from app.services import audit_service, detection_service, job_service, journal_service, purge_service

IDLE_SECONDS = 2
CHECKPOINT_EVERY_SECONDS = 60


def main() -> None:
    init_engine(config.app_db_url())
    last_purge_day = None
    last_checkpoint = None
    while True:
        now = clock.now()
        if last_checkpoint is None or (now - last_checkpoint).total_seconds() >= CHECKPOINT_EVERY_SECONDS:
            with SessionLocal() as db:  # restrictive changes to the recovery journal (5.4)
                journal_service.export(db)
            with SessionLocal() as db:  # audit chain head to the external file (5.1)
                audit_service.write_checkpoint(db, now)
            with SessionLocal() as db:  # threat detection and containment (5.3)
                detection_service.run(db, now)
            last_checkpoint = now
        if now.date() != last_purge_day:  # retention purge once a day (feature 21)
            with SessionLocal() as db:
                purge_service.run(db, now)
            last_purge_day = now.date()
        with SessionLocal() as db:
            job = job_service.run_once(db, now)
        if job is None:
            time.sleep(IDLE_SECONDS)


if __name__ == "__main__":
    main()

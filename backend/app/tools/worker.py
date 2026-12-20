"""Background worker: docker compose runs it as the `worker` service.
Runs queued jobs, and the retention purge once a day.

    python -m app.tools.worker

Connects as the restricted app role, like the API.
"""

import time

from app.core import clock, config
from app.core.db import SessionLocal, init_engine
from app.services import job_service, purge_service

IDLE_SECONDS = 2


def main() -> None:
    init_engine(config.app_db_url())
    last_purge_day = None
    while True:
        now = clock.now()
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

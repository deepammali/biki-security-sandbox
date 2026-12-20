"""Background worker: docker compose runs it as the `worker` service.

    python -m app.tools.worker

Connects as the restricted app role, like the API.
"""

import time

from app.core import clock, config
from app.core.db import SessionLocal, init_engine
from app.services import job_service

IDLE_SECONDS = 2


def main() -> None:
    init_engine(config.app_db_url())
    while True:
        with SessionLocal() as db:
            job = job_service.run_once(db, clock.now())
        if job is None:
            time.sleep(IDLE_SECONDS)


if __name__ == "__main__":
    main()

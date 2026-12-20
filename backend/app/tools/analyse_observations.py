"""INC-011 analysis of the dataset's untrusted security observations:

    docker compose run --rm tools python -m app.tools.analyse_observations

Applies the live detection rules to seed observations grouped by
correlation id. Prints findings; never contains anyone (observations are
not authoritative).
"""

import json

from app.core import config
from app.core.db import SessionLocal, init_engine
from app.services import detection_service

if __name__ == "__main__":
    init_engine(config.owner_db_url(config.DB_NAME))
    with SessionLocal() as db:
        print(json.dumps(detection_service.analyse_observations(db), indent=2))

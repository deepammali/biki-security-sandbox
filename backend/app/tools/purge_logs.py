"""Owner-role maintenance: delete security events older than 180 days
(1.17d, reference: CERT-In rolling logs). The app role cannot delete log
rows (1.16), so this runs separately, by an operator:

    docker compose run --rm tools python -m app.tools.purge_logs
"""

from datetime import datetime, timedelta

from sqlalchemy import create_engine, text

from app.core import clock, config

SECURITY_EVENT_RETENTION = timedelta(days=180)


def purge_security_events(database: str, now: datetime) -> int:
    engine = create_engine(config.owner_db_url(database))
    with engine.begin() as conn:
        count = conn.execute(text("DELETE FROM security_events WHERE observed_at < :before"),
                             {"before": now - SECURITY_EVENT_RETENTION}).rowcount
    engine.dispose()
    return count


if __name__ == "__main__":
    print(f"deleted {purge_security_events(config.DB_NAME, clock.now())} security events older than 180 days")

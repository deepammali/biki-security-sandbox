"""Academic-year rule (DESIGN_DECISIONS 1.30 C21): 1 April to 31 March, in
Indian time (IST, UTC+05:30, no daylight saving), because that is where the
school year turns over (3.17 E3)."""

from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def academic_year(moment: datetime) -> str:
    """2026-11-17 -> '2026-27'; 31 March 23:30 IST -> '2026-27'; 1 April 00:30 IST -> '2027-28'."""
    local = moment.astimezone(IST)
    start = local.year if local.month >= 4 else local.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def academic_year_start(year_label: str) -> datetime:
    """'2026-27' -> 1 April 2026 00:00 IST."""
    return datetime(int(year_label[:4]), 4, 1, tzinfo=IST)

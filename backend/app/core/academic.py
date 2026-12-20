"""Academic-year rule (DESIGN_DECISIONS 1.30 C21): 1 April to 31 March."""

from datetime import datetime


def academic_year(moment: datetime) -> str:
    """2026-11-17 -> '2026-27'; 2027-03-31 -> '2026-27'; 2027-04-01 -> '2027-28'."""
    start = moment.year if moment.month >= 4 else moment.year - 1
    return f"{start}-{(start + 1) % 100:02d}"

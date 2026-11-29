"""Freshness gate: how old a figure may be before an answer must say when it is from.

Age is counted in whole months from the end of the period a figure covers to the day the
answer is given. A projection whose period ends in the future is never stale. Past its
limit a figure is not refused: the claim ledger adds a caveat naming its period, unless the
sentence already states a year within that period.

Limits follow each source's update cycle: FEWS NET prices and ALPS readings monthly
(three months allows one missed release plus publication lag), CHIRPS rainfall every
dekad, FEWS NET classifications and outlooks every few months, population figures yearly.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

# Indicator prefix → months; the first matching prefix applies.
MAX_AGE_MONTHS: tuple[tuple[str, int], ...] = (
    ("alps.", 3),
    ("price.", 3),
    ("rainfall.", 1),
    ("fews_net.", 6),
    ("population.", 6),
    ("", 12),
)
REPORT_MAX_AGE_MONTHS = 6


def months_between(earlier: date, later: date) -> int:
    """Whole months from ``earlier`` to ``later`` (0 when ``later`` is not after it)."""
    months = (later.year - earlier.year) * 12 + later.month - earlier.month
    if later.day < earlier.day:
        months -= 1
    return max(months, 0)


def max_age(indicator: str) -> int:
    return next(limit for prefix, limit in MAX_AGE_MONTHS if indicator.startswith(prefix))


def stale_age(figure: Mapping[str, Any], as_of: date) -> int | None:
    """Months past its period's end, if beyond its indicator's limit; else None."""
    try:
        end = date.fromisoformat(str(figure.get("period_end"))[:10])
    except ValueError:
        return None
    age = months_between(end, as_of)
    return age if age > max_age(str(figure.get("indicator", ""))) else None


def passage_age(month: date, as_of: date) -> int | None:
    """Months since a report's month, if beyond ``REPORT_MAX_AGE_MONTHS``; else None."""
    age = months_between(month, as_of)
    return age if age > REPORT_MAX_AGE_MONTHS else None

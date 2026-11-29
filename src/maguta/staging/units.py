"""Parse market units such as ``KG``, ``250 G`` or ``100 ML`` into standard units."""

from __future__ import annotations

import re
from typing import NamedTuple

_UNIT = re.compile(r"^\s*(?:(?P<qty>\d+(?:\.\d+)?)\s*)?(?P<unit>KG|G|L|ML)\s*$", re.IGNORECASE)
_TO_STANDARD = {"KG": ("kg", 1.0), "G": ("kg", 0.001), "L": ("l", 1.0), "ML": ("l", 0.001)}


class StandardUnit(NamedTuple):
    """A quantity expressed in a standard unit: ``250 G`` is ``StandardUnit("kg", 0.25)``."""

    unit: str
    quantity: float


def parse_unit(raw: str) -> StandardUnit | None:
    """Standardise a mass or volume unit; ``None`` for units that are not convertible."""
    match = _UNIT.match(raw)
    if match is None:
        return None
    unit, factor = _TO_STANDARD[match["unit"].upper()]
    quantity = float(match["qty"]) if match["qty"] else 1.0
    return StandardUnit(unit, quantity * factor)

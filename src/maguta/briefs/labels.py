"""Plain words for what a figure is and where it came from.

Indicator keys (``fews_net.max_zone_phase.cs``) and source ids (``fewsnet_ipc_zwe``) are
exact and stay in the lineage for audit, but a reader should not have to decode them: the
brief shows these labels first and the key beside them.
"""

from __future__ import annotations

import re

from maguta.ingest.sources import SOURCES

SCENARIOS = {
    "cs": "current situation",
    "ml": "projection",
    "ml1": "near term projection",
    "ml2": "medium term projection",
}
_LEVELS = {"lo": "lower", "hi": "upper"}


def _product(slug: str) -> str:
    """'maize_grain_white' as 'white maize grain'."""
    words = slug.split("_")
    if words[-1] in {"white", "yellow"}:
        words = [words[-1], *words[:-1]]
    return " ".join(words)


def indicator_label(indicator: str) -> str:  # noqa: PLR0911 - one return per family
    """What an indicator key measures, in words; an unknown key is returned as it is."""
    parts = indicator.split(".")
    family = parts[0]
    if indicator.startswith("fews_net.max_zone_phase.") and len(parts) == 3:  # noqa: PLR2004
        return f"Highest livelihood zone phase in the district, {SCENARIOS.get(parts[2], parts[2])}"
    if indicator.startswith("population.in_districts_with_phase3plus_zone."):
        scenario = SCENARIOS.get(parts[-1], parts[-1])
        return f"People in districts with a zone in Phase 3 or above (exposure), {scenario}"
    if indicator.startswith("population.in_need_phase3plus.") and len(parts) == 4:  # noqa: PLR2004
        bound = "lower" if parts[3] == "low" else "upper"
        scenario = SCENARIOS.get(parts[2], parts[2])
        return f"People in need of food assistance (Phase 3 or above), {scenario}, {bound} bound"
    if indicator == "rainfall.season_to_date_pct_of_average":
        return "Rainfall so far this season, as a share of the long term average"
    if family == "alps" and len(parts) == 2:  # noqa: PLR2004
        return f"ALPS price warning, {_product(parts[1])}"
    if family == "price" and len(parts) == 2:  # noqa: PLR2004
        return f"Observed retail price, {_product(parts[1])}"
    if family == "forecast" and len(parts) >= 3:  # noqa: PLR2004
        months = parts[2].removeprefix("h")
        ahead = f"{months} month{'s' if months != '1' else ''} ahead"
        label = f"Price forecast, {_product(parts[1])}, {ahead}"
        if len(parts) == 4 and (m := re.fullmatch(r"(lo|hi)(\d+)", parts[3])):  # noqa: PLR2004
            label += f", {_LEVELS[m.group(1)]} bound of the {m.group(2)}% interval"
        return label
    return indicator


def source_label(source_id: str) -> str:
    """A source id as its title: 'fewsnet_ipc_zwe' as 'FEWS NET acute food insecurity
    classification, Zimbabwe (2019 onwards)'."""
    spec = SOURCES.get(source_id)
    return spec.title if spec is not None else source_id

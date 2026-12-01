"""FEWS NET's estimate of people in need of food assistance, as Results.

FEWS NET publishes national population in need (IPC Phase 3 or worse) as ranges per
scenario: the current situation, the most likely projection and, some months, the peak
need over the consumption year. Each range becomes two Results, its lower and upper bound,
so a brief can show need beside exposure and cite both bounds. A range is never reduced to
its lower bound.
"""

from __future__ import annotations

import pandas as pd

from maguta.core.result import Period, Result

METHOD = "fewsnet_need@1"
UNIT = (
    "people in need of food assistance (IPC Phase 3 or worse), FEWS NET national "
    "estimate, {bound} bound of the published range"
)
BOUNDS = (("low", "population_low", "lower"), ("high", "population_high", "upper"))


def need_results(
    table: pd.DataFrame,
    inputs: tuple[str, ...],
    country_pcode: str,
    reporting_month: pd.Timestamp | None = None,
) -> list[Result]:
    """Both bounds of every Phase 3+ range in one report month (default: the newest)."""
    rows = table[(table["phase"] == "3+") & (table["status"] == "Collected")]
    if rows.empty:
        return []
    month = reporting_month if reporting_month is not None else rows["reporting_month"].max()
    results = []
    for row in rows[rows["reporting_month"] == month].to_dict("records"):
        scenario = str(row["scenario"])
        period = Period(
            start=pd.Timestamp(row["projection_start"]).date(),
            end=pd.Timestamp(row["projection_end"]).date(),
        )
        for suffix, column, word in BOUNDS:
            if pd.isna(row[column]):
                continue
            results.append(
                Result(
                    indicator=f"population.in_need_phase3plus.{scenario.lower()}.{suffix}",
                    value=float(row[column]),
                    unit=UNIT.format(bound=word),
                    period=period,
                    location=country_pcode,
                    method=f"{METHOD}:{scenario}:{pd.Timestamp(month):%Y-%m}",
                    inputs=inputs,
                )
            )
    return results

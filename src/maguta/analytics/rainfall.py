"""Season to date rainfall as a percentage of the long term average, per district.

Zimbabwe's rainy season runs from October to April. For each district, the dekadal CHIRPS
rainfall (``rfh``) and its long term average (``rfh_avg``, as published by WFP) are summed
from 1 October to the latest dekad, and the ratio is reported. A district is only reported
when every dekad of the season so far is present, so a gap never passes as dry weather.
Dekads still marked preliminary are counted and disclosed.

The bands below are Maguta's reporting convention, not an official standard; the
percentage itself is the figure of record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from maguta.core.result import Period, Result

METHOD = "rainfall_season_to_date@1"
INDICATOR = "rainfall.season_to_date_pct_of_average"
SEASON_START_MONTH = 10
DEKAD_DAYS = (1, 11, 21)

# (lower bound in % of average, label), highest first.
BANDS: tuple[tuple[float, str], ...] = (
    (125.0, "well above average"),
    (110.0, "above average"),
    (90.0, "average"),
    (75.0, "below average"),
    (0.0, "well below average"),
)


def band(pct: float) -> str:
    for bound, label in BANDS:
        if pct >= bound:
            return label
    return BANDS[-1][1]


def season_start(as_of: date, start_month: int = SEASON_START_MONTH) -> date:
    year = as_of.year if as_of.month >= start_month else as_of.year - 1
    return date(year, start_month, 1)


def dekad_end(start: pd.Timestamp) -> date:
    if start.day == DEKAD_DAYS[2]:
        return (start + pd.offsets.MonthEnd(0)).date()
    return (start + pd.Timedelta(days=9)).date()


def expected_dekads(first: date, last: pd.Timestamp) -> list[pd.Timestamp]:
    days = pd.date_range(first, last, freq="D")
    return [d for d in days if d.day in DEKAD_DAYS]


@dataclass(frozen=True)
class SeasonToDate:
    table: pd.DataFrame  # pcode, dekads, total_mm, average_mm, pct_of_average, band, prelim_dekads
    season_start: date
    last_dekad: pd.Timestamp
    incomplete: dict[str, int]  # pcode -> dekads present, for districts left out


def season_to_date(
    rainfall: pd.DataFrame, as_of: date | None = None, start_month: int = SEASON_START_MONTH
) -> SeasonToDate:
    """District (admin 2) season to date totals up to the latest dekad on or before ``as_of``.

    The season starts on the first of ``start_month`` (the country's rainy season).
    """
    districts = rainfall[rainfall["adm_level"] == 2]  # noqa: PLR2004
    if as_of is not None:
        districts = districts[districts["date"] <= pd.Timestamp(as_of)]
    if districts.empty:
        msg = "no district rainfall on or before the requested date"
        raise ValueError(msg)
    last = pd.Timestamp(districts["date"].max())
    start = season_start(last.date(), start_month)
    season = districts[districts["date"] >= pd.Timestamp(start)]
    expected = len(expected_dekads(start, last))

    grouped = season.groupby("pcode").agg(
        dekads=("date", "nunique"),
        total_mm=("rfh", "sum"),
        average_mm=("rfh_avg", "sum"),
        prelim_dekads=("version", lambda v: int((v == "prelim").sum())),
    )
    complete = grouped[(grouped["dekads"] == expected) & (grouped["average_mm"] > 0)].copy()
    incomplete = {
        str(p): int(n)
        for p, n in grouped.loc[grouped.index.difference(complete.index), "dekads"].items()
    }
    complete["pct_of_average"] = 100 * complete["total_mm"] / complete["average_mm"]
    complete["band"] = complete["pct_of_average"].map(band)
    table = complete.reset_index().sort_values("pcode", ignore_index=True)
    return SeasonToDate(table=table, season_start=start, last_dekad=last, incomplete=incomplete)


def season_results(std: SeasonToDate, inputs: tuple[str, ...]) -> list[Result]:
    period = Period(start=std.season_start, end=dekad_end(std.last_dekad))
    return [
        Result(
            indicator=INDICATOR,
            value=round(float(row["pct_of_average"]), 2),
            unit="% of long term average (CHIRPS, WFP)",
            period=period,
            location=str(row["pcode"]),
            method=METHOD,
            inputs=inputs,
        )
        for row in std.table.to_dict("records")
    ]

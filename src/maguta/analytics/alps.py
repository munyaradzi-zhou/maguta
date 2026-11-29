"""ALPS: Alert for Price Spikes (WFP).

ALPS compares an observed monthly price with the price expected from its own history: a
linear trend plus a fixed effect for each calendar month (seasonality), fitted by least
squares. The gap is scaled by the standard error of the regression, and the scaled gap,
the Price Estimate Warning (PEW), is classified:

=========  ==================
Phase      PEW
=========  ==================
Normal     below 0.25
Stress     0.25 to below 1
Alert      1 to below 2
Crisis     2 and above
=========  ==================

Only rises above the seasonal trend raise a phase; prices below it are Normal.

Guards, because a short or patchy series makes the seasonal fit meaningless: at least
``MIN_MONTHS`` observed months, every calendar month observed at least
``MIN_PER_CALENDAR_MONTH`` times, observations covering at least ``MIN_COVERAGE`` of
the span, and a fit whose expected prices are all positive (a long gap can let the
trend extrapolate below zero). Otherwise :class:`InsufficientHistoryError` is raised;
Maguta reports "not enough history" instead of a phase.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from maguta.core.result import Period, Result

METHOD = "alps@1"
MIN_MONTHS = 36
MIN_PER_CALENDAR_MONTH = 2
# Observed months as a share of the months between the first and last observation.
MIN_COVERAGE = 0.6
# Relative residual size below which the fit is treated as exact (floating point noise).
EXACT_FIT_TOLERANCE = 1e-9
MONTHS_PER_YEAR = 12

# FEWS NET composite "markets" without a district: national figures, located at the
# country P-code. Verified 2026-11-29 as the only unlocated FEWS NET markets in Zimbabwe;
# any other unlocated market gets no location (and no Result).
NATIONAL_FNIDS = {
    "ZW0000M049": "National",
    "ZW0000M127": "Rural Average",
    "ZW0000M128": "Urban Average",
    "ZW0000M129": "National average",
}
COUNTRY_PCODE = "ZW"


class Phase(StrEnum):
    NORMAL = "normal"
    STRESS = "stress"
    ALERT = "alert"
    CRISIS = "crisis"


# Lower bounds of each phase, in standard errors above the seasonal trend.
THRESHOLDS: tuple[tuple[float, Phase], ...] = (
    (2.0, Phase.CRISIS),
    (1.0, Phase.ALERT),
    (0.25, Phase.STRESS),
)


class InsufficientHistoryError(ValueError):
    """The series is too short or too patchy for a seasonal trend."""


def classify(pew: float) -> Phase:
    for bound, phase in THRESHOLDS:
        if pew >= bound:
            return phase
    return Phase.NORMAL


@dataclass(frozen=True)
class AlpsFit:
    """Fitted series: one row per observed month."""

    table: pd.DataFrame  # month, observed, expected, pew, phase
    standard_error: float
    n_months: int


def _design(months: pd.DatetimeIndex) -> np.ndarray:
    start = months.min()
    t = (months.year - start.year) * MONTHS_PER_YEAR + (months.month - start.month)
    dummies = [(months.month == m).astype(float) for m in range(2, MONTHS_PER_YEAR + 1)]
    return np.column_stack([np.ones(len(months)), t.to_numpy(dtype=float), *dummies])


def fit_alps(series: pd.Series) -> AlpsFit:
    """Fit ALPS to a monthly price series indexed by month start dates (gaps allowed)."""
    clean = series.dropna().sort_index()
    months = pd.DatetimeIndex(clean.index)
    if len(clean) < MIN_MONTHS:
        msg = f"{len(clean)} observed months; ALPS needs at least {MIN_MONTHS}"
        raise InsufficientHistoryError(msg)
    per_month = pd.Series(months.month).value_counts()
    thin = sorted(m for m in range(1, 13) if per_month.get(m, 0) < MIN_PER_CALENDAR_MONTH)
    if thin:
        msg = f"calendar months observed fewer than {MIN_PER_CALENDAR_MONTH} times: {thin}"
        raise InsufficientHistoryError(msg)

    span = (
        (months.max().year - months.min().year) * MONTHS_PER_YEAR
        + (months.max().month - months.min().month)
        + 1
    )
    if len(clean) / span < MIN_COVERAGE:
        msg = f"{len(clean)} of {span} months observed; ALPS needs {MIN_COVERAGE:.0%} coverage"
        raise InsufficientHistoryError(msg)

    x = _design(months)
    y = clean.to_numpy(dtype=float)
    beta, *_ = np.linalg.lstsq(x, y, rcond=None)
    expected = x @ beta
    if (expected <= 0).any():
        msg = "the seasonal trend implies non positive prices; the series is too patchy"
        raise InsufficientHistoryError(msg)
    residuals = y - expected
    dof = len(y) - x.shape[1]
    standard_error = float(np.sqrt(residuals @ residuals / dof))
    if standard_error <= EXACT_FIT_TOLERANCE * float(np.abs(y).max()):
        msg = "the series fits its trend exactly; ALPS is undefined"
        raise InsufficientHistoryError(msg)
    pew = residuals / standard_error
    table = pd.DataFrame(
        {
            "month": months,
            "observed": y,
            "expected": expected,
            "pew": pew,
            "phase": [classify(float(p)).value for p in pew],
        }
    )
    return AlpsFit(table=table, standard_error=standard_error, n_months=len(y))


def monthly_usd_prices(prices: pd.DataFrame, product: str, common_unit: str) -> pd.DataFrame:
    """Monthly mean USD price per common unit, per market, from the ``fewsnet_prices`` table."""
    rows = prices[
        (prices["product"] == product)
        & (prices["common_unit"] == common_unit)
        & (prices["price_type"] == "Retail")
        & (prices["status"] == "Collected")
        & prices["usd_per_common_unit"].notna()
    ]
    month = pd.to_datetime(rows["period_date"]).dt.to_period("M").dt.to_timestamp()
    keys = ["fnid", "market", "admin1_pcode", "admin2_pcode"]
    return (
        rows.assign(month=month)
        .groupby([*keys, "month"], dropna=False)["usd_per_common_unit"]
        .mean()
        .rename("price")
        .reset_index()
    )


def indicator_key(product: str) -> str:
    return "alps." + re.sub(r"[^a-z0-9]+", "_", product.lower()).strip("_")


@dataclass(frozen=True)
class MarketAlps:
    fnid: str
    market: str
    location: str | None
    fit: AlpsFit | None
    reason: str | None  # why no fit, when fit is None

    def latest(self) -> pd.Series | None:
        return None if self.fit is None else self.fit.table.iloc[-1]


def alps_by_market(monthly: pd.DataFrame) -> list[MarketAlps]:
    """Fit every market; markets without enough history are kept, with the reason."""
    out: list[MarketAlps] = []
    for (fnid, market, admin1, admin2), group in monthly.groupby(
        ["fnid", "market", "admin1_pcode", "admin2_pcode"], dropna=False, sort=True
    ):
        location = next((str(p) for p in (admin2, admin1) if isinstance(p, str)), None)
        if location is None and fnid in NATIONAL_FNIDS:
            location = COUNTRY_PCODE
        series = group.set_index("month")["price"]
        try:
            fit, reason = fit_alps(series), None
        except InsufficientHistoryError as exc:
            fit, reason = None, str(exc)
        out.append(MarketAlps(str(fnid), str(market), location, fit, reason))
    return out


def latest_results(
    markets: Sequence[MarketAlps], product: str, common_unit: str, inputs: tuple[str, ...]
) -> list[Result]:
    """The latest PEW of each fitted, located market, as provenance carrying Results."""
    results: list[Result] = []
    for m in markets:
        row = m.latest()
        if row is None or m.location is None:
            continue
        start = pd.Timestamp(row["month"])
        results.append(
            Result(
                indicator=indicator_key(product),
                value=round(float(row["pew"]), 4),
                unit=f"standard errors above seasonal trend (USD/{common_unit})",
                period=Period(start=start.date(), end=(start + pd.offsets.MonthEnd(0)).date()),
                location=m.location,
                method=f"{METHOD}:{m.fnid}",
                inputs=inputs,
            )
        )
    return results

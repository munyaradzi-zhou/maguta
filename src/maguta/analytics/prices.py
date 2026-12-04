"""Observed retail prices: the monthly price level per market, as Results.

ALPS readings and forecasts say how a price compares with its trend or where it may go;
neither says what maize costs. This analysis stores the observed level itself, so a brief
can show it beside the warning and an answer can check a premise ("prices halved in 2026")
against the series instead of declining it.

The price of a market in a month is the mean of FEWS NET's collected retail prices in
that month, in US dollars per common unit (``monthly_usd_prices``, shared with ALPS).
Only the ``WINDOW_MONTHS`` months up to the newest month any market of the product
reports are kept: enough for a year on year comparison and a season's path, without
copying the whole history into the graph. A market is located as for ALPS (its district,
else its province, else the country for FEWS NET's national averages); an unlocated
market gets no Result.

Indicator ``price.<product>``, unit ``USD/<unit>``, method ``price@1:<fnid>``.
"""

from __future__ import annotations

import re

import pandas as pd

from maguta.analytics.alps import monthly_usd_prices
from maguta.core.result import Period, Result
from maguta.country import NATIONAL_MARKETS

METHOD = "price@1"
WINDOW_MONTHS = 24


def price_key(product: str) -> str:
    return "price." + re.sub(r"[^a-z0-9]+", "_", product.lower()).strip("_")


def _location(row: pd.Series) -> str | None:
    for column in ("admin2_pcode", "admin1_pcode"):
        if isinstance(row.get(column), str):
            return str(row[column])
    return NATIONAL_MARKETS.get(str(row["fnid"]))


def price_results(
    prices: pd.DataFrame,
    product: str,
    common_unit: str,
    inputs: tuple[str, ...],
    window: int = WINDOW_MONTHS,
) -> list[Result]:
    """One Result per located market and month, for the last ``window`` months."""
    monthly = monthly_usd_prices(prices, product, common_unit)
    if monthly.empty:
        return []
    newest = pd.Timestamp(monthly["month"].max())
    first = newest - pd.DateOffset(months=window - 1)
    kept = monthly[monthly["month"] >= first].sort_values(["fnid", "month"])
    key, unit = price_key(product), f"USD/{common_unit}"
    results: list[Result] = []
    for _, row in kept.iterrows():
        location = _location(row)
        if location is None:
            continue
        start = pd.Timestamp(row["month"])
        results.append(
            Result(
                indicator=key,
                value=round(float(row["price"]), 4),
                unit=unit,
                period=Period(start=start.date(), end=(start + pd.offsets.MonthEnd(0)).date()),
                location=location,
                method=f"{METHOD}:{row['fnid']}",
                inputs=inputs,
            )
        )
    return results

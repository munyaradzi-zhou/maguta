"""Forecasts from the newest month as Results, so they enter the graph, tools and answers.

For a product, the backtest runs first: it picks the model per horizon (the model card's
selection rule) and supplies each model's out of sample errors for the intervals. Then
every series observed in the newest month, with enough history, is forecast 1, 2 and 3
months ahead by the selected model, falling back to naive where that model cannot
forecast (the selection depends on the kind of series: national averages or markets).
Each forecast is five Results, each with its own ``output_id``:

    forecast.<product>.h<h>          the point forecast
    forecast.<product>.h<h>.lo80     lower and upper bounds of the 80% interval
    forecast.<product>.h<h>.hi80
    forecast.<product>.h<h>.lo95     and of the 95% interval
    forecast.<product>.h<h>.hi95

The method records the model and market, ``forecast@1:<model>:<fnid>``. The period is the
target month, so a forecast is never stale until its month has passed. Bounds are left out
when fewer than ``MIN_CALIBRATION`` errors exist for that model, horizon and kind of series.
"""

from __future__ import annotations

import math
import re

import pandas as pd

from maguta.core.result import Period, Result
from maguta.country import NATIONAL_MARKETS
from maguta.forecast.backtest import (
    LEVELS,
    MIN_HISTORY,
    Forecast,
    backtest,
    build_panel,
    conformal_quantile,
    metrics,
)
from maguta.forecast.card import ALL, MARKETS, selected
from maguta.forecast.models import BASELINES, HORIZONS, GlobalBoosting, Panel

METHOD = "forecast@1"


def forecast_key(product: str) -> str:
    return "forecast." + re.sub(r"[^a-z0-9]+", "_", product.lower()).strip("_")


def _location(panel: Panel, series: str) -> str | None:
    row = panel.frame[panel.frame["series"] == series].iloc[-1]
    for column in ("admin2_pcode", "admin1_pcode"):
        if isinstance(row.get(column), str):
            return str(row[column])
    return NATIONAL_MARKETS.get(str(row["fnid"])) if panel.national[series] else None


def _target_period(t: int) -> Period:
    start = pd.Timestamp(year=t // 12, month=t % 12 + 1, day=1)
    return Period(start=start.date(), end=(start + pd.offsets.MonthEnd(0)).date())


def _errors(history: list[Forecast], model: str, horizon: int, national: bool) -> list[float]:
    return [
        abs(math.log(f.actual / f.point))
        for f in history
        if f.model == model and f.horizon == horizon and f.national == national
    ]


def latest_forecasts(
    prices: pd.DataFrame, product: str, common_unit: str, inputs: tuple[str, ...]
) -> list[Result]:
    panel = build_panel(prices, [(product, common_unit)])
    if not panel.months:
        return []
    history = backtest(panel)
    table = metrics(history) if history else None
    national_choice = selected(table, ALL) if table is not None else {}
    market_choice = selected(table, MARKETS) if table is not None else {}
    origin = max(t for observed in panel.months.values() for t in observed)
    boosting = GlobalBoosting(panel)
    boosters = {h: boosting.fit(origin, h) for h in HORIZONS}
    key, unit = forecast_key(product), f"USD/{common_unit}"
    results: list[Result] = []
    for series, observed in sorted(panel.months.items()):
        location = _location(panel, series)
        if location is None or panel.get(series, origin) is None:
            continue
        if sum(t <= origin for t in observed) < MIN_HISTORY:
            continue
        fnid = series.split("|", 1)[1]
        for h in HORIZONS:
            choice = national_choice if panel.national[series] else market_choice
            model = choice.get((product, h), national_choice.get((product, h), "naive"))
            if model == "lightgbm":
                point = boosting.predict(boosters[h], series, origin, h)
            else:
                point = BASELINES[model](panel, series, origin, h)
            if point is None:
                model, point = "naive", BASELINES["naive"](panel, series, origin, h)
            assert point is not None  # naive needs only the origin price, checked above

            values = {f"{key}.h{h}": point}
            errors = _errors(history, model, h, panel.national[series])
            for level in LEVELS:
                q = conformal_quantile(errors, level)
                if q is not None:
                    tag = round(level * 100)
                    values[f"{key}.h{h}.lo{tag}"] = point * math.exp(-q)
                    values[f"{key}.h{h}.hi{tag}"] = point * math.exp(q)
            results += [
                Result(
                    indicator=indicator,
                    value=round(value, 4),
                    unit=unit,
                    period=_target_period(origin + h),
                    location=location,
                    method=f"{METHOD}:{model}:{fnid}",
                    inputs=inputs,
                )
                for indicator, value in values.items()
            ]
    return results

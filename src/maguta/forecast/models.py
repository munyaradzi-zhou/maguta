"""Price forecasting models over a panel of monthly market prices.

The panel has one row per (series, month) with an observed price: ``series`` is
``<product>|<fnid>``, plus ``product``, ``market`` and ``month`` (first of the month).
Months without an observation are absent, never filled.

- **naive**: the last observed price at the origin.
- **seasonal naive**: the price observed in the target's calendar month one year earlier.
- **lightgbm**: one global gradient boosting model per horizon over every series, fitted on
  the log ratio of the target price to the origin price. Features are the log ratios of
  earlier prices to the origin price (1, 2, 3 and 12 months back, and 12 months before the
  target), the target's calendar month, the product and whether the series is a national
  average. It is fitted only on targets observed by the origin, so no future price enters.

Every model returns a point forecast or ``None`` when it cannot make one (a missing
reference price), and the backtest scores only the points every model can forecast.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import lightgbm as lgb
import numpy as np
import pandas as pd

HORIZONS = (1, 2, 3)
LAGS = (1, 2, 3, 12)
SEASON = 12
FEATURES = (
    *(f"lag{k}" for k in LAGS),
    "seasonal",
    "target_month",
    "product_code",
    "national",
)
# Small trees and strong regularisation: the panel has a few hundred rows.
LGB_PARAMS: Mapping[str, object] = {
    "objective": "regression_l1",
    "learning_rate": 0.05,
    "num_leaves": 7,
    "min_data_in_leaf": 10,
    "feature_fraction": 0.9,
    "lambda_l2": 1.0,
    "deterministic": True,
    "num_threads": 1,
    "seed": 6,
    "verbose": -1,
}
ROUNDS = 150
MIN_TRAIN_ROWS = 30


def month_index(month: pd.Timestamp) -> int:
    return month.year * 12 + month.month - 1


class Panel:
    """Observed prices by (series, month index), for constant time lookups."""

    def __init__(self, frame: pd.DataFrame) -> None:
        self.frame = frame.sort_values(["series", "month"]).reset_index(drop=True)
        self.price: dict[tuple[str, int], float] = {
            (s, month_index(m)): float(p)
            for s, m, p in zip(
                self.frame["series"], self.frame["month"], self.frame["price"], strict=True
            )
        }
        self.product = dict(zip(self.frame["series"], self.frame["product"], strict=False))
        self.months: dict[str, list[int]] = {}
        for series, t in sorted(self.price):
            self.months.setdefault(series, []).append(t)
        self.products = sorted(set(self.product.values()))
        self.national = {
            s: bool(n) for s, n in zip(self.frame["series"], self.frame["national"], strict=False)
        }

    def get(self, series: str, t: int) -> float | None:
        return self.price.get((series, t))


def naive(panel: Panel, series: str, origin: int, horizon: int) -> float | None:
    return panel.get(series, origin)


def seasonal_naive(panel: Panel, series: str, origin: int, horizon: int) -> float | None:
    return panel.get(series, origin + horizon - SEASON)


def features(panel: Panel, series: str, origin: int, horizon: int) -> list[float] | None:
    """Feature row for a forecast from ``origin``; None without an origin price."""
    base = panel.get(series, origin)
    if base is None or base <= 0:
        return None

    def ratio(t: int) -> float:
        p = panel.get(series, t)
        return math.log(p / base) if p is not None and p > 0 else math.nan

    lags = [ratio(origin - k) for k in LAGS]
    seasonal = ratio(origin + horizon - SEASON)
    target_month = (origin + horizon) % 12 + 1
    product_code = panel.products.index(panel.product[series])
    return [
        *lags,
        seasonal,
        float(target_month),
        float(product_code),
        float(panel.national[series]),
    ]


@dataclass
class GlobalBoosting:
    """One LightGBM model per horizon, refitted at each origin on data observed by then."""

    panel: Panel
    rounds: int = ROUNDS

    def fit(self, origin: int, horizon: int) -> lgb.Booster | None:
        rows, targets = [], []
        for series, observed in self.panel.months.items():
            for t in observed:
                if t + horizon > origin:
                    break  # the target is not yet observed at the origin
                target_price = self.panel.get(series, t + horizon)
                x = features(self.panel, series, t, horizon)
                if target_price is None or target_price <= 0 or x is None:
                    continue
                rows.append(x)
                targets.append(math.log(target_price / self.panel.price[(series, t)]))
        if len(rows) < MIN_TRAIN_ROWS:
            return None
        data = lgb.Dataset(
            np.array(rows),
            label=np.array(targets),
            feature_name=list(FEATURES),
            categorical_feature=["product_code"],
            free_raw_data=False,
        )
        return lgb.train(dict(LGB_PARAMS), data, num_boost_round=self.rounds)

    def predict(
        self, booster: lgb.Booster | None, series: str, origin: int, horizon: int
    ) -> float | None:
        if booster is None:
            return None
        x = features(self.panel, series, origin, horizon)
        if x is None:
            return None
        base = self.panel.get(series, origin)
        assert base is not None
        return base * math.exp(float(booster.predict(np.array([x]))[0]))


BASELINES = {"naive": naive, "seasonal_naive": seasonal_naive}
MODELS: Sequence[str] = ("naive", "seasonal_naive", "lightgbm")

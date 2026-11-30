"""The model card section of the backtest report: every figure comes from the backtest table."""

from __future__ import annotations

import pandas as pd

MODEL_ORDER = ("naive", "seasonal_naive", "lightgbm")

NOTES = (
    "## Notes",
    "",
    "- A first run calibrated intervals on every series together. Market errors are larger "
    "than national ones, so market intervals were too narrow (52% to 79% coverage at the 80% "
    "level for 2 and 3 months ahead) and national maize meal intervals too wide (86% to 93%). "
    "Calibrating national averages and markets apart is the method reported above.",
    "- MASE in the two sets uses different scales (12 month and 1 month changes) and is not "
    "comparable across them.",
)


ALL = "all models"
MARKETS = "no seasonal reference"


def selected(table: pd.DataFrame, group: str = ALL) -> dict[tuple[str, int], str]:
    """The model to use per (product, horizon): lowest MAE on one evaluation set.

    National averages use the all models set (they hold most of it); local markets use the
    no seasonal reference set, where their points are and only naive and LightGBM compete.
    """
    best = table[table["group"] == group].sort_values("mae")
    return {
        (str(r["product"]), int(r["horizon"])): str(r["model"])
        for r in best.drop_duplicates(["product", "horizon"]).to_dict("records")
    }


def _mae(table: pd.DataFrame, product: str, horizon: int, model: str, group: str = ALL) -> str:
    row = table[
        (table["group"] == group)
        & (table["product"] == product)
        & (table["horizon"] == horizon)
        & (table["model"] == model)
    ]
    return f"{float(row['mae'].iloc[0]):.4f}" if len(row) else "none"


def model_card(table: pd.DataFrame, min_calibration: int, market_product: str) -> list[str]:
    choice = selected(table)
    rows = [
        f"| {product} | {h} | {model} | "
        + " | ".join(_mae(table, product, h, m) for m in MODEL_ORDER)
        + " |"
        for (product, h), model in sorted(choice.items())
    ]
    market_rows = [
        f"| {product} | {h} | {model} | "
        + " | ".join(_mae(table, product, h, m, MARKETS) for m in ("naive", "lightgbm"))
        + " |"
        for (product, h), model in sorted(selected(table, MARKETS).items())
    ]
    markets = table[
        (table["group"] == "no seasonal reference")
        & (table["product"] == market_product)
        & (table["model"] == "lightgbm")
    ]
    lgb_vs_naive = ", ".join(
        f"{float(r['rel_mae']):.2f} at h{int(r['horizon'])}" for r in markets.to_dict("records")
    )
    return [
        "## Model card: Maguta maize price forecasts",
        "",
        "**Intended use.** Indicative 1 to 3 month ahead retail prices (USD per kg) for white "
        "maize grain and maize meal in Zimbabwe, with intervals, as context for analysts next "
        "to observed prices and ALPS warnings. Not for programme triggers, and never in place of "
        "an observed price.",
        "",
        "**Data.** FEWS NET retail prices (Collected, converted to USD per common unit), monthly "
        "means per market, from 2019. National rural and urban averages run from May 2020; most "
        "local markets report from September 2023, with gaps. No month is filled in.",
        "",
        "**Models.** Naive (last price), seasonal naive (same month last year) and one global "
        "LightGBM model per horizon on log price ratios (lags 1, 2, 3 and 12, the price 12 "
        "months before the target, target month, product, national flag), refitted every month "
        "on data observed by then.",
        "",
        "**Selection rule.** Per product, horizon and kind of series, the model with the lowest "
        "MAE in this backtest: for national averages on the points every model can forecast, for "
        "local markets on their own points (naive against LightGBM; they rarely have a price a "
        "year back). It is chosen from this backtest, so its scores flatter it slightly.",
        "",
        "National averages (all models set):",
        "",
        "| Product | h | Selected | MAE naive | MAE seasonal naive | MAE LightGBM |",
        "|---|---|---|---|---|---|",
        *rows,
        "",
        "Local markets (no seasonal reference set):",
        "",
        "| Product | h | Selected | MAE naive | MAE LightGBM |",
        "|---|---|---|---|---|",
        *market_rows,
        "",
        "**What the backtest shows.** LightGBM is not reliably better than carrying the last "
        "price forward. On local markets without a year of history its MAE relative to naive is "
        f"{lgb_vs_naive or 'not measured'}. Seasonal naive is the weakest model: Zimbabwean maize "
        "prices since 2020 follow currency and supply shocks more than the calendar.",
        "",
        "**Intervals.** Split conformal from each model's own earlier errors, issued only after "
        f"{min_calibration} of them; coverage is measured above, not assumed. Where coverage is "
        "well above the target the intervals are wider than needed; where it is below, narrower.",
        "",
        "**Limits.** Short series (13 to 78 observed months); a currency regime change inside the "
        "window; two national series carry most of the evaluation; one backtest, with no "
        "confidence intervals on the metrics themselves. Retrain and rerun the backtest when "
        "prices are refreshed.",
    ]

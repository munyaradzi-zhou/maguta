"""Rolling origin backtest of the price models, conformal intervals, metrics and report.

For every origin month, every model forecasts every series with at least ``MIN_HISTORY``
observed months up to the origin, 1, 2 and 3 months ahead. LightGBM is refitted at each
origin on targets observed by then. A point is scored only when the target price was
observed and every model could forecast it, so the models are compared on the same points.

**Intervals** are split conformal, sequential: at an origin, the calibration set of a model
and horizon is the absolute log errors of its own earlier backtest forecasts whose target
month is not after the origin. With n of them, the interval half width at level 1 - a is the
ceil((n + 1)(1 - a))th smallest; intervals are multiplicative, point * exp(+-q). No interval
is issued before ``MIN_CALIBRATION`` errors exist. Coverage is the share of later actual
prices inside their interval: a property measured, not assumed.

**Metrics** per product, horizon and model: MAE (USD/kg), MASE (absolute error over the
series' in-sample mean absolute seasonal difference up to the origin), sMAPE, MAE relative
to seasonal naive on the same points, and empirical coverage of the 80% and 95% intervals.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any

import pandas as pd

from maguta.analytics.alps import monthly_usd_prices
from maguta.country import NATIONAL_MARKETS
from maguta.forecast.card import NOTES, model_card
from maguta.forecast.models import (
    BASELINES,
    HORIZONS,
    MODELS,
    SEASON,
    GlobalBoosting,
    Panel,
)

PRODUCTS: Sequence[tuple[str, str]] = (("Maize Grain (White)", "kg"), ("Maize Meal", "kg"))
MIN_HISTORY = 12  # observed months up to the origin before a series is forecast
MIN_SCALE_PAIRS = 3  # observed (t, t - 12) pairs for the MASE scale
MIN_CALIBRATION = 20
# Sensitivity check only: calibrating on the last two years of errors.
CALIBRATION_MONTHS = 24
LEVELS = (0.8, 0.95)


@dataclass(frozen=True)
class Forecast:
    model: str
    series: str
    product: str
    market: str
    national: bool
    origin: str  # YYYY-MM
    horizon: int
    target: str  # YYYY-MM
    actual: float
    point: float
    scale: float
    group: str = "all models"  # the evaluation set the point belongs to
    lo80: float | None = None
    hi80: float | None = None
    lo95: float | None = None
    hi95: float | None = None


def build_panel(prices: pd.DataFrame, products: Sequence[tuple[str, str]] = PRODUCTS) -> Panel:
    """Monthly USD per common unit, per market and product, from the fewsnet_prices table."""
    frames = []
    for product, unit in products:
        m = monthly_usd_prices(prices, product, unit)
        frames.append(
            m.assign(
                product=product,
                series=product + "|" + m["fnid"].astype(str),
                national=m["fnid"].isin(list(NATIONAL_MARKETS)),
            )
        )
    frame = pd.concat(frames, ignore_index=True)
    frame = frame[frame["price"] > 0]
    columns = ["series", "product", "fnid", "market", "national", "month", "price"]
    return Panel(frame[[*columns, "admin1_pcode", "admin2_pcode"]])


def _label(t: int) -> str:
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def mase_scale(panel: Panel, series: str, origin: int, lag: int = SEASON) -> float | None:
    """Mean absolute ``lag`` month change of the series up to the origin."""
    diffs = [
        abs(panel.price[(series, t)] - previous)
        for t in panel.months[series]
        if t <= origin and (previous := panel.get(series, t - lag)) is not None
    ]
    return statistics.mean(diffs) if len(diffs) >= MIN_SCALE_PAIRS and any(diffs) else None


def origins(panel: Panel) -> range:
    """From the first month any series has MIN_HISTORY observations to the last but one."""
    firsts = [ts[MIN_HISTORY - 1] for ts in panel.months.values() if len(ts) >= MIN_HISTORY]
    last = max(t for ts in panel.months.values() for t in ts)
    return range(min(firsts), last) if firsts else range(0)


def backtest(panel: Panel, origin_range: Iterable[int] | None = None) -> list[Forecast]:
    boosting = GlobalBoosting(panel)
    markets = dict(zip(panel.frame["series"], panel.frame["market"], strict=False))
    out: list[Forecast] = []
    for origin in origins(panel) if origin_range is None else origin_range:
        boosters = {h: boosting.fit(origin, h) for h in HORIZONS}
        for series, observed in panel.months.items():
            if panel.get(series, origin) is None:
                continue
            if sum(t <= origin for t in observed) < MIN_HISTORY:
                continue
            seasonal_scale = mase_scale(panel, series, origin)
            step_scale = mase_scale(panel, series, origin, lag=1)
            for h in HORIZONS:
                actual = panel.get(series, origin + h)
                if actual is None:
                    continue
                points = {name: f(panel, series, origin, h) for name, f in BASELINES.items()}
                points["lightgbm"] = boosting.predict(boosters[h], series, origin, h)
                if points["naive"] is None or points["lightgbm"] is None:
                    continue
                if points["seasonal_naive"] is not None and seasonal_scale is not None:
                    group, scale, names = "all models", seasonal_scale, list(MODELS)
                elif step_scale is not None:
                    # No price a year back: naive and LightGBM only, MASE on monthly changes.
                    group, scale, names = "no seasonal reference", step_scale, ["naive", "lightgbm"]
                else:
                    continue
                for name in names:
                    out.append(
                        Forecast(
                            model=name,
                            series=series,
                            product=panel.product[series],
                            market=markets[series],
                            national=panel.national[series],
                            origin=_label(origin),
                            horizon=h,
                            target=_label(origin + h),
                            actual=actual,
                            point=float(points[name]),  # type: ignore[arg-type]
                            scale=scale,
                            group=group,
                        )
                    )
    return conformal(out)


def conformal_quantile(errors: Sequence[float], level: float) -> float | None:
    n = len(errors)
    k = math.ceil((n + 1) * level)
    return sorted(errors)[k - 1] if n >= MIN_CALIBRATION and k <= n else None


def _months(label: str) -> int:
    year, month = label.split("-")
    return int(year) * 12 + int(month) - 1


def conformal(forecasts: Sequence[Forecast], window: int | None = None) -> list[Forecast]:
    """Add sequential split conformal intervals from each model's earlier errors.

    ``window``: only errors whose target lies within that many months before the origin;
    None uses every earlier error (an expanding window).
    """
    out = []
    for f in forecasts:
        start = _months(f.origin) - window if window is not None else -1
        errors = [
            abs(math.log(g.actual / g.point))
            for g in forecasts
            if g.model == f.model
            and g.horizon == f.horizon
            and g.national == f.national  # national averages and markets calibrate apart
            and g.target <= f.origin
            and _months(g.target) > start
        ]
        bounds: dict[str, float | None] = {}
        for level in LEVELS:
            q = conformal_quantile(errors, level)
            tag = f"{round(level * 100)}"
            bounds[f"lo{tag}"] = f.point * math.exp(-q) if q is not None else None
            bounds[f"hi{tag}"] = f.point * math.exp(q) if q is not None else None
        out.append(
            replace(
                f,
                lo80=bounds["lo80"],
                hi80=bounds["hi80"],
                lo95=bounds["lo95"],
                hi95=bounds["hi95"],
            )
        )
    return out


# ---------- metrics and report ----------
def metrics(forecasts: Sequence[Forecast]) -> pd.DataFrame:
    rows = []
    frame = pd.DataFrame([asdict(f) for f in forecasts])
    if frame.empty:
        return frame
    frame["error"] = (frame["point"] - frame["actual"]).abs()
    for (group, product, horizon, model), g in frame.groupby(
        ["group", "product", "horizon", "model"]
    ):
        same = frame[
            (frame["group"] == group)
            & (frame["product"] == product)
            & (frame["horizon"] == horizon)
        ]
        reference = "seasonal_naive" if group == "all models" else "naive"
        ref = same[same["model"] == reference]
        row: dict[str, Any] = {
            "group": group,
            "product": product,
            "horizon": horizon,
            "model": model,
            "n": len(g),
            "series": g["series"].nunique(),
            "mae": g["error"].mean(),
            "mase": (g["error"] / g["scale"]).mean(),
            "smape": (200 * g["error"] / (g["actual"].abs() + g["point"].abs())).mean(),
            "rel_mae": g["error"].mean() / ref["error"].mean(),
            "reference": reference,
        }
        for level in LEVELS:
            tag = f"{round(level * 100)}"
            has = g[g[f"lo{tag}"].notna()]
            inside = (has["actual"] >= has[f"lo{tag}"]) & (has["actual"] <= has[f"hi{tag}"])
            row[f"cov{tag}"] = inside.mean() if len(has) else math.nan
            row[f"n{tag}"] = len(has)
        rows.append(row)
    return pd.DataFrame(rows)


def _pct(v: float) -> str:
    return "not enough" if math.isnan(v) else f"{v:.0%}"


def report(panel: Panel, forecasts: Sequence[Forecast], windowed: Sequence[Forecast] = ()) -> str:
    """Markdown report; ``windowed``: the same forecasts with intervals from a recent window."""
    table = metrics(forecasts)
    first = min(f.origin for f in forecasts) if forecasts else "none"
    last = max(f.origin for f in forecasts) if forecasts else "none"
    lines = [
        "# Maize price forecasts: rolling origin backtest",
        "",
        f"Origins {first} to {last}; horizons {', '.join(map(str, HORIZONS))} months; "
        f"{len(panel.months)} series; {len(forecasts) // len(MODELS)} scored points per model. "
        "Method: `maguta.forecast.backtest`.",
        "",
        "## Accuracy",
        "",
        "Two evaluation sets. **All models**: points where the price a year earlier was observed, "
        "so seasonal naive can forecast; MASE is scaled by the series' mean absolute 12 month "
        "change. **No seasonal reference**: points without it (mostly local markets reporting "
        "since late 2023); only naive and LightGBM, MASE scaled by mean absolute 1 month change, "
        "and the last column compares with naive.",
        "",
        "| Set | Product | h | Model | Points | Series | MAE (USD/kg) | MASE | sMAPE "
        "| MAE vs reference |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in table.to_dict("records"):
        lines.append(
            f"| {r['group']} | {r['product']} | {r['horizon']} | {r['model']} | {r['n']} | "
            f"{r['series']} | {r['mae']:.4f} | {r['mase']:.2f} | {r['smape']:.1f}% | "
            f"{r['rel_mae']:.2f} ({r['reference']}) |"
        )
    wide = metrics(windowed) if windowed else None
    lines += [
        "",
        "## Conformal interval coverage",
        "",
        "Calibration on every earlier error of the same model, horizon and kind of series "
        "(national averages apart from markets, whose errors are larger). Targets 80% and 95%. "
        f"The last two columns calibrate on the last {CALIBRATION_MONTHS} months only, as a "
        "sensitivity check. Both choices were made after a first run that pooled every series "
        "(see the notes).",
        "",
        f"| Set | Product | h | Model | 80% (n) | 95% (n) | 80%, last {CALIBRATION_MONTHS} months "
        f"| 95%, last {CALIBRATION_MONTHS} months |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(table.to_dict("records")):
        w80 = _pct(float(wide.iloc[i]["cov80"])) if wide is not None else "not run"
        w95 = _pct(float(wide.iloc[i]["cov95"])) if wide is not None else "not run"
        lines.append(
            f"| {r['group']} | {r['product']} | {r['horizon']} | {r['model']} | "
            f"{_pct(r['cov80'])} ({r['n80']}) | {_pct(r['cov95'])} ({r['n95']}) | {w80} | {w95} |"
        )
    lines += ["", *model_card(table, MIN_CALIBRATION, PRODUCTS[0][0]), "", *NOTES]
    return "\n".join(lines) + "\n"

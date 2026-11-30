"""Price forecasting: baselines, global boosting without leakage, conformal intervals, backtest."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from maguta import cli
from maguta.analytics.registry import ANALYSES
from maguta.forecast import backtest as bt
from maguta.forecast.backtest import (
    Forecast,
    backtest,
    build_panel,
    conformal,
    conformal_quantile,
    mase_scale,
    metrics,
    origins,
    report,
)
from maguta.forecast.card import ALL, MARKETS, model_card, selected
from maguta.forecast.models import (
    GlobalBoosting,
    Panel,
    features,
    month_index,
    naive,
    seasonal_naive,
)
from maguta.forecast.results import forecast_key, latest_forecasts

START = pd.Timestamp("2020-01-01")


def _frame(months: int = 40, markets: int = 3, gap_every: int = 0, seed: int = 1) -> pd.DataFrame:
    """Seasonal prices with a trend and noise; optionally every n-th month missing."""
    rng = np.random.default_rng(seed)
    rows = []
    for m in range(markets):
        fnid = "ZW0000M127" if m == 0 else f"ZW2023M{m:03d}"
        for k in range(months):
            if gap_every and k % gap_every == gap_every - 1:
                continue
            month = START + pd.DateOffset(months=k)
            price = 0.4 + 0.002 * k + 0.05 * math.sin(2 * math.pi * k / 12) + rng.normal(0, 0.01)
            rows.append(
                {
                    "series": f"Maize Grain (White)|{fnid}",
                    "product": "Maize Grain (White)",
                    "fnid": fnid,
                    "market": "Rural Average" if m == 0 else f"Market {m}",
                    "national": m == 0,
                    "month": month,
                    "price": price * (1 + 0.1 * m),
                }
            )
    return pd.DataFrame(rows)


def _t(month: str) -> int:
    return month_index(pd.Timestamp(month))


# ---------- models ----------
def test_baselines_read_the_origin_and_last_years_month() -> None:
    panel = Panel(_frame())
    s = next(iter(panel.months))
    origin = _t("2022-06-01")
    assert naive(panel, s, origin, 2) == panel.get(s, origin)
    assert seasonal_naive(panel, s, origin, 2) == panel.get(s, _t("2021-08-01"))
    gappy = Panel(_frame(gap_every=3))
    s = next(iter(gappy.months))
    assert naive(gappy, s, _t("2020-03-01"), 1) is None  # the third month is missing


def test_features_are_log_ratios_to_the_origin_price() -> None:
    panel = Panel(_frame())
    s = next(iter(panel.months))
    origin = _t("2022-06-01")
    x = features(panel, s, origin, 1)
    assert x is not None
    base = panel.get(s, origin)
    assert x[0] == pytest.approx(math.log(panel.get(s, origin - 1) / base))  # type: ignore[operator]
    assert x[5] == 7.0  # target month: July, one month after a June origin
    assert features(panel, s, _t("2030-01-01"), 1) is None


def test_boosting_never_sees_prices_after_the_origin() -> None:
    frame = _frame()
    origin = _t("2022-06-01")
    later = frame["month"] > pd.Timestamp("2022-06-01")
    shocked = frame.copy()
    shocked.loc[later, "price"] *= 50  # anything after the origin
    a, b = GlobalBoosting(Panel(frame)), GlobalBoosting(Panel(shocked))
    s = next(iter(a.panel.months))
    for h in (1, 2, 3):
        pa = a.predict(a.fit(origin, h), s, origin, h)
        pb = b.predict(b.fit(origin, h), s, origin, h)
        assert pa == pytest.approx(pb)


def test_boosting_needs_enough_rows() -> None:
    model = GlobalBoosting(Panel(_frame(months=8, markets=1)))
    assert model.fit(_t("2020-07-01"), 1) is None
    assert model.predict(None, "x", 0, 1) is None


# ---------- conformal ----------
def test_conformal_quantile_needs_twenty_errors_and_takes_the_adjusted_rank() -> None:
    errors = [i / 100 for i in range(1, 20)]
    assert conformal_quantile(errors, 0.8) is None
    errors = [i / 100 for i in range(1, 21)]
    assert conformal_quantile(errors, 0.8) == pytest.approx(0.17)  # ceil(21 * 0.8) = 17th
    assert conformal_quantile(errors, 0.99) is None  # rank 21 > n


def _forecast(i: int, error: float, national: bool = True) -> Forecast:
    origin = 24000 + i
    return Forecast(
        model="naive",
        series="s",
        product="p",
        market="m",
        national=national,
        origin=bt._label(origin),
        horizon=1,
        target=bt._label(origin + 1),
        actual=1.0,
        point=math.exp(error),
        scale=1.0,
    )


def test_intervals_use_only_earlier_targets_of_the_same_kind_of_series() -> None:
    history = [_forecast(i, 0.01 * (i % 5)) for i in range(25)]
    markets = [_forecast(i, 1.0, national=False) for i in range(25)]
    out = conformal([*history, *markets])
    assert out[19].lo80 is None  # 20 earlier targets are needed; origin 19 has 19
    assert out[20].lo80 is not None
    national, market = out[24].hi80, out[24 + 25].hi80
    assert national is not None
    assert national < math.exp(0.05) * 1.1  # calibrated on the small national errors
    assert market is not None
    assert market > math.exp(1.5)  # calibrated on the large market errors
    windowed = conformal([*history, *markets], window=6)
    assert windowed[24].lo80 is None  # 6 months hold fewer than 20 errors


# ---------- backtest ----------
def test_backtest_scores_common_points_in_two_sets() -> None:
    frame = pd.concat(
        [
            _frame(),
            _frame(months=20, markets=2, seed=2).assign(
                series=lambda f: f["series"] + "x",
                fnid=lambda f: f["fnid"] + "x",
                month=lambda f: f["month"] + pd.DateOffset(months=20),
                national=False,
            ),
        ]
    )
    panel = Panel(frame)
    first = origins(panel)
    assert first.start == _t("2020-12-01")  # 12th observed month of the earliest series
    forecasts = backtest(panel)
    groups = {f.group for f in forecasts}
    assert groups == {"all models", "no seasonal reference"}
    per_point = (
        pd.DataFrame([f.__dict__ for f in forecasts])
        .groupby(["group", "series", "origin", "horizon"])["model"]
        .apply(set)
    )
    assert all(m == {"naive", "seasonal_naive", "lightgbm"} for m in per_point.loc["all models"])
    assert all(m == {"naive", "lightgbm"} for m in per_point.loc["no seasonal reference"])
    assert all(f.target > f.origin for f in forecasts)
    table = metrics(forecasts)
    assert set(table["group"]) == groups
    snaive = table[(table["group"] == "all models") & (table["model"] == "seasonal_naive")]
    assert np.allclose(snaive["rel_mae"], 1.0)
    text = report(panel, forecasts, conformal(forecasts, window=24))
    assert "## Model card: Maguta maize price forecasts" in text
    assert "| all models | Maize Grain (White) | 1 | naive |" in text
    assert set(selected(table)) == {("Maize Grain (White)", h) for h in (1, 2, 3)}
    assert backtest(panel) == forecasts  # deterministic


def test_mase_scale_needs_three_pairs() -> None:
    panel = Panel(_frame(months=14, markets=1))
    s = next(iter(panel.months))
    assert mase_scale(panel, s, _t("2021-02-01")) is None  # two lag 12 pairs
    assert mase_scale(panel, s, _t("2021-02-01"), lag=1) is not None


def _prices(frame: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "product": frame["product"],
            "common_unit": "kg",
            "price_type": "Retail",
            "status": "Collected",
            "usd_per_common_unit": frame["price"],
            "period_date": frame["month"] + pd.Timedelta(days=14),
            "fnid": frame["fnid"],
            "market": frame["market"],
            "admin1_pcode": None,
            "admin2_pcode": None,
        }
    )


def test_build_panel_from_the_price_table() -> None:
    panel = build_panel(_prices(_frame()))
    assert len(panel.months) == 3
    assert panel.national["Maize Grain (White)|ZW0000M127"]
    assert not panel.national["Maize Grain (White)|ZW2023M001"]


def test_cli_backtest_writes_report_and_forecasts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    prices = _prices(_frame())
    monkeypatch.setattr(cli, "_tables", lambda *_: ({"fewsnet_prices": prices}, ()))
    out = CliRunner().invoke(cli.app, ["forecast", "backtest", "--out", str(tmp_path)])
    assert out.exit_code == 0, out.output
    assert "Maize Grain (White), 1 month(s) ahead, national:" in out.output
    assert "Maize Grain (White), 1 month(s) ahead, markets:" in out.output
    assert "## Model card" in (tmp_path / "forecast_backtest_v1.md").read_text("utf-8")
    lines = (tmp_path / "forecast_backtest_v1.jsonl").read_text("utf-8").splitlines()
    first: dict[str, Any] = json.loads(lines[0])
    assert {"model", "origin", "horizon", "actual", "point", "lo80", "group"} <= set(first)


# ---------- forecasts as Results ----------
def test_latest_forecasts_are_results_with_ordered_bounds() -> None:
    assert "forecast" in ANALYSES
    prices = _prices(_frame(months=48)).assign(
        admin2_pcode=lambda f: f["fnid"].map(lambda x: None if x == "ZW0000M127" else "ZW1601")
    )
    results = latest_forecasts(prices, "Maize Grain (White)", "kg", ("snp_1",))
    key = forecast_key("Maize Grain (White)")
    assert key == "forecast.maize_grain_white"
    by = {(r.location, r.indicator): r for r in results}
    assert {loc for loc, _ in by} == {"ZW", "ZW1601"}  # national average, then a market
    for loc in ("ZW", "ZW1601"):
        for h in (1, 2, 3):
            point = by[(loc, f"{key}.h{h}")]
            assert point.unit == "USD/kg"
            assert point.method.startswith("forecast@1:")
            assert point.method.endswith(("ZW0000M127", "ZW2023M001", "ZW2023M002"))
            assert point.period.start.month == h  # h months after December 2023
            if (loc, f"{key}.h{h}.lo80") in by:
                b = {
                    tag: by[(loc, f"{key}.h{h}.{tag}")].value
                    for tag in ("lo95", "lo80", "hi80", "hi95")
                }
                assert b["lo95"] <= b["lo80"] <= point.value <= b["hi80"] <= b["hi95"]
    again = latest_forecasts(prices, "Maize Grain (White)", "kg", ("snp_1",))
    assert [r.output_id for r in again] == [r.output_id for r in results]
    assert latest_forecasts(prices.iloc[0:0], "Maize Grain (White)", "kg", ("snp_1",)) == []


def test_model_card_has_a_selection_per_kind_of_series() -> None:
    table = metrics(backtest(Panel(_frame())))
    text = "\n".join(model_card(table, 20, "Maize Grain (White)"))
    assert "National averages (all models set):" in text
    assert "Local markets (no seasonal reference set):" in text
    assert set(selected(table, ALL)) == {("Maize Grain (White)", h) for h in (1, 2, 3)}
    assert selected(table, MARKETS) == {} or all(
        m in ("naive", "lightgbm") for m in selected(table, MARKETS).values()
    )

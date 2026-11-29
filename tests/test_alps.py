"""ALPS on synthetic series with a known trend, seasonality and shock."""

import numpy as np
import pandas as pd
import pytest

from maguta.analytics.alps import (
    COUNTRY_PCODE,
    METHOD,
    InsufficientHistoryError,
    Phase,
    alps_by_market,
    classify,
    fit_alps,
    indicator_key,
    latest_results,
    monthly_usd_prices,
)

MONTHS = pd.date_range("2021-01-01", periods=48, freq="MS")
MAIZE = "Maize Grain (White)"


def _months(start: str, periods: int) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=periods, freq="MS")


def _series(
    shock_at: int | None = None, shock: float = 0.0, months: pd.DatetimeIndex = MONTHS
) -> pd.Series:
    """Trend 0.30 + 0.002/month, a lean season bump in Dec to Mar, and small noise."""
    rng = np.random.default_rng(7)
    t = np.arange(len(months))
    season = np.where(np.isin(months.month, [12, 1, 2, 3]), 0.05, 0.0)
    values = 0.30 + 0.002 * t + season + rng.normal(0, 0.01, len(months))
    if shock_at is not None:
        values[shock_at] += shock
    return pd.Series(values, index=months)


@pytest.mark.parametrize(
    ("pew", "phase"),
    [
        (-3.0, Phase.NORMAL),
        (0.24, Phase.NORMAL),
        (0.25, Phase.STRESS),
        (1.0, Phase.ALERT),
        (2.0, Phase.CRISIS),
    ],
)
def test_thresholds(pew: float, phase: Phase) -> None:
    assert classify(pew) is phase


def test_seasonal_peak_alone_is_not_an_alert() -> None:
    fit = fit_alps(_series())
    lean = fit.table[fit.table["month"].dt.month == 1]
    assert (lean["pew"].abs() < 2).all()  # the expected seasonal bump is not a crisis
    assert fit.n_months == 48


def test_spike_is_crisis_and_only_the_spike() -> None:
    fit = fit_alps(_series(shock_at=40, shock=0.10))
    crisis = fit.table[fit.table["phase"] == "crisis"]
    assert crisis["month"].tolist() == [MONTHS[40]]


def test_drop_below_trend_is_normal() -> None:
    fit = fit_alps(_series(shock_at=40, shock=-0.10))
    assert fit.table.iloc[40]["phase"] == "normal"


def test_gaps_are_allowed_within_coverage() -> None:
    series = _series().drop(MONTHS[[5, 18, 31]])  # one June, one July, one August
    assert fit_alps(series).n_months == 45


def _patchy() -> pd.Series:
    """48 months observed over a 120 month span: every calendar month 4 times, 40% coverage."""
    early = _series(months=_months("2015-01-01", 24))
    late = _series(months=_months("2023-01-01", 24))
    combined: pd.Series = pd.concat([early, late])
    return combined


@pytest.mark.parametrize(
    ("series", "match"),
    [
        (_series().iloc[:35], "needs at least 36"),
        (_series()[MONTHS.month != 7], r"fewer than 2 times: \[7\]"),
        (_patchy(), "coverage"),
        (pd.Series(1.0, index=MONTHS), "fits its trend exactly"),
    ],
)
def test_insufficient_history(series: pd.Series, match: str) -> None:
    with pytest.raises(InsufficientHistoryError, match=match):
        fit_alps(series)


def test_negative_expected_prices_are_refused() -> None:
    # A steep fall then a flat floor: the straight trend undershoots zero in the early months.
    falling = pd.Series(np.linspace(3.0, 0.1, 24), index=_months("2021-01-01", 24))
    floor = pd.Series(np.full(24, 0.05), index=_months("2023-01-01", 24))
    with pytest.raises(InsufficientHistoryError, match="non positive"):
        fit_alps(pd.concat([falling, floor]))


MARKETS = (
    ("ZW0000M001", "Gweru, Kudzanai", "ZW18", "ZW1802", 48),
    ("ZW0000M127", "Rural Average", None, None, 48),
    ("ZW0000M999", "Unknown composite", None, None, 48),
    ("ZW0000M002", "Short market", "ZW19", "ZW1901", 12),
)


def _prices() -> pd.DataFrame:
    rows = []
    for fnid, market, admin1, admin2, n in MARKETS:
        for month, price in _series(months=MONTHS[:n]).items():
            for day in (7, 21):  # two weekly observations per month, averaged
                rows.append(
                    {
                        "fnid": fnid,
                        "market": market,
                        "admin1_pcode": admin1,
                        "admin2_pcode": admin2,
                        "product": MAIZE,
                        "common_unit": "kg",
                        "price_type": "Retail",
                        "status": "Collected",
                        "period_date": pd.Timestamp(str(month)) + pd.Timedelta(days=day),
                        "usd_per_common_unit": price,
                    }
                )
    return pd.DataFrame(rows)


def test_markets_results_and_locations() -> None:
    markets = {m.market: m for m in alps_by_market(monthly_usd_prices(_prices(), MAIZE, "kg"))}
    assert markets["Short market"].fit is None
    assert "needs at least 36" in (markets["Short market"].reason or "")
    assert markets["Rural Average"].location == COUNTRY_PCODE
    assert markets["Unknown composite"].location is None

    results = latest_results(list(markets.values()), MAIZE, "kg", ("snp_abc",))
    assert {r.location for r in results} == {"ZW1802", "ZW"}
    result = next(r for r in results if r.location == "ZW1802")
    assert result.indicator == indicator_key(MAIZE) == "alps.maize_grain_white"
    assert result.method == f"{METHOD}:ZW0000M001"
    assert result.period.start.isoformat() == "2024-12-01"
    assert result.period.end.isoformat() == "2024-12-31"
    assert result.inputs == ("snp_abc",)
    again = latest_results(list(markets.values()), MAIZE, "kg", ("snp_abc",))
    assert result.output_id in {r.output_id for r in again}  # deterministic ids

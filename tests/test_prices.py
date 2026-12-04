"""Observed price levels as Results, and the rounding of a draft's decimals."""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

from maguta.analytics.alps import monthly_usd_prices
from maguta.analytics.prices import METHOD, WINDOW_MONTHS, price_key, price_results
from maguta.analytics.registry import ANALYSES
from maguta.knowledge.graph import market_fnid
from maguta.verify.ledger import build_ledger
from maguta.verify.tidy import round_decimals
from tests.test_alps import MAIZE, _prices


# ---------- price levels ----------
def test_prices_keep_the_window_and_locate_markets_as_alps_does() -> None:
    prices = _prices()
    results = price_results(prices, MAIZE, "kg", ("snp_abc",))
    monthly = monthly_usd_prices(prices, MAIZE, "kg")
    newest = monthly["month"].max()
    first = newest - pd.DateOffset(months=WINDOW_MONTHS - 1)

    assert results
    assert {r.indicator for r in results} == {price_key(MAIZE)} == {"price.maize_grain_white"}
    assert {r.unit for r in results} == {"USD/kg"}
    # the national average sits at the country; an unlocated composite gets no Result,
    # and the short market's months all fall before the window
    assert {r.location for r in results} == {"ZW1802", "ZW"}
    assert not any(r.method.endswith("ZW0000M999") for r in results)
    assert all(pd.Timestamp(r.period.start) >= first for r in results)
    assert max(pd.Timestamp(r.period.start) for r in results) == newest

    kudzanai = [r for r in results if r.method == f"{METHOD}:ZW0000M001"]
    assert len(kudzanai) == WINDOW_MONTHS
    last = kudzanai[-1]
    expected = monthly[(monthly["fnid"] == "ZW0000M001") & (monthly["month"] == newest)]
    assert last.value == round(float(expected["price"].iloc[0]), 4)  # the month's mean
    assert last.period.end == (pd.Timestamp(newest) + pd.offsets.MonthEnd(0)).date()
    assert market_fnid(last) == "ZW0000M001"
    again = price_results(prices, MAIZE, "kg", ("snp_abc",))
    assert [r.output_id for r in again] == [r.output_id for r in results]


def test_prices_of_a_product_never_sold_are_none() -> None:
    assert price_results(_prices(), "Diesel", "L", ("snp_abc",)) == []
    assert "prices" in ANALYSES


# ---------- rounding a draft ----------
@pytest.mark.parametrize(
    ("draft", "shown"),
    [
        ("Stress, 0.6117 standard errors above the trend", "Stress, 0.61 standard errors above"),
        ("0.4174 USD/kg, 80% interval 0.3153 to 0.5526", "0.42 USD/kg, 80% interval 0.32 to 0.55"),
        ("41.6123% of average", "41.61% of average"),
        ("1,234.5678 tonnes", "1,234.57 tonnes"),
        ("a warning of 0.004 stays", "a warning of 0.004 stays"),
        ("0.61 and 3.5 and 2026 stay", "0.61 and 3.5 and 2026 stay"),
        ("[res_0123456789abcdef] keeps its id", "[res_0123456789abcdef] keeps its id"),
        ('FEWS NET: "prices rose 12.3456 percent"', 'FEWS NET: "prices rose 12.3456 percent"'),
        ("see https://x.org/a/1.2345 here", "see https://x.org/a/1.2345 here"),
    ],
)
def test_round_decimals(draft: str, shown: str) -> None:
    assert round_decimals(draft).startswith(shown)


def test_a_rounded_value_still_binds_to_its_figure() -> None:
    figure: dict[str, Any] = {
        "output_id": "res_0123456789abcdef",
        "indicator": "alps.maize_grain_white",
        "value": 0.6117,
        "unit": "standard errors above seasonal trend (USD/kg)",
        "period_start": "2026-10-01",
        "period_end": "2026-10-31",
    }
    text = round_decimals("The warning is 0.6117 [res_0123456789abcdef].")
    assert "0.61 [" in text
    ledger = build_ledger(text, {"res_0123456789abcdef": figure})
    assert ledger.ok
    assert [c.kind for c in ledger.claims] == ["value"]
    wrong = build_ledger(
        "The warning is 0.65 [res_0123456789abcdef].", {"res_0123456789abcdef": figure}
    )
    assert not wrong.ok

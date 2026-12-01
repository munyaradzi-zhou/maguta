"""FEWS NET's population in need as Results: both bounds, one report month, no guessing."""

from __future__ import annotations

import pandas as pd

from maguta.analytics.need import METHOD, need_results


def _table() -> pd.DataFrame:
    rows = [
        ("2026-09-01", "CS", "2026-09-01", "2026-09-30", "3+", 1.0e6, 1499999.0, "Collected"),
        ("2026-10-01", "CS", "2026-10-01", "2026-10-31", "3+", 1.5e6, 1999999.0, "Collected"),
        ("2026-10-01", "ML", "2027-04-01", "2027-04-30", "3+", 2.0e6, 2499999.0, "Collected"),
        ("2026-10-01", "PN", "2026-08-01", "2027-07-31", "3+", None, None, "Not Available"),
        ("2026-10-01", "CS", "2026-10-01", "2026-10-31", "4+", 1.0e5, 2.0e5, "Collected"),
    ]
    cols = [
        "reporting_month",
        "scenario",
        "projection_start",
        "projection_end",
        "phase",
        "population_low",
        "population_high",
        "status",
    ]
    t = pd.DataFrame(rows, columns=cols)
    for c in ("reporting_month", "projection_start", "projection_end"):
        t[c] = pd.to_datetime(t[c])
    return t


def test_newest_month_both_bounds_with_the_projection_period() -> None:
    results = need_results(_table(), ("snp_0000000000000001",), "ZW")
    got = {r.indicator: r for r in results}
    assert sorted(got) == [
        "population.in_need_phase3plus.cs.high",
        "population.in_need_phase3plus.cs.low",
        "population.in_need_phase3plus.ml.high",
        "population.in_need_phase3plus.ml.low",
    ]  # Phase 4+ and uncollected rows are left out; September is older
    ml = got["population.in_need_phase3plus.ml.low"]
    assert ml.value == 2.0e6
    assert (str(ml.period.start), str(ml.period.end)) == ("2027-04-01", "2027-04-30")
    assert ml.method == f"{METHOD}:ML:2026-10"
    assert "lower bound" in ml.unit
    assert got["population.in_need_phase3plus.cs.high"].location == "ZW"


def test_a_chosen_month_and_an_empty_table() -> None:
    sept = need_results(_table(), ("snp_0000000000000001",), "MW", pd.Timestamp("2026-09-01"))
    assert {r.value for r in sept} == {1.0e6, 1499999.0}
    assert need_results(_table().iloc[0:0], ("snp_0000000000000001",), "ZW") == []

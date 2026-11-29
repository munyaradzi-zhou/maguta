"""Season to date rainfall and district phase summaries."""

from datetime import date

import pandas as pd
import pytest

from maguta.analytics.food_insecurity import (
    CRISIS_PHASE,
    district_phases,
    exposure,
    phase_results,
)
from maguta.analytics.rainfall import (
    INDICATOR,
    band,
    dekad_end,
    expected_dekads,
    season_results,
    season_start,
    season_to_date,
)


# ---------- rainfall ----------
@pytest.mark.parametrize(
    ("pct", "label"),
    [
        (30.0, "well below average"),
        (75.0, "below average"),
        (90.0, "average"),
        (110.0, "above average"),
        (125.0, "well above average"),
    ],
)
def test_bands(pct: float, label: str) -> None:
    assert band(pct) == label


@pytest.mark.parametrize(
    ("as_of", "start"),
    [(date(2026, 11, 29), date(2026, 10, 1)), (date(2027, 2, 15), date(2026, 10, 1))],
)
def test_season_start(as_of: date, start: date) -> None:
    assert season_start(as_of) == start


def test_dekads() -> None:
    assert dekad_end(pd.Timestamp("2026-02-21")) == date(2026, 2, 28)
    assert dekad_end(pd.Timestamp("2026-11-11")) == date(2026, 11, 20)
    assert len(expected_dekads(date(2026, 10, 1), pd.Timestamp("2026-11-11"))) == 5


DEKADS = expected_dekads(date(2026, 10, 1), pd.Timestamp("2026-11-11"))


def _rain(
    pcode: str, mm: float, avg: float, dekads: list[pd.Timestamp] = DEKADS
) -> list[dict[str, object]]:
    return [
        {
            "date": d,
            "adm_level": 2,
            "pcode": pcode,
            "rfh": mm,
            "rfh_avg": avg,
            "version": "prelim" if d >= pd.Timestamp("2026-11-01") else "final",
        }
        for d in dekads
    ]


def _rainfall() -> pd.DataFrame:
    rows = [
        *_rain("ZW1601", 4.0, 10.0),  # 40% of average
        *_rain("ZW1307", 15.0, 10.0),  # 150%
        *_rain("ZW1802", 10.0, 10.0, DEKADS[:-1]),  # one dekad missing: not reported
        *_rain("ZW1801", 10.0, 10.0, [pd.Timestamp("2026-09-21")]),  # last season only
        {
            "date": DEKADS[-1],
            "adm_level": 1,
            "pcode": "ZW16",
            "rfh": 1.0,
            "rfh_avg": 1.0,
            "version": "prelim",
        },
    ]
    return pd.DataFrame(rows)


def test_season_to_date_reports_complete_districts_only() -> None:
    std = season_to_date(_rainfall())
    table = std.table.set_index("pcode")
    assert table.loc["ZW1601", "pct_of_average"] == pytest.approx(40.0)
    assert table.loc["ZW1307", "band"] == "well above average"
    assert table.loc["ZW1601", "prelim_dekads"] == 2
    assert set(table.index) == {"ZW1601", "ZW1307"}
    assert std.incomplete == {"ZW1802": 4}
    assert std.season_start == date(2026, 10, 1)


def test_season_to_date_as_of_and_empty() -> None:
    earlier = season_to_date(_rainfall(), as_of=date(2026, 10, 25))
    assert earlier.last_dekad == pd.Timestamp("2026-10-21")
    with pytest.raises(ValueError, match="no district rainfall"):
        season_to_date(_rainfall(), as_of=date(2020, 1, 1))


def test_season_results() -> None:
    results = season_results(season_to_date(_rainfall()), ("snp_rain",))
    by_location = {r.location: r for r in results}
    assert by_location["ZW1601"].value == 40.0
    assert by_location["ZW1601"].indicator == INDICATOR
    assert by_location["ZW1601"].period.end == date(2026, 11, 20)


# ---------- district phases ----------
def _zone(
    pcode: str | None,
    phase: float | None,
    scenario: str = "CS",
    month: str = "2026-10-01",
    unit: str = "fsc_admin_lhz",
) -> dict[str, object]:
    return {
        "admin2_pcode": pcode,
        "phase": phase,
        "scenario": scenario,
        "reporting_month": pd.Timestamp(month),
        "unit_type": unit,
        "projection_start": pd.Timestamp(month),
        "projection_end": pd.Timestamp(month) + pd.offsets.MonthEnd(0),
    }


CLASSIFICATION = pd.DataFrame(
    [
        _zone("ZW1101", 3),
        _zone("ZW1101", 2),
        _zone("ZW1802", 2),
        _zone("ZW1802", 1),
        _zone("ZW1802", 4, month="2026-09-01"),  # older report: ignored
        _zone("ZW1101", 1, scenario="ML2"),
        _zone(None, None, unit="national_park"),
    ]
)
POPULATION = pd.DataFrame(
    {"admin2_pcode": ["ZW1101", "ZW1802", "ZW1901"], "total": [300_000, 100_000, 1_500_000]}
)


def test_district_phases_latest_report() -> None:
    phases = district_phases(CLASSIFICATION, POPULATION)
    table = phases.table.set_index("admin2_pcode")
    assert table.loc["ZW1101", "max_phase"] == CRISIS_PHASE
    assert table.loc["ZW1101", "zones_phase3plus"] == 1
    assert table.loc["ZW1802", "max_phase"] == 2
    assert phases.unclassified["admin2_pcode"].tolist() == ["ZW1901"]
    assert exposure(phases) == (300_000, 400_000, 1_500_000)


def test_district_phases_scenario_and_month() -> None:
    projected = district_phases(CLASSIFICATION, POPULATION, scenario="ML2")
    assert exposure(projected)[0] == 0
    september = district_phases(
        CLASSIFICATION, POPULATION, reporting_month=pd.Timestamp("2026-09-01")
    )
    assert exposure(september)[0] == 100_000


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"scenario": "ML3"}, "scenario must be one of"),
        (
            {"reporting_month": pd.Timestamp("2020-01-01")},
            "no CS classification reported in 2020-01",
        ),
        ({"scenario": "ML1"}, "no classified zones for scenario ML1"),
    ],
)
def test_district_phases_refusals(kwargs: dict[str, object], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        district_phases(CLASSIFICATION, POPULATION, **kwargs)  # type: ignore[arg-type]


def test_phase_results_label_exposure_not_need() -> None:
    results = phase_results(district_phases(CLASSIFICATION, POPULATION), ("snp_a", "snp_b"))
    national = results[-1]
    assert national.location == "ZW"
    assert national.value == 300_000
    assert "exposure, not need" in national.unit
    assert {r.location for r in results[:-1]} == {"ZW1101", "ZW1802"}
    assert results[0].method == "district_zone_phase@1:CS:2026-10"

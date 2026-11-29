"""District population (COD-PS) and FEWS NET national population in need."""

from datetime import date
from pathlib import Path

import pandas as pd
import pandera.errors
import pytest

from maguta.staging.parsers import (
    CoverageError,
    parse_cod_admin,
    parse_cod_population,
    parse_fewsnet_population,
)
from maguta.staging.quality import population_year_issue
from tests.staging_fixtures import (
    COD_PS_ROWS,
    FEWSNET_POPULATION_ROWS,
    cod_ps_csv,
    fewsnet_population_csv,
    write_cod_workbook,
    write_text,
)


@pytest.fixture
def admin2(tmp_path: Path) -> pd.DataFrame:
    return parse_cod_admin(write_cod_workbook(tmp_path / "cod.xlsx"))[1]


def _population(tmp_path: Path, admin2: pd.DataFrame, rows: list[dict[str, str]]) -> pd.DataFrame:
    return parse_cod_population(write_text(tmp_path / "ps.csv", cod_ps_csv(rows)), admin2)


# ---------- COD-PS ----------
def test_population_parses_every_district(tmp_path: Path, admin2: pd.DataFrame) -> None:
    population = _population(tmp_path, admin2, COD_PS_ROWS).set_index("admin2_pcode")
    assert population.loc["ZW1901", "total"] == 1_500_000
    assert population.loc["ZW1901", "under5"] == 187_500
    assert set(population.columns) == {"admin1_pcode", "year", "female", "male", "total", "under5"}


def test_population_must_cover_every_district(tmp_path: Path, admin2: pd.DataFrame) -> None:
    with pytest.raises(CoverageError, match=r"missing \['ZW1803'\]"):
        _population(tmp_path, admin2, COD_PS_ROWS[:3])


def test_population_rejects_unknown_district(tmp_path: Path, admin2: pd.DataFrame) -> None:
    extra = {**COD_PS_ROWS[0], "ADM2_PCODE": "ZW1999"}
    with pytest.raises(CoverageError, match="ZW1999"):
        _population(tmp_path, admin2, [*COD_PS_ROWS, extra])


@pytest.mark.parametrize(
    ("change", "check"),
    [
        ({"T_TL": "1"}, "total_is_female_plus_male"),
        ({"T_00_04": "99999999"}, "under5_within_total"),
        ({"ADM1_PCODE": "ZW18"}, "nested_in_parent"),
    ],
)
def test_population_contract(
    tmp_path: Path, admin2: pd.DataFrame, change: dict[str, str], check: str
) -> None:
    rows = [{**COD_PS_ROWS[0], **change}, *COD_PS_ROWS[1:]]
    with pytest.raises(pandera.errors.SchemaError, match=check):
        _population(tmp_path, admin2, rows)


def test_population_year_issue(tmp_path: Path, admin2: pd.DataFrame) -> None:
    population = _population(tmp_path, admin2, COD_PS_ROWS)
    assert population_year_issue(population, date(2023, 6, 1)) == []
    (issue,) = population_year_issue(population, date(2026, 11, 29))
    assert "for 2023" in issue.detail


# ---------- FEWS NET population in need ----------
def _need(tmp_path: Path, rows: list[dict[str, str]] = FEWSNET_POPULATION_ROWS) -> pd.DataFrame:
    return parse_fewsnet_population(write_text(tmp_path / "f.csv", fewsnet_population_csv(rows)))


def test_need_keeps_ranges_not_the_lower_bound(tmp_path: Path) -> None:
    need = _need(tmp_path)
    assert "value" not in need.columns
    current = need[need["scenario"] == "CS"].iloc[0]
    assert (current["population_low"], current["population_high"]) == (1_500_000, 1_999_999)


def test_need_discards_bounds_of_unprojected_estimates(tmp_path: Path) -> None:
    need = _need(tmp_path)
    unprojected = need[need["status"] == "Not Projected"]
    assert unprojected[["population_low", "population_high"]].isna().all().all()


def test_need_refuses_subnational_rows(tmp_path: Path) -> None:
    rows = [{**FEWSNET_POPULATION_ROWS[0], "fnid": "ZW2021C3180101"}]
    with pytest.raises(ValueError, match="no longer national only"):
        _need(tmp_path, rows)


@pytest.mark.parametrize(
    ("change", "check"),
    [
        ({"high_value": "1000.0"}, "range_ordered"),
        ({"scenario": "ML2"}, "isin"),
        ({"reporting_date": "2026-10-15"}, "reporting_month_starts"),
        ({"projection_end": "2026-09-01"}, "projection_ordered"),
        ({"low_value": ""}, "range_iff_collected"),
    ],
)
def test_need_contract(tmp_path: Path, change: dict[str, str], check: str) -> None:
    rows = [{**FEWSNET_POPULATION_ROWS[0], **change}, *FEWSNET_POPULATION_ROWS[1:]]
    with pytest.raises(pandera.errors.SchemaError, match=check):
        _need(tmp_path, rows)


def test_need_rejects_duplicate_report(tmp_path: Path) -> None:
    with pytest.raises(pandera.errors.SchemaError):
        _need(tmp_path, [*FEWSNET_POPULATION_ROWS, FEWSNET_POPULATION_ROWS[0]])

from datetime import date
from pathlib import Path

import pandas as pd
import pandera.errors
import pytest

from maguta.staging.gazetteer import Gazetteer, UnresolvedNameError, normalise
from maguta.staging.parsers import (
    parse_cod_admin,
    parse_ipc,
    parse_rainfall,
    parse_wfp_markets,
    parse_wfp_prices,
)
from maguta.staging.quality import Severity, ipc_phase_issues, staleness_issue
from maguta.staging.units import StandardUnit, parse_unit
from tests.staging_fixtures import (
    IPC_CSV,
    MARKETS_CSV,
    PRICES_CSV,
    RAINFALL_CSV,
    write_cod_workbook,
    write_text,
)


@pytest.fixture
def gazetteer(tmp_path: Path) -> Gazetteer:
    admin1, admin2 = parse_cod_admin(write_cod_workbook(tmp_path / "cod.xlsx"))
    return Gazetteer(admin1, admin2)


# ---------- units ----------
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("KG", StandardUnit("kg", 1.0)),
        ("250 G", StandardUnit("kg", 0.25)),
        ("100 ML", StandardUnit("l", 0.1)),
        ("L", StandardUnit("l", 1.0)),
        ("2.5 kg", StandardUnit("kg", 2.5)),
        ("Unit", None),
        ("Bunch", None),
        ("", None),
    ],
)
def test_parse_unit(raw: str, expected: StandardUnit | None) -> None:
    result = parse_unit(raw)
    if expected is None:
        assert result is None
    else:
        assert result is not None
        assert result.unit == expected.unit
        assert result.quantity == pytest.approx(expected.quantity)


# ---------- gazetteer ----------
def test_normalise_ignores_case_and_punctuation() -> None:
    assert normalise("Centenary/ Muzarabani") == "centenarymuzarabani"
    assert normalise("Mhondoro-Ngezi") == normalise("mhondoro ngezi")


def test_gazetteer_resolves_exact_and_aliased_names(gazetteer: Gazetteer) -> None:
    assert gazetteer.admin1("harare") == "ZW19"
    assert gazetteer.admin2("Midlands", "Gweru Urban") == "ZW1803"
    assert gazetteer.admin2("Mashonaland Central", "Muzarabani") == "ZW1101"
    assert gazetteer.admin2("Mashonaland Central", "Centenary") == "ZW1101"


def test_gazetteer_requires_district_in_its_province(gazetteer: Gazetteer) -> None:
    with pytest.raises(UnresolvedNameError, match="Gweru"):
        gazetteer.admin2("Harare", "Gweru")


def test_resolve_lists_every_unknown_name(gazetteer: Gazetteer) -> None:
    names1 = pd.Series(["Harare", "Atlantis", None])
    names2 = pd.Series(["Nowhere", "X", None])
    with pytest.raises(UnresolvedNameError) as excinfo:
        gazetteer.resolve(names1, names2)
    assert "Nowhere" in str(excinfo.value)
    assert "Atlantis" in str(excinfo.value)


def test_resolve_keeps_missing_names_missing(gazetteer: Gazetteer) -> None:
    p1, p2 = gazetteer.resolve(pd.Series([None, "Harare"]), pd.Series([None, None]))
    assert p1.tolist() == [None, "ZW19"]
    assert p2.tolist() == [None, None]


# ---------- parsers ----------
def test_cod_admin_tables(tmp_path: Path) -> None:
    admin1, admin2 = parse_cod_admin(write_cod_workbook(tmp_path / "cod.xlsx"))
    assert set(admin1.columns) == {"pcode", "name"}
    assert set(admin2.columns) == {"pcode", "name", "admin1_pcode"}


def test_cod_rejects_district_outside_parent(tmp_path: Path) -> None:
    path = write_cod_workbook(tmp_path / "cod.xlsx")
    admin2 = pd.read_excel(path, sheet_name="zwe_admin2")
    admin2.loc[0, "adm1_pcode"] = "ZW18"  # Harare district placed under Midlands
    admin1 = pd.read_excel(path, sheet_name="zwe_admin1")
    with pd.ExcelWriter(path) as writer:
        admin1.to_excel(writer, sheet_name="zwe_admin1", index=False)
        admin2.to_excel(writer, sheet_name="zwe_admin2", index=False)
    with pytest.raises(pandera.errors.SchemaError, match="nested_in_parent"):
        parse_cod_admin(path)


def test_markets_resolve_aliases_and_allow_unlocated(tmp_path: Path, gazetteer: Gazetteer) -> None:
    markets = parse_wfp_markets(write_text(tmp_path / "m.csv", MARKETS_CSV), gazetteer)
    by_id = markets.set_index("market_id")
    assert by_id.loc[801, "admin2_pcode"] == "ZW1101"
    assert by_id[["admin1_pcode"]].loc[[710]].isna().all().all()


def test_prices_standardise_units_and_keep_currency(tmp_path: Path, gazetteer: Gazetteer) -> None:
    prices = parse_wfp_prices(write_text(tmp_path / "p.csv", PRICES_CSV), gazetteer)
    toothpaste = prices[prices["commodity"] == "Toothpaste"].iloc[0]
    assert toothpaste["currency"] == "ZWL"
    assert toothpaste["price"] == 2500
    assert toothpaste["unit_std"] == "l"
    assert toothpaste["usd_per_std_unit"] == pytest.approx(12.0)
    salt = prices[prices["commodity"] == "Salt"].iloc[0]
    assert salt["usd_per_std_unit"] == pytest.approx(1.2)
    meal = prices[prices["commodity"] == "Maize meal"].iloc[0]
    assert pd.isna(meal["unit_std"])
    assert pd.isna(meal["usd_per_std_unit"])


def test_prices_reject_unknown_currency(tmp_path: Path, gazetteer: Gazetteer) -> None:
    bad = PRICES_CSV.replace(",ZWL,", ",EUR,")
    with pytest.raises(pandera.errors.SchemaError):
        parse_wfp_prices(write_text(tmp_path / "p.csv", bad), gazetteer)


def test_prices_reject_duplicate_observation(tmp_path: Path, gazetteer: Gazetteer) -> None:
    lines = PRICES_CSV.strip().split("\n")
    with pytest.raises(pandera.errors.SchemaError):
        parse_wfp_prices(write_text(tmp_path / "p.csv", "\n".join([*lines, lines[1]])), gazetteer)


def test_prices_reject_non_positive_price(tmp_path: Path, gazetteer: Gazetteer) -> None:
    bad = PRICES_CSV.replace(",USD,0.42,0.42", ",USD,0,0")
    with pytest.raises(pandera.errors.SchemaError):
        parse_wfp_prices(write_text(tmp_path / "p.csv", bad), gazetteer)


def test_rainfall_parses_and_keeps_prelim_flag(tmp_path: Path) -> None:
    rain = parse_rainfall(write_text(tmp_path / "r.csv", RAINFALL_CSV))
    assert rain["version"].tolist() == ["final", "prelim"]
    assert "n_pixels" not in rain.columns


def test_rainfall_rejects_non_dekad_date(tmp_path: Path) -> None:
    bad = RAINFALL_CSV.replace("2026-10-21", "2026-10-22")
    with pytest.raises(pandera.errors.SchemaError, match="dekad_start"):
        parse_rainfall(write_text(tmp_path / "r.csv", bad))


def test_ipc_parses_with_pcodes(tmp_path: Path, gazetteer: Gazetteer) -> None:
    ipc = parse_ipc(write_text(tmp_path / "i.csv", IPC_CSV), gazetteer)
    assert set(ipc["admin2_pcode"]) == {"ZW1802", "ZW1101"}
    assert ipc["analysis_month"].iloc[0] == pd.Timestamp(2020, 10, 1)
    assert set(ipc["phase"]) == {"1", "2", "3", "4", "5", "3+", "all"}


# ---------- quality ----------
def test_ipc_quality_clean_fixture_has_no_issues(tmp_path: Path, gazetteer: Gazetteer) -> None:
    ipc = parse_ipc(write_text(tmp_path / "i.csv", IPC_CSV), gazetteer)
    assert ipc_phase_issues(ipc) == []


def test_ipc_quality_flags_rounding_and_inconsistent_3plus(
    tmp_path: Path, gazetteer: Gazetteer
) -> None:
    skewed = IPC_CSV.replace(
        "Gweru,current,2020-10-01,2020-12-31,1,400,0.4",
        "Gweru,current,2020-10-01,2020-12-31,1,520,0.4",
    )
    skewed = skewed.replace(
        "Muzarabani,current,2020-10-01,2020-12-31,3+,100,0.1",
        "Muzarabani,current,2020-10-01,2020-12-31,3+,90,0.1",
    )
    ipc = parse_ipc(write_text(tmp_path / "i.csv", skewed), gazetteer)
    checks = {i.check_id: i for i in ipc_phase_issues(ipc)}
    assert checks["ipc.phase_sum_rounding"].severity is Severity.INFO
    assert checks["ipc.phase3plus_consistency"].severity is Severity.WARNING


def test_staleness() -> None:
    assert staleness_issue("s", date(2026, 11, 1), date(2026, 11, 29), 30) == []
    issue = staleness_issue("s", date(2026, 5, 15), date(2026, 11, 29), 62)[0]
    assert issue.check_id == "freshness.stale"
    assert "198 days" in issue.detail

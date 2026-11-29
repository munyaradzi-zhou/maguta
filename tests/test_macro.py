"""World Bank and FAOSTAT: clients, fetch, staging contracts and quality checks."""

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pandera.errors
import pytest
import respx

from maguta.core import SnapshotStore
from maguta.ingest.faostat import FaostatClient, FaostatError, verify_zip
from maguta.ingest.fetch import (
    FAOSTAT_LICENCE,
    SourceNotFetchableError,
    fetch_faostat,
    fetch_worldbank,
)
from maguta.ingest.sources import get_source
from maguta.ingest.worldbank import WorldBankClient, WorldBankError
from maguta.staging.parsers import parse_faostat, parse_worldbank
from maguta.staging.quality import (
    faostat_rounding_issues,
    population_cross_source_issue,
    worldbank_lag_issues,
)
from tests.staging_fixtures import (
    FAOSTAT_ROWS,
    WORLDBANK_PAYLOAD,
    faostat_zip,
    worldbank_json,
    worldbank_row,
)

WB = "https://wb.test/v2"
CATALOGUE = "https://fao.test/datasets_E.json"
CP_URL = "https://fao.test/ConsumerPriceIndices_E_All_Data_(Normalized).zip"


@pytest.fixture(scope="module")
def http_client() -> Iterator[httpx.Client]:
    with httpx.Client() as client:
        yield client


# ---------- World Bank client ----------
def _wb_page(rows: list[dict[str, object]], total: int | None = None) -> list[object]:
    meta = {
        "page": 1,
        "pages": 1,
        "per_page": 20000,
        "total": len(rows) if total is None else total,
    }
    return [meta, rows]


def test_worldbank_export_is_complete_and_stable(http_client: httpx.Client) -> None:
    wb = WorldBankClient(http_client, WB)
    rows = [worldbank_row("SP.POP.TOTL", "Population, total", 2023, 1.0)]
    with respx.mock as router:
        router.get(f"{WB}/country/ZWE/indicator/SP.POP.TOTL").respond(json=_wb_page(rows))
        first = wb.export("ZWE", ("SP.POP.TOTL",))
        second = wb.export("ZWE", ("SP.POP.TOTL",))
    assert first == second  # byte stable, so unchanged data gives the same snapshot id
    assert json.loads(first)["indicators"]["SP.POP.TOTL"] == rows


@pytest.mark.parametrize(
    ("body", "match"),
    [
        ([{"message": [{"id": "120", "value": "Invalid value"}]}], "Invalid value"),
        (_wb_page([], total=5), "got 0 of 5"),
        ([{"page": 1, "pages": 0, "total": 0}, None], "SP.POP.TOTL"),
    ],
)
def test_worldbank_refuses_errors_and_partial_results(
    http_client: httpx.Client, body: object, match: str
) -> None:
    wb = WorldBankClient(http_client, WB)
    with respx.mock as router:
        router.get(f"{WB}/country/ZWE/indicator/SP.POP.TOTL").respond(json=body)
        with pytest.raises(WorldBankError, match=match):
            wb.indicator("ZWE", "SP.POP.TOTL")


def test_fetch_worldbank(http_client: httpx.Client, tmp_path: Path) -> None:
    spec = get_source("worldbank_zwe").model_copy(update={"worldbank_indicators": ("SP.POP.TOTL",)})
    store = SnapshotStore(tmp_path)
    with respx.mock as router:
        router.get(f"{WB}/country/ZWE/indicator/SP.POP.TOTL").respond(json=_wb_page([]))
        manifest = fetch_worldbank(spec, WorldBankClient(http_client, WB), store)
    assert manifest.url.endswith("/country/ZWE/indicator/SP.POP.TOTL")
    assert manifest.filename.endswith(".json")


# ---------- FAOSTAT client ----------
def _catalogue() -> dict[str, object]:
    entry = {
        "DatasetCode": "CP",
        "DatasetName": "Prices: Consumer Price Indices",
        "FileLocation": CP_URL,
        "DateUpdate": "2026-10-20T00:00:00",
        "FileSize": "2090KB",
    }
    return {"Datasets": {"Dataset": [entry]}}


def test_fetch_faostat_locates_and_verifies_zip(http_client: httpx.Client, tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    with respx.mock as router:
        router.get(CATALOGUE).respond(json=_catalogue())
        router.get(CP_URL).respond(content=faostat_zip("CP"))
        manifest = fetch_faostat(
            get_source("faostat_cpi"), FaostatClient(http_client, CATALOGUE), store
        )
    assert manifest.url == CP_URL
    assert manifest.licence == FAOSTAT_LICENCE


def test_faostat_unknown_dataset(http_client: httpx.Client) -> None:
    with respx.mock as router:
        router.get(CATALOGUE).respond(json=_catalogue())
        with pytest.raises(FaostatError, match="'QCL' is not in the bulk catalogue"):
            FaostatClient(http_client, CATALOGUE).dataset("QCL")


def test_verify_zip_rejects_html_and_wrong_contents() -> None:
    with pytest.raises(FaostatError, match="not a zip"):
        verify_zip(b"<html>maintenance</html>")
    good = faostat_zip("CP")
    verify_zip(good)
    with pytest.raises(FaostatError):
        verify_zip(good[: len(good) // 2])


@pytest.mark.parametrize("source_id", ["wfp_prices_zwe", "hapi"])
def test_other_sources_are_not_fetched_here(
    http_client: httpx.Client, tmp_path: Path, source_id: str
) -> None:
    store = SnapshotStore(tmp_path)
    with pytest.raises(SourceNotFetchableError):
        fetch_worldbank(get_source(source_id), WorldBankClient(http_client, WB), store)
    with pytest.raises(SourceNotFetchableError):
        fetch_faostat(get_source(source_id), FaostatClient(http_client, CATALOGUE), store)


# ---------- staging ----------
def _wb(tmp_path: Path, payload: dict[str, object] = WORLDBANK_PAYLOAD) -> pd.DataFrame:
    path = tmp_path / "wb.json"
    path.write_text(worldbank_json(payload), encoding="utf-8")
    return parse_worldbank(path)


def _fao(tmp_path: Path, dataset: str, **kwargs: object) -> pd.DataFrame:
    path = tmp_path / f"{dataset}.zip"
    path.write_bytes(faostat_zip(dataset, **kwargs))  # type: ignore[arg-type]
    return parse_faostat(path, dataset)


def test_worldbank_drops_empty_years(tmp_path: Path) -> None:
    wb = _wb(tmp_path)
    assert len(wb) == 2
    assert wb["obs_status"].isna().all()


def test_worldbank_rejects_duplicate_years(tmp_path: Path) -> None:
    row = worldbank_row("SP.POP.TOTL", "Population, total", 2023, 1.0)
    with pytest.raises(pandera.errors.SchemaError):
        _wb(tmp_path, {"country": "ZWE", "indicators": {"SP.POP.TOTL": [row, row]}})


def test_faostat_keeps_zimbabwe_months_and_year_ranges(tmp_path: Path) -> None:
    cp = _fao(tmp_path, "CP")
    assert len(cp) == 24
    assert set(cp["month"]) == set(range(1, 13))
    fs = _fao(tmp_path, "FS").set_index("item_code")
    assert (fs.loc["210041", "year_start"], fs.loc["210041", "year_end"]) == (2022, 2024)
    assert fs.loc[["21026"], "value"].isna().all()
    qcl = _fao(tmp_path, "QCL")
    assert qcl["month"].isna().all()
    assert len(qcl) == 3  # Algeria excluded


def test_faostat_refuses_undefined_flags(tmp_path: Path) -> None:
    rows = [FAOSTAT_ROWS["QCL"][0].replace(",A,", ",Z,")]
    with pytest.raises(ValueError, match=r"flags it does not define: \['Z'\]"):
        _fao(tmp_path, "QCL", rows=rows)


def test_faostat_empty_value_needs_missing_flag(tmp_path: Path) -> None:
    rows = [FAOSTAT_ROWS["QCL"][2].replace(",M,", ",E,")]
    with pytest.raises(pandera.errors.SchemaError, match="value_missing_only_when_flagged"):
        _fao(tmp_path, "QCL", rows=rows)


def test_faostat_requires_zimbabwe_rows(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no Zimbabwe rows"):
        _fao(tmp_path, "QCL", rows=[FAOSTAT_ROWS["QCL"][3]])


# ---------- quality ----------
def test_rounding_flags_the_food_index_only(tmp_path: Path) -> None:
    (issue,) = faostat_rounding_issues(_fao(tmp_path, "CP"))
    assert issue.source_id == "faostat_cpi"
    assert issue.detail.startswith("Consumer Prices, Food Indices")


def test_worldbank_lag(tmp_path: Path) -> None:
    wb = _wb(tmp_path)
    (issue,) = worldbank_lag_issues(wb, date(2026, 11, 29))
    assert "FP.CPI.TOTL.ZG 2022" in issue.detail
    assert worldbank_lag_issues(wb, date(2024, 1, 1)) == []


def test_population_cross_source() -> None:
    population = pd.DataFrame({"year": [2023, 2023], "total": [900_000, 1_000_000]})
    close = pd.DataFrame({"indicator_id": ["SP.POP.TOTL"], "year": [2023], "value": [1_890_000.0]})
    far = close.assign(value=1_700_000.0)
    other_year = close.assign(year=2020)
    assert population_cross_source_issue(population, close) == []
    assert population_cross_source_issue(population, other_year) == []
    (issue,) = population_cross_source_issue(population, far)
    assert "+11.8%" in issue.detail

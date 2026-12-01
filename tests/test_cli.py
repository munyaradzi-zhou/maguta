from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx
from tenacity import wait_none
from typer.testing import CliRunner

from maguta.cli import app
from maguta.config import get_settings
from maguta.ingest import http
from tests.staging_fixtures import populate_store

runner = CliRunner()
CSV_URL = "https://data.humdata.org/download/prices.csv"


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    monkeypatch.setenv("MAGUTA_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _package(resource: str) -> dict[str, object]:
    return {
        "success": True,
        "result": {
            "name": "wfp-food-prices-for-zimbabwe",
            "title": "t",
            "license_title": "CC BY-IGO",
            "resources": [{"id": "r", "name": resource, "format": "CSV", "url": CSV_URL}],
        },
    }


def test_sources_lists_registry() -> None:
    result = runner.invoke(app, ["sources"])
    assert result.exit_code == 0
    assert "wfp_prices_zwe" in result.output
    assert "credential_required" in result.output


def test_fetch_writes_snapshot(data_dir: Path) -> None:
    with respx.mock:
        respx.get("https://data.humdata.org/api/3/action/package_show").respond(
            json=_package("Zimbabwe - Food Prices")
        )
        respx.get(CSV_URL).respond(content=b"a,b\n1,2\n")
        result = runner.invoke(app, ["fetch", "wfp_prices_zwe"])

    assert result.exit_code == 0, result.output
    assert "ok    wfp_prices_zwe" in result.output
    assert len(list((data_dir / "snapshots" / "manifests").glob("*.json"))) == 1


def test_fetch_reports_missing_resource_and_fails(data_dir: Path) -> None:
    with respx.mock:
        respx.get("https://data.humdata.org/api/3/action/package_show").respond(
            json=_package("Renamed upstream")
        )
        result = runner.invoke(app, ["fetch", "wfp_prices_zwe"])

    assert result.exit_code == 1
    assert "no resource 'Zimbabwe - Food Prices'" in result.output
    assert list((data_dir / "snapshots" / "manifests").glob("*.json")) == []


def test_build_reports_tables_and_issues(data_dir: Path) -> None:
    populate_store(data_dir)
    result = runner.invoke(app, ["build"])
    assert result.exit_code == 0, result.output
    assert "table prices" in result.output
    assert "freshness.stale" in result.output
    assert (data_dir / "maguta.duckdb").exists()


def test_fetch_routes_fewsnet_sources_to_fdw(data_dir: Path) -> None:
    url = "https://fdw.fews.net/api/ipcphase/"
    with respx.mock:
        respx.get(url, params={"format": "json"}).respond(json={"count": 1})
        respx.get(url, params={"format": "csv"}).respond(content=b"a,b\n1,2\n")
        result = runner.invoke(app, ["fetch", "fewsnet_ipc_zwe"])
    assert result.exit_code == 0, result.output
    assert "ok    fewsnet_ipc_zwe" in result.output


def test_fetch_skips_incomplete_fewsnet_export(data_dir: Path) -> None:
    url = "https://fdw.fews.net/api/ipcphase/"
    with respx.mock:
        respx.get(url, params={"format": "json"}).respond(json={"count": 9})
        respx.get(url, params={"format": "csv"}).respond(content=b"a,b\n1,2\n")
        result = runner.invoke(app, ["fetch", "fewsnet_ipc_zwe"])
    assert result.exit_code == 1
    assert "1 of 9 records" in result.output
    assert list((data_dir / "snapshots" / "manifests").glob("*.json")) == []


def test_fetch_skips_a_source_that_times_out_and_fetches_the_rest(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(http.get.retry, "wait", wait_none())
    fdw = "https://fdw.fews.net/api/ipcphase/"
    with respx.mock:
        respx.get(fdw).mock(side_effect=httpx.ReadTimeout("The read operation timed out"))
        respx.get("https://data.humdata.org/api/3/action/package_show").respond(
            json=_package("Zimbabwe - Food Prices")
        )
        respx.get(CSV_URL).respond(content=b"a,b\n1,2\n")
        result = runner.invoke(app, ["fetch", "fewsnet_ipc_zwe", "wfp_prices_zwe"])
    assert result.exit_code == 1
    assert "skip  fewsnet_ipc_zwe: The read operation timed out" in result.output
    assert "ok    wfp_prices_zwe" in result.output


def test_alps_reports_short_history(data_dir: Path) -> None:
    populate_store(data_dir)
    assert runner.invoke(app, ["build"]).exit_code == 0
    result = runner.invoke(app, ["alps"])
    assert result.exit_code == 0, result.output
    assert "not enough history" in result.output


def test_alps_unknown_product(data_dir: Path) -> None:
    populate_store(data_dir)
    assert runner.invoke(app, ["build"]).exit_code == 0
    result = runner.invoke(app, ["alps", "Caviar"])
    assert result.exit_code == 1
    assert "no USD prices for 'Caviar'" in result.output


def test_rainfall_refuses_incomplete_season(data_dir: Path) -> None:
    populate_store(data_dir)
    assert runner.invoke(app, ["build"]).exit_code == 0
    result = runner.invoke(app, ["rainfall"])
    assert result.exit_code == 1
    assert "nothing to report" in result.output


def test_districts_reports_exposure(data_dir: Path) -> None:
    populate_store(data_dir)
    assert runner.invoke(app, ["build"]).exit_code == 0
    result = runner.invoke(app, ["districts"])
    assert result.exit_code == 0, result.output
    assert "exposure, not need" in result.output
    assert "Not classified by FEWS NET" in result.output


def test_analytics_need_a_warehouse(data_dir: Path) -> None:
    result = runner.invoke(app, ["districts"])
    assert result.exit_code == 1
    assert "maguta build" in result.output

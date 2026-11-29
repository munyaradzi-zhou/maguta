"""FEWS NET prices: yearly verified exports, optional login, staging contract, quality."""

import base64
import io
import secrets
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pandera.errors
import pytest
import respx

from maguta.cli import _fewsnet_auth
from maguta.config import get_settings
from maguta.core import SnapshotStore
from maguta.ingest.fetch import fetch_fewsnet
from maguta.ingest.fewsnet import FewsNetClient, IncompleteExportError, count_csv_records
from maguta.ingest.sources import get_source
from maguta.staging.gazetteer import FEWS_NET_ADMIN2, Gazetteer
from maguta.staging.parsers import parse_cod_admin, parse_fewsnet_prices
from maguta.staging.quality import fewsnet_price_usd_issues
from tests.staging_fixtures import (
    FEWSNET_PRICE_ROWS,
    FEWSNET_PRICES_CSV,
    fewsnet_prices_csv,
    write_cod_workbook,
    write_text,
)

BASE = "https://fdw.test/api"
# Throwaway credentials generated per run: no literal secrets in the repository.
USER, PASSWORD = f"user-{secrets.token_hex(4)}", secrets.token_urlsafe(12)
URL = f"{BASE}/marketpricefacts/"


def _year_csv(year: int) -> bytes:
    return f"﻿id,period_date\r\n{year}1,{year}-03-31\r\n{year}2,{year}-04-30\r\n".encode()


@pytest.fixture(scope="module")
def http_client() -> Iterator[httpx.Client]:
    with httpx.Client() as client:
        yield client


def _route_years(router: respx.MockRouter, years: dict[int, bytes]) -> None:
    for year, body in years.items():
        start = {"start_date": f"{year}-01-01"}
        router.get(URL, params={**start, "format": "json"}).respond(
            json={"count": count_csv_records(body)}
        )
        router.get(URL, params={**start, "format": "csv"}).respond(content=body)


# ---------- ingest ----------
def test_export_by_year_joins_verified_years(http_client: httpx.Client) -> None:
    fews = FewsNetClient(http_client, BASE)
    with respx.mock as router:
        _route_years(router, {2025: _year_csv(2025), 2026: _year_csv(2026)})
        joined = fews.export_csv_by_year("marketpricefacts", {"country_code": "ZW"}, 2025, 2026)
    assert count_csv_records(joined) == 4
    frame = pd.read_csv(io.BytesIO(joined))
    assert frame["id"].tolist() == [20251, 20252, 20261, 20262]


def test_export_by_year_refuses_changed_columns(http_client: httpx.Client) -> None:
    fews = FewsNetClient(http_client, BASE)
    changed = b"id,period_date,extra\n1,2026-03-31,x\n"
    with respx.mock as router:
        _route_years(router, {2025: _year_csv(2025), 2026: changed})
        with pytest.raises(IncompleteExportError, match="columns changed in 2026"):
            fews.export_csv_by_year("marketpricefacts", {}, 2025, 2026)


def test_export_by_year_refuses_a_short_year(http_client: httpx.Client) -> None:
    fews = FewsNetClient(http_client, BASE)
    with respx.mock as router:
        router.get(URL, params={"format": "json"}).respond(json={"count": 5})
        router.get(URL, params={"format": "csv"}).respond(content=_year_csv(2026))
        with pytest.raises(IncompleteExportError, match="2 of 5"):
            fews.export_csv_by_year("marketpricefacts", {}, 2026, 2026)


@pytest.mark.parametrize("auth", [None, httpx.BasicAuth(USER, PASSWORD)])
def test_login_is_sent_only_when_configured(
    http_client: httpx.Client, auth: httpx.BasicAuth | None
) -> None:
    fews = FewsNetClient(http_client, BASE, auth=auth)
    with respx.mock as router:
        route = router.get(URL).respond(json={"count": 1})
        fews.count("marketpricefacts", {})
        header = route.calls.last.request.headers.get("authorization")
    if auth is None:
        assert header is None
    else:
        assert header == "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()


def test_fetch_prices_covers_first_year_to_this_year(
    http_client: httpx.Client, tmp_path: Path
) -> None:
    spec = get_source("fewsnet_prices_zwe").model_copy(update={"fewsnet_first_year": 2025})
    store = SnapshotStore(tmp_path)
    with respx.mock as router:
        _route_years(router, {2025: _year_csv(2025), 2026: _year_csv(2026)})
        manifest = fetch_fewsnet(
            spec, FewsNetClient(http_client, BASE), store, today=lambda: date(2026, 11, 29)
        )
    assert manifest.url.endswith("&years=2025-2026")
    assert "schedule=Daily" in manifest.url
    assert count_csv_records(store.read_bytes(manifest.snapshot_id)) == 4


def test_cli_login_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _fewsnet_auth() is None
    monkeypatch.setenv("MAGUTA_FEWSNET_USERNAME", USER)
    monkeypatch.setenv("MAGUTA_FEWSNET_PASSWORD", PASSWORD)
    get_settings.cache_clear()
    assert isinstance(_fewsnet_auth(), httpx.BasicAuth)
    get_settings.cache_clear()


# ---------- staging ----------
@pytest.fixture
def fews_gazetteer(tmp_path: Path) -> Gazetteer:
    admin1, admin2 = parse_cod_admin(write_cod_workbook(tmp_path / "cod.xlsx"))
    return Gazetteer(admin1, admin2, admin2_aliases=FEWS_NET_ADMIN2)


def _parse(tmp_path: Path, gazetteer: Gazetteer, content: str = FEWSNET_PRICES_CSV) -> pd.DataFrame:
    return parse_fewsnet_prices(write_text(tmp_path / "p.csv", content), gazetteer)


def test_prices_parse_with_pcodes_and_original_currency(
    tmp_path: Path, fews_gazetteer: Gazetteer
) -> None:
    prices = _parse(tmp_path, fews_gazetteer).set_index("id")
    assert prices.loc[1, "admin2_pcode"] == "ZW1802"
    assert prices.loc[3, "currency"] == "ZWG_cash"
    assert prices.loc[3, "value"] == 180.0
    assert prices.loc[[3], "usd_per_common_unit"].isna().all()
    assert prices.loc[[5], "admin1_pcode"].isna().all()


def test_prices_refuse_a_new_common_currency(tmp_path: Path, fews_gazetteer: Gazetteer) -> None:
    rows = [{**r, "common_currency": "EUR"} for r in FEWSNET_PRICE_ROWS]
    with pytest.raises(ValueError, match="no longer USD"):
        _parse(tmp_path, fews_gazetteer, fewsnet_prices_csv(rows))


@pytest.mark.parametrize(
    ("change", "check"),
    [
        ({"status": "Not Available"}, "value_iff_collected"),
        ({"currency": "EUR"}, "isin"),
        ({"start_date": "2026-10-20"}, "period_after_start"),
        ({"latitude": "5.0"}, "in_range"),
        ({"value": "-1"}, "greater_than"),
    ],
)
def test_prices_contract_rejects_bad_rows(
    tmp_path: Path, fews_gazetteer: Gazetteer, change: dict[str, str], check: str
) -> None:
    rows = [{**FEWSNET_PRICE_ROWS[0], **change}, *FEWSNET_PRICE_ROWS[1:]]
    with pytest.raises(pandera.errors.SchemaError, match=check):
        _parse(tmp_path, fews_gazetteer, fewsnet_prices_csv(rows))


def test_prices_contract_rejects_two_values_for_one_period(
    tmp_path: Path, fews_gazetteer: Gazetteer
) -> None:
    duplicate = {**FEWSNET_PRICE_ROWS[0], "id": "99"}
    with pytest.raises(pandera.errors.SchemaError):
        _parse(tmp_path, fews_gazetteer, fewsnet_prices_csv([*FEWSNET_PRICE_ROWS, duplicate]))


def test_price_without_usd_issue(tmp_path: Path, fews_gazetteer: Gazetteer) -> None:
    (issue,) = fewsnet_price_usd_issues(_parse(tmp_path, fews_gazetteer))
    assert issue.affected_rows == 1  # the collected ZWG price; the missing one is not counted
    assert "ZWG_cash 1" in issue.detail
    converted = fewsnet_prices_csv([FEWSNET_PRICE_ROWS[0]])
    assert fewsnet_price_usd_issues(_parse(tmp_path, fews_gazetteer, converted)) == []

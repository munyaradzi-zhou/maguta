"""FEWS NET client and fetch tests. HTTP is mocked with respx; no network access."""

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx

from maguta.core import SnapshotStore
from maguta.ingest.fetch import FEWS_NET_LICENCE, SourceNotFetchableError, fetch_fewsnet
from maguta.ingest.fewsnet import FewsNetClient, IncompleteExportError, count_csv_records
from maguta.ingest.sources import get_source

BASE = "https://fdw.test/api"
URL = f"{BASE}/ipcphase/"
CSV_BODY = (
    '﻿unit,value\n"Lusulu, Lupane\nand Gokwe",2\nBinga,3\n'.encode()
)  # BOM, a quoted comma and a quoted newline: 2 records


@pytest.fixture(scope="module")
def http_client() -> Iterator[httpx.Client]:
    with httpx.Client() as client:
        yield client


@pytest.fixture
def fews(http_client: httpx.Client) -> FewsNetClient:
    return FewsNetClient(http_client, BASE + "/")


def _route(router: respx.MockRouter, count: int, body: bytes = CSV_BODY) -> None:
    router.get(URL, params={"format": "json", "page_size": "1"}).respond(json={"count": count})
    router.get(URL, params={"format": "csv"}).respond(
        content=body, headers={"content-type": "text/csv; charset=utf-8-sig"}
    )


@pytest.mark.parametrize(
    ("content", "expected"),
    [(CSV_BODY, 2), (b"\xef\xbb\xbfa,b\n", 0), (b"", 0), (b"a\n1\n\n2\n", 2)],
)
def test_count_csv_records(content: bytes, expected: int) -> None:
    assert count_csv_records(content) == expected


def test_export_accepts_complete_csv(fews: FewsNetClient) -> None:
    with respx.mock as router:
        _route(router, count=2)
        response = fews.export_csv("ipcphase", {"country_code": "ZW"})
        assert router.calls.call_count == 2
        assert all(c.request.url.params["country_code"] == "ZW" for c in router.calls)
    assert response.content == CSV_BODY


def test_export_refuses_partial_csv(fews: FewsNetClient) -> None:
    with respx.mock as router:
        _route(router, count=1243)
        with pytest.raises(IncompleteExportError, match="2 of 1,243 records"):
            fews.export_csv("ipcphase", {"country_code": "ZW"})


def test_a_short_anonymous_export_says_a_login_fixes_it(
    fews: FewsNetClient, http_client: httpx.Client
) -> None:
    # FDW's anonymous exports leave out its newest records; its count does not
    with respx.mock as router:
        _route(router, count=3)
        with pytest.raises(IncompleteExportError, match="set MAGUTA_FEWSNET_USERNAME"):
            fews.export_csv("ipcphase", {"country_code": "ZW"})
    signed_in = FewsNetClient(http_client, BASE, auth=httpx.BasicAuth("u", "p"))
    with respx.mock as router:
        _route(router, count=3)
        with pytest.raises(IncompleteExportError) as refused:
            signed_in.export_csv("ipcphase", {"country_code": "ZW"})
    assert "MAGUTA_FEWSNET_USERNAME" not in str(refused.value)  # a login is no cure there


def test_fetch_fewsnet_stores_verified_snapshot(fews: FewsNetClient, tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    with respx.mock as router:
        _route(router, count=2)
        manifest = fetch_fewsnet(get_source("fewsnet_ipc_zwe"), fews, store)
    assert manifest.source_id == "fewsnet_ipc_zwe"
    assert manifest.licence == FEWS_NET_LICENCE
    assert "start_date=2019-01-01" in manifest.url
    assert store.read_bytes(manifest.snapshot_id) == CSV_BODY


def test_fetch_fewsnet_stores_nothing_when_partial(fews: FewsNetClient, tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    with respx.mock as router:
        _route(router, count=3)
        with pytest.raises(IncompleteExportError):
            fetch_fewsnet(get_source("fewsnet_ipc_zwe"), fews, store)
    assert store.list_manifests("fewsnet_ipc_zwe") == []


@pytest.mark.parametrize("source_id", ["wfp_prices_zwe", "hapi"])
def test_fetch_fewsnet_rejects_other_sources(
    fews: FewsNetClient, tmp_path: Path, source_id: str
) -> None:
    with pytest.raises(SourceNotFetchableError):
        fetch_fewsnet(get_source(source_id), fews, SnapshotStore(tmp_path))

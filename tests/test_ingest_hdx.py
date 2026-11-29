"""HDX client and fetch tests. HTTP is mocked with respx: unit tests never touch the network."""

from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx

from maguta.core import SnapshotStore
from maguta.ingest.fetch import SourceNotFetchableError, fetch_hdx
from maguta.ingest.hdx import HdxClient, HdxError
from maguta.ingest.sources import SOURCES, Access, SourceSpec, get_source

BASE = "https://hdx.test"
CSV_URL = "https://hdx.test/download/prices.csv"
CSV_BODY = b"date,market,price\n2026-03-15,Harare,0.42\n"


def _package(
    resource_name: str = "Zimbabwe - Food Prices", frequency: str = "30"
) -> dict[str, object]:
    return {
        "success": True,
        "result": {
            "name": "wfp-food-prices-for-zimbabwe",
            "title": "Zimbabwe - Food Prices",
            "license_title": "CC BY-IGO",
            "last_modified": "2026-11-22T10:00:00",
            "data_update_frequency": frequency,
            "resources": [
                {"id": "r1", "name": resource_name, "format": "CSV", "url": CSV_URL},
            ],
        },
    }


@pytest.fixture
def mock_hdx() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture(scope="module")
def http_client() -> Iterator[httpx.Client]:
    """One client per module: creating an SSL context is slow on some machines."""
    with httpx.Client() as client:
        yield client


@pytest.fixture
def hdx(http_client: httpx.Client) -> HdxClient:
    return HdxClient(http_client, BASE)


def test_dataset_parses_metadata(mock_hdx: respx.MockRouter, hdx: HdxClient) -> None:
    mock_hdx.get(f"{BASE}/api/3/action/package_show").respond(json=_package())
    dataset = hdx.dataset("wfp-food-prices-for-zimbabwe")
    assert dataset.licence == "CC BY-IGO"
    assert dataset.update_frequency_days == 30
    assert dataset.resource("Zimbabwe - Food Prices").url == CSV_URL


@pytest.mark.parametrize(
    ("raw", "expected"), [("-1", None), ("-2", None), ("abc", None), ("14", 14)]
)
def test_update_frequency_normalised(
    mock_hdx: respx.MockRouter, hdx: HdxClient, raw: str, expected: int | None
) -> None:
    mock_hdx.get(f"{BASE}/api/3/action/package_show").respond(json=_package(frequency=raw))
    assert hdx.dataset("x").update_frequency_days == expected


def test_missing_resource_lists_alternatives(mock_hdx: respx.MockRouter, hdx: HdxClient) -> None:
    mock_hdx.get(f"{BASE}/api/3/action/package_show").respond(json=_package())
    with pytest.raises(HdxError, match="available: Zimbabwe - Food Prices"):
        hdx.dataset("x").resource("Nope")


def test_unsuccessful_ckan_response_raises(mock_hdx: respx.MockRouter, hdx: HdxClient) -> None:
    mock_hdx.get(f"{BASE}/api/3/action/package_show").respond(
        json={"success": False, "error": {"message": "Not found"}}
    )
    with pytest.raises(HdxError, match="package_show failed"):
        hdx.dataset("missing")


def test_transient_errors_are_retried(mock_hdx: respx.MockRouter, hdx: HdxClient) -> None:
    route = mock_hdx.get(f"{BASE}/api/3/action/package_show")
    route.side_effect = [httpx.Response(503), httpx.Response(200, json=_package())]
    assert hdx.dataset("x").name == "wfp-food-prices-for-zimbabwe"
    assert route.call_count == 2


def test_client_errors_are_not_retried(mock_hdx: respx.MockRouter, hdx: HdxClient) -> None:
    route = mock_hdx.get(f"{BASE}/api/3/action/package_show").respond(403)
    with pytest.raises(httpx.HTTPStatusError):
        hdx.dataset("x")
    assert route.call_count == 1


def test_fetch_stores_snapshot_with_licence(
    mock_hdx: respx.MockRouter, hdx: HdxClient, tmp_path: Path
) -> None:
    mock_hdx.get(f"{BASE}/api/3/action/package_show").respond(json=_package())
    mock_hdx.get(CSV_URL).respond(content=CSV_BODY, headers={"content-type": "text/csv"})
    store = SnapshotStore(tmp_path)

    manifest = fetch_hdx(get_source("wfp_prices_zwe"), hdx, store)

    assert store.read_bytes(manifest.snapshot_id) == CSV_BODY
    assert manifest.licence == "CC BY-IGO"
    assert manifest.source_id == "wfp_prices_zwe"
    assert manifest.url == CSV_URL


def test_fetch_refuses_unpinned_resource(hdx: HdxClient, tmp_path: Path) -> None:
    unpinned = get_source("ipc_zwe").model_copy(update={"hdx_resource": None})
    with pytest.raises(SourceNotFetchableError, match="not pinned"):
        fetch_hdx(unpinned, hdx, SnapshotStore(tmp_path))


def test_fetch_refuses_credentialled_source(hdx: HdxClient, tmp_path: Path) -> None:
    with pytest.raises(SourceNotFetchableError, match="not an HDX source"):
        fetch_hdx(get_source("reliefweb"), hdx, SnapshotStore(tmp_path))


def test_registry_is_consistent() -> None:
    for source_id, spec in SOURCES.items():
        assert spec.id == source_id
        if spec.access is Access.HDX:
            assert spec.hdx_dataset, source_id
            assert spec.hdx_resource, f"{source_id}: HDX sources must pin a resource"


def test_unknown_source_has_helpful_error() -> None:
    with pytest.raises(KeyError, match="known:"):
        get_source("nope")


def test_source_spec_is_frozen() -> None:
    spec: SourceSpec = get_source("wfp_prices_zwe")
    with pytest.raises(ValueError, match="frozen"):
        spec.title = "x"  # type: ignore[misc]

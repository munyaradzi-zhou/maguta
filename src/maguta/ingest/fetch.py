"""Fetch a registered source into the snapshot store."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from urllib.parse import urlencode

from maguta.core.snapshot import SnapshotManifest, SnapshotStore
from maguta.ingest.faostat import FaostatClient
from maguta.ingest.fewsnet import FewsNetClient
from maguta.ingest.hdx import HdxClient, HdxError
from maguta.ingest.sources import Access, SourceSpec
from maguta.ingest.worldbank import WorldBankClient


class SourceNotFetchableError(RuntimeError):
    """The source cannot be fetched with the current configuration."""


def fetch_hdx(spec: SourceSpec, hdx: HdxClient, store: SnapshotStore) -> SnapshotManifest:
    """Download the pinned resource of an HDX source and store it as a snapshot."""
    if spec.access is not Access.HDX or spec.hdx_dataset is None:
        msg = f"{spec.id} is not an HDX source"
        raise SourceNotFetchableError(msg)
    if spec.hdx_resource is None:
        msg = f"{spec.id}: resource not pinned yet; inspect the dataset and set hdx_resource"
        raise SourceNotFetchableError(msg)

    dataset = hdx.dataset(spec.hdx_dataset)
    try:
        resource = dataset.resource(spec.hdx_resource)
    except HdxError as exc:
        raise SourceNotFetchableError(str(exc)) from exc

    response = hdx.download(resource)
    return store.put(
        response.content,
        source_id=spec.id,
        url=resource.url,
        suffix=spec.suffix,
        media_type=response.headers.get("content-type"),
        licence=dataset.licence,
    )


FEWS_NET_LICENCE = "FEWS NET public data (FDW data_usage_policy: Public)"


def fetch_fewsnet(
    spec: SourceSpec,
    fews: FewsNetClient,
    store: SnapshotStore,
    today: Callable[[], date] = lambda: datetime.now(UTC).date(),
) -> SnapshotManifest:
    """Export a FEWS NET query as CSV, verify it is complete, and store it as a snapshot.

    Sources with ``fewsnet_first_year`` are exported one calendar year at a time, each year
    verified, and stored as one joined CSV.
    """
    if spec.access is not Access.FEWS_NET or spec.fewsnet_endpoint is None:
        msg = f"{spec.id} is not a FEWS NET source"
        raise SourceNotFetchableError(msg)
    url = fews.url(spec.fewsnet_endpoint) + "?" + urlencode(spec.fewsnet_params)
    if spec.fewsnet_first_year is None:
        response = fews.export_csv(spec.fewsnet_endpoint, spec.fewsnet_params)
        content, url, media_type = (
            response.content,
            str(response.url),
            response.headers.get("content-type"),
        )
    else:
        last_year = today().year
        content = fews.export_csv_by_year(
            spec.fewsnet_endpoint, spec.fewsnet_params, spec.fewsnet_first_year, last_year
        )
        url += f"&years={spec.fewsnet_first_year}-{last_year}"
        media_type = "text/csv; charset=utf-8"
    return store.put(
        content,
        source_id=spec.id,
        url=url,
        suffix=spec.suffix,
        media_type=media_type,
        licence=FEWS_NET_LICENCE,
    )


WORLD_BANK_LICENCE = "CC BY 4.0 (World Bank)"
FAOSTAT_LICENCE = "CC BY 4.0 (FAO)"


def fetch_worldbank(
    spec: SourceSpec, wb: WorldBankClient, store: SnapshotStore
) -> SnapshotManifest:
    """Fetch every listed indicator (each verified complete) into one JSON snapshot."""
    if (
        spec.access is not Access.WORLD_BANK
        or spec.worldbank_country is None
        or not spec.worldbank_indicators
    ):
        msg = f"{spec.id} is not a World Bank source"
        raise SourceNotFetchableError(msg)
    content = wb.export(spec.worldbank_country, spec.worldbank_indicators)
    return store.put(
        content,
        source_id=spec.id,
        url=wb.url(spec.worldbank_country, ";".join(spec.worldbank_indicators)),
        suffix=spec.suffix,
        media_type="application/json",
        licence=WORLD_BANK_LICENCE,
    )


def fetch_faostat(spec: SourceSpec, fao: FaostatClient, store: SnapshotStore) -> SnapshotManifest:
    """Download a FAOSTAT bulk zip located through the catalogue, verified intact."""
    if spec.access is not Access.FAOSTAT or spec.faostat_dataset is None:
        msg = f"{spec.id} is not a FAOSTAT source"
        raise SourceNotFetchableError(msg)
    dataset = fao.dataset(spec.faostat_dataset)
    return store.put(
        fao.download(dataset),
        source_id=spec.id,
        url=dataset.file_location,
        suffix=spec.suffix,
        media_type="application/zip",
        licence=FAOSTAT_LICENCE,
    )

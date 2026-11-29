"""Fetch a registered source into the snapshot store."""

from __future__ import annotations

from maguta.core.snapshot import SnapshotManifest, SnapshotStore
from maguta.ingest.fewsnet import FewsNetClient
from maguta.ingest.hdx import HdxClient, HdxError
from maguta.ingest.sources import Access, SourceSpec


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


def fetch_fewsnet(spec: SourceSpec, fews: FewsNetClient, store: SnapshotStore) -> SnapshotManifest:
    """Export a FEWS NET query as CSV, verify it is complete, and store it as a snapshot."""
    if spec.access is not Access.FEWS_NET or spec.fewsnet_endpoint is None:
        msg = f"{spec.id} is not a public FEWS NET source"
        raise SourceNotFetchableError(msg)
    response = fews.export_csv(spec.fewsnet_endpoint, spec.fewsnet_params)
    return store.put(
        response.content,
        source_id=spec.id,
        url=str(response.url),
        suffix=spec.suffix,
        media_type=response.headers.get("content-type"),
        licence=FEWS_NET_LICENCE,
    )

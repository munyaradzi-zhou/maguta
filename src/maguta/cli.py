"""Command line interface: ``maguta --help``."""

from __future__ import annotations

from typing import Annotated

import httpx
import typer

from maguta.config import get_settings
from maguta.core.snapshot import SnapshotManifest, SnapshotStore
from maguta.ingest.faostat import FaostatClient, FaostatError
from maguta.ingest.fetch import (
    SourceNotFetchableError,
    fetch_faostat,
    fetch_fewsnet,
    fetch_hdx,
    fetch_worldbank,
)
from maguta.ingest.fewsnet import FewsNetClient, IncompleteExportError
from maguta.ingest.hdx import HdxClient
from maguta.ingest.http import build_client
from maguta.ingest.sources import SOURCES, Access, SourceSpec, get_source
from maguta.ingest.worldbank import WorldBankClient, WorldBankError
from maguta.warehouse import build_warehouse

_PUBLIC = frozenset({Access.HDX, Access.FEWS_NET, Access.WORLD_BANK, Access.FAOSTAT})


def _fewsnet_auth() -> httpx.BasicAuth | None:
    settings = get_settings()
    if settings.fewsnet_username and settings.fewsnet_password:
        return httpx.BasicAuth(
            settings.fewsnet_username, settings.fewsnet_password.get_secret_value()
        )
    return None


app = typer.Typer(
    help="Maguta: food security intelligence that can be audited.", no_args_is_help=True
)


@app.command()
def sources() -> None:
    """List registered data sources and how they are accessed."""
    for spec in SOURCES.values():
        typer.echo(f"{spec.id:<18} {spec.access.value:<20} {spec.title}")


@app.command()
def fetch(
    source_ids: Annotated[
        list[str] | None, typer.Argument(help="Source ids; default: every public source.")
    ] = None,
) -> None:
    """Fetch sources into the content addressed snapshot store."""
    settings = get_settings()
    store = SnapshotStore(settings.data_dir / "snapshots")
    ids = source_ids or [s.id for s in SOURCES.values() if s.access in _PUBLIC]
    failures = 0
    with build_client(settings) as client:
        hdx = HdxClient(client, settings.hdx_base_url)
        fews = FewsNetClient(client, settings.fewsnet_base_url, auth=_fewsnet_auth())
        wb = WorldBankClient(client, settings.worldbank_base_url)
        fao = FaostatClient(client, settings.faostat_catalogue_url)

        def fetch_one(spec: SourceSpec) -> SnapshotManifest:
            if spec.access is Access.FEWS_NET:
                return fetch_fewsnet(spec, fews, store)
            if spec.access is Access.WORLD_BANK:
                return fetch_worldbank(spec, wb, store)
            if spec.access is Access.FAOSTAT:
                return fetch_faostat(spec, fao, store)
            return fetch_hdx(spec, hdx, store)

        for source_id in ids:
            spec = get_source(source_id)
            try:
                manifest = fetch_one(spec)
            except (
                SourceNotFetchableError,
                IncompleteExportError,
                WorldBankError,
                FaostatError,
            ) as exc:
                failures += 1
                typer.secho(f"skip  {source_id}: {exc}", fg=typer.colors.YELLOW, err=True)
                continue
            typer.echo(
                f"ok    {source_id:<18} {manifest.snapshot_id}  {manifest.size_bytes:>10,} B"
            )
    if failures:
        raise typer.Exit(code=1)


@app.command()
def build() -> None:
    """Stage the latest snapshots into the DuckDB warehouse (all or nothing)."""
    settings = get_settings()
    store = SnapshotStore(settings.data_dir / "snapshots")
    report = build_warehouse(store, settings.data_dir / "maguta.duckdb")
    for name, rows in report.tables.items():
        typer.echo(f"table {name:<10} {rows:>9,} rows")
    for issue in report.issues:
        colour = typer.colors.YELLOW if issue.severity == "warning" else typer.colors.BLUE
        typer.secho(
            f"{issue.severity:<7} {issue.source_id:<16} {issue.check_id} "
            f"({issue.affected_rows:,} rows): {issue.detail}",
            fg=colour,
        )
    typer.echo(f"built {report.db_path}")


if __name__ == "__main__":
    app()

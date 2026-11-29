"""Command line interface: ``maguta --help``."""

from __future__ import annotations

from typing import Annotated

import duckdb
import httpx
import pandas as pd
import typer

from maguta.analytics.alps import alps_by_market, latest_results, monthly_usd_prices
from maguta.analytics.food_insecurity import district_phases, exposure, phase_results
from maguta.analytics.rainfall import season_results, season_to_date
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

# An ALPS reading this many months behind the newest one is marked stale.
STALE_AFTER_MONTHS = 3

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


@app.command()
def alps(
    product: Annotated[str, typer.Argument(help="FEWS NET product name.")] = "Maize Grain (White)",
    unit: Annotated[str, typer.Option(help="Common unit: kg, L or ea.")] = "kg",
) -> None:
    """ALPS price alerts per market from FEWS NET USD prices (latest month of each market)."""
    db = get_settings().data_dir / "maguta.duckdb"
    with duckdb.connect(str(db), read_only=True) as con:
        prices = con.execute("SELECT * FROM fewsnet_prices").df()
        (snapshot,) = con.execute(
            "SELECT DISTINCT snapshot_id FROM lineage WHERE source_id = 'fewsnet_prices_zwe'"
        ).fetchone() or (None,)
    if snapshot is None:
        typer.secho("no fewsnet_prices lineage; run `maguta build`", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    markets = alps_by_market(monthly_usd_prices(prices, product, unit))
    if not markets:
        typer.secho(f"no USD prices for {product!r} per {unit}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    results = {
        r.method.split(":", 1)[1]: r for r in latest_results(markets, product, unit, (snapshot,))
    }
    fitted = [row["month"] for m in markets if (row := m.latest()) is not None]
    newest = max(fitted) if fitted else None
    for m in markets:
        row = m.latest()
        if row is None:
            typer.echo(f"{m.market[:44]:<44} not enough history: {m.reason}")
            continue
        result = results.get(m.fnid)
        behind = (
            0
            if newest is None
            else ((newest.year - row["month"].year) * 12 + newest.month - row["month"].month)
        )
        stale = f"  STALE: {behind} months behind" if behind > STALE_AFTER_MONTHS else ""
        typer.echo(
            f"{m.market[:44]:<44} {row['month']:%Y-%m} {row['observed']:7.3f} USD/{unit} "
            f"expected {row['expected']:7.3f}  PEW {row['pew']:+5.2f}  {row['phase']:<7} "
            f"{result.output_id if result else '(no location)'}{stale}"
        )


def _warehouse(*tables: str) -> tuple[dict[str, pd.DataFrame], tuple[str, ...]]:
    """Read tables from the warehouse, with the snapshot ids they were built from."""
    db = get_settings().data_dir / "maguta.duckdb"
    if not db.exists():
        typer.secho("no warehouse; run `maguta build`", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    with duckdb.connect(str(db), read_only=True) as con:
        frames = {t: con.execute(f"SELECT * FROM {t}").df() for t in tables}
        placeholders = ", ".join("?" for _ in tables)
        rows = con.execute(
            f"SELECT DISTINCT snapshot_id FROM lineage WHERE table_name IN ({placeholders}) "
            "ORDER BY 1",
            list(tables),
        ).fetchall()
    return frames, tuple(r[0] for r in rows)


@app.command()
def rainfall() -> None:
    """Season to date rainfall per district, as % of the long term average."""
    frames, inputs = _warehouse("rainfall", "admin2")
    std = season_to_date(frames["rainfall"])
    if std.table.empty:
        typer.secho(
            f"no district has every dekad since {std.season_start:%d %b %Y}; nothing to report",
            fg=typer.colors.YELLOW,
            err=True,
        )
        raise typer.Exit(code=1)
    names = frames["admin2"].set_index("pcode")["name"]
    results = {r.location: r for r in season_results(std, inputs)}
    typer.echo(
        f"Season {std.season_start:%d %b %Y} to dekad of {std.last_dekad:%d %b %Y}; "
        f"{int(std.table['prelim_dekads'].max())} preliminary dekad(s)"
    )
    for row in std.table.sort_values("pct_of_average").to_dict("records"):
        pcode = str(row["pcode"])
        typer.echo(
            f"{names.get(pcode, pcode)[:24]:<24} {pcode:<7} {row['total_mm']:7.1f} mm "
            f"of {row['average_mm']:7.1f}  {row['pct_of_average']:6.1f}%  {row['band']:<19} "
            f"{results[pcode].output_id}"
        )
    missing = sorted(set(names.index) - set(std.table["pcode"]))
    if missing or std.incomplete:
        typer.echo(f"not reported (missing or incomplete): {missing or sorted(std.incomplete)}")


@app.command()
def districts(
    scenario: Annotated[str, typer.Option(help="CS, ML1 or ML2.")] = "CS",
) -> None:
    """Highest FEWS NET zone phase per district, and people living in affected districts."""
    frames, inputs = _warehouse("fewsnet_ipc", "population", "admin2")
    phases = district_phases(frames["fewsnet_ipc"], frames["population"], scenario)
    names = frames["admin2"].set_index("pcode")["name"]
    results = phase_results(phases, inputs)
    typer.echo(
        f"FEWS NET {scenario}, reported {phases.reporting_month:%b %Y}, "
        f"valid {phases.period.start:%d %b %Y} to {phases.period.end:%d %b %Y}"
    )
    ordered = phases.table.sort_values(["max_phase", "admin2_pcode"], ascending=[False, True])
    for row in ordered.to_dict("records"):
        pcode = str(row["admin2_pcode"])
        typer.echo(
            f"{names.get(pcode, pcode)[:24]:<24} {pcode:<7} phase {int(row['max_phase'])}  "
            f"zones {row['zones_phase3plus']}/{row['zones']} at 3+  "
            f"population {int(row['population']):>9,}"
        )
    affected, classified, unclassified = exposure(phases)
    national = results[-1]
    typer.echo(
        f"People in districts with a Phase 3+ zone: {affected:,} of {classified:,} in classified "
        f"districts ({affected / classified:.0%}); exposure, not need. {national.output_id}"
    )
    typer.echo(
        f"Not classified by FEWS NET: {len(phases.unclassified)} districts, {unclassified:,} people"
    )


if __name__ == "__main__":
    app()

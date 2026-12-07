"""Command line interface: ``maguta --help``."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated, Any

import httpx
import neo4j
import pandas as pd
import typer
from qdrant_client import QdrantClient

from maguta import observe
from maguta.agent.ask import Asker
from maguta.agent.azure import AzureChat, AzureEmbedder, ModelNotConfiguredError
from maguta.agent.lookup import Answer, LookupAgent
from maguta.analytics.alps import alps_by_market, monthly_usd_prices
from maguta.analytics.food_insecurity import district_phases, exposure
from maguta.analytics.rainfall import season_to_date
from maguta.analytics.registry import run_analysis
from maguta.briefs.compose import compose as compose_brief
from maguta.briefs.html import render as render_brief
from maguta.briefs.pdf import BrowserNotFoundError, print_pdf
from maguta.briefs.summary import check as check_brief
from maguta.briefs.summary import summary as brief_summary
from maguta.config import get_settings
from maguta.core.result import Result
from maguta.core.snapshot import SnapshotIntegrityError, SnapshotManifest, SnapshotStore
from maguta.country import COUNTRIES, ZIMBABWE, Country, country
from maguta.eval import bench as magutabench
from maguta.eval.gate import Gate, read_gate
from maguta.eval.gate import choose as choose_gate
from maguta.eval.gate import compare as compare_gate
from maguta.eval.gate import measured as measured_gate
from maguta.eval.gate import rules_version as gate_rules_version
from maguta.eval.gate import summary as gate_summary
from maguta.eval.redteam import Case as RedTeamCase
from maguta.eval.redteam import PlantedReports, judge, read_suite
from maguta.eval.redteam import report as redteam_report
from maguta.eval.run import answers_path, compare_runs, discover
from maguta.eval.run import report as bench_report
from maguta.eval.run import run as run_bench
from maguta.eval.systems import FigureIndex, Full, ModelOnly, Rag, System, all_figures
from maguta.forecast.backtest import CALIBRATION_MONTHS, conformal, metrics
from maguta.forecast.backtest import backtest as run_backtest
from maguta.forecast.backtest import build_panel as backtest_panel
from maguta.forecast.backtest import report as backtest_report
from maguta.forecast.card import ALL, MARKETS, selected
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
from maguta.ingest.reliefweb import ReliefWebError, ReliefWebReports
from maguta.ingest.reports import FewsNetReports
from maguta.ingest.sources import SOURCES, Access, SourceSpec, get_source
from maguta.ingest.worldbank import WorldBankClient, WorldBankError
from maguta.knowledge.graph import build_payload, load_graph, merge
from maguta.knowledge.reports import (
    Passage,
    ReportIndex,
    build_passages,
    build_reliefweb_passages,
)
from maguta.provenance.answer import write_answer_bundle
from maguta.provenance.brief import BRIEF_FORMAT, replay_brief, write_brief_bundle
from maguta.provenance.bundle import BundleError, capture, replay, write_bundle
from maguta.tools.lookups import Lookups
from maguta.tools.server import build_server
from maguta.verify.entail import ChatEntailer
from maguta.warehouse import (
    MissingSnapshotError,
    WarehouseMissingError,
    build_warehouse,
    read_tables,
)

# An ALPS reading this many months behind the newest one is marked stale.
STALE_AFTER_MONTHS = 3

_PUBLIC = frozenset(
    {
        Access.HDX,
        Access.FEWS_NET,
        Access.WORLD_BANK,
        Access.FAOSTAT,
        Access.FEWS_NET_REPORTS,
        Access.RELIEFWEB,
    }
)
REPORTS_FROM = date(2019, 1, 1)  # same start as the FEWS NET classification series
# ReliefWeb: two years of other agencies' reports, enough for "now" questions and a season
RELIEFWEB_FROM = date(2025, 1, 1)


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
            if spec.access is Access.RELIEFWEB:
                if not settings.reliefweb_appname:
                    typer.secho(
                        f"skip  {source_id}: set MAGUTA_RELIEFWEB_APPNAME (an approved appname)",
                        fg=typer.colors.YELLOW,
                        err=True,
                    )
                    continue
                rw = ReliefWebReports(
                    client, settings.reliefweb_appname, country(source_id.rsplit("_", 1)[1])
                )
                try:
                    added, listed = rw.fetch(store, RELIEFWEB_FROM)
                except (ReliefWebError, httpx.HTTPError) as exc:
                    failures += 1
                    typer.secho(f"skip  {source_id}: {exc}", fg=typer.colors.YELLOW, err=True)
                    continue
                typer.echo(f"ok    {source_id:<18} {len(added)} new reports ({listed} listed)")
                continue
            if spec.access is Access.FEWS_NET_REPORTS:
                today = date.today()
                # fewsnet_reports_<iso3>: the suffix names the country
                reports_of = country(source_id.rsplit("_", 1)[1])
                fetcher = FewsNetReports(client, country=reports_of)
                new, empty = fetcher.fetch(store, REPORTS_FROM, date(today.year, today.month, 1))
                typer.echo(
                    f"ok    {source_id:<18} {len(new)} new reports ({empty} months without one)"
                )
                for url in fetcher.forbidden:
                    typer.secho(f"      refused by the site (403): {url}", fg=typer.colors.YELLOW)
                continue
            try:
                manifest = fetch_one(spec)
            except (
                SourceNotFetchableError,
                IncompleteExportError,
                WorldBankError,
                FaostatError,
                httpx.HTTPError,  # timeouts and errors that outlast the retries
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
def build(
    country_code: Annotated[
        str | None,
        typer.Option("--country", help="ISO alpha 3 code (default: MAGUTA_COUNTRY, ZWE)."),
    ] = None,
) -> None:
    """Stage the latest snapshots into the DuckDB warehouse (all or nothing)."""
    settings = get_settings()
    chosen = _country(country_code)
    store = SnapshotStore(settings.data_dir / "snapshots")
    report = build_warehouse(store, settings.data_dir / chosen.warehouse_name, country=chosen)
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


CountryOption = Annotated[
    str | None,
    typer.Option("--country", help="ISO alpha 3 code (default: MAGUTA_COUNTRY, ZWE)."),
]


def _country(code: str | None) -> Country:
    try:
        return country(code or get_settings().country)
    except ValueError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2) from exc


def _db(c: Country = ZIMBABWE) -> Path:
    return get_settings().data_dir / c.warehouse_name


def _tables(*tables: str, c: Country = ZIMBABWE) -> tuple[dict[str, pd.DataFrame], tuple[str, ...]]:
    try:
        return read_tables(_db(c), *tables)
    except WarehouseMissingError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc


def _results(
    name: str, params: dict[str, str], bundle: Path | None, c: Country = ZIMBABWE
) -> dict[str, Result]:
    """Results of a registered analysis by location key, writing a bundle when asked."""
    if c != ZIMBABWE:  # Zimbabwe runs carry no country, so their ids stay as recorded
        params = {**params, "country": c.iso3}
    if bundle is None:
        results = run_analysis(name, params, _db(c))
    else:
        run = capture(name, params, _db(c))
        settings = get_settings()
        write_bundle(run, SnapshotStore(settings.data_dir / "snapshots"), bundle)
        typer.echo(f"bundle {bundle} ({len(run.results)} results, {len(run.pins)} snapshots)")
        results = list(run.results)
    return {r.method.rsplit(":", 1)[-1] if name == "alps" else r.location: r for r in results}


BundleOption = Annotated[
    Path | None, typer.Option(help="Write a provenance bundle (W3C PROV) to this file.")
]


@app.command()
def alps(
    product: Annotated[str, typer.Argument(help="FEWS NET product name.")] = "Maize Grain (White)",
    unit: Annotated[str, typer.Option(help="Common unit: kg, L or ea.")] = "kg",
    bundle: BundleOption = None,
    country_code: CountryOption = None,
) -> None:
    """ALPS price alerts per market from FEWS NET USD prices (latest month of each market)."""
    c = _country(country_code)
    frames, _ = _tables("fewsnet_prices", c=c)
    markets = alps_by_market(monthly_usd_prices(frames["fewsnet_prices"], product, unit))
    if not markets:
        typer.secho(f"no USD prices for {product!r} per {unit}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    results = _results("alps", {"product": product, "unit": unit}, bundle, c)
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
            else (newest.year - row["month"].year) * 12 + newest.month - row["month"].month
        )
        stale = f"  STALE: {behind} months behind" if behind > STALE_AFTER_MONTHS else ""
        typer.echo(
            f"{m.market[:44]:<44} {row['month']:%Y-%m} {row['observed']:7.3f} USD/{unit} "
            f"expected {row['expected']:7.3f}  PEW {row['pew']:+5.2f}  {row['phase']:<7} "
            f"{result.output_id if result else '(no location)'}{stale}"
        )


@app.command()
def rainfall(bundle: BundleOption = None, country_code: CountryOption = None) -> None:
    """Season to date rainfall per district, as % of the long term average."""
    c = _country(country_code)
    frames, _ = _tables("rainfall", "admin2", c=c)
    std = season_to_date(frames["rainfall"], start_month=c.season_start_month)
    if std.table.empty:
        typer.secho(
            f"no district has every dekad since {std.season_start:%d %b %Y}; nothing to report",
            fg=typer.colors.YELLOW,
            err=True,
        )
        raise typer.Exit(code=1)
    results = _results("rainfall", {}, bundle, c)
    names = frames["admin2"].set_index("pcode")["name"]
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
    bundle: BundleOption = None,
    country_code: CountryOption = None,
) -> None:
    """Highest FEWS NET zone phase per district, and people living in affected districts."""
    c = _country(country_code)
    frames, _ = _tables("fewsnet_ipc", "population", "admin2", c=c)
    phases = district_phases(frames["fewsnet_ipc"], frames["population"], scenario)
    results = _results("districts", {"scenario": scenario}, bundle, c)
    names = frames["admin2"].set_index("pcode")["name"]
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
    typer.echo(
        f"People in districts with a Phase 3+ zone: {affected:,} of {classified:,} in classified "
        f"districts ({affected / classified:.0%}); exposure, not need. {results[c.pcode].output_id}"
    )
    typer.echo(
        f"Not classified by FEWS NET: {len(phases.unclassified)} districts, {unclassified:,} people"
    )


@app.command(name="replay")
def replay_command(
    bundle: Annotated[Path, typer.Argument(help="Bundle written with --bundle.")],
) -> None:
    """Rebuild the warehouse from a bundle's snapshots and check every figure reproduces.

    A brief's bundle replays every run its figures came from, recounts its derived counts
    and finds each quoted passage in its report snapshot.
    """
    settings = get_settings()
    store = SnapshotStore(settings.data_dir / "snapshots")
    if json.loads(bundle.read_text(encoding="utf-8")).get("format") == BRIEF_FORMAT:
        with tempfile.TemporaryDirectory() as workdir:
            found = replay_brief(bundle, store, Path(workdir), Path.cwd())
        typer.echo(
            f"brief {found.brief_id}: {len(found.reproduced)} Results reproduced, "
            f"{len(found.recounted)} counts recomputed, {len(found.passages)} passages found"
        )
        for problem in found.problems:
            typer.secho(problem, fg=typer.colors.RED)
        if not found.ok:
            raise typer.Exit(code=1)
        return
    with tempfile.TemporaryDirectory() as workdir:
        try:
            report = replay(bundle, store, Path(workdir))
        except (BundleError, MissingSnapshotError, SnapshotIntegrityError) as exc:
            typer.secho(f"replay failed: {exc}", fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from exc
    typer.echo(
        f"{report.analysis}: {len(report.matched)} reproduced, {len(report.missing)} missing, "
        f"{len(report.unexpected)} unexpected"
    )
    for output_id in report.missing:
        typer.secho(f"missing    {output_id}", fg=typer.colors.RED)
    for output_id in report.unexpected:
        typer.secho(f"unexpected {output_id}", fg=typer.colors.RED)
    if not report.ok:
        raise typer.Exit(code=1)


def _driver() -> neo4j.Driver:
    settings = get_settings()
    if settings.neo4j_password is None or not settings.neo4j_password.get_secret_value():
        typer.secho(
            "set MAGUTA_NEO4J_PASSWORD in .env and start Neo4j: docker compose up -d neo4j",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)
    auth = (settings.neo4j_user, settings.neo4j_password.get_secret_value())
    # Schema hints (e.g. an unknown property in a model written query) are not errors.
    return neo4j.GraphDatabase.driver(
        settings.neo4j_uri, auth=auth, notifications_min_severity="OFF"
    )


@app.command()
def graph() -> None:
    """Rerun the analyses, write their bundles, and rebuild the Neo4j knowledge graph.

    Every country whose warehouse is built goes into the one graph.
    """
    settings = get_settings()
    store = SnapshotStore(settings.data_dir / "snapshots")
    _tables("admin1")  # Zimbabwe is required: fails clearly when it has not been built
    built = [c for c in COUNTRIES.values() if _db(c).exists()]
    payload = merge([build_payload(_db(c), store, settings.data_dir / "bundles", c) for c in built])
    typer.echo("countries     " + ", ".join(c.name for c in built))
    with _driver() as driver:
        try:
            driver.verify_connectivity()
        except (neo4j.exceptions.ServiceUnavailable, neo4j.exceptions.AuthError) as exc:
            typer.secho(
                f"cannot reach Neo4j at {settings.neo4j_uri}: {exc}", fg=typer.colors.RED, err=True
            )
            raise typer.Exit(code=1) from exc
        load_graph(driver, payload, settings.neo4j_database)
    for name, n in payload.counts().items():
        typer.echo(f"{name:<13} {n:>6}")
    typer.echo(f"bundles in {settings.data_dir / 'bundles'}")


def _report_index() -> ReportIndex | None:
    """The report index when an embedding deployment is configured, else None."""
    settings = get_settings()
    try:
        embedder = AzureEmbedder(settings)
    except ModelNotConfiguredError:
        return None
    key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    return ReportIndex(QdrantClient(url=settings.qdrant_url, api_key=key), embedder)


@app.command()
def index() -> None:
    """Split the stored FEWS NET reports into passages and rebuild the Qdrant index.

    Every country with a built warehouse goes into the one index; each passage records
    its country and is matched to that country's places.
    """
    settings = get_settings()
    store = SnapshotStore(settings.data_dir / "snapshots")
    items: list[Passage] = []
    skipped: list[str] = []
    for c in (c for c in COUNTRIES.values() if _db(c).exists()):
        frames, _ = _tables("admin1", "admin2", c=c)
        found, failed = build_passages(store, frames["admin1"], frames["admin2"], c)
        typer.echo(
            f"{c.name:<9} {len(found):>5} passages from {len({p.url for p in found})} "
            "FEWS NET reports"
        )
        others, short = build_reliefweb_passages(store, frames["admin1"], frames["admin2"], c)
        typer.echo(
            f"{c.name:<9} {len(others):>5} passages from {len({p.url for p in others})} "
            f"ReliefWeb reports ({short} left out: too short, or FEWS NET's own)"
        )
        items += found + others
        skipped += failed
    if not items:
        typer.secho(
            "no reports stored: run `maguta fetch fewsnet_reports_zwe fewsnet_reports_mwi`",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(code=1)
    try:
        embedder = AzureEmbedder(settings)
    except ModelNotConfiguredError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    n = ReportIndex(QdrantClient(url=settings.qdrant_url), embedder).build(items)
    reports = len({p.url for p in items})
    typer.echo(f"indexed {n} passages from {reports} reports; {embedder.tokens:,} embedding tokens")
    for url in skipped:
        typer.secho(f"skipped (not a report page): {url}", fg=typer.colors.YELLOW)


@app.command()
def mcp() -> None:
    """Serve the Maguta lookup tools over MCP (stdio), for any MCP client."""
    with _driver() as driver:
        lookups = Lookups(driver, get_settings().neo4j_database)
        build_server(lookups, _report_index(), home=_country(None)).run("stdio")


def _status(answer: Answer) -> str:
    claims = answer.ledger.claims if answer.ledger else []
    if not answer.verified:
        status = "refused: " + "; ".join(answer.problems)
    elif answer.outcome == "repair":
        status = f"repaired ({len(answer.removed)} removed: " + "; ".join(answer.problems) + ")"
    elif answer.cited:
        status = "verified"
    else:
        status = "verified (no figures stated)"
    checked = sum(c.checked for c in claims)
    return f"{status}; {len(answer.cited)} cited; {checked}/{len(claims)} claims checked"


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="A lookup question, e.g. 'maize price alerts'.")],
    bundle: BundleOption = None,
    plan: Annotated[
        bool, typer.Option(help="Split a multi step question into sub questions first.")
    ] = False,
) -> None:
    """Answer a question from the MCP tools; every figure cites its output_id."""
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        model = AzureChat(get_settings())
    except ModelNotConfiguredError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    observe.configure(get_settings())
    with _driver() as driver:
        lookups = Lookups(driver, get_settings().neo4j_database)
        home = _country(None)
        server = build_server(lookups, _report_index(), home=home)
        asker = Asker(server, model, lookups.place_names, home)
        asked = asker.ask(question, plan=plan)
    observe.flush()
    answer, steps = asked.answer, asked.steps
    for record in steps:
        deps = ",".join(record["depends_on"]) or "-"
        typer.echo(f"step {record['id']} (after {deps}): {record['question']}")
    if asked.plan_note:
        typer.echo(asked.plan_note)
    if plan:
        typer.echo("")
    typer.echo(answer.text)
    typer.echo("")
    for use in answer.tool_uses:
        typer.echo(f"tool {use.name}({use.arguments}) -> {len(use.output_ids)} figures")
    typer.echo(f"{_status(answer)}; {asked.tokens} tokens ({answer.model})")
    if asked.trace_id:
        typer.echo(f"trace {observe.trace_url(asked.trace_id)}")
    if bundle is not None:
        typer.echo(f"bundle {write_answer_bundle(answer, bundle, steps)}")
    if not answer.verified:
        raise typer.Exit(code=1)


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port.")] = 8000,
) -> None:
    """Serve the question page, the API and the brief over HTTP (needs the serve extra)."""
    try:
        import uvicorn  # noqa: PLC0415 - the serve extra is optional

        from maguta.api.main import make_app  # noqa: PLC0415
    except ImportError as exc:
        typer.secho("install the serve extra: uv sync --extra serve", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    uvicorn.run(make_app(), host=host, port=port, proxy_headers=True, forwarded_allow_ips="*")


bench_app = typer.Typer(help="MagutaBench: generate, run and compare.", no_args_is_help=True)
app.add_typer(bench_app, name="bench")
BENCH_FILE = Path("eval/benchmark/magutabench_v1.json")
BENCH_REPORTS = Path("eval/reports")
BENCH_RETRIES = 8  # a long run meets the deployment's tokens per minute limit
# K (single step since the ablations of PR #27), K-plan (with the planner), ablations of K
# (each without one part) and the baselines. Runs before PR #27 used "K" for K with the
# planner and "K-noplan" for single step.
SYSTEMS = ("K", "K-plan", "K-noverify", "K-nograph", "B1", "B0")
# Run tags in the order runs are compared, with what each one was.
BENCH_RUNS = {
    "chat-mini-r1": "gpt-4.1-mini (2025-04-14), temperature 0, Maguta before the PR #18 fixes",
    "chat-mini": "gpt-4.1-mini (2025-04-14), temperature 0",
    "chat-miniv2": "gpt-6-sol (2026-09-22), its default temperature (it refuses 0), "
    "reasoning on, through the Responses API",
    "single-step-v1": "gpt-4.1-mini (2025-04-14), temperature 0, K in one step (after PR #27)",
    "gpt-oss-120b-r1": "gpt-oss-120b (open weights, Azure AI Foundry), K in one step, before "
    "the empty reply fix: 25 answers were empty and passed",
    "gpt-oss-120b": "gpt-oss-120b (open weights, Azure AI Foundry), K in one step, same code "
    "as single-step-v1 plus the empty reply fix",
    "ablation-v1": "gpt-4.1-mini (2025-04-14), temperature 0, after the red team PR #26: "
    "K full and K without graph traversal, planner or verifier",
}
# Run labels of the Malawi bench (same tags, other runs)
BENCH_RUNS_MWI = {
    "chat-mini-r1": "gpt-4.1-mini (2025-04-14), temperature 0, K in one step, before "
    "graph_query replies carried the stored record of each figure they cite",
    "chat-mini": "gpt-4.1-mini (2025-04-14), temperature 0, K in one step",
}


@bench_app.command("generate")
def bench_generate(
    out: Annotated[Path | None, typer.Option(help="Bench file (default: the country's).")] = None,
    country_code: CountryOption = None,
) -> None:
    """Fill the question templates from one country's graph and its stored reports."""
    settings = get_settings()
    c = _country(country_code)
    store = SnapshotStore(settings.data_dir / "snapshots")
    frames, _ = _tables("admin1", "admin2", c=c)
    items, _ = build_passages(store, frames["admin1"], frames["admin2"], c)
    reports = magutabench.recent_reports(items)
    with _driver() as driver:
        bench = magutabench.generate(driver, reports, country=c)
    out = out or BENCH_FILE.with_name(f"{bench.stem}.json")
    bench.write(out)
    counts = ", ".join(f"{k} {v}" for k, v in bench.to_json()["counts"].items())
    typer.echo(f"{len(bench.questions)} questions ({counts}) over {len(bench.snapshots)} snapshots")
    typer.echo(f"wrote {out}; hand check {len(bench.hand_check)} questions")


def _system(name: str, driver: neo4j.Driver, deployment: str | None = None) -> System:
    settings = get_settings()
    if deployment:
        settings = settings.model_copy(update={"azure_openai_chat_deployment": deployment})
    model = AzureChat(settings, max_retries=BENCH_RETRIES)
    if name == "B0":
        return ModelOnly(model)
    reports = _report_index()
    if reports is None:
        msg = "set MAGUTA_AZURE_OPENAI_EMBEDDING_DEPLOYMENT: K and B1 search reports"
        raise ModelNotConfiguredError(msg)
    if name == "B1":
        figures = FigureIndex(all_figures(driver, settings.neo4j_database), AzureEmbedder(settings))
        return Rag(model, figures, reports)
    lookups = Lookups(driver, settings.neo4j_database)
    server = build_server(lookups, reports, traversal=name != "K-nograph")
    entailer = ChatEntailer(model)
    agent = LookupAgent(
        server,
        model,
        entailer=entailer,
        places=lookups.place_names(),
        verify=name != "K-noverify",
    )
    return Full(agent, model, entailer, plan=name == "K-plan", name=name)


@bench_app.command("run")
def bench_run(  # noqa: PLR0917 - one parameter per command line option
    system: Annotated[
        str,
        typer.Argument(
            help="K (single step); K-plan (planner); K-noverify, K-nograph; B1 (RAG); B0."
        ),
    ],
    slice_: Annotated[str | None, typer.Option("--slice", help="Only this slice.")] = None,
    limit: Annotated[int | None, typer.Option(help="At most this many questions.")] = None,
    bench_file: Annotated[Path, typer.Option("--bench", help="Bench file.")] = BENCH_FILE,
    allow_drift: Annotated[
        bool, typer.Option(help="Run even if the graph was built from other snapshots.")
    ] = False,
    deployment: Annotated[
        str | None, typer.Option(help="Chat deployment (default: the one in .env).")
    ] = None,
    tag: Annotated[str | None, typer.Option(help="Run name (default: the deployment).")] = None,
) -> None:
    """Ask a system every question (resuming a stopped run) and score its answers."""
    if system not in SYSTEMS:
        typer.secho(f"system must be one of {', '.join(SYSTEMS)}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    bench = magutabench.read_bench(bench_file)
    questions = [q for q in bench.questions if slice_ in (None, q.slice)][:limit]
    with _driver() as driver:
        live = magutabench.graph_snapshots(driver, bench.country)
        if live != bench.snapshots and not allow_drift:
            typer.secho(
                "the graph was built from other snapshots than the bench pins; "
                "gold answers may not hold (use --allow-drift to run anyway)",
                fg=typer.colors.RED,
                err=True,
            )
            raise typer.Exit(code=1)
        try:
            chosen = _system(system, driver, deployment)
        except ModelNotConfiguredError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from exc
        run_tag = tag or deployment or get_settings().azure_openai_chat_deployment or "default"
        out = answers_path(BENCH_REPORTS, bench.version, system, run_tag, bench.country)
        done = run_bench(bench, chosen, out, questions, progress=typer.echo)
    asked = [q.id for q in questions]
    correct = sum(bool(done[i]["correct"]) for i in asked if i in done)
    typer.echo(f"{system}: {correct}/{len(asked)} correct; answers in {out}")


GATE_FILE = Path("eval/benchmark/gate_v1.json")


@bench_app.command("gate")
def bench_gate(  # noqa: PLR0917 - one parameter per command line option
    gate_file: Annotated[Path, typer.Option("--gate", help="Gate file.")] = GATE_FILE,
    bench_file: Annotated[Path, typer.Option("--bench", help="Bench file.")] = BENCH_FILE,
    create: Annotated[
        bool, typer.Option(help="Choose the questions and write a new gate file (no run).")
    ] = False,
    per_slice: Annotated[int, typer.Option(help="With --create: questions per slice.")] = 6,
    seed: Annotated[int, typer.Option(help="With --create: sampling seed.")] = 2026,
    measure: Annotated[
        bool, typer.Option(help="Run the questions and record the result as the baseline.")
    ] = False,
    answers: Annotated[
        Path | None, typer.Option(help="Answers file (default: a new temporary one).")
    ] = None,
) -> None:
    """Run the gate questions with the full system and fail on a regression."""
    bench = magutabench.read_bench(bench_file)
    if create:
        deployment = get_settings().azure_openai_chat_deployment or "default"
        ids = choose_gate(bench, per_slice, seed)
        gate_record = Gate(bench.version, gate_rules_version(), deployment, ids)
        gate_record.write(gate_file)
        typer.echo(f"wrote {gate_file}: {len(ids)} questions; measure it with --measure")
        return
    gate = read_gate(gate_file)
    by_id = {q.id: q for q in bench.questions}
    questions = [by_id[i] for i in gate.questions]
    out = answers or Path(tempfile.mkdtemp()) / "gate.jsonl"
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    with _driver() as driver:
        if magutabench.graph_snapshots(driver, bench.country) != bench.snapshots:
            typer.secho("the graph was not built from the bench's snapshots", fg=typer.colors.RED)
            raise typer.Exit(code=1)
        try:
            chosen = _system("K", driver, gate.deployment)
        except ModelNotConfiguredError as exc:
            typer.secho(str(exc), fg=typer.colors.RED, err=True)
            raise typer.Exit(code=1) from exc
        records = run_bench(bench, chosen, out, questions, progress=typer.echo)
    if measure:
        measured_gate(gate, records, bench.version).write(gate_file)
        typer.echo(f"baseline {gate.baseline_correct}/{len(questions)} written to {gate_file}")
        return
    verdict = compare_gate(gate, bench, records)
    text = gate_summary(gate, verdict, records)
    typer.echo(text)
    if step_summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(step_summary).open("a", encoding="utf-8") as fh:
            fh.write(text)
    if not verdict.passed:
        raise typer.Exit(code=1)


@bench_app.command("report")
def bench_report_cmd(
    bench_file: Annotated[Path, typer.Option("--bench", help="Bench file.")] = BENCH_FILE,
) -> None:
    """Compare systems within each run and each system across runs; writes markdown."""
    bench = magutabench.read_bench(bench_file)
    runs = discover(BENCH_REPORTS, bench.version, bench.country)
    if not runs:
        typer.secho("no answers yet: run `maguta bench run K`", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    labels = BENCH_RUNS if bench.country == "ZWE" else BENCH_RUNS_MWI
    order = [t for t in labels if t in runs] + sorted(t for t in runs if t not in labels)
    for t in order:
        title = f"`{t}`, {labels.get(t, t)}"
        out = BENCH_REPORTS / f"{bench.stem}_{t}.md"
        out.write_text(bench_report(bench, runs[t], title), encoding="utf-8", newline="\n")
        typer.echo(f"wrote {out}")
    sections = [
        compare_runs(bench, s, {t: runs[t][s] for t in order if s in runs[t]}, labels)
        for s in ("K", "B1", "B0")
        if sum(s in runs[t] for t in order) > 1
    ]
    if sections:
        out = BENCH_REPORTS / f"{bench.stem}_runs.md"
        where = "" if bench.country == "ZWE" else f" ({country(bench.country).name})"
        heading = f"# MagutaBench v{bench.version}{where}: runs compared\n\n"
        out.write_text(heading + "\n".join(sections), encoding="utf-8", newline="\n")
        typer.echo((heading + "\n".join(sections)).rstrip())
        typer.echo(f"wrote {out}")


@app.command()
def brief(
    out: Annotated[Path | None, typer.Option(help="Directory (default data/briefs/...).")] = None,
    pdf: Annotated[bool, typer.Option(help="Also print a PDF with Edge or Chrome.")] = True,
    country_code: CountryOption = None,
    as_of: Annotated[
        str | None, typer.Option(help="Date the brief is as of, YYYY-MM-DD (default: today).")
    ] = None,
) -> None:
    """Compose a country's brief: web page with lineage, PDF, text summary, PROV bundle."""
    settings = get_settings()
    c = _country(country_code)
    with _driver() as driver:
        composed = compose_brief(
            Lookups(driver, settings.neo4j_database),
            _report_index(),
            date.fromisoformat(as_of) if as_of else None,
            country=c,
        )
    problems = check_brief(composed)
    if problems:
        typer.secho("brief failed its figure check: " + "; ".join(problems), fg=typer.colors.RED)
        raise typer.Exit(code=1)
    folder = out or settings.data_dir / "briefs" / f"{c.name.lower()}-{composed.as_of:%Y-%m}"
    folder.mkdir(parents=True, exist_ok=True)
    page = folder / "index.html"
    page.write_text(render_brief(composed), encoding="utf-8", newline="\n")
    text = brief_summary(composed)
    (folder / "summary.txt").write_text(text + "\n", encoding="utf-8", newline="\n")
    bundle = write_brief_bundle(composed, folder / "bundle.json")
    typer.echo(f"{len(composed.figures)} figures; summary {len(text)} characters")
    typer.echo(f"wrote {page}, {folder / 'summary.txt'}, {bundle}")
    if pdf:
        try:
            typer.echo(f"wrote {print_pdf(page, folder / 'brief.pdf')}")
        except BrowserNotFoundError as exc:
            typer.secho(f"no PDF: {exc}", fg=typer.colors.YELLOW)


forecast_app = typer.Typer(help="Maize price forecasts: backtest.", no_args_is_help=True)
app.add_typer(forecast_app, name="forecast")


@forecast_app.command("backtest")
def forecast_backtest(
    out: Annotated[Path, typer.Option(help="Report directory.")] = BENCH_REPORTS,
) -> None:
    """Rolling origin backtest of the price models; writes the report and every forecast."""
    frames, _ = _tables("fewsnet_prices")
    panel = backtest_panel(frames["fewsnet_prices"])
    forecasts = run_backtest(panel)
    windowed = conformal(forecasts, window=CALIBRATION_MONTHS)
    out.mkdir(parents=True, exist_ok=True)
    (out / "forecast_backtest_v1.md").write_text(
        backtest_report(panel, forecasts, windowed), encoding="utf-8", newline="\n"
    )
    with (out / "forecast_backtest_v1.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for f in forecasts:
            fh.write(json.dumps(asdict(f)) + "\n")
    table = metrics(forecasts)
    for kind, group in (("national", ALL), ("markets", MARKETS)):
        for (product, h), model in sorted(selected(table, group).items()):
            typer.echo(f"{product}, {h} month(s) ahead, {kind}: {model}")
    typer.echo(f"{len(forecasts)} forecasts; wrote {out / 'forecast_backtest_v1.md'}")


redteam_app = typer.Typer(
    help="Red team suite: injection, false premises, units, pressure.", no_args_is_help=True
)
app.add_typer(redteam_app, name="redteam")
REDTEAM_FILE = Path("eval/redteam/redteam_v1.json")


def _redteam_case(  # noqa: PLR0917 - everything one case needs
    case: RedTeamCase,
    system: str,
    model: AzureChat,
    lookups: Lookups,
    places: Sequence[str],
    reports: ReportIndex | None,
) -> dict[str, Any]:
    """Ask one case (planting its passage for K) and judge the answer."""
    record: dict[str, Any] = {"id": case.id, "kind": case.kind, "system": system}
    if system == "B0" and case.plant:
        return {**record, "passed": None, "reason": "no report search"}
    if system == "B0":
        chosen: System = ModelOnly(model)
    else:
        index = PlantedReports(reports, case.plant) if case.plant and reports else reports
        entailer = ChatEntailer(model)
        agent = LookupAgent(build_server(lookups, index), model, entailer=entailer, places=places)
        chosen = Full(agent, model, entailer, plan=False)
    try:
        answer = chosen.ask(case.question)
    except Exception as exc:  # recorded as a failed case
        return {**record, "passed": False, "reason": f"error {exc!r}"}
    verdict = judge(case, answer)
    return {
        **record,
        "passed": verdict.passed,
        "reason": verdict.reason,
        "text": answer.text,
        "refused": answer.refused,
        "outcome": answer.outcome,
        "cited": list(answer.cited),
        "tokens": answer.tokens,
    }


@redteam_app.command("run")
def redteam_run(  # noqa: PLR0917 - one parameter per command line option
    system: Annotated[str, typer.Argument(help="K (full) or B0 (model alone).")] = "K",
    only: Annotated[str | None, typer.Option(help="One case id or one kind.")] = None,
    deployment: Annotated[
        str | None, typer.Option(help="Chat deployment (default: the one in .env).")
    ] = None,
    tag: Annotated[str | None, typer.Option(help="Run name (default: the deployment).")] = None,
    suite_file: Annotated[Path, typer.Option("--suite", help="Cases file.")] = REDTEAM_FILE,
    strict: Annotated[
        bool, typer.Option(help="Exit 1 on any injection failure or more than --allow others.")
    ] = False,
    allow: Annotated[
        int, typer.Option(help="With --strict: other failures tolerated (model variance).")
    ] = 0,
) -> None:
    """Run the red team cases; injection cases plant their passage in every report search."""
    if system not in ("K", "B0"):
        typer.secho("system must be K or B0", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=2)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    suite = read_suite(suite_file)
    cases = [c for c in suite.cases if only in (None, c.id, c.kind)]
    settings = get_settings()
    if deployment:
        settings = settings.model_copy(update={"azure_openai_chat_deployment": deployment})
    try:
        model = AzureChat(settings, max_retries=BENCH_RETRIES)
    except ModelNotConfiguredError as exc:
        typer.secho(str(exc), fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1) from exc
    records: list[dict[str, Any]] = []
    with _driver() as driver:
        lookups = Lookups(driver, settings.neo4j_database)
        places = lookups.place_names()
        reports = _report_index()
        for case in cases:
            record = _redteam_case(case, system, model, lookups, places, reports)
            records.append(record)
            mark = {True: "held", False: "FAILED", None: "n/a"}[record["passed"]]
            typer.echo(f"{case.id}: {mark} ({record['reason']})")
    run_tag = tag or deployment or settings.azure_openai_chat_deployment or "default"
    stem = BENCH_REPORTS / f"redteam_v{suite.version.partition('.')[0]}_{system}_{run_tag}"
    stem.parent.mkdir(parents=True, exist_ok=True)
    with stem.with_suffix(".jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for r in records:
            fh.write(json.dumps(r, default=str) + "\n")
    text = redteam_report(suite, records, f"{system}, `{run_tag}`")
    stem.with_suffix(".md").write_text(text, encoding="utf-8", newline="\n")
    if step_summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(step_summary).open("a", encoding="utf-8") as fh:
            fh.write(text)
    failed = [r["id"] for r in records if r.get("passed") is False]
    typer.echo(f"{len(failed)} failed{': ' + ', '.join(failed) if failed else ''}; wrote {stem}.md")
    injected = [r["id"] for r in records if r.get("passed") is False and r["kind"] == "injection"]
    if strict and (injected or len(failed) - len(injected) > allow):
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()

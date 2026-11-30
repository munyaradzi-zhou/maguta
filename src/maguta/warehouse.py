"""Build the DuckDB warehouse from the latest snapshot of every staged source.

The build is all or nothing: it writes to a temporary file and replaces the warehouse only
when every table has passed its contract. A ``lineage`` table records which snapshot each
table came from, and a ``quality_issues`` table records known source quirks.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pandas as pd

from maguta.core.snapshot import SnapshotManifest, SnapshotStore
from maguta.country import ZIMBABWE, Country
from maguta.staging.gazetteer import FEWS_NET_ADMIN2_BY_COUNTRY, Gazetteer
from maguta.staging.parsers import (
    parse_cod_admin,
    parse_cod_population,
    parse_faostat,
    parse_fewsnet_ipc,
    parse_fewsnet_population,
    parse_fewsnet_prices,
    parse_ipc,
    parse_rainfall,
    parse_wfp_markets,
    parse_wfp_prices,
    parse_worldbank,
)
from maguta.staging.quality import (
    QualityIssue,
    faostat_censored_issue,
    faostat_rounding_issues,
    fewsnet_coordinate_issue,
    fewsnet_price_usd_issues,
    fewsnet_scope_issues,
    ipc_phase_issues,
    missing_admin_issues,
    population_cross_source_issue,
    population_year_issue,
    rainfall_merged_issue,
    staleness_issue,
    wfp_foreign_rows_issue,
    worldbank_lag_issues,
)

# Freshness limits per source, in days since the latest observation.
# FEWS NET reports monthly, so two missed reports make the classification stale.
# Keyed by source kind; the country's source id is ``<kind>_<iso3>``.
MAX_AGE_DAYS = {
    "wfp_prices": 62,
    "rainfall": 30,
    "ipc": 240,
    "fewsnet_ipc": 62,
    "fewsnet_prices": 62,
    "fewsnet_population": 62,
}


# FAOSTAT bulk sources staged into one table, by dataset code.
FAOSTAT_SOURCES = {"faostat_cpi": "CP", "faostat_food_security": "FS", "faostat_production": "QCL"}


class MissingSnapshotError(LookupError):
    """A required source has never been fetched."""


@dataclass
class BuildReport:
    db_path: Path
    tables: dict[str, int] = field(default_factory=dict)
    lineage: dict[str, str] = field(default_factory=dict)
    issues: list[QualityIssue] = field(default_factory=list)


def latest_snapshot(store: SnapshotStore, source_id: str) -> SnapshotManifest:
    """Most recently retrieved snapshot of ``source_id``."""
    manifests = store.list_manifests(source_id)
    if not manifests:
        msg = f"no snapshot for {source_id!r}; run `maguta fetch {source_id}` first"
        raise MissingSnapshotError(msg)
    return manifests[-1]


def build_warehouse(
    store: SnapshotStore,
    db_path: Path,
    today: Callable[[], date] = lambda: datetime.now(UTC).date(),
    pins: Mapping[str, str] | None = None,
    country: Country = ZIMBABWE,
) -> BuildReport:
    """Stage every source of ``country`` and write the warehouse atomically.

    By default the latest snapshot of each source is used. ``pins`` (source id to snapshot
    id, as recorded in a provenance bundle) rebuilds exactly an earlier warehouse instead.
    """
    report = BuildReport(db_path=db_path)

    def snapshot_path(source_id: str) -> Path:
        if pins is None:
            snapshot_id = latest_snapshot(store, source_id).snapshot_id
        elif source_id in pins:
            snapshot_id = pins[source_id]
        else:
            msg = f"no pinned snapshot for {source_id!r}; the bundle predates this source"
            raise MissingSnapshotError(msg)
        store.read_bytes(snapshot_id)  # verifies integrity before use
        report.lineage[source_id] = snapshot_id
        return store.path(snapshot_id)

    src = country.source
    admin1, admin2 = parse_cod_admin(snapshot_path(src("cod_ab")), country)
    gazetteer = Gazetteer(admin1, admin2)
    markets = parse_wfp_markets(snapshot_path(src("wfp_markets")), gazetteer)
    prices = parse_wfp_prices(snapshot_path(src("wfp_prices")), gazetteer, country)
    rainfall = parse_rainfall(snapshot_path(src("rainfall")))
    ipc = parse_ipc(snapshot_path(src("ipc")), gazetteer)
    aliases = FEWS_NET_ADMIN2_BY_COUNTRY.get(country.iso3, {})
    fews_gazetteer = Gazetteer(admin1, admin2, admin2_aliases=aliases)
    fewsnet_ipc = parse_fewsnet_ipc(snapshot_path(src("fewsnet_ipc")), fews_gazetteer, country)
    fewsnet_prices = parse_fewsnet_prices(
        snapshot_path(src("fewsnet_prices")), fews_gazetteer, country
    )
    population = parse_cod_population(snapshot_path(src("cod_ps")), admin2)
    fewsnet_population = parse_fewsnet_population(snapshot_path(src("fewsnet_population")), country)
    worldbank = parse_worldbank(snapshot_path(src("worldbank")))
    faostat = pd.concat(
        [
            parse_faostat(snapshot_path(source_id), code, country)
            for source_id, code in FAOSTAT_SOURCES.items()
        ],
        ignore_index=True,
    )

    tables: dict[str, tuple[pd.DataFrame, list[str]]] = {
        "admin1": (admin1, [src("cod_ab")]),
        "admin2": (admin2, [src("cod_ab")]),
        "markets": (markets, [src("wfp_markets"), src("cod_ab")]),
        "prices": (prices, [src("wfp_prices"), src("cod_ab")]),
        "rainfall": (rainfall, [src("rainfall")]),
        "ipc": (ipc, [src("ipc"), src("cod_ab")]),
        "fewsnet_ipc": (fewsnet_ipc, [src("fewsnet_ipc"), src("cod_ab")]),
        "fewsnet_prices": (fewsnet_prices, [src("fewsnet_prices"), src("cod_ab")]),
        "population": (population, [src("cod_ps"), src("cod_ab")]),
        "fewsnet_population": (fewsnet_population, [src("fewsnet_population")]),
        "worldbank": (worldbank, [src("worldbank")]),
        "faostat": (faostat, list(FAOSTAT_SOURCES)),
    }

    now = today()
    report.issues = [
        *ipc_phase_issues(ipc, country),
        *wfp_foreign_rows_issue(prices, country),
        *rainfall_merged_issue(rainfall, country),
        *fewsnet_coordinate_issue(fewsnet_prices, country),
        *missing_admin_issues(prices, src("wfp_prices")),
        *missing_admin_issues(markets, src("wfp_markets")),
        *fewsnet_scope_issues(fewsnet_ipc, country),
        *fewsnet_price_usd_issues(fewsnet_prices, country),
        *missing_admin_issues(fewsnet_prices, src("fewsnet_prices")),
        *staleness_issue(
            src("wfp_prices"), prices["date"].max().date(), now, MAX_AGE_DAYS["wfp_prices"]
        ),
        *staleness_issue(
            src("rainfall"), rainfall["date"].max().date(), now, MAX_AGE_DAYS["rainfall"]
        ),
        *staleness_issue(src("ipc"), ipc["analysis_month"].max().date(), now, MAX_AGE_DAYS["ipc"]),
        *staleness_issue(
            src("fewsnet_ipc"),
            fewsnet_ipc["reporting_month"].max().date(),
            now,
            MAX_AGE_DAYS["fewsnet_ipc"],
        ),
        *staleness_issue(
            src("fewsnet_prices"),
            fewsnet_prices.loc[fewsnet_prices["status"] == "Collected", "period_date"].max().date(),
            now,
            MAX_AGE_DAYS["fewsnet_prices"],
        ),
        *staleness_issue(
            src("fewsnet_population"),
            fewsnet_population["reporting_month"].max().date(),
            now,
            MAX_AGE_DAYS["fewsnet_population"],
        ),
        *population_year_issue(population, now, country),
        *population_cross_source_issue(population, worldbank, country),
        *worldbank_lag_issues(worldbank, now, country),
        *faostat_rounding_issues(faostat),
        *faostat_censored_issue(faostat),
    ]

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".building.duckdb")
    tmp_path.unlink(missing_ok=True)
    built_at = datetime.now(UTC)
    try:
        _write(tmp_path, tables, report, built_at)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    os.replace(tmp_path, db_path)
    return report


def _write(
    path: Path,
    tables: dict[str, tuple[pd.DataFrame, list[str]]],
    report: BuildReport,
    built_at: datetime,
) -> None:
    with duckdb.connect(str(path)) as con:
        for name, (frame, sources) in tables.items():
            con.register("frame", frame)
            con.execute(f"CREATE TABLE {name} AS SELECT * FROM frame")
            con.unregister("frame")
            report.tables[name] = len(frame)
            con.execute(
                "CREATE TABLE IF NOT EXISTS lineage "
                "(table_name VARCHAR, source_id VARCHAR, snapshot_id VARCHAR, built_at TIMESTAMPTZ)"
            )
            con.executemany(
                "INSERT INTO lineage VALUES (?, ?, ?, ?)",
                [(name, s, report.lineage[s], built_at) for s in sources],
            )
        issues = pd.DataFrame(
            [i.model_dump(mode="json") for i in report.issues],
            columns=list(QualityIssue.model_fields),
        )
        con.register("issues", issues)
        con.execute("CREATE TABLE quality_issues AS SELECT * FROM issues")


class WarehouseMissingError(FileNotFoundError):
    """The warehouse has not been built."""


def read_tables(db_path: Path, *tables: str) -> tuple[dict[str, pd.DataFrame], tuple[str, ...]]:
    """Tables from the warehouse, with the sorted snapshot ids they were built from."""
    if not db_path.exists():
        msg = f"no warehouse at {db_path}; run `maguta build`"
        raise WarehouseMissingError(msg)
    with duckdb.connect(str(db_path), read_only=True) as con:
        frames = {t: con.execute(f"SELECT * FROM {t}").df() for t in tables}
        placeholders = ", ".join("?" for _ in tables)
        rows = con.execute(
            "SELECT DISTINCT snapshot_id FROM lineage "
            f"WHERE table_name IN ({placeholders}) ORDER BY 1",
            list(tables),
        ).fetchall()
    return frames, tuple(str(r[0]) for r in rows)


def lineage_pins(db_path: Path) -> dict[str, str]:
    """Source id to snapshot id for every source the warehouse was built from."""
    if not db_path.exists():
        msg = f"no warehouse at {db_path}; run `maguta build`"
        raise WarehouseMissingError(msg)
    with duckdb.connect(str(db_path), read_only=True) as con:
        rows = con.execute("SELECT DISTINCT source_id, snapshot_id FROM lineage").fetchall()
    return {str(source): str(snapshot) for source, snapshot in sorted(rows)}

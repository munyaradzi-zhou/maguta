"""The Maguta knowledge graph: places, markets, figures and where each figure came from.

The graph is derived, never edited: ``maguta graph`` reruns the registered analyses,
writes a provenance bundle for each run, and rebuilds the whole graph from those runs and
the warehouse. Every number in the graph is a ``Result`` node keyed by its ``output_id``.

    (:Country)<-[:PART_OF]-(:Province)<-[:PART_OF]-(:District)<-[:LOCATED_IN]-(:Market)
    (:Result)-[:ABOUT]->(:Country|:Province|:District)     (:Result)-[:AT_MARKET]->(:Market)
    (:Run)-[:PRODUCED]->(:Result)-[:DERIVED_FROM]->(:Snapshot)<-[:USED]-(:Run)

Places also carry the label ``Place`` so lookups can match any admin level by P-code.
Every covered country lives in the one graph: P-codes and FEWS NET market ids carry the
country code, so they never collide, and each Run records the country it is about.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd
from neo4j import Driver

from maguta.analytics import alps, prices, rainfall
from maguta.analytics.registry import run_country
from maguta.core.result import Result
from maguta.core.snapshot import SnapshotStore
from maguta.country import MALAWI, NATIONAL_MARKETS, ZIMBABWE, Country
from maguta.provenance.bundle import AnalysisRun, capture, write_bundle
from maguta.warehouse import read_tables

LABELS = frozenset(
    {"Place", "Country", "Province", "District", "Market", "Result", "Run", "Snapshot"}
)
RELATIONSHIPS = frozenset(
    {"PART_OF", "LOCATED_IN", "ABOUT", "AT_MARKET", "PRODUCED", "DERIVED_FROM", "USED"}
)

# The analyses `maguta graph` runs: the minimum product's lookups cover these figures.
DEFAULT_RUNS: tuple[tuple[str, dict[str, str]], ...] = (
    ("alps", {"product": "Maize Grain (White)", "unit": "kg"}),
    ("rainfall", {}),
    ("districts", {"scenario": "CS"}),
    ("districts", {"scenario": "ML1"}),
    ("districts", {"scenario": "ML2"}),
    ("need", {}),
    ("forecast", {"product": "Maize Grain (White)", "unit": "kg"}),
    ("forecast", {"product": "Maize Meal", "unit": "kg"}),
    ("prices", {"product": "Maize Grain (White)", "unit": "kg"}),
    ("prices", {"product": "Maize Meal", "unit": "kg"}),
)


def country_runs(c: Country) -> tuple[tuple[str, dict[str, str]], ...]:
    """The runs for one country. Zimbabwe's carry no country parameter, so the run and
    figure ids recorded before Malawi was added stay the same."""
    if c == ZIMBABWE:
        return DEFAULT_RUNS
    runs = DEFAULT_RUNS
    if c == MALAWI:  # FEWS NET publishes no maize meal series for Malawi
        runs = tuple(r for r in runs if r[1].get("product") != "Maize Meal")
    return tuple((name, {**params, "country": c.iso3}) for name, params in runs)


from maguta.forecast.results import METHOD as FORECAST_METHOD  # noqa: E402


def category(result: Result) -> str | None:
    """The reading a figure's own method assigns to its value, e.g. ALPS 'Stress'."""
    if result.method.startswith(alps.METHOD):
        return alps.classify(result.value).value
    if result.method == rainfall.METHOD:
        return rainfall.band(result.value)
    if result.indicator.startswith("fews_net.max_zone_phase."):
        return f"Phase {int(result.value)}"
    return None


def market_fnid(result: Result) -> str | None:
    """ALPS, forecast and price methods end with the FEWS NET market id they are about."""
    if result.method.startswith((alps.METHOD + ":", FORECAST_METHOD + ":", prices.METHOD + ":")):
        return result.method.rsplit(":", 1)[-1]
    return None


@dataclass
class GraphPayload:
    """Rows for each node label and relationship type, ready for UNWIND."""

    nodes: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    rels: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        return {k: len(v) for k, v in {**self.nodes, **self.rels}.items()}


def fewsnet_markets(prices: pd.DataFrame) -> pd.DataFrame:
    """One row per FEWS NET market: fnid, name and district (none for national averages)."""
    markets = (
        prices[["fnid", "market", "admin2_pcode"]]
        .drop_duplicates("fnid")
        .sort_values("fnid")
        .reset_index(drop=True)
    )
    markets.loc[markets["fnid"].isin(list(NATIONAL_MARKETS)), "admin2_pcode"] = None
    return markets


def graph_payload(
    runs: Sequence[tuple[AnalysisRun, Path]],
    tables: Mapping[str, pd.DataFrame],
    store: SnapshotStore,
    country: Country = ZIMBABWE,
) -> GraphPayload:
    """Build every node and relationship of one country from its runs and warehouse tables.

    ``tables`` needs ``admin1``, ``admin2`` and ``fewsnet_prices``; each run comes with the
    path of the bundle that records it.
    """
    p = GraphPayload()
    admin1, admin2 = tables["admin1"], tables["admin2"]
    p.nodes["Country"] = [{"pcode": country.pcode, "name": country.name, "iso3": country.iso3}]
    p.nodes["Province"] = [{"pcode": r["pcode"], "name": r["name"]} for r in _rows(admin1)]
    p.nodes["District"] = [{"pcode": r["pcode"], "name": r["name"]} for r in _rows(admin2)]
    part_of = [{"from": r["pcode"], "to": country.pcode} for r in _rows(admin1)]
    part_of += [{"from": r["pcode"], "to": r["admin1_pcode"]} for r in _rows(admin2)]
    p.rels["PART_OF"] = part_of

    markets = fewsnet_markets(tables["fewsnet_prices"])
    p.nodes["Market"] = [
        {"fnid": r["fnid"], "name": r["market"], "national": r["admin2_pcode"] is None}
        for r in _rows(markets)
    ]
    p.rels["LOCATED_IN"] = [
        {"from": r["fnid"], "to": r["admin2_pcode"] or country.pcode} for r in _rows(markets)
    ]

    snapshot_ids = sorted({s for run, _ in runs for s in run.pins.values()})
    p.nodes["Snapshot"] = [_snapshot(store, s) for s in snapshot_ids]

    p.nodes["Run"], p.nodes["Result"] = [], []
    for name in ("PRODUCED", "USED", "ABOUT", "AT_MARKET", "DERIVED_FROM"):
        p.rels[name] = []
    seen: set[str] = set()
    for run, bundle in runs:
        p.nodes["Run"].append(
            {
                "run_id": run.run_id,
                "analysis": run.analysis,
                "country": run_country(run.params).iso3,
                "params": json.dumps(run.params, sort_keys=True),
                "bundle": bundle.as_posix(),
                "maguta_version": run.maguta_version,
                "created_at": run.created_at.isoformat(),
            }
        )
        p.rels["USED"] += [{"from": run.run_id, "to": s} for s in sorted(run.pins.values())]
        for result in run.results:
            p.rels["PRODUCED"].append({"from": run.run_id, "to": result.output_id})
            if result.output_id in seen:  # identical figure from two runs: one node
                continue
            seen.add(result.output_id)
            p.nodes["Result"].append(_result(result))
            p.rels["ABOUT"].append({"from": result.output_id, "to": result.location})
            if (fnid := market_fnid(result)) is not None:
                p.rels["AT_MARKET"].append({"from": result.output_id, "to": fnid})
            p.rels["DERIVED_FROM"] += [
                {"from": result.output_id, "to": s} for s in result.inputs if s in snapshot_ids
            ]
    return p


def _rows(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return [
        {str(k): (None if pd.isna(v) else v) for k, v in row.items()}
        for row in frame.to_dict("records")
    ]


def _snapshot(store: SnapshotStore, snapshot_id: str) -> dict[str, Any]:
    m = store.manifest(snapshot_id)
    return {
        "snapshot_id": snapshot_id,
        "source_id": m.source_id,
        "url": m.url,
        "sha256": m.sha256,
        "licence": m.licence or "unknown",
        "retrieved_at": m.retrieved_at.isoformat(),
    }


def _result(result: Result) -> dict[str, Any]:
    return {
        "output_id": result.output_id,
        "indicator": result.indicator,
        "value": result.value,
        "unit": result.unit,
        "category": category(result),
        "period_start": result.period.start.isoformat(),
        "period_end": result.period.end.isoformat(),
        "location": result.location,
        "method": result.method,
        "inputs": list(result.inputs),
    }


def capture_runs(
    db_path: Path,
    store: SnapshotStore,
    bundle_dir: Path,
    runs: Sequence[tuple[str, dict[str, str]]] = DEFAULT_RUNS,
) -> list[tuple[AnalysisRun, Path]]:
    """Run each analysis and write its bundle to ``bundle_dir/<run_id>.json``."""
    captured = []
    for name, params in runs:
        run = capture(name, params, db_path)
        captured.append((run, write_bundle(run, store, bundle_dir / f"{run.run_id}.json")))
    return captured


def build_payload(
    db_path: Path, store: SnapshotStore, bundle_dir: Path, country: Country = ZIMBABWE
) -> GraphPayload:
    """Bundles for one country's runs, then the payload built from them and its warehouse."""
    runs = capture_runs(db_path, store, bundle_dir, country_runs(country))
    tables, _ = read_tables(db_path, "admin1", "admin2", "fewsnet_prices")
    return graph_payload(runs, tables, store, country)


def merge(payloads: Sequence[GraphPayload]) -> GraphPayload:
    """One payload from several countries'. Snapshots shared between countries (FAOSTAT
    files cover every country) appear once."""
    merged = GraphPayload()
    for p in payloads:
        for label, rows in p.nodes.items():
            merged.nodes.setdefault(label, []).extend(rows)
        for rel, rows in p.rels.items():
            merged.rels.setdefault(rel, []).extend(rows)
    for label, key in _KEYS.items():
        unique = {row[key]: row for row in merged.nodes.get(label, [])}
        if label in merged.nodes:
            merged.nodes[label] = list(unique.values())
    for rel, rows in merged.rels.items():
        merged.rels[rel] = list({(r["from"], r["to"]): r for r in rows}.values())
    return merged


# ---------- loading ----------
_KEYS = {
    "Country": "pcode",
    "Province": "pcode",
    "District": "pcode",
    "Market": "fnid",
    "Snapshot": "snapshot_id",
    "Run": "run_id",
    "Result": "output_id",
}
_PLACES = frozenset({"Country", "Province", "District"})
# relationship: (start label, start key, end label, end key)
_ENDS = {
    "PART_OF": ("Place", "pcode", "Place", "pcode"),
    "LOCATED_IN": ("Market", "fnid", "Place", "pcode"),
    "ABOUT": ("Result", "output_id", "Place", "pcode"),
    "AT_MARKET": ("Result", "output_id", "Market", "fnid"),
    "PRODUCED": ("Run", "run_id", "Result", "output_id"),
    "USED": ("Run", "run_id", "Snapshot", "snapshot_id"),
    "DERIVED_FROM": ("Result", "output_id", "Snapshot", "snapshot_id"),
}


class GraphLoadError(RuntimeError):
    """A relationship points at a node that is not in the payload."""


def load_graph(driver: Driver, payload: GraphPayload, database: str | None = None) -> None:
    """Replace the graph with ``payload``. The graph is derived, so it is rebuilt whole."""
    with driver.session(database=database) as session:
        session.run("MATCH (n) DETACH DELETE n").consume()
        for label, key in _KEYS.items():
            session.run(
                f"CREATE CONSTRAINT {label.lower()}_{key} IF NOT EXISTS "
                f"FOR (n:{label}) REQUIRE n.{key} IS UNIQUE"
            ).consume()
        session.run("CREATE INDEX place_pcode IF NOT EXISTS FOR (n:Place) ON (n.pcode)").consume()
        for label, rows in payload.nodes.items():
            extra = ":Place" if label in _PLACES else ""
            session.run(
                f"UNWIND $rows AS row MERGE (n:{label}{extra} {{{_KEYS[label]}: "
                f"row.{_KEYS[label]}}}) SET n += row",
                rows=rows,
            ).consume()
        for rel, rows in payload.rels.items():
            a, ak, b, bk = _ENDS[rel]
            created = session.run(
                f"UNWIND $rows AS row MATCH (a:{a} {{{ak}: row.from}}) "
                f"MATCH (b:{b} {{{bk}: row.to}}) MERGE (a)-[:{rel}]->(b) RETURN count(*) AS n",
                rows=rows,
            ).single(strict=True)["n"]
            if created != len(rows):
                msg = f"{rel}: {len(rows) - created} of {len(rows)} rows point at missing nodes"
                raise GraphLoadError(msg)

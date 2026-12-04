"""Knowledge graph: payload, read only Cypher, Neo4j loading, lookups and the MCP server.

Tests marked ``neo4j`` need a throwaway Neo4j (they wipe it):

    docker compose --profile test up -d neo4j-test
    MAGUTA_NEO4J_TEST_URI=bolt://localhost:7688 uv run pytest

CI runs them against a Neo4j service container.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import neo4j
import pandas as pd
import pytest
from mcp.types import CallToolResult
from typer.testing import CliRunner

from maguta.analytics import alps, rainfall
from maguta.cli import app
from maguta.config import get_settings
from maguta.core.result import Period, Result
from maguta.core.snapshot import SnapshotStore
from maguta.knowledge import query
from maguta.knowledge.graph import (
    _ENDS,
    _KEYS,
    DEFAULT_RUNS,
    GraphLoadError,
    GraphPayload,
    build_payload,
    category,
    fewsnet_markets,
    load_graph,
    market_fnid,
)
from maguta.knowledge.query import ReadOnlyCypherError, check_read_only, run_read_only
from maguta.tools.lookups import Lookups
from maguta.tools.server import build_server
from maguta.warehouse import build_warehouse
from tests.staging_fixtures import populate_store

TEST_URI = os.environ.get("MAGUTA_NEO4J_TEST_URI")
TEST_PASSWORD = os.environ.get("MAGUTA_NEO4J_TEST_PASSWORD", "")
needs_neo4j = pytest.mark.skipif(TEST_URI is None, reason="MAGUTA_NEO4J_TEST_URI not set")


def _result(**overrides: Any) -> Result:
    fields: dict[str, Any] = {
        "indicator": "alps.maize_grain_white",
        "value": 0.5,
        "unit": "u",
        "period": Period(start=date(2026, 10, 1), end=date(2026, 10, 31)),
        "location": "ZW",
        "method": f"{alps.METHOD}:ZW0000M127",
        "inputs": ("snp_1",),
    }
    return Result.model_validate({**fields, **overrides})


@pytest.fixture
def built(tmp_path: Path) -> tuple[SnapshotStore, Path]:
    store = populate_store(tmp_path / "data")
    db = tmp_path / "data" / "maguta.duckdb"
    build_warehouse(store, db)
    return store, db


@pytest.fixture
def payload(built: tuple[SnapshotStore, Path], tmp_path: Path) -> GraphPayload:
    store, db = built
    return build_payload(db, store, tmp_path / "bundles")


# ---------- payload ----------
def test_category_reads_each_method() -> None:
    assert category(_result(value=1.5)) == alps.classify(1.5).value
    assert category(_result(method=rainfall.METHOD, value=40.0)) == rainfall.band(40.0)
    phase = _result(indicator="fews_net.max_zone_phase.cs", method="d@1", value=3.0)
    assert category(phase) == "Phase 3"
    assert category(_result(indicator="population.x", method="d@1")) is None


def test_market_fnid_only_for_alps() -> None:
    assert market_fnid(_result()) == "ZW0000M127"
    assert market_fnid(_result(method=rainfall.METHOD)) is None


def test_national_markets_have_no_district() -> None:
    prices = pd.DataFrame(
        {
            "fnid": ["ZW0000M127", "ZW1021M001", "ZW1021M001"],
            "market": ["Rural Average", "Renkini", "Renkini"],
            "admin2_pcode": ["ZW1921", "ZW1021", "ZW1021"],
        }
    )
    markets = fewsnet_markets(prices)
    assert markets["fnid"].tolist() == ["ZW0000M127", "ZW1021M001"]
    assert markets["admin2_pcode"].isna().tolist() == [True, False]


def test_payload_is_closed_and_carries_provenance(payload: GraphPayload, tmp_path: Path) -> None:
    keys = {label: {row[_KEYS[label]] for row in rows} for label, rows in payload.nodes.items()}
    places = keys["Country"] | keys["Province"] | keys["District"]
    for rel, rows in payload.rels.items():
        a, _, b, _ = _ENDS[rel]
        for row in rows:  # every relationship lands on a node in the payload
            assert row["from"] in (places if a == "Place" else keys[a]), (rel, row)
            assert row["to"] in (places if b == "Place" else keys[b]), (rel, row)
    assert payload.nodes["Result"]
    assert len(payload.nodes["Run"]) == len(DEFAULT_RUNS)  # forecasts included
    for run in payload.nodes["Run"]:
        bundle = json.loads(Path(run["bundle"]).read_text(encoding="utf-8"))
        assert bundle["run"]["analysis"] == run["analysis"]
    derived = {r["from"] for r in payload.rels["DERIVED_FROM"]}
    assert derived == keys["Result"]  # every figure links to at least one snapshot
    assert all(n >= 0 for n in payload.counts().values())


# ---------- read only Cypher ----------
@pytest.mark.parametrize(
    "cypher",
    [
        "MATCH (d:District) RETURN d.name",
        "MATCH (r:Result)-[:ABOUT]->(p:Place) WHERE r.value > 2 RETURN p.name, r.value",
        "MATCH (m:Market)-[:LOCATED_IN]->(:District)-[:PART_OF]->(p:Province) RETURN p",
        "MATCH (n:District) WHERE n.name STARTS WITH 'Bei' RETURN n",
        "MATCH (n:District {name: 'CREATE (x)'}) RETURN n  // DELETE in a comment",
        "MATCH (r:Result) RETURN r.output_id ORDER BY r.value DESC LIMIT 5",
    ],
)
def test_reads_pass(cypher: str) -> None:
    check_read_only(cypher)


@pytest.mark.parametrize(
    ("cypher", "message"),
    [
        ("MATCH (n) DETACH DELETE n", "DETACH"),
        ("CREATE (n:District {name: 'x'})", "CREATE"),
        ("MATCH (n:District) SET n.name = 'x'", "SET"),
        ("MATCH (n) merge (m:District)", "MERGE"),
        ("CALL db.labels()", "CALL"),
        ("LOAD CSV FROM 'file:///x' AS row RETURN row", "LOAD"),
        ("MATCH (n:User) RETURN n", "unknown label 'User'"),
        ("MATCH (:District)-[:OWNS]->(n) RETURN n", "unknown relationship 'OWNS'"),
        ("MATCH (n:`District`) RETURN n", "backtick"),
        ("MATCH (n) RETURN n; MATCH (m) RETURN m", "one statement"),
    ],
)
def test_writes_and_unknown_schema_are_refused(cypher: str, message: str) -> None:
    with pytest.raises(ReadOnlyCypherError, match=message):
        check_read_only(cypher)


# ---------- Neo4j ----------
@pytest.fixture
def driver() -> Iterator[neo4j.Driver]:
    assert TEST_URI is not None
    auth = ("neo4j", TEST_PASSWORD) if TEST_PASSWORD else None  # test instance: auth off
    with neo4j.GraphDatabase.driver(TEST_URI, auth=auth) as d:
        d.verify_connectivity()
        yield d


@pytest.fixture
def loaded(driver: neo4j.Driver, payload: GraphPayload) -> Lookups:
    load_graph(driver, payload)
    return Lookups(driver)


@needs_neo4j
def test_load_graph_matches_payload(driver: neo4j.Driver, payload: GraphPayload) -> None:
    load_graph(driver, payload)
    load_graph(driver, payload)  # rebuilds whole: loading twice changes nothing
    with driver.session() as session:
        for label, rows in payload.nodes.items():
            n = session.run(f"MATCH (n:{label}) RETURN count(n) AS n").single(strict=True)["n"]
            assert n == len(rows), label
        for rel, rows in payload.rels.items():
            q = f"MATCH ()-[r:{rel}]->() RETURN count(r) AS n"
            assert session.run(q).single(strict=True)["n"] == len(rows), rel


@needs_neo4j
def test_load_refuses_dangling_relationships(driver: neo4j.Driver) -> None:
    payload = GraphPayload(
        nodes={"Country": [{"pcode": "ZW", "name": "Zimbabwe"}]},
        rels={"PART_OF": [{"from": "ZW10", "to": "ZW"}]},
    )
    with pytest.raises(GraphLoadError, match="1 of 1 rows point at missing nodes"):
        load_graph(driver, payload)


@needs_neo4j
def test_lookups_return_figures_with_sources(loaded: Lookups, payload: GraphPayload) -> None:
    district = payload.nodes["District"][0]
    found = loaded.find_place(district["name"][:5].upper())
    assert any(p["id"] == district["pcode"] and p["kind"] == "district" for p in found)

    national = loaded.figures("ZW", "population.")
    assert national
    figure = national[0]
    ids = {r["output_id"] for r in payload.nodes["Result"]}
    assert figure["output_id"] in ids
    assert figure["sources"]
    assert all(s["source_id"] and len(s["retrieved_at"]) == 10 for s in figure["sources"])
    assert figure["bundles"]
    assert all(Path(b).exists() for b in figure["bundles"])

    province = payload.nodes["Province"][0]["pcode"]
    in_province = loaded.figures(province)
    assert in_province  # a province returns its districts' figures, each named by district
    assert all(f["pcode"].startswith(province) and f["pcode"] != province for f in in_province)

    phases = loaded.districts_at_phase(1, "CS")
    assert phases
    assert all(row["value"] >= 1 for row in phases)
    assert loaded.districts_at_phase(6, "CS") == []
    classified = {r["place"] for r in loaded.districts_at_phase(0, "CS")}
    names = {d["name"] for d in payload.nodes["District"]}
    gaps = loaded.unclassified("CS")
    assert set(gaps) == names - classified  # every district is one or the other
    assert set(loaded.unclassified("NONE")) == names  # no scenario classifies anything


@needs_neo4j
def test_price_alerts_say_how_stale_each_reading_is(
    driver: neo4j.Driver, payload: GraphPayload
) -> None:
    october, april = date(2026, 10, 1), date(2022, 4, 1)
    readings = [
        _result(method=f"{alps.METHOD}:ZW0000M127", value=0.4),
        _result(
            method=f"{alps.METHOD}:ZW0000M128",
            value=0.6,
            period=Period(start=april, end=date(2022, 4, 30)),
        ),
    ]
    payload.nodes["Market"] += [
        {"fnid": "ZW0000M127", "name": "Rural Average", "national": True},
        {"fnid": "ZW0000M128", "name": "Urban Average", "national": True},
    ]
    payload.nodes["Snapshot"].append({"snapshot_id": "snp_1", "source_id": "s", "url": "u"})
    for r in readings:
        payload.nodes["Result"].append(
            {
                "output_id": r.output_id,
                "indicator": r.indicator,
                "value": r.value,
                "period_start": r.period.start.isoformat(),
            }
        )
        payload.rels["ABOUT"].append({"from": r.output_id, "to": "ZW"})
        payload.rels["AT_MARKET"].append({"from": r.output_id, "to": market_fnid(r)})
    load_graph(driver, payload)
    alerts = Lookups(driver).price_alerts()
    assert [(a["market"], a["months_behind_newest"]) for a in alerts] == [
        ("Urban Average", (october.year - april.year) * 12 + october.month - april.month),
        ("Rural Average", 0),
    ]
    forecast = _result(
        indicator="forecast.maize_grain_white.h1.lo80",
        method="forecast@1:naive:ZW0000M128",
        period=Period(start=date(2026, 11, 1), end=date(2026, 11, 30)),
    )
    assert market_fnid(forecast) == "ZW0000M128"
    payload.nodes["Result"].append(
        {
            "output_id": forecast.output_id,
            "indicator": forecast.indicator,
            "value": 0.3,
            "period_start": "2026-11-01",
        }
    )
    payload.rels["ABOUT"].append({"from": forecast.output_id, "to": "ZW"})
    payload.rels["AT_MARKET"].append({"from": forecast.output_id, "to": "ZW0000M128"})
    load_graph(driver, payload)
    by_market = Lookups(driver).forecasts("maize grain", "ZW0000M128")  # a market id works
    assert [(f["indicator"], f["market"]) for f in by_market] == [
        ("forecast.maize_grain_white.h1.lo80", "Urban Average")
    ]
    assert Lookups(driver).forecasts("maize meal") == []
    assert len(Lookups(driver).forecasts("maize grain", "ZW")) == 1
    reordered = Lookups(driver).price_alerts("white maize grain")  # words in any order
    assert [a["market"] for a in reordered] == ["Urban Average", "Rural Average"]
    assert Lookups(driver).price_alerts("diesel") == []
    assert {"Rural Average", "Urban Average"} <= set(Lookups(driver).place_names())


@needs_neo4j
def test_observed_prices_by_market_and_beside_each_warning(
    driver: neo4j.Driver, payload: GraphPayload
) -> None:
    def month(m: int, y: int = 2026) -> Period:
        start = date(y, m, 1)
        return Period(start=start, end=(pd.Timestamp(start) + pd.offsets.MonthEnd(0)).date())

    warning = _result(method=f"{alps.METHOD}:ZW0000M128", value=0.53)
    levels = [
        _result(
            indicator="price.maize_grain_white",
            method="price@1:ZW0000M128",
            unit="USD/kg",
            value=v,
            period=p,
        )
        for v, p in ((0.40, month(12, 2025)), (0.31, month(6)), (0.36, month(10)))
    ]
    payload.nodes["Market"].append({"fnid": "ZW0000M128", "name": "Urban Average"})
    payload.nodes["Snapshot"].append({"snapshot_id": "snp_1", "source_id": "s", "url": "u"})
    for r in [warning, *levels]:
        payload.nodes["Result"].append(
            {
                "output_id": r.output_id,
                "indicator": r.indicator,
                "value": r.value,
                "unit": r.unit,
                "method": r.method,
                "period_start": r.period.start.isoformat(),
                "period_end": r.period.end.isoformat(),
            }
        )
        payload.rels["ABOUT"].append({"from": r.output_id, "to": "ZW"})
        payload.rels["AT_MARKET"].append({"from": r.output_id, "to": market_fnid(r)})
    load_graph(driver, payload)
    lookups = Lookups(driver)

    series = lookups.market_prices("urban", "maize grain")  # a name part finds the market
    assert [(f["period_start"], f["value"]) for f in series] == [
        ("2025-12-01", 0.40),
        ("2026-06-01", 0.31),
        ("2026-10-01", 0.36),
    ]
    assert lookups.market_prices("ZW0000M128", since="2026-01", until="2026-06") == [series[1]]
    assert lookups.market_prices("urban", country="MW") == []
    assert lookups.market_prices("Zimbabwe") == lookups.market_prices("ZW") == series
    assert lookups.market_prices("urban", "maize meal") == []
    latest = lookups.latest_prices("maize grain", "ZW")
    assert {f["period_start"] for f in latest} == {"2026-10-01"}  # the newest month only
    assert levels[2].output_id in {f["output_id"] for f in latest}
    assert [f["value"] for f in latest] == sorted(f["value"] for f in latest)
    assert lookups.latest_prices("maize grain", "MW") == []

    alert = next(a for a in lookups.price_alerts() if a["market"] == "Urban Average")
    assert alert["price"]["output_id"] == levels[2].output_id  # the same market and month
    assert alert["price"]["value"] == 0.36

    held = {f["indicator"] for f in lookups.figures("ZW")}
    assert "price.maize_grain_white" not in held  # the monthly series only when asked
    assert len(lookups.figures("ZW", "price.")) == len(levels)


@needs_neo4j
def test_read_transaction_refuses_writes_even_past_the_check(
    loaded: Lookups, driver: neo4j.Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(query, "check_read_only", lambda _: None)
    with pytest.raises(neo4j.exceptions.ClientError):
        run_read_only(driver, "MATCH (n:District) DETACH DELETE n")
    rows, _ = run_read_only(driver, "MATCH (n:District) RETURN count(n) AS n")
    assert rows[0]["n"] > 0


@needs_neo4j
def test_query_rows_are_capped(loaded: Lookups) -> None:
    rows, truncated = loaded.query("UNWIND range(1, 500) AS i RETURN i")
    assert len(rows) == query.MAX_ROWS
    assert truncated


@needs_neo4j
def test_mcp_server_lists_and_calls_tools(loaded: Lookups) -> None:
    server = build_server(loaded)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert set(tools) == {
        "find_place",
        "get_figures",
        "price_alerts",
        "market_prices",
        "forecast_price",
        "districts_at_phase",
        "graph_query",
    }
    assert all(t.annotations and t.annotations.read_only_hint for t in tools.values())

    def call(name: str, arguments: dict[str, Any]) -> Any:
        result = asyncio.run(server.call_tool(name, arguments))
        assert isinstance(result, CallToolResult)
        assert not result.is_error
        return result.structured_content

    assert "DELETE is not allowed" in call("graph_query", {"cypher": "MATCH (n) DELETE n"})["error"]
    counted = call("graph_query", {"cypher": "MATCH (d:District) RETURN count(d) AS n"})
    assert counted["rows"][0]["n"] > 0
    assert "res_" in json.dumps(call("get_figures", {"pcode": "ZW"}))


@needs_neo4j
def test_cli_graph_builds_the_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, driver: neo4j.Driver
) -> None:
    assert TEST_URI is not None
    monkeypatch.setenv("MAGUTA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MAGUTA_NEO4J_URI", TEST_URI)
    monkeypatch.setenv("MAGUTA_NEO4J_PASSWORD", TEST_PASSWORD or "auth-disabled")
    get_settings.cache_clear()
    runner = CliRunner()
    populate_store(tmp_path)
    assert runner.invoke(app, ["build"]).exit_code == 0
    out = runner.invoke(app, ["graph"])
    assert out.exit_code == 0, out.output
    assert "Result" in out.output
    assert list((tmp_path / "bundles").glob("run_*.json"))
    get_settings.cache_clear()


def test_cli_graph_needs_a_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAGUTA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MAGUTA_NEO4J_PASSWORD", "")
    get_settings.cache_clear()
    populate_store(tmp_path)
    runner = CliRunner()
    assert runner.invoke(app, ["build"]).exit_code == 0
    out = runner.invoke(app, ["graph"])
    assert out.exit_code == 1
    assert "MAGUTA_NEO4J_PASSWORD" in out.output
    get_settings.cache_clear()

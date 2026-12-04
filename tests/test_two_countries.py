"""Two countries in one system: analyses, the graph and the tools keep them apart.

Zimbabwe's runs carry no country parameter, so every run and figure id recorded before
Malawi was added stays the same; Malawi's runs say ``country: MWI``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import neo4j
import pandas as pd
import pytest

from maguta.analytics import alps
from maguta.analytics.food_insecurity import district_phases, phase_results
from maguta.analytics.rainfall import season_start
from maguta.analytics.registry import run_country
from maguta.core.result import Period, Result
from maguta.core.snapshot import SnapshotStore
from maguta.country import MALAWI, NATIONAL_MARKETS, ZIMBABWE
from maguta.eval.bench import graph_snapshots
from maguta.knowledge.graph import (
    DEFAULT_RUNS,
    GraphPayload,
    country_runs,
    graph_payload,
    load_graph,
    merge,
)
from maguta.provenance.bundle import AnalysisRun
from maguta.tools.lookups import Lookups
from tests.test_graph import built, driver, needs_neo4j, payload
from tests.test_rainfall_districts import CLASSIFICATION, POPULATION

__all__ = ["built", "driver", "payload"]
ROOT = Path(__file__).resolve().parents[1]


def test_each_country_names_its_national_markets() -> None:
    assert NATIONAL_MARKETS["ZW0000M127"] == "ZW"
    assert NATIONAL_MARKETS["MW0000M053"] == "MW"
    monthly = pd.DataFrame(
        {
            "fnid": ["MW0000M053"] * 3,
            "market": ["National"] * 3,
            "admin1_pcode": [None] * 3,
            "admin2_pcode": [None] * 3,
            "month": pd.date_range("2026-08-01", periods=3, freq="MS"),
            "price": [0.5, 0.6, 0.7],
        }
    )
    (market,) = alps.alps_by_market(monthly)
    assert market.location == "MW"


def test_runs_say_their_country_and_zimbabwe_runs_are_unchanged() -> None:
    assert country_runs(ZIMBABWE) == DEFAULT_RUNS
    malawi = country_runs(MALAWI)
    assert all(params["country"] == "MWI" for _, params in malawi)
    assert all(params.get("product") != "Maize Meal" for _, params in malawi)
    meal = [r for r in DEFAULT_RUNS if r[1].get("product") == "Maize Meal"]
    assert len(meal) == 2
    assert len(malawi) == len(DEFAULT_RUNS) - len(meal)
    assert run_country({}) == ZIMBABWE
    assert run_country({"country": "MWI"}) == MALAWI


def test_malawi_season_starts_in_november_and_exposure_sits_at_mw() -> None:
    assert season_start(date(2026, 11, 20), MALAWI.season_start_month) == date(2026, 11, 1)
    assert season_start(date(2026, 10, 20), MALAWI.season_start_month) == date(2025, 11, 1)
    assert season_start(date(2026, 10, 20)) == date(2026, 10, 1)  # Zimbabwe, October
    phases = district_phases(CLASSIFICATION, POPULATION)
    results = phase_results(phases, ("snp_x",), "MW")
    assert results[-1].indicator.startswith("population.in_districts_with_phase3plus")
    assert results[-1].location == "MW"


def _malawi_payload(store: SnapshotStore, shared: str) -> GraphPayload:
    """A small Malawi payload whose one run pins a snapshot Zimbabwe also uses."""
    period = Period(start=date(2026, 10, 1), end=date(2026, 10, 31))
    results = (
        Result(
            indicator="alps.maize_grain_white",
            value=0.2,
            unit="PEW",
            period=period,
            location="MW315",
            method=f"{alps.METHOD}:MW3150M001",
            inputs=(shared,),
        ),
        Result(
            indicator="fews_net.max_zone_phase.cs",
            value=3.0,
            unit="phase",
            period=period,
            location="MW315",
            method="districts@1:CS:2026-10",
            inputs=(shared,),
        ),
    )
    run = AnalysisRun(
        analysis="alps",
        params={"product": "Maize Grain (White)", "unit": "kg", "country": "MWI"},
        pins={"faostat_cpi": shared},
        results=results,
        maguta_version="test",
        created_at=datetime(2026, 11, 30, tzinfo=UTC),
    )
    tables = {
        "admin1": pd.DataFrame({"pcode": ["MW3"], "name": ["Southern"]}),
        "admin2": pd.DataFrame(
            {"pcode": ["MW315"], "name": ["Blantyre City"], "admin1_pcode": ["MW3"]}
        ),
        "fewsnet_prices": pd.DataFrame(
            {"fnid": ["MW3150M001"], "market": ["Limbe"], "admin2_pcode": ["MW315"]}
        ),
    }
    return graph_payload([(run, Path("mw.json"))], tables, store, MALAWI)


def test_merge_keeps_both_countries_and_shared_snapshots_once(
    built: tuple[SnapshotStore, Path],
    payload: GraphPayload,
) -> None:
    store, _ = built
    shared = payload.nodes["Snapshot"][0]["snapshot_id"]
    both = merge([payload, _malawi_payload(store, shared)])
    assert {c["pcode"] for c in both.nodes["Country"]} == {"ZW", "MW"}
    ids = [s["snapshot_id"] for s in both.nodes["Snapshot"]]
    assert len(ids) == len(set(ids)) == len(payload.nodes["Snapshot"])
    countries = {r["country"] for r in both.nodes["Run"]}
    assert countries == {"ZWE", "MWI"}
    assert {"from": "MW3", "to": "MW"} in both.rels["PART_OF"]


@needs_neo4j
def test_tools_keep_to_one_country(
    driver: neo4j.Driver,
    built: tuple[SnapshotStore, Path],
    payload: GraphPayload,
) -> None:
    store, _ = built
    zw_snapshots = sorted({s["snapshot_id"] for s in payload.nodes["Snapshot"]})
    shared = zw_snapshots[0]
    load_graph(driver, merge([payload, _malawi_payload(store, shared)]))
    lookups = Lookups(driver)

    # the benchmark stays pinned to Zimbabwe's snapshots
    assert graph_snapshots(driver) == zw_snapshots
    assert graph_snapshots(driver, "MWI") == [shared]

    malawi = lookups.price_alerts("maize grain", "MW")
    assert [r["market"] for r in malawi] == ["Limbe"]
    assert malawi[0]["country"] == "MW"
    assert malawi[0]["months_behind_newest"] == 0  # measured against Malawi's markets only
    assert lookups.price_alerts("maize grain", "ZW") == []  # the fixture has no ZW alerts
    assert [r["market"] for r in lookups.price_alerts("maize grain")] == ["Limbe"]

    phases = lookups.districts_at_phase(3, "CS", "MW")
    assert [r["pcode"] for r in phases] == ["MW315"]
    assert all(r["pcode"].startswith("ZW") for r in lookups.districts_at_phase(1, "CS", "ZW"))
    assert {r["pcode"][:2] for r in lookups.districts()} == {"ZW", "MW"}
    assert {r["pcode"][:2] for r in lookups.districts("MW")} == {"MW"}
    assert lookups.parents("MW315") == ["MW3"]  # the country itself is never a parent
    assert "Malawi" in lookups.place_names()


@pytest.mark.parametrize(("given", "kept"), [(None, "ZW"), ("mw", "MW"), ("XX", "ZW")])
def test_list_tools_default_to_the_home_country(given: str | None, kept: str) -> None:
    from maguta.tools.server import build_server  # noqa: PLC0415

    calls: list[tuple[str, int, str | None]] = []

    class Spy:
        def districts_at_phase(
            self, min_phase: int, scenario: str, country: str | None
        ) -> list[Any]:
            calls.append((scenario, min_phase, country))
            return []

        def unclassified(self, scenario: str, country: str | None) -> list[str]:
            return []

    server = build_server(Spy(), home=ZIMBABWE)  # type: ignore[arg-type]
    tool = server._tool_manager.get_tool("districts_at_phase")
    assert tool is not None
    tool.fn(min_phase=3, scenario="CS", country=given)
    assert calls == [("CS", 3, kept)]


def test_each_country_bench_has_its_own_files(tmp_path: Path) -> None:
    from maguta.eval.bench import bench_stem, read_bench  # noqa: PLC0415
    from maguta.eval.run import answers_path, discover  # noqa: PLC0415

    assert bench_stem("1.2") == "magutabench_v1"
    assert bench_stem("1.2", "MWI") == "magutabench_mwi_v1"
    zw = answers_path(tmp_path, "1.2", "K", "chat-mini")
    mw = answers_path(tmp_path, "1.2", "K", "chat-mini", "MWI")
    assert mw.name == "magutabench_mwi_v1_K_chat-mini.jsonl"
    for path in (zw, mw):
        path.write_text('{"id": "lookup-001", "correct": true}\n', encoding="utf-8")
    assert list(discover(tmp_path, "1.2")) == ["chat-mini"]
    assert list(discover(tmp_path, "1.2", "MWI")) == ["chat-mini"]
    assert list(discover(tmp_path, "1.2")["chat-mini"]) == ["K"]  # not mwi_v1_K
    malawi = read_bench(ROOT / "eval/benchmark/magutabench_mwi_v1.json")
    assert malawi.country == "MWI"
    assert all("Malawi" in q.question for q in malawi.questions if q.slice == "lookup")
    zimbabwe = read_bench(ROOT / "eval/benchmark/magutabench_v1.json")
    assert zimbabwe.country == "ZWE"
    assert not any("Lilongwe" in q.question for q in zimbabwe.questions)


@needs_neo4j
def test_graph_query_rows_carry_the_stored_record_of_each_figure(
    driver: neo4j.Driver,
    built: tuple[SnapshotStore, Path],
    payload: GraphPayload,
) -> None:
    from maguta.tools.server import build_server  # noqa: PLC0415

    store, _ = built
    shared = payload.nodes["Snapshot"][0]["snapshot_id"]
    load_graph(driver, merge([payload, _malawi_payload(store, shared)]))
    server = build_server(Lookups(driver))
    tool = server._tool_manager.get_tool("graph_query")
    assert tool is not None
    # the row holds only a name and an id: no period, no place, no country
    reply = tool.fn(
        cypher="MATCH (r:Result)-[:ABOUT]->(d:District {pcode: 'MW315'}) "
        "RETURN d.name AS name, r.output_id AS id ORDER BY id"
    )
    assert len(reply["rows"]) == 2
    stored = {f["output_id"]: f for f in reply["figures"]}
    assert set(stored) == {row["id"] for row in reply["rows"]}
    for f in stored.values():
        assert f["country"] == "MW"
        assert f["place"] == "Blantyre City"
        assert f["period_start"] == "2026-10-01"

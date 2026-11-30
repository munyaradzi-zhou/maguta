"""Lookups over the knowledge graph. Each returns figures with their ids and sources.

These are the functions behind the MCP tools. They never compute a number: every value
they return is a stored ``Result`` with its ``output_id``, the run that produced it, the
provenance bundle recording that run, and the source snapshots it was derived from.
"""

from __future__ import annotations

import re
from typing import Any

from neo4j import Driver

from maguta.knowledge.query import run_read_only

# Shared tail: a matched (r:Result) becomes a figure with its place, market and sources.
_FIGURE = """
MATCH (r)-[:ABOUT]->(place:Place)
OPTIONAL MATCH (r)-[:AT_MARKET]->(m:Market)
OPTIONAL MATCH (run:Run)-[:PRODUCED]->(r)
OPTIONAL MATCH (r)-[:DERIVED_FROM]->(s:Snapshot)
WITH r, place, m, collect(DISTINCT run) AS runs,
     collect(DISTINCT {source_id: s.source_id, retrieved_at: left(s.retrieved_at, 10)})
       AS sources
RETURN r.output_id AS output_id, r.indicator AS indicator, r.value AS value, r.unit AS unit,
       r.category AS category, r.period_start AS period_start, r.period_end AS period_end,
       r.method AS method, place.pcode AS pcode, place.name AS place, m.name AS market,
       [x IN runs | x.bundle] AS bundles,
       [x IN sources WHERE x.source_id IS NOT NULL] AS sources
"""


def _month(iso: str) -> int:
    year, month = iso.split("-")[:2]
    return int(year) * 12 + int(month)


class Lookups:
    def __init__(self, driver: Driver, database: str | None = None) -> None:
        self._driver = driver
        self._database = database

    def _read(self, cypher: str, **params: Any) -> list[dict[str, Any]]:
        rows, _ = run_read_only(self._driver, cypher, params, self._database)
        return rows

    def find_place(self, name: str) -> list[dict[str, Any]]:
        """Places and markets whose name contains ``name`` (case insensitive)."""
        return self._read(
            """
            MATCH (n) WHERE (n:Place OR n:Market) AND toLower(n.name) CONTAINS toLower($name)
            OPTIONAL MATCH (n)-[:PART_OF|LOCATED_IN]->(parent:Place)
            RETURN CASE WHEN n:Market THEN 'market' WHEN n:District THEN 'district'
                        WHEN n:Province THEN 'province' ELSE 'country' END AS kind,
                   coalesce(n.pcode, n.fnid) AS id, n.name AS name,
                   parent.pcode AS parent_pcode, parent.name AS parent
            ORDER BY size(n.name), n.name LIMIT 20
            """,
            name=name,
        )

    def figures(self, pcode: str, indicator: str | None = None) -> list[dict[str, Any]]:
        """Every figure about the place with this P-code, optionally one indicator family.

        A province holds no figures of its own, so its districts' figures are returned,
        each named by its district.
        """
        return self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(at:Place)
            WHERE (at.pcode = $pcode OR (at)-[:PART_OF]->(:Province {pcode: $pcode}))
              AND ($indicator IS NULL OR r.indicator STARTS WITH $indicator)
            """
            + _FIGURE
            + " ORDER BY indicator, market, period_start",
            pcode=pcode,
            indicator=indicator,
        )

    def parents(self, pcode: str) -> list[str]:
        """P-codes of the places containing ``pcode`` (its province, then the country)."""
        rows = self._read(
            "MATCH (:Place {pcode: $pcode})-[:PART_OF*1..2]->(p:Place) RETURN p.pcode AS pcode",
            pcode=pcode,
        )
        return [r["pcode"] for r in rows if r["pcode"] != "ZW"]

    def by_indicator(self, indicator: str) -> list[dict[str, Any]]:
        """Every figure with exactly this indicator key, across places."""
        return self._read(
            "MATCH (r:Result {indicator: $indicator})" + _FIGURE + " ORDER BY value, place",
            indicator=indicator,
        )

    def districts(self) -> list[dict[str, Any]]:
        """Every district with its province."""
        return self._read(
            """
            MATCH (d:District)-[:PART_OF]->(p:Province)
            RETURN d.pcode AS pcode, d.name AS name, p.name AS province ORDER BY name
            """
        )

    def place_names(self) -> list[str]:
        """Names of every district, market and the country: the places an answer may name."""
        rows = self._read(
            """
            MATCH (n) WHERE n:District OR n:Market OR n:Country RETURN n.name AS name
            """
        )
        return sorted({str(r["name"]) for r in rows if r["name"]})

    def indicators(self, pcode: str | None = None) -> list[str]:
        """Indicator keys held for one place, or anywhere when ``pcode`` is None."""
        rows = self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(p:Place) WHERE $pcode IS NULL OR p.pcode = $pcode
            RETURN DISTINCT r.indicator AS indicator ORDER BY indicator
            """,
            pcode=pcode,
        )
        return [r["indicator"] for r in rows]

    def price_alerts(self, product: str = "maize_grain") -> list[dict[str, Any]]:
        """Latest ALPS reading per market for a product, highest price warning first.

        The product matches by its words in any order ('white maize grain' finds
        'alps.maize_grain_white'). Each row also says how many months its reading is behind
        the newest market's, since a market whose series stopped years ago still has a
        latest reading.
        """
        words = [w for w in re.split(r"[^a-z0-9]+", product.lower()) if w]
        rows = [
            r
            for r in self._read(
                "MATCH (r:Result) WHERE r.indicator STARTS WITH 'alps.'"
                + _FIGURE
                + " ORDER BY value DESC"
            )
            if all(w in str(r["indicator"]) for w in words)
        ]
        if rows:
            newest = max(_month(r["period_start"]) for r in rows)
            for r in rows:
                r["months_behind_newest"] = newest - _month(r["period_start"])
        return rows

    def forecasts(
        self, product: str = "maize_grain", pcode: str | None = None
    ) -> list[dict[str, Any]]:
        """Forecast points and interval bounds for a product, optionally one place.

        The product matches by its words in any order, as in ``price_alerts``. ``pcode`` is a
        place (a province keeps its districts) or a FEWS NET market id. Filtering happens in
        the query, so the row limit applies to what was asked for.
        """
        words = [w for w in re.split(r"[^a-z0-9]+", product.lower()) if w]
        return self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(at:Place) WHERE r.indicator STARTS WITH 'forecast.'
              AND all(w IN $words WHERE r.indicator CONTAINS w)
              AND ($pcode IS NULL OR at.pcode = $pcode
                   OR (at)-[:PART_OF]->(:Province {pcode: $pcode})
                   OR EXISTS { (r)-[:AT_MARKET]->(:Market {fnid: $pcode}) })
            """
            + _FIGURE
            + " ORDER BY market, period_start, indicator",
            pcode=pcode,
            words=words,
        )

    def districts_at_phase(self, min_phase: int = 3, scenario: str = "CS") -> list[dict[str, Any]]:
        """Districts whose highest zone phase is at least ``min_phase`` in a FEWS NET scenario."""
        return self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(:District)
            WHERE r.indicator = 'fews_net.max_zone_phase.' + toLower($scenario)
              AND r.value >= $min_phase
            """
            + _FIGURE
            + " ORDER BY value DESC, place",
            min_phase=min_phase,
            scenario=scenario,
        )

    def query(
        self, cypher: str, params: dict[str, Any] | None = None
    ) -> tuple[list[dict[str, Any]], bool]:
        """A checked read only Cypher query; rows and whether they were truncated."""
        return run_read_only(self._driver, cypher, params, self._database)

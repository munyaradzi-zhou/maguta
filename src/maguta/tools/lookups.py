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
OPTIONAL MATCH (place)-[:PART_OF]->(prov:Province)
OPTIONAL MATCH (run:Run)-[:PRODUCED]->(r)
OPTIONAL MATCH (r)-[:DERIVED_FROM]->(s:Snapshot)
WITH r, place, m, prov, collect(DISTINCT run) AS runs,
     collect(DISTINCT {source_id: s.source_id, retrieved_at: left(s.retrieved_at, 10)})
       AS sources
RETURN r.output_id AS output_id, r.indicator AS indicator, r.value AS value, r.unit AS unit,
       left(place.pcode, 2) AS country,
       r.category AS category, r.period_start AS period_start, r.period_end AS period_end,
       r.method AS method, place.pcode AS pcode, place.name AS place, m.name AS market,
       prov.name AS province,
       [x IN runs | x.bundle] AS bundles,
       [x IN sources WHERE x.source_id IS NOT NULL] AS sources
"""


# P-codes and FEWS NET market ids start with the country's ISO alpha 2 code (ZW, MW), so
# a prefix keeps one country; a country's own P-code is that code.
COUNTRY_PCODE_LEN = 2


def _month_start(iso: str | None) -> str | None:
    """'2026-03' or '2026-03-15' as the month's first day, the form periods start on."""
    return f"{iso[:7]}-01" if iso else None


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
        """Places and markets whose name contains ``name`` (case insensitive), or whose
        P-code or FEWS NET market id is ``name`` (a query may return codes, not names)."""
        return self._read(
            """
            MATCH (n) WHERE (n:Place OR n:Market)
              AND (toLower(n.name) CONTAINS toLower($name)
                   OR n.pcode = toUpper($name) OR n.fnid = toUpper($name))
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
        each named by its district. Monthly observed prices (``price.``) come only when the
        indicator asks for them: two years of months per market would bury the rest.
        """
        return self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(at:Place)
            WHERE (at.pcode = $pcode OR (at)-[:PART_OF]->(:Province {pcode: $pcode}))
              AND ($indicator IS NULL OR r.indicator STARTS WITH $indicator)
              AND ($indicator IS NOT NULL OR NOT r.indicator STARTS WITH 'price.')
            """
            + _FIGURE
            + " ORDER BY indicator, market, period_start",
            pcode=pcode,
            indicator=indicator,
        )

    def in_districts(self, country: str, indicator: str) -> list[dict[str, Any]]:
        """Every district figure of one indicator family in a country: what a national
        question gets when the figure is held only per district (rainfall)."""
        return self._read(
            "MATCH (r:Result)-[:ABOUT]->(at:District)"
            " WHERE at.pcode STARTS WITH $country AND r.indicator STARTS WITH $indicator"
            + _FIGURE
            + " ORDER BY value, place",
            country=country,
            indicator=indicator,
        )

    def parents(self, pcode: str) -> list[str]:
        """P-codes of the places containing ``pcode`` (its province, then the country)."""
        rows = self._read(
            "MATCH (:Place {pcode: $pcode})-[:PART_OF*1..2]->(p:Place) RETURN p.pcode AS pcode",
            pcode=pcode,
        )
        return [r["pcode"] for r in rows if len(r["pcode"]) > COUNTRY_PCODE_LEN]

    def by_indicator(self, indicator: str, country: str | None = None) -> list[dict[str, Any]]:
        """Every figure with exactly this indicator key, across places (of one country)."""
        return self._read(
            "MATCH (r:Result {indicator: $indicator})-[:ABOUT]->(at:Place)"
            " WHERE $country IS NULL OR at.pcode STARTS WITH $country"
            + _FIGURE
            + " ORDER BY value, place",
            indicator=indicator,
            country=country,
        )

    def districts(self, country: str | None = None) -> list[dict[str, Any]]:
        """Every district with its province (of one country)."""
        return self._read(
            """
            MATCH (d:District)-[:PART_OF]->(p:Province)
            WHERE $country IS NULL OR d.pcode STARTS WITH $country
            RETURN d.pcode AS pcode, d.name AS name, p.name AS province ORDER BY name
            """,
            country=country,
        )

    def place_names(self) -> list[str]:
        """Names of every district, market and country, and every province as '<name>
        province': the places an answer may name (the ledger tells provinces apart by it)."""
        rows = self._read(
            """
            MATCH (n) WHERE n:District OR n:Market OR n:Country OR n:Province
            RETURN n.name AS name, n:Province AS province
            """
        )
        return sorted(
            {
                f"{r['name']} province" if r["province"] else str(r["name"])
                for r in rows
                if r["name"]
            }
        )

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

    def price_alerts(
        self, product: str = "maize_grain", country: str | None = None
    ) -> list[dict[str, Any]]:
        """Latest ALPS reading per market for a product, highest price warning first.

        The product matches by its words in any order ('white maize grain' finds
        'alps.maize_grain_white'). Each row also says how many months its reading is behind
        the newest market's (in the same country), since a market whose series stopped
        years ago still has a latest reading. ``country`` keeps one country's markets.
        """
        words = [w for w in re.split(r"[^a-z0-9]+", product.lower()) if w]
        rows = [
            r
            for r in self._read(
                "MATCH (r:Result)-[:AT_MARKET]->(mk:Market)"
                " WHERE r.indicator STARTS WITH 'alps.'"
                " AND ($country IS NULL OR mk.fnid STARTS WITH $country)"
                + _FIGURE
                + " ORDER BY value DESC",
                country=country,
            )
            if all(w in str(r["indicator"]) for w in words)
        ]
        newest: dict[str, int] = {}
        for r in rows:
            month = _month(r["period_start"])
            newest[r["country"]] = max(newest.get(r["country"], month), month)
        for r in rows:
            r["months_behind_newest"] = newest[r["country"]] - _month(r["period_start"])
        self._attach_prices(rows)
        return rows

    def _attach_prices(self, alerts: list[dict[str, Any]]) -> None:
        """Each ALPS row gets the observed price of its market and month, as its own
        figure under ``price`` (a warning says how unusual a price is, not what it is)."""
        keys = [
            {"fnid": r["method"].rsplit(":", 1)[-1], "month": r["period_start"]}
            for r in alerts
            if r.get("method") and r.get("period_start")
        ]
        if not keys:
            return
        found = self._read(
            """
            UNWIND $keys AS k
            MATCH (r:Result)-[:AT_MARKET]->(:Market {fnid: k.fnid})
            WHERE r.indicator STARTS WITH 'price.' AND r.period_start = k.month
            """
            + _FIGURE,
            keys=keys,
        )
        by_key = {(f["market"], f["period_start"], f["indicator"]): f for f in found}
        for r in alerts:
            product = str(r["indicator"]).removeprefix("alps.")
            price = by_key.get((r.get("market"), r.get("period_start"), f"price.{product}"))
            if price is not None:
                r["price"] = price

    def latest_prices(
        self, product: str = "maize_grain", country: str | None = None
    ) -> list[dict[str, Any]]:
        """Every market's observed price in the newest month any market of the product
        reports (in one country), cheapest first: what maize cost, for the brief."""
        words = [w for w in re.split(r"[^a-z0-9]+", product.lower()) if w]
        match = """
            MATCH (r:Result)-[:AT_MARKET]->(mk:Market) WHERE r.indicator STARTS WITH 'price.'
              AND all(w IN $words WHERE r.indicator CONTAINS w)
              AND ($country IS NULL OR mk.fnid STARTS WITH $country)
        """
        newest = self._read(
            match + " RETURN max(r.period_start) AS month", words=words, country=country
        )
        month = newest[0]["month"] if newest else None
        if month is None:
            return []
        return self._read(
            match + " AND r.period_start = $month" + _FIGURE + " ORDER BY value, market",
            words=words,
            country=country,
            month=month,
        )

    def market_prices(
        self,
        market: str,
        product: str = "maize_grain",
        since: str | None = None,
        until: str | None = None,
        country: str | None = None,
    ) -> list[dict[str, Any]]:
        """Observed monthly prices at the markets whose FEWS NET id is ``market`` or whose
        name contains it, or at the markets of the place it names (P-code or name): a
        country holds its national averages, a district its own markets. Oldest month
        first. ``since`` and ``until`` (YYYY-MM or YYYY-MM-DD) bound the months; the
        product matches by its words, as in ``price_alerts``."""
        words = [w for w in re.split(r"[^a-z0-9]+", product.lower()) if w]
        return self._read(
            """
            MATCH (r:Result)-[:AT_MARKET]->(mk:Market) WHERE r.indicator STARTS WITH 'price.'
              AND all(w IN $words WHERE r.indicator CONTAINS w)
              AND (mk.fnid = $market OR toLower(mk.name) CONTAINS toLower($market)
                   OR EXISTS {
                     MATCH (r)-[:ABOUT]->(at:Place)
                     WHERE at.pcode = toUpper($market) OR toLower(at.name) = toLower($market)
                   })
              AND ($country IS NULL OR mk.fnid STARTS WITH $country)
              AND ($since IS NULL OR r.period_start >= $since)
              AND ($until IS NULL OR r.period_start <= $until)
            """
            + _FIGURE
            + " ORDER BY market, indicator, period_start",
            market=market,
            words=words,
            country=country,
            since=_month_start(since),
            until=_month_start(until),
        )

    def forecasts(
        self, product: str = "maize_grain", pcode: str | None = None, country: str | None = None
    ) -> list[dict[str, Any]]:
        """Forecast points and interval bounds for a product, optionally one place.

        The product matches by its words in any order, as in ``price_alerts``. ``pcode`` is a
        place (a province keeps its districts) or a FEWS NET market id. Filtering happens in
        the query, so the row limit applies to what was asked for. ``country`` keeps one
        country when no ``pcode`` is given.
        """
        words = [w for w in re.split(r"[^a-z0-9]+", product.lower()) if w]
        return self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(at:Place) WHERE r.indicator STARTS WITH 'forecast.'
              AND all(w IN $words WHERE r.indicator CONTAINS w)
              AND ($country IS NULL OR at.pcode STARTS WITH $country)
              AND ($pcode IS NULL OR at.pcode = $pcode
                   OR (at)-[:PART_OF]->(:Province {pcode: $pcode})
                   OR EXISTS { (r)-[:AT_MARKET]->(:Market {fnid: $pcode}) })
            """
            + _FIGURE
            + " ORDER BY market, period_start, indicator",
            pcode=pcode,
            words=words,
            country=None if pcode else country,
        )

    def districts_at_phase(
        self, min_phase: int = 3, scenario: str = "CS", country: str | None = None
    ) -> list[dict[str, Any]]:
        """Districts whose highest zone phase is at least ``min_phase`` in a FEWS NET scenario."""
        return self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(d:District)
            WHERE r.indicator = 'fews_net.max_zone_phase.' + toLower($scenario)
              AND r.value >= $min_phase
              AND ($country IS NULL OR d.pcode STARTS WITH $country)
            """
            + _FIGURE
            + " ORDER BY value DESC, place",
            min_phase=min_phase,
            scenario=scenario,
            country=country,
        )

    def unclassified(self, scenario: str = "CS", country: str | None = None) -> list[str]:
        """Names of the districts FEWS NET gives no phase in a scenario: the gap a list
        of classified districts cannot show, read from the graph rather than a model's
        own query."""
        rows = self._read(
            """
            MATCH (d:District)
            WHERE ($country IS NULL OR d.pcode STARTS WITH $country)
              AND NOT EXISTS {
                MATCH (:Result {indicator: 'fews_net.max_zone_phase.' + toLower($scenario)})
                      -[:ABOUT]->(d)
              }
            RETURN d.name AS name ORDER BY name
            """,
            scenario=scenario,
            country=country,
        )
        return [str(r["name"]) for r in rows]

    def stored(self, output_ids: list[str]) -> list[dict[str, Any]]:
        """The stored record of each figure: what a query row cites, from the graph itself."""
        if not output_ids:
            return []
        return self._read(
            """
            MATCH (r:Result)-[:ABOUT]->(place:Place) WHERE r.output_id IN $ids
            OPTIONAL MATCH (r)-[:AT_MARKET]->(m:Market)
            RETURN r.output_id AS output_id, r.indicator AS indicator, r.value AS value,
                   r.unit AS unit, r.period_start AS period_start, r.period_end AS period_end,
                   place.pcode AS pcode, place.name AS place, m.name AS market,
                   left(place.pcode, 2) AS country
            ORDER BY output_id
            """,
            ids=output_ids,
        )

    def query(
        self, cypher: str, params: dict[str, Any] | None = None
    ) -> tuple[list[dict[str, Any]], bool]:
        """A checked read only Cypher query; rows and whether they were truncated."""
        return run_read_only(self._driver, cypher, params, self._database)

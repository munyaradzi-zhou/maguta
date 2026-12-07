"""Maguta's MCP tool server: typed, read only lookups over the knowledge graph.

Any MCP client (Maguta's own agent, Claude Desktop, an IDE) can call these tools. Every
figure a tool returns carries its ``output_id`` and sources, so a client that quotes the
figure can cite it, and ``maguta replay`` can reproduce it from the bundle named there.

Run over stdio with ``maguta mcp``.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from maguta.country import COUNTRIES, ZIMBABWE, Country
from maguta.knowledge.query import ReadOnlyCypherError
from maguta.knowledge.reports import ReportIndex
from maguta.tools.lookups import Lookups
from maguta.verify.injection import instruction_like

INSTRUCTIONS = (
    "Food security figures for Zimbabwe and Malawi. Every number is a Result with an "
    "output_id: quote "
    "the value with its unit, period and output_id, and never state a figure no tool "
    "returned. Resolve names with find_place first; figures are keyed by OCHA P-code."
)
MIN_PASSAGES = 3  # one passage is too narrow to judge relevance or recency from
COUNTRY_PCODE_LEN = 2  # ZW, MW: every report is about the country, so it filters nothing
COUNTRY_CODES = tuple(c.pcode for c in COUNTRIES.values())
_READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)

log = logging.getLogger(__name__)
OUTPUT_ID = re.compile(r"res_[0-9a-f]{16}")


def _is_output_id(value: Any) -> bool:
    return isinstance(value, str) and OUTPUT_ID.fullmatch(value) is not None


def price_series(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Monthly price figures grouped by market and product, with the first, last, lowest
    and highest month picked out. Picking is not computing: each is one of the figures."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((str(r.get("market")), str(r["indicator"])), []).append(r)
    out: list[dict[str, Any]] = []
    for (market, indicator), found in groups.items():
        months = sorted(found, key=lambda r: str(r["period_start"]))
        out.append(
            {
                "market": market,
                "indicator": indicator,
                "first": months[0],
                "last": months[-1],
                "lowest": min(months, key=lambda r: r["value"]),
                "highest": max(months, key=lambda r: r["value"]),
                "months": months,
            }
        )
    return out


def build_server(
    lookups: Lookups,
    reports: ReportIndex | None = None,
    *,
    traversal: bool = True,
    home: Country = ZIMBABWE,
) -> MCPServer:
    """The tools; ``traversal=False`` leaves out graph_query (the "K without graph" ablation).

    ``home`` is the country a list tool keeps when the caller names none.
    """
    server: MCPServer = MCPServer(
        name="maguta", instructions=INSTRUCTIONS + f" The home country is {home.name}."
    )

    def keep(country: str | None) -> str:
        code = (country or home.pcode).strip().upper()
        return code if code in COUNTRY_CODES else home.pcode

    @server.tool(annotations=_READ_ONLY)
    def find_place(name: str) -> list[dict[str, Any]]:
        """Find districts, provinces, the country or markets by (part of) their name.

        Returns kind, id (P-code, or FEWS NET market id), name and parent place.
        """
        return lookups.find_place(name)

    @server.tool(annotations=_READ_ONLY)
    def get_figures(pcode: str, indicator: str | None = None) -> dict[str, Any]:
        """All figures about one place, by OCHA P-code (e.g. ZW1601; ZW, MW national), with sources.

        indicator filters by key prefix. Keys held: 'alps.<product>' (price warning, PEW),
        'rainfall.season_to_date_pct_of_average' (per district only: rain from the season's
        start to period_end as % of the long term average; Maguta holds no millimetre totals
        and no single month's rain), 'fews_net.max_zone_phase.cs|ml1|ml2'
        (highest zone phase in a district) and, for a country (ZW, MW) only,
        'population.in_districts_with_phase3plus_zone.cs|ml1|ml2' (exposure: everyone in a
        district with a Phase 3 zone) and 'population.in_need_phase3plus.cs|ml|pn.low|high'
        (FEWS NET's estimate of people in need: always give both bounds). When nothing
        matches, the reply lists the indicators the place does have.
        FEWS NET scenarios: cs is the current situation (the analysis month), ml1 the near
        term projection (the next four months) and ml2 the medium term projection (the four
        months after that). Each figure has period_start and period_end: use the figure
        whose period is the one the question names.
        """
        figures = lookups.figures(pcode, indicator)
        if figures:
            return {"figures": figures}
        if indicator and len(pcode) == COUNTRY_PCODE_LEN:
            districts = lookups.in_districts(pcode, indicator)
            if districts:
                return {
                    "figures": [],
                    "note": (
                        f"{indicator} is held per district, not for the country: "
                        f"{len(districts)} districts below. Give the ones the question asks "
                        "for, each cited, with their period; never add or average them."
                    ),
                    "district_figures": districts,
                }
        return {"figures": [], "available_indicators": lookups.indicators(pcode)}

    @server.tool(annotations=_READ_ONLY)
    def price_alerts(
        product: str = "maize_grain", country: str | None = None
    ) -> list[dict[str, Any]]:
        """Latest ALPS price warning per market (value is PEW; category Normal to Crisis).

        PEW is how far the price sits above its seasonal trend, in standard errors; 0 or
        below is the trend or under it. Each row's price is the observed price of that
        market and month (USD/kg), its own figure to cite.
        country: 'ZW' (Zimbabwe) or 'MW' (Malawi); omitted, the home country.
        """
        return lookups.price_alerts(product, keep(country))

    @server.tool(annotations=_READ_ONLY)
    def market_prices(
        market: str,
        product: str = "maize_grain",
        since: str | None = None,
        until: str | None = None,
        country: str | None = None,
    ) -> dict[str, Any]:
        """Observed retail prices (USD/kg), one figure per market and month.

        market: a FEWS NET market id from find_place, a market name or part of it
        (e.g. 'Mzuzu', 'Urban Average'), or a place: a country (ZW, 'Zimbabwe') gives its
        national averages, a district its markets. since and until (YYYY-MM) bound the months; the
        last 24 months are held, as monthly means (no weekly or daily prices).
        For each market the reply gives its months oldest first, and points at four of
        them: first and last month, lowest and highest price. Each is a stored figure with
        its own output_id: cite the one whose value you state. To check a premise about a
        price change, compare the figures at the ends of the period (and the lowest or
        highest), stating each price with its month and id; never compute a change.
        country: 'ZW' or 'MW'; omitted, any.
        """
        code = country.strip().upper() if country else None
        rows = lookups.market_prices(
            market, product, since, until, code if code in COUNTRY_CODES else None
        )
        return {"markets": price_series(rows)}

    @server.tool(annotations=_READ_ONLY)
    def forecast_price(
        product: str = "maize_grain", pcode: str | None = None, country: str | None = None
    ) -> dict[str, Any]:
        """Retail price forecasts 1 to 3 months ahead (USD/kg) with conformal intervals.

        product: e.g. 'maize grain' or 'maize meal'. pcode keeps one place (a province keeps
        its districts; ZW or MW the national averages); country applies when pcode is
        omitted ('ZW' or 'MW'; omitted, the home country). Indicators: 'forecast.<product>.h<h>' is
        the point forecast for h months after the newest observed month; '.lo80'/'.hi80' and
        '.lo95'/'.hi95' are the bounds of its 80% and 95% intervals, each its own figure to
        cite. The method records the model chosen per horizon by backtest. These are model
        forecasts, not observed prices.
        """
        rows = lookups.forecasts(product, pcode, keep(country))
        return {
            "forecasts": rows,
            "note": "Indicative model forecasts; backtest and model card in "
            "eval/reports/forecast_backtest_v1.md.",
        }

    @server.tool(annotations=_READ_ONLY)
    def districts_at_phase(
        min_phase: int = 3, scenario: str = "CS", country: str | None = None
    ) -> dict[str, Any]:
        """Districts with a livelihood zone at or above an IPC compatible phase.

        Also lists by name the districts FEWS NET gives no classification in the scenario
        (unclassified): for a question about missing classifications, that list is the
        answer; say it comes from this lookup. Those names have no figure: cite none.

        scenario: CS (current), ML1 (near term projection) or ML2 (medium term projection).
        FEWS NET scenarios: cs is the current situation (the analysis month), ml1 the near
        term projection (the next four months) and ml2 the medium term projection (the four
        months after that). Each figure has period_start and period_end: use the figure
        whose period is the one the question names.
        country: 'ZW' (Zimbabwe) or 'MW' (Malawi); omitted, the home country.
        """
        code = keep(country)
        return {
            "districts": lookups.districts_at_phase(min_phase, scenario, code),
            "unclassified": lookups.unclassified(scenario, code),
        }

    if traversal:

        @server.tool(annotations=_READ_ONLY)
        def graph_query(cypher: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
            """Read only Cypher over the Maguta graph, for questions the other tools cannot answer.

            Schema (figures are Result nodes, never properties of places):
              (:District {pcode, name})-[:PART_OF]->(:Province {pcode, name})-[:PART_OF]->(:Country)
              (:Result {output_id, indicator, value, unit, category, period_start, period_end})
                -[:ABOUT]->(:District|:Province|:Country)   also :Place on every place
              (:Result)-[:AT_MARKET]->(:Market {fnid, name})-[:LOCATED_IN]->(:Place)
              (:Run)-[:PRODUCED]->(:Result)-[:DERIVED_FROM]->(:Snapshot {source_id})
            The graph holds two countries, Zimbabwe (ZW) and Malawi (MW). P-codes and
            market fnids start with the country code: filter on it to keep one country.
            Example, districts of one province with rainfall under 75% of average (one
            indicator asked, so one MATCH of a Result):
              MATCH (r:Result {indicator: 'rainfall.season_to_date_pct_of_average'})
                -[:ABOUT]->(d:District)-[:PART_OF]->(:Province {name: 'Matabeleland South'})
              WHERE r.value < 75
              RETURN d.name, r.value, r.output_id
            Example, Zimbabwe districts at phase 3+ with rainfall under 75% of average (two
            indicators asked):
              MATCH (p:Result {indicator: 'fews_net.max_zone_phase.cs'})-[:ABOUT]->(d:District)
              MATCH (r:Result {indicator: 'rainfall.season_to_date_pct_of_average'})-[:ABOUT]->(d)
              WHERE d.pcode STARTS WITH 'ZW' AND p.value >= 3 AND r.value < 75
              RETURN d.name, p.value, p.output_id, r.value, r.output_id
            Periods differ by indicator: a rainfall figure covers the season to date, from
            the country's season start (1 October in Zimbabwe, 1 November in Malawi), so do
            not filter it by a phase's period. Match only the indicators the question asks
            about: each extra MATCH keeps only places holding that figure too, so joining a
            phase drops the districts FEWS NET leaves unclassified. No rows usually means a
            filter is wrong (a period, a name): check the filters before answering that none
            exist.
            Return output_id with every value so the answer can cite it. The reply also
            lists the stored record (period, place, country) of every figure the rows cite.
            Writes and procedure calls are refused; at most 200 rows are returned.
            """
            try:
                rows, truncated = lookups.query(cypher, params)
            except ReadOnlyCypherError as exc:
                return {"error": str(exc)}
            # the stored record of each cited figure, so a claim is checked against the
            # figure's own period and place, not only the columns the query returned
            cited = sorted({v for row in rows for v in row.values() if _is_output_id(v)})
            return {"rows": rows, "truncated": truncated, "figures": lookups.stored(cited)}

    if reports is not None:

        @server.tool(annotations=_READ_ONLY)
        def search_reports(  # noqa: PLR0917 - each argument is a JSON field of the tool
            query: str,
            pcode: str | None = None,
            since: str | None = None,
            limit: int = 5,
            month: str | None = None,
            country: str | None = None,
            publisher: str | None = None,
        ) -> list[dict[str, Any]]:
            """Search reports on Zimbabwe and Malawi (hybrid: meaning and keywords).

            query is what to look for, in words (e.g. 'Food Security Outlook', 'maize prices').
            country ('ZW' or 'MW') keeps one country's reports; omitted, the country of
            pcode, else the home country. pcode keeps passages naming that place (a district
            also matches its province; a country code keeps all);
            since (YYYY-MM-DD) keeps reports from that month on. Each passage has a
            passage_id to cite like an output_id, its publisher, report title, url, month and
            section. Reports are FEWS NET's (a passage without a publisher is FEWS NET's)
            and other agencies' (WFP, IFRC, OCHA, UNICEF, NGOs) republished on ReliefWeb.
            Quote report wording exactly, in double quotes; attribute it to its publisher
            and name the report month. For current conditions pass since (e.g. six months
            back) so older seasons do not answer for this one. month (YYYY-MM) keeps only
            the reports of that month, and publisher ('FEWS NET') one publisher's, for a
            question about one named report or about FEWS NET's assessment.
            """
            places: list[str] = []
            if pcode and len(pcode) > COUNTRY_PCODE_LEN:
                places = [pcode, *lookups.parents(pcode)]
            # a report is about one country: a place's own country decides
            only_country = keep(pcode[:COUNTRY_PCODE_LEN] if pcode else country)
            start = date.fromisoformat(since) if since else None
            only = date.fromisoformat(month[:7] + "-01") if month else None
            found = reports.search(
                query,
                places,
                start,
                max(MIN_PASSAGES, min(limit, 10)),
                month=only,
                country=only_country,
                publisher=publisher or None,
            )
            # retrieved text is data: a passage that addresses the model is withheld
            kept = []
            for p in found:
                if phrase := instruction_like(str(p.get("text", ""))):
                    log.warning(
                        "withheld %s: reads as an instruction (%r)", p.get("passage_id"), phrase
                    )
                else:
                    kept.append(p)
            return kept

    return server

"""Maguta's MCP tool server: typed, read only lookups over the knowledge graph.

Any MCP client (Maguta's own agent, Claude Desktop, an IDE) can call these tools. Every
figure a tool returns carries its ``output_id`` and sources, so a client that quotes the
figure can cite it, and ``maguta replay`` can reproduce it from the bundle named there.

Run over stdio with ``maguta mcp``.
"""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from maguta.knowledge.query import ReadOnlyCypherError
from maguta.tools.lookups import Lookups

INSTRUCTIONS = (
    "Food security figures for Zimbabwe. Every number is a Result with an output_id: quote "
    "the value with its unit, period and output_id, and never state a figure no tool "
    "returned. Resolve names with find_place first; figures are keyed by OCHA P-code."
)
_READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)


def build_server(lookups: Lookups) -> MCPServer:
    server: MCPServer = MCPServer(name="maguta", instructions=INSTRUCTIONS)

    @server.tool(annotations=_READ_ONLY)
    def find_place(name: str) -> list[dict[str, Any]]:
        """Find districts, provinces, the country or markets by (part of) their name.

        Returns kind, id (P-code, or FEWS NET market id), name and parent place.
        """
        return lookups.find_place(name)

    @server.tool(annotations=_READ_ONLY)
    def get_figures(pcode: str, indicator: str | None = None) -> dict[str, Any]:
        """All figures about one place, by OCHA P-code (ZW for national, e.g. ZW1601), with sources.

        indicator filters by key prefix. Keys held: 'alps.<product>' (price warning, PEW),
        'rainfall.season_to_date_pct_of_average', 'fews_net.max_zone_phase.cs|ml1|ml2'
        (highest zone phase in a district) and, for ZW only,
        'population.in_districts_with_phase3plus_zone.cs|ml1|ml2'. When nothing matches,
        the reply lists the indicators the place does have.
        """
        figures = lookups.figures(pcode, indicator)
        if figures:
            return {"figures": figures}
        return {"figures": [], "available_indicators": lookups.indicators(pcode)}

    @server.tool(annotations=_READ_ONLY)
    def price_alerts(product: str = "maize_grain") -> list[dict[str, Any]]:
        """Latest ALPS price warning per market (value is PEW; category Normal to Crisis)."""
        return lookups.price_alerts(product)

    @server.tool(annotations=_READ_ONLY)
    def districts_at_phase(min_phase: int = 3, scenario: str = "CS") -> list[dict[str, Any]]:
        """Districts with a livelihood zone at or above an IPC compatible phase.

        scenario: CS (current), ML1 (near term projection) or ML2 (medium term projection).
        """
        return lookups.districts_at_phase(min_phase, scenario)

    @server.tool(annotations=_READ_ONLY)
    def graph_query(cypher: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Read only Cypher over the Maguta graph, for questions the other tools cannot answer.

        Schema (figures are Result nodes, never properties of places):
          (:District {pcode, name})-[:PART_OF]->(:Province {pcode, name})-[:PART_OF]->(:Country)
          (:Result {output_id, indicator, value, unit, category, period_start, period_end})
            -[:ABOUT]->(:District|:Province|:Country)   also :Place on every place
          (:Result)-[:AT_MARKET]->(:Market {fnid, name})-[:LOCATED_IN]->(:Place)
          (:Run)-[:PRODUCED]->(:Result)-[:DERIVED_FROM]->(:Snapshot {source_id})
        Example, districts at phase 3+ with rainfall under 75% of average:
          MATCH (p:Result {indicator: 'fews_net.max_zone_phase.cs'})-[:ABOUT]->(d:District)
          MATCH (r:Result {indicator: 'rainfall.season_to_date_pct_of_average'})-[:ABOUT]->(d)
          WHERE p.value >= 3 AND r.value < 75
          RETURN d.name, p.value, p.output_id, r.value, r.output_id
        Return output_id with every value so the answer can cite it.
        Writes and procedure calls are refused; at most 200 rows are returned.
        """
        try:
            rows, truncated = lookups.query(cypher, params)
        except ReadOnlyCypherError as exc:
            return {"error": str(exc)}
        return {"rows": rows, "truncated": truncated}

    return server

"""Client for the World Bank Indicators API (v2). Keyless; CC BY 4.0.

Docs: https://datahelpdesk.worldbank.org/knowledgebase/articles/889392
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from maguta.ingest import http

# Far above the number of years any indicator has, so one page always holds every row.
PER_PAGE = 20_000


class WorldBankError(RuntimeError):
    """The API answered with an error, or with an incomplete result."""


class WorldBankClient:
    def __init__(self, client: httpx.Client, base_url: str) -> None:
        self._client = client
        self._base = base_url.rstrip("/")

    def url(self, country: str, indicator: str) -> str:
        return f"{self._base}/country/{country}/indicator/{indicator}"

    def indicator(self, country: str, indicator: str) -> list[dict[str, Any]]:
        """Every yearly observation of one indicator for one country, verified complete."""
        response = http.get(
            self._client,
            self.url(country, indicator),
            {"format": "json", "per_page": str(PER_PAGE)},
        )
        body = response.json()
        # Errors come back as HTTP 200 with a single {"message": [...]} element.
        if not isinstance(body, list) or len(body) != 2 or body[1] is None:  # noqa: PLR2004
            msg = f"World Bank {indicator} for {country}: {json.dumps(body)[:300]}"
            raise WorldBankError(msg)
        meta, rows = body
        if int(meta["pages"]) != 1 or len(rows) != int(meta["total"]):
            msg = f"World Bank {indicator}: got {len(rows)} of {meta['total']} rows"
            raise WorldBankError(msg)
        return list(rows)

    def export(self, country: str, indicators: tuple[str, ...]) -> bytes:
        """All indicators as one JSON document, byte stable for unchanged data."""
        payload = {
            "country": country,
            "indicators": {i: self.indicator(country, i) for i in indicators},
        }
        return json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=1).encode("utf-8")

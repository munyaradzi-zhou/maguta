"""ReliefWeb reports: situation reports, assessments and analysis from many agencies.

ReliefWeb (OCHA) republishes reports by WFP, IFRC, OCHA, UNICEF, NGOs and governments.
Its API (v2) needs an approved appname (``MAGUTA_RELIEFWEB_APPNAME``). Each country's
reports are their own source, ``reliefweb_<iso3>``, and each report is stored as one JSON
snapshot of the fields Maguta reads, keyed by its ReliefWeb address, so a report already
held is not stored again.

Only English reports in the formats that carry analysis are fetched, from ``first`` on.
Many reports are PDFs whose ReliefWeb page holds only a short summary; those are stored
too and the passage builder skips text too short to stand on its own.

Use: cite each report's own publisher and link its ReliefWeb page (ReliefWeb terms).
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from maguta.core.snapshot import SnapshotManifest, SnapshotStore
from maguta.country import Country
from maguta.ingest.http import MAX_ATTEMPTS, _is_transient

API_URL = "https://api.reliefweb.int/v2/reports"
FORMATS = ("Situation Report", "Assessment", "Analysis", "Evaluation and Lessons Learned")
FIELDS = (
    "title",
    "body",
    "date.created",
    "source.shortname",
    "source.name",
    "format.name",
    "url_alias",
)
PAGE = 200
LICENCE = (
    "Each report's own publisher, via ReliefWeb (https://reliefweb.int/terms-conditions); "
    "cite the publisher and link the ReliefWeb page"
)


def report_source(country: Country) -> str:
    return country.source("reliefweb")


class ReliefWebError(RuntimeError):
    """The ReliefWeb API refused the request (no or wrong appname) or answered oddly."""


@retry(
    retry=retry_if_exception(_is_transient),
    stop=stop_after_attempt(MAX_ATTEMPTS),
    wait=wait_exponential(multiplier=1, min=1, max=20),
    reraise=True,
)
def _post(client: httpx.Client, appname: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(API_URL, params={"appname": appname}, json=body)
    response.raise_for_status()
    data: dict[str, Any] = response.json()
    return data


def query(country: Country, first: date, offset: int = 0) -> dict[str, Any]:
    """The API request for one page of a country's reports from ``first`` on, oldest first."""
    return {
        "offset": offset,
        "limit": PAGE,
        "sort": ["date.created:asc", "id:asc"],
        "fields": {"include": list(FIELDS)},
        "filter": {
            "operator": "AND",
            "conditions": [
                {"field": "primary_country.iso3", "value": country.iso3.lower()},
                {"field": "language.code", "value": "en"},
                {"field": "format.name", "value": list(FORMATS), "operator": "OR"},
                {"field": "date.created", "value": {"from": f"{first.isoformat()}T00:00:00+00:00"}},
            ],
        },
    }


def record(item: dict[str, Any]) -> dict[str, Any]:
    """What is stored for one report: the fields passages and citations need."""
    fields = item.get("fields", {})
    sources = fields.get("source") or []
    return {
        "id": item.get("id"),
        "url": fields.get("url_alias") or f"https://reliefweb.int/node/{item.get('id')}",
        "title": fields.get("title", ""),
        "date": (fields.get("date") or {}).get("created", ""),
        "publisher": ", ".join(s.get("shortname") or s.get("name", "") for s in sources),
        "publisher_names": [s.get("name", "") for s in sources],
        "format": ", ".join(f.get("name", "") for f in fields.get("format") or []),
        "body": fields.get("body", ""),
    }


class ReliefWebReports:
    def __init__(self, client: httpx.Client, appname: str, country: Country) -> None:
        self._client = client
        self._appname = appname
        self.country = country
        self.source_id = report_source(country)

    def fetch(self, store: SnapshotStore, first: date) -> tuple[list[SnapshotManifest], int]:
        """Snapshot every report from ``first`` on not stored yet.

        Returns the new manifests and how many reports the API listed in all.
        """
        held = {m.url for m in store.list_manifests(self.source_id)}
        new: list[SnapshotManifest] = []
        offset, total = 0, None
        while total is None or offset < total:
            try:
                page = _post(self._client, self._appname, query(self.country, first, offset))
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code in {httpx.codes.FORBIDDEN, httpx.codes.UNAUTHORIZED}:
                    msg = "ReliefWeb refused the appname: check MAGUTA_RELIEFWEB_APPNAME"
                    raise ReliefWebError(msg) from exc
                raise
            if "totalCount" not in page:
                msg = f"unexpected ReliefWeb answer: {str(page)[:200]}"
                raise ReliefWebError(msg)
            total = int(page["totalCount"])
            items = page.get("data") or []
            for item in items:
                rec = record(item)
                if rec["url"] in held:
                    continue
                payload = json.dumps(rec, ensure_ascii=False, sort_keys=True).encode()
                new.append(
                    store.put(
                        payload,
                        source_id=self.source_id,
                        url=rec["url"],
                        suffix=".json",
                        media_type="application/json",
                        licence=LICENCE,
                    )
                )
                held.add(rec["url"])
            if not items:
                break
            offset += len(items)
        return new, total or 0

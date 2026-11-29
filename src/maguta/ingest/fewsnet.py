"""Client for the FEWS NET Data Warehouse (FDW) API.

Public FDW data can be read without an account, with two limits found while verifying the
API on 2026-11-29:

* JSON pagination is capped for anonymous users: any request reaching record 1,000
  (``offset + page_size > 999``) returns 403. Maguta does not slice queries to get around
  this; data that needs more goes through an account.
* The CSV export is unpaginated, but it is not always complete: for Zimbabwe market prices
  in September 2026 it returned 319 of the 1,243 records the API counts. IPC classification
  exports were complete (47,632 of 47,632).

So every CSV export is checked against the API's own record count before it is stored, and
an incomplete export is refused rather than silently analysed.

Docs: https://fdw.fews.net/en/docs/api/
"""

from __future__ import annotations

import csv
import io

import httpx

from maguta.ingest import http


class IncompleteExportError(RuntimeError):
    """A CSV export holds fewer records than the API reports for the same query."""


def count_csv_records(content: bytes) -> int:
    """Data records in a CSV payload (header excluded; quoted newlines handled)."""
    text = content.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text, newline=""))
    return max(sum(1 for row in reader if row) - 1, 0)


class FewsNetClient:
    """Read only access to public FDW endpoints."""

    def __init__(self, client: httpx.Client, base_url: str) -> None:
        self._client = client
        self._base = base_url.rstrip("/")

    def url(self, endpoint: str) -> str:
        return f"{self._base}/{endpoint.strip('/')}/"

    def count(self, endpoint: str, params: dict[str, str]) -> int:
        """Number of records the API holds for a query (one record requested)."""
        response = http.get(
            self._client, self.url(endpoint), {**params, "format": "json", "page_size": "1"}
        )
        return int(response.json()["count"])

    def export_csv(self, endpoint: str, params: dict[str, str]) -> httpx.Response:
        """Full CSV export of a query, verified to be complete."""
        expected = self.count(endpoint, params)
        response = http.get(self._client, self.url(endpoint), {**params, "format": "csv"})
        received = count_csv_records(response.content)
        if received != expected:
            msg = (
                f"FDW {endpoint} export returned {received:,} of {expected:,} records for "
                f"{params}; refusing a partial snapshot"
            )
            raise IncompleteExportError(msg)
        return response

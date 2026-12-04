"""Client for the FEWS NET Data Warehouse (FDW) API.

Findings from verifying the API on 2026-11-29 (anonymous and logged in):

* The ``count`` the API reports is the number of **raw** records. Exports aggregate weekly
  prices to monthly values by default, so they hold fewer rows than ``count`` (Zimbabwe
  prices, Sep 2026: 1,243 raw records, 319 monthly values). With ``schedule=Daily`` nothing
  is aggregated and an export holds exactly ``count`` records. IPC classifications are not
  aggregated, and their exports match ``count`` (47,632 of 47,632).
* Anonymous JSON pagination is capped: a request reaching record 1,000 returns 403. Maguta
  uses CSV exports instead, which are not capped.
* Very large exports time out at 60 s on the server, so long price histories are fetched
  one calendar year at a time (6 to 14 s each for Zimbabwe).
* Zimbabwe data is public: a login returned the same records. Maguta sends the optional
  login (HTTP Basic) when it is configured, since FDW shows some data only to registered
  users.
* Found 2026-12-04: anonymous CSV exports withhold FDW's newest records while the
  anonymous ``count`` still includes them. IPC phases for Zimbabwe came back 33,505 of
  33,506 and Zimbabwe's population in need 176 of 178; logged in, every export matched
  its count. The missing Malawi record was its national projection reported in November
  2026. So the completeness check is kept strict and the nightly job signs in.

Every export is checked against the API's record count before it is stored, so a short
export is refused rather than silently analysed. Exports must therefore not be aggregated.

Docs: https://fdw.fews.net/en/docs/api/
"""

from __future__ import annotations

import csv
import io

import httpx

from maguta.ingest import http


class IncompleteExportError(RuntimeError):
    """A CSV export holds a different number of records than the API reports."""


def count_csv_records(content: bytes) -> int:
    """Data records in a CSV payload (header excluded; quoted newlines handled)."""
    text = content.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text, newline=""))
    return max(sum(1 for row in reader if row) - 1, 0)


def _split_header(content: bytes) -> tuple[str, str]:
    text = content.decode("utf-8-sig")
    header, _, body = text.partition("\n")
    return header.rstrip("\r"), body


class FewsNetClient:
    """Read only access to FDW endpoints, with an optional login."""

    def __init__(self, client: httpx.Client, base_url: str, auth: httpx.Auth | None = None) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self._auth = auth

    def url(self, endpoint: str) -> str:
        return f"{self._base}/{endpoint.strip('/')}/"

    def _get(self, endpoint: str, params: dict[str, str]) -> httpx.Response:
        return http.get(self._client, self.url(endpoint), params, auth=self._auth)

    def count(self, endpoint: str, params: dict[str, str]) -> int:
        """Number of raw records the API holds for a query (one record requested)."""
        response = self._get(endpoint, {**params, "format": "json", "page_size": "1"})
        return int(response.json()["count"])

    def export_csv(self, endpoint: str, params: dict[str, str]) -> httpx.Response:
        """Full CSV export of a query, verified to hold every record."""
        expected = self.count(endpoint, params)
        response = self._get(endpoint, {**params, "format": "csv"})
        received = count_csv_records(response.content)
        if received != expected:
            msg = (
                f"FDW {endpoint} export returned {received:,} of {expected:,} records for "
                f"{params}; refusing it (aggregated or partial export)"
            )
            if self._auth is None and received < expected:
                msg += (
                    ". Anonymous exports withhold FDW's newest records while the count "
                    "includes them: set MAGUTA_FEWSNET_USERNAME and MAGUTA_FEWSNET_PASSWORD"
                )
            raise IncompleteExportError(msg)
        return response

    def export_csv_by_year(
        self, endpoint: str, params: dict[str, str], first_year: int, last_year: int
    ) -> bytes:
        """One verified export per calendar year, joined into a single CSV (UTF-8, no BOM)."""
        header: str | None = None
        bodies: list[str] = []
        for year in range(first_year, last_year + 1):
            window = {**params, "start_date": f"{year}-01-01", "end_date": f"{year}-12-31"}
            year_header, body = _split_header(self.export_csv(endpoint, window).content)
            if header is None:
                header = year_header
            elif year_header != header:
                msg = f"FDW {endpoint} columns changed in {year}; refusing to join exports"
                raise IncompleteExportError(msg)
            bodies.append(body if not body or body.endswith("\n") else body + "\n")
        return ((header or "") + "\n" + "".join(bodies)).encode("utf-8")

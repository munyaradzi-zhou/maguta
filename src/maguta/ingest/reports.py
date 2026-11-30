"""FEWS NET country reports: outlooks, outlook updates and key message updates.

FEWS NET publishes one report a month per country at a predictable address,
``/southern-africa/<country>/<type>/<month>-<year>`` (zimbabwe, malawi). Each country's
reports are their own source, ``fewsnet_reports_<iso3>``. The country page lists only the
latest few, and its archive pages (``?page=``) are disallowed by robots.txt, so reports
are found by trying each month's candidate addresses in turn. Requests are spaced
``delay_s`` apart (5 s, the site's crawl delay for other agents) and reports already
in the snapshot store are not fetched again.

Use is governed by the FEWS NET data and information use and attribution policy: cite
FEWS NET and link the report, and do not imply endorsement.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date

import httpx

from maguta.core.snapshot import SnapshotManifest, SnapshotStore
from maguta.country import ZIMBABWE, Country
from maguta.ingest.http import get


def report_source(country: Country) -> str:
    return country.source("fewsnet_reports")


def base_url(country: Country) -> str:
    return f"https://fews.net/{country.fewsnet_region}/{country.fewsnet_slug}"


SOURCE_ID = report_source(ZIMBABWE)
BASE_URL = base_url(ZIMBABWE)
# In the order a month is most likely to hold them; a month has at most one report.
REPORT_TYPES = ("key-message-update", "food-security-outlook-update", "food-security-outlook")
LICENCE = (
    "FEWS NET data and information use and attribution policy "
    "(https://help.fews.net/fdp/data-and-information-use-and-attribution-policy)"
)
MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)


@dataclass(frozen=True)
class ReportRef:
    kind: str
    month: date  # first day of the report month
    country: Country = ZIMBABWE

    @property
    def url(self) -> str:
        slug = f"{MONTHS[self.month.month - 1]}-{self.month.year}"
        return f"{base_url(self.country)}/{self.kind}/{slug}"


def months(first: date, last: date) -> Iterator[date]:
    """First days of each month from ``first`` to ``last`` inclusive, newest first."""
    year, month = last.year, last.month
    while (year, month) >= (first.year, first.month):
        yield date(year, month, 1)
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)


class FewsNetReports:
    def __init__(
        self,
        client: httpx.Client,
        delay_s: float = 5.0,
        sleep: Callable[[float], None] = time.sleep,
        country: Country = ZIMBABWE,
    ) -> None:
        self._client = client
        self.country = country
        self.source_id = report_source(country)
        self._delay_s = delay_s
        self._sleep = sleep
        self._requests = 0
        self.forbidden: list[str] = []  # report pages the site refused (403), skipped

    def _get(self, url: str) -> httpx.Response | None:
        if self._requests:
            self._sleep(self._delay_s)
        self._requests += 1
        try:
            return get(self._client, url)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == httpx.codes.NOT_FOUND:
                return None
            if exc.response.status_code == httpx.codes.FORBIDDEN:
                # one page withheld (Malawi, August 2025 outlook update), not a block: the
                # next request is served. Recorded and treated as absent.
                self.forbidden.append(url)
                return None
            raise

    def fetch(
        self, store: SnapshotStore, first: date, last: date
    ) -> tuple[list[SnapshotManifest], int]:
        """Snapshot every report from ``first`` to ``last`` not stored yet.

        Returns the new manifests and how many months had no report.
        """
        held = {m.url for m in store.list_manifests(self.source_id)}
        new: list[SnapshotManifest] = []
        empty = 0
        for month in months(first, last):
            refs = [ReportRef(kind, month, self.country) for kind in REPORT_TYPES]
            if any(r.url in held for r in refs):
                continue
            for ref in refs:
                response = self._get(ref.url)
                if response is not None:
                    new.append(
                        store.put(
                            response.content,
                            source_id=self.source_id,
                            url=ref.url,
                            suffix=".html",
                            media_type=response.headers.get("content-type"),
                            licence=LICENCE,
                        )
                    )
                    break
            else:
                empty += 1
        return new, empty

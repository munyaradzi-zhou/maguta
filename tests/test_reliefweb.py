"""ReliefWeb reports: API paging and snapshots, Markdown parsing, publisher in passages,
search and the claim ledger. The API runs over a mock transport; Qdrant runs in process."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
import pytest

from maguta.briefs.html import lineage
from maguta.core.snapshot import SnapshotStore
from maguta.country import MALAWI, ZIMBABWE
from maguta.ingest.reliefweb import (
    API_URL,
    ReliefWebError,
    ReliefWebReports,
    query,
    record,
    report_source,
)
from maguta.ingest.sources import Access, get_source
from maguta.knowledge.reports import (
    build_reliefweb_passages,
    parse_reliefweb,
    passages,
    place_matcher,
)
from maguta.verify.ledger import _premise
from tests.test_reports import _corpus, _index

APPNAME = "test-app"
BODY = "\n".join(
    [
        "## Situation overview",
        "",
        " ".join(["Cholera cases rose in Chiredzi district after the first rains."] * 6),
        "",
        "**Needs**",
        "",
        "- Safe water in [Chiredzi](https://example.org) and Mwenezi.",
        "- Oral rehydration points in markets.",
        "",
        " ".join(["Partners scaled up water trucking in Masvingo province."] * 4),
    ]
)


def item(n: int, url: str | None = None, body: str = BODY) -> dict[str, Any]:
    return {
        "id": n,
        "fields": {
            "title": f"Zimbabwe: Cholera Outbreak, Situation Report No. {n}",
            "body": body,
            "date": {"created": "2026-11-26T08:00:00+00:00"},
            "source": [{"shortname": "IFRC", "name": "International Federation of Red Cross"}],
            "format": [{"name": "Situation Report"}],
            "url_alias": url or f"https://reliefweb.int/report/zimbabwe/sitrep-{n}",
        },
    }


def _client(pages: list[dict[str, Any]], seen: list[dict[str, Any]]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).startswith(API_URL)
        assert request.url.params["appname"] == APPNAME
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(200, json=pages[len(seen) - 1])

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_each_country_has_its_own_reliefweb_source() -> None:
    assert report_source(ZIMBABWE) == "reliefweb_zwe"
    assert get_source("reliefweb_mwi").access is Access.RELIEFWEB


def test_query_asks_for_one_countrys_english_analysis_from_a_date() -> None:
    q = query(MALAWI, date(2025, 1, 1), offset=200)
    conditions = {c["field"]: c["value"] for c in q["filter"]["conditions"]}
    assert conditions["primary_country.iso3"] == "mwi"
    assert conditions["language.code"] == "en"
    assert "Situation Report" in conditions["format.name"]
    assert conditions["date.created"]["from"].startswith("2025-01-01")
    assert q["offset"] == 200
    assert "body" in q["fields"]["include"]


def test_fetch_pages_through_and_skips_reports_already_held(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    held = item(1)
    store.put(
        json.dumps(record(held)).encode(),
        source_id="reliefweb_zwe",
        url=held["fields"]["url_alias"],
        suffix=".json",
    )
    seen: list[dict[str, Any]] = []
    pages = [
        {"totalCount": 3, "data": [held, item(2)]},
        {"totalCount": 3, "data": [item(3)]},
    ]
    with _client(pages, seen) as client:
        new, listed = ReliefWebReports(client, APPNAME, ZIMBABWE).fetch(store, date(2025, 1, 1))
    assert listed == 3
    assert [m.url.rsplit("-", 1)[1] for m in new] == ["2", "3"]
    assert [b["offset"] for b in seen] == [0, 2]
    stored = json.loads(store.read_bytes(new[0].snapshot_id))
    assert stored["publisher"] == "IFRC"
    assert stored["format"] == "Situation Report"


def test_a_refused_appname_says_which_setting_to_check(tmp_path: Path) -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(403)))
    with pytest.raises(ReliefWebError, match="MAGUTA_RELIEFWEB_APPNAME"):
        ReliefWebReports(client, APPNAME, ZIMBABWE).fetch(SnapshotStore(tmp_path), date(2025, 1, 1))


def test_markdown_body_becomes_sections_of_plain_paragraphs() -> None:
    report = parse_reliefweb(json.dumps(record(item(7))).encode(), "snp_rw")
    assert report is not None
    assert [s.title for s in report.sections] == ["Situation overview", "Needs"]
    needs = report.sections[1].blocks
    assert needs[0] == "Safe water in Chiredzi and Mwenezi."  # link text kept, markup gone
    assert needs[1] == "Oral rehydration points in markets."
    assert report.publisher == "IFRC"
    assert report.kind == "situation-report"
    assert report.month == date(2026, 11, 1)


def test_a_summary_line_for_a_pdf_is_not_indexed() -> None:
    short = record(item(8, body="Full report attached as PDF."))
    assert parse_reliefweb(json.dumps(short).encode(), "snp_short") is None


def test_passages_carry_their_publisher_and_places(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    store.put(
        json.dumps(record(item(9))).encode(),
        source_id="reliefweb_zwe",
        url="https://reliefweb.int/report/zimbabwe/sitrep-9",
        suffix=".json",
    )
    store.put(
        json.dumps(record(item(10, body="See PDF."))).encode(),
        source_id="reliefweb_zwe",
        url="https://reliefweb.int/report/zimbabwe/sitrep-10",
        suffix=".json",
    )
    fews = record(item(12))
    fews["publisher"] = "FEWS NET"  # republished on ReliefWeb; held from fews.net already
    store.put(
        json.dumps(fews).encode(),
        source_id="reliefweb_zwe",
        url="https://reliefweb.int/report/zimbabwe/fews-12",
        suffix=".json",
    )
    admin1 = pd.DataFrame([{"name": "Masvingo", "pcode": "ZW18"}])
    admin2 = pd.DataFrame([{"name": "Chiredzi", "pcode": "ZW1802"}])
    found, short = build_reliefweb_passages(store, admin1, admin2, ZIMBABWE)
    assert short == 2  # the PDF summary and FEWS NET's own report
    assert found
    assert {p.publisher for p in found} == {"IFRC"}
    assert any("ZW1802" in p.places for p in found)
    assert found[0].payload()["publisher"] == "IFRC"
    assert found[0].indexed_text().startswith("IFRC: Zimbabwe: Cholera Outbreak")


def test_search_keeps_one_publisher_and_older_passages_count_as_fews_net() -> None:
    report = parse_reliefweb(json.dumps(record(item(11))).encode(), "snp_rw11")
    assert report is not None
    ifrc = passages(report, place_matcher({"Chiredzi": "ZW1802"}), "ZW")
    index, _ = _index([*_corpus(), *ifrc])
    fews = index.search("cholera rains", limit=10, publisher="FEWS NET")
    assert fews
    assert all(h.get("publisher") == "FEWS NET" for h in fews)
    theirs = index.search("cholera rains", limit=10, publisher="IFRC")
    assert {h["publisher"] for h in theirs} == {"IFRC"}
    assert index.search("cholera", limit=1)[0]["publisher"] == "IFRC"


def test_the_ledger_judges_a_passage_under_its_own_publisher() -> None:
    passage = {"text": "Cases rose.", "report": "Sitrep 3", "month": "2026-11-01"}
    assert _premise(passage).startswith("FEWS NET, Sitrep 3 (November 2026)")
    assert _premise({**passage, "publisher": "IFRC"}).startswith("IFRC, Sitrep 3")


def test_a_passage_lineage_card_names_its_publisher() -> None:
    passage = {"passage_id": "psg_1", "report": "DREF", "month": "2026-07-01", "url": "u"}
    assert ">FEWS NET</a>" in lineage(passage)  # unrecorded: an older index, FEWS NET's
    assert ">IFRC, via ReliefWeb</a>" in lineage({**passage, "publisher": "IFRC"})


def test_a_lineage_card_writes_whole_numbers_as_a_reader_would() -> None:
    figure = {"output_id": "res_1", "value": 1500000.0, "unit": "people", "indicator": "x"}
    card = lineage(figure)
    assert "1,500,000 people" in card
    assert "1500000.0" not in card

"""FEWS NET reports: discovery and snapshots, passages, hybrid index, search tool, quotes.

Qdrant runs in process (``QdrantClient(":memory:")``) and embeddings come from a hashing
stub, so no service or key is needed; the Azure embedder is tested over a mock transport.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import math
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pandas as pd
import pytest
import respx
from qdrant_client import QdrantClient
from typer.testing import CliRunner

from maguta import cli
from maguta.agent.azure import AzureEmbedder, ModelNotConfiguredError
from maguta.agent.lookup import LookupAgent, check_answer
from maguta.config import Settings, get_settings
from maguta.core.snapshot import SnapshotStore
from maguta.ingest.reports import SOURCE_ID, FewsNetReports, ReportRef, months
from maguta.knowledge.reports import (
    PASSAGE_WORDS,
    ReportIndex,
    ReportParseError,
    bm25_document,
    bm25_query,
    build_passages,
    parse_report,
    passages,
    place_matcher,
)
from maguta.tools.server import build_server
from tests.staging_fixtures import populate_store
from tests.test_agent import ScriptedModel, StubLookups, _text, _tool

URL = "https://fews.net/southern-africa/zimbabwe/key-message-update/september-2026"
LONG = " ".join(["Maize stocks are low in deficit areas."] * 30)  # 210 words


def report_html(*sections: tuple[str, list[str]], title: str = "Crisis outcomes likely") -> str:
    body = "".join(
        "<fews-report-section-title>"
        f"{name}<fews-copy-link>Copy section link</fews-copy-link>"
        "</fews-report-section-title><fews-styled-text>"
        + "".join(
            f"<p>{b}</p>" if i % 2 else f"<ul><li>{b}</li></ul>" for i, b in enumerate(blocks)
        )
        + "</fews-styled-text>"
        for name, blocks in sections
    )
    return (
        "<html><head><script>var x = 1;</script></head><body><nav><p>Menu</p></nav>"
        f"<main><h1>{title}</h1><fews-iframe>map</fews-iframe>{body}</main>"
        "<footer><p>Footer</p></footer></body></html>"
    )


PAGE = report_html(
    (
        "Key Messages",
        [
            "Crisis (IPC Phase 3) outcomes are likely in Beitbridge Urban and Gwanda.",
            "Retail maize prices in deficit areas were roughly double those in surplus areas.",
        ],
    ),
    ("Annex 2: FEWS NET&#x2019;s analytical approach explained", ["Boilerplate method text here."]),
    ("Food security context", ["Rainfall in Matabeleland South was well below average."]),
)
NAMES = {
    "Beitbridge": "ZW1601",
    "Beitbridge Urban": "ZW1622",
    "Gwanda": "ZW1604",
    "Matabeleland South": "ZW16",
}


class HashEmbedder:
    """Deterministic bag of words vectors: similar wording, similar vector."""

    name = "hash"
    dimensions = 64

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls += 1
        out = []
        for text in texts:
            v = [0.0] * self.dimensions
            for word in text.lower().split():
                v[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dimensions] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


# ---------- discovery and snapshots ----------
def test_report_urls_and_months() -> None:
    assert ReportRef("key-message-update", date(2026, 9, 1)).url == URL
    assert list(months(date(2025, 11, 1), date(2026, 2, 1))) == [
        date(2026, 2, 1),
        date(2026, 1, 1),
        date(2025, 12, 1),
        date(2025, 11, 1),
    ]


def test_fetch_tries_each_type_spaces_requests_and_skips_held(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    sleeps: list[float] = []
    base = "https://fews.net/southern-africa/zimbabwe"
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{base}/key-message-update/september-2026").respond(200, text=PAGE)
        mock.get(f"{base}/food-security-outlook/august-2026").respond(200, text=PAGE + " ")
        mock.get(url__regex=r".*").respond(404)
        with httpx.Client() as client:
            reports = FewsNetReports(client, delay_s=5, sleep=sleeps.append)
            new, empty = reports.fetch(store, date(2026, 7, 1), date(2026, 9, 1))
            assert [m.url.rsplit("/", 2)[-2] for m in new] == [
                "key-message-update",
                "food-security-outlook",
            ]
            assert empty == 1  # July: three misses
            assert len(mock.calls) == 1 + 3 + 3  # Sept hit first try; Aug third; July none
            assert sleeps == [5] * (len(mock.calls) - 1)
            again, _ = FewsNetReports(client, delay_s=0).fetch(
                store, date(2026, 8, 1), date(2026, 9, 1)
            )
            assert again == []  # both months held: no request
            assert len(mock.calls) == 7
    manifest = new[0]
    assert manifest.source_id == SOURCE_ID
    assert "attribution policy" in (manifest.licence or "")


def test_fetch_raises_on_server_errors(tmp_path: Path) -> None:
    with respx.mock() as mock, httpx.Client() as client:
        mock.get(url__regex=r".*").respond(500)
        with pytest.raises(httpx.HTTPStatusError):
            FewsNetReports(client, delay_s=0).fetch(
                SnapshotStore(tmp_path), date(2026, 9, 1), date(2026, 9, 1)
            )


# ---------- parsing and passages ----------
def test_parse_report_keeps_sections_and_drops_page_chrome() -> None:
    report = parse_report(PAGE, URL, "snp_1")
    assert report.title == "Crisis outcomes likely"
    assert report.kind == "key-message-update"
    assert report.month == date(2026, 9, 1)
    assert [s.title for s in report.sections] == [
        "Key Messages",
        "Annex 2: FEWS NET\u2019s analytical approach explained",
        "Food security context",
    ]
    text = " ".join(b for s in report.sections for b in s.blocks)
    assert "Copy section link" not in text
    assert "Menu" not in text
    assert "Footer" not in text
    assert "map" not in text


def test_pages_without_sections_are_refused() -> None:
    with pytest.raises(ReportParseError, match="no report sections"):
        parse_report("<main><h1>Not found</h1></main>", URL, "snp_1")


def test_passages_respect_sections_size_places_and_boilerplate() -> None:
    page = report_html(
        ("Key Messages", [LONG, LONG, "Short tail about Gwanda only."]),
        *[
            ("Seasonal calendar", ["A calendar repeated in every report."]),
            ("Context", ["Two words"]),
        ],
    )
    items = passages(parse_report(page, URL, "snp_1"), place_matcher(NAMES))
    assert [p.section for p in items] == ["Key Messages", "Key Messages", "Key Messages"]
    assert all(len(p.text.split()) <= PASSAGE_WORDS + 30 for p in items)  # whole blocks only
    assert items[-1].places == ("ZW1604",)
    first = passages(parse_report(PAGE, URL, "snp_1"), place_matcher(NAMES))
    assert first[0].places == ("ZW1604", "ZW1622")  # Beitbridge Urban is not also Beitbridge
    assert {p.section for p in first} == {"Key Messages", "Food security context"}
    assert first[0].passage_id.startswith("psg_")
    assert (
        first[0].passage_id
        == passages(parse_report(PAGE, URL, "snp_1"), place_matcher(NAMES))[0].passage_id
    )
    assert (
        first[0].passage_id
        != passages(parse_report(PAGE, URL, "snp_2"), place_matcher(NAMES))[0].passage_id
    )


def test_bm25_weights_saturate_and_normalise_by_length() -> None:
    one = bm25_document("maize maize maize prices", avg_len=4)
    weights = dict(zip(one.indices, one.values, strict=True))
    assert len(weights) == 2
    assert max(weights.values()) < 3  # three mentions count less than three times one
    short = bm25_document("maize", avg_len=10)
    long = bm25_document("maize " + "rain " * 30, avg_len=10)
    maize = short.indices[0]
    assert short.values[0] > long.values[long.indices.index(maize)]  # longer text, lower weight
    query = bm25_query("the maize prices")
    assert len(query.indices) == 2  # stopword dropped
    assert set(query.values) == {1.0}


# ---------- index ----------
def _index(items: Sequence[Any]) -> tuple[ReportIndex, HashEmbedder]:
    embedder = HashEmbedder()
    index = ReportIndex(QdrantClient(":memory:"), embedder)
    index.build(list(items))
    return index, embedder


def _corpus() -> list[Any]:
    pages = [
        ("key-message-update/september-2026", "Maize prices doubled in Beitbridge Urban markets."),
        (
            "food-security-outlook/october-2026",
            "Rainfall was well below average in Gwanda district.",
        ),
        (
            "food-security-outlook/june-2024",
            "Livestock conditions in Gwanda were poor after drought.",
        ),
    ]
    items = []
    for path, text in pages:
        page = report_html(("Key Messages", [text]))
        items += passages(
            parse_report(
                page, f"https://fews.net/southern-africa/zimbabwe/{path}", "snp_" + path[-4:]
            ),
            place_matcher(NAMES),
        )
    return items


def test_hybrid_search_ranks_place_and_date_filters() -> None:
    index, embedder = _index(_corpus())
    hits = index.search("maize prices", limit=3)
    assert "Maize prices doubled" in hits[0]["text"]
    assert hits[0]["url"].endswith("september-2026")
    gwanda = index.search("conditions", places=["ZW1604"])
    assert {h["month"] for h in gwanda} == {"2026-10-01", "2024-06-01"}
    recent = index.search("Gwanda", places=["ZW1604"], since=date(2025, 1, 1))
    assert [h["month"] for h in recent] == ["2026-10-01"]
    assert embedder.calls == 1 + 3  # one build batch, one per query


def test_month_keeps_one_reports_passages() -> None:
    index, _ = _index(_corpus())
    months = {p["month"] for p in index.search("maize", limit=10)}
    one = sorted(months)[0]
    hits = index.search("maize", limit=10, month=date.fromisoformat(one))
    assert hits
    assert {h["month"] for h in hits} == {one}


def test_rebuilding_replaces_the_collection() -> None:
    index, _ = _index(_corpus())
    assert index.build(_corpus()[:1]) == 1
    assert len(index.search("Gwanda maize rainfall", limit=10)) == 1
    assert index.build([]) == 0


def test_build_passages_reads_latest_snapshot_per_report(tmp_path: Path) -> None:
    store = SnapshotStore(tmp_path)
    store.put(PAGE.encode(), source_id=SOURCE_ID, url=URL, suffix=".html")
    newer = PAGE.replace("Gwanda", "Gwanda district")
    store.put(newer.encode(), source_id=SOURCE_ID, url=URL, suffix=".html")
    store.put(
        b"<main>gone</main>",
        source_id=SOURCE_ID,
        url=URL.replace("september", "march"),
        suffix=".html",
    )
    admin1 = pd.DataFrame({"pcode": ["ZW16"], "name": ["Matabeleland South"]})
    admin2 = pd.DataFrame({"pcode": ["ZW1604"], "name": ["Gwanda"], "admin1_pcode": ["ZW16"]})
    items, skipped = build_passages(store, admin1, admin2)
    assert skipped == [URL.replace("september", "march")]
    assert any("Gwanda district" in p.text for p in items)
    assert {p.url for p in items} == {URL}


# ---------- search tool and quotes ----------
class PlaceStub(StubLookups):
    def parents(self, pcode: str) -> list[str]:
        return ["ZW16"] if pcode.startswith("ZW16") else []


def test_search_reports_tool_widens_a_district_to_its_province() -> None:
    index, _ = _index(
        _corpus()
        + passages(
            parse_report(PAGE, URL.replace("september", "may"), "snp_x"), place_matcher(NAMES)
        )
    )
    model = ScriptedModel(
        [_tool("search_reports", {"query": "rainfall", "pcode": "ZW1601"}), _text("None.")]
    )
    LookupAgent(build_server(PlaceStub(), index), model).answer("Rainfall near Beitbridge?")
    reply = json.loads(next(m for m in model.seen[-1] if m["role"] == "tool")["content"])
    assert reply, "the province passage matches"
    assert all("ZW16" in h["places"] or "ZW1601" in h["places"] for h in reply)


def test_search_reports_for_the_whole_country_is_not_filtered() -> None:
    index, _ = _index(_corpus())
    model = ScriptedModel(
        [_tool("search_reports", {"query": "rainfall", "pcode": "ZW"}), _text("None.")]
    )
    LookupAgent(build_server(PlaceStub(), index), model).answer("Rainfall in Zimbabwe?")
    reply = json.loads(next(m for m in model.seen[-1] if m["role"] == "tool")["content"])
    assert len(reply) >= 3  # passages name districts and provinces, never ZW itself


def test_search_reports_description_says_what_query_is() -> None:
    # A description that opened with country and never named query led gpt-4.1-mini to call
    # the tool without one (a failed call) on every report question: 0 of 15.
    index, _ = _index(_corpus())
    tools = asyncio.run(build_server(StubLookups(), index).list_tools())
    tool = next(t for t in tools if t.name == "search_reports")
    assert tool.input_schema["required"] == ["query"]
    lines = (tool.description or "").split("\n")
    assert next(line for line in lines[1:] if line.strip()).strip().startswith("query is")


def test_server_without_an_index_has_no_search_tool() -> None:
    names = {t.name for t in asyncio.run(build_server(StubLookups()).list_tools())}
    assert "search_reports" not in names


def test_quotes_must_appear_in_a_returned_passage() -> None:
    passage = {
        "passage_id": "psg_0123456789abcdef",
        "output_id": "psg_0123456789abcdef",
        "text": "Retail maize prices in deficit areas were roughly double those in surplus areas.",
    }
    seen = {passage["output_id"]: passage}
    ok = (
        'FEWS NET says "retail maize prices in deficit areas were roughly double" '
        "[psg_0123456789abcdef]."
    )
    assert check_answer(ok, seen) == []
    altered = 'FEWS NET says "maize prices tripled in deficit areas" [psg_0123456789abcdef].'
    assert any("quotes words no passage contains" in p for p in check_answer(altered, seen))
    short = 'It was "roughly double" [psg_0123456789abcdef].'
    assert check_answer(short, seen) == []  # two words: a phrase, not a quotation


def test_agent_cites_a_passage_from_the_tool() -> None:
    index, _ = _index(_corpus())
    model = ScriptedModel([_tool("search_reports", {"query": "maize prices"}), _text("pending")])
    agent = LookupAgent(build_server(StubLookups(), index), model)
    hit = index.search("maize prices", limit=1)[0]
    model._turns[-1] = _text(f'FEWS NET reports that "{hit["text"][:40]}" [{hit["passage_id"]}].')
    answer = agent.answer("maize prices?")
    assert answer.verified, answer.problems
    assert answer.cited == (hit["passage_id"],)
    assert answer.figures[hit["passage_id"]]["url"] == hit["url"]


# ---------- Azure embedder ----------
def _settings(**values: Any) -> Settings:
    return Settings(_env_file=None, **values)


def test_embedder_needs_a_deployment() -> None:
    with pytest.raises(ModelNotConfiguredError, match="EMBEDDING_DEPLOYMENT"):
        AzureEmbedder(_settings(azure_openai_endpoint="https://x", azure_openai_api_key="k"))


def test_embedder_requests_shortened_vectors_in_order() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        data = [{"object": "embedding", "index": i, "embedding": [float(i)] * 3} for i in (1, 0)]
        usage = {"prompt_tokens": 9, "total_tokens": 9}
        return httpx2.Response(
            200, json={"object": "list", "data": data, "model": "m", "usage": usage}
        )

    settings = _settings(
        azure_openai_endpoint="https://example.openai.azure.com/",
        azure_openai_api_key="test-key",
        azure_openai_embedding_deployment="embed-large",
        embedding_dimensions=3,
    )
    embedder = AzureEmbedder(settings, transport=httpx2.MockTransport(handler))
    assert embedder.embed(["a", "b"]) == [[0.0] * 3, [1.0] * 3]
    assert (sent[0]["model"], sent[0]["input"], sent[0]["dimensions"]) == (
        "embed-large",
        ["a", "b"],
        3,
    )
    assert embedder.tokens == 9


# ---------- CLI ----------
def test_cli_index_builds_from_stored_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAGUTA_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    store = populate_store(tmp_path)
    runner = CliRunner()
    assert runner.invoke(cli.app, ["build"]).exit_code == 0
    assert runner.invoke(cli.app, ["index"]).exit_code == 1  # no reports yet
    store.put(PAGE.encode(), source_id=SOURCE_ID, url=URL, suffix=".html")
    embedder = HashEmbedder()
    embedder.tokens = 0  # type: ignore[attr-defined]
    monkeypatch.setattr(cli, "AzureEmbedder", lambda _settings: embedder)
    monkeypatch.setattr(cli, "QdrantClient", lambda **_: QdrantClient(":memory:"))
    out = runner.invoke(cli.app, ["index"])
    assert out.exit_code == 0, out.output
    assert "indexed 2 passages from 1 reports" in out.output
    get_settings.cache_clear()


# ---------- a second country ----------
def test_malawi_reports_are_their_own_source_and_skip_withheld_pages(tmp_path: Path) -> None:
    from maguta.country import MALAWI  # noqa: PLC0415

    ref = ReportRef("food-security-outlook", date(2026, 10, 1), MALAWI)
    assert ref.url == "https://fews.net/southern-africa/malawi/food-security-outlook/october-2026"
    store = SnapshotStore(tmp_path)
    base = "https://fews.net/southern-africa/malawi"
    with respx.mock(assert_all_called=False) as mock, httpx.Client() as client:
        mock.get(f"{base}/key-message-update/september-2026").respond(403)
        mock.get(f"{base}/food-security-outlook-update/september-2026").respond(200, text=PAGE)
        mock.get(url__regex=r".*").respond(404)
        fetcher = FewsNetReports(client, delay_s=0, country=MALAWI)
        new, _ = fetcher.fetch(store, date(2026, 9, 1), date(2026, 9, 1))
    assert [m.source_id for m in new] == ["fewsnet_reports_mwi"]
    assert fetcher.forbidden == [f"{base}/key-message-update/september-2026"]
    assert store.list_manifests(SOURCE_ID) == []  # Zimbabwe's source is untouched


def test_search_keeps_one_country_and_older_passages_count_as_zimbabwe() -> None:
    zimbabwe = _corpus()
    page = report_html(("Key Messages", ["Maize prices rose in Nsanje district markets."]))
    malawi = passages(
        parse_report(
            page,
            "https://fews.net/southern-africa/malawi/key-message-update/september-2026",
            "snp_mw",
        ),
        place_matcher({"Nsanje": "MW311"}),
        "MW",
    )
    assert malawi[0].payload()["country"] == "MW"
    index, _ = _index([*zimbabwe, *malawi])
    assert {h["country"] for h in index.search("maize prices", limit=10, country="MW")} == {"MW"}
    assert {h["country"] for h in index.search("maize prices", limit=10, country="ZW")} == {"ZW"}
    assert {h["country"] for h in index.search("maize prices", limit=10)} == {"ZW", "MW"}
    # an index built before passages carried a country: its passages are Zimbabwe's
    legacy = [dataclasses.replace(p) for p in zimbabwe]
    old, _ = _index(legacy)
    for point in old._client.scroll(old._collection, limit=100)[0]:
        old._client.delete_payload(old._collection, ["country"], points=[point.id])
    assert old.search("maize", limit=10, country="ZW")
    assert old.search("maize", limit=10, country="MW") == []

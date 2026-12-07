"""Report passages and the hybrid search index over them (Qdrant).

A report page becomes sections of text blocks (paragraphs and list items under each
section title), then passages of about ``PASSAGE_WORDS`` words that never cross a
section. Each passage keeps its report, section, month, the places it names, and the
snapshot it came from, and has a content derived id (``psg_``) like a Result.

Search is hybrid: a dense vector (Azure OpenAI embeddings) and a sparse BM25 vector
(term frequencies with length normalisation here, inverse document frequency applied by
Qdrant) each retrieve candidates, and reciprocal rank fusion merges the two lists. A
place filter keeps passages naming that place, or its province when asked for a district.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
import zlib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from typing import Any, Protocol

import pandas as pd
from qdrant_client import QdrantClient
from qdrant_client import models as qm

from maguta.core.snapshot import SnapshotManifest, SnapshotStore
from maguta.country import ZIMBABWE, Country
from maguta.ingest.reliefweb import report_source as reliefweb_source
from maguta.ingest.reports import MONTHS, months, report_source

PASSAGE_WORDS = 180
COLLECTION = "fewsnet_reports"
MIN_PASSAGE_WORDS = 5
# Annexes repeated word for word in every report; indexing them only adds duplicates.
_BOILERPLATE_RE = re.compile(r"analytical approach explained|seasonal calendar", re.IGNORECASE)
CANDIDATES = 30
BM25_K1 = 1.2
BM25_B = 0.75
_BLOCK_TAGS = frozenset({"p", "li", "h3", "h4"})
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "will",
        "with",
        "which",
        "their",
        "than",
        "been",
        "also",
        "into",
    ]
)


class Embedder(Protocol):
    name: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


# ---------- parsing ----------
@dataclass
class Section:
    title: str
    blocks: list[str] = field(default_factory=list)


@dataclass
class Report:
    url: str
    title: str
    kind: str
    month: date
    snapshot_id: str
    sections: list[Section]
    publisher: str = "FEWS NET"


class _ReportParser(HTMLParser):
    """Text of each section of a FEWS NET report page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.sections: list[Section] = []
        self._in_main = self._in_h1 = self._in_section_title = False
        self._skip = 0  # inside copy-link widgets, scripts and styles
        self._block: list[str] | None = None
        self._section_title: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "main":
            self._in_main = True
        elif not self._in_main:
            return
        if tag in {"fews-copy-link", "script", "style", "fews-iframe"}:
            self._skip += 1
        elif tag == "h1":
            self._in_h1 = True
        elif tag == "fews-report-section-title":
            self._in_section_title, self._section_title = True, []
        elif tag in _BLOCK_TAGS and self.sections and self._block is None:
            self._block = []

    def handle_endtag(self, tag: str) -> None:
        if not self._in_main:
            return
        if tag == "main":
            self._in_main = False
        elif tag in {"fews-copy-link", "script", "style", "fews-iframe"}:
            self._skip = max(0, self._skip - 1)
        elif tag == "h1":
            self._in_h1 = False
        elif tag == "fews-report-section-title":
            self._in_section_title = False
            self.sections.append(Section(_clean(" ".join(self._section_title))))
        elif tag in _BLOCK_TAGS and self._block is not None:
            text = _clean(" ".join(self._block))
            if text and self.sections:
                self.sections[-1].blocks.append(text)
            self._block = None

    def handle_data(self, data: str) -> None:
        if not self._in_main or self._skip:
            return
        if self._in_h1:
            self.title += data
        elif self._in_section_title:
            self._section_title.append(data)
        elif self._block is not None:
            self._block.append(data)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


class ReportParseError(ValueError):
    """The page does not have the structure of a FEWS NET report."""


def parse_report(html: str, url: str, snapshot_id: str) -> Report:
    parser = _ReportParser()
    parser.feed(html)
    sections = [s for s in parser.sections if s.blocks]
    if not sections:
        msg = f"{url}: no report sections found"
        raise ReportParseError(msg)
    kind, slug = url.rstrip("/").split("/")[-2:]
    month_name, year = slug.rsplit("-", 1)
    month = date(int(year), MONTHS.index(month_name) + 1, 1)
    return Report(url, _clean(parser.title), kind, month, snapshot_id, sections)


# ---------- passages ----------
@dataclass(frozen=True)
class Passage:
    passage_id: str
    text: str
    report: str
    url: str
    kind: str
    month: date
    section: str
    places: tuple[str, ...]
    snapshot_id: str
    country: str = "ZW"  # the country the report is about (P-code), for filtering
    publisher: str = "FEWS NET"  # who wrote the report (FEWS NET, or ReliefWeb's source)

    def indexed_text(self) -> str:
        """What both retrievers see: publisher, report, month and section, so dates, titles
        and who wrote it count."""
        head = self.report if self.publisher == "FEWS NET" else f"{self.publisher}: {self.report}"
        return f"{head} ({self.month:%B %Y}). {self.section}. {self.text}"

    def payload(self) -> dict[str, Any]:
        return {
            "passage_id": self.passage_id,
            "text": self.text,
            "report": self.report,
            "url": self.url,
            "kind": self.kind,
            "month": self.month.isoformat(),
            "section": self.section,
            "places": list(self.places),
            "snapshot_id": self.snapshot_id,
            "country": self.country,
            "publisher": self.publisher,
        }


def place_matcher(places: Mapping[str, str]) -> list[tuple[re.Pattern[str], str]]:
    """Name to P-code patterns, longest names first so 'Beitbridge Urban' wins."""
    return [
        (re.compile(rf"\b{re.escape(name)}\b", re.IGNORECASE), pcode)
        for name, pcode in sorted(places.items(), key=lambda kv: -len(kv[0]))
    ]


def _places(text: str, matchers: Sequence[tuple[re.Pattern[str], str]]) -> tuple[str, ...]:
    found: list[str] = []
    remaining = text
    for pattern, pcode in matchers:
        if pattern.search(remaining):
            found.append(pcode)
            remaining = pattern.sub(" ", remaining)
    return tuple(sorted(set(found)))


def passages(
    report: Report,
    matchers: Sequence[tuple[re.Pattern[str], str]],
    country: str = "ZW",
) -> list[Passage]:
    """Split each section into passages of about PASSAGE_WORDS words, whole blocks only."""
    out: list[Passage] = []
    for section in report.sections:
        if _BOILERPLATE_RE.search(section.title):
            continue
        chunk: list[str] = []
        words = 0
        for block in section.blocks:
            n = len(block.split())
            if chunk and words + n > PASSAGE_WORDS:
                out.append(_passage(report, section.title, chunk, matchers, country))
                chunk, words = [], 0
            chunk.append(block)
            words += n
        if chunk:
            out.append(_passage(report, section.title, chunk, matchers, country))
    return [p for p in out if len(p.text.split()) >= MIN_PASSAGE_WORDS]


def _passage(
    report: Report,
    section: str,
    blocks: list[str],
    matchers: Sequence[tuple[re.Pattern[str], str]],
    country: str = "ZW",
) -> Passage:
    text = "\n".join(blocks)
    digest = hashlib.sha256(f"{report.snapshot_id}\n{section}\n{text}".encode()).hexdigest()
    return Passage(
        passage_id="psg_" + digest[:16],
        text=text,
        report=report.title,
        url=report.url,
        kind=report.kind,
        month=report.month,
        section=section,
        places=_places(text, matchers),
        snapshot_id=report.snapshot_id,
        country=country,
        publisher=report.publisher,
    )


# ---------- sparse BM25 ----------
def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


def _term_id(term: str) -> int:
    return zlib.crc32(term.encode())


def bm25_document(text: str, avg_len: float) -> qm.SparseVector:
    """BM25 term weights without IDF; Qdrant multiplies in IDF (``Modifier.IDF``)."""
    counts = Counter(tokens(text))
    length = sum(counts.values()) or 1
    norm = BM25_K1 * (1 - BM25_B + BM25_B * length / avg_len)
    weights: dict[int, float] = {}
    for term, tf in counts.items():
        weights[_term_id(term)] = weights.get(_term_id(term), 0.0) + tf * (BM25_K1 + 1) / (
            tf + norm
        )
    return qm.SparseVector(indices=list(weights), values=list(weights.values()))


def bm25_query(text: str) -> qm.SparseVector:
    ids = sorted({_term_id(t) for t in tokens(text)})
    return qm.SparseVector(indices=ids, values=[1.0] * len(ids))


# ---------- index ----------
class ReportIndex:
    def __init__(
        self, client: QdrantClient, embedder: Embedder, collection: str = COLLECTION
    ) -> None:
        self._client = client
        self._embedder = embedder
        self._collection = collection

    def build(self, items: Sequence[Passage], batch: int = 64) -> int:
        """Replace the collection with ``items``; returns how many were indexed."""
        if self._client.collection_exists(self._collection):
            self._client.delete_collection(self._collection)
        self._client.create_collection(
            self._collection,
            vectors_config={
                "dense": qm.VectorParams(
                    size=self._embedder.dimensions, distance=qm.Distance.COSINE
                )
            },
            sparse_vectors_config={"bm25": qm.SparseVectorParams(modifier=qm.Modifier.IDF)},
        )
        for name, schema in (
            ("places", qm.PayloadSchemaType.KEYWORD),
            ("month", qm.PayloadSchemaType.KEYWORD),
            ("country", qm.PayloadSchemaType.KEYWORD),
            ("publisher", qm.PayloadSchemaType.KEYWORD),
        ):
            self._client.create_payload_index(self._collection, name, schema)
        if not items:
            return 0
        avg_len = sum(len(tokens(p.indexed_text())) for p in items) / len(items)
        for start in range(0, len(items), batch):
            chunk = items[start : start + batch]
            dense = self._embedder.embed([p.indexed_text() for p in chunk])
            self._client.upsert(
                self._collection,
                [
                    qm.PointStruct(
                        id=str(uuid.uuid5(uuid.NAMESPACE_URL, p.passage_id)),
                        vector={"dense": d, "bm25": bm25_document(p.indexed_text(), avg_len)},
                        payload=p.payload(),
                    )
                    for p, d in zip(chunk, dense, strict=True)
                ],
            )
        return len(items)

    def search(
        self,
        query: str,
        places: Iterable[str] = (),
        since: date | None = None,
        limit: int = 5,
        *,
        month: date | None = None,
        country: str | None = None,
        publisher: str | None = None,
    ) -> list[dict[str, Any]]:
        """Passages by reciprocal rank fusion of dense and BM25 retrieval.

        ``since`` keeps reports from that month on; ``month`` keeps one month's reports;
        ``country`` (a P-code, ZW or MW) keeps one country's; ``publisher`` keeps one
        publisher's ("FEWS NET"). Passages indexed before reports carried a country are
        Zimbabwe's, and before they carried a publisher, FEWS NET's.
        """
        must: list[qm.Condition] = []
        wanted = list(places)
        if wanted:
            must.append(qm.FieldCondition(key="places", match=qm.MatchAny(any=wanted)))
        if since is not None:
            wanted_months = [m.isoformat() for m in months(since, date.today())]
            must.append(qm.FieldCondition(key="month", match=qm.MatchAny(any=wanted_months)))
        if month is not None:
            key = month.replace(day=1).isoformat()
            must.append(qm.FieldCondition(key="month", match=qm.MatchValue(value=key)))
        if country is not None:
            same: list[qm.Condition] = [
                qm.FieldCondition(key="country", match=qm.MatchValue(value=country))
            ]
            if country == ZIMBABWE.pcode:  # indexed before the field existed
                same.append(qm.IsEmptyCondition(is_empty=qm.PayloadField(key="country")))
            must.append(qm.Filter(should=same))
        if publisher is not None:
            mine: list[qm.Condition] = [
                qm.FieldCondition(key="publisher", match=qm.MatchValue(value=publisher))
            ]
            if publisher == "FEWS NET":  # indexed before the field existed
                mine.append(qm.IsEmptyCondition(is_empty=qm.PayloadField(key="publisher")))
            must.append(qm.Filter(should=mine))
        flt = qm.Filter(must=must) if must else None
        dense = self._embedder.embed([query])[0]
        result = self._client.query_points(
            self._collection,
            prefetch=[
                qm.Prefetch(query=dense, using="dense", limit=CANDIDATES, filter=flt),
                qm.Prefetch(query=bm25_query(query), using="bm25", limit=CANDIDATES, filter=flt),
            ],
            query=qm.FusionQuery(fusion=qm.Fusion.RRF),
            limit=limit,
            with_payload=True,
        )
        return [dict(p.payload or {}) for p in result.points]


def build_passages(
    store: SnapshotStore,
    admin1: pd.DataFrame,
    admin2: pd.DataFrame,
    country: Country = ZIMBABWE,
) -> tuple[list[Passage], list[str]]:
    """Passages of every stored report of ``country`` (latest snapshot per URL), and URLs
    that failed to parse. ``admin1`` and ``admin2`` are that country's places."""
    names = {str(r["name"]): str(r["pcode"]) for r in admin1.to_dict("records")}
    names |= {str(r["name"]): str(r["pcode"]) for r in admin2.to_dict("records")}
    matchers = place_matcher(names)
    latest: dict[str, SnapshotManifest] = {}
    for m in store.list_manifests(report_source(country)):
        if m.url not in latest or m.retrieved_at > latest[m.url].retrieved_at:
            latest[m.url] = m
    items: list[Passage] = []
    skipped: list[str] = []
    for url, manifest in sorted(latest.items()):
        html = store.read_bytes(manifest.snapshot_id).decode("utf-8", errors="replace")
        try:
            report = parse_report(html, url, manifest.snapshot_id)
        except ReportParseError:
            skipped.append(url)
            continue
        items += passages(report, matchers, country.pcode)
    return items, skipped


# ---------- ReliefWeb ----------
_HEADING_RE = re.compile(r"^\s*(?:#{1,6}\s+(.+?)\s*#*|\*\*([^*]{3,120})\*\*)\s*$")
_MARKDOWN_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)|[*_`>#]+")
MIN_REPORT_WORDS = 60  # a page holding only a PDF's summary line is not indexed


def _plain(text: str) -> str:
    """Markdown link text kept, markup dropped, whitespace tidied."""
    return _clean(_MARKDOWN_RE.sub(lambda m: m.group(1) or " ", text))


def parse_reliefweb(raw: bytes, snapshot_id: str) -> Report | None:
    """A stored ReliefWeb report as sections of paragraphs; None when it is too short.

    The body is Markdown: headings (``#`` lines, or a line that is all bold) start
    sections, blank lines end paragraphs, and list items stand alone.
    """
    rec = json.loads(raw)
    body = str(rec.get("body") or "")
    if len(body.split()) < MIN_REPORT_WORDS:
        return None
    sections = [Section("Summary")]
    para: list[str] = []

    def flush() -> None:
        text = _plain(" ".join(para))
        if text:
            sections[-1].blocks.append(text)
        para.clear()

    for line in body.splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            flush()
            sections.append(Section(_plain(heading.group(1) or heading.group(2))))
        elif not line.strip():
            flush()
        elif re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", line):
            flush()
            para.append(re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line))
            flush()
        else:
            para.append(line)
    flush()
    created = date.fromisoformat(str(rec["date"])[:10])
    return Report(
        url=str(rec["url"]),
        title=_clean(str(rec.get("title", ""))),
        kind=str(rec.get("format") or "report").lower().replace(" ", "-"),
        month=created.replace(day=1),
        snapshot_id=snapshot_id,
        sections=[s for s in sections if s.blocks],
        publisher=str(rec.get("publisher") or "ReliefWeb"),
    )


def build_reliefweb_passages(
    store: SnapshotStore,
    admin1: pd.DataFrame,
    admin2: pd.DataFrame,
    country: Country = ZIMBABWE,
) -> tuple[list[Passage], int]:
    """Passages of every stored ReliefWeb report of ``country``, and how many reports were
    left out: too short to index (a PDF's summary line), or FEWS NET's own, which Maguta
    holds from fews.net already."""
    names = {str(r["name"]): str(r["pcode"]) for r in admin1.to_dict("records")}
    names |= {str(r["name"]): str(r["pcode"]) for r in admin2.to_dict("records")}
    matchers = place_matcher(names)
    latest: dict[str, SnapshotManifest] = {}
    for m in store.list_manifests(reliefweb_source(country)):
        if m.url not in latest or m.retrieved_at > latest[m.url].retrieved_at:
            latest[m.url] = m
    items: list[Passage] = []
    short = 0
    for _, manifest in sorted(latest.items()):
        report = parse_reliefweb(store.read_bytes(manifest.snapshot_id), manifest.snapshot_id)
        if report is None or not report.sections or "FEWS NET" in report.publisher.split(", "):
            short += 1
            continue
        items += passages(report, matchers, country.pcode)
    return items, short

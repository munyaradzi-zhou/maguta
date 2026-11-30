"""The systems MagutaBench compares, behind one interface.

- **K full**: the planner over the lookup agent, MCP tools, claim ledger with entailment.
- **B1**: retrieval augmented generation, the standard pattern. The question retrieves
  the closest figure rows (every Result in the graph, written as a line of text and
  embedded) and report passages; one model call answers from them, asked to cite ids.
  No tools, no planner, no verifier.
- **B0**: the same chat model with no tools and no data: how often a capable model states
  food security figures it cannot know.

Every system uses the same Azure OpenAI deployment and temperature, so differences come
from the architecture, not the model.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from neo4j import Driver
from qdrant_client import QdrantClient
from qdrant_client import models as qm

from maguta.agent.lookup import Answer, ChatModel, LookupAgent
from maguta.agent.planner import Planner
from maguta.knowledge.reports import ReportIndex
from maguta.tools.lookups import _FIGURE
from maguta.verify.entail import ChatEntailer
from maguta.verify.ledger import OUTPUT_ID_RE

B0_PROMPT = """You answer questions about food security in Zimbabwe. Be brief: a few
sentences, no headings."""

B1_PROMPT = """You answer questions about food security in Zimbabwe using only the context
below: figure rows computed from public data, and passages from FEWS NET reports. Cite the
id of every figure or passage you use in square brackets, e.g. [res_0123456789abcdef].
If the context does not answer the question, say so. Be brief: a few sentences."""

FIGURES_K = 8
PASSAGES_K = 4


class Embedder(Protocol):
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


@dataclass
class SystemAnswer:
    text: str
    refused: bool = False
    cited: tuple[str, ...] = ()
    figures: dict[str, dict[str, Any]] = field(default_factory=dict)
    tokens: int = 0
    seconds: float = 0.0
    outcome: str = ""
    claims: int = 0
    claims_unchecked: int = 0


class System(Protocol):
    name: str

    def ask(self, question: str) -> SystemAnswer: ...


class Full:
    """K: tools, claim ledger, entailment, outcome policy; with ``plan`` the planner first."""

    def __init__(
        self,
        agent: LookupAgent,
        model: ChatModel,
        entailer: ChatEntailer,
        *,
        plan: bool = False,
        name: str = "K",
    ) -> None:
        self._agent = agent
        self._planner = Planner(agent, model) if plan else None  # None: "K without planner"
        self._entailer = entailer
        self.name = name

    def ask(self, question: str) -> SystemAnswer:
        start, before = time.perf_counter(), self._entailer.tokens
        final: Answer = (
            self._planner.answer(question).final if self._planner else self._agent.answer(question)
        )
        claims = final.ledger.claims if final.ledger else []
        return SystemAnswer(
            text=final.text,
            refused=not final.verified,
            cited=final.cited,
            figures=final.figures,
            tokens=final.tokens + self._entailer.tokens - before,
            seconds=time.perf_counter() - start,
            outcome=final.outcome,
            claims=len(claims),
            claims_unchecked=sum(not c.checked for c in claims),
        )


class ModelOnly:
    """B0: the chat model alone."""

    name = "B0"

    def __init__(self, model: ChatModel) -> None:
        self._model = model

    def ask(self, question: str) -> SystemAnswer:
        start = time.perf_counter()
        turn = self._model.complete(
            [{"role": "system", "content": B0_PROMPT}, {"role": "user", "content": question}], []
        )
        return SystemAnswer(
            text=(turn.content or "").strip(),
            tokens=turn.tokens,
            seconds=time.perf_counter() - start,
        )


def figure_line(f: dict[str, Any]) -> str:
    """A figure row as one line of text, the way a table is usually fed to RAG."""
    where = f["place"] + (f", market {f['market']}" if f.get("market") else "")
    return (
        f"{f['output_id']} | {where} ({f['pcode']}) | {f['indicator']} = {f['value']} "
        f"{f['unit']} | {f['period_start']} to {f['period_end']}"
    )


def all_figures(driver: Driver, database: str | None = None) -> list[dict[str, Any]]:
    with driver.session(database=database) as session:
        rows = session.run("MATCH (r:Result)" + _FIGURE + " ORDER BY output_id")
        return [dict(r) for r in rows]


class FigureIndex:
    """Figure rows embedded in an in-memory Qdrant collection (dense only)."""

    COLLECTION = "figures"

    def __init__(self, figures: Sequence[dict[str, Any]], embedder: Embedder) -> None:
        self._embedder = embedder
        self._figures = list(figures)
        self._client = QdrantClient(":memory:")
        self._client.create_collection(
            self.COLLECTION,
            vectors_config=qm.VectorParams(size=embedder.dimensions, distance=qm.Distance.COSINE),
        )
        vectors: list[list[float]] = []
        lines = [figure_line(f) for f in self._figures]
        for start in range(0, len(lines), 64):
            vectors += embedder.embed(lines[start : start + 64])
        self._client.upsert(
            self.COLLECTION,
            [qm.PointStruct(id=i, vector=v) for i, v in enumerate(vectors)],
        )

    def search(self, query: str, limit: int = FIGURES_K) -> list[dict[str, Any]]:
        vector = self._embedder.embed([query])[0]
        hits = self._client.query_points(self.COLLECTION, query=vector, limit=limit).points
        return [self._figures[int(h.id)] for h in hits]


class Rag:
    """B1: retrieve figure rows and passages, answer in one call, no verification."""

    name = "B1"

    def __init__(self, model: ChatModel, figures: FigureIndex, reports: ReportIndex) -> None:
        self._model, self._figures, self._reports = model, figures, reports

    def ask(self, question: str) -> SystemAnswer:
        start = time.perf_counter()
        rows = self._figures.search(question)
        passages = self._reports.search(question, limit=PASSAGES_K)
        context = "\n".join(figure_line(f) for f in rows)
        context += "\n\n" + "\n\n".join(
            f"{p['passage_id']} | FEWS NET, {p['report']} ({p['month'][:7]}), {p['section']}:\n"
            f"{p['text']}"
            for p in passages
        )
        turn = self._model.complete(
            [
                {"role": "system", "content": B1_PROMPT + "\n\nContext:\n" + context},
                {"role": "user", "content": question},
            ],
            [],
        )
        text = (turn.content or "").strip()
        known = {f["output_id"]: f for f in rows} | {p["passage_id"]: p for p in passages}
        cited = tuple(dict.fromkeys(i for i in OUTPUT_ID_RE.findall(text) if i in known))
        return SystemAnswer(
            text=text,
            cited=cited,
            figures={i: known[i] for i in cited},
            tokens=turn.tokens,
            seconds=time.perf_counter() - start,
        )

"""The public web service: ask Maguta a question, read the brief.

Routes
  GET  /            the question page (Olive Grove), answers rendered with lineage on hover
  POST /api/ask     answer one question: text, outcome, cited figures, provenance bundle
  GET  /brief       the current brief (and /brief/brief.pdf, /brief/summary.txt, /brief/bundle.json)
  GET  /healthz     the process is up
  GET  /readyz      the graph answers and a model is configured

Every question costs model tokens, so the service bounds them: a few questions a minute per
client address, a daily total for the whole service and a maximum question length. The
counters live in memory, which is exact for the single replica the demo runs.
"""

from __future__ import annotations

import html
import logging
import re
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from maguta import observe
from maguta.agent.ask import Asked, Asker
from maguta.agent.lookup import Answer
from maguta.api.page import page
from maguta.briefs.html import lineage
from maguta.provenance.answer import answer_bundle
from maguta.verify.ledger import OUTPUT_ID_RE

log = logging.getLogger(__name__)
MINUTE = 60.0
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_ID = r"(?:res|psg)_[0-9a-f]{16}"
CITE_RE = re.compile(rf"\[\s*{_ID}(?:\s*[,;]\s*{_ID})*\s*\]|\b{_ID}\b")
BRIEF_FILES = {
    "brief.pdf": "application/pdf",
    "summary.txt": "text/plain; charset=utf-8",
    "bundle.json": "application/json",
}


class Limiter:
    """Questions per minute per client and per day for the service; ``clock`` for tests."""

    def __init__(
        self, per_minute: int, per_day: int, clock: Callable[[], float] = time.time
    ) -> None:
        self.per_minute, self.per_day, self.clock = per_minute, per_day, clock
        self._recent: defaultdict[str, deque[float]] = defaultdict(deque)
        self._day = ""
        self._today = 0

    def take(self, client: str) -> str | None:
        """Count one question; returns why it is refused, or None when allowed."""
        now = self.clock()
        day = datetime.fromtimestamp(now, UTC).date().isoformat()
        if day != self._day:
            self._day, self._today = day, 0
        if self._today >= self.per_day:
            return f"the demo's daily limit of {self.per_day} questions is reached; try tomorrow"
        recent = self._recent[client]
        while recent and now - recent[0] >= MINUTE:
            recent.popleft()
        if len(recent) >= self.per_minute:
            return f"at most {self.per_minute} questions a minute; wait a moment"
        recent.append(now)
        self._today += 1
        return None


@dataclass
class Service:
    """What the routes need; built from the settings in ``maguta.api.main``."""

    asker: Asker | None  # None when no chat model is configured
    ready: Callable[[], bool]
    limiter: Limiter
    max_chars: int = 300
    brief_dir: Path | None = None
    info: dict[str, Any] = field(default_factory=dict)  # shown on the page: model, tracing


class AskRequest(BaseModel):
    question: str
    plan: bool = False


def client_address(request: Request) -> str:
    """The caller's address; behind the Container Apps ingress it is the first forwarded one."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def answer_html(text: str, figures: dict[str, dict[str, Any]]) -> str:
    """The answer as paragraphs and lists, each cited id a focusable chip with its lineage."""

    def cite(fid: str) -> str:
        figure = figures.get(fid)
        if figure is None:
            return f'<span class="chip">{fid}</span>'
        card = (
            f'<span class="lineage" role="tooltip"><span class="id">{fid}</span>'
            f"{lineage(figure)}</span>"
        )
        return f'<span class="fig chip" tabindex="0">{fid}{card}</span>'

    def inline(line: str) -> str:
        # a bracketed group of ids becomes its chips; a bare id becomes one chip
        return CITE_RE.sub(
            lambda m: " ".join(cite(i) for i in OUTPUT_ID_RE.findall(m.group(0))),
            html.escape(line.strip()),
        )

    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        if all(LIST_ITEM_RE.match(ln) for ln in lines):
            items = "".join(f"<li>{inline(LIST_ITEM_RE.sub('', ln))}</li>" for ln in lines)
            out.append(f"<ul>{items}</ul>")
        else:
            out.append("<p>" + "<br>".join(inline(ln) for ln in lines) + "</p>")
    return "".join(out)


def looked_up(answer: Answer) -> list[str]:
    """Each tool call in words, e.g. 'market_prices (market Mzuzu, since 2025-12)': where
    an answer came from, which matters most when it cites no figure (a list of places)."""
    out = []
    for use in answer.tool_uses:
        args = ", ".join(
            f"{k} {v}" for k, v in use.arguments.items() if v not in (None, "") and k != "cypher"
        )
        if "cypher" in use.arguments:
            args = ", ".join(x for x in ("a read only graph query", args) if x)
        out.append(f"{use.name} ({args})" if args else use.name)
    return list(dict.fromkeys(out))


def response(asked: Asked) -> dict[str, Any]:
    a = asked.answer
    bundle = answer_bundle(a, asked.steps)
    return {
        "question": a.question,
        "answer": a.text,
        "html": answer_html(a.text, a.figures),
        "outcome": a.outcome,
        "verified": a.verified,
        "cited": list(a.cited),
        "problems": a.problems,
        "removed": a.removed,
        "caveats": a.caveats,
        "looked_up": looked_up(a),
        "steps": asked.steps,
        "plan_note": asked.plan_note,
        "model": a.model,
        "tokens": asked.tokens,
        "answer_id": bundle["answer_id"],
        "trace_url": observe.trace_url(asked.trace_id),
        "bundle": bundle,
    }


def create_app(service: Service) -> FastAPI:
    app = FastAPI(
        title="Maguta", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json"
    )

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return page(service.info, service.max_chars, has_brief=_brief(service) is not None)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        checks = {"graph": service.ready(), "model": service.asker is not None}
        return JSONResponse(checks, status_code=200 if all(checks.values()) else 503)

    @app.post("/api/ask")
    def ask(body: AskRequest, request: Request) -> dict[str, Any]:
        question = " ".join(body.question.split())
        if not question:
            raise HTTPException(422, "ask a question")
        if len(question) > service.max_chars:
            raise HTTPException(422, f"keep the question under {service.max_chars} characters")
        if service.asker is None:
            raise HTTPException(503, "no chat model is configured on this server")
        refused = service.limiter.take(client_address(request))
        if refused:
            raise HTTPException(429, refused, headers={"Retry-After": "60"})
        try:
            asked = service.asker.ask(question, plan=body.plan)
        except Exception as exc:
            log.exception("question failed")
            raise HTTPException(
                503, f"the question could not be answered: {type(exc).__name__}"
            ) from exc
        finally:
            observe.flush()
        return response(asked)

    @app.get("/brief")
    def brief_page() -> FileResponse:
        return FileResponse(_brief_file(service, "index.html"), media_type="text/html")

    @app.get("/brief/{name}")
    def brief_file(name: str) -> FileResponse:
        if name not in BRIEF_FILES:
            raise HTTPException(404, "no such file")
        return FileResponse(_brief_file(service, name), media_type=BRIEF_FILES[name])

    return app


def _brief(service: Service) -> Path | None:
    d = service.brief_dir
    return d if d is not None and (d / "index.html").is_file() else None


def _brief_file(service: Service, name: str) -> Path:
    d = _brief(service)
    if d is None or not (d / name).is_file():
        raise HTTPException(404, "no brief on this server")
    return d / name


def latest_brief(root: Path) -> Path | None:
    """The newest brief directory under ``root`` (names sort by month)."""
    found = sorted(p.parent for p in root.glob("*/index.html")) if root.is_dir() else []
    return found[-1] if found else None

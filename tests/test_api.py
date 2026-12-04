"""The web service, the shared ask path and tracing (spans captured in memory, no network)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langfuse import Langfuse
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from maguta import observe
from maguta.agent.ask import Asker
from maguta.agent.lookup import Answer, ToolUse
from maguta.api.app import (
    Limiter,
    Service,
    answer_html,
    create_app,
    latest_brief,
    looked_up,
)
from maguta.config import Settings
from maguta.tools.server import build_server
from tests.test_agent import (
    BEITBRIDGE,
    PEW,
    PHASE,
    PHASE_ID,
    ScriptedModel,
    StubLookups,
    _text,
    _tool,
)

ANSWER = f"Beitbridge is at phase 3 for October 2026 to January 2027 [{PHASE_ID}]."


def _asker(*answers: str) -> Asker:
    turns = []
    for text in answers:
        turns += [BEITBRIDGE, _text(text)]
    return Asker(build_server(StubLookups()), ScriptedModel(turns), lambda: ["Beitbridge"])


def _service(asker: Asker | None, **kw: Any) -> Service:
    limiter = kw.pop("limiter", Limiter(per_minute=10, per_day=100))
    return Service(asker=asker, ready=lambda: True, limiter=limiter, **kw)


def _client(asker: Asker | None = None, **kw: Any) -> TestClient:
    return TestClient(create_app(_service(asker, **kw)))


# ---------- routes ----------
def test_ask_returns_the_verified_answer_with_lineage_and_bundle() -> None:
    r = _client(_asker(ANSWER)).post("/api/ask", json={"question": "  Beitbridge   phase? "})
    assert r.status_code == 200
    data = r.json()
    assert data["question"] == "Beitbridge phase?"
    assert data["outcome"] == "pass"
    assert data["verified"]
    assert data["cited"] == [PHASE_ID]
    assert data["bundle"]["answer_id"] == data["answer_id"]
    assert data["bundle"]["cited"] == [PHASE_ID]
    assert f'<span class="fig chip" tabindex="0">{PHASE_ID}' in data["html"]
    assert data["trace_url"] is None  # tracing off


def test_ask_says_what_was_looked_up_and_rounds_decimals() -> None:
    pew = PEW["output_id"]
    model = ScriptedModel(
        [
            _tool("get_figures", {"pcode": "ZW1601"}),
            _text(f"The warning in Beitbridge is 0.6194 [{pew}] for October 2026."),
        ]
    )
    asker = Asker(build_server(StubLookups()), model, lambda: ["Beitbridge"])
    data = _client(asker).post("/api/ask", json={"question": "Beitbridge warning?"}).json()
    assert data["looked_up"] == ["get_figures (pcode ZW1601)"]
    assert data["outcome"] == "pass"
    assert f"0.62 [{pew}]" in data["answer"]  # four decimals shown as two, still checked
    assert "0.6194" not in data["answer"]


def test_looked_up_names_a_graph_query_without_its_cypher() -> None:
    answer = Answer(question="q", text="", verified=False, cited=())
    answer.tool_uses = [
        ToolUse("graph_query", {"cypher": "MATCH (d) RETURN d", "params": None}, ()),
        ToolUse("districts_at_phase", {"min_phase": 3, "country": "ZW"}, ()),
        ToolUse("districts_at_phase", {"min_phase": 3, "country": "ZW"}, ()),
    ]
    assert looked_up(answer) == [
        "graph_query (a read only graph query)",
        "districts_at_phase (min_phase 3, country ZW)",
    ]


def test_ask_validates_before_spending_tokens() -> None:
    client = _client(_asker(), max_chars=20)
    assert client.post("/api/ask", json={"question": "   "}).status_code == 422
    r = client.post("/api/ask", json={"question": "x" * 21})
    assert r.status_code == 422
    assert "20 characters" in r.json()["detail"]
    assert _client(None).post("/api/ask", json={"question": "q"}).status_code == 503


def test_ask_is_rate_limited_per_client() -> None:
    client = _client(_asker(ANSWER, ANSWER), limiter=Limiter(per_minute=1, per_day=100))
    headers = {"x-forwarded-for": "203.0.113.7, 10.0.0.1"}
    assert client.post("/api/ask", json={"question": "a"}, headers=headers).status_code == 200
    r = client.post("/api/ask", json={"question": "a"}, headers=headers)
    assert r.status_code == 429
    assert r.headers["retry-after"] == "60"
    other = {"x-forwarded-for": "198.51.100.2"}
    assert client.post("/api/ask", json={"question": "a"}, headers=other).status_code == 200


def test_a_failing_model_is_a_503_not_a_crash() -> None:
    asker = Asker(build_server(StubLookups()), ScriptedModel([]), ())  # no turns: IndexError
    r = _client(asker).post("/api/ask", json={"question": "a"})
    assert r.status_code == 503
    assert "IndexError" in r.json()["detail"]


def test_page_health_and_readiness() -> None:
    client = _client(_asker(), info={"model": "azure-openai:test", "tracing": True})
    page = client.get("/")
    assert page.status_code == 200
    assert "#636B2F" in page.text
    assert 'aria-label="maguta"' in page.text
    assert "azure-openai:test" in page.text
    assert "Langfuse" in page.text
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").status_code == 200
    # the page wakes a sleeping app before the first question and retries a lost one once
    assert "fetch('/readyz'" in page.text
    assert 'id="status"' in page.text
    assert "[502, 504].includes" in page.text
    down = TestClient(
        create_app(Service(asker=None, ready=lambda: False, limiter=Limiter(1, 1)))
    ).get("/readyz")
    assert down.status_code == 503
    assert down.json() == {"graph": False, "model": False}


def test_brief_files_are_served_from_the_brief_directory(tmp_path: Path) -> None:
    month = tmp_path / "zimbabwe-2026-11"
    month.mkdir()
    (month / "index.html").write_text("<p>brief</p>", encoding="utf-8")
    (month / "summary.txt").write_text("summary", encoding="utf-8")
    (tmp_path / "zimbabwe-2026-10").mkdir()
    (tmp_path / "zimbabwe-2026-10" / "index.html").write_text("old", encoding="utf-8")
    assert latest_brief(tmp_path) == month
    assert latest_brief(tmp_path / "missing") is None
    client = _client(_asker(), brief_dir=month)
    assert client.get("/brief").text == "<p>brief</p>"
    assert client.get("/brief/summary.txt").text == "summary"
    assert client.get("/brief/brief.pdf").status_code == 404  # not on disk
    assert client.get("/brief/secret.env").status_code == 404  # not a brief file
    assert 'href="/brief"' in client.get("/").text
    assert _client(_asker()).get("/brief").status_code == 404


def test_limiter_counts_per_minute_and_per_day() -> None:
    now = [86_400.0 * 100]
    limiter = Limiter(per_minute=2, per_day=3, clock=lambda: now[0])
    assert limiter.take("a") is None
    assert limiter.take("a") is None
    assert "a minute" in (limiter.take("a") or "")
    now[0] += 61
    assert limiter.take("a") is None
    assert "daily limit" in (limiter.take("b") or "")
    now[0] += 86_400  # next day
    assert limiter.take("b") is None


def test_answer_html_escapes_text_and_links_only_known_ids() -> None:
    unknown = "res_0000000000000000"
    out = answer_html(f"<b>x</b> [{PHASE_ID}]\n\nsee [{unknown}]", {PHASE_ID: PHASE})
    assert "&lt;b&gt;" in out
    assert out.count("<p>") == 2
    assert 'class="lineage"' in out
    assert f'<span class="chip">{unknown}</span>' in out


# ---------- tracing ----------
@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    observe._state.client = Langfuse(
        public_key="pk-lf-test",
        secret_key="sk-lf-test",
        base_url="http://localhost:1",
        tracer_provider=provider,
    )
    yield exporter
    observe._state.client = None
    provider.shutdown()


def test_one_question_is_one_trace_with_model_and_tool_spans(
    spans: InMemorySpanExporter,
) -> None:
    asked = _asker(ANSWER).ask("Beitbridge?")
    assert asked.answer.verified
    assert asked.trace_id
    finished = spans.get_finished_spans()
    names = [s.name for s in finished]
    assert "question" in names
    assert "get_figures" in names
    assert {s.context.trace_id for s in finished if s.name != "langfuse-sdk"} == {
        int(asked.trace_id, 16)
    }
    root = next(s for s in finished if s.name == "question")
    attrs = dict(root.attributes or {})
    assert attrs["langfuse.observation.type"] == "agent"
    assert json.loads(str(attrs["langfuse.observation.metadata.outcome"])) == "pass"


def test_tracing_is_off_without_keys() -> None:
    assert not observe.configure(Settings(_env_file=None))
    assert not observe.enabled()
    with observe.span("x", as_type="generation") as obs:
        obs.update(output="ignored")
    observe.score("verified", 1.0)
    observe.flush()
    assert observe.trace_id() is None
    assert observe.trace_url("abc") is None


def test_tracing_is_on_with_keys() -> None:
    settings = Settings(
        _env_file=None,
        langfuse_public_key="pk-lf-test",
        langfuse_secret_key="sk-lf-test",
        langfuse_host="http://localhost:1",
    )
    try:
        assert observe.configure(settings)
        assert observe.enabled()
    finally:
        observe._state.client = None


def test_answer_html_turns_lists_into_lists_and_drops_citation_brackets() -> None:
    other = "res_1111111111111111"
    text = f"Markets:\n\n- one [{PHASE_ID}, {other}]\n- two {PHASE_ID}"
    out = answer_html(text, {PHASE_ID: PHASE})
    assert out.startswith("<p>Markets:</p><ul><li>one ")
    assert out.count("<li>") == 2
    assert "[" not in out
    assert out.count('class="fig chip"') == 2

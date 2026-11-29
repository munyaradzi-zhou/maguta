"""Single step lookup agent: one question, answered from MCP tool results only.

The model reads the question, calls Maguta's MCP tools (the same server any MCP client
uses), and writes a short answer that cites each figure by its ``output_id``. Before the
answer is accepted, deterministic checks run:

- every cited ``res_`` id must have been returned by a tool in this conversation;
- every number in the answer must appear in, or be a rounding of, a number some tool
  returned (dates and years included), so the model cannot introduce figures;
- an answer that states numbers must cite at least one figure.

A failed check is sent back to the model once with the reason; a second failure yields a
refusal, not an unverified answer. The model never computes figures: the design rule is
that the LLM handles language, deterministic code produces every number.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult

MAX_TOOL_ROUNDS = 4
MAX_REPAIRS = 1
MAX_TOOL_CALLS = 12  # per answer; a lookup needing more should be a planned question
# Citable ids: computed figures (res_) and report passages (psg_).
OUTPUT_ID_RE = re.compile(r"\b(?:res|psg)_[0-9a-f]{16}\b")
MIN_QUOTE_WORDS = 3
_QUOTE_RE = re.compile(r"[\"\u201c]([^\"\u201c\u201d]+)[\"\u201d]")
# Tokens that hold digits but are identifiers, not figures.
_IDENTIFIERS_RE = re.compile(
    r"\b(?:res|psg|run|snp)_[0-9a-f]+\b|\b[A-Z]{2}\d{2,}[A-Z]?\d*\b|\bPhase\s+[1-5]\b"
)
_NUMBER_RE = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?(?:\s*(million|thousand|%))?", re.I)
_SCALE = {"million": 1e6, "thousand": 1e3}

SYSTEM_PROMPT = """You answer questions about food security in Zimbabwe using Maguta's tools.

Rules:
- Use the tools for every fact. Resolve place names with find_place first.
- Every figure you state must come from a tool result. Write it with its unit and period,
  and cite its output_id in square brackets right after it, e.g. "phase 3 [res_0123456789abcdef]".
- Never calculate new figures: no sums, differences, averages or percentages of your own.
  If the tools do not hold the figure asked for, say so plainly.
- For ALPS price warnings, mention when a market's reading is months behind the newest.
- National totals are held under place ZW; prefer one national figure to many district
  lookups. If a filter returns nothing, use the available_indicators it lists.
- search_reports returns FEWS NET report passages, each with a passage_id: cite it in
  square brackets like an output_id. Quote report wording only exactly, in double quotes,
  and say it is FEWS NET's assessment, naming the report and its month. A passage
  describes the time of its report: never present an older report as current.
  Prefer computed figures for numbers.
- Be brief: a few sentences, no headings.
"""

REFUSAL = (
    "I could not produce an answer whose every figure traces to a Maguta result, so I am "
    "not giving one. Try a narrower question, e.g. one district or one market."
)


@dataclass(frozen=True)
class ModelTurn:
    """What the chat model returned: text, tool calls, or both."""

    content: str | None
    tool_calls: tuple[ToolCallRecord, ...] = ()
    tokens: int = 0


@dataclass(frozen=True)
class ToolCallRecord:
    id: str
    name: str
    arguments: str


class ChatModel(Protocol):
    name: str

    def complete(
        self, messages: Sequence[dict[str, Any]], tools: Sequence[dict[str, Any]]
    ) -> ModelTurn: ...


@dataclass
class ToolUse:
    name: str
    arguments: dict[str, Any]
    output_ids: tuple[str, ...]


@dataclass
class Answer:
    question: str
    text: str
    verified: bool
    cited: tuple[str, ...]
    tool_uses: list[ToolUse] = field(default_factory=list)
    figures: dict[str, dict[str, Any]] = field(default_factory=dict)  # cited id -> figure
    model: str = ""
    tokens: int = 0
    problems: list[str] = field(default_factory=list)
    evidence: str = ""  # every tool result this answer saw, for checks that build on it
    seen: dict[str, dict[str, Any]] = field(default_factory=dict)  # every figure returned


def openai_tools(server: MCPServer) -> list[dict[str, Any]]:
    """The server's MCP tools as OpenAI function definitions (same names and schemas)."""
    tools = asyncio.run(server.list_tools())
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.input_schema,
            },
        }
        for t in tools
    ]


def _call(server: MCPServer, name: str, arguments: dict[str, Any]) -> Any:
    try:
        result = asyncio.run(server.call_tool(name, arguments))
    except Exception as exc:
        return {"error": f"tool {name} failed: {type(exc).__name__}"}
    if not isinstance(result, CallToolResult) or result.is_error:
        return {"error": f"tool {name} failed"}
    content = result.structured_content
    return content.get("result", content) if isinstance(content, dict) else content


def _figures(payload: Any) -> list[dict[str, Any]]:
    """Every figure in a tool result, as a dict with its ``output_id``.

    Lookup tools return figure dicts keyed ``output_id``. ``graph_query`` rows name their
    columns freely (``r.output_id``, ``phase_id``) and may hold several figures, so any
    string that is a whole ``res_`` id marks a figure, carried with its row.
    """
    found: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        if isinstance(payload.get("output_id"), str):
            found.append(payload)
        else:
            found += [
                {**payload, "output_id": v}
                for v in payload.values()
                if isinstance(v, str) and OUTPUT_ID_RE.fullmatch(v)
            ]
        for v in payload.values():
            if isinstance(v, dict | list):
                found += _figures(v)
    elif isinstance(payload, list):
        for v in payload:
            found += _figures(v)
    return found


def _numbers(text: str) -> list[tuple[str, float]]:
    """Numbers stated in text (as written, as value), skipping identifiers."""
    cleaned = _IDENTIFIERS_RE.sub(" ", text)
    out = []
    for m in _NUMBER_RE.finditer(cleaned):
        raw = m.group(0)
        digits = re.sub(r"[^\d.\-+]", "", raw.split()[0] if " " in raw else raw.rstrip("%"))
        try:
            value = float(digits.replace(",", ""))
        except ValueError:
            continue
        scale = (m.group(1) or "").lower()
        out.append((raw.strip(), value * _SCALE.get(scale, 1.0)))
    return out


_NOISE_RE = re.compile(
    r"https?://[^\s\"]+|\b(?:res|psg|run|snp)_[0-9a-f]+\b"
    r"|T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?"
)
_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def _tool_numbers_text(tool_text: str) -> str:
    """Tool output with URLs, ids and clock times removed and dates split into numbers."""
    return _DATE_RE.sub(r"\1 \2 \3", _NOISE_RE.sub(" ", tool_text))


def _squash(text: str) -> str:
    """Quote comparison form: case, whitespace and quote characters do not matter."""
    text = text.lower().replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text).strip(" .,;:")


def _decimals(raw: str) -> int:
    number = re.sub(r"[^\d.]", "", raw.split(maxsplit=1)[0])
    return len(number.split(".")[1]) if "." in number else 0


def _matches(raw: str, value: float, allowed: set[float]) -> bool:
    if value in allowed:
        return True
    lowered = raw.lower()
    for a in allowed:
        if "million" in lowered or "thousand" in lowered:
            scale = 1e6 if "million" in lowered else 1e3
            places = _decimals(raw)
            if round(a / scale, places) == round(value / scale, places):
                return True
        elif _decimals(raw) and round(a, _decimals(raw)) == value:
            return True  # a rounding of a returned decimal, never of a whole number
    return False


def check_answer(
    text: str, seen: dict[str, dict[str, Any]], tool_text: str, question: str = ""
) -> list[str]:
    """Problems with an answer, empty if it passes.

    ``seen``: figures returned by tools. Numbers the question itself states (a threshold such
    as "below 50%") may be repeated; they need no tool behind them.
    """
    problems = []
    cited = OUTPUT_ID_RE.findall(text)
    unknown = sorted(set(cited) - set(seen))
    if unknown:
        problems.append(f"cites ids no tool returned: {', '.join(unknown)}")
    allowed = {v for _, v in _numbers(_tool_numbers_text(tool_text))}
    allowed |= {v for _, v in _numbers(question)}
    for figure in seen.values():
        if isinstance(figure.get("value"), int | float):
            allowed.add(float(figure["value"]))
    stray = [raw for raw, v in _numbers(text) if not _matches(raw, v, allowed)]
    if stray:
        problems.append(f"states numbers no tool returned: {', '.join(stray)}")
    if _numbers(text) and not cited:
        problems.append("states numbers but cites no output_id")
    passages = [_squash(str(f["text"])) for f in seen.values() if "passage_id" in f]
    for quote in _QUOTE_RE.findall(text):
        if len(quote.split()) >= MIN_QUOTE_WORDS and not any(_squash(quote) in p for p in passages):
            problems.append(f'quotes words no passage contains: "{quote.strip()}"')
    return problems


class LookupAgent:
    def __init__(self, server: MCPServer, model: ChatModel) -> None:
        self._server = server
        self._model = model
        self._tools = openai_tools(server)

    def answer(self, question: str, context: Sequence[Answer] = ()) -> Answer:
        """Answer ``question``; ``context`` holds verified answers it may build on."""
        messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        if context:
            known = "\n".join(f"- {a.question}\n  {a.text}" for a in context)
            messages.append(
                {"role": "user", "content": f"Already established, with their ids:\n{known}"}
            )
        messages.append({"role": "user", "content": question})
        result = Answer(
            question=question, text="", verified=False, cited=(), model=self._model.name
        )
        seen: dict[str, dict[str, Any]] = {k: v for a in context for k, v in a.seen.items()}
        tool_text: list[str] = [a.evidence for a in context]
        repairs = 0
        for _ in range(MAX_TOOL_ROUNDS + MAX_REPAIRS + 1):
            turn = self._model.complete(messages, self._tools)
            result.tokens += turn.tokens
            if turn.tool_calls:
                messages.append(_assistant(turn))
                for call in turn.tool_calls:
                    if len(result.tool_uses) >= MAX_TOOL_CALLS:
                        output = json.dumps(
                            {"error": f"tool budget of {MAX_TOOL_CALLS} calls used; answer now"}
                        )
                        messages.append(
                            {"role": "tool", "tool_call_id": call.id, "content": output}
                        )
                        continue
                    output = self._run_tool(call, result, seen)
                    tool_text.append(output)
                    messages.append({"role": "tool", "tool_call_id": call.id, "content": output})
                continue
            text = (turn.content or "").strip()
            result.seen, result.evidence = seen, "\n".join(tool_text)
            problems = check_answer(text, seen, result.evidence, question)
            if not problems:
                cited = tuple(dict.fromkeys(OUTPUT_ID_RE.findall(text)))
                result.text, result.verified, result.cited = text, True, cited
                result.figures = {i: seen[i] for i in cited}
                return result
            result.problems += problems
            if repairs == MAX_REPAIRS:
                break
            repairs += 1
            messages.append({"role": "assistant", "content": text})
            messages.append(
                {
                    "role": "user",
                    "content": "Your answer failed verification: "
                    + "; ".join(problems)
                    + ". Rewrite it using only figures and ids from the tool results.",
                }
            )
        result.text = REFUSAL
        return result

    def _run_tool(
        self, call: ToolCallRecord, result: Answer, seen: dict[str, dict[str, Any]]
    ) -> str:
        try:
            arguments = json.loads(call.arguments or "{}")
        except json.JSONDecodeError:
            return json.dumps({"error": "arguments were not valid JSON"})
        payload = _call(self._server, call.name, arguments)
        figures = _figures(payload)
        for f in figures:
            seen[f["output_id"]] = f
        result.tool_uses.append(
            ToolUse(call.name, arguments, tuple(f["output_id"] for f in figures))
        )
        return json.dumps(payload, default=str)


def _assistant(turn: ModelTurn) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": turn.content,
        "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in turn.tool_calls
        ],
    }

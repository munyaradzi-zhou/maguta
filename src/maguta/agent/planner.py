"""Plan and execute: a question becomes a small DAG of sub questions, each answered with tools.

    plan ──▶ execute_step ──(more ready steps)──▶ execute_step ──▶ synthesize ──▶ end

- **plan**: the model splits the question into at most ``MAX_STEPS`` sub questions, each
  naming the earlier steps it depends on (the decomposition method of my MSc thesis). The
  plan is validated: unique ids, dependencies on earlier steps only, so it is acyclic. An
  invalid plan falls back to one step holding the whole question.
- **execute_step**: the next step whose dependencies are answered goes to the lookup
  agent, with those verified answers as context. A step that is refused stops the run: a
  later step would build on nothing.
- **synthesize**: the model combines the step answers into one, under the same checks as
  a single lookup (cited ids and every number must come from the tool results of the
  steps). One repair round, then a refusal.

The graph is a LangGraph ``StateGraph``, so each node's state can be checkpointed and
traced; the agents inside it are plain functions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from maguta.agent.lookup import (
    MAX_REPAIRS,
    REFUSAL,
    Answer,
    ChatModel,
    LookupAgent,
    accept,
    with_scope,
)
from maguta.verify.ledger import Ledger
from maguta.verify.policy import best, decide
from maguta.verify.tidy import drop_orphan_citations, round_decimals

MAX_STEPS = 5

PLAN_PROMPT = f"""You plan how to answer a food security question about Zimbabwe or Malawi
with tools that look up stored figures: places by name, figures by place (districts,
provinces, ZW or MW for national), ALPS maize price warnings per market, maize price
forecasts with intervals,
districts at an IPC compatible phase, and a read only Cypher graph query over places, markets
and figures.

Split the question into at most {MAX_STEPS} sub questions that can each be answered with one
or two lookups. A sub question may use the answers of earlier ones; list those in depends_on.
A question one lookup can answer gets a single step: one figure for one place, a
national total (stored under ZW or MW, never a sum of district figures), or one named
report. Keep every sub question to the question's country, and name it in each.
Prefer one graph query over many lookups when a step joins figures across districts.

Reply with JSON only: {{"steps": [{{"id": "s1", "question": "...", "depends_on": []}}]}}"""

SYNTHESIS_PROMPT = """Combine the step answers below into one short answer to the question.
Use only figures and output_ids that appear in the step answers, each cited in square brackets
right after it. Do not calculate new figures. If a step found no data, say so."""


@dataclass(frozen=True)
class Step:
    id: str
    question: str
    depends_on: tuple[str, ...] = ()


class PlanError(ValueError):
    """The model's plan is not a valid DAG of at most MAX_STEPS steps."""


def parse_plan(text: str) -> list[Step]:
    """Validate a JSON plan; dependencies may only point at earlier steps."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match is None:
        msg = "no JSON object in plan"
        raise PlanError(msg)
    try:
        raw = json.loads(match.group(0))["steps"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        msg = f"plan is not {{'steps': [...]}}: {exc}"
        raise PlanError(msg) from exc
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_STEPS:
        msg = f"plan needs 1 to {MAX_STEPS} steps"
        raise PlanError(msg)
    steps: list[Step] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("question"):
            msg = f"step without a question: {item!r}"
            raise PlanError(msg)
        step_id = str(item.get("id") or f"s{len(steps) + 1}")
        depends = tuple(str(d) for d in item.get("depends_on") or ())
        earlier = {s.id for s in steps}
        if step_id in earlier:
            msg = f"duplicate step id {step_id}"
            raise PlanError(msg)
        if unknown := [d for d in depends if d not in earlier]:
            msg = f"step {step_id} depends on {unknown}, which are not earlier steps"
            raise PlanError(msg)
        steps.append(Step(step_id, str(item["question"]), depends))
    return steps


class PlanState(TypedDict, total=False):
    question: str
    steps: list[Step]
    plan_note: str
    answers: dict[str, Answer]
    final: Answer
    tokens: int


@dataclass
class PlannedAnswer:
    question: str
    steps: list[Step]
    answers: dict[str, Answer]
    final: Answer
    plan_note: str = ""


class Planner:
    def __init__(self, agent: LookupAgent, model: ChatModel) -> None:
        self._agent = agent
        self._model = model
        graph = StateGraph(PlanState)
        graph.add_node("plan", self._plan)
        graph.add_node("execute_step", self._execute_step)
        graph.add_node("synthesize", self._synthesize)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "execute_step")
        graph.add_conditional_edges(
            "execute_step", self._next, {"execute_step": "execute_step", "synthesize": "synthesize"}
        )
        graph.add_edge("synthesize", END)
        self._graph = graph.compile()

    def answer(self, question: str) -> PlannedAnswer:
        state: PlanState = self._graph.invoke(  # type: ignore[assignment]
            {"question": question, "answers": {}, "tokens": 0}
        )
        return PlannedAnswer(
            question=question,
            steps=state["steps"],
            answers=state["answers"],
            final=with_scope(state["final"]),
            plan_note=state.get("plan_note", ""),
        )

    # ---------- nodes ----------
    def _plan(self, state: PlanState) -> PlanState:
        turn = self._model.complete(
            [
                {"role": "system", "content": PLAN_PROMPT},
                {"role": "user", "content": state["question"]},
            ],
            [],
        )
        try:
            steps, note = parse_plan(turn.content or ""), ""
        except PlanError as exc:
            steps, note = [Step("s1", state["question"])], f"plan rejected ({exc}); one step"
        return {"steps": steps, "plan_note": note, "tokens": state["tokens"] + turn.tokens}

    def _ready(self, state: PlanState) -> Step | None:
        done = state["answers"]
        for step in state["steps"]:
            if step.id not in done and all(d in done for d in step.depends_on):
                return step
        return None

    def _execute_step(self, state: PlanState) -> PlanState:
        step = self._ready(state)
        assert step is not None  # the plan is a DAG and _next only loops while one is ready
        context = [state["answers"][d] for d in step.depends_on]
        answer = self._agent.answer(step.question, context)
        return {
            "answers": {**state["answers"], step.id: answer},
            "tokens": state["tokens"] + answer.tokens,
        }

    def _next(self, state: PlanState) -> str:
        if any(not a.verified for a in state["answers"].values()):
            return "synthesize"  # a refused step: later steps would build on nothing
        return "execute_step" if self._ready(state) is not None else "synthesize"

    def _synthesize(self, state: PlanState) -> PlanState:
        answers = [state["answers"][s.id] for s in state["steps"] if s.id in state["answers"]]
        final = Answer(
            question=state["question"],
            text=REFUSAL,
            verified=False,
            cited=(),
            model=self._model.name,
        )
        final.tool_uses = [u for a in answers for u in a.tool_uses]
        final.seen = {k: v for a in answers for k, v in a.seen.items()}
        final.evidence = "\n".join(a.evidence for a in answers)
        tokens = state["tokens"]
        refused = [
            s.id
            for s in state["steps"]
            if s.id in state["answers"] and not state["answers"][s.id].verified
        ]
        if refused:
            final.problems = [f"step {s} was refused" for s in refused]
        elif len(answers) == 1:
            only = answers[0]
            final.text, final.verified, final.cited = only.text, True, only.cited
            final.figures, final.problems = only.figures, only.problems
            final.outcome, final.ledger = only.outcome, only.ledger
            final.removed, final.caveats = only.removed, only.caveats
        else:
            tokens += self._combine(state["question"], answers, final)
        final.tokens = tokens
        return {"final": final, "tokens": tokens}

    def _combine(self, question: str, answers: list[Answer], final: Answer) -> int:
        findings = "\n".join(f"- {a.question}\n  {a.text}" for a in answers)
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYNTHESIS_PROMPT},
            {"role": "user", "content": f"Question: {question}\n\nStep answers:\n{findings}"},
        ]
        tokens = 0
        drafts: list[tuple[str, Ledger]] = []
        for attempt in range(MAX_REPAIRS + 1):
            turn = self._model.complete(messages, [])
            tokens += turn.tokens
            text = drop_orphan_citations(round_decimals((turn.content or "").strip()), final.seen)
            ledger = self._agent.ledger(text, final.seen, question)
            problems = ledger.problems()
            final.problems += problems
            if not problems:
                accept(final, decide(text, ledger), ledger, final.seen)
                return tokens
            drafts.append((text, ledger))
            if attempt == MAX_REPAIRS:
                accept(final, *best(drafts), final.seen)
                return tokens
            if attempt < MAX_REPAIRS:
                messages += [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": "That failed verification: "
                        + "; ".join(problems)
                        + ". Rewrite it using only figures and ids from the step answers.",
                    },
                ]
        return tokens

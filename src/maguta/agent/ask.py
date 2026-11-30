"""Answering one question end to end, shared by the command line and the web service.

One question is one trace: the planner (when asked for), each sub question's model turns
and tool calls, and the entailment checks all nest under it. The trace is scored with
whether the answer was verified and with its outcome (pass, repair or refuse).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from mcp.server.mcpserver import MCPServer

from maguta import observe
from maguta.agent.lookup import Answer, ChatModel, LookupAgent
from maguta.agent.planner import Planner, Step
from maguta.country import ZIMBABWE, Country
from maguta.verify.entail import ChatEntailer


@dataclass
class Asked:
    answer: Answer
    steps: list[dict[str, Any]] = field(default_factory=list)
    plan_note: str | None = None
    tokens: int = 0  # the answer's and the entailment checks'
    trace_id: str | None = None


def step_record(step: Step, answer: Answer | None) -> dict[str, Any]:
    return {
        "id": step.id,
        "question": step.question,
        "depends_on": list(step.depends_on),
        "answer": answer.text if answer else None,
        "verified": answer.verified if answer else False,
        "outcome": answer.outcome if answer else "refuse",
        "problems": answer.problems if answer else [],
        "cited": list(answer.cited) if answer else [],
    }


class Asker:
    """Holds what every question shares: the MCP tools, the model and the place names."""

    def __init__(
        self,
        server: MCPServer,
        model: ChatModel,
        places: Sequence[str] | Callable[[], Sequence[str]],
        home: Country = ZIMBABWE,
    ) -> None:
        self.server = server
        self.model = model
        self.home = home
        self._places = places
        self._cached: tuple[str, ...] | None = None

    @property
    def places(self) -> tuple[str, ...]:
        """The gazetteer the ledger checks places against, read once."""
        if self._cached is None:
            p = self._places() if callable(self._places) else self._places
            self._cached = tuple(p)
        return self._cached

    def ask(self, question: str, plan: bool = False) -> Asked:
        entailer = ChatEntailer(self.model)
        agent = LookupAgent(
            self.server, self.model, entailer=entailer, places=self.places, home=self.home
        )
        with observe.span("question", as_type="agent", input=question) as root:
            asked = Asked(answer=Answer(question=question, text="", verified=False, cited=()))
            if plan:
                planned = Planner(agent, self.model).answer(question)
                asked.answer = planned.final
                asked.steps = [step_record(s, planned.answers.get(s.id)) for s in planned.steps]
                asked.plan_note = planned.plan_note
            else:
                asked.answer = agent.answer(question)
            answer = asked.answer
            asked.tokens = answer.tokens + entailer.tokens
            root.update(
                output=answer.text,
                metadata={
                    "plan": plan,
                    "outcome": answer.outcome,
                    "cited": len(answer.cited),
                    "tool_calls": len(answer.tool_uses),
                    "tokens": asked.tokens,
                    "model": answer.model,
                },
            )
            observe.score("verified", 1.0 if answer.verified else 0.0)
            observe.score("outcome", answer.outcome)
            asked.trace_id = observe.trace_id()
        return asked

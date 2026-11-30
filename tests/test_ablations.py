"""The ablation switches: each removes exactly one part of K."""

from __future__ import annotations

from typing import Any

from maguta.agent.lookup import LookupAgent, openai_tools
from maguta.eval.systems import Full
from maguta.tools.server import build_server
from maguta.verify.entail import ChatEntailer
from tests.test_agent import BEITBRIDGE, PHASE_ID, ScriptedModel, StubLookups, _text

INVENTED = f"Beitbridge is at phase 3 [{PHASE_ID}], with 120,000 people affected."


def test_without_the_verifier_an_invented_figure_ships() -> None:
    model = ScriptedModel([BEITBRIDGE, _text(INVENTED)])
    agent = LookupAgent(build_server(StubLookups()), model, verify=False)
    answer = agent.answer("Beitbridge?")
    assert answer.verified
    assert answer.outcome == "pass"
    assert answer.text == INVENTED
    assert answer.problems == []
    assert answer.cited == (PHASE_ID,)


def test_without_traversal_graph_query_is_gone_and_nothing_else() -> None:
    def names(server: Any) -> set[str]:
        return {t["function"]["name"] for t in openai_tools(server)}

    full = names(build_server(StubLookups()))
    ablated = names(build_server(StubLookups(), traversal=False))
    assert full - ablated == {"graph_query"}


def test_without_the_planner_the_agent_answers_the_question_directly() -> None:
    model = ScriptedModel([BEITBRIDGE, _text(f"Beitbridge is at phase 3 [{PHASE_ID}].")])
    agent = LookupAgent(build_server(StubLookups()), model)
    system = Full(agent, model, ChatEntailer(model), plan=False, name="K-noplan")
    answer = system.ask("Beitbridge and Gwanda: phases and rainfall?")
    assert system.name == "K-noplan"
    assert not answer.refused
    assert answer.cited == (PHASE_ID,)
    # one tool round and one answer: no planning call was made
    assert len(model.seen) == 2

"""Plan and execute: plan validation, step order and context, synthesis under the checks."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from typer.testing import CliRunner

from maguta import cli
from maguta.agent.lookup import REFUSAL, LookupAgent, ModelTurn, _figures, check_answer
from maguta.agent.planner import MAX_STEPS, PlanError, Planner, Step, parse_plan
from maguta.tools.server import build_server
from tests.test_agent import (
    BEITBRIDGE,
    EXPOSURE_ID,
    PHASE_ID,
    ScriptedModel,
    StubLookups,
    _text,
    _tool,
)


def _plan(*steps: dict[str, Any]) -> ModelTurn:
    return _text(json.dumps({"steps": list(steps)}))


def _planner(*turns: ModelTurn) -> tuple[Planner, ScriptedModel, StubLookups]:
    stub = StubLookups()
    model = ScriptedModel(turns)
    agent = LookupAgent(build_server(stub), model)
    return Planner(agent, model), model, stub


# ---------- plan validation ----------
def test_parse_plan_accepts_a_dag_with_prose_around_it() -> None:
    steps = [{"id": "a", "question": "q1"}, {"id": "b", "question": "q2", "depends_on": ["a"]}]
    text = "Plan:\n" + json.dumps({"steps": steps}) + "\nDone."
    assert parse_plan(text) == [Step("a", "q1"), Step("b", "q2", ("a",))]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("no json here", "no JSON object"),
        ('{"plan": []}', "is not"),
        ('{"steps": []}', f"1 to {MAX_STEPS} steps"),
        (json.dumps({"steps": [{"question": f"q{i}"} for i in range(MAX_STEPS + 1)]}), "steps"),
        ('{"steps": [{"id": "a"}]}', "without a question"),
        ('{"steps": [{"id": "a", "question": "q"}, {"id": "a", "question": "r"}]}', "duplicate"),
        ('{"steps": [{"id": "a", "question": "q", "depends_on": ["b"]}]}', "not earlier steps"),
    ],
)
def test_parse_plan_refuses_invalid_plans(text: str, message: str) -> None:
    with pytest.raises(PlanError, match=message):
        parse_plan(text)


def test_missing_ids_are_numbered() -> None:
    assert [s.id for s in parse_plan('{"steps": [{"question": "a"}, {"question": "b"}]}')] == [
        "s1",
        "s2",
    ]


# ---------- execution ----------
def test_steps_run_in_order_with_context_then_synthesis() -> None:
    planner, model, stub = _planner(
        _plan(
            {"id": "s1", "question": "Phase in Beitbridge?"},
            {"id": "s2", "question": "People exposed nationally?", "depends_on": ["s1"]},
        ),
        BEITBRIDGE,
        _text(f"Beitbridge is at phase 3 [{PHASE_ID}]."),
        _tool("get_figures", {"pcode": "ZW"}),
        _text(f"6,956,355 people [{EXPOSURE_ID}]."),
        _text(
            f"Beitbridge is at phase 3 [{PHASE_ID}]; nationally 6,956,355 people [{EXPOSURE_ID}]."
        ),
    )
    planned = planner.answer("Beitbridge and the country?")
    assert [s.id for s in planned.steps] == ["s1", "s2"]
    assert all(a.verified for a in planned.answers.values())
    final = planned.final
    assert final.verified
    assert final.cited == (PHASE_ID, EXPOSURE_ID)
    assert [u.name for u in final.tool_uses] == ["get_figures", "get_figures"]
    assert final.tokens > 0
    # step s2 saw step s1's verified answer as context
    s2_messages = model.seen[3]
    assert any("Already established" in str(m.get("content")) for m in s2_messages)
    assert stub.calls == [("figures", ("ZW1601", "fews_net.")), ("figures", ("ZW", None))]


def test_a_later_step_may_cite_an_earlier_steps_figure() -> None:
    planner, _, _ = _planner(
        _plan(
            {"id": "s1", "question": "Phase?"},
            {"id": "s2", "question": "Restate", "depends_on": ["s1"]},
        ),
        BEITBRIDGE,
        _text(f"Phase 3 [{PHASE_ID}]."),
        _text(f"As found, phase 3 [{PHASE_ID}]."),  # no tool call: builds on s1
        _text(f"Phase 3 [{PHASE_ID}]."),
    )
    assert planner.answer("?").final.verified


def test_single_step_plans_skip_synthesis() -> None:
    planner, model, _ = _planner(
        _plan({"id": "s1", "question": "Phase in Beitbridge?"}),
        BEITBRIDGE,
        _text(f"Phase 3 [{PHASE_ID}]."),
    )
    planned = planner.answer("Phase in Beitbridge?")
    assert planned.final.verified
    assert planned.final.text == f"Phase 3 [{PHASE_ID}]."
    assert len(model.seen) == 3  # plan, tool turn, answer: no synthesis call


def test_an_invalid_plan_falls_back_to_one_step() -> None:
    planner, _, _ = _planner(
        _text("I would look up the phase."),
        BEITBRIDGE,
        _text(f"Phase 3 [{PHASE_ID}]."),
    )
    planned = planner.answer("Phase in Beitbridge?")
    assert planned.steps == [Step("s1", "Phase in Beitbridge?")]
    assert "plan rejected" in planned.plan_note
    assert planned.final.verified


def test_a_refused_step_stops_the_run() -> None:
    planner, model, _ = _planner(
        _plan({"id": "s1", "question": "a"}, {"id": "s2", "question": "b", "depends_on": ["s1"]}),
        _text("120 people."),
        _text("120 people."),
    )
    planned = planner.answer("?")
    assert set(planned.answers) == {"s1"}
    assert not planned.final.verified
    assert planned.final.text == REFUSAL
    assert planned.final.problems == ["step s1 was refused"]
    assert len(model.seen) == 3  # s2 never ran, no synthesis


def test_synthesis_is_checked_and_repaired_once() -> None:
    steps = (
        _plan({"id": "s1", "question": "a"}, {"id": "s2", "question": "b"}),
        BEITBRIDGE,
        _text(f"Phase 3 [{PHASE_ID}]."),
        _tool("get_figures", {"pcode": "ZW"}),
        _text(f"6,956,355 people [{EXPOSURE_ID}]."),
    )
    fixed, _, _ = _planner(
        *steps,
        _text(f"Phase 3 [{PHASE_ID}] and 7,000,001 people."),
        _text(f"Phase 3 [{PHASE_ID}]."),
    )
    final = fixed.answer("?").final
    assert final.verified
    assert "7,000,001" in final.problems[0]

    refused, _, _ = _planner(*steps, _text("Sum: 9 [res_0000000000000000]."), _text("Sum: 9."))
    final = refused.answer("?").final
    assert not final.verified
    assert final.text == REFUSAL


# ---------- checks the planner relies on ----------
def test_graph_query_rows_register_every_figure_they_hold() -> None:
    rows = {
        "rows": [
            {
                "d.name": "Gwanda",
                "p.output_id": PHASE_ID,
                "r.output_id": EXPOSURE_ID,
                "r.value": 45.72,
            }
        ]
    }
    assert [f["output_id"] for f in _figures(rows)] == [PHASE_ID, EXPOSURE_ID]
    phase, exposure = _figures(rows)
    assert "value" not in phase  # r.value belongs to r.output_id, not to p.output_id
    assert exposure["value"] == 45.72
    assert exposure["place"] == "Gwanda"  # the row names one place
    seen = {PHASE_ID: phase, EXPOSURE_ID: exposure}
    assert check_answer(f"Gwanda had 45.72% [{EXPOSURE_ID}].", seen) == []
    assert "45.72" in check_answer(f"Gwanda had 45.72% [{PHASE_ID}].", seen)[0]


def test_numbers_from_the_question_may_be_repeated() -> None:
    seen = {PHASE_ID: {"output_id": PHASE_ID, "value": 42.56, "unit": "% of average"}}
    text = f"Beitbridge had 42.56% [{PHASE_ID}], below 50%."
    assert check_answer(text, seen, "Which districts are below 50%?") == []
    assert check_answer(text, seen, "Which districts are dry?") != []


def test_a_crashing_tool_is_reported_to_the_model() -> None:
    class Crashing(StubLookups):
        def find_place(self, name: str) -> list[dict[str, Any]]:
            raise RuntimeError("boom")

    model = ScriptedModel([_tool("find_place", {"name": "x"}), _text("No figures.")])
    LookupAgent(build_server(Crashing()), model).answer("?")
    reply = next(m for m in model.seen[-1] if m["role"] == "tool")
    assert "tool find_place failed" in reply["content"]


def test_cli_ask_plan_prints_steps_and_bundles_the_plan(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    @contextmanager
    def no_driver() -> Iterator[None]:
        yield None

    model = ScriptedModel(
        [
            _plan({"id": "s1", "question": "Phase in Beitbridge?"}),
            BEITBRIDGE,
            _text(f"Phase 3 [{PHASE_ID}]."),
        ]
    )
    monkeypatch.setattr(cli, "AzureChat", lambda _settings: model)
    monkeypatch.setattr(cli, "_driver", no_driver)
    monkeypatch.setattr(cli, "Lookups", lambda *_: StubLookups())
    path = tmp_path / "a.json"
    out = CliRunner().invoke(cli.app, ["ask", "--plan", "Beitbridge?", "--bundle", str(path)])
    assert out.exit_code == 0, out.output
    assert "step s1 (after -): Phase in Beitbridge?" in out.output
    plan = json.loads(path.read_text(encoding="utf-8"))["plan"]
    assert plan == [
        {
            "id": "s1",
            "question": "Phase in Beitbridge?",
            "depends_on": [],
            "answer": f"Phase 3 [{PHASE_ID}].",
            "verified": True,
            "outcome": "pass",
            "problems": [],
            "cited": [PHASE_ID],
        }
    ]

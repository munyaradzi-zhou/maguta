"""The evaluation gate: question choice, the pass rule and the summary."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from maguta.eval.bench import read_bench
from maguta.eval.gate import Gate, choose, compare, measured, read_gate, rules_version, summary

BENCH = read_bench(Path("eval/benchmark/magutabench_v1.json"))


def _gate(**kw: Any) -> Gate:
    ids = choose(BENCH, 2, seed=1)
    baseline = dict.fromkeys(ids, True)
    kw.setdefault("baseline", baseline)
    return Gate(BENCH.version, rules_version(), "chat-mini", ids, **kw)


def _records(gate: Gate, wrong: tuple[str, ...] = ()) -> dict[str, dict[str, Any]]:
    return {
        q: {"correct": q not in wrong, "reason": "wrong" if q in wrong else "ok", "tokens": 10}
        for q in gate.questions
    }


def test_choose_is_stratified_deterministic_and_in_bench_order() -> None:
    ids = choose(BENCH, 3, seed=7)
    assert ids == choose(BENCH, 3, seed=7)
    assert ids != choose(BENCH, 3, seed=8)
    slices = [q.slice for q in BENCH.questions if q.id in ids]
    assert {s: slices.count(s) for s in set(slices)} == {
        "lookup": 3,
        "computation": 3,
        "multi_hop": 3,
        "trap": 3,
        "report": 3,
    }
    order = [q.id for q in BENCH.questions]
    assert ids == sorted(ids, key=order.index)


def test_a_run_within_tolerance_passes_and_reports_flips() -> None:
    gate = _gate(tolerance=2)
    gate.baseline[gate.questions[0]] = False
    lookups = [q for q in gate.questions if q.startswith("lookup")]
    records = _records(gate, wrong=(lookups[1],))
    verdict = compare(gate, BENCH, records)
    assert verdict.passed
    assert verdict.correct == len(gate.questions) - 1
    assert verdict.regressions == [lookups[1]]
    assert verdict.fixes == [gate.questions[0]]
    assert verdict.tokens == 10 * len(gate.questions)


def test_falling_below_the_floor_fails() -> None:
    gate = _gate(tolerance=1)
    non_trap = [q for q in gate.questions if not q.startswith("trap")]
    verdict = compare(gate, BENCH, _records(gate, wrong=tuple(non_trap[:2])))
    assert not verdict.passed
    assert any("below the floor" in p for p in verdict.problems)


def test_one_trap_regression_fails_with_zero_tolerance() -> None:
    gate = _gate(tolerance=5, trap_tolerance=0)
    trap = next(q for q in gate.questions if q.startswith("trap"))
    verdict = compare(gate, BENCH, _records(gate, wrong=(trap,)))
    assert not verdict.passed
    assert verdict.trap_regressions == [trap]


def test_missing_answers_and_changed_rules_fail() -> None:
    gate = _gate(tolerance=30)
    records = _records(gate)
    records[gate.questions[0]] = {"error": "RateLimitError()"}
    del records[gate.questions[1]]
    verdict = compare(gate, BENCH, records)
    assert any("no answer for 2" in p for p in verdict.problems)
    stale = _gate(tolerance=30)
    stale.rules_version = "0.9"
    assert any("measure it again" in p for p in compare(stale, BENCH, _records(stale)).problems)


def test_measure_writes_the_baseline_and_round_trips(tmp_path: Path) -> None:
    gate = _gate(baseline={})
    gate.rules_version = "0.9"  # measured under older rules
    wrong = gate.questions[3]
    measured(gate, _records(gate, wrong=(wrong,)), "9.9")
    assert gate.rules_version == rules_version()
    assert gate.bench_version == "9.9"
    assert gate.baseline_correct == len(gate.questions) - 1
    assert gate.measured_at
    assert gate.tokens == 10 * len(gate.questions)
    gate.write(tmp_path / "g.json")
    assert read_gate(tmp_path / "g.json") == gate


def test_summary_lists_problems_and_regressions() -> None:
    gate = _gate(tolerance=0)
    wrong = gate.questions[2]
    records = _records(gate, wrong=(wrong,))
    text = summary(gate, compare(gate, BENCH, records), records)
    assert text.startswith("## MagutaBench gate failed")
    assert f"| `{wrong}` | wrong |" in text

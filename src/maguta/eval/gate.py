"""The evaluation gate: a fixed MagutaBench subset that every change to the agent must pass.

A gate file names the questions (a stratified sample, the same count from every slice), the
deployment they are asked with, and the baseline: which of them the full system answered
correctly when the gate was last measured. A run passes when

- it answers at least the baseline count minus ``tolerance`` correctly (the model is not
  fully deterministic, even at temperature 0), and
- no more than ``trap_tolerance`` trap questions that the baseline handled now fail, since a
  trap failure means stating a figure Maguta does not have.

The baseline is measured, never typed: ``maguta bench gate --measure`` runs the subset and
writes what it got. A change that improves the agent raises the baseline the same way.
"""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from maguta.eval.bench import Bench
from maguta.eval.score import CHANGELOG as RULES_CHANGELOG

GATE_VERSION = 1
TRAP = "trap"


def rules_version() -> str:
    """The scoring rules version: the first word of the newest changelog entry."""
    return RULES_CHANGELOG[-1].split()[0]


@dataclass
class Gate:
    bench_version: str
    rules_version: str
    deployment: str
    questions: list[str]
    baseline: dict[str, bool] = field(default_factory=dict)  # question id -> correct
    tolerance: int = 2
    trap_tolerance: int = 0
    measured_at: str = ""
    tokens: int = 0  # all questions together, when measured
    version: int = GATE_VERSION

    @property
    def baseline_correct(self) -> int:
        return sum(self.baseline.get(q, False) for q in self.questions)

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=1) + "\n", encoding="utf-8", newline="\n")


def read_gate(path: Path) -> Gate:
    return Gate(**json.loads(path.read_text(encoding="utf-8")))


def choose(bench: Bench, per_slice: int, seed: int) -> list[str]:
    """``per_slice`` questions from every slice, drawn with ``seed``, in bench order."""
    by_slice: defaultdict[str, list[str]] = defaultdict(list)
    for q in bench.questions:
        by_slice[q.slice].append(q.id)
    rng = random.Random(seed)
    chosen = {i for ids in by_slice.values() for i in rng.sample(ids, min(per_slice, len(ids)))}
    return [q.id for q in bench.questions if q.id in chosen]


@dataclass
class Verdict:
    passed: bool
    correct: int
    baseline_correct: int
    asked: int
    regressions: list[str]  # baseline correct, now wrong (or errored)
    fixes: list[str]  # baseline wrong, now correct
    trap_regressions: list[str]
    problems: list[str]
    tokens: int


def compare(gate: Gate, bench: Bench, records: dict[str, dict[str, Any]]) -> Verdict:
    """Judge one run of the gate questions against the baseline."""
    slices = {q.id: q.slice for q in bench.questions}
    now = {q: bool(records.get(q, {}).get("correct")) for q in gate.questions}
    regressions = [q for q in gate.questions if gate.baseline.get(q) and not now[q]]
    fixes = [q for q in gate.questions if not gate.baseline.get(q) and now[q]]
    traps = [q for q in regressions if slices.get(q) == TRAP]
    correct = sum(now.values())
    problems = []
    if bench.version != gate.bench_version:
        problems.append(f"bench is {bench.version}, the gate was measured on {gate.bench_version}")
    if rules_version() != gate.rules_version:
        problems.append(
            f"scoring rules are {rules_version()}, the gate was measured under "
            f"{gate.rules_version}: measure it again"
        )
    floor = gate.baseline_correct - gate.tolerance
    if correct < floor:
        problems.append(f"{correct} correct, below the floor of {floor}")
    if len(traps) > gate.trap_tolerance:
        problems.append(f"{len(traps)} trap questions regressed: {', '.join(traps)}")
    missing = [q for q in gate.questions if q not in records or records[q].get("error")]
    if missing:
        problems.append(f"no answer for {len(missing)}: {', '.join(missing)}")
    return Verdict(
        passed=not problems,
        correct=correct,
        baseline_correct=gate.baseline_correct,
        asked=len(gate.questions),
        regressions=regressions,
        fixes=fixes,
        trap_regressions=traps,
        problems=problems,
        tokens=sum(int(records.get(q, {}).get("tokens") or 0) for q in gate.questions),
    )


def measured(gate: Gate, records: dict[str, dict[str, Any]], bench_version: str = "") -> Gate:
    """The gate with its baseline set from a run, under the bench and rules in force."""
    gate.rules_version = rules_version()
    gate.bench_version = bench_version or gate.bench_version
    gate.baseline = {q: bool(records.get(q, {}).get("correct")) for q in gate.questions}
    gate.tokens = sum(int(records.get(q, {}).get("tokens") or 0) for q in gate.questions)
    gate.measured_at = datetime.now(UTC).isoformat(timespec="seconds")
    return gate


def summary(gate: Gate, verdict: Verdict, records: dict[str, dict[str, Any]]) -> str:
    """Markdown for the pull request's check summary."""
    head = "passed" if verdict.passed else "failed"
    lines = [
        f"## MagutaBench gate {head}",
        "",
        f"**{verdict.correct}/{verdict.asked}** correct; baseline {verdict.baseline_correct}, "
        f"floor {verdict.baseline_correct - gate.tolerance}. "
        f"Bench {gate.bench_version}, rules {gate.rules_version}, `{gate.deployment}`, "
        f"{verdict.tokens:,} tokens.",
        "",
    ]
    lines += [f"- {p}" for p in verdict.problems]
    for title, ids in (("Regressions", verdict.regressions), ("Now correct", verdict.fixes)):
        if ids:
            lines += ["", f"### {title}", "", "| Question | Reason |", "|---|---|"]
            lines += [f"| `{q}` | {records.get(q, {}).get('reason', 'no answer')} |" for q in ids]
    return "\n".join(lines) + "\n"

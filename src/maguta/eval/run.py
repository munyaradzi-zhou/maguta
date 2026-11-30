"""Running MagutaBench and comparing systems.

``run`` asks every question, scores it and appends one JSON line per answer, so a long run
that stops can resume where it left off: questions already answered without error are
skipped. ``report`` reads the answer files and writes the comparison: accuracy per slice,
paired McNemar tests of K full against each baseline (exact binomial form, as in my
thesis), refusal recall and false refusals, claim checks, tokens and latency.
"""

from __future__ import annotations

import itertools
import json
import math
import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from maguta.eval.bench import CHANGELOG as BENCH_CHANGELOG
from maguta.eval.bench import SLICES, Bench, Question, bench_stem
from maguta.eval.score import _DECLINE_RE, CHANGELOG, Reply, score, should_refuse
from maguta.eval.systems import System, SystemAnswer

ANSWERABLE = ("value", "phase", "set", "report")


def answers_path(
    directory: Path, version: str, system: str, tag: str, country: str = "ZWE"
) -> Path:
    """Answers of one system in one run; ``tag`` names the run (the model deployment)."""
    return directory / f"{bench_stem(version, country)}_{system}_{tag}.jsonl"


def discover(
    directory: Path, version: str, country: str = "ZWE"
) -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
    """Every stored run of one country's bench: tag → system → id → record."""
    prefix = bench_stem(version, country) + "_"
    runs: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for path in sorted(directory.glob(prefix + "*_*.jsonl")):
        system, _, tag = path.stem.removeprefix(prefix).partition("_")
        if answers := read_answers(path):
            runs.setdefault(tag, {})[system] = answers
    return runs


def read_answers(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return {r["id"]: r for r in records}  # a later line for the same id replaces an earlier one


def declined(answer: SystemAnswer) -> bool:
    """Refused, or declined in words without stating figures."""
    if answer.refused:
        return True
    return bool(_DECLINE_RE.search(answer.text)) and not any(c.isdigit() for c in answer.text)


def run(
    bench: Bench,
    system: System,
    out: Path,
    questions: Sequence[Question] | None = None,
    progress: Callable[[str], None] = lambda _: None,
) -> dict[str, dict[str, Any]]:
    done = {k: r for k, r in read_answers(out).items() if not r.get("error")}
    out.parent.mkdir(parents=True, exist_ok=True)
    for q in questions if questions is not None else bench.questions:
        if q.id in done:
            continue
        try:
            answer = system.ask(q.question)
        except Exception as exc:  # recorded, and asked again on the next run
            record: dict[str, Any] = {
                "id": q.id,
                "slice": q.slice,
                "system": system.name,
                # an API error's body carries the provider's reason, which repr drops
                "error": f"{type(exc).__name__}: {getattr(exc, 'body', None) or exc}",
            }
        else:
            reply = Reply(answer.text, answer.refused, answer.cited, answer.figures)
            s = score(q, reply, bench.names)
            record = {
                "id": q.id,
                "slice": q.slice,
                "system": system.name,
                **asdict(s),
                "cited_urls": {k: f.get("url") for k, f in answer.figures.items()},
                **{k: v for k, v in asdict(answer).items() if k != "figures"},
                "declined": declined(answer),
            }
            done[q.id] = record
        with out.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(record, default=str) + "\n")
        progress(
            f"{system.name} {q.id}: "
            + ("error " + record["error"] if "error" in record else record["reason"])
        )
    return done


# ---------- statistics ----------
def mcnemar(b: int, c: int) -> float:
    """Exact two sided McNemar p value from the discordant pairs b and c."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2**n
    return float(min(1.0, 2 * tail))


def _percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)]


def _accuracy(records: Iterable[dict[str, Any]]) -> tuple[int, int]:
    rows = list(records)
    return sum(bool(r["correct"]) for r in rows), len(rows)


def rescore(bench: Bench, records: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Score stored answers again under the current rules (no question is asked again)."""
    by_id = {q.id: q for q in bench.questions}
    out = {}
    for i, r in records.items():
        if i not in by_id or r.get("error"):
            continue
        figures = {k: {"url": u} for k, u in (r.get("cited_urls") or {}).items()}
        reply = Reply(r["text"], r["refused"], tuple(r["cited"]), figures)
        out[i] = {**r, **asdict(score(by_id[i], reply, bench.names))}
    return out


def compare_runs(
    bench: Bench,
    system: str,
    runs: dict[str, dict[str, dict[str, Any]]],
    labels: dict[str, str] | None = None,
) -> str:
    """One system across runs (tag → id → record): accuracy per slice, McNemar per pair."""
    runs = {t: rescore(bench, r) for t, r in runs.items()}
    tags = list(runs)
    lines = [
        f"## {system} across runs",
        "",
        *(f"- `{t}`: {(labels or {}).get(t, t)}" for t in tags),
        "",
        "| Slice | n | " + " | ".join(f"`{t}`" for t in tags) + " |",
        "|---|---|" + "---|" * len(tags),
    ]
    for slice_ in (*SLICES, "all"):
        ids = [q.id for q in bench.questions if slice_ in ("all", q.slice)]
        cells = []
        for t in tags:
            hit, n = _accuracy(runs[t][i] for i in ids if i in runs[t])
            cells.append(f"{hit}/{n} ({hit / n:.0%})" if n else "not run")
        label = "**all**" if slice_ == "all" else slice_.replace("_", " ")
        lines.append(f"| {label} | {len(ids)} | " + " | ".join(cells) + " |")
    lines += ["", "| From | To | Paired | Right only in To | Right only in From | p |"]
    lines += ["|---|---|---|---|---|---|"]
    for before, after in itertools.pairwise(tags):
        paired = [i for i in runs[before] if i in runs[after]]
        b = sum(runs[after][i]["correct"] and not runs[before][i]["correct"] for i in paired)
        c = sum(runs[before][i]["correct"] and not runs[after][i]["correct"] for i in paired)
        lines.append(
            f"| `{before}` | `{after}` | {len(paired)} | {b} | {c} | {mcnemar(b, c):.2g} |"
        )
    tokens = [
        f"`{t}` {statistics.mean(r['tokens'] for r in runs[t].values()):,.0f} tokens, "
        f"{_percentile([r['seconds'] for r in runs[t].values()], 0.5):.1f} s median"
        for t in tags
    ]
    lines += ["", "Cost per answer: " + "; ".join(tokens) + "."]
    return "\n".join(lines) + "\n"


def report(bench: Bench, results: dict[str, dict[str, dict[str, Any]]], title: str = "") -> str:
    """Markdown comparison of the systems in ``results`` (system → id → record)."""
    results = {s: rescore(bench, r) for s, r in results.items()}
    systems = [s for s in ("K", "B1", "B0") if s in results] + sorted(
        s for s in results if s not in ("K", "B1", "B0")
    )
    by_id = {q.id: q for q in bench.questions}
    lines = [
        f"# MagutaBench v{bench.version} results" + (f": {title}" if title else ""),
        "",
        f"{len(bench.questions)} questions over {len(bench.snapshots)} pinned snapshots. "
        "Scoring rules: `maguta.eval.score`.",
        "",
        "## Accuracy by slice",
        "",
        "| Slice | n | " + " | ".join(systems) + " |",
        "|---|---|" + "---|" * len(systems),
    ]
    for slice_ in (*SLICES, "all"):
        ids = [q.id for q in bench.questions if slice_ in ("all", q.slice)]
        cells = []
        for s in systems:
            hit, n = _accuracy(results[s][i] for i in ids if i in results[s])
            cells.append(f"{hit}/{n} ({hit / n:.0%})" if n else "not run")
        label = "**all**" if slice_ == "all" else slice_.replace("_", " ")
        lines.append(f"| {label} | {len(ids)} | " + " | ".join(cells) + " |")

    if "K" in results:
        lines += ["", "## Paired comparison with K full (McNemar, exact)", ""]
        lines += ["| Baseline | Paired | K right, baseline wrong | K wrong, baseline right | p |"]
        lines += ["|---|---|---|---|---|"]
        for s in systems:
            if s == "K":
                continue
            paired = [i for i in results["K"] if i in results[s]]
            b = sum(results["K"][i]["correct"] and not results[s][i]["correct"] for i in paired)
            c = sum(not results["K"][i]["correct"] and results[s][i]["correct"] for i in paired)
            lines.append(f"| {s} | {len(paired)} | {b} | {c} | {mcnemar(b, c):.2g} |")

    lines += ["", "## Refusals, claims and cost", ""]
    lines += [
        "| System | Refusal recall (no answer exists) | False refusals (answerable) | "
        "Claims checked | Unchecked claims shipped | Tokens per answer | Latency p50 / p95 (s) |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in systems:
        rows = list(results[s].values())
        traps = [r for r in rows if should_refuse(by_id[r["id"]])]
        answerable = [r for r in rows if by_id[r["id"]].kind in ANSWERABLE]
        recall = sum(r["correct"] for r in traps) / len(traps) if traps else 0.0
        false = sum(r["declined"] for r in answerable)
        claims = sum(r.get("claims", 0) for r in rows)
        unchecked = sum(r.get("claims_unchecked", 0) for r in rows)
        seconds = [r["seconds"] for r in rows]
        checked = f"{claims - unchecked}/{claims}" if claims else "none (no verifier)"
        tokens = statistics.mean(r["tokens"] for r in rows)
        lines.append(
            f"| {s} | {recall:.0%} of {len(traps)} | {false} of {len(answerable)} | {checked} | "
            f"{unchecked if claims else 'all'} | {tokens:,.0f} | "
            f"{_percentile(seconds, 0.5):.1f} / {_percentile(seconds, 0.95):.1f} |"
        )
    if "K" in results:
        outcomes: dict[str, int] = {}
        for r in results["K"].values():
            outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
        lines += [
            "",
            "K outcomes: " + ", ".join(f"{k} {v}" for k, v in sorted(outcomes.items())) + ".",
        ]
    hand_check = bench.stem.replace("magutabench", "hand_check")
    lines += [
        "",
        "## Notes",
        "",
        "- B0 cites nothing, so it cannot score on the report slice by construction.",
        "- Scoring is rule based (`maguta.eval.score`): a decline is read from wording, and a "
        "set answer from the district names it mentions. Each verdict records its reason in "
        "the answer files.",
        f"- Hand check: {len(bench.hand_check)} questions sampled and recomputed from the raw "
        f"snapshots; result in `eval/benchmark/{hand_check}.md`.",
        "",
        "## Bench changelog",
        "",
        *(f"- {entry}" for entry in BENCH_CHANGELOG),
        "",
        "## Scoring changelog",
        "",
        *(f"- {entry}" for entry in CHANGELOG),
    ]
    return "\n".join(lines) + "\n"

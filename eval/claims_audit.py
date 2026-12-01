"""Independent audit of the numbers in shipped benchmark answers.

Maguta's claim ledger checks every number before an answer ships, so counting what the
ledger accepted would only repeat it. This script checks the shipped answers another way,
with plain neo4j and qdrant clients and none of Maguta's verification code: every number
an answer states is looked up in the figures and passages that answer cites.

A number counts as supported when one of these holds:

- it is the value of a figure cited in its sentence (or, for a sentence without a
  citation, the next citation in its paragraph), at the precision shown: 0.53 for
  0.5344, 6.96 million for 6,956,355;
- it is another number in that figure's stored row (months behind, a period date);
- it appears in a cited report passage, or in the question;
- it is a year or day of the month inside the period of a figure cited in the sentence;
- for an ALPS figure, it is the months between the figure's month and the newest month of
  that indicator in its country (the "months behind" a lookup reports).

A figure supports a number only if the sentence names the figure's place or market, or
names no place at all: Harare's figure does not support a number about Harare Rural.
Place names are matched whole, longest first, from the graph's places and markets.

A phase stated as a figure ("Harare is in Phase 3") is a claim and is checked. Numbers
inside ids and model names, thresholds ("Phase 3 or above") and list markers are not
claims about data and are skipped. Every unsupported number is
printed with its sentence, for reading.

Run from the repository root, with the graph and the report index up:
``uv run python -I eval/claims_audit.py .`` (reads MAGUTA_NEO4J_PASSWORD from the
environment). Writes ``eval/reports/claims_audit_v1.md``.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

from neo4j import GraphDatabase
from qdrant_client import QdrantClient, models

root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
REPORTS = root / "eval/reports"
RUNS = (  # (answers file, bench file, label)
    ("magutabench_v1_K_single-step-v1", "magutabench_v1", "K, gpt-4.1-mini, Zimbabwe"),
    ("magutabench_v1_K_gpt-oss-120b", "magutabench_v1", "K, gpt-oss-120b, Zimbabwe"),
    ("magutabench_v1_K_chat-miniv2", "magutabench_v1", "K (planner), gpt-6-sol, Zimbabwe"),
    ("magutabench_mwi_v1_K_chat-mini", "magutabench_mwi_v1", "K, gpt-4.1-mini, Malawi"),
    ("magutabench_v1_B1_chat-mini", "magutabench_v1", "B1 (no verifier), gpt-4.1-mini"),
    ("magutabench_v1_B1_chat-miniv2", "magutabench_v1", "B1 (no verifier), gpt-6-sol"),
)
ID_RE = re.compile(r"\b(?:res|psg|drv)_[0-9a-f]{16}\b")
NUM_RE = re.compile(
    r"(?<![\w.])-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*(?:million|thousand))?\s?%?(?![\w])"
)
SKIP_RE = re.compile(r"(?:gpt|ml|top|step|figure)\s*$", re.IGNORECASE)  # names, not data
MONTHS = "january february march april may june july august september october november december"
HALF = 0.5
DAY_DIGITS = 2  # a day of the month

driver = GraphDatabase.driver(
    os.environ.get("MAGUTA_NEO4J_URI", "bolt://localhost:7687"),
    auth=("neo4j", os.environ["MAGUTA_NEO4J_PASSWORD"]),
)
qdrant = QdrantClient(url=os.environ.get("MAGUTA_QDRANT_URL", "http://localhost:6333"))
cache: dict[str, dict[str, Any] | None] = {}
PCODES: dict[str, set[str]] = {}  # place or market name (lower case) -> P-codes
for rec in driver.execute_query(
    "MATCH (n) WHERE (n:Place OR n:Market) AND n.name IS NOT NULL "
    "RETURN n.name AS n, n.pcode AS pcode"
).records:
    PCODES.setdefault(str(rec["n"]).lower(), set()).update([rec["pcode"]] if rec["pcode"] else [])
NAMES = sorted(PCODES, key=len, reverse=True)
REFERENCE_MONTH = (2026, 11)  # the bench's 'now': freshness notes count months to it
PLACE_RE = re.compile(r"\b(" + "|".join(re.escape(n) for n in NAMES) + r")\b", re.IGNORECASE)
NEWEST: dict[tuple[str, str], str] = {
    (str(r["i"]), str(r["c"])): str(r["m"])
    for r in driver.execute_query(
        "MATCH (r:Result)-[:ABOUT]->(p:Place) WHERE r.indicator STARTS WITH 'alps.' "
        "RETURN r.indicator AS i, substring(p.pcode, 0, 2) AS c, max(r.period_start) AS m"
    ).records
}


def places_named(text: str) -> set[str]:
    """Places and markets a sentence names, whole and longest first."""
    return {m.group(1).lower() for m in PLACE_RE.finditer(text)}


def figure(oid: str) -> dict[str, Any] | None:
    if oid not in cache:
        if oid.startswith("psg_"):
            points, _ = qdrant.scroll(
                "fewsnet_reports",
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(key="passage_id", match=models.MatchValue(value=oid))
                    ]
                ),
                limit=1,
                with_payload=True,
            )
            cache[oid] = dict(points[0].payload or {}) if points else None
        else:
            rows = driver.execute_query(
                "MATCH (r:Result {output_id: $id})-[:ABOUT]->(p:Place) "
                "OPTIONAL MATCH (r)-[:AT_MARKET]->(m:Market) "
                "RETURN properties(r) AS r, p.name AS place, p.pcode AS pcode, m.name AS market",
                id=oid,
            ).records
            if rows:
                row = rows[0]
                names = {str(n).lower() for n in (row["place"], row["market"]) if n}
                pcode = str(row["pcode"])
                cache[oid] = {
                    **dict(row["r"]),
                    "_names": names,
                    "_pcode": pcode,
                    "_country": pcode[:2],
                }
            else:
                cache[oid] = None
    return cache[oid]


def parse(raw: str) -> tuple[float, int, float]:
    """Value, decimals shown and multiplier of a number as written."""
    s = raw.replace(",", "").replace("%", "").strip()
    mult = 1.0
    for word, m in (("million", 1e6), ("thousand", 1e3)):
        if s.endswith(word):
            s, mult = s[: -len(word)].strip(), m
    decimals = len(s.split(".")[1]) if "." in s else 0
    return float(s), decimals, mult


def matches(raw: str, value: float) -> bool:
    n, d, mult = parse(raw)
    target = value / mult
    if round(target, d) == n:
        return True
    # a whole number shown for a value like 3.0, or truncation of the last digit
    return d == 0 and mult == 1 and abs(target - n) < HALF and float(int(target)) == target


def row_numbers(f: dict[str, Any]) -> set[str]:
    out = set()
    for k, v in f.items():
        if k in ("text",) or k.startswith("_"):
            continue
        if isinstance(v, (int, float)):
            out.add(f"{v:g}")
        elif isinstance(v, str):
            out.update(re.findall(r"\d+(?:\.\d+)?", v))
    return out


def period_parts(f: dict[str, Any]) -> set[int]:
    parts: set[int] = set()
    for key in ("period_start", "period_end", "month"):
        v = str(f.get(key) or "")[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            d = date.fromisoformat(v)
            parts |= {d.year, d.day}
    start, end = str(f.get("period_start") or "")[:4], str(f.get("period_end") or "")[:4]
    if start.isdigit() and end.isdigit():
        parts |= set(range(int(start), int(end) + 1))
    return parts


def sentences(text: str) -> list[tuple[str, int]]:
    """Sentences with their paragraph number."""
    out = []
    for p, para in enumerate(re.split(r"\n\s*\n|\n(?=[-*\d]+[.)]?\s)", text)):
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“(])|\n", para):
            if s.strip():
                out.append((s.strip(), p))
    return out


def months_behind(f: dict[str, Any]) -> int | None:
    newest = NEWEST.get((str(f.get("indicator")), str(f.get("_country"))))
    start = str(f.get("period_start") or "")
    if not newest or len(start) < 7:  # noqa: PLR2004
        return None
    (y1, m1), (y2, m2) = (map(int, x[:7].split("-")) for x in (start, newest))
    return (y2 - y1) * 12 + m2 - m1


def place_ok(f: dict[str, Any], named: set[str]) -> bool:
    """The sentence names no place, or this figure's place or market, or a place that
    contains it (a province, the country)."""
    if not named or "text" in f or f.get("_names", set()) & named:
        return True
    own = str(f.get("_pcode") or "")
    return any(own.startswith(pc) for n in named for pc in PCODES.get(n, ()))


def months_old(f: dict[str, Any]) -> int | None:
    """Months from a passage's report month to the bench's reference month."""
    month = str(f.get("month") or "")[:7]
    if len(month) < 7:  # noqa: PLR2004
        return None
    y, m = map(int, month.split("-"))
    return (REFERENCE_MONTH[0] - y) * 12 + REFERENCE_MONTH[1] - m


def supported(  # noqa: PLR0911, PLR0917
    raw: str, before: str, after: str, sent: str, ids: list[str], question: str
) -> bool:
    named = places_named(ID_RE.sub(" ", sent))
    figs = [f for f in (figure(i) for i in ids) if f and place_ok(f, named)]
    n, d, mult = parse(raw)
    plain = raw.replace(",", "").replace("%", "").strip()
    if plain in question.replace(",", "") or raw in question:
        return True
    for f in figs:
        if "text" in f:  # a report passage: the number must be in it
            if plain in str(f["text"]).replace(",", "") or raw in str(f["text"]):
                return True
            if after.startswith(" months old") and months_old(f) == int(n):
                return True  # Maguta's freshness note on the passage
            continue
        if isinstance(f.get("value"), (int, float)) and matches(raw, float(f["value"])):
            return True
        if mult == 1 and d == 0 and plain in row_numbers(f):
            return True
        if mult == 1 and d == 0 and int(n) in period_parts(f):
            return True
        if mult == 1 and d == 0 and months_behind(f) == int(n):
            return True
    return False


def audit(text: str, question: str) -> tuple[int, list[tuple[str, str]]]:
    # narrow and no break spaces, non breaking hyphens: written by some models
    text = text.replace("\u202f", " ").replace("\u00a0", " ").replace("\u2011", "-")
    parts = sentences(text)
    count, bad = 0, []
    for k, (sent, para) in enumerate(parts):
        ids = ID_RE.findall(sent)
        if not ids:  # bound to the next citation in its paragraph
            ids = next(
                (ID_RE.findall(s) for s, p in parts[k + 1 :] if p == para and ID_RE.search(s)),
                [],
            )
        if sent.startswith("(") and "removed" in sent:
            continue  # Maguta's own note that it removed a statement
        body = ID_RE.sub(" ", sent)
        body = re.sub(r"\[[^\]]*\]", " ", body)
        for m in NUM_RE.finditer(body):
            raw = m.group(0)
            before = body[: m.start()]
            if SKIP_RE.search(before) or re.match(r"^\s*[-*]?\s*$", before):
                continue  # a phase or step name, or a list marker
            if re.match(r"^\s*(?:or above|or worse|\+|or higher)", body[m.end() :]):
                continue  # 'Phase 3 or above': a threshold name
            if (
                re.search(r"\b(?:" + MONTHS.replace(" ", "|") + r")\s*$", before, re.I)
                and len(raw) <= DAY_DIGITS
            ):
                continue  # 'October 1': part of a date already checked by its year
            count += 1
            if not supported(raw, before, body[m.end() :], sent, ids, question):
                bad.append((raw, sent))
    return count, bad


def main() -> None:
    lines = [
        "# Claim audit v1: numbers in shipped answers, checked against what they cite",
        "",
        "Run on 1 December 2026 by [eval/claims_audit.py](../claims_audit.py), with plain neo4j "
        "and qdrant clients and none of Maguta's verification code. Shipped means not refused.",
        "",
        "| Run | Answers shipped | Numbers stated | Supported | Rate |",
        "|---|---|---|---|---|",
    ]
    details: list[str] = []
    for stem, bench_stem, label in RUNS:
        path = REPORTS / f"{stem}.jsonl"
        if not path.exists():
            continue
        bench = json.loads((root / f"eval/benchmark/{bench_stem}.json").read_text("utf-8"))
        questions = {q["id"]: q["question"] for q in bench["questions"]}
        records = [json.loads(x) for x in path.read_text("utf-8").splitlines() if x.strip()]
        shipped = [r for r in records if not r.get("refused") and r.get("text")]
        total, unsupported = 0, []
        for r in shipped:
            n, bad = audit(str(r["text"]), questions.get(r["id"], ""))
            total += n
            unsupported += [(r["id"], raw, s) for raw, s in bad]
        ok = total - len(unsupported)
        rate = f"{100 * ok / total:.1f}%" if total else "n/a"
        lines.append(f"| {label} | {len(shipped)} | {total} | {ok} | {rate} |")
        details += ["", f"## {label}: unsupported numbers", ""]
        details += [
            f"- `{qid}` **{raw}**: {s[:300].replace('|', '/')}" for qid, raw, s in unsupported
        ] or ["None."]
    out = REPORTS / "claims_audit_v1.md"
    out.write_text("\n".join(lines + details) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

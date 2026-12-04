"""The brief in under 600 characters, for messaging apps and low bandwidth, and its checks.

The summary is built from the same figures as the brief, so it states nothing the brief
does not. ``check`` confirms that every number shown in the brief is its figure's value
(or a rounding of it) and that every derived count equals the number of figures it was
derived from: the brief is composed by code, and this guards the code.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from maguta.briefs.compose import Brief, Fig
from maguta.verify.ledger import matches, numbers

MAX_CHARS = 600


def _figs(brief: Brief) -> Iterator[Fig]:
    yield brief.stat
    for part in brief.need:
        if isinstance(part, Fig):
            yield part
    for c in brief.cards:
        yield c.fig
    for part in brief.headline:
        if isinstance(part, Fig):
            yield part
    for s in brief.sections:
        for p in s.paragraphs:
            yield from (x for x in p if isinstance(x, Fig))


def check(brief: Brief) -> list[str]:
    problems = []
    for f in _figs(brief):
        figure = brief.figures[f.id]
        if "derived_from" in figure and figure["value"] != len(figure["derived_from"]):
            problems.append(f"{f.id}: count {figure['value']} of {len(figure['derived_from'])}")
        stated = numbers(f.text)
        if not any(matches(raw, v, float(figure["value"])) for raw, v in stated):
            problems.append(f"{f.id}: shows {f.text!r}, figure value {figure['value']}")
    return problems


def summary(brief: Brief) -> str:
    """Plain text, under ``MAX_CHARS``; the brief's link carries the lineage."""
    texts = {c.title: (c.fig.text, c.caption) for c in brief.cards}
    parts = [
        f"{brief.country} food security, {brief.month} data.",
        "".join(x if isinstance(x, str) else x.text for x in brief.need),
        f"{brief.stat.text} live in districts with a zone in IPC Phase 3+ (exposure, not need).",
    ]
    parts = [x for x in parts if x]
    for title, (value, caption) in texts.items():
        parts.append(f"{title}: {value} ({caption}).")
    rain = next((s for s in brief.sections if s.key == "rain"), None)
    if rain and rain.paragraphs:
        dry = next((x for x in rain.paragraphs[0] if isinstance(x, Fig)), None)
        # the rainfall figures' last day, e.g. 'to 20 Nov'
        ends = [
            date.fromisoformat(str(r["period_end"])[:10])
            for r in brief.figures.values()
            if str(r.get("indicator", "")).startswith("rainfall.") and r.get("period_end")
        ]
        to = f" to {max(ends).day} {max(ends):%b}" if ends else ""
        if dry:
            parts.append(f"{dry.text} districts under 75% of average rain{to}.")
    parts.append("Sources: FEWS NET, CHIRPS, WFP. Full brief with lineage: Maguta.")
    text = " ".join(parts)
    while len(text) > MAX_CHARS and len(parts) > 3:  # noqa: PLR2004
        parts.pop(-2)
        text = " ".join(parts)
    return text

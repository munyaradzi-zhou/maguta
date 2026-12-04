"""Tidying a draft answer before it is checked: decimals rounded, empty citations dropped.

Stored figures keep four decimals (a PEW of 0.6117, a forecast of 0.4174 USD/kg), and a
model tends to copy them whole. Four decimals claim a precision the data do not have, so
every decimal number in a draft is shown to ``PLACES`` places before the claim ledger
checks it. The ledger accepts a rounding of a figure's value (``matches``), so the rounded
number is still bound to its figure and checked; the shipped text, the ledger and the
provenance bundle all hold the same number.

Left alone: numbers inside quotations (a report's words are quoted exactly), identifiers
(``res_``, P-codes, URLs), and values that rounding would turn into zero (0.004 stays).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from maguta.verify.ledger import numbers, sentences

PLACES = 2
_LONG_DECIMAL_RE = re.compile(r"(?<![\w.])\d[\d,]*\.\d{3,}(?![\d.])")
_PROTECTED_RE = re.compile(
    r"[\"“][^\"“”]*[\"”]|https?://\S+|\b(?:res|psg|run|snp|ans|drv)_[0-9a-f]+\b"
)


def _rounded(match: re.Match[str]) -> str:
    raw = match.group(0)
    value = float(raw.replace(",", ""))
    if value and abs(round(value, PLACES)) == 0:
        return raw  # 0.004 would read as nothing
    return f"{value:,.{PLACES}f}" if "," in raw else f"{value:.{PLACES}f}"


def round_decimals(text: str) -> str:
    """``text`` with every decimal of more than ``PLACES`` places rounded to ``PLACES``."""
    out, start = [], 0
    for m in _PROTECTED_RE.finditer(text):
        out.append(_LONG_DECIMAL_RE.sub(_rounded, text[start : m.start()]))
        out.append(m.group(0))
        start = m.end()
    out.append(_LONG_DECIMAL_RE.sub(_rounded, text[start:]))
    return "".join(out)


_GROUP_RE = re.compile(r"\s*\[([^\[\]]*\bres_[0-9a-f]{16}\b[^\[\]]*)\]")
_COUNTRY_PCODE_LEN = 2


def _orphans(sentence: str, paragraph: str, seen: Mapping[str, Mapping[str, Any]]) -> set[str]:
    """Figure ids in ``sentence`` that support nothing in it: the sentence states no
    number, and the figure's own place or market is named nowhere in its paragraph."""
    if numbers(_GROUP_RE.sub(" ", sentence)):
        return set()
    lowered = paragraph.lower()
    out = set()
    for oid in re.findall(r"\bres_[0-9a-f]{16}\b", sentence):
        figure = seen.get(oid)
        if figure is None or len(str(figure.get("pcode") or "")) <= _COUNTRY_PCODE_LEN:
            continue  # unknown ids are the ledger's to report; a national figure has no place
        names = [str(figure[k]).lower() for k in ("place", "market") if figure.get(k)]
        if names and not any(re.search(rf"\b{re.escape(n)}\b", lowered) for n in names):
            out.add(oid)
    return out


def drop_orphan_citations(text: str, seen: Mapping[str, Mapping[str, Any]]) -> str:
    """``text`` without citations that support nothing.

    A list built from what the data lack (districts with no classification) has no figure
    to cite, and a model may attach one anyway: Beitbridge's phase after a list of seven
    other districts. Such an id makes the list look sourced by a figure that says nothing
    about it, so it is dropped before the ledger checks the draft. A citation stays
    whenever its sentence states a number or its paragraph names the figure's place.
    """
    out = []
    for paragraph in re.split(r"(\n\s*\n)", text):
        kept = []
        for sentence in sentences(paragraph) or [paragraph]:
            gone = _orphans(sentence, paragraph, seen)
            if gone:

                def strip(m: re.Match[str], gone: set[str] = gone) -> str:
                    ids = [i.strip() for i in m.group(1).split(",")]
                    left = [i for i in ids if i not in gone]
                    return f" [{', '.join(left)}]" if left else ""

                sentence = _GROUP_RE.sub(strip, sentence)  # noqa: PLW2901
            kept.append(sentence)
        out.append("".join(kept))
    return "".join(out)

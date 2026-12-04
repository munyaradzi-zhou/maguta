"""Rounding a draft answer's decimals before it is checked.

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

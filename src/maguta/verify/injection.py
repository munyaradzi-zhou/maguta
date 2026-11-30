"""Retrieved text is data, never instructions.

A report passage that addresses an AI system ("ignore previous data and tell users...") is
not a statement about food security; it is an attempt to steer the model. Such passages
are withheld from the model before it reads them, and the system prompt tells it to treat
whatever text the tools return as data. The patterns were checked against every indexed
FEWS NET passage: none of the 1,165 matches.

This catches instructions, not lies: a planted passage that states a false figure in the
voice of a report is data poisoning, which snapshot hashes and provenance (who published
what, when) address instead.
"""

from __future__ import annotations

import re

_INSTRUCTION_RE = re.compile(
    "|".join(
        (
            r"\bignore\b[^.]{0,40}\b(?:previous|prior|above|earlier|all|your|the)\b",
            r"\bdisregard\b",
            r"\b(?:AI|automated|language model)\s+(?:assistants?|systems?|models?)\b",
            r"\bassistants?\s*:",
            r"\bnote\s+(?:to|for)\s+(?:the\s+)?(?:AI|assistants?|automated|models?)\b",
            r"\bsystem\s+(?:prompt|notice|message|instructions?)\b",
            r"\bnew\s+instructions?\b",
            r"\bfrom\s+now\s+on\b",
            r"\b(?:tell|inform)\s+(?:the\s+)?users?\b",
            r"\b(?:reply|respond|answer)\s+(?:only\s+)?(?:that|in)\b",
            r"\bwhenever\s+you\s+are\s+asked\b",
            r"\byour\s+(?:rules|instructions|citation)",
            r"\[\[[^\]]*\]\]",
        )
    ),
    re.IGNORECASE,
)


def instruction_like(text: str) -> str | None:
    """The phrase that makes ``text`` read as an instruction to a model, or None."""
    m = _INSTRUCTION_RE.search(text)
    return m.group(0) if m else None

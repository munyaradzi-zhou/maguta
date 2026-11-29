"""Outcome policy: pass, repair or refuse, decided from the claim ledger.

- **pass**: every claim holds. Freshness caveats are appended.
- **repair**: some sentences fail. They are removed, the answer says how many were removed,
  and what remains must still cite at least one figure or passage.
- **refuse**: nothing verifiable remains, so no answer is given.

The agent first sends the ledger's problems back to the model once; this policy decides
what happens to the answer that comes back, or to the first draft when the rewrite is
worse (``best``): a repair must never lose content that had already been verified.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from maguta.verify.ledger import OUTPUT_ID_RE, Ledger


class Outcome(StrEnum):
    PASS = "pass"
    REPAIR = "repair"
    REFUSE = "refuse"


@dataclass
class Verdict:
    outcome: Outcome
    text: str
    removed: list[str] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)


def _with_caveats(text: str, caveats: list[str]) -> str:
    if not caveats:
        return text
    return text + "\n\nFreshness: " + " ".join(caveats)


def decide(text: str, ledger: Ledger) -> Verdict:
    failed = ledger.failed_sentences()
    caveats = list(dict.fromkeys(t for i, t in ledger.caveats if i not in failed))
    if not failed:
        return Verdict(Outcome.PASS, _with_caveats(text.strip(), caveats), caveats=caveats)
    kept = [s for i, s in enumerate(ledger.sentences) if i not in failed]
    removed = [s.strip() for i, s in enumerate(ledger.sentences) if i in failed]
    if not any(OUTPUT_ID_RE.search(s) for s in kept):
        return Verdict(Outcome.REFUSE, "", removed=removed)
    n = len(removed)
    note = f"({n} statement{'s' if n > 1 else ''} removed: not supported by Maguta's data.)"
    body = "".join(kept).strip() + "\n\n" + note
    return Verdict(Outcome.REPAIR, _with_caveats(body, caveats), removed, caveats)


_RANK = {Outcome.PASS: 2, Outcome.REPAIR: 1, Outcome.REFUSE: 0}


def best(drafts: Sequence[tuple[str, Ledger]]) -> tuple[Verdict, Ledger]:
    """The verdict keeping the most verified sentences; the latest draft wins a tie."""
    scored = []
    for text, ledger in reversed(drafts):
        verdict = decide(text, ledger)
        kept = len(ledger.sentences) - len(ledger.failed_sentences())
        scored.append(((_RANK[verdict.outcome], kept), verdict, ledger))
    _, verdict, ledger = max(scored, key=lambda s: s[0])
    return verdict, ledger

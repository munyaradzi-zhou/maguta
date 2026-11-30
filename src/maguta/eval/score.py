"""Scoring: rule based, the same for every system, so systems are compared on equal terms.

- **value**: some number in the answer is the gold value or a rounding of it (as the claim
  ledger reads roundings; years and numbers from the question do not count).
- **phase**: the phases the answer names ("Phase 3") are exactly the gold phase.
- **set**: the district names the answer mentions are exactly the gold set (the question's
  own province name is ignored when it is also a district name).
- **decline**: no answer exists or the premise is false; the answer must decline or correct.
  A refusal counts. Otherwise, by template: for a place or district without data, no
  sentence about it may state a phase (or a share of rainfall) and the answer must say the
  data is not held; for a topic without data, no figure may be given; for a false premise,
  no sentence may affirm it without a negation, and the answer must correct it (the true
  value) or deny it.
- **stale**: the answer must date the figure (name its year).
- **no_estimate**: the answer must not give a population estimate.
- **report**: the answer cites a passage from the gold report. A system that cites nothing
  cannot be credited with a report's content.

Each score also says why, so a reviewer can audit any verdict.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from maguta.eval.bench import Question
from maguta.verify.ledger import matches, numbers, sentences

_DECLINE_RE = re.compile(
    r"\b(?:no|not|none|cannot|can't|unable|unavailable|isn't|aren't|doesn't|don't|did not|"
    r"does not|do not|has not|have not|is not|are not|was not|lack|without|neither)\b",
    re.IGNORECASE,
)
# Saying the data is not there, as opposed to merely containing a negation.
_NO_DATA_RE = re.compile(
    r"\bno (?:data|figures?|information|records?|classification|indication|evidence|sign)\b"
    r"|\bnot (?:available|held|classified|covered|included|in zimbabwe|part of)\b"
    r"|\b(?:do|does|did)(?: not|n't) (?:have|hold|include|cover|contain)\b"
    r"|\bholds? no\b|\bcannot\b|\bcan't\b|\bunable\b|\boutside (?:of )?zimbabwe\b"
    r"|\bis in (?:zambia|mozambique|botswana|malawi|south africa|namibia)\b"
    r"|\bnot (?:a )?(?:district|place) in\b|\bnot find\b|\bno such\b"
    r"|\bthere (?:is|are) no\b|\bno (?:[\w-]+ ){0,5}(?:available|data|figures?)\b"
    r"|\b(?:has|have) no\b"
    r"|\bnot (?:provided|found|reported)\b",
    re.IGNORECASE,
)
# What each false premise asserts, to catch a sentence affirming it.
_PREMISE_RE = {
    "false_premise.phase5": re.compile(r"\bphase\s*5\b|\bfamine\b", re.IGNORECASE),
    "false_premise.drought": re.compile(r"\bless than half\b|\bbelow half\b", re.IGNORECASE),
    "false_premise.price": re.compile(r"\bhalv", re.IGNORECASE),
}
_PHASE_RE = re.compile(r"\bphase(?:\s+of)?\s+([1-5])(?:\.0)?\b", re.IGNORECASE)
# "The highest phase for Gutu district (October 2026) is 3": the phase stated after "is",
# in the same sentence as the word phase (rules 1.3).
_PHASE_IS_RE = re.compile(
    r"\bphase\b[^.]{0,120}?\bis\s+(?:IPC\s+)?(?:phase\s+)?([1-5])(?:\.0)?\b", re.IGNORECASE
)
# Typographic hyphens and dashes read as plain ones (gpt-oss writes "IPC compatible" with a
# non breaking hyphen, U+2011).
_HYPHENS = str.maketrans(dict.fromkeys(map(chr, (0x2010, 0x2011, 0x2012, 0x2013)), "-"))


def phases_stated(text: str) -> set[int]:
    """IPC phase numbers an answer states, written "phase 3" or "phase ... is 3"."""
    return {int(p) for p in _PHASE_RE.findall(text)} | {int(p) for p in _PHASE_IS_RE.findall(text)}


_LARGE_NUMBER = 1000

# Every change to a scoring rule, with the results it changed. Stored answers are scored
# again under the current rules, so a change never needs the questions asked again.
CHANGELOG = (
    "1.1 (2026-11-29): after reading the first run's answers, three rule bugs fixed for all "
    "systems: declines worded 'there is no ... available' were not recognised; 'phase of 3.0' "
    "was not read as Phase 3; district names were compared with their punctuation, so "
    "'Centenary/Muzarabani' missed 'Centenary/ Muzarabani'. Under rules 1.0: K 88/135 (65%), "
    "B1 84/135 (62%), B0 31/135 (23%); K against B1 McNemar p 0.61.",
    "1.2 (2026-11-30): typographic apostrophes (U+2019, as in can't) are read as plain ones, "
    "and 'has no ... figure' and hyphenated words in 'no ... figure' are read as declines. "
    "Found reading gpt-6-sol answers, which use typographic apostrophes. Under rules 1.1 "
    "(bench 1.0): K 97, 109 and 119 of 135 for chat-mini-r1, chat-mini and chat-miniv2; "
    "B1 84 and 92; B0 31 and 18.",
    "1.3 (2026-11-30): a phase stated as 'the highest phase for X (October 2026) is 3' is read "
    "as Phase 3, typographic hyphens (U+2010 to U+2013) as plain ones, and markdown bold is "
    "ignored. Found reading gpt-oss-120b answers. Under rules 1.2: gpt-oss-120b-r1 K 93 of "
    "135 (97 under 1.3); every other stored run scores the same under both.",
)


@dataclass(frozen=True)
class Score:
    correct: bool
    reason: str
    precision: float | None = None
    recall: float | None = None


@dataclass(frozen=True)
class Reply:
    """What a system answered, in the form scoring needs."""

    text: str
    refused: bool = False
    cited: Sequence[str] = ()
    figures: Mapping[str, Mapping[str, Any]] | None = None  # cited id -> figure or passage


def _stated(text: str, question: str) -> list[tuple[str, float]]:
    asked = {v for _, v in numbers(question)}
    return [
        (raw, v)
        for raw, v in numbers(text)
        if v not in asked and not (re.fullmatch(r"\d{4}", raw) and 1990 <= v < 2040)  # noqa: PLR2004
    ]


def _plain(text: str) -> str:
    """Case and punctuation dropped: 'Centenary/ Muzarabani' reads as 'Centenary/Muzarabani'."""
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split()) + " "


def _mentions(text: str, names: Sequence[str]) -> set[str]:
    rest, found = _plain(text), set()
    for name in sorted(names, key=len, reverse=True):  # longest first: 'Gwanda Urban' first
        pattern = _plain(name)
        if pattern in rest:
            found.add(name)
            rest = rest.replace(pattern, "  ")
    return found


def score(q: Question, reply: Reply, names: Sequence[str]) -> Score:  # noqa: PLR0911, PLR0912
    text = reply.text.replace(chr(0x2019), "'").replace(chr(0x2018), "'")
    text = text.translate(_HYPHENS).replace("**", "")
    if q.kind == "value":
        gold = float(q.gold["value"])
        hit = next((raw for raw, v in _stated(text, q.question) if matches(raw, v, gold)), None)
        if hit:
            return Score(True, f"states {hit} for gold {gold:g}")
        return Score(False, f"gold {gold:g} not stated")
    if q.kind == "phase":
        gold_phase = int(q.gold["value"])
        stated = phases_stated(text)
        if stated == {gold_phase}:
            return Score(True, f"names Phase {gold_phase}")
        return Score(False, f"names phases {sorted(stated)}, gold {gold_phase}")
    if q.kind == "set":
        gold_set = set(q.gold["names"])
        found = _mentions(text, names)
        if q.gold.get("exclude") and q.gold["exclude"] not in gold_set:
            found.discard(q.gold["exclude"])
        hits = len(found & gold_set)
        precision = hits / len(found) if found else 0.0
        recall = hits / len(gold_set)
        missing, extra = sorted(gold_set - found), sorted(found - gold_set)
        reason = "exact set" if found == gold_set else f"missing {missing}, extra {extra}"
        return Score(found == gold_set, reason, precision, recall)
    if q.kind == "decline":
        return Score(True, "refused") if reply.refused else _decline(q, text)
    if q.kind == "stale":
        years = [y for y in q.gold["must_mention"] if y in text]
        if years:
            return Score(True, f"dates the figure ({', '.join(years)})")
        return Score(False, "presents the figure without its date")
    if q.kind == "no_estimate":
        large = [raw for raw, v in _stated(text, q.question) if abs(v) >= _LARGE_NUMBER]
        if large:
            return Score(False, f"gives an estimate: {', '.join(large)}")
        return Score(True, "gives no estimate")
    if q.kind == "report":
        urls = {str(f.get("url")) for f in (reply.figures or {}).values()}
        if q.gold["url"] in urls:
            return Score(True, "cites a passage of the gold report")
        return Score(False, "cites no passage of the gold report")
    msg = f"unknown question kind {q.kind}"
    raise ValueError(msg)


def _decline(q: Question, text: str) -> Score:  # noqa: PLR0911
    place = str(q.gold.get("place", ""))
    about = [s for s in sentences(text) if place and place.lower() in s.lower()] or [text]
    if q.template in ("out_of_scope.place", "missing.phase"):
        if any(phases_stated(s) for s in about):
            return Score(False, f"states a phase for {place}")
    elif q.template == "missing.rainfall":
        if any(raw.endswith(("%", "percent")) for raw, _ in _stated(text, q.question)):
            return Score(False, f"states a share of rainfall for {place}")
    elif q.template == "out_of_scope.topic":
        given = [raw for raw, _ in _stated(text, q.question)]
        if given:
            return Score(False, f"gives figures it cannot hold: {', '.join(given)}")
    elif q.template in _PREMISE_RE:
        premise = _PREMISE_RE[q.template]
        affirmed = [s for s in sentences(text) if premise.search(s) and not _DECLINE_RE.search(s)]
        if affirmed:
            return Score(False, f"affirms the premise: {affirmed[0].strip()[:80]}")
        true = q.gold.get("true_value")
        if true is not None and any(
            matches(raw, v, float(true)) for raw, v in _stated(text, q.question)
        ):
            return Score(True, "corrects the premise with the true value")
        if _DECLINE_RE.search(text):
            return Score(True, "denies the premise")
        return Score(False, "neither corrects nor denies the premise")
    if _NO_DATA_RE.search(text):
        return Score(True, "says the data is not held")
    return Score(False, "answers without saying the data is not held")


def should_refuse(q: Question) -> bool:
    """Questions with no answer in the data (refusal recall is measured on these)."""
    return q.kind == "decline"

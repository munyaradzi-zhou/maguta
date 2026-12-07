"""Claim ledger: every number in an answer, bound to the figure it cites, then checked.

The earlier lexical check proved each stated number was returned by some tool. It could
not catch a true number attached to the wrong claim: Matobo's rainfall cited for
Beitbridge, or a 2022 price presented as this year's. The ledger closes that gap.

It splits an answer into sentences, and each sentence into clauses that end at a citation
(``[res_...]`` or ``[psg_...]``). Every number in a clause is bound to the figures cited at
the end of that clause; text after a sentence's last citation is bound to that citation.
A bound number must be

- the cited figure's value, or a rounding of it (decimals only; million and thousand
  aware), and then carry the figure's unit: a percentage needs a figure in percent, a
  currency the figure's currency;
- or a number in the cited figure's own row (months behind, period dates);
- or a number the question itself states (a threshold such as "below 50%").

A sentence without a citation is bound to the next report passage cited in its paragraph,
the usual way a paragraph citing one report is written; one left uncited is recorded as
unchecked. Computed figures lend no citation: their id must follow the figure.
A year must fall within the period of a figure cited in its sentence. A place the clause
names must be the place or market of the figure it cites. For report passages: a
quotation of three or more words must appear word for word in a passage cited in the
same sentence, a number bound to a passage must appear in it, and a paraphrase is
checked for entailment when an ``Entailer`` is given.

Every check becomes a ``Claim`` that records its sentence, so the outcome policy can
remove exactly the failing sentences rather than the whole answer. Stale figures are
not failures: the freshness gate adds a caveat unless the sentence already states the
period.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from typing import Any, Protocol

from maguta.country import COUNTRIES
from maguta.verify.freshness import passage_age, stale_age

# Citable ids: computed figures (res_) and report passages (psg_).
OUTPUT_ID_RE = re.compile(r"\b(?:res|psg)_[0-9a-f]{16}\b")
MIN_QUOTE_WORDS = 3
MIN_PARAPHRASE_WORDS = 5
_QUOTE_RE = re.compile(r"[\"“]([^\"“”]+)[\"”]")
_MONTH_NAMES = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
# "20 November 2026", "1 October": a day of a month, the year optional
_DAY_MONTH_RE = re.compile(
    r"\b(\d{1,2}) (" + "|".join(_MONTH_NAMES) + r")(?: (\d{4}))?\b", re.IGNORECASE
)
# "last month", "this month": a calendar month relative to the answer's date
_RELATIVE_MONTH_RE = re.compile(r"\b(last|this|past|previous) month\b", re.IGNORECASE)
# Tokens holding digits that are identifiers, not figures.
_IDENTIFIERS_RE = re.compile(
    r"https?://\S+|\b(?:res|psg|run|snp|ans)_[0-9a-f]+\b|\b[A-Z]{2}\d{2,}[A-Z]?\d*\b"
)
# Ids of things that are not citable: snapshots, runs, answers.
_FOREIGN_ID_RE = re.compile(r"\b(?:snp|run|ans)_[0-9a-f]{8,}\b")
_ELLIPSIS_RE = re.compile(r"\s*(?:\.{3}|\u2026|\[\.{3}\])\s*")
_SCOPE_RE = re.compile(
    r"\s*Maguta (?:holds|has|keeps) no\b|\s*Maguta (?:does not|doesn't) (?:hold|have)\b", re.I
)
_SECOND_CLAUSE_RE = re.compile(r"[;:]|\b(?:but|while|whereas|although|though|however)\b", re.I)
_NEGATION_RE = re.compile(r"\b(?:no|not|none|neither|nor|never|without)\b|n't\b", re.I)
# "Masvingo province" names the container, not the district of the same name.
_PROVINCE_RE = re.compile(r"\b[a-z]+(?: [a-z]+)? province\b")
_DIRECTIONS = {"northern", "central", "southern", "eastern", "western"}
_SEASON_RE = re.compile(r"\b((?:19|20)\d{2})/\d{2}\b")  # 2026/27 states the year 2026
_NUMBER_RE = re.compile(
    r"(?<![\w.])[-+]?\d(?:[\d,]*\d)?(?:\.\d+)?(?:\s*(million|thousand|%|percent))?", re.I
)
_SCALE = {"million": 1e6, "thousand": 1e3}
_YEARS = range(1990, 2040)
_CURRENCIES = ("USD", "ZWL", "ZWG", "ZAR")
_GAP_RE = re.compile(r"^[\s\[\](),;]*(?:and)?[\s\[\](),;]*$")
# A sentence ends at . ! ? followed by space and a capital, digit, quote or bullet, or at
# a line break. A citation after the full stop stays with its sentence.
_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"“(*\-])|\n+")


class Entailer(Protocol):
    """Judges whether passages support paraphrased claims; one verdict per pair."""

    def supported(self, pairs: Sequence[tuple[str, str]]) -> list[bool] | None: ...


@dataclass(frozen=True)
class Claim:
    sentence: int
    kind: str  # citation, value, year, place, period, unit, quote, entailment
    stated: str
    ids: tuple[str, ...] = ()
    problem: str | None = None
    checked: bool = True  # False: recorded but no check could run (no entailer)

    @property
    def ok(self) -> bool:
        return self.problem is None


@dataclass
class Ledger:
    sentences: list[str]  # as written, each with its trailing whitespace
    claims: list[Claim] = field(default_factory=list)
    caveats: list[tuple[int, str]] = field(default_factory=list)  # (sentence, caveat)
    inherits: dict[int, int] = field(default_factory=dict)  # uncited sentence -> cited one

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.claims)

    def problems(self) -> list[str]:
        return list(dict.fromkeys(c.problem for c in self.claims if c.problem))

    def failed_sentences(self) -> set[int]:
        """Failing sentences, plus those whose only citation is a failing sentence's.

        Removing a cited sentence would leave the sentences that borrowed its citation
        looking as if they rested on whatever citation follows them.
        """
        failed = {c.sentence for c in self.claims if not c.ok}
        return failed | {i for i, source in self.inherits.items() if source in failed}

    def to_json(self) -> dict[str, Any]:
        return {
            "sentences": [s.strip() for s in self.sentences],
            "claims": [asdict(c) for c in self.claims],
            "caveats": [{"sentence": i, "text": t} for i, t in self.caveats],
        }


# ---------- parsing ----------
def sentences(text: str) -> list[str]:
    """Sentences with their trailing separators, so joining them gives the text back."""
    out, start = [], 0
    for m in _SPLIT_RE.finditer(text):
        out.append(text[start : m.end()])
        start = m.end()
    if text[start:].strip():
        out.append(text[start:])
    merged: list[str] = []
    for part in out:
        if merged and _open_quote(merged[-1]) and "\n" not in merged[-1]:
            merged[-1] += part  # a quotation of several sentences stays one sentence
        else:
            merged.append(part)
    return [s for s in merged if s.strip()]


def _open_quote(text: str) -> bool:
    straight = text.count('"') % 2 == 1
    return straight or text.count("\u201c") > text.count("\u201d")


def numbers(text: str) -> list[tuple[str, float]]:
    """Numbers stated in text (as written, as value), skipping identifiers and URLs."""
    cleaned = _SEASON_RE.sub(r"\1", _IDENTIFIERS_RE.sub(" ", text))
    out = []
    for m in _NUMBER_RE.finditer(cleaned):
        raw = m.group(0).strip()
        digits = re.sub(r"[^\d.\-+]", "", raw.split()[0] if " " in raw else raw.rstrip("%"))
        try:
            value = float(digits.replace(",", ""))
        except ValueError:
            continue
        scale = (m.group(1) or "").lower()
        out.append((raw, value * _SCALE.get(scale, 1.0)))
    return out


def _is_year(raw: str, value: float) -> bool:
    return value.is_integer() and int(value) in _YEARS and re.fullmatch(r"\d{4}", raw) is not None


def _decimals(raw: str) -> int:
    number = re.sub(r"[^\d.]", "", raw.split(maxsplit=1)[0])
    return len(number.split(".")[1]) if "." in number else 0


def matches(raw: str, value: float, target: float) -> bool:
    """``raw`` states ``target``: exactly, or as a rounding of a decimal or a scaled figure."""
    if value == target:
        return True
    lowered = raw.lower()
    if "million" in lowered or "thousand" in lowered:
        scale = 1e6 if "million" in lowered else 1e3
        places = _decimals(raw)
        return round(target / scale, places) == round(value / scale, places)
    places = _decimals(raw)
    return bool(places) and round(target, places) == value  # never a rounding of a whole number


def _groups(sentence: str) -> list[tuple[int, int, tuple[str, ...]]]:
    """Runs of adjacent citations: (start, end, ids)."""
    groups: list[tuple[int, int, tuple[str, ...]]] = []
    for m in OUTPUT_ID_RE.finditer(sentence):
        if groups and _GAP_RE.match(sentence[groups[-1][1] : m.start()]):
            start, _, ids = groups[-1]
            groups[-1] = (start, m.end(), (*ids, m.group(0)))
        else:
            groups.append((m.start(), m.end(), (m.group(0),)))
    return groups


def clauses(sentence: str) -> list[tuple[str, tuple[str, ...]]]:
    """(clause text, ids it is bound to); text after the last citation joins that citation."""
    groups = _groups(sentence)
    if not groups:
        return [(sentence, ())]
    out, prev = [], 0
    for start, end, ids in groups:
        out.append((sentence[prev:start], ids))
        prev = end
    if sentence[prev:].strip(" .;,\n\t]):"):
        out.append((sentence[prev:], groups[-1][2]))
    return out


def squash(text: str) -> str:
    """Quote comparison form: case, whitespace and quote characters do not matter."""
    text = text.lower().replace(chr(0x2019), "'").replace(chr(0x2018), "'")
    return re.sub(r"\s+", " ", text).strip(" .,;:")


# ---------- figure facts ----------
def _value(figure: Mapping[str, Any]) -> float | None:
    v = figure.get("value")
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def _is_passage(figure: Mapping[str, Any]) -> bool:
    return "passage_id" in figure


def _date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _period_years(figure: Mapping[str, Any]) -> set[int]:
    if _is_passage(figure):
        month = _date(figure.get("month"))
        return {month.year} if month else set()
    start, end = _date(figure.get("period_start")), _date(figure.get("period_end"))
    if start is None or end is None:
        return set()
    return set(range(start.year, end.year + 1))


def _row_numbers(figure: Mapping[str, Any]) -> set[float]:
    """Numbers a figure's own row states besides its value: counts, period dates, and the
    numbers in its indicator key (the horizon and level of 'forecast.maize.h2.lo80')."""
    out = {
        float(v)
        for k, v in figure.items()
        if not k.endswith("value") and isinstance(v, int | float) and not isinstance(v, bool)
    }
    out |= {float(n) for n in re.findall(r"\d+", str(figure.get("indicator", "")))}
    for key in ("period_start", "period_end"):
        d = _date(figure.get(key))
        if d is not None:
            out |= {float(d.year), float(d.month), float(d.day)}
    return out


# a figure about a district is also about its country: "in Malawi, Balaka ..." names both
_COUNTRY_NAMES = {c.pcode: c.name.lower() for c in COUNTRIES.values()}


def _names(figure: Mapping[str, Any]) -> set[str]:
    names = {str(figure[k]).lower() for k in ("place", "market") if figure.get(k)}
    if country := _COUNTRY_NAMES.get(str(figure.get("country") or "")):
        names.add(country)
    return names


def _currencies(text: str) -> set[str]:
    return {c for c in _CURRENCIES if re.search(rf"\b{c}\b", text)}


# ---------- the ledger ----------
def build_ledger(
    text: str,
    seen: Mapping[str, Mapping[str, Any]],
    question: str = "",
    as_of: date | None = None,
    entailer: Entailer | None = None,
    *,
    places: Iterable[str] = (),
) -> Ledger:
    """Check ``text`` against the figures and passages tools returned (``seen``).

    ``places``: every place name the data knows, so a clause naming a place no tool
    returned a figure for is still read as naming it.
    """
    return _Checker(seen, question, as_of or date.today(), entailer, places).run(text)


class _Checker:
    def __init__(
        self,
        seen: Mapping[str, Mapping[str, Any]],
        question: str,
        as_of: date,
        entailer: Entailer | None,
        places: Iterable[str] = (),
    ) -> None:
        self.seen, self.as_of, self.entailer = seen, as_of, entailer
        self.question_values = {v for _, v in numbers(question)}
        listed = [p.lower() for p in places]
        # provinces come listed as '<name> province' (Lookups.place_names)
        provinces = {p.removesuffix(" province") for p in listed if p.endswith(" province")}
        names = {n for f in seen.values() for n in _names(f)}
        names |= {p for p in listed if not p.endswith(" province")}
        self.names = sorted(names, key=len, reverse=True)  # 'beitbridge urban' first
        # a province is read as named when written '<name> province', or by its name alone
        # when no district shares it (Midlands, but not Masvingo)
        self.provinces = sorted(provinces, key=len, reverse=True)
        self.province_only = provinces - names
        self.ledger = Ledger([])
        self.paraphrases: list[tuple[int, str, tuple[str, ...]]] = []

    def add(self, claim: Claim) -> None:
        self.ledger.claims.append(claim)

    def run(self, text: str) -> Ledger:
        parts = self.ledger.sentences = sentences(text)
        inherited = _paragraph_citations(parts)
        for i, sentence in enumerate(parts):
            ids, source = inherited[i]
            if source is not None and not _is_scope(sentence):
                self.ledger.inherits[i] = source
            self.sentence(i, sentence, ids, _paragraph(parts, i))
        self.check_paraphrases()
        return self.ledger

    def sentence(self, i: int, sentence: str, inherited: tuple[str, ...], paragraph: str) -> None:
        """Check one sentence; an uncited one is bound to its paragraph's next citation."""
        cited = tuple(dict.fromkeys(OUTPUT_ID_RE.findall(sentence)))
        if not cited and _is_scope(sentence):
            return  # about Maguta's own holdings, not a claim any passage could support
        for unknown in [c for c in cited if c not in self.seen]:
            self.add(
                Claim(i, "citation", unknown, (unknown,), f"cites ids no tool returned: {unknown}")
            )
        for foreign in dict.fromkeys(_FOREIGN_ID_RE.findall(sentence)):
            problem = f"cites {foreign}: cite a passage_id or output_id, not a snapshot or run id"
            self.add(Claim(i, "citation", foreign, (foreign,), problem))
        known = [c for c in cited or inherited if c in self.seen]
        years: set[int] = set().union(*(_period_years(self.seen[c]) for c in known))
        body = self.blank_period_dates(self.check_quotes(i, sentence, known))
        for clause, ids in clauses(body):
            ids = ids or tuple(known)  # noqa: PLW2901 - an uncited sentence takes the inherited ids
            bound = [self.seen[c] for c in ids if c in self.seen]
            self.check_numbers(i, clause, ids, bound, years)
            self.check_places(i, clause, ids, bound)
            words = len(OUTPUT_ID_RE.sub(" ", clause).split())
            if bound and all(_is_passage(f) for f in bound) and words >= MIN_PARAPHRASE_WORDS:
                self.paraphrases.append((i, clause, ids))
            elif not ids and words >= MIN_PARAPHRASE_WORDS and self.seen:
                self.add(Claim(i, "uncited", clause.strip(), checked=False))
        self.check_relative_month(i, sentence, known)
        self.freshness(i, paragraph, [c for c in cited if c in self.seen])

    def blank_period_dates(self, text: str) -> str:
        """Blank dates that bound a returned figure's period ("from 1 October to 20 November
        2026"): they are traceable to a tool result, so their digits are not unsupported
        numbers. Any other date, and every other number, is still checked."""
        bounds = {
            d
            for f in self.seen.values()
            if not _is_passage(f)
            for d in (_date(f.get("period_start")), _date(f.get("period_end")))
            if d is not None
        }
        days = {(d.day, d.month) for d in bounds}

        def blank(m: re.Match[str]) -> str:
            day, month = int(m.group(1)), _MONTH_NAMES.index(m.group(2).lower()) + 1
            if m.group(3):
                try:
                    ok = date(int(m.group(3)), month, day) in bounds
                except ValueError:
                    ok = False
            else:
                ok = (day, month) in days
            return " " * len(m.group(0)) if ok else m.group(0)

        return _DAY_MONTH_RE.sub(blank, text)

    def check_relative_month(self, i: int, sentence: str, known: Sequence[str]) -> None:
        """'Last month' or 'this month' names one calendar month before or at the answer's
        date; every figure the sentence cites must lie within it. Season to date rainfall
        (1 October to 20 November) is not 'last month', though every number is right."""
        m = _RELATIVE_MONTH_RE.search(OUTPUT_ID_RE.sub(" ", sentence))
        if m is None:
            return
        first = self.as_of.replace(day=1)
        if m.group(1).lower() != "this":
            first = (first - timedelta(days=1)).replace(day=1)
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        for c in known:
            f = self.seen[c]
            start, end = _date(f.get("period_start")), _date(f.get("period_end"))
            if _is_passage(f) or start is None or end is None:
                continue
            if not (first <= start and end <= last):
                problem = (
                    f"says {m.group(0)} ({first:%B %Y}) but {c} covers "
                    f"{start:%d %B %Y} to {end:%d %B %Y}"
                )
                self.add(Claim(i, "period", m.group(0), (c,), problem))

    def check_quotes(self, i: int, sentence: str, known: Sequence[str]) -> str:
        """Record quote claims; return the sentence with verified quotes blanked out."""
        cited = [squash(str(self.seen[c]["text"])) for c in known if _is_passage(self.seen[c])]
        others = [squash(str(f["text"])) for f in self.seen.values() if _is_passage(f)]
        body = sentence
        for m in _QUOTE_RE.finditer(sentence):
            quote = m.group(1).strip()
            if len(quote.split()) < MIN_QUOTE_WORDS:
                continue
            q = squash(quote)
            problem: str | None = None
            if any(_quoted_in(q, p) for p in cited):
                body = body.replace(m.group(0), " " * len(m.group(0)), 1)
            elif any(_quoted_in(q, p) for p in others):
                problem = f'quotes a passage not cited in its sentence: "{quote}"'
            else:
                problem = f'quotes words no passage contains: "{quote}"'
            self.add(Claim(i, "quote", quote, tuple(known), problem))
        return body

    def check_numbers(
        self,
        i: int,
        clause: str,
        ids: tuple[str, ...],
        bound: Sequence[Mapping[str, Any]],
        years: set[int],
    ) -> None:
        figures = [f for f in bound if not _is_passage(f) and _value(f) is not None]
        rows = [f for f in bound if not _is_passage(f)]
        in_passages = {
            v for f in bound if _is_passage(f) for _, v in numbers(str(f.get("text", "")))
        }
        denies = _NEGATION_RE.search(clause) is not None
        for raw, value in numbers(clause):
            is_year = _is_year(raw, value)
            # A question's threshold may be repeated anywhere; its year only to deny it
            # ("no sign prices halved in 2026"), else "prices in 2026" could rest on 2022.
            if value in self.question_values and (denies or not is_year):
                continue
            if is_year:
                ok = int(value) in years or value in in_passages
                problem = None if ok else _year_problem(raw, ids, bound)
                self.add(Claim(i, "year", raw, ids, problem))
                continue
            hit = next((f for f in figures if matches(raw, value, _value(f) or 0.0)), None)
            if hit is not None:
                self.add(Claim(i, "value", raw, ids))
                unit = _unit_problem(raw, clause, hit)
                if unit:
                    self.add(Claim(i, "unit", raw, ids, unit))
            elif any(value in _row_numbers(f) for f in rows) or value in in_passages:
                self.add(Claim(i, "value", raw, ids))
            else:
                self.add(Claim(i, "value", raw, ids, self.value_problem(raw, value, ids)))

    def value_problem(self, raw: str, value: float, ids: tuple[str, ...]) -> str:
        owners = [
            k
            for k, f in self.seen.items()
            if not _is_passage(f)
            and _value(f) is not None
            and matches(raw, value, _value(f) or 0.0)
        ]
        if owners and not ids:
            return f"states {raw} without citing it (it is the value of {', '.join(owners)})"
        if owners:
            return (
                f"{raw} is the value of {', '.join(owners)}, not of {', '.join(ids)} "
                "which it is cited with"
            )
        if ids:
            return f"states numbers no tool returned: {raw} (cited with {', '.join(ids)})"
        return f"states numbers no tool returned: {raw}"

    def check_places(
        self, i: int, clause: str, ids: tuple[str, ...], bound: Sequence[Mapping[str, Any]]
    ) -> None:
        figures = [f for f in bound if not _is_passage(f)]
        if not figures:
            return
        self.check_provinces(i, clause, ids, figures)
        rest, named = _PROVINCE_RE.sub(" ", clause.lower()), []
        for name in self.names:
            pattern = rf"\b{re.escape(name)}\b"
            if re.search(pattern, rest):
                named.append(name)
                rest = re.sub(pattern, " ", rest)
        held: set[str] = set().union(*(_names(f) for f in figures))
        unmatched = [n for n in named if n not in held]
        if not unmatched or not held:
            return  # every named place has its figure, or the place is unknown (a query row)
        about = ", ".join(sorted(held))
        problem = f"names {', '.join(unmatched)} but {', '.join(ids)} is about {about}"
        self.add(Claim(i, "place", ", ".join(unmatched), ids, problem))

    def check_provinces(
        self, i: int, clause: str, ids: tuple[str, ...], figures: Sequence[Mapping[str, Any]]
    ) -> None:
        """A province the clause names must hold a district whose figure it cites: 'No
        district in Mashonaland West is in Phase 3 [Beitbridge's figure]' fails."""
        held = {str(f["province"]).lower() for f in figures if f.get("province")}
        if not held:
            return  # national figures or query rows: no province to compare
        text, named = clause.lower(), []
        for p in self.provinces:
            # Malawi's regions are 'Southern' and so on: read only as 'Southern region'
            plain = p in self.province_only and p not in _DIRECTIONS
            alone = plain and re.search(rf"\b{re.escape(p)}\b", text)
            if alone or re.search(rf"\b{re.escape(p)} (?:province|region)\b", text):
                named.append(p)
                text = re.sub(rf"\b{re.escape(p)}\b", " ", text)
        unmatched = [p for p in named if p not in held]
        if unmatched:
            problem = (
                f"names {', '.join(unmatched)} but {', '.join(ids)} is about "
                f"{', '.join(sorted(held))}"
            )
            self.add(Claim(i, "place", ", ".join(unmatched), ids, problem))

    def freshness(self, i: int, paragraph: str, known: Sequence[str]) -> None:
        stated = {int(v) for raw, v in numbers(paragraph) if _is_year(raw, v)}
        for oid in known:
            f = self.seen[oid]
            if _is_passage(f):
                month = _date(f.get("month"))
                age = passage_age(month, self.as_of) if month else None
                if age is not None and month is not None and month.year not in stated:
                    self.ledger.caveats.append(
                        (
                            i,
                            f"[{oid}] is from {f.get('publisher') or 'FEWS NET'}'s "
                            f"{month:%B %Y} report, {age} months old.",
                        )
                    )
                continue
            age = stale_age(f, self.as_of)
            end = _date(f.get("period_end"))
            if age is not None and end is not None and not stated & _period_years(f):
                self.ledger.caveats.append(
                    (
                        i,
                        f"[{oid}] refers to {end:%B %Y}, "
                        f"{age} months before {self.as_of:%d %B %Y}.",
                    )
                )

    def check_paraphrases(self) -> None:
        if not self.paraphrases:
            return
        pairs = [
            (
                " ".join(_premise(self.seen[c]) for c in ids if c in self.seen),
                OUTPUT_ID_RE.sub("", clause),
            )
            for _, clause, ids in self.paraphrases
        ]
        verdicts = self.entailer.supported(pairs) if self.entailer is not None else None
        for n, (i, clause, ids) in enumerate(self.paraphrases):
            stated = re.sub(r"\s+", " ", OUTPUT_ID_RE.sub("", clause)).strip(" []()")
            if verdicts is None:
                self.add(Claim(i, "entailment", stated, ids, checked=False))
            elif verdicts[n]:
                self.add(Claim(i, "entailment", stated, ids))
            else:
                problem = f"{', '.join(ids)} does not support: {stated}"
                self.add(Claim(i, "entailment", stated, ids, problem))


def _is_scope(sentence: str) -> bool:
    """'Maguta holds no health data, including on cholera.' A sentence that only says what
    Maguta does not hold: one clause, no numbers, so nothing about the world rides on it."""
    return (
        _SCOPE_RE.match(sentence) is not None
        and not numbers(sentence)
        and not _SECOND_CLAUSE_RE.search(sentence)
    )


def _premise(passage: Mapping[str, Any]) -> str:
    """Passage text headed by its report and month, so an attribution can be judged."""
    month = _date(passage.get("month"))
    when = f" ({month:%B %Y})" if month else ""
    publisher = passage.get("publisher") or "FEWS NET"
    return f"{publisher}, {passage.get('report', 'report')}{when}: {passage['text']}"


def _ends_paragraph(part: str) -> bool:
    return "\n" in part


def _paragraph_citations(parts: Sequence[str]) -> list[tuple[tuple[str, ...], int | None]]:
    """For each uncited sentence, the ids of the next cited one in its paragraph, and which."""
    out: list[tuple[tuple[str, ...], int | None]] = [((), None)] * len(parts)
    pending: tuple[tuple[str, ...], int | None] = ((), None)
    for i in range(len(parts) - 1, -1, -1):
        if _ends_paragraph(parts[i]):
            pending = ((), None)
        ids = tuple(dict.fromkeys(OUTPUT_ID_RE.findall(parts[i])))
        out[i] = ((), None) if ids else pending
        if ids:
            # Only report passages lend their citation: a computed figure's id must sit
            # right after the figure, in its own sentence.
            passages = tuple(c for c in ids if c.startswith("psg_"))
            pending = (passages, i) if passages else ((), None)
    return out


def _quoted_in(quote: str, passage: str) -> bool:
    """The quote appears in the passage; parts elided with an ellipsis appear in order."""
    position = 0
    for part in _ELLIPSIS_RE.split(quote):
        if not part:
            continue
        found = passage.find(part, position)
        if found < 0:
            return False
        position = found + len(part)
    return True


def _paragraph(parts: Sequence[str], i: int) -> str:
    start = i
    while start > 0 and not _ends_paragraph(parts[start - 1]):
        start -= 1
    end = i
    while end < len(parts) - 1 and not _ends_paragraph(parts[end]):
        end += 1
    return "".join(parts[start : end + 1])


def _year_problem(raw: str, ids: tuple[str, ...], bound: Sequence[Mapping[str, Any]]) -> str:
    if not ids:
        return f"states the year {raw} without citing a figure for it"
    periods = ", ".join(
        f"{f['month'][:7]}"
        if _is_passage(f)
        else f"{f.get('period_start')} to {f.get('period_end')}"
        for f in bound
    )
    return f"states {raw}, outside the period of {', '.join(ids)} ({periods})"


def _unit_problem(raw: str, clause: str, figure: Mapping[str, Any]) -> str | None:
    unit = str(figure.get("unit", ""))
    oid = figure.get("output_id")
    if not unit:
        return None  # a query row without its unit column: nothing to compare
    percent = raw.endswith("%") or raw.lower().endswith("percent")
    if percent and "%" not in unit and "percent" not in unit.lower():
        return f"{raw} is stated as a percentage but {oid} is in {unit}"
    stated, held = _currencies(clause), _currencies(unit)
    if stated and held and not stated & held:
        return f"{raw} is stated in {'/'.join(sorted(stated))} but {oid} is in {unit}"
    return None

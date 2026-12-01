"""Compose a country brief from the knowledge graph and the report index.

The brief is written by code, not by a language model: every sentence is a template and
every number in it is a figure, either a stored ``Result`` (``res_`` id) or a figure derived
here by a stated rule from Results (``drv_`` id, e.g. a count of districts), which lists the
Results it was derived from. Report text appears only as verbatim quotations of passages,
attributed to FEWS NET with the report's month. So the brief needs no verifier to be
trusted, and the claim ledger is still run over it as a check (see ``check``).

Sections follow public country briefs: the headline, food insecurity, prices, rainfall,
the outlook in FEWS NET's words, and data gaps.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from maguta.country import ZIMBABWE, Country
from maguta.ingest.reports import months
from maguta.tools.lookups import Lookups

RAIN_LOW = 75.0  # % of average: Maguta's below normal band edge
DRIEST = 5
FRESH_MONTHS = 3  # an ALPS reading further behind the newest market is reported as a gap
POINT_DOTS = 2  # 'forecast.<product>.h1' is a point; bounds add a third part
OUTLOOK_PASSAGES = 2  # the first key messages; the report link holds the rest
NAMED_MARKETS = 5  # price warnings named one by one; the rest are counted
SCENARIO_TEXT = {
    "cs": "the current situation for October 2026",
    "ml1": "the projection for October 2026 to January 2027",
    "ml2": "the projection for February to May 2027",
}


class Reports(Protocol):
    def search(
        self,
        query: str,
        places: Iterable[str] = (),
        since: date | None = None,
        limit: int = 5,
        *,
        month: date | None = None,
        country: str | None = None,
    ) -> list[dict[str, Any]]: ...


@dataclass(frozen=True)
class Fig:
    """A number as shown, and the figure behind it."""

    id: str
    text: str


Segment = str | Fig


@dataclass
class Section:
    key: str
    label: str
    title: str
    paragraphs: list[list[Segment]] = field(default_factory=list)
    quotes: list[dict[str, Any]] = field(default_factory=list)  # report passages, verbatim


@dataclass
class Card:
    title: str
    fig: Fig
    caption: str


@dataclass
class Brief:
    country: str
    as_of: date
    month: str  # the month the brief reports on, e.g. "November 2026"
    headline: list[Segment]
    stat: Fig
    stat_caption: str
    cards: list[Card]
    sections: list[Section]
    figures: dict[str, dict[str, Any]]  # id -> figure row (Result) or derived figure
    gaps: list[str] = field(default_factory=list)
    # FEWS NET's people in need, shown first and large: the planning number, not exposure
    need: list[Segment] = field(default_factory=list)

    def text(self) -> str:
        """Every sentence of the brief as plain text with ids in brackets (for checking)."""
        parts = [_plain(self.need), _plain(self.headline)]
        for s in self.sections:
            parts += [_plain(p) for p in s.paragraphs]
        return "\n".join(parts)

    def to_json(self) -> dict[str, Any]:
        def segs(p: Sequence[Segment]) -> list[Any]:
            return [s if isinstance(s, str) else {"id": s.id, "text": s.text} for s in p]

        return {
            "country": self.country,
            "as_of": self.as_of.isoformat(),
            "month": self.month,
            "need": segs(self.need),
            "headline": segs(self.headline),
            "stat": {"id": self.stat.id, "text": self.stat.text, "caption": self.stat_caption},
            "cards": [
                {"title": c.title, "id": c.fig.id, "text": c.fig.text, "caption": c.caption}
                for c in self.cards
            ],
            "sections": [
                {
                    "key": s.key,
                    "label": s.label,
                    "title": s.title,
                    "paragraphs": [segs(p) for p in s.paragraphs],
                    "quotes": s.quotes,
                }
                for s in self.sections
            ],
            "gaps": self.gaps,
            "figures": self.figures,
        }


def _plain(segments: Sequence[Segment]) -> str:
    return "".join(s if isinstance(s, str) else f"{s.text} [{s.id}]" for s in segments)


# ---------- formatting ----------
def people(value: float) -> str:
    return f"{round(value):,}"


def pct(value: float) -> str:
    return f"{value:.1f}%"


def millions(value: float) -> str:
    return f"{value / 1e6:.1f} million"


def usd(value: float) -> str:
    return f"{value:.2f}"


def _month_name(iso: str) -> str:
    return f"{date.fromisoformat(iso[:10]):%B %Y}"


# ---------- composing ----------
class _Composer:
    def __init__(
        self, lookups: Lookups, reports: Reports | None, as_of: date, country: Country
    ) -> None:
        self.lookups, self.reports, self.as_of = lookups, reports, as_of
        # the graph holds every country: each lookup keeps to this one
        self.c = country
        self.figures: dict[str, dict[str, Any]] = {}

    def fig(self, row: Mapping[str, Any], text: str) -> Fig:
        self.figures[str(row["output_id"])] = dict(row)
        return Fig(str(row["output_id"]), text)

    def derived(
        self, rule: str, value: float, unit: str, inputs: Sequence[Mapping[str, Any]], text: str
    ) -> Fig:
        ids = sorted(str(r["output_id"]) for r in inputs)
        digest = hashlib.sha256(json.dumps([rule, ids]).encode()).hexdigest()[:16]
        fid = f"drv_{digest}"
        for r in inputs:
            self.figures[str(r["output_id"])] = dict(r)
        self.figures[fid] = {
            "output_id": fid,
            "indicator": f"brief.{rule.split(':', 1)[0]}",
            "value": value,
            "unit": unit,
            "rule": rule,
            "derived_from": ids,
        }
        return Fig(fid, text)

    def national(self, indicator: str) -> dict[str, Any] | None:
        rows = [
            r for r in self.lookups.figures(self.c.pcode, indicator) if r["indicator"] == indicator
        ]
        return rows[0] if rows else None

    def compose(self) -> Brief:
        here = self.c.pcode
        cs = self.lookups.by_indicator("fews_net.max_zone_phase.cs", here)
        ml2 = self.lookups.by_indicator("fews_net.max_zone_phase.ml2", here)
        rain = self.lookups.by_indicator("rainfall.season_to_date_pct_of_average", here)
        exposure = {
            s: self.national(f"population.in_districts_with_phase3plus_zone.{s}")
            for s in SCENARIO_TEXT
        }
        alerts = self.lookups.price_alerts("maize grain", here)
        forecasts = self.lookups.forecasts("maize grain", here)
        districts = self.lookups.districts(here)

        crisis_cs = [r for r in cs if r["value"] >= 3]  # noqa: PLR2004
        crisis_ml2 = [r for r in ml2 if r["value"] >= 3]  # noqa: PLR2004
        n_cs = self.derived(
            "count: districts whose highest zone phase is 3 or above, current situation",
            len(crisis_cs),
            "districts",
            crisis_cs,
            str(len(crisis_cs)),
        )
        n_ml2 = self.derived(
            "count: districts whose highest zone phase is 3 or above, February to May 2027",
            len(crisis_ml2),
            "districts",
            crisis_ml2,
            str(len(crisis_ml2)),
        )
        dry = [r for r in rain if r["value"] < RAIN_LOW]
        n_dry = self.derived(
            f"count: districts below {RAIN_LOW:g}% of average season to date rainfall",
            len(dry),
            "districts",
            dry,
            str(len(dry)),
        )
        driest = sorted(rain, key=lambda r: r["value"])[:DRIEST]

        stat_row = exposure["cs"]
        assert stat_row is not None, "the graph holds no national exposure figure"
        stat = self.fig(stat_row, people(stat_row["value"]))
        # Under the headline figure, the sentence it begins (the figure is not repeated).
        headline: list[Segment] = [
            "people live in districts with at least one livelihood zone in Crisis (IPC Phase 3) "
            "or worse in FEWS NET's current situation for October 2026 (everyone in such a "
            "district, not only those in need)",
        ]
        if exposure["ml2"] is not None:
            headline += [
                ", and ",
                self.fig(exposure["ml2"], people(exposure["ml2"]["value"])),
                " in the projection for February to May 2027"
                + (f", {self.c.ml2_season}." if self.c.ml2_season else "."),
            ]
        else:
            headline.append(".")

        cards = [
            Card("Districts in Phase 3 or above", n_cs, f"of {len(cs)} classified, October 2026"),
            Card(
                f"Driest district: {driest[0]['place']}",
                self.fig(driest[0], pct(driest[0]["value"])),
                f"of average rainfall, {_span(driest[0])}",
            ),
        ]
        urban = next((a for a in alerts if a.get("market") == "Urban Average"), None)
        if urban is not None:
            cards.append(
                Card(
                    "Maize grain price warning, urban average",
                    self.fig(urban, f"{urban['value']:.2f}"),
                    f"ALPS, {str(urban.get('category') or '').lower()}, "
                    f"{_month_name(urban['period_start'])}",
                )
            )

        sections = [
            self.food_insecurity(n_cs, n_ml2, exposure, cs),
            self.prices(alerts, forecasts),
            self.rainfall(n_dry, driest, rain),
            self.outlook(),
        ]
        brief = Brief(
            country=self.c.name,
            as_of=self.as_of,
            month=f"{self.as_of:%B %Y}",
            headline=headline,
            stat=stat,
            stat_caption=(
                "people living in districts with a zone in Phase 3 or above (exposure, not "
                "need), October 2026"
            ),
            need=self.need(),
            cards=cards,
            sections=[s for s in sections if s.paragraphs or s.quotes],
            figures=self.figures,
        )
        brief.gaps = self.gaps(cs, rain, alerts, districts)
        return brief

    def need(self) -> list[Segment]:
        """FEWS NET's population in need, now and projected, both bounds cited."""
        out: list[Segment] = []
        for scenario in ("cs", "ml"):
            low = self.national(f"population.in_need_phase3plus.{scenario}.low")
            high = self.national(f"population.in_need_phase3plus.{scenario}.high")
            if low is None or high is None:
                continue
            month = _month_name(str(low["period_start"]))
            span: list[Segment] = [
                self.fig(low, millions(low["value"])),
                " to ",
                self.fig(high, millions(high["value"])),
            ]
            if not out:
                out += [
                    *span,
                    " people need food assistance (IPC Phase 3 or worse) in "
                    f"{month}, by FEWS NET's estimate",
                ]
            else:
                out += [", and ", *span, f" are projected to need it in {month}"]
        if out:
            out.append(".")
        return out

    def food_insecurity(
        self,
        n_cs: Fig,
        n_ml2: Fig,
        exposure: Mapping[str, dict[str, Any] | None],
        cs: Sequence[dict[str, Any]],
    ) -> Section:
        s = Section("food", "Food insecurity", "Who is in crisis")
        s.paragraphs.append(
            [
                "FEWS NET classifies ",
                n_cs,
                " districts with at least one livelihood zone in Phase 3 or above in the current "
                "situation for October 2026, and ",
                n_ml2,
                " in the projection for February to May 2027.",
            ]
        )
        if exposure.get("ml1") is not None:
            row = exposure["ml1"]
            assert row is not None
            s.paragraphs.append(
                [
                    "From October 2026 to January 2027, ",
                    self.fig(row, people(row["value"])),
                    " people live in such districts. These counts are people exposed, not people "
                    "in need: a district counts when any one of its zones is in Phase 3.",
                ]
            )
        worst = [r for r in cs if r["value"] >= 4]  # noqa: PLR2004
        if worst:
            named = [self.fig(r, f"{r['place']} (Phase {int(r['value'])})") for r in worst]
            s.paragraphs.append(
                ["Districts with a zone in Emergency (Phase 4): ", *_join(named), "."]
            )
        return s

    def prices(
        self, alerts: Sequence[dict[str, Any]], forecasts: Sequence[dict[str, Any]]
    ) -> Section:
        s = Section("prices", "Markets", "Maize prices")
        fresh = [a for a in alerts if a.get("months_behind_newest", 0) <= FRESH_MONTHS]
        if fresh:
            month = _month_name(fresh[0]["period_start"])
            categories = {str(a.get("category") or "").lower() for a in fresh}
            ending = (
                f", all in {categories.pop()}, {month}." if len(categories) == 1 else f", {month}."
            )
            # highest first: name the first few, count the rest
            named = fresh[:NAMED_MARKETS]
            warnings = [self.fig(a, f"{_market(a['market'])} {a['value']:.2f}") for a in named]
            listed = _join(warnings)
            if len(fresh) > len(named):
                rest = len(fresh) - len(named)
                listed = [*_join(warnings, last=", "), f", and {rest} other markets lower"]
            s.paragraphs.append(
                [
                    "ALPS price warnings for white maize grain, where 0 is the seasonal trend and "
                    "1 is one standard error above it: ",
                    *listed,
                    ending,
                ]
            )
        urban = [f for f in forecasts if f.get("market") == "Urban Average"]
        points = sorted(
            (f for f in urban if f["indicator"].count(".") == POINT_DOTS),
            key=lambda f: f["period_start"],
        )
        for point in points:
            lo = next(
                (
                    f
                    for f in urban
                    if f["indicator"] == point["indicator"] + ".lo80"
                    and f["period_start"] == point["period_start"]
                ),
                None,
            )
            hi = next(
                (
                    f
                    for f in urban
                    if f["indicator"] == point["indicator"] + ".hi80"
                    and f["period_start"] == point["period_start"]
                ),
                None,
            )
            line: list[Segment] = [
                f"Forecast, urban average, {_month_name(point['period_start'])}: ",
                self.fig(point, usd(point["value"])),
                " USD/kg",
            ]
            if lo is not None and hi is not None:
                line += [
                    ", 80% prediction interval ",
                    self.fig(lo, usd(lo["value"])),
                    " to ",
                    self.fig(hi, usd(hi["value"])),
                ]
            line.append(f" ({point['method'].split(':')[1].replace('_', ' ')} model).")
            s.paragraphs.append(line)
        if points:
            s.paragraphs.append(
                [
                    "Forecasts are indicative; the backtest and model card are in "
                    "eval/reports/forecast_backtest_v1.md."
                ]
            )
        return s

    def rainfall(
        self, n_dry: Fig, driest: Sequence[dict[str, Any]], rain: Sequence[dict[str, Any]]
    ) -> Section:
        s = Section("rain", "Season", "Rainfall so far")
        named = [self.fig(r, f"{r['place']} {pct(r['value'])}") for r in driest]
        s.paragraphs.append(
            [
                f"From {_span(rain[0])}, ",
                n_dry,
                f" of {len(rain)} districts received less than {RAIN_LOW:g}% of their long term "
                "average rainfall (CHIRPS). The driest: ",
                *_join(named),
                ".",
            ]
        )
        return s

    def outlook(self) -> Section:
        s = Section("outlook", "Outlook", "In FEWS NET's words")
        if self.reports is None:
            return s
        for month in months(date(self.as_of.year - 1, self.as_of.month, 1), self.as_of):
            # the countries' reports share one index
            found = self.reports.search("key messages", limit=10, month=month, country=self.c.pcode)
            key = [h for h in found if str(h["section"]).lower().startswith("key message")]
            hits = (key or found)[:OUTLOOK_PASSAGES]
            if hits:
                s.quotes = [
                    {
                        "passage_id": h["passage_id"],
                        "text": h["text"],
                        "report": h["report"],
                        "month": h["month"],
                        "url": h["url"],
                        "section": h["section"],
                    }
                    for h in hits
                ]
                for h in hits:
                    self.figures[h["passage_id"]] = {**h, "output_id": h["passage_id"]}
                break
        return s

    def gaps(
        self,
        cs: Sequence[dict[str, Any]],
        rain: Sequence[dict[str, Any]],
        alerts: Sequence[dict[str, Any]],
        districts: Sequence[dict[str, Any]],
    ) -> list[str]:
        classified = {r["pcode"] for r in cs}
        with_rain = {r["pcode"] for r in rain}
        unclassified = sorted(d["name"] for d in districts if d["pcode"] not in classified)
        no_rain = sorted(d["name"] for d in districts if d["pcode"] not in with_rain)
        stale = [a for a in alerts if a.get("months_behind_newest", 0) > FRESH_MONTHS]
        out = []
        if unclassified:
            names = ", ".join(unclassified)
            out.append(f"{len(unclassified)} districts have no FEWS NET classification: {names}.")
        if no_rain:
            out.append(f"No CHIRPS rainfall for {', '.join(no_rain)}.")
        for a in stale:
            out.append(
                f"The ALPS reading for {a['market']} dates from {_month_name(a['period_start'])}, "
                f"{a['months_behind_newest']} months behind the newest market; it is left out "
                "above."
            )
        if self.c.price_note:
            out.append(self.c.price_note)
        return out


def _span(row: Mapping[str, Any]) -> str:
    """A figure's period as words: '1 October to 20 November 2026'."""
    start, end = (date.fromisoformat(str(row[k])[:10]) for k in ("period_start", "period_end"))
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day} to {end.day} {end:%B %Y}"
    first = f"{start.day} {start:%B}" + (f" {start.year}" if start.year != end.year else "")
    return f"{first} to {end.day} {end:%B %Y}"


def _market(name: str) -> str:
    """A market as a sentence names it: 'urban average'; FEWS NET's 'Nsanje, Nsanje Boma'
    (district, market) as 'Nsanje Boma (Nsanje)', so the comma does not split the list."""
    if name.endswith(" Average"):
        return name.lower()
    district, _, market = name.partition(", ")
    return f"{market} ({district})" if market else name


def _join(figs: Sequence[Fig], last: str = " and ") -> list[Segment]:
    out: list[Segment] = []
    for i, f in enumerate(figs):
        if i:
            out.append(", " if i < len(figs) - 1 else last)
        out.append(f)
    return out


def compose(
    lookups: Lookups,
    reports: Reports | None = None,
    as_of: date | None = None,
    country: Country = ZIMBABWE,
) -> Brief:
    return _Composer(lookups, reports, as_of or date.today(), country).compose()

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
import re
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
NAMED_MARKETS = 5  # raised price warnings named one by one; the rest are counted
SCENARIOS = ("cs", "ml1", "ml2")
RAISED = {"stress", "alert", "crisis"}  # ALPS phases from 0.25 standard errors up
MONTHS_PER_YEAR = 12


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
        publisher: str | None = None,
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
    month: str  # the month its data describe: FEWS NET's current situation, "October 2026"
    headline: list[Segment]
    stat: Fig
    stat_caption: str
    cards: list[Card]
    sections: list[Section]
    figures: dict[str, dict[str, Any]]  # id -> figure row (Result) or derived figure
    gaps: list[str] = field(default_factory=list)
    # FEWS NET's people in need, shown first and large: the planning number, not exposure
    need: list[Segment] = field(default_factory=list)
    # what each source's figures cover, e.g. "rainfall from 1 October to 20 November 2026"
    data: list[str] = field(default_factory=list)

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
            "data": self.data,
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


def _months_back(iso: str, n: int) -> str:
    """The first day of the month ``n`` months before ``iso``'s, as YYYY-MM-DD."""
    d = date.fromisoformat(iso[:10])
    total = d.year * MONTHS_PER_YEAR + d.month - 1 - n
    return f"{total // MONTHS_PER_YEAR:04d}-{total % MONTHS_PER_YEAR + 1:02d}-01"


def scenario_text(scenario: str, row: Mapping[str, Any] | None) -> str:
    """A FEWS NET scenario named by its own period: 'the current situation for October
    2026', 'the projection for February to May 2027'."""
    if row is None:
        return {"cs": "the current situation", "ml1": "the near term projection"}.get(
            scenario, "the medium term projection"
        )
    start, end = (date.fromisoformat(str(row[k])[:10]) for k in ("period_start", "period_end"))
    if scenario == "cs":
        return f"the current situation for {start:%B %Y}"
    first = f"{start:%B}" + (f" {start.year}" if start.year != end.year else "")
    return f"the projection for {first} to {end:%B %Y}"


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
            s: self.national(f"population.in_districts_with_phase3plus_zone.{s}") for s in SCENARIOS
        }
        # each scenario named by the period of its own figures, not by the print date
        self.text = {
            s: scenario_text(s, exposure[s] or (cs[0] if s == "cs" and cs else None))
            for s in SCENARIOS
        }
        when = self.text["cs"].removeprefix("the current situation for ")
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
            "count: districts whose highest zone phase is 3 or above, "
            + self.text["ml2"].removeprefix("the projection for "),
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
            f"or worse in FEWS NET's {self.text['cs'].removeprefix('the ')} (everyone in such a "
            "district, not only those in need)",
        ]
        if exposure["ml2"] is not None:
            headline += [
                ", and ",
                self.fig(exposure["ml2"], people(exposure["ml2"]["value"])),
                f" in {self.text['ml2']}"
                + (f", {self.c.ml2_season}." if self.c.ml2_season else "."),
            ]
        else:
            headline.append(".")

        cards = [
            Card("Districts in Phase 3 or above", n_cs, f"of {len(cs)} classified, {when}"),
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
            self.prices(alerts, forecasts, self.lookups.latest_prices("maize grain", here)),
            self.rainfall(n_dry, driest, rain),
            self.outlook(),
        ]
        brief = Brief(
            country=self.c.name,
            as_of=self.as_of,
            month=when,
            headline=headline,
            stat=stat,
            stat_caption=(
                "people living in districts with a zone in Phase 3 or above (exposure, not "
                f"need), {when}"
            ),
            need=self.need(),
            cards=cards,
            sections=[s for s in sections if s.paragraphs or s.quotes],
            figures=self.figures,
        )
        brief.gaps = self.gaps(cs, rain, alerts, districts)
        brief.data = self.coverage(when, rain)
        return brief

    def coverage(self, when: str, rain: Sequence[dict[str, Any]]) -> list[str]:
        """What period each kind of figure covers, so the brief is dated by its data."""
        out = [f"FEWS NET classifications for {when}"]
        prices = [
            f
            for f in self.figures.values()
            if str(f.get("indicator", "")).startswith(("price.", "alps."))
        ]
        if prices:
            newest = max(str(f["period_start"]) for f in prices)
            out.append(f"maize prices for {_month_name(newest)}")
        if rain:
            out.append(f"CHIRPS rainfall from {_span(rain[0])}")
        return out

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
                " districts with at least one livelihood zone in Phase 3 or above in "
                f"{self.text['cs']}, and ",
                n_ml2,
                f" in {self.text['ml2']}.",
            ]
        )
        if exposure.get("ml1") is not None:
            row = exposure["ml1"]
            assert row is not None
            s.paragraphs.append(
                [
                    "From " + self.text["ml1"].removeprefix("the projection for ") + ", ",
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
        self,
        alerts: Sequence[dict[str, Any]],
        forecasts: Sequence[dict[str, Any]],
        levels: Sequence[dict[str, Any]] = (),
    ) -> Section:
        s = Section("prices", "Markets", "Maize prices")
        if levels:
            s.paragraphs.append(self.price_levels(levels))
        fresh = [a for a in alerts if a.get("months_behind_newest", 0) <= FRESH_MONTHS]
        if fresh:
            s.paragraphs.append(self.warnings(fresh))
        s.paragraphs += self.forecast_lines(forecasts)
        return s

    def price_levels(self, levels: Sequence[dict[str, Any]]) -> list[Segment]:
        """What maize costs: each national average against a year earlier, and the range
        across local markets. Every price is a stored figure; the count is derived."""
        month = str(levels[0]["period_start"])
        national = [r for r in levels if r.get("pcode") == self.c.pcode]
        local = [r for r in levels if r.get("pcode") != self.c.pcode]
        out: list[Segment] = []
        if national:
            out.append(f"Retail white maize grain in {_month_name(month)}: ")
        for i, r in enumerate(national):
            if i:
                out.append("; ")
            out += [f"{_market(str(r['market']))} ", self.fig(r, usd(r["value"])), " USD/kg"]
            earlier = _months_back(month, MONTHS_PER_YEAR)
            fnid = str(r.get("method", "")).rsplit(":", 1)[-1]
            before = self.lookups.market_prices(fnid, "maize grain", earlier, earlier)
            if before:
                b = before[0]
                out += [", against ", self.fig(b, usd(b["value"])), " USD/kg a year earlier"]
        if national:
            out.append(". ")
        if len(local) > 1:
            low = min(local, key=lambda r: r["value"])
            high = max(local, key=lambda r: r["value"])
            n = self.derived(
                f"count: local markets with an observed maize grain price, {_month_name(month)}",
                len(local),
                "markets",
                local,
                str(len(local)),
            )
            if not national:
                out.append(f"Retail white maize grain in {_month_name(month)}, across ")
            else:
                out.append("Across ")
            out += [
                n,
                " local markets: from ",
                self.fig(low, usd(low["value"])),
                f" USD/kg in {_market(str(low['market']))} to ",
                self.fig(high, usd(high["value"])),
                f" USD/kg in {_market(str(high['market']))}.",
            ]
        return out

    def warnings(self, fresh: Sequence[dict[str, Any]]) -> list[Segment]:
        """ALPS warnings in words: the markets in stress or worse by name, each with its
        observed price, and the rest counted as normal (never 'lower', never negative)."""
        month = _month_name(fresh[0]["period_start"])
        raised = [a for a in fresh if str(a.get("category") or "").lower() in RAISED]
        normal = [a for a in fresh if a not in raised]
        out: list[Segment] = [
            "ALPS price warnings measure how far a market's price sits above its usual level "
            "for the season, in standard errors: from 0.25 is stress, from 1 alert, from 2 "
            "crisis. "
        ]
        if raised:
            named = raised[:NAMED_MARKETS]
            out.append(f"In stress or worse in {month}: ")
            for i, a in enumerate(named):
                if i:
                    out.append("; ")
                out += [f"{_market(str(a['market']))}, warning ", self.fig(a, f"{a['value']:.2f}")]
                price = a.get("price")
                if isinstance(price, dict) and price["output_id"] not in self.figures:
                    out += [", at ", self.fig(price, usd(price["value"])), " USD/kg"]
            if len(raised) > len(named):
                more = raised[len(named) :]
                rest = self.derived(
                    f"count: further markets in stress or worse, {month}",
                    len(more),
                    "markets",
                    more,
                    str(len(more)),
                )
                out += ["; and ", rest, " more"]
            out.append(". ")
        if normal:
            n = self.derived(
                f"count: markets with a current ALPS reading below stress, {month}",
                len(normal),
                "markets",
                normal,
                str(len(normal)),
            )
            if raised:
                out += ["The other ", n, " markets with a current reading are normal."]
            else:
                out += ["All ", n, f" markets with a current reading are normal in {month}."]
        return out

    def forecast_lines(self, forecasts: Sequence[dict[str, Any]]) -> list[list[Segment]]:
        """Urban average forecasts with their 80% intervals, and one sentence on what an
        interval means; the model behind each stays in its lineage, not in the text."""
        urban = [f for f in forecasts if f.get("market") == "Urban Average"]
        points = sorted(
            (f for f in urban if f["indicator"].count(".") == POINT_DOTS),
            key=lambda f: f["period_start"],
        )
        if not points:
            return []

        def bound(point: dict[str, Any], tag: str) -> dict[str, Any] | None:
            return next(
                (
                    f
                    for f in urban
                    if f["indicator"] == f"{point['indicator']}.{tag}"
                    and f["period_start"] == point["period_start"]
                ),
                None,
            )

        out: list[list[Segment]] = [
            [
                "Forecasts for the urban average, each with the range its price is expected to "
                "fall in eight times out of ten (an 80% interval, sized from the errors of past "
                "forecasts):"
            ]
        ]
        for point in points:
            line: list[Segment] = [
                f"{_month_name(point['period_start'])}: ",
                self.fig(point, usd(point["value"])),
                " USD/kg",
            ]
            lo, hi = bound(point, "lo80"), bound(point, "hi80")
            if lo is not None and hi is not None:
                line += [
                    ", likely between ",
                    self.fig(lo, usd(lo["value"])),
                    " and ",
                    self.fig(hi, usd(hi["value"])),
                ]
            line.append(".")
            out.append(line)
        out.append(
            [
                "Forecasts are indicative, never observed prices; the backtest and model card "
                "are in eval/reports/forecast_backtest_v1.md."
            ]
        )
        return out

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
            found = self.reports.search(
                "key messages", limit=10, month=month, country=self.c.pcode, publisher="FEWS NET"
            )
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
    name = re.sub(r"\s*\(open market\)", "", name, flags=re.IGNORECASE)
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

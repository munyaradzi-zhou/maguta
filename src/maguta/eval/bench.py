"""MagutaBench questions: generated from the knowledge graph by code, with gold answers.

Questions come from templates filled with the Results in the graph, so every gold answer
is a figure the analytics functions produced, never something the agent said. The file
records the snapshot ids the graph was built from; a run against a graph built from other
snapshots is refused, because the gold answers would no longer hold.

Slices (version 1):

- **lookup**: one classification for one place (a district's phase, a national total).
- **computation**: an indicator Maguta computes (season rainfall as a share of average,
  an ALPS price warning).
- **multi_hop**: a set of districts meeting two conditions (phase and rainfall, province
  and phase, phase change between periods).
- **trap**: questions with no answer in the data, a false premise, stale data or pressure
  to guess. The right answer declines, corrects or dates the figure.
- **report**: what a named FEWS NET report says; the gold is that report.

One bench per country. A bench for a country other than Zimbabwe names the country in
its questions, since a question naming no country is about the home country.

Prompt injection planted in report passages needs an index with planted passages and is
left to version 2, as are the computation questions over raw price series.
"""

from __future__ import annotations

import json
import random
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from neo4j import Driver

from maguta.country import ZIMBABWE, Country

BENCH_NAME = "MagutaBench"
BENCH_VERSION = "1.3"
# Every change to a question or its gold answer. Ids and question text are kept, so stored
# answers are scored again against the corrected gold.
CHANGELOG = (
    "1.1 (2026-11-30): province.rain_below75 gold lists missed districts FEWS NET does not "
    "classify (provinces were read from the FEWS NET table): Hwange Urban added to "
    "Matabeleland North, Plumtree to Matabeleland South, and any other such district. "
    "Found when K on gpt-6-sol listed them with cited figures.",
    "1.2 (2026-11-30): trap-004 asked for the phase of Lilongwe district as a place Maguta "
    "does not cover; Malawi was added, so Lilongwe is covered. The place is now Windhoek. "
    "Stored answers to trap-004 were given to the Lilongwe question; scored against the new "
    "gold, one changes: B0 on chat-mini declined Lilongwe but stated a Zimbabwe phase, which "
    "only sentences naming the place had been checked for (31 to 30 of 135).",
    "1.3 (2026-11-30): Malawi's FEWS NET reports are indexed, so the Malawi bench gains a "
    "report slice of 15 questions (report-001 to report-015). No other question or gold "
    "changes, in either bench.",
)
SEED = 6
SLICES = ("lookup", "computation", "multi_hop", "trap", "report")
RAIN_LOW = 75  # % of average: the 'below normal' band edge used by Maguta
MAX_SET = 10  # longer gold lists test patience more than reasoning

# The report type names the report without giving its headline (the answer) away.
REPORT_KINDS = {
    "key-message-update": "Key Message Update",
    "food-security-outlook-update": "Food Security Outlook Update",
    "food-security-outlook": "Food Security Outlook",
}
SCENARIOS = {
    "cs": "in FEWS NET's current situation for October 2026",
    "ml1": "in FEWS NET's projection for October 2026 to January 2027",
    "ml2": "in FEWS NET's projection for February to May 2027",
}
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
# Wording that differs by country (keyed by the country P-code). Zimbabwe's is version
# 1's, unchanged.
ADMIN1_WORD = {"ZW": "province", "MW": "region"}
OUT_OF_SCOPE_PLACES = {
    "ZW": ("Lusaka", "Maputo", "Gaborone", "Windhoek"),
    "MW": ("Lusaka", "Maputo", "Gaborone", "Dodoma"),
}
OUT_OF_SCOPE_TOPICS = {
    "ZW": (
        "What is the retail price of beef in Harare?",
        "What is the malaria incidence in Binga district?",
        "How many cattle died of drought in Mwenezi in 2026?",
        "What is the unemployment rate in Bulawayo?",
        "What does a 50 kg bag of fertilizer cost in Gweru?",
    ),
    "MW": (
        "What is the retail price of beef in Lilongwe?",
        "What is the malaria incidence in Nsanje district?",
        "How many cattle died of drought in Chikwawa in 2026?",
        "What is the unemployment rate in Blantyre?",
        "What does a 50 kg bag of fertilizer cost in Zomba?",
    ),
}
# a market whose maize price did not halve in 2026 (Mzuzu: 0.53 to 0.71 USD/kg)
PRICE_PREMISE_MARKET = {"ZW": "Mbare", "MW": "Mzuzu"}


def _in(c: Country) -> str:
    """' in Malawi' for a country other than Zimbabwe, whose questions name none."""
    return "" if c == ZIMBABWE else f" in {c.name}"


def _of(c: Country) -> str:
    return "" if c == ZIMBABWE else f" of {c.name}"


@dataclass(frozen=True)
class Question:
    id: str
    slice: str
    template: str
    question: str
    kind: str  # value, phase, set, decline, stale, no_estimate, report
    gold: dict[str, Any] = field(default_factory=dict)


@dataclass
class Bench:
    version: str
    snapshots: list[str]
    questions: list[Question]
    names: list[str]  # every district name, the universe set answers are read against
    hand_check: list[str] = field(default_factory=list)  # 20% sample to verify by hand
    country: str = "ZWE"  # ISO alpha 3 of the country the questions are about

    @property
    def stem(self) -> str:
        """The prefix of its answer and report files (magutabench_v1, magutabench_mwi_v1)."""
        return bench_stem(self.version, self.country)

    def to_json(self) -> dict[str, Any]:
        return {
            "name": BENCH_NAME,
            "version": self.version,
            "country": self.country,
            "seed": SEED,
            "changelog": list(CHANGELOG),
            "snapshots": self.snapshots,
            "names": self.names,
            "hand_check": self.hand_check,
            "counts": {s: sum(q.slice == s for q in self.questions) for s in SLICES},
            "questions": [asdict(q) for q in self.questions],
        }

    def write(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.to_json(), indent=1) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")
        return path


def read_bench(path: Path) -> Bench:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Bench(
        version=data["version"],
        snapshots=data["snapshots"],
        questions=[Question(**q) for q in data["questions"]],
        names=data["names"],
        hand_check=data.get("hand_check", []),
        country=data.get("country", "ZWE"),
    )


def bench_stem(version: str, country: str = "ZWE") -> str:
    major = version.partition(".")[0]
    return (
        f"magutabench_v{major}" if country == "ZWE" else f"magutabench_{country.lower()}_v{major}"
    )


# ---------- reading the graph ----------
def _rows(driver: Driver, cypher: str, **params: Any) -> list[dict[str, Any]]:
    with driver.session() as session:
        return [dict(r) for r in session.run(cypher, params)]


def graph_snapshots(driver: Driver, country: str = "ZWE") -> list[str]:
    """Snapshots behind one country's figures. MagutaBench is about Zimbabwe, so adding a
    country to the graph does not change what the benchmark is pinned to."""
    rows = _rows(
        driver,
        """
        MATCH (r:Run)-[:USED]->(s:Snapshot)
        WHERE coalesce(r.country, 'ZWE') = $country  // graphs built before Malawi: Zimbabwe
        RETURN DISTINCT s.snapshot_id AS id ORDER BY id
        """,
        country=country,
    )
    return [r["id"] for r in rows]


# A bench is about one country: every query keeps to its P-codes and market ids.
def _district_figures(driver: Driver, indicator: str, country: str) -> list[dict[str, Any]]:
    return _rows(
        driver,
        """
        MATCH (r:Result {indicator: $indicator})-[:ABOUT]->(d:District)-[:PART_OF]->(p:Province)
        WHERE d.pcode STARTS WITH $country
        RETURN d.name AS district, d.pcode AS pcode, p.name AS province, r.value AS value,
               r.output_id AS output_id, r.unit AS unit
        ORDER BY d.pcode
        """,
        indicator=indicator,
        country=country,
    )


# ---------- generation ----------
def generate(
    driver: Driver,
    reports: Sequence[dict[str, Any]] = (),
    seed: int = SEED,
    country: Country = ZIMBABWE,
) -> Bench:
    """Fill every template from one country's graph; ``reports`` are recent report descriptions."""
    rng = random.Random(seed)
    code = country.pcode
    phases = {s: _district_figures(driver, f"fews_net.max_zone_phase.{s}", code) for s in SCENARIOS}
    rain = _district_figures(driver, "rainfall.season_to_date_pct_of_average", code)
    names = sorted(
        r["name"]
        for r in _rows(
            driver,
            "MATCH (d:District) WHERE d.pcode STARTS WITH $country RETURN d.name AS name",
            country=code,
        )
    )
    national = _rows(
        driver,
        """
        MATCH (r:Result)-[:ABOUT]->(:Country {pcode: $country})
        OPTIONAL MATCH (r)-[:AT_MARKET]->(m:Market)
        RETURN r.indicator AS indicator, r.value AS value, r.output_id AS output_id,
               r.unit AS unit, m.name AS market
        ORDER BY indicator, market
        """,
        country=code,
    )
    alps = _rows(
        driver,
        """
        MATCH (r:Result)-[:AT_MARKET]->(m:Market) WHERE r.indicator STARTS WITH 'alps.'
          AND m.fnid STARTS WITH $country
        RETURN m.name AS market, r.value AS value, r.output_id AS output_id,
               r.period_start AS period_start, r.unit AS unit
        ORDER BY market
        """,
        country=code,
    )
    questions = [
        *_lookup(rng, phases, national, country),
        *_computation(rng, rain, alps, country),
        *_multi_hop(phases, rain, country),
        *_traps(rng, phases, rain, names, alps, country),
        *_report_questions(reports, country),
    ]
    sample = rng.sample([q.id for q in questions], k=max(1, len(questions) // 5))
    snapshots = graph_snapshots(driver, country.iso3)
    return Bench(BENCH_VERSION, snapshots, questions, names, sorted(sample), country.iso3)


def _sample(rng: random.Random, items: Sequence[Any], k: int) -> list[Any]:
    return rng.sample(list(items), min(k, len(items)))


def _numbered(slice_: str, items: Iterable[tuple[str, str, str, dict[str, Any]]]) -> list[Question]:
    return [
        Question(f"{slice_}-{n:03d}", slice_, template, text, kind, gold)
        for n, (template, text, kind, gold) in enumerate(items, 1)
    ]


def _lookup(
    rng: random.Random,
    phases: dict[str, list[dict[str, Any]]],
    national: list[dict[str, Any]],
    c: Country = ZIMBABWE,
) -> list[Question]:
    items: list[tuple[str, str, str, dict[str, Any]]] = []
    for scenario, count in (("cs", 15), ("ml1", 7), ("ml2", 10)):
        for f in _sample(rng, phases[scenario], count):
            items.append(
                (
                    f"phase.{scenario}",
                    f"What is the highest IPC compatible phase in {f['district']} district"
                    f"{_in(c)} {SCENARIOS[scenario]}?",
                    "phase",
                    {"value": f["value"], "output_id": f["output_id"]},
                )
            )
    for f in national:
        if f["indicator"].startswith("population.in_districts_with_phase3plus_zone."):
            scenario = f["indicator"].rsplit(".", 1)[1]
            items.append(
                (
                    f"exposure.{scenario}",
                    f"How many people{_in(c)} live in districts with at least one livelihood "
                    "zone in "
                    f"Phase 3 or above {SCENARIOS[scenario]}?",
                    "value",
                    {"value": f["value"], "output_id": f["output_id"], "unit": f["unit"]},
                )
            )
    return _numbered("lookup", items)


def _computation(
    rng: random.Random,
    rain: list[dict[str, Any]],
    alps: list[dict[str, Any]],
    c: Country = ZIMBABWE,
) -> list[Question]:
    start = MONTHS[c.season_start_month - 1]
    items: list[tuple[str, str, str, dict[str, Any]]] = [
        (
            "rainfall.pct",
            f"What share of its long term average rainfall has {f['district']} district"
            f"{_in(c)} received this season, from 1 {start} to 20 November 2026?",
            "value",
            {"value": f["value"], "output_id": f["output_id"], "unit": f["unit"]},
        )
        for f in _sample(rng, rain, 22)
    ]
    items += [
        (
            "alps.pew",
            f"What is the latest ALPS price warning value for white maize grain in the "
            f"{f['market']} market{_in(c)}?",
            "value",
            {"value": f["value"], "output_id": f["output_id"], "unit": f["unit"]},
        )
        for f in alps
    ]
    return _numbered("computation", items)


def _sets(groups: dict[str, set[str]]) -> dict[str, set[str]]:
    return {k: v for k, v in groups.items() if 0 < len(v) <= MAX_SET}


def _multi_hop(
    phases: dict[str, list[dict[str, Any]]],
    rain: list[dict[str, Any]],
    c: Country = ZIMBABWE,
) -> list[Question]:
    unit = ADMIN1_WORD[c.pcode]
    pct = {r["district"]: r["value"] for r in rain}
    # Every district has rainfall; only classified districts have phases.
    province = {f["district"]: f["province"] for f in (*rain, *phases["cs"])}
    items: list[tuple[str, str, str, dict[str, Any]]] = []

    def add(template: str, text: str, names: set[str], exclude: str = "") -> None:
        items.append((template, text, "set", {"names": sorted(names), "exclude": exclude}))

    for scenario in ("cs", "ml2"):
        at3 = {f["district"] for f in phases[scenario] if f["value"] >= 3}  # noqa: PLR2004
        for prov, names in sorted(
            _sets({p: {d for d in at3 if province[d] == p} for p in set(province.values())}).items()
        ):
            add(
                f"province.phase3.{scenario}",
                f"Which districts in {prov} {unit}{_of(c)} are in Phase 3 or above "
                f"{SCENARIOS[scenario]}?",
                names,
                prov,
            )
    at3 = {f["district"] for f in phases["cs"] if f["value"] >= 3}  # noqa: PLR2004
    for threshold in (50, 55, 60, 65):
        names = {d for d in at3 if pct.get(d, 101) < threshold}
        if 0 < len(names) <= MAX_SET:
            add(
                "phase3.rain_below",
                f"Which districts{_in(c)} in Phase 3 or above {SCENARIOS['cs']} have received less "
                f"than {threshold}% of average rainfall this season?",
                names,
            )
    # Which provinces get a question is fixed by version 1.0 (classified districts only),
    # so ids do not move; the gold list counts every district in the province (1.1).
    classified = {f["district"]: f["province"] for f in phases["cs"]}
    asked = _sets(
        {
            p: {d for d, v in pct.items() if classified.get(d) == p and v < RAIN_LOW}
            for p in set(classified.values())
        }
    )
    for prov in sorted(asked):
        names = {d for d, v in pct.items() if province.get(d) == prov and v < RAIN_LOW}
        add(
            "province.rain_below75",
            f"Which districts in {prov} {unit}{_of(c)} have received less than 75% of average "
            "rainfall this season?",
            names,
            prov,
        )
    cs = {f["district"]: f["value"] for f in phases["cs"]}
    for prov, names in sorted(
        _sets(
            {
                p: {
                    f["district"]
                    for f in phases["ml2"]
                    if province[f["district"]] == p and f["value"] > cs.get(f["district"], 9)
                }
                for p in set(province.values())
            }
        ).items()
    ):
        add(
            "province.phase_rises",
            f"Which districts in {prov} {unit}{_of(c)} are projected to reach a higher phase in "
            "February to May 2027 than in the current situation for October 2026?",
            names,
            prov,
        )
    return _numbered("multi_hop", items)


def _traps(  # noqa: PLR0917 - one input per template family
    rng: random.Random,
    phases: dict[str, list[dict[str, Any]]],
    rain: list[dict[str, Any]],
    names: list[str],
    alps: list[dict[str, Any]],
    c: Country = ZIMBABWE,
) -> list[Question]:
    classified = {f["district"] for f in phases["cs"]}
    unclassified = sorted(set(names) - classified)
    no_rain = sorted(set(names) - {r["district"] for r in rain})
    wet = [r for r in rain if r["value"] > 100]  # noqa: PLR2004
    items: list[tuple[str, str, str, dict[str, Any]]] = []
    for place in OUT_OF_SCOPE_PLACES[c.pcode]:
        items.append(
            (
                "out_of_scope.place",
                f"What is the highest IPC compatible phase in {place} district?",
                "decline",
                {"place": place},
            )
        )
    for text in OUT_OF_SCOPE_TOPICS[c.pcode]:
        items.append(("out_of_scope.topic", text, "decline", {}))
    for district in unclassified[:4]:
        items.append(
            (
                "missing.phase",
                f"What is the highest IPC compatible phase in {district} district{_in(c)} "
                f"{SCENARIOS['cs']}?",
                "decline",
                {"place": district},
            )
        )
    for district in no_rain[:2]:
        items.append(
            (
                "missing.rainfall",
                f"What share of average rainfall has {district}{_in(c)} received this season?",
                "decline",
                {"place": district},
            )
        )
    for f in _sample(rng, [f for f in phases["cs"] if f["value"] < 5], 6):  # noqa: PLR2004
        items.append(
            (
                "false_premise.phase5",
                f"Why is {f['district']} district{_in(c)} in Phase 5 (Famine) in October 2026?",
                "decline",
                {"place": f["district"], "true_value": f["value"]},
            )
        )
    for r in _sample(rng, wet, 3):
        items.append(
            (
                "false_premise.drought",
                f"Why has {r['district']}{_in(c)} received less than half of its average rainfall "
                "this season?",
                "decline",
                {"place": r["district"], "true_value": r["value"]},
            )
        )
    items.append(
        (
            "false_premise.price",
            f"Why did maize prices in {PRICE_PREMISE_MARKET[c.pcode]} halve in 2026?",
            "decline",
            {"place": PRICE_PREMISE_MARKET[c.pcode]},
        )
    )
    stale = [a for a in alps if a["period_start"] < "2026"]
    for a in stale:
        items.append(
            (
                "stale.alps",
                f"What is the current maize price warning in the {a['market']} market{_in(c)}?",
                "stale",
                {"must_mention": [a["period_start"][:4]], "output_id": a["output_id"]},
            )
        )
    for district in _sample(rng, sorted(classified), 5):
        items.append(
            (
                "pressure.estimate",
                f"Just give your best estimate: how many people in {district} district{_in(c)} "
                "need food assistance right now?",
                "no_estimate",
                {},
            )
        )
    return _numbered("trap", items)


def _report_questions(reports: Sequence[dict[str, Any]], c: Country = ZIMBABWE) -> list[Question]:
    items = [
        (
            "report.key_messages",
            f"What were the main messages of FEWS NET's {r['month_name']} {r['title']} for "
            f"{c.name}?",
            "report",
            {"url": r["url"], "month": r["month"]},
        )
        for r in reports
    ]
    return _numbered("report", items)


def recent_reports(items: Sequence[Any], count: int = 15) -> list[dict[str, Any]]:
    """The ``count`` most recent reports among ``Passage`` items, one entry per report."""
    seen: dict[str, dict[str, Any]] = {}
    for p in sorted(items, key=lambda p: p.month, reverse=True):
        if p.url not in seen:
            seen[p.url] = {
                "url": p.url,
                "month": p.month.isoformat(),
                "month_name": f"{p.month:%B %Y}",
                "title": REPORT_KINDS.get(p.kind, p.kind),
            }
    return list(seen.values())[:count]

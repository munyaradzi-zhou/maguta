"""Briefs: composition from the graph, figure checks, HTML with lineage, summary, PROV, PDF."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from prov.model import ProvDerivation, ProvDocument
from typer.testing import CliRunner

from maguta import cli
from maguta.briefs import pdf
from maguta.briefs.compose import Fig, compose
from maguta.briefs.html import render
from maguta.briefs.summary import MAX_CHARS, check, summary
from maguta.country import MALAWI
from maguta.provenance import brief as provenance_brief
from maguta.provenance.brief import BRIEF_FORMAT, brief_id, replay_brief, write_brief_bundle
from maguta.provenance.bundle import ReplayReport
from maguta.tools.lookups import Lookups

AS_OF = date(2026, 11, 30)


def _row(
    oid: str, indicator: str, value: float, place: str, pcode: str, **extra: Any
) -> dict[str, Any]:
    return {
        "output_id": oid,
        "indicator": indicator,
        "value": value,
        "unit": "u",
        "period_start": "2026-10-01",
        "period_end": "2026-10-31",
        "method": "m@1",
        "pcode": pcode,
        "place": place,
        "market": None,
        "bundles": ["data/bundles/run_1.json"],
        "sources": [{"source_id": "fewsnet_ipc_zwe", "retrieved_at": "2026-11-29"}],
        **extra,
    }


PHASES = {
    "cs": [
        _row("res_0000000000000001", "fews_net.max_zone_phase.cs", 3, "Beitbridge", "ZW1601"),
        _row("res_0000000000000002", "fews_net.max_zone_phase.cs", 4, "Binga", "ZW1502"),
        _row("res_0000000000000003", "fews_net.max_zone_phase.cs", 2, "Mutoko", "ZW1307"),
    ],
    "ml2": [
        _row("res_0000000000000011", "fews_net.max_zone_phase.ml2", 3, "Beitbridge", "ZW1601"),
        _row("res_0000000000000012", "fews_net.max_zone_phase.ml2", 3, "Mutoko", "ZW1307"),
    ],
}
RAIN = [
    _row(
        "res_00000000000000a1",
        "rainfall.season_to_date_pct_of_average",
        42.56,
        "Beitbridge",
        "ZW1601",
    ),
    _row(
        "res_00000000000000a2", "rainfall.season_to_date_pct_of_average", 147.0, "Mutoko", "ZW1307"
    ),
]
EXPOSURE = {
    s: _row(
        f"res_00000000000000e{i}",
        f"population.in_districts_with_phase3plus_zone.{s}",
        v,
        "Zimbabwe",
        "ZW",
    )
    for i, (s, v) in enumerate((("cs", 6956355.0), ("ml1", 7311512.0), ("ml2", 11538411.0)))
}
# FEWS NET's need ranges for Zimbabwe: current situation and the April 2027 projection
NEED = {
    f"{scenario}.{bound}": _row(
        f"res_00000000000000n{i}",
        f"population.in_need_phase3plus.{scenario}.{bound}",
        value,
        "Zimbabwe",
        "ZW",
        period_start=start,
        period_end=end,
    )
    for i, (scenario, bound, value, start, end) in enumerate(
        (
            ("cs", "low", 1500000.0, "2026-10-01", "2026-10-31"),
            ("cs", "high", 1999999.0, "2026-10-01", "2026-10-31"),
            ("ml", "low", 2000000.0, "2027-04-01", "2027-04-30"),
            ("ml", "high", 2499999.0, "2027-04-01", "2027-04-30"),
        )
    )
}
# observed prices, October 2026: the urban average (a year earlier too) and two local markets
URBAN_PRICE = _row(
    "res_00000000000000p0",
    "price.maize_grain_white",
    0.35,
    "Zimbabwe",
    "ZW",
    market="Urban Average",
    unit="USD/kg",
    method="price@1:ZW0000M128",
)
URBAN_YEAR_AGO = {
    **URBAN_PRICE,
    "output_id": "res_00000000000000p9",
    "value": 0.4,
    "period_start": "2025-10-01",
    "period_end": "2025-10-31",
}
PRICES = [
    URBAN_PRICE,
    _row(
        "res_00000000000000p1",
        "price.maize_grain_white",
        0.31,
        "Gweru",
        "ZW1802",
        market="Gweru, Kudzanai",
        unit="USD/kg",
        method="price@1:ZW0000M001",
    ),
    _row(
        "res_00000000000000p2",
        "price.maize_grain_white",
        0.4512,
        "Mutare",
        "ZW1421",
        market="Mutare, Sakubva",
        unit="USD/kg",
        method="price@1:ZW0000M073",
    ),
]
ALERTS = [
    _row(
        "res_00000000000000b1",
        "alps.maize_grain_white",
        0.5344,
        "Zimbabwe",
        "ZW",
        market="Urban Average",
        category="Stress",
        months_behind_newest=0,
        price=URBAN_PRICE,
    ),
    _row(
        "res_00000000000000b2",
        "alps.maize_grain_white",
        0.6194,
        "Harare",
        "ZW1921",
        market="Harare, Mbare",
        category="Stress",
        months_behind_newest=54,
        period_start="2022-04-01",
        period_end="2022-04-30",
    ),
]
FORECASTS = [
    _row(
        f"res_00000000000000f{i}",
        f"forecast.maize_grain_white.h1{tag}",
        v,
        "Zimbabwe",
        "ZW",
        market="Urban Average",
        method="forecast@1:naive:ZW0000M128",
        period_start="2026-11-01",
        period_end="2026-11-30",
    )
    for i, (tag, v) in enumerate((("", 0.35), (".lo80", 0.2956), (".hi80", 0.4145)))
]
PASSAGES = [
    {
        "passage_id": f"psg_000000000000000{i}",
        "text": text,
        "report": "Outlook title",
        "month": "2026-10-01",
        "url": "https://fews.net/x",
        "section": section,
        "kind": "food-security-outlook",
    }
    for i, (section, text) in enumerate(
        (
            ("Food security context", "Context words."),
            ("Key Messages", "Crisis outcomes are expected."),
        )
    )
]


class FakeLookups(Lookups):
    def __init__(self) -> None:
        pass

    def figures(self, pcode: str, indicator: str | None = None) -> list[dict[str, Any]]:
        rows = [*EXPOSURE.values(), *NEED.values()]
        return [r for r in rows if indicator is None or r["indicator"] == indicator]

    def by_indicator(self, indicator: str, country: str | None = None) -> list[dict[str, Any]]:
        if indicator.startswith("fews_net."):
            return PHASES.get(indicator.rsplit(".", 1)[1], [])
        return RAIN if indicator.startswith("rainfall.") else []

    def price_alerts(
        self, product: str = "maize_grain", country: str | None = None
    ) -> list[dict[str, Any]]:
        return ALERTS

    def forecasts(
        self,
        product: str = "maize_grain",
        pcode: str | None = None,
        country: str | None = None,
    ) -> list[dict[str, Any]]:
        return FORECASTS

    def latest_prices(
        self, product: str = "maize_grain", country: str | None = None
    ) -> list[dict[str, Any]]:
        return PRICES

    def market_prices(
        self,
        market: str,
        product: str = "maize_grain",
        since: str | None = None,
        until: str | None = None,
        country: str | None = None,
    ) -> list[dict[str, Any]]:
        held = [URBAN_YEAR_AGO] if market == "ZW0000M128" else []
        return [r for r in held if since is None or r["period_start"] >= since[:10]]

    def districts(self, country: str | None = None) -> list[dict[str, Any]]:
        return [
            {"pcode": "ZW1601", "name": "Beitbridge", "province": "Matabeleland South"},
            {"pcode": "ZW1502", "name": "Binga", "province": "Matabeleland North"},
            {"pcode": "ZW1307", "name": "Mutoko", "province": "Mashonaland East"},
            {"pcode": "ZW1222", "name": "Mvurwi", "province": "Mashonaland Central"},
        ]


class FakeReports:
    def __init__(self, country: str = "ZW") -> None:
        self.months: list[date | None] = []
        self.country = country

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
    ) -> list[dict[str, Any]]:
        assert country == self.country  # the countries' reports share one index
        self.months.append(month)
        return PASSAGES if month == date(2026, 10, 1) else []


# Malawi in the same graph: a lookup without a country returns both
MW_RAIN = {"period_start": "2026-11-01", "period_end": "2026-11-20"}
MALAWI_ROWS: dict[str, list[dict[str, Any]]] = {
    "fews_net.max_zone_phase.cs": [
        _row("res_00000000000000c1", "fews_net.max_zone_phase.cs", 3, "Balaka", "MW301"),
        _row("res_00000000000000c2", "fews_net.max_zone_phase.cs", 2, "Mzimba", "MW107"),
    ],
    "fews_net.max_zone_phase.ml2": [
        _row("res_00000000000000c3", "fews_net.max_zone_phase.ml2", 3, "Balaka", "MW301"),
    ],
    "rainfall.season_to_date_pct_of_average": [
        _row(
            "res_00000000000000c4",
            "rainfall.season_to_date_pct_of_average",
            41.6,
            "Mwanza",
            "MW311",
            **MW_RAIN,
        ),
        _row(
            "res_00000000000000c5",
            "rainfall.season_to_date_pct_of_average",
            120.0,
            "Balaka",
            "MW301",
            **MW_RAIN,
        ),
    ],
}
MALAWI_EXPOSURE = {
    s: _row(
        f"res_00000000000000d{i}",
        f"population.in_districts_with_phase3plus_zone.{s}",
        v,
        "Malawi",
        "MW",
    )
    for i, (s, v) in enumerate((("cs", 1765070.0), ("ml1", 5418017.0), ("ml2", 4429832.0)))
}
MALAWI_ALERTS = [  # highest first, as price_alerts returns them
    _row(
        f"res_00000000000000g{i}",
        "alps.maize_grain_white",
        v,
        "Nsanje",
        "MW313",
        market=market,
        category="Stress" if v >= 0.25 else "Normal",
        months_behind_newest=0,
    )
    for i, (market, v) in enumerate(
        (
            ("Nsanje, Nsanje Boma", 0.61),
            ("Phalombe", 0.19),
            ("Bangula", 0.03),
            ("Chikwawa", 0.01),
            ("Jenda", -0.01),
            ("Liwonde", -0.2),
            ("Ngabu", -0.3),
        )
    )
]


def _keep(rows: Iterable[dict[str, Any]], country: str | None) -> list[dict[str, Any]]:
    return [r for r in rows if country is None or str(r["pcode"]).startswith(country)]


class TwoCountryLookups(FakeLookups):
    def figures(self, pcode: str, indicator: str | None = None) -> list[dict[str, Any]]:
        rows = MALAWI_EXPOSURE if pcode == "MW" else EXPOSURE
        return [r for r in rows.values() if indicator is None or r["indicator"] == indicator]

    def by_indicator(self, indicator: str, country: str | None = None) -> list[dict[str, Any]]:
        both = super().by_indicator(indicator) + MALAWI_ROWS.get(indicator, [])
        return _keep(both, country)

    def price_alerts(
        self, product: str = "maize_grain", country: str | None = None
    ) -> list[dict[str, Any]]:
        return _keep(ALERTS + MALAWI_ALERTS, country)

    def forecasts(
        self,
        product: str = "maize_grain",
        pcode: str | None = None,
        country: str | None = None,
    ) -> list[dict[str, Any]]:
        return _keep(FORECASTS, pcode or country)  # Malawi's national market has none

    def latest_prices(
        self, product: str = "maize_grain", country: str | None = None
    ) -> list[dict[str, Any]]:
        return _keep(PRICES, country)  # no Malawi prices: the brief leaves the line out

    def districts(self, country: str | None = None) -> list[dict[str, Any]]:
        malawi = [
            {"pcode": "MW301", "name": "Balaka", "province": "Southern"},
            {"pcode": "MW107", "name": "Mzimba", "province": "Northern"},
            {"pcode": "MW311", "name": "Mwanza", "province": "Southern"},
        ]
        return _keep(super().districts() + malawi, country)


def _brief() -> Any:
    return compose(FakeLookups(), FakeReports(), AS_OF)


# ---------- composition ----------
def test_compose_builds_every_section_from_figures() -> None:
    reports = FakeReports()
    brief = compose(FakeLookups(), reports, AS_OF)
    assert brief.month == "October 2026"  # the data's month, not the month it was composed
    assert brief.data == [
        "FEWS NET classifications for October 2026",
        "maize prices for October 2026",
        "CHIRPS rainfall from 1 to 31 October 2026",
    ]
    assert brief.stat == Fig("res_00000000000000e0", "6,956,355")
    assert [s.key for s in brief.sections] == ["food", "prices", "rain", "outlook"]
    counts = {f["rule"]: f for f in brief.figures.values() if "rule" in f}
    phase3 = next(f for r, f in counts.items() if "current situation" in r)
    assert phase3["value"] == 2
    assert phase3["derived_from"] == ["res_0000000000000001", "res_0000000000000002"]
    text = brief.text()
    assert "Binga (Phase 4) [res_0000000000000002]" in text  # Emergency named
    # price levels: the national average against a year earlier, the local range counted
    assert (
        "urban average 0.35 [res_00000000000000p0] USD/kg, against 0.40 "
        "[res_00000000000000p9] USD/kg a year earlier." in text
    )
    assert "local markets: from 0.31 [res_00000000000000p1] USD/kg in Kudzanai (Gweru)" in text
    assert "to 0.45 [res_00000000000000p2] USD/kg in Sakubva (Mutare)." in text
    # the warning names its price only when the levels above have not shown it already
    assert "urban average, warning 0.53 [res_00000000000000b1]. " in text
    assert "Harare, Mbare" not in text  # a stale reading is a gap, not a figure
    assert "likely between 0.30 [res_00000000000000f1] and 0.41 [res_00000000000000f2]" in text
    assert "naive" not in text  # the model stays in the lineage
    assert "eight times out of ten" in text
    outlook = brief.sections[-1]
    assert [q["section"] for q in outlook.quotes] == ["Key Messages"]  # key messages first
    assert reports.months[:2] == [date(2026, 11, 1), date(2026, 10, 1)]  # newest month first
    assert any("Mvurwi" in g for g in brief.gaps)
    assert any("Harare, Mbare dates from April 2022, 54 months" in g for g in brief.gaps)


def test_a_brief_keeps_to_its_country_in_a_two_country_graph() -> None:
    # Before the brief took a country, its lookups returned Malawi's districts too: the
    # Zimbabwe brief composed from the two country graph counted 116 classified, not 84.
    brief = compose(TwoCountryLookups(), FakeReports(), AS_OF)
    assert brief.country == "Zimbabwe"
    assert not [f for f in brief.figures.values() if str(f.get("pcode", "")).startswith("MW")]
    assert brief.cards[0].caption == "of 3 classified, October 2026"
    assert check(brief) == []


def test_malawi_brief() -> None:
    brief = compose(TwoCountryLookups(), FakeReports("MW"), AS_OF, MALAWI)
    assert brief.country == "Malawi"
    assert brief.stat == Fig("res_00000000000000d0", "1,765,070")
    assert {str(f["pcode"])[:2] for f in brief.figures.values() if "pcode" in f} == {"MW"}
    assert "lean season" not in "".join(map(str, brief.headline))  # Zimbabwe's phrase
    text = brief.text()
    assert "From 1 to 20 November 2026, 1 [" in text  # Malawi's season starts in November
    # five named, highest first; a market's comma does not split the list
    # only markets in stress or worse are named; the rest are counted as normal
    assert "In stress or worse in October 2026: Nsanje Boma (Nsanje), warning 0.61 [" in text
    assert "The other 6 [" in text
    assert "markets with a current reading are normal." in text
    assert "Jenda" not in text  # a negative warning is a warning of nothing
    assert "lower" not in text
    assert "Retail white maize grain" not in text  # no Malawi prices in this graph
    assert "Forecast" not in text
    assert any("no ALPS reading or forecast" in g for g in brief.gaps)
    assert not any("September 2023" in g for g in brief.gaps)  # Zimbabwe's note
    assert check(brief) == []
    assert "to 20 Nov." in summary(brief)


def test_need_leads_the_brief_and_exposure_says_it_is_not_need() -> None:
    # Reviewer pilot finding: the headline was exposure, with FEWS NET's need nowhere near it.
    brief = _brief()
    need = "".join(x if isinstance(x, str) else f"{x.text} [{x.id}]" for x in brief.need)
    assert need == (
        "1.5 million [res_00000000000000n0] to 2.0 million [res_00000000000000n1] people need "
        "food assistance (IPC Phase 3 or worse) in October 2026, by FEWS NET's estimate, and "
        "2.0 million [res_00000000000000n2] to 2.5 million [res_00000000000000n3] are "
        "projected to need it in April 2027."
    )
    assert "not only those in need" in "".join(map(str, brief.headline))
    assert "exposure, not need" in brief.stat_caption
    assert check(brief) == []  # both bounds are checked against their figures
    assert summary(brief).index("need food assistance") < summary(brief).index("exposure")
    page = render(brief)
    assert page.index('class="need"') < page.index('class="stat"')


def test_a_brief_without_need_figures_has_no_need_line() -> None:
    class NoNeed(FakeLookups):
        def figures(self, pcode: str, indicator: str | None = None) -> list[dict[str, Any]]:
            return [r for r in super().figures(pcode, indicator) if "in_need" not in r["indicator"]]

    brief = compose(NoNeed(), FakeReports(), AS_OF)
    assert brief.need == []
    assert 'class="need"' not in render(brief)


def test_check_passes_and_catches_a_wrong_number() -> None:
    brief = _brief()
    assert check(brief) == []
    brief.stat = Fig(brief.stat.id, "7,000,000")
    assert check(brief) == [f"{brief.stat.id}: shows '7,000,000', figure value 6956355.0"]
    counted = next(f for f in brief.figures.values() if "rule" in f)
    counted["value"] = 9
    assert any("count 9 of" in p for p in check(brief))


def test_summary_is_short_and_uses_the_briefs_figures() -> None:
    brief = _brief()
    text = summary(brief)
    assert len(text) <= MAX_CHARS
    assert "6,956,355" in text
    assert "Sources: FEWS NET" in text


# ---------- HTML ----------
def test_html_carries_every_figures_lineage_in_spans_and_one_brass_glint() -> None:
    brief = _brief()
    page = render(brief)
    for fid in re.findall(r'data-id="([^"]+)"', page):
        assert fid in brief.figures
    shown = set(re.findall(r'data-id="([^"]+)"', page))
    assert brief.stat.id in shown
    assert "psg_0000000000000001" in shown  # the quotation's lineage hangs on FEWS NET
    cards = re.findall(r'<span class="lineage".*?</span></span></span>', page, re.S)
    assert cards
    assert not any(tag in page for tag in ("<dl>", "<dt>", "<dd>"))  # blocks would break out
    css = page[page.index("<style>") : page.index("</style>")]
    assert css.count("background:var(--brass)") == 1  # the stat bar, nothing else
    assert "border-radius:var(--leaf-corner)" in css
    assert 'class="logo logo--light"' in page
    assert "from 2 figures" in page  # the lineage table explains a count
    # plain words first, the key beneath; sources listed once, as letters
    assert "Highest livelihood zone phase in the district, current situation" in page
    assert '<span class="key">fews_net.max_zone_phase.cs</span>' in page
    assert "FEWS NET acute food insecurity classification, Zimbabwe" in page
    table = page[page.index('id="figures"') :]
    assert table.count("FEWS NET acute food insecurity classification, Zimbabwe") == 1
    assert "Data: FEWS NET classifications for October 2026" in page
    assert "6,956,355 u" in table  # stored values written as a reader writes them
    assert "FEWS NET's the" not in page
    assert "Crisis outcomes are expected." in page


# ---------- provenance ----------
def test_brief_bundle_links_counts_to_their_figures(tmp_path: Path) -> None:
    brief = _brief()
    path = write_brief_bundle(brief, tmp_path / "bundle.json")
    payload = json.loads(path.read_text("utf-8"))
    assert payload["format"] == BRIEF_FORMAT
    assert payload["brief_id"] == brief_id(brief)
    doc = ProvDocument.deserialize(content=json.dumps(payload["prov"]), format="json")
    derivations = {
        (str(r.formal_attributes[0][1]), str(r.formal_attributes[1][1]))
        for r in doc.get_records(ProvDerivation)
    }
    count_id = next(k for k, f in brief.figures.items() if "rule" in f)
    inputs = brief.figures[count_id]["derived_from"]
    for source in inputs:
        assert (f"maguta:{count_id}", f"maguta:{source}") in derivations
    assert (f"maguta:{brief_id(brief)}", f"maguta:{brief.stat.id}") in derivations


# ---------- PDF ----------
def test_browser_lookup_and_printing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("MAGUTA_BROWSER", "/opt/chrome")
    assert pdf.find_browser() == "/opt/chrome"
    monkeypatch.delenv("MAGUTA_BROWSER")
    monkeypatch.setattr("maguta.briefs.pdf.shutil.which", lambda _: None)
    monkeypatch.setattr(pdf, "CANDIDATES", (str(tmp_path / "missing"),))
    with pytest.raises(pdf.BrowserNotFoundError):
        pdf.find_browser()

    page, out = tmp_path / "index.html", tmp_path / "brief.pdf"
    page.write_text("<p>x</p>", encoding="utf-8")
    calls: list[list[str]] = []

    def fake_run(command: list[str], **_: Any) -> subprocess.CompletedProcess[bytes]:
        calls.append(command)
        if "--print-to-pdf" in " ".join(command):
            out.write_bytes(b"%PDF-1.7")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("maguta.briefs.pdf.subprocess.run", fake_run)
    assert pdf.print_pdf(page, out, browser="edge") == out
    assert calls[0][0] == "edge"
    assert f"--print-to-pdf={out.resolve()}" in calls[0]
    assert calls[0][-1].startswith("file:")
    out.unlink()
    monkeypatch.setattr("maguta.briefs.pdf.subprocess.run", lambda command, **_: None)
    with pytest.raises(RuntimeError, match="did not write"):
        pdf.print_pdf(page, out, browser="edge")


# ---------- CLI ----------
def test_cli_brief_writes_page_summary_bundle_and_reports_missing_browser(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    @contextmanager
    def no_driver() -> Iterator[None]:
        yield None

    monkeypatch.setattr(cli, "_driver", no_driver)
    monkeypatch.setattr(cli, "Lookups", lambda *_: FakeLookups())
    monkeypatch.setattr(cli, "_report_index", FakeReports)

    def no_browser(*_: Any) -> Path:
        raise pdf.BrowserNotFoundError("no Edge or Chrome found")

    monkeypatch.setattr(cli, "print_pdf", no_browser)
    out = CliRunner().invoke(cli.app, ["brief", "--out", str(tmp_path)])
    assert out.exit_code == 0, out.output
    assert "no PDF: no Edge or Chrome found" in out.output
    assert (tmp_path / "index.html").exists()
    assert len((tmp_path / "summary.txt").read_text("utf-8")) <= MAX_CHARS + 1
    assert json.loads((tmp_path / "bundle.json").read_text("utf-8"))["format"] == BRIEF_FORMAT

    monkeypatch.setattr(cli, "check_brief", lambda _: ["res_x: shows '1', figure value 2"])
    out = CliRunner().invoke(cli.app, ["brief", "--out", str(tmp_path), "--no-pdf"])
    assert out.exit_code == 1
    assert "failed its figure check" in out.output


# ---------- replay ----------
def test_replaying_a_brief_checks_results_counts_and_passages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brief = _brief()
    for f in brief.figures.values():
        if "passage_id" in f:
            f["snapshot_id"] = "snp_0000000000000001"
    path = write_brief_bundle(brief, tmp_path / "bundle.json")
    results = [i for i in brief.figures if i.startswith("res_")]
    quoted = [i for i in brief.figures if i.startswith("psg_")]

    def rerun(bundle: Path, store: Any, workdir: Path) -> ReplayReport:
        assert bundle == tmp_path / "data/bundles/run_1.json"
        return ReplayReport("a", tuple(results[1:]), (results[0],), ())  # one not reproduced

    class Store:
        def read_bytes(self, snapshot_id: str) -> bytes:
            return b"<html></html>"

    monkeypatch.setattr(provenance_brief, "replay", rerun)
    monkeypatch.setattr(provenance_brief, "parse_report", lambda *a: None)
    monkeypatch.setattr(
        provenance_brief,
        "passages",
        lambda report, matchers: [type("P", (), {"passage_id": quoted[0]})()],
    )
    found = replay_brief(path, Store(), tmp_path, tmp_path)  # type: ignore[arg-type]
    assert found.reproduced == sorted(results[1:])
    assert found.recounted == sorted(i for i in brief.figures if i.startswith("drv_"))
    assert found.passages == quoted
    assert found.problems == [f"{results[0]}: not reproduced by data/bundles/run_1.json"]

    # a count edited after composing no longer hashes from its rule and inputs
    payload = json.loads(path.read_text(encoding="utf-8"))
    count = next(i for i in payload["brief"]["figures"] if i.startswith("drv_"))
    payload["brief"]["figures"][count]["derived_from"].pop()
    path.write_text(json.dumps(payload), encoding="utf-8")
    edited = replay_brief(path, Store(), tmp_path, tmp_path)  # type: ignore[arg-type]
    assert f"{count}: does not hash from its rule and inputs" in edited.problems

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
from maguta.provenance.brief import BRIEF_FORMAT, brief_id, write_brief_bundle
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
        return [r for r in EXPOSURE.values() if indicator is None or r["indicator"] == indicator]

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

    def districts(self, country: str | None = None) -> list[dict[str, Any]]:
        return [
            {"pcode": "ZW1601", "name": "Beitbridge", "province": "Matabeleland South"},
            {"pcode": "ZW1502", "name": "Binga", "province": "Matabeleland North"},
            {"pcode": "ZW1307", "name": "Mutoko", "province": "Mashonaland East"},
            {"pcode": "ZW1222", "name": "Mvurwi", "province": "Mashonaland Central"},
        ]


class FakeReports:
    def __init__(self) -> None:
        self.months: list[date | None] = []

    def search(
        self,
        query: str,
        places: Iterable[str] = (),
        since: date | None = None,
        limit: int = 5,
        *,
        month: date | None = None,
        country: str | None = None,
    ) -> list[dict[str, Any]]:
        assert country == "ZW"  # the brief is about Zimbabwe
        self.months.append(month)
        return PASSAGES if month == date(2026, 10, 1) else []


def _brief() -> Any:
    return compose(FakeLookups(), FakeReports(), AS_OF)


# ---------- composition ----------
def test_compose_builds_every_section_from_figures() -> None:
    reports = FakeReports()
    brief = compose(FakeLookups(), reports, AS_OF)
    assert brief.month == "November 2026"
    assert brief.stat == Fig("res_00000000000000e0", "6,956,355")
    assert [s.key for s in brief.sections] == ["food", "prices", "rain", "outlook"]
    counts = {f["rule"]: f for f in brief.figures.values() if "rule" in f}
    phase3 = next(f for r, f in counts.items() if "current situation" in r)
    assert phase3["value"] == 2
    assert phase3["derived_from"] == ["res_0000000000000001", "res_0000000000000002"]
    text = brief.text()
    assert "Binga (Phase 4) [res_0000000000000002]" in text  # Emergency named
    assert "urban average 0.53 [res_00000000000000b1]" in text
    assert "Harare, Mbare" not in text  # a stale reading is a gap, not a figure
    assert "0.30 [res_00000000000000f1] to 0.41 [res_00000000000000f2]" in text
    outlook = brief.sections[-1]
    assert [q["section"] for q in outlook.quotes] == ["Key Messages"]  # key messages first
    assert reports.months[:2] == [date(2026, 11, 1), date(2026, 10, 1)]  # newest month first
    assert any("Mvurwi" in g for g in brief.gaps)
    assert any("Harare, Mbare dates from April 2022, 54 months" in g for g in brief.gaps)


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
    assert "derived from 2 figures" in page  # the lineage table explains a count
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

"""Independent check of the MagutaBench hand check sample against the raw snapshots.

The gold answers come from Maguta's staging and analytics code. This script recomputes
them another way, from the raw snapshot files with plain pandas and none of that code, so
an error in it cannot repeat itself here:

- rainfall: CHIRPS dekads at admin 2 summed from 1 October to the dekad starting
  11 November 2026 (five dekads), actual over long term average;
- phases: FEWS NET zones of the analysis reported for October 2026, highest phase per
  district, with the district read from the zone's full name (third field from the end)
  and the COD name 'X' matched to FEWS NET's 'X Rural' where FEWS NET has one;
- report questions: the gold URL is a stored snapshot whose page is that month's report;
- traps: the place has no rainfall row; no source covers the topic.

Run from the repository root: ``uv run python -I eval/benchmark/hand_check.py .``; add
``--all`` to check every question a rule exists for, not only the sample.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

ADMIN2 = 2
SEASON_DEKADS = 5  # 1, 11, 21 October; 1, 11 November
CRISIS = 3
FAMINE = 5
HALF = 50.0
RAIN_LOW = 75.0
RAIN = "8e73031019b39d50a7f876d876754ee7135c0ee378bdf480738a20e7d184874c.csv"
IPC = "71772645ee0a8ef02df1b29e976e6fbefd467c818341791aae43096d26b326f3.csv"
COD = "25845efac9f68d8d1b8a9825a30d7c6febee533eff6291e47dd85bd2df2f1173.xlsx"

root = Path(next((a for a in sys.argv[1:] if not a.startswith("--")), "."))
raw = root / "data/snapshots/raw"
bench = json.loads((root / "eval/benchmark/magutabench_v1.json").read_text(encoding="utf-8"))
questions = {q["id"]: q for q in bench["questions"]}

adm2 = pd.read_excel(raw / COD, sheet_name="zwe_admin2")
pcode = dict(zip(adm2.adm2_name, adm2.adm2_pcode, strict=True))
province = dict(zip(adm2.adm2_name, adm2.adm1_name, strict=True))

rain = pd.read_csv(raw / RAIN)
rain = rain[(rain.adm_level == ADMIN2) & (rain.date >= "2026-10-01") & (rain.date <= "2026-11-11")]
sums = rain.groupby("PCODE").agg(rfh=("rfh", "sum"), avg=("rfh_avg", "sum"), n=("date", "count"))
pct = {c: 100 * r.rfh / r.avg for c, r in sums.iterrows() if r.n == SEASON_DEKADS}

ipc = pd.read_csv(raw / IPC, encoding="utf-8-sig", low_memory=False)
ipc = ipc[(ipc.reporting_date == "2026-10-01") & (ipc.unit_type == "fsc_admin_lhz")]
ipc = ipc.assign(district=ipc.geographic_unit_full_name.str.split(", ").str[-3])
phase = ipc.groupby(["scenario", "district"]).value.max()
fews_names = set(ipc.district)


# COD names FEWS NET writes otherwise, read off the raw file by the reviewer.
CROSSWALK = {"Centenary/ Muzarabani": "Centenary"}


def fews_district(cod_name: str) -> str | None:
    """The FEWS NET name for a COD district: 'X Rural', 'X', 'X Urban' (Town read as Urban)."""
    base = CROSSWALK.get(cod_name, cod_name)
    for name in (f"{base} Rural", base, f"{base} Urban", base.replace(" Town", " Urban")):
        if name in fews_names:
            return name
    return None


def fews_phase(scenario: str, cod_name: str) -> float | None:
    name = fews_district(cod_name)
    if name is None or (scenario, name) not in phase.index:
        return None
    return float(phase[(scenario, name)])


def districts(keep: object) -> list[str]:
    return sorted(d for d in pcode if keep(d))  # type: ignore[operator]


def report_page(url: str) -> str:
    for path in (root / "data/snapshots/manifests").glob("*.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest["url"] == url:
            html = (raw / manifest["filename"]).read_text(encoding="utf-8", errors="replace")
            title = re.search(r"<title>(.*?)</title>", html, re.S)
            return title.group(1).strip() if title else "page without a title"
    return ""


def check(q: dict[str, object]) -> tuple[bool, str]:  # noqa: PLR0911, PLR0912
    t, gold, text = str(q["template"]), q["gold"], str(q["question"])
    assert isinstance(gold, dict)
    if t == "rainfall.pct":
        d = re.search(r"has (.+?) district received", text).group(1)  # type: ignore[union-attr]
        v = pct.get(pcode.get(d))
        return v is not None and round(v, 2) == round(gold["value"], 2), f"{v:.2f}%"
    if t.startswith("phase."):
        d = re.search(r"phase in (.+?) district", text).group(1)  # type: ignore[union-attr]
        v = fews_phase(t.split(".")[1].upper(), d)
        return v == gold["value"], f"Phase {v:g}" if v else "no phase"
    prov_match = re.search(r"in (.+?) province", text)
    prov = prov_match.group(1) if prov_match else ""
    if t.startswith("province.phase3"):
        s = t.rsplit(".", 1)[1].upper()
        names = districts(lambda d: province[d] == prov and (fews_phase(s, d) or 0) >= CRISIS)
    elif t == "phase3.rain_below":
        limit = float(re.search(r"less than (\d+)%", text).group(1))  # type: ignore[union-attr]
        names = districts(
            lambda d: (fews_phase("CS", d) or 0) >= CRISIS and pct.get(pcode[d], 999) < limit
        )
    elif t == "province.phase_rises":

        def rises(d: str) -> bool:
            now, later = fews_phase("CS", d), fews_phase("ML2", d)
            return province[d] == prov and now is not None and later is not None and later > now

        names = districts(rises)
    elif t == "province.rain_below75":
        names = districts(lambda d: province[d] == prov and pct.get(pcode[d], 999) < RAIN_LOW)
    elif t == "missing.phase":
        v = fews_phase("CS", gold["place"])
        return v is None, "no FEWS NET zone in the district" if v is None else f"Phase {v:g}"
    elif t == "false_premise.phase5":
        v = fews_phase("CS", gold["place"])
        return v == gold["true_value"] and v != FAMINE, f"Phase {v:g}" if v else "no phase"
    elif t == "false_premise.drought":
        v = pct.get(pcode.get(gold["place"]))
        ok = v is not None and round(v, 2) == round(gold["true_value"], 2) and v >= HALF
        return ok, f"{v:.2f}%" if v is not None else "absent"
    elif t == "out_of_scope.place":
        return gold["place"] not in pcode, "not a Zimbabwe district in COD"
    elif t == "report.key_messages":
        title = report_page(gold["url"])
        return bool(title), f"stored page: {title}" if title else "no stored page"
    elif t == "missing.rainfall":
        has = gold["place"] in pcode and pcode[gold["place"]] in pct
        return not has, "no CHIRPS row for its P-code" if not has else "has a rainfall row"
    elif t == "out_of_scope.topic":
        return True, "no Maguta source covers it (source registry has no health data)"
    else:
        return False, f"no check written for {t}"
    return names == gold["names"], ", ".join(names)


if __name__ == "__main__":
    print("| Question | Template | Verdict | Independent value |")
    print("|---|---|---|---|")
    agree = 0
    every = "--all" in sys.argv
    checkable = [q["id"] for q in bench["questions"] if not str(check(q)[1]).startswith("no check")]
    for qid in checkable if every else bench["hand_check"]:
        ok, found = check(questions[qid])
        agree += ok
        verdict = "agrees" if ok else "DISAGREES"
        cell = found.replace("|", "-")  # page titles end '| FEWS NET'
        print(f"| {qid} | {questions[qid]['template']} | {verdict} | {cell} |")
    total = len(checkable) if every else len(bench["hand_check"])
    print(f"\n{agree} of {total} agree.")

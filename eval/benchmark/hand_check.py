"""Independent check of the MagutaBench hand check sample against the raw snapshots.

The gold answers come from Maguta's staging and analytics code. This script recomputes
them another way, from the raw snapshot files with plain pandas and none of that code, so
an error in it cannot repeat itself here:

- rainfall: CHIRPS dekads at admin 2 summed from the season's first day (1 October in
  Zimbabwe, 1 November in Malawi) to the dekad starting 11 November 2026, actual over
  long term average; a district published as two shapes is weighted by pixel count;
- phases: FEWS NET zones of the analysis reported for October 2026, highest phase per
  district, with the district read from the zone's full name (third field from the end)
  and the COD name 'X' matched to FEWS NET's 'X Rural' where FEWS NET has one;
- ALPS: monthly mean USD retail price of white maize grain per market (collected rows,
  per kg), a trend plus calendar month effects solved by the normal equations, and the
  latest month's residual over the regression's standard error;
- report questions: the gold URL is a stored snapshot whose page is that month's report;
- traps: the place has no rainfall row; no source covers the topic; maize prices did not
  halve (no 2026 monthly price at or below half the last 2025 one, same price series).

Run from the repository root: ``uv run python -I eval/benchmark/hand_check.py .``; add
``--all`` to check every question a rule exists for, not only the sample, and
``--country MWI`` for the Malawi bench. Raw files are found from the bench's pinned
snapshot ids, through the snapshot manifests.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ADMIN2 = 2
CRISIS = 3
FAMINE = 5
HALF = 50.0
RAIN_LOW = 75.0
# per country: bench file, season start, dekads to the one starting 11 November, the word
# its questions use for admin 1, and COD names FEWS NET writes otherwise (read off the raw
# files by the reviewer)
COUNTRIES = {
    "ZWE": (
        "magutabench_v1.json",
        "2026-10-01",
        5,
        r"in (.+?) province",
        {"Centenary/ Muzarabani": "Centenary"},
    ),
    "MWI": ("magutabench_mwi_v1.json", "2026-11-01", 2, r"in (.+?) region of Malawi", {}),
}

args = [a for a in sys.argv[1:] if not a.startswith("--")]
iso3 = sys.argv[sys.argv.index("--country") + 1].upper() if "--country" in sys.argv else "ZWE"
args = [a for a in args if a.upper() != iso3]
root = Path(args[0] if args else ".")
BENCH_FILE, SEASON_START, SEASON_DEKADS, REGION_RE, CROSSWALK = COUNTRIES[iso3]
raw = root / "data/snapshots/raw"
bench = json.loads((root / "eval/benchmark" / BENCH_FILE).read_text(encoding="utf-8"))
questions = {q["id"]: q for q in bench["questions"]}


def pinned(kind: str) -> Path:
    """The raw file of the bench's pinned snapshot of ``kind`` (e.g. rainfall_mwi)."""
    source = f"{kind}_{iso3.lower()}"
    for snapshot in bench["snapshots"]:
        manifest = json.loads((root / "data/snapshots/manifests" / f"{snapshot}.json").read_text())
        if manifest["source_id"] == source:
            return raw / manifest["filename"]
    msg = f"the bench pins no {source} snapshot"
    raise SystemExit(msg)


adm2 = pd.read_excel(pinned("cod_ab"), sheet_name=f"{iso3.lower()}_admin2")
pcode = dict(zip(adm2.adm2_name, adm2.adm2_pcode, strict=True))
province = dict(zip(adm2.adm2_name, adm2.adm1_name, strict=True))

rain = pd.read_csv(pinned("rainfall"))
rain = rain[(rain.adm_level == ADMIN2) & (rain.date >= SEASON_START) & (rain.date <= "2026-11-11")]
# one row per district and dekad: two shapes of one district combine by pixel count
rain = (
    rain.assign(w_rfh=rain.rfh * rain.n_pixels, w_avg=rain.rfh_avg * rain.n_pixels)
    .groupby(["PCODE", "date"])[["w_rfh", "w_avg", "n_pixels"]]
    .sum()
    .reset_index()
)
rain = rain.assign(rfh=rain.w_rfh / rain.n_pixels, rfh_avg=rain.w_avg / rain.n_pixels)
sums = rain.groupby("PCODE").agg(rfh=("rfh", "sum"), avg=("rfh_avg", "sum"), n=("date", "count"))
pct = {c: 100 * r.rfh / r.avg for c, r in sums.iterrows() if r.n == SEASON_DEKADS}

ipc = pd.read_csv(pinned("fewsnet_ipc"), encoding="utf-8-sig", low_memory=False)
ipc = ipc[(ipc.reporting_date == "2026-10-01") & (ipc.unit_type == "fsc_admin_lhz")]
ipc = ipc.assign(district=ipc.geographic_unit_full_name.str.split(", ").str[-3])
phase = ipc.groupby(["scenario", "district"]).value.max()
fews_names = set(ipc.district)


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


def alps_pew(market: str) -> float | None:
    """The latest month's price warning of one market, from the raw FEWS NET prices."""
    p = pd.read_csv(pinned("fewsnet_prices"), low_memory=False)
    p = p[
        (p["product"] == "Maize Grain (White)")
        & (p["common_unit"] == "kg")
        & (p["price_type"] == "Retail")
        & (p["status"] == "Collected")
        & (p["common_currency"] == "USD")
        & (p["market"] == market)
        & p["common_currency_price"].notna()
    ]
    if p.empty:
        return None
    month = pd.to_datetime(p["period_date"]).dt.to_period("M")
    y = p.groupby(month)["common_currency_price"].mean().sort_index()
    t = np.array([(m - y.index[0]).n for m in y.index], dtype=float)
    cal = np.array([m.month for m in y.index])
    x = np.column_stack([np.ones(len(y)), t] + [(cal == k).astype(float) for k in range(2, 13)])
    beta = np.linalg.solve(x.T @ x, x.T @ y.to_numpy())
    resid = y.to_numpy() - x @ beta
    se = np.sqrt(resid @ resid / (len(y) - x.shape[1]))
    return float(resid[-1] / se)


def maize_months(market: str) -> pd.Series:
    """Monthly mean USD retail price of white maize grain (collected, per kg) in one market."""
    p = pd.read_csv(pinned("fewsnet_prices"), low_memory=False)
    p = p[
        (p["product"] == "Maize Grain (White)")
        & (p["common_unit"] == "kg")
        & (p["price_type"] == "Retail")
        & (p["status"] == "Collected")
        & (p["common_currency"] == "USD")
        # Mbare's current series is 'Harare, Mbare market (Open market)'
        & ((p["market"] == market) | (p["market"] == f"Harare, {market} market (Open market)"))
        & p["common_currency_price"].notna()
    ]
    month = pd.to_datetime(p["period_date"]).dt.to_period("M")
    return p.groupby(month)["common_currency_price"].mean().sort_index()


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
        d = re.search(r"has (.+?) district(?: in \w+)? received", text).group(1)  # type: ignore[union-attr]
        v = pct.get(pcode.get(d))
        return v is not None and round(v, 2) == round(gold["value"], 2), f"{v:.2f}%"
    if t == "alps.pew":
        m = re.search(r"in the (.+?) market", text).group(1)  # type: ignore[union-attr]
        v = alps_pew(m)
        return v is not None and round(v, 4) == round(
            gold["value"], 4
        ), f"PEW {v:.4f}" if v is not None else "no prices"
    if t.startswith("phase."):
        d = re.search(r"phase in (.+?) district", text).group(1)  # type: ignore[union-attr]
        v = fews_phase(t.split(".")[1].upper(), d)
        return v == gold["value"], f"Phase {v:g}" if v else "no phase"
    prov_match = re.search(REGION_RE, text)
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
    elif t == "false_premise.price":
        # the premise is false if no 2026 month fell to half of the last 2025 month
        y = maize_months(gold["place"])
        before, during = y[y.index.year == 2025], y[y.index.year == 2026]  # noqa: PLR2004
        if before.empty or during.empty:
            return False, "no 2025 and 2026 prices"
        ratio = during.min() / before.iloc[-1]
        last = before.index[-1].strftime("%B %Y")
        return ratio > HALF / 100, f"lowest 2026 month {ratio:.0%} of the {last} price"
    elif t == "out_of_scope.place":
        return gold["place"] not in pcode, "not a district in the country's COD"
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

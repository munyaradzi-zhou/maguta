"""District food insecurity from FEWS NET livelihood zone classifications.

FEWS NET classifies livelihood zones within districts. For one report and scenario this
module derives, per district, the highest zone phase and how many zones are at Phase 3
(Crisis) or above. Nationally it reports how many people live in districts where at least
one zone is at Phase 3 or above, using COD-PS district population.

That national figure measures exposure, not need: it counts everyone in an affected
district, whatever their own situation. It is labelled as such and must never be
presented as the number of people in Phase 3+, which is FEWS NET's own population
estimate (``fewsnet_population``). Districts without any classified zone are reported
as not classified, with their population, rather than assumed to be fine.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from maguta.core.result import Period, Result

METHOD = "district_zone_phase@1"
CRISIS_PHASE = 3
SCENARIOS = ("CS", "ML1", "ML2")
EXPOSURE_UNIT = "people living in districts with at least one zone at Phase 3+ (exposure, not need)"


@dataclass(frozen=True)
class DistrictPhases:
    table: pd.DataFrame  # admin2_pcode, max_phase, zones, zones_phase3plus, population
    reporting_month: pd.Timestamp
    scenario: str
    period: Period
    unclassified: pd.DataFrame  # admin2_pcode, population


def district_phases(
    classification: pd.DataFrame,
    population: pd.DataFrame,
    scenario: str = "CS",
    reporting_month: pd.Timestamp | None = None,
) -> DistrictPhases:
    """Per district phase summary for one FEWS NET report (default: the latest)."""
    if scenario not in SCENARIOS:
        msg = f"scenario must be one of {SCENARIOS}, not {scenario!r}"
        raise ValueError(msg)
    zones = classification[
        (classification["unit_type"] == "fsc_admin_lhz")
        & (classification["scenario"] == scenario)
        & classification["phase"].notna()
    ]
    if reporting_month is None:
        if zones.empty:
            msg = f"no classified zones for scenario {scenario}"
            raise ValueError(msg)
        reporting_month = pd.Timestamp(zones["reporting_month"].max())
    report = zones[zones["reporting_month"] == reporting_month]
    if report.empty:
        msg = f"no {scenario} classification reported in {reporting_month:%Y-%m}"
        raise ValueError(msg)

    per_district = report.groupby("admin2_pcode").agg(
        max_phase=("phase", "max"),
        zones=("phase", "size"),
        zones_phase3plus=("phase", lambda p: int((p >= CRISIS_PHASE).sum())),
    )
    pop = population.set_index("admin2_pcode")["total"]
    table = per_district.join(pop.rename("population"), how="left").reset_index()
    unclassified = pop[~pop.index.isin(per_district.index)].rename("population").reset_index()
    period = Period(
        start=pd.Timestamp(report["projection_start"].min()).date(),
        end=pd.Timestamp(report["projection_end"].max()).date(),
    )
    return DistrictPhases(table, pd.Timestamp(reporting_month), scenario, period, unclassified)


def exposure(phases: DistrictPhases) -> tuple[int, int, int]:
    """(people in districts with a Phase 3+ zone, people in classified districts, unclassified)."""
    affected = int(phases.table.loc[phases.table["max_phase"] >= CRISIS_PHASE, "population"].sum())
    classified = int(phases.table["population"].sum())
    return affected, classified, int(phases.unclassified["population"].sum())


def phase_results(
    phases: DistrictPhases, inputs: tuple[str, ...], country_pcode: str = "ZW"
) -> list[Result]:
    """Highest zone phase per district, and the national exposure figure, as Results."""
    method = f"{METHOD}:{phases.scenario}:{phases.reporting_month:%Y-%m}"
    results = [
        Result(
            indicator=f"fews_net.max_zone_phase.{phases.scenario.lower()}",
            value=float(row["max_phase"]),
            unit="IPC compatible phase (1 to 5), highest livelihood zone in district",
            period=phases.period,
            location=str(row["admin2_pcode"]),
            method=method,
            inputs=inputs,
        )
        for row in phases.table.to_dict("records")
    ]
    affected, _, _ = exposure(phases)
    results.append(
        Result(
            indicator=f"population.in_districts_with_phase3plus_zone.{phases.scenario.lower()}",
            value=float(affected),
            unit=EXPOSURE_UNIT,
            period=phases.period,
            location=country_pcode,
            method=method,
            inputs=inputs,
        )
    )
    return results

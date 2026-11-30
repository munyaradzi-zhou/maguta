"""Data quality checks that describe source quirks rather than reject the data.

Contract violations (schemas) stop the build. The checks here flag properties of the
source that analysts should know about, for example rounding in published figures or
stale publication dates. They are stored with the warehouse and surfaced in briefs.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

import pandas as pd
from pydantic import BaseModel, ConfigDict

from maguta.country import ZIMBABWE, Country

IPC_PHASE_SUM_TOLERANCE = 0.05


# FAOSTAT dataset code -> the source it is fetched as (warehouse.FAOSTAT_SOURCES reversed)
FAOSTAT_SOURCE_BY_CODE = {
    "CP": "faostat_cpi",
    "FS": "faostat_food_security",
    "QCL": "faostat_production",
}


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"


class QualityIssue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str
    check_id: str
    severity: Severity
    affected_rows: int
    detail: str


def ipc_phase_issues(ipc: pd.DataFrame, country: Country = ZIMBABWE) -> list[QualityIssue]:
    """Phase 3+ must equal phases 3, 4 and 5; phases 1 to 5 should be close to the total."""
    keys = ["analysis_month", "area", "validity"]
    wide = ipc.pivot_table(index=keys, columns="phase", values="population", aggfunc="sum")
    issues: list[QualityIssue] = []

    three_plus_gap = wide[["3", "4", "5"]].sum(axis=1) - wide["3+"]
    bad = int((three_plus_gap != 0).sum())
    if bad:
        issues.append(
            QualityIssue(
                source_id=country.source("ipc"),
                check_id="ipc.phase3plus_consistency",
                severity=Severity.WARNING,
                affected_rows=bad,
                detail="Phase 3+ population differs from the sum of phases 3, 4 and 5.",
            )
        )

    total = wide["all"]
    relative_gap = (wide[["1", "2", "3", "4", "5"]].sum(axis=1) - total).abs() / total
    over = int((relative_gap > IPC_PHASE_SUM_TOLERANCE).sum())
    if over:
        issues.append(
            QualityIssue(
                source_id=country.source("ipc"),
                check_id="ipc.phase_sum_rounding",
                severity=Severity.INFO,
                affected_rows=over,
                detail=(
                    f"Phases 1 to 5 differ from the area total by more than "
                    f"{IPC_PHASE_SUM_TOLERANCE:.0%} (max {relative_gap.max():.1%}); "
                    "published phase populations are rounded independently."
                ),
            )
        )
    return issues


def missing_admin_issues(table: pd.DataFrame, source_id: str) -> list[QualityIssue]:
    """Rows without an admin 1 P-code cannot be placed on a map or aggregated by area."""
    missing = int(table["admin1_pcode"].isna().sum())
    if not missing:
        return []
    return [
        QualityIssue(
            source_id=source_id,
            check_id="admin.missing_location",
            severity=Severity.INFO,
            affected_rows=missing,
            detail="Rows without an administrative location; usable nationally only.",
        )
    ]


def staleness_issue(
    source_id: str, latest: date, today: date, max_age_days: int
) -> list[QualityIssue]:
    """Flag a source whose latest observation is older than ``max_age_days``."""
    age = (today - latest).days
    if age <= max_age_days:
        return []
    return [
        QualityIssue(
            source_id=source_id,
            check_id="freshness.stale",
            severity=Severity.WARNING,
            affected_rows=0,
            detail=(
                f"Latest observation {latest.isoformat()} is {age} days old (limit {max_age_days})."
            ),
        )
    ]


def fewsnet_scope_issues(
    classification: pd.DataFrame, country: Country = ZIMBABWE
) -> list[QualityIssue]:
    """Rows outside livelihood zones: parks without a phase, and the national household row.

    Kept for completeness, but they must not be averaged with district classifications.
    """
    others = classification[classification["unit_type"] != "fsc_admin_lhz"]
    if others.empty:
        return []
    counts = others["unit_type"].value_counts().sort_index()
    breakdown = ", ".join(f"{unit} {n:,}" for unit, n in counts.items())
    return [
        QualityIssue(
            source_id=country.source("fewsnet_ipc"),
            check_id="fewsnet.non_zone_units",
            severity=Severity.INFO,
            affected_rows=len(others),
            detail=(
                f"Units that are not livelihood zones ({breakdown}); "
                "exclude them from district maps."
            ),
        )
    ]


def fewsnet_price_usd_issues(
    prices: pd.DataFrame, country: Country = ZIMBABWE
) -> list[QualityIssue]:
    """Collected prices that FEWS NET does not convert to USD per kg, litre or item.

    Usually local currency prices without an exchange rate, or units such as bundles and
    cups. They stay usable in their own currency and unit, but not in USD comparisons.
    """
    missing = prices[(prices["status"] == "Collected") & prices["usd_per_common_unit"].isna()]
    if missing.empty:
        return []
    counts = missing["currency"].value_counts().sort_index()
    breakdown = ", ".join(f"{currency} {n:,}" for currency, n in counts.items())
    return [
        QualityIssue(
            source_id=country.source("fewsnet_prices"),
            check_id="fewsnet.price_without_usd",
            severity=Severity.INFO,
            affected_rows=len(missing),
            detail=f"Collected prices without a USD price per common unit ({breakdown}).",
        )
    ]


def population_year_issue(
    population: pd.DataFrame, today: date, country: Country = ZIMBABWE
) -> list[QualityIssue]:
    """Population figures are projections for one reference year; say which, when it differs."""
    year = int(population["year"].max())
    if year == today.year:
        return []
    return [
        QualityIssue(
            source_id=country.source("cod_ps"),
            check_id="population.reference_year",
            severity=Severity.INFO,
            affected_rows=len(population),
            detail=(
                f"District populations are for {year}; per capita figures for {today.year} "
                "use them unadjusted."
            ),
        )
    ]


WORLD_BANK_MAX_LAG_YEARS = 3


def worldbank_lag_issues(
    worldbank: pd.DataFrame, today: date, country: Country = ZIMBABWE
) -> list[QualityIssue]:
    """Indicators whose latest value is more than a few years old."""
    latest = worldbank.groupby("indicator_id")["year"].max()
    old = latest[latest < today.year - WORLD_BANK_MAX_LAG_YEARS].sort_index()
    if old.empty:
        return []
    listing = ", ".join(f"{i} {y}" for i, y in old.items())
    return [
        QualityIssue(
            source_id=country.source("worldbank"),
            check_id="freshness.indicator_lag",
            severity=Severity.WARNING,
            affected_rows=len(old),
            detail=f"Latest values older than {WORLD_BANK_MAX_LAG_YEARS} years: {listing}.",
        )
    ]


ROUNDING_WINDOW = 12
ROUNDING_STEP = 1000


def faostat_rounding_issues(faostat: pd.DataFrame) -> list[QualityIssue]:
    """Monthly series whose recent values are all whole thousands: precision was lost.

    Since Jan 2025 the Zimbabwe food price index is published to 3 significant figures,
    so month to month changes below about 1% cannot be measured, and any inflation derived
    from it is unreliable at monthly resolution.
    """
    monthly = faostat[faostat["month"].notna() & faostat["value"].notna()]
    issues: list[QualityIssue] = []
    for (dataset_key, item), series in monthly.groupby(["dataset", "item"]):
        dataset = str(dataset_key)
        recent = series.sort_values(["year_start", "month"]).tail(ROUNDING_WINDOW)["value"]
        if (
            len(recent) == ROUNDING_WINDOW
            and (recent >= ROUNDING_STEP).all()
            and (recent % ROUNDING_STEP == 0).all()
        ):
            issues.append(
                QualityIssue(
                    source_id=FAOSTAT_SOURCE_BY_CODE.get(dataset, f"faostat_{dataset.lower()}"),
                    check_id="precision.rounded_series",
                    severity=Severity.WARNING,
                    affected_rows=len(recent),
                    detail=(
                        f"{item}: the last {ROUNDING_WINDOW} monthly values are whole "
                        f"multiples of {ROUNDING_STEP:,}; changes under about 1% are not "
                        "measurable and derived monthly inflation is unreliable."
                    ),
                )
            )
    return issues


POPULATION_TOLERANCE = 0.02


def population_cross_source_issue(
    population: pd.DataFrame, worldbank: pd.DataFrame, country: Country = ZIMBABWE
) -> list[QualityIssue]:
    """COD-PS and World Bank national population for the same year should agree."""
    year = int(population["year"].max())
    wb = worldbank[(worldbank["indicator_id"] == "SP.POP.TOTL") & (worldbank["year"] == year)]
    if wb.empty:
        return []
    cod_total = float(population["total"].sum())
    wb_total = float(wb["value"].iloc[0])
    gap = (cod_total - wb_total) / wb_total
    if abs(gap) <= POPULATION_TOLERANCE:
        return []
    return [
        QualityIssue(
            source_id=country.source("cod_ps"),
            check_id="population.cross_source",
            severity=Severity.WARNING,
            affected_rows=len(population),
            detail=(
                f"{year} population: COD-PS {cod_total:,.0f}, World Bank {wb_total:,.0f} "
                f"({gap:+.1%}). Per capita figures depend on the denominator; Maguta uses "
                "COD-PS and states it."
            ),
        )
    ]


def wfp_foreign_rows_issue(prices: pd.DataFrame, country: Country = ZIMBABWE) -> list[QualityIssue]:
    """WFP rows dropped because their currency is not the country's (another country's market)."""
    foreign: dict[str, int] = prices.attrs.get("foreign", {})
    if not foreign:
        return []
    markets = ", ".join(f"{m} ({n})" for m, n in sorted(foreign.items()))
    return [
        QualityIssue(
            source_id=country.source("wfp_prices"),
            check_id="wfp.foreign_rows",
            severity=Severity.WARNING,
            affected_rows=sum(foreign.values()),
            detail=f"Dropped rows priced in a currency {country.name} does not use: {markets}.",
        )
    ]


def rainfall_merged_issue(
    rainfall: pd.DataFrame, country: Country = ZIMBABWE
) -> list[QualityIssue]:
    """P-codes whose rainfall came as several geometries, merged weighted by pixel count."""
    merged: list[str] = rainfall.attrs.get("merged_pcodes", [])
    if not merged:
        return []
    return [
        QualityIssue(
            source_id=country.source("rainfall"),
            check_id="rainfall.merged_geometries",
            severity=Severity.INFO,
            affected_rows=len(merged),
            detail="Several geometries under one P-code, merged weighted by pixel count: "
            + ", ".join(merged)
            + ".",
        )
    ]


def fewsnet_coordinate_issue(
    prices: pd.DataFrame, country: Country = ZIMBABWE
) -> list[QualityIssue]:
    """FEWS NET markets published with coordinates outside the country (set to missing)."""
    bad: list[str] = prices.attrs.get("bad_coordinates", [])
    if not bad:
        return []
    return [
        QualityIssue(
            source_id=country.source("fewsnet_prices"),
            check_id="fewsnet.bad_coordinates",
            severity=Severity.WARNING,
            affected_rows=len(bad),
            detail="Coordinates outside "
            + country.name
            + " set to missing: "
            + ", ".join(bad)
            + ".",
        )
    ]


def faostat_censored_issue(faostat: pd.DataFrame) -> list[QualityIssue]:
    """Values published as "<0.1" (below FAO's reporting threshold), kept as missing."""
    counts = faostat.loc[faostat["censored"]].groupby("dataset").size()
    return [
        QualityIssue(
            source_id=FAOSTAT_SOURCE_BY_CODE.get(str(dataset), f"faostat_{str(dataset).lower()}"),
            check_id="faostat.censored",
            severity=Severity.INFO,
            affected_rows=int(n),
            detail="Values published as below a threshold (e.g. <0.1) are stored as missing.",
        )
        for dataset, n in counts.items()
    ]

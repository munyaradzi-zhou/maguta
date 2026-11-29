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

IPC_PHASE_SUM_TOLERANCE = 0.05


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


def ipc_phase_issues(ipc: pd.DataFrame) -> list[QualityIssue]:
    """Phase 3+ must equal phases 3, 4 and 5; phases 1 to 5 should be close to the total."""
    keys = ["analysis_month", "area", "validity"]
    wide = ipc.pivot_table(index=keys, columns="phase", values="population", aggfunc="sum")
    issues: list[QualityIssue] = []

    three_plus_gap = wide[["3", "4", "5"]].sum(axis=1) - wide["3+"]
    bad = int((three_plus_gap != 0).sum())
    if bad:
        issues.append(
            QualityIssue(
                source_id="ipc_zwe",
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
                source_id="ipc_zwe",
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


def fewsnet_scope_issues(classification: pd.DataFrame) -> list[QualityIssue]:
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
            source_id="fewsnet_ipc_zwe",
            check_id="fewsnet.non_zone_units",
            severity=Severity.INFO,
            affected_rows=len(others),
            detail=(
                f"Units that are not livelihood zones ({breakdown}); "
                "exclude them from district maps."
            ),
        )
    ]


def fewsnet_price_usd_issues(prices: pd.DataFrame) -> list[QualityIssue]:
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
            source_id="fewsnet_prices_zwe",
            check_id="fewsnet.price_without_usd",
            severity=Severity.INFO,
            affected_rows=len(missing),
            detail=f"Collected prices without a USD price per common unit ({breakdown}).",
        )
    ]


def population_year_issue(population: pd.DataFrame, today: date) -> list[QualityIssue]:
    """Population figures are projections for one reference year; say which, when it differs."""
    year = int(population["year"].max())
    if year == today.year:
        return []
    return [
        QualityIssue(
            source_id="cod_ps_zwe",
            check_id="population.reference_year",
            severity=Severity.INFO,
            affected_rows=len(population),
            detail=(
                f"District populations are for {year}; per capita figures for {today.year} "
                "use them unadjusted."
            ),
        )
    ]

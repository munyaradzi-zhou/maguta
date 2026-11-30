"""Pandera contracts for every staged table. A failing contract stops the build."""

from __future__ import annotations

import pandas as pd
import pandera.pandas as pa
from pandera.typing import Series

from maguta.core.result import PCODE_PATTERN
from maguta.country import COUNTRIES, region_bounds

# The box around every covered country (maguta.country), with a small margin.
_LAT, _LON = region_bounds()
LATITUDE_BOUNDS = {"min_value": _LAT[0], "max_value": _LAT[1]}
LONGITUDE_BOUNDS = {"min_value": _LON[0], "max_value": _LON[1]}

# FEWS NET ids start with the country code of a covered country
FNID_PATTERN = "^(?:" + "|".join(c.iso2 for c in COUNTRIES.values()) + ")"
CURRENCIES = ("USD", "ZWL", "ZWG", "MWK")
IPC_PHASES = ("1", "2", "3", "4", "5", "3+", "all")
IPC_VALIDITY = ("current", "first projection", "second projection")


class Admin1Schema(pa.DataFrameModel):
    pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN, unique=True)
    name: Series[str] = pa.Field(str_length={"min_value": 1})

    class Config:
        strict = True
        coerce = True


class Admin2Schema(pa.DataFrameModel):
    pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN, unique=True)
    name: Series[str] = pa.Field(str_length={"min_value": 1})
    admin1_pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN)

    class Config:
        strict = True
        coerce = True

    @pa.dataframe_check
    def nested_in_parent(cls, df: pd.DataFrame) -> pd.Series:
        """An admin 2 P-code starts with its admin 1 P-code."""
        return pd.Series(
            [c.startswith(p) for c, p in zip(df["pcode"], df["admin1_pcode"], strict=True)],
            index=df.index,
        )


class MarketsSchema(pa.DataFrameModel):
    market_id: Series[int] = pa.Field(ge=0, unique=True)
    market: Series[str]
    admin1_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    admin2_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    latitude: Series[float] = pa.Field(nullable=True, in_range=LATITUDE_BOUNDS)
    longitude: Series[float] = pa.Field(nullable=True, in_range=LONGITUDE_BOUNDS)

    class Config:
        strict = True
        coerce = True


class PricesSchema(pa.DataFrameModel):
    date: Series[pa.DateTime]
    market_id: Series[int] = pa.Field(ge=0)
    market: Series[str]
    admin1_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    admin2_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    category: Series[str]
    commodity: Series[str]
    commodity_id: Series[int] = pa.Field(ge=0)
    unit: Series[str]
    unit_std: Series[str] = pa.Field(nullable=True, isin=["kg", "l"])
    unit_qty: Series[float] = pa.Field(nullable=True, gt=0)
    pricetype: Series[str] = pa.Field(isin=["Retail", "Wholesale"])
    priceflag: Series[str] = pa.Field(isin=["actual", "aggregate", "forecast", "actual,aggregate"])
    currency: Series[str] = pa.Field(isin=list(CURRENCIES))
    price: Series[float] = pa.Field(gt=0)
    usd_price: Series[float] = pa.Field(gt=0)
    usd_per_std_unit: Series[float] = pa.Field(nullable=True, gt=0)

    class Config:
        strict = True
        coerce = True
        unique = (
            "date",
            "market_id",
            "commodity_id",
            "unit",
            "pricetype",
            "priceflag",
            "currency",
        )

    @pa.dataframe_check
    def standard_unit_complete(cls, df: pd.DataFrame) -> pd.Series:
        """unit_std, unit_qty and usd_per_std_unit are either all present or all missing."""
        present = df[["unit_std", "unit_qty", "usd_per_std_unit"]].notna()
        return present.all(axis=1) | (~present).all(axis=1)


class RainfallSchema(pa.DataFrameModel):
    date: Series[pa.DateTime]
    adm_level: Series[int] = pa.Field(isin=[1, 2])
    pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN)
    rfh: Series[float] = pa.Field(ge=0, description="Dekadal rainfall, mm")
    rfh_avg: Series[float] = pa.Field(ge=0, nullable=True, description="Long term mean, mm")
    r1h: Series[float] = pa.Field(ge=0, nullable=True, description="1 month rolling, mm")
    r1h_avg: Series[float] = pa.Field(ge=0, nullable=True)
    r3h: Series[float] = pa.Field(ge=0, nullable=True, description="3 month rolling, mm")
    r3h_avg: Series[float] = pa.Field(ge=0, nullable=True)
    rfq: Series[float] = pa.Field(ge=0, nullable=True, description="Anomaly, % of mean")
    r1q: Series[float] = pa.Field(ge=0, nullable=True)
    r3q: Series[float] = pa.Field(ge=0, nullable=True)
    version: Series[str] = pa.Field(isin=["final", "prelim"])

    class Config:
        strict = True
        coerce = True
        unique = ("date", "adm_level", "pcode")

    @pa.check("date")
    def dekad_start(cls, date: pd.Series) -> pd.Series:
        """Dekads start on the 1st, 11th and 21st."""
        is_dekad_start: pd.Series = date.dt.day.isin([1, 11, 21])
        return is_dekad_start


class IpcSchema(pa.DataFrameModel):
    analysis_month: Series[pa.DateTime]
    admin1_pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN)
    admin2_pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN)
    area: Series[str]
    validity: Series[str] = pa.Field(isin=list(IPC_VALIDITY))
    period_start: Series[pa.DateTime]
    period_end: Series[pa.DateTime]
    phase: Series[str] = pa.Field(isin=list(IPC_PHASES))
    population: Series[int] = pa.Field(ge=0)
    share: Series[float] = pa.Field(in_range={"min_value": 0.0, "max_value": 1.0})

    class Config:
        strict = True
        coerce = True
        unique = ("analysis_month", "area", "validity", "phase")

    @pa.dataframe_check
    def period_ordered(cls, df: pd.DataFrame) -> pd.Series:
        return df["period_end"] >= df["period_start"]


FEWS_NET_SCENARIOS = ("CS", "ML1", "ML2", "ML")
FEWS_NET_UNIT_TYPES = ("fsc_admin_lhz", "national_park", "admin0")
FEWS_NET_SCALES = ("IPC 3.0", "IPC 3.1", "IPC Highest Household")
FEWS_NET_STATUSES = ("Collected", "Not Available", "Not Projected")


class FewsNetIpcSchema(pa.DataFrameModel):
    """FEWS NET area classification: one phase per unit, scenario and report."""

    reporting_month: Series[pa.DateTime]
    scenario: Series[str] = pa.Field(isin=list(FEWS_NET_SCENARIOS))
    projection_start: Series[pa.DateTime]
    projection_end: Series[pa.DateTime]
    fnid: Series[str] = pa.Field(str_matches=FNID_PATTERN)
    unit_type: Series[str] = pa.Field(isin=list(FEWS_NET_UNIT_TYPES))
    zone: Series[str] = pa.Field(str_length={"min_value": 1})
    admin1_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    admin2_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    classification_scale: Series[str] = pa.Field(isin=list(FEWS_NET_SCALES))
    phase: Series[pd.Int64Dtype] = pa.Field(
        nullable=True, in_range={"min_value": 1, "max_value": 5}
    )
    status: Series[str] = pa.Field(isin=list(FEWS_NET_STATUSES))
    source_document: Series[str]

    class Config:
        strict = True
        coerce = True
        unique = (
            "fnid",
            "scenario",
            "reporting_month",
            "projection_start",
            "projection_end",
            "classification_scale",
        )

    @pa.dataframe_check
    def reporting_month_starts(cls, df: pd.DataFrame) -> pd.Series:
        return pd.Series(df["reporting_month"].dt.day == 1)

    @pa.dataframe_check
    def projection_ordered(cls, df: pd.DataFrame) -> pd.Series:
        return df["projection_end"] >= df["projection_start"]

    @pa.dataframe_check
    def phase_iff_collected(cls, df: pd.DataFrame) -> pd.Series:
        """A phase is published exactly when the status says it was collected."""
        return df["phase"].notna() == (df["status"] == "Collected")

    @pa.dataframe_check
    def zones_located(cls, df: pd.DataFrame) -> pd.Series:
        """Livelihood zones always sit in a district; parks and national rows never do."""
        return df["admin2_pcode"].notna() == (df["unit_type"] == "fsc_admin_lhz")


FEWS_NET_CURRENCIES = ("USD", "ZAR", "ZWL", "ZWL_cash", "ZWG_cash", "MWK")
FEWS_NET_PRICE_STATUSES = ("Collected", "Not Available", "Not Collected", "Missing Historic Data")


class FewsNetPricesSchema(pa.DataFrameModel):
    """FEWS NET raw retail prices: one row per data series and period."""

    id: Series[int] = pa.Field(unique=True)
    dataseries: Series[int]
    period_date: Series[pa.DateTime]
    start_date: Series[pa.DateTime]
    fnid: Series[str] = pa.Field(str_matches=FNID_PATTERN)
    market: Series[str]
    admin1_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    admin2_pcode: Series[str] = pa.Field(nullable=True, str_matches=PCODE_PATTERN)
    latitude: Series[float] = pa.Field(nullable=True, in_range=LATITUDE_BOUNDS)
    longitude: Series[float] = pa.Field(nullable=True, in_range=LONGITUDE_BOUNDS)
    cpcv2: Series[str]
    product: Series[str]
    product_source: Series[str] = pa.Field(isin=["Local", "Import"])
    price_type: Series[str] = pa.Field(isin=["Retail", "Wholesale"])
    unit: Series[str]
    unit_type: Series[str] = pa.Field(isin=["Weight", "Volume", "Item"])
    currency: Series[str] = pa.Field(isin=list(FEWS_NET_CURRENCIES))
    status: Series[str] = pa.Field(isin=list(FEWS_NET_PRICE_STATUSES))
    value: Series[float] = pa.Field(nullable=True, gt=0)
    common_unit: Series[str] = pa.Field(isin=["kg", "L", "ea"])
    exchange_rate: Series[float] = pa.Field(nullable=True, gt=0)
    price_per_common_unit: Series[float] = pa.Field(nullable=True, gt=0)
    usd_per_common_unit: Series[float] = pa.Field(nullable=True, gt=0)
    collection_schedule: Series[str] = pa.Field(isin=["Weekly", "Monthly"])
    source_document: Series[str]

    class Config:
        strict = True
        coerce = True
        unique = ("dataseries", "period_date")

    @pa.dataframe_check
    def period_after_start(cls, df: pd.DataFrame) -> pd.Series:
        return df["period_date"] >= df["start_date"]

    @pa.dataframe_check
    def value_iff_collected(cls, df: pd.DataFrame) -> pd.Series:
        """A price is published exactly when the status says it was collected."""
        return df["value"].notna() == (df["status"] == "Collected")

    @pa.dataframe_check
    def usd_only_with_value(cls, df: pd.DataFrame) -> pd.Series:
        return df["usd_per_common_unit"].isna() | df["value"].notna()


class PopulationSchema(pa.DataFrameModel):
    """COD-PS district population: one row per district and reference year."""

    admin2_pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN, unique=True)
    admin1_pcode: Series[str] = pa.Field(str_matches=PCODE_PATTERN)
    year: Series[int] = pa.Field(ge=2000)
    female: Series[int] = pa.Field(ge=0)
    male: Series[int] = pa.Field(ge=0)
    total: Series[int] = pa.Field(gt=0)
    under5: Series[int] = pa.Field(ge=0)

    class Config:
        strict = True
        coerce = True

    @pa.dataframe_check
    def total_is_female_plus_male(cls, df: pd.DataFrame) -> pd.Series:
        return df["total"] == df["female"] + df["male"]

    @pa.dataframe_check
    def under5_within_total(cls, df: pd.DataFrame) -> pd.Series:
        return df["under5"] <= df["total"]

    @pa.dataframe_check
    def nested_in_parent(cls, df: pd.DataFrame) -> pd.Series:
        return pd.Series(
            [c.startswith(p) for c, p in zip(df["admin2_pcode"], df["admin1_pcode"], strict=True)],
            index=df.index,
        )


FEWS_NET_POPULATION_SCENARIOS = ("CS", "ML", "PN")


class FewsNetPopulationSchema(pa.DataFrameModel):
    """FEWS NET national population in IPC Phase 3+, as a range."""

    reporting_month: Series[pa.DateTime]
    scenario: Series[str] = pa.Field(isin=list(FEWS_NET_POPULATION_SCENARIOS))
    projection_start: Series[pa.DateTime]
    projection_end: Series[pa.DateTime]
    phase: Series[str] = pa.Field(isin=["3+"])
    population_low: Series[float] = pa.Field(nullable=True, ge=0)
    population_high: Series[float] = pa.Field(nullable=True, gt=0)
    status: Series[str] = pa.Field(isin=["Collected", "Not Projected"])
    source_document: Series[str]

    class Config:
        strict = True
        coerce = True
        unique = ("scenario", "reporting_month", "projection_start", "projection_end")

    @pa.dataframe_check
    def reporting_month_starts(cls, df: pd.DataFrame) -> pd.Series:
        return pd.Series(df["reporting_month"].dt.day == 1)

    @pa.dataframe_check
    def projection_ordered(cls, df: pd.DataFrame) -> pd.Series:
        return df["projection_end"] >= df["projection_start"]

    @pa.dataframe_check
    def range_iff_collected(cls, df: pd.DataFrame) -> pd.Series:
        """Both bounds are present exactly when the estimate was collected."""
        both = df["population_low"].notna() & df["population_high"].notna()
        return both == (df["status"] == "Collected")

    @pa.dataframe_check
    def range_ordered(cls, df: pd.DataFrame) -> pd.Series:
        return df["population_low"].isna() | (df["population_high"] >= df["population_low"])


class WorldBankSchema(pa.DataFrameModel):
    """World Bank indicators: one value per indicator and year."""

    indicator_id: Series[str]
    indicator_name: Series[str]
    year: Series[int] = pa.Field(ge=1960)
    value: Series[float]
    obs_status: Series[str] = pa.Field(nullable=True)

    class Config:
        strict = True
        coerce = True
        unique = ("indicator_id", "year")

    @pa.check("value")
    def finite(cls, value: pd.Series) -> pd.Series:
        return pd.Series(value.abs() != float("inf"))


FAOSTAT_MISSING_FLAGS = ("L", "M", "O", "Q")


class FaostatSchema(pa.DataFrameModel):
    """FAOSTAT observations for Zimbabwe, in long format across datasets."""

    dataset: Series[str] = pa.Field(isin=["CP", "FS", "QCL"])
    item_code: Series[str]
    item: Series[str]
    element_code: Series[int]
    element: Series[str]
    year_start: Series[int] = pa.Field(ge=1960)
    year_end: Series[int] = pa.Field(ge=1960)
    month: Series[pd.Int64Dtype] = pa.Field(
        nullable=True, in_range={"min_value": 1, "max_value": 12}
    )
    unit: Series[str] = pa.Field(nullable=True)
    value: Series[float] = pa.Field(nullable=True)
    flag: Series[str]
    note: Series[str] = pa.Field(nullable=True)
    censored: Series[bool]  # published as below a threshold, e.g. "<0.1"

    class Config:
        strict = True
        coerce = True
        unique = ("dataset", "item_code", "element_code", "year_start", "year_end", "month")

    @pa.dataframe_check
    def years_ordered(cls, df: pd.DataFrame) -> pd.Series:
        return df["year_end"] >= df["year_start"]

    @pa.dataframe_check
    def value_missing_only_when_flagged(cls, df: pd.DataFrame) -> pd.Series:
        """An empty value must carry a missing value flag, or be censored ("<0.1")."""
        return df["value"].notna() | df["flag"].isin(list(FAOSTAT_MISSING_FLAGS)) | df["censored"]

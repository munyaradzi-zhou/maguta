"""One parser per source: raw snapshot file in, validated staged DataFrame out."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd

from maguta.country import ZIMBABWE, Country
from maguta.staging.gazetteer import Gazetteer
from maguta.staging.schemas import (
    Admin1Schema,
    Admin2Schema,
    FaostatSchema,
    FewsNetIpcSchema,
    FewsNetPopulationSchema,
    FewsNetPricesSchema,
    IpcSchema,
    MarketsSchema,
    PopulationSchema,
    PricesSchema,
    RainfallSchema,
    WorldBankSchema,
)
from maguta.staging.units import parse_unit

# First FEWS NET reporting month kept: IPC 3.x and today's district boundaries throughout.
# The API's start_date filters on projection end, so December 2018 projections reaching into
# 2019 are returned too; they are on IPC 2.0 and are dropped here, by reporting month.
FEWS_NET_FIRST_REPORT = pd.Timestamp(2019, 1, 1)


def parse_cod_admin(path: Path, country: Country = ZIMBABWE) -> tuple[pd.DataFrame, pd.DataFrame]:
    """OCHA COD-AB workbook → (admin1, admin2) tables; sheets are named <iso3>_admin<n>."""
    prefix = country.iso3.lower()
    raw1 = pd.read_excel(path, sheet_name=f"{prefix}_admin1")
    raw2 = pd.read_excel(path, sheet_name=f"{prefix}_admin2")
    admin1 = raw1.rename(columns={"adm1_pcode": "pcode", "adm1_name": "name"})[["pcode", "name"]]
    admin2 = raw2.rename(
        columns={"adm2_pcode": "pcode", "adm2_name": "name", "adm1_pcode": "admin1_pcode"}
    )[["pcode", "name", "admin1_pcode"]]
    return Admin1Schema.validate(admin1), Admin2Schema.validate(admin2)


def parse_wfp_markets(path: Path, gazetteer: Gazetteer) -> pd.DataFrame:
    """WFP markets CSV → markets table with P-codes."""
    raw = pd.read_csv(path)
    admin1, admin2 = gazetteer.resolve(raw["admin1"], raw["admin2"])
    staged = pd.DataFrame(
        {
            "market_id": raw["market_id"],
            "market": raw["market"],
            "admin1_pcode": admin1,
            "admin2_pcode": admin2,
            "latitude": raw["latitude"],
            "longitude": raw["longitude"],
        }
    )
    return MarketsSchema.validate(staged)


def parse_wfp_prices(path: Path, gazetteer: Gazetteer, country: Country = ZIMBABWE) -> pd.DataFrame:
    """WFP food prices CSV → prices table with P-codes and standard unit prices.

    The original currency and unit are kept. ``usd_per_std_unit`` is the USD price per kg
    or per litre, present only when the unit is a convertible mass or volume. Rows priced
    in a currency the country does not use are not its prices (Malawi's file carries a
    Somali market priced in shillings) and are dropped; ``attrs["foreign"]`` counts them
    per market for the quality report.
    """
    raw = pd.read_csv(path)
    foreign = ~raw["currency"].isin(country.currencies)
    dropped = raw.loc[foreign].groupby("market").size().to_dict()
    raw = raw.loc[~foreign].reset_index(drop=True)
    admin1, admin2 = gazetteer.resolve(raw["admin1"], raw["admin2"])
    units = [parse_unit(u) for u in raw["unit"]]
    unit_std = pd.Series([u.unit if u else None for u in units], index=raw.index, dtype="object")
    unit_qty = pd.Series(
        [u.quantity if u else None for u in units], index=raw.index, dtype="float64"
    )
    staged = pd.DataFrame(
        {
            "date": pd.to_datetime(raw["date"], format="%Y-%m-%d"),
            "market_id": raw["market_id"],
            "market": raw["market"],
            "admin1_pcode": admin1,
            "admin2_pcode": admin2,
            "category": raw["category"],
            "commodity": raw["commodity"],
            "commodity_id": raw["commodity_id"],
            "unit": raw["unit"],
            "unit_std": unit_std,
            "unit_qty": unit_qty,
            "pricetype": raw["pricetype"],
            "priceflag": raw["priceflag"],
            "currency": raw["currency"],
            "price": raw["price"],
            "usd_price": raw["usdprice"],
            "usd_per_std_unit": raw["usdprice"] / unit_qty,
        }
    )
    staged = PricesSchema.validate(staged)
    staged.attrs["foreign"] = dropped
    return staged


RAINFALL_VALUES = ("rfh", "rfh_avg", "r1h", "r1h_avg", "r3h", "r3h_avg", "rfq", "r1q", "r3q")


def parse_rainfall(path: Path) -> pd.DataFrame:
    """CHIRPS subnational rainfall CSV → rainfall table (admin 1 and admin 2 rows).

    Some files hold more than one geometry under one P-code (Malawi: a 7 pixel piece next
    to the 896 pixel region, an island beside its district). Those rows are merged into
    one per date and P-code, each value weighted by its geometry's pixel count; how many
    P-codes were merged is kept in ``attrs["merged_pcodes"]`` for the quality report.
    """
    raw = pd.read_csv(path)
    raw["date"] = pd.to_datetime(raw["date"], format="%Y-%m-%d")
    keys = ["date", "adm_level", "PCODE"]
    shared = raw.groupby(["adm_level", "PCODE"])["adm_id"].nunique()
    merged = sorted(shared[shared > 1].index.get_level_values("PCODE"))
    if merged:
        weight = raw["n_pixels"].fillna(0)
        values = [c for c in RAINFALL_VALUES if c in raw]
        weighted = raw[keys].copy()
        for c in values:
            weighted[c] = raw[c] * weight
            weighted[f"{c}_w"] = weight.where(raw[c].notna(), 0)
        sums = weighted.groupby(keys, as_index=False).sum(min_count=1)
        for c in values:
            sums[c] = sums[c] / sums.pop(f"{c}_w").replace(0, float("nan"))
        version = raw.groupby(keys)["version"].agg(
            lambda v: "final" if (v == "final").all() else v.iloc[0]
        )
        raw = sums.merge(version.reset_index(), on=keys)
    staged = raw.drop(columns=["adm_id", "n_pixels"], errors="ignore").rename(
        columns={"PCODE": "pcode"}
    )
    staged = RainfallSchema.validate(staged)
    staged.attrs["merged_pcodes"] = merged
    return staged


def parse_ipc(path: Path, gazetteer: Gazetteer) -> pd.DataFrame:
    """IPC area level long CSV → IPC table with P-codes."""
    raw = pd.read_csv(path, dtype={"Phase": "str"})
    admin1, admin2 = gazetteer.resolve(raw["Level 1"], raw["Area"])
    staged = pd.DataFrame(
        {
            "analysis_month": pd.to_datetime(raw["Date of analysis"], format="%b %Y"),
            "admin1_pcode": admin1,
            "admin2_pcode": admin2,
            "area": raw["Area"],
            "validity": raw["Validity period"],
            "period_start": pd.to_datetime(raw["From"], format="%Y-%m-%d"),
            "period_end": pd.to_datetime(raw["To"], format="%Y-%m-%d"),
            "phase": raw["Phase"],
            "population": raw["Number"],
            "share": raw["Percentage"],
        }
    )
    return IpcSchema.validate(staged)


def parse_fewsnet_ipc(
    path: Path, gazetteer: Gazetteer, country: Country = ZIMBABWE
) -> pd.DataFrame:
    """FEWS NET ``ipcphase`` CSV export → classification table with P-codes.

    Livelihood zone units are named "<zone>, <district>, <province>, <country>" (zone names
    may contain commas, so the name is split from the right). Parks and the national row are
    kept, without a district. Reports before ``FEWS_NET_FIRST_REPORT`` are dropped. Pass a
    gazetteer built with ``FEWS_NET_ADMIN2``.
    """
    raw = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    reported = pd.to_datetime(raw["reporting_date"], format="%Y-%m-%d")
    raw = raw[reported >= FEWS_NET_FIRST_REPORT].reset_index(drop=True)
    zones = raw["unit_type"] == "fsc_admin_lhz"
    parts = raw["geographic_unit_full_name"].where(zones).str.rsplit(", ", n=3, expand=True)
    parts = parts.reindex(columns=range(4))
    off_country = zones & (parts[3] != country.name)
    if off_country.any():
        names = sorted(raw.loc[off_country, "geographic_unit_full_name"].unique())
        msg = f"unexpected FEWS NET unit names: {names[:5]}"
        raise ValueError(msg)
    admin1, admin2 = gazetteer.resolve(parts[2], parts[1])
    staged = pd.DataFrame(
        {
            "reporting_month": pd.to_datetime(raw["reporting_date"], format="%Y-%m-%d"),
            "scenario": raw["scenario"],
            "projection_start": pd.to_datetime(raw["projection_start"], format="%Y-%m-%d"),
            "projection_end": pd.to_datetime(raw["projection_end"], format="%Y-%m-%d"),
            "fnid": raw["fnid"],
            "unit_type": raw["unit_type"],
            "zone": parts[0].fillna(raw["geographic_unit_name"]),
            "admin1_pcode": admin1,
            "admin2_pcode": admin2,
            "classification_scale": raw["classification_scale"],
            "phase": raw["value"].astype("Int64"),
            "status": raw["status"],
            "source_document": raw["source_document"],
        }
    )
    return FewsNetIpcSchema.validate(staged)


def parse_fewsnet_prices(
    path: Path, gazetteer: Gazetteer, country: Country = ZIMBABWE
) -> pd.DataFrame:
    """FEWS NET ``marketpricefacts`` export (raw schedule) → prices table with P-codes.

    Keeps the original currency, unit and price. ``usd_per_common_unit`` is FEWS NET's own
    conversion to USD per kg, litre or item, present only where it holds an exchange rate.
    Pass a gazetteer built with ``FEWS_NET_ADMIN2``. Coordinates outside the country's
    box are publishing errors (Malawi: Mbaluku at latitude 60, Mzimba at 12) and become
    missing; the prices are kept, and ``attrs["bad_coordinates"]`` names the markets.
    """
    raw = pd.read_csv(path, encoding="utf-8-sig", low_memory=False)
    (lat_lo, lat_hi), (lon_lo, lon_hi) = country.latitude, country.longitude
    outside = raw["latitude"].notna() & ~(
        raw["latitude"].between(lat_lo, lat_hi) & raw["longitude"].between(lon_lo, lon_hi)
    )
    bad = sorted(raw.loc[outside, "market"].dropna().unique())
    raw.loc[outside, ["latitude", "longitude"]] = float("nan")
    if not (raw["common_currency"] == "USD").all():
        msg = "FEWS NET common currency is no longer USD; review usd_per_common_unit"
        raise ValueError(msg)
    admin1, admin2 = gazetteer.resolve(raw["admin_1"], raw["admin_2"])
    staged = pd.DataFrame(
        {
            "id": raw["id"],
            "dataseries": raw["dataseries"],
            "period_date": pd.to_datetime(raw["period_date"], format="%Y-%m-%d"),
            "start_date": pd.to_datetime(raw["start_date"], format="%Y-%m-%d"),
            "fnid": raw["fnid"],
            "market": raw["market"],
            "admin1_pcode": admin1,
            "admin2_pcode": admin2,
            "latitude": raw["latitude"],
            "longitude": raw["longitude"],
            "cpcv2": raw["cpcv2"],
            "product": raw["product"],
            "product_source": raw["product_source"],
            "price_type": raw["price_type"],
            "unit": raw["unit"],
            "unit_type": raw["unit_type"],
            "currency": raw["currency"],
            "status": raw["status"],
            "value": raw["value"],
            "common_unit": raw["common_unit"],
            "exchange_rate": raw["exchange_rate"],
            "price_per_common_unit": raw["common_unit_price"],
            "usd_per_common_unit": raw["common_currency_price"],
            "collection_schedule": raw["collection_schedule"],
            "source_document": raw["source_document"],
        }
    )
    staged = FewsNetPricesSchema.validate(staged)
    staged.attrs["bad_coordinates"] = bad
    return staged


class CoverageError(ValueError):
    """A table that must cover every district does not."""


def parse_cod_population(path: Path, admin2: pd.DataFrame) -> pd.DataFrame:
    """COD-PS district CSV → population table; must cover exactly the COD-AB districts.

    Population is a denominator for per capita figures and population weighted means, so a
    missing or extra district would bias every aggregate: both stop the build.
    """
    raw = pd.read_csv(path, encoding="utf-8-sig")  # the file starts with a byte order mark
    staged = pd.DataFrame(
        {
            "admin2_pcode": raw["ADM2_PCODE"],
            "admin1_pcode": raw["ADM1_PCODE"],
            "year": raw["year"],
            "female": raw["F_TL"],
            "male": raw["M_TL"],
            "total": raw["T_TL"],
            "under5": raw["T_00_04"],
        }
    )
    population = PopulationSchema.validate(staged)
    expected, found = set(admin2["pcode"]), set(population["admin2_pcode"])
    if expected != found:
        msg = (
            f"population covers {len(found)} districts, COD-AB has {len(expected)}; "
            f"missing {sorted(expected - found)[:5]}, unknown {sorted(found - expected)[:5]}"
        )
        raise CoverageError(msg)
    return population


def parse_fewsnet_population(path: Path, country: Country = ZIMBABWE) -> pd.DataFrame:
    """FEWS NET ``ipcpopulationsize`` export → national Phase 3+ population ranges.

    Only the low and high bounds are kept: the API's ``value`` equals the lower bound and
    would understate need if read as a point estimate. A bound published for an estimate
    that was not projected (status "Not Projected") is discarded.
    """
    raw = pd.read_csv(path, encoding="utf-8-sig")
    if not (raw["fnid"] == country.iso2).all():
        msg = "FEWS NET population estimates are no longer national only; review the parser"
        raise ValueError(msg)
    collected = raw["status"] == "Collected"
    staged = pd.DataFrame(
        {
            "reporting_month": pd.to_datetime(raw["reporting_date"], format="%Y-%m-%d"),
            "scenario": raw["scenario"],
            "projection_start": pd.to_datetime(raw["projection_start"], format="%Y-%m-%d"),
            "projection_end": pd.to_datetime(raw["projection_end"], format="%Y-%m-%d"),
            "phase": raw["phase"].astype(str),
            "population_low": raw["low_value"].where(collected),
            "population_high": raw["high_value"].where(collected),
            "status": raw["status"],
            "source_document": raw["source_document"],
        }
    )
    return FewsNetPopulationSchema.validate(staged)


def parse_worldbank(path: Path) -> pd.DataFrame:
    """World Bank JSON snapshot → long table; years without a value are left out."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = [
        {
            "indicator_id": row["indicator"]["id"],
            "indicator_name": row["indicator"]["value"],
            "year": int(row["date"]),
            "value": row["value"],
            "obs_status": row["obs_status"] or None,
        }
        for rows in payload["indicators"].values()
        for row in rows
        if row["value"] is not None
    ]
    return WorldBankSchema.validate(
        pd.DataFrame(rows, columns=list(WorldBankSchema.to_schema().columns))
    )


_CHUNK_ROWS = 500_000


def parse_faostat(path: Path, dataset: str, country: Country = ZIMBABWE) -> pd.DataFrame:
    """FAOSTAT bulk zip → the country's rows in long format.

    Years such as "2022-2024" (3 year averages) become ``year_start`` and ``year_end``;
    month codes 7001 to 7012 become months 1 to 12. Flags must be ones the zip itself
    defines. The file is read in chunks because the production zip expands to several
    hundred megabytes.
    """
    with zipfile.ZipFile(path) as archive:
        flags_file = next(n for n in archive.namelist() if n.endswith("_Flags.csv"))
        known_flags = set(pd.read_csv(archive.open(flags_file), encoding="latin-1")["Flag"])
        member = next(n for n in archive.namelist() if n.endswith("_All_Data_(Normalized).csv"))
        chunks = pd.read_csv(
            archive.open(member), encoding="latin-1", dtype=str, chunksize=_CHUNK_ROWS
        )
        raw = pd.concat(c[c["Area Code"] == country.fao_area] for c in chunks)
    if raw.empty:
        msg = f"no {country.name} rows (FAO area {country.fao_area}) in FAOSTAT {dataset}"
        raise ValueError(msg)
    unknown = set(raw["Flag"].dropna()) - known_flags
    if unknown:
        msg = f"FAOSTAT {dataset} uses flags it does not define: {sorted(unknown)}"
        raise ValueError(msg)
    years = raw["Year"].str.split("-")
    months = (
        pd.to_numeric(raw["Months Code"]) - 7000
        if "Months Code" in raw
        else pd.Series(pd.NA, index=raw.index)
    )
    censored = raw["Value"].astype(str).str.startswith("<")
    staged = pd.DataFrame(
        {
            "dataset": dataset,
            "item_code": raw["Item Code"],
            "item": raw["Item"],
            "element_code": raw["Element Code"],
            "element": raw["Element"],
            "year_start": years.str[0],
            "year_end": years.str[-1],
            "month": months.astype("Int64"),
            "unit": raw["Unit"],
            # "<0.1" (below the reporting threshold) is censored: missing, not a number
            "value": pd.to_numeric(raw["Value"].where(~censored)),
            "flag": raw["Flag"].fillna(""),
            "note": raw["Note"],
            "censored": censored,
        }
    ).reset_index(drop=True)
    return FaostatSchema.validate(staged)

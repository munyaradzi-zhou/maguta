"""Small source files shaped exactly like the real snapshots (headers copied verbatim).

Values are synthetic but realistic, so parsers are tested against true formats without
committing or downloading the real data.
"""

import csv
import io
import json
import zipfile
from pathlib import Path

import pandas as pd

from maguta.core.snapshot import SnapshotStore
from maguta.ingest.sources import FEWS_NET_PRICE_FIELDS

ADMIN1 = pd.DataFrame(
    {
        "adm1_name": ["Harare", "Mashonaland Central", "Midlands"],
        "adm1_pcode": ["ZW19", "ZW11", "ZW18"],
    }
)
ADMIN2 = pd.DataFrame(
    {
        "adm2_name": ["Harare", "Centenary/ Muzarabani", "Gweru", "Gweru Urban"],
        "adm2_pcode": ["ZW1901", "ZW1101", "ZW1802", "ZW1803"],
        "adm1_name": ["Harare", "Mashonaland Central", "Midlands", "Midlands"],
        "adm1_pcode": ["ZW19", "ZW11", "ZW18", "ZW18"],
    }
)

MARKETS_CSV = """market_id,market,countryiso3,admin1,admin2,latitude,longitude
708,Mbare,ZWE,Harare,Harare,-17.86,31.04
710,Murombedzi,ZWE,,,,
801,Muzarabani,ZWE,Mashonaland Central,Centenary,-16.4,31.0
"""

PRICES_CSV = """date,admin1,admin2,market,market_id,latitude,longitude,category,commodity,commodity_id,unit,priceflag,pricetype,currency,price,usdprice
2026-03-15,Harare,Harare,Mbare,708,-17.86,31.04,cereals and tubers,Maize,51,KG,actual,Retail,USD,0.42,0.42
2026-03-15,Harare,Harare,Mbare,708,-17.86,31.04,non-food,Toothpaste,300,100 ML,actual,Retail,ZWL,2500,1.20
2026-03-15,Harare,Harare,Mbare,708,-17.86,31.04,miscellaneous food,Salt,97,250 G,aggregate,Retail,USD,0.30,0.30
2026-03-15,,,Murombedzi,710,,,cereals and tubers,Maize meal,52,Unit,actual,Retail,USD,1.00,1.00
"""

RAINFALL_CSV = """date,adm_level,adm_id,PCODE,n_pixels,rfh,rfh_avg,r1h,r1h_avg,r3h,r3h_avg,rfq,r1q,r3q,version
2026-10-21,2,1,ZW1901,4.0,12.5,10.0,30.0,28.0,,,125.0,107.1,,final
2026-11-01,2,1,ZW1901,4.0,0.0,15.0,20.0,40.0,,,0.0,50.0,,prelim
"""

IPC_CSV = """Date of analysis,Country,Total country population,Level 1,Area,Validity period,From,To,Phase,Number,Percentage
Oct 2020,ZWE,15557469,Midlands,Gweru,current,2020-10-01,2020-12-31,all,1000,1.0
Oct 2020,ZWE,15557469,Midlands,Gweru,current,2020-10-01,2020-12-31,1,400,0.4
Oct 2020,ZWE,15557469,Midlands,Gweru,current,2020-10-01,2020-12-31,2,300,0.3
Oct 2020,ZWE,15557469,Midlands,Gweru,current,2020-10-01,2020-12-31,3,200,0.2
Oct 2020,ZWE,15557469,Midlands,Gweru,current,2020-10-01,2020-12-31,4,100,0.1
Oct 2020,ZWE,15557469,Midlands,Gweru,current,2020-10-01,2020-12-31,5,0,0.0
Oct 2020,ZWE,15557469,Midlands,Gweru,current,2020-10-01,2020-12-31,3+,300,0.3
Oct 2020,ZWE,15557469,Mashonaland Central,Muzarabani,current,2020-10-01,2020-12-31,all,1000,1.0
Oct 2020,ZWE,15557469,Mashonaland Central,Muzarabani,current,2020-10-01,2020-12-31,1,600,0.6
Oct 2020,ZWE,15557469,Mashonaland Central,Muzarabani,current,2020-10-01,2020-12-31,2,300,0.3
Oct 2020,ZWE,15557469,Mashonaland Central,Muzarabani,current,2020-10-01,2020-12-31,3,100,0.1
Oct 2020,ZWE,15557469,Mashonaland Central,Muzarabani,current,2020-10-01,2020-12-31,4,0,0.0
Oct 2020,ZWE,15557469,Mashonaland Central,Muzarabani,current,2020-10-01,2020-12-31,5,0,0.0
Oct 2020,ZWE,15557469,Mashonaland Central,Muzarabani,current,2020-10-01,2020-12-31,3+,100,0.1
"""

# FEWS NET ipcphase CSV export: header copied verbatim (42 columns, UTF-8 with BOM).
FEWSNET_IPC_HEADER_LINE = "source_organization,source_document,country,country_code,geographic_group,fewsnet_region,geographic_unit_full_name,geographic_unit_name,unit_type,fnid,classification_scale,scenario_name,preference_rating,is_allowing_for_assistance,projection_start,projection_end,status,value,pct_phase3,pct_phase4,pct_phase5,description,id,datacollectionperiod,datacollection,scenario,geographic_unit,datasourceorganization,datasourcedocument,document_type,dataseries,dataseries_name,specialization_type,dataseries_specialization_type,data_usage_policy,created,modified,status_changed,collection_status,collection_status_changed,collection_schedule,reporting_date"
FEWSNET_IPC_HEADER = FEWSNET_IPC_HEADER_LINE.split(",")


def fewsnet_row(
    full_name: str,
    unit_type: str,
    fnid: str,
    scenario: str,
    start: str,
    end: str,
    value: str,
    reported: str,
    scale: str = "IPC 3.1",
    status: str = "Collected",
) -> dict[str, str]:
    return {
        "source_organization": "FEWS NET",
        "source_document": "Food Security Outlook, Zimbabwe",
        "country": "Zimbabwe",
        "country_code": "ZW",
        "geographic_unit_full_name": full_name,
        "geographic_unit_name": full_name.split(", ", maxsplit=1)[0],
        "unit_type": unit_type,
        "fnid": fnid,
        "classification_scale": scale,
        "projection_start": start,
        "projection_end": end,
        "status": status,
        "value": value,
        "scenario": scenario,
        "document_type": "Acute Food Insecurity Classification",
        "data_usage_policy": "Public",
        "collection_status": "Published",
        "reporting_date": reported,
    }


FEWSNET_ROWS = [
    fewsnet_row(
        "Midlands Commercial Farming, Gweru Rural, Midlands, Zimbabwe",
        "fsc_admin_lhz",
        "ZW2021C3180101",
        "CS",
        "2026-10-01",
        "2026-10-31",
        "2.0",
        "2026-10-01",
    ),
    fewsnet_row(
        "Lusulu, Lupane and Southern Gokwe Mixed Agriculture, Gweru Rural, Midlands, Zimbabwe",
        "fsc_admin_lhz",
        "ZW2021C3180102",
        "ML1",
        "2026-10-01",
        "2027-01-31",
        "3.0",
        "2026-10-01",
    ),
    fewsnet_row(
        "Harare Peri-urban, Harare Urban, Harare, Zimbabwe",
        "fsc_admin_lhz",
        "ZW2021C3190101",
        "ML2",
        "2027-02-01",
        "2027-05-31",
        "3.0",
        "2026-10-01",
    ),
    fewsnet_row(
        "Reserves, parks, forests, Zimbabwe",
        "national_park",
        "ZW2021C3999999",
        "CS",
        "2026-10-01",
        "2026-10-31",
        "",
        "2026-10-01",
        status="Not Available",
    ),
    fewsnet_row(
        "Zimbabwe",
        "admin0",
        "ZW",
        "ML",
        "2026-10-01",
        "2026-10-31",
        "3.0",
        "2026-10-01",
        scale="IPC Highest Household",
    ),
    fewsnet_row(  # reported before the cutoff, on IPC 2.0: dropped by the parser
        "Midlands Commercial Farming, Gweru Rural, Midlands, Zimbabwe",
        "fsc_admin_lhz",
        "ZW2013C3180101",
        "ML2",
        "2019-02-01",
        "2019-05-31",
        "2.0",
        "2018-12-01",
        scale="IPC 2.0",
    ),
]


def _csv(header: list[str], rows: list[dict[str, str]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return "\ufeff" + buffer.getvalue()  # FDW exports start with a byte order mark


def fewsnet_csv(rows: list[dict[str, str]] = FEWSNET_ROWS) -> str:
    return _csv(FEWSNET_IPC_HEADER, rows)


FEWSNET_IPC_CSV = fewsnet_csv()

FEWSNET_PRICE_HEADER = FEWS_NET_PRICE_FIELDS.split(",")


def fewsnet_price_row(
    row_id: int,
    series: int,
    period: str,
    currency: str,
    value: str,
    usd: str,
    status: str = "Collected",
    admin: tuple[str, str] = ("Midlands", "Gweru Rural"),
) -> dict[str, str]:
    return {
        "id": str(row_id),
        "dataseries": str(series),
        "period_date": period,
        "start_date": period[:8] + "01",
        "fnid": "ZW0000M064",
        "market": "Gweru, Kudzanai market (Open market)",
        "market_id": "7245",
        "admin_1": admin[0],
        "admin_2": admin[1],
        "latitude": "-19.45" if admin[0] else "",
        "longitude": "29.81" if admin[0] else "",
        "cpcv2": "R01121AA",
        "product": "Maize Grain (White)",
        "product_source": "Local",
        "price_type": "Retail",
        "unit": "17.5 kg",
        "unit_type": "Weight",
        "currency": currency,
        "status": status,
        "value": value,
        "common_unit": "kg",
        "common_currency": "USD",
        "exchange_rate": "1" if usd else "",
        "common_unit_price": usd,
        "common_currency_price": usd,
        "collection_schedule": "Weekly",
        "source_document": "Famine Early Warning Systems Network (FEWS NET), Zimbabwe, price, weekly (open market)",
    }


FEWSNET_PRICE_ROWS = [
    fewsnet_price_row(1, 10, "2026-10-04", "USD", "7.0", "0.4"),
    fewsnet_price_row(2, 10, "2026-10-11", "USD", "7.35", "0.42"),
    fewsnet_price_row(3, 11, "2026-10-04", "ZWG_cash", "180.0", ""),
    fewsnet_price_row(4, 11, "2026-10-11", "ZWG_cash", "", "", status="Not Available"),
    fewsnet_price_row(5, 12, "2026-10-04", "USD", "7.1", "0.41", admin=("", "")),
]


def fewsnet_prices_csv(rows: list[dict[str, str]] = FEWSNET_PRICE_ROWS) -> str:
    return _csv(FEWSNET_PRICE_HEADER, rows)


FEWSNET_PRICES_CSV = fewsnet_prices_csv()


# OCHA COD-PS district population CSV: header copied verbatim (62 columns, UTF-8 with BOM).
COD_PS_HEADER = [
    "year",
    "ISO3",
    "ADM0_NAME",
    "ADM0_PCODE",
    "ADM1_NAME",
    "ADM1_PCODE",
    "ADM2_NAME",
    "ADM2_PCODE",
    "F_TL",
    "M_TL",
    "T_TL",
    "F_00_04",
    "F_05_09",
    "F_10_14",
    "F_15_19",
    "F_20_24",
    "F_25_29",
    "F_30_34",
    "F_35_39",
    "F_40_44",
    "F_45_49",
    "F_50_54",
    "F_55_59",
    "F_60_64",
    "F_65_69",
    "F_70_74",
    "F_75_79",
    "F_80Plus",
    "M_00_04",
    "M_05_09",
    "M_10_14",
    "M_15_19",
    "M_20_24",
    "M_25_29",
    "M_30_34",
    "M_35_39",
    "M_40_44",
    "M_45_49",
    "M_50_54",
    "M_55_59",
    "M_60_64",
    "M_65_69",
    "M_70_74",
    "M_75_79",
    "M_80Plus",
    "T_00_04",
    "T_05_09",
    "T_10_14",
    "T_15_19",
    "T_20_24",
    "T_25_29",
    "T_30_34",
    "T_35_39",
    "T_40_44",
    "T_45_49",
    "T_50_54",
    "T_55_59",
    "T_60_64",
    "T_65_69",
    "T_70_74",
    "T_75_79",
    "T_80Plus",
]


def cod_ps_row(pcode: str, parent: str, name: str, female: int, male: int) -> dict[str, str]:
    row = dict.fromkeys(COD_PS_HEADER, "0")
    row.update(
        {
            "year": "2023",
            "ISO3": "ZWE",
            "ADM0_NAME": "Zimbabwe",
            "ADM0_PCODE": "ZW",
            "ADM1_PCODE": parent,
            "ADM1_NAME": "x",
            "ADM2_NAME": name,
            "ADM2_PCODE": pcode,
            "F_TL": str(female),
            "M_TL": str(male),
            "T_TL": str(female + male),
            "T_00_04": str((female + male) // 8),
        }
    )
    return row


COD_PS_ROWS = [
    cod_ps_row("ZW1901", "ZW19", "Harare", 800_000, 700_000),
    cod_ps_row("ZW1101", "ZW11", "Centenary/ Muzarabani", 70_000, 65_000),
    cod_ps_row("ZW1802", "ZW18", "Gweru", 60_000, 55_000),
    cod_ps_row("ZW1803", "ZW18", "Gweru Urban", 90_000, 85_000),
]


def cod_ps_csv(rows: list[dict[str, str]] = COD_PS_ROWS) -> str:
    return _csv(COD_PS_HEADER, rows)  # COD-PS files also start with a BOM


COD_PS_CSV = cod_ps_csv()

# FEWS NET ipcpopulationsize CSV export: header copied verbatim (69 columns).
FEWSNET_POPULATION_HEADER = [
    "source_organization",
    "source_document",
    "country",
    "country_code",
    "geographic_group",
    "fewsnet_region",
    "geographic_unit_full_name",
    "geographic_unit_name",
    "fnid",
    "admin_0",
    "admin_1",
    "admin_2",
    "admin_3",
    "admin_4",
    "phase",
    "scenario_name",
    "classification_scale",
    "indicator_name",
    "indicator_abbreviation",
    "projection_start",
    "projection_end",
    "status",
    "low_value",
    "high_value",
    "value",
    "pct_phase3",
    "pct_phase4",
    "pct_phase5",
    "pct_population_min",
    "pct_population_max",
    "peak_start_date",
    "peak_end_date",
    "comparison_to_one_year_ago",
    "comparison_to_five_year_average",
    "phase3_low_value",
    "phase3_high_value",
    "phase4_low_value",
    "phase4_high_value",
    "phase5_low_value",
    "phase5_high_value",
    "pct_rural_population",
    "pct_urban_population",
    "pct_displaced_population",
    "key_drivers",
    "areas_of_highest_concern",
    "id",
    "datacollectionperiod",
    "datacollection",
    "scenario",
    "geographic_unit",
    "datasourceorganization",
    "datasourcedocument",
    "document_type",
    "dataseries",
    "dataseries_name",
    "specialization_type",
    "dataseries_specialization_type",
    "data_usage_policy",
    "created",
    "modified",
    "status_changed",
    "collection_status",
    "collection_status_changed",
    "collection_schedule",
    "reporting_date",
    "phase_name",
    "population_range",
    "description",
    "key_shocks",
]


def fewsnet_population_row(
    scenario: str,
    reported: str,
    start: str,
    end: str,
    low: str,
    high: str,
    status: str = "Collected",
) -> dict[str, str]:
    return {
        "source_organization": "FEWS NET",
        "source_document": "Food Assistance Outlook Brief",
        "country": "Zimbabwe",
        "country_code": "ZW",
        "fnid": "ZW",
        "phase": "3+",
        "scenario": scenario,
        "classification_scale": "IPC 3.1",
        "projection_start": start,
        "projection_end": end,
        "status": status,
        "low_value": low,
        "high_value": high,
        "value": low or "0.0",
        "reporting_date": reported,
    }


FEWSNET_POPULATION_ROWS = [
    fewsnet_population_row(
        "CS", "2026-10-01", "2026-10-01", "2026-10-31", "1500000.0", "1999999.0"
    ),
    fewsnet_population_row(
        "ML", "2026-10-01", "2027-04-01", "2027-04-30", "2000000.0", "2499999.0"
    ),
    fewsnet_population_row(
        "PN", "2026-08-01", "2026-08-01", "2027-07-31", "2500000.0", "2999999.0"
    ),
    fewsnet_population_row(
        "PN", "2024-10-01", "2024-10-01", "2025-05-31", "", "99999.0", status="Not Projected"
    ),
]


def fewsnet_population_csv(rows: list[dict[str, str]] = FEWSNET_POPULATION_ROWS) -> str:
    return _csv(FEWSNET_POPULATION_HEADER, rows)


FEWSNET_POPULATION_CSV = fewsnet_population_csv()


# World Bank API v2 rows, shaped as returned (one list per indicator).
def worldbank_row(indicator: str, name: str, year: int, value: float | None) -> dict[str, object]:
    return {
        "indicator": {"id": indicator, "value": name},
        "country": {"id": "ZW", "value": "Zimbabwe"},
        "countryiso3code": "ZWE",
        "date": str(year),
        "value": value,
        "unit": "",
        "obs_status": "",
        "decimal": 1,
    }


WORLDBANK_PAYLOAD: dict[str, object] = {
    "country": "ZWE",
    "indicators": {
        "SP.POP.TOTL": [
            worldbank_row("SP.POP.TOTL", "Population, total", 2023, 1_900_000),
            worldbank_row("SP.POP.TOTL", "Population, total", 2024, None),
        ],
        "FP.CPI.TOTL.ZG": [
            worldbank_row("FP.CPI.TOTL.ZG", "Inflation, consumer prices (annual %)", 2022, 104.7),
        ],
    },
}


def worldbank_json(payload: dict[str, object] = WORLDBANK_PAYLOAD) -> str:
    return json.dumps(payload, sort_keys=True)


# FAOSTAT bulk zips: headers and flag files copied verbatim, Zimbabwe (181) plus one other area.
FAOSTAT_HEADERS = {
    "CP": "Area Code,Area Code (M49),Area,Item Code,Item,Element Code,Element,Months Code,Months,Year Code,Year,Unit,Value,Flag,Note",
    "FS": "Area Code,Area Code (M49),Area,Item Code,Item,Element Code,Element,Year Code,Year,Unit,Value,Flag,Note",
    "QCL": "Area Code,Area Code (M49),Area,Item Code,Item Code (CPC),Item,Element Code,Element,Year Code,Year,Unit,Value,Flag,Note",
}
FAOSTAT_FLAGS = {
    "CP": "Flag, Description\r\nA,Official value\r\nE,Estimated value\r\nI,Value imputed by a receiving agency\r\nL,Missing value; data exist but were not collected\r\nX,Value from external organization\r\n",
    "FS": "Flag, Description\r\nA,Official value\r\nE,Estimated value\r\nL,Missing value; data exist but were not collected\r\nO,Missing value\r\nQ,Missing value; suppressed\r\nX,Value from external organization\r\n",
    "QCL": "Flag, Description\r\nA,Official figure\r\nE,Estimated value\r\nI,Value imputed by a receiving agency\r\nM,Missing value; data cannot exist\r\nX,Figure from external organization\r\n",
}
FAOSTAT_FILE_STEMS = {
    "CP": "ConsumerPriceIndices_E",
    "FS": "Food_Security_Data_E",
    "QCL": "Production_Crops_Livestock_E",
}


def _cpi_rows() -> list[str]:
    rows = []
    for i in range(12):  # Jul 2025 to Jun 2026: food index rounded, general index not
        year, month = (2025, 7 + i) if i < 6 else (2026, i - 5)
        for item, name, value in (
            ("23012", "Consumer Prices, General Indices (2015 = 100)", 38000.123 + i),
            ("23013", "Consumer Prices, Food Indices (2015 = 100)", 102000.0 + 1000 * (i // 6)),
        ):
            rows.append(
                f'181,\'716,Zimbabwe,{item},"{name}",6125,Value,{7000 + month},M{month},'
                f"{year},{year},,{value},A,base year is 2015"
            )
    return rows


FAOSTAT_ROWS = {
    "CP": [
        *_cpi_rows(),
        '4,\'012,Algeria,23013,"Consumer Prices, Food Indices (2015 = 100)",6125,Value,7001,January,2026,2026,,250.0,A,',
    ],
    "FS": [
        "181,'716,Zimbabwe,210041,Prevalence of undernourishment (percent) (3-year average),6121,Value,20222024,2022-2024,%,18.4,E,",
        "181,'716,Zimbabwe,21025,Percentage of children under 5 years of age who are stunted (modelled estimates) (percent),6121,Value,2024,2024,%,25.9,E,",
        "181,'716,Zimbabwe,21026,Percentage of children under 5 years affected by wasting (percent),6121,Value,2024,2024,%,,O,",
    ],
    "QCL": [
        "181,'716,Zimbabwe,56,'0112,Maize (corn),5510,Production,2024,2024,t,634699,A,",
        "181,'716,Zimbabwe,56,'0112,Maize (corn),5419,Yield,2024,2024,kg/ha,730,E,",
        "181,'716,Zimbabwe,56,'0112,Maize (corn),5312,Area harvested,2024,2024,ha,,M,",
        "4,'012,Algeria,56,'0112,Maize (corn),5510,Production,2024,2024,t,10,A,",
    ],
}


def faostat_zip(dataset: str, rows: list[str] | None = None, flags: str | None = None) -> bytes:
    stem = FAOSTAT_FILE_STEMS[dataset]
    body = "\r\n".join(
        [FAOSTAT_HEADERS[dataset], *(FAOSTAT_ROWS[dataset] if rows is None else rows)]
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(f"{stem}_All_Data_(Normalized).csv", (body + "\r\n").encode("latin-1"))
        archive.writestr(f"{stem}_Flags.csv", (flags or FAOSTAT_FLAGS[dataset]).encode("latin-1"))
    return buffer.getvalue()


def write_cod_workbook(path: Path) -> Path:
    with pd.ExcelWriter(path) as writer:
        ADMIN1.to_excel(writer, sheet_name="zwe_admin1", index=False)
        ADMIN2.to_excel(writer, sheet_name="zwe_admin2", index=False)
    return path


def write_text(path: Path, content: str) -> Path:
    path.write_text(content, encoding="utf-8")
    return path


def populate_store(root: Path, **overrides: str) -> SnapshotStore:
    """A snapshot store holding every source the warehouse needs (CSV contents overridable)."""
    root.mkdir(parents=True, exist_ok=True)
    store = SnapshotStore(root / "snapshots")
    cod = write_cod_workbook(root / "cod.xlsx").read_bytes()
    store.put(cod, source_id="cod_ab_zwe", url="u", suffix=".xlsx")
    csvs = {
        "wfp_markets_zwe": MARKETS_CSV,
        "wfp_prices_zwe": PRICES_CSV,
        "rainfall_zwe": RAINFALL_CSV,
        "ipc_zwe": IPC_CSV,
        "fewsnet_ipc_zwe": FEWSNET_IPC_CSV,
        "fewsnet_prices_zwe": FEWSNET_PRICES_CSV,
        "cod_ps_zwe": COD_PS_CSV,
        "fewsnet_population_zwe": FEWSNET_POPULATION_CSV,
        **overrides,
    }
    for source_id, content in csvs.items():
        store.put(content.encode(), source_id=source_id, url="u", suffix=".csv")
    store.put(worldbank_json().encode(), source_id="worldbank_zwe", url="u", suffix=".json")
    for source_id, dataset in (
        ("faostat_cpi", "CP"),
        ("faostat_food_security", "FS"),
        ("faostat_production", "QCL"),
    ):
        store.put(faostat_zip(dataset), source_id=source_id, url="u", suffix=".zip")
    return store

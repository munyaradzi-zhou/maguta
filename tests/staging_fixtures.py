"""Small source files shaped exactly like the real snapshots (headers copied verbatim).

Values are synthetic but realistic, so parsers are tested against true formats without
committing or downloading the real data.
"""

import csv
import io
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
        **overrides,
    }
    for source_id, content in csvs.items():
        store.put(content.encode(), source_id=source_id, url="u", suffix=".csv")
    return store

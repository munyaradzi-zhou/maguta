"""Small source files shaped exactly like the real snapshots (headers copied verbatim).

Values are synthetic but realistic, so parsers are tested against true formats without
committing or downloading the real data.
"""

from pathlib import Path

import pandas as pd

from maguta.core.snapshot import SnapshotStore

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
        **overrides,
    }
    for source_id, content in csvs.items():
        store.put(content.encode(), source_id=source_id, url="u", suffix=".csv")
    return store

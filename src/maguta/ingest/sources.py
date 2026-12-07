"""Registry of data sources, as verified against live endpoints.

Each entry records how to fetch the source and what was found when it was verified, so the
registry doubles as documentation. Credentialled sources are listed but not yet fetchable.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Access(StrEnum):
    """How a source is reached."""

    HDX = "hdx"
    FEWS_NET = "fews_net"
    WORLD_BANK = "world_bank"
    FAOSTAT = "faostat"
    FEWS_NET_REPORTS = "fews_net_reports"
    RELIEFWEB = "reliefweb"
    CREDENTIAL_REQUIRED = "credential_required"


class SourceSpec(BaseModel):
    """Static description of one source."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    title: str
    access: Access
    hdx_dataset: str | None = None
    hdx_resource: str | None = None
    fewsnet_endpoint: str | None = None
    fewsnet_params: dict[str, str] = {}
    # When set, fetched as one verified export per calendar year from this year onwards.
    fewsnet_first_year: int | None = None
    worldbank_country: str | None = None
    worldbank_indicators: tuple[str, ...] = ()
    faostat_dataset: str | None = None
    suffix: str = ".csv"
    publisher: str
    verified_on: date
    notes: str = ""


_VERIFIED = date(2026, 11, 28)
_VERIFIED_FEWS_NET = date(2026, 11, 29)

# World Bank indicators for Zimbabwe, each verified to have data on 2026-11-29.
WORLD_BANK_INDICATORS = (
    "SP.POP.TOTL",  # population, total
    "SP.RUR.TOTL.ZS",  # rural population, % of total
    "NY.GDP.PCAP.CD",  # GDP per capita, current USD
    "NV.AGR.TOTL.ZS",  # agriculture, forestry and fishing, % of GDP
    "FP.CPI.TOTL.ZG",  # inflation, consumer prices, annual %
    "PA.NUS.FCRF",  # official exchange rate, LCU per USD
    "SI.POV.DDAY",  # poverty headcount at $3.00 a day (2021 PPP), %
    "SN.ITK.DEFC.ZS",  # prevalence of undernourishment, %
    "SN.ITK.MSFI.ZS",  # prevalence of moderate or severe food insecurity, %
    "SH.STA.STNT.ZS",  # stunting, % of children under 5
    "AG.PRD.CREL.MT",  # cereal production, tonnes
    "AG.YLD.CREL.KG",  # cereal yield, kg per hectare
)

# Columns kept from FDW price exports (the full export adds about 30 derived statistics).
FEWS_NET_PRICE_FIELDS = ",".join(
    [
        "id",
        "dataseries",
        "period_date",
        "start_date",
        "fnid",
        "market",
        "market_id",
        "admin_1",
        "admin_2",
        "latitude",
        "longitude",
        "cpcv2",
        "product",
        "product_source",
        "price_type",
        "unit",
        "unit_type",
        "currency",
        "status",
        "value",
        "common_unit",
        "common_currency",
        "exchange_rate",
        "common_unit_price",
        "common_currency_price",
        "collection_schedule",
        "source_document",
    ]
)

_VERIFIED_MALAWI = date(2026, 11, 30)  # fetched and staged on this day

SOURCES: dict[str, SourceSpec] = {
    s.id: s
    for s in (
        SourceSpec(
            id="wfp_prices_zwe",
            title="WFP market food prices, Zimbabwe",
            access=Access.HDX,
            hdx_dataset="wfp-food-prices-for-zimbabwe",
            hdx_resource="Zimbabwe - Food Prices",
            publisher="WFP",
            verified_on=_VERIFIED,
            notes="CC BY-IGO; monthly; market level retail prices.",
        ),
        SourceSpec(
            id="wfp_markets_zwe",
            title="WFP markets, Zimbabwe",
            access=Access.HDX,
            hdx_dataset="wfp-food-prices-for-zimbabwe",
            hdx_resource="Zimbabwe - Markets",
            publisher="WFP",
            verified_on=_VERIFIED,
            notes="Market locations and admin units.",
        ),
        SourceSpec(
            id="rainfall_zwe",
            title="CHIRPS subnational rainfall, Zimbabwe (full history)",
            access=Access.HDX,
            hdx_dataset="zwe-rainfall-subnational",
            hdx_resource="zwe-rainfall-subnat-full.csv",
            publisher="WFP (CHIRPS based)",
            verified_on=_VERIFIED,
            notes="CC BY; dekadal; updated every 14 days; preliminary values replaced later.",
        ),
        SourceSpec(
            id="cod_ab_zwe",
            title="OCHA administrative boundaries and P-codes, Zimbabwe",
            access=Access.HDX,
            hdx_dataset="cod-ab-zwe",
            hdx_resource="zwe_admin_boundaries.xlsx",
            suffix=".xlsx",
            publisher="OCHA",
            verified_on=_VERIFIED,
            notes="CC BY-IGO; P-code tables for admin 0 to 2.",
        ),
        SourceSpec(
            id="ipc_zwe",
            title="IPC acute food insecurity, Zimbabwe",
            access=Access.HDX,
            hdx_dataset="zimbabwe-acute-food-insecurity-country-data",
            hdx_resource="ipc_zwe_area_long.csv",
            publisher="IPC",
            verified_on=_VERIFIED,
            notes="CC0; full history, area level, long format. Last IPC update 2026-04-30.",
        ),
        SourceSpec(
            id="fewsnet_ipc_zwe",
            title="FEWS NET acute food insecurity classification, Zimbabwe (2019 onwards)",
            access=Access.FEWS_NET,
            fewsnet_endpoint="ipcphase",
            fewsnet_params={"country_code": "ZW", "start_date": "2019-01-01"},
            publisher="FEWS NET",
            verified_on=_VERIFIED_FEWS_NET,
            notes=(
                "Public; monthly; IPC compatible area phase per livelihood zone within each "
                "district, for the current situation (CS) and near and medium term "
                "projections (ML1, ML2). Latest reporting month Oct 2026. Starts 2019, the "
                "first year on IPC 3.x and on today's district boundaries."
            ),
        ),
        SourceSpec(
            id="fewsnet_prices_zwe",
            title="FEWS NET market prices, Zimbabwe (weekly, 2019 onwards)",
            access=Access.FEWS_NET,
            fewsnet_endpoint="marketpricefacts",
            fewsnet_params={
                "country_code": "ZW",
                "schedule": "Daily",
                "fields": FEWS_NET_PRICE_FIELDS,
            },
            fewsnet_first_year=2019,
            publisher="FEWS NET",
            verified_on=_VERIFIED_FEWS_NET,
            notes=(
                "Public; raw weekly retail prices (schedule=Daily disables monthly "
                "aggregation, so exports match the API count). 142,544 records 2019 to "
                "Oct 2026; 23 markets with maize grain in 2025, where WFP had 1. Fetched "
                "per calendar year because one request for all years times out."
            ),
        ),
        SourceSpec(
            id="cod_ps_zwe",
            title="OCHA subnational population statistics, Zimbabwe (2023, districts)",
            access=Access.HDX,
            hdx_dataset="cod-ps-zwe",
            hdx_resource="zwe_admpop_adm2_2023.csv",
            publisher="OCHA",
            verified_on=_VERIFIED_FEWS_NET,
            notes=(
                "CC BY-IGO; 91 districts, P-codes identical to COD-AB; female, male and five "
                "year age bands that sum exactly to the total (17,408,564 in 2023)."
            ),
        ),
        SourceSpec(
            id="fewsnet_population_zwe",
            title="FEWS NET population in need (IPC Phase 3+), Zimbabwe, national",
            access=Access.FEWS_NET,
            fewsnet_endpoint="ipcpopulationsize",
            fewsnet_params={"country_code": "ZW"},
            publisher="FEWS NET",
            verified_on=_VERIFIED_FEWS_NET,
            notes=(
                "Public; national ranges such as 2.5 to 4.99 million for the current "
                "situation (CS), most likely projection (ML) and annual peak need (PN), 2019 "
                "onwards. The API's `value` is the lower bound of the range; Maguta keeps "
                "both bounds and never reports the lower bound as a point estimate."
            ),
        ),
        SourceSpec(
            id="worldbank_zwe",
            title="World Bank development indicators, Zimbabwe",
            access=Access.WORLD_BANK,
            worldbank_country="ZWE",
            worldbank_indicators=WORLD_BANK_INDICATORS,
            suffix=".json",
            publisher="World Bank",
            verified_on=_VERIFIED_FEWS_NET,
            notes=(
                "CC BY 4.0; yearly. Latest years when verified: inflation 2022, poverty "
                "2019, food insecurity and stunting 2024, most others 2025. Population "
                "2023 is 16.34 million against 17.41 million in COD-PS."
            ),
        ),
        # ---------- Malawi (second country; same kinds as Zimbabwe) ----------
        SourceSpec(
            id="wfp_prices_mwi",
            title="WFP market food prices, Malawi",
            access=Access.HDX,
            hdx_dataset="wfp-food-prices-for-malawi",
            hdx_resource="Malawi - Food Prices",
            publisher="WFP",
            verified_on=_VERIFIED_MALAWI,
            notes="CC BY-IGO; monthly; market level retail prices.",
        ),
        SourceSpec(
            id="wfp_markets_mwi",
            title="WFP markets, Malawi",
            access=Access.HDX,
            hdx_dataset="wfp-food-prices-for-malawi",
            hdx_resource="Malawi - Markets",
            publisher="WFP",
            verified_on=_VERIFIED_MALAWI,
            notes="Market locations and admin units.",
        ),
        SourceSpec(
            id="rainfall_mwi",
            title="CHIRPS subnational rainfall, Malawi (full history)",
            access=Access.HDX,
            hdx_dataset="mwi-rainfall-subnational",
            hdx_resource="mwi-rainfall-subnat-full.csv",
            publisher="WFP (CHIRPS based)",
            verified_on=_VERIFIED_MALAWI,
            notes="CC BY; dekadal, district level.",
        ),
        SourceSpec(
            id="cod_ab_mwi",
            title="OCHA administrative boundaries and P-codes, Malawi",
            access=Access.HDX,
            hdx_dataset="cod-ab-mwi",
            hdx_resource="mwi_admin_boundaries.xlsx",
            suffix=".xlsx",
            publisher="OCHA",
            verified_on=_VERIFIED_MALAWI,
            notes="CC BY-IGO; P-code tables for admin 0 to 2 (updated 2026-01-26).",
        ),
        SourceSpec(
            id="ipc_mwi",
            title="IPC acute food insecurity, Malawi",
            access=Access.HDX,
            hdx_dataset="malawi-acute-food-insecurity-country-data",
            hdx_resource="ipc_mwi_area_long.csv",
            publisher="IPC",
            verified_on=_VERIFIED_MALAWI,
            notes="CC0; full history, area level, long format (updated 2026-08-07).",
        ),
        SourceSpec(
            id="fewsnet_ipc_mwi",
            title="FEWS NET acute food insecurity classification, Malawi (2019 onwards)",
            access=Access.FEWS_NET,
            fewsnet_endpoint="ipcphase",
            fewsnet_params={"country_code": "MW", "start_date": "2019-01-01"},
            publisher="FEWS NET",
            verified_on=_VERIFIED_MALAWI,
            notes="Public; monthly; IPC compatible phase per livelihood zone within districts.",
        ),
        SourceSpec(
            id="fewsnet_prices_mwi",
            title="FEWS NET market prices, Malawi (weekly, 2019 onwards)",
            access=Access.FEWS_NET,
            fewsnet_endpoint="marketpricefacts",
            fewsnet_params={
                "country_code": "MW",
                "schedule": "Daily",
                "fields": FEWS_NET_PRICE_FIELDS,
            },
            fewsnet_first_year=2019,
            publisher="FEWS NET",
            verified_on=_VERIFIED_MALAWI,
            notes="Public; raw retail prices, fetched per calendar year.",
        ),
        SourceSpec(
            id="cod_ps_mwi",
            title="OCHA subnational population statistics, Malawi (2023, districts)",
            access=Access.HDX,
            hdx_dataset="cod-ps-mwi",
            hdx_resource="mwi_admpop_adm2_2023.csv",
            publisher="OCHA",
            verified_on=_VERIFIED_MALAWI,
            notes="CC BY-IGO; district population with sex and age bands, 2023.",
        ),
        SourceSpec(
            id="fewsnet_population_mwi",
            title="FEWS NET population in need (IPC Phase 3+), Malawi, national",
            access=Access.FEWS_NET,
            fewsnet_endpoint="ipcpopulationsize",
            fewsnet_params={"country_code": "MW"},
            publisher="FEWS NET",
            verified_on=_VERIFIED_MALAWI,
            notes="Public; national ranges; Maguta keeps both bounds.",
        ),
        SourceSpec(
            id="worldbank_mwi",
            title="World Bank development indicators, Malawi",
            access=Access.WORLD_BANK,
            worldbank_country="MWI",
            worldbank_indicators=WORLD_BANK_INDICATORS,
            suffix=".json",
            publisher="World Bank",
            verified_on=_VERIFIED_MALAWI,
            notes="CC BY 4.0; yearly.",
        ),
        SourceSpec(
            id="faostat_cpi",
            title="FAOSTAT consumer price indices (general and food), all countries",
            access=Access.FAOSTAT,
            faostat_dataset="CP",
            suffix=".zip",
            publisher="FAO",
            verified_on=_VERIFIED_FEWS_NET,
            notes=(
                "CC BY 4.0; monthly, 2000 to Jun 2026 for Zimbabwe. Since Jan 2025 the "
                "Zimbabwe food index is published rounded to 3 significant figures."
            ),
        ),
        SourceSpec(
            id="faostat_food_security",
            title="FAOSTAT suite of food security indicators, all countries",
            access=Access.FAOSTAT,
            faostat_dataset="FS",
            suffix=".zip",
            publisher="FAO",
            verified_on=_VERIFIED_FEWS_NET,
            notes="CC BY 4.0; yearly and 3 year averages with confidence intervals, to 2025.",
        ),
        SourceSpec(
            id="faostat_production",
            title="FAOSTAT crop and livestock production, all countries",
            access=Access.FAOSTAT,
            faostat_dataset="QCL",
            suffix=".zip",
            publisher="FAO",
            verified_on=_VERIFIED_FEWS_NET,
            notes="CC BY 4.0; yearly area, yield and production, 1961 to 2024; 34 MB zip.",
        ),
        SourceSpec(
            id="fewsnet_reports_zwe",
            title="FEWS NET Zimbabwe reports: outlooks, outlook updates, key message updates",
            access=Access.FEWS_NET_REPORTS,
            suffix=".html",
            publisher="FEWS NET",
            verified_on=date(2026, 11, 29),
            notes=(
                "One report a month at a predictable URL; one snapshot per report; robots.txt "
                "allows report pages, archive ?page= is disallowed. Cite FEWS NET and link."
            ),
        ),
        SourceSpec(
            id="fewsnet_reports_mwi",
            title="FEWS NET Malawi reports: outlooks, outlook updates, key message updates",
            access=Access.FEWS_NET_REPORTS,
            suffix=".html",
            publisher="FEWS NET",
            verified_on=date(2026, 11, 30),
            notes=(
                "Same address pattern as Zimbabwe's, /southern-africa/malawi/...; one snapshot "
                "per report. Cite FEWS NET and link."
            ),
        ),
        SourceSpec(
            id="hapi",
            title="HDX Humanitarian API",
            access=Access.CREDENTIAL_REQUIRED,
            publisher="OCHA",
            verified_on=_VERIFIED,
            notes="403 'Invalid app identifier' without MAGUTA_HAPI_APP_IDENTIFIER.",
        ),
        SourceSpec(
            id="reliefweb_zwe",
            title="ReliefWeb reports on Zimbabwe (situation reports, assessments, analysis)",
            access=Access.RELIEFWEB,
            suffix=".json",
            publisher="OCHA (ReliefWeb); each report's own publisher",
            verified_on=date(2026, 12, 7),
            notes=(
                "API v2 with an approved appname (MAGUTA_RELIEFWEB_APPNAME); 403 without one. "
                "One snapshot per report. Cite the report's publisher and link ReliefWeb."
            ),
        ),
        SourceSpec(
            id="reliefweb_mwi",
            title="ReliefWeb reports on Malawi (situation reports, assessments, analysis)",
            access=Access.RELIEFWEB,
            suffix=".json",
            publisher="OCHA (ReliefWeb); each report's own publisher",
            verified_on=date(2026, 12, 7),
            notes="As reliefweb_zwe, for Malawi.",
        ),
    )
}


def get_source(source_id: str) -> SourceSpec:
    """Look up a source, with a helpful error for unknown ids."""
    try:
        return SOURCES[source_id]
    except KeyError:
        known = ", ".join(sorted(SOURCES))
        msg = f"unknown source {source_id!r}; known: {known}"
        raise KeyError(msg) from None

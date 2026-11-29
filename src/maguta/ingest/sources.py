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
    suffix: str = ".csv"
    publisher: str
    verified_on: date
    notes: str = ""


_VERIFIED = date(2026, 11, 28)
_VERIFIED_FEWS_NET = date(2026, 11, 29)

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
            id="hapi",
            title="HDX Humanitarian API",
            access=Access.CREDENTIAL_REQUIRED,
            publisher="OCHA",
            verified_on=_VERIFIED,
            notes="403 'Invalid app identifier' without MAGUTA_HAPI_APP_IDENTIFIER.",
        ),
        SourceSpec(
            id="reliefweb",
            title="ReliefWeb reports API",
            access=Access.CREDENTIAL_REQUIRED,
            publisher="OCHA",
            verified_on=_VERIFIED,
            notes="403 without an approved appname; request at apidoc.reliefweb.int.",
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

"""The countries Maguta covers, and what differs between them.

Source ids follow ``<kind>_<iso3>`` (``wfp_prices_zwe``), so a country's sources are found
from its ISO code and the ids recorded in earlier snapshots and provenance bundles stay
valid. Everything else that is specific to a country (its name in the sources, its
P-code prefix, FAO area code, bounding box, FEWS NET report path and rainy season) is here,
so adding a country is a new entry, not a change to the pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Country:
    iso3: str  # ISO 3166 alpha 3, lower case in source ids: ZWE → wfp_prices_zwe
    iso2: str  # ISO alpha 2: the national P-code and FEWS NET's country code (ZW)
    name: str  # as the sources write it (FEWS NET livelihood zones, WFP, HDX titles)
    fao_area: str  # FAOSTAT area code
    latitude: tuple[float, float]  # bounding box with a small margin
    longitude: tuple[float, float]
    fewsnet_slug: str  # fews.net/<region>/<slug>/... report pages
    fewsnet_region: str = "southern-africa"
    season_start_month: int = 10  # the rainy season's first month (October)
    currencies: tuple[str, ...] = ("USD",)  # what its market prices are quoted in
    # FEWS NET composite markets with no district: national figures, located at the
    # country P-code. Any other unlocated market gets no location (and no Result).
    national_fnids: tuple[str, ...] = ()
    # the brief: what the February to May projection is in the farming year, and a note
    # on what its price figures cover
    ml2_season: str = ""
    price_note: str = ""

    def source(self, kind: str) -> str:
        """The source id of ``kind`` for this country, e.g. ``ipc`` → ``ipc_zwe``."""
        return f"{kind}_{self.iso3.lower()}"

    @property
    def pcode(self) -> str:
        return self.iso2

    @property
    def warehouse_name(self) -> str:
        # Zimbabwe keeps the original file name, so existing warehouses stay in place
        return "maguta.duckdb" if self.iso3 == "ZWE" else f"maguta_{self.iso3.lower()}.duckdb"


ZIMBABWE = Country(
    iso3="ZWE",
    iso2="ZW",
    name="Zimbabwe",
    fao_area="181",
    latitude=(-22.6, -15.4),
    longitude=(25.0, 33.2),
    fewsnet_slug="zimbabwe",
    currencies=("USD", "ZWL", "ZWG"),
    # National, Rural Average, Urban Average, National average; verified 2026-11-29 as
    # the only unlocated FEWS NET markets in Zimbabwe
    national_fnids=("ZW0000M049", "ZW0000M127", "ZW0000M128", "ZW0000M129"),
    ml2_season="the peak of the lean season",
    price_note="Local market maize prices mostly start in September 2023 with gaps, so "
    "forecasts here use the national averages.",
)

MALAWI = Country(
    iso3="MWI",
    iso2="MW",
    name="Malawi",
    fao_area="130",
    latitude=(-17.3, -9.2),
    longitude=(32.5, 36.1),
    fewsnet_slug="malawi",
    season_start_month=11,  # rains start in November in most of Malawi
    currencies=("MWK", "USD"),
    national_fnids=("MW0000M053",),  # "National"; the only unlocated market, 2026-11-30
    price_note="FEWS NET's national maize price for Malawi has no ALPS reading or forecast, "
    "so no national forecast is shown; ask Maguta for a market's forecast by name.",
)

COUNTRIES = {c.iso3: c for c in (ZIMBABWE, MALAWI)}
# FEWS NET market ids are unique across countries, so one map serves every country
NATIONAL_MARKETS = {f: c.pcode for c in COUNTRIES.values() for f in c.national_fnids}


def country(iso3: str) -> Country:
    try:
        return COUNTRIES[iso3.upper()]
    except KeyError:
        known = ", ".join(sorted(COUNTRIES))
        msg = f"unknown country {iso3!r}; Maguta covers {known}"
        raise ValueError(msg) from None


def region_bounds() -> tuple[tuple[float, float], tuple[float, float]]:
    """The box around every covered country: the schema contract for coordinates."""
    lats = [b for c in COUNTRIES.values() for b in c.latitude]
    lons = [b for c in COUNTRIES.values() for b in c.longitude]
    return (min(lats), max(lats)), (min(lons), max(lons))

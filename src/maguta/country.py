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
)

COUNTRIES = {c.iso3: c for c in (ZIMBABWE, MALAWI)}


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

"""The country registry: Zimbabwe keeps every id it had before countries were a parameter."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from maguta.country import COUNTRIES, ZIMBABWE, Country, country, region_bounds
from maguta.ingest.sources import SOURCES
from maguta.staging.quality import population_year_issue

ELSEWHERE = Country(
    iso3="XYZ",
    iso2="XY",
    name="Elsewhere",
    fao_area="999",
    latitude=(-1.0, 1.0),
    longitude=(1.0, 2.0),
    fewsnet_slug="elsewhere",
)


def test_zimbabwe_source_ids_are_the_registered_ones() -> None:
    kinds = (
        "wfp_prices",
        "wfp_markets",
        "rainfall",
        "cod_ab",
        "cod_ps",
        "ipc",
        "fewsnet_ipc",
        "fewsnet_prices",
        "fewsnet_population",
        "worldbank",
        "fewsnet_reports",
    )
    for kind in kinds:
        assert ZIMBABWE.source(kind) in SOURCES, kind
    assert ZIMBABWE.pcode == "ZW"
    assert ZIMBABWE.warehouse_name == "maguta.duckdb"
    assert ELSEWHERE.warehouse_name == "maguta_xyz.duckdb"


def test_lookup_by_code_and_an_unknown_country() -> None:
    assert country("zwe") is ZIMBABWE
    with pytest.raises(ValueError, match="Maguta covers MWI, ZWE"):
        country("ABC")


def test_region_bounds_cover_every_registered_country() -> None:
    (lat_lo, lat_hi), (lon_lo, lon_hi) = region_bounds()
    for c in COUNTRIES.values():
        assert lat_lo <= c.latitude[0] <= c.latitude[1] <= lat_hi
        assert lon_lo <= c.longitude[0] <= c.longitude[1] <= lon_hi


def test_quality_issues_name_the_country_s_own_source() -> None:
    population = pd.DataFrame({"year": [2020], "population": [1]})
    (issue,) = population_year_issue(population, date(2026, 11, 30), ELSEWHERE)
    assert issue.source_id == "cod_ps_xyz"
    (zw,) = population_year_issue(population, date(2026, 11, 30))
    assert zw.source_id == "cod_ps_zwe"

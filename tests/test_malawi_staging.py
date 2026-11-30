"""Staging rules found when Malawi was added; each is general, tested on small fixtures."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from maguta.country import MALAWI
from maguta.staging.gazetteer import Gazetteer, UnresolvedNameError
from maguta.staging.parsers import (
    parse_fewsnet_prices,
    parse_rainfall,
    parse_wfp_prices,
)
from maguta.staging.quality import (
    fewsnet_coordinate_issue,
    rainfall_merged_issue,
    wfp_foreign_rows_issue,
)
from tests.staging_fixtures import (
    PRICES_CSV,
    RAINFALL_CSV,
    fewsnet_price_row,
    fewsnet_prices_csv,
)

ADMIN1 = pd.DataFrame({"pcode": ["MW1", "MW3"], "name": ["Northern", "Southern"]})
ADMIN2 = pd.DataFrame(
    {
        "pcode": ["MW101", "MW305", "MW315", "MW199"],
        "name": ["Chitipa", "Chikwawa", "Blantyre City", "Twin"],
        "admin1_pcode": ["MW1", "MW3", "MW3", "MW1"],
    }
)


def _gazetteer() -> Gazetteer:
    twin = pd.DataFrame({"pcode": ["MW399"], "name": ["Twin"], "admin1_pcode": ["MW3"]})
    return Gazetteer(ADMIN1, pd.concat([ADMIN2, twin], ignore_index=True))


def test_region_suffix_placeholders_and_districts_named_alone() -> None:
    g = _gazetteer()
    a1, a2 = g.resolve(
        pd.Series(["Southern Region", "Administrative unit not available", None, None]),
        pd.Series(["Blantyre City", "Chitipa", "Chikhwawa", "blantyre city"]),
    )
    # a placeholder region beside a known district resolves through the district
    assert a1.tolist() == ["MW3", "MW1", "MW3", "MW3"]
    assert a2.tolist() == ["MW315", "MW101", "MW305", "MW315"]
    with pytest.raises(UnresolvedNameError, match="ambiguous admin 2 name 'Twin'"):
        g.admin2_only("Twin")


def test_rainfall_geometries_sharing_a_pcode_are_merged_by_pixel_weight(tmp_path: Path) -> None:
    extra = "2026-10-21,2,2,ZW1901,1.0,62.5,10.0,30.0,28.0,,,625.0,107.1,,final\n"
    path = tmp_path / "rain.csv"
    path.write_text(RAINFALL_CSV + extra, encoding="utf-8")
    staged = parse_rainfall(path)
    row = staged[staged["date"] == "2026-10-21"].iloc[0]
    assert len(staged) == 2
    assert row["rfh"] == pytest.approx((12.5 * 4 + 62.5 * 1) / 5)
    assert row["rfq"] == pytest.approx((125.0 * 4 + 625.0 * 1) / 5)
    assert staged.attrs["merged_pcodes"] == ["ZW1901"]
    (issue,) = rainfall_merged_issue(staged, MALAWI)
    assert issue.source_id == "rainfall_mwi"
    single = tmp_path / "single.csv"
    single.write_text(RAINFALL_CSV, encoding="utf-8")
    assert not rainfall_merged_issue(parse_rainfall(single))


def test_prices_in_a_currency_the_country_does_not_use_are_dropped(tmp_path: Path) -> None:
    from tests.staging_fixtures import ADMIN1 as ZW1  # noqa: PLC0415
    from tests.staging_fixtures import ADMIN2 as ZW2  # noqa: PLC0415

    somali = "1998-01-15,,,Marka,999,,,cereals and tubers,Maize,51,KG,actual,Retail,SOS,1500,0.57\n"
    path = tmp_path / "prices.csv"
    path.write_text(PRICES_CSV + somali, encoding="utf-8")
    a1 = ZW1.rename(columns={"adm1_pcode": "pcode", "adm1_name": "name"})
    a2 = ZW2.rename(
        columns={"adm2_pcode": "pcode", "adm2_name": "name", "adm1_pcode": "admin1_pcode"}
    )[["pcode", "name", "admin1_pcode"]]
    staged = parse_wfp_prices(path, Gazetteer(a1, a2))
    assert "Marka" not in set(staged["market"])
    assert staged.attrs["foreign"] == {"Marka": 1}
    (issue,) = wfp_foreign_rows_issue(staged)
    assert issue.affected_rows == 1
    assert "Marka (1)" in issue.detail


def test_fewsnet_coordinates_outside_the_country_become_missing(tmp_path: Path) -> None:
    from maguta.staging.gazetteer import FEWS_NET_ADMIN2  # noqa: PLC0415
    from tests.staging_fixtures import ADMIN1 as ZW1  # noqa: PLC0415
    from tests.staging_fixtures import ADMIN2 as ZW2  # noqa: PLC0415

    row = fewsnet_price_row(1, 10, "2026-03-01", "USD", "0.4", "0.4")
    row["latitude"], row["market"] = "60.0", "Mbaluku"
    path = tmp_path / "fews.csv"
    path.write_text(fewsnet_prices_csv([row]), encoding="utf-8")
    a1 = ZW1.rename(columns={"adm1_pcode": "pcode", "adm1_name": "name"})
    a2 = ZW2.rename(
        columns={"adm2_pcode": "pcode", "adm2_name": "name", "adm1_pcode": "admin1_pcode"}
    )[["pcode", "name", "admin1_pcode"]]
    staged = parse_fewsnet_prices(path, Gazetteer(a1, a2, admin2_aliases=FEWS_NET_ADMIN2))
    assert staged["latitude"].isna().all()
    assert len(staged) == 1  # the price is kept
    (issue,) = fewsnet_coordinate_issue(staged)
    assert "Mbaluku" in issue.detail

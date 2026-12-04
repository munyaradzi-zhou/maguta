"""Named analyses that read the warehouse and return Results.

This registry is the single path from warehouse to figures: the CLI prints what it
returns, provenance bundles record it, and ``maguta replay`` reruns it against a rebuilt
warehouse. Parameters are plain strings so a bundle can store and replay them exactly.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

import pandas as pd

from maguta.analytics.alps import alps_by_market, latest_results, monthly_usd_prices
from maguta.analytics.food_insecurity import district_phases, phase_results
from maguta.analytics.need import need_results
from maguta.analytics.prices import price_results
from maguta.analytics.rainfall import season_results, season_to_date
from maguta.core.result import Result
from maguta.country import ZIMBABWE, Country, country
from maguta.forecast.results import latest_forecasts
from maguta.warehouse import read_tables

Analysis = Callable[[Path, Mapping[str, str]], list[Result]]


def _alps(db: Path, params: Mapping[str, str]) -> list[Result]:
    product, unit = params["product"], params["unit"]
    frames, inputs = read_tables(db, "fewsnet_prices")
    markets = alps_by_market(monthly_usd_prices(frames["fewsnet_prices"], product, unit))
    return latest_results(markets, product, unit, inputs)


def run_country(params: Mapping[str, str]) -> Country:
    """The country a run is about: ``params['country']``, Zimbabwe when absent."""
    return country(params["country"]) if params.get("country") else ZIMBABWE


def _rainfall(db: Path, params: Mapping[str, str]) -> list[Result]:
    frames, inputs = read_tables(db, "rainfall")
    as_of = date.fromisoformat(params["as_of"]) if params.get("as_of") else None
    start_month = run_country(params).season_start_month
    return season_results(season_to_date(frames["rainfall"], as_of, start_month), inputs)


def _districts(db: Path, params: Mapping[str, str]) -> list[Result]:
    frames, inputs = read_tables(db, "fewsnet_ipc", "population")
    month = pd.Timestamp(params["reporting_month"]) if params.get("reporting_month") else None
    phases = district_phases(
        frames["fewsnet_ipc"], frames["population"], params.get("scenario", "CS"), month
    )
    return phase_results(phases, inputs, run_country(params).pcode)


def _forecast(db: Path, params: Mapping[str, str]) -> list[Result]:
    frames, inputs = read_tables(db, "fewsnet_prices")
    return latest_forecasts(frames["fewsnet_prices"], params["product"], params["unit"], inputs)


def _prices(db: Path, params: Mapping[str, str]) -> list[Result]:
    frames, inputs = read_tables(db, "fewsnet_prices")
    return price_results(frames["fewsnet_prices"], params["product"], params["unit"], inputs)


def _need(db: Path, params: Mapping[str, str]) -> list[Result]:
    frames, inputs = read_tables(db, "fewsnet_population")
    month = pd.Timestamp(params["reporting_month"]) if params.get("reporting_month") else None
    return need_results(frames["fewsnet_population"], inputs, run_country(params).pcode, month)


ANALYSES: dict[str, Analysis] = {
    "alps": _alps,
    "forecast": _forecast,
    "rainfall": _rainfall,
    "districts": _districts,
    "need": _need,
    "prices": _prices,
}


class UnknownAnalysisError(KeyError):
    """The analysis name is not registered."""


def run_analysis(name: str, params: Mapping[str, str], db: Path) -> list[Result]:
    try:
        analysis = ANALYSES[name]
    except KeyError:
        msg = f"unknown analysis {name!r}; known: {', '.join(sorted(ANALYSES))}"
        raise UnknownAnalysisError(msg) from None
    return analysis(db, params)

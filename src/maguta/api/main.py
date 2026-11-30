"""Build the web service from the settings: the graph, the report index, the model, tracing.

Run with ``maguta serve`` or ``uvicorn --factory maguta.api.main:make_app``. The service
starts even when the model or the report index is not configured, so ``/readyz`` can say
what is missing.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import neo4j
from fastapi import FastAPI
from qdrant_client import QdrantClient

from maguta import observe
from maguta.agent.ask import Asker
from maguta.agent.azure import AzureChat, AzureEmbedder, ModelNotConfiguredError
from maguta.api.app import Limiter, Service, create_app, latest_brief
from maguta.config import Settings, get_settings
from maguta.country import country
from maguta.knowledge.reports import ReportIndex
from maguta.tools.lookups import Lookups
from maguta.tools.server import build_server

log = logging.getLogger(__name__)


def driver(settings: Settings) -> neo4j.Driver:
    password = settings.neo4j_password.get_secret_value() if settings.neo4j_password else ""
    return neo4j.GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_user, password),
        notifications_min_severity="OFF",
    )


def report_index(settings: Settings) -> ReportIndex | None:
    try:
        embedder = AzureEmbedder(settings)
    except ModelNotConfiguredError:
        return None
    key = settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None
    return ReportIndex(QdrantClient(url=settings.qdrant_url, api_key=key), embedder)


def build_service(settings: Settings, graph: neo4j.Driver) -> Service:
    lookups = Lookups(graph, settings.neo4j_database)

    def ready() -> bool:
        try:
            graph.verify_connectivity()
        except (neo4j.exceptions.Neo4jError, neo4j.exceptions.DriverError, OSError):
            return False
        return True

    asker = None
    model_name = "no model configured"
    try:
        model = AzureChat(settings, max_retries=4)
        # place names are read on the first question, so the graph may start after the service
        home = country(settings.country)
        server = build_server(lookups, report_index(settings), home=home)
        asker = Asker(server, model, lookups.place_names, home)
        model_name = model.name
    except ModelNotConfiguredError:
        log.warning("no chat model configured: /api/ask answers 503")
    tracing = observe.configure(settings, environment=settings.environment)
    brief = settings.brief_dir or latest_brief(settings.data_dir / "briefs")
    return Service(
        asker=asker,
        ready=ready,
        limiter=Limiter(settings.api_questions_per_minute, settings.api_questions_per_day),
        max_chars=settings.api_question_max_chars,
        brief_dir=brief,
        info={"model": model_name, "tracing": tracing},
    )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    observe.flush()
    app.state.graph.close()


def make_app() -> FastAPI:
    settings = get_settings()
    graph = driver(settings)
    app = create_app(build_service(settings, graph))
    app.state.graph = graph
    app.router.lifespan_context = _lifespan
    return app

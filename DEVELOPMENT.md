# Development

## Layout

```
src/maguta/
  ingest/       connectors, data contracts, snapshots
  analytics/    deterministic indicators (ALPS, rainfall anomalies)
  forecast/     price models, backtesting, conformal intervals
  knowledge/    Neo4j graph and Qdrant passage index
  provenance/   W3C PROV capture and replay
  agent/        planner, LangGraph workflow, composer
  tools/        MCP tool server
  verify/       claim ledger, verifier, freshness gates
  briefs/       templates and renderers (web, PDF, SMS)
  api/          FastAPI service: question page, API, brief
  observe.py    Langfuse tracing
eval/           MagutaBench, harness, reports
infra/          Docker, Bicep, CI
tests/
```

## Setup and commands

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync                      # install with dev tools
uv run pre-commit install    # lint, format and type check on every commit
cp .env.example .env         # then fill in any credentials you have

uv run maguta sources        # list registered data sources
uv run maguta fetch          # download every public source into data/snapshots
uv run maguta build          # validate and stage everything into data/maguta.duckdb
uv run maguta alps           # ALPS price alerts per market (also: rainfall, districts)
uv run maguta districts --bundle run.json   # write a W3C PROV bundle with the figures
uv run maguta replay run.json              # rebuild from the recorded snapshots, check every figure

docker compose up -d neo4j   # knowledge graph (needs MAGUTA_NEO4J_PASSWORD in .env)
uv run maguta graph          # rerun the analyses, write bundles, rebuild the graph
uv run maguta mcp            # serve the lookup tools over MCP (stdio)
uv run maguta ask "Which maize markets have price warnings?" --bundle answer.json
uv run maguta ask --plan "Which Phase 3 districts had under 50% of average rainfall?"
docker compose up -d qdrant      # report passage index
uv run maguta fetch fewsnet_reports_zwe fewsnet_reports_mwi   # FEWS NET reports, 5 s between requests
uv run maguta index              # passages, embeddings, hybrid index

uv run pytest                # unit tests (network calls are mocked)
uv run mypy src tests        # strict type checking
uv run ruff check .          # lint
```

The integration tests need a throwaway Neo4j, since they wipe the graph: `docker compose --profile test up -d neo4j-test`, then set `MAGUTA_NEO4J_TEST_URI=bolt://localhost:7688` (that instance runs without authentication). Without them those tests are skipped; CI runs them against a Neo4j service.

Behind a corporate proxy or antivirus HTTPS inspection, set `MAGUTA_USE_SYSTEM_TRUST_STORE=true` so TLS is verified against the operating system's trust store.

## Publications

The technical report, policy brief and portfolio page are rendered in the Olive Grove design with `uv run --with markdown python publications/build.py`.

## Deployment

`infra/export_data.sh` dumps the graph and the report index into the data image build contexts; `infra/deploy.sh` deploys the Bicep template, builds and pushes the three images and updates the Container App. See [infra/main.bicep](infra/main.bicep) for what it creates.

# 08 Tech stack and requirements

Everything Maguta needs to be built, run, evaluated and deployed: software, accounts, keys, budget and hardware. Items marked **verify** are checked in week 1 together with the data sources.

## 1. Stack by layer

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.12 (managed with `uv`) | 3.12 has the widest library support; `uv` gives fast, locked, reproducible environments |
| Data contracts | pydantic v2, pandera | Typed models for tool I/O; schema checks on every ingested frame |
| Storage | Parquet (pyarrow) + DuckDB | Content addressed snapshots, fast local analytics, zero server cost |
| HTTP | httpx with retry and backoff (tenacity) | Polite, resilient API clients |
| Geospatial | GeoPandas, Shapely | P-code joins and district level aggregation |
| Analytics | pandas, NumPy, statsmodels | ALPS seasonal trends, anomalies, ETS/SARIMA baselines |
| Forecasting | LightGBM, MAPIE (conformal intervals) | Strong tabular model, with calibrated intervals that hold for any model |
| Graph | Neo4j 5 Community (Docker); official Python driver | Multi hop traversal over place, time and indicator |
| Vector search | Qdrant (Docker), BM25 via Qdrant sparse vectors, cross encoder reranker | Hybrid retrieval over reports |
| Agent | LangGraph | Plan and execute DAG workflow with typed state and checkpoints |
| Tools | MCP Python SDK | Typed tool server usable by Maguta and any MCP client |
| LLM access | Azure OpenAI via Azure AI Foundry (primary); Ollama with an open weights model (fallback) | UN agencies run Azure; the fallback serves offline and low cost cases |
| Embeddings | `text-embedding-3-large` (Azure); an open embedding model for the fallback | Already used in LegalMind; open model keeps the offline path complete |
| Provenance | yProv4AgenticAI, `prov` (W3C PROV library) | Your own library; standards based PROV-JSON bundles |
| Verification | Custom claim ledger; small NLI model for paraphrase entailment | Deterministic first; model only where unavoidable |
| API | FastAPI, uvicorn | OpenAPI docs out of the box |
| Web viewer | React + Vite + TypeScript, MapLibre GL, Plotly | Lineage on hover, maps and charts; also closes the TypeScript gap |
| PDF briefs | Jinja2 HTML templates rendered with Playwright (headless Chromium) | Same template for web and PDF; avoids GTK dependencies on Windows |
| Evaluation | pytest harness, RAGAS (secondary), statsmodels (McNemar) | Benchmark, ablations and significance tests |
| Observability | Langfuse (self hosted in Docker locally; Langfuse Cloud free tier for the public demo) | Traces, cost and latency per answer |
| CLI | Typer | `maguta ingest`, `maguta replay`, `maguta eval` |
| Quality | ruff, mypy (strict on `analytics/` and `verify/`), pytest-cov, pre-commit | Lint, type safety where errors matter most |
| Containers | Docker, Docker Compose | One command local stack |
| Cloud | Azure Container Apps, Azure Container Registry, Key Vault, Log Analytics, Storage (snapshots) | Scale to zero; matches AI-103 skills |
| IaC | Bicep, deployed with `azd` | Reproducible infrastructure |
| CI/CD | GitHub Actions with OIDC federation to Azure | No long lived cloud secrets in GitHub |
| Data versioning | Snapshot manifests in Git; Parquet in Azure Blob (DVC optional) | Small repository, reproducible benchmark |

## 2. Accounts, keys and access

| # | What | Needed for | Cost | Lead time | Status |
|---|---|---|---|---|---|
| 1 | GitHub account and public repo `maguta` | Code, CI, portfolio | Free (Actions free for public repos) | None | ⬜ create repo |
| 2 | **Azure subscription** | Azure OpenAI, hosting, Key Vault | Free account credit first; then pay as you go with budget alerts | Same day | ⬜ **verify**: free credit eligibility; whether a Trento or student offer still applies |
| 3 | **Azure AI Foundry project + model deployments** (chat model, small fast model, `text-embedding-3-large`) | All LLM calls | Pay per token | Hours, if quota allows | ⬜ **verify** model availability and quota in an EU region (e.g. Sweden Central) |
| 4 | Second provider key (optional) | Cross model robustness check in evaluation, as in your thesis | Pay per token | Same day | ⏸ decide in week 6 |
| 5 | **HDX HAPI app identifier** | Prices, IPC, population via HAPI | Free | Minutes | ⬜ **verify** |
| 6 | **IPC API key** | IPC classifications | Free on request | Days, possibly longer | ⬜ **request in week 1, as early as possible** |
| 7 | **ReliefWeb API app name** | Situation reports | Free; app name may need prior approval | Days | ⬜ **verify and request in week 1** |
| 8 | FEWS NET account | Outlooks and price data, if gated | Free | Days | ⬜ **verify** |
| 9 | FAOSTAT, World Bank, CHIRPS, OCHA COD | Production, context, rainfall, boundaries | Free, no key expected | None | ⬜ **verify** |
| 10 | Langfuse Cloud (public demo only) | Hosted traces | Free tier | Minutes | ⏸ week 9 |
| 11 | Domain name (optional) | Friendly demo URL | Small yearly fee | Minutes | ⏸ optional |

## 3. Secrets

Never committed. Local secrets live in `.env` (already gitignored). Cloud secrets live in Key Vault, and CI uses OIDC with no stored Azure keys.

```
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_API_KEY=            # local only; cloud uses managed identity
AZURE_OPENAI_CHAT_DEPLOYMENT=
AZURE_OPENAI_FAST_DEPLOYMENT=
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=
HDX_HAPI_APP_IDENTIFIER=
IPC_API_KEY=
RELIEFWEB_APPNAME=
FEWSNET_USERNAME=
FEWSNET_PASSWORD=
NEO4J_URI=bolt://localhost:7687
NEO4J_PASSWORD=
QDRANT_URL=http://localhost:6333
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=http://localhost:3000
```

An `.env.example` with these names (and no values) is committed in week 1.

## 4. Budget (estimates, to be checked with the Azure pricing calculator)

| Item | Expected monthly cost | Control |
|---|---|---|
| LLM tokens during development | Low tens of euros | Small model for development runs; large model for benchmark runs only |
| Full benchmark run (about 150 questions × 7 systems) | A few euros to low tens per run, depending on model | Run the full benchmark nightly only when code changed; PRs use the 40 question slice |
| Container Apps, Registry, Key Vault, Storage | Near zero to a few euros (scale to zero) | Scale to zero; one replica maximum for the demo |
| Neo4j and Qdrant in the cloud | Run as containers alongside the app | Avoid paid managed tiers unless needed |
| **Guardrail** | Azure budget alert at €30/month, hard review at €50 | Set on day 1 |

## 5. Local machine

| Requirement | Status |
|---|---|
| Docker Desktop | Installed (on PATH) |
| Azure CLI and `azd` | Installed (on PATH) |
| GitHub CLI | Installed (on PATH) |
| Node.js | Installed (on PATH) |
| Python | 3.13 installed; add 3.12 via `uv python install 3.12` |
| `uv` | ⬜ install |
| Bicep CLI | ⬜ `az bicep install` |
| Ollama + one 7 to 8B open model | ⬜ install; needs about 8 GB free RAM (16 GB total recommended) |
| Disk | About 20 GB free for images, models and snapshots |

## 6. Week 1 setup checklist

- [ ] Create GitHub repo `maguta`; push this skeleton; enable branch protection on `main`
- [ ] Azure: subscription, budget alert, resource group, AI Foundry project; deploy chat, small and embedding models; note quota
- [ ] Request IPC API key and ReliefWeb app name (longest lead times)
- [ ] Generate HDX HAPI app identifier; create FEWS NET account if needed
- [ ] Install `uv`, Python 3.12, Bicep, Ollama; pull the fallback model
- [ ] `docker compose up` with Neo4j, Qdrant, Langfuse; health checks pass
- [ ] Commit `.env.example`, pre-commit hooks, CI (lint, type check, tests)
- [ ] Mark every row in sections 2 and 5 as done or blocked, with notes

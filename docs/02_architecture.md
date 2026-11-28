# 02 Architecture

## Overview

Maguta has seven layers. The design rule that drives all of them is that **the LLM handles language and planning; deterministic code produces every number.**

```mermaid
sequenceDiagram
  participant U as Analyst
  participant PL as Planner
  participant T as MCP tools
  participant C as Composer
  participant V as Verifier
  participant P as PROV store
  U->>PL: "How have maize prices in Masvingo moved since the last harvest, and how does that compare with the IPC projection?"
  PL->>PL: Decompose into a dependency DAG of sub questions
  PL->>T: get_price_series, compute_alps, get_ipc_projection
  T-->>PL: Typed results, each with output_id and dataset version
  PL->>C: Results + plan
  C->>V: Draft with claim markup  {claim, value, output_id}
  V->>V: Check values, spans, freshness
  alt all claims supported
    V-->>U: Answer with linked figures
  else unsupported or stale
    V-->>U: Claims removed or answer refused with reason
  end
  T-->>P: Activities and entities
  V-->>P: Verification record
```

## 1. Ingestion and data contracts (`ingest/`)

- One connector per source (see [03 Data sources](03_data_sources.md)). Each connector returns a typed frame validated by a **pandera** schema: required columns, units, currency, P-code validity, date ranges and plausible value bounds.
- Each source carries HXL tags so columns map to a shared vocabulary.
- **Snapshots:** every pull is written as Parquet, addressed by its content hash, with a manifest that records source URL, retrieval time, licence and row count. DuckDB queries the snapshots.
- **Freshness metadata:** each dataset records the period it covers and its publication date. The freshness gate reads this later.
- Every ingestion run is a PROV activity that uses the source and generates the snapshot.

## 2. Deterministic analytics (`analytics/`)

These are pure, unit tested functions. They are the **only** place where figures are computed.

- **ALPS (Alert for Price Spikes):** WFP's published method for flagging abnormal food prices. It compares observed prices with seasonal trend estimates and classifies them as normal, stress, alert or crisis. Implemented from the published methodology and tested against published example values where available.
- **Rainfall anomaly:** seasonal rainfall as a percentage of the long term average by district and dekad.
- **IPC aggregation:** populations by phase, current and projected, with the analysis period attached.
- **Change and comparison helpers:** month on month and year on year changes, and change against the five year average, each returning value, unit, period and inputs.

Each function returns a `Result` object holding `{value, unit, period, location, inputs[], output_id}`. The `output_id` links the figure to its PROV entity.

## 3. Forecasting (`forecast/`)

- Target: monthly retail maize grain price, one to three months ahead, by market.
- Models, in order of complexity:
  1. a seasonal naive baseline
  2. ETS or SARIMA
  3. gradient boosting (LightGBM) with lagged prices, rainfall anomaly and seasonality features
- **Rolling origin backtest** over all available history; metrics are MASE and sMAPE.
- **Split conformal prediction** produces 80% and 95% intervals; empirical coverage is reported for each.
- A forecast that does not beat the seasonal naive baseline is published as such. The model card states it.

## 4. Knowledge layer (`knowledge/`)

**Neo4j graph**
- Node types: `Location`, `Indicator`, `Observation`, `Dataset`, `Document`, `Analysis`.
- Location hierarchy follows OCHA P-codes (country → province → district).
- Relationships: `(Observation)-[:OF]->(Indicator)`, `(Observation)-[:AT]->(Location)`, `(Observation)-[:FROM]->(Dataset)`, and `(Location)-[:WITHIN]->(Location)`.
- Multi hop questions ("districts in IPC Phase 3 projected where maize prices are on ALPS alert") become graph traversals, using the approach validated in my MSc thesis: 32 of 36 multi hop questions correct against 4 of 36 for vector retrieval.

**Qdrant passage index**
- Situation reports and outlooks, split into passages with location and date metadata.
- Hybrid retrieval combines dense embeddings with BM25, reciprocal rank fusion and a cross encoder reranker.
- **Retrieved text is untrusted.** Passages are delimited and never treated as instructions. Injection attempts are part of the red team set.

## 5. Agent (`agent/`, `tools/`)

- **LangGraph plan and execute.** The planner turns a question into a DAG of sub questions ordered by dependency, the method from my MSc thesis. Each node calls one tool.
- **MCP tool server.** Typed tools exposed over the Model Context Protocol:
  - `get_price_series`, `compute_alps`
  - `get_ipc`, `rainfall_anomaly`, `production`
  - `forecast_price`
  - `search_reports`, `graph_query` (read only Cypher with a schema allow list)

  The same server also works from any MCP client, which shows that the tools are reusable beyond Maguta.
- **Composer.** Writes the answer with structured claim markup. Any sentence containing a figure must reference an `output_id`.
- **Model agnostic.** Azure OpenAI through Azure AI Foundry by default. An open weights model served locally is the offline and low cost fallback, and both are evaluated.

## 6. Verification (`verify/`)

- **Claim ledger.** Parses the composer's claims. For each numeric claim it compares the stated value with the referenced tool output, within a defined rounding tolerance, and checks that the unit, period and location match.
- **Textual claims** attributed to reports must quote a span that exists in the retrieved passage. Exact match is required for quotations; an entailment check covers paraphrase.
- **Freshness gate.** Refuses or caveats any figure whose dataset is older than the threshold for that source.
- **Policy outcomes:**
  - pass
  - repair: drop unsupported claims and say so
  - refuse: explain what data is missing

  Every outcome is logged and recorded in PROV.

## 7. Provenance (`provenance/`)

- Built on **yProv4AgenticAI** (my HPCI Lab work), extended to cover the ingestion and analytics activities as well as the agent.
- Each brief or answer has a PROV bundle: sources → snapshots → computations → tool calls → claims → verification → output.
- `maguta replay <bundle>` recomputes every figure from the recorded snapshot hashes and asserts that the results are identical. This runs in CI.

## Outputs (`briefs/`, `api/`)

- **Web brief viewer.** Hovering over any number shows its lineage: dataset, version, computation and retrieval date.
- **PDF brief.** Two pages, following the structure of public country briefs: headline, prices, IPC, rainfall, outlook and data gaps.
- **Text summary.** Under 600 characters, for messaging apps and low bandwidth settings.
- **Languages.** English first; French and Portuguese in version 2, each with its own benchmark slice.
- **FastAPI service** with OpenAPI documentation.

## Operations (`infra/`)

| Concern | Choice |
|---|---|
| Local | Docker Compose: API, Neo4j, Qdrant, Langfuse |
| Cloud | Azure Container Apps, Azure AI Foundry, Key Vault; infrastructure as code in Bicep |
| Scheduling | GitHub Actions nightly ingestion; data contract failures open an issue instead of loading bad data |
| CI | Lint, type check, unit tests, `maguta replay` on fixtures, MagutaBench regression gate on pull requests |
| Observability | Langfuse traces; cost and latency per answer and per brief |
| Security | Read only graph queries, tool allow list, secrets in Key Vault, no PII in scope |

## Key design decisions

| Decision | Why |
|---|---|
| Numbers only from tools | Removes the main failure mode, invented figures, by construction rather than by prompting |
| Graph plus vector, not vector only | Multi hop questions across place, time and indicator need traversal; my thesis measured the gap |
| Deterministic verifier over LLM as judge | Verification must not share the generator's failure modes; an LLM judge is used only for paraphrase entailment and is evaluated separately |
| Conformal intervals | Coverage guarantees that hold for any model, which non specialist readers can understand |
| Azure | Common across UN agencies; matches the AI-103 skill set |
| Open weights fallback | Cost and connectivity limits in field settings |

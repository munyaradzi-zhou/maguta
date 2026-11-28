# 07 Roadmap

Twelve weeks from 7 December 2026. A usable minimum product exists at week 4, so the project still yields a strong portfolio piece even if later weeks slip.

| Week | Dates (start) | Focus | Exit criteria |
|---|---|---|---|
| 1 | 7 Dec | Source verification; repository, CI and contracts set up | Every source in [03](03_data_sources.md) marked `verified` or `dropped`; CI green |
| 2 | 14 Dec | Connectors, snapshots, DuckDB | Nightly ingestion of at least 4 sources with passing contracts |
| 3 | 4 Jan | Analytics: ALPS, rainfall anomaly, IPC aggregation; PROV capture for ingestion and analytics | Unit tests incl. known value cases; replay works for analytics |
| 4 | 11 Jan | **Minimum product:** Neo4j graph, MCP tools, single step agent for lookups | Answers lookup questions with linked figures and a PROV bundle; short demo recorded |
| 5 | 18 Jan | Planner (DAG decomposition), Qdrant hybrid search over reports | Multi hop questions answered end to end |
| 6 | 25 Jan | Claim ledger, verifier, freshness gate; MagutaBench version 1 | Benchmark runs; B0, B1 and K full compared |
| 7 | 1 Feb | Forecasting: baselines, LightGBM, conformal intervals, backtest | Backtest report and model card section |
| 8 | 8 Feb | Brief generator: web viewer with lineage on hover, PDF, text summary | First complete Zimbabwe brief |
| 9 | 15 Feb | Azure deployment (Bicep, Container Apps, AI Foundry), Langfuse, CI evaluation gate | Public demo online; PR gate active |
| 10 | 22 Feb | Red teaming; ablations; open weights fallback; second country (Malawi) | Ablation table; red team suite in CI |
| 11 | 1 Mar | External reviewers; timed trial | At least 3 reviews logged; trial measured |
| 12 | 8 Mar | Technical report (8 to 10 pages), two page policy brief, 3 minute video, blog post, portfolio page | All linked from the README |

The weeks of 21 December and 28 December are left free as a holiday buffer.

## Running alongside the job search

- AI-103 study continues in parallel. The Azure deployment in week 9 doubles as exam practice.
- From week 4, the minimum product is linked in applications as "in development, demo available".
- The technical report and policy brief from week 12 become writing samples for UN applications and written tests.

## Risks to the schedule

| Risk | Response |
|---|---|
| A key source is unavailable or restricted | Replace from the registry; the minimum product needs only prices, IPC and boundaries |
| ALPS cannot be reproduced exactly | Document the deviation and validate against published alerts where available |
| Reviewer recruitment is slow | Start outreach in week 6 through Trento, Zimbabwe and CGIAR contacts |

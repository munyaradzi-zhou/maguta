# Architecture

How Maguta works, component by component. For the evaluation of each part see [eval/README.md](eval/README.md); for the full write up, the [technical report](publications/technical_report.md).

```mermaid
flowchart LR
  subgraph Sources[23 public sources]
    A1[FEWS NET Data Warehouse<br/>classifications, prices, population]
    A2[HDX<br/>CHIRPS rainfall, OCHA COD, WFP, IPC]
    A3[World Bank, FAOSTAT]
    A4[FEWS NET country reports]
  end
  subgraph Data
    B1[Connectors<br/>completeness checks, retries]
    B2[(Snapshot store<br/>content addressed)]
    B3[Contracts and gazetteer<br/>DuckDB per country]
    B4[Analyses<br/>ALPS, rainfall, phases, forecasts]
  end
  subgraph Knowledge
    C1[(Results with PROV bundles)]
    C2[(Neo4j graph)]
    C3[(Qdrant hybrid index<br/>report passages)]
  end
  subgraph Answering
    D1[MCP tools, read only]
    D2[Tool agent]
    D3[Claim ledger and freshness gate]
  end
  O1[Answers: web, API, MCP]
  O2[Briefs: page, PDF, summary]
  R[[maguta replay]]

  A1 & A2 & A3 --> B1 --> B2 --> B3 --> B4 --> C1 --> C2
  A4 --> B1
  B2 --> C3
  C2 & C3 --> D1 --> D2 --> D3 --> O1
  C2 & C3 --> O2
  C1 & O1 & O2 -.-> R
```

## Data

Connectors fetch 23 public sources without credentials (an optional FEWS NET login is supported) and store each payload as downloaded, named by its SHA256 hash and verified again on every read. FEWS NET exports are compared with the API's own record count before they are stored. Staging parses each source under a pandera contract and resolves place names to OCHA P-codes through explicit, province scoped crosswalks; a failing contract stops the build, which replaces each country's DuckDB warehouse atomically. Quirks that are not errors are recorded as quality issues.

Analyses read only the warehouse and write `Result`s whose id hashes the value, period, place, method and input snapshots. Each run writes a W3C PROV bundle that `maguta replay` rebuilds from the pinned snapshots. A Neo4j graph and a Qdrant index of report passages are rebuilt from these.

## Lookup agent

`maguta ask` answers one question by calling the MCP tools through an Azure OpenAI deployment (set `MAGUTA_AZURE_OPENAI_ENDPOINT`, `MAGUTA_AZURE_OPENAI_API_KEY` and `MAGUTA_AZURE_OPENAI_CHAT_DEPLOYMENT`). The model only writes language; the claim ledger below checks every answer before it is shown. `--bundle` writes the question, tool calls and cited figures as W3C PROV, each figure pointing to the bundle of the analysis run that produced it.

With `--plan`, a LangGraph plan and execute graph first splits the question into at most five sub questions with dependencies (the decomposition method of my MSc thesis), answers each with the lookup agent using earlier verified answers as context, then combines them under the same checks. A refused step stops the run rather than letting later steps build on it.

## Claim ledger and freshness gate

An answer is split into sentences, and each sentence into clauses that end at a citation. Every number in a clause is bound to the figure cited at its end, and must be that figure's value (or a rounding of a decimal), a number in the figure's own row such as its period dates, or a threshold the question states. On top of that:

| Check | Catches |
|---|---|
| Value belongs to the cited figure | Matobo's 45.51% cited with Beitbridge's id |
| Place named matches the figure's place or market | "Matobo received 42.56%" with Beitbridge's figure |
| Year lies within the figure's period | an April 2022 price presented as 2026 (a question's year may be repeated only to deny it) |
| Unit and currency match | a price warning stated as a percentage, a USD price stated in ZWG |
| Quotations appear word for word in a passage cited in the same sentence | altered or misattributed quotes; ellipses are checked part by part |
| Paraphrases of a report are entailed by the cited passage | claims the passage does not make (judged by the chat model in one call) |
| Citations are figure or passage ids | snapshot or run ids used as citations |

Before the check, every decimal in a draft is shown to two places (0.6117 becomes 0.61; quotations and ids are left alone), so the number the reader sees is the number the ledger checks against its figure. A figure citation that supports nothing is dropped as well: its sentence states no number and its paragraph never names the figure's place (a district's phase cited after a list of other districts). An answer with no figure to cite, such as a list of districts without a classification, is labelled as such on the question page, which lists every lookup the answer made.

A sentence without its own citation borrows the next report passage cited in its paragraph; computed figures lend no citation, their id must follow the figure. A failing answer goes back to the model once. If the rewrite still fails, the outcome policy keeps whichever draft holds more verified sentences and removes the failing ones (repair, saying how many were removed), or refuses when nothing verifiable is left. A removed sentence takes with it any sentence that borrowed its citation.

The freshness gate gives each source a maximum age (prices and ALPS 3 months, rainfall 1 month, FEWS NET classifications and population 6 months, report passages 6 months, anything else 12). An older figure is not refused: the answer gains a caveat naming its period, unless its paragraph already states it. The outcome, every claim and every caveat go into the answer bundle as a `verify` activity in W3C PROV.

## Report search

FEWS NET's Zimbabwe and Malawi outlooks, outlook updates and key message updates are stored as snapshots like every other source (one source per country), then split into passages (whole paragraphs within one section, about 180 words) that keep their report, month, section, country and the places they name. `maguta index` embeds them with Azure OpenAI `text-embedding-3-large` (1,024 dimensions) and indexes them in Qdrant with a sparse BM25 vector as well; `search_reports` fuses the two rankings with reciprocal rank fusion and can filter by place (a district also matches its province), month and country (a place's own country, else the one asked for, else the home country). Passages are cited by `psg_` id, and the verifier refuses any quotation that is not word for word in a passage a tool returned. Report text is FEWS NET's, used under its [attribution policy](https://help.fews.net/fdp/data-and-information-use-and-attribution-policy); Maguta is not endorsed by FEWS NET.

Other agencies' reports come from the ReliefWeb API (an approved appname in `MAGUTA_RELIEFWEB_APPNAME`; one source per country, `reliefweb_zwe` and `reliefweb_mwi`): English situation reports, assessments, analysis and evaluations from January 2025, each stored as one JSON snapshot of its title, publisher, format, date and Markdown body. The body is split into sections at its headings and then into passages like FEWS NET's, and each passage records its **publisher** (WFP, IFRC, UNICEF and so on). Reports whose ReliefWeb page holds only a PDF's summary line (under 60 words) are left out, and so are FEWS NET's own reports republished there, since Maguta holds the originals. `search_reports` returns each passage's publisher and can keep one (`publisher="FEWS NET"`; passages indexed before the field existed count as FEWS NET's); the brief's outlook quotes FEWS NET only, so briefs are unchanged. The answer prompt attributes each quotation to its publisher, and the entailment check judges a passage under its own publisher. Each report is cited to its publisher and linked to its ReliefWeb page, under [ReliefWeb's terms](https://reliefweb.int/terms-conditions).

## Two countries

Maguta covers Zimbabwe and Malawi. Everything specific to a country (its P-code prefix, FAO area, bounding box, currencies, rainy season, FEWS NET national markets) lives in one registry, [`maguta.country`](src/maguta/country.py), so the pipeline has no country branches. Each country has its own warehouse (`maguta build --country MWI`), and both go into the one knowledge graph: P-codes and FEWS NET market ids start with the country code, so they never collide, and every analysis run records its country.

- **Zimbabwe's figures did not move.** Its runs carry no country parameter, so the graph rebuilt with Malawi holds every one of Zimbabwe's 573 figure ids, 7 runs and 13 snapshots unchanged; Malawi adds 596 figures, 6 runs and 10 snapshots (FAOSTAT snapshots are shared).
- **Malawi's rainy season starts in November**, so its season to date rainfall runs from 1 November; FEWS NET publishes no maize meal series for Malawi, so there is no maize meal forecast.
- **The home country.** A deployment has one (`MAGUTA_COUNTRY`, Zimbabwe by default). A question that names no country, and no place elsewhere, is about the home country; the list tools (`price_alerts`, `districts_at_phase`, `forecast_price`) keep to it unless asked for the other, and every figure carries its country code. The verifier counts a district's country as a place its figure is about, so "in Malawi, Balaka is in Phase 3" verifies and "in Zimbabwe, Balaka ..." does not.
- **Reports**: both countries' FEWS NET reports are in the one index (30 November 2026: 85 Zimbabwe reports, 1,165 passages; 84 Malawi reports, 1,054 passages, from July 2019), with ReliefWeb's (7 December 2026: 66 Zimbabwe reports, 158 passages; 61 Malawi reports, 180 passages). Each passage records its country, and a search keeps to one; passages indexed before the country field existed count as Zimbabwe's, so an older index still works. FEWS NET refuses two Malawi pages (403: the outlook updates of December 2021 and August 2025); the fetch records them and goes on.

## Price forecasts

`maguta forecast backtest` runs a rolling origin backtest of three models on monthly USD retail prices of white maize grain (24 markets and the two national averages) and maize meal (the two national averages): naive (the last price), seasonal naive (the same month a year before) and one global LightGBM model per horizon on log price ratios, refitted every month on data observed by then. Horizons are 1, 2 and 3 months.

- **Intervals:** split conformal, from each model's own earlier errors. National averages and local markets are calibrated apart, and no interval is issued before 20 errors exist.
- **Scoring:** MASE, sMAPE, MAE against a reference, and the empirical coverage of the 80% and 95% intervals. A point counts only where every model compared could forecast it.
- **Output:** the report, ending in a model card, goes to `eval/reports/forecast_backtest_v1.md`, and every forecast to the matching `.jsonl`. Two runs give identical files.

**Forecasts in answers.** The `forecast` analysis runs the same backtest, picks a model per product, horizon and kind of series (on local markets naive wins at every horizon), and forecasts from the newest observed month.
- **Results:** each forecast is stored as five Results, the point and the bounds of its 80% and 95% intervals, each with its own `output_id`. They go into the graph with the other runs, attached to their market, and their bundles replay like any other figure.
- **Tool:** `forecast_price(product, pcode)` returns them for a place, a province or a FEWS NET market id.
- **Answers:** they must call them forecasts, name the target month and cite every bound, so the claim ledger checks each number. They say what an 80% interval means instead of naming the model.

## Observed prices

ALPS readings and forecasts say how unusual a price is or where it may go; neither says what maize costs. The `prices` analysis ([`maguta.analytics.prices`](src/maguta/analytics/prices.py)) stores the observed level: the mean collected retail price of a market in a month, in USD/kg, for the last 24 months up to the newest month any market reports, located like an ALPS reading. White maize grain and maize meal; 880 Results over both countries (of 2,057 in the graph).

- **Tool:** `market_prices(market, product, since, until)` takes a market id, a market name, or a place (a country gives its national averages, a district its markets). For each market it returns the months oldest first and points at the first, last, lowest and highest month, each a stored figure with its own id: picking, not computing.
- **Beside each warning:** every `price_alerts` row carries the observed price of its market and month as its own figure, so an answer can say what the price was as well as how far it sits above trend.
- **False premises about prices.** Asked why prices in Mzuzu halved in 2026, the first pilot answer was a refusal. With the series held, the answer corrects the premise with the January and October prices, each cited.

## Briefs

`maguta brief` composes a country's food security brief from the graph and the report index (`--country MWI` for Malawi; Zimbabwe by default), and writes it to `data/briefs/<country>-<month>/`:

- **`index.html`:** one self-contained page in the Olive Grove design. Hovering over or focusing any number opens its lineage: value, indicator, period, place, method, source snapshots and the provenance bundle of the run that made it.
- **`brief.pdf`:** two A4 pages plus a lineage table, printed with the Edge or Chrome already on the machine.
- **`summary.txt`:** under 600 characters, for messaging apps.
- **`bundle.json`:** the brief and its W3C PROV.

The brief is written by code, not by a language model.
- **Sentences:** every sentence is a template.
- **Numbers:** every number is a stored Result, or a count derived from Results by a stated rule. A derived count lists the Results it counts.
- **Report text:** appears only as verbatim FEWS NET key messages, attributed with the report's month.
- **Check:** before the brief is written, every number shown is checked against its figure's value, and every count against the figures it counts.
- **Replay:** `maguta replay data/briefs/<brief>/bundle.json` reruns every analysis the brief's Results came from on their pinned snapshots, recomputes each count, and finds each quoted passage in its stored report. All five briefs composed so far replay completely ([brief_replay_v1.md](eval/reports/brief_replay_v1.md)).

Examples: [Zimbabwe](examples/briefs/zimbabwe-2026-11/) and [Malawi](examples/briefs/malawi-2026-12/). `--as-of YYYY-MM-DD` composes a brief as of a past date, so an example can be regenerated without moving its month.

- **Need before exposure.** The brief opens with FEWS NET's national estimate of people in need of food assistance (IPC Phase 3 or worse), both bounds of each published range, for the current situation and the projection (the `need` analysis, [`maguta.analytics.need`](src/maguta/analytics/need.py)). The count of people living in districts with a zone in Phase 3 or above follows, labelled as exposure: it counts everyone in such a district, not only those in need. The first briefs showed exposure alone, and a reviewer pilot read it as need.
- **One country per brief.** Every lookup the brief makes names its country. Before it did, the Zimbabwe brief composed from the two country graph took in Malawi's districts (116 classified instead of 84, 49 Malawi figures); no brief was published that way. A test composes both briefs from a fake two country graph.
- **What differs by country** lives in the country registry: the season's dates come from the rainfall figures (Malawi's season starts in November), the February to May projection is called the peak of the lean season only for Zimbabwe, and each country's note on its price figures. Malawi's national maize price has no ALPS reading or forecast, so its brief shows no forecast.
- **Dated by its data.** A brief is titled by the month of FEWS NET's current situation and opens with what each source covers (classifications, prices, rainfall) and the day it was composed; every scenario period in the text is read from its figures. The pilot's Malawi brief had been titled December 2026 over October data.
- **Prices as a reader needs them.** Observed prices come first: each national average against the same month a year earlier, and the range across local markets with a counted total. ALPS warnings follow, with the scale explained once, the markets in stress or worse named (up to five) and the rest counted as normal. Forecasts give each month's point and 80% interval under one sentence on what the interval means; the model chosen stays in the figure's lineage.
- **Lineage in words.** Cards and the lineage table name what each figure is ("Highest livelihood zone phase in the district, current situation") above its indicator key, and list each source once, by its title, under the table.

## Web service

**Live demo:** [ca-maguta.happymeadow-9ab0a8a5.eastus2.azurecontainerapps.io](https://ca-maguta.happymeadow-9ab0a8a5.eastus2.azurecontainerapps.io). It scales to zero when idle, so the first visit after a quiet spell waits about a minute for the three containers. The question page wakes the app on arrival (it polls `/readyz` and says it is starting), and a question whose connection drops while the app wakes is sent once more. For review sessions, `infra/review_window.sh open` keeps one replica running and `close` lets it scale to zero again; the Bicep parameter `minReplicas` sets the same at deploy time.

`maguta serve` (with `uv sync --extra serve`) runs the public face of Maguta:

- **`/`:** the question page, in the Olive Grove design. An answer shows its outcome (verified, repaired or refused), every cited figure opens its lineage on hover or focus, and the answer's provenance bundle downloads as JSON. A link such as `/?q=maize+price+alerts` asks the question on load.
- **`/api/ask`:** the same as JSON: answer, outcome, cited figures, problems, removed sentences, caveats, planner steps, tokens and the bundle. The schema is at `/api/docs`.
- **`/brief`:** the current brief, with `/brief/brief.pdf`, `/brief/summary.txt` and `/brief/bundle.json`.
- **`/healthz` and `/readyz`:** the process is up; the graph answers and a model is configured.

Each question costs model tokens, so the service limits them: 4 questions a minute per client address, 300 a day in total, and 300 characters per question. Change these with `MAGUTA_API_QUESTIONS_PER_MINUTE`, `MAGUTA_API_QUESTIONS_PER_DAY` and `MAGUTA_API_QUESTION_MAX_CHARS`. The counters are kept in memory, which is exact for a single replica.

The [Dockerfile](Dockerfile) builds the service image with the example brief. Neo4j, Qdrant and the model are reached over the network, configured by the same `MAGUTA_` variables. `infra/deploy.sh` builds and pushes the images; a build behind an HTTPS inspecting antivirus or proxy needs it switched off for the build.

## Tracing

With `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (or `LANGFUSE_HOST`) set, every question becomes one Langfuse trace. Each model call is a generation with its tokens, and each tool call is a span with its arguments. The planner's steps and the entailment checks nest under the question. The trace is scored with whether the answer was verified and with its outcome, so cost, latency and accuracy can be read per answer. `maguta ask` prints the trace link. Without the keys, tracing is off and nothing changes.

## MCP tools

`maguta mcp` exposes read only tools to any MCP client: `find_place`, `get_figures`, `price_alerts`, `market_prices`, `forecast_price`, `districts_at_phase` (which also names the districts left unclassified), `graph_query`, and `search_reports` when an embedding deployment is configured (Cypher, checked against the graph schema and run in a read transaction). Every figure a tool returns carries its `output_id`, the bundle of the run that produced it, and the source snapshots it was derived from, so `maguta replay` can reproduce it. To use the tools from Claude Desktop or another client:

```json
{
  "mcpServers": {
    "maguta": { "command": "uv", "args": ["run", "--directory", "/path/to/maguta", "maguta", "mcp"] }
  }
}
```

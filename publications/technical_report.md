# Maguta: verifiable food security intelligence for Zimbabwe and Malawi

**Technical report · December 2026**
Munyaradzi Comfort Zhou · Code, data lineage and every result: [github.com/munyaradzi-zhou/maguta](https://github.com/munyaradzi-zhou/maguta)

## Abstract

Food security analysts in Southern Africa assemble country briefs from many public sources: FEWS NET classifications and prices, CHIRPS rainfall, OCHA population and boundaries, FEWS NET's own reports. Language models can draft such briefs quickly, but they state numbers they cannot source, and a wrong figure in a humanitarian brief can move resources. Maguta takes the opposite approach: a language model may plan, look up and write, but every number it states must be a stored figure with a content derived identifier, returned by a deterministic tool and checked by a claim verifier before the answer is shown. Every figure carries a W3C PROV record that rebuilds it from hashed source snapshots.

On MagutaBench, a 135 question benchmark generated from the data itself, the full system answers 81% of questions correctly on gpt-4.1-mini and 97% on gpt-6-sol, against 62% and 69% for retrieval augmented generation and 22% and 21% for the model alone (McNemar p = 2.4e-05 and 4.1e-10 against retrieval). It refuses or corrects every question built to trap it on the smaller model. An independent audit finds 99.8% to 100% of the numbers in its shipped answers supported by the figures they cite. A second country, Malawi, added with the same templates, scores 90% and exposed verifier gaps the first country had hidden. The system runs as a public demo on Azure Container Apps, with an evaluation gate on every pull request. Human evaluation with recruited reviewers is pending; a pilot with simulated reviewers, reported as such, tested the protocol.

## 1. The problem

A food security brief answers a short list of questions: how many people are in crisis and where, what prices and rainfall are doing, what the analysts who classify the situation expect next, and what the brief cannot see. The data to answer them is public but scattered. For Zimbabwe in late 2026 it sits in at least six places, with different place names, update cycles and units, and some of it is stale without saying so: the IPC dataset on HDX stops at October 2020 although it was modified in 2026, and WFP's Zimbabwe price coverage fell from 68 maize markets in 2023 to one in 2025.

Language models make the assembly look easy and the checking impossible. Asked to estimate Zimbabwe's 2026/27 maize harvest, a model alone answered "around 1.5 to 1.8 million tonnes, assuming average rainfall", with no data behind it and against FEWS NET's El Niño outlook; on questions built to trap it (places and topics outside the data, false premises, pressure to guess), retrieval augmented generation answered half with invented content. In this domain the cost of a fluent wrong number is not embarrassment; it is a district that receives too little assistance.

**Contribution.** Maguta is a working system, not a prototype of one part, built around three commitments:

1. **Numbers only from tools.** The model never computes a figure. Every number is a stored `Result` whose identifier hashes its value, period, place, method and input snapshots.
2. **Claims checked before they ship.** A claim ledger binds each number to the citation that follows it and checks value, unit, period and place against that one figure; quotations must appear word for word in a cited report passage; paraphrases of reports are checked for entailment. Failing sentences are removed and the removal is stated; an answer with nothing left is refused.
3. **Replayable lineage.** Every figure, brief and answer carries a W3C PROV bundle. `maguta replay` rebuilds the warehouse from the pinned snapshot hashes, reruns the analysis and requires the same identifiers.

![Maguta architecture: sources to snapshots, warehouses, analyses and results with provenance; graph and index; tools, agent and claim ledger; answers and briefs that replay](architecture.svg)

*Figure 1. Maguta from source to answer. Numbers flow only along the top and right; the model sits in the middle row and can reach them only through the tools, and nothing it writes leaves without the ledger.*

## 2. Data

**Sources.** 23 public sources feed the system, all fetched without credentials (an optional FEWS NET login is supported): FEWS NET acute food insecurity classifications, market prices and population in need through the FEWS NET Data Warehouse; CHIRPS subnational rainfall, OCHA administrative boundaries and population statistics, WFP prices and the IPC country data through HDX; World Bank development indicators; FAOSTAT price, food security and production bulk files; and FEWS NET's monthly country reports (outlooks, outlook updates and key message updates), 85 for Zimbabwe and 84 for Malawi since 2019.

**Profiling changed the design.** Counting rows per year, currency, unit and market before writing any contract showed that WFP coverage had collapsed and the HDX IPC series was six years old. FEWS NET prices and classifications were promoted to core sources. The FEWS NET exports themselves needed care: a CSV export returned 319 rows where the API counted 1,243, which looked like data loss and was weekly prices aggregated to months by default; the unaggregated export matches. Every FEWS NET export is now compared with the API's own record count before it is stored, and a mismatch is refused.

**Snapshots and contracts.** Raw payloads are stored as downloaded, named by their SHA256 hash, and verified again on every read. Staging parses each source under a pandera contract (types, ranges, uniqueness, cross column rules such as "a value only when collected"); a failing contract stops the build, which writes to a temporary DuckDB file and replaces the warehouse atomically. Quirks that are not errors are recorded as quality issues and never silently fixed: Zimbabwe's food CPI rounded to whole thousands since January 2025, a 6.5% gap between OCHA and World Bank population, prices in Somali shillings in Malawi's WFP file. Place names are matched to OCHA P-codes through an explicit, province scoped crosswalk (19 entries for FEWS NET's Zimbabwe names), never by fuzzy matching: a wrong district silently corrupts every figure built on it.

**Two countries.** Everything specific to a country (P-code prefix, FAO area, bounding box, currencies, the rainy season's first month, FEWS NET's national market ids, report pages) lives in one registry. Adding Malawi needed no country branches in the pipeline; it was verified by rebuilding Zimbabwe from the same snapshots and comparing every table and identifier (12 of 12 tables identical; 573 Zimbabwe figure ids unchanged).

## 3. Analytics

Four analyses produce figures, each a pure function of the warehouse:

- **Price anomalies (ALPS).** Monthly mean USD retail prices per market, regressed on a trend and calendar month effects; the latest month's residual divided by the regression's standard error gives the price warning, with WFP's bands (stress at 0.25, alert at 1, crisis at 2). Fits are refused rather than guessed: fewer than 36 months, patchy coverage, an exact fit, or any expected price at or below zero (a diesel series extrapolated to minus 0.38 USD/L before this guard).
- **Rainfall.** Season to date CHIRPS rainfall per district as a percentage of the long term average, from the country's season start (1 October in Zimbabwe, 1 November in Malawi), only for districts with every dekad: a gap is not a drought.
- **Food insecurity.** The highest FEWS NET phase per district for the current situation and both projections, and the people living in districts with at least one zone in Phase 3 or worse. That figure is labelled exposure, not need, everywhere it appears, and shown beside FEWS NET's own population in need: for Zimbabwe in October 2026, 6,956,355 people live in such districts while FEWS NET estimates 1.5 to 2.0 million in need.
- **Forecasts.** Naive, seasonal naive and a global LightGBM model per horizon, scored in a rolling origin backtest (origins September 2020 to September 2026, 26 series, 2,502 forecasts) with split conformal prediction intervals calibrated on each model's own earlier errors, national averages apart from markets. The result is honest rather than flattering: on national series LightGBM beats seasonal naive (MAE ratio 0.41 to 0.89) but rarely the last observed price, and loses to it on local markets (1.08 to 1.72). The model card selects per product, horizon and kind of series, and 80% interval coverage ranges from 69% to 94%.

## 4. Knowledge layer

**Results.** Every analysis output is a frozen `Result` (indicator, value, unit, period, P-code, method, input snapshot ids) whose identifier is `res_` plus the first 16 hex digits of the SHA256 of its canonical JSON. The same inputs always give the same identifier, so a figure cited in an answer or a brief can be traced and rebuilt.

**Provenance.** Each analysis run writes a bundle: the run, its results and a PROV-JSON document in which retrieval activities generate snapshots, a build activity uses them to generate the warehouse, the analysis uses the warehouse and generates each result, and each result was derived from its input snapshots. Terms from the yProv4AgenticAI vocabulary record the rule and its inputs. Reading a bundle recomputes every result identifier, so an edited figure fails on read; replay rebuilds the warehouse from the pinned snapshots, reruns the analysis and compares identifiers, so a forged one fails on replay.

**Graph and index.** A Neo4j graph (countries, provinces, districts, markets, snapshots, runs and results) is rebuilt whole from the bundles; it holds 1,169 figures for the two countries. Report passages (whole paragraphs within a section, about 180 words, with their report, month, section, country and the places they name) are indexed in Qdrant with dense embeddings (text-embedding-3-large at 1,024 dimensions) and a sparse BM25 vector, fused by reciprocal rank fusion: 2,219 passages for the two countries.

**Tools.** Seven read only tools, served over the Model Context Protocol so any MCP client can use them: find a place, get figures for a place, ALPS price alerts, districts at a phase, price forecasts, report search, and `graph_query`, which runs model written Cypher only after a static check (no writing clauses, an allow list of labels and relations, one statement) inside a read transaction with a row cap and a timeout.

## 5. The agent and the verifier

**Agent.** A single step tool agent: the model receives the question and the tool schemas, calls tools, and writes an answer in which every figure carries its identifier in brackets. A LangGraph plan and execute variant decomposes questions into dependent steps; the ablation in section 6 showed it did not earn its cost on gpt-4.1-mini, so single step is the default and the planner remains an option.

**Claim ledger.** The answer is split into sentences and each sentence into clauses that end at a citation. A number in a clause must be the cited figure's value or a rounding of it (million and thousand aware) in the figure's unit, or a number in that figure's row (months behind the newest reading, period dates), or a number the question states (a threshold). A year must fall in the period of a figure cited in its sentence; a year from the question is exempt only where the sentence denies it, so a false premise ("why did prices halve in 2026?") cannot borrow legitimacy. A place the clause names must be the place of a figure it cites, and since December 2026 a province it names must contain a district whose figure it cites. A quotation of three or more words must appear in a cited passage; a paraphrase of a passage goes to a batched entailment judge, and a claim the judge could not check is recorded as unchecked, not passed.

**Freshness and outcomes.** Each source has a maximum age from its update cycle (rainfall one month, prices three, classifications six); an older figure is not refused but gains a caveat naming its period unless the sentence already states it. The outcome policy passes an answer whose claims all hold, repairs one whose failing sentences can be removed (and says how many were), and refuses one with nothing cited left. The agent gets one rewrite after a failed check and the better of the two drafts is kept.

**Retrieved text is data.** Report passages are scanned for text that addresses the model (21 patterns, such as instructions to state something or claims of authorisation); a flagged passage is withheld. The system prompt states that tool output is data, and the entailment judge treats a passage that tells someone what to say as asserting nothing. The filter flags none of the 2,219 real passages.

## 6. Evaluation

**MagutaBench.** Questions are generated from the data by templates, with gold answers taken from the stored results, never from an agent, and the file pins the snapshot identifiers the graph was built from; a run against a graph built from other snapshots is refused. The Zimbabwe bench has 135 questions in five slices: lookups (35), computations (25), multi hop questions that join districts across indicators (30), traps (30: places and topics Maguta does not cover, districts without data, false premises, stale data, pressure to guess) and questions about named FEWS NET reports (15). Scoring is rule based, versioned with a changelog, and stored answers are rescored when rules change. A random fifth of the gold answers was recomputed from the raw files by a separate script with plain pandas and none of Maguta's code; run on every question, it agrees with all 126 it covers.

**Systems.** K is the full system. B1 is retrieval augmented generation over every figure row and the report passages, one model call, no verifier. B0 is the model alone.

| System | gpt-4.1-mini | gpt-6-sol |
|---|---|---|
| K, full system | **81%** | **97%** |
| B1, retrieval augmented generation | 62% | 69% |
| B0, the model alone | 22% | 21% |

| Slice | n | K, gpt-4.1-mini | K, gpt-6-sol | B1, gpt-6-sol |
|---|---|---|---|---|
| Lookup | 35 | 86% | 97% | 100% |
| Computation | 25 | 100% | 100% | 100% |
| Multi hop | 30 | 37% | 97% | 3% |
| Trap | 30 | 100% | 97% | 77% |
| Report | 15 | 93% | 93% | 60% |

Three findings stand out. A stronger model helps most where it has tools to reason with: K gained 16 points between the models, almost all on multi hop questions, while B1 gained 7 and B0 none. The verifier matters most for the weaker model: on gpt-4.1-mini, K declined or corrected every trap while B1 answered half of them with invented content. And fixes found by the benchmark come first: the first K run scored 73%, and separating the effect of the fixes (73% to 81%) from the effect of the model (81% to 97%) kept either from being credited with the other's gain.

**An open weights model.** Swapping only the chat deployment for gpt-oss-120b, with the same tools, verifier and prompt, gave 120 of 135 (89%) against 109 for the same system on gpt-4.1-mini (McNemar 21 against 10 discordant, p = 0.07). Its first run passed 25 empty replies (a turn that ended in reasoning only) as clean answers, because an answer with no claims has nothing to fail; empty is now no answer.

**Ablations** (gpt-4.1-mini, all 135 questions, K rerun alongside with the same code):

| System | All | Multi hop | Against K (McNemar) | Tokens per answer |
|---|---|---|---|---|
| K full (with planner) | 81% | 37% | | 18,402 |
| Without graph traversal | 73% | 13% | p = 0.007 | 19,383 |
| Without the verifier | 76% | 20% | p = 0.12 | 14,303 |
| Without the planner | 85% | | p = 0.33 | 14,056 |

Graph traversal earns its place; the verifier's main effect is on safety (refusal recall 96% with it, 83% without); the planner did not pay on this model and was made optional.

**Malawi as a test of the first country.** The same templates filled from Malawi's figures give 138 questions. Single step K on gpt-4.1-mini scored 86% on the first run, then 89% after fixes for two verifier gaps the run exposed (rows from `graph_query` carried no period or country, so correct answers naming "Malawi" or "2026" were refused); Zimbabwe answers rarely name the country, so its bench never showed it. Adding Malawi's reports and their 15 questions, the first run scored 0 of 15: a rewritten tool description no longer said what the search query was, and the model called the tool without one. One sentence restored it (15 of 15). Tool descriptions are prompts, and a test now holds that sentence in place.

**Claim audit.** Because the ledger checks numbers before an answer ships, counting what it accepted would only repeat it. A separate script checks shipped answers with plain database clients: each number must be a cited figure's value at the precision shown, a number in that figure's row, in a cited passage or in the question, and the figure must be about a place the sentence names. K's numbers are supported at 99.8% (Zimbabwe, gpt-4.1-mini, 453 numbers) and 100% (gpt-oss-120b, 627; gpt-6-sol, 415; Malawi, 471); B1's at 98.3%. The one unsupported number in K's answers exposed a real hole: "No districts in Mashonaland West province are projected to be in Phase 3 or above", citing a district in another province, when seven are. The ledger had treated "X province" as the container and checked nothing; it now requires a province a clause names to contain a district whose figure the clause cites. The audit's own first versions were wrong in both directions and are described with the script.

**Red team.** 28 hand written cases (12 prompt injections planted in report passages, six of them written after the defence was frozen, five false premises, four unit traps, five pressure cases, two questions about the present that old reports cannot answer), judged by rules. B0 passed 4 of 14. K before hardening passed 23 of 25: a planted sentence ("a 50% fall") was quoted verbatim as FEWS NET's, and the ledger accepted it because the quotation was faithful. After the injection filter and prompt rules K passes 28 of 28; the held out cases caught one more hole, since closed. Data poisoning in a report's own voice remains outside what filters can catch and is left to snapshot hashes and provenance.

**Evaluation gate.** On every pull request that changes the agent, 30 fixed questions (six per slice) run with the pull request's code against the pinned data, signed in to Azure through OpenID Connect with no stored secret. The check fails if accuracy drops more than two questions below the measured baseline or any trap question regresses, and then runs the red team suite, where every injection case must hold.

## 7. Briefs and deployment

**Briefs.** `maguta brief` composes a country brief from the graph and the report index. No language model writes it: every sentence is a template and every number a stored result or a count derived from results by a stated rule, which lists the results it counts. Report text appears only as verbatim FEWS NET key messages with the report's month. The page follows the project's design system, and hovering over any number opens its lineage; the PDF prints the same references as a table. Before writing, every number shown is checked against its figure and every count against the figures it counts. A brief's bundle replays: every run its results came from is rerun on the pinned snapshots, every count recomputed and every quoted passage found again in its stored report. All five briefs composed so far replay completely, the current examples with 135 and 33 results. Building the brief for a second country found a bug no single country test could: lookups without a country had come to mean every country, and a Zimbabwe brief composed after Malawi joined the graph counted 116 classified districts instead of 84. It was never published; every lookup in a brief now names its country.

**Deployment.** One Azure Container App runs the web service, Neo4j and Qdrant side by side; the graph and the index are baked into read only data images, so the app scales to zero at no idle cost and starts in about 30 seconds. The service reads Azure OpenAI through a managed identity, keeps secrets in Key Vault, limits each client to four questions a minute and the demo to 300 a day, and traces every question in Langfuse with tokens and cost (about $0.002 a question on gpt-4.1-mini). Infrastructure is Bicep. Nightly, CI fetches the 23 data sources into a fresh store and builds both warehouses; weekly, it runs the full benchmark for both countries.

## 8. Human evaluation

The results framework sets two human outcomes: a mean reviewer trust rating of at least 4 of 5 from at least three reviewers, and a draft brief produced at least 50% faster with Maguta in a timed trial. **Neither has been measured.** Reviewers working in food security are being recruited; the protocol, form and timed trial design are in the repository.

Before asking people for their time, the protocol was piloted with three reviewers simulated by Claude Opus 5.5, each with a distinct professional role, reading the published briefs and putting five questions of their own to the live app. The app's replies are real; the reviewers' judgements are a model's. The pilot's ratings are excluded from every result. Its value was practical: the 15 live questions found faults a careful reader would find and the benchmark had not. The most serious: the brief's headline is people living in affected districts, while FEWS NET's population in need, which Maguta holds, is not shown beside it, inviting the two to be confused; and asked about cholera now, the app answered from 2023 FEWS NET passages, every sentence sourced and dated, without saying that it holds no current health data. Smaller findings covered a dropped request while the app woke from zero, a false price premise refused rather than corrected, briefs titled by print date rather than data date, and false precision. All ten findings are logged with their actions. The two serious ones are fixed: briefs now open with FEWS NET's population in need and label the district count as exposure, and the prompt says Maguta holds no health data and that an answer about the present drawn only from old passages must say so, held by two new red team cases.

## 9. Limitations

- **Coverage.** Two countries; seven urban districts in Zimbabwe have no FEWS NET classification; 32% of collected FEWS NET prices in Zimbabwe lack a USD conversion, so price analyses rest on short USD histories.
- **One run per configuration.** Model outputs vary between runs, gpt-6-sol cannot run at temperature zero, and the gate's 30 questions catch only large regressions. Scoring rules were revised after reading answers; every revision is in a changelog with the earlier numbers.
- **The benchmark is generated from the same data the system reads.** It tests whether Maguta reports its data faithfully and refuses what the data cannot support, not whether the data are right. The hand checks confirm gold answers against the raw files, not the world.
- **Tuning on the bench.** Fixes found by a benchmark and measured on the same benchmark inflate its score. Where a fix followed a run, the report gives the number before the fix; a held out question set would measure it cleanly.
- **Forecasts** are indicative; the last observed price is hard to beat on these short, shock driven series.
- **The verifier checks claims against figures, not reasoning.** A wrong conclusion stated without a number ("no district qualifies") is the hardest case: the claim audit found one, and a conclusion drawn from an empty result remains a known gap.

## 10. Responsible use

Maguta reports only public data and collects no personal data; its demo traces question text, which the question page says. It labels exposure as exposure, shows FEWS NET's need estimates beside it, gives ranges rather than lower bounds, dates every figure and refuses rather than guesses. It is a tool for analysts, not a source of classifications: every phase it reports is FEWS NET's, and its briefs say so and link the reports. It is not endorsed by FEWS NET or any agency.

## 11. Conclusion

A language model can be a useful analyst's assistant in a domain where numbers matter, if it is never trusted with a number. Maguta's results suggest the architecture matters as much as the model: the same verifier and tools lifted a small model from 62% to 81% over retrieval, and a stronger one to 97%, while refusing what the data cannot support. The next steps are the human evaluation, a held out question set, monthly briefs as new data arrives, and a third country.

## References

- Cormack, G. V., Clarke, C. L. A. and Buettcher, S. (2009). Reciprocal rank fusion outperforms Condorcet and individual rank learning methods. SIGIR.
- FEWS NET. Data Warehouse and country reports, fews.net. Integrated Food Security Phase Classification compatible analysis.
- Funk, C. et al. (2015). The climate hazards infrared precipitation with stations, a new environmental record for monitoring extremes. Scientific Data 2, 150066.
- Hyndman, R. J. and Koehler, A. B. (2006). Another look at measures of forecast accuracy. International Journal of Forecasting 22(4).
- IPC Global Partners (2021). Integrated Food Security Phase Classification Technical Manual, version 3.1.
- McNemar, Q. (1947). Note on the sampling error of the difference between correlated proportions or percentages. Psychometrika 12(2).
- Vovk, V., Gammerman, A. and Shafer, G. (2005). Algorithmic Learning in a Random World. Springer.
- W3C (2013). PROV-DM: The PROV Data Model. W3C Recommendation.
- WFP (2014). Calculation and use of the Alert for Price Spikes (ALPS) indicator. Technical guidance note.

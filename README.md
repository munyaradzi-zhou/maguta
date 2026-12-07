<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/maguta-logo-on-dark.svg">
    <img src="assets/brand/maguta-logo-color.svg" alt="Maguta" width="320">
  </picture>
</h1>

**Food security intelligence for Zimbabwe and Malawi that can be audited: every number traced, every claim checked, and a refusal when the evidence is not there.**

Language models can draft food security analysis in seconds, and they invent numbers when they cannot find them. In a brief that guides assistance, an invented figure is not a cosmetic error. Maguta lets a model plan, look up and write, but never trusts it with a number.

*Maguta* is Shona for plenty: having enough food to be satisfied.

**[Live demo](https://ca-maguta.happymeadow-9ab0a8a5.eastus2.azurecontainerapps.io)** · Example briefs: [Zimbabwe](examples/briefs/zimbabwe-2026-11/) · [Malawi](examples/briefs/malawi-2026-12/) · [Results framework](Documents/maguta-results-framework.pdf) (3 pages)

## How it works

- **Numbers come from code.** Every figure is a stored result of a deterministic analysis, with an id that hashes its value, period, place, method and source data. The model reaches figures only through read only tools.
- **Claims are checked before release.** A claim ledger binds each number to the figure it cites and checks value, unit, period and place; quotations must appear word for word in a cited report. Failing sentences are removed, or the answer is refused.
- **Stale or missing data is said, not hidden.** Every figure is dated, old figures carry a caveat, and questions the data cannot answer are declined.
- **Everything replays.** Figures, answers and briefs carry W3C PROV records; `maguta replay` rebuilds them from fingerprinted copies of the source data.

Data come from 23 public sources: FEWS NET, CHIRPS rainfall, OCHA boundaries and population, WFP, the World Bank and FAOSTAT. Report text comes from FEWS NET and, through ReliefWeb, from WFP, IFRC, UNICEF, IOM and other agencies. Details in [ARCHITECTURE.md](ARCHITECTURE.md).

## Results

On MagutaBench, 135 questions generated from the data with gold answers from the stored results:

| System | gpt-4.1-mini | gpt-6-sol |
|---|---|---|
| **Maguta** | **81%** | **97%** |
| Retrieval augmented generation | 62% | 69% |
| The model alone | 22% | 21% |

- **Traps:** every question built to trap it (missing data, false premises, pressure to guess) refused or corrected on gpt-4.1-mini, where retrieval answered half with invented content.
- **Claim audit:** 99.8% to 100% of the numbers in released answers backed by the figures they cite, checked by independent code.
- **Second country:** Malawi, added with the same templates, scores 90%.
- **Red team:** 28 of 28 cases held, including 12 prompt injections planted in report passages.

Method, ablations, open weights results and limitations: [eval/README.md](eval/README.md). Human evaluation with practitioners is in progress ([protocol](eval/human/)).

## Quick start

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync
cp .env.example .env              # Neo4j password; Azure OpenAI for questions
uv run maguta fetch               # every public source into data/snapshots
uv run maguta build               # contracts and warehouse (add --country MWI)
docker compose up -d neo4j qdrant
uv run maguta graph && uv run maguta index
uv run maguta ask "Which districts in Malawi are in Phase 3 or above?"
uv run maguta brief --country MWI
```

Full commands, tests and deployment: [DEVELOPMENT.md](DEVELOPMENT.md).

## Documentation

| | |
|---|---|
| [Technical report](publications/technical_report.md) ([PDF](publications/technical_report.pdf)) | the system, its evaluation and its limits, in 8 pages |
| [Policy brief](publications/policy_brief.md) ([PDF](publications/policy_brief.pdf)) | the situation in Zimbabwe and Malawi, and what verifiable AI means for food security analysis |
| [Architecture](ARCHITECTURE.md) | each component: agent, claim ledger, report search, forecasts, briefs, web service, MCP tools |
| [Evaluation](eval/README.md) | every result and how it was measured |
| [Development](DEVELOPMENT.md) | setup, commands, tests, deployment |
| [Blog post](publications/blog_post.md) | *Never trust a language model with a number* |

## Data and licence

Classifications, prices and report text are FEWS NET's, used under its [attribution policy](https://help.fews.net/fdp/data-and-information-use-and-attribution-policy); rainfall is CHIRPS via WFP and HDX; boundaries and population are OCHA's. Maguta is not endorsed by FEWS NET or any agency. Code under the [MIT licence](LICENSE).

**Author:** MCZ · [portfolio](https://munyaradzi-zhou.github.io/portfolio) · [GitHub](https://github.com/munyaradzi-zhou)

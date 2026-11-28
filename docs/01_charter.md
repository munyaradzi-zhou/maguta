# 01 Charter

## Problem statement

A food security brief for one country brings together five or more sources, each with its own format, update cycle and geography:

- market prices
- IPC phase classifications
- seasonal rainfall
- crop production
- narrative situation reports

Analysts spend much of their time collecting and reconciling these sources before any analysis begins.

Large language models can draft text quickly, but they also produce plausible figures that no source contains. In a food security brief, a wrong figure for the population in IPC Phase 3 or above, or for a maize price increase, can change targeting and funding decisions. **Maguta exists to show that generative AI can be used here only if every figure it outputs can be proven.**

## Users

| User | Need | What Maguta gives them |
|---|---|---|
| Food security analyst (primary) | Answer specific questions fast; draft a monthly country brief | Question answering and brief drafts, with each figure linked to its source |
| Programme officer or country director | A short, trustworthy picture of the situation | A two page brief and a messaging length summary, with uncertainty stated plainly |
| Researcher or auditor | Check how a statement was produced | A replayable W3C PROV record for every answer and brief |

## Scope

**Version 1 (Zimbabwe)**
- Geography: national, province (admin 1) and district (admin 2) where the data allows, using OCHA P-codes.
- Indicators:
  - staple food prices (maize grain, maize meal) and ALPS price alerts
  - IPC current and projected phases with population figures
  - seasonal rainfall anomaly against the long term average
  - national crop production
- Documents: situation reports and food security outlooks covering Zimbabwe.
- Outputs:
  - question answering
  - a monthly country brief (web, PDF, text summary)
  - a maize price forecast with intervals

**Version 2 (extensions)**
- Malawi, Mozambique (Portuguese outputs) and Madagascar (French outputs).
- Cross country comparison questions.

## Non goals

- Maguta is not an early warning authority and does not replace IPC analysis or official statistics.
- It handles no personal or household level data. It uses aggregate public data only.
- It does not make recommendations on targeting or allocation. It informs the analyst, and the analyst decides.

## Success criteria

| Criterion | Measure | Target |
|---|---|---|
| Factual integrity | Share of numeric claims bound to a tool output and verified | ≥ 99% |
| Honest refusal | Correct refusals on MagutaBench trap questions | ≥ 90% |
| Accuracy | Answer accuracy against plain LLM and vector RAG baselines | Statistically significant gain |
| Traceability | Briefs with a complete PROV record that replays to identical numbers | 100% |
| Forecast honesty | MASE against seasonal naive; empirical coverage of 80% intervals | MASE < 1; coverage 75 to 85% (if MASE ≥ 1, this is reported, not hidden) |
| Usefulness | Mean practitioner rating on usefulness and trust (1 to 5) | ≥ 4 from at least three external reviewers |
| Operability | Nightly ingestion, CI evaluation gate, public demo online | All in place by week 9 |

## Principles

1. Numbers come from code; language comes from the model.
2. Prefer refusal to a guess.
3. State uncertainty in the brief, not in a footnote.
4. Every design claim in this repository is backed by a test or an evaluation.

# 06 Results framework

Maguta is managed like a development intervention, with a theory of change and a logframe. The indicators below are tracked in the repository and reported at the end of the build.

## Theory of change

**If** food security analysts have figures they can verify, drawn from all major public sources and assembled within minutes,
**and** every figure can be traced and replayed,
**then** they can produce reliable briefs faster and spend their time on analysis rather than collection,
**which** contributes to timelier and better evidenced food security decisions.

**Key assumptions**
- Public sources stay available and reasonably current.
- Analysts will trust a tool that shows its lineage and refuses when unsure.
- Brief drafts reduce, rather than shift, the effort needed to review them.

## Logframe

| Level | Result | Indicator | Baseline | Target | Means of verification |
|---|---|---|---|---|---|
| Impact | Better evidenced food security decisions in Southern Africa | (Beyond project scope; stated for direction) | n/a | n/a | n/a |
| Outcome | Analysts can produce a verified country brief faster | Time to assemble a draft brief, manual vs Maguta, in a timed trial | Measured in week 11 | At least 50% reduction | Timed trial log |
| Outcome | Users trust the outputs | Mean reviewer trust rating (1 to 5) | n/a | ≥ 4 | `eval/human/` |
| Output 1 | Reliable data pipeline | Sources verified and ingesting nightly | 0 | ≥ 6 | CI logs, manifests |
| Output 2 | Verified question answering | Claim support rate; trap refusal rate | B0 baseline measured | ≥ 99%; ≥ 90% | `eval/reports/` |
| Output 3 | Country briefs | Briefs generated with replayable PROV | 0 | 3 monthly briefs, 100% replayable | Bundles, CI replay |
| Output 4 | Honest forecasting | Interval coverage; MASE reported | n/a | Coverage 75 to 85% at the 80% level | Model card |
| Output 5 | Public knowledge product | Technical report, policy brief, demo video, open repository | 0 | All published | Links in README |

## Activities

These map to the [roadmap](07_roadmap.md):
- data verification and contracts
- analytics and forecasting
- knowledge layer and agent
- verification
- briefs and interface
- deployment
- evaluation
- user feedback
- dissemination

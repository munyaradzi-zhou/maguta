# 05 Responsible AI and data responsibility

## Frameworks followed

Maguta's practices are mapped to:

- the **IASC Operational Guidance on Data Responsibility in Humanitarian Action** (endorsed February 2021, revised April 2023)
- the **OCHA Data Responsibility Guidelines** (agreed October 2021, updated January 2025) and the Centre for Humanitarian Data guidance notes
- the **UN Principles for the Ethical Use of Artificial Intelligence in the UN System**

The mapping table below is completed as the build progresses.

| Principle | Maguta practice | Evidence |
|---|---|---|
| Do no harm | Aggregate public data only; refusal preferred to guessing; briefs labelled as drafts for analyst review | Data source rules; trap slice results |
| Transparency and explainability | Every figure linked to its lineage; PROV bundle per output; public model and data cards | Web viewer; `maguta replay` in CI |
| Accountability and human oversight | Analyst approves briefs; verification outcomes logged | Approval step in brief workflow; logs |
| Safety and security | Injection red teaming; read only graph queries; tool allow list | Red team regression suite |
| Data minimisation and protection | No personal data; secrets in Key Vault; licences honoured | Data contracts; manifests |
| Fairness and inclusion | Data coverage gaps by district surfaced; multilingual outputs evaluated separately | Coverage maps; per language benchmark slices |

## Risk register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Invented or wrong figures | Medium without controls | High | Tools only numbers, claim ledger, verifier, CI gate |
| Stale data presented as current | Medium | High | Freshness gates; period printed next to every figure |
| Over reliance on drafts | Medium | Medium | Draft watermark, stated uncertainty, analyst approval step |
| Forecast misread as prediction certainty | Medium | High | Intervals always shown; plain language uncertainty sentence; model card |
| Remote districts underrepresented | High | Medium | Coverage gaps shown on maps and in text |
| Prompt injection through reports | Low to medium | Medium | Passages delimited as data; red team tests |
| Translation errors | Medium | Medium | Per language benchmark; human review of French and Portuguese |

## Artefacts to publish

- `MODEL_CARD.md`: models used, intended use, limitations, evaluation results including failures.
- `DATA_CARD.md`: sources, licences, coverage, known gaps and biases, update cadence.
- `LIMITATIONS.md`: what Maguta must not be used for.

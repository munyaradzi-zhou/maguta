# Trustworthy AI for food security analysis: what a verifiable system shows

**Policy brief · December 2026** · Munyaradzi Comfort Zhou · Evidence: [github.com/munyaradzi-zhou/maguta](https://github.com/munyaradzi-zhou/maguta)

## Key messages

1. **A poor 2026/27 season is forecast for Zimbabwe and Malawi.** FEWS NET's October 2026 outlooks expect El Niño to cut the 2027 harvest. In Zimbabwe 1.5 to 2.0 million people are estimated to need food assistance now, rising to 2.5 to 3.0 million at the peak; in Malawi 1.0 to 1.5 million now, rising to 1.5 to 2.0 million at the peak between January and March 2027.
2. **Language models can draft food security analysis quickly, and they invent numbers when they cannot find them.** In tests, a model alone answered 22% of 135 data questions correctly and stated figures it had no source for.
3. **The architecture around the model decides whether its output can be trusted.** A system that takes numbers only from verified data tools and checks every claim before release answered 81% to 97% correctly, refused or corrected the questions designed to trap it, and backed 99.8% to 100% of its stated numbers with a traceable source.
4. **Agencies adopting AI for analysis should require traceability, verification, refusal and independent evaluation, and should pay for them.** They cost little compared with the cost of one wrong figure in a response plan.

## The situation, from public data

Maguta, an open source system built for this brief, assembles figures from FEWS NET, CHIRPS rainfall, OCHA population and boundaries and FEWS NET's reports. Every figure below links, in the system, to the data and calculation behind it.

| | Zimbabwe | Malawi |
|---|---|---|
| People in districts with a zone in Phase 3 or worse, October 2026 (exposure, not need) | 6,956,355 | 1,765,070 |
| Same, February to May 2027 projection | 11,538,411 | 4,429,832 |
| People estimated in need by FEWS NET, October 2026 | 1.5 to 2.0 million | 1.0 to 1.5 million |
| Districts below 75% of average rainfall, season so far (to 20 November) | 18 of 90 | 8 of 32 |
| Maize price warning, national or highest market (ALPS) | 0.53, stress | 0.61 in Nsanje Boma, stress |

Two cautions matter for planning. **Exposure is not need:** a district counts when any one of its livelihood zones is in Phase 3, so the people living there far outnumber those in need, and the two figures must never be swapped. **Early season rainfall is an early signal,** not a harvest forecast; the El Niño outlook rests on seasonal forecasts that FEWS NET will update monthly.

## What building a verifiable system taught

**Fluency is not accuracy.** On a benchmark of 135 questions generated from the data, the model alone answered 22% correctly. Retrieval of relevant data before answering, the common remedy, raised this to 62% and 69% on two models, but on questions built to trap a system (places outside the data, false premises, requests to guess), it answered half with invented content on the smaller model.

**Verification changes what a model can safely do.** The same models, given read only tools that return stored figures with identifiers and a verifier that checks each number, place, period and quotation against its source before release, reached 81% and 97%. They declined to guess the number of people in need in a district, corrected a false claim that a district was in famine, and named the date of every out of date figure. When the verifier was removed, the system's refusal of unanswerable questions fell from 96% to 83%.

**Independent checks find what builders miss.** Recomputing the benchmark's answers from the raw files with separate code, auditing the numbers in released answers, and adding a second country each found faults that the system's own tests had passed. One audit found a confident, false conclusion about a province, released because the verifier did not check province names; it now does.

**Evidence must be replayable.** Every figure carries a standard provenance record that rebuilds it from fingerprinted copies of the source data. A brief whose figures cannot be rebuilt cannot be audited after a decision is challenged.

## Recommendations

**For agencies and analysts adopting AI tools:**
1. Require that every number in AI assisted analysis cites a specific dataset, period and place, and that the citation is checked automatically before the text is used.
2. Prefer systems that refuse. A tool that says "this district has no classification" is more valuable than one that always answers.
3. Keep the distinction between people exposed and people in need explicit in every product, and show ranges rather than single estimates where the source gives ranges.
4. Test tools on your own data with questions built to trap them, before adoption and on every change.

**For donors and coordination bodies:**
5. Fund independent evaluation of AI tools used in humanitarian analysis: benchmarks generated from real data, human review by practitioners, and timed trials, with results published.
6. Support open, fingerprinted copies of the public datasets these tools depend on, so analyses can be replayed when sources change or disappear.

**For data publishers:**
7. Publish update dates and coverage honestly: a dataset modified in 2026 that stops in 2020 misleads every automated user.

## About this brief

Figures are from public FEWS NET, CHIRPS (via WFP and HDX) and OCHA data as of 1 December 2026; classifications are FEWS NET's. The system, its benchmark and every result are open source. Human evaluation with practitioners is under way; until it reports, the accuracy figures above are measured against the data, not against practitioners' judgement. Maguta is not endorsed by FEWS NET or any agency.

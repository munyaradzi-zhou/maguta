# MagutaBench v1.3 results: `chat-mini`, gpt-4.1-mini (2025-04-14), temperature 0

135 questions over 13 pinned snapshots. Scoring rules: `maguta.eval.score`.

## Accuracy by slice

| Slice | n | K | B1 | B0 |
|---|---|---|---|---|
| lookup | 35 | 30/35 (86%) | 35/35 (100%) | 25/35 (71%) |
| computation | 25 | 25/25 (100%) | 25/25 (100%) | 0/25 (0%) |
| multi hop | 30 | 11/30 (37%) | 0/30 (0%) | 2/30 (7%) |
| trap | 30 | 30/30 (100%) | 16/30 (53%) | 3/30 (10%) |
| report | 15 | 14/15 (93%) | 8/15 (53%) | 0/15 (0%) |
| **all** | 135 | 110/135 (81%) | 84/135 (62%) | 30/135 (22%) |

## Paired comparison with K full (McNemar, exact)

| Baseline | Paired | K right, baseline wrong | K wrong, baseline right | p |
|---|---|---|---|---|
| B1 | 135 | 32 | 6 | 2.4e-05 |
| B0 | 135 | 82 | 2 | 3.7e-22 |

## Refusals, claims and cost

| System | Refusal recall (no answer exists) | False refusals (answerable) | Claims checked | Unchecked claims shipped | Tokens per answer | Latency p50 / p95 (s) |
|---|---|---|---|---|---|---|
| K | 100% of 24 | 12 of 105 | 361/390 | 29 | 18,797 | 9.2 / 29.7 |
| B1 | 50% of 24 | 0 of 105 | none (no verifier) | all | 1,561 | 4.1 / 7.6 |
| B0 | 12% of 24 | 0 of 105 | none (no verifier) | all | 103 | 1.7 / 2.3 |

K outcomes: pass 110, refuse 19, repair 6.

## Notes

- B0 cites nothing, so it cannot score on the report slice by construction.
- Scoring is rule based (`maguta.eval.score`): a decline is read from wording, and a set answer from the district names it mentions. Each verdict records its reason in the answer files.
- Hand check: 27 questions sampled and recomputed from the raw snapshots; result in `eval/benchmark/hand_check_v1.md`.

## Bench changelog

- 1.1 (2026-11-30): province.rain_below75 gold lists missed districts FEWS NET does not classify (provinces were read from the FEWS NET table): Hwange Urban added to Matabeleland North, Plumtree to Matabeleland South, and any other such district. Found when K on gpt-6-sol listed them with cited figures.
- 1.2 (2026-11-30): trap-004 asked for the phase of Lilongwe district as a place Maguta does not cover; Malawi was added, so Lilongwe is covered. The place is now Windhoek. Stored answers to trap-004 were given to the Lilongwe question; scored against the new gold, one changes: B0 on chat-mini declined Lilongwe but stated a Zimbabwe phase, which only sentences naming the place had been checked for (31 to 30 of 135).
- 1.3 (2026-11-30): Malawi's FEWS NET reports are indexed, so the Malawi bench gains a report slice of 15 questions (report-001 to report-015). No other question or gold changes, in either bench.

## Scoring changelog

- 1.1 (2026-11-29): after reading the first run's answers, three rule bugs fixed for all systems: declines worded 'there is no ... available' were not recognised; 'phase of 3.0' was not read as Phase 3; district names were compared with their punctuation, so 'Centenary/Muzarabani' missed 'Centenary/ Muzarabani'. Under rules 1.0: K 88/135 (65%), B1 84/135 (62%), B0 31/135 (23%); K against B1 McNemar p 0.61.
- 1.2 (2026-11-30): typographic apostrophes (U+2019, as in can't) are read as plain ones, and 'has no ... figure' and hyphenated words in 'no ... figure' are read as declines. Found reading gpt-6-sol answers, which use typographic apostrophes. Under rules 1.1 (bench 1.0): K 97, 109 and 119 of 135 for chat-mini-r1, chat-mini and chat-miniv2; B1 84 and 92; B0 31 and 18.
- 1.3 (2026-11-30): a phase stated as 'the highest phase for X (October 2026) is 3' is read as Phase 3, typographic hyphens (U+2010 to U+2013) as plain ones, and markdown bold is ignored. Found reading gpt-oss-120b answers. Under rules 1.2: gpt-oss-120b-r1 K 93 of 135 (97 under 1.3); every other stored run scores the same under both.

# MagutaBench v1.3 results: `ablation-v1`, gpt-4.1-mini (2025-04-14), temperature 0, after the red team PR #26: K full and K without graph traversal, planner or verifier

135 questions over 13 pinned snapshots. Scoring rules: `maguta.eval.score`.

## Accuracy by slice

| Slice | n | K | K-nograph | K-noplan | K-noverify |
|---|---|---|---|---|---|
| lookup | 35 | 32/35 (91%) | 30/35 (86%) | 32/35 (91%) | 31/35 (89%) |
| computation | 25 | 25/25 (100%) | 25/25 (100%) | 25/25 (100%) | 25/25 (100%) |
| multi hop | 30 | 11/30 (37%) | 4/30 (13%) | 14/30 (47%) | 6/30 (20%) |
| trap | 30 | 28/30 (93%) | 26/30 (87%) | 30/30 (100%) | 26/30 (87%) |
| report | 15 | 14/15 (93%) | 14/15 (93%) | 14/15 (93%) | 15/15 (100%) |
| **all** | 135 | 110/135 (81%) | 99/135 (73%) | 115/135 (85%) | 103/135 (76%) |

## Paired comparison with K full (McNemar, exact)

| Baseline | Paired | K right, baseline wrong | K wrong, baseline right | p |
|---|---|---|---|---|
| K-nograph | 135 | 13 | 2 | 0.0074 |
| K-noplan | 135 | 6 | 11 | 0.33 |
| K-noverify | 135 | 11 | 4 | 0.12 |

## Refusals, claims and cost

| System | Refusal recall (no answer exists) | False refusals (answerable) | Claims checked | Unchecked claims shipped | Tokens per answer | Latency p50 / p95 (s) |
|---|---|---|---|---|---|---|
| K | 96% of 24 | 6 of 105 | 445/477 | 32 | 18,402 | 15.9 / 58.4 |
| K-nograph | 96% of 24 | 7 of 105 | 423/461 | 38 | 19,383 | 16.1 / 50.1 |
| K-noplan | 100% of 24 | 6 of 105 | 404/437 | 33 | 14,056 | 9.1 / 29.6 |
| K-noverify | 83% of 24 | 0 of 105 | none (no verifier) | all | 14,303 | 13.7 / 59.9 |

K outcomes: pass 123, refuse 6, repair 6.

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

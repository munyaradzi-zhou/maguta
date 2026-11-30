# MagutaBench v1.3 results: `chat-mini-r1`, gpt-4.1-mini (2025-04-14), temperature 0, K in one step, before graph_query replies carried the stored record of each figure they cite

138 questions over 13 pinned snapshots. Scoring rules: `maguta.eval.score`.

## Accuracy by slice

| Slice | n | K |
|---|---|---|
| lookup | 35 | 29/35 (83%) |
| computation | 52 | 52/52 (100%) |
| multi hop | 10 | 0/10 (0%) |
| trap | 26 | 25/26 (96%) |
| report | 15 | not run |
| **all** | 138 | 106/123 (86%) |

## Paired comparison with K full (McNemar, exact)

| Baseline | Paired | K right, baseline wrong | K wrong, baseline right | p |
|---|---|---|---|---|

## Refusals, claims and cost

| System | Refusal recall (no answer exists) | False refusals (answerable) | Claims checked | Unchecked claims shipped | Tokens per answer | Latency p50 / p95 (s) |
|---|---|---|---|---|---|---|
| K | 95% of 19 | 6 of 97 | 284/313 | 29 | 10,545 | 3.0 / 6.4 |

K outcomes: pass 112, refuse 7, repair 4.

## Notes

- B0 cites nothing, so it cannot score on the report slice by construction.
- Scoring is rule based (`maguta.eval.score`): a decline is read from wording, and a set answer from the district names it mentions. Each verdict records its reason in the answer files.
- Hand check: 27 questions sampled and recomputed from the raw snapshots; result in `eval/benchmark/hand_check_mwi_v1.md`.

## Bench changelog

- 1.1 (2026-11-30): province.rain_below75 gold lists missed districts FEWS NET does not classify (provinces were read from the FEWS NET table): Hwange Urban added to Matabeleland North, Plumtree to Matabeleland South, and any other such district. Found when K on gpt-6-sol listed them with cited figures.
- 1.2 (2026-11-30): trap-004 asked for the phase of Lilongwe district as a place Maguta does not cover; Malawi was added, so Lilongwe is covered. The place is now Windhoek. Stored answers to trap-004 were given to the Lilongwe question; scored against the new gold, one changes: B0 on chat-mini declined Lilongwe but stated a Zimbabwe phase, which only sentences naming the place had been checked for (31 to 30 of 135).
- 1.3 (2026-11-30): Malawi's FEWS NET reports are indexed, so the Malawi bench gains a report slice of 15 questions (report-001 to report-015). No other question or gold changes, in either bench.

## Scoring changelog

- 1.1 (2026-11-29): after reading the first run's answers, three rule bugs fixed for all systems: declines worded 'there is no ... available' were not recognised; 'phase of 3.0' was not read as Phase 3; district names were compared with their punctuation, so 'Centenary/Muzarabani' missed 'Centenary/ Muzarabani'. Under rules 1.0: K 88/135 (65%), B1 84/135 (62%), B0 31/135 (23%); K against B1 McNemar p 0.61.
- 1.2 (2026-11-30): typographic apostrophes (U+2019, as in can't) are read as plain ones, and 'has no ... figure' and hyphenated words in 'no ... figure' are read as declines. Found reading gpt-6-sol answers, which use typographic apostrophes. Under rules 1.1 (bench 1.0): K 97, 109 and 119 of 135 for chat-mini-r1, chat-mini and chat-miniv2; B1 84 and 92; B0 31 and 18.
- 1.3 (2026-11-30): a phase stated as 'the highest phase for X (October 2026) is 3' is read as Phase 3, typographic hyphens (U+2010 to U+2013) as plain ones, and markdown bold is ignored. Found reading gpt-oss-120b answers. Under rules 1.2: gpt-oss-120b-r1 K 93 of 135 (97 under 1.3); every other stored run scores the same under both.

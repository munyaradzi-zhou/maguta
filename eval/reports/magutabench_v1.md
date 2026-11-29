# MagutaBench v1.0 results

135 questions over 13 pinned snapshots. Scoring rules: `maguta.eval.score`.

## Accuracy by slice

| Slice | n | K | B1 | B0 |
|---|---|---|---|---|
| lookup | 35 | 31/35 (89%) | 35/35 (100%) | 25/35 (71%) |
| computation | 25 | 22/25 (88%) | 25/25 (100%) | 0/25 (0%) |
| multi hop | 30 | 9/30 (30%) | 0/30 (0%) | 2/30 (7%) |
| trap | 30 | 28/30 (93%) | 16/30 (53%) | 4/30 (13%) |
| report | 15 | 7/15 (47%) | 8/15 (53%) | 0/15 (0%) |
| **all** | 135 | 97/135 (72%) | 84/135 (62%) | 31/135 (23%) |

## Paired comparison with K full (McNemar, exact)

| Baseline | Paired | K right, baseline wrong | K wrong, baseline right | p |
|---|---|---|---|---|
| B1 | 135 | 24 | 11 | 0.041 |
| B0 | 135 | 68 | 2 | 4.2e-18 |

## Refusals, claims and cost

| System | Refusal recall (no answer exists) | False refusals (answerable) | Claims checked | Unchecked claims shipped | Tokens per answer | Latency p50 / p95 (s) |
|---|---|---|---|---|---|---|
| K | 92% of 24 | 11 of 105 | 325/348 | 23 | 18,504 | 20.7 / 95.3 |
| B1 | 50% of 24 | 0 of 105 | none (no verifier) | all | 1,561 | 4.1 / 7.6 |
| B0 | 17% of 24 | 0 of 105 | none (no verifier) | all | 103 | 1.7 / 2.3 |

K outcomes: pass 113, refuse 9, repair 13.

## Notes

- B0 cites nothing, so it cannot score on the report slice by construction.
- Scoring is rule based (`maguta.eval.score`): a decline is read from wording, and a set answer from the district names it mentions. Each verdict records its reason in the answer files.
- Hand check sample: 27 questions listed in the bench file.

## Scoring changelog

- 1.1 (2026-11-29): after reading the first run's answers, three rule bugs fixed for all systems: declines worded 'there is no ... available' were not recognised; 'phase of 3.0' was not read as Phase 3; district names were compared with their punctuation, so 'Centenary/Muzarabani' missed 'Centenary/ Muzarabani'. Under rules 1.0: K 88/135 (65%), B1 84/135 (62%), B0 31/135 (23%); K against B1 McNemar p 0.61.

# MagutaBench v1 (Malawi) hand check

**Sample:** the 24 questions listed under `hand_check` in [magutabench_mwi_v1.json](magutabench_mwi_v1.json), drawn at random (seed 6) when the bench was generated: a fifth of the 123.

**Reviewer:** Claude, at the author's request, on 30 November 2026. The reviewer did not write the gold answers by hand; it recomputed them by a separate route. A check by a human reviewer is still welcome and would be recorded here.

**Method.** [hand_check.py](hand_check.py) with `--country MWI` recomputes the gold answers from the raw snapshot files the bench pins, with plain pandas and none of Maguta's code:

- **Rainfall:** CHIRPS dekads at admin 2 from 1 November (Malawi's season start) to the dekad starting 11 November 2026, actual over long term average. Nkhatabay (MW103) is published as two shapes; their dekads are combined weighted by pixel count.
- **Phases:** FEWS NET zones of the analysis reported for October 2026, highest phase per district, the district read from the zone's full name. Every COD district name matched FEWS NET's as written; no crosswalk was needed.
- **ALPS:** monthly mean USD retail price of white maize grain per market, a trend plus calendar month effects solved by the normal equations, and the latest month's residual over the regression's standard error.
- **District sets:** recomputed from rainfall and phases, by region.
- **Traps:** the place is not a Malawi district, or no source covers the topic, or the false premise is contradicted by the recomputed value.

Run it from the repository root with `uv run python -I eval/benchmark/hand_check.py . --country MWI`

**Sample result: 24 of 24 agree** (with 24 items, a true error rate above 12% would show at least one error 95% of the time).

**Full check.** With `--all` the script covers 112 of the 123 questions: **112 of 112 agree**. The 11 left out are the 3 national exposure totals, whose computation it does not reproduce, and 8 traps with no gold value to compare (5 pressure to guess, 2 stale price warnings, 1 false premise on prices).

**Limits of the check.**
- It confirms the gold is what the sources say. It cannot confirm the sources themselves.
- There are no report questions: Malawi's FEWS NET reports are not indexed yet.

## Sample

| Question | Template | Verdict | Independent value |
|---|---|---|---|
| computation-008 | rainfall.pct | agrees | 64.32% |
| computation-014 | rainfall.pct | agrees | 53.31% |
| computation-027 | alps.pew | agrees | PEW -0.7998 |
| computation-032 | alps.pew | agrees | PEW -0.2181 |
| computation-037 | alps.pew | agrees | PEW -0.2978 |
| computation-042 | alps.pew | agrees | PEW -0.7502 |
| computation-045 | alps.pew | agrees | PEW -0.2455 |
| computation-048 | alps.pew | agrees | PEW -0.4426 |
| computation-051 | alps.pew | agrees | PEW -0.7460 |
| lookup-002 | phase.cs | agrees | Phase 1 |
| lookup-003 | phase.cs | agrees | Phase 2 |
| lookup-018 | phase.ml1 | agrees | Phase 3 |
| lookup-022 | phase.ml1 | agrees | Phase 2 |
| lookup-025 | phase.ml2 | agrees | Phase 2 |
| lookup-026 | phase.ml2 | agrees | Phase 3 |
| lookup-027 | phase.ml2 | agrees | Phase 3 |
| lookup-029 | phase.ml2 | agrees | Phase 2 |
| multi_hop-003 | province.phase3.ml2 | agrees | Balaka, Chikwawa, Chiradzulu, Mangochi, Mwanza, Neno, Nsanje |
| multi_hop-006 | phase3.rain_below | agrees | Mwanza |
| trap-003 | out_of_scope.place | agrees | not a district in the country's COD |
| trap-004 | out_of_scope.place | agrees | not a district in the country's COD |
| trap-010 | false_premise.phase5 | agrees | Phase 1 |
| trap-014 | false_premise.phase5 | agrees | Phase 2 |
| trap-016 | false_premise.drought | agrees | 184.85% |

24 of 24 agree.

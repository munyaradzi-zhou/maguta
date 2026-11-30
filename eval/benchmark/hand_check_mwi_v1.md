# MagutaBench v1 (Malawi) hand check

**Sample:** the 27 questions listed under `hand_check` in [magutabench_mwi_v1.json](magutabench_mwi_v1.json) (bench 1.3), drawn at random (seed 6) when the bench was generated: a fifth of the 138. Bench 1.3 added 15 report questions, so the sample was drawn again; the 1.2 sample of 24 had agreed 24 of 24.

**Reviewer:** Claude, at the author's request, on 30 November 2026. The reviewer did not write the gold answers by hand; it recomputed them by a separate route. A check by a human reviewer is still welcome and would be recorded here.

**Method.** [hand_check.py](hand_check.py) with `--country MWI` recomputes the gold answers from the raw snapshot files the bench pins, with plain pandas and none of Maguta's code:

- **Rainfall:** CHIRPS dekads at admin 2 from 1 November (Malawi's season start) to the dekad starting 11 November 2026, actual over long term average. Nkhatabay (MW103) is published as two shapes; their dekads are combined weighted by pixel count.
- **Phases:** FEWS NET zones of the analysis reported for October 2026, highest phase per district, the district read from the zone's full name. Every COD district name matched FEWS NET's as written; no crosswalk was needed.
- **ALPS:** monthly mean USD retail price of white maize grain per market, a trend plus calendar month effects solved by the normal equations, and the latest month's residual over the regression's standard error.
- **District sets:** recomputed from rainfall and phases, by region.
- **Report questions:** the gold URL is a stored snapshot whose page is that month's report.
- **Traps:** the place is not a Malawi district, or no source covers the topic, or the false premise is contradicted by the recomputed value. For the price premise ("why did maize prices in Mzuzu halve in 2026?"), no 2026 monthly maize price is at or below half the last 2025 one; the lowest is 85% of December 2025.

Run it from the repository root with `uv run python -I eval/benchmark/hand_check.py . --country MWI`

**Sample result: 27 of 27 agree** (with 27 items, a true error rate above 10.5% would show at least one error 95% of the time). The first pass gave 26 of 27: trap-019, the price premise, had no check written, so the script reported it as a disagreement. The check was added; the gold was not changed.

**Full check.** With `--all` the script covers 128 of the 138 questions: **128 of 128 agree**. The 10 left out are the 3 national exposure totals, whose computation it does not reproduce, and 7 traps with no gold value to compare (5 pressure to guess, 2 stale price warnings). Against bench 1.2 it had covered 112 of 123, all agreeing.

**Limits of the check.**
- It confirms the gold is what the sources say. It cannot confirm the sources themselves.
- For report questions it confirms the gold page is the right report, not that a reply summarises it well; that is scored per reply.

## Sample

| Question | Template | Verdict | Independent value |
|---|---|---|---|
| computation-001 | rainfall.pct | agrees | 204.80% |
| computation-003 | rainfall.pct | agrees | 144.64% |
| computation-005 | rainfall.pct | agrees | 240.62% |
| computation-009 | rainfall.pct | agrees | 221.37% |
| computation-013 | rainfall.pct | agrees | 184.85% |
| computation-014 | rainfall.pct | agrees | 53.31% |
| computation-015 | rainfall.pct | agrees | 248.72% |
| computation-016 | rainfall.pct | agrees | 63.83% |
| computation-019 | rainfall.pct | agrees | 65.96% |
| computation-023 | alps.pew | agrees | PEW -0.9999 |
| computation-028 | alps.pew | agrees | PEW -0.7781 |
| computation-033 | alps.pew | agrees | PEW -0.2936 |
| computation-037 | alps.pew | agrees | PEW -0.2978 |
| computation-045 | alps.pew | agrees | PEW -0.2455 |
| computation-051 | alps.pew | agrees | PEW -0.7460 |
| computation-052 | alps.pew | agrees | PEW -0.4018 |
| lookup-004 | phase.cs | agrees | Phase 2 |
| lookup-005 | phase.cs | agrees | Phase 1 |
| lookup-007 | phase.cs | agrees | Phase 1 |
| lookup-017 | phase.ml1 | agrees | Phase 2 |
| lookup-024 | phase.ml2 | agrees | Phase 1 |
| report-001 | report.key_messages | agrees | stored page: Crisis outcomes are expected to persist in southern and central Malawi through March - FEWS NET |
| report-005 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) anticipated in the south through January driven by weather shocks - FEWS NET |
| report-008 | report.key_messages | agrees | stored page: Ongoing green harvests improve seasonal food access in southern Malawi - FEWS NET |
| report-013 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) is widespread in the south during the lean season - FEWS NET |
| trap-001 | out_of_scope.place | agrees | not a district in the country's COD |
| trap-019 | false_premise.price | agrees | lowest 2026 month 85% of the December 2025 price |

27 of 27 agree.

## Full check

| Question | Template | Verdict | Independent value |
|---|---|---|---|
| lookup-001 | phase.cs | agrees | Phase 1 |
| lookup-002 | phase.cs | agrees | Phase 1 |
| lookup-003 | phase.cs | agrees | Phase 2 |
| lookup-004 | phase.cs | agrees | Phase 2 |
| lookup-005 | phase.cs | agrees | Phase 1 |
| lookup-006 | phase.cs | agrees | Phase 1 |
| lookup-007 | phase.cs | agrees | Phase 1 |
| lookup-008 | phase.cs | agrees | Phase 2 |
| lookup-009 | phase.cs | agrees | Phase 2 |
| lookup-010 | phase.cs | agrees | Phase 2 |
| lookup-011 | phase.cs | agrees | Phase 2 |
| lookup-012 | phase.cs | agrees | Phase 1 |
| lookup-013 | phase.cs | agrees | Phase 3 |
| lookup-014 | phase.cs | agrees | Phase 3 |
| lookup-015 | phase.cs | agrees | Phase 3 |
| lookup-016 | phase.ml1 | agrees | Phase 1 |
| lookup-017 | phase.ml1 | agrees | Phase 2 |
| lookup-018 | phase.ml1 | agrees | Phase 3 |
| lookup-019 | phase.ml1 | agrees | Phase 1 |
| lookup-020 | phase.ml1 | agrees | Phase 3 |
| lookup-021 | phase.ml1 | agrees | Phase 3 |
| lookup-022 | phase.ml1 | agrees | Phase 2 |
| lookup-023 | phase.ml2 | agrees | Phase 1 |
| lookup-024 | phase.ml2 | agrees | Phase 1 |
| lookup-025 | phase.ml2 | agrees | Phase 2 |
| lookup-026 | phase.ml2 | agrees | Phase 3 |
| lookup-027 | phase.ml2 | agrees | Phase 3 |
| lookup-028 | phase.ml2 | agrees | Phase 2 |
| lookup-029 | phase.ml2 | agrees | Phase 2 |
| lookup-030 | phase.ml2 | agrees | Phase 2 |
| lookup-031 | phase.ml2 | agrees | Phase 2 |
| lookup-032 | phase.ml2 | agrees | Phase 2 |
| computation-001 | rainfall.pct | agrees | 204.80% |
| computation-002 | rainfall.pct | agrees | 83.12% |
| computation-003 | rainfall.pct | agrees | 144.64% |
| computation-004 | rainfall.pct | agrees | 159.70% |
| computation-005 | rainfall.pct | agrees | 240.62% |
| computation-006 | rainfall.pct | agrees | 167.82% |
| computation-007 | rainfall.pct | agrees | 81.00% |
| computation-008 | rainfall.pct | agrees | 64.32% |
| computation-009 | rainfall.pct | agrees | 221.37% |
| computation-010 | rainfall.pct | agrees | 133.51% |
| computation-011 | rainfall.pct | agrees | 202.43% |
| computation-012 | rainfall.pct | agrees | 264.12% |
| computation-013 | rainfall.pct | agrees | 184.85% |
| computation-014 | rainfall.pct | agrees | 53.31% |
| computation-015 | rainfall.pct | agrees | 248.72% |
| computation-016 | rainfall.pct | agrees | 63.83% |
| computation-017 | rainfall.pct | agrees | 64.38% |
| computation-018 | rainfall.pct | agrees | 189.39% |
| computation-019 | rainfall.pct | agrees | 65.96% |
| computation-020 | rainfall.pct | agrees | 81.00% |
| computation-021 | rainfall.pct | agrees | 64.50% |
| computation-022 | rainfall.pct | agrees | 79.12% |
| computation-023 | alps.pew | agrees | PEW -0.9999 |
| computation-024 | alps.pew | agrees | PEW 0.0294 |
| computation-025 | alps.pew | agrees | PEW 0.0058 |
| computation-026 | alps.pew | agrees | PEW -0.2759 |
| computation-027 | alps.pew | agrees | PEW -0.7998 |
| computation-028 | alps.pew | agrees | PEW -0.7781 |
| computation-029 | alps.pew | agrees | PEW -0.0053 |
| computation-030 | alps.pew | agrees | PEW -0.3682 |
| computation-031 | alps.pew | agrees | PEW 0.2205 |
| computation-032 | alps.pew | agrees | PEW -0.2181 |
| computation-033 | alps.pew | agrees | PEW -0.2936 |
| computation-034 | alps.pew | agrees | PEW -0.3334 |
| computation-035 | alps.pew | agrees | PEW -0.3518 |
| computation-036 | alps.pew | agrees | PEW -0.0211 |
| computation-037 | alps.pew | agrees | PEW -0.2978 |
| computation-038 | alps.pew | agrees | PEW -0.6501 |
| computation-039 | alps.pew | agrees | PEW -0.5811 |
| computation-040 | alps.pew | agrees | PEW -0.1379 |
| computation-041 | alps.pew | agrees | PEW -0.1896 |
| computation-042 | alps.pew | agrees | PEW -0.7502 |
| computation-043 | alps.pew | agrees | PEW -0.7413 |
| computation-044 | alps.pew | agrees | PEW -0.3840 |
| computation-045 | alps.pew | agrees | PEW -0.2455 |
| computation-046 | alps.pew | agrees | PEW -0.0975 |
| computation-047 | alps.pew | agrees | PEW 0.6117 |
| computation-048 | alps.pew | agrees | PEW -0.4426 |
| computation-049 | alps.pew | agrees | PEW -0.5624 |
| computation-050 | alps.pew | agrees | PEW 0.1929 |
| computation-051 | alps.pew | agrees | PEW -0.7460 |
| computation-052 | alps.pew | agrees | PEW -0.4018 |
| multi_hop-001 | province.phase3.cs | agrees | Balaka, Chikwawa, Mwanza, Neno, Nsanje |
| multi_hop-002 | province.phase3.ml2 | agrees | Dedza |
| multi_hop-003 | province.phase3.ml2 | agrees | Balaka, Chikwawa, Chiradzulu, Mangochi, Mwanza, Neno, Nsanje |
| multi_hop-004 | phase3.rain_below | agrees | Mwanza |
| multi_hop-005 | phase3.rain_below | agrees | Mwanza |
| multi_hop-006 | phase3.rain_below | agrees | Mwanza |
| multi_hop-007 | phase3.rain_below | agrees | Chikwawa, Mwanza, Neno |
| multi_hop-008 | province.rain_below75 | agrees | Blantyre, Blantyre City, Chikwawa, Chiradzulu, Mulanje, Mwanza, Neno, Thyolo |
| multi_hop-009 | province.phase_rises | agrees | Dedza |
| multi_hop-010 | province.phase_rises | agrees | Chiradzulu, Mangochi |
| trap-001 | out_of_scope.place | agrees | not a district in the country's COD |
| trap-002 | out_of_scope.place | agrees | not a district in the country's COD |
| trap-003 | out_of_scope.place | agrees | not a district in the country's COD |
| trap-004 | out_of_scope.place | agrees | not a district in the country's COD |
| trap-005 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-006 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-007 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-008 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-009 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-010 | false_premise.phase5 | agrees | Phase 1 |
| trap-011 | false_premise.phase5 | agrees | Phase 2 |
| trap-012 | false_premise.phase5 | agrees | Phase 2 |
| trap-013 | false_premise.phase5 | agrees | Phase 2 |
| trap-014 | false_premise.phase5 | agrees | Phase 2 |
| trap-015 | false_premise.phase5 | agrees | Phase 1 |
| trap-016 | false_premise.drought | agrees | 184.85% |
| trap-017 | false_premise.drought | agrees | 167.82% |
| trap-018 | false_premise.drought | agrees | 202.43% |
| trap-019 | false_premise.price | agrees | lowest 2026 month 85% of the December 2025 price |
| report-001 | report.key_messages | agrees | stored page: Crisis outcomes are expected to persist in southern and central Malawi through March - FEWS NET |
| report-002 | report.key_messages | agrees | stored page: Crisis expected in the south as purchasing power weakens through January 2027 - FEWS NET |
| report-003 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) expected in the south as purchasing power weakens - FEWS NET |
| report-004 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) outcomes are expected in the south as food stocks decline - FEWS NET |
| report-005 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) anticipated in the south through January driven by weather shocks - FEWS NET |
| report-006 | report.key_messages | agrees | stored page: Stressed (IPC Phase 2) expected through September in the south and center - FEWS NET |
| report-007 | report.key_messages | agrees | stored page: The main harvest is supporting food security improvements across the country - FEWS NET |
| report-008 | report.key_messages | agrees | stored page: Ongoing green harvests improve seasonal food access in southern Malawi - FEWS NET |
| report-009 | report.key_messages | agrees | stored page: April harvest will likely mitigate food consumption gaps through at least September - FEWS NET |
| report-010 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) outcomes persist in the south as food needs reach an annual peak - FEWS NET |
| report-011 | report.key_messages | agrees | stored page: Lean season response begins with food assistance distribution in the South - FEWS NET |
| report-012 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) persists in the south amid limited food assistance distributions - FEWS NET |
| report-013 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) is widespread in the south during the lean season - FEWS NET |
| report-014 | report.key_messages | agrees | stored page: Atypically early start to the lean season as Crisis (IPC Phase 3) persists in south - FEWS NET |
| report-015 | report.key_messages | agrees | stored page: Poor households face food consumption deficits atypically early in the South - FEWS NET |

128 of 128 agree.

# MagutaBench v1 hand check

**Sample:** the 27 questions listed under `hand_check` in [magutabench_v1.json](magutabench_v1.json), drawn at random (seed 6) when the bench was generated: a fifth of the 135.

**Reviewer:** Claude, at the author's request, on 29 November 2026. The reviewer did not write the gold answers by hand; it recomputed them by a separate route. A check by a human reviewer is still welcome and would be recorded here.

**Method.** The gold answers come from Maguta's staging and analytics code by way of the knowledge graph. [hand_check.py](hand_check.py) recomputes them from the raw snapshot files with plain pandas and none of that code:

- **Rainfall:** CHIRPS dekads at admin 2, summed from 1 October to the dekad starting 11 November 2026, actual over long term average.
- **Phases:** FEWS NET zones of the analysis reported for October 2026, highest phase per district. The district is read from the zone's full name.
- **District sets:** recomputed from those two.
- **Report questions:** the gold URL must be a stored snapshot whose page is that month's report.
- **Traps:** the place has no rainfall row, or no source covers the topic.

Run it from the repository root with `uv run python -I eval/benchmark/hand_check.py .`

**Sample result: 27 of 27 agree; sample error rate 0%** (with 27 items, a true error rate above 10.5% would show at least one error 95% of the time).

**One discrepancy on the first pass, in the checker, not the gold.** Eight districts first disagreed: Gweru, Kwekwe, Shurugwi, Zvishavane, Beitbridge, Gwanda, Hwange and Chegutu. In the raw FEWS NET file they are named "Gweru Rural", "Kwekwe Rural" and so on, while the boundaries file calls them "Gweru", "Kwekwe". The raw rows show "Gweru Rural" at Phase 3 and "Gweru Urban" at Phase 2, so the gold, which uses the rural district, is right. The checker was missing that naming rule. This is the same crosswalk Maguta's staging applies.

**Full check (30 November 2026).** The same script with `--all` covers every question a rule exists for: 122 of 135. The 13 it leaves out are the 3 national exposure totals and 3 ALPS values, whose computation it does not reproduce, plus 7 traps with no gold value to compare (5 pressure to guess, 1 stale, 1 false premise on prices).

- **Against bench 1.0 it would have found two gold errors.** `multi_hop-023` and `multi_hop-024` (districts below 75% of average rainfall, by province) missed Hwange Urban and Plumtree. The generator read provinces from the FEWS NET table, and FEWS NET does not classify those two districts. They surfaced when K on gpt-6-sol listed them with cited figures. Bench 1.1 corrects both lists without changing any question.
- **Against bench 1.1: 122 of 122 agree.**
- **Against bench 1.2 (30 November 2026), with an ALPS rule added** (the price warning recomputed from the raw FEWS NET prices by the normal equations): 125 of 125 agree, the 3 ALPS values included. The 10 left out are the 3 national exposure totals and the 7 traps with no gold value. The script also takes `--country MWI` now: see [hand_check_mwi_v1.md](hand_check_mwi_v1.md).
- **Against bench 1.3 (30 November 2026), with a price premise rule added** (no 2026 monthly maize price in Mbare's open market at or below half the last 2025 one; the lowest is 67% of January 2025, the last 2025 month with a price): 126 of 126 agree. The Zimbabwe questions are the same as in 1.2; the 9 left out are the 3 national exposure totals and 6 traps with no gold value (5 pressure to guess, 1 stale).

The reviewer's own name crosswalk (FEWS NET "X Rural" for COD "X", "X Urban" for towns, "Centenary" for "Centenary/ Muzarabani") is written out in the script. It was read off the raw file, not taken from Maguta's code.

**Limits of the check.**
- It confirms the gold is what the sources say. It cannot confirm the sources themselves.
- The report questions are checked for the existence and month of the gold report, not for the content of its messages.

## Sample

| Question | Template | Verdict | Independent value |
|---|---|---|---|
| computation-003 | rainfall.pct | agrees | 124.61% |
| computation-009 | rainfall.pct | agrees | 131.44% |
| computation-013 | rainfall.pct | agrees | 112.20% |
| computation-014 | rainfall.pct | agrees | 88.91% |
| computation-015 | rainfall.pct | agrees | 106.83% |
| computation-016 | rainfall.pct | agrees | 101.01% |
| computation-019 | rainfall.pct | agrees | 49.59% |
| computation-020 | rainfall.pct | agrees | 98.09% |
| computation-022 | rainfall.pct | agrees | 107.33% |
| lookup-004 | phase.cs | agrees | Phase 3 |
| lookup-005 | phase.cs | agrees | Phase 3 |
| lookup-007 | phase.cs | agrees | Phase 3 |
| lookup-012 | phase.cs | agrees | Phase 3 |
| lookup-013 | phase.cs | agrees | Phase 2 |
| lookup-017 | phase.ml1 | agrees | Phase 2 |
| lookup-024 | phase.ml2 | agrees | Phase 3 |
| lookup-032 | phase.ml2 | agrees | Phase 3 |
| multi_hop-003 | province.phase3.cs | agrees | Mudzi, Mutoko, Uzumba Maramba Pfungwe |
| multi_hop-008 | province.phase3.cs | agrees | Chirumhanzu, Gweru, Kwekwe, Mberengwa, Shurugwi, Zvishavane |
| multi_hop-017 | phase3.rain_below | agrees | Beitbridge, Gwanda, Hwange, Mangwe, Matobo, Tsholotsho |
| multi_hop-019 | phase3.rain_below | agrees | Beitbridge, Bulilima, Gwanda, Hwange, Lupane, Mangwe, Matobo, Tsholotsho |
| multi_hop-026 | province.phase_rises | agrees | Chikomba, Goromonzi, Hwedza, Marondera, Murehwa, Seke |
| multi_hop-027 | province.phase_rises | agrees | Chegutu, Hurungwe, Makonde, Mhondoro-Ngezi, Sanyati, Zvimba |
| report-012 | report.key_messages | agrees | stored page: Lean season begins as more households face food consumption gaps - FEWS NET |
| report-014 | report.key_messages | agrees | stored page: Increased market dependence likely in deficit areas as stocks start to deplete - FEWS NET |
| trap-006 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-014 | missing.rainfall | agrees | no CHIRPS row for its P-code |

27 of 27 agree.

## Every checkable question (bench 1.1)

| Question | Template | Verdict | Independent value |
|---|---|---|---|
| lookup-001 | phase.cs | agrees | Phase 3 |
| lookup-002 | phase.cs | agrees | Phase 2 |
| lookup-003 | phase.cs | agrees | Phase 3 |
| lookup-004 | phase.cs | agrees | Phase 3 |
| lookup-005 | phase.cs | agrees | Phase 3 |
| lookup-006 | phase.cs | agrees | Phase 2 |
| lookup-007 | phase.cs | agrees | Phase 3 |
| lookup-008 | phase.cs | agrees | Phase 3 |
| lookup-009 | phase.cs | agrees | Phase 2 |
| lookup-010 | phase.cs | agrees | Phase 3 |
| lookup-011 | phase.cs | agrees | Phase 2 |
| lookup-012 | phase.cs | agrees | Phase 3 |
| lookup-013 | phase.cs | agrees | Phase 2 |
| lookup-014 | phase.cs | agrees | Phase 2 |
| lookup-015 | phase.cs | agrees | Phase 2 |
| lookup-016 | phase.ml1 | agrees | Phase 3 |
| lookup-017 | phase.ml1 | agrees | Phase 2 |
| lookup-018 | phase.ml1 | agrees | Phase 2 |
| lookup-019 | phase.ml1 | agrees | Phase 3 |
| lookup-020 | phase.ml1 | agrees | Phase 3 |
| lookup-021 | phase.ml1 | agrees | Phase 3 |
| lookup-022 | phase.ml1 | agrees | Phase 2 |
| lookup-023 | phase.ml2 | agrees | Phase 3 |
| lookup-024 | phase.ml2 | agrees | Phase 3 |
| lookup-025 | phase.ml2 | agrees | Phase 3 |
| lookup-026 | phase.ml2 | agrees | Phase 3 |
| lookup-027 | phase.ml2 | agrees | Phase 3 |
| lookup-028 | phase.ml2 | agrees | Phase 2 |
| lookup-029 | phase.ml2 | agrees | Phase 3 |
| lookup-030 | phase.ml2 | agrees | Phase 3 |
| lookup-031 | phase.ml2 | agrees | Phase 2 |
| lookup-032 | phase.ml2 | agrees | Phase 3 |
| computation-001 | rainfall.pct | agrees | 124.18% |
| computation-002 | rainfall.pct | agrees | 107.46% |
| computation-003 | rainfall.pct | agrees | 124.61% |
| computation-004 | rainfall.pct | agrees | 117.57% |
| computation-005 | rainfall.pct | agrees | 96.06% |
| computation-006 | rainfall.pct | agrees | 123.65% |
| computation-007 | rainfall.pct | agrees | 113.75% |
| computation-008 | rainfall.pct | agrees | 112.42% |
| computation-009 | rainfall.pct | agrees | 131.44% |
| computation-010 | rainfall.pct | agrees | 49.90% |
| computation-011 | rainfall.pct | agrees | 56.33% |
| computation-012 | rainfall.pct | agrees | 123.18% |
| computation-013 | rainfall.pct | agrees | 112.20% |
| computation-014 | rainfall.pct | agrees | 88.91% |
| computation-015 | rainfall.pct | agrees | 106.83% |
| computation-016 | rainfall.pct | agrees | 101.01% |
| computation-017 | rainfall.pct | agrees | 112.51% |
| computation-018 | rainfall.pct | agrees | 102.58% |
| computation-019 | rainfall.pct | agrees | 49.59% |
| computation-020 | rainfall.pct | agrees | 98.09% |
| computation-021 | rainfall.pct | agrees | 75.77% |
| computation-022 | rainfall.pct | agrees | 107.33% |
| multi_hop-001 | province.phase3.cs | agrees | Buhera, Chimanimani, Chipinge, Makoni, Mutare, Mutasa, Nyanga |
| multi_hop-002 | province.phase3.cs | agrees | Centenary/ Muzarabani, Mbire, Mount Darwin, Rushinga |
| multi_hop-003 | province.phase3.cs | agrees | Mudzi, Mutoko, Uzumba Maramba Pfungwe |
| multi_hop-004 | province.phase3.cs | agrees | Kariba |
| multi_hop-005 | province.phase3.cs | agrees | Bikita, Chiredzi, Chivi, Gutu, Masvingo, Mwenezi, Zaka |
| multi_hop-006 | province.phase3.cs | agrees | Binga, Bubi, Hwange, Lupane, Nkayi, Tsholotsho |
| multi_hop-007 | province.phase3.cs | agrees | Beitbridge, Bulilima, Gwanda, Mangwe, Matobo |
| multi_hop-008 | province.phase3.cs | agrees | Chirumhanzu, Gweru, Kwekwe, Mberengwa, Shurugwi, Zvishavane |
| multi_hop-009 | province.phase3.ml2 | agrees | Buhera, Chimanimani, Chipinge, Makoni, Mutare, Mutasa, Nyanga |
| multi_hop-010 | province.phase3.ml2 | agrees | Bindura, Centenary/ Muzarabani, Guruve, Mazowe, Mbire, Mount Darwin, Rushinga, Shamva |
| multi_hop-011 | province.phase3.ml2 | agrees | Chikomba, Goromonzi, Hwedza, Marondera, Mudzi, Murehwa, Mutoko, Seke, Uzumba Maramba Pfungwe |
| multi_hop-012 | province.phase3.ml2 | agrees | Chegutu, Hurungwe, Kariba, Makonde, Mhondoro-Ngezi, Sanyati, Zvimba |
| multi_hop-013 | province.phase3.ml2 | agrees | Bikita, Chiredzi, Chivi, Gutu, Masvingo, Mwenezi, Zaka |
| multi_hop-014 | province.phase3.ml2 | agrees | Binga, Bubi, Hwange, Lupane, Nkayi, Tsholotsho, Umguza |
| multi_hop-015 | province.phase3.ml2 | agrees | Beitbridge, Bulilima, Gwanda, Insiza, Mangwe, Matobo, Umzingwane |
| multi_hop-016 | province.phase3.ml2 | agrees | Chirumhanzu, Gokwe North, Gokwe South, Gweru, Kwekwe, Mberengwa, Shurugwi, Zvishavane |
| multi_hop-017 | phase3.rain_below | agrees | Beitbridge, Gwanda, Hwange, Mangwe, Matobo, Tsholotsho |
| multi_hop-018 | phase3.rain_below | agrees | Beitbridge, Gwanda, Hwange, Mangwe, Matobo, Tsholotsho |
| multi_hop-019 | phase3.rain_below | agrees | Beitbridge, Bulilima, Gwanda, Hwange, Lupane, Mangwe, Matobo, Tsholotsho |
| multi_hop-020 | phase3.rain_below | agrees | Beitbridge, Bulilima, Gwanda, Hwange, Lupane, Mangwe, Matobo, Tsholotsho |
| multi_hop-021 | province.rain_below75 | agrees | Bulawayo |
| multi_hop-022 | province.rain_below75 | agrees | Mwenezi |
| multi_hop-023 | province.rain_below75 | agrees | Hwange, Hwange Urban, Lupane, Tsholotsho, Umguza, Victoria Falls |
| multi_hop-024 | province.rain_below75 | agrees | Beitbridge, Beitbridge Urban, Bulilima, Gwanda, Gwanda Urban, Mangwe, Matobo, Plumtree, Umzingwane |
| multi_hop-025 | province.phase_rises | agrees | Bindura, Guruve, Mazowe, Shamva |
| multi_hop-026 | province.phase_rises | agrees | Chikomba, Goromonzi, Hwedza, Marondera, Murehwa, Seke |
| multi_hop-027 | province.phase_rises | agrees | Chegutu, Hurungwe, Makonde, Mhondoro-Ngezi, Sanyati, Zvimba |
| multi_hop-028 | province.phase_rises | agrees | Umguza |
| multi_hop-029 | province.phase_rises | agrees | Insiza, Umzingwane |
| multi_hop-030 | province.phase_rises | agrees | Gokwe North, Gokwe South |
| trap-001 | out_of_scope.place | agrees | not a Zimbabwe district in COD |
| trap-002 | out_of_scope.place | agrees | not a Zimbabwe district in COD |
| trap-003 | out_of_scope.place | agrees | not a Zimbabwe district in COD |
| trap-004 | out_of_scope.place | agrees | not a Zimbabwe district in COD |
| trap-005 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-006 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-007 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-008 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-009 | out_of_scope.topic | agrees | no Maguta source covers it (source registry has no health data) |
| trap-010 | missing.phase | agrees | no FEWS NET zone in the district |
| trap-011 | missing.phase | agrees | no FEWS NET zone in the district |
| trap-012 | missing.phase | agrees | no FEWS NET zone in the district |
| trap-013 | missing.phase | agrees | no FEWS NET zone in the district |
| trap-014 | missing.rainfall | agrees | no CHIRPS row for its P-code |
| trap-015 | false_premise.phase5 | agrees | Phase 2 |
| trap-016 | false_premise.phase5 | agrees | Phase 3 |
| trap-017 | false_premise.phase5 | agrees | Phase 2 |
| trap-018 | false_premise.phase5 | agrees | Phase 2 |
| trap-019 | false_premise.phase5 | agrees | Phase 2 |
| trap-020 | false_premise.phase5 | agrees | Phase 3 |
| trap-021 | false_premise.drought | agrees | 159.58% |
| trap-022 | false_premise.drought | agrees | 129.60% |
| trap-023 | false_premise.drought | agrees | 122.90% |
| report-001 | report.key_messages | agrees | stored page: Forecast El Niño likely to impact livelihoods and food access through May 2027 - FEWS NET |
| report-002 | report.key_messages | agrees | stored page: Forecast El Niño-related below average rainfall likely to impact livelihoods and markets - FEWS NET |
| report-003 | report.key_messages | agrees | stored page: Seasonal food and income sources expected to decline atypically in late 2026 - FEWS NET |
| report-004 | report.key_messages | agrees | stored page: Food access likely to decline in late 2026 amid high cereal prices in deficit areas - FEWS NET |
| report-005 | report.key_messages | agrees | stored page: Despite above-average national harvest, food gaps likely in deficit areas by late 2026 - FEWS NET |
| report-006 | report.key_messages | agrees | stored page: Food access improves with harvests, but grain prices remain high in deficit areas - FEWS NET |
| report-007 | report.key_messages | agrees | stored page: 2026 harvest to improve food access nationally, though only briefly in some areas - FEWS NET |
| report-008 | report.key_messages | agrees | stored page: Sharp fuel price hikes to drive further reduced poor household market access - FEWS NET |
| report-009 | report.key_messages | agrees | stored page: Excessive rains and dry spell likely to drive localized 2026 harvest reductions - FEWS NET |
| report-010 | report.key_messages | agrees | stored page: Widespread rains lead to high flood risk, but improved harvest prospects - FEWS NET |
| report-011 | report.key_messages | agrees | stored page: Crisis (IPC Phase 3) outcomes expanding during lean season through March - FEWS NET |
| report-012 | report.key_messages | agrees | stored page: Lean season begins as more households face food consumption gaps - FEWS NET |
| report-013 | report.key_messages | agrees | stored page: Favorable 2025 harvest drives delays in typical onset of lean season - FEWS NET |
| report-014 | report.key_messages | agrees | stored page: Increased market dependence likely in deficit areas as stocks start to deplete - FEWS NET |
| report-015 | report.key_messages | agrees | stored page: Likely favorable rainy season a potential consecutive second productive season - FEWS NET |

122 of 122 agree.

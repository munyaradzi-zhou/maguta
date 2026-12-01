# Brief replay v1

Run on 1 December 2026 with `maguta replay <brief>/bundle.json`, against the local snapshot store. For each brief, every figure it shows is checked:

- **Results:** the run bundle each came from is replayed (warehouse rebuilt from the pinned snapshots, analysis rerun) and the Result's id must be among those reproduced.
- **Derived counts:** the id must hash from the rule and its inputs, every input must be in the brief, and the value must equal their number.
- **Passages:** the report snapshot each names is parsed again and must yield a passage with the same id, which hashes snapshot, section and text.

| Brief | Bundle | Results reproduced | Counts recomputed | Passages found | Problems |
|---|---|---|---|---|---|
| Zimbabwe, November 2026 (the published example) | `brf_cd96e63c02b9389c` | 131 of 131 | 3 of 3 | 2 of 2 | none |
| Zimbabwe, December 2026 | `brf_55b37cedccce8c64` | 131 of 131 | 3 of 3 | 2 of 2 | none |
| Malawi, December 2026 (the published example) | `brf_4b492c69defcebe3` | 29 of 29 | 3 of 3 | 2 of 2 | none |
| Zimbabwe, November 2026, with need (the published example since 1 December) | `brf_1d0f5dbf1ad5c451` | 135 of 135 | 3 of 3 | 2 of 2 | none |
| Malawi, December 2026, with need (the published example since 1 December) | `brf_6b39d4fcbbf24f09` | 33 of 33 | 3 of 3 | 2 of 2 | none |

**Result: 5 of 5 briefs replay completely (100%).** The last two are the examples composed again after the `need` analysis was added (`--as-of 2026-11-30` and `--as-of 2026-12-01`); each adds four Results, both bounds of FEWS NET's current and projected population in need. The December briefs are composed from the same snapshots as November's, so they report the same October and November figures; a brief for December's data needs December's FEWS NET and CHIRPS releases. The target of three monthly briefs is therefore not met yet: the briefs so far cover one month of data for each country.

Replay needs the snapshot store, which is local (data/ is not in the repository), so CI runs the replay logic on a composed brief with the reruns stubbed (`test_replaying_a_brief_checks_results_counts_and_passages`), and this report records the full replay.

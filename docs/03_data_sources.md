# 03 Data sources

Every source is checked in week 1 for availability, access method, coverage of Zimbabwe, update frequency and licence before any connector is written. The status column tracks that check. **Nothing in this table is treated as confirmed until its status is `verified`.**

| # | Source | What Maguta uses | Access (to verify) | Licence (to verify) | Status |
|---|---|---|---|---|---|
| 1 | HDX Humanitarian API (HAPI) | Food prices, food security (IPC), population, administrative references | REST API, app identifier required | Per dataset on HDX | to verify |
| 2 | WFP food prices on HDX | Market level staple prices for Zimbabwe | HDX dataset download (CSV) | Per dataset | to verify |
| 3 | FAO GIEWS FPMA | Domestic food price series and analysis | FPMA tool data access | FAO terms | to verify |
| 4 | FAOSTAT | Crop production, food balance | FAOSTAT API or bulk download | FAO terms | to verify |
| 5 | IPC | Current and projected phase classifications and populations | IPC API (key may be required) | IPC terms | to verify |
| 6 | Rainfall (CHIRPS based, subnational) | Dekadal rainfall and anomaly by district | HDX subnational rainfall datasets or CHIRPS directly | Per dataset | to verify |
| 7 | FEWS NET | Food security outlooks, price bulletins | FEWS NET data and reports | FEWS NET terms | to verify |
| 8 | ReliefWeb API | Situation reports and assessments | REST API, app name required | Per document | to verify |
| 9 | OCHA COD administrative boundaries | P-codes and boundaries, admin 0 to 2 | HDX dataset | Per dataset | to verify |
| 10 | World Bank indicators | Exchange rate and inflation context | World Bank API | CC BY 4.0 (to confirm) | to verify |

## Rules for using the data

- **Aggregate public data only.** No personal, household or beneficiary level data enters Maguta.
- **Licences travel with the data.** Each snapshot manifest stores licence and attribution, and briefs print attributions automatically.
- **Currency and units are explicit.** Zimbabwe's prices have been quoted in several currencies over time, so every price observation stores currency and unit, and the contracts reject ambiguous rows.
- **Coverage gaps are shown, not hidden.** Districts or months without data are marked in briefs as data gaps.

## Week 1 verification checklist (per source)

- [ ] Endpoint or download reachable; sample pulled
- [ ] Zimbabwe coverage: geographic level, time span, last update
- [ ] Licence and attribution text recorded
- [ ] Rate limits and authentication noted
- [ ] Schema documented and draft pandera contract written
- [ ] Status set to `verified` or `dropped (reason)`

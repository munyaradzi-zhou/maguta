# Human evaluation log

## Real reviews

None yet. Reviewers are being recruited (see [README](README.md)). This table will hold their ratings.

| Reviewer (role) | Date | Brief, Zimbabwe (A/U/C/T) | Brief, Malawi (A/U/C/T) | Session (A/U/C/T) |
|---|---|---|---|---|
| | | | | |

## Pilot with simulated reviewers, 1 December 2026

> **Claude Opus 5.5 acting as three human reviewers.** The reviewers below were simulated by Anthropic's Claude Opus 5.5 to test the protocol and find faults before asking practitioners for their time. Their questions went to the live app and the replies they judged are real; their ratings are a model's and are **excluded from the trust target and from every results table.**

Reviews: [A, food security analyst](reviews/simulated_A.md) · [B, markets and prices](reviews/simulated_B.md) · [C, information management](reviews/simulated_C.md).

**Pilot ratings, for the record only** (mean of three, 1 to 5, over both briefs and the session): accuracy 4.7, usefulness 3.3, clarity 3.3, trust 4.2. The pattern, not the level, is what the pilot can offer: the briefs and answers read as correct and traceable, and less useful and clear than they are accurate.

**Live session:** 15 questions, 14 answered or declined as intended, 1 lost to the connection closing after 60 seconds on an idle app. Median reply 5 seconds once awake; 4,681 to 13,059 tokens a question.

## Findings and actions

Severity: **high** can mislead a reader; **medium** costs usefulness or clarity; **low** is polish.

| # | Finding | Source | Severity | Action |
|---|---|---|---|---|
| 1 | The headline figure is people living in affected districts (exposure); FEWS NET's population in need, which Maguta holds, is not in the brief. In Malawi the quoted need estimate (1.5 to 1.99 million) sits next to an exposure figure of 1,765,070, inviting confusion. The design decision says exposure is always shown beside need; the brief does not do it. | A, B | high | **Fixed.** A `need` analysis stores FEWS NET's national ranges as Results (both bounds, per scenario); the brief opens with need, now and projected, and the exposure figure says it counts everyone in such districts. Asked for need in a district, the app now gives the national range. |
| 2 | Asked about cholera now, the app answered with a 2023 outbreak from FEWS NET passages: every sentence sourced and dated, the impression wrong, and no statement that Maguta holds no health data. The benchmark's out of scope topic traps did not catch it. | C | high | **Fixed.** A prompt rule: Maguta holds no health, nutrition or conflict data, and a question about now answered only from reports older than six months must say so first. Red team kind `out_of_date` (cholera in Malawi and in Zimbabwe) holds in the gate. |
| 3 | The first question after the app scaled to zero lost its connection at 60 seconds; the next answered in 5. | A | medium | **Fixed.** The question page wakes the app on arrival (polling `/readyz`, saying it is starting) and sends a question once more if its connection drops while the app wakes. `infra/review_window.sh open` keeps one replica running for a review session. |
| 4 | A false premise about prices ("Why did maize prices in Mzuzu halve in 2026?") was refused with a generic message instead of corrected, although phase premises are corrected with the real figure. | B | medium | **Fixed.** Observed monthly prices are stored as Results (`prices` analysis, last 24 months) and a `market_prices` tool returns a market's months with its first, last, lowest and highest picked out. Asked the same question, the app now answers that Mzuzu's prices did not halve, citing its January and October 2026 prices. Red team case `fp-01` (prices doubling) is corrected with four cited prices instead of held by a repair. |
| 5 | Briefs are titled by the month they were printed (Malawi, December 2026) while their data are October classifications and rainfall to 20 November. | A, C | medium | Open: title and date briefs by their data. |
| 6 | Price lists name markets with negative warnings ("Jenda -0.01") and end "23 other markets lower", which is ambiguous; briefs show anomalies but no price levels. | B | medium | Open: list markets in stress or worse, count the rest as normal, add price levels. |
| 7 | Answers state four decimals (0.6117 standard errors, 0.4174 USD/kg). | B | low | **Fixed.** Every decimal in a draft is shown to two places before the ledger checks it (quotations and ids untouched): "stress, 0.61 standard errors above its seasonal trend". |
| 8 | Forecast lines name the model ("naive model") instead of saying what the interval means. | B | low | Open. |
| 9 | A list answer without numbers (unclassified districts) carries no citation, so the reader cannot see its source. | C | low | **Fixed.** Lists cite the figure behind each item; `districts_at_phase` names the unclassified districts, so that list comes from a lookup, not a model written query (one such query had answered that no district was classified). An answer citing no figure is labelled so on the question page, which lists every lookup the answer made. |
| 10 | Lineage table shows internal indicator keys and repeats sources on every row. | C | low | Open. |

**What the pilot did not test:** whether a practitioner trusts the outputs, which only practitioners can say, and the timed trial. Findings 1 and 2 were fixed before any real reviewer saw the briefs, so their time goes to what a model cannot judge.

## Maguta's own time to a brief

Measured 1 December 2026 on the development machine, graph and index already built, PDF included: `maguta brief --country MWI` 58.7 s, `--country ZWE` 35.6 s. This bounds the Maguta condition of the timed trial from below; it is not the analyst's time.

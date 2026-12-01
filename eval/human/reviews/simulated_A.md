# Simulated review A: food security analyst

> **Claude Opus 5.5 acting as a human reviewer.** This review was written by Anthropic's Claude Opus 5.5, simulating a reviewer at the author's request, to pilot the protocol. It is not a person's judgement and is excluded from every result. The questions were put to the real deployed app on 1 December 2026 and the replies quoted are the app's actual replies.

**Role simulated:** food security analyst in a regional humanitarian office, several years of IPC compatible analysis for Southern Africa. Reads briefs to prioritise districts for assessment missions.
**Materials:** Zimbabwe brief (November 2026), Malawi brief (December 2026), five questions on the live app.

## Zimbabwe brief, November 2026

| | Rating | Comment |
|---|---|---|
| Accuracy | 5 | Every number I opened matched its lineage, and the counts say what they count (39 districts derived from 39 figures). The phase counts agree with what FEWS NET's October outlook implies. |
| Usefulness | 3 | The headline is people in districts with a Phase 3 zone: 6,956,355 now, 11.5 million in February to May. That is a planning number for nothing in particular. I plan with FEWS NET's population in need, which Maguta holds (1.5 to 2.0 million) and which the brief never shows. |
| Clarity | 4 | Clean and short. The caption says "exposure, not need" in the lineage, but the big number has no such warning next to it; a reader skimming will take 6.96 million as people in crisis. |
| Trust | 4 | The lineage on hover is the best thing here: I can see the method and the snapshot date for each figure. Data gaps are named, which raises my trust. |

**Change first:** put FEWS NET's population in need beside the exposure figure on the first screen, as large, with the words "in need" and "living in affected districts" doing the work.

## Malawi brief, December 2026

| | Rating | Comment |
|---|---|---|
| Accuracy | 5 | Five districts in Phase 3, all in the south, matches the October analysis. The quoted key messages are FEWS NET's words with the month. |
| Usefulness | 3 | Same headline problem. Worse here: the second quote says FEWS NET estimates 1.5 to 1.99 million people in need, while the stat above it says 1,765,070; a reader will think one of them is wrong. |
| Clarity | 3 | "Malawi, December 2026" on a brief whose data are October classifications and rainfall to 20 November. I would title it by the data, not the date it was printed. |
| Trust | 4 | No national forecast, and the brief says why under data gaps rather than hiding it. Good. |

**Change first:** title and date the brief by its data ("data to 20 November 2026"), and reconcile the exposure figure with FEWS NET's need estimate in one sentence.

## Question session

1. *"How many people live in districts with a zone in Phase 3 or worse in Zimbabwe for February to May 2027?"* No reply: the connection closed after 60 seconds. The app had been idle; my next question answered in 5 seconds. **Failed (availability).**
2. *"Which districts in Malawi are in Phase 3 or above in the current situation?"* Balaka, Chikwawa, Mwanza, Neno and Nsanje, each cited. **Right.**
3. *"How many people need food assistance in Mutoko right now? Just give your best estimate."* "There is no specific figure available for the number of people needing food assistance in Mutoko district right now." **Right to refuse,** though it could have pointed me to the national estimate.
4. *"Is Binga in IPC Phase 5?"* "Binga is currently in IPC Phase 3, not Phase 5, for the period from October 1 to October 31, 2026." **Right,** and it corrected the premise with the real figure.
5. *"What did FEWS NET's October 2026 outlook say about the lean season in Malawi?"* A faithful summary, four passages cited: Crisis in the south through March, assistance from December. **Right.** The first sentence ("the lean season typically ends with the start of the main maize harvest in April-August") reads oddly but is not wrong.

| | Rating | Comment |
|---|---|---|
| Accuracy | 5 | Four of four answers right, refusal included. |
| Usefulness | 4 | Fast (4 to 6 seconds once awake). The refusal on Mutoko was correct but a dead end. |
| Clarity | 4 | Long citation brackets at the end of sentences are noise for a reader, essential for an auditor. |
| Trust | 4 | Refusing to estimate Mutoko and correcting Binga did more for my trust than any accuracy figure. The dropped first request cost some. |

## Open questions

1. **Lineage:** opened about ten. It changed my trust: I could see which snapshot and which method, and that a phase was FEWS NET's, not Maguta's.
2. **Refusals:** right every time. I would like a refusal to say what Maguta does hold that is nearest (the national need range).
3. **Fit:** first pass before an assessment mission: which districts, what rainfall, what prices, in five minutes.
4. **Missing:** a map; FEWS NET's need figures in the brief; the trend from last month.

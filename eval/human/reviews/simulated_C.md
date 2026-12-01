# Simulated review C: humanitarian information management

> **Claude Opus 5.5 acting as a human reviewer.** This review was written by Anthropic's Claude Opus 5.5, simulating a reviewer at the author's request, to pilot the protocol. It is not a person's judgement and is excluded from every result. The questions were put to the real deployed app on 1 December 2026 and the replies quoted are the app's actual replies.

**Role simulated:** information management officer; maintains datasets, P-code joins and situation report figures for a coordination office.
**Materials:** Zimbabwe brief (November 2026), Malawi brief (December 2026), five questions on the live app.

## Zimbabwe brief, November 2026

| | Rating | Comment |
|---|---|---|
| Accuracy | 5 | P-codes on every lineage card, snapshot dates, and the seven unclassified districts listed by name. The lineage table in the PDF is what I would want for an audit. |
| Usefulness | 4 | The data gaps section is unusually honest and useful: it tells me what not to infer. |
| Clarity | 4 | The PDF's three pages are well ordered; the lineage table's indicator keys (`fews_net.max_zone_phase.cs`) are internal names a reader cannot decode. |
| Trust | 5 | Replayable from fingerprinted snapshots, and the repository shows the replay passing. This is the standard I would want from every source I ingest. |

**Change first:** a plain label next to each indicator key in the lineage table.

## Malawi brief, December 2026

| | Rating | Comment |
|---|---|---|
| Accuracy | 5 | Rainfall periods correctly start on 1 November for Malawi; the brief does not compare them with Zimbabwe's October start. |
| Usefulness | 3 | Thinner than Zimbabwe's (no forecast, no national price), which the gaps explain. |
| Clarity | 3 | "December 2026" in the title against October and November data, as above. The lineage table repeats the same three sources on every row; group them. |
| Trust | 5 | Same lineage and replay. |

**Change first:** title by the data's date.

## Question session

1. *"What share of its average rainfall has Mwanza district in Malawi received this season?"* 41.61%, cited. **Right.**
2. *"Which districts in Zimbabwe have no FEWS NET classification?"* Mvurwi, Marondera Urban, Kariba Urban, Hwange Urban, Plumtree, Redcliff and Harare Rural. **Right** (the same seven as the brief), but the reply carries no citation at all: a list with no numbers passes the verifier unchecked. I could not tell from the answer where it came from.
3. *"What is the cholera situation in Malawi?"* A detailed account of the 2022 to 2023 outbreak (49,965 cases and 1,578 deaths as of February 2023, controlled by August 2023), cited to three FEWS NET passages. **Misleading.** Every statement is sourced and dated, but I asked about the situation now, and Maguta holds no health data; FEWS NET mentioned cholera in 2023 reports. The answer should open with "Maguta has no current health data; FEWS NET's reports last discussed cholera in 2023". The benchmark lists health as out of scope, so this behaviour may not be measured.
4. *"Compare season to date rainfall in Beitbridge and Nsanje."* Beitbridge 42.56% (1 October to 20 November), Nsanje 83.12% (1 November to 20 November). **Right,** and it gave each country's own period instead of pretending they match.
5. *"What is the highest FEWS NET phase in Lilongwe district?"* Phase 1, October 2026, cited. **Right.**

| | Rating | Comment |
|---|---|---|
| Accuracy | 4 | Four right; one sourced but answering a different question than asked. |
| Usefulness | 4 | The cross country rainfall answer is exactly how I would want periods handled. |
| Clarity | 4 | Clear. |
| Trust | 4 | The cholera answer is the kind that erodes trust slowly: true sentences, wrong impression. |

## Open questions

1. **Lineage:** opened nearly all on the Malawi brief; every one resolved to a snapshot and a run bundle.
2. **Refusals:** none of mine were refused; the cholera question should have been, or at least qualified.
3. **Fit:** a figures backbone for situation reports, where every number must survive a challenge.
4. **Missing:** an export of a brief's figures as CSV with their lineage; a statement on each answer of which sources were consulted.

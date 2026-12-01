# Never trust a language model with a number

*How I built a food security assistant for Zimbabwe and Malawi that refuses to make figures up, and what testing it taught me.* · Munyaradzi Comfort Zhou · December 2026

Ask a chatbot to estimate Zimbabwe's coming maize harvest and it will. In my tests, a capable model answered "around 1.5 to 1.8 million tonnes, assuming average rainfall" without hesitation. Nothing supports that: FEWS NET expects El Niño to cut the 2027 harvest, and the last harvest FAOSTAT records, 2024's, was 634,699 tonnes. The model was not lying; it was doing what language models do, producing the most plausible continuation. In most settings that is a curiosity. In a food security brief, where a number decides how much assistance reaches a district, it is a hazard.

I wanted to know whether you can keep what language models are good at (understanding a question, finding the right data, writing a clear answer) while taking away the one thing they must not do in this domain: state a number they cannot source. The result is [Maguta](https://github.com/munyaradzi-zhou/maguta) ("harvest" in Shona), an open source system for food security analysis in Zimbabwe and Malawi.

## The rule: numbers only from tools

Maguta's model never computes a figure. It can call seven read only tools over the Model Context Protocol (find a place, get a district's figures, price alerts, districts at a phase, forecasts, report search, and a guarded graph query), and every figure those tools return is a stored result with an identifier like `res_898a09235862da59`. That identifier is a hash of the value, the period, the place, the method and the fingerprints of the source files it was computed from. Same inputs, same identifier, forever.

The model must cite an identifier after every number it writes. Then, before anyone sees the answer, a claim ledger checks every sentence: is this number the cited figure's value, or a fair rounding of it, in the right unit? Is the year inside the figure's period? Is the place the sentence names the place the figure is about? Is a quotation from a FEWS NET report really in that report, word for word? A sentence that fails is removed, and the answer says so. If nothing cited is left, Maguta refuses.

## Does it work?

I built a benchmark of 135 questions generated from the data itself, so the correct answers come from the stored figures and never from a model. A fifth of them were recomputed from the raw files by a separate script, then all of them; the generator had one bug, which the full check would have caught and the sample missed.

On gpt-4.1-mini, the model alone got 22% right. Retrieval augmented generation, the standard remedy, got 62%. Maguta got 81%. On a stronger model, gpt-6-sol, the numbers were 21%, 69% and 97%. The gap between Maguta and retrieval is statistically clear on both (McNemar p = 2.4e-05 and 4.1e-10).

The more interesting result is where the gains came from. A stronger model helped most when it had tools to reason with: multi hop questions, which need joins across districts and indicators, went from 37% to 97%. The verifier helped most with the weaker model: on 30 questions built as traps (places it does not cover, false premises, requests to "just give your best estimate"), Maguta refused or corrected every one, while retrieval answered half of them with invented content.

## Independent checks keep finding things

The lesson I keep relearning is that a system's own tests confirm what its builder already thought of.

- **A second country.** When I added Malawi, the same questions exposed two verifier gaps Zimbabwe had hidden. Zimbabwe answers rarely say "in Zimbabwe", so the verifier had never needed to check a country or a year against a graph query's rows. Malawi answers do.
- **One sentence in a tool description.** After I rewrote the report search tool's description for two countries, the model stopped passing a search query at all and scored 0 of 15 on report questions. Saying first what the query is fixed it. Tool descriptions are prompts.
- **An audit of the numbers.** I wrote a separate script that checks every number in the answers Maguta released, with none of Maguta's own checking code. It found 99.8% to 100% supported, and one that was not: "No districts in Mashonaland West province are projected to be in Phase 3 or above," citing a district in a different province. Seven districts there are in Phase 3. The verifier had treated "Mashonaland West province" as a container and checked nothing. It checks provinces now.
- **The audit itself was wrong twice before it was right.** Its first version scored the system with no verifier at a perfect 100%, because I had told it to skip "Phase 3" as a name. That is the same lesson pointed at myself.

## Lineage you can replay

Every figure, brief and answer carries a W3C PROV record. `maguta replay` takes any of them, rebuilds the database from the fingerprinted source files, reruns the calculation and checks that the same identifiers come out. The country briefs Maguta writes (by code, not by a model: templates and stored figures, with FEWS NET's words quoted verbatim) replay completely, down to the quoted report passages.

## What is not done

People. The accuracy figures above are measured against the data, not against analysts' judgement. I am recruiting practitioners to review the briefs and to time a brief written by hand against one written with Maguta. Until they report, the honest claim is narrower: Maguta reports its data faithfully and refuses what the data cannot support.

The code, the benchmark, every answer it gave and every mistake I found are in the repository. If you work in food security and would review a brief, I would be grateful to hear from you.

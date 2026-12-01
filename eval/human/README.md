# Human evaluation

Two studies measure the outcomes in Maguta's results framework that no benchmark can: whether people who work in food security trust what Maguta produces, and whether it saves them time.

| Outcome | Indicator | Target | Status (1 December 2026) |
|---|---|---|---|
| Users trust the outputs | Mean reviewer trust rating, 1 to 5 | at least 4, from at least 3 reviewers | **Not measured.** Real reviewers are being recruited. A pilot with simulated reviewers is logged below and does not count. |
| Analysts produce a verified brief faster | Time to a draft brief, by hand and with Maguta | at least 50% less | **Not measured.** Protocol ready; needs analysts. |

## Pilot: simulated reviewers

Before recruiting, the protocol was run end to end with three reviewers **simulated by Claude Opus 5.5** (Anthropic's model, at the author's request), each given a distinct professional role, the two published briefs and a live session with the deployed app. Their questions went to the real app and every reply in the reviews is the app's actual reply. The reviewers' judgements are a model's, not people's.

- **What the pilot is for:** testing that the materials, the form and the session work, and finding faults a careful reader would find, before asking real people for their time.
- **What it is not:** evidence of trust. Its ratings are excluded from the target above and from every results table.

Reviews: [simulated reviewer A](reviews/simulated_A.md) (food security analyst), [B](reviews/simulated_B.md) (markets and prices), [C](reviews/simulated_C.md) (information management). Summary and actions: [log.md](log.md).

## Protocol for real reviewers

**Who.** Three to five people who work in food security, agriculture or humanitarian data: analysts, market monitors, information managers. No one who has worked on Maguta.

**Materials.**
1. The two briefs: [Zimbabwe, November 2026](../../examples/briefs/zimbabwe-2026-11/) and [Malawi, December 2026](../../examples/briefs/malawi-2026-12/), as the web page (lineage on hover) and the PDF.
2. The live app, for a session of five questions of the reviewer's own choosing, at least one about each country.
3. The [rating form](rating_form.md).

The results framework planned five briefs per reviewer. Two exist with distinct data, so each reviewer rates the two briefs and the question session; the plan is updated here rather than padded with repeated briefs.

**Steps.**
1. Consent: the reviewer agrees that their ratings and comments are published here under a role description, without their name unless they ask for it.
2. Read each brief as they would a brief they had to act on. Open the lineage of at least three numbers.
3. Ask five questions on the live app.
4. Fill in the form: four ratings from 1 to 5 and comments for each brief and for the session.
5. A short call or written answers on the open questions.

**Logging.** Each review goes in `reviews/` as written by the reviewer. [log.md](log.md) records every finding, what changed in response (with the pull request), and what did not change and why.

**Data responsibility.** Reviewers see public data only. No personal data is collected beyond what a reviewer chooses to put in their comments. Their names appear only with their written agreement.

## Timed trial

Protocol and log sheet: [timed_trial.md](timed_trial.md).

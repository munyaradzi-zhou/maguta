# Simulated review B: markets and prices

> **Claude Opus 5.5 acting as a human reviewer.** This review was written by Anthropic's Claude Opus 5.5, simulating a reviewer at the author's request, to pilot the protocol. It is not a person's judgement and is excluded from every result. The questions were put to the real deployed app on 1 December 2026 and the replies quoted are the app's actual replies.

**Role simulated:** agricultural economist working on market monitoring and price analysis; uses ALPS and price forecasts for cash transfer value reviews.
**Materials:** Zimbabwe brief (November 2026), Malawi brief (December 2026), five questions on the live app.

## Zimbabwe brief, November 2026

| | Rating | Comment |
|---|---|---|
| Accuracy | 4 | ALPS readings for the national averages (0.53 and 0.39, stress) are consistent with the price series I know. Mbare's April 2022 reading is correctly set aside as stale. |
| Usefulness | 3 | Only two price series, both national averages. For transfer values I need the markets where programmes run, and the brief explains why it has none (local series start in September 2023). Honest, but thin. |
| Clarity | 3 | "(naive model)", "(lightgbm model)" after each forecast means nothing to a programme manager. The forecasts need one plain sentence on how good they are, not a pointer to a backtest file. |
| Trust | 4 | Prediction intervals, not single numbers, and the backtest is public. I trust a forecaster who shows that the last price is hard to beat. |

**Change first:** replace model names with what the reader needs: "forecast, 80% likely between 0.30 and 0.41 USD/kg".

## Malawi brief, December 2026

| | Rating | Comment |
|---|---|---|
| Accuracy | 4 | Market warnings match their lineage. Two stale markets (Lilongwe, Ntcheu) are flagged under gaps, correctly. |
| Usefulness | 3 | Naming the five highest warnings is the right idea, but "Jenda -0.01" is a warning of nothing; the list should stop at markets in stress or worse and say how many are normal. |
| Clarity | 2 | "and 23 other markets lower": lower than what? Lower warnings, I assume, not lower prices. Negative warnings are jargon. No price levels at all, only anomalies: a reader cannot tell whether maize costs 0.20 or 0.60 USD/kg. |
| Trust | 4 | It says plainly that the national price has no reading or forecast. |

**Change first:** show prices as well as warnings, list only markets in stress or worse, and rephrase "lower" as "with lower warnings, all normal".

## Question session

1. *"What is the maize grain price warning in the Nsanje Boma market in Malawi?"* "Stress, 0.6117 standard errors above the seasonal trend (USD/kg) for October 2026." **Right.** Four decimals is false precision.
2. *"What is the forecast maize grain price for Zimbabwe's urban average in January 2027?"* 0.4174 USD/kg, 80% interval 0.3153 to 0.5526, 95% interval 0.2294 to 0.7595, all cited. **Right,** with intervals, which is what I want; the decimals again.
3. *"Which Zimbabwe markets have out of date maize price warnings?"* Mbare, April 2022, 54 months behind; the national averages are current. **Right.**
4. *"Why did maize prices in Mzuzu halve in 2026?"* "I could not produce an answer whose every figure traces to a Maguta result, so I am not giving one. Try a narrower question, e.g. one district or one market." **Not wrong, not useful.** The premise is false (Mzuzu's lowest 2026 price is well above half its December 2025 level); I wanted to be told that, as the app told my colleague about Binga's phase. Suggesting "one market" when I asked about one market is confusing.
5. *"How much did maize meal cost in Lilongwe last week?"* "There is no available figure for the price of maize meal in Lilongwe last week in the data." **Right** (FEWS NET publishes no maize meal series for Malawi), though it could say that weekly prices are not held at all.

| | Rating | Comment |
|---|---|---|
| Accuracy | 5 | Nothing wrong. |
| Usefulness | 3 | The false premise refusal is the weak spot: correcting a premise is more useful than declining it. |
| Clarity | 3 | Round to two decimals; explain "standard errors above the seasonal trend" once in plain words. |
| Trust | 4 | Every figure cited; staleness volunteered. |

## Open questions

1. **Lineage:** yes, for the forecasts: the method string tells me which model was selected for each horizon. Useful to me, not to my manager.
2. **Refusals:** the Mzuzu refusal was the wrong kind of right.
3. **Fit:** monthly price monitoring note, if it covered programme markets and showed price levels.
4. **Missing:** price levels and year on year change; local market forecasts in the brief; exchange rates for local currency prices.

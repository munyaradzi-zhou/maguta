# Maize price forecasts: rolling origin backtest

Origins 2020-09 to 2026-09; horizons 1, 2, 3 months; 26 series; 834 scored points per model. Method: `maguta.forecast.backtest`.

## Accuracy

Two evaluation sets. **All models**: points where the price a year earlier was observed, so seasonal naive can forecast; MASE is scaled by the series' mean absolute 12 month change. **No seasonal reference**: points without it (mostly local markets reporting since late 2023); only naive and LightGBM, MASE scaled by mean absolute 1 month change, and the last column compares with naive.

| Set | Product | h | Model | Points | Series | MAE (USD/kg) | MASE | sMAPE | MAE vs reference |
|---|---|---|---|---|---|---|---|---|---|
| all models | Maize Grain (White) | 1 | lightgbm | 84 | 3 | 0.0323 | 0.42 | 9.2% | 0.48 (seasonal_naive) |
| all models | Maize Grain (White) | 1 | naive | 84 | 3 | 0.0293 | 0.40 | 8.5% | 0.44 (seasonal_naive) |
| all models | Maize Grain (White) | 1 | seasonal_naive | 84 | 3 | 0.0673 | 0.89 | 19.7% | 1.00 (seasonal_naive) |
| all models | Maize Grain (White) | 2 | lightgbm | 80 | 3 | 0.0485 | 0.65 | 14.3% | 0.74 (seasonal_naive) |
| all models | Maize Grain (White) | 2 | naive | 80 | 3 | 0.0501 | 0.67 | 14.5% | 0.77 (seasonal_naive) |
| all models | Maize Grain (White) | 2 | seasonal_naive | 80 | 3 | 0.0654 | 0.92 | 18.8% | 1.00 (seasonal_naive) |
| all models | Maize Grain (White) | 3 | lightgbm | 76 | 3 | 0.0578 | 0.81 | 17.0% | 0.89 (seasonal_naive) |
| all models | Maize Grain (White) | 3 | naive | 76 | 3 | 0.0634 | 0.87 | 18.3% | 0.98 (seasonal_naive) |
| all models | Maize Grain (White) | 3 | seasonal_naive | 76 | 3 | 0.0648 | 0.89 | 18.5% | 1.00 (seasonal_naive) |
| all models | Maize Meal | 1 | lightgbm | 126 | 2 | 0.0335 | 0.46 | 5.9% | 0.41 (seasonal_naive) |
| all models | Maize Meal | 1 | naive | 126 | 2 | 0.0284 | 0.39 | 5.0% | 0.35 (seasonal_naive) |
| all models | Maize Meal | 1 | seasonal_naive | 126 | 2 | 0.0811 | 1.12 | 14.3% | 1.00 (seasonal_naive) |
| all models | Maize Meal | 2 | lightgbm | 124 | 2 | 0.0523 | 0.77 | 9.3% | 0.64 (seasonal_naive) |
| all models | Maize Meal | 2 | naive | 124 | 2 | 0.0400 | 0.56 | 7.1% | 0.49 (seasonal_naive) |
| all models | Maize Meal | 2 | seasonal_naive | 124 | 2 | 0.0818 | 1.17 | 14.4% | 1.00 (seasonal_naive) |
| all models | Maize Meal | 3 | lightgbm | 122 | 2 | 0.0678 | 1.03 | 12.0% | 0.82 (seasonal_naive) |
| all models | Maize Meal | 3 | naive | 122 | 2 | 0.0514 | 0.72 | 9.1% | 0.62 (seasonal_naive) |
| all models | Maize Meal | 3 | seasonal_naive | 122 | 2 | 0.0829 | 1.22 | 14.6% | 1.00 (seasonal_naive) |
| no seasonal reference | Maize Grain (White) | 1 | lightgbm | 129 | 23 | 0.0491 | 1.26 | 9.6% | 1.08 (naive) |
| no seasonal reference | Maize Grain (White) | 1 | naive | 129 | 23 | 0.0455 | 1.18 | 8.9% | 1.00 (naive) |
| no seasonal reference | Maize Grain (White) | 2 | lightgbm | 99 | 13 | 0.0646 | 1.78 | 12.8% | 1.10 (naive) |
| no seasonal reference | Maize Grain (White) | 2 | naive | 99 | 13 | 0.0586 | 1.48 | 11.4% | 1.00 (naive) |
| no seasonal reference | Maize Grain (White) | 3 | lightgbm | 87 | 13 | 0.1217 | 4.10 | 22.3% | 1.72 (naive) |
| no seasonal reference | Maize Grain (White) | 3 | naive | 87 | 13 | 0.0709 | 1.90 | 14.4% | 1.00 (naive) |
| no seasonal reference | Maize Meal | 1 | lightgbm | 6 | 2 | 0.0117 | 0.50 | 2.2% | 0.45 (naive) |
| no seasonal reference | Maize Meal | 1 | naive | 6 | 2 | 0.0258 | 1.10 | 4.8% | 1.00 (naive) |
| no seasonal reference | Maize Meal | 2 | lightgbm | 6 | 2 | 0.0421 | 1.79 | 7.2% | 1.04 (naive) |
| no seasonal reference | Maize Meal | 2 | naive | 6 | 2 | 0.0404 | 1.70 | 7.6% | 1.00 (naive) |
| no seasonal reference | Maize Meal | 3 | lightgbm | 6 | 2 | 0.1126 | 4.74 | 20.3% | 2.08 (naive) |
| no seasonal reference | Maize Meal | 3 | naive | 6 | 2 | 0.0541 | 2.29 | 10.4% | 1.00 (naive) |

## Conformal interval coverage

Calibration on every earlier error of the same model, horizon and kind of series (national averages apart from markets, whose errors are larger). Targets 80% and 95%. The last two columns calibrate on the last 24 months only, as a sensitivity check. Both choices were made after a first run that pooled every series (see the notes).

| Set | Product | h | Model | 80% (n) | 95% (n) | 80%, last 24 months | 95%, last 24 months |
|---|---|---|---|---|---|---|---|
| all models | Maize Grain (White) | 1 | lightgbm | 76% (62) | 95% (62) | 76% | 95% |
| all models | Maize Grain (White) | 1 | naive | 76% (62) | 95% (62) | 76% | 95% |
| all models | Maize Grain (White) | 1 | seasonal_naive | 84% (56) | 95% (56) | 84% | 95% |
| all models | Maize Grain (White) | 2 | lightgbm | 83% (58) | 100% (58) | 83% | 100% |
| all models | Maize Grain (White) | 2 | naive | 72% (58) | 93% (58) | 71% | 93% |
| all models | Maize Grain (White) | 2 | seasonal_naive | 87% (52) | 94% (52) | 87% | 94% |
| all models | Maize Grain (White) | 3 | lightgbm | 89% (54) | 96% (54) | 87% | 96% |
| all models | Maize Grain (White) | 3 | naive | 69% (54) | 89% (54) | 69% | 87% |
| all models | Maize Grain (White) | 3 | seasonal_naive | 90% (48) | 96% (48) | 90% | 96% |
| all models | Maize Meal | 1 | lightgbm | 89% (122) | 99% (122) | 88% | 98% |
| all models | Maize Meal | 1 | naive | 91% (122) | 99% (122) | 87% | 99% |
| all models | Maize Meal | 1 | seasonal_naive | 91% (116) | 100% (116) | 89% | 100% |
| all models | Maize Meal | 2 | lightgbm | 93% (118) | 100% (118) | 90% | 100% |
| all models | Maize Meal | 2 | naive | 90% (118) | 100% (118) | 85% | 100% |
| all models | Maize Meal | 2 | seasonal_naive | 92% (112) | 100% (112) | 88% | 100% |
| all models | Maize Meal | 3 | lightgbm | 94% (114) | 99% (114) | 91% | 99% |
| all models | Maize Meal | 3 | naive | 91% (114) | 100% (114) | 89% | 100% |
| all models | Maize Meal | 3 | seasonal_naive | 94% (108) | 100% (108) | 92% | 100% |
| no seasonal reference | Maize Grain (White) | 1 | lightgbm | 89% (104) | 97% (104) | 88% | 96% |
| no seasonal reference | Maize Grain (White) | 1 | naive | 88% (104) | 97% (104) | 83% | 97% |
| no seasonal reference | Maize Grain (White) | 2 | lightgbm | 93% (72) | 100% (72) | 82% | 97% |
| no seasonal reference | Maize Grain (White) | 2 | naive | 86% (72) | 100% (72) | 79% | 95% |
| no seasonal reference | Maize Grain (White) | 3 | lightgbm | 92% (50) | 96% (50) | 82% | 92% |
| no seasonal reference | Maize Grain (White) | 3 | naive | 86% (50) | 100% (50) | 72% | 92% |
| no seasonal reference | Maize Meal | 1 | lightgbm | not enough (0) | not enough (0) | not enough | not enough |
| no seasonal reference | Maize Meal | 1 | naive | not enough (0) | not enough (0) | not enough | not enough |
| no seasonal reference | Maize Meal | 2 | lightgbm | not enough (0) | not enough (0) | not enough | not enough |
| no seasonal reference | Maize Meal | 2 | naive | not enough (0) | not enough (0) | not enough | not enough |
| no seasonal reference | Maize Meal | 3 | lightgbm | not enough (0) | not enough (0) | not enough | not enough |
| no seasonal reference | Maize Meal | 3 | naive | not enough (0) | not enough (0) | not enough | not enough |

## Model card: Maguta maize price forecasts

**Intended use.** Indicative 1 to 3 month ahead retail prices (USD per kg) for white maize grain and maize meal in Zimbabwe, with intervals, as context for analysts next to observed prices and ALPS warnings. Not for programme triggers, and never in place of an observed price.

**Data.** FEWS NET retail prices (Collected, converted to USD per common unit), monthly means per market, from 2019. National rural and urban averages run from May 2020; most local markets report from September 2023, with gaps. No month is filled in.

**Models.** Naive (last price), seasonal naive (same month last year) and one global LightGBM model per horizon on log price ratios (lags 1, 2, 3 and 12, the price 12 months before the target, target month, product, national flag), refitted every month on data observed by then.

**Selection rule.** Per product, horizon and kind of series, the model with the lowest MAE in this backtest: for national averages on the points every model can forecast, for local markets on their own points (naive against LightGBM; they rarely have a price a year back). It is chosen from this backtest, so its scores flatter it slightly.

National averages (all models set):

| Product | h | Selected | MAE naive | MAE seasonal naive | MAE LightGBM |
|---|---|---|---|---|---|
| Maize Grain (White) | 1 | naive | 0.0293 | 0.0673 | 0.0323 |
| Maize Grain (White) | 2 | lightgbm | 0.0501 | 0.0654 | 0.0485 |
| Maize Grain (White) | 3 | lightgbm | 0.0634 | 0.0648 | 0.0578 |
| Maize Meal | 1 | naive | 0.0284 | 0.0811 | 0.0335 |
| Maize Meal | 2 | naive | 0.0400 | 0.0818 | 0.0523 |
| Maize Meal | 3 | naive | 0.0514 | 0.0829 | 0.0678 |

Local markets (no seasonal reference set):

| Product | h | Selected | MAE naive | MAE LightGBM |
|---|---|---|---|---|
| Maize Grain (White) | 1 | naive | 0.0455 | 0.0491 |
| Maize Grain (White) | 2 | naive | 0.0586 | 0.0646 |
| Maize Grain (White) | 3 | naive | 0.0709 | 0.1217 |
| Maize Meal | 1 | lightgbm | 0.0258 | 0.0117 |
| Maize Meal | 2 | naive | 0.0404 | 0.0421 |
| Maize Meal | 3 | naive | 0.0541 | 0.1126 |

**What the backtest shows.** LightGBM is not reliably better than carrying the last price forward. On local markets without a year of history its MAE relative to naive is 1.08 at h1, 1.10 at h2, 1.72 at h3. Seasonal naive is the weakest model: Zimbabwean maize prices since 2020 follow currency and supply shocks more than the calendar.

**Intervals.** Split conformal from each model's own earlier errors, issued only after 20 of them; coverage is measured above, not assumed. Where coverage is well above the target the intervals are wider than needed; where it is below, narrower.

**Limits.** Short series (13 to 78 observed months); a currency regime change inside the window; two national series carry most of the evaluation; one backtest, with no confidence intervals on the metrics themselves. Retrain and rerun the backtest when prices are refreshed.

## Notes

- A first run calibrated intervals on every series together. Market errors are larger than national ones, so market intervals were too narrow (52% to 79% coverage at the 80% level for 2 and 3 months ahead) and national maize meal intervals too wide (86% to 93%). Calibrating national averages and markets apart is the method reported above.
- MASE in the two sets uses different scales (12 month and 1 month changes) and is not comparable across them.

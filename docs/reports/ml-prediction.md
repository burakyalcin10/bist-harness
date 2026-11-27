# Optional ML study: predicting a 10-day outperformance label

> exploratory discovery analysis, not pre-registered
> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> Discovery period only (2020-01-01 to 2024-12-31); not evaluated on the test period (K-107).

The model's accuracy is above the majority-class baseline in 0 of 3 folds: it does not beat the baseline of always predicting the majority class.

## 1. Question and label

The question is the course's optional prediction exercise (EC-038): can a standard classifier, given what was known at the close of day t, tell which stocks beat XU100 over the next ten trading days? It sets no rule and replaces nothing in the harness.

The label follows the backtest engine's trade: the signal is read at the close of day t, the position opens at the open of day t+1 and closes at the close of day t+10. The label is 1 when the stock's gross return over that window is higher than XU100's over the same days (open of t+1 to close of t+10), otherwise 0. Costs are not part of the label.

- Stock-days used: **32,405** — complete rows of 28 stocks, pooled, 2020-04-20 to 2024-12-17
- Positive label share (%): **49.10** — share of stock-days on which the stock beat XU100 over the window

## 2. Features and what is left out

Every feature is a column of the point-in-time feature table that is filled across the discovery period. All are known at the close of day t.

| Group | Columns |
| --- | --- |
| Event counts (60 days) | bullish_events_60d, bearish_events_60d |
| Sector lag scores | lag_score_5d_pct, lag_score_10d_pct, lag_score_20d_pct, lag_score_60d_pct |
| Sector strength and entry event | sector_strong_20d, entry_event |
| Technical states (one-hot) | rsi_state, supertrend_state, kama_slope, ichimoku_state, volume_regime |
| USD/TRY, policy rate, CPI | usdtry_change_20d_pct, policy_rate, policy_rate_raised_60d, cpi_annual_pct |

Left out: the fundamental columns and the KAP disclosure columns. The fundamental layer covers only a short part of the discovery period and the KAP layer starts after it, so including them leaves almost no rows.

- Candidate stock-days: **37,539** — every stock-day of the discovery period before any row is dropped
- Rows dropped: **5,134** — stock-days left out of the study because a feature or the label is missing
- Dropped: a feature is missing: **4,658** — mostly the warm-up of the indicators and the lag scores at the start of each history, and any day a macro layer has no value yet
- Dropped: the label window leaves the discovery period: **476** — the last 10 trading days of every stock: the label window would need prices after the discovery end, which are never read (K-107)

| Feature that was missing | Rows (a row can miss several) |
| --- | --- |
| lag_score_5d_pct | 2,642 |
| lag_score_10d_pct | 2,782 |
| lag_score_20d_pct | 3,062 |
| lag_score_60d_pct | 4,182 |
| usdtry_change_20d_pct | 600 |
| rsi_state | 420 |
| supertrend_state | 300 |
| kama_slope | 330 |
| ichimoku_state | 2,310 |
| volume_regime | 570 |

## 3. Splits and embargo

Walk-forward by calendar year: the model is fitted on every row from the start of 2020 up to the validation year (an expanding window) and validated on that year. The first 10 trading days of each validation year are held out (embargo): the label windows of the last training rows end before the first validation signal day. The seed is fixed (42).

| Fold (validation year) | Training rows | Training positive (%) | Training ends | Validation rows | Validation positive (%) | Validation starts | Validation ends |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2022 | 11,760 | 49.42 | 2021-12-31 | 6,776 | 47.12 | 2022-01-17 | 2022-12-30 |
| 2023 | 18,816 | 48.70 | 2022-12-30 | 6,636 | 48.43 | 2023-01-16 | 2023-12-29 |
| 2024 | 25,732 | 48.59 | 2023-12-29 | 6,393 | 51.10 | 2024-01-16 | 2024-12-17 |

## 4. ML metrics

Each fold compares the model with two baselines on the validation rows: the training period's majority class, and a seeded coin flip at the training positive rate. The model predicts class 1 when its probability is at least 0.5. These numbers say how well the label is classified, not whether anything is profitable.

| Fold | Model | Accuracy | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| 2022 | Logistic regression | 0.53 | 0.47 | 0.02 | 0.03 |
| 2022 | Majority class | 0.53 | 0.00 | 0.00 | 0.00 |
| 2022 | Random | 0.51 | 0.48 | 0.51 | 0.49 |
| 2023 | Logistic regression | 0.51 | 0.49 | 0.13 | 0.21 |
| 2023 | Majority class | 0.52 | 0.00 | 0.00 | 0.00 |
| 2023 | Random | 0.50 | 0.48 | 0.49 | 0.49 |
| 2024 | Logistic regression | 0.48 | 0.46 | 0.08 | 0.14 |
| 2024 | Majority class | 0.49 | 0.00 | 0.00 | 0.00 |
| 2024 | Random | 0.50 | 0.51 | 0.49 | 0.50 |

The model's accuracy is above the majority-class baseline in 0 of 3 folds: it does not beat the baseline of always predicting the majority class.

## 5. Confusion matrices (ML)

Counts of validation rows by true and predicted class (1 = beat XU100).

| Fold | Model | True 0, predicted 0 | True 0, predicted 1 | True 1, predicted 0 | True 1, predicted 1 |
| --- | --- | --- | --- | --- | --- |
| 2022 | Logistic regression | 3,521 | 62 | 3,137 | 56 |
| 2022 | Majority class | 3,583 | 0 | 3,193 | 0 |
| 2022 | Random | 1,797 | 1,786 | 1,567 | 1,626 |
| 2023 | Logistic regression | 2,986 | 436 | 2,796 | 418 |
| 2023 | Majority class | 3,422 | 0 | 3,214 | 0 |
| 2023 | Random | 1,711 | 1,711 | 1,629 | 1,585 |
| 2024 | Logistic regression | 2,817 | 309 | 3,001 | 266 |
| 2024 | Majority class | 3,126 | 0 | 3,267 | 0 |
| 2024 | Random | 1,565 | 1,561 | 1,660 | 1,607 |

## 6. Finance metrics

The finance side is a separate evaluation. For every day of the validation year the 10% of that day's stocks with the highest model probability (rounded up, so 3 of 28 to 30) become signals; the share is applied day by day, never across the year. The signals run through the same backtest engine as the strategy variants: decided at the close of day t, entered at the open of day t+1, left at the close of day t+10, 0.15% cost per side, one trade per stock at a time, equal weight, cash earns nothing, Sharpe computed with a zero rate on cash. A trade is followed to its exit, so a window can run past the end of its year, but never past the discovery period. Buy-and-hold is the equal-weight basket of the same stocks held without trading.

Top decile by model probability:

| Fold | Window | Days | Signals | Trades | Skipped (overlap) | Cumulative (%) | Sharpe | Max drawdown (%) | Hit rate (%) | Buy-and-hold (%) | Difference (pp) | XU100 (%) | Difference to XU100 (pp) | Warnings |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2022 | 2022-01-17 to 2023-01-13 | 252 | 726 | 201 | 525 | 173.53 | 3.23 | -16.11 | 67.66 | 164.34 | 9.19 | 140.48 | 33.05 | none |
| 2023 | 2023-01-16 to 2024-01-15 | 248 | 711 | 194 | 517 | 49.64 | 1.25 | -22.11 | 52.06 | 86.46 | -36.82 | 61.37 | -11.73 | UNDERPERFORMS_BUY_AND_HOLD; UNDERPERFORMS_XU100 |
| 2024 | 2024-01-16 to 2024-12-31 | 239 | 685 | 187 | 498 | 13.45 | 0.67 | -29.89 | 49.20 | 37.90 | -24.45 | 22.21 | -8.76 | UNDERPERFORMS_BUY_AND_HOLD; UNDERPERFORMS_XU100 |

Control: the same rule with random scores instead of the model's probabilities (seeded), to see what the model adds beyond picking stocks at random.

| Fold | Window | Days | Signals | Trades | Skipped (overlap) | Cumulative (%) | Sharpe | Max drawdown (%) | Hit rate (%) | Buy-and-hold (%) | Difference (pp) | XU100 (%) | Difference to XU100 (pp) | Warnings |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2022 | 2022-01-17 to 2023-01-13 | 252 | 726 | 374 | 352 | 110.83 | 2.73 | -15.28 | 64.17 | 164.34 | -53.51 | 140.48 | -29.65 | UNDERPERFORMS_BUY_AND_HOLD; UNDERPERFORMS_XU100 |
| 2023 | 2023-01-16 to 2024-01-15 | 248 | 711 | 366 | 345 | 29.52 | 0.88 | -24.01 | 56.01 | 86.46 | -56.94 | 61.37 | -31.85 | UNDERPERFORMS_BUY_AND_HOLD; UNDERPERFORMS_XU100 |
| 2024 | 2024-01-16 to 2024-12-31 | 239 | 685 | 352 | 333 | 8.01 | 0.47 | -25.62 | 54.26 | 37.90 | -29.89 | 22.21 | -14.20 | UNDERPERFORMS_BUY_AND_HOLD; UNDERPERFORMS_XU100 |

In 1 of 3 folds the top decile ends above buy-and-hold, in 1 above XU100, and in 3 above the random-score control.

A fold with few trades is a small sample; its cumulative return and Sharpe are noisy and say little. Each fold has one window, shared by the model's run, the random control, buy-and-hold and XU100, so their benchmark numbers are identical within a fold; the windows are about one year each, so no figure here is a multi-year result.

Read the 2022 row with care: all returns are nominal lira returns, and 2022 was a high-inflation year in which every nominal figure, buy-and-hold and XU100 included, is large. Only the differences to the benchmarks and to the random control carry information, and three one-year windows are a small sample.

## 7. Prediction ≠ profitable strategy

A classifier that is right more often than a coin does not make a profitable trading rule, for four reasons that this study shows side by side.

- The ML metrics score every stock-day equally; a strategy acts on a few of them. Accuracy over all rows can improve while the stocks at the top of the ranking do no better than the rest.
- Hitting the label is not earning money: the label ignores cost, and the engine charges 0.15% on entry and on exit. A small statistical edge is removed by costs.
- Returns are asymmetric: precision counts wins, not their size. A few large losses outweigh many small hits, and drawdown and risk do not appear in any ML metric.
- Portfolio rules matter: one trade per stock at a time, overlapping signals skipped, equal weights and idle cash change what the signals earn. Folds are single years, so market regime dominates.

That is why the two sets of numbers are reported separately and why the finance numbers are set against buy-and-hold, XU100 and random picks. Nothing here is a forecast of any price.

## 8. LLM confidence ≠ statistical probability

The model's probability is the output of a fitted function over past labelled rows, and it can be checked against outcomes. A confidence an LLM states in words or as a percentage is generated text: it is not calibrated against outcomes and has no frequency interpretation. The harness therefore never turns an LLM's confidence into a number and never shows this model's probability in an answer; answers carry evidence, labels and checked facts only.

Even the logistic model's probabilities are not calibrated here: they were fitted for classification, were not recalibrated, and a probability of 0.6 is not a 60% chance in any year that was not seen in training.

## 9. Limits

- The model is not evaluated on the test period (K-107): this report reads discovery data only.
- It is not connected to the harness. The harness imports neither this package nor scikit-learn, and the `PREDICTION_REQUEST` guard that refuses price forecasts is unchanged.
- One model family (logistic regression) and one seed; no tuning, no other model was tried, so no model comparison is claimed.
- Three validation years; the same stocks are pooled across days, so rows are correlated and the effective sample is smaller than the row count.
- Rows with a missing feature or label are dropped (section 2); the study does not describe days the features cannot describe.
- All returns are nominal lira returns in a high-inflation market; the large buy-and-hold figures are largely a price-level effect, which is why the label and the comparison are relative to XU100 and to the same stocks held.
- The label is relative to XU100 and gross of costs; a stock can beat the index and still lose money.

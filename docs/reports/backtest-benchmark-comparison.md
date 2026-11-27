# Strategy variants and benchmarks: A to E

> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> Test-period rows are quoted from the one recorded pre-registered run; nothing in this report runs a backtest on the test period.

## 1. Settings and rules

- Holding period (trading days): **10** — exit at the close of day t+10
- Cost per side (%): **0.15** — commission and slippage together (engine cost), paid on entry and on exit
- Discovery period: **2020-01-01 to 2024-12-31** — definitions may be compared here
- Test period: **2025-01-01 to 2026-11-13** — run once, quoted only

| Variant | Entry rule |
| --- | --- |
| A technical | Enter after a bullish reversal event: an RSI local trough or a lower-Bollinger reversal at the close of day t. |
| B technical + sector | Rule A, and on day t the stock's 20-day return is below its peer-group median while that median is above the XU100 20-day return. |
| C + fundamentals | Rule B, and the latest quarter public on day t shows an improving fundamental trend. |
| D + macro | Rule C, and the TCMB policy rate was not raised in the 60 calendar days before day t. |
| E + context | Rule D, and no KAP disclosure tagged regulation or legal in the 5 calendar days before day t. |

A signal is decided at the close of day t. The trade is entered at the open of the next trading day and closed at the close 10 trading days after the signal. One trade per stock at a time; open trades are held with equal weight; cash earns nothing.

Equal weight, the 10-day holding period and zero-return cash are pre-registered choices. They were not optimised on any result, and none is changed here.

## 2. Definition of A: assignment text and implemented rule

The assignment text describes variant A with MACD, a trend condition, support/resistance and volume. The implemented A is different: an RSI local trough or a lower-Bollinger-band reversal at the close of day t (`RSI_LOCAL_TROUGH`, `BOLLINGER_LOWER_TOUCH`), the two bullish reversal events of Scenario 3.

The difference was fixed in the pre-registration before any result existed. A is not changed after pre-registration; the numbers below describe the implemented A, not the assignment's wording.

## 3. Test period 2025-01-01 to 2026-11-13 (quoted from the recorded run)

Source: `runs/study-test-20261117-211858.json`. Numbers are copied, not recomputed.

| Variant | Trades | Cumulative return (%) | Sharpe | Max drawdown (%) | Win rate (%) | vs buy-and-hold (pp) | vs XU100 (pp) | vs sector peers (pp) | Flags |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A technical | 485 | -30.51 | -0.56 | -47.33 | 49.28 | -65.84 | -50.98 | n/a | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| B technical + sector | 108 | 8.46 | 0.30 | -35.02 | 46.30 | -26.87 | -12.01 | -3.94 | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |
| C + fundamentals | 34 | 15.17 | 0.45 | -28.48 | 44.12 | -20.16 | -5.30 | 2.77 | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| D + macro | 34 | 15.17 | 0.45 | -28.48 | 44.12 | -20.16 | -5.30 | 2.77 | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| E + context | 33 | -0.12 | 0.11 | -28.61 | 42.42 | -35.45 | -20.59 | -12.52 | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |

Sharpe uses daily returns, 252 days a year and a zero rate for cash. Sector peers do not apply to A.

## 4. Discovery period, variants A and B, 2020–2024

Computed with 0.15% per side on 2020-01-01 to 2024-12-31. The returns are nominal: the period had high inflation.

| Variant | Window | Trades | Cumulative return (%) | CAGR (%) | Sharpe | Max drawdown (%) | Win rate (%) | Mean trade return (%) | Buy-and-hold (%) | XU100 (%) | Sector peers (%) | Flags |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A technical | 2020-01-02 to 2024-12-31 | 903 | 244.98 | 28.31 | 0.99 | -29.35 | 57.25 | 2.05 | 1,548.88 | 747.96 | n/a | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| B technical + sector | 2020-01-02 to 2024-12-31 | 241 | 225.02 | 26.78 | 0.98 | -29.19 | 56.85 | 2.09 | 1,548.88 | 747.96 | 1,613.10 | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |

## 5. Discovery period, variants C and D (exploratory discovery analysis, not pre-registered)

Fundamental columns before 2025 (K-108): 5,783 stock-days with a fundamental trend, first day 2024-02-02, 30 stocks.

Only the days on which the fundamental layer exists are used; the window starts with its first usable day (not before 2023-01-01) and ends on 2024-12-31.

| Variant | Window | Trades | Cumulative return (%) | CAGR (%) | Sharpe | Max drawdown (%) | Win rate (%) | Mean trade return (%) | Buy-and-hold (%) | XU100 (%) | Sector peers (%) | Flags |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| C + fundamentals | 2024-02-02 to 2024-12-31 | 13 | -9.72 | -10.73 | -0.53 | -19.27 | 38.46 | -0.63 | 26.33 | 13.70 | 23.85 | NEGATIVE_AFTER_COST, UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |
| D + macro | 2024-02-02 to 2024-12-31 | 13 | -9.72 | -10.73 | -0.53 | -19.27 | 38.46 | -0.63 | 26.33 | 13.70 | 23.85 | NEGATIVE_AFTER_COST, UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |

C and D made the same 13 trades. D adds one condition to C: the TCMB policy rate was not raised in the 60 calendar days before the signal day. In this window the condition blocks entries on 73 days (2024-02-02 to 2024-05-21), while the signal days of C's trades run from 2024-07-25 to 2024-11-06 and none falls on a blocked day, so the condition removed none of C's signals. The two rows are one sample, not two results.

The window runs 2024-02-02 to 2024-12-31. Statements are inflation-adjusted under TMS 29 only from the 2024 year-end on (pre-registration section 1), and a report for that period is public only in 2025. Every statement behind these rows therefore describes a period before the adjustment began; the test period reads adjusted statements, a different basis. Read these rows as exploratory.

## 6. Variant E on the discovery period

E has no discovery counterpart: KAP disclosures start in 2025, so the news condition cannot be evaluated before the test period. E is quoted from the test run only.

## 7. Cost sensitivity, discovery

Label: exploratory discovery analysis, not pre-registered.

The same signals and trades at three one-way costs. Entry and exit each pay the cost.

| Variant: Cumulative return (%) | Window | 0.00% | 0.15% | 0.30% |
| --- | --- | --- | --- | --- |
| A technical | 2020-01-02 to 2024-12-31 | 376.65 | 244.98 | 149.61 |
| B technical + sector | 2020-01-02 to 2024-12-31 | 307.70 | 225.02 | 159.05 |
| C + fundamentals | 2024-02-02 to 2024-12-31 | -7.73 | -9.72 | -11.66 |
| D + macro | 2024-02-02 to 2024-12-31 | -7.73 | -9.72 | -11.66 |

| Variant: Sharpe | Window | 0.00% | 0.15% | 0.30% |
| --- | --- | --- | --- | --- |
| A technical | 2020-01-02 to 2024-12-31 | 1.21 | 0.99 | 0.77 |
| B technical + sector | 2020-01-02 to 2024-12-31 | 1.15 | 0.98 | 0.82 |
| C + fundamentals | 2024-02-02 to 2024-12-31 | -0.40 | -0.53 | -0.66 |
| D + macro | 2024-02-02 to 2024-12-31 | -0.40 | -0.53 | -0.66 |

| Variant: Win rate (%) | Window | 0.00% | 0.15% | 0.30% |
| --- | --- | --- | --- | --- |
| A technical | 2020-01-02 to 2024-12-31 | 57.92 | 57.25 | 55.26 |
| B technical + sector | 2020-01-02 to 2024-12-31 | 58.09 | 56.85 | 54.77 |
| C + fundamentals | 2024-02-02 to 2024-12-31 | 38.46 | 38.46 | 38.46 |
| D + macro | 2024-02-02 to 2024-12-31 | 38.46 | 38.46 | 38.46 |

## 8. By year, discovery

Label: exploratory discovery analysis, not pre-registered.

Trades grouped by the year of their signal day, 0.15% per side.

| Variant | Year | Trades | Win rate (%) | Mean trade return (%) |
| --- | --- | --- | --- | --- |
| A technical | 2020 | 178 | 51.69 | 1.76 |
| A technical | 2021 | 204 | 59.31 | 1.75 |
| A technical | 2022 | 104 | 60.58 | 3.24 |
| A technical | 2023 | 214 | 63.55 | 3.43 |
| A technical | 2024 | 203 | 51.72 | 0.56 |
| B technical + sector | 2020 | 51 | 58.82 | 3.14 |
| B technical + sector | 2021 | 57 | 56.14 | 1.27 |
| B technical + sector | 2022 | 27 | 74.07 | 5.62 |
| B technical + sector | 2023 | 48 | 60.42 | 2.88 |
| B technical + sector | 2024 | 58 | 44.83 | -0.34 |
| C + fundamentals | 2024 | 13 | 38.46 | -0.63 |
| D + macro | 2024 | 13 | 38.46 | -0.63 |

## 9. By market regime

Label: exploratory discovery analysis, not pre-registered.

Regime on the signal day: XU100 above (Uptrend) or below (Downtrend) its 200-day average; days before 200 closes exist are Undefined.

| Variant | Regime | Trades | Win rate (%) | Mean trade return (%) |
| --- | --- | --- | --- | --- |
| A technical (discovery) | Downtrend | 126 | 56.35 | 2.66 |
| A technical (discovery) | Undefined | 156 | 44.87 | 0.08 |
| A technical (discovery) | Uptrend | 621 | 60.55 | 2.42 |
| B technical + sector (discovery) | Downtrend | 41 | 56.10 | 3.02 |
| B technical + sector (discovery) | Undefined | 43 | 51.16 | 1.05 |
| B technical + sector (discovery) | Uptrend | 157 | 58.60 | 2.13 |
| C + fundamentals (discovery) | Downtrend | 5 | 60.00 | 1.65 |
| C + fundamentals (discovery) | Uptrend | 8 | 25.00 | -2.06 |
| D + macro (discovery) | Downtrend | 5 | 60.00 | 1.65 |
| D + macro (discovery) | Uptrend | 8 | 25.00 | -2.06 |
| A technical (test, quoted) | Downtrend | 176 | 53.98 | 1.07 |
| A technical (test, quoted) | Uptrend | 309 | 46.60 | 0.27 |
| B technical + sector (test, quoted) | Downtrend | 31 | 45.16 | 0.46 |
| B technical + sector (test, quoted) | Uptrend | 77 | 46.75 | 0.66 |
| C + fundamentals (test, quoted) | Downtrend | 9 | 44.44 | 0.59 |
| C + fundamentals (test, quoted) | Uptrend | 25 | 44.00 | 1.14 |
| D + macro (test, quoted) | Downtrend | 9 | 44.44 | 0.59 |
| D + macro (test, quoted) | Uptrend | 25 | 44.00 | 1.14 |
| E + context (test, quoted) | Downtrend | 8 | 37.50 | -2.47 |
| E + context (test, quoted) | Uptrend | 25 | 44.00 | 1.14 |

## 10. Signal counts and sample warnings

| Variant | Period | Trades | Sample warning | Flags |
| --- | --- | --- | --- | --- |
| A technical | discovery | 903 | none | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| A technical | test (quoted) | 485 | none | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| B technical + sector | discovery | 241 | none | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |
| B technical + sector | test (quoted) | 108 | none | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |
| C + fundamentals | discovery | 13 | Limited sample size | NEGATIVE_AFTER_COST, UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |
| C + fundamentals | test (quoted) | 34 | none | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| D + macro | discovery | 13 | Limited sample size | NEGATIVE_AFTER_COST, UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |
| D + macro | test (quoted) | 34 | none | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100 |
| E + context | discovery | n/a | no discovery counterpart | none |
| E + context | test (quoted) | 33 | none | UNDERPERFORMS_BUY_AND_HOLD, UNDERPERFORMS_XU100, UNDERPERFORMS_SECTOR_PEERS |

Variants C, D and E made 34, 34 and 33 trades in the test period: they differ by at most 1 trade, so the three rows are close to one sample seen through three filters, not three independent results.

## 11. Equity curves

Label: exploratory discovery analysis, not pre-registered.

![Discovery equity curves](img/backtest-discovery-equity.png)

Growth of 1 at 0.15% per side on the discovery period, log scale, with equal-weight buy-and-hold of the same stocks and XU100 as dashed lines. C and D start on the first day of their window.

## 12. Reading and limits

- No variant is selected as the best; all five are reported side by side.
- In short, every variant trailed buy-and-hold in the test period.
- Discovery rows describe past prices under rules fixed in advance. They set no rule, and they were not used to change a rule.
- Returns are nominal. Inflation was high in both periods, so a basket that is always invested gains from the price level alone; the strategies are in the market only part of the days.
- C and D rest on a short window and few trades; E rests on the test period alone. Differences of a few trades are noise.
- Costs, the holding period and the weighting are the pre-registered choices; the cost table shows how much the cost assumption moves the numbers.

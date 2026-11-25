# Scenario 3 — Technical reversal events

> CSE-481 Engineering Economics, Scenario 3: what followed each technical reversal event historically, how often, and by how much? ASELS, the instructor's example, is shown separately.
> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> Every statistic is computed on the discovery period only (2020-01-01 to 2024-12-31). Test-period figures are quoted from the pre-registered run, not recomputed (K-064); the full results are in docs/results/2026-11-17-test-period.md. The instructor's three windows overlap the test period and only count events (K-094).
> An event is a historical observation to be tested, not a trading signal.

## 1. Settings

- Discovery period: **2020-01-01 to 2024-12-31** — every statistic below is computed here
- Test period: **2025-01-01 to 2026-11-13** — run once; its numbers are only quoted
- Data end: **2026-11-16** — last XU100 bar; the descriptive windows end here
- Stocks: **30** — universe stocks with price data
- Bollinger bands: **20, 2** — window and standard deviations
- RSI: **14, Wilder** — trough below 40, peak above 60
- KAMA: **10, 2, 30** — efficiency window, fast and slow constants
- ATR and Supertrend: **10; 10, 3.0** — ATR period; Supertrend period, multiplier
- Ichimoku: **9, 26, 52** — conversion, base and span periods
- Volume: **20-day mean** — volume above it counts as a volume rise
- Support and resistance: **pivot window 5, tolerance 1.5%** — a level is known five days after its pivot
- Primary horizon: **5** — trading days; 1, 3 and 10 days are also reported
- Success: **5-day return in the event's direction > 0** — above 0 for a bullish event, below 0 for a bearish one
- Transaction cost: **0.10** — percent, subtracted from the directional return
- In-sample share: **70.00** — percent of the discovery days (70/30)
- Small sample: **30** — evaluated events below this carry a warning
- Regimes: **XU100 vs 200-day average; XU100 volatility** — 20-day volatility above its 250-day median is high

## 2. Event definitions

- BOLLINGER_LOWER_TOUCH: Previous close at or below the lower Bollinger band (20-day mean minus 2 standard deviations) and today's close back above it.
- BOLLINGER_MIDDLE_TEST: The previous 5 closes were all above the middle Bollinger band and today's low reaches it (bullish); mirrored with the high for bearish. Success means the earlier trend continued; a failure is counted as a rejection.
- BOLLINGER_UPPER_TOUCH: Previous close at or above the upper Bollinger band (20-day mean plus 2 standard deviations) and today's close back below it.
- RSI_LOCAL_TROUGH: Yesterday's RSI(14) was lower than the day before and than today, and below 40.
- RSI_LOCAL_PEAK: Yesterday's RSI(14) was higher than the day before and than today, and above 60.
- SUPERTREND_FLIP: Supertrend (10, 3.0) changes from bearish to bullish (bullish) or from bullish to bearish (bearish).
- KAMA_TURN: The one-day slope of KAMA (10, 2, 30) turns from zero or negative to positive (bullish) or from zero or positive to negative (bearish).
- ICHIMOKU_BREAKOUT: The close moves from inside or below the Ichimoku cloud to above it (bullish) or from inside or above it to below it (bearish). A rejection is a close back at or inside the cloud within the forward window.
- SUPPORT_RESISTANCE_TOUCH: First day on which the low comes within 1.5% of a known pivot low of the last 250 trading days while yesterday's and today's close stay above it (bullish); mirrored with the high and a pivot high for bearish. A pivot is known 5 trading days after it happened.
- KAMA_PRICE_CROSS (added, not pre-registered): The close crosses KAMA (10, 2, 30): from at or below it to above it (bullish), or from at or above it to below it (bearish). Added in this report.
- RSI_TROUGH_VOLUME (RSI trough + volume, the instructor's combined event): An RSI local trough on a day whose volume is above its 20-day mean.
- TREND_REVERSAL (Trend reversal event, the instructor's combined event): A bullish Supertrend flip, Ichimoku breakout or KAMA turn (any of the three).
- STRONG_REVERSAL (Strong combined reversal, the instructor's combined event): A lower-band Bollinger reversal, an RSI local trough, volume above its 20-day mean and a trend reversal event, all on the same day.

Supertrend: the instructor's script produces no Supertrend values (K-023), so its own run reports no flips; this report uses the tool's implementation, which starts the bands on the first ATR day.

Reversal strength: the best move in the event's direction within the next five days, from the event close. Directional 5-day return: the 5-day return, sign-flipped for bearish events; after cost: minus the 0.10% cost.

## 3. All event families, 5-day outcome (discovery)

Pooled across the stocks. Events: days on which the event occurred; evaluated: those with five later bars inside discovery. Bounces and failures add up to the evaluated events. Mean and median 5d are raw returns; directional 5d counts them in the event's direction.

| Family | Events | Evaluated | Bounces | Failures | Bounce rate % | Mean 5d % | Median 5d % | Mean strength % | Directional 5d % | After cost % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | 712 | 709 | 380 | 329 | 53.60 | 0.79 | 0.64 | 5.84 | 0.79 | 0.69 |  |
| BOLLINGER_MIDDLE_TEST:BULLISH | 1,839 | 1,837 | 1,012 | 825 | 55.09 | 0.94 | 0.75 | 5.55 | 0.94 | 0.84 |  |
| BOLLINGER_MIDDLE_TEST:BEARISH | 1,683 | 1,673 | 749 | 924 | 44.77 | 0.94 | 0.72 | 3.72 | -0.94 | -1.04 |  |
| BOLLINGER_UPPER_TOUCH:BEARISH | 1,487 | 1,485 | 627 | 858 | 42.22 | 1.43 | 1.16 | 3.96 | -1.43 | -1.53 |  |
| RSI_LOCAL_TROUGH:BULLISH | 1,753 | 1,747 | 945 | 802 | 54.09 | 1.23 | 0.60 | 5.75 | 1.23 | 1.13 |  |
| RSI_LOCAL_PEAK:BEARISH | 3,979 | 3,969 | 1,657 | 2,312 | 41.75 | 1.43 | 1.18 | 3.97 | -1.43 | -1.53 |  |
| SUPERTREND_FLIP:BULLISH | 503 | 500 | 290 | 210 | 58.00 | 1.58 | 1.07 | 6.18 | 1.58 | 1.48 |  |
| SUPERTREND_FLIP:BEARISH | 517 | 516 | 222 | 294 | 43.02 | 1.07 | 1.12 | 5.19 | -1.07 | -1.17 |  |
| KAMA_TURN:BULLISH | 2,426 | 2,408 | 1,299 | 1,109 | 53.95 | 1.07 | 0.56 | 5.76 | 1.07 | 0.97 |  |
| KAMA_TURN:BEARISH | 2,428 | 2,417 | 1,144 | 1,273 | 47.33 | 0.51 | 0.27 | 4.59 | -0.51 | -0.61 |  |
| ICHIMOKU_BREAKOUT:BULLISH | 860 | 855 | 476 | 379 | 55.67 | 1.35 | 0.72 | 5.74 | 1.35 | 1.25 |  |
| ICHIMOKU_BREAKOUT:BEARISH | 709 | 705 | 311 | 394 | 44.11 | 1.16 | 0.60 | 3.92 | -1.16 | -1.26 |  |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | 2,907 | 2,888 | 1,596 | 1,292 | 55.26 | 0.87 | 0.67 | 5.11 | 0.87 | 0.77 |  |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | 3,957 | 3,941 | 1,671 | 2,270 | 42.40 | 1.26 | 0.96 | 3.71 | -1.26 | -1.36 |  |
| KAMA_PRICE_CROSS:BULLISH | 2,442 | 2,424 | 1,309 | 1,115 | 54.00 | 1.08 | 0.56 | 5.75 | 1.08 | 0.98 |  |
| KAMA_PRICE_CROSS:BEARISH | 2,440 | 2,429 | 1,146 | 1,283 | 47.18 | 0.52 | 0.29 | 4.57 | -0.52 | -0.62 |  |
| RSI_TROUGH_VOLUME:BULLISH | 725 | 725 | 418 | 307 | 57.66 | 1.57 | 1.06 | 6.01 | 1.57 | 1.47 |  |
| TREND_REVERSAL:BULLISH | 3,424 | 3,400 | 1,861 | 1,539 | 54.74 | 1.18 | 0.63 | 5.74 | 1.18 | 1.08 |  |
| STRONG_REVERSAL:BULLISH | 23 | 23 | 12 | 11 | 52.17 | 0.06 | 0.58 | 6.27 | 0.06 | -0.04 | Small sample size (n < 30) |

- Unconditional share of positive 5-day returns: **56.84** — percent of all stock-days in discovery; the market rose, so this is the yardstick for bullish bounce rates rather than 50%

## 4. Forward return distribution (discovery)

Mean and median raw forward return at each horizon, and the spread of the 5-day return (10th to 90th percentile). When mean and median differ much, a few large moves drive the mean.

| Family | Mean 1d % | Mean 3d % | Mean 5d % | Mean 10d % | Median 1d % | Median 3d % | Median 5d % | Median 10d % | P10 5d % | P25 5d % | P75 5d % | P90 5d % |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | -0.08 | 0.18 | 0.79 | 1.75 | 0.07 | 0.16 | 0.64 | 1.24 | -7.12 | -3.12 | 4.77 | 8.98 |
| BOLLINGER_MIDDLE_TEST:BULLISH | 0.03 | 0.46 | 0.94 | 2.35 | 0.00 | 0.40 | 0.75 | 1.92 | -6.92 | -3.04 | 4.75 | 8.99 |
| BOLLINGER_MIDDLE_TEST:BEARISH | 0.23 | 0.58 | 0.94 | 1.80 | 0.07 | 0.36 | 0.72 | 1.43 | -6.06 | -2.98 | 4.49 | 8.42 |
| BOLLINGER_UPPER_TOUCH:BEARISH | 0.26 | 0.88 | 1.43 | 2.87 | 0.13 | 0.77 | 1.16 | 2.12 | -5.83 | -2.54 | 5.02 | 9.48 |
| RSI_LOCAL_TROUGH:BULLISH | 0.19 | 0.66 | 1.23 | 2.34 | 0.00 | 0.40 | 0.60 | 1.72 | -6.13 | -2.58 | 4.54 | 9.37 |
| RSI_LOCAL_PEAK:BEARISH | 0.28 | 0.87 | 1.43 | 3.14 | 0.21 | 0.64 | 1.18 | 2.57 | -6.15 | -2.57 | 5.06 | 9.52 |
| SUPERTREND_FLIP:BULLISH | 0.47 | 0.78 | 1.58 | 2.95 | 0.00 | 0.37 | 1.07 | 2.46 | -5.99 | -2.69 | 5.41 | 10.20 |
| SUPERTREND_FLIP:BEARISH | -0.02 | 0.74 | 1.07 | 2.41 | 0.04 | 0.64 | 1.12 | 2.12 | -6.96 | -3.03 | 5.07 | 10.12 |
| KAMA_TURN:BULLISH | 0.22 | 0.61 | 1.07 | 2.03 | 0.00 | 0.30 | 0.56 | 1.38 | -6.13 | -2.90 | 4.55 | 9.02 |
| KAMA_TURN:BEARISH | -0.01 | 0.39 | 0.51 | 1.63 | 0.07 | 0.27 | 0.27 | 1.22 | -7.05 | -3.41 | 4.16 | 8.39 |
| ICHIMOKU_BREAKOUT:BULLISH | 0.22 | 0.75 | 1.35 | 2.52 | 0.00 | 0.39 | 0.72 | 1.66 | -5.73 | -2.66 | 4.98 | 9.42 |
| ICHIMOKU_BREAKOUT:BEARISH | 0.18 | 0.93 | 1.16 | 2.25 | 0.00 | 0.31 | 0.60 | 1.41 | -6.20 | -2.90 | 4.34 | 8.64 |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | 0.11 | 0.43 | 0.87 | 2.08 | 0.00 | 0.38 | 0.67 | 1.69 | -6.24 | -2.76 | 4.39 | 8.27 |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | 0.28 | 0.80 | 1.26 | 2.66 | 0.10 | 0.47 | 0.96 | 2.08 | -5.87 | -2.62 | 4.69 | 8.93 |
| KAMA_PRICE_CROSS:BULLISH | 0.23 | 0.62 | 1.08 | 2.02 | 0.00 | 0.31 | 0.56 | 1.36 | -6.13 | -2.89 | 4.55 | 8.99 |
| KAMA_PRICE_CROSS:BEARISH | 0.00 | 0.40 | 0.52 | 1.62 | 0.08 | 0.29 | 0.29 | 1.22 | -7.02 | -3.39 | 4.12 | 8.38 |
| RSI_TROUGH_VOLUME:BULLISH | 0.10 | 0.70 | 1.57 | 3.06 | 0.00 | 0.61 | 1.06 | 2.38 | -6.14 | -2.39 | 5.29 | 9.50 |
| TREND_REVERSAL:BULLISH | 0.24 | 0.64 | 1.18 | 2.24 | 0.00 | 0.30 | 0.63 | 1.54 | -6.01 | -2.82 | 4.64 | 9.18 |
| STRONG_REVERSAL:BULLISH | -0.89 | -0.17 | 0.06 | 1.83 | -0.60 | -0.69 | 0.58 | 1.36 | -9.26 | -3.42 | 5.96 | 8.35 |

## 5. Bollinger band touches (discovery)

Lower band: a close back above the band after one at or below it; success is a bounce. Upper band: the mirror image. Middle band: a test of the 20-day mean after five closes on one side; success is continuation of that trend, failure a rejection.

| Event | Family | Evaluated | Success | Failure | Success rate % | Mean 5d % | Median 5d % | Mean strength % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Lower-band reversal | BOLLINGER_LOWER_TOUCH:BULLISH | 709 | 380 | 329 | 53.60 | 0.79 | 0.64 | 5.84 |  |
| Middle-band test from above | BOLLINGER_MIDDLE_TEST:BULLISH | 1,837 | 1,012 | 825 | 55.09 | 0.94 | 0.75 | 5.55 |  |
| Middle-band test from below | BOLLINGER_MIDDLE_TEST:BEARISH | 1,673 | 749 | 924 | 44.77 | 0.94 | 0.72 | 3.72 |  |
| Upper-band reversal | BOLLINGER_UPPER_TOUCH:BEARISH | 1,485 | 627 | 858 | 42.22 | 1.43 | 1.16 | 3.96 |  |

## 6. RSI troughs and peaks (discovery)

| Event | Family | Evaluated | Success | Failure | Success rate % | Mean 5d % | Median 5d % | Mean strength % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| RSI trough below 40 | RSI_LOCAL_TROUGH:BULLISH | 1,747 | 945 | 802 | 54.09 | 1.23 | 0.60 | 5.75 |  |
| RSI peak above 60 | RSI_LOCAL_PEAK:BEARISH | 3,969 | 1,657 | 2,312 | 41.75 | 1.43 | 1.18 | 3.97 |  |
| RSI trough + volume | RSI_TROUGH_VOLUME:BULLISH | 725 | 418 | 307 | 57.66 | 1.57 | 1.06 | 6.01 |  |

## 7. Supertrend flips: continuation (discovery)

Success here is continuation: the 5-day return goes the way of the new Supertrend direction.

| Event | Family | Evaluated | Success | Failure | Success rate % | Mean 5d % | Median 5d % | Mean strength % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Flip to bullish | SUPERTREND_FLIP:BULLISH | 500 | 290 | 210 | 58.00 | 1.58 | 1.07 | 6.18 |  |
| Flip to bearish | SUPERTREND_FLIP:BEARISH | 516 | 222 | 294 | 43.02 | 1.07 | 1.12 | 5.19 |  |

## 8. KAMA turns and price crosses (discovery)

A KAMA turn is a change of sign of the one-day KAMA slope; a price cross (added, not pre-registered) is the close crossing KAMA itself.

| Event | Family | Evaluated | Success | Failure | Success rate % | Mean 5d % | Median 5d % | Mean strength % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Slope turns up | KAMA_TURN:BULLISH | 2,408 | 1,299 | 1,109 | 53.95 | 1.07 | 0.56 | 5.76 |  |
| Slope turns down | KAMA_TURN:BEARISH | 2,417 | 1,144 | 1,273 | 47.33 | 0.51 | 0.27 | 4.59 |  |
| Close crosses above KAMA | KAMA_PRICE_CROSS:BULLISH | 2,424 | 1,309 | 1,115 | 54.00 | 1.08 | 0.56 | 5.75 |  |
| Close crosses below KAMA | KAMA_PRICE_CROSS:BEARISH | 2,429 | 1,146 | 1,283 | 47.18 | 0.52 | 0.29 | 4.57 |  |

## 9. Ichimoku breakouts and rejections (discovery)

A rejection is a breakout followed, within five days, by a close back at or inside the cloud. Rejections are counted on the evaluated breakouts.

| Event | Family | Evaluated | Success | Failure | Success rate % | Mean 5d % | Median 5d % | Mean strength % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Breakout above the cloud | ICHIMOKU_BREAKOUT:BULLISH | 855 | 476 | 379 | 55.67 | 1.35 | 0.72 | 5.74 |  |
| Breakout below the cloud | ICHIMOKU_BREAKOUT:BEARISH | 705 | 311 | 394 | 44.11 | 1.16 | 0.60 | 3.92 |  |

- Rejections of breakouts above the cloud: **421** — of 855 evaluated breakouts, back at or inside the cloud within 5 days
- Rejections of breakouts below the cloud: **425** — of 705 evaluated breakouts, back at or inside the cloud within 5 days

## 10. Regimes: XU100 trend and volatility (discovery)

Bounce rate (5-day success) by the regime on the event day: XU100 above or below its 200-day average, and XU100's 20-day volatility above (high) or below (low) its trailing 250-day median. Untested: no cell carries a p-value; regime stability means the bounce rate stays on the same side of the yardstick in both regimes.

| Family | n, XU100 above 200-day | Bounce %, XU100 above 200-day | n, XU100 below 200-day | Bounce %, XU100 below 200-day |
| --- | --- | --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | 486 | 55.35 | 223 | 49.78 |
| BOLLINGER_MIDDLE_TEST:BULLISH | 1,470 | 52.65 | 367 | 64.85 |
| BOLLINGER_MIDDLE_TEST:BEARISH | 1,214 | 44.56 | 459 | 45.32 |
| BOLLINGER_UPPER_TOUCH:BEARISH | 1,207 | 42.83 | 278 | 39.57 |
| RSI_LOCAL_TROUGH:BULLISH | 1,134 | 54.50 | 613 | 53.34 |
| RSI_LOCAL_PEAK:BEARISH | 3,284 | 42.75 | 685 | 36.93 |
| SUPERTREND_FLIP:BULLISH | 381 | 58.79 | 119 | 55.46 |
| SUPERTREND_FLIP:BEARISH | 398 | 41.71 | 118 | 47.46 |
| KAMA_TURN:BULLISH | 1,814 | 54.91 | 594 | 51.01 |
| KAMA_TURN:BEARISH | 1,835 | 49.37 | 582 | 40.89 |
| ICHIMOKU_BREAKOUT:BULLISH | 704 | 54.83 | 151 | 59.60 |
| ICHIMOKU_BREAKOUT:BEARISH | 540 | 45.93 | 165 | 38.18 |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | 2,131 | 54.25 | 757 | 58.12 |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | 3,050 | 42.52 | 891 | 41.98 |
| KAMA_PRICE_CROSS:BULLISH | 1,814 | 54.91 | 610 | 51.31 |
| KAMA_PRICE_CROSS:BEARISH | 1,835 | 49.37 | 594 | 40.40 |
| RSI_TROUGH_VOLUME:BULLISH | 450 | 57.78 | 275 | 57.45 |
| TREND_REVERSAL:BULLISH | 2,606 | 55.26 | 794 | 53.02 |
| STRONG_REVERSAL:BULLISH | 20 | 55.00 | 3 | 33.33 |

| Family | n, high | Bounce %, high | n, low | Bounce %, low |
| --- | --- | --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | 300 | 56.33 | 248 | 52.42 |
| BOLLINGER_MIDDLE_TEST:BULLISH | 698 | 51.00 | 735 | 53.06 |
| BOLLINGER_MIDDLE_TEST:BEARISH | 838 | 41.65 | 514 | 50.39 |
| BOLLINGER_UPPER_TOUCH:BEARISH | 551 | 44.28 | 630 | 40.16 |
| RSI_LOCAL_TROUGH:BULLISH | 832 | 56.73 | 556 | 49.28 |
| RSI_LOCAL_PEAK:BEARISH | 1,433 | 44.17 | 1,711 | 41.38 |
| SUPERTREND_FLIP:BULLISH | 253 | 61.26 | 151 | 57.62 |
| SUPERTREND_FLIP:BEARISH | 227 | 38.77 | 182 | 46.15 |
| KAMA_TURN:BULLISH | 1,090 | 54.22 | 805 | 56.15 |
| KAMA_TURN:BEARISH | 988 | 50.40 | 901 | 48.17 |
| ICHIMOKU_BREAKOUT:BULLISH | 402 | 55.97 | 326 | 54.91 |
| ICHIMOKU_BREAKOUT:BEARISH | 336 | 44.35 | 265 | 47.55 |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | 1,250 | 55.76 | 1,126 | 54.44 |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | 1,648 | 42.11 | 1,505 | 43.26 |
| KAMA_PRICE_CROSS:BULLISH | 1,090 | 54.22 | 805 | 56.15 |
| KAMA_PRICE_CROSS:BEARISH | 988 | 50.40 | 901 | 48.17 |
| RSI_TROUGH_VOLUME:BULLISH | 341 | 60.70 | 216 | 51.85 |
| TREND_REVERSAL:BULLISH | 1,559 | 55.87 | 1,164 | 55.67 |
| STRONG_REVERSAL:BULLISH | 11 | 54.55 | 7 | 42.86 |

## 11. Single and combined events: ASELS and all stocks (discovery)

The instructor's comparison table. Adding filters makes an event rarer; it does not by itself make what followed it different, and the strong combined event is too rare to judge on one stock.

| Event | ASELS evaluated | ASELS success % | ASELS mean 5d % | ASELS median 5d % | ASELS warning | All evaluated | All success % | All mean 5d % | All warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Bollinger reversal | 26 | 61.54 | 2.61 | 0.57 | Small sample size (n < 30) | 709 | 53.60 | 0.79 |  |
| RSI local trough | 45 | 62.22 | 1.40 | 0.56 |  | 1,747 | 54.09 | 1.23 |  |
| RSI trough + volume | 17 | 64.71 | 1.44 | 0.53 | Limited sample size (n < 30) | 725 | 57.66 | 1.57 |  |
| KAMA bullish turn | 82 | 53.66 | 0.38 | 0.23 |  | 2,408 | 53.95 | 1.07 |  |
| Supertrend bullish flip | 15 | 66.67 | 1.97 | 1.85 | Limited sample size (n < 30) | 500 | 58.00 | 1.58 |  |
| Ichimoku bullish breakout | 35 | 54.29 | 1.40 | 0.88 |  | 855 | 55.67 | 1.35 |  |
| Trend reversal event | 117 | 53.85 | 0.64 | 0.40 |  | 3,400 | 54.74 | 1.18 |  |
| Strong combined reversal | 1 | 100.00 | 0.58 | 0.58 | Very small sample size (n < 30) | 23 | 52.17 | 0.06 | Small sample size (n < 30) |

## 12. Out-of-sample split (70/30 inside discovery)

The instructor's time split: events before the first day of the last 30% of the discovery bars are in-sample, the rest out-of-sample. Stable: both parts on the same side of 50%. A 5-day window of a late in-sample event can reach into the out-of-sample part.

| Family | In-sample n | In-sample bounce rate % | In-sample after cost % | Out-of-sample n | Out-of-sample bounce rate % | Out-of-sample after cost % | Stable | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | 485 | 54.23 | 0.90 | 224 | 52.23 | 0.26 | yes |  |
| BOLLINGER_MIDDLE_TEST:BULLISH | 1,293 | 55.45 | 0.86 | 544 | 54.23 | 0.81 | yes |  |
| BOLLINGER_MIDDLE_TEST:BEARISH | 1,184 | 41.89 | -1.47 | 489 | 51.74 | 0.01 | no |  |
| BOLLINGER_UPPER_TOUCH:BEARISH | 1,046 | 41.78 | -1.69 | 439 | 43.28 | -1.15 | yes |  |
| RSI_LOCAL_TROUGH:BULLISH | 1,187 | 55.60 | 1.44 | 560 | 50.89 | 0.48 | yes |  |
| RSI_LOCAL_PEAK:BEARISH | 2,797 | 41.01 | -1.60 | 1,172 | 43.52 | -1.37 | yes |  |
| SUPERTREND_FLIP:BULLISH | 366 | 60.11 | 1.95 | 134 | 52.24 | 0.20 | yes |  |
| SUPERTREND_FLIP:BEARISH | 369 | 42.28 | -1.40 | 147 | 44.90 | -0.61 | yes |  |
| KAMA_TURN:BULLISH | 1,708 | 54.33 | 1.11 | 700 | 53.00 | 0.63 | yes |  |
| KAMA_TURN:BEARISH | 1,694 | 47.46 | -0.54 | 723 | 47.03 | -0.77 | yes |  |
| ICHIMOKU_BREAKOUT:BULLISH | 605 | 57.69 | 1.63 | 250 | 50.80 | 0.33 | yes |  |
| ICHIMOKU_BREAKOUT:BEARISH | 494 | 41.50 | -1.73 | 211 | 50.24 | -0.15 | no |  |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | 1,894 | 56.34 | 0.91 | 994 | 53.22 | 0.51 | yes |  |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | 2,636 | 41.01 | -1.64 | 1,305 | 45.21 | -0.80 | yes |  |
| KAMA_PRICE_CROSS:BULLISH | 1,724 | 54.41 | 1.12 | 700 | 53.00 | 0.63 | yes |  |
| KAMA_PRICE_CROSS:BEARISH | 1,706 | 47.25 | -0.55 | 723 | 47.03 | -0.77 | yes |  |
| RSI_TROUGH_VOLUME:BULLISH | 507 | 59.76 | 1.81 | 218 | 52.75 | 0.67 | yes |  |
| TREND_REVERSAL:BULLISH | 2,429 | 55.58 | 1.29 | 971 | 52.63 | 0.53 | yes |  |
| STRONG_REVERSAL:BULLISH | 19 | 52.63 | 1.39 | 4 | 50.00 | -6.87 | no | Very small sample size (n < 30) |

- Families that changed side of 50%: **3** — of 19: BOLLINGER_MIDDLE_TEST:BEARISH, ICHIMOKU_BREAKOUT:BEARISH, STRONG_REVERSAL:BULLISH

## 13. Sign tests against chance (discovery)

Exact two-sided binomial test of each family's bounce rate against the unconditional share of 5-day moves in its direction: 56.84% for bullish families (positive returns) and its complement for bearish ones. 50% would be the wrong yardstick: the market rose over discovery, so a bullish label alone starts above 50% and a bearish one below. Events of different stocks fall on the same days, so the p-values are optimistic.

- Families tested: **19** — single, added and combined families
- Expected to pass by chance: **1.00** — at 5%, if none had an effect
- Passing at 5%: **6** — bounce rate differs from the yardstick
- RSI_LOCAL_TROUGH:BULLISH: bounce rate 54.09%, below the yardstick of 56.84%, on 1,747 events, p = 0.022, directional 5d after cost 1.13%.
- KAMA_TURN:BULLISH: bounce rate 53.95%, below the yardstick of 56.84%, on 2,408 events, p = 0.004, directional 5d after cost 0.97%.
- KAMA_TURN:BEARISH: bounce rate 47.33%, above the yardstick of 43.16%, on 2,417 events, p = 0.000, directional 5d after cost -0.61%.
- KAMA_PRICE_CROSS:BULLISH: bounce rate 54.0%, below the yardstick of 56.84%, on 2,424 events, p = 0.005, directional 5d after cost 0.98%.
- KAMA_PRICE_CROSS:BEARISH: bounce rate 47.18%, above the yardstick of 43.16%, on 2,429 events, p = 0.000, directional 5d after cost -0.62%.
- TREND_REVERSAL:BULLISH: bounce rate 54.74%, below the yardstick of 56.84%, on 3,400 events, p = 0.014, directional 5d after cost 1.08%.
- 4 of the 6 passes lie below the yardstick: after those events a move in the event's direction was rarer than on an ordinary day.
- 6 passes among 19 tests, against 1.0 expected by chance; families overlap (a combined event is also a single one) and share market days, so the count overstates the independent evidence.

## 14. Pre-registered event study on the discovery period

The same numbers from the pre-registered runner (study.scenario_3 / scenarios.event_study) on the current data; they must equal this report's single families.

| Family | Events | Bounce rate % | Mean 5d % | Sample warning |
| --- | --- | --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | 712 | 53.60 | 0.79 |  |
| BOLLINGER_MIDDLE_TEST:BULLISH | 1,839 | 55.09 | 0.94 |  |
| BOLLINGER_MIDDLE_TEST:BEARISH | 1,683 | 44.77 | 0.94 |  |
| BOLLINGER_UPPER_TOUCH:BEARISH | 1,487 | 42.22 | 1.43 |  |
| RSI_LOCAL_TROUGH:BULLISH | 1,753 | 54.09 | 1.23 |  |
| RSI_LOCAL_PEAK:BEARISH | 3,979 | 41.75 | 1.43 |  |
| SUPERTREND_FLIP:BULLISH | 503 | 58.00 | 1.58 |  |
| SUPERTREND_FLIP:BEARISH | 517 | 43.02 | 1.07 |  |
| KAMA_TURN:BULLISH | 2,426 | 53.95 | 1.07 |  |
| KAMA_TURN:BEARISH | 2,428 | 47.33 | 0.51 |  |
| ICHIMOKU_BREAKOUT:BULLISH | 860 | 55.67 | 1.35 |  |
| ICHIMOKU_BREAKOUT:BEARISH | 709 | 44.11 | 1.16 |  |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | 2,907 | 55.26 | 0.87 |  |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | 3,957 | 42.40 | 1.26 |  |

- Matches this report's single families: **yes** — events, bounce rate and mean 5d

## 15. Window since 2020: ASELS event counts (2020-01-01 to 2026-11-16) — descriptive window, not the pre-registered test

Descriptive statistics only: how often each event occurred in the window. No forward return is measured, so no event is evaluated on the test period; the pre-registered test-period figures are quoted further down.

- Daily bars: **1,719** — ASELS trading days in the window
- Price change: **6,483.13** — percent from the first to the last close of the window (adjusted prices)
- Daily volatility: **2.87** — standard deviation of daily returns, percent

| Family | Kind | Events |
| --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | single | 36 |
| BOLLINGER_MIDDLE_TEST:BULLISH | single | 81 |
| BOLLINGER_MIDDLE_TEST:BEARISH | single | 98 |
| BOLLINGER_UPPER_TOUCH:BEARISH | single | 69 |
| RSI_LOCAL_TROUGH:BULLISH | single | 59 |
| RSI_LOCAL_PEAK:BEARISH | single | 197 |
| SUPERTREND_FLIP:BULLISH | single | 20 |
| SUPERTREND_FLIP:BEARISH | single | 21 |
| KAMA_TURN:BULLISH | single | 122 |
| KAMA_TURN:BEARISH | single | 122 |
| ICHIMOKU_BREAKOUT:BULLISH | single | 41 |
| ICHIMOKU_BREAKOUT:BEARISH | single | 42 |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | single | 142 |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | single | 173 |
| KAMA_PRICE_CROSS:BULLISH | added | 122 |
| KAMA_PRICE_CROSS:BEARISH | added | 122 |
| RSI_TROUGH_VOLUME:BULLISH | combined | 26 |
| TREND_REVERSAL:BULLISH | combined | 167 |
| STRONG_REVERSAL:BULLISH | combined | 3 |

## 16. Window last 2 years: ASELS event counts (2024-11-16 to 2026-11-16) — descriptive window, not the pre-registered test

Descriptive statistics only: how often each event occurred in the window. No forward return is measured, so no event is evaluated on the test period; the pre-registered test-period figures are quoted further down.

- Daily bars: **500** — ASELS trading days in the window
- Price change: **413.72** — percent from the first to the last close of the window (adjusted prices)
- Daily volatility: **2.92** — standard deviation of daily returns, percent

| Family | Kind | Events |
| --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | single | 10 |
| BOLLINGER_MIDDLE_TEST:BULLISH | single | 21 |
| BOLLINGER_MIDDLE_TEST:BEARISH | single | 29 |
| BOLLINGER_UPPER_TOUCH:BEARISH | single | 19 |
| RSI_LOCAL_TROUGH:BULLISH | single | 14 |
| RSI_LOCAL_PEAK:BEARISH | single | 71 |
| SUPERTREND_FLIP:BULLISH | single | 5 |
| SUPERTREND_FLIP:BEARISH | single | 6 |
| KAMA_TURN:BULLISH | single | 41 |
| KAMA_TURN:BEARISH | single | 42 |
| ICHIMOKU_BREAKOUT:BULLISH | single | 6 |
| ICHIMOKU_BREAKOUT:BEARISH | single | 8 |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | single | 44 |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | single | 42 |
| KAMA_PRICE_CROSS:BULLISH | added | 41 |
| KAMA_PRICE_CROSS:BEARISH | added | 42 |
| RSI_TROUGH_VOLUME:BULLISH | combined | 9 |
| TREND_REVERSAL:BULLISH | combined | 51 |
| STRONG_REVERSAL:BULLISH | combined | 2 |

## 17. Window last 1 year: ASELS event counts (2025-11-16 to 2026-11-16) — descriptive window, not the pre-registered test

Descriptive statistics only: how often each event occurred in the window. No forward return is measured, so no event is evaluated on the test period; the pre-registered test-period figures are quoted further down.

- Daily bars: **250** — ASELS trading days in the window
- Price change: **83.72** — percent from the first to the last close of the window (adjusted prices)
- Daily volatility: **3.17** — standard deviation of daily returns, percent

| Family | Kind | Events |
| --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | single | 7 |
| BOLLINGER_MIDDLE_TEST:BULLISH | single | 7 |
| BOLLINGER_MIDDLE_TEST:BEARISH | single | 16 |
| BOLLINGER_UPPER_TOUCH:BEARISH | single | 8 |
| RSI_LOCAL_TROUGH:BULLISH | single | 11 |
| RSI_LOCAL_PEAK:BEARISH | single | 28 |
| SUPERTREND_FLIP:BULLISH | single | 2 |
| SUPERTREND_FLIP:BEARISH | single | 2 |
| KAMA_TURN:BULLISH | single | 21 |
| KAMA_TURN:BEARISH | single | 21 |
| ICHIMOKU_BREAKOUT:BULLISH | single | 5 |
| ICHIMOKU_BREAKOUT:BEARISH | single | 7 |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | single | 31 |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | single | 26 |
| KAMA_PRICE_CROSS:BULLISH | added | 21 |
| KAMA_PRICE_CROSS:BEARISH | added | 21 |
| RSI_TROUGH_VOLUME:BULLISH | combined | 8 |
| TREND_REVERSAL:BULLISH | combined | 28 |
| STRONG_REVERSAL:BULLISH | combined | 2 |

## 18. Test period (quoted from the pre-registered run)

Quoted from runs/study-test-20261117-211858.json (2025-01-01 to 2026-11-13), the one pre-registered test run; nothing here is recomputed (K-064). The discovery column is this report's. A family 'crossed 50%' when its bounce rate is on different sides of 50% in the two periods. Added and combined families were not part of the run.

| Family | Test events | Test evaluated | Test bounce rate % | Test mean 5d % | Test median 5d % | Discovery bounce rate % | Crossed 50% | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BOLLINGER_LOWER_TOUCH:BULLISH | 349 | 349 | 60.17 | 1.32 | 1.14 | 53.60 | no |  |
| BOLLINGER_MIDDLE_TEST:BULLISH | 689 | 688 | 48.98 | 0.28 | -0.08 | 55.09 | yes |  |
| BOLLINGER_MIDDLE_TEST:BEARISH | 843 | 824 | 50.49 | 0.54 | -0.10 | 44.77 | yes |  |
| BOLLINGER_UPPER_TOUCH:BEARISH | 450 | 446 | 51.12 | -0.41 | -0.08 | 42.22 | yes |  |
| RSI_LOCAL_TROUGH:BULLISH | 927 | 915 | 59.23 | 1.18 | 0.86 | 54.09 | no |  |
| RSI_LOCAL_PEAK:BEARISH | 1,109 | 1,104 | 51.63 | -0.16 | -0.20 | 41.75 | yes |  |
| SUPERTREND_FLIP:BULLISH | 218 | 210 | 52.86 | 0.62 | 0.35 | 58.00 | no |  |
| SUPERTREND_FLIP:BEARISH | 219 | 219 | 42.47 | 0.97 | 1.02 | 43.02 | no |  |
| KAMA_TURN:BULLISH | 1,032 | 1,020 | 51.18 | 0.86 | 0.26 | 53.95 | no |  |
| KAMA_TURN:BEARISH | 1,022 | 1,016 | 49.90 | 0.23 | 0.00 | 47.33 | no |  |
| ICHIMOKU_BREAKOUT:BULLISH | 397 | 394 | 47.72 | 0.30 | -0.16 | 55.67 | yes |  |
| ICHIMOKU_BREAKOUT:BEARISH | 421 | 420 | 49.05 | 0.45 | 0.23 | 44.11 | no |  |
| SUPPORT_RESISTANCE_TOUCH:BULLISH | 1,597 | 1,581 | 49.53 | 0.22 | 0.00 | 55.26 | yes |  |
| SUPPORT_RESISTANCE_TOUCH:BEARISH | 1,588 | 1,576 | 48.35 | 0.39 | 0.16 | 42.40 | no |  |

- Families that crossed 50%: **6** — of 14 quoted: BOLLINGER_MIDDLE_TEST:BULLISH, BOLLINGER_MIDDLE_TEST:BEARISH, BOLLINGER_UPPER_TOUCH:BEARISH, RSI_LOCAL_PEAK:BEARISH, ICHIMOKU_BREAKOUT:BULLISH, SUPPORT_RESISTANCE_TOUCH:BULLISH

## 19. Interpretation and limits

- 6 of 19 families have a bounce rate that differs from the unconditional share at 5%, against 1.0 expected by chance; the shared days make that comparison generous.
- 3 of 19 families changed side of 50% between the first 70% and the last 30% of discovery.
- The directional return after a 0.10% cost is the size that matters; a bounce rate above 50% with a near-zero directional return describes frequent small moves.
- Combined events are rare: the strong combined reversal carries a small-sample warning, so no conclusion is drawn from it. Regime cells are untested; the windows count events and evaluate none (K-094).

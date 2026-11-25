# Scenario 2 — Weekday and multi-day patterns

> CSE-481 Engineering Economics, Scenario 2: do weekday and multi-day return patterns hold beyond chance, after a transaction cost and out of sample, for the 30 stocks and their sectors? THYAO, the instructor's example, is shown separately.
> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> Every pattern is tested on the discovery period only (2020-01-01 to 2024-12-31). Test-period figures are quoted from the pre-registered run, not recomputed (K-064); the full results are in docs/results/2026-11-17-test-period.md. The instructor's three windows overlap the test period and are descriptive (K-094).
> A calendar pattern describes past returns; this report does not treat one as a trading signal.

## 1. Settings

- Discovery period: **2020-01-01 to 2024-12-31** — every pattern below is tested here
- Test period: **2025-01-01 to 2026-11-13** — run once; its numbers are only quoted
- Data end: **2026-11-16** — last XU100 bar; the descriptive windows end here
- Patterns: **5** — the pre-registered family, tested together
- Stocks: **30** — universe stocks with price data
- Sectors: **20** — peer groups, each as an equal-weight index
- Transaction cost: **0.10** — percent, subtracted once from each outcome
- In-sample share: **70.00** — percent of the days for the instructor's split
- Permutations: **2,000** — shuffles of the outcomes, seed 42
- Significance level: **0.05** — two-sided, before and after the correction
- Bonferroni factor: **5** — p-values are multiplied by the number of patterns
- Market regime: **XU100 vs its 200-day average** — label of the last XU100 bar before a unit starts

## 2. Patterns and how to read them

- WEEKDAY_MEANS: Average, median and share of positive daily returns for each weekday. The p-value tests whether the gap between the best and the worst weekday could be chance.
- MON_WEAK_FRI_STRONG: Weeks with all five trading days. Condition: Monday's return is negative. Outcome: Friday's return of the same week.
- THREE_DOWN_TWO_UP: Weeks with all five trading days. Condition: Monday, Tuesday and Wednesday all negative. Outcome: the compound Thursday-Friday return of the same week.
- POST_LARGE_DOWN_REVERSION: Condition: a daily return below minus 2 standard deviations of the previous 60 daily returns. Outcome: the next day's return.
- END_OF_WEEK_CONTINUATION: Weeks with all five trading days. Outcome: Friday's return counted in the direction of the compound Monday-Thursday return, so a positive value means Friday continued the week's direction.

Difference from the instructor's script (K-014): the script defines its pattern as Mon, Tue, Wed down **and** Thu, Fri up, then reports the Thu-Fri return of those weeks as the return after the pattern. That return is positive by construction (its positive rate is always 100%). Here a condition reads only days before the outcome; the script's full-pattern weeks are only counted.

- Edge: what the pattern claims, the conditional mean minus the mean of all units (for the direction pattern, the mean in the week's direction; for weekdays, the best weekday's mean minus the all-days mean).
- Positive rate measures frequency, not size: small gains and large losses can give a high positive rate with a negative mean. Read it with the event count: 1 of 1 and 100 of 100 are both 100%, with very different evidence.
- Mean and median: when they differ much, a few extreme days drive the mean.
- Random comparison: the p-value shuffles the outcomes against the conditions 2,000 times and asks how often a random assignment looks at least as strong. The all-units mean is the unconditional comparison.
- After cost: the conditional mean minus a 0.10% cost, as in the instructor's script. In-sample and out-of-sample: the first 70% and the last 30% of the discovery days (the instructor's split).

## 3. THYAO weekday statistics (discovery)

THYAO's calendar results were seen before the protocol was written, so its rows are not pre-registered; it is shown because it is the instructor's example.

- Daily observations: **1,250** — daily returns in discovery

| Weekday | Observations | Average % | Median % | Std dev % | Positive rate % |
| --- | --- | --- | --- | --- | --- |
| Mon | 251 | 0.43 | 0.21 | 3.23 | 53.39 |
| Tue | 250 | 0.17 | -0.08 | 2.75 | 47.60 |
| Wed | 251 | -0.00 | -0.15 | 2.82 | 45.82 |
| Thu | 251 | 0.61 | 0.53 | 2.65 | 58.57 |
| Fri | 247 | 0.16 | -0.08 | 2.39 | 46.96 |

A positive weekday average is not a rule: when the standard deviation is ten times the average, single days vary far more than the weekday effect.

## 4. THYAO patterns (discovery)

| Pattern | Occurrences | Conditional mean % | Conditional median % | Positive rate % | Unconditional mean % | Edge (pp) | After cost % | In-sample (70%) | Out-of-sample (30%) | p | Bonferroni p | Flags |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| WEEKDAY_MEANS | 1,250 | n/a | n/a | n/a | n/a | 0.34 | 0.51 | Mon | Thu | 0.099 | 0.492 | NOT_SIGNIFICANT, UNSTABLE_OUT_OF_SAMPLE |
| MON_WEAK_FRI_STRONG | 101 | 0.12 | -0.17 | 41.58 | 0.15 | -0.03 | 0.02 | 0.06 | -0.24 | 0.874 | 1.000 | NOT_SIGNIFICANT, UNSTABLE_OUT_OF_SAMPLE |
| THREE_DOWN_TWO_UP | 32 | 2.46 | 2.29 | 75.00 | 0.81 | 1.65 | 2.36 | 2.79 | 0.34 | 0.026 | 0.130 | NOT_SIGNIFICANT |
| POST_LARGE_DOWN_REVERSION | 23 | 1.92 | 1.80 | 65.22 | 0.33 | 1.59 | 1.82 | 1.42 | 2.28 | 0.219 | 1.000 | NOT_SIGNIFICANT |
| END_OF_WEEK_CONTINUATION | 225 | -0.00 | 0.14 | 52.44 | 0.15 | -0.00 | -0.10 | -0.13 | 0.28 | 0.909 | 1.000 | NOT_SIGNIFICANT, UNSTABLE_OUT_OF_SAMPLE, NEGATIVE_AFTER_COST |

- Instructor's full-pattern weeks: **13** — Mon, Tue, Wed down and Thu, Fri up; counted, not used as an outcome (K-014)
- THREE_DOWN_TWO_UP occurrences: **32** — weeks with Mon to Wed down; their Thu-Fri return is the outcome

In-sample and out-of-sample columns show the edge (pp) of each part; for weekdays, the best weekday of each part. A sign change between them is flagged UNSTABLE_OUT_OF_SAMPLE.

## 5. Window since 2020: THYAO weekday statistics (2020-01-01 to 2026-11-16) — descriptive window, not the pre-registered test

Descriptive statistics only: THYAO's mean daily return by weekday in the window and how often each pattern's condition occurred. This is not a pre-registered test: no p-value, no edge and no outcome after a pattern is computed here; the pre-registered test-period result is quoted further down.

- Daily observations: **1,718** — daily returns in the window

| Weekday | Observations | Average % | Median % | Std dev % | Positive rate % |
| --- | --- | --- | --- | --- | --- |
| Mon | 345 | 0.38 | 0.10 | 3.00 | 51.88 |
| Tue | 344 | 0.15 | -0.17 | 2.58 | 47.09 |
| Wed | 344 | -0.08 | -0.17 | 2.71 | 45.64 |
| Thu | 344 | 0.47 | 0.48 | 2.45 | 56.69 |
| Fri | 341 | 0.16 | -0.07 | 2.27 | 48.68 |

- Complete weeks: **306** — weeks with all five trading days
- Weeks with Monday down: **138** — condition of MON_WEAK_FRI_STRONG; Friday's outcome is not measured here
- Weeks with Monday to Wednesday down: **41** — condition of THREE_DOWN_TWO_UP
- Weeks matching the instructor's full pattern: **13** — Mon, Tue, Wed down and Thu, Fri up: a count only (K-014)
- Large-drop days: **36** — daily return below −2 standard deviations of the previous 60 returns

## 6. Window last 2 years: THYAO weekday statistics (2024-11-16 to 2026-11-16) — descriptive window, not the pre-registered test

Descriptive statistics only: THYAO's mean daily return by weekday in the window and how often each pattern's condition occurred. This is not a pre-registered test: no p-value, no edge and no outcome after a pattern is computed here; the pre-registered test-period result is quoted further down.

- Daily observations: **500** — daily returns in the window

| Weekday | Observations | Average % | Median % | Std dev % | Positive rate % |
| --- | --- | --- | --- | --- | --- |
| Mon | 101 | 0.21 | -0.16 | 2.27 | 46.53 |
| Tue | 101 | 0.06 | -0.25 | 2.02 | 44.55 |
| Wed | 99 | -0.32 | -0.20 | 2.35 | 45.45 |
| Thu | 99 | 0.10 | 0.17 | 1.78 | 51.52 |
| Fri | 100 | 0.17 | 0.12 | 1.89 | 54.00 |

- Complete weeks: **87** — weeks with all five trading days
- Weeks with Monday down: **40** — condition of MON_WEAK_FRI_STRONG; Friday's outcome is not measured here
- Weeks with Monday to Wednesday down: **10** — condition of THREE_DOWN_TWO_UP
- Weeks matching the instructor's full pattern: **0** — Mon, Tue, Wed down and Thu, Fri up: a count only (K-014)
- Large-drop days: **13** — daily return below −2 standard deviations of the previous 60 returns

## 7. Window last 1 year: THYAO weekday statistics (2025-11-16 to 2026-11-16) — descriptive window, not the pre-registered test

Descriptive statistics only: THYAO's mean daily return by weekday in the window and how often each pattern's condition occurred. This is not a pre-registered test: no p-value, no edge and no outcome after a pattern is computed here; the pre-registered test-period result is quoted further down.

- Daily observations: **250** — daily returns in the window

| Weekday | Observations | Average % | Median % | Std dev % | Positive rate % |
| --- | --- | --- | --- | --- | --- |
| Mon | 52 | 0.04 | -0.21 | 2.27 | 42.31 |
| Tue | 51 | 0.24 | -0.17 | 1.84 | 49.02 |
| Wed | 50 | -0.12 | -0.28 | 2.66 | 46.00 |
| Thu | 48 | -0.09 | -0.12 | 2.01 | 43.75 |
| Fri | 49 | 0.39 | 0.23 | 1.75 | 59.18 |

- Complete weeks: **44** — weeks with all five trading days
- Weeks with Monday down: **22** — condition of MON_WEAK_FRI_STRONG; Friday's outcome is not measured here
- Weeks with Monday to Wednesday down: **4** — condition of THREE_DOWN_TWO_UP
- Weeks matching the instructor's full pattern: **0** — Mon, Tue, Wed down and Thu, Fri up: a count only (K-014)
- Large-drop days: **7** — daily return below −2 standard deviations of the previous 60 returns

## 8. Thirty stocks (discovery)

Each pattern tested on each stock. 'Expected by chance' is the number of stocks that would pass if no pattern had any effect: 5% of the stocks before the correction and 1% after it. Positive after cost: stocks whose conditional mean minus the 0.10% cost is above 0. Unstable 70/30: the edge changes sign between the first 70% and the last 30% of discovery.

| Pattern | Tested | Pass at 5% | Expected by chance | Pass after correction | Expected after correction | Median edge (pp) | Positive edge | Positive after cost | Unstable 70/30 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| WEEKDAY_MEANS | 30 | 6 | 1.50 | 1 | 0.30 | 0.28 | 30 | 30 | 27 |
| MON_WEAK_FRI_STRONG | 30 | 2 | 1.50 | 0 | 0.30 | 0.02 | 15 | 23 | 12 |
| THREE_DOWN_TWO_UP | 30 | 6 | 1.50 | 0 | 0.30 | 0.43 | 25 | 29 | 14 |
| POST_LARGE_DOWN_REVERSION | 30 | 2 | 1.50 | 2 | 0.30 | 0.06 | 17 | 19 | 14 |
| END_OF_WEEK_CONTINUATION | 30 | 2 | 1.50 | 0 | 0.30 | -0.01 | 14 | 9 | 12 |

Per stock: edge in percentage points and, in brackets, the Bonferroni p-value; an asterisk marks a pass after the correction.

| Name | Group | WEEKDAY_MEANS | MON_WEAK_FRI_STRONG | THREE_DOWN_TWO_UP | POST_LARGE_DOWN_REVERSION | END_OF_WEEK_CONTINUATION |
| --- | --- | --- | --- | --- | --- | --- |
| AKBNK | Banking | +0.29 (1.000) | -0.26 (1.000) | -1.00 (1.000) | -2.04 (0.033)* | +0.44 (0.077) |
| AKSEN | Electric Utilities | +0.24 (1.000) | -0.16 (1.000) | +1.75 (0.188) | +0.27 (1.000) | -0.32 (0.270) |
| ARCLK | Durables | +0.48 (0.077) | -0.10 (1.000) | +0.21 (1.000) | +0.06 (1.000) | -0.01 (1.000) |
| ASELS | Defense / Vehicles | +0.35 (0.507) | +0.12 (1.000) | +0.83 (1.000) | +1.30 (1.000) | +0.01 (1.000) |
| BIMAS | Retail | +0.26 (1.000) | +0.20 (1.000) | +0.43 (1.000) | -0.46 (1.000) | +0.17 (1.000) |
| CCOLA | Food & Beverage | +0.33 (0.062) | -0.19 (1.000) | -1.00 (0.105) | +0.27 (1.000) | +0.10 (1.000) |
| ECILC | Healthcare / Pharma | +0.41 (0.220) | +0.38 (0.400) | +2.18 (0.055) | +1.58 (1.000) | -0.34 (0.158) |
| EKGYO | Real Estate | +0.50 (0.033)* | -0.52 (0.142) | -0.24 (1.000) | +0.18 (1.000) | +0.32 (0.692) |
| ENJSA | Electric Utilities | +0.33 (0.142) | -0.10 (1.000) | +0.18 (1.000) | -0.12 (1.000) | -0.09 (1.000) |
| ENKAI | Construction | +0.20 (1.000) | +0.05 (1.000) | +0.43 (1.000) | +0.45 (1.000) | -0.22 (0.380) |
| EREGL | Steel | +0.23 (0.490) | -0.16 (1.000) | +1.55 (0.210) | -0.87 (1.000) | +0.06 (1.000) |
| FROTO | Automotive | +0.19 (1.000) | +0.12 (1.000) | +0.04 (1.000) | +0.33 (1.000) | -0.07 (1.000) |
| GUBRF | Chemicals / Fertilizer | +0.38 (0.425) | +0.20 (1.000) | +0.12 (1.000) | -3.79 (0.015)* | -0.19 (1.000) |
| ISMEN | Brokerage | +0.35 (0.325) | +0.48 (0.092) | +0.76 (1.000) | +0.74 (1.000) | +0.25 (1.000) |
| KCHOL | Holding | +0.24 (1.000) | -0.21 (1.000) | +0.35 (1.000) | -0.48 (1.000) | +0.04 (1.000) |
| KRDMD | Steel | +0.35 (0.587) | -0.17 (1.000) | +0.78 (1.000) | -0.34 (1.000) | +0.10 (1.000) |
| MAVI | Retail | +0.28 (0.644) | -0.08 (1.000) | -0.20 (1.000) | -0.35 (1.000) | -0.03 (1.000) |
| MGROS | Retail | +0.16 (1.000) | +0.08 (1.000) | +0.06 (1.000) | +0.05 (1.000) | +0.19 (1.000) |
| MPARK | Healthcare / Pharma | +0.14 (1.000) | +0.22 (1.000) | +0.32 (1.000) | +0.55 (1.000) | -0.13 (1.000) |
| OYAKC | Cement | +0.30 (0.914) | -0.31 (0.460) | +0.35 (1.000) | -0.31 (1.000) | +0.19 (1.000) |
| PETKM | Energy / Petrochemicals | +0.30 (0.328) | +0.05 (1.000) | +0.74 (1.000) | +0.72 (1.000) | -0.05 (1.000) |
| PGSUS | Airlines / Transport | +0.16 (1.000) | +0.23 (1.000) | +0.95 (1.000) | +0.55 (1.000) | -0.22 (1.000) |
| SASA | Chemicals / Fertilizer | +0.20 (1.000) | +0.19 (1.000) | +0.09 (1.000) | +0.27 (1.000) | +0.12 (1.000) |
| TCELL | Telecom | +0.24 (0.912) | +0.15 (1.000) | +0.72 (1.000) | -0.07 (1.000) | -0.27 (0.343) |
| THYAO | Airlines / Transport | +0.34 (0.492) | -0.03 (1.000) | +1.65 (0.130) | +1.59 (1.000) | -0.00 (1.000) |
| TOASO | Automotive | +0.24 (1.000) | +0.05 (1.000) | +0.58 (1.000) | +0.26 (1.000) | -0.06 (1.000) |
| TRALT | Mining | +0.34 (0.128) | +0.22 (1.000) | +1.59 (0.914) | -0.15 (1.000) | -0.06 (1.000) |
| TTKOM | Telecom | +0.23 (1.000) | -0.01 (1.000) | +0.87 (1.000) | +0.01 (1.000) | -0.03 (1.000) |
| TUPRS | Energy / Petrochemicals | +0.24 (1.000) | -0.14 (1.000) | -0.21 (1.000) | -0.45 (1.000) | +0.21 (1.000) |
| TURSG | Insurance | +0.29 (1.000) | -0.23 (1.000) | +1.78 (0.230) | -1.02 (0.872) | +0.36 (0.919) |

- Matches the pre-registered runner: **yes** — the pass counts equal scenarios.calendar_study on the current data
- Matches the recorded run's discovery half: **yes** — the pass counts equal those in the pre-registered run's file

## 9. Sectors (discovery)

Each sector is an equal-weight index of its peer group (universe and reference stocks with data): each day the mean daily return of the members that traded that day and the day before. The same patterns and tests as for the stocks.

| Pattern | Tested | Pass at 5% | Expected by chance | Pass after correction | Expected after correction | Median edge (pp) | Positive edge | Positive after cost | Unstable 70/30 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| WEEKDAY_MEANS | 20 | 6 | 1.00 | 0 | 0.20 | 0.25 | 20 | 20 | 20 |
| MON_WEAK_FRI_STRONG | 20 | 0 | 1.00 | 0 | 0.20 | -0.01 | 7 | 18 | 15 |
| THREE_DOWN_TWO_UP | 20 | 0 | 1.00 | 0 | 0.20 | 0.30 | 15 | 20 | 10 |
| POST_LARGE_DOWN_REVERSION | 20 | 0 | 1.00 | 0 | 0.20 | 0.77 | 14 | 15 | 7 |
| END_OF_WEEK_CONTINUATION | 20 | 0 | 1.00 | 0 | 0.20 | 0.06 | 14 | 6 | 8 |

| Name | Group | WEEKDAY_MEANS | MON_WEAK_FRI_STRONG | THREE_DOWN_TWO_UP | POST_LARGE_DOWN_REVERSION | END_OF_WEEK_CONTINUATION |
| --- | --- | --- | --- | --- | --- | --- |
| Airlines / Transport | THYAO, PGSUS, TAVHL, CLEBI | +0.24 (1.000) | -0.03 (1.000) | +0.69 (1.000) | +1.29 (1.000) | +0.07 (1.000) |
| Automotive | FROTO, TOASO, DOAS | +0.20 (1.000) | +0.20 (0.985) | +0.23 (1.000) | +0.82 (1.000) | +0.01 (1.000) |
| Banking | AKBNK, GARAN, ISCTR, YKBNK, HALKB, VAKBN | +0.22 (1.000) | -0.02 (1.000) | -0.41 (1.000) | -1.17 (0.395) | +0.17 (1.000) |
| Brokerage | ISMEN, GEDIK, INFO, OSMEN | +0.25 (0.730) | -0.03 (1.000) | +0.38 (1.000) | +1.10 (1.000) | +0.21 (1.000) |
| Cement | OYAKC, CIMSA, AKCNS, NUHCM, BTCIM | +0.29 (0.160) | -0.06 (1.000) | +0.58 (0.960) | +0.72 (1.000) | -0.06 (1.000) |
| Chemicals / Fertilizer | SASA, GUBRF, ALKIM, HEKTS, BAGFS | +0.24 (0.440) | +0.16 (1.000) | +0.39 (1.000) | +1.31 (1.000) | +0.17 (1.000) |
| Construction | ENKAI, TKFEN, ORGE, ANELE | +0.30 (0.255) | +0.01 (1.000) | +0.09 (1.000) | +0.85 (1.000) | -0.02 (1.000) |
| Defense / Vehicles | ASELS, OTKAR, KATMR, TTRAK | +0.29 (0.085) | +0.11 (1.000) | +0.76 (1.000) | +1.15 (0.980) | +0.03 (1.000) |
| Durables | ARCLK, VESTL, VESBE | +0.26 (1.000) | -0.09 (1.000) | -0.33 (1.000) | +1.74 (0.497) | -0.11 (1.000) |
| Electric Utilities | ENJSA, AKSEN, ZOREN, ODAS | +0.17 (1.000) | +0.18 (1.000) | +0.74 (1.000) | +0.97 (0.975) | -0.08 (1.000) |
| Energy / Petrochemicals | TUPRS, PETKM, AYGAZ, AKSA | +0.22 (1.000) | -0.05 (1.000) | +0.85 (0.605) | +1.19 (1.000) | +0.10 (1.000) |
| Food & Beverage | CCOLA, AEFES, ULKER, TATGD | +0.27 (0.102) | +0.00 (1.000) | -0.26 (1.000) | -0.28 (1.000) | +0.16 (1.000) |
| Healthcare / Pharma | MPARK, ECILC, LKMNH, DEVA, SELEC | +0.20 (1.000) | +0.10 (1.000) | +0.60 (1.000) | +1.16 (1.000) | +0.04 (1.000) |
| Holding | KCHOL, SAHOL, DOHOL, ALARK, AGHOL | +0.26 (0.318) | -0.05 (1.000) | +0.21 (1.000) | +0.41 (1.000) | +0.22 (1.000) |
| Insurance | TURSG, ANSGR, AKGRT, AGESA, RAYSG | +0.26 (0.625) | -0.02 (1.000) | -0.07 (1.000) | -0.08 (1.000) | +0.10 (1.000) |
| Mining | TRALT, TRMET, TRENJ | +0.39 (0.095) | +0.44 (0.265) | +0.44 (1.000) | -0.63 (1.000) | -0.06 (1.000) |
| Real Estate | EKGYO, ISGYO, TRGYO, SNGYO, HLGYO | +0.29 (0.138) | -0.05 (1.000) | +0.20 (1.000) | +0.50 (1.000) | +0.03 (1.000) |
| Retail | BIMAS, MGROS, MAVI, SOKM, VAKKO | +0.15 (1.000) | -0.01 (1.000) | +0.05 (1.000) | -0.22 (1.000) | +0.09 (1.000) |
| Steel | EREGL, KRDMD, ISDMR, BRSAN | +0.25 (0.195) | -0.12 (1.000) | +0.94 (0.899) | +0.30 (1.000) | +0.19 (1.000) |
| Telecom | TCELL, TTKOM | +0.23 (1.000) | -0.01 (1.000) | -0.07 (1.000) | -0.20 (1.000) | -0.04 (1.000) |

## 10. Multiple testing

- Pattern tests: **250** — 5 patterns × (30 stocks + 20 sectors)
- Expected passes at 5% by chance: **12.50** — if no pattern had any effect
- Observed passes at 5%: **24** — before the correction
- Expected passes after the correction: **2.50** — Bonferroni over the five patterns of each stock or sector
- Observed passes after the correction: **3** — stocks and sectors

Before the correction the observed passes are about 1.9 times what chance alone gives; after it they are about what chance alone gives.

250 pattern tests were tried. If none of the patterns had any effect, about 12.5 would pass at 5% by chance alone, and about 2.5 after the correction. The tests are not independent: stocks share market days and each sector index contains stocks tested on their own, so passes cluster and the chance numbers are only a yardstick. The instructor's windows and THYAO's separate table add no tests; they are descriptive.

## 11. Market regime breakdown (discovery)

Units of the four conditional patterns pooled across the stocks, split by the XU100 regime known before the unit starts (week patterns: the last bar before Monday; the large-drop pattern: the drop day). Untested: no cell carries a p-value, and the two regimes have different lengths. Edge: conditional mean minus the mean of all units of that regime (the direction pattern: its signed mean). Percent per unit.

| Pattern | Regime | Occurrences | Mean outcome % | All units mean % | Edge (pp) |
| --- | --- | --- | --- | --- | --- |
| MON_WEAK_FRI_STRONG | XU100 above 200-day average | 2,228 | 0.31 | 0.33 | -0.02 |
| MON_WEAK_FRI_STRONG | XU100 below 200-day average | 276 | 0.26 | 0.32 | -0.06 |
| THREE_DOWN_TWO_UP | XU100 above 200-day average | 634 | 1.61 | 0.97 | 0.64 |
| THREE_DOWN_TWO_UP | XU100 below 200-day average | 50 | 1.05 | 1.10 | -0.05 |
| POST_LARGE_DOWN_REVERSION | XU100 above 200-day average | 589 | 0.14 | 0.27 | -0.13 |
| POST_LARGE_DOWN_REVERSION | XU100 below 200-day average | 59 | 0.03 | 0.22 | -0.18 |
| END_OF_WEEK_CONTINUATION | XU100 above 200-day average | 5,140 | 0.04 | 0.33 | 0.04 |
| END_OF_WEEK_CONTINUATION | XU100 below 200-day average | 535 | 0.24 | 0.33 | 0.24 |

- Units with an unknown regime: **7,284** — of 55,898 units: fewer than 200 XU100 closes before them (the price history starts in January 2020); left out of the table above

Weekday means by regime (the regime of the previous XU100 bar), pooled:

| Weekday | Days, above | Mean %, above | Days, below | Mean %, below |
| --- | --- | --- | --- | --- |
| Mon | 5,700 | 0.47 | 630 | -0.21 |
| Tue | 5,739 | 0.02 | 600 | 0.16 |
| Wed | 5,700 | -0.04 | 630 | 0.04 |
| Thu | 5,700 | 0.60 | 630 | 0.71 |
| Fri | 5,610 | 0.31 | 600 | 0.40 |

- Stock-days with an unknown regime: **5,970** — the 200-day warm-up of XU100; left out of the table above

## 12. Test period (quoted from the pre-registered run)

Quoted from runs/study-test-20261117-211858.json (2025-01-01 to 2026-11-13), the one pre-registered test run; nothing here is recomputed (K-064). A pattern is supported for a stock only if it passed after the correction in discovery and its edge kept the same sign in the test period.

| Pattern | Pass after correction (discovery) | Supported in test |
| --- | --- | --- |
| WEEKDAY_MEANS | 1 | 1 |
| MON_WEAK_FRI_STRONG | 0 | 0 |
| THREE_DOWN_TWO_UP | 0 | 0 |
| POST_LARGE_DOWN_REVERSION | 2 | 1 |
| END_OF_WEEK_CONTINUATION | 0 | 0 |

- Supported stock-pattern pairs: **2** — passed after the correction in discovery and kept the sign in the test period
- Supported: AKBNK POST_LARGE_DOWN_REVERSION.
- Supported: EKGYO WEEKDAY_MEANS.

## 13. Seen in discovery, lost in the test period (quoted)

From the pre-registered run's own discovery-versus-test comparison: stock-pattern pairs that passed at 5% in discovery (after the correction, or before it only) and whose edge did not keep its sign in the test period. The sector indices were not part of that run.

- Lost after a discovery pass: **7** — of 18 stock-pattern pairs that passed at 5% in discovery

| Ticker | Pattern | Passed in discovery | Discovery edge (pp) | Discovery p | Discovery Bonferroni p | Test edge (pp) | Status | Pre-registered |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| GUBRF | POST_LARGE_DOWN_REVERSION | after the correction | -3.79 | 0.003 | 0.015 | 1.02 | sign flipped | yes |
| ECILC | END_OF_WEEK_CONTINUATION | before the correction only | -0.34 | 0.032 | 0.158 | 0.86 | sign flipped | yes |
| EKGYO | MON_WEAK_FRI_STRONG | before the correction only | -0.52 | 0.029 | 0.142 | 0.11 | sign flipped | yes |
| ENJSA | WEEKDAY_MEANS | before the correction only | 0.33 | 0.029 | 0.142 | -0.01 | sign flipped | yes |
| EREGL | THREE_DOWN_TWO_UP | before the correction only | 1.55 | 0.042 | 0.210 | -0.24 | sign flipped | yes |
| ISMEN | MON_WEAK_FRI_STRONG | before the correction only | 0.48 | 0.018 | 0.092 | -0.19 | sign flipped | yes |
| THYAO | THREE_DOWN_TWO_UP | before the correction only | 1.65 | 0.026 | 0.130 | -0.62 | sign flipped | no |

Kept their sign in the test period:

| Ticker | Pattern | Passed in discovery | Discovery edge (pp) | Discovery p | Discovery Bonferroni p | Test edge (pp) | Status | Pre-registered |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| AKBNK | POST_LARGE_DOWN_REVERSION | after the correction | -2.04 | 0.006 | 0.033 | -2.51 | supported | yes |
| EKGYO | WEEKDAY_MEANS | after the correction | 0.50 | 0.006 | 0.033 | 0.33 | supported | yes |
| AKBNK | END_OF_WEEK_CONTINUATION | before the correction only | 0.44 | 0.015 | 0.077 | 0.21 | same sign, not supported | yes |
| AKSEN | THREE_DOWN_TWO_UP | before the correction only | 1.75 | 0.037 | 0.188 | 0.22 | same sign, not supported | yes |
| ARCLK | WEEKDAY_MEANS | before the correction only | 0.48 | 0.015 | 0.077 | 0.28 | same sign, not supported | yes |
| CCOLA | THREE_DOWN_TWO_UP | before the correction only | -1.00 | 0.021 | 0.105 | -2.08 | same sign, not supported | yes |
| CCOLA | WEEKDAY_MEANS | before the correction only | 0.33 | 0.013 | 0.062 | 0.14 | same sign, not supported | yes |
| ECILC | THREE_DOWN_TWO_UP | before the correction only | 2.18 | 0.011 | 0.055 | 0.10 | same sign, not supported | yes |
| ECILC | WEEKDAY_MEANS | before the correction only | 0.41 | 0.044 | 0.220 | 0.46 | same sign, not supported | yes |
| TRALT | WEEKDAY_MEANS | before the correction only | 0.34 | 0.025 | 0.128 | 0.69 | same sign, not supported | yes |
| TURSG | THREE_DOWN_TWO_UP | before the correction only | 1.78 | 0.046 | 0.230 | 0.55 | same sign, not supported | yes |

## 14. Interpretation and limits

- 250 tests gave 24 passes at 5% before the correction (about 12.5 expected by chance: about 1.9 times what chance alone gives) and 3 after it (about 2.5 expected: about what chance alone gives).
- In the pre-registered run, 7 of 18 discovery passes lost their sign in the test period; a pattern that is strong in-sample but weak out of sample may be overfit or regime-dependent.
- Outcomes are gross returns of single days or weeks; the 0.10% cost is the only friction applied. The median weekday edge across the stocks is 0.29 pp, against a median daily standard deviation of 2.86%: single days vary far more than any weekday effect.
- Regime cells are untested; the windows describe returns and evaluate no pattern (K-094). THYAO's rows are not pre-registered.

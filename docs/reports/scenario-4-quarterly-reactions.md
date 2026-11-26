# Scenario 4 — Quarterly fundamentals and the price reaction

> CSE-481 Engineering Economics, Scenario 4: were improving and deteriorating quarters followed by different price reactions around the report's publication?
> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> The protocol's Scenario 4 study is a descriptive test-period study; its one run is quoted, not recomputed (K-064). Every breakdown here is computed on the discovery side of the fundamental layer: the reports usable from 2023-01-01 to 2024-12-31 (the layer starts with the 2022Q4 reports). The breakdowns are 'descriptive, not pre-registered' (K-094) and set no rule.
> A report's figures and the price move after it are described side by side; no section claims that one caused the other.

## 1. Sample and its limits

- Disclosures in discovery (2023–2024): **240** — reports that became usable from 2023-01-01 to 2024-12-31; the breakdown sample
- With a price reaction: **240** — reports with a close before and after the event day inside the sample period
- Stocks: **30** — universe stocks with at least one report
- Industrial reports: **224** — statement layout of the stock (banks and insurers report in their own formats)
- Bank reports: **8** — statement layout of the stock (banks and insurers report in their own formats)
- Insurer reports: **8** — statement layout of the stock (banks and insurers report in their own formats)
- Reports per stock, at most: **8** — quarters of one stock in the sample
- Reports without a 20-day reaction: **1** — prices are cut at 2024-12-31: reports of late 2024 lose their longer horizons
- Reports without a fundamental trend: **120** — fewer than three comparable checks against the same quarter a year earlier
- Test-period reports (quoted only): **239** — the pre-registered run's sample; no breakdown uses them

Sample limit: at most 8 quarters per stock, so nothing is claimed for a single stock; cells with fewer than 30 reports carry a warning, and no breakdown below is tested for significance. Where a relation is weak, the text says so.

Data risks of the discovery side:

- The layer starts with 2022Q4, so the 2023 Q1 to Q3 reports have no year-ago quarter in the layer: their year-on-year changes and fundamental trend are mostly missing ('No trend' rows).
- Inflation accounting (TMS 29) starts with the 2023 annual reports: earlier industrial statements are not restated, so nominal changes inside the sample mix adjusted and unadjusted statements, and changes against a pre-TMS 29 comparative are not on one price level.
- Prices are cut at 2024-12-31, so December 2024 reports have no 20-day reaction and some lack the 5-day one.

## 2. Settings

- Breakdown sample: **2023-01-01 to 2024-12-31** — reports usable in discovery
- Test period: **2025-01-01 to 2026-11-13** — the recorded run's period; quoted
- Event day: **first close after publication** — published before 18:00 on a trading day: that day; else the next
- Reaction horizons: **1, 5, 20** — trading days after the event day, from the close before it
- Abnormal return: **stock minus XU100; stock minus sector** — sector: equal-weight mean of the peer-group members other than the stock
- Fundamental trend: **Improving / Mixed / Deteriorating** — share of improvement checks against the same quarter a year earlier, public on the event day (tools/fundamentals)
- Technical state: **Supertrend (10, 3.0) on the base day** — bullish or bearish at the close before the event day
- Small sample: **30** — reports below this carry a warning

## 3. Pre-registered reaction study (quoted from the recorded run)

Quoted from runs/study-test-20261117-211858.json (2025-01-01 to 2026-11-13), the one pre-registered test run; nothing here is recomputed (K-064).

| Horizon | events | mean_return_pct | median_return_pct | positive_rate_pct | mean_abnormal_vs_index_pct | mean_abnormal_vs_peers_pct |
| --- | --- | --- | --- | --- | --- | --- |
| 1d | 239 | -0.55 | -1.08 | 42.68 | -0.80 | -0.63 |
| 5d | 228 | 0.88 | 0.25 | 50.44 | 0.12 | -0.01 |
| 20d | 210 | -0.40 | -1.46 | 44.29 | 0.30 | -0.06 |

| Trend | events | mean_abnormal_vs_index_1d_pct | mean_abnormal_vs_index_5d_pct | mean_abnormal_vs_index_20d_pct | mean_abnormal_vs_peers_1d_pct | mean_abnormal_vs_peers_5d_pct | mean_abnormal_vs_peers_20d_pct |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Deteriorating | 98 | -1.08 | -0.27 | -0.75 | -0.98 | -0.20 | -0.93 |
| Improving | 86 | -1.09 | 0.80 | 2.04 | -0.77 | 1.07 | 2.43 |
| Mixed | 55 | 0.13 | -0.28 | -0.46 | 0.23 | -1.38 | -2.29 |

- Recorded events: **239** — the protocol makes no significance claim for this scenario

## 4. Alignment to the disclosure date (2023–2024) — descriptive, not pre-registered

Each reaction is aligned to the event day: the first trading day whose close follows the KAP publication time. A report published during the session counts from that day; one published after the close or on a holiday counts from the next session.

- Reports usable in the sample: **240** — in the layer
- Event day = publication day: **22** — published before 18:00 on a trading day
- Event day after the publication day: **218** — published after the close, at a weekend or on a holiday
- Days from period end to publication, interim (median): **39.00** — calendar days, quarters 1 to 3
- Days from period end to publication, annual (median): **64.00** — calendar days, year-end reports
- Trend recomputed per event = study's trend: **100.00** — percent of events; a consistency check of the two code paths

## 5. Reaction by fundamental trend (2023–2024) — descriptive, not pre-registered

The pre-registered grouping applied to the discovery-side reports: mean abnormal return by the quarter's fundamental trend. Percent; the share column counts reports whose 20-day return beat XU100.

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Improving | 34 | 0.15 | 0.73 | 2.50 | 0.35 | 0.63 | 0.93 | 52.94 |  |
| Mixed | 37 | -0.61 | -1.18 | 1.76 | -0.45 | -1.08 | 1.15 | 50.00 |  |
| Deteriorating | 49 | -1.70 | -1.77 | -0.64 | -0.79 | -0.79 | 1.02 | 42.86 |  |
| No trend | 120 | -0.56 | -0.78 | 0.62 | -1.00 | -1.80 | -1.51 | 47.50 |  |

## 6. Quarterly and yearly changes: revenue, EBITDA and net income (industrial) (2023–2024) — descriptive, not pre-registered

Industrial companies, at the report of each event. Quarter on quarter and quarter year on year compare the quarter's own figure with the previous quarter and with the same quarter a year earlier; year to date compares the cumulative figure with last year's. Nominal changes carry inflation; real changes use the restated comparative (TMS 29) or the CPI. A change against a negative base is not computed. Before the 2023 annual reports the statements are not inflation-adjusted (see the data risks).

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| Revenue, quarter on quarter % | 168 | 17.41 | -9.46 | 41.11 | 71.43 |  |
| Revenue, quarter year on year % | 84 | 67.40 | 34.16 | 83.73 | 94.05 |  |
| Net income, quarter on quarter % | 140 | 13.30 | -55.95 | 93.72 | 58.57 |  |
| Net income, quarter year on year % | 77 | -20.65 | -74.59 | 71.15 | 42.86 |  |
| EBITDA, quarter on quarter % | 157 | 13.19 | -24.90 | 68.30 | 59.87 |  |
| EBITDA, quarter year on year % | 82 | 24.56 | -20.19 | 74.05 | 64.63 |  |
| Revenue, year to date, nominal YoY % | 112 | 79.20 | 49.04 | 100.44 | 95.54 |  |
| Revenue, year to date, real YoY % | 112 | 2.92 | -17.60 | 10.26 | 55.36 |  |
| Net income, year to date, nominal YoY % | 106 | 6.98 | -60.97 | 89.03 | 51.89 |  |
| Net income, year to date, real YoY % | 86 | -8.05 | -54.02 | 44.40 | 43.02 |  |
| EBITDA, year to date, nominal YoY % | 110 | 51.70 | 1.93 | 99.48 | 75.45 |  |
| EBITDA, year to date, real YoY % | 101 | -3.44 | -35.12 | 24.41 | 44.55 |  |

## 7. Profitability, liquidity and leverage (industrial) (2023–2024) — descriptive, not pre-registered

Level at the report and change against the same quarter a year earlier. ROE uses twelve-month profit over the parent's equity; net debt / EBITDA uses twelve-month EBITDA.

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE % | 140 | 21.06 | 8.64 | 32.63 | 94.29 |  |
| EBITDA margin % | 224 | 17.81 | 8.15 | 24.65 | 95.09 |  |
| Net margin % | 224 | 8.82 | 3.05 | 16.68 | 88.39 |  |
| Current ratio | 224 | 1.25 | 0.94 | 1.60 | 100.00 |  |
| Quick ratio | 224 | 0.86 | 0.69 | 1.21 | 100.00 |  |
| Debt / equity | 199 | 0.43 | 0.12 | 0.81 | 100.00 |  |
| Net debt / EBITDA | 112 | 0.28 | -0.51 | 1.06 | 63.39 |  |

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE change (pp) | 28 | -20.93 | -30.93 | -9.82 | 10.71 | Small sample size (n < 30) |
| EBITDA margin change (pp) | 112 | -1.62 | -5.37 | 2.40 | 34.82 |  |
| Net margin change (pp) | 112 | -2.87 | -10.14 | 1.68 | 31.25 |  |
| Current ratio change | 112 | 0.06 | -0.12 | 0.18 | 64.29 |  |
| Debt / equity change | 99 | -0.20 | -0.52 | -0.04 | 10.10 |  |
| Net debt / EBITDA change | 22 | -0.18 | -0.39 | 0.26 | 31.82 | Small sample size (n < 30) |

## 8. Banks and insurers: their own metrics (2023–2024) — descriptive, not pre-registered

Banks and insurers report in their own formats: EBITDA, net debt and the liquidity ratios do not exist for them and industrial ratios are not applied (K-041). A bank's revenue line is net interest income and an insurer's is gross written premiums; their balance-sheet strength is read as equity over assets.

- Bank reports: **8** — AKBNK

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| Net interest income, quarter on quarter % | 6 | -12.91 | -21.61 | 2.11 | 33.33 | Limited sample size (n < 30) |
| Net interest income, quarter year on year % | 3 | 46.33 | 1.57 | 53.91 | 66.67 | Very small sample size (n < 30) |
| Net income, quarter on quarter % | 6 | -14.72 | -17.27 | -2.53 | 33.33 | Limited sample size (n < 30) |
| Net income, quarter year on year % | 3 | -46.23 | -51.03 | -11.57 | 33.33 | Very small sample size (n < 30) |
| Net interest income, year to date, nominal YoY % | 4 | 25.85 | 0.80 | 48.05 | 75.00 | Very small sample size (n < 30) |
| Net interest income, year to date, real YoY % | 4 | -21.30 | -33.88 | -12.54 | 0.00 | Very small sample size (n < 30) |
| Net income, year to date, nominal YoY % | 4 | -5.75 | -25.62 | 13.86 | 50.00 | Very small sample size (n < 30) |
| Net income, year to date, real YoY % | 4 | -43.74 | -55.26 | -31.31 | 0.00 | Very small sample size (n < 30) |
| ROE % | 5 | 31.48 | 26.95 | 32.36 | 100.00 | Limited sample size (n < 30) |
| ROA % | 5 | 3.33 | 2.60 | 3.49 | 100.00 | Limited sample size (n < 30) |
| Equity / assets % | 8 | 11.08 | 10.12 | 11.38 | 100.00 | Limited sample size (n < 30) |

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE change (pp) | 1 | -7.60 | -7.60 | -7.60 | 0.00 | Very small sample size (n < 30) |
| ROA change (pp) | 1 | -1.74 | -1.74 | -1.74 | 0.00 | Very small sample size (n < 30) |
| Equity / assets change (pp) | 4 | -1.69 | -2.02 | -1.46 | 0.00 | Very small sample size (n < 30) |

- Insurer reports: **8** — TURSG

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| Gross written premiums, quarter on quarter % | 6 | 8.67 | -0.16 | 30.67 | 66.67 | Limited sample size (n < 30) |
| Gross written premiums, quarter year on year % | 3 | 81.96 | 68.53 | 106.63 | 100.00 | Very small sample size (n < 30) |
| Net income, quarter on quarter % | 6 | -2.69 | -10.97 | 178.67 | 50.00 | Limited sample size (n < 30) |
| Net income, quarter year on year % | 3 | 37.48 | 33.22 | 303.40 | 100.00 | Very small sample size (n < 30) |
| Gross written premiums, year to date, nominal YoY % | 4 | 118.94 | 101.83 | 132.59 | 100.00 | Very small sample size (n < 30) |
| Gross written premiums, year to date, real YoY % | 4 | 31.42 | 24.27 | 38.84 | 100.00 | Very small sample size (n < 30) |
| Net income, year to date, nominal YoY % | 4 | 334.72 | 116.96 | 549.41 | 100.00 | Very small sample size (n < 30) |
| Net income, year to date, real YoY % | 4 | 161.09 | 30.51 | 291.87 | 100.00 | Very small sample size (n < 30) |
| ROE % | 5 | 46.40 | 42.97 | 49.30 | 100.00 | Limited sample size (n < 30) |
| ROA % | 5 | 10.60 | 8.11 | 11.31 | 100.00 | Limited sample size (n < 30) |
| Equity / assets % | 8 | 19.96 | 18.84 | 21.41 | 100.00 | Limited sample size (n < 30) |

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE change (pp) | 1 | 26.23 | 26.23 | 26.23 | 100.00 | Very small sample size (n < 30) |
| ROA change (pp) | 1 | 4.61 | 4.61 | 4.61 | 100.00 | Very small sample size (n < 30) |
| Equity / assets change (pp) | 4 | 4.00 | 2.35 | 5.01 | 75.00 | Very small sample size (n < 30) |

## 9. Valuation before and after the disclosure (2023–2024) — descriptive, not pre-registered

Before: at the close before the event day, with the previous report (the last one public then). After: at the event-day close, with the new report. Market value is the unadjusted close times the paid-in capital; ratios are withheld when a bonus issue changed the share count after the period end (K-060). The change mixes the new figures with the event day's price move.

| Ratio | Layouts | Events with both | Median before | Median after | Median change | Withheld or missing | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P/E | Industrial, Bank, Insurer | 74 | 10.09 | 9.69 | -0.71 | 166 |  |
| P/B | Industrial, Bank, Insurer | 194 | 2.54 | 2.12 | -0.29 | 46 |  |
| EV/EBITDA | Industrial | 58 | 6.03 | 5.95 | -0.29 | 166 |  |

## 10. Abnormal return against XU100 and the sector (2023–2024) — descriptive, not pre-registered

Mean abnormal return of the discovery-side reports, by statement layout and by peer group. Percent; the share column counts reports whose 20-day return beat XU100.

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | 240 | -0.70 | -0.83 | 0.80 | -0.68 | -1.14 | -0.24 | 47.70 |  |
| Industrial | 224 | -0.65 | -0.70 | 0.68 | -0.64 | -1.06 | -0.07 | 47.53 |  |
| Bank | 8 | -0.92 | -3.52 | 1.69 | -0.08 | -2.10 | -1.89 | 62.50 | Limited sample size (n < 30) |
| Insurer | 8 | -1.81 | -1.86 | 3.21 | -2.38 | -2.50 | -3.27 | 37.50 | Limited sample size (n < 30) |

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Airlines / Transport | 16 | -1.45 | -2.95 | -3.70 | -1.32 | -3.77 | -5.63 | 37.50 | Limited sample size (n < 30) |
| Automotive | 16 | -0.57 | -0.28 | -0.57 | -1.19 | -0.40 | -0.69 | 37.50 | Limited sample size (n < 30) |
| Banking | 8 | -0.92 | -3.52 | 1.69 | -0.08 | -2.10 | -1.89 | 62.50 | Limited sample size (n < 30) |
| Brokerage | 8 | 0.08 | 3.69 | 7.01 | 1.37 | 7.08 | 7.71 | 62.50 | Limited sample size (n < 30) |
| Cement | 8 | 0.00 | 0.18 | 1.45 | -0.93 | -1.92 | -1.50 | 62.50 | Limited sample size (n < 30) |
| Chemicals / Fertilizer | 16 | -2.20 | -2.90 | -0.11 | -1.31 | -0.97 | 3.20 | 50.00 | Limited sample size (n < 30) |
| Construction | 8 | -1.73 | -3.07 | -0.86 | -1.69 | -5.64 | -3.78 | 62.50 | Limited sample size (n < 30) |
| Defense / Vehicles | 8 | -0.22 | -0.76 | 4.62 | -0.69 | -0.43 | 4.43 | 62.50 | Limited sample size (n < 30) |
| Durables | 8 | -3.79 | -4.62 | -7.01 | -3.66 | -4.35 | -1.42 | 25.00 | Limited sample size (n < 30) |
| Electric Utilities | 16 | -3.36 | -4.18 | -4.16 | -2.91 | -3.22 | 1.16 | 18.75 | Limited sample size (n < 30) |
| Energy / Petrochemicals | 16 | 0.20 | 0.40 | 0.11 | 0.66 | 0.79 | -0.15 | 43.75 | Limited sample size (n < 30) |
| Food & Beverage | 8 | -0.20 | 0.68 | 2.73 | -0.46 | -0.30 | 0.16 | 62.50 | Limited sample size (n < 30) |
| Healthcare / Pharma | 16 | 0.31 | -0.55 | 2.14 | -0.10 | -2.40 | -0.03 | 50.00 | Limited sample size (n < 30) |
| Holding | 8 | -0.29 | 2.41 | 0.24 | -0.34 | 1.10 | -1.71 | 37.50 | Limited sample size (n < 30) |
| Insurance | 8 | -1.81 | -1.86 | 3.21 | -2.38 | -2.50 | -3.27 | 37.50 | Limited sample size (n < 30) |
| Mining | 8 | -3.94 | -5.36 | 2.31 | -3.13 | -2.74 | 0.71 | 37.50 | Limited sample size (n < 30) |
| Real Estate | 8 | -0.28 | 2.80 | 2.95 | -1.15 | 0.34 | -0.31 | 50.00 | Limited sample size (n < 30) |
| Retail | 24 | 1.74 | 1.58 | 3.97 | 0.92 | 1.72 | 3.60 | 60.87 | Small sample size (n < 30) |
| Steel | 16 | -1.34 | -1.91 | -0.10 | 0.13 | -3.12 | -5.37 | 37.50 | Limited sample size (n < 30) |
| Telecom | 16 | 1.92 | 2.28 | 3.49 | 0.98 | -0.85 | -0.83 | 68.75 | Limited sample size (n < 30) |

## 11. Fundamental trend and technical state (2023–2024) — descriptive, not pre-registered

A positive fundamental surprise is read here as an 'Improving' quarter and a negative one as 'Deteriorating' (no analyst forecast is available); the technical state is the Supertrend (10, 3.0) direction at the close before the event day.

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Improving, bullish Supertrend | 19 | 1.19 | 2.45 | 6.17 | 1.39 | 2.00 | 4.34 | 73.68 | Limited sample size (n < 30) |
| Improving, bearish Supertrend | 15 | -1.17 | -1.45 | -2.14 | -0.96 | -1.09 | -3.38 | 26.67 | Limited sample size (n < 30) |
| Mixed, bullish Supertrend | 20 | -0.38 | -1.16 | 1.40 | -0.42 | -1.76 | -0.13 | 57.89 | Small sample size (n < 30) |
| Mixed, bearish Supertrend | 17 | -0.87 | -1.21 | 2.17 | -0.49 | -0.29 | 2.58 | 41.18 | Limited sample size (n < 30) |
| Deteriorating, bullish Supertrend | 20 | -2.03 | -1.25 | -0.72 | -0.32 | 0.65 | 2.11 | 40.00 | Small sample size (n < 30) |
| Deteriorating, bearish Supertrend | 29 | -1.47 | -2.14 | -0.59 | -1.11 | -1.78 | 0.27 | 44.83 | Small sample size (n < 30) |

- Improving quarter, bearish Supertrend: **-2.14** — mean 20-day return minus XU100, percent, 15 reports
- Deteriorating quarter, bullish Supertrend: **-0.72** — mean 20-day return minus XU100, percent, 20 reports
- Standard deviation of the 20-day abnormal return: **11.99** — percentage points across all discovery-side reports
- Standard error of a 30-report cell mean: **2.19** — percentage points: the yardstick for reading a cell difference

No cell is tested. A cell mean of about thirty reports moves by about one standard error from chance alone, so differences of a few percentage points between these cells describe this sample only and support no rule.

## 12. Rank correlation of fundamental change and reaction (2023–2024) — descriptive, not pre-registered

Spearman rank correlation across the discovery-side reports between a fundamental change and the abnormal return against XU100. It describes co-movement in this sample: correlation, not causation. Both the report and the price respond to the same news, sector and market.

| Measure | Outcome | Pairs | Spearman rho | Reading |
| --- | --- | --- | --- | --- |
| Trend score (+1, 0, -1) | vs XU100 5d | 120 | 0.15 | weak |
| Trend score (+1, 0, -1) | vs XU100 20d | 119 | 0.14 | weak |
| Net income, quarter year on year % | vs XU100 5d | 83 | 0.22 | weak |
| Net income, quarter year on year % | vs XU100 20d | 82 | 0.20 | weak |
| Revenue line, quarter year on year % | vs XU100 5d | 90 | 0.26 | weak |
| Revenue line, quarter year on year % | vs XU100 20d | 89 | 0.23 | weak |

The relation is weak: the largest rank correlation is 0.256 (Revenue line, quarter year on year % against the vs XU100 5d reaction). The fundamental change of a quarter tells little about the price move after its report in this sample.

## 13. Window since 2020: disclosures (2020-01-01 to 2026-11-16) — descriptive, not pre-registered; descriptive window, not the pre-registered test

Counts only: how many reports became usable in the window, by statement layout. No reaction is shown, because the window overlaps the test period.

- Disclosures in the layer: **479** — reports that became usable here
- Industrial reports: **447** — statement layout of the stock
- Bank reports: **16** — statement layout of the stock
- Insurer reports: **16** — statement layout of the stock

## 14. Window last 2 years: disclosures (2024-11-16 to 2026-11-16) — descriptive, not pre-registered; descriptive window, not the pre-registered test

Counts only: how many reports became usable in the window, by statement layout. No reaction is shown, because the window overlaps the test period.

- Disclosures in the layer: **241** — reports that became usable here
- Industrial reports: **225** — statement layout of the stock
- Bank reports: **8** — statement layout of the stock
- Insurer reports: **8** — statement layout of the stock

## 15. Window last 1 year: disclosures (2025-11-16 to 2026-11-16) — descriptive, not pre-registered; descriptive window, not the pre-registered test

Counts only: how many reports became usable in the window, by statement layout. No reaction is shown, because the window overlaps the test period.

- Disclosures in the layer: **120** — reports that became usable here
- Industrial reports: **112** — statement layout of the stock
- Bank reports: **4** — statement layout of the stock
- Insurer reports: **4** — statement layout of the stock

## 16. Interpretation and limits

- 240 discovery-side reports over 30 stocks in two years: a descriptive sample, not a test. The pre-registered study is the quoted test-period section; every breakdown is descriptive and not pre-registered (K-094).
- 120 reports have no fundamental trend (mostly 2023 Q1 to Q3, without a year-ago quarter in the layer), and statements before the 2023 annual reports are not inflation-adjusted: nominal changes overstate real change, so real changes are shown beside nominal ones where the layer allows.
- Banks and insurers are described with their own metrics only; industrial ratios are not applied to them (K-041).
- A rank correlation or a cell difference here is correlation, not causation, and cells under 30 reports carry a warning. The instructor's windows overlap the test period and only count reports: descriptive window, not the pre-registered test (K-094).
- Text caveats: the "No trend" count includes the 2022 Q4 annual reports (30 of the 120), whose year-ago quarter is outside the layer; the risk line carries no counts; and the small-sample warning labels are not worded the same in every section.

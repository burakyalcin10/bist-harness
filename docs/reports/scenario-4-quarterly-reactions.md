# Scenario 4 — Quarterly fundamentals and the price reaction

> CSE-481 Engineering Economics, Scenario 4: were improving and deteriorating quarters followed by different price reactions around the report's publication?
> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> The protocol treats this scenario as descriptive and it has no discovery period: the point-in-time fundamental layer covers essentially the test period (TMS 29, K-055). The pre-registered study is quoted from its one run (K-064); every other section is labelled 'descriptive, not pre-registered' (K-094) and sets no rule.
> A report's figures and the price move after it are described side by side; no section claims that one caused the other.

## 1. Sample and its limits

- Disclosures in the test period: **239** — reports whose reaction the pre-registered run recorded; every breakdown uses these
- Stocks: **30** — universe stocks with at least one recorded report
- Industrial reports: **223** — statement layout of the stock (banks and insurers report in their own formats)
- Bank reports: **8** — statement layout of the stock (banks and insurers report in their own formats)
- Insurer reports: **8** — statement layout of the stock (banks and insurers report in their own formats)
- Reports per stock, at most: **8** — quarters of one stock in the test period
- Reports in the layer before the test period: **240** — usable from January 2023 to December 2024; no reaction was recorded for them and they are not used

Sample limit: at most 8 quarters per stock, so nothing is claimed for a single stock; cells with fewer than 30 reports carry a warning, and no breakdown below is tested for significance. Where a relation is weak, the text says so.

## 2. Settings

- Test period: **2025-01-01 to 2026-11-13** — the recorded run's period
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

## 4. Alignment to the disclosure date — descriptive, not pre-registered

Each reaction is aligned to the event day: the first trading day whose close follows the KAP publication time. A report published during the session counts from that day; one published after the close or on a holiday counts from the next session.

- Reports usable in the test period: **239** — in the layer
- Event day = publication day: **29** — published before 18:00 on a trading day
- Event day after the publication day: **210** — published after the close, at a weekend or on a holiday
- Days from period end to publication, interim (median): **37.00** — calendar days, quarters 1 to 3
- Days from period end to publication, annual (median): **62.50** — calendar days, year-end reports
- Trend recomputed from the layer = recorded trend: **100.00** — percent of events; below 100 means the layer changed after the recorded run

## 5. Quarterly and yearly changes: revenue, EBITDA and net income (industrial) — descriptive, not pre-registered

Industrial companies, at the report of each event. Quarter on quarter and quarter year on year compare the quarter's own figure with the previous quarter and with the same quarter a year earlier; year to date compares the cumulative figure with last year's. Nominal changes carry inflation; real changes use the restated comparative (TMS 29) or the CPI. A change against a negative base is not computed.

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| Revenue, quarter on quarter % | 223 | 7.00 | -2.42 | 20.13 | 69.96 |  |
| Revenue, quarter year on year % | 223 | 32.88 | 16.61 | 48.38 | 88.79 |  |
| Net income, quarter on quarter % | 180 | -1.44 | -66.78 | 76.81 | 49.44 |  |
| Net income, quarter year on year % | 176 | 3.60 | -62.58 | 72.54 | 51.70 |  |
| EBITDA, quarter on quarter % | 212 | 9.78 | -18.31 | 44.14 | 60.38 |  |
| EBITDA, quarter year on year % | 205 | 37.87 | -0.77 | 74.41 | 74.15 |  |
| Revenue, year to date, nominal YoY % | 223 | 36.76 | 18.91 | 50.65 | 94.17 |  |
| Revenue, year to date, real YoY % | 223 | 3.08 | -9.48 | 12.18 | 55.61 |  |
| Net income, year to date, nominal YoY % | 181 | 3.50 | -33.17 | 75.83 | 53.59 |  |
| Net income, year to date, real YoY % | 185 | -23.01 | -52.89 | 28.67 | 38.92 |  |
| EBITDA, year to date, nominal YoY % | 209 | 35.74 | 3.34 | 69.01 | 77.51 |  |
| EBITDA, year to date, real YoY % | 210 | 0.27 | -24.82 | 24.66 | 50.00 |  |

## 6. Profitability, liquidity and leverage (industrial) — descriptive, not pre-registered

Level at the report and change against the same quarter a year earlier. ROE uses twelve-month profit over the parent's equity; net debt / EBITDA uses twelve-month EBITDA.

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE % | 223 | 9.29 | 3.40 | 15.73 | 82.51 |  |
| EBITDA margin % | 223 | 15.94 | 5.96 | 25.03 | 96.41 |  |
| Net margin % | 223 | 5.13 | 1.17 | 11.34 | 84.30 |  |
| Current ratio | 223 | 1.26 | 0.93 | 1.63 | 100.00 |  |
| Quick ratio | 223 | 0.89 | 0.68 | 1.27 | 100.00 |  |
| Debt / equity | 206 | 0.42 | 0.07 | 0.71 | 95.15 |  |
| Net debt / EBITDA | 198 | 0.57 | -0.65 | 1.80 | 65.66 |  |

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE change (pp) | 223 | -4.57 | -12.86 | 2.29 | 35.87 |  |
| EBITDA margin change (pp) | 223 | 0.12 | -2.96 | 2.67 | 51.12 |  |
| Net margin change (pp) | 223 | -0.59 | -4.46 | 2.88 | 43.95 |  |
| Current ratio change | 223 | -0.02 | -0.11 | 0.08 | 43.95 |  |
| Debt / equity change | 201 | 0.02 | -0.02 | 0.15 | 55.22 |  |
| Net debt / EBITDA change | 184 | 0.10 | -0.23 | 0.78 | 59.24 |  |

## 7. Banks and insurers: their own metrics — descriptive, not pre-registered

Banks and insurers report in their own formats: EBITDA, net debt and the liquidity ratios do not exist for them and industrial ratios are not applied (K-041). A bank's revenue line is net interest income and an insurer's is gross written premiums; their balance-sheet strength is read as equity over assets.

- Bank reports: **8** — AKBNK

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| Net interest income, quarter on quarter % | 8 | 11.85 | 4.24 | 24.37 | 87.50 | Limited sample size (n < 30) |
| Net interest income, quarter year on year % | 8 | 77.67 | 7.25 | 119.81 | 75.00 | Limited sample size (n < 30) |
| Net income, quarter on quarter % | 8 | 3.34 | -19.43 | 27.38 | 62.50 | Limited sample size (n < 30) |
| Net income, quarter year on year % | 8 | 20.38 | -2.99 | 43.46 | 75.00 | Limited sample size (n < 30) |
| Net interest income, year to date, nominal YoY % | 8 | 45.05 | 3.12 | 93.49 | 87.50 | Limited sample size (n < 30) |
| Net interest income, year to date, real YoY % | 8 | 9.88 | -24.86 | 48.43 | 62.50 | Limited sample size (n < 30) |
| Net income, year to date, nominal YoY % | 8 | 17.74 | 3.89 | 35.85 | 87.50 | Limited sample size (n < 30) |
| Net income, year to date, real YoY % | 8 | -10.45 | -23.88 | 3.54 | 37.50 | Limited sample size (n < 30) |
| ROE % | 8 | 18.06 | 17.55 | 19.73 | 100.00 | Limited sample size (n < 30) |
| ROA % | 8 | 1.56 | 1.50 | 1.62 | 100.00 | Limited sample size (n < 30) |
| Equity / assets % | 8 | 8.55 | 8.25 | 8.69 | 100.00 | Limited sample size (n < 30) |

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE change (pp) | 8 | -1.33 | -11.19 | 2.34 | 50.00 | Limited sample size (n < 30) |
| ROA change (pp) | 8 | -0.25 | -1.33 | 0.08 | 50.00 | Limited sample size (n < 30) |
| Equity / assets change (pp) | 8 | -0.84 | -1.21 | -0.53 | 0.00 | Limited sample size (n < 30) |

- Insurer reports: **8** — TURSG

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| Gross written premiums, quarter on quarter % | 8 | 15.96 | -6.23 | 29.47 | 62.50 | Limited sample size (n < 30) |
| Gross written premiums, quarter year on year % | 8 | 39.42 | 29.77 | 45.99 | 100.00 | Limited sample size (n < 30) |
| Net income, quarter on quarter % | 8 | 5.23 | 1.67 | 13.43 | 87.50 | Limited sample size (n < 30) |
| Net income, quarter year on year % | 8 | 51.64 | 38.95 | 63.23 | 87.50 | Limited sample size (n < 30) |
| Gross written premiums, year to date, nominal YoY % | 8 | 44.51 | 29.88 | 45.60 | 100.00 | Limited sample size (n < 30) |
| Gross written premiums, year to date, real YoY % | 8 | 6.61 | -0.86 | 9.23 | 62.50 | Limited sample size (n < 30) |
| Net income, year to date, nominal YoY % | 8 | 43.17 | 38.95 | 50.03 | 87.50 | Limited sample size (n < 30) |
| Net income, year to date, real YoY % | 8 | 8.73 | 2.59 | 13.08 | 75.00 | Limited sample size (n < 30) |
| ROE % | 8 | 41.52 | 39.29 | 43.33 | 100.00 | Limited sample size (n < 30) |
| ROA % | 8 | 11.69 | 11.27 | 12.43 | 100.00 | Limited sample size (n < 30) |
| Equity / assets % | 8 | 29.27 | 26.66 | 30.31 | 100.00 | Limited sample size (n < 30) |

| Metric | n | Median | P25 | P75 | Share > 0 % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| ROE change (pp) | 8 | -4.64 | -7.14 | -3.69 | 12.50 | Limited sample size (n < 30) |
| ROA change (pp) | 8 | 0.27 | -0.65 | 0.74 | 50.00 | Limited sample size (n < 30) |
| Equity / assets change (pp) | 8 | 3.54 | 2.75 | 5.21 | 100.00 | Limited sample size (n < 30) |

## 8. Valuation before and after the disclosure — descriptive, not pre-registered

Before: at the close before the event day, with the previous report (the last one public then). After: at the event-day close, with the new report. Market value is the unadjusted close times the paid-in capital; ratios are withheld when a bonus issue changed the share count after the period end (K-060). The change mixes the new figures with the event day's price move.

| Ratio | Layouts | Events with both | Median before | Median after | Median change | Withheld or missing | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- |
| P/E | Industrial, Bank, Insurer | 190 | 13.68 | 13.53 | -0.54 | 49 |  |
| P/B | Industrial, Bank, Insurer | 232 | 1.33 | 1.24 | -0.09 | 7 |  |
| EV/EBITDA | Industrial | 190 | 6.96 | 6.58 | -0.40 | 33 |  |

## 9. Abnormal return against XU100 and the sector — descriptive, not pre-registered

Mean abnormal return of the recorded events (quoted per event from the run), by statement layout and by peer group. Percent; the share column counts events whose 20-day return beat XU100.

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | 239 | -0.80 | 0.12 | 0.30 | -0.63 | -0.01 | -0.06 | 45.24 |  |
| Industrial | 223 | -0.76 | 0.19 | 0.33 | -0.62 | -0.00 | -0.13 | 44.90 |  |
| Bank | 8 | -2.95 | -2.18 | -0.95 | -2.21 | -2.42 | -3.13 | 57.14 | Limited sample size (n < 30) |
| Insurer | 8 | 0.12 | 0.52 | 0.87 | 0.86 | 2.23 | 5.03 | 42.86 | Limited sample size (n < 30) |

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Airlines / Transport | 16 | -0.29 | -0.97 | -1.45 | -0.72 | -0.31 | -2.04 | 35.71 | Limited sample size (n < 30) |
| Automotive | 16 | 1.01 | 0.07 | -1.89 | 0.63 | 0.52 | -1.67 | 35.71 | Limited sample size (n < 30) |
| Banking | 8 | -2.95 | -2.18 | -0.95 | -2.21 | -2.42 | -3.13 | 57.14 | Limited sample size (n < 30) |
| Brokerage | 8 | -0.96 | -1.52 | -0.70 | -0.37 | -1.66 | 1.59 | 42.86 | Limited sample size (n < 30) |
| Cement | 8 | -1.78 | -0.03 | 0.62 | -1.43 | 0.40 | 1.57 | 57.14 | Limited sample size (n < 30) |
| Chemicals / Fertilizer | 16 | -2.68 | 0.87 | -2.54 | -0.87 | 1.50 | 1.29 | 35.71 | Limited sample size (n < 30) |
| Construction | 8 | -2.67 | -3.79 | 1.82 | -3.05 | -8.15 | -11.97 | 71.43 | Limited sample size (n < 30) |
| Defense / Vehicles | 8 | 0.42 | 4.74 | 6.97 | 0.74 | 4.76 | 4.98 | 42.86 | Limited sample size (n < 30) |
| Durables | 8 | 0.20 | 0.03 | -3.33 | 1.42 | -0.48 | 3.63 | 42.86 | Limited sample size (n < 30) |
| Electric Utilities | 16 | -1.56 | 0.22 | 0.82 | -2.59 | -1.52 | 0.68 | 35.71 | Limited sample size (n < 30) |
| Energy / Petrochemicals | 16 | -1.81 | -0.04 | 2.89 | -2.52 | -1.07 | 0.54 | 42.86 | Limited sample size (n < 30) |
| Food & Beverage | 8 | -1.27 | -0.20 | -0.27 | -0.37 | -0.17 | 1.33 | 57.14 | Limited sample size (n < 30) |
| Healthcare / Pharma | 16 | -0.13 | 1.28 | 0.05 | -0.50 | 0.50 | -2.01 | 50.00 | Limited sample size (n < 30) |
| Holding | 8 | -1.62 | -0.98 | 0.42 | -1.73 | 0.36 | 0.49 | 42.86 | Limited sample size (n < 30) |
| Insurance | 8 | 0.12 | 0.52 | 0.87 | 0.86 | 2.23 | 5.03 | 42.86 | Limited sample size (n < 30) |
| Mining | 8 | -1.73 | 0.49 | 3.55 | -0.39 | 0.31 | 0.87 | 57.14 | Limited sample size (n < 30) |
| Real Estate | 8 | 0.09 | 2.67 | 3.49 | -0.70 | 1.12 | 1.83 | 57.14 | Limited sample size (n < 30) |
| Retail | 23 | 0.48 | 0.13 | 0.28 | 0.79 | 1.19 | 0.63 | 52.38 | Small sample size (n < 30) |
| Steel | 16 | -1.11 | -0.77 | 0.85 | -0.76 | -1.11 | -2.54 | 50.00 | Limited sample size (n < 30) |
| Telecom | 16 | -0.06 | 0.79 | -0.84 | 0.46 | 1.06 | 0.85 | 28.57 | Limited sample size (n < 30) |

## 10. Fundamental trend and technical state — descriptive, not pre-registered

A positive fundamental surprise is read here as an 'Improving' quarter and a negative one as 'Deteriorating' (no analyst forecast is available); the technical state is the Supertrend (10, 3.0) direction at the close before the event day.

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Improving, bullish Supertrend | 55 | -1.28 | 0.56 | 1.44 | -0.65 | 1.17 | 2.55 | 48.15 |  |
| Improving, bearish Supertrend | 31 | -0.76 | 1.27 | 3.67 | -0.99 | 0.89 | 2.11 | 55.00 |  |
| Mixed, bullish Supertrend | 32 | -0.40 | -0.44 | -1.00 | -0.56 | -1.75 | -4.37 | 35.48 |  |
| Mixed, bearish Supertrend | 23 | 0.86 | -0.03 | 0.54 | 1.33 | -0.81 | 1.48 | 47.06 | Small sample size (n < 30) |
| Deteriorating, bullish Supertrend | 35 | -0.70 | 1.07 | -0.18 | -0.53 | 0.62 | -1.41 | 45.45 |  |
| Deteriorating, bearish Supertrend | 63 | -1.28 | -0.98 | -1.08 | -1.23 | -0.64 | -0.64 | 43.64 |  |

- Improving quarter, bearish Supertrend: **3.67** — mean 20-day return minus XU100, percent, 31 reports
- Deteriorating quarter, bullish Supertrend: **-0.18** — mean 20-day return minus XU100, percent, 35 reports
- Standard deviation of the 20-day abnormal return: **10.05** — percentage points across all recorded reports
- Standard error of a 30-report cell mean: **1.83** — percentage points: the yardstick for reading a cell difference

No cell is tested. A cell mean of about thirty reports moves by about one standard error from chance alone, so differences of a few percentage points between these cells describe this sample only and support no rule.

## 11. Rank correlation of fundamental change and reaction — descriptive, not pre-registered

Spearman rank correlation across all recorded events between a fundamental change and the abnormal return against XU100. It describes co-movement in this sample: correlation, not causation. Both the report and the price respond to the same news, sector and market.

| Measure | Outcome | Pairs | Spearman rho | Reading |
| --- | --- | --- | --- | --- |
| Trend score (+1, 0, -1) | vs XU100 5d | 228 | 0.02 | no visible relation |
| Trend score (+1, 0, -1) | vs XU100 20d | 210 | 0.07 | no visible relation |
| Net income, quarter year on year % | vs XU100 5d | 181 | 0.15 | weak |
| Net income, quarter year on year % | vs XU100 20d | 167 | 0.14 | weak |
| Revenue line, quarter year on year % | vs XU100 5d | 228 | -0.04 | no visible relation |
| Revenue line, quarter year on year % | vs XU100 20d | 210 | -0.07 | no visible relation |

The relation is weak: the largest rank correlation is 0.154 (Net income, quarter year on year % against the vs XU100 5d reaction). The fundamental change of a quarter tells little about the price move after its report in this sample.

## 12. Window since 2020: disclosures (2020-01-01 to 2026-11-16) — descriptive, not pre-registered; descriptive window, not the pre-registered test

Descriptive only: the reports that became usable in the window and the mean reaction of the recorded events in it, by trend. The fundamental layer starts with the reports usable from January 2023; reactions exist only for the test-period events of the recorded run.

- Disclosures in the layer: **479** — reports that became usable here
- Reactions recorded: **239** — test-period events of the recorded run

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Improving | 86 | -1.09 | 0.80 | 2.04 | -0.77 | 1.07 | 2.43 | 50.00 |  |
| Mixed | 55 | 0.13 | -0.28 | -0.46 | 0.23 | -1.38 | -2.29 | 39.58 |  |
| Deteriorating | 98 | -1.08 | -0.27 | -0.75 | -0.98 | -0.20 | -0.93 | 44.32 |  |

## 13. Window last 2 years: disclosures (2024-11-16 to 2026-11-16) — descriptive, not pre-registered; descriptive window, not the pre-registered test

Descriptive only: the reports that became usable in the window and the mean reaction of the recorded events in it, by trend. The fundamental layer starts with the reports usable from January 2023; reactions exist only for the test-period events of the recorded run.

- Disclosures in the layer: **241** — reports that became usable here
- Reactions recorded: **239** — test-period events of the recorded run

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Improving | 86 | -1.09 | 0.80 | 2.04 | -0.77 | 1.07 | 2.43 | 50.00 |  |
| Mixed | 55 | 0.13 | -0.28 | -0.46 | 0.23 | -1.38 | -2.29 | 39.58 |  |
| Deteriorating | 98 | -1.08 | -0.27 | -0.75 | -0.98 | -0.20 | -0.93 | 44.32 |  |

## 14. Window last 1 year: disclosures (2025-11-16 to 2026-11-16) — descriptive, not pre-registered; descriptive window, not the pre-registered test

Descriptive only: the reports that became usable in the window and the mean reaction of the recorded events in it, by trend. The fundamental layer starts with the reports usable from January 2023; reactions exist only for the test-period events of the recorded run.

- Disclosures in the layer: **120** — reports that became usable here
- Reactions recorded: **120** — test-period events of the recorded run

| Group | Events | vs XU100 1d % | vs XU100 5d % | vs XU100 20d % | vs sector 1d % | vs sector 5d % | vs sector 20d % | Share > 0 vs XU100 20d % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Improving | 55 | -1.86 | -0.91 | 0.63 | -1.39 | -0.33 | 0.15 | 48.84 |  |
| Mixed | 25 | 0.99 | 0.89 | -1.02 | 1.01 | -1.10 | -2.79 | 38.89 | Small sample size (n < 30) |
| Deteriorating | 40 | -0.83 | -0.11 | -0.90 | -1.28 | -0.59 | -2.07 | 43.33 |  |

## 15. Interpretation and limits

- 239 reports over 30 stocks in one period of under two years: a descriptive sample, not a test. The pre-registered study is the quoted section; every other section is descriptive and not pre-registered (K-094).
- The fundamental layer reads each report as published on KAP (K-055); nominal growth under high inflation overstates real change, so real changes are shown beside nominal ones where the layer allows.
- Banks and insurers are described with their own metrics only; industrial ratios are not applied to them (K-041).
- A rank correlation or a cell difference here is correlation, not causation, and cells under 30 reports carry a warning. The instructor's windows overlap the test period: descriptive window, not the pre-registered test (K-094).

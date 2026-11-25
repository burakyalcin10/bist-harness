# Scenario 1 — Sector laggards and their catch-up

> CSE-481 Engineering Economics, Scenario 1: when a sector is strong and one of its stocks lags, did the stock catch up with its peers over the next 5, 10 and 20 trading days?
> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> Every rule is evaluated on the discovery period only (2020-01-01 to 2024-12-31). Test-period figures are quoted from the pre-registered run, not recomputed (K-064); the full results are in docs/results/2026-11-17-test-period.md. The instructor's three windows overlap the test period and are descriptive (K-094).
> Lagging the sector describes past relative returns. This report does not treat a laggard as a trading signal.

## 1. Settings

- Discovery period: **2020-01-01 to 2024-12-31** — every rule below is evaluated here
- Test period: **2025-01-01 to 2026-11-13** — run once; its numbers are only quoted
- Data end: **2026-11-16** — last XU100 bar; the descriptive windows end here
- Lag score window: **20** — trading days; stock return minus peer median
- Primary laggard threshold: **-5.00** — lag score in percentage points, at or below (pre-registered)
- Secondary laggard threshold: **0.00** — lag score below 0 (pre-registered)
- Strong sector: **peer median > XU100** — 20-day median return of the peer group above XU100's 20-day return
- Outcome horizons: **5, 10, 20** — trading days after the laggard day
- Pre-registered horizon: **10** — trading days; the 5- and 20-day ones are added
- Episode gap: **10** — days without the condition before a new episode
- Persistent lag: **60** — trading days in a row with a lag score below 0
- Minimum peer group: **3** — members with data, the stock included

## 2. Peer groups

Reference stocks are outside the 30-stock universe: they enter the sector median but are never ranked as leaders or laggards.

| Sector | Universe stocks | Reference stocks | Members with data |
| --- | --- | --- | --- |
| Defense / Vehicles | ASELS | OTKAR, KATMR, TTRAK | 4 |
| Energy / Petrochemicals | TUPRS, PETKM | AYGAZ, AKSA | 4 |
| Retail | BIMAS, MGROS, MAVI | SOKM, VAKKO | 5 |
| Airlines / Transport | THYAO, PGSUS | TAVHL, CLEBI | 4 |
| Banking | AKBNK | GARAN, ISCTR, YKBNK, HALKB, VAKBN | 6 |
| Holding | KCHOL | SAHOL, DOHOL, ALARK, AGHOL | 5 |
| Steel | EREGL, KRDMD | ISDMR, BRSAN | 4 |
| Telecom | TCELL, TTKOM | - | 2 |
| Food & Beverage | CCOLA | AEFES, ULKER, TATGD | 4 |
| Chemicals / Fertilizer | SASA, GUBRF | ALKIM, HEKTS, BAGFS | 5 |
| Mining | TRALT | TRMET, TRENJ | 3 |
| Automotive | FROTO, TOASO | DOAS | 3 |
| Construction | ENKAI | TKFEN, ORGE, ANELE | 4 |
| Healthcare / Pharma | MPARK, ECILC | LKMNH, DEVA, SELEC | 5 |
| Real Estate | EKGYO | ISGYO, TRGYO, SNGYO, HLGYO | 5 |
| Insurance | TURSG | ANSGR, AKGRT, AGESA, RAYSG | 5 |
| Electric Utilities | ENJSA, AKSEN | ZOREN, ODAS | 4 |
| Cement | OYAKC | CIMSA, AKCNS, NUHCM, BTCIM | 5 |
| Brokerage | ISMEN | GEDIK, INFO, OSMEN | 4 |
| Durables | ARCLK | VESTL, VESBE | 3 |

## 3. Window since 2020: stock return minus sector median (2020-01-01 to 2026-11-16) — descriptive window, not the pre-registered test

- Trading days in the window: **1,715** — XU100 bars after the window's first bar: the length of each return

Descriptive statistics only: no rule is evaluated here. A stock's lag is its return over the window minus the median return of its peer group (reference stocks included); stocks with a daily move above the corporate-action limit or without a full window are left out by the sector tool.

Sector table: the peer-group median return, XU100's return, whether the median beat XU100 (the 'strong' flag), and the universe stocks above (leaders) and below (laggards) the median. Percentages are window returns.

| Sector | Sector median % | XU100 % | Sector strong | Leaders | Laggards |
| --- | --- | --- | --- | --- | --- |
| Defense / Vehicles | 1,467.64 | 921.45 | yes | ASELS | - |
| Energy / Petrochemicals | 2,493.49 | 921.45 | yes | TUPRS | PETKM |
| Retail | 1,380.14 | 921.45 | yes | MGROS, BIMAS | MAVI |
| Airlines / Transport | 1,348.37 | 921.45 | yes | THYAO | PGSUS |
| Banking | 1,238.51 | 921.45 | yes | - | AKBNK |
| Holding | 1,187.34 | 921.45 | yes | - | - |
| Steel | 1,212.22 | 921.45 | yes | KRDMD | EREGL |
| Telecom | 784.72 | 921.45 | n/a | - | - |
| Food & Beverage | 862.98 | 921.45 | no | CCOLA | - |
| Chemicals / Fertilizer | 639.65 | 921.45 | no | GUBRF, SASA | - |
| Mining | 936.48 | 921.45 | yes | TRALT | - |
| Automotive | 1,504.95 | 921.45 | yes | - | FROTO |
| Construction | 1,536.40 | 921.45 | yes | ENKAI | - |
| Healthcare / Pharma | 1,830.72 | 921.45 | yes | MPARK | ECILC |
| Real Estate | 969.61 | 921.45 | yes | EKGYO | - |
| Insurance | 2,387.81 | 921.45 | yes | TURSG | - |
| Electric Utilities | 1,449.67 | 921.45 | yes | AKSEN, ENJSA | - |
| Cement | 1,950.08 | 921.45 | yes | - | OYAKC |
| Brokerage | 3,562.61 | 921.45 | n/a | - | - |
| Durables | 57.85 | 921.45 | no | ARCLK | - |

Stock table, most lagging first: the window return, the return minus the sector median in percentage points, and the rank by return inside the peer group.

| Ticker | Sector | Return % | Minus sector median (pp) | Rank in group |
| --- | --- | --- | --- | --- |
| PETKM | Energy / Petrochemicals | 438.87 | -2,054.62 | 3 |
| OYAKC | Cement | 1,414.46 | -535.62 | 5 |
| PGSUS | Airlines / Transport | 885.77 | -462.60 | 4 |
| ECILC | Healthcare / Pharma | 1,500.51 | -330.21 | 4 |
| EREGL | Steel | 909.56 | -302.66 | 4 |
| MAVI | Retail | 1,191.46 | -188.68 | 4 |
| AKBNK | Banking | 1,054.06 | -184.45 | 4 |
| FROTO | Automotive | 1,435.70 | -69.26 | 3 |
| KCHOL | Holding | 1,187.34 | 0.00 | 3 |
| TOASO | Automotive | 1,504.95 | 0.00 | 2 |
| TRALT | Mining | 1,036.28 | 99.80 | 1 |
| ARCLK | Durables | 265.08 | 207.23 | 1 |
| KRDMD | Steel | 1,508.43 | 296.21 | 2 |
| SASA | Chemicals / Fertilizer | 959.04 | 319.39 | 2 |
| ENKAI | Construction | 1,919.34 | 382.94 | 2 |
| EKGYO | Real Estate | 1,410.44 | 440.83 | 2 |
| BIMAS | Retail | 1,926.44 | 546.29 | 2 |
| TUPRS | Energy / Petrochemicals | 3,129.49 | 636.00 | 1 |
| MGROS | Retail | 2,078.62 | 698.48 | 1 |
| TURSG | Insurance | 3,270.12 | 882.31 | 2 |
| THYAO | Airlines / Transport | 2,321.18 | 972.81 | 1 |
| MPARK | Healthcare / Pharma | 2,914.23 | 1,083.51 | 1 |
| ENJSA | Electric Utilities | 2,547.56 | 1,097.90 | 2 |
| CCOLA | Food & Beverage | 2,347.09 | 1,484.11 | 1 |
| GUBRF | Chemicals / Fertilizer | 3,249.04 | 2,609.38 | 1 |
| AKSEN | Electric Utilities | 4,102.95 | 2,653.28 | 1 |
| ASELS | Defense / Vehicles | 6,236.48 | 4,768.84 | 1 |
| ISMEN | Brokerage | 4,285.85 | n/a | 1 |
| TCELL | Telecom | 771.27 | n/a | 2 |
| TTKOM | Telecom | 798.17 | n/a | 1 |

Left out by the sector tool: AYGAZ (price jump); HEKTS (price jump); INFO (price jump); OSMEN (price jump); TATGD (price jump).

## 4. Window last 2 years: stock return minus sector median (2024-11-16 to 2026-11-16) — descriptive window, not the pre-registered test

- Trading days in the window: **498** — XU100 bars after the window's first bar: the length of each return

Descriptive statistics only: no rule is evaluated here. A stock's lag is its return over the window minus the median return of its peer group (reference stocks included); stocks with a daily move above the corporate-action limit or without a full window are left out by the sector tool.

Sector table: the peer-group median return, XU100's return, whether the median beat XU100 (the 'strong' flag), and the universe stocks above (leaders) and below (laggards) the median. Percentages are window returns.

| Sector | Sector median % | XU100 % | Sector strong | Leaders | Laggards |
| --- | --- | --- | --- | --- | --- |
| Defense / Vehicles | -37.29 | 26.04 | no | ASELS | - |
| Energy / Petrochemicals | 63.30 | 26.04 | yes | TUPRS | PETKM |
| Retail | 5.65 | 26.04 | no | BIMAS | MAVI |
| Airlines / Transport | -7.09 | 26.04 | no | THYAO | PGSUS |
| Banking | 41.46 | 26.04 | yes | - | AKBNK |
| Holding | 21.26 | 26.04 | no | - | - |
| Steel | 45.62 | 26.04 | yes | KRDMD | EREGL |
| Telecom | 13.38 | 26.04 | n/a | - | - |
| Food & Beverage | -17.69 | 26.04 | no | CCOLA | - |
| Chemicals / Fertilizer | -31.89 | 26.04 | no | GUBRF | SASA |
| Mining | 94.66 | 26.04 | yes | - | - |
| Automotive | -20.17 | 26.04 | no | TOASO | - |
| Construction | 51.56 | 26.04 | yes | ENKAI | - |
| Healthcare / Pharma | 14.19 | 26.04 | no | MPARK | - |
| Real Estate | 62.86 | 26.04 | yes | - | - |
| Insurance | 9.27 | 26.04 | no | - | - |
| Electric Utilities | 43.04 | 26.04 | yes | ENJSA, AKSEN | - |
| Cement | 11.45 | 26.04 | no | OYAKC | - |
| Brokerage | -11.47 | 26.04 | no | ISMEN | - |
| Durables | -76.66 | 26.04 | no | ARCLK | - |

Stock table, most lagging first: the window return, the return minus the sector median in percentage points, and the rank by return inside the peer group.

| Ticker | Sector | Return % | Minus sector median (pp) | Rank in group |
| --- | --- | --- | --- | --- |
| PETKM | Energy / Petrochemicals | -5.88 | -69.18 | 4 |
| SASA | Chemicals / Fertilizer | -58.49 | -26.59 | 5 |
| PGSUS | Airlines / Transport | -33.60 | -26.51 | 4 |
| EREGL | Steel | 35.07 | -10.54 | 4 |
| AKBNK | Banking | 37.82 | -3.64 | 5 |
| MAVI | Retail | 5.05 | -0.60 | 4 |
| ECILC | Healthcare / Pharma | 14.19 | 0.00 | 3 |
| EKGYO | Real Estate | 62.86 | 0.00 | 3 |
| FROTO | Automotive | -20.17 | 0.00 | 2 |
| KCHOL | Holding | 21.26 | 0.00 | 3 |
| MGROS | Retail | 5.65 | 0.00 | 3 |
| TRALT | Mining | 94.66 | 0.00 | 2 |
| TURSG | Insurance | 9.27 | 0.00 | 3 |
| ISMEN | Brokerage | -9.06 | 2.41 | 2 |
| KRDMD | Steel | 50.19 | 4.58 | 2 |
| OYAKC | Cement | 20.93 | 9.48 | 2 |
| MPARK | Healthcare / Pharma | 27.67 | 13.48 | 2 |
| THYAO | Airlines / Transport | 17.50 | 24.59 | 2 |
| ENKAI | Construction | 76.97 | 25.42 | 2 |
| ARCLK | Durables | -50.15 | 26.52 | 1 |
| TOASO | Automotive | 42.05 | 62.22 | 1 |
| AKSEN | Electric Utilities | 111.74 | 68.70 | 2 |
| GUBRF | Chemicals / Fertilizer | 37.06 | 68.95 | 1 |
| BIMAS | Retail | 80.58 | 74.93 | 1 |
| ENJSA | Electric Utilities | 124.73 | 81.68 | 1 |
| CCOLA | Food & Beverage | 72.30 | 89.99 | 1 |
| TUPRS | Energy / Petrochemicals | 191.65 | 128.35 | 1 |
| ASELS | Defense / Vehicles | 410.32 | 447.61 | 1 |
| TCELL | Telecom | 12.54 | n/a | 2 |
| TTKOM | Telecom | 14.22 | n/a | 1 |

Left out by the sector tool: TATGD (price jump).

## 5. Window last 1 year: stock return minus sector median (2025-11-16 to 2026-11-16) — descriptive window, not the pre-registered test

- Trading days in the window: **249** — XU100 bars after the window's first bar: the length of each return

Descriptive statistics only: no rule is evaluated here. A stock's lag is its return over the window minus the median return of its peer group (reference stocks included); stocks with a daily move above the corporate-action limit or without a full window are left out by the sector tool.

Sector table: the peer-group median return, XU100's return, whether the median beat XU100 (the 'strong' flag), and the universe stocks above (leaders) and below (laggards) the median. Percentages are window returns.

| Sector | Sector median % | XU100 % | Sector strong | Leaders | Laggards |
| --- | --- | --- | --- | --- | --- |
| Defense / Vehicles | -31.11 | 10.69 | no | ASELS | - |
| Energy / Petrochemicals | 23.47 | 10.69 | yes | TUPRS | PETKM |
| Retail | -3.69 | 10.69 | no | BIMAS | MAVI |
| Airlines / Transport | -0.46 | 10.69 | no | THYAO | PGSUS |
| Banking | 22.46 | 10.69 | yes | AKBNK | - |
| Holding | 13.46 | 10.69 | yes | KCHOL | - |
| Steel | 47.69 | 10.69 | yes | KRDMD | EREGL |
| Telecom | -0.54 | 10.69 | n/a | - | - |
| Food & Beverage | 12.85 | 10.69 | yes | CCOLA | - |
| Chemicals / Fertilizer | -44.75 | 10.69 | no | GUBRF | SASA |
| Mining | 8.24 | 10.69 | no | - | - |
| Automotive | -14.07 | 10.69 | no | TOASO | - |
| Construction | 30.07 | 10.69 | yes | - | ENKAI |
| Healthcare / Pharma | 21.11 | 10.69 | yes | MPARK | ECILC |
| Real Estate | -0.56 | 10.69 | no | - | - |
| Insurance | -29.21 | 10.69 | no | - | TURSG |
| Electric Utilities | 15.35 | 10.69 | yes | ENJSA, AKSEN | - |
| Cement | -9.26 | 10.69 | no | - | - |
| Brokerage | -34.04 | 10.69 | no | ISMEN | - |
| Durables | -54.93 | 10.69 | no | ARCLK | - |

Stock table, most lagging first: the window return, the return minus the sector median in percentage points, and the rank by return inside the peer group.

| Ticker | Sector | Return % | Minus sector median (pp) | Rank in group |
| --- | --- | --- | --- | --- |
| ECILC | Healthcare / Pharma | -48.86 | -69.98 | 5 |
| PETKM | Energy / Petrochemicals | -0.83 | -24.30 | 4 |
| PGSUS | Airlines / Transport | -23.87 | -23.41 | 4 |
| TURSG | Insurance | -47.86 | -18.65 | 4 |
| ENKAI | Construction | 16.82 | -13.26 | 3 |
| EREGL | Steel | 38.10 | -9.59 | 3 |
| SASA | Chemicals / Fertilizer | -45.17 | -0.42 | 4 |
| MAVI | Retail | -3.95 | -0.26 | 4 |
| EKGYO | Real Estate | -0.56 | 0.00 | 3 |
| FROTO | Automotive | -14.07 | 0.00 | 2 |
| MGROS | Retail | -3.69 | 0.00 | 3 |
| OYAKC | Cement | -9.26 | 0.00 | 3 |
| TRALT | Mining | 8.24 | 0.00 | 2 |
| AKBNK | Banking | 23.72 | 1.27 | 2 |
| ISMEN | Brokerage | -24.84 | 9.20 | 2 |
| KRDMD | Steel | 60.61 | 12.92 | 1 |
| KCHOL | Holding | 28.28 | 14.82 | 1 |
| ARCLK | Durables | -35.69 | 19.24 | 1 |
| THYAO | Airlines / Transport | 19.27 | 19.73 | 1 |
| AKSEN | Electric Utilities | 41.08 | 25.72 | 2 |
| TOASO | Automotive | 11.67 | 25.74 | 1 |
| MPARK | Healthcare / Pharma | 49.84 | 28.72 | 1 |
| GUBRF | Chemicals / Fertilizer | -12.29 | 32.46 | 1 |
| CCOLA | Food & Beverage | 50.19 | 37.35 | 1 |
| ENJSA | Electric Utilities | 67.43 | 52.08 | 1 |
| BIMAS | Retail | 49.45 | 53.15 | 1 |
| TUPRS | Energy / Petrochemicals | 88.61 | 65.14 | 1 |
| ASELS | Defense / Vehicles | 83.72 | 114.82 | 1 |
| TCELL | Telecom | 6.15 | n/a | 1 |
| TTKOM | Telecom | -7.22 | n/a | 2 |

## 6. Catch-up after laggard days, 5, 10 and 20 days (discovery)

Outcome: the stock's return over the next h trading days minus the median return of its peers over the same days (stock excluded), from the close of the laggard day; only windows ending inside the discovery period count. Hit rate: share of laggard days with an outcome above 0. False positives: share at or below 0, on the same days, so the two add up to 100%. Daily laggard days of one episode overlap, so the sign test uses one day per episode (its first day).

- Hit rate, 5 days, lag ≤ −5 pp: **50.73** — percent of 4,096 laggard days whose stock beat its peer median; 50% is a coin flip
- Median catch-up, 5 days, lag ≤ −5 pp: **0.09** — percentage points of return over the peer median, the middle laggard day
- Hit rate, 10 days, lag ≤ −5 pp: **51.28** — percent of 4,089 laggard days whose stock beat its peer median; 50% is a coin flip
- Median catch-up, 10 days, lag ≤ −5 pp: **0.21** — percentage points of return over the peer median, the middle laggard day
- Hit rate, 20 days, lag ≤ −5 pp: **51.11** — percent of 4,072 laggard days whose stock beat its peer median; 50% is a coin flip
- Median catch-up, 20 days, lag ≤ −5 pp: **0.36** — percentage points of return over the peer median, the middle laggard day

| Definition | Horizon (days) | Laggard days | Episodes | Mean relative return (pp) | Hit rate % | Median catch-up (pp) | False positives % | Episode-start hit rate % | Sign test p | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| lag ≤ −5 pp | 5 | 4,096 | 462 | 0.21 | 50.73 | 0.09 | 49.27 | 53.46 | 0.149 | statistically weak |
| lag ≤ −5 pp | 10 | 4,089 | 461 | 0.43 | 51.28 | 0.21 | 48.72 | 50.76 | 0.780 | statistically weak |
| lag ≤ −5 pp | 20 | 4,072 | 459 | 0.67 | 51.11 | 0.36 | 48.89 | 52.94 | 0.225 | statistically weak |
| lag < 0 | 5 | 7,483 | 633 | 0.25 | 50.62 | 0.07 | 49.38 | 51.34 | 0.525 | statistically weak |
| lag < 0 | 10 | 7,463 | 628 | 0.36 | 50.61 | 0.08 | 49.39 | 49.68 | 0.905 | statistically weak |
| lag < 0 | 20 | 7,427 | 622 | 0.69 | 51.95 | 0.51 | 48.05 | 54.02 | 0.049 | differs from 50% at 5% |

- 5 days: statistically weak. The episode-start sign test gives p = 0.149 on 462 episodes, so the hit rate cannot be told apart from a coin flip.
- 10 days: statistically weak. The episode-start sign test gives p = 0.780 on 461 episodes, so the hit rate cannot be told apart from a coin flip.
- 20 days: statistically weak. The episode-start sign test gives p = 0.225 on 459 episodes, so the hit rate cannot be told apart from a coin flip.
- 6 sign tests (two definitions, three horizons) were run; 1 passed at the 5% level, against 0.3 expected by chance alone if laggards had no tendency either way.
- Passing: lag < 0 at 20 days (episode-start hit rate 54.02%, p = 0.049, median catch-up 0.51 pp).
- A single pass among 6 tests is weak evidence.

## 7. Pre-registered 10-day study on the discovery period

The same numbers from the pre-registered runner (study.scenario_1 / scenarios.laggard_study) on the current data; they must equal the 10-day rows above.

| Definition | Laggard days | Episodes | Hit rate % | Median catch-up (pp) | False positives % |
| --- | --- | --- | --- | --- | --- |
| lag ≤ −5 pp | 4,089 | 461 | 51.28 | 0.21 | 48.72 |
| lag < 0 | 7,463 | 628 | 50.61 | 0.08 | 49.39 |

- Matches this report's 10-day rows: **yes** — the added horizons reuse one definition

## 8. False positives

A false positive is a laggard day (lag ≤ −5 pp) after which the stock did not beat its peer median. The size of the miss matters as much as its frequency.

| Horizon (days) | Laggard days | False positives % | Median outcome of false positives (pp) | Median outcome of hits (pp) |
| --- | --- | --- | --- | --- |
| 5 | 4,096 | 49.27 | -3.14 | 3.38 |
| 10 | 4,089 | 48.72 | -4.68 | 4.95 |
| 20 | 4,072 | 48.89 | -6.98 | 7.16 |

## 9. Sector breakdown (discovery)

10-day outcome, lag ≤ −5 pp; episodes are counted inside each row. No cell is significance-tested: with this many cells some look strong or weak by chance alone, and cells with fewer than 20 episodes carry a sample warning.

| Group | Laggard days | Episodes | Hit rate % | Median catch-up (pp) | False positives % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| Airlines / Transport | 316 | 27 | 49.68 | -0.03 | 50.32 |  |
| Automotive | 313 | 32 | 44.09 | -1.50 | 55.91 |  |
| Banking | 66 | 9 | 63.64 | 2.12 | 36.36 | Limited sample size |
| Brokerage | 148 | 14 | 57.43 | 1.46 | 42.57 | Limited sample size |
| Cement | 228 | 22 | 40.35 | -1.65 | 59.65 |  |
| Chemicals / Fertilizer | 326 | 34 | 46.32 | -0.74 | 53.68 |  |
| Construction | 183 | 15 | 52.46 | 0.35 | 47.54 | Limited sample size |
| Defense / Vehicles | 190 | 15 | 48.42 | -0.55 | 51.58 | Limited sample size |
| Durables | 107 | 16 | 57.94 | 1.25 | 42.06 | Limited sample size |
| Electric Utilities | 325 | 31 | 49.54 | -0.12 | 50.46 |  |
| Energy / Petrochemicals | 342 | 42 | 49.12 | -0.19 | 50.88 |  |
| Food & Beverage | 99 | 11 | 41.41 | -0.77 | 58.59 | Limited sample size |
| Healthcare / Pharma | 277 | 41 | 63.54 | 2.68 | 36.46 |  |
| Holding | 148 | 21 | 53.38 | 0.24 | 46.62 |  |
| Insurance | 114 | 18 | 68.42 | 3.49 | 31.58 | Limited sample size |
| Mining | 117 | 20 | 52.14 | 0.49 | 47.86 |  |
| Real Estate | 170 | 17 | 45.29 | -0.44 | 54.71 | Limited sample size |
| Retail | 418 | 48 | 56.22 | 0.85 | 43.78 |  |
| Steel | 202 | 28 | 52.48 | 0.28 | 47.52 |  |

## 10. Period breakdown by year (discovery)

10-day outcome, lag ≤ −5 pp; episodes are counted inside each row. No cell is significance-tested: with this many cells some look strong or weak by chance alone, and cells with fewer than 20 episodes carry a sample warning. The year is that of the laggard day.

| Group | Laggard days | Episodes | Hit rate % | Median catch-up (pp) | False positives % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| 2020 | 1,012 | 99 | 51.19 | 0.18 | 48.81 |  |
| 2021 | 745 | 87 | 51.28 | 0.32 | 48.72 |  |
| 2022 | 866 | 97 | 50.00 | -0.03 | 50.00 |  |
| 2023 | 768 | 102 | 54.82 | 0.76 | 45.18 |  |
| 2024 | 698 | 84 | 49.14 | -0.15 | 50.86 |  |

## 11. Persistent and temporary laggards (discovery)

Criterion (price only): a laggard day is persistent when the stock's 20-day lag score has been below 0 for more than 60 trading days in a row up to that day, and temporary otherwise. It looks only at past days, so it does not peek at the outcome. Fundamental evidence for a structural lag is unavailable here: the point-in-time fundamental layer starts with the test period, not discovery (K-055). Macro series (TCMB policy rate, CPI) do cover discovery, but they are market-wide: they describe the regime every stock faced on a day, not why one stock lagged, so they enter as a regime breakdown in the next section. Episodes are counted inside each row, so temporary and persistent episodes can add up to more than the totals of the catch-up table.

| Horizon (days) | Kind | Laggard days | Episodes | Hit rate % | Median catch-up (pp) | False positives % | Sign test p | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | temporary | 4,026 | 462 | 50.87 | 0.11 | 49.13 | 0.177 | statistically weak |
| 5 | persistent | 70 | 7 | 42.86 | -1.02 | 57.14 | 1.000 | statistically weak |
| 10 | temporary | 4,019 | 461 | 51.41 | 0.22 | 48.59 | 0.852 | statistically weak |
| 10 | persistent | 70 | 7 | 44.29 | -1.98 | 55.71 | 1.000 | statistically weak |
| 20 | temporary | 4,002 | 459 | 51.37 | 0.45 | 48.63 | 0.263 | statistically weak |
| 20 | persistent | 70 | 7 | 35.71 | -5.04 | 64.29 | 1.000 | statistically weak |

## 12. Macro regime breakdown: policy rate (discovery)

Regime on the laggard day: 'rising' when the TCMB policy rate in effect that day is above the rate in effect 60 XU100 bars earlier, 'not rising' otherwise. A decision counts from its effective date, so the label uses only decisions known on or before the day. The regime is market-wide: it describes the setting of every laggard on that day, not a stock's own reasons. 'unknown' marks days with fewer than 60 earlier XU100 bars in the data (the price history starts in January 2020). 10-day outcome, lag ≤ −5 pp; episodes are counted inside each row. No cell is significance-tested: with this many cells some look strong or weak by chance alone, and cells with fewer than 20 episodes carry a sample warning.

| Group | Laggard days | Episodes | Hit rate % | Median catch-up (pp) | False positives % | Sample warning |
| --- | --- | --- | --- | --- | --- | --- |
| not rising | 2,406 | 292 | 52.24 | 0.43 | 47.76 |  |
| rising | 1,521 | 170 | 50.16 | 0.02 | 49.84 |  |
| unknown | 162 | 33 | 47.53 | -0.33 | 52.47 |  |

## 13. Test period (quoted from the pre-registered run)

Quoted from runs/study-test-20261117-211858.json (2025-01-01 to 2026-11-13), the one pre-registered test run; nothing here is recomputed (K-064). Full results: docs/results/2026-11-17-test-period.md.

| Definition | Laggard days | Episodes | Hit rate % | Median catch-up (pp) | False positives % |
| --- | --- | --- | --- | --- | --- |
| lag ≤ −5 pp | 1,137 | 141 | 54.97 | 0.78 | 45.03 |
| lag < 0 | 2,147 | 216 | 55.19 | 0.78 | 44.81 |

- Test-period hit rate, 10 days, lag ≤ −5 pp: **54.97** — percent of laggard days that beat the peer median; quoted, 50% is a coin flip

## 14. Interpretation and limits

- In the discovery period the catch-up of laggards in strong sectors is statistically weak at every horizon: the hit rates stay close to a coin flip.
- The pre-registered 10-day hit rate is 51.28% with a median catch-up of 0.21 pp before any transaction cost; outcomes are gross relative returns.
- A laggard is a description of the past twenty days. This study does not show that lagging stocks are cheap, nor that the lag closes; it reports how often it did.
- Sector and year cells are small and not corrected for multiple comparisons. The structural versus temporary split rests on a price criterion only (K-055).
- The three instructor windows overlap the test period: they describe returns and evaluate no rule (K-094).

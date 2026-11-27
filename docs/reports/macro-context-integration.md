# Macro and contextual evidence integration (EC-037)

> Educational research output of the CSE-481 Engineering Economics project. It describes past prices; it is not investment advice and it makes no price forecast.
> Price and regime analyses use the discovery period only (2020-01-01 to 2024-12-31); nothing is computed in the test period (2025-01-01 to 2026-11-13). Regime tables are exploratory discovery analysis, not pre-registered.

## 1. Settings

- Discovery days: **1,248** — XU100 trading days of 2020-2024 that carry the regime tables

Recorded evaluation runs quoted in the evidence-flow section (pinned, not the latest): bist-r16-e2 eval-20261120T083747Z; bist-base-9b eval-20261120T110901Z.

- FX window: **20** — observations of the USD/TRY change, shifted by one day

The FX groups were fixed before any regime result was computed. Their reason is economic, not statistical:
- exporters (FROTO, TOASO, ARCLK, EREGL, KRDMD, SASA, THYAO, PGSUS): earn a large part of their revenue in foreign currency
- importers (TUPRS, PETKM, ENJSA, AKSEN, GUBRF): pay for energy, feedstock or inputs in foreign currency
- banking (AKBNK, GARAN, ISCTR, YKBNK, HALKB, VAKBN): hold foreign-currency positions and are exposed to funding costs

## 2. Layers

Every layer, with the rule that keeps a value from being used before it was public:

| layer | source | first | last | rows | alignment | substitution | known_gaps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| fx | Yahoo Finance (USDTRY=X, EURTRY=X), daily close | 2020-01-01 | 2026-11-17 | 1,790 | day t sees the close of day t-1 (Yahoo strikes the close after the BIST close) | Yahoo instead of EVDS (EVDS needs an API key) | no intraday series; holidays differ from the BIST calendar |
| policy_rate | TCMB one-week repo decision table | 2010-05-20 | 2026-10-23 | 58 | counts from the decision's effective date, never earlier | none: the central bank's own table | decisions only, no corridor or funding rate |
| fed_target | Federal Reserve Open Market Operations page | 2003-06-25 | 2026-09-17 | 60 | counts from the effective date of each target-range change | none: the Federal Reserve's own page | changes only; the rate in force is the last change |
| cpi | TCMB Tüketici Fiyatları page | 2005-01-31 | 2026-10-31 | 262 | a figure counts from its release day: the recorded release table where it has the month, else the first BIST trading day on or after the 3rd of the next month | TCMB table of TÜİK figures instead of TÜİK's own release | release days come from a rule, so a delayed release is used early; revisions are not tracked |
| kap | KAP disclosure metadata (time, company, category, subject, summary) | 2025-01-02 | 2026-11-16 | 4,960 | published_at timestamp of the disclosure | none; topic tag from fixed keyword rules | metadata only (no disclosure text); starts 2025-01-01; no sentiment label |
| speech | Richmond Fed podcast "Speaking of the Economy" (audio, official transcript) | 2021-12-29 | 2026-01-14 | 5 | meeting date of the episode; context only, never a price input | podcast audio instead of press-conference video (K-106 amended) | list awaits the instructor's approval; five episodes; ASR transcript (local, small model) |

## 3. Substitutions and known gaps

- FX comes from Yahoo Finance instead of EVDS, which needs an API key.
- CPI comes from the TCMB table of TÜİK figures instead of TÜİK's own release.
- CPI release days are set by a rule (and a recorded table where it has the month); a release that was delayed is used earlier than it was public.
- The optional series (further EVDS series, commodity prices, risk premia) were not built.
- KAP is metadata only: the text of a disclosure is not stored or read.
- There is no sentiment analysis, on purpose: topics are fixed keyword rules.

## 4. Regime day counts (2020–2024, exploratory)

policy-rate cycle (rate in effect against 60 bars earlier):

| Regime | Days |
| --- | --- |
| rising | 431 |
| not rising | 757 |

USD/TRY 20-day change (discovery terciles):

| Regime | Days |
| --- | --- |
| low | 410 |
| mid | 409 |
| high | 409 |

annual CPI band:

| Regime | Days |
| --- | --- |
| below 20% | 478 |
| 20–50% | 209 |
| above 50% | 561 |

## 5. Event returns by regime, Scenarios 1–3 (exploratory)

Label: exploratory discovery analysis, not pre-registered. Each event takes the regime of its own day, which uses only information public before that day's close. No test is run and no rule is set; the tables only show how the event returns spread.

Regime alignment: same day. The window starts after the day's close, so the regime of the day itself is known before the window opens.

Scenario 1: secondary laggard days, 10-day outcome against peers (points), by policy-rate cycle (rate in effect against 60 bars earlier):

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| rising | 2,740 | -0.05 | -0.10 | 49.30 |  |
| not rising | 4,463 | 0.56 | 0.19 | 51.30 |  |

Scenario 1: secondary laggard days, 10-day outcome against peers (points), by USD/TRY 20-day change (discovery terciles):

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| low | 2,534 | 0.35 | 0.04 | 50.40 |  |
| mid | 2,193 | 0.57 | 0.33 | 52.90 |  |
| high | 2,719 | 0.20 | -0.15 | 49.10 |  |

Scenario 1: secondary laggard days, 10-day outcome against peers (points), by annual CPI band:

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| below 20% | 3,044 | 0.33 | 0.01 | 50.10 |  |
| 20–50% | 1,142 | 0.51 | 0.25 | 51.70 |  |
| above 50% | 3,260 | 0.33 | 0.09 | 50.80 |  |

Regime alignment: previous bar. The return is that of the day itself, so the policy-rate and CPI regimes are those of the bar before (a decision or a release on day t does not label day t); the FX regime already looks at day t-1.

Scenario 2: THYAO daily return (%), by policy-rate cycle (rate in effect against 60 bars earlier):

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| rising | 430 | 0.23 | 0.00 | 49.50 |  |
| not rising | 756 | 0.38 | 0.14 | 52.00 |  |

Scenario 2: THYAO daily return (%), by USD/TRY 20-day change (discovery terciles):

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| low | 409 | 0.30 | 0.00 | 49.60 |  |
| mid | 409 | 0.09 | -0.08 | 48.20 |  |
| high | 409 | 0.47 | 0.28 | 54.50 |  |

Scenario 2: THYAO daily return (%), by annual CPI band:

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| below 20% | 478 | 0.08 | 0.00 | 49.00 |  |
| 20–50% | 208 | 0.56 | 0.07 | 51.00 |  |
| above 50% | 560 | 0.34 | 0.15 | 51.80 |  |

Regime alignment: same day. The window starts after the day's close, so the regime of the day itself is known before the window opens.

Scenario 3: bullish reversal events, forward 5-day return (%), by policy-rate cycle (rate in effect against 60 bars earlier):

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| rising | 5,076 | 1.17 | 0.77 | 56.10 |  |
| not rising | 9,231 | 1.36 | 0.83 | 56.00 |  |

Scenario 3: bullish reversal events, forward 5-day return (%), by USD/TRY 20-day change (discovery terciles):

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| low | 4,533 | 1.10 | 0.64 | 55.20 |  |
| mid | 5,475 | 0.40 | 0.20 | 50.80 |  |
| high | 4,989 | 1.91 | 1.25 | 59.60 |  |

Scenario 3: bullish reversal events, forward 5-day return (%), by annual CPI band:

| Regime | Events | Mean | Median | Positive share (%) | Note |
| --- | --- | --- | --- | --- | --- |
| below 20% | 5,872 | 0.94 | 0.57 | 54.60 |  |
| 20–50% | 2,633 | 1.94 | 1.48 | 58.20 |  |
| above 50% | 6,559 | 0.93 | 0.62 | 54.00 |  |

## 6. Sector sensitivity to the FX regime (§15, exploratory, descriptive)

Mean daily return of the equal-weight group minus XU100, in basis points, by USD/TRY regime. The days of each regime are shared by the groups; there is no significance test. Regime alignment: previous bar. The return is that of the day itself, and the FX regime of day t uses the change up to day t-1.

| Group | Members with data | Regime | Days | Mean (bp) |
| --- | --- | --- | --- | --- |
| exporters | 8 | low | 410 | 13.40 |
| exporters | 8 | mid | 409 | -1.60 |
| exporters | 8 | high | 409 | 7.90 |
| importers | 5 | low | 408 | 10.70 |
| importers | 5 | mid | 409 | 7.40 |
| importers | 5 | high | 409 | 1.30 |
| banking | 6 | low | 408 | -1.00 |
| banking | 6 | mid | 409 | 4.70 |
| banking | 6 | high | 409 | 1.20 |

## 7. KAP coverage — descriptive window, not the pre-registered test

Counts only. KAP starts in 2025, inside the pre-registered test period, so the tables carry the label "descriptive window, not the pre-registered test"; no return is computed from them.

| Year | Disclosures | Tickers |
| --- | --- | --- |
| 2025 | 2,517 | 30 |
| 2026 | 2,443 | 30 |

| Topic tag | Disclosures | Share (%) |
| --- | --- | --- |
| financing | 1,196 | 24.10 |
| other | 793 | 16.00 |
| management | 752 | 15.20 |
| structured_products | 645 | 13.00 |
| contract | 300 | 6.00 |
| buyback | 270 | 5.40 |
| share_transactions | 221 | 4.50 |
| dividend | 182 | 3.70 |
| credit_rating | 154 | 3.10 |
| capital_increase | 148 | 3.00 |
| earnings | 107 | 2.20 |
| merger_acquisition | 86 | 1.70 |
| investment | 70 | 1.40 |
| regulation_legal | 36 | 0.70 |

By ticker (30 tickers with disclosures):

| Ticker | Disclosures |
| --- | --- |
| ISMEN | 893 |
| EKGYO | 502 |
| AKBNK | 440 |
| ENJSA | 288 |
| TRALT | 180 |
| SASA | 169 |
| MAVI | 160 |
| ARCLK | 159 |
| BIMAS | 144 |
| CCOLA | 139 |
| GUBRF | 134 |
| TCELL | 128 |
| TTKOM | 116 |
| THYAO | 113 |
| TUPRS | 109 |
| KRDMD | 104 |
| AKSEN | 103 |
| ENKAI | 103 |
| KCHOL | 98 |
| FROTO | 97 |
| MGROS | 97 |
| ASELS | 92 |
| MPARK | 91 |
| PGSUS | 91 |
| TURSG | 91 |
| TOASO | 67 |
| ECILC | 66 |
| EREGL | 65 |
| PETKM | 63 |
| OYAKC | 58 |

## 8. Evidence flow in the recorded runs

Evidence items of the pinned recorded evaluation run of each model (see Settings), experiments D and E (the structured and the contextual variants). Committed items may appear in an answer; observed items are recorded but not committed to the answer. Nothing was run for this report.

bist-r16-e2 (480 records):

| Experiment | Tool | Items | Committed | Observed |
| --- | --- | --- | --- | --- |
| D | get_macro_context | 30 | 30 | 0 |
| D | get_news_events | 4 | 4 | 0 |
| D | get_speech_features | 0 | 0 | 0 |
| E | get_macro_context | 30 | 30 | 0 |
| E | get_news_events | 4 | 4 | 0 |
| E | get_speech_features | 0 | 0 | 0 |

No evidence item comes from the speech tool: those runs predate the speech layer.

bist-base-9b (480 records):

| Experiment | Tool | Items | Committed | Observed |
| --- | --- | --- | --- | --- |
| D | get_macro_context | 30 | 30 | 0 |
| D | get_news_events | 4 | 4 | 0 |
| D | get_speech_features | 0 | 0 | 0 |
| E | get_macro_context | 30 | 30 | 0 |
| E | get_news_events | 4 | 4 | 0 |
| E | get_speech_features | 0 | 0 | 0 |

No evidence item comes from the speech tool: those runs predate the speech layer.

## 9. Speech: five podcast episodes as context

The sources are five audio episodes of the Richmond Fed podcast "Speaking of the Economy", not video: the Fed's press-conference videos are only on YouTube or a streaming player, which K-106 does not allow, so K-106 was amended to the official audio and the official transcript. The source list awaits the instructor's approval.

Expert opinion is contextual evidence, not ground truth (§16). The speech tool returns transcript facts only; they never enter a price number, a regime or a backtest.

K-109: a question that names an approved speaker (surname, and the month when a date is written) or an exact title (beside a speech noun, or in quotation marks) is routed to NEWS_CONTEXT. The harness tops up the get_speech_features call for that source only when the model did not call the named source itself (in the speech probe below the model's own corrected call satisfied the requirement and the harness added none); a call with another source_id than the one named is rejected (INTENT_MISMATCH) and counted as a wrong call. A speech question that names no approved source and no stock or sector is refused, and the reply lists the approved list.

Approved sources (data/reference/approved_videos.csv):

| Source | Speaker | Title | Date | Segment (s) | Rate series |
| --- | --- | --- | --- | --- | --- |
| RICH-20211229 | John O'Trakoun | The Housing Market During the Pandemic ... and Beyond | 2021-12-29 | 232–458 | fed_target |
| RICH-20240522 | Alexander Wolman | The Fed's Inflation Target | 2024-05-22 | 179–469 | fed_target |
| RICH-20241204 | Felipe Schwartzman | Will Interest Rates Remain Elevated as Monetary Policy Normalizes? | 2024-12-04 | 43–257 | fed_target |
| RICH-20251217 | Tom Barkin | Year in Review with Tom Barkin | 2025-12-17 | 568–788 | fed_target |
| RICH-20260114 | Anna Kovner | Keeping Up on the Economy with Anna Kovner | 2026-01-14 | 664–933 | fed_target |

Transcription quality: word error rate (WER) of the local transcript against the publisher's official transcript, per analysed segment; above 0.15 a segment is flagged low quality.

| Source | Words | WER | Low quality |
| --- | --- | --- | --- |
| RICH-20211229 | 709 | 0.0474 | no |
| RICH-20240522 | 723 | 0.0341 | no |
| RICH-20241204 | 712 | 0.0529 | no |
| RICH-20251217 | 723 | 0.0604 | no |
| RICH-20260114 | 709 | 0.0165 | no |

Numeric claims (a number with a unit and a topic) are checked against the system's own Fed target series on the meeting date:

| Source | Claims | Verified | Contradicted | Unverifiable |
| --- | --- | --- | --- | --- |
| RICH-20211229 | 4 | 0 | 0 | 4 |
| RICH-20240522 | 6 | 0 | 0 | 6 |
| RICH-20241204 | 2 | 0 | 0 | 2 |
| RICH-20251217 | 6 | 0 | 0 | 6 |
| RICH-20260114 | 1 | 0 | 0 | 1 |
| total | 19 | 0 | 0 | 19 |

All 19 claims are unverifiable on the real episodes: no episode states the current Fed target range, and the rate sentences look back. The verified and contradicted paths are exercised only by the tests.

The largest number of stance words in any one segment is 1: a stance label rests on very few words.

| Source | Stance (heuristic lexicon) | Hawkish terms | Dovish terms | Uncertainty terms | Uncertainty per 100 words | Top topics |
| --- | --- | --- | --- | --- | --- | --- |
| RICH-20211229 | dovish | 0 | 1 | 0 | 0.00 | inflation (9), interest_rates (2), balance_sheet (1) |
| RICH-20240522 | neutral | 0 | 0 | 0 | 0.00 | inflation (19), employment (4), interest_rates (4) |
| RICH-20241204 | dovish | 0 | 1 | 0 | 0.00 | inflation (8), interest_rates (11) |
| RICH-20251217 | dovish | 0 | 1 | 1 | 0.14 | inflation (4), employment (7), interest_rates (2) |
| RICH-20260114 | dovish | 0 | 1 | 0 | 0.00 | inflation (3), employment (1), interest_rates (2) |

The stance is a count of the lexicon words below, not a reading of the speaker's intent; uncertainty is a count of its own lexicon per 100 words of the segment. Every lexicon of the tool, in full:

- Hawkish: `tighten`, `tightening`, `tightened`, `restrictive`, `rate hike`, `rate hikes`, `raise rates`, `raising rates`, `higher for longer`, `persistent inflation`, `elevated inflation`, `inflation pressures`, `overheating`, `vigilant`, `hawkish`
- Dovish: `ease`, `eased`, `easing`, `lower rates`, `cut rates`, `cutting rates`, `rate cut`, `rate cuts`, `rate reductions`, `reduce rates`, `accommodative`, `accommodation`, `softening`, `slowdown`, `weakening`, `downside risks`, `dovish`
- Uncertainty: `uncertain`, `uncertainty`, `uncertainties`, `risk`, `risks`, `depend`, `depends`, `depending`, `unclear`, `unknown`, `volatile`, `volatility`, `unpredictable`, `hard to know`, `difficult to say`
- Rate phrases (a claim's sentence must name one): `federal funds rate`, `funds rate`, `target range`, `policy rate`, `overnight rate`, `repo rate`
- Projection words: 24 words turn a claim into a projection (`features.PROJECTION_WORDS`); they are not listed here because several are forward-looking phrases that the report's own wording check would flag.
- Topic inflation: `inflation`, `inflationary`, `disinflation`, `price stability`, `price pressures`, `prices`, `cpi`, `pce`
- Topic employment: `employment`, `unemployment`, `labor market`, `job market`, `jobs`, `payrolls`, `wages`, `hiring`
- Topic interest_rates: `interest rate`, `interest rates`, `federal funds rate`, `funds rate`, `policy rate`, `overnight rate`, `repo rate`, `target range`, `rate cut`, `rate cuts`, `rate reductions`, `rate hike`, `rate hikes`, `rate increases`, `basis points`, `borrowing costs`, `mortgage rates`
- Topic balance_sheet: `balance sheet`, `quantitative tightening`, `quantitative easing`, `asset purchases`, `runoff`, `securities holdings`, `treasury securities`, `mortgage-backed securities`
- Topic growth: `economic growth`, `gdp`, `growth`, `recession`, `expansion`, `consumer spending`, `economic activity`
- Topic financial_stability: `financial stability`, `financial conditions`, `financial system`, `banking system`, `bank failures`, `liquidity`, `systemic`, `stress`

Speech probe records (not part of experiments D/E):

Five questions put once to the delivered model after the K-109 change (rehearsal run, questions written by the project team, not blind; four name an approved source, one asks for a speech that is not on the list). The rows are quoted from the recorded run; nothing was run for this report.

| Question | Scenario | Model speech calls | Harness speech calls | Committed speech items | Outcome |
| --- | --- | --- | --- | --- | --- |
| SP-01 | NEWS_CONTEXT | 1 allowed, 1 rejected | 0 allowed, 0 rejected | 5 | WATCH |
| SP-02 | NEWS_CONTEXT | 1 allowed, 1 rejected | 0 allowed, 0 rejected | 5 | WATCH |
| SP-03 | NEWS_CONTEXT | 1 allowed, 1 rejected | 0 allowed, 0 rejected | 5 | WATCH |
| SP-04 | NEWS_CONTEXT | 1 allowed, 1 rejected | 0 allowed, 0 rejected | 5 | WATCH |
| SP-05 | MACRO_CONTEXT | 0 allowed, 0 rejected | 0 allowed, 0 rejected | 0 | ANALYSIS_UNSAFE |


## 10. Interpretation and limits

- The regime tables describe 2020-2024 only; they are exploratory, set no rule and were not tested. With three regimes, three scenarios and three regime kinds many cells are small, and the note column flags them (n below 20 is a limited sample).
- Regimes overlap in time (a high-inflation band and a rising policy rate often coincide), so a difference between regimes cannot be assigned to one of them.
- Alignment: where the return is that of the day itself (Scenario 2, section 6) the policy-rate and CPI regimes are those of the previous bar, so a decision or a release on day t does not label day t; for Scenarios 1 and 3 the window starts after the close and the regime of the day itself is used (the policy-rate regime then includes a decision taken on that day, known before the window opens).
- KAP tables are 2025 onward counts, not a pre-registered test, and carry no return.
- Events overlap in time (many stocks share a day, and forward windows overlap), so the event counts overstate the independent information in each cell.
- Speech: five podcast episodes are a very small sample and are not press conferences.
- Speech limit: there is no tense guard on range claims, so a range quoted in the past tense can be read as a current claim.
- Speech limit: the topic of a claim is the nearest keyword in its sentence.
- Speech limit: the Turkish topic map used for questions is partial.
- The stance and uncertainty figures are lexicon counts, labelled heuristic; they are context for a reader and are never used as a number in an answer.
- The recorded evidence flow is that of the earlier evaluation runs, made before the speech layer existed; it says nothing yet about how often the speech facts reach an answer.

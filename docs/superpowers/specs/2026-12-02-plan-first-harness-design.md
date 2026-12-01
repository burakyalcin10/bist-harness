# Plan-first harness: sub-questions, composable tools, per-sub-question answers — design

CSE-481 Engineering Economics — Educational use only. Not investment advice.

## Intent

During the other groups' presentations the instructor asked live questions such as:
"PGSUS'ta alt Bollinger bandına dokunuş veya altında kapanış olaylarını iki rejime ayır …
her rejim için olay sayısını, 5 ve 10 gün sonraki ortalama ve medyan getiriyi, başarı
oranını ver. Aynı sinyal iki rejimde aynı şekilde mi çalışıyor? Rejimi hangi göstergeyle
tanımlarsın?" Eleven such questions were run through the harness on 1 Dec (traces
`AN-d0b9bf53c6e6` … `AN-f2b8403dbee9`, 16 runs). Compared with independent answers computed
from the raw snapshot (`handoff/independent_answers.py` and the 2 Dec analysis), **none of
the eleven was fully answered**: 3 partial, 7 wrong, 1 refused. The model read the questions
well; the system lost the answers.

Burak's own reading of the cause (2 Dec): *the system turns a question into a scenario label,
not into a research plan.* The code confirms it: the intent is `{scenario, ticker, start,
end}` and the label then decides the route, the offered tools, which calls are vetoed
(`_intent_problem`), which evidence the explanation model may see (`MINIMUM[scenario]`), and
which calls the harness adds (`top_up_calls`). The live questions have 2–8 sub-questions each,
several periods, several tickers, user-defined event definitions and horizons; one label
cannot carry them.

The live test of the presentation will ask questions of this style (new tickers, dates,
thresholds). The goal is that the system answers **every sub-question either with numbers a
Python tool computed or with an honest "cannot be computed with the available tools"**, in the
style of the instructor's principle "LLM yorumlar ve açıklar. Python araçları hesaplar.
Harness kontrol eder. Backtest doğrular."

## Root causes this design removes (2 Dec analysis)

| # | Cause | Where | Seen in |
|---|---|---|---|
| K1 | The explanation sees only the scenario's fixed minimum evidence; the validator forbids every other number | `evidence.MINIMUM`, `committed_set`, `validator._user_prompt`/`_number_problems` | TUPRS +76.36 % computed but hidden (Q7); the model's RSI_LOCAL_PEAK result hidden behind a harness weekday test (Q11) |
| K2 | No tool computes what is asked: RSI max/days over a threshold, event lists, compound events, max drawdown and peak date, rise from a low and its length, band width / squeeze, divergence, a user rule backtest, regime split, multi-ticker ranking, 20-day horizon | `tools/*` | 9 of 11 questions |
| K3 | One scenario, one ticker, one period | `harness/intent.py` `Intent` | 3-ticker ranking refused (Q6); two regimes (Q1); in-sample/out-of-sample (Q5); "Eylül 2025 ve Mart 2026" became the default last year (Q8) |
| K4 | The harness vetoes correct calls: dates must equal the intent's, event type/direction from regex | `machine._intent_problem`, `_event_problem`, `intent.reversal_grounding` | 20 `INTENT_MISMATCH` rejections; "aşağı yönlü" read as BULLISH/RSI_LOCAL_TROUGH (Q7) |
| K5 | The fixed route's evidence (A_TECHNICAL backtest, weekday test) fills the answer | `MINIMUM[...]` `_BACKTEST`, `top_up_calls` | 8 of 11 answers; Q5 presents A_TECHNICAL as the user's rule |
| K6 | The answer restates evidence lines; nothing checks that each sub-question was answered; substitutions are silent | `validator`, explanation prompt | 5-day stats given for a 20-day question (Q3, Q4, Q11) |

## Goals

1. A question is split into sub-questions **by the model** (a plan), and the run is driven by
   the plan, not only by the scenario label.
2. Python tools compute the building blocks of this question style, composable through
   typed parameters (periods, conditions, horizons, tickers).
3. The harness checks calls against the plan and real constraints only (schema, state,
   universe, data dates, future dates, test-period rule), never against a regex reading.
4. Every sub-question's evidence reaches the explanation model; the answer is organised by
   sub-question; each one is answered or honestly declared not computable.
5. The validator keeps checking precision (every number is in the evidence) and adds coverage
   (every sub-question addressed, citing its own evidence).

## Non-goals

- No retraining, no new adapter: `bist-r16-e2` and the adapter files stay byte-identical to
  the submission (`submission.json` SHA-256 values).
- No change to the outputs of existing tools (replay compares `result_id`s; the submitted
  traces must still replay `MATCH`).
- No new data sources; the snapshot stays `20261117-0722`.
- The scenario labels, the action space, the risk gate, the preregistered study route, the
  advice/prediction guards and the capability map stay.
- The LLM still writes no number of its own (rule 4 stays); differences, rankings and
  aggregates come from tools.

## Anti-goals (failure even if it "works")

- Any rule, branch, regex or template written for one of the eleven dev questions
  (the instructor calls question-pinned answers fake answers: 0 points). The eleven are a
  development set; a separate held-out set decides acceptance.
- A number in an answer that no tool output contains.
- A silent substitution (another horizon, another event definition, another period) — every
  substitution or definition difference is stated in the answer.
- Old analyses that no longer replay, or a legacy run whose prompts/tools change.

## Constraints

- Submission integrity (Burak, 2 Dec): the submitted commit is tagged `teslim-2026-11-30`
  (`65d11ba`) and stays runnable; all post-submission changes are listed in
  `docs/post-submission-changes.md` with commit ids; at the presentation Burak states that the
  model is unchanged and only the harness changed, and offers both versions.
- Changing `TOOL_SCHEMAS`, adding a plan prompt and changing the explanation prompt are
  approved by Burak (2 Dec) for this design; training data, `data/finetune/`, the intent
  prompt and the legacy state prompts do not change.
- The PDF's state machine (§23) and its order stay; mandatory quality and backtest states are
  never skipped where they run today; observed vs committed evidence (§25) stays.
- Local model only; no cloud AI; no remote address in any file; the preregistered test-period
  study is never re-run (K-064); a user-defined backtest over test-period dates is a
  descriptive backtest and is disclosed as such (existing note).
- Model first (K-163): a deterministic layer may normalise formats and reject what is
  objectively wrong, never override the model's reading.

## Approaches considered

**Computation layer** (Burak chose C, 2 Dec):

- **A — one dedicated tool per question type** (squeeze, divergence, regime comparison, …).
  Easy arguments for a 9B model, but the next question combines the blocks differently and the
  tool list grows (more wrong-tool choices, a graded metric).
- **B — one expression language** (`rsi<=30 and low<=bb_lower`). Most flexible; an untrained
  syntax for a 9B model, high error risk.
- **C — a few typed tools over a shared engine.** Conditions are structured lists
  (`{series, op, value | value_series}`), periods are lists, horizons are lists. Covers the
  combinations with a small surface; definitions come back as evidence. **Chosen.**

**Orchestration** (decided by the 2 Dec spike, `scratchpad/spike_plan.py`, real
`bist-r16-e2`, 11 dev questions, tools not executed):

- The plan step split all 11 questions correctly (2–8 sub-questions, 2.5–10 s per plan).
  Weak points: partial dates (`2024-01`), an anchored window ("Temmuz dibinden 10.09'a")
  split into two periods, an unreliable `kind`.
- **Whole-question tool turn** (all sub-questions at once): the model usually made one call
  and stopped (Q1 only regime a, Q2 one call).
- **Per-sub-question tool turn**: 6 of 11 fully correct calls with the new tools (squeeze,
  bearish divergence, the user rule with both conditions, next-open entry, 10-day hold and both
  samples, three-ticker ranking, drawdown/peak, the compound event with 10/20-day horizons),
  3 partly (right periods, old tool), 2 wrong (period-end RSI instead of a scan; a condition
  without its value).
- A second and third spike (same plans) compared, per sub-question: **(a) one turn offering
  every tool** (legacy + new) — worse than spike 1: with the legacy tools present the model
  falls back to its trained habit (`run_backtest A_TECHNICAL` for most sub-questions);
  **(c) one turn per state with that state's legacy + new tools** — the right new tool appears
  in its state, but every state also gets habitual legacy calls (`get_stock_history`,
  `calculate_indicators`, `run_backtest`), "NONE" was answered 2 times in 128 turns;
  **(c′) one turn per state with a curated planned tool list** (no `get_stock_history`,
  `calculate_indicators`, `run_backtest` offered to the model) — the best: Q1 `scan_events`
  `LOW <= BB_LOWER` in both regimes (equivalent to "touch or close below"), Q8 `RSI < 30 AND
  LOW <= BB_LOWER` in both months, Q10 the compound event, Q5 the user rule, Q2 rise from low and
  the three-way comparison, Q4 the March 2025 peak values, Q3/Q6/Q9 right; remaining noise =
  invalid `backtest_rule` calls with empty conditions for non-backtest sub-questions, and
  conditions without a value (Q11). 1.8 s per turn. **Chosen: (c′)**, with the RUN_BACKTEST
  turn limited to `BACKTEST` sub-questions.

## Design

### 1. The plan (new model turn, inside START)

After `parse_intent` (unchanged) and the guarded checks, a non-guarded analysis makes one
plan turn. Prompt (`harness/plan.py`, English like the other prompts; draft from the spike
with two additions: "a range 'from X to Y' is one period from X to Y" and "a question whether
or when a condition happened in a period (RSI above 80, band touches) is EVENTS"):

```json
{"subquestions": [{"id": "S1", "ask": "...", "kind": "RETURN|EXTREMES|LEVEL|EVENTS|BACKTEST|PATTERN|LABEL|JUDGEMENT",
                   "tickers": ["PGSUS"], "periods": [{"label": "a", "start": "2024-01-01", "end": "2025-03-31"}]}]}
```

The reply is requested with a JSON schema (`response_format`), temperature 0, seed 42, like
every model turn, and recorded as a model call in the trace.

**Normalisation (harness, format only, recorded):** `YYYY-MM` → first/last day of the month,
`YYYY` → year bounds, `DD.MM.YYYY` → ISO; an end after the data end is clipped (existing
defaulted-bound note); tickers via `normalize_ticker`; empty `tickers` → the intent's ticker;
empty `periods` → the intent's period. A sub-question whose ticker is outside the universe and
the index list, or whose period is unreadable or in the future, is kept and marked
`unanswerable` with the reason code; its answer is a harness sentence with the reason.

**Use of `kind`:** a hint only. `JUDGEMENT` sub-questions get no tool turn (they are answered
from the others' evidence); `BACKTEST` or `LABEL` anywhere ensures the candidate tail
(PREVIEW_STRATEGIES, RUN_BACKTEST) in the route unless the subject is an index (existing rule).
Nothing else depends on `kind`.

**Plan failure** (unparseable, empty, model error): one sub-question `S1` = the whole question
with the intent's ticker and period; the run continues on the planned path.

**Intent interplay:** the intent keeps deciding guarded paths, the scenario label and the
action space. When the intent has no ticker but the plan names valid tickers, the intent's
ticker becomes the plan's first ticker (`Intent.grounded["ticker"] = [model value, "plan"]`)
instead of `MISSING_TICKER`. Intent periods are not used to check calls on the planned path.

### 1b. Which runs take the planned path

Planned: the analysis scenarios with a stock, a sector or an index subject —
`TECHNICAL_REVERSAL`, `CALENDAR_PATTERN`, `PRICE_SUMMARY`, `BACKTEST`, `SECTOR_LAGGARD` with a
stock or a sector, `FUNDAMENTAL_REACTION` — and the intents that would end `MISSING_TICKER`
when the plan names valid tickers. Legacy (unchanged): the sector overview (a `SECTOR_LAGGARD`
intent with no stock and no sector keeps its overview route; its ticker is never filled from the
plan), the preregistered-study route, `NEWS_CONTEXT`, `MACRO_CONTEXT`, the informational run of
a refused advice question, and every guarded exit. An index subject is planned; its route has
no strategy backtest (existing rule), but when a sub-question is `BACKTEST` the RUN_BACKTEST
state runs offering only `backtest_rule` (a rule test needs no peer group).

The planned path always uses native tool calls. `--constrained-tools` (K-101, still Burak's
decision) applies to the legacy path only; its schema fixes the intent's single period and
ticker and cannot express a plan.

### 2. Route on the planned path

Scenario route ∪ {LOAD_MARKET_DATA, CALCULATE_TECHNICALS, RUN_PATTERN_AND_REVERSAL_ANALYSIS} in
the PDF order, tail as today (candidate tail for candidate scenarios or when §1 requires it,
context tail otherwise). All mandatory states run as today.

### 3. Tool states on the planned path

The model is offered a curated planned list per state (spike (c′)); the legacy tools that a
new tool supersedes are not offered to the model on this path, and the harness makes the
state's mandatory calls itself:

| State | Offered to the model (planned path) | Harness calls kept |
|---|---|---|
| LOAD_MARKET_DATA | `window_stats` | `get_stock_history` / `get_index_history` for the intent's subject and period (the data the quality check reads) and XU100 |
| CALCULATE_TECHNICALS | `indicator_values`, `find_support_resistance` | the scenario minimum's `calculate_indicators` (top-up, as today) |
| RUN_PATTERN_AND_REVERSAL_ANALYSIS | `scan_events`, `find_squeezes`, `find_divergences`, `detect_reversal_events`, `test_weekday_pattern` | the scenario minimum's top-up |
| RUN_BACKTEST | `backtest_rule` — only for `BACKTEST` sub-questions | the scenario's strategy backtest (`run_backtest`, the canonical variant) whenever the state runs, so the mandatory backtest step and the label keep their evidence |
| sector / fundamental / news states | unchanged legacy lists | unchanged |

For each non-`JUDGEMENT`, answerable sub-question (in RUN_BACKTEST only the `BACKTEST` ones),
one model turn per tool state of the route: system = the planned state
prompt (the legacy text with the line "Use exactly these values from the question's intent…"
replaced by "Call the tools of this state that compute the sub-question below; if none of them
does, answer with no call."), user = the question + the sub-question as JSON. Up to
`max_attempts` per sub-question; a rejection returns its message and is retried like today.
A reply without a call is accepted (recorded as `no_call`, not an error). A call identical to
one already executed (tool + normalised arguments) is not run again; it is linked to the
sub-question. Every executed call records the sub-question ids it serves.

The harness's own calls stay: `check_data_quality`, `build_evidence_bundle`, the canonical
fallback when **no** call at all was executed in a state whose scenario minimum needs it, and
`top_up_calls` for the scenario minimum (so labels and the gate keep working). Their evidence
follows §6: the scenario minimum's items are committed as label evidence, the rest observed.
A call still rejected after `max_attempts` ends that sub-question's turn in that state as
`no_call` (logged with the rejection, counted as a wrong tool call); it never blocks the run.

Cost: about 1.8 s per tool turn on the 5070; a 5-sub-question question ≈ 15 turns ≈ 30–40 s
plus retries. The number of tool-turned sub-questions is capped at 8 (the rest get the
not-computed sentence with reason `PLAN_TOO_LONG`). A tuning option kept open for the
implementation (decided on the dev set, never per question): letting the plan mark which
computations a sub-question needs, to skip states, if the per-state noise hurts the answers.

### 4. Call checks on the planned path

`check_call` keeps: schema validation (extended: a condition has exactly one of `value` /
`value_series`; each period has `start <= end`; `hold_days` 1–60; non-empty lists), the
state's permitted tools, `analysis_id`, the speech and sector-overview checks. It replaces
`_intent_problem` with `_plan_problem`:

- every ticker of the call is a plan ticker, the intent ticker, XU100, or a stock of the same
  sector as a plan ticker (sector peers for comparisons);
- every date is a real date, not after the data end / today, not before the data start;
- nothing about event type, direction or equality with the intent's dates.

The legacy path keeps `_intent_problem` unchanged.

### 5. New tools (Python computes; MCP server; `TOOL_SCHEMAS`)

Conditions (`scan_events`, `backtest_rule`) are `{series, op, value | value_series}` with
`series`/`value_series` in CLOSE, OPEN, HIGH, LOW, VOLUME_RATIO_20, RSI_14, BB_UPPER, BB_MIDDLE,
BB_LOWER, BB_PERCENT_B, BB_WIDTH, SMA_20, SMA_50, SMA_200, MACD, MACD_SIGNAL and `op` in `<`,
`<=`, `>`, `>=`, `CROSSES_ABOVE`, `CROSSES_BELOW` (a cross compares the previous day with the
day: below/at then above, or the mirror). Several conditions combine with `match` ALL/ANY.

All use the snapshot's adjusted daily prices and the existing indicator implementations
(RSI 14 Wilder, Bollinger 20/2, SMA, MACD) so values match `calculate_indicators`. Every output
carries a `definition` text with its parameters, and caps listed rows at 15 (totals always).
Index codes are accepted where a single price series suffices.

- **`window_stats(tickers[], periods[], measures[], compare_with[]?)`** — per ticker and
  period: first/last trading day and close, `return_pct`; `PEAK`/`TROUGH` (date, close);
  `MAX_DRAWDOWN` (pct, peak date, trough date); `RISE_FROM_LOW` (low date/close, the highest
  close after it in the period, pct, trading days); `FALL_FROM_HIGH` (mirror). With several
  tickers: ranking by return. With `compare_with` (or several tickers): the first ticker's
  return minus each other's (`excess_pp`).
- **`indicator_values(ticker, periods[], at, dates[]?, fields[])`** — values at `PERIOD_END`,
  `PERIOD_PEAK`, `PERIOD_TROUGH` or given dates (close, RSI, bands, %B, band width, volume /
  20-day average, SMA 20/50/200, MACD/signal), **plus always a period summary**: RSI max/min
  with dates; days RSI > 70, > 80, < 30, < 20 (with up to 15 dates each); days close above the
  upper / below the lower band; share of days close > SMA200 and SMA50 > SMA200 (a regime
  description); max volume ratio with date.
- **`scan_events(ticker, periods[], conditions[], match, forward_days[], success)`** —
  days on which the conditions hold (`ALL`/`ANY`), grouped into episodes (event days at most
  3 trading days apart). Per period: event-day count, episode count, the episodes (start, end,
  first-day close, RSI, %B, forward returns), and per horizon the mean/median forward return
  and success rate (`UP`: > 0, `DOWN`: < 0). **Statistics use each episode's first day**
  (independent events); the definition says so. Horizons 1, 3, 5, 10, 20, 60.
- **`backtest_rule(ticker, periods[], conditions[], match, entry, hold_days)`** — enter at
  the next open (or the signal close), exit at the close of the `hold_days`-th trading day
  after entry, no overlapping trades, 0.15 % cost per side (backtest engine `COST`). Per
  period: trades (signal, entry, exit, net return), count, win rate, compounded net return,
  average trade return, buy-and-hold return. Signals whose exit falls after the period end are
  not traded (stated).
- **`find_squeezes(ticker, start, end, width_percentile=15, breakout_within_days=40,
  forward_days=20)`** — band width = (upper − lower) / middle; squeeze episodes = days at or
  below the period's percentile; per episode: narrowest day and width, the first close outside
  the bands within the window (date, UP/DOWN), `fake` = a close back through the middle band
  within 5 days, the forward return from the breakout close.
- **`find_divergences(ticker, start, end, side, pivot_window=5, min_rsi_gap=3,
  price_tolerance_pct=1, max_gap_days=60, forward_days=20)`** — pivot highs (lows for
  BULLISH); a candidate = a pivot whose price is at least the previous pivot's within the
  tolerance while RSI is lower by at least the gap (mirror for BULLISH); per candidate both
  pivots (date, price, RSI) and the forward return; **plus every checked pivot with why it is
  or is not a candidate** (so "was the March 2025 peak a divergence?" is answerable).
- **`detect_reversal_events`**: `forward_days` also accepts 20 (outputs of existing calls are
  unchanged).

The new tools are offered only on the planned path; legacy runs, the fine-tune teacher and the
evaluation experiments keep today's tool lists.

### 6. Evidence on the planned path

- Templates (TR/EN) for every new field and row (`evidence.TEMPLATES`, `ROWS`), including the
  `definition`.
- Each item carries `subquestions: list[str]` from the calls it came from.
- **Committed** = every item of the calls linked to sub-questions, plus the scenario's
  `MINIMUM` items (they justify the action label, §25 of the PDF); **observed** = the rest. The
  validator's number/date checks run on the committed set (now including the sub-questions'
  evidence).
- The explanation prompt groups the committed items: one group per sub-question (items of its
  calls), then "label and control evidence" (the `MINIMUM` items not already in a group). The
  number of evidence lines is capped (default 80; rows beyond the cap are dropped with a harness
  note) so the prompt fits the model's context.
- **Order inside a group (noise control, spike (c′)):** the per-state turns make extra calls a
  sub-question does not need (e.g. `window_stats` and `indicator_values` for an `EVENTS`
  sub-question). They are not dropped — the model made them, and a judgement may use them — but
  a group lists first the items of the tools that serve its `kind` (RETURN/EXTREMES →
  `window_stats`; LEVEL → `indicator_values`, `find_support_resistance`; EVENTS → `scan_events`,
  `detect_reversal_events`, `test_weekday_pattern`; BACKTEST → `backtest_rule`; PATTERN →
  `find_squeezes`, `find_divergences`, `scan_events`; LABEL → `detect_reversal_events`,
  `scan_events`, `indicator_values`), then the rest. When the line cap bites, the rest's rows
  are dropped first, then the primary rows; a summary line of every call is always kept. The
  `kind` orders evidence; it never vetoes a call.

**Action label and risk gate:** they judge what they judge today — the scenario's minimum
evidence and the harness's own calls (`actions.py` reads only items flagged as minimum, not
every committed item; `gate.py`'s blocking checks run on those calls). A sub-question call with
no data, an error or a warning never blocks the analysis and never moves the label: it makes
that sub-question unanswerable (reason in the answer) and is listed among the gate's warnings.

### 7. Explanation and validation on the planned path

System prompt = the legacy rules 1–7 plus:

- "The user message lists sub-questions S1…Sn, each followed by its evidence. Answer every
  sub-question in order in its own paragraph that starts with its id, e.g. `S1:`."
- "If a sub-question's evidence does not answer it, its paragraph is exactly: `S2: Bu alt soru
  mevcut araçlarla hesaplanamıyor.`" (EN: "This sub-question cannot be computed with the
  available tools.")
- "A JUDGEMENT sub-question is answered by interpreting the evidence of the other
  sub-questions; cite it; add no number."
- "If a tool's definition differs from the question's wording (another event definition,
  another horizon), say so in that paragraph, citing the definition."
- "After the sub-questions, one sentence on the action label citing the label evidence."

Validator additions (planned path): every sub-question id appears once, in order; each
non-judgement paragraph cites at least one label of its own group or is the fixed sentence;
each judgement paragraph cites at least one label; the existing per-sentence number check
applies. One retry with the problems (as today), then the fallback answer = for each
sub-question its evidence sentences under its id (harness template, marked as fallback like
today). Harness sentences appended after validation as today (definitions are evidence, not
appended text; unanswerable sub-questions' reasons; test-period and defaulted-period notes).

### 8. Back-compatibility, versioning, disclosure

- A run argument `planned: bool` (default `True` for the live CLI/UI and the evaluation of
  this design; `False` for the fine-tune teacher, the recorded experiments and anything that
  must reproduce earlier runs). With `planned=False` every model request is identical to today
  — prompts and tool definitions, including `detect_reversal_events.forward_days` = [1, 3, 5,
  10] — so `TOOL_SCHEMAS` stays the legacy table and the planned path builds its tool list from
  it plus a planned overlay (the extra horizon, the new tools). Tests assert the requests, calls
  and answers of recorded legacy runs. The `HARNESS_VERSION` string names the code version and
  changes for both paths.
- `HARNESS_VERSION = "2026-12-02-plan-first"`; the plan is stored in the trace (START record
  and the exported trace's `plan` key); the trace page shows the sub-questions.
- E-01..E-06 replays stay `MATCH`; the full test suite stays green.
- Decision log K-164+; `docs/post-submission-changes.md`; `docs/ai_usage_log.md` entry;
  README "after submission" section.

### 9. Evaluation and acceptance

- **Dev set**: the 11 instructor questions with the independent reference answers.
- **Held-out set**: 12 new questions in the same style, written and committed **before** the
  implementation starts, with reference answers from an independent script that does not
  import the new tools (`scripts/heldout_reference.py`). Burak has no further instructor
  questions (2 Dec), so the questions are written by a model of another family (Antigravity,
  Gemini) that sees only the 11 instructor questions, the universe and the data range — not
  this design or its tools. It writes 24; questions not answerable from the price data
  (outside the universe or the data range) are removed; 12 are drawn at random with a fixed
  seed. Questions are never removed because the new tools cannot compute them (those score as
  honest or wrong). The system's answers to the held-out set are used only to measure, never
  to tune.
- Scoring per sub-question: correct (numbers match the reference within the stated
  definition), honest (declared not computable, or a disclosed definition difference), wrong.
  Numeric sub-questions are scored by a script against the reference (dates exact; percentages
  within 0.05 points; counts exact under the same definition); judgement sub-questions are
  scored by hand (Burak) on the same three levels.
- **Acceptance** (real `bist-r16-e2`, `--today 2026-11-28`): held-out ≥ 60 % of
  sub-questions **correct** and ≥ 80 % correct or honest, **0** numbers outside the evidence;
  dev ≥ 75 % correct and ≥ 90 % correct or honest; wrong
  tool call count per question reported against the 1 Dec baseline; median latency per
  question reported. No source file contains a dev or held-out question's text.

## Left to the builder

Template wording; caps; module layout (`harness/plan.py`, `tools/analytics.py` or similar);
the exact prompt wording within the rules above; test structure (TDD); how the UI shows the
sub-questions; the context length check for `bist-r16-e2`.

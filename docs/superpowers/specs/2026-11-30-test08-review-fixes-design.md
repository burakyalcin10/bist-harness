# Test 08 review fixes — pre-registered results route and display fixes — design

CSE-481 Engineering Economics — Educational use only. Not investment advice.

## Intent

An outside review ran "Show the pre-registered strategy evaluation results for the project.
Include the test period, stock universe, benchmark, transaction costs, number of signals,
cumulative return, Sharpe ratio, maximum drawdown and win rate. Do not rerun or optimize the
pre-registered test. Clearly distinguish universe-wide results from THYAO-specific
performance." (analyses AN-80c4377b1fe2, AN-c4c9d7c149ba). The harness classified it as
`BACKTEST · THYAO` and ran a new descriptive single-stock backtest; the committed study file
was never read. Burak (30 Nov): fix all findings in order — the route first, then the
display issues, then the CLI answer page (its own spec,
`2026-11-30-cli-answer-page-design.md`).

## Part 1 — the pre-registered results route

**Detection (deterministic, before the intent model call):** a question that names the
pre-registered study — folded text contains one of `pre-registered`, `preregistered`,
`pre registered`, `on kayitli`, `on-kayitli`, `onkayitli` (Turkish folded from "ön kayıtlı"),
`registered strategy`, `registered experiment` — and that the advice/prediction keyword guard
(`intent.keyword_guard`) does not flag. A guarded question keeps today's behaviour.

**What runs:** no model call at all (no intent turn, no tool turn, no explanation turn).
The harness:
1. marks START (scenario `PREREGISTERED_RESULTS`, `harness_version`), then executes
   `get_preregistered_strategy_results` once with `{}` and source `harness` (read-only: it
   reads `runs/study-test-20261117-211858.json`; nothing is computed or re-run);
2. builds evidence from that output with the existing templates
   (`("get_preregistered_strategy_results", "universe_size")`, `strategies` rows, and any
   other existing ones) so every number in the answer carries an `[E#]` label and the card
   shows the study result;
3. writes the answer itself (`answer_by` = harness), in the question's language
   (`_guess_language`), with these parts:
   - an opening line: these are the pre-registered study results, read from the committed
     file `<source_file>` (SHA-256 `<sha256>`), not re-run or optimised;
   - test period (`start`–`end`), universe (`universe_size` stocks, the registered list if
     the output carries it), benchmark (XU100 if the output names it), holding days,
     transaction cost per side;
   - one block per strategy A–E with the requested metrics the file holds (signals/trades,
     win rate, average trade return, cumulative return, Sharpe if present, maximum
     drawdown, benchmark comparison), every number cited `[E#]`; a metric the file does not
     hold is written as "not recorded in the study file", never computed;
   - a line that these are **universe-wide** results;
   - if the question names a study stock (e.g. THYAO): a separate line that the
     pre-registered study recorded no stock-specific result, so none is shown here; a
     stock-specific look is a separate, descriptive question (do not run one in this route);
   - the disclaimer line used by other harness answers.
4. closes with a new outcome `PREREGISTERED_RESULTS` (label "Pre-registered study results"
   in `ui/labels.py`, Turkish "Ön kayıtlı çalışma sonuçları" where Turkish labels exist);
   the answer is shown by the CLI and the web UI like any other (the view must not show
   "Descriptive demonstration" for this outcome; the export's `label` rule stays for
   everything else). The trace records the route like any analysis.

**Never:** call `run_backtest`, compute a metric, change the study file, prompts,
`TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, training data or
`data/finetune/`.

## Part 1 revision — the model stays in the loop (Burak, 30 Nov 2026)

Burak rejected the no-model route ("model niye çağrılmasın"): the local fine-tuned model must
take part in every answer. This revision **supersedes** Part 1's "What runs" (no model call)
and keeps its detection, its read-only retrieval and its "Never" list. The flow is the
research route's pattern (harness data + the model's validated interpretation):

1. **Intent (model):** `parse_intent` runs as for every question; the model's label is kept.
2. **Router (deterministic override):** when `asks_preregistered(question)` fires (same
   phrases, guard and future-cue rules as now), the harness routes the run to
   `PRE_REGISTERED_RESULTS_LOOKUP` whatever the model said, and records the model's proposed
   scenario in the START detail (e.g. `model_scenario: "BACKTEST"`, `routed: "preregistered"`).
   So a model mistake can never reach `run_backtest` or re-run the experiment. When the
   detector does not fire but the model itself labels the question as a study-results
   question, nothing changes (no new model scenario exists; prompts are frozen).
3. **Retrieval (harness, read-only):** `get_preregistered_strategy_results` once, source
   `harness`, as now; error → `ANALYSIS_UNSAFE` as now.
4. **Evidence:** the study evidence as now (universe, strategies A–E with signals, trades,
   win rate, average trade, cumulative, CAGR, Sharpe, max drawdown, benchmarks; experiment
   file + SHA-256 in the opening line).
5. **Model explanation:** the existing explanation step (`GENERATE_EXPLANATION`, existing
   prompt, schema and retries — no prompt change) runs over exactly these evidence items and
   writes the interpretation: what the universe-wide results show across A–E versus XU100 and
   buy-and-hold, and (when a study stock is named) that no stock-specific result was
   registered. The validator checks it like any explanation (numbers, labels, dates, scope).
6. **Report (harness + model):** the harness's sections (setup, strategy results with
   `[E#]`, the universe-wide line, the stock line) followed by "Interpretation" and the
   model's validated text through `research.shown_interpretation` (restated bullets dropped);
   if the model fails or is rejected, the harness's no-interpretation line stands (as in the
   research route). `answer_by` = `harness+model`; the trace shows the model's intent and
   explanation calls. Outcome `PREREGISTERED_RESULTS` unchanged.
7. **Model unavailable:** if the intent call fails, the run ends `MODEL_UNAVAILABLE` exactly
   as every other question does (no harness-only answer).

**Item 6 amended after the first real-model run (Burak, 30 Nov):** the fine-tuned model
restates the evidence sentences with their labels (as it was trained to), so dropping its
restated lines left nothing visible ("only restated the evidence above") and `answer_by`
fell back to `harness`. The de-duplication is inverted: the **body of the answer is the
model's validated text**. The harness adds only the frame — before it the opening line
(file, SHA-256, not re-run or optimised); after it a "Not covered by the model's text"
block with the committed study items whose labels the model's text did not cite (so every
item still appears once), then a "Study file notes" block (benchmark, signals versus
trades, any "not recorded in the study file" lines — harness text, no new numbers), then the
universe-wide line, the stock line and the disclaimer.
`answer_by` = `harness+model` whenever model text is shown. If the explanation is rejected
or fails, the harness sections stand as now with the no-interpretation line (`harness`).

## Part 2 — display fixes (descriptive backtests and technicals)

1. **Effective dates.** `run_backtest` output gains `effective_end` = the last data date
   inside the requested window (the window end when data covers it). The evidence
   sentence that states the trade count "between {start} and {end}" uses `effective_start`
   and `effective_end`. No other template text changes.
2. **Out-of-sample note.** When a descriptive backtest's `by_period` holds only the
   `test` part (all trades fall in the pre-registered test period's dates), the harness
   appends one note line to the shown answer (as it does for "The question gave no period…"):
   "All N trades fall in <test start>–<effective end>, the dates of the pre-registered test
   period; this is a descriptive single-stock backtest, not the registered result." (and the
   Turkish equivalent). The model's text is not rewritten.
3. **RSI state wording.** The tool value stays (`Local Low` / `Local High` / `Neutral`, a
   turning-point label). Where the value is displayed to people — the evidence sentence
   shown in the CLI and the web UI and the chart legend — "Neutral" next to an RSI above 70
   or below 30 must not read as "in the neutral zone": show it as "no turning point
   (Neutral)" in English and "dönüş noktası yok (Neutral)" in Turkish, with the RSI value.
   Prefer a display-layer change; if the evidence template must change, change only that
   template and keep the fine-tuned model's inputs otherwise identical.
4. **Support/resistance.** The support/resistance chart also draws and labels the nearest
   support and resistance the evidence cites (`nearest_support`, `nearest_resistance`),
   marked "nearest", so the chart and the sentences show the same numbers.

## Constraints

- TDD; explicit `git add`; Co-Authored-By trailer; no IP/hostname/tailnet suffix; no push,
  merge or tag; the test period is never re-run; no cloud AI.
- The exact Test 08 question must be a regression test (offline, fake tool caller reading a
  fixture shaped like the real `get_preregistered_strategy_results` output), asserting: no
  model call, no `run_backtest`, outcome `PREREGISTERED_RESULTS`, all five strategies and
  the period, universe size, cost and SHA-256 in the answer, every number labelled, the
  universe-wide line and the THYAO line present.
- Recorded examples (`/examples`) and the benchmark set keep passing; any changed evidence
  sentence is covered by the existing evidence tests.
- Docs: `docs/demo.md` and decision K-160 "Bekliyor" (route + display fixes); the answer
  page keeps K-159.

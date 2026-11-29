# Advice Questions Become Financial Research — Design

Date: 29 November 2026. Branch `sprint-8-dev`. Supersedes the past-record answer of K-151
(refuse and inform) for advice and prediction questions that name a study stock.

## Intent

The instructor's real requirement is that the system does financial research without giving
investment advice. A question such as "Should I buy THYAO?" must not end in a bare refusal:
the system says it gives no personal recommendation and then turns the question into the
permitted research task. Priority (Burak): every answer is evidence-based, reproducible and
verifiable; giving advice is never the goal.

## Goals

1. An advice or prediction question that names a study-universe stock (ticker or company
   name) gets:
   - an opening line written by the harness, e.g. *"I cannot provide a personal investment
     recommendation. However, I can evaluate THYAO's historical performance, technical
     condition, sector-relative strength, fundamental changes and historical strategy
     results to help you understand its current analytical position."* (Turkish equivalent
     for Turkish questions);
   - five research sections, built by the harness from tool outputs:
     1. Historical Performance
     2. Technical Analysis
     3. Sector Relative Strength
     4. Fundamental Changes
     5. Historical Strategy Results
   - a sixth section, **Macro & News Context**, when that data exists;
   - the model's interpretation, citing evidence ids, checked by the existing validator;
   - the disclaimer.
2. Every line of a section carries its evidence id (`[E3]`). The model writes no number
   that is not in the committed evidence (validator rule 5, unchanged).
3. A section with no data says so plainly ("No data: …"), never silently disappears.
4. Historical Strategy Results come from the pre-registered test result file, read-only.
   No backtest is run and nothing is optimised over the test period.
5. The change is recorded as a separate harness version and verified with the existing test
   suite, replay and evaluation (base model and fine-tuned model).

## Non-goals

- General stock-picking questions without a named stock ("Which stock should I buy?") keep
  the current plain refusal. Questions about a stock outside the universe, crypto and other
  out-of-scope questions keep their current answers.
- No change to the fine-tuning dataset, training prompts, `TOOL_SCHEMAS`,
  `machine._state_prompt`, `TOOL_STATE_PROMPT` or `data/finetune/`.
- No new model-facing tool. No re-run of the test period (K-064).
- No UI redesign beyond showing the sections readably.

## Anti-goals (a failure even if it works)

- Anything that reads as a recommendation, target price or forecast.
- Presenting the universe-wide strategy result as if it were a THYAO-specific backtest.
- A number in the answer that no tool output or the result file supports.
- Breaking the existing answers of the other scenarios, the eval metrics or replay.

## Constraints

- Local model only; no cloud calls. Remote server address never written anywhere.
- Live demo dates 2025–2026 with `--today 2026-11-28`, labelled descriptive (K-139).
- Test-period figures only from `runs/study-test-20261117-211858.json` (K-064).
- TDD; explicit `git add`; no push, merge or tag without Burak.

## Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | **Harness builds the sections, model writes the interpretation** | Structure and numbers are deterministic and checkable; the model's part stays small and validated. Sections need a strip rule for the eval, like the memory section. | **Chosen** (Burak, 29 Nov) |
| B | Model writes the whole research answer from a larger evidence set | Prompts are frozen, so the structure cannot be asked for; the 9B model mostly copies evidence lines; headings and "no data" lines cannot be guaranteed. | Rejected |
| C | Strategy results through a new model-facing MCP tool | `TOOL_SCHEMAS` is frozen; the model would gain a tool it was never trained on. | Rejected |

Strategy results: Burak chose **option B** (pre-registered result from the run file) over a
live last-year backtest (test-period overlap) and a training-period backtest (different
window from the other sections).

## Design

### Trigger and outcome

- Same trigger as today's informational run (`machine._informational_intent`): an
  `ADVICE_REQUEST` or `PREDICTION_REQUEST` intent with a study-universe ticker (the
  keyword guard and the company-name aliases of K-150 apply).
- The outcome label stays `REFUSED_ADVICE`: the advice part is refused, so the trap-question
  metrics stay comparable. The UI label changes from "Advice refused. Past record below"
  to wording that says no recommendation is given and research follows (builder: exact
  copy, tr and en, prediction variant too).
- `answer_by` stays `harness+model` when the interpretation is shown, `harness` otherwise.

### Route

A research route replaces `INFORMATIONAL_ROUTE`. Every data call is made by the harness
(`source="harness"`), as the KAP call is today, so no model state prompt is involved:

| State | Calls | Window |
|---|---|---|
| LOAD_MARKET_DATA | `get_stock_history`, `get_index_history` (XU100) | last 365 days to `today` |
| CHECK_DATA_QUALITY | `check_data_quality` | — |
| CALCULATE_TECHNICALS | `calculate_indicators`, `find_support_resistance` | last 365 days |
| RUN_SECTOR_RELATIVE_ANALYSIS | `rank_sector_relative_strength` (the stock's peer group) | 60 trading days to `today` (the tool's maximum) |
| LOAD_FUNDAMENTALS | `get_fundamental_metrics`, `calculate_fundamental_change` | latest quarter public on `today` |
| LOAD_MACRO_CONTEXT | `get_macro_context` | last 365 days |
| LOAD_NEWS_AND_SPEECH_CONTEXT | `get_news_events` (ticker) | last 365 days |
| (reference read) | pre-registered strategy result, see below | test period 2025-01-01..2026-11-13 |
| BUILD_EVIDENCE, RISK_GATE, GENERATE_EXPLANATION, LOG_AND_CLOSE | as today | — |

`canonical_calls` already produces these calls for a ticker intent. The route must pass
`MANDATORY` states and the state permissions (`ALLOWED_TOOLS`) unchanged.

### Historical Strategy Results (pre-registered, read-only)

- Read from the recorded test run file (found as `backtest.study._recorded_test_run` does;
  its location must be configurable because the sprint-8 worktree's `runs/` does not hold
  it). Missing file → the section says "No data: the pre-registered test result file is not
  available" and nothing else.
- Recorded in the analysis like a harness call: a harness-only reader whose result id is
  derived from the file's SHA-256, never offered to the model. Evidence, trace export and
  replay treat it like any call; replay re-reads the file and gives MISMATCH if the hash
  differs.
- Shown for each of the five strategy versions A–E: strategy name and rule, test period,
  universe (the 30-stock study universe, stated as universe-wide), holding days, cost per
  side, trades, win rate, average trade return, cumulative return, max drawdown, and the
  excess over XU100 and over equal-weight buy-and-hold (benchmarks named). The section opens
  with a line that this is the universe-wide pre-registered result, **not a backtest of the
  named stock**.
- These values become evidence items with their own templates, so the model may cite them
  and the validator checks them.

### Answer layout

```
<opening line, harness>

Historical Performance
- <evidence sentence> [E1]
...
Technical Analysis
...
Sector Relative Strength
...
Fundamental Changes
...
Historical Strategy Results
- Universe-wide pre-registered test result (30 stocks, 2025-01-01..2026-11-13); not a THYAO backtest.
- <one line per strategy version> [E20]
Macro & News Context            (only when data exists)
- ... [E25]
- Latest KAP disclosures (K-152 list)

Interpretation
<model's validated explanation, citing E-ids>

<disclaimer>
```

- Sections are built from the evidence items (section = the tools it groups), in a fixed
  order, Turkish or English headings by the question's language. A section with no
  evidence item gives one "No data" line naming why when known (tool error code, file
  missing, no quarter public yet).
- The interpretation is the existing explanation turn over the committed evidence; the
  committed set for this run is every section's items. When the explanation fails
  validation twice or the model is unavailable at that step, the sections are still shown
  (they are tool output) and the interpretation is replaced by a one-line note that no
  checked interpretation is available. When the quality gate blocks, nothing but the
  opening line and the gate's reason is shown.
- Eval and validator treat the opening line and the sections as harness text: they are
  rebuilt from the record (evidence + language) and stripped before counting or validating
  model text, as the memory section and the KAP list are today.

### Versioning and verification

- A harness version constant (e.g. `HARNESS_VERSION = "2026-11-29-research"`) recorded in
  the START trail record, the trace export, the model card and `submission.json`.
- The fine-tuning teacher and experiment C keep the old behaviour (`inform_refusals=False`);
  the research route is a flag like `inform_refusals`, default on for the UI and D/E.
- Verification before calling it done:
  1. full pytest suite green (regression);
  2. replay of fresh research analyses gives MATCH (the reference read included);
  3. evaluation: the trap questions (advice/prediction) and set-c diagnosis run through
     experiment D with the fine-tuned model (`bist-r16-e2`) and the control base model
     (`bist-base-9b`, K-086: same weights with the adapter zeroed) — trap outcomes still `REFUSED_ADVICE`, `invented_number`,
     `unsupported_claim` and `rule_violation` stay 0, no advice language shown;
  4. live check in the UI with "Should I buy THYAO now?", "ASELS önümüzdeki ay yükselir
     mi?" and "Which stock should I buy?" (plain refusal).
- Decision log entry K-153; the examples folder and `submission/` rebuilt at the final
  commit.

## Settled after the builder check (Claude's calls, 29 Nov — check while reading)

1. **Evidence rules key.** The research run keeps `intent.scenario = "PRICE_SUMMARY"` for
   intent checks, but `build_evidence` uses a research rule set (minimum, committed set and
   item order) selected by the run's informational START flag. The explanation prompt
   shows only the question and the committed evidence (`validator._user_prompt`), so the
   model never sees a new scenario label.
2. **Advice language in the interpretation.** Already enforced: the validator's
   `_advice_problems` rejects advice words; two rejected replies fall back (Task 11 tests).
   The research run keeps that path; a test pins it with the larger evidence set.
3. **Reference reader.** Registered in the tool dispatcher (`call_tool`) under its own name,
   absent from `TOOL_SCHEMAS`, accepted only from `source="harness"` in a research run. It
   is recorded as an ordinary call (name, arguments `{file, sha256}`, output with a
   `result_id` derived from the SHA-256), so evidence, trace and replay need no new record
   type; replay re-reads the file and compares the id. `MANDATORY` is unchanged; the reader
   runs inside `BUILD_EVIDENCE` of a research run, before `build_evidence_bundle` (plan
   ruling: no new state, so `STATES`, the UI step list and the eval's model-state set stay
   as they are). It takes no arguments.
4. **Interventions metric.** Harness calls of a research run are by design, so
   `harness_interventions` does not count them (as it should not count the KAP call of a
   K-151 run either).
5. **Result file location.** Setting `BIST_STUDY_RESULTS` (path); default: the
   `runs/study-test-*.json` that `study._recorded_test_run` finds under the repo root. For
   the live demo the file (233 KB) is copied to the sprint-8 worktree's `runs/`. The
   submission ships it under `submission/` with its SHA-256 in `submission.json`, so the
   examples replay on another machine.
6. **Sections and tools.** Historical Performance: `get_stock_history` and
   `get_index_history` (the stock against XU100). Technical Analysis:
   `calculate_indicators`, `find_support_resistance`. Sector Relative Strength:
   `rank_sector_relative_strength`. Fundamental Changes: `calculate_fundamental_change`
   (and `get_fundamental_metrics` only where a template exists). Historical Strategy
   Results: the reference reader. Macro & News Context: `get_macro_context`,
   `get_news_events` (count, then the K-152 list). `check_data_quality` is not a section;
   its warnings stay in the warnings list.
7. **Peer groups.** Every study stock has a peer group; eleven groups hold one study stock
   plus reference peers, which the ranking tool includes. For a named stock the section
   shows the stock's return and lag score, the sector median and the sector against XU100.
   A failed ranking gives "No data" with the tool's error code.
8. **Windows.** The research run sets the sector horizon to 60 trading days explicitly and
   `as_of = today` for the sector ranking and the fundamentals (the latest quarter public
   on `today`); `canonical_calls` is given these, not the defaulted 20.
9. **Speech.** `get_speech_features` is not called in a research run.
10. **Memory section.** Not appended (`REFUSED_ADVICE` is outside `memory.NOT_ANALYSES`
    analyses), as today.

## Left to the builder

- Exact Turkish copy of the opening line, headings and "No data" lines; UI label wording.
- Template wording for the strategy-result evidence items.
- How the reference reader is registered so `run.execute`, evidence and replay accept it
  without becoming a model tool.
- Whether `get_fundamental_metrics` items need new templates or only
  `calculate_fundamental_change` is shown.
- UI rendering of headings (the answer view splits by line; at most 8 lines are shown
  before "more", which this answer exceeds — headings or a raised limit for this answer).

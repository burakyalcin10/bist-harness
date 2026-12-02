# Plan-first harness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Answer multi-part live questions sub-question by sub-question: a model-written plan, composable typed Python tools, per-sub-question evidence and answer paragraphs, a coverage check — behind `planned=True`, with the legacy path byte-identical.

**Architecture:** A new plan turn after the intent; on the planned path each tool state gives every answerable sub-question one model turn over a curated tool list (`PLANNED_STATE_TOOLS`), calls are checked by `_plan_problem` instead of `_intent_problem`, executed calls are linked to sub-questions in the state's trail record, the explanation sees one evidence group per sub-question and must answer each `S<n>:` paragraph. The new tools share one engine (`tools/analytics.py`) over the snapshot with the existing indicator implementations.

**Tech Stack:** Python 3.12, pandas, numpy, pytest, uv; Ollama (`bist-r16-e2`) via `OllamaClient`.

**Spec:** `docs/superpowers/specs/2026-12-02-plan-first-harness-design.md`

## Global Constraints

- `planned` defaults to `False` in `run_analysis`; `demo.py` (live CLI/UI) passes `planned=True`. Every existing test stays green unchanged; E-01..E-06 replays stay `MATCH`.
- `TOOL_SCHEMAS` is not edited. New tool schemas live in `PLANNED_SCHEMAS`; `detect_reversal_events.forward_days` gains 20 only in the planned overlay.
- No change to outputs of existing tools for existing arguments (`result_id`s).
- No dev or held-out question text in any source file; no rule written for one question.
- No remote address, IP or device name in any file. Local model only.
- `HARNESS_VERSION = "2026-12-02-plan-first"`.
- Sub-question cap 8; evidence line cap 80; `hold_days` 1–60; horizons {1, 3, 5, 10, 20, 60}; cost 0.15 % per side (`backtest.engine.COST`).
- Fixed unanswerable sentence: TR `Bu alt soru mevcut araçlarla hesaplanamıyor.` EN `This sub-question cannot be computed with the available tools.`

## Review Focus

- A plan period with a partial date (`2024-01`, `2025`, `01.03.2025`) → normalised to ISO bounds, never rejected (Task 4 test `test_normalise_partial_dates`).
- A sub-question on a ticker outside the universe → kept, marked unanswerable with reason, paragraph = harness sentence (Task 4 `test_outside_universe_unanswerable`, Task 7 `test_unanswerable_paragraph_is_harness_text`).
- A condition with neither `value` nor `value_series`, an empty `conditions` list, `hold_days` 0 → `INVALID_CALL`, retried (Task 2 `test_semantic_checks`).
- A period with fewer rows than an indicator needs (RSI on 5 days) → tool reports `null` values and a `definition`, never raises (Task 1 `test_short_period_no_crash`).
- Explanation that skips a sub-question or cites another group's label → rejected once, then the grouped fallback (Task 7 `test_coverage_problems`).

---

### Task 1: Analytics engine

**Files:** Create `src/bist_harness/tools/analytics.py`; Test `tests/tools/test_analytics.py`

**Interfaces — Produces:**
- `SERIES: tuple[str, ...]` = CLOSE, OPEN, HIGH, LOW, VOLUME_RATIO_20, RSI_14, BB_UPPER, BB_MIDDLE, BB_LOWER, BB_PERCENT_B, BB_WIDTH, SMA_20, SMA_50, SMA_200, MACD, MACD_SIGNAL
- `OPS = ("<", "<=", ">", ">=", "CROSSES_ABOVE", "CROSSES_BELOW")`; `HORIZONS = (1, 3, 5, 10, 20, 60)`
- `series_frame(history: pd.DataFrame) -> pd.DataFrame` (columns = SERIES, computed on the whole loaded history with `tools.indicators` functions)
- `condition_mask(frame, conditions: list[dict], match: str) -> pd.Series[bool]`
- `window_stats(frames: dict[str, pd.DataFrame], periods, measures, compare_with) -> dict`
- `indicator_values(frame, periods, at, dates, fields) -> dict` (always `summary` per period)
- `scan_events(frame, periods, conditions, match, forward_days, success) -> dict` (episodes: event days ≤ 3 trading days apart; stats on first day)
- `backtest_rule(frame, periods, conditions, match, entry, hold_days) -> dict`
- `find_squeezes(frame, start, end, width_percentile=15, breakout_within_days=40, forward_days=20) -> dict`
- `find_divergences(frame, start, end, side, pivot_window=5, min_rsi_gap=3, price_tolerance_pct=1, max_gap_days=60, forward_days=20) -> dict` (every checked pivot with `reason`)
- Every result has `definition: str`; lists capped at 15 rows with totals kept; numbers rounded to 2 decimals.

- [ ] Step 1: tests on synthetic OHLCV (known RSI extremes, a planted squeeze, a planted divergence, a rule with 2 trades) + `test_short_period_no_crash`; a cross-check that `series_frame` RSI/bands equal `add_rsi`/`add_bollinger_bands`.
- [ ] Step 2: run → FAIL. Step 3: implement. Step 4: run → PASS.
- [ ] Step 5: dev cross-check script (not a test): engine results equal the independent 2 Dec answers (`my_answers.out`) for Q6, Q9, Q11, Q10, Q5, Q3.
- [ ] Step 6: commit.

### Task 2: Planned schemas and call validation

**Files:** Create `src/bist_harness/tools/planned_schemas.py`; Modify `src/bist_harness/tools/schemas.py` (`to_ollama_tools`, `validate_tool_call` gain `planned: bool = False`; object items validated); Test `tests/tools/test_planned_schemas.py`

**Interfaces — Produces:** `PLANNED_SCHEMAS: dict` (six new tools + `detect_reversal_events` overlay with forward_days [1,3,5,10,20]); `schema_table(planned: bool) -> dict`; `validate_tool_call(name, arguments, *, planned=False)`; `to_ollama_tools(names, *, planned=False)`; `PLANNED_TOOLS: tuple[str, ...]`.

- [ ] Tests: legacy `to_ollama_tools()` output unchanged (snapshot equality with `TOOL_SCHEMAS`); `test_semantic_checks` (empty conditions, no value, both value and value_series, hold_days 0/61, start > end, empty periods); object items with unexpected keys rejected; legacy `forward_days=20` still rejected with `planned=False`.
- [ ] Implement, run, commit.

### Task 3: MCP server tools

**Files:** Modify `src/bist_harness/mcp_server/server.py` (`_tool` validates with the planned table; six `@_tool` functions; `FORWARD_DAYS` + 20; `_tool_tickers` reads `tickers`, `compare_with`); Test `tests/mcp_server/test_planned_tools.py`

**Interfaces — Consumes:** Task 1 functions, Task 2 schemas. **Produces:** `server.window_stats(tickers, periods, measures, compare_with=None)`, `server.indicator_values(ticker, periods, at, fields, dates=None)`, `server.scan_events(ticker, periods, conditions, match, forward_days, success="UP")`, `server.backtest_rule(ticker, periods, conditions, match, entry, hold_days)`, `server.find_squeezes(ticker, start, end, ...)`, `server.find_divergences(ticker, start, end, side, ...)`; each output has `result_id`, `snapshot_id`, the `definition`, coverage metadata; index codes accepted.

- [ ] Tests: each tool on the active snapshot returns no error and a `result_id`; same input twice → same `result_id`; unknown ticker → `UNKNOWN_TICKER`; existing `detect_reversal_events(..., forward_days=5)` output unchanged (`result_id` equal to a recorded one).
- [ ] Implement, run, commit.

### Task 4: The plan turn

**Files:** Create `src/bist_harness/harness/plan.py`; Test `tests/harness/test_plan.py`

**Interfaces — Produces:** `KINDS`; `PLAN_PROMPT`; `PLAN_SCHEMA`; `@dataclass(frozen=True) SubQuestion(id, ask, kind, tickers: tuple, periods: tuple[dict, ...], unanswerable: str | None)`; `@dataclass(frozen=True) Plan(subquestions: tuple[SubQuestion, ...], failed: bool, raw: str, notes: tuple[str, ...])`; `make_plan(question, client, intent, *, today) -> Plan`; `normalise_period(p, *, data_end, today) -> dict | str` (dict or reason); `plan_tickers(plan) -> set[str]`.

- [ ] Tests (fake client): `test_normalise_partial_dates`, `test_outside_universe_unanswerable`, plan failure → single S1 with intent ticker and period, empty tickers → intent ticker, cap 8 → extra marked `PLAN_TOO_LONG`, a future period → `FUTURE_DATE`.
- [ ] Implement, run, commit.

### Task 5: Planned tool states in the machine

**Files:** Modify `src/bist_harness/harness/machine.py`, `src/bist_harness/harness/routes.py`; Test `tests/harness/test_planned_machine.py`

**Interfaces — Produces:** `run_analysis(..., planned: bool = False)`; `PLANNED_STATE_TOOLS: dict[str, tuple[str, ...]]`; `planned_route(intent, plan) -> tuple[str, ...]`; `_plan_problem(arguments, plan, intent, analysis_id) -> str | None`; `check_planned_call(state, name, arguments, plan, intent, *, analysis_id) -> tuple[str, str] | None`; `_planned_state(run, client, call_tool, state, intent, plan, question, max_attempts)`; trail detail `subquestion_calls: {"S1": [seq, ...]}` and `no_call: [ids]`; START detail `plan` (asdict) and `planned: True`.

- [ ] Tests (fake client + fake call_tool): the START record carries the plan; a plan with two periods yields a call with both, accepted (no `INTENT_MISMATCH`); JUDGEMENT gets no turn; RUN_BACKTEST turn only for BACKTEST sub-questions and the canonical `run_backtest` is still made by the harness; a duplicate call is executed once and linked to both sub-questions; a reply with no call is `no_call`, not a rejection; planned=False requests identical to a recorded legacy run (existing tests).
- [ ] Implement, run the full suite, commit.

### Task 6: Evidence of the planned tools and grouping

**Files:** Create `src/bist_harness/harness/planned_evidence.py`; Modify `src/bist_harness/harness/evidence.py` (`_items_of_call` delegates planned tools); Test `tests/harness/test_planned_evidence.py`

**Interfaces — Produces:** `planned_items(call, language) -> list[tuple[field, value, sentence]]`; `planned_evidence(analysis, plan, *, language) -> tuple[list[Evidence], dict[str, list[str]]]` (evidence with committed = minimum ∪ sub-question items; groups `{sub_id: [labels]}` primary-kind items first; `"LABEL"` group of remaining minimum items); `label_evidence(analysis, *, language) -> list[Evidence]` (legacy committed rule over calls on the intent's ticker only); `KIND_TOOLS`.

- [ ] Tests: every new tool output yields TR and EN sentences whose numbers appear in the output; the `definition` is an item; line cap 80 drops secondary rows first; legacy `build_evidence` unchanged for a legacy analysis.
- [ ] Implement, run, commit.

### Task 7: Planned explanation and coverage validation

**Files:** Create `src/bist_harness/harness/planned_explain.py`; Test `tests/harness/test_planned_explain.py`

**Interfaces — Produces:** `planned_explanation(analysis, client, evidence, groups, plan, gate, label_ev) -> validator.Explanation`; `coverage_problems(text, plan, groups) -> list[str]`; `grouped_fallback(...) -> str`.

- [ ] Tests: `test_coverage_problems` (missing S2, out of order, a non-judgement paragraph citing no own label, a judgement paragraph citing nothing); `test_unanswerable_paragraph_is_harness_text`; number check still applies; fallback lists each sub-question's sentences under its id.
- [ ] Implement, run, commit.

### Task 8: Wiring, version, live entry points

**Files:** Modify `machine.py` (`HARNESS_VERSION`, BUILD_EVIDENCE/RISK_GATE/GENERATE_EXPLANATION on the planned path), `src/bist_harness/demo.py` (`planned=True`), trace export (`plan` key); Test: existing suite + `tests/harness/test_planned_end_to_end.py` (fake model, real tools).

- [ ] Full suite green; E-01..E-06 replay `MATCH`; commit.

### Task 9: Held-out set, reference, evaluation

**Files:** Create `eval/plan_first/heldout.md` (12 questions drawn by seed from the Antigravity set), `scripts/heldout_reference.py` (pandas only; does not import `tools.analytics`), `scripts/plan_first_eval.py` (runs dev + held-out through `run_analysis(planned=True)` with the real model, writes traces and a score sheet).

- [ ] Commit the held-out set and reference answers before running the system on it.
- [ ] Baseline (planned=False) and planned runs; score; report.

### Task 10: Disclosure docs

**Files:** `docs/post-submission-changes.md`, `docs/decision-log.md` (K-164+), `docs/ai_usage_log.md`, `README.md` section.

- [ ] Write, commit.

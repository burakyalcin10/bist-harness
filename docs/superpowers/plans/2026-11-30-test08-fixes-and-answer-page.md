# Test 08 Fixes and CLI Answer Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Route "show the pre-registered results" questions to the committed study file (read-only, harness-written answer), fix four display issues the Test 08 review found, then give the CLI a self-contained answer page whose `[E#]` badges are clickable like the web UI.

**Architecture:** A deterministic pre-registered detector runs before the intent model call and, when it fires, the harness reads `get_preregistered_strategy_results` once, builds evidence with the existing templates and writes the answer itself under a new outcome. Display fixes stay in tool output additions, harness notes, display wording and the chart builder. The answer page reuses `cli/page.py`'s inlining (fonts, charts.js, CSP) and the view the CLI already builds; the terminal links into it with OSC 8 links and per-card redirect files.

**Tech Stack:** Python 3.12, sqlite3, Rich, vanilla JS/CSS inlined into HTML, pytest, ruff.

**Specs:** `docs/superpowers/specs/2026-11-30-test08-review-fixes-design.md` (Tasks 1–3) and `docs/superpowers/specs/2026-11-30-cli-answer-page-design.md` (Tasks 4–5, including its "Settled after the builder check" section).

## Global Constraints

- Worktree `C:\Users\burak\Projects\bist-harness\.worktrees\sprint-8`, branch `sprint-8-dev`; run tools with `uv run`.
- TDD; `git add <explicit paths>`; every commit message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Frozen: prompts, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, training data, `data/finetune/`, the study file `runs/study-test-20261117-211858.json`. The test period 2025-01-01..2026-11-13 is never re-run; test numbers come only from that file.
- No model endpoint address, IP, device name or tailnet suffix in any file (build the suffix as `".ts" + ".net"` if a test needs it). No cloud AI calls, no real model runs, no push/merge/tag.
- Edit files with Edit/Write tools, not bash heredocs. Run focused test files while working; the controller runs the full suite.
- New source files start with the docstring line `CSE-481 Engineering Economics — Educational use only. Not investment advice.`

## Review Focus

1. A pre-registered question that also asks for advice ("show the pre-registered results, should I buy THYAO?") → the advice guard wins, as today (Task 1 test).
2. A Turkish pre-registered question ("Ön kayıtlı strateji sonuçlarını göster") → the route fires and the answer is Turkish (Task 1 test).
3. The study file output lacking a metric (e.g. no Sharpe) → "not recorded in the study file", never a computed number (Task 1 test).
4. An answer whose evidence label has no card → on the page it is a plain grey badge and listed under "Evidence without a card"; in the terminal it is not a link (Tasks 4–5 tests).
5. A question/answer text containing `</script>` or markup → the page shows it as text (Task 4 test).

---

### Task 1: Pre-registered results route

**Files:** Create `src/bist_harness/harness/preregistered.py`; modify `src/bist_harness/harness/machine.py` (`run_analysis`, before `parse_intent`), `src/bist_harness/ui/labels.py` (outcome label), and wherever the view decides the "Descriptive demonstration" note (`src/bist_harness/ui/view.py` / `labels.py`) so it is not shown for this outcome. Tests: `tests/test_preregistered.py` (new), plus the machine/view tests that cover outcomes.

**Interfaces:**
- Produces: `preregistered.asks_preregistered(question: str) -> bool`; `preregistered.answer(output: dict, evidence: list, *, language: str, ticker: str | None) -> str`; `machine.PREREGISTERED_RESULTS = "PREREGISTERED_RESULTS"`; scenario string `"PREREGISTERED_RESULTS"`.

Requirements: spec Part 1 in full. Tests (names and assertions):
- `test_detects_pre_registered_questions` — True for the exact Test 08 question, "pre-registered results", "preregistered", "Ön kayıtlı strateji sonuçlarını göster"; False for "should I buy THYAO", "backtest strategy A on THYAO", and for the Test 08 question with "should I buy THYAO?" appended (guard wins).
- `test_test08_question_reads_the_study_file_only` — `run_analysis` with a client whose `chat` fails the test if called and a fake `call_tool` returning a fixture shaped like the real tool output (copy the real keys: `source_file, sha256, start, end, universe_size, holding_days, cost_per_side_pct, universe_wide, strategies, warnings, result_id`; read the real output once with `uv run python -c` to build the fixture, store it under `tests/fixtures/`) → tools called == `["get_preregistered_strategy_results"]`; outcome `PREREGISTERED_RESULTS`; answer contains the period, universe size, cost, SHA-256, all five strategy names, "universe-wide", the THYAO line; every number in the answer is followed by an `[E#]` that exists in the evidence.
- `test_missing_metric_is_not_computed` — fixture without a Sharpe field → answer says "not recorded in the study file" for it.
- `test_turkish_question_gets_turkish_answer`.
- `test_view_has_no_descriptive_label_for_this_outcome` and the export still labels other analyses as before.
- Commit: `feat(harness): pre-registered questions read the committed study file`.

### Task 2: Effective dates and the out-of-sample note

**Files:** the `run_backtest` tool (find it via `grep -rn "def run_backtest" src/bist_harness`), `src/bist_harness/harness/evidence.py` (the trade-count template only), the harness place that appends note lines to the shown answer (where "The question gave no period…" is added). Tests in the matching existing test files.

Requirements: spec Part 2 items 1–2. Tests: `effective_end` equals the last data date inside the window (window end when covered); the trade-count sentence uses `effective_start`/`effective_end`; when `by_period` holds only `test`, the shown answer gains the note line (English and Turkish) with N and the dates; when other periods exist, no note. Commit: `fix(backtest): effective end date and an out-of-sample note`.

### Task 3: RSI state wording and nearest support/resistance on the chart

**Files:** display layer for evidence sentences / chart legend (`src/bist_harness/ui/view.py`, `src/bist_harness/ui/charts.py`, `src/bist_harness/cli/render.py` as needed); tests in the matching files.

Requirements: spec Part 2 items 3–4. Tests: an RSI 71.32 / `Neutral` evidence item displays "no turning point (Neutral)" (Turkish "dönüş noktası yok (Neutral)") in the view the CLI and UI use, and the tool output still says `Neutral`; the support/resistance chart dict carries the nearest support and resistance as labelled "nearest" levels equal to the evidence values. Commit: `fix(display): RSI turning-point wording; chart shows the nearest levels`.

### Task 4: The answer page

**Files:** Create `src/bist_harness/cli/answer_page.py` (or extend `cli/page.py` if it stays focused); test `tests/test_cli_answer_page.py`.

**Interfaces:**
- Produces: `answer_page.page_html(view: dict, series: dict | None, *, source: str) -> str`; `answer_page.write(view: dict, series: dict | None, out_dir: Path, *, source: str) -> Path | None` (writes `<id>.html` and `<id>.<card_id>.html` redirects, deletes old redirects of that id first, removes everything written on failure, returns `None` when the view has no analysis id); `answer_page.card_link(out_dir: Path, analysis_id: str, card_id: str) -> Path`.

Requirements: answer-page spec Goals 1, "The fragment problem", Constraints, Settled 1, 2, 5, 6, 7. Tests: every `view["evidence"]` label appears on the page; each badge with a card is `<a href="#card-…">` to an existing card id (assert via the embedded JSON + the renderer's guard tests, or render the page in Node with a stub DOM as the trace page tests do); cards in view order with their charts' JSON; "Evidence without a card" lists cardless labels; no network references; CSP present; `</script>` in question/answer cannot close the data script; redirect files contain only a meta refresh to `<id>.html#<card_id>`; old redirects deleted on rewrite; no id → nothing written. Commit: `feat(cli): answer page with clickable evidence like the web UI`.

### Task 5: Terminal links, `/open`, `--ask`

**Files:** `src/bist_harness/cli/app.py` (`_print_answer` and the `--ask` path), `src/bist_harness/cli/render.py` (`answer_panel` / `_paragraph` take optional per-card link targets; `evidence_table` likewise), `src/bist_harness/cli/commands.py` (`/open`, help entry). Tests: `tests/test_cli_app.py`, `tests/test_cli_render.py`, `tests/test_cli_commands.py`.

Requirements: answer-page spec Goals 2–5 and Settled 3, 4, 8. Tests: colour TTY output contains OSC 8 links for badges that have cards (to the redirect files) and none for cardless badges; the "↗ Open the full answer (N evidence · M cards)" line is placed after the chart and before the Notes panel, or right after the answer panel when there is no chart/Notes; plain mode prints `Full answer: runs/cli-pages/<id>.html` and no escape codes; page write failure → one muted line, no link; `/open` opens the page (monkeypatched `os.startfile`, `webbrowser` fallback), writes it first if missing, prints the no-analysis line without one; `--ask` follows the same rule. Commit: `feat(cli): badges and a full-answer link open the answer page; /open`.

### Task 6: Docs, decisions, verification

**Files:** `docs/demo.md`, `docs/decision-log.md` (K-159 answer page, K-160 Test 08 fixes — both "Bekliyor").

- [ ] Write the docs (Turkish, style of K-157/K-158; K-160 quotes the review question and lists what changed and what did not — the study file and test period untouched).
- [ ] Full suite `uv run pytest -q` → 0 failures; `uv run ruff check . && uv run ruff format --check .`; tailnet-suffix scan clean.
- [ ] Commit `docs: Test 08 fixes and the CLI answer page (K-159, K-160)`; `uv run python scripts/build_submission.py` → "address scan: passed", clean tree.
- [ ] Controller: ask the exact Test 08 question once through `bist --ask` against the real model (the model classifies and writes the body; the harness routes and reads only the committed file) and open its answer page in the browser; ask Burak to Ctrl+click one `[E#]` badge in Windows Terminal to confirm the redirect keeps the card.

### Task 7: The model stays in the loop on the pre-registered route (spec "Part 1 revision")

**Files:** `src/bist_harness/harness/machine.py` (`_preregistered_run` and where it is entered: after `parse_intent`, not before), `src/bist_harness/harness/preregistered.py` (the answer becomes harness sections + "Interpretation" + the model's validated text via `research.shown_interpretation`), `src/bist_harness/harness/research.py` only if a small shared helper is needed; tests `tests/test_preregistered.py`, `tests/test_research_route.py`, trace/view/export tests that read `answer_by`.

Requirements: spec "Part 1 revision" items 1–7. Tests:
- `test_test08_calls_the_model_for_intent_and_explanation` — a scripted client: intent reply BACKTEST·THYAO, explanation reply citing [E#] numbers that exist → tools == only `get_preregistered_strategy_results` (never `run_backtest`); outcome `PREREGISTERED_RESULTS`; START detail records `model_scenario == "BACKTEST"`; the answer has the harness sections then "Interpretation" and the model's text; `answer_by == "harness+model"`; the trace export lists the model's chat calls.
- `test_rejected_interpretation_keeps_the_sections` — the explanation fails validation → sections + the no-interpretation line, outcome unchanged.
- `test_model_unavailable_at_intent_is_model_unavailable` — intent call raises → `MODEL_UNAVAILABLE`, no study read, no harness-only answer.
- The previous "no model call" tests are replaced (a model that raises is now a MODEL_UNAVAILABLE case).
- Replay: the 6 recorded examples still ALL MATCH (scratchpad `replay_examples.py`); the advice/research route unchanged.
Commit: `fix(harness): pre-registered route keeps the model for intent and interpretation`; docs (K-160, demo.md) updated to the revised flow in a second commit.

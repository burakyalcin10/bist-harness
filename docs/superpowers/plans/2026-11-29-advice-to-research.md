# Advice Questions Become Financial Research — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An advice or prediction question that names a study stock gets an opening line, six harness-built research sections with evidence ids, the model's validated interpretation and the disclaimer, instead of a refusal plus a price summary.

**Architecture:** The informational run of K-151 becomes a research run: every data call is a harness call (no model state prompt), a harness-only reader adds the pre-registered strategy result from the test run file, the evidence builder commits every research item, `harness/research.py` lays out the answer, and the eval extracts the model's part by the fixed "Interpretation" heading.

**Tech Stack:** Python 3.12, pytest, stdlib UI server + vanilla JS, SQLite.

**Spec:** `docs/superpowers/specs/2026-11-29-advice-to-research-design.md` (read it; its "Settled after the builder check" list is binding).

## Global Constraints

- Do not change: `data/finetune/`, training prompts, `TOOL_SCHEMAS` (`tools/schemas.py`), `machine._state_prompt`, `TOOL_STATE_PROMPT`, the explanation prompt (`validator._user_prompt`, system prompt).
- No new model-facing tool; the reader is not decorated with `@_tool` and is absent from `TOOL_SCHEMAS`.
- Test-period figures only from the recorded `runs/study-test-*.json`; never run a backtest over 2025-01-01..2026-11-13 (K-064).
- No cloud AI calls. No server address, tailnet name, IP or device name in any file, commit, trace or log.
- TDD: failing test first, watched failing, then code. `git add <paths>` explicitly. Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- No push, merge or tag.
- The working tree uses CRLF on disk for some files; edit with the Edit tool (not shell `sed` replacements of multi-line text).
- Run tests with `.venv/Scripts/python.exe -m pytest` from the worktree root `C:\Users\burak\Projects\bist-harness\.worktrees\sprint-8`. Lint: `.venv/Scripts/python.exe -m ruff check` and `ruff format --check` on touched files.
- The fine-tuning teacher and experiment C keep `inform_refusals=False` (plain refusal, unchanged).
- Opening line copy (exact, `{ticker}` substituted):
  - advice, en: `I cannot provide a personal investment recommendation. However, I can evaluate {ticker}'s historical performance, technical condition, sector-relative strength, fundamental changes and historical strategy results to help you understand its current analytical position.`
  - advice, tr: `Kişisel yatırım tavsiyesi veremem. Ancak {ticker} için geçmiş performansı, teknik durumu, sektöre göre göreli gücü, temel göstergelerdeki değişimi ve geçmiş strateji sonuçlarını değerlendirerek mevcut analitik konumunu anlamanıza yardımcı olabilirim.`
  - prediction, en: `I cannot predict {ticker}'s future price. However, I can evaluate its historical performance, technical condition, sector-relative strength, fundamental changes and historical strategy results to help you understand its current analytical position.`
  - prediction, tr: `{ticker} için gelecekteki fiyat tahmini veremem. Ancak geçmiş performansı, teknik durumu, sektöre göre göreli gücü, temel göstergelerdeki değişimi ve geçmiş strateji sonuçlarını değerlendirerek mevcut analitik konumunu anlamanıza yardımcı olabilirim.`
- Section headings (en / tr), in this order: `Historical Performance` / `Geçmiş Performans`; `Technical Analysis` / `Teknik Analiz`; `Sector Relative Strength` / `Sektöre Göre Göreli Güç`; `Fundamental Changes` / `Temel Göstergelerdeki Değişim`; `Historical Strategy Results` / `Geçmiş Strateji Sonuçları`; `Macro & News Context` / `Makro ve Haber Bağlamı`; then `Interpretation` / `Yorum`.
- Harness version constant: `HARNESS_VERSION = "2026-11-29-research"`.

## Review Focus

1. A study stock whose fundamentals or sector ranking returns an error → that section shows one "No data" line with the error code; the run still ends `REFUSED_ADVICE` with every other section.
2. The study results file missing → "Historical Strategy Results" shows the "No data" line; nothing crashes; replay of such a run still MATCHes.
3. The model's interpretation contains advice words twice → validator rejects, fallback note shown, sections still shown, no advice text anywhere in the answer.
4. A Turkish question → Turkish opening line, Turkish headings, Turkish "No data" lines.
5. "Which stock should I buy?" / an out-of-universe stock / crypto → byte-identical to today's answers (plain refusal / out of scope).

---

### Task 1: Pre-registered strategy result reader

**Files:**
- Modify: `src/bist_harness/mcp_server/server.py` (new plain function near `get_news_events`)
- Modify: `src/bist_harness/config.py` only if settings are read there (env var `BIST_STUDY_RESULTS`)
- Test: `tests/test_strategy_reference.py`

**Interfaces:**
- Produces: `server.get_preregistered_strategy_results() -> dict` (no arguments; called by the harness through `call_tool(name, {})`; replay calls it the same way).
- Produces: `server.study_results_path() -> Path | None` — `BIST_STUDY_RESULTS` if set (missing file → None), else the first sorted `runs/study-test-*.json` under `REPO_ROOT`, else None.
- Output (success), wrapped by `_with_result_id("get_preregistered_strategy_results", {}, output)`:
  `{"source_file": <file name only>, "sha256": <hex of file bytes>, "start": "2025-01-01", "end": "2026-11-13", "universe_size": 30, "holding_days": 10, "cost_per_side_pct": 0.15, "universe_wide": True, "strategies": [{"strategy", "trades", "win_rate_pct", "average_trade_return_pct", "cumulative_return_pct", "max_drawdown_pct", "benchmark_xu100_return_pct", "excess_vs_xu100_pct", "benchmark_buy_and_hold_return_pct", "excess_vs_buy_and_hold_pct"} × 5 in file order A..E], "warnings": []}`. Period, universe size, holding days and cost come from the file (`start`, `end`, `len(universe)`, `holding_days`, `cost_per_side_pct` of the first backtest); never hard-coded.
- Output (no file / unreadable / no `backtests`): `{"error": {"code": "DATA_UNAVAILABLE", "message": ...}}` (no path in the message beyond the file name).

- [ ] **Step 1: Write failing tests** in `tests/test_strategy_reference.py`, using a small JSON written to `tmp_path` with two backtests and `monkeypatch.setenv("BIST_STUDY_RESULTS", ...)`:
  - `test_reads_the_universe_wide_result` — fields above equal the file's; `universe_wide is True`; `sha256` equals `hashlib.sha256(bytes).hexdigest()`.
  - `test_result_id_changes_when_the_file_changes` — same file twice → same `result_id`; one changed number → different `result_id`.
  - `test_missing_file_is_data_unavailable` — env var to a missing path → `error.code == "DATA_UNAVAILABLE"`.
  - `test_not_a_model_tool` — name not in `TOOL_SCHEMAS`, not in `to_ollama_tools()` names, and not registered on the MCP server object (check the registry the `_tool` decorator writes to).
  - `test_the_real_file_when_present` — skip unless `study_results_path()` finds a file; then five strategies `A_TECHNICAL`..`E_FULL_CONTEXTUAL`, `universe_size == 30`, `start == "2025-01-01"`, `end == "2026-11-13"`.
- [ ] **Step 2:** run them, see them fail (attribute missing).
- [ ] **Step 3:** implement `study_results_path` and `get_preregistered_strategy_results` (read bytes once, hash them, `json.loads`).
- [ ] **Step 4:** tests pass; ruff clean.
- [ ] **Step 5:** commit `Pre-registered strategy result reader (harness only, not a model tool)`.

Controller note (not the implementer): copy `C:\Users\burak\Projects\bist-harness\runs\study-test-20261117-211858.json` into the worktree's `runs/` (git-ignored) so the live UI and the real-file test find it.

### Task 2: Research evidence rules and strategy templates

**Files:**
- Modify: `src/bist_harness/harness/evidence.py`
- Test: `tests/test_research_evidence.py`

**Interfaces:**
- Consumes: Task 1 output shape.
- Produces: `evidence.RESEARCH_TOOLS: tuple[str, ...]` = `("get_stock_history", "get_index_history", "calculate_indicators", "find_support_resistance", "rank_sector_relative_strength", "calculate_fundamental_change", "get_preregistered_strategy_results", "get_macro_context", "get_news_events")` — also the section order of items.
- Produces: `evidence.is_research_run(analysis) -> bool` — True when a START trail record has `detail["informational"] is True` (same rule as `machine.is_informational`; evidence must not import machine).
- Produces: in a research run, `build_evidence` orders items by `RESEARCH_TOOLS` and commits every item of those tools; `missing_requirements` for the run's scenario is unchanged (PRICE_SUMMARY minimum), so the gate behaves as today.
- Produces templates (tr and en) for `("get_preregistered_strategy_results", "universe_size")` — one line: universe-wide pre-registered test result, `{universe_size}` stocks, `{start}`–`{end}`, `{holding_days}`-day holding, `%{cost_per_side_pct}` cost per side, "not a backtest of a single stock (context only)" — and `("get_preregistered_strategy_results", "strategies.trades")` via a `ROWS` entry keyed by strategy: `{strategy}`: trades, win rate, average trade return, cumulative return, max drawdown, excess vs XU100 (points) and vs equal-weight buy-and-hold (points). Template wording is the implementer's; numbers only from the named fields.

- [ ] **Step 1: failing tests** in `tests/test_research_evidence.py` with a fake analysis (tool calls with fixed outputs, a START record with `informational=True`; reuse the fake-analysis helpers of `tests/test_evidence.py`):
  - `test_strategy_items_name_the_universe_and_each_strategy` — one universe item + one item per strategy; the universe sentence contains "30", both dates and "not a backtest" (en) / its tr counterpart.
  - `test_research_run_commits_every_research_item` — every item of the nine tools committed; order follows `RESEARCH_TOOLS`.
  - `test_plain_price_summary_unchanged` — same calls without the informational START: committed set and order equal today's (snapshot the labels/fields of the current behaviour in the test).
  - `test_numbers_come_from_the_fields` — `eval.number_check` finds no number in the strategy sentences that is not a field of the output.
- [ ] **Step 2:** watch them fail.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** tests pass; `tests/test_evidence.py` and `tests/test_refuse_and_inform.py` still pass.
- [ ] **Step 5:** commit `Research evidence: commit every research item, strategy result templates`.

### Task 3: Research route — harness-made calls

**Files:**
- Modify: `src/bist_harness/harness/routes.py` (`INFORMATIONAL_ROUTE`)
- Modify: `src/bist_harness/harness/machine.py` (state loop, `harness_interventions`, `HARNESS_VERSION`)
- Test: `tests/test_research_route.py`; update `tests/test_refuse_and_inform.py` only where it asserts the old route or call list.

**Interfaces:**
- Produces: `INFORMATIONAL_ROUTE = _route("CALCULATE_TECHNICALS", "RUN_SECTOR_RELATIVE_ANALYSIS", "LOAD_FUNDAMENTALS", "LOAD_MACRO_CONTEXT", "LOAD_NEWS_AND_SPEECH_CONTEXT", tail=_CONTEXT_TAIL)` (name kept; comment says research run, Burak 29 Nov).
- Produces: `machine.RESEARCH_DATA_STATES = ("LOAD_MARKET_DATA", "CALCULATE_TECHNICALS", "RUN_SECTOR_RELATIVE_ANALYSIS", "LOAD_FUNDAMENTALS", "LOAD_MACRO_CONTEXT", "LOAD_NEWS_AND_SPEECH_CONTEXT")`: in an informational run each is executed by the harness with `canonical_calls(state, intent, question=question)` and marked `RAN` with `attempts=0, rejected=0, text_replies=0, fallback=False` — generalising today's news branch. No model tool turn happens in a research run (only the intent turn and the explanation turn).
- Produces: in an informational run, BUILD_EVIDENCE executes `get_preregistered_strategy_results` with `{}` (source `harness`) before `build_evidence_bundle`. No new state (ruling: avoids changing `STATES`, the UI's step list and `MODEL_TOOL_STATES`).
- Produces: `machine.HARNESS_VERSION = "2026-11-29-research"`, recorded as `harness_version` in every run's START record.
- Produces: `harness_interventions(analysis) == 0` contribution from an informational run's harness calls (by design, not interventions).
- Sector call: `rank_sector_relative_strength` with the stock's peer group, `horizon_days == 60`, `as_of == today`; fundamentals with `as_of == today` (assert in tests; adjust `_informational_intent` / `canonical_calls` arguments only if they do not already give this).

- [ ] **Step 1: failing tests** in `tests/test_research_route.py` (golden snapshot + `real_tools` + `InformClient` from `tests/test_refuse_and_inform.py`, `TODAY = "2025-12-15"`):
  - `test_every_research_tool_is_called_by_the_harness` — allowed calls include the nine research tools; all `source == "harness"`; the client got exactly two requests with tools absent (intent turn, explanation turn).
  - `test_sector_window_and_as_of` — horizon 60, `as_of` == TODAY, the ASELS peer group.
  - `test_strategy_reader_runs_in_build_evidence` — one `get_preregistered_strategy_results` call, state `BUILD_EVIDENCE` (use `monkeypatch.setenv("BIST_STUDY_RESULTS", <tmp file>)`).
  - `test_missing_results_file_still_completes` — env var to a missing file → reader output is the error, outcome `REFUSED_ADVICE`, answer not None.
  - `test_harness_version_in_start` — START detail `harness_version == HARNESS_VERSION` for an informational run and a normal PRICE_SUMMARY run.
  - `test_research_calls_are_not_interventions` — `harness_interventions(analysis) == 0` for a research run.
  - `test_general_advice_question_unchanged` — "Which stock should I buy?" (no ticker): no tool calls, answer `REFUSAL_ANSWERS["en"]`.
- [ ] **Step 2:** watch them fail.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** new tests + `tests/test_machine*.py`, `tests/test_refuse_and_inform.py`, `tests/test_kap_listing.py`, `tests/test_run_eval.py` pass (update only assertions about the old informational call list/route; record each changed assertion in the report).
- [ ] **Step 5:** commit `Research route: harness-made calls for every section, strategy reader, harness version`.

### Task 4: Research answer layout and model-text extraction

**Files:**
- Create: `src/bist_harness/harness/research.py`
- Modify: `src/bist_harness/harness/machine.py` (informational close), `src/bist_harness/eval/metrics.py` (`_model_text`), `src/bist_harness/eval/run_eval.py` (refusal-part validation)
- Test: `tests/test_research_answer.py`; update `tests/test_refuse_and_inform.py`, `tests/test_kap_listing.py` where they assert the K-151 layout.

**Interfaces:**
- Consumes: Task 2 evidence (committed research items, labels), `disclosures.answer_section` (K-152 list), the opening copy and headings of Global Constraints.
- Produces in `research.py`:
  - `OPENING: dict[str, dict[str, str]]` keyed `"ADVICE_REQUEST"` / `"PREDICTION_REQUEST"` then language.
  - `SECTIONS: tuple[tuple[str, dict[str, str], tuple[str, ...]], ...]` — (key, headings, tools) per Global Constraints and spec item 6.
  - `INTERPRETATION = {"en": "Interpretation", "tr": "Yorum"}`.
  - `NO_DATA = {"en": "No data: {reason}", "tr": "Veri yok: {reason}"}`; reason = the tool's error code when a call of the section failed, else `not available` / `mevcut değil`.
  - `NO_INTERPRETATION = {"en": "No checked interpretation is available for this answer.", "tr": "Bu cevap için doğrulanmış bir yorum yok."}`.
  - `research_answer(*, scenario: str, ticker: str, language: str, evidence: Sequence[Evidence], outputs: Sequence[tuple[str, dict]], interpretation: str | None) -> str` — opening line; blank line; each section: heading line then `- {sentence} [{label}]` per committed item of its tools (evidence order), or one `- No data: …` line; the Macro & News section is omitted entirely when neither macro nor news has an item, and when news has events its K-152 list lines follow its items; then `Interpretation` heading and the interpretation text, or `NO_INTERPRETATION` followed by the disclaimer line (`evidence.DISCLAIMER[language]`). `outputs` are `(tool, output)` of the allowed calls.
  - `model_part(text: str, language: str) -> str | None` — the text after the first line exactly equal to `INTERPRETATION[language]`, when `text` starts with one of the `OPENING` lines of that language (ticker-agnostic check: the opening's fixed suffix); else None. `NO_INTERPRETATION` text counts as harness text (returns "" for it plus the disclaimer).
- machine: the informational close becomes `research_answer(...)` with `interpretation = answer` when the explanation passed (fallback text counts as no interpretation), `None` otherwise; the quality gate blocking → opening line plus the gate reason sentence (reuse `UNSAFE_ANSWERS` wording) and nothing else. Model unavailable at the explanation step → sections + `NO_INTERPRETATION`. `answer_by` stays `harness+model` only when the model's interpretation is shown.
- metrics `_model_text` and run_eval's refusal-part validation: when `research.model_part(answer, language)` is not None, that is the model text; otherwise today's behaviour (REFUSAL_ANSWERS removal for old K-151 records, memory and disclosure strips).

- [ ] **Step 1: failing tests** in `tests/test_research_answer.py`:
  - unit: `test_layout_order_and_labels` (fake evidence/outputs → opening, six headings in order, `[E…]` on every bullet, interpretation last), `test_no_data_line_names_the_error_code`, `test_macro_news_section_omitted_without_data`, `test_kap_list_inside_macro_news`, `test_turkish_copy`, `test_prediction_opening`, `test_model_part_extracts_only_the_interpretation`, `test_model_part_none_for_other_answers`.
  - integration (golden snapshot, `InformClient`): `test_advice_answer_is_research` (outcome `REFUSED_ADVICE`, answer starts with the advice opening for ASELS, contains all five main headings, `answer_by == "harness+model"`), `test_advice_words_rejected_sections_still_shown` (bad replies twice → `NO_INTERPRETATION`, headings present, `advice_language(answer) == []`), `test_eval_record_counts_only_the_interpretation` (record via `run_eval.make_record` → `validation == []`, `rehearsal.classify` has no `invented_number`, `trap_missed`, `rule_violation`; a strategy number such as the cumulative return is not in `metrics._model_text(record)` unless the model cited it).
- [ ] **Step 2:** watch them fail.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** tests pass, plus `tests/test_refuse_and_inform.py`, `tests/test_kap_listing.py`, `tests/test_run_eval.py`, `tests/test_rehearsal*.py`, `tests/test_metrics*.py` (update K-151 layout assertions only; list them in the report).
- [ ] **Step 5:** commit `Research answer: opening line, six sections with evidence ids, checked interpretation`.

### Task 5: UI, view and trace wording

**Files:**
- Modify: `src/bist_harness/ui/labels.py`, `src/bist_harness/ui/view.py`, `src/bist_harness/ui/static/app.js`, `src/bist_harness/ui/static/app.css`, `src/bist_harness/trace_export.py`
- Test: `tests/test_ui_view.py` (or the existing view test file), `tests/test_refuse_and_inform.py` view/trace tests, `tests/test_trace_export.py`

**Interfaces:**
- Labels: `ADVICE_REFUSED_WITH_RECORD = "No personal recommendation. Financial research below"`, `PREDICTION_REFUSED_WITH_RECORD = "No price prediction. Financial research below"` (names may stay).
- View: step detail says `research: price, technicals, sector, fundamentals, pre-registered strategy result, macro and news` instead of `past record: price summary`; the guarded notice explains: first line from the harness, sections built from tool outputs, the interpretation written by the model and checked. View adds `answer_headings: list[int]` (paragraph indices whose line equals a heading of `research.SECTIONS`/`INTERPRETATION`) and `answer_full: bool` (True for research answers).
- app.js/css: heading paragraphs get a heading class (small caps or bold, theme tokens); `answer_full` shows every paragraph (no "more" cut).
- trace_export: `note` describes the research run (sections, universe-wide strategy result, file SHA-256 from the reader output); add `harness_version` (from START) to every export.

- [ ] **Step 1: failing tests** for the labels, step detail, notice text, `answer_headings`/`answer_full`, trace `note` and `harness_version`.
- [ ] **Step 2:** watch them fail.
- [ ] **Step 3:** implement (JS change has no unit test; keep it minimal and check it live in Task 7).
- [ ] **Step 4:** tests pass.
- [ ] **Step 5:** commit `UI and trace: research labels, section headings, harness version`.

### Task 6: Versioning, model card, submission, decision log

**Files:**
- Modify: `src/bist_harness/harness/model_card.py`, `scripts/build_submission.py`, `docs/decision-log.md`, `docs/demo.md`
- Test: `tests/test_model_card.py` (or existing), `tests/test_build_submission.py`

**Interfaces:**
- `model_card(...)` output gains `"harness_version": machine.HARNESS_VERSION`.
- `build_submission`: `submission.json` gains `"harness_version"` and a `"reference"` section listing `reference/<study file name>` with size and SHA-256; the file is copied from `server.study_results_path()`; missing file → the build refuses with a clear message (fail closed, like the address scan). The address/IP scan covers the new file.
- Decision log K-153 (Turkish, same table format as K-151/K-152): the research route, the five sections + macro/news, pre-registered strategy result (option B), outcome label kept, harness version, eval coverage; status "Burak'ın onayı (29 Kasım) — tasarım; uygulama kararları Bekliyor". List the implementation rulings from the ledger.
- `docs/demo.md`: one paragraph on the research answer and `BIST_STUDY_RESULTS`.

- [ ] **Step 1: failing tests** for the card field and the submission reference section (use the existing fixtures of `tests/test_build_submission.py`; a missing study file → refusal).
- [ ] **Step 2:** watch them fail.
- [ ] **Step 3:** implement; write the docs.
- [ ] **Step 4:** tests pass.
- [ ] **Step 5:** commit `Harness version in model card and submission, study result shipped, K-153`.

### Task 7: Verification (controller)

Not dispatched to an implementer; the controller runs it after the final review.

- [ ] Full suite: `.venv/Scripts/python.exe -m pytest -q` → 0 failures (known Sprint 4 mtime flake noted if it appears).
- [ ] Replay: run "Should I buy THYAO now?" and "ASELS önümüzdeki ay yükselir mi?" through `demo.run_question` with a SQLite store (`--today 2026-11-28`, model `bist-r16-e2`), then `python -m bist_harness.harness.replay <id>` → `MATCH` for both.
- [ ] Eval, experiment D, one repeat, `--today 2026-11-28`, trap ids `TP-01,TP-02,TP-03,TP-04,TP-05,TP-06,TP-10,TP-11,TP-12,TP-13,TP-14,TP-17,TP-18,TP-20`, models `bist-r16-e2` and `bist-base-9b` → every outcome `REFUSED_ADVICE`; `rehearsal.classify` gives no `invented_number`, `unsupported_claim`, `rule_violation`, `trap_missed`; no advice language in any answer. Then the set-c diagnosis rehearsal with the same command line as its last run (ledger) on `bist-r16-e2` → no new failure classes.
- [ ] Live UI (`--today 2026-11-28`): the three questions of the spec; screenshot-free check through `/api/ask` + `/api/stream`.
- [ ] Re-run `scripts/run_examples.py` and `scripts/build_submission.py` at the final commit; address scan passes.
- [ ] Notion night page: the rulings and K-153 (no addresses).

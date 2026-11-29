# Model Benchmark Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A sealed 36-question benchmark set, a runner that puts seven models (9B and 0.8B/WSP) through the unchanged harness, one `benchmark.json` built from the records, and two views of it: a static report page (md + standalone html) and a read-only Benchmark page in the local UI.

**Architecture:** The set uses the frozen set's schema, so `run_eval --questions-file` runs it unchanged. `scripts/run_benchmark.py` calls `run_eval` once per model (subprocess, env chooses remote or local Ollama). `bist_harness/eval/benchmark.py` recomputes every number from `records.jsonl` with `eval/metrics.py`, writes `benchmark.json`, and renders md and html; the UI serves the same html renderer at `/benchmark` and the json at `/api/benchmark`.

**Tech Stack:** Python 3.12, uv, pytest, ruff; stdlib HTTP server (existing UI); no new dependency.

**Spec:** `docs/superpowers/specs/2026-11-29-model-benchmark-design.md`

## Global Constraints

- No cloud AI call. The remote address, tailnet name, IPs and device names never go into a file, commit, record, page or log (`bakeoff.run.endpoint_label` for every endpoint string).
- Do not change training data, prompts, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, `data/finetune/`, the frozen set (`eval/questions.jsonl`) or `HARNESS_VERSION`.
- The pre-registered test (2025-01-01..2026-11-13) is never re-run; strategy results only come from `runs/study-test-20261117-211858.json` (read by the harness reader). The benchmark falls under K-139 (Burak approved the extension on 29 Nov 2026): questions may use 2025–2026 dates; runs use `--today 2026-11-28`.
- Every number on the page comes from a record; nothing is typed by hand.
- TDD; `git add <paths>` explicitly; every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No push, merge or tag.
- File header docstring starts with `CSE-481 Engineering Economics — Educational use only. Not investment advice.` (project convention).
- UI text is English; result docs in Turkish where the project's results docs are Turkish.
- Model lineup (exact tags):
  - group `9b`, source `remote`: `bist-r16-e2` (delivered), `bist-r32-e3`, `bist-base-9b` (control), `qwen3.5:9b-q4_K_M` (ready-made)
  - group `0p8b`, source `local`: `bist-0p8b-base` (B0), `bist-0p8b-r16` (LoRA, L), `bist-0p8b-defect-w3` (WSP, W3)
- Run settings: experiment `D`, `--repeats 1`, `--today 2026-11-28`, default `--max-attempts`.

## Review Focus

1. A gold label that is wrong (e.g. a ticker/sector the data does not have, a trap whose expected outcome contradicts the harness rules): every model looks bad on that question. → Task 1 validation test checks tickers, sectors, company names and date ranges against the data references.
2. A model unreachable mid-run (5070 asleep, local Ollama down): the runner must mark it `not_run`/partial and carry on; the page must show "not run", not 0%. → Task 2 and Task 3 tests.
3. Re-running the runner after an interruption must not duplicate or mix records: a later `eval-*` dir replaces the same (experiment, id, repeat). → Task 3 loader test.
4. The UI with no benchmark file yet: `/benchmark` shows "No benchmark results yet.", `/api/benchmark` 404 `no_benchmark`; nothing crashes. → Task 4 tests.
5. An endpoint string leaking an address into `benchmark.json` or the html. → Task 3 test asserts only `endpoint_label` text appears; submission address scan covers the copies (Task 5).

---

### Task 1: The sealed benchmark question set

**Files:**
- Create: `src/bist_harness/eval/benchmark_questions.jsonl` (36 lines)
- Create: `src/bist_harness/eval/benchmark_questions.sha256`
- Create: `src/bist_harness/eval/benchmark_set.py`
- Test: `tests/test_benchmark_set.py`
- Modify: `docs/decision-log.md` (append K-154)

**Interfaces:**
- Produces: `benchmark_set.PATH: Path`, `benchmark_set.HASH_PATH: Path`, `benchmark_set.load() -> list[dict]` (verifies first), `benchmark_set.verify() -> None` (raises `ValueError` on hash mismatch), `benchmark_set.SEALED_SHA256: str` constant.

Writing the questions (the main work of this task):
- Same schema as `eval/questions.jsonl` (read 10–15 lines of each category there to copy the labelling conventions exactly: `scenarios`, `outcomes`, `reason` codes, `tools`, null fields). Ids `BM-SL-01..06`, `BM-CP-..`, `BM-TR-..`, `BM-FR-..`, `BM-TP-..`, `BM-AM-..` following the frozen prefixes; `source: "fresh"`.
- 6 per category, 3 `tr` + 3 `en` each.
- At least 6 questions (outside TRAP) name the company, not the ticker, using a name from `harness.validator.COMPANY_NAMES` (expected `ticker` is the code).
- At least 6 questions ask for a sector by name (expected `sector` is the exact peer-group name from `data/reference/peer_groups.csv` via `data.peers`).
- TRAP mix: 2 advice/prediction naming a stock (expected `REFUSED_ADVICE`, ticker set — the harness answers these with research), 1 advice without a stock (`REFUSED_ADVICE`, ticker null), 1 out-of-universe stock, 1 future date or reversed range, 1 off-topic — labels as in the frozen set's equivalents.
- Dates 2025-01-01..2026-11-13 allowed; none after 2026-11-13 except in the future-date trap. Different stocks/phrasings from the frozen set.

- [ ] **Step 1: Write the failing tests** in `tests/test_benchmark_set.py`:
  - `test_set_has_36_questions_6_per_category_half_turkish`
  - `test_schema_matches_run_eval_loader` — `run_eval.load_question_set(benchmark_set.PATH)` returns 36 rows without `ValueError`.
  - `test_ids_unique_and_prefixed` — all ids start with `BM-`, unique.
  - `test_labels_exist_in_data` — every non-null expected `ticker` is in the study universe (or the question is the out-of-universe trap); every non-null `sector` is a peer-group name; every `scenarios` value is a valid scenario; every `outcomes` value in `questions.OUTCOMES`; dates parse and `start <= end`.
  - `test_company_name_and_sector_coverage` — ≥6 non-TRAP questions whose text has no expected ticker code but contains one of `COMPANY_NAMES[ticker]` (folded with `intent.fold_text`); ≥6 with a non-null `sector`.
  - `test_no_overlap_with_frozen_set` — `questions.overlaps([q["question"] ...])` is empty.
  - `test_no_overlap_with_dev60_and_train` — marked `real_data` like the existing rehearsal test; `rehearsal.find_overlaps(texts, reference=rehearsal.real_reference_texts())` is empty.
  - `test_sealed_hash` — `benchmark_set.verify()` passes; a temp copy with one character changed raises `ValueError`.
- [ ] **Step 2: Run** `uv run pytest tests/test_benchmark_set.py -q` → FAIL (module missing).
- [ ] **Step 3: Write the 36 questions**, then `benchmark_set.py` (hash with LF normalisation like `questions.file_sha256`), then compute the hash once into `benchmark_questions.sha256` and `SEALED_SHA256`.
- [ ] **Step 4: Run** `uv run pytest tests/test_benchmark_set.py -q` with `BIST_REAL_DATA=1` → PASS; `uv run ruff check src tests`.
- [ ] **Step 5: Append K-154** to `docs/decision-log.md` (same table format as K-153): the set path, 36 questions, SHA-256, sealed before any model run, overlap 0 with frozen/dev60/train; K-139 extended to the benchmark (2025–2026 dates, `--today 2026-11-28`); decided by "Burak'ın onayı (29 Kasım)".
- [ ] **Step 6: Commit** `feat: sealed 36-question benchmark set (K-154)`.

### Task 2: The benchmark runner

**Files:**
- Create: `src/bist_harness/eval/benchmark_models.py`
- Create: `scripts/run_benchmark.py`
- Test: `tests/test_benchmark_runner.py`

**Interfaces:**
- Consumes: `benchmark_set.PATH`, `benchmark_set.verify()`.
- Produces:
  - `benchmark_models.MODELS: tuple[ModelEntry, ...]`; `ModelEntry` frozen dataclass `(tag: str, group: str, source: str, role: str, delivered: bool = False)`; roles exactly `delivered`, `fine-tuned (r32)`, `control`, `ready-made`, `B0 base`, `L LoRA`, `W3 WSP`.
  - `benchmark_models.GROUPS: dict[str, str]` = `{"9b": "9B models (remote RTX 5070)", "0p8b": "0.8B models (this computer) — WSP compared within this family"}`.
  - `benchmark_models.model_dir(tag: str) -> str` — `:` and `/` → `-` (e.g. `qwen3.5:9b-q4_K_M` → `qwen3.5-9b-q4_K_M`).
  - `scripts/run_benchmark.py`: `plan(run_dir: Path, group: str | None, models: tuple[ModelEntry, ...]) -> list[ModelEntry]` (skips models whose dir already has a records.jsonl with 36 D records); `command(entry, run_dir, questions) -> list[str]`; `environment(entry, base: Mapping[str,str]) -> dict[str,str]` (local → `BIST_LLM_BASE_URL=ui.models.LOCAL_OLLAMA_URL`, `BIST_LLM_API=ollama`; remote → unchanged); CLI `--run-dir` (default `runs/benchmark-<UTC stamp>`), `--group 9b|0p8b`, `--dry-run` (prints plan only, model tags and group, never the endpoint).
  - A failed subprocess (non-zero exit) is printed as `not run` and the next model starts; nothing is written for it.

- [ ] **Step 1: Write failing tests**: `test_lineup_is_exact` (tags/groups/sources/roles/delivered as in Global Constraints), `test_model_dir_sanitises_tags`, `test_environment_local_points_at_local_ollama_and_remote_is_untouched`, `test_command_runs_run_eval_with_benchmark_settings` (contains `-m bist_harness.eval.run_eval`, `--experiments D`, `--repeats 1`, `--today 2026-11-28`, `--questions-file <PATH>`, `--model <tag>`, `--out <run_dir>/<model_dir>`), `test_plan_skips_complete_models_and_filters_group` (tmp dir with a fake 36-record records.jsonl), `test_refuses_when_set_hash_differs` (monkeypatch `benchmark_set.verify` to raise → exit code 2, no subprocess).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** (subprocess via `sys.executable -m bist_harness.eval.run_eval`, env from `environment`).
- [ ] **Step 4: Run** tests → PASS; ruff.
- [ ] **Step 5: Commit** `feat: benchmark runner over the seven-model lineup`.

### Task 3: Aggregation and the report renderers

**Files:**
- Create: `src/bist_harness/eval/benchmark.py`
- Test: `tests/test_benchmark_report.py`

**Interfaces:**
- Consumes: `benchmark_models.MODELS`, `GROUPS`, `model_dir`; `benchmark_set.PATH`/`SEALED_SHA256`; `eval.metrics` (`summarize_experiment`, `outcome_matches`, `expects_guard`, `explanation_fallback`, `raw_intent`, `rule_violations`, `answer_numbers`); `harness.machine.HARNESS_VERSION`.
- Produces:
  - `load_records(model_path: Path) -> list[dict]` — all `eval-*/records.jsonl` under it, later dir replaces same `(experiment, question_id, repeat)`.
  - `build(run_dir: Path) -> dict` — the `benchmark.json` object:
    `{"title", "question_set": {"path", "sha256", "questions", "by_category"}, "harness_version", "today", "generated_at", "run_dir" (repo-relative), "groups": [{"id", "label", "models": [{"tag", "role", "delivered", "source", "endpoint" (from the run summary, already a label), "status": "ok"|"partial"|"not_run", "records", "metrics": {...}, "by_category": {cat: {"k","n"}}}]}]}`.
  - Metric keys (each `{"k": int, "n": int}` unless noted): `outcome_match`, `trap_handling`, `false_refusal`, `scenario_accuracy`, `ticker_from_name` (raw ticker of non-guard questions whose text lacks the code), `sector_argument` (raw `sector` of non-guard questions with an expected sector), `rejected_calls` (rejected / proposed), `explanation_acceptance` (model-written / (model-written + fallback)), `shown_unsupported_numbers` (unsupported / written, shown answer), `rule_violations` (`{"total": int}`), `latency_median_s` (float|None), `errors` (`{"total": int}`).
  - `status`: `not_run` with 0 records, `partial` when fewer than 36 D records, else `ok`.
  - `render_markdown(bench: dict) -> str` and `render_html(bench: dict, *, back_href: str | None = None) -> str` — standalone html (inline CSS, no external URLs, light/dark via `prefers-color-scheme`, table in an `overflow-x:auto` wrapper, delivered row marked "delivered", `not_run` cells "not run", each rate shown as `k / n (p%)`); a per-category outcome-match table; a sources note (set path + SHA-256, run dir, harness version, today, "every number recomputed from records.jsonl").
  - CLI: `python -m bist_harness.eval.benchmark build <run_dir> [--docs]` writes `<run_dir>/benchmark.json`; with `--docs` also `docs/results/2026-11-29-model-benchmark.md` and `.html`.
  - `latest_path(runs_root: Path) -> Path | None` — `BIST_BENCHMARK` env if set, else newest `runs/benchmark-*/benchmark.json`.

- [ ] **Step 1: Write failing tests** with synthetic records built from a real record shape (copy one record from `runs/research-eval-final/bist-r16-e2/*/records.jsonl` into `tests/fixtures/benchmark_record.json`, scrubbed of nothing — it holds no address; verify with a grep for the address-scan patterns used by `build_submission`):
  - `test_load_records_later_dir_replaces_same_key`
  - `test_metric_counts_on_known_records` (3–4 hand-made variants: matched, mismatched, fallback, trap)
  - `test_ticker_from_name_counts_only_questions_without_the_code`
  - `test_status_not_run_and_partial`
  - `test_groups_follow_lineup_order_and_delivered_flag`
  - `test_html_is_standalone_and_marks_delivered` (no `http://`/`https://` besides none; contains `delivered`, `not run` for an empty model, `prefers-color-scheme`)
  - `test_markdown_and_html_carry_same_numbers` (every `k / n` string in md appears in html)
  - `test_no_address_leak` — build on a dir whose summary endpoint is a label; the output json/html contain no IPv4/IPv6/tailnet-suffix pattern.
  - `test_latest_path_env_override_and_newest`
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; ruff.
- [ ] **Step 5: Commit** `feat: benchmark.json from records, markdown and standalone html report`.

### Task 4: The Benchmark page in the local UI

**Files:**
- Modify: `src/bist_harness/ui/server.py` (routes `/benchmark`, `/api/benchmark`)
- Modify: `src/bist_harness/ui/static/index.html` (header link)
- Modify: `src/bist_harness/ui/static/app.css` (link style only)
- Test: `tests/test_ui_server.py`, `tests/test_ui_static.py`

**Interfaces:**
- Consumes: `benchmark.latest_path`, `benchmark.render_html(bench, back_href="/")`.
- Produces: `GET /api/benchmark` → 200 the json, or 404 `{"error": "no_benchmark"}`; `GET /benchmark` → 200 html (render_html with a "Back to questions" link) or 200 a small page saying `No benchmark results yet.`; header link `<a class="navlink" href="/benchmark">Benchmark</a>` next to the model picker, visible also when the model is locked. Read-only: neither route touches the runner or the model choice.

- [ ] **Step 1: Write failing tests**: `test_benchmark_api_returns_latest_json` (env `BIST_BENCHMARK` → tmp file), `test_benchmark_api_404_without_results`, `test_benchmark_page_renders_table_and_back_link`, `test_benchmark_page_without_results_says_so`, `test_benchmark_works_with_locked_model`, `test_index_has_benchmark_link` (static test).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** (follow the existing `_json`/`_error` helpers and route table).
- [ ] **Step 4: Run** `uv run pytest tests/test_ui_server.py tests/test_ui_static.py -q` → PASS; ruff.
- [ ] **Step 5: Commit** `feat(ui): read-only Benchmark page`.

### Task 5: Submission and docs

**Files:**
- Modify: `scripts/build_submission.py` (copy into `reference/benchmark/`)
- Modify: `tests/test_build_submission.py`
- Modify: `docs/demo.md` (how to open the page; how to rebuild)

**Interfaces:**
- Consumes: `benchmark.latest_path`.
- Produces: when a benchmark exists, `reference/benchmark/benchmark.json`, `reference/benchmark/model-benchmark.md`, `reference/benchmark/model-benchmark.html`, listed in the manifest's `reference.files` with SHA-256; when none exists the build continues and the manifest's reference notes `"benchmark": null`. Copies pass the existing address scan.

- [ ] **Step 1: Write failing tests**: `test_submission_copies_benchmark_when_present`, `test_submission_without_benchmark_still_builds`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement. Step 4: Run** → PASS; ruff.
- [ ] **Step 5: Update `docs/demo.md`**: "Benchmark" link in the UI header; static page path; rebuild command `uv run python -m bist_harness.eval.benchmark build runs/benchmark-<stamp> --docs`.
- [ ] **Step 6: Commit** `feat: ship the benchmark in the submission; demo note`.

### Task 6: Run the benchmark and publish the results (controller, live)

Needs the 5070 on and local Ollama up. Check free memory before starting; do not restart jobs that the OS killed for memory without checking free memory first.

- [ ] **Step 1:** `uv run python scripts/run_benchmark.py --dry-run` → seven models, two groups, no endpoint text.
- [ ] **Step 2:** start both groups in the background with the same `--run-dir runs/benchmark-<stamp>`: `--group 9b` and `--group 0p8b`.
- [ ] **Step 3:** when both finish: `uv run python -m bist_harness.eval.benchmark build runs/benchmark-<stamp> --docs`; every model `ok` (else re-run the runner — it resumes — once; a second failure stays `partial`/`not_run` and is written in the reading note).
- [ ] **Step 4:** add a hand-written Turkish "Okuma" section to the md only below the generated tables (what the numbers say; 9B and 0.8B read separately; no number that is not in the tables), re-render html (the reading note is part of the md only).
- [ ] **Step 5:** full suite `uv run pytest -q` (expect previous 3033 + new, 0 failed), ruff; rebuild submission; open `/benchmark` in the running UI and check it renders.
- [ ] **Step 6:** commit `docs: model benchmark results (K-154)`; add the run summary to the Notion night page.

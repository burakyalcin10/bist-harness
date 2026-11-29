# Trace Page and Token Breakdown Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A read-only `/trace` page in the web UI that lists every traced question from both the CLI and the UI and opens one question's details (token breakdown per model call and per tool, states, tool calls, answer), plus the same token breakdown in CLI `/trace`.

**Architecture:** One pure function (`harness/trace_tokens.token_summary`) turns a trace export into the token breakdown; the CLI renderer and the server both use it. Traces gain a `surface` label ("cli"/"ui") at record time. The server adds two GET JSON endpoints and serves a static page (`trace.html/js/css`) under the existing CSP.

**Tech Stack:** Python 3.12 stdlib HTTP server, sqlite3, Rich (CLI), vanilla JS/CSS (no libraries), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-11-29-trace-page-design.md`

## Global Constraints

- Work in worktree `C:\Users\burak\Projects\bist-harness\.worktrees\sprint-8`, branch `sprint-8-dev`. Run tools with `uv run` (`uv run pytest -q …`, `uv run ruff check …`, `uv run ruff format …`).
- TDD: the failing test first, then the code. `git add <explicit paths>` only. Every commit message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- No model endpoint address, IP, device name or tailnet suffix in any file, commit or log. A test that needs the suffix builds it as `".ts" + ".net"`.
- No cloud AI calls. The test period 2025-01-01..2026-11-13 is never re-run. Do not run the real model.
- Frozen (never edit): training data, prompts, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, `data/finetune/`. Tracing stays observation only.
- `ui/*` may change for this feature; `ui/static/app.js` is not changed.
- Every new source file starts with the docstring line `CSE-481 Engineering Economics — Educational use only. Not investment advice.` (as `cli/page.py` does); new static files carry it as a comment.
- Bash heredocs mangle backslash escapes: edit files with the Edit/Write tools, not `cat <<EOF`.
- No push, merge or tag.

## Review Focus

1. A question or answer containing markup (`<b>`, `</script>`) or Turkish letters → shown as plain text on the page, never as HTML (Task 5 test: `trace.js` has no `innerHTML`/`insertAdjacentHTML`; Task 4 test: JSON round-trips the text).
2. An older trace row stored before scrubbing that contains the endpoint address → `/api/traces` and `/api/trace` return it as `<model-endpoint>` (Task 4 test).
3. A `traces` row whose JSON is corrupt → the list skips it and the detail answers 404 `no_trace`, never 500 (Task 4 test).
4. The CLI writing to the store while the page reads it (`sqlite3.OperationalError`) → 503 `db_busy` (Task 4 test, existing pattern `test_database_busy_is_503`).
5. A research-route trace with 7 model calls and a narrow terminal → the CLI token table keeps every row and number at widths 60 and 80 (Task 3 test).

---

### Task 1: `token_summary` — the token breakdown

**Files:**
- Create: `src/bist_harness/harness/trace_tokens.py`
- Test: `tests/test_trace_tokens.py`

**Interfaces:**
- Produces: `token_summary(export: dict) -> dict | None` — input is a dict shaped like `trace_export.export_analysis` output (keys used: `calls`, `tool_calls`, `timestamps.events`). Output exactly as the spec's "The token breakdown" section: `{"calls": [...], "tools": [...], "totals": {...}}`, or `None` when `calls` is missing.
  - call row: `{"n": int (1-based), "state": str|None, "prompt": int|None, "completion": int|None, "total": int|None, "tools": [chosen tool names], "error": str|None}`
  - tool row: `{"seq": int, "state": str, "tool": str, "source": "model"|"harness"|other, "call": int|None (call n), "tokens": int|None, "shared_with": int}`
  - totals: `{"prompt": int, "completion": int, "total": int, "calls": int, "complete": bool}`

- [ ] **Step 1: Write the failing tests** in `tests/test_trace_tokens.py`, building exports as plain dicts (helper `_export(calls, tool_calls, events)`; timestamps like `"2026-11-29T19:02:20.576+00:00"`). Use the AN-d55eab1e92ba shape:
  - calls: c1 (t_end 20.576, tokens 198/43, no chosen tools), c2 (t_end 22.427, 617/138, chose `get_stock_history`, `get_index_history`), c3 (t_end 24.604, 734/151, chose `calculate_indicators`, `find_support_resistance`), c4 (t_end 27.498, 466/232, none).
  - state events in order with t: START 20.581, SELECT_UNIVERSE 20.596, LOAD_MARKET_DATA 22.566, CHECK_DATA_QUALITY 22.598, CALCULATE_TECHNICALS 24.682, BUILD_EVIDENCE 24.698, RISK_GATE 24.735, GENERATE_EXPLANATION 27.498, HUMAN_REVIEW 27.498, LOG_AND_CLOSE 27.498.
  - tool_calls: seq1 LOAD_MARKET_DATA get_stock_history model; seq2 LOAD_MARKET_DATA get_index_history model; seq3 CHECK_DATA_QUALITY check_data_quality harness; seq4 CALCULATE_TECHNICALS calculate_indicators model; seq5 CALCULATE_TECHNICALS find_support_resistance model; seq6 BUILD_EVIDENCE build_evidence_bundle harness; seq7 RISK_GATE check_data_quality harness.

  Tests and assertions:
  - `test_calls_map_to_the_state_that_follows_them`: `[c["state"] for c in s["calls"]] == ["START", "LOAD_MARKET_DATA", "CALCULATE_TECHNICALS", "GENERATE_EXPLANATION"]`; `s["calls"][1]["total"] == 755`; `s["calls"][1]["tools"] == ["get_stock_history", "get_index_history"]`.
  - `test_totals`: `s["totals"] == {"prompt": 2015, "completion": 564, "total": 2579, "calls": 4, "complete": True}`.
  - `test_tools_get_the_tokens_of_the_call_that_chose_them`: tool seq1 → `call == 2, tokens == 755, shared_with == 1`; seq4 → `call == 3, tokens == 885, shared_with == 1`; seq3 and seq6 → `source == "harness", tokens == 0, call is None, shared_with == 0`.
  - `test_unmatched_model_tool_has_no_tokens`: a model-source tool whose name no call chose → `call is None and tokens is None`.
  - `test_missing_counts_mark_the_total_incomplete`: c2 tokens `{"prompt": 617, "completion": None}` → `s["calls"][1]["total"] is None`; totals sum the known numbers: `prompt == 2015`, `completion == 426`, `total == 2441`, `complete is False`.
  - `test_error_call_has_no_tokens_and_keeps_the_error`: a call with `"error": "ReadTimeout: x"`, no `tokens`/`response` → row `prompt is None, total is None, error == "ReadTimeout: x"`, state mapped by its `t_end`; `complete is False`.
  - `test_call_after_the_last_state_takes_the_last_state` and `test_no_state_events_gives_none`.
  - `test_no_calls_key_is_none`: `token_summary({}) is None`; `test_zero_calls`: `{"calls": []}` → totals all 0, `calls == 0`, `complete is True`.
  - `test_repeated_tool_names_match_in_order`: two calls each choosing `get_stock_history`, two model tool rows with that name → first row `call == 1`, second `call == 2`.

- [ ] **Step 2: Run** `uv run pytest -q tests/test_trace_tokens.py` — expected: FAIL (module not found).
- [ ] **Step 3: Implement** `token_summary` in `src/bist_harness/harness/trace_tokens.py`. State rule: first state event (in list order, `kind == "state"`) with `t >= call["t_end"]` (string compare), else the last state event, else `None`; a call without `t_end` uses `t_start`. `totals.total = totals.prompt + totals.completion` (sums of the known numbers). Tool matching: walk model-source tool rows in `seq` order; for each, the first call (in call order) that still has an unmatched chosen entry with that name. Never raises on missing keys.
- [ ] **Step 4: Run** `uv run pytest -q tests/test_trace_tokens.py` and `uv run ruff check src/bist_harness/harness/trace_tokens.py tests/test_trace_tokens.py && uv run ruff format --check …` — expected: all pass.
- [ ] **Step 5: Commit** `git add src/bist_harness/harness/trace_tokens.py tests/test_trace_tokens.py` — `feat(trace): token breakdown per model call and per tool`.

### Task 2: Surface label on every new trace

**Files:**
- Modify: `src/bist_harness/harness/trace.py` (`TraceRecorder.__init__`, `payload`)
- Modify: `src/bist_harness/demo.py` (`run_question`)
- Modify: `src/bist_harness/trace_export.py` (`export_analysis`)
- Modify: `src/bist_harness/cli/__main__.py` (the `run` job: `surface="cli"`), `src/bist_harness/ui/__main__.py` (the `run` job: `surface="ui"`)
- Test: `tests/test_trace.py`, `tests/test_cli_main.py` or the existing test that covers the CLI job wiring (find it with `grep -rn "run_question" tests/`), and the UI equivalent

**Interfaces:**
- Produces: `TraceRecorder(secrets=None, *, surface=None)`; `SURFACES = (None, "cli", "ui")` in `trace.py`; `payload()["surface"]`; `demo.run_question(..., surface: str | None = None)`; `export_analysis(...)["surface"]` always present (`None` for old traces).

- [ ] **Step 1: Write failing tests** in `tests/test_trace.py` (use its `_run` helper, which forwards `**kw` to `run_question`):
  - `test_surface_is_recorded_and_exported`: `_run(tmp_path, surface="cli")` → `trace_export.export_analysis(conn, a.analysis_id)["surface"] == "cli"`.
  - `test_surface_defaults_to_none`: `_run(tmp_path)` → export `["surface"] is None` and `"surface" in` the export.
  - `test_old_trace_without_surface_exports_none`: after `_run`, rewrite the stored `trace_json` without the `surface` key → export `["surface"] is None`.
  - `test_unknown_surface_is_refused`: `pytest.raises(ValueError)` for `trace.TraceRecorder(surface="web")`.
  - Wiring: a test per entry point that the job passes `surface="cli"` / `surface="ui"` to `demo.run_question` (monkeypatch `demo.run_question` with a recorder of kwargs; follow how the existing tests build the CLI/UI job, or extract the job builder into a small function if none is testable — keep the change minimal).
- [ ] **Step 2: Run** the new tests — expected: FAIL.
- [ ] **Step 3: Implement** the four changes; `run_question` passes `surface` to `TraceRecorder`; `export_analysis` adds `"surface": stored.get("surface")` next to `"trace_version"`.
- [ ] **Step 4: Run** `uv run pytest -q tests/test_trace.py tests/test_demo.py tests/test_trace_export*.py tests/test_cli_*.py tests/test_ui_*.py` plus ruff — expected: pass.
- [ ] **Step 5: Commit** the touched files — `feat(trace): record whether the CLI or the UI asked`.

### Task 3: CLI — token table in `/trace`

**Files:**
- Modify: `src/bist_harness/cli/render.py` (new `token_table`, `trace_table` uses it)
- Test: `tests/test_cli_render.py`, `tests/test_cli_commands.py`

**Interfaces:**
- Consumes: `trace_tokens.token_summary(export)` (Task 1).
- Produces: `render.token_table(summary: dict) -> RenderableType`. `trace_table(trace)` signature unchanged; it inserts `token_table(summary)` between the header and the States table when `summary is not None`.

- [ ] **Step 1: Write failing tests:**
  - `test_cli_render.py::test_token_table_lists_calls_tools_and_total`: `_text(render.token_table(summary))` for the Task 1 shape (copy the dict literal or build via `token_summary`) contains `"Tokens"`, `"START"`, `"LOAD_MARKET_DATA"`, `"755"`, `"2,579"` (thousands separator), `"get_stock_history"`, `"shared by 2 tools"`, `"harness tool"`.
  - `test_token_table_marks_incomplete_totals`: `complete False` → `"≥2,441"` and `"some counts were not reported"` in the text.
  - `test_trace_table_includes_tokens_when_calls_exist` and `test_trace_table_omits_tokens_without_calls` (an export without `calls` → `"Tokens"` not in the text, rest unchanged).
  - `@pytest.mark.parametrize("width", [60, 80]) test_token_table_keeps_every_row_narrow`: a 7-call summary → every call's total and every state name present in `_text(..., width=width)`.
  - `test_cli_commands.py::test_trace_shows_tokens`: extend the `_traced` flow — after `/trace`, output contains `"Tokens"` and the stored total (compute it from `token_summary(trace_export.export_analysis(...))`).
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement** `token_table` with the existing `_table`/`_row` helpers and theme styles: calls table columns `#`, `Step`, `Tools`, `In`, `Out`, `Total` (numbers right-aligned, `f"{n:,}"`, `—` for `None`), a bold totals row; then a tools table `Seq`, `Tool`, `Step`, `Tokens` with notes `shared by N tools` (N = shared_with + 1, only when > 1) and `0 · harness tool`. Incomplete totals: `≥` prefix and a muted line `some counts were not reported`.
- [ ] **Step 4: Run** `uv run pytest -q tests/test_cli_render.py tests/test_cli_commands.py tests/test_cli_examples*.py` plus ruff — expected: pass.
- [ ] **Step 5: Commit** — `feat(cli): /trace shows tokens per model call and per tool`.

### Task 4: Server — `/api/traces`, `/api/trace`, `/trace`

**Files:**
- Modify: `src/bist_harness/trace_export.py` (new `list_traces`)
- Modify: `src/bist_harness/ui/server.py` (routes and handlers)
- Test: `tests/test_trace.py` (for `list_traces`), `tests/test_ui_server.py`

**Interfaces:**
- Consumes: `token_summary` (Task 1), `export_analysis` with `surface` (Task 2).
- Produces:
  - `trace_export.list_traces(conn, limit: int = 500) -> dict` → `{"count": N, "traces": [row, ...]}` per the spec (inner join, newest first by `analyses.created_at`, unreadable trace JSON skipped, result passed through `trace.scrub`). Row keys: `analysis_id, created_at, question, surface, model, outcome, calls, prompt, completion, total, complete`.
  - GET `/api/traces` → 200 `list_traces(conn)`.
  - GET `/api/trace?id=AN-…` → 200 `{**export_analysis(conn, id), "tokens": token_summary(export)}`; id not matching `^AN-[0-9a-f]{12}$` → 400 `bad_id`; `KeyError` or unreadable trace JSON (`ValueError`) → 404 `no_trace`; `sqlite3.OperationalError` → the existing 503 `db_busy` path.
  - GET `/trace` → `static/trace.html` bytes, `text/html`, default CSP, `no_store=True`.
  - Connections: `conn = self.server.store()` … `finally: conn.close()` as the review/replay handlers do.

- [ ] **Step 1: Write failing tests:**
  - `test_trace.py::test_list_traces_newest_first_with_totals`: two `_run` analyses in one store (second with `surface="ui"`) → `out["count"] == 2`, first row is the newer, `row["surface"] == "ui"`, `row["total"] == token_summary(export)["totals"]["total"]`, `row["model"]` equals the stored `analyses.model`.
  - `test_list_traces_caps_and_counts`: `limit=1` → `len(traces) == 1`, `count == 2`.
  - `test_list_traces_skips_corrupt_rows`: overwrite one `trace_json` with `"{"` → that id is absent, no exception.
  - `test_list_traces_scrubs_the_endpoint`: overwrite a stored question/trace with text containing `BASE` → `BASE` and `HOST` not in `json.dumps(out)`, `"<model-endpoint>"` in it.
  - `test_ui_server.py` (use `live(store=lambda: db.connect(path))` with a store prepared by `demo.run_question` on fakes, as `test_end_to_end_offline` does):
    - `test_api_traces_lists_the_store` (200, `count`, keys), `test_api_trace_detail_has_tokens` (200, `"tokens"` with `totals`, `"surface"` present),
    - `test_api_trace_bad_id_is_400` (`?id=x`, `?id=AN-ZZ`, missing id), `test_api_trace_unknown_is_404`, `test_api_trace_corrupt_is_404`,
    - `test_trace_page_is_served` (`GET /trace` → 200, `text/html`, body contains `trace.js` and `trace.css`, CSP header equals the module `CSP`),
    - `test_traces_db_busy_is_503` (store raising `sqlite3.OperationalError`),
    - `test_trace_text_round_trips`: a stored question `"<b>THYAO</b> nasıl? </script>"` comes back unchanged in `/api/traces` JSON.
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement** `list_traces` and the three routes (add `"/api/traces"`, `"/api/trace"`, `"/trace"` to `do_GET`'s table; read the query string with `urllib.parse.parse_qs` on `urlsplit(self.path).query`, as other handlers read the path). Create an empty placeholder `static/trace.html` only if Task 5 has not created it yet — prefer creating the real file in Task 5 and, here, a minimal valid page that links `/static/trace.css` and `/static/trace.js` (Task 5 fills it).
- [ ] **Step 4: Run** `uv run pytest -q tests/test_trace.py tests/test_ui_server.py tests/test_ui_*.py` plus ruff — expected: pass.
- [ ] **Step 5: Commit** — `feat(ui): trace list and detail endpoints, /trace page route`.

### Task 5: The page — `trace.html`, `trace.js`, `trace.css`, header link

**Files:**
- Create/complete: `src/bist_harness/ui/static/trace.html`, `src/bist_harness/ui/static/trace.js`, `src/bist_harness/ui/static/trace.css`
- Modify: `src/bist_harness/ui/static/index.html` (add `<a class="navlink" href="/trace">Trace</a>` right after the Benchmark link)
- Test: `tests/test_ui_server.py` (or a new `tests/test_ui_trace_page.py`)

**Interfaces:**
- Consumes: `/api/traces`, `/api/trace?id=` (Task 4), CSS tokens of `app.css` (`--navy`, `--ivory`, `--white`, `--petrol`, `--petrol-tint`, `--slate-ink`, `--border`, `--red-ink`, `--display`, `--text`, `--ease`) — `trace.html` links `/static/app.css` then `/static/trace.css`.

Page behaviour (from the spec's "Page" section): header "BIST Harness · Trace", back link to `/`, Refresh button, count line ("41 traced questions" / "500 of 812 traced questions"); list rows as `<button>` with time (`toLocaleString` short), question (one line, ellipsis, full text in `title`), surface chip (`CLI`/`UI`/`—`), total (`toLocaleString("en-US")`, `≥` prefix + `title` when incomplete); selected row `aria-current="true"`; detail: header facts (question, analysis id, model, outcome, reference date, surface, harness version), Tokens section (calls table with a bar per call: width = call total / question total, one hue `--petrol`, value labelled; totals row; tools table with "shared by N tools" / "0 · harness tool"), States, Tool calls (arguments as compact JSON, result in `<details>` when longer than 240 characters), Final answer; empty states ("No traced questions yet.", "No trace was stored for this analysis.", "Could not load the traces. Retry"); hash `#AN-…` handling per the spec. Two columns ≥ 960px, stacked below. All text via `textContent`/`createElement`; no inline styles or scripts (CSP `'self'`).

- [ ] **Step 1: Write failing tests:** `test_trace_page_assets_are_served` (`/static/trace.js` and `/static/trace.css` → 200 with JS/CSS types); `test_trace_js_never_writes_html` (file text has no `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval(`); `test_trace_html_has_no_inline_script_or_style` (no `<script>` without `src`, no `style=` attribute, no `<style>`); `test_index_links_the_trace_page` (`href="/trace"` in `index.html`); `test_trace_files_carry_the_disclaimer`.
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement** the three files and the header link. Load the `ui-ux-pro-max` skill first for the layout, table and focus-state choices within the existing tokens; load `dataviz` for the bar (thin, rounded end, value labelled, text in text inks).
- [ ] **Step 4: Run** the tests plus `uv run pytest -q tests/test_ui_*.py` and ruff — expected: pass.
- [ ] **Step 5: Browser check** (Playwright MCP): start the UI server on a free port with the real store, `--no-browser`; open `/trace`; confirm the list shows CLI and UI rows, clicking a row shows the Tokens tables with the expected total (compare with `list_traces`), `#AN-…` reload keeps the selection, an unknown hash shows the no-trace state, width 400px stacks, console has no errors. Stop the server afterwards. Screenshots only under the allowed `.playwright-mcp` folder; delete them after.
- [ ] **Step 6: Commit** — `feat(ui): trace page with the token breakdown and the header link`.

### Task 5b: LangSmith-style runs view and trace view

**Files:**
- Modify: `src/bist_harness/trace_export.py` (`list_traces` rows gain `started`, `latency_ms`)
- Modify: `src/bist_harness/ui/static/trace.html`, `trace.js`, `trace.css`
- Test: `tests/test_trace.py`, `tests/test_ui_server.py` (and any page tests Task 5 added)

**Interfaces:**
- Consumes: `/api/traces`, `/api/trace?id=` (Task 4); the export's `calls` (messages, response, params, t_start, t_end, error), `tool_calls`, `trail`, `timestamps` (`trace_start`, `analysis_end`, `events`), `tokens` (Task 1 shape; `tokens.calls[n-1]` ↔ `calls[n-1]`).
- Produces: list row keys `started` (str|None, the stored trace `t_start`) and `latency_ms` (int|None).

Requirements: the spec section "Page revision — LangSmith-style layout" (all of it).

- [ ] **Step 1: Write failing tests:** `test_list_traces_has_started_and_latency` (`started == stored t_start`, `latency_ms == round((t_end - t_start) in ms)`, `None` when `t_end` missing); page guards still pass (no `innerHTML` etc., no inline script/style); `trace.js` mentions the three tab names `Input`, `Output`, `Metadata` and the node types `LLM`, `TOOL`, `CHAIN`; a pure tree-building function in `trace.js` (exported for Node like Task 5's checks if that harness exists) builds root → RAN/FAILED states → LLM calls by `tokens.calls[i].state` and tools by `state`/`seq`, and hides NOT_APPLICABLE unless asked — test it with the AN-d55eab1e92ba shape: 4 LLM nodes under START, LOAD_MARKET_DATA, CALCULATE_TECHNICALS, GENERATE_EXPLANATION; tool nodes under their states; tool nodes have no duration.
- [ ] **Step 2: Run** — expected: FAIL.
- [ ] **Step 3: Implement** the runs table (sort, search, source filter, latency) and the trace view (tree with waterfall, keyboard navigation, detail tabs) per the spec revision.
- [ ] **Step 4: Run** `uv run pytest -q tests/test_trace.py tests/test_ui_*.py` + ruff — expected: pass.
- [ ] **Step 5: Commit** — `feat(ui): LangSmith-style runs table and trace view`.
- [ ] **Step 6: Browser check** by the controller (as Task 5 Step 5, plus: tree rows match the token table, selecting an LLM node shows its messages and tokens, a tool node shows arguments/output, keyboard navigation works).

### Task 6: Docs, decision, submission

**Files:**
- Modify: `docs/demo.md` (Trace page and `/trace` tokens), `docs/decision-log.md` (K-158, status "Bekliyor": trace page, surface label, token attribution rule, `ui/*` change scope)

- [ ] **Step 1:** Write the two doc changes.
- [ ] **Step 2:** Full suite `uv run pytest -q` — expected: 0 failures; `uv run ruff check . && uv run ruff format --check .` clean; tailnet-suffix scan `git grep -c -F "$(printf '.ts'; printf '.net')"` → no matches.
- [ ] **Step 3: Commit** the docs — `docs: trace page and token breakdown (K-158)`.
- [ ] **Step 4:** `uv run python scripts/build_submission.py` → "address scan: passed"; working tree clean.

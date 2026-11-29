# Terminal CLI (`bist`) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Claude-Code-like interactive terminal (`bist`) that does everything the web UI does: logo splash, live harness steps, evidence-tagged answer, human review, trace/evidence/replay/model/benchmark/examples/export/facts/history commands — without changing harness behaviour.

**Architecture:** New package `src/bist_harness/cli/`. It reuses the web UI's machinery unchanged: `ui.jobs.JobRunner` runs the question (same `run` function as `ui/__main__.py`, i.e. `demo.run_question` with the chosen client) and emits `state`/`call`/`done`/`error` events; the `done` event carries `ui.view.build_view(...)` (with `analysis_id`). Rich renders; prompt_toolkit reads input. All rendering functions are pure (take data, return Rich renderables) and are tested with `Console(record=True, width=..., color_system=None)`; the session takes injectable input functions so tests never need a real console.

**Tech Stack:** Python 3.12, uv, `rich`, `prompt-toolkit` (new), Pillow (already installed via matplotlib), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-11-29-terminal-cli-design.md`

## Global Constraints

- No cloud AI call. The remote address, tailnet name, IPs and device names never appear on screen, in files or logs: show source labels only ("Remote machine" / "This computer", from `ui.models.ModelChoice.source_label`).
- Do not change harness, validator, routes, prompts, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, training data, `data/finetune/`, the frozen set, the benchmark set or `HARNESS_VERSION`. Do not change web UI behaviour (`ui/*` may only be imported, not modified — except none planned).
- The CLI never writes or rewrites answer text or numbers: it renders `build_view` output and stored records only.
- Same options as the web UI: `--model`, `--today` (default `ui.labels.DEFAULT_TODAY`), `--constrained-tools`, `--lock-model`; plus `--no-color`, `--ask "QUESTION"`.
- Entry points: `[project.scripts] bist = "bist_harness.cli.__main__:main"` and `python -m bist_harness.cli`.
- New dependencies exactly: `rich` and `prompt-toolkit` (current stable versions at least two weeks old; add with `uv add`), committed `uv.lock`.
- Every new `.py` starts with `CSE-481 Engineering Economics — Educational use only. Not investment advice.`; no file may contain the tailnet suffix literal (split it like `scripts/build_submission.py:50` if ever needed).
- UI text English; answers keep the question's language (as `build_view` gives them).
- TDD; `git add <paths>`; commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; no push/merge/tag.
- Colour palette echoes the web UI (navy `#14213d`-ish, gold accent `#c9a227`-ish — take exact values from `src/bist_harness/ui/static/app.css`); `--no-color` gives plain text and the ASCII logo.

## Review Focus

1. A terminal without UTF-8 / colour (classic cmd.exe, `--no-color`, output piped): the CLI must not crash; logo falls back to ASCII; no ANSI codes in piped output. → Task 1/2 tests.
2. The model machine asleep (remote source down): splash says the model is unreachable; asking shows the harness's MODEL_UNAVAILABLE answer, not a traceback. → Task 3 test with a failing client.
3. A command before any question (`/trace`, `/replay`, `/review`, `/export` with no last analysis): a clear one-line message, no crash. → Task 4 tests.
4. `--lock-model`: `/model <src> <tag>` refused with a message; listing still works. → Task 4 test.
5. Ctrl+C during a running analysis: the session keeps waiting and shows the result (the harness holds its lock); Ctrl+C at an empty prompt clears; Ctrl+D / `/quit` exits 0. → Task 3 tests with injected KeyboardInterrupt.

---

### Task 1: Dependencies, package skeleton and the logo

**Files:**
- Modify: `pyproject.toml` (deps + `[project.scripts]`), `uv.lock`
- Create: `src/bist_harness/cli/__init__.py`, `src/bist_harness/cli/__main__.py` (stub `main(argv) -> int` that prints the splash and exits 0 for now), `src/bist_harness/cli/logo.py`, `src/bist_harness/cli/assets/logo.svg` (byte copy of `C:\Users\burak\OneDrive\Masaüstü\econproject\Bsvg.svg`)
- Test: `tests/test_cli_logo.py`

**Interfaces:**
- Produces: `logo.load_svg_shapes(path: Path) -> list[Shape]` (parses only what this SVG uses: `<svg viewBox>`, `<rect x y width height rx>` filled, `<path d stroke-width>` with commands M/L/C/H/V/Z, absolute coordinates; cubic Béziers flattened to ≥16 segments); `logo.rasterize(shapes, viewbox, *, rows: int) -> list[list[bool]]` (Pillow `ImageDraw`: filled `rounded_rectangle` for rects, `line(..., width=scaled stroke, joint="curve")` along the closed path; pixel grid height `2*rows`, width keeps aspect ratio corrected for terminal cells ≈ 2:1); `logo.half_blocks(mask) -> list[str]` (two pixel rows per text row: both on `█`, top `▀`, bottom `▄`, none space); `logo.render(rows: int = 16) -> list[str]` (cached; any exception → `ASCII_LOGO`); `logo.ASCII_LOGO: tuple[str, ...]` (hand-drawn ~9-line "B" monogram in plain ASCII).
- `cli.__main__` must be importable without prompt_toolkit touching the console (import inside functions where needed).

- [ ] **Step 1: Failing tests** — `test_svg_parser_reads_two_rects_and_one_path` (counts, viewBox `0 0 932 1107`); `test_rasterize_has_holes` (the two rect areas are filled, the area between outline and rects at the left middle is empty, outline ring present on the left edge); `test_half_blocks_maps_pixel_pairs` (2×1 masks → the four characters); `test_render_height_and_width` (`len(render(16)) == 16`, every line same length, only `█▀▄ ` characters); `test_render_falls_back_to_ascii_on_error` (monkeypatch `rasterize` to raise → `ASCII_LOGO`); `test_asset_is_the_portfolio_logo` (SHA-256 of `assets/logo.svg` equals that of the source file when it exists, else skipped); `test_entry_point_declared` (pyproject has `bist = "bist_harness.cli.__main__:main"`).
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** `uv add rich prompt-toolkit`; implement.
- [ ] **Step 4:** run → PASS; `uv run python -m bist_harness.cli --no-color` prints the ASCII logo, exit 0; ruff.
- [ ] **Step 5:** commit `feat(cli): package skeleton, entry point and the portfolio logo`.

### Task 2: Rendering (pure functions)

**Files:**
- Create: `src/bist_harness/cli/render.py`, `src/bist_harness/cli/theme.py` (palette + `Theme` for Rich, plain theme for `--no-color`)
- Test: `tests/test_cli_render.py`

**Interfaces:**
- Consumes: `logo.render`, `ui.labels.STEPS` (step titles), the `build_view` dict shape (read `ui/view.py:build_view` and `tests/test_ui_view.py` for keys: label/outcome, answer paragraphs as segments with evidence badges, headings, notices, evidence cards, steps, analysis_id), runner events (`state`, `call`, `done`, `error` — see `ui/jobs.py`).
- Produces (all return Rich renderables, no I/O):
  - `splash(info: SplashInfo) -> RenderableType`; `SplashInfo(model: str, source_label: str | None, delivered: bool, model_state: str, today: str, data_until: str | None, harness_version: str, locked: bool, color: bool)` — logo left, facts right; a yellow "Not the delivered model: <tag>" line when `delivered` is False; "Model unreachable" when `model_state == "down"`.
  - `StepBoard` — holds the 12 steps' state; `StepBoard.apply(event: dict) -> None`; `StepBoard.render(elapsed_s: float) -> RenderableType` (icons: pending ·, running spinner/›, ok ✓, refused ✗, skipped –; tool calls listed under their step with ✓/✗ and `tool_tr`).
  - `answer_panel(view: dict) -> RenderableType` — outcome label as title, paragraphs with headings bold, evidence ids as `[E3]` styled badges (text unchanged), notices list, footer "Historical evidence only; educational use".
  - `evidence_table(view: dict)`, `trace_table(trace: dict)` (from `trace_export.export_analysis` dict: per call seq, state, tool, arguments incl. date ranges, allowed/source, result_id/error), `replay_panel(payload: dict)` (MATCH green / MISMATCH red + differences), `benchmark_tables(bench: dict)` (groups separate, delivered row marked "delivered", `k / n (p%)`, timeouts column), `models_table(listing: dict, current, locked: bool)`, `examples_table(rows)`, `history_table(rows)`, `help_table(commands)`, `facts_panel(text: str)`.
- [ ] **Step 1: Failing tests** using `Console(record=True, width=120, color_system=None)` and `export_text()`: splash shows model tag, "Remote machine", reference date, no "://" or "@" or IPv4 pattern; delivered warning only when not delivered; `StepBoard` after a `state START RAN` + `call ... allowed False` shows ✓ and ✗ lines; `answer_panel` on a fixture view (build one from a stored analysis via `ui.view.build_view` — reuse the fixture approach of `tests/test_ui_view.py`) contains every answer sentence verbatim and `[E1]`; `benchmark_tables` on the real-shape json fixture (`tests/test_benchmark_report.py` helpers) marks delivered and shows timeouts; `--no-color` theme output has no ANSI escapes when rendered with `color_system=None`.
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS; ruff. **Step 5:** commit `feat(cli): Rich renderers for splash, steps, answer and tables`.

### Task 3: The session loop, question flow, review and `--ask`

**Files:**
- Create: `src/bist_harness/cli/app.py`; complete `src/bist_harness/cli/__main__.py`
- Test: `tests/test_cli_app.py`

**Interfaces:**
- Consumes: Task 2 renderers; `ui.jobs.JobRunner`, `ui.models.ModelChoice/Source/LOCAL_OLLAMA_URL`, `demo._make_client`, `demo.run_question`, `run_eval._server_call_tool`, `storage.db.connect`, `harness.session` (`_store_path`, `load`), `harness.review` (`VERDICTS`, `record_review`, `latest_review`), `ui.__main__._last_price_date` (import, don't copy), `model_card.DEPLOYED_TAG`.
- Produces:
  - `CliSession(console, *, runner, models: ModelChoice, today: str, locked: bool, store: Callable[[], sqlite3.Connection], read_line: Callable[[str], str], read_key: Callable[[str, str], str], now=time.monotonic)` with `run() -> int` (loop: read line; empty → continue; `/…` → `commands.dispatch` (Task 4; until then a stub returning "unknown command"); else `ask(text)`), `ask(question) -> dict | None` (start job, poll `runner.events` every ≤0.2 s, feed `StepBoard`, `rich.live.Live` refresh, on `done` print `answer_panel` and return the view; on `error` print the error kind/message from the event), `review_last() -> None` (keys a/m/r/s; m and r ask a reason via `read_line`; writes `review.record_review`; prints "Recorded: ACCEPT"), state: `last_view`, `history: list[dict]`.
  - KeyboardInterrupt while a job runs → print "Analysis still running…" once and keep polling; at the prompt → clear line and continue; EOFError → return 0.
  - `__main__.main(argv) -> int`: argparse (Global Constraints options); `--today` validated like the web UI; builds `ModelChoice` and `run` exactly like `ui/__main__.py` (factor nothing out of `ui/`; duplicate the ~15-line wiring with a comment pointing at the source); `--ask Q` → splash, `ask(Q)`, print answer, exit 0 (no review prompt); otherwise interactive with prompt_toolkit `PromptSession` (history file `runs/cli-history`, completer from Task 4 when present), `read_key` via a one-key prompt.
- [ ] **Step 1: Failing tests** with a fake `run(question, observer)` that emits a few `state`/`call` records and returns a stored analysis (use the same fake/teacher setup `tests/test_ui_jobs.py` or `tests/test_ui_server.py` use): `test_ask_streams_steps_and_prints_answer`; `test_review_accept_and_modify_write_the_decision_log` (reads back `latest_review`); `test_error_event_prints_message_not_traceback` (fake run raises an LLM-unavailable error → message shown, loop continues); `test_ctrl_c_during_job_keeps_waiting`; `test_ctrl_d_exits_zero`; `test_ask_flag_runs_one_question` (main with `--ask` and a monkeypatched client/run → exit 0, answer text in output); `test_bad_today_exits_2`; `test_no_address_in_output` (env with a fake remote URL containing an IPv4 and the tailnet suffix built split → none of it in recorded output).
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS; ruff. **Step 5:** commit `feat(cli): interactive session, live steps, review and --ask`.

### Task 4: Slash commands and completion

**Files:**
- Create: `src/bist_harness/cli/commands.py`
- Modify: `src/bist_harness/cli/app.py` (dispatch + completer wiring)
- Test: `tests/test_cli_commands.py`

**Interfaces:**
- Consumes: `CliSession` state; `trace_export.export_analysis(conn, analysis_id)`; `harness.replay.replay` + the web server's replay rules (replayable only when outcome != MODEL_UNAVAILABLE and a tool call exists — mirror `ui/server.py:_replay`, import `_replay_payload` if public enough, else reimplement the same fields); `eval.benchmark.latest_path(REPO_ROOT / "runs")` + json load; `scripts/build_submission.newest_examples`-equivalent: newest `runs/examples-*` folder, its `E-*.trace.json` files and `summary.md` (read-only); `demo.facts_text()`; `ModelChoice.listing()/select()`.
- Produces: `COMMANDS: dict[str, Command]` (`name`, `args_hint`, `help`, `handler(session, args: list[str]) -> None`) for `/help /trace /evidence /review /replay /model /benchmark /examples /export /facts /history /clear /quit`; `dispatch(session, line) -> bool` (False for `/quit`); `BistCompleter(session)` (prompt_toolkit `Completer`: command names after `/`; model tags after `/model <source> `; sources after `/model `; example numbers after `/examples `).
  - `/examples <n>` renders the recorded trace (question, model, calls table, final answer) — clearly titled "Recorded example (no model call)".
  - `/export [path]` default `runs/cli-exports/<analysis_id>.trace.json`; refuses paths outside the repo; prints the path.
  - `/model` with `locked` → listing only, selection refused "Model is locked for the presentation".
  - Commands needing a last analysis print "Ask a question first." when there is none.
- [ ] **Step 1: Failing tests** — one per command (happy path) + Review Focus items 3 and 4 + `test_unknown_command_suggests_help` + completer tests (`/re` → `/review`, `/replay`; `/model remote ` → tags from a fake listing).
- [ ] **Step 2:** FAIL. **Step 3:** implement. **Step 4:** PASS; ruff. **Step 5:** commit `feat(cli): slash commands and completion`.

### Task 5: Docs, decision log, submission check

**Files:**
- Modify: `docs/demo.md` ("Terminal (bist)" section: start commands incl. `--lock-model`, the command table, `--no-color`, model-machine note), `README.md` (one line), `docs/decision-log.md` (K-156: `rich` + `prompt-toolkit` added; portfolio logo copied into the package; history/export under `runs/`; "Bekliyor").
- Test: `tests/test_build_submission.py` already scans shipped code for the tailnet literal; add `test_cli_sources_pass_the_address_scan` only if not already covered by the existing shipped-code test (check first).

- [ ] **Step 1:** update docs; **Step 2:** run `uv run pytest -q tests/test_cli_*.py tests/test_build_submission.py`; ruff; **Step 3:** commit `docs: terminal CLI usage and K-156`.

### Task 6: Live check and delivery (controller)

- [ ] Full suite `uv run pytest -q -p no:cacheprovider` → 0 failed.
- [ ] Live, with the 5070 on: `uv run bist --model bist-r16-e2 --today 2026-11-28` in Windows Terminal: splash renders the logo; ask "Should I buy THYAO now?" and "ASELS son 20 günde sektörüne göre zayıf kaldı mı?"; steps stream; answer matches the web UI's for the same question; `/trace`, `/evidence`, `/replay` (MATCH), `/review` (a), `/benchmark`, `/examples 1`, `/export`, `/model` (locked run too), `/quit`. Capture a screenshot of the splash and one answer for Burak.
- [ ] `uv run bist --no-color --ask "Is THYAO in an uptrend?" | cat` — no ANSI codes, no address.
- [ ] Rebuild the submission (`uv run python scripts/build_submission.py`), address scan passes; Notion night page note.

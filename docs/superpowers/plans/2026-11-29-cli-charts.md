# CLI Charts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `/chart` in the `bist` CLI draws the web UI's charts as real images inside Windows Terminal (Sixel), with a "↗ Click to expand (full-size PNG)" hyperlink beside them and a link-only fallback elsewhere.

**Architecture:** Data comes only from existing display builders: the main price chart from `ui.series.build_series(analysis, today=...)`, evidence figures from the `chart` dicts inside `build_view(...)["cards"]` (built by `ui.charts.chart_for`; kinds listed below). `cli/charts.py` renders PNGs with matplotlib (Agg) into `runs/cli-charts/`; `cli/sixel.py` encodes a PNG as a Sixel escape sequence with Pillow; `cli/commands.py` gets `/chart`, and `cli/__main__.py` an `--images auto|sixel|link|off` option. Nothing touches the answer.

**Tech Stack:** Python 3.12, matplotlib, Pillow (both already installed), Rich (OSC 8 links via `Text(..., style=f"link {uri}")`), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-11-29-cli-charts-design.md`

## Global Constraints

- No new dependency. No cloud call. No remote address/tailnet/IP/device name in any output or file; no file contains the tailnet suffix literal.
- Charts are display data only: never change answer text, never add numbers to the answer; chart numbers come only from `build_series` / card `chart` dicts.
- Do not modify harness, `ui/*` (import only), prompts, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, training data, frozen/benchmark sets, `HARNESS_VERSION`.
- Drawable card kinds exactly: `sector_bars`, `weekday_bars`, `backtest_bars`, `quarter_reaction`, `return_pair`, `reversal_split`. Other kinds (tiles, gauge, levels, topics, quality, table) are not drawn.
- PNG paths: `runs/cli-charts/<analysis_id>-main.png` and `runs/cli-charts/<analysis_id>-<n>.png`.
- Sixel only when `--images sixel`, or `--images auto` with colour on, stdout a TTY and `WT_SESSION` set. Piped / `--no-color`: no escape sequences at all, plain path only.
- Link text exactly `↗ Click to expand (full-size PNG)`; URI `file:///` + forward-slash absolute path.
- Chart text English; palette from `cli/theme.py`; a source line under each chart: `Display data from the analysis's own tool calls · snapshot <snapshot_id>` (main chart; omit snapshot for cards if not available).
- New `.py` header `CSE-481 Engineering Economics — Educational use only. Not investment advice.`; TDD; `git add <paths>`; commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; no push/merge/tag.

## Review Focus

1. A terminal without Sixel (classic console, VS Code terminal, piped): no garbage escape text; the link/path still shown. → Task 3 tests.
2. An analysis with no chart (advice-only refusal, out-of-scope, MODEL_UNAVAILABLE): one line "No chart for this analysis." → Task 3 test.
3. Series with gaps (None values) or a single point; bars with negative values; long tickers/labels: no matplotlib crash, readable output. → Task 2 tests.
4. A huge terminal width or tiny one: image width clamped (min 320 px, max 1400 px). → Task 1/3 tests.
5. Repeated `/chart` on the same analysis: overwrites its own PNG under `runs/cli-charts/` only. → Task 3 test.

---

### Task 1: Sixel encoder

**Files:** Create `src/bist_harness/cli/sixel.py`; Test `tests/test_cli_sixel.py`

**Interfaces:**
- Produces: `encode(image: PIL.Image.Image, *, max_colors: int = 256) -> str` — returns `"\x1bPq"` + raster attributes `"1;1;W;H` + colour registers `#i;2;r;g;b` (0–100 scale) + six-pixel bands (`$` carriage return, `-` next band, run-length `!n` for runs ≥ 4) + `"\x1b\\"`; transparent/alpha flattened onto white. `encode_png(path: Path, *, width: int) -> str` — loads, scales to `width` keeping aspect, quantizes (`Image.quantize(colors=max_colors, method=Image.Quantize.MEDIANCUT)`), encodes. `clamp_width(cells: int, cell_px: int = 10) -> int` — `min(1400, max(320, cells * cell_px))`.
- [ ] Step 1 failing tests: `test_encode_frames_sequence` (starts `\x1bPq`, ends `\x1b\\`, contains `"1;1;W;H`); `test_colour_registers_scaled_to_100` (pure red → `#0;2;100;0;0`); `test_band_count` (12-px-high image → exactly one `-` between two bands); `test_run_length` (a 10-px uniform row uses `!10`); `test_alpha_flattened_to_white`; `test_clamp_width`.
- [ ] Step 2 FAIL → Step 3 implement → Step 4 PASS + ruff → Step 5 commit `feat(cli): small Sixel encoder`.

### Task 2: Chart PNGs

**Files:** Create `src/bist_harness/cli/charts.py`; Test `tests/test_cli_charts.py`

**Interfaces:**
- Consumes: `ui.series.build_series` output (read `ui/series.py` `_shape` for keys: variant, title, ticker, dates/index, lines with role, markers, rsi, note, snapshot_id) and card chart dicts (read `ui/charts.py` builders for the six drawable kinds and their fields); palette `cli.theme`.
- Produces: `drawable_cards(view: dict) -> list[tuple[int, dict]]` (1-based card position among drawable kinds, chart dict); `main_png(series: dict, path: Path) -> Path`; `card_png(chart: dict, path: Path) -> Path` (dispatch by kind; raises `ValueError` for non-drawable kinds); figure size 9×4.5 in at 120 dpi (main chart with an RSI subplot when `rsi` present, height 6 in); markers annotated; source line at the bottom; matplotlib `Agg` backend set inside the module without affecting other code (use `matplotlib.figure.Figure` + `FigureCanvasAgg`, not pyplot global state).
- [ ] Step 1 failing tests (tmp paths): main chart from a realistic series dict built by calling `build_series` on a stored analysis fixture (reuse the fixtures of `tests/test_ui_series.py`) → PNG exists, size > 10 KB, decodes with Pillow; each of the six card kinds from fixtures built by `ui.charts.chart_for` (reuse `tests/test_ui_charts.py` fixtures) → PNG; series with None gaps and a single point → no exception; negative bars → no exception; `card_png` on a tile kind → `ValueError`; `drawable_cards` numbering skips non-drawable kinds.
- [ ] Step 2 FAIL → 3 implement → 4 PASS + ruff → 5 commit `feat(cli): chart PNGs from the web UI's display data`.

### Task 3: `/chart`, `--images`, link, docs

**Files:** Modify `src/bist_harness/cli/commands.py`, `src/bist_harness/cli/__main__.py`, `src/bist_harness/cli/app.py` (session attribute `images`; hint line after the answer panel when a chart exists), `docs/demo.md`, `docs/decision-log.md` (K-157, Bekliyor); Test `tests/test_cli_chart_command.py`

**Interfaces:**
- Consumes: Task 1 `encode_png`, `clamp_width`; Task 2 `main_png`, `card_png`, `drawable_cards`; `ui.series.build_series`; `session.load`.
- Produces: `/chart` (main chart), `/chart <n>` (drawable card n), `/chart list` (table: n, kind, title), `/chart open` (opens the last drawn PNG with `os.startfile`; on non-Windows `webbrowser.open(uri)`); completion after `/chart ` offers `list`, `open` and the drawable numbers; `--images auto|sixel|link|off` (default auto; `off` → `/chart` still writes the PNG and prints the path, never Sixel); hint `/chart to see the chart` under the answer when `build_series` returns a chart or a drawable card exists (computed once per answer; failure → no hint, no traceback).
- Output per chart: Sixel (when allowed) printed raw to the real stdout (bypassing Rich wrapping — `console.file.write` + flush), then a line with the OSC 8 link text exactly `↗ Click to expand (full-size PNG)` and the dim relative path; in plain mode only `Chart saved: runs/cli-charts/<file>`.
- K-157: the CLI draws charts from the web UI's display builders; Sixel in Windows Terminal; PNGs under runs/cli-charts; no new dependency.
- [ ] Step 1 failing tests (recorded console; monkeypatch env `WT_SESSION` and isatty): Sixel sent only in auto+TTY+WT_SESSION or `sixel`; never in piped/`--no-color`/`off`; link text and `file:///` URI present in colour mode; plain path in piped mode; no chart → "No chart for this analysis."; `/chart 9` out of range → one line; `/chart list`; no analysis → "No analysis yet. Ask a question first."; `/chart open` calls a monkeypatched opener with the last PNG; repeated `/chart` overwrites the same file; hint appears only when a chart exists; completer offers `list`, `open`, numbers.
- [ ] Step 2 FAIL → 3 implement → 4 PASS (`uv run pytest -q tests/test_cli_*.py`) + ruff → 5 update demo.md + K-157 → 6 commit `feat(cli): /chart with Sixel images and click-to-expand`.

### Task 4: Live check (controller)

- [ ] Full suite 0 failed; rebuild the submission (address scan passes).
- [ ] Ask Burak to try in Windows Terminal: `bist`, a question, `/chart`, Ctrl+click the link.

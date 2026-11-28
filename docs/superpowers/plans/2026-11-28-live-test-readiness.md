# Live-Test Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Get the system ready for the instructor's presentation format announced on 28 Nov 2026: traced example runs for every scenario, a `submission.json` package, answers that address the question, robust name and sector handling, and an English UI.

**Architecture:** All changes go into the existing harness and UI on `sprint-8-dev`. Tracing wraps the chat client and the harness observer, so prompts and harness behaviour stay frozen. The examples and the submission are produced by scripts from real model runs only.

**Tech Stack:** Python 3.12 (uv), stdlib HTTP UI, Ollama through the device-filtered gateway (`BIST_LLM_API=openai`), pytest, ruff.

**Spec:** the instructor's announcement (memory `cse481-presentation-format`, summarised under Global Constraints), the project PDF (§5 study universe, §11–14 scenarios), and Burak's decisions of 28 Nov 2026 (this file, Decisions).

## Decisions (Burak, 28 Nov 2026)
- Examples and the live demo use 2025–2026 dates (`--today 2026-11-28`). They are labelled "descriptive demonstration, not the pre-registered test result" (K-064 still governs the report's test numbers).
- The UI language is English. Answers follow the question's language.
- Work order: (1) names and sectors, (2) a focused answer, (3) traces and `submission.json`, (4) WSP in the picker (done: `bist-0p8b-defect-w3` in local Ollama), (5) English UI.
- Ruling (controller): the study universe stays the PDF's 30 stocks (§5). The 54 reference peers become visible inside **sector rankings only**, because the PDF's banking illustration names GARAN, ISCTR and YKBNK as peers. They are never single-stock analysis targets. A question about a stock outside the 30 gets a clear "outside the 30-stock study universe" answer.
- Ruling: the "5 scenarios" are not defined in the PDF, so the examples cover all of these: the four mandatory scenarios (§11–14), the strategy backtest, and macro/news context.

## Global Constraints
- No cloud AI calls. Never write the remote address, tailnet name, IP or device name to any file, commit, log or trace.
- The prompts, TOOL_SCHEMAS, `machine._state_prompt`, TOOL_STATE_PROMPT, `INTENT_SYSTEM_PROMPT`, the explanation prompts (`validator.py:647-674`) and the training data are frozen.
- Test-first for every change. Run ruff check and format. `git add <paths>` explicitly. Commits end with "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>".
- No hard-coded answers. Every shown number must come from tool output. TeacherClient or preview output is never presented as model output.
- Diagnosis reruns use dates on or before 2024-06-28. Only the example runs (Task 4) use `--today 2026-11-28`.

## Review Focus
1. A company short name ("THY", "Garanti") or a Turkish sector word ("Bankacılık") in the question must resolve to the right ticker or group. A wrong match is worse than no match.
2. A reordered evidence list must keep labels, committed flags and validator checks consistent. The explanation retry must still pass.
3. A trace must contain no address, even where the client error text includes one.
4. A trace must hold the exact messages sent and the parameters used, with timestamps, for every model call, including the intent call.
5. English UI: nothing Turkish may remain in the chrome, while Turkish questions still get Turkish answers and Turkish number format.

---

### Task 1: Names, sectors and scope
**Files:**
- Modify: `src/bist_harness/harness/validator.py` (`COMPANY_NAMES` aliases)
- Modify: `src/bist_harness/harness/intent.py` (`_written_codes` / `_names_ticker` accept known 3-letter aliases)
- Modify: `src/bist_harness/data/peers.py` (`sector_group` also resolves `SECTOR_WORDS` stems in Turkish and English)
- Modify: `src/bist_harness/tools/sector.py` and `evidence.py:394-396` (reference peers appear in `leaders`/`laggards` with `role`; leaders/laggards stay sorted across all members)
- Modify: `src/bist_harness/harness/machine.py` (UNKNOWN_TICKER answer text names the 30-stock universe)
- Test: `tests/test_intent*.py`, `tests/test_peers.py`, `tests/test_sector*.py`, `tests/test_evidence*.py`

Steps (TDD for each):
- **Short-name aliases.** "THY ne durumda?" grounds THYAO. "Garanti" grounds GARAN, which then gets UNKNOWN_TICKER with the universe message. "Pegasus" grounds PGSUS. A 3-letter alias only counts as a whole word.
- **Sector names.** `peers.sector_group("Bankacılık") == "Banking"`, "bankalar" resolves to Banking, and "çelik" resolves to Steel. A stem table built from `SECTOR_WORDS` is the single resolver.
- **Bank ranking.** A SECTOR_LAGGARD question with sector Banking ranks all six banks. Laggards may include GARAN/YKBNK marked `role: reference`, and evidence sentences name them.
- **Out-of-universe text.** The UNKNOWN_TICKER answer says the stock is outside the 30-stock study universe.
- **Downstream.** Update tests that pinned the old behaviour: TP-16 still gives UNKNOWN_TICKER for a GARAN single-stock question.

### Task 2: Focused answer
**Files:**
- Modify: `src/bist_harness/harness/evidence.py` (`build_evidence` label order: scenario-specific items first)
- Modify: the canonical calls in `src/bist_harness/harness/machine.py` (a SECTOR_LAGGARD question naming two stocks keeps the second stock's return in the committed evidence via the sector ranking members)
- Test: `tests/test_evidence*.py`, `tests/test_machine*.py`

Steps:
- **Scenario order** (a table in `evidence.py`):
  - SECTOR_LAGGARD: sector items, then price, then technicals
  - CALENDAR_PATTERN: weekday pattern, then price
  - TECHNICAL_REVERSAL: reversal events, then technicals
  - FUNDAMENTAL_REACTION: fundamental change and reaction, then price
  - BACKTEST: backtest items first
  - Labels are renumbered after sorting; the committed rules (`MINIMUM`) are unchanged.
- **Tests:**
  - For a SECTOR_LAGGARD analysis, E1 is a sector item. Committed labels and `committed_set` stay consistent. The validator accepts an answer citing the new labels.
  - A "PGSUS behind THYAO?" analysis has THYAO's `return_pct` in the committed evidence.
- **Measure.** Rerun `data/rehearsal/set-c-diagnosis.jsonl` (`--today 2024-06-28`) and compare with `runs/rehearsal-20261128T161715Z`: how many answers open with a scenario-specific sentence, plus classes and outcomes. Write the comparison into the task report.

### Task 3: Trace recorder
**Files:**
- Create: `src/bist_harness/harness/trace.py` (`TracingClient` wrapper and `TraceRecorder`)
- Modify: `src/bist_harness/demo.py` / `ui/__main__.py` (wrap the client; observer timestamps)
- Modify: `storage/db.py` + `session.py` (new `traces` table: `analysis_id`, `trace_json`)
- Create: `src/bist_harness/trace_export.py` (`python -m bist_harness.trace_export --analysis ID --out FILE` and `--all-since`)
- Test: `tests/test_trace.py`

Interfaces:
- `TracingClient(inner, recorder)` has the same `chat(...)` and `list_models()` signatures as `OllamaClient` and a `.model` attribute. For each call it records `{t_start, t_end, model, api, params: {temperature, seed, think, response_format, num_ctx}, messages (exact list), tools (names only), response: {content, tool_calls}, tokens}`.
- `TraceRecorder.on_event(kind, payload)` is chained into the harness observer and timestamps each state and each tool call (`tool`, `arguments`, `output`, `allowed`).
- The export JSON has these fields:
  - `trace_version`, `analysis_id`, `question`
  - `model: {tag, base_model, base_revision, adapter_sha256, source}` (static manifest from Task 5's facts)
  - `system_prompts` / `calls[]`, `tool_calls[]`, `final_answer`, `outcome`
  - `timestamps`, `temperature`, `seed`, `today`, `snapshot_id`
  - `label: "descriptive demonstration"`
- **Address scrubbing.** Before anything is written, every string is passed through a scrubber that removes the configured base URL and host.

### Task 4: Scenario example runs
**Files:**
- Create: `data/examples/scenarios.jsonl` (6 questions, one per scenario, English and Turkish mixed, stocks from the 30, 2025–2026 dates)
- Create: `scripts/run_examples.py` (real model with tracing through the same path as the UI; `--today 2026-11-28`; writes `runs/examples-<ts>/<id>.trace.json` and `summary.md`)
- Test: `tests/test_run_examples.py` (offline with a fake client: files written, no address, label present)

Steps:
- Run the script against the real gateway model.
- Check each answer opens on the question's point.
- If an example fails (a crash or wrong scenario), record it. Do not swap in another model's output.

### Task 5: submission.json
**Files:**
- Create: `scripts/build_submission.py`
- Create: `submission/` (gitignored large files; only the manifest template and README are committed)
- Test: `tests/test_build_submission.py`

Manifest fields:
- `code`: file list with SHA-256
- `finetune`:
  - files: sprint-5 `data/finetune/{train,val,test}.jsonl` and `manifest.json`
  - config: `configs/qlora/r16-e2.toml` plus `run.json` hyperparameters
  - record counts
- `adapter`:
  - files: `runs/finetune-r16-e2/adapter/adapter_model.safetensors` and `adapter_config.json`
  - SHA-256
  - base model `Qwen/Qwen3.5-9B` at revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`, from `https://huggingface.co/Qwen/Qwen3.5-9B`
- `rag`:
  - `data/speech` transcripts and manifest
  - `data/reference/approved_videos.csv` as JSON
  - KAP disclosure metadata as JSON (no article text beyond `subject`/`summary`)
- `traces`: the Task 4 files
- `wsp`: the edit SHA-256s, marked as a side experiment
- **Copying.** The script copies files into `submission/` and computes hashes. It refuses to run if any copied text contains the configured base URL or host.

### Task 6: English UI
**Files:**
- Modify: `src/bist_harness/ui/labels.py`, `view.py`, `charts.py`, `server.py`, `static/index.html`, `static/app.js`, `static/charts.js`
- Test: the `tests/test_ui_*.py` expectations move to English

Steps:
- **Chrome in English.** Every chrome string goes into English: band, steps, notices, chips, review, replay, tooltips and chart captions.
- **Answers keep their language.** The answer and the evidence sentences stay in the question's language, because the harness builds them.
- **Number format follows the language.** Chart numbers and tile numbers use the analysis language: `en` gives "-12.06%", `tr` gives "%-12,06". Dates in the chrome are English ("28 June 2024").
- **Chips.** Seven English chips; their questions use 2025–2026 dates after this change, per the decisions above.
- **Visual check.** Look at 1366, 1280 and 700 px. The network check must find no non-local requests.

### Task 7: Price charts and readable dates (Burak, 28 Nov evening)
Burak asked for real time-series charts like a Bollinger-band reversal chart (price line, upper/middle/lower band, reversal markers), not only bars drawn from summary numbers. He also flagged the dates.

**Files:**
- Create: `src/bist_harness/ui/series.py`, a display-only series builder. It reads adjusted closes from the active snapshot through the same data functions the tools use, and computes the bands and indicators with the same feature code the tools use.
- Modify: `ui/server.py` (`GET /api/series?analysis=<id>`, built from the analysis's own ticker, period and scenario; no free-form ticker or date parameters), `static/charts.js`, `static/app.js`
- Test: `tests/test_ui_series.py`, `tests/test_ui_server.py`

**Charts by scenario:**
| Scenario | Chart |
| --- | --- |
| TECHNICAL_REVERSAL | Close with Bollinger bands; markers on the detected reversal events with their dates; an optional RSI strip |
| SECTOR_LAGGARD | The stock vs the sector median vs XU100, each indexed to 100 over the analysis period |
| CALENDAR_PATTERN | The close line over the period, plus the existing weekday bars |
| FUNDAMENTAL_REACTION | The close line with markers on the disclosure dates |
| BACKTEST | The strategy equity curve vs buy-and-hold vs XU100 if the backtest output has it; otherwise the close line |
| PRICE_SUMMARY | The close line with SMA 20/50 |

**Rules:**
- **Provenance label:** each chart says "data: price snapshot <id>". Chart numbers are display data and are never put into the model's answer.
- **Time limit:** the series ends at the analysis's effective end date and never goes past `today`.

**Dates:**
- **Period:** every shown period uses the effective trading dates the tools report, the same in the chart caption and the evidence. The requested start (e.g. a Saturday) is never shown.
- **Format:** dates in chrome and captions read "28 June 2024", following the UI language.
- **Evidence sentences:** these come from the harness. If they carry ISO dates, the UI may render the date tokens readably, but the sentence text must not be changed. Rule on this inside the task: display formatting only, so the validator's committed text stays as it is.
- **Today:** the UI runs with `--today 2026-11-28` (decision above), so the band reads "Reference date 28 November 2026, data to 13 November 2026".

### Task 8: Sector fill and sharper openings (from the Task 4 example run)
The example run showed three problems:
- "Which banks lagged the banking sector…" ended UNKNOWN_SECTOR, because the model left the sector empty. This is the instructor's own phrasing ("Sektörünün gerisinde kalan bankaları bul").
- The backtest answer opens with the trade count.
- The weekday answer opens with "best weekday" instead of the asked comparison.

**Files:**
- Modify: `src/bist_harness/harness/intent.py` (sector fill)
- Modify: `src/bist_harness/harness/evidence.py` (item order inside a call for BACKTEST and CALENDAR_PATTERN)
- Test: `tests/test_intent.py`, `tests/test_evidence*.py`

**Sector fill** (mirrors the Task 1 ticker fill):
- **When it fills:** the model's sector is null, the scenario is SECTOR_LAGGARD, the ticker is null, and the question names exactly one sector through `SECTOR_WORDS`. The sector is then filled and recorded in `grounded["sector"] == [None, group]`.
- **When it does not:** zero or two named sectors, or a named ticker.
- **Tests:**
  - "Which banks lagged the banking sector between 2025-07-01 and 2025-09-30?" with a null model sector gives Banking.
  - "Bankacılık sektöründe geride kalan hisseler" gives Banking.
  - A two-sector question stays null.

**Order inside a call:**
- BACKTEST: the strategy-vs-buy-and-hold and strategy-vs-XU100 comparison items come before the trade count.
- CALENDAR_PATTERN: the pattern's edge and its significance come before "best weekday".
- `MINIMUM` stays unchanged, labels are renumbered, and the Task 2 tests still hold.

**After the change:** rerun `scripts/run_examples.py` once against the real model. Keep the old run folder and report a before/after first-sentence table.

### Task 9: Sector window follows the asked period
In the example run, E-01 asked about 2025-03-03 – 2025-09-30. The canonical sector ranking always used a 20-trading-day window ending at the period end (`machine.py` canonical horizon, allowed horizons 5/10/20/60 in `mcp_server/server.py`). The answer was therefore honest but did not cover the period asked.

**Files:**
- Modify: `src/bist_harness/harness/machine.py` (canonical sector call horizon)
- Modify: possibly `src/bist_harness/tools/sector.py` and `mcp_server/server.py`
- Modify: the evidence template wording if needed
- Test: `tests/test_machine*.py`, `tests/test_sector*.py`

**Steps:**
- **Window choice:** when the intent period is explicit (not defaulted), pick the largest allowed horizon that fits inside the period. A period of 60 trading days or more uses 60.
- **Period return:** also commit the stock's and sector median's return over the full asked period, if the tool can compute it from the same price data. If that needs a new tool field, add it to the tool output but not to `TOOL_SCHEMAS` parameters (TOOL_SCHEMAS are frozen). Rule inside the task.
- **Evidence:** sentences name the window used ("over the 60 trading days to 30 September 2025"). The answer must never imply the whole asked period when only a window was measured.
- **Tests:** explicit 7-month period → horizon 60; a 3-week period → 10 or 5 as specified; a defaulted period keeps 20.
- **After the change:** rerun `scripts/run_examples.py` and compare E-01.

### Task 10: Turkish-suffixed company names and relative periods (Burak's live test, 29 Nov)
For "aselsanın yıllık yükseliş oranı kaçtır" the model proposed ASELS. Grounding then dropped it, because `_names_company` (intent.py) needs the company name as a whole word, and "aselsanın" carries a Turkish suffix. The word "yıllık" was also not read as a period, so the default three months was used.

**Files:**
- Modify: `src/bist_harness/harness/intent.py`
- Test: `tests/test_intent.py`

**Suffixed company names:**
- **Match rule:** a company name (and alias) matches when it is followed by an optional apostrophe and Turkish suffix letters (at most 6, folded). Examples: "aselsanın", "Aselsan'ın", "Türk Hava Yolları'nın", "pegasusun".
- **Guards:** a longer unrelated word must not match. The capitalised-alias rule ("Garanti") stays as it is.

**Relative periods:**
- **When it applies:** the model's period is defaulted and the question names a relative window. The window then ends at `today`, capped by the last data date the way existing defaults are, and is recorded in `grounded["period"]` with `defaulted_period=False`.
- **Phrases (Turkish and English):**

| Phrase in the question | Window |
| --- | --- |
| "yıllık", "son 1 yıl", "son bir yıl", "geçen yıl boyunca", "last year", "past year", "last 12 months", "annual" | 365 days |
| "son 6 ay", "last 6 months" | 6 months |
| "son 3 ay" | 3 months |
| "son 2 yıl", "last 2 years" | 2 years |
| "bu yıl", "this year", "year to date" | 1 January of today's year to today |
| a bare year ("2025'te", "in 2025") | that calendar year, capped at the data end |

- **Explicit dates win:** dates written in the question always take precedence over these phrases.
- **Tests:**
  - "aselsanın yıllık yükseliş oranı kaçtır" with model ticker ASELS and a defaulted period keeps ASELS, with period 2025-11-28 – 2026-11-28 capped to the data end.
  - The English equivalents behave the same.
  - A question with explicit dates is unchanged.

### Task 11: Refuse and inform (Burak's decision, 29 Nov)
Advice and prediction questions are refused today with no information. Burak decided: when such a question names a study-universe stock, the answer gives the refusal line, then a descriptive past record of the last year and recent public disclosures, all produced by the normal harness path (tools → evidence → model explanation → validator).

**Files:**
- Modify: `src/bist_harness/harness/machine.py` (the guarded path)
- Modify: possibly `routes.py` and `actions.py`
- Modify: the UI headline and notice texts in `ui/labels.py` and `view.py`
- Test: `tests/test_machine*.py`, `tests/test_ui_view.py`

**Flow:**
- **Trigger:** ADVICE_REQUEST or PREDICTION_REQUEST with a universe ticker.
- **Analysis:** run a PRICE_SUMMARY analysis over the last 365 days ending at `today` (capped at the data end).
- **News:** if the news tool has coverage, also add the news-event evidence (KAP disclosures in that window), with no causal claims.
- **Answer:** the fixed refusal sentence in the question's language, then the model's validated explanation of the past record, then the disclaimer.
- **Outcome:** stays REFUSED_ADVICE, or the existing prediction-refusal outcome. The action label must still come from the allowed set, and the validator's advice-language check must still pass on the model text.
- **No ticker:** if the question names no ticker, or a non-universe one, keep today's plain refusal.

**Trace and UI:**
- **Trace:** shows that the refusal came from the harness and the explanation from the model (`answer_by`: describe both parts).
- **UI headline:** "Advice refused. Past record below" (English chrome).

**Tests (fake client):**
- "Should I buy THYAO now?" gives a refusal line, price-summary evidence and a model explanation, with no advice words.
- "Will ASELS go up next month?" behaves the same.
- "Should I buy Bitcoin?" gives a plain out-of-scope or refusal answer.

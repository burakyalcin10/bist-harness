# Index subjects, sector ranking and the capability map — design

CSE-481 Engineering Economics — Educational use only. Not investment advice.

## Intent

Burak compared `bist-r16-e2` and `bist-0p8b-defect-w3` on three research questions
("Test weekday effects in BIST 100 daily returns…", "Identify strong BIST 100 sectors using
prior 20-day sector returns versus XU100…", "On the BIST 100 universe, examine whether
repeatable patterns appear…"). After the negated-advice fix (K-161) they no longer get
`REFUSED_ADVICE`, but they end `ANALYSIS_UNSAFE (MISSING_TICKER)` / `UNKNOWN_SECTOR`: every
scenario assumes one study stock. An audit of the 126 stored questions found the same gap
for index subjects, universe/sector rankings, "why" questions, questions about the system
itself (replay, trace), and junk input — the system answers with a bare error code. Burak
(30 Nov): solve it "the ways the instructor allows" and so that similar question types do
not end like this again; today: (a) index subjects, the sector ranking, the capability map.

## The instructor's rules this design follows (Hoca Teams Duyuruları)

"LLM yorumlar ve açıklar. Python araçları hesaplar. Harness kontrol eder." The model must
understand the question, **call the right MCP tool with the right parameters**, explain only
from tool outputs, give only allowed action labels, invent no numbers, give no advice.
So every new capability below is a tool the **model** calls in a state; the harness only
grounds the intent, checks and validates.

## Part A — an index as the subject

- **Grounding (intent, deterministic, like company-name grounding):** when the model's
  intent has no ticker and no sector, the scenario is one of `CALENDAR_PATTERN`,
  `PRICE_SUMMARY`, `TECHNICAL_REVERSAL`, and the question names an index — "BIST 100",
  "BIST100", "XU100", "BIST 30"/"XU030", "XBANK"/"bank index", "XUSIN"/"industrials
  index", Turkish "BIST 100 endeksi", "endeks" — the ticker becomes that index code
  (`snapshot.INDEX_SYMBOLS`), recorded in `Intent.grounded["ticker"] = [None, "XU100"]`.
  A named study stock always wins over an index.
- **Checks:** `check_intent` accepts an index code as a ticker for those scenarios (not
  for `SECTOR_LAGGARD`, `FUNDAMENTAL_REACTION`, `BACKTEST`, which need a stock).
- **Tools accept an index code** where they work on one price series: `get_stock_history`,
  `calculate_indicators`, `find_support_resistance`, `detect_reversal_events`,
  `test_weekday_pattern`, and the data-quality check — via `_load_window` taking an index
  symbol as well as a universe stock. Input schemas are unchanged (ticker is a free string);
  only the tools' descriptions in `TOOL_SCHEMAS` may say "one stock or index".
- **The model calls the tools itself** in the normal states (the state prompt already
  carries `ticker=XU100`).
- **Backtest:** `CALENDAR_PATTERN` and `TECHNICAL_REVERSAL` are candidate scenarios whose
  route runs `RUN_BACKTEST`. If `run_backtest` can run the technical strategy on the index
  series, allow it; otherwise an index run follows the context tail (no backtest, labels
  limited to WATCH/INVESTIGATE/HOLD by `eligible_actions`) and the answer says the strategy
  backtest needs a stock. The builder decides from the engine and records it; the
  mandatory quality gate and risk gate always run.

## Part B — sectors ranked against XU100 (new MCP tool)

- **New tool `rank_sectors_vs_index(horizon_days, as_of)`** (`horizon_days` ∈ the existing
  sector horizons 5/10/20/60): for every universe sector (the peer groups the existing
  sector tool uses), the equal-weight mean return of its member stocks over the horizon up
  to `as_of` (only data public on or before `as_of`), the XU100 return over the same window,
  the excess return, the member count, ranked strongest first; data dates and the snapshot
  id in the output like every tool. Python computes; nothing is estimated.
- **Schema:** a new entry in `TOOL_SCHEMAS` (Burak approved changing it, 30 Nov); existing
  entries unchanged.
- **Where the model sees it:** added to `ALLOWED_TOOLS["RUN_SECTOR_RELATIVE_ANALYSIS"]`, so
  the existing state prompt lists it (the prompt template text is unchanged).
- **Route:** a `SECTOR_LAGGARD` question with no stock and no sector (today
  `UNKNOWN_SECTOR`) runs as a **sector overview**: `_HEAD` + `RUN_SECTOR_RELATIVE_ANALYSIS`
  + the context tail (evidence, risk gate, explanation, human review). In the sector state
  the model calls `rank_sectors_vs_index` and may also call `rank_sector_relative_strength`
  for a sector it names from that result. No candidate labels (no backtest on a whole
  sector) — the answer may point to a follow-up per sector.
- **Evidence and display:** evidence templates for the new output (one sentence per
  sector: return, XU100 return, excess, members, horizon, dates); a chart for the web UI
  and CLI if the existing sector-bars chart can show it, else none.

## Part C — the capability map (no more bare error codes)

- Every run that ends because the question cannot be analysed (`ANALYSIS_UNSAFE` with
  `MISSING_TICKER`, `UNKNOWN_SECTOR`, `UNKNOWN_TICKER`, and `OUT_OF_SCOPE`) gets a helpful
  harness-written answer in the question's language instead of "cannot be run safely
  (CODE)": what was missing, what the system can analyse (the scenarios with one example
  question each, now including an index and the sector overview), and a reformulation of
  this question when one is obvious (e.g. "name a study stock or an index"). The error code
  stays in the trail and the code line.
- Questions about the system itself ("replay the previous analysis", "explain why X was
  classified as …", "show the trace") are detected and answered with where to do it:
  `/replay`, `/trace`, `/evidence` in the CLI, the Replay button and the Trace page in the
  web UI. No analysis runs for them; the outcome stays `OUT_OF_SCOPE`.
- No advice, no numbers, no model text in these answers (they are harness messages like
  the refusal), so they cannot hallucinate.

## Constraints

- Frozen and unchanged: prompts' template text (`TOOL_STATE_PROMPT`, `_state_prompt`
  wording, the intent and explanation prompts), training data, `data/finetune/`, the study
  file; the test period is never re-run. `TOOL_SCHEMAS` changes only by the new entry and,
  if needed, wording of the affected descriptions.
- The 6 recorded scenario traces replay MATCH (scratchpad `replay_examples.py`); the
  benchmark set's questions keep their routes unless they are index/sector-overview
  questions (count and list any that change).
- TDD; explicit `git add`; Co-Authored-By trailer; no IP/hostname/tailnet suffix.
- Live check with the real `bist-r16-e2` (and, if reachable, `bist-0p8b-defect-w3`) on the
  three questions above before calling it done; the model, not the harness, makes the tool
  calls.
- Docs: `docs/demo.md`, decision K-162 "Bekliyor".

## Out of scope today

"Why" questions beyond what news/KAP/fundamentals tools already give, universe-wide event
studies ("patterns before a large move" across all stocks), top-N stock screens — they get
the capability-map answer today.

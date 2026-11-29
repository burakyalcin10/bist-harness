# Trace page and token breakdown — design

CSE-481 Engineering Economics — Educational use only. Not investment advice.

## Intent

Burak wants to see, for every question, which steps and tools the system used and how many
model tokens each one cost, plus the question's total. "Global" means one place that lists the
questions asked from **both** surfaces — the `bist` terminal CLI and the web UI — and opens the
details of any one of them on click. The CLI has no history of its own; there `/trace` keeps
showing the last question, now with the same token breakdown.

## Goals

1. A separate **Trace** page at `/trace` in the web UI (like `/benchmark`), linked from the main
   page header next to "Benchmark".
2. The page lists every traced analysis in the shared store, newest first: time, question,
   surface (`CLI` / `UI` / `—`), model, outcome, total tokens. A "Refresh" button reloads the
   list so questions asked from the CLI while the page is open appear.
3. Clicking a row shows that analysis's details: the token breakdown (below), then what the
   CLI `/trace` already shows (header facts, states, tool calls with arguments and results,
   final answer). The selected analysis is in the URL hash (`/trace#AN-…`) so it can be linked
   and survives a reload.
4. CLI `/trace` shows the same token breakdown for the last question.
5. From now on each trace records which surface asked it.

## Non-goals

- No history inside the CLI (`/trace` stays "last question").
- No change to prompts, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`, training
  data or harness decisions. Tracing stays observation only.
- No backfill of the surface for old traces (they show `—`).
- No change to the main page's `app.js` flow (only the header link in `index.html`).
- No deleting or editing traces from the page; it is read-only.

## Anti-goals

- An invented per-tool number. A model call's tokens are never split between the tools it
  chose; shared cost is shown as shared.
- Any model endpoint address on the page or in an API response (the export is scrubbed today;
  the list endpoint must be too).

## What the data already gives (verified on the store, 41 traced of 90 analyses)

- CLI and UI both run questions through `demo.run_question`, which wraps the client in
  `harness.trace.TracingClient` and saves one `traces` row per analysis in the same
  `data/harness.sqlite`.
- Every recorded model call has `tokens: {"prompt": int|None, "completion": int|None}`,
  `t_start`, `t_end`, `tools` (offered) and `response.tool_calls` (chosen).
- Tokens are spent only by model calls. Each harness step sends a fresh system+user prompt;
  tool outputs are never appended as tool messages. Harness tools (`source == "harness"`, e.g.
  `check_data_quality`, `build_evidence_bundle`) cost 0 model tokens.

## The token breakdown (one pure function, used by both surfaces)

`harness.trace_tokens.token_summary(export: dict) -> dict` (new module), input = the dict from
`trace_export.export_analysis`. Output:

```
{
  "calls": [ {"n": 1, "state": "START", "prompt": 198, "completion": 43, "total": 241,
              "tools": [], "error": None}, ... ],
  "tools": [ {"seq": 1, "state": "LOAD_MARKET_DATA", "tool": "get_stock_history",
              "source": "model", "call": 2, "tokens": 755, "shared_with": 1}, ...
             {"seq": 3, "tool": "check_data_quality", "source": "harness", "call": None,
              "tokens": 0, "shared_with": 0} ],
  "totals": {"prompt": 2015, "completion": 564, "total": 2579, "calls": 4,
             "complete": True}
}
```

Rules:

- **Call → state:** a call belongs to the first `state` event (in event order) whose `t` is
  at or after the call's `t_end`; if there is none, the last state event; if there are no state
  events, `None`. (Verified: maps the four calls of AN-d55eab1e92ba to START,
  LOAD_MARKET_DATA, CALCULATE_TECHNICALS, GENERATE_EXPLANATION.) Timestamps are the ISO strings
  the recorder writes, compared as strings (same format and zone).
- **Tool → call:** model-source tool calls are matched, in `seq` order, to the chosen
  `response.tool_calls` of the model calls, in call order, by tool name (first unmatched
  chosen call with that name). `tokens` = that call's total; `shared_with` = number of other
  tools that call chose. Unmatched model-source tools: `call: None`, `tokens: None`.
  Harness-source tools: `tokens: 0`.
- **Missing counts:** a `None` prompt or completion makes that call's total `None`;
  `totals` sums the known numbers and sets `complete: False`. A call with `error` has no
  tokens (`None`) and keeps its error text; it maps to a state by its `t_end` like any call.
  Zero model calls → totals 0, `complete: True`.
- **Tolerant input:** missing `calls`, `tokens`, `t_end`, `response` or `timestamps.events`
  never raise; the function returns what it can (an export with no `calls` key returns
  `None`, meaning "no token data", and the surfaces omit the token section).
- **Checked on the store (29 Nov):** the state rule maps all 117 recorded calls in the 41
  traces; every call that chose tools lands on the state where those tools ran; two states
  had more than one call and both mapped correctly.

## Surface label

- `TraceRecorder(secrets=None, *, surface: str | None = None)`; `payload()` adds
  `"surface"`. Allowed values: `None`, `"cli"`, `"ui"`; anything else raises `ValueError`.
- `demo.run_question(..., surface: str | None = None)` (keyword-only, like its other
  options) passes it on. The CLI job passes `"cli"`, the UI job `"ui"`; scripts and evals
  pass nothing.
- `trace_export.export_analysis` always writes the `surface` key (missing in an old trace →
  `None`).

## Web UI

Server (`ui/server.py`), GET only, read-only, same CSP (`'self'` scripts and styles, no
inline):

- `/trace` → `static/trace.html`.
- `/api/traces` → `{"count": N, "traces": [row, ...]}`: `traces` joined (inner) to
  `analyses`, newest first by `analyses.created_at`, at most 500 rows; `count` is the number
  of joined rows before the cap. Each row: `analysis_id, created_at, question, surface,
  model` (the `analyses.model` string, e.g. `bist-r16-e2`), `outcome, calls, prompt,
  completion, total, complete` (the `totals` of `token_summary`). A row whose trace JSON
  cannot be read is skipped. Scrubbed with `trace.scrub`.
- `/api/trace?id=AN-…` → `export_analysis(...)` plus `"tokens": token_summary(...)`.
  `id` must match `^AN-[0-9a-f]{12}$` → else 400 `bad_id`; unknown or untraced → 404
  `no_trace`. Database busy → existing 503 `db_busy`.

Page (`static/trace.html`, `static/trace.js`, `static/trace.css`; reuses `app.css` tokens and
font so it looks like the main page):

- Header: "BIST Harness · Trace", link back to `/`, "Refresh" button, a count line
  ("41 traced questions", or "500 of 812 traced questions" when capped).
- List (left column on wide screens, on top when narrow): time (local, short), question
  (one line, ellipsis), surface chip, total tokens (tabular numerals; a partial total shows
  as "≥2,015" with a title explaining that some counts were not reported). Keyboard: rows
  are buttons; the selected row is marked with `aria-current`.
- Hash: on load and on `hashchange`, an `#AN-…` id fetches its detail even when it is not
  in the listed rows; an unknown or malformed id shows the "no trace" state and no row is
  marked.
- Detail: header facts; **Tokens** — the calls table with a thin horizontal bar per call
  (share of the question's total, one hue, value labelled), a totals row, then the tools table
  ("2 tools share this call", "0 · harness tool"); then states, tool calls (arguments and a
  short result), final answer. Long results are collapsed with `<details>`.
- Empty states: no traces yet; an analysis without a trace; a failed request (one line, retry).
- Text is rendered with `textContent` only (questions and answers are user/model text).

## Page revision — LangSmith-style layout (Burak, 29 Nov 2026)

Burak asked for the page to follow the layout and way of working of the LangSmith trace UI.
This section supersedes the page layout above (list + detail columns); the endpoints, the
token rules and the hash behaviour stay. Only the layout and interaction are borrowed — no
LangSmith name, logo, icons or colours.

**Runs view** (`/trace`, no hash): a dense full-width table, one row per traced question,
sticky header, row hover, click or Enter opens the trace view. Columns: Question (one line,
ellipsis, full text in `title`), Source (`CLI`/`UI`/`—`), Outcome, Model, Started (local
date and time), Latency (seconds, one decimal), Tokens (≥ prefix when incomplete). Columns
sort on header click (aria-sort); a search box above filters by question text; a Source
filter (All / CLI / UI); Refresh; the count line ("41 runs", "500 of 812 runs").
`list_traces` rows gain `started` (the trace's `t_start`) and `latency_ms` (`t_end` −
`t_start` of the stored trace, `None` when either is missing).

**Trace view** (`/trace#AN-…`): a "← All runs" link, the question as the title with
outcome/source/model/latency/tokens chips, then two panes (stacked below 960px):

- **Left — run tree with waterfall.** Root node "Analysis" (whole trace) → one node per
  state in `trail` order (RAN/FAILED shown; NOT_APPLICABLE hidden behind a "Show skipped
  steps" toggle) → under each state its model calls (`token_summary.calls` with that
  state, in order) and its tool calls (`tool_calls` with that state, by `seq`). Each row:
  expand/collapse caret, a type chip (`CHAIN` for root/state, `LLM`, `TOOL`; tool chip also
  says `harness` when `source == "harness"`), name, latency, tokens (LLM and roll-ups for
  root/state), and a waterfall bar on a shared time axis from the trace start to its end.
  Timing: root = `timestamps.trace_start`..`timestamps.analysis_end`; a state runs from the
  previous state event's `t` (or trace start) to its own event `t`; an LLM call from its
  `t_start` to `t_end`; a tool call has only its `t`, so it is drawn as a point (never an
  invented duration). Rows are buttons; Up/Down move, Left/Right collapse/expand, Enter
  selects; the selected row has `aria-selected` and a petrol left border.
- **Right — selected node.** Tabs **Input / Output / Metadata** (root also **Tokens**):
  - LLM: Input = the call's messages as role-labelled blocks (system collapsed when long);
    Output = response content plus the chosen tool calls with arguments, or the error;
    Metadata = model, api, params (temperature, seed, num_ctx, think, response_format),
    tools offered, started, latency, tokens in/out/total.
  - Tool: Input = arguments (and the model's original arguments when the harness adjusted
    them); Output = the output as pretty JSON in a scrollable block; Metadata = source,
    allowed, state, seq, time, and the tokens of the model call that chose it ("shared by N
    tools" / "0 · harness tool").
  - State: Output = status and detail (`key: value` text); Metadata = duration and child
    counts.
  - Root: Input = question; Output = final answer; Metadata = analysis id, model, outcome,
    reference date, snapshot, harness version, source, answer by; Tokens = the calls table
    with share bars and the per-tool table (as before).
  The root is selected when the trace opens.

**Look:** light neutral ground, white panels, thin grey borders, 13–14px Instrument Sans,
a monospace stack for numbers, ids and JSON, petrol for selection and bars. All text via
`textContent`; CSP unchanged; works at 400px.

## CLI

`render.token_table(summary) -> RenderableType`: calls table (#, step, tools, in, out, total)
with a totals row, then the tools table, using the existing table helpers and themes; plain
mode gets the same rows without colour. `trace_table(trace)` keeps its signature and
computes `token_summary(trace)` itself, printing the token section between the header and
the states; when the summary is `None` (no `calls`, e.g. an older recorded example) the
section is left out. So `/trace` and `/examples` (recorded `E-n.trace.json`) both get it
with no caller change, and the `/examples` malformed-record guard is unchanged.

## Constraints

- TDD; explicit `git add <paths>`; commits end with the Co-Authored-By trailer.
- No endpoint address, tailnet suffix, IP or device name in any file, commit or log; split the
  tailnet suffix literal if a test needs it.
- Test period is never re-run; no cloud AI calls.
- Frozen: training data, prompts, `TOOL_SCHEMAS`, `machine._state_prompt`,
  `TOOL_STATE_PROMPT`, `data/finetune/`.
- `ui/*` may now be changed for this feature (Burak's request, 29 Nov 2026); `app.js` is left
  as it is.
- Docs: `docs/demo.md` (Trace page, `/trace` tokens) and a decision K-158 marked "Bekliyor".
- Submission rebuilt and the address scan passed after the last commit; no push, merge or
  tag without asking.

## Approaches considered

- **A — separate `/trace` page (chosen by Burak).** Mirrors `/benchmark`; leaves the main
  page's large `app.js` untouched, so the presentation flow is not at risk.
- B — a tab inside the main page. More integrated, but needs `app.js` changes.
- C — a static HTML export written by the CLI. No live list, not a tab; rejected.

## Left to the builder

Exact CSS within the existing tokens, the bar's width scale, how many result characters show
before collapsing, and the order of facts in the detail header.

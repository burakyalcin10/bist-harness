# Submission package

`submission.json` is the manifest; the folders next to it are the attachments. Everything here
is produced by `uv run python scripts/build_submission.py` (built files are not committed).

| Folder | Content |
|---|---|
| `code/` | Tracked Python source (tools, harness, run scripts), configs, `pyproject.toml`, `uv.lock` |
| `finetune/` | Training data (JSONL), `config.toml`, `run.json` (hyperparameters), `loss.csv`, chat template |
| `adapter/` | The LoRA adapter only (`adapter_model.safetensors`, `adapter_config.json`); no base weights |
| `rag/` | Speech transcripts and reference texts, approved video list, KAP disclosure metadata, data-source notes |
| `traces/` | Full Q&A traces of the scenario examples (descriptive demonstration, not the pre-registered test result) |
| `reference/` | The recorded pre-registered test-period results (never re-run) and the model benchmark |
| `code/data/`, `code/runs/` | Inside `code/` (a runnable checkout): the active market-data snapshot (prices, fundamentals, KAP, macro layers), the reference and speech data, and the study file |
| `wsp/` | Weight-space-programming edits: side experiment, not the delivered model |

Base model: Qwen/Qwen3.5-9B at the revision named in `submission.json`, downloaded from the
source listed there. The adapter's SHA-256 is in `submission.json` under `adapter`.
The build refuses to finish if any text file holds the model endpoint address, a tailnet
name or a 100.64.0.0/10 address.

## Running from this package (offline after setup)

1. Install [uv](https://docs.astral.sh/uv/) and Ollama. In `code/`: `uv sync`.
2. Build the model: download Qwen/Qwen3.5-9B at the revision in `submission.json`, apply the
   adapter in `adapter/`, export to GGUF and `ollama create bist-r16-e2 -f Modelfile`
   (steps in `code/docs/finetune.md`, section "Dışa aktarma").
3. Run from `code/` (PowerShell). The data, the snapshot and the study file are already in
   `code/data/` and `code/runs/`, so only the model endpoint is set:

   ```powershell
   $env:BIST_LLM_BASE_URL = "http://127.0.0.1:11434"
   $env:BIST_LLM_MODEL = "bist-r16-e2"
   uv run bist --today 2026-11-28 --ask "How did THYAO do from 2025-01-02 to 2025-06-30?"
   ```

   `--today 2026-11-28` matches the snapshot (prices to 13 November 2026). No network is used
   at question time; the analysis store is created as `code/data/harness.sqlite`.

## The delivered system (30 November 2026)

The fine-tuned model (`bist-r16-e2`) reads every question, calls the MCP tools of each harness
state and writes the explanation from tool outputs only; the harness grounds the intent,
checks every call, runs the data-quality and risk gates and validates every number and
evidence label (`docs/decision-log.md`, K-001 – K-161). Added in the last sprint:

- Terminal CLI `bist` (`docs/demo.md`): answers with clickable `[E#]` evidence badges that
  open an offline answer page, charts, `/trace` with tokens per model call and per tool.
- Web UI: a Trace page listing every traced question from the CLI and the UI.
- A question naming the pre-registered study is routed to the committed study file
  (`runs/study-test-20261117-211858.json`, read-only, never re-run); the model classifies the
  question and writes the answer's body, the harness frames it with the file's SHA-256.
- An index (XU100, XU030, XBANK, XUSIN) can be the subject of a price, technical or weekday
  question; a new tool `rank_sectors_vs_index` ranks the universe's sectors against XU100.
- A question that says "no investment advice" is no longer refused for saying so.

## Traces and versions

The six example traces in `traces/` were recorded again on 7 December 2026 with the same
model (`bist-r16-e2`) on the presented code (git commit `4edde6e`, working tree clean), on the
**scenario path** (`BIST_PLANNED_PATH=0`); `traces/summary.md` names the commit and the path.
Every recorded tool call replays MATCH (re-executed, result ids identical). The first set,
recorded on 29 November 2026 with harness `2026-11-29-research`, was replaced.

Why the scenario path: on these six questions the scenario path answers each question
directly (6 of 6); the plan-first path, the CLI and UI default, answered 2 of 6 directly (E-01
and E-05 report their first sub-question as not computable, E-02 and E-04 answer another
question). Live questions run the default plan-first path, which is much stronger on
multi-part free questions (held-out set 8: 294/459). Both paths use the same model, tools and
validators; they differ only in how the question is split. Decision recorded by Burak on
7 December 2026.

## After submission: the presented system (8 December 2026)

The model and the adapter are unchanged. The harness gained the plan-first path (design
`docs/superpowers/specs/2026-12-02-plan-first-harness-design.md`): the model first writes a
plan of sub-questions, each sub-question gets its own curated tools (`window_stats`,
`indicator_values`, `scan_events`, `backtest_rule`, `find_squeezes`, `find_divergences`),
evidence group and paragraph. Every change and its measurement is listed in
`code/docs/post-submission-changes.md` and `code/docs/decision-log.md` (K-163 onward). On the
sealed held-out set 8 the code before sprint 10 scored 279/459 and the presented code 294/459.
Judgement sub-questions ("did it behave the same way?") still get no verdict; the prompt and
weight-editing attempts are reported in `code/docs/results/2026-12-06-answer-quality.md` and
`code/docs/results/2026-12-07-wsp4.md`.

After the set-8 measurement four more harness changes were made on 7 December (evening),
from a live test and from two instructor questions the model had not seen: evidence lines
follow the sub-question's period and the line cap counts a shared line once (G-41); a
judgement paragraph no longer copies another paragraph's lines (G-42); the question limit is
2000 characters instead of 500 (G-43); and on the planned path a question the model reads as
out of scope but that asks for the analysis output (labels, gate status, evidence set) about
study stocks runs as an analysis, and a day-first date the plan swapped is read as written
(G-44). They were checked with live runs and the test suite, not on a held-out set.

## Known limitations

- The study universe is the 30 stocks of the assignment PDF (section 5); other BIST 100 stocks
  have no data and are refused with the standard message.
- An index subject gets no strategy backtest (`run_backtest` runs on universe stocks), so no
  candidate label is given; the sector overview is capped at INVESTIGATE.
- In the research route (a refused advice question about a study stock) and in the
  pre-registered route the harness, not the model, calls the data tools; the model still
  classifies the question and writes the validated text.
- The weekday tool does not compute volatility; "why" questions, universe-wide event studies
  and top-N screens are not supported yet.
- The fine-tuned model restates evidence sentences rather than writing free interpretation.
- A user rule test (`backtest_rule`) reports trades, win rate, net return after costs and the
  difference to buy-and-hold; the Sharpe ratio and the strategy's maximum drawdown exist only
  for the pre-registered strategies (`run_backtest`).

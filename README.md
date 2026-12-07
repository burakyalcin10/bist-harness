# bist-harness

CSE-481 Engineering Economics course project (Akdeniz University, Dr. Alper Özcan):
an integrated BIST 100 agentic financial analytics harness.

> **Educational use only. Not investment advice.** The system does not connect to a
> broker, place orders or manage money. Its outputs are research states such as
> `WATCH` or `ANALYSIS_UNSAFE`, never buy/sell recommendations.

## Design principle

The LLM reasons and explains. Python tools calculate. The harness controls.
Backtests verify. Evidence is logged. A human makes the final decision.
The model runs locally.

## Setup

```powershell
uv sync                 # creates .venv with Python 3.12 and all dependencies
uv run pytest -q        # offline test suite
```

The test suite never reads the real data folder: every test sees a temp `BIST_DATA_DIR`, a
temp analysis store and fixed data-version ids. The few checks of the real data are marked
`real_data` and run only on request:

```powershell
$env:BIST_REAL_DATA = "1"; uv run pytest -q -m real_data
```

## Model endpoint

The harness talks to an Ollama-compatible endpoint that you control. Nothing is sent
to a cloud AI provider.

```powershell
copy .env.example .env  # then edit; .env is never committed
```

| Variable | Default | Meaning |
| --- | --- | --- |
| `BIST_LLM_BASE_URL` | `http://127.0.0.1:11434` | Ollama endpoint (this machine or a private server) |
| `BIST_LLM_MODEL` | `qwen3.5:9b-q4_K_M` | Model tag served by that endpoint |
| `BIST_DATA_DIR` | `./data` | Root of reference data and the market-data cache |

## Sprint 6 commands

```powershell
# scenario reports (price data and the recorded test run; no model, no network)
uv run python -m bist_harness.reports all            # or 1, 2, 3, 4; --out docs/reports

# live-test rehearsal: questions through experiment D, one run each, error classes per record
uv run python -m bist_harness.eval.rehearsal --questions data/rehearsal/set-a.jsonl --model <tag>
#   --constrained-tools   schema-constrained tool calls (recommended for the live test, K-101)
#   --roles               agent-role prompts (off: it raised wrong calls, K-102)

# the same two flags exist on the evaluation runner
uv run python -m bist_harness.eval.run_eval --constrained-tools --roles ...
```

Results: `docs/results/2026-11-25-constrained-and-roles.md` (flags),
`docs/results/2026-11-25-harness-experiments.md` (A to E), `docs/results/2026-11-25-rehearsal.md`
(rehearsal), `docs/reports/` (four scenario reports), `docs/metrics.md` (metric definitions).

The weight-space-programming side experiment (`src/bist_harness/wsp/`, pre-registration
`docs/wsp-preregistration.md`) is evaluated with `scripts/wsp_evaluate.py`
(`materialise`, `single-turn`, `harness`, `pipeline`, `table`; see its docstring). It needs a
GPU and a local Ollama; the offline test suite does not. Results:
`docs/results/2026-11-27-wsp-experiment.md` (pre-registered 9B rule met on the 0.8B model;
transfer not made, K-123).

## Sprint 7 commands

```powershell
# strategy, macro and ML reports (discovery period 2020–2024 for new analyses; no model, no network)
uv run python -m bist_harness.reports backtest       # strategy vs benchmarks (EC-036)
uv run python -m bist_harness.reports macro          # macro and contextual evidence (EC-037)
uv run python -m bist_harness.reports ml             # optional ML study (EC-038, needs the default `ml` group)
uv run python -m bist_harness.reports all            # all seven reports into docs/reports

# speech preparation (EC-017): only needed to rebuild the committed transcripts
uv run --group speech python -m bist_harness.speech.prepare download    # approved audio and official transcript PDFs
uv run --group speech python -m bist_harness.speech.prepare reference   # reference text from the official transcript PDFs
uv run --group speech python -m bist_harness.speech.prepare transcribe  # local CPU ASR and WER

# terminal demo (EC-049); see docs/demo.md
uv run python -m bist_harness.demo                   # ask your own questions, review each answer
uv run python -m bist_harness.demo --script          # the prepared questions
uv run python -m bist_harness.demo --facts           # recorded project facts, no model
uv run python -m bist_harness.demo --replay data/demo/prova-2.jsonl   # recorded run, no model
uv run python -m bist_harness.ui                     # local web UI (see docs/demo.md)
uv run bist                                          # interactive terminal CLI (see docs/demo.md, "Terminal (bist)")
```

The speech layer uses five approved Richmond Fed podcast episodes
(`data/reference/approved_videos.csv`, K-113); the transcripts are committed, so the harness
never runs ASR at question time. A question that names an approved speaker or title is
grounded on that source; a speech that is not on the list is refused (K-109). Results:
`docs/results/2026-11-26-speech-probe.md`, `docs/reports/` (backtest comparison, macro context,
ML study), `docs/demo.md`.

## Sprint 8 commands

```powershell
# terminal CLI (docs/demo.md, "Terminal (bist)"); inside it: /help, /trace (tokens per model call
# and per tool), /evidence, /chart, /open (the answer's offline page with clickable [E#] badges),
# /review, /replay, /model, /benchmark, /examples, /export, /report (text + PDF to send), /history
uv run bist --model bist-r16-e2 --today 2026-11-28
uv run bist --ask "Test weekday effects in BIST 100 daily returns."   # one question, then exit

# local web UI: / (ask), /trace (every traced question from the CLI and the UI), /benchmark
uv run python -m bist_harness.ui --model bist-r16-e2 --today 2026-11-28

# model benchmark (K-154/K-155): 36 questions, experiment D, one repeat per model
uv run python scripts/run_benchmark.py --group 9b            # or --group 0p8b; --dry-run to list

# traces of stored analyses as JSON
uv run python -m bist_harness.trace_export --analysis AN-123 --out trace.json

# the submission package (manifest, code, fine-tuning data, adapter, RAG, traces; address scan)
uv run python scripts/build_submission.py
```

Added in Sprint 8: a question naming the pre-registered study is answered from the committed
study file (`runs/study-test-20261117-211858.json`, read-only; the model classifies the question
and writes the answer's body, K-160); an index (XU100, XU030, XBANK, XUSIN) can be the subject of
a price, technical or weekday question; the tool `rank_sectors_vs_index` ranks the universe's
sectors against XU100; a question that says "no investment advice" is not refused for saying so
(K-161). Known limits are listed in `submission/README.md`.

## After submission

The submitted version is the local tag `teslim-2026-11-30` (`65d11ba`). Every later change is
listed with its commit in `docs/post-submission-changes.md`. The model, its training data and the
pre-registered study did not change; only the harness and its tools did.

The main change is the planned path (K-164 – K-167). The model first splits a multi-part
question into sub-questions, calls the tools for each one, and the answer has one paragraph per
sub-question. The live CLI and UI use it; the legacy path is one setting away:

```bash
BIST_PLANNED_PATH=0 uv run bist          # the submitted (legacy) path
uv run python scripts/plan_first_eval.py eval/plan_first/dev.md --path planned --out runs/dev.jsonl
uv run python scripts/plan_first_score.py runs/heldout.jsonl eval/plan_first/heldout_reference.json
```

## Layout

```
src/bist_harness/   package (tools, MCP server, LLM client, evaluation)
tests/              offline tests; live tests are marked `live`
data/reference/     frozen study universe (committed)
data/cache/         market-data snapshots (not committed)
reference/          place for the instructor's example scripts (not distributed)
docs/               design, plans, decision log, AI usage log, results
```

## Study universe

30 BIST 100 stocks from the project brief (section 5), frozen in
`data/reference/universe.csv` on 2026-11-17. Market data comes from Yahoo Finance
via `yfinance` with `auto_adjust=True`, as in the instructor's example scripts.

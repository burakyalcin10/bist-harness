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

This branch has no speech pipeline: `get_speech_features` returns `NOT_IMPLEMENTED` and no
audio or ASR result is part of the harness (EC-017 is open, K-106).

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

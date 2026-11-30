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

The six example traces in `traces/` were recorded on 29 November 2026 with harness
`2026-11-29-research`; `harness_version` in `submission.json` is the delivered harness
(`2026-11-30-preregistered-model`). The later changes touch other question types; the
examples' tool calls replay MATCH on the delivered code (every recorded call re-executed,
result ids identical).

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

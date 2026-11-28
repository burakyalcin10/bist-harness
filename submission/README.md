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
| `wsp/` | Weight-space-programming edits: side experiment, not the delivered model |

Base model: Qwen/Qwen3.5-9B at the revision named in `submission.json`, downloaded from the
source listed there. The adapter's SHA-256 is in `submission.json` under `adapter`.
The build refuses to finish if any text file holds the model endpoint address, a tailnet
name or a 100.64.0.0/10 address.

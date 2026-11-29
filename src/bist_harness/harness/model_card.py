"""Static facts about the deployed model, for traces and the submission package.

Only the deployed fine-tune (``bist-r16-e2``) gets base-model and training facts. Any other
tag (the base model, other adapters, the local WSP model) is reported by tag alone, with the
base and adapter facts ``None`` rather than a claim copied from the deployed model.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from bist_harness.config import Settings
from bist_harness.harness import machine

DEPLOYED_TAG = "bist-r16-e2"
BASE_MODEL = "Qwen/Qwen3.5-9B"
BASE_REVISION = "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
SOURCE = "https://huggingface.co/Qwen/Qwen3.5-9B"
# From runs/finetune-r16-e2/run.json (sprint-5 worktree).
METHOD = {"name": "QLoRA", "rank": 16, "alpha": 32, "learning_rate": 2e-4, "epochs": 2}
ADAPTER_FILE = "adapter_model.safetensors"
_HASHES: dict[tuple[str, int, int], str] = {}  # (path, mtime, size) -> sha256


def adapter_sha256(adapter_dir: str | Path | None = None) -> str | None:
    """SHA-256 of the adapter weights, or ``None`` if the file is not there."""
    folder = adapter_dir if adapter_dir is not None else Settings.from_env().adapter_dir
    if not folder:
        return None
    path = Path(folder) / ADAPTER_FILE
    if not path.is_file():
        return None
    info = path.stat()
    key = (str(path.resolve()), info.st_mtime_ns, info.st_size)
    if key not in _HASHES:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        _HASHES[key] = digest.hexdigest()
    return _HASHES[key]


def model_card(tag: str | None, adapter_dir: str | Path | None = None) -> dict:
    """``{tag, harness_version, base_model, ...}`` for a model tag (harness version always)."""
    if tag != DEPLOYED_TAG:
        return {
            "tag": tag,
            "harness_version": machine.HARNESS_VERSION,
            "base_model": None,
            "base_revision": None,
            "adapter_sha256": None,
            "source": None,
            "method": None,
        }
    return {
        "tag": tag,
        "harness_version": machine.HARNESS_VERSION,
        "base_model": BASE_MODEL,
        "base_revision": BASE_REVISION,
        "adapter_sha256": adapter_sha256(adapter_dir),
        "source": SOURCE,
        "method": dict(METHOD),
    }

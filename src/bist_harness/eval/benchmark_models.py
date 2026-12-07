"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The seven-model lineup of the presentation benchmark (K-154), in two groups: the 9B models
served by the remote GPU and the 0.8B models served by this computer's Ollama. Tags only;
no address is kept here.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelEntry:
    tag: str
    group: str
    source: str
    role: str
    delivered: bool = False
    planned: bool = False  # run_eval --planned: the plan-first path the CLI and UI run


GROUPS: dict[str, str] = {
    "9b": "9B models (remote RTX 5070)",
    "0p8b": "0.8B models (this computer) — WSP compared within this family",
}

MODELS: tuple[ModelEntry, ...] = (
    ModelEntry("bist-r16-e2", "9b", "remote", "delivered", True),
    ModelEntry("bist-r16-e2", "9b", "remote", "plan-first path", True, True),
    ModelEntry("bist-r32-e3", "9b", "remote", "fine-tuned (r32)"),
    ModelEntry("bist-base-9b", "9b", "remote", "control"),
    ModelEntry("qwen3.5:9b-q4_K_M", "9b", "remote", "ready-made"),
    ModelEntry("bist-0p8b-base", "0p8b", "local", "B0 base"),
    ModelEntry("bist-0p8b-r16", "0p8b", "local", "L LoRA"),
    ModelEntry("bist-0p8b-defect-w3", "0p8b", "local", "W3 WSP"),
)


def model_dir(tag: str) -> str:
    """Directory name for a model tag: ``:`` and ``/`` become ``-``."""
    return tag.replace(":", "-").replace("/", "-")


def entry_dir(entry: ModelEntry) -> str:
    """Directory of one lineup row: the tag's, with ``-planned`` for the plan-first row."""
    return model_dir(entry.tag) + ("-planned" if entry.planned else "")

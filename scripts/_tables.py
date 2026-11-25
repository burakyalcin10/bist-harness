"""Shared helpers of the Sprint 5 and Sprint 6 table scripts (finetune_compare.py,
harness_experiments.py): loading records and small formatting functions.

A re-run of some questions goes into a newer ``eval-*`` directory under the same model
folder; its records replace the earlier ones with the same (experiment, question, repeat).
"""

from __future__ import annotations

import glob
import json
from pathlib import Path

from bist_harness.eval.metrics import explanation_fallback


def load(root: Path, model: str) -> list[dict]:
    paths = sorted(glob.glob(str(root / model / "eval-*" / "records.jsonl")))
    if not paths:
        raise SystemExit(f"no records for {model}")
    records = []
    for path in paths:  # a later directory (a re-run) replaces the same (experiment, id, repeat)
        for line in open(path, encoding="utf-8"):
            records.append(json.loads(line))
    latest: dict[tuple, dict] = {}
    for r in records:
        latest[(r["experiment"], r["question_id"], r["repeat"])] = r
    return list(latest.values())


def explanation_step(record: dict) -> dict | None:
    for t in record["trail"]:
        if t["state"] == "GENERATE_EXPLANATION" and t.get("status") == "RAN":
            return t.get("detail") or {}
    return None


def acceptance(records: list[dict]) -> tuple[int, int]:
    by_model = sum(1 for r in records if r["answer_by"] == "model")
    fallbacks = sum(1 for r in records if explanation_fallback(r))
    return by_model, by_model + fallbacks


def pct(a: int, b: int) -> str:
    return f"{a} / {b} ({100 * a / b:.1f}%)" if b else "—"


def num(x) -> str:
    return "—" if x is None else (f"{x:.3f}" if isinstance(x, float) else str(x))

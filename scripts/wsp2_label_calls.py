"""Dump the model's condition calls of the practice runs for hand labels (WSP-2, Task 2).

Practice runs only: dev and held-out sets 1-4 (planned path). Set 5 and set 6 are measurement
sets and never enter the labels. Each distinct (question, call) is one row, with what the
detector says; ``label`` and ``note`` are filled in by hand.

    uv run python scripts/wsp2_label_calls.py [--out eval/wsp2/condition_labels.csv]
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
from pathlib import Path

from bist_harness.wsp.conditions import _call_defects, _Unevaluable, harness_frames

# Every planned-path run of dev and sets 1-4 (several harness versions: more calls to label).
# heldout5-8 are measurement sets (WSP-2, WSP-3) and never enter practice.
EXCLUDED = ("legacy", "unavailable", "exp_", "heldout5", "heldout6", "heldout7", "heldout8")


def practice_files() -> list[str]:
    found = sorted(glob.glob("runs/plan-first-*/*.jsonl"))
    return [p for p in found if not any(x in os.path.basename(p) for x in EXCLUDED)]


CONDITION_TOOLS = ("scan_events", "backtest_rule")
CONDITION_KINDS = ("EVENTS", "PATTERN", "LABEL", "BACKTEST")


def rows(paths):
    seen = set()
    for path in paths:
        for line in open(path, encoding="utf-8"):
            record = json.loads(line)
            asks = " | ".join(
                f"{s['id']}: {s['ask']}"
                for s in (record.get("plan") or {}).get("subquestions") or []
                if s["kind"] in CONDITION_KINDS
            )
            for call in record.get("model_calls") or []:
                if call["tool"] not in CONDITION_TOOLS:
                    continue
                key = (record["question"], json.dumps(call["arguments"], sort_keys=True))
                if key in seen:
                    continue
                seen.add(key)
                args = call["arguments"]
                try:
                    found = sorted(_call_defects(call["tool"], dict(args), harness_frames))
                    detector = ",".join(found) or "ok"
                except _Unevaluable as exc:
                    detector = f"unevaluable: {exc}"
                yield {
                    "call_id": f"C{len(seen):03d}",
                    "file": os.path.basename(path),
                    "question_id": record["id"],
                    "tool": call["tool"],
                    "ticker": args.get("ticker"),
                    "conditions": json.dumps(args.get("conditions"), ensure_ascii=False),
                    "match": args.get("match"),
                    "exit": json.dumps(args.get("exit_conditions"), ensure_ascii=False)
                    if args.get("exit_conditions")
                    else "",
                    "asks": asks,
                    "detector": detector,
                    "label": "",
                    "note": "",
                }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="eval/wsp2/condition_labels.csv")
    parser.add_argument("--force", action="store_true", help="overwrite a labelled table")
    args = parser.parse_args(argv)
    if Path(args.out).exists() and not args.force:
        with Path(args.out).open(encoding="utf-8") as handle:
            if any(row.get("label") for row in csv.DictReader(handle)):
                parser.error(f"{args.out} has hand labels; --force to overwrite")
    paths = practice_files()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    table = list(rows(paths))
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(table[0]))
        writer.writeheader()
        writer.writerows(table)
    print(f"{len(table)} calls from {len(paths)} files -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

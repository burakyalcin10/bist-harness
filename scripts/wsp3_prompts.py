"""Write the WSP-3 turn prompts of a set of planned runs to JSONL (plan Task 3).

    uv run python scripts/wsp3_prompts.py practice --out runs/wsp3/practice.jsonl
    uv run python scripts/wsp3_prompts.py runs/wsp3/heldout8_teslim.jsonl \
        --out runs/wsp3/sealed8.jsonl

``practice`` is every planned-path run of dev and sets 1-4 (``wsp2_label_calls.practice_files``,
which leaves out sets 5-8) and the condition-heavy Antigravity practice runs
(``runs/wsp3/practice_agy.jsonl``); otherwise the named run files. Prompts with the same
messages are written once. Each prompt's ``reference`` carries the record's plan, intent and
sub-question, which ``incomplete.incomplete_review`` needs (``check_planned_call``).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wsp2_label_calls import practice_files  # noqa: E402

TODAY = "2026-11-28"  # scripts/plan_first_eval.py
AGY_PRACTICE = "runs/wsp3/practice_agy.jsonl"


def sources(names: list[str]) -> list[str]:
    """The run files of ``names``: ``["practice"]`` or explicit paths."""
    if names != ["practice"]:
        return list(names)
    found = practice_files()
    if Path(AGY_PRACTICE).exists():
        found.append(AGY_PRACTICE)
    return found


def main(argv=None) -> int:
    from bist_harness.harness.plan import data_end_date
    from bist_harness.mcp_server import server
    from bist_harness.wsp.planned_prompts import (
        planned_turn_prompts,
        prompt_to_dict,
        replayed_ranges,
    )

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="+", help="'practice' or run files (JSONL)")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    files = sources(list(args.source))
    records = []
    for path in files:
        with open(path, encoding="utf-8") as handle:
            records += [json.loads(line) for line in handle if line.strip()]
    records = [r for r in records if r.get("plan")]
    built = planned_turn_prompts(
        records,
        today=TODAY,
        data_end=data_end_date(),
        ranges=lambda record: replayed_ranges(record, server.window_stats),
    )
    seen, kept = set(), []
    for prompt in built.prompts:
        key = json.dumps(prompt.messages, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            kept.append(prompt)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as handle:
        for prompt in kept:
            handle.write(json.dumps(prompt_to_dict(prompt), ensure_ascii=False) + "\n")
    print(
        f"{len(kept)} prompts ({len(built.prompts)} before dedupe) from {len(records)} records "
        f"in {len(files)} files -> {out}; skipped {dict(built.skipped)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Pick the questions a sprint-10 change can touch, from earlier plan-first run records (K-179).

Usage: uv run python scripts/plan_first_select.py <selector> <records.jsonl>

Prints the ids, space-separated, for ``plan_first_eval.py --only``. The model is deterministic
on Ollama, so a question whose prompts a change does not touch answers the same way; only the
selected questions are run again and the rest are carried over (``plan_first_merge.py``).

Selectors:
  judgement  the plan has a JUDGEMENT sub-question (G-35)
  window     an allowed model window_stats call (G-36)
  ranges     a model window_stats call that finds a date range, and at least two
             non-JUDGEMENT sub-questions, so a later turn can be shown the range (G-37)
  extremes   the plan has an EXTREMES sub-question (G-38)
  shared     in RUN_PATTERN_AND_REVERSAL_ANALYSIS or RUN_BACKTEST, one call is linked to two or
             more sub-questions (G-40)
  pattern    the plan has a sub-question that gets the pattern turn (G-39)
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

RANGE_MEASURES = {"RISE_FROM_LOW", "FALL_FROM_HIGH", "MAX_DRAWDOWN", "BEST_WINDOW", "WORST_WINDOW"}
CONDITION_STATES = {"RUN_PATTERN_AND_REVERSAL_ANALYSIS", "RUN_BACKTEST"}
PATTERN_KINDS = {"EVENTS", "PATTERN", "LABEL", "EXTREMES"}


def read_records(path: str | Path) -> list[dict]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _kinds(record: dict) -> list[str]:
    return [sub.get("kind") for sub in (record.get("plan") or {}).get("subquestions") or []]


def _window_calls(record: dict) -> list[dict]:
    return [call for call in record.get("model_calls") or [] if call.get("tool") == "window_stats"]


def _finds_range(record: dict) -> bool:
    found = any(
        RANGE_MEASURES & set((call.get("arguments") or {}).get("measures") or [])
        for call in _window_calls(record)
    )
    return found and sum(kind != "JUDGEMENT" for kind in _kinds(record)) >= 2


def _shares_a_call(record: dict) -> bool:
    for turn in record.get("trail") or []:
        if turn.get("state") not in CONDITION_STATES:
            continue
        linked: dict[object, set[str]] = {}
        for sub, calls in (turn.get("subquestion_calls") or {}).items():
            for call in calls:
                linked.setdefault(call, set()).add(sub)
        if any(len(subs) > 1 for subs in linked.values()):
            return True
    return False


SELECTORS: dict[str, Callable[[dict], bool]] = {
    "judgement": lambda r: "JUDGEMENT" in _kinds(r),
    "window": lambda r: bool(_window_calls(r)),
    "ranges": _finds_range,
    "extremes": lambda r: "EXTREMES" in _kinds(r),
    "shared": _shares_a_call,
    "pattern": lambda r: bool(PATTERN_KINDS & set(_kinds(r))),
}


def select_ids(records: list[dict], selector: str) -> list[str]:
    test = SELECTORS[selector]
    return [record["id"] for record in records if test(record)]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] not in SELECTORS:
        print(__doc__, file=sys.stderr)
        return 2
    print(" ".join(select_ids(read_records(args[1]), args[0])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

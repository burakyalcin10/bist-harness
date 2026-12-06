"""Practice questions that copy a sealed question's ticker and pattern (WSP-3, plan Task 4).

    uv run python scripts/wsp3_nearcopy.py eval/wsp3/practice_all.md \
        eval/plan_first/heldout8.md eval/plan_first/heldout6.md eval/plan_first/heldout7.md \
        [--drop]

Prints the pairs. ``--drop`` writes the kept questions to ``eval/wsp3/practice_questions.md``
(the set-file format ``plan_first_eval.py`` reads) and the dropped pairs, with the shared
tickers and indicators, to ``eval/wsp3/near_copies.md``. The list is read by hand
afterwards; pairs the script misses are added there with a reason.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from plan_first_eval import read_set  # noqa: E402

from bist_harness.wsp.nearcopy import near_copies, question_pattern  # noqa: E402

KEPT = Path("eval/wsp3/practice_questions.md")
DROPPED = Path("eval/wsp3/near_copies.md")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("practice", type=Path)
    parser.add_argument("sealed", type=Path, nargs="+")
    parser.add_argument("--drop", action="store_true")
    args = parser.parse_args(argv)
    practice = read_set(args.practice)
    sealed = [q for path in args.sealed for q in read_set(path)]
    pairs = near_copies(practice, sealed)
    texts = dict(practice) | dict(sealed)
    lines = []
    for pid, sid in pairs:
        mine, theirs = question_pattern(texts[pid]), question_pattern(texts[sid])
        shared = ", ".join(sorted(mine.tickers & theirs.tickers))
        lines.append(f"| {pid} | {sid} | {shared} | {', '.join(sorted(mine.indicators))} |")
    print("\n".join(lines) or "no near copies")
    dropped = {pid for pid, _ in pairs}
    print(f"{len(practice)} practice, {len(sealed)} sealed, {len(dropped)} dropped")
    if args.drop:
        KEPT.parent.mkdir(parents=True, exist_ok=True)
        kept = [f"{qid} {text}" for qid, text in practice if qid not in dropped]
        KEPT.write_text(
            "# WSP-3 practice questions (near copies of sealed questions removed)\n\n"
            + "\n".join(kept)
            + "\n",
            encoding="utf-8",
        )
        DROPPED.write_text(
            "# WSP-3: practice questions dropped as near copies of sealed questions\n\n"
            "Same ticker and the same indicator set (`wsp/nearcopy.py`); hand additions below "
            "the table, each with a reason.\n\n"
            "| practice | sealed | shared tickers | indicators |\n| --- | --- | --- | --- |\n"
            + "\n".join(lines)
            + "\n",
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

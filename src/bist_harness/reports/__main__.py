"""Write the scenario reports.

    uv run python -m bist_harness.reports {1,2,3,4,backtest,macro,ml,all} [--out docs/reports]

Reads the local price data (``BIST_DATA_DIR``) and the recorded test run; no model, no
network.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from bist_harness.config import REPO_ROOT
from bist_harness.reports import (
    backtest_comparison,
    macro_context,
    ml_prediction,
    scenario1,
    scenario2,
    scenario3,
    scenario4,
)

REPORTS: dict[str, Callable[[Path], Path]] = {
    "1": scenario1.generate,
    "2": scenario2.generate,
    "3": scenario3.generate,
    "4": scenario4.generate,
    "backtest": backtest_comparison.generate,
    "macro": macro_context.generate,
    "ml": ml_prediction.generate,
}
CHOICES = (*REPORTS, "all")
DEFAULT_OUT = REPO_ROOT / "docs" / "reports"
USAGE = "usage: python -m bist_harness.reports {1,2,3,4,backtest,macro,ml,all} [--out docs/reports]"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    out = DEFAULT_OUT
    if "--out" in args:
        at = args.index("--out")
        if at + 1 >= len(args):
            print(USAGE)
            return 2
        out = Path(args[at + 1])
        del args[at : at + 2]
    if len(args) != 1 or args[0] not in CHOICES:
        print(USAGE)
        return 2
    chosen = list(REPORTS) if args[0] == "all" else [args[0]]
    for name in chosen:
        print("written", REPORTS[name](out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

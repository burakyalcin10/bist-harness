"""Shared pieces of the scenario reports (design 4.6, K-094).

The layout follows the instructor's scripts (``print_section``): a title note, numbered
sections and an English comment next to every number. The instructor's three windows
("since 2020", "last 2 years", "last 1 year") overlap the pre-registered test period, so
a window that does carries ``PREREG_NOTE``: it is a descriptive statistic, not a test.
Test-period numbers are quoted from the one recorded run (K-064), never recomputed.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import pandas as pd

from bist_harness.backtest.periods import TEST
from bist_harness.backtest.study import TEST_RESULTS_FILE, _recorded_test_run
from bist_harness.config import REPO_ROOT

RUNS_DIR = REPO_ROOT / "runs"
WINDOWS = (
    ("2020-01-01", None, "since 2020"),
    (-2, "years", "last 2 years"),
    (-1, "years", "last 1 year"),
)
PREREG_NOTE = "descriptive window, not the pre-registered test"
EXPLORATORY_NOTE = "exploratory discovery analysis, not pre-registered"
TEST_RESULTS_POINTER = "test period numbers: see docs/results/2026-11-17-test-period.md"
EDUCATIONAL_NOTE = (
    "Educational research output of the CSE-481 Engineering Economics project. It describes "
    "past prices; it is not investment advice and it makes no price forecast."
)


def _format(number) -> str:
    if number is None or (isinstance(number, float) and pd.isna(number)):
        return "n/a"
    if isinstance(number, bool):
        return "yes" if number else "no"
    if isinstance(number, int):
        return f"{number:,}"
    if isinstance(number, float):
        return f"{number:,.2f}"
    return str(number)


class Report:
    """A Markdown report with numbered sections, built line by line."""

    def __init__(self, title: str, *, note: Sequence[str] = ()) -> None:
        self._lines: list[str] = [f"# {title}", ""]
        if note:
            self._lines += [f"> {line}" for line in note] + [""]
        self._sections = 0

    def _add(self, text: str) -> None:
        """Append a line; a list ends with a blank line before any other block."""
        last = self._lines[-1] if self._lines else ""
        if text and last.startswith("- ") and not text.startswith("- "):
            self._lines.append("")
        self._lines.append(text)

    def section(self, title: str) -> None:
        self._sections += 1
        if self._lines and self._lines[-1] != "":
            self._lines.append("")
        self._lines += [f"## {self._sections}. {title}", ""]

    def line(self, text: str = "") -> None:
        self._add(text)

    def value(self, label: str, number, comment: str) -> None:
        """One number with its English comment, as the instructor's ``print`` lines."""
        if not comment.strip():
            raise ValueError(f"{label}: every number needs an English comment")
        self._add(f"- {label}: **{_format(number)}** — {comment}")

    def table(self, rows: Sequence[Mapping | Sequence], columns: Sequence[str]) -> None:
        self._add("| " + " | ".join(columns) + " |")
        self._add("| " + " | ".join("---" for _ in columns) + " |")
        for row in rows:
            cells = [row.get(c) for c in columns] if isinstance(row, Mapping) else list(row)
            self._add("| " + " | ".join(_format(cell) for cell in cells) + " |")
        self._add("")

    def render(self) -> str:
        lines = list(self._lines)
        while lines and lines[-1] == "":
            lines.pop()
        return "\n".join(lines) + "\n"


def window_bounds(window: tuple, *, end: str) -> tuple[str, str]:
    """Start and end date of one of ``WINDOWS``, ending on ``end``."""
    first, unit, _label = window
    if unit is None:
        return str(first), end
    if unit != "years":
        raise ValueError(f"unknown window unit: {unit}")
    start = pd.Timestamp(end) + pd.DateOffset(years=int(first))
    return str(start.date()), end


def window_note(start: str, end: str) -> str:
    """``PREREG_NOTE`` when the window overlaps the pre-registered test period, else ``""``."""
    overlaps = pd.Timestamp(start) <= pd.Timestamp(TEST[1]) and pd.Timestamp(end) >= pd.Timestamp(
        TEST[0]
    )
    return PREREG_NOTE if overlaps else ""


def test_period_numbers(
    scenario: int, *, runs_dir: Path = RUNS_DIR, key: str | None = None
) -> dict:
    """Scenario ``scenario``'s numbers from the recorded pre-registered test run.

    Reads ``runs/study-test-*.json`` (found by ``study._recorded_test_run``); nothing is
    computed. ``key`` names another entry of the run (Scenario 4's study is stored as
    ``reactions``). Without the file the result only points to the results document.
    """
    # The results document is not the run itself: look past it to the run's JSON.
    found = _recorded_test_run(runs_dir / TEST_RESULTS_FILE.name, runs_dir)
    if found is None or found.suffix != ".json":
        return {"source": None, "note": TEST_RESULTS_POINTER}
    run = json.loads(found.read_text(encoding="utf-8"))
    return {
        "source": f"runs/{found.name}",
        "period": (run.get("start"), run.get("end")),
        "numbers": run.get(key or f"scenario_{scenario}"),
    }

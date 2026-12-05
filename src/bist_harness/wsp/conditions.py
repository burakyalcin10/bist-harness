"""Condition defects of planned-path tool turns (WSP-2).

A ``scan_events`` or ``backtest_rule`` call can be well formed and still say nothing: a
condition that holds on almost every day (``BB_LOWER <= CLOSE``: the close is above its
lower band) or a price level compared with a number it never reaches (``CLOSE <= 2`` on a
stock that trades at 40). Neither shows in the call's syntax; both show in the data. The
detector evaluates the conditions with the tool's own ``condition_mask`` on the call's
ticker and periods.

Counter-evidence is kept next to the defect count: a reply with no call and a reply whose
call cannot be parsed are not defects, so an edit cannot "fix" conditions by breaking calls.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field

import pandas as pd

from bist_harness.tools import analytics
from bist_harness.wsp.practice import TurnPrompt
from bist_harness.wsp.score import _text, reply_calls

__all__ = [
    "DEFECTS",
    "DEGENERATE_SHARE",
    "ConditionReview",
    "condition_defects",
    "condition_review",
    "harness_frames",
]

Frames = Callable[[str, str, str], "pd.DataFrame | None"]

DEFECTS = ("degenerate", "flattened_or")
DEGENERATE_SHARE = 0.9  # a condition set that holds on at least this share of days
CONDITION_TOOLS = ("scan_events", "backtest_rule")
PRICE_LEVELS = re.compile(
    r"^(CLOSE|OPEN|HIGH|LOW|BB_UPPER|BB_MIDDLE|BB_LOWER|[SE]MA_\d+|CHANNEL_\w+)$"
)
PRICES = ("CLOSE", "OPEN", "HIGH", "LOW")
BANDS = re.compile(r"^(BB_UPPER|BB_LOWER|CHANNEL_\w+)$")
UP_OPS = (">", ">=", "CROSSES_ABOVE")
DOWN_OPS = ("<", "<=", "CROSSES_BELOW")
_FLIP = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}
_CALL_MARKS = ("<tool_call>", "<function", '"name"')


class _Unevaluable(Exception):
    pass


def harness_frames(ticker: str, start: str, end: str) -> pd.DataFrame | None:
    """The series frame ``scan_events`` reads, or None when the tool would return an error."""
    from bist_harness.mcp_server import server

    loaded = server._planned_frame(ticker, start, end)
    return None if isinstance(loaded, dict) else loaded[1]


def _rows(frame: pd.DataFrame, periods: Sequence[dict]) -> pd.DatetimeIndex:
    index = pd.DatetimeIndex([])
    for period in periods:
        index = index.union(analytics._in_period(frame, period).index)
    return index


def _share(frame: pd.DataFrame, rows, conditions: Sequence[dict], match: str) -> float | None:
    """Share of the period's days on which the conditions hold; None when none is defined."""
    try:
        mask = analytics.condition_mask(frame, conditions, match).loc[rows]
    except (KeyError, TypeError, ValueError) as exc:
        raise _Unevaluable(str(exc)) from exc
    defined = pd.Series(True, index=rows)
    for c in conditions:
        defined &= frame.loc[rows, c["series"]].notna()
        if c.get("value_series") is not None:
            defined &= frame.loc[rows, c["value_series"]].notna()
    if not defined.any():
        return None
    return float(mask[defined].mean())


def _inside_band(condition: dict) -> bool:
    """A static comparison that puts a price inside a band: above a lower band (BB_LOWER,
    CHANNEL_LOW_*) or below an upper one (BB_UPPER, CHANNEL_HIGH_*). An event is the outside."""
    series, other, op = condition.get("series"), condition.get("value_series"), condition.get("op")
    if op not in _FLIP or other is None:
        return False
    if series in PRICES and BANDS.match(str(other)):
        band = str(other)
    elif other in PRICES and BANDS.match(str(series)):
        band, op = str(series), _FLIP[op]  # written band-first: read it price-first
    else:
        return False
    lower = band == "BB_LOWER" or band.startswith("CHANNEL_LOW")
    return op in (">", ">=") if lower else op in ("<", "<=")


def _degenerate(frame: pd.DataFrame, rows, conditions: Sequence[dict], match: str) -> bool:
    if not conditions:
        return False
    share = _share(frame, rows, conditions, match)
    if share is None:
        raise _Unevaluable("no defined day")
    if share >= DEGENERATE_SHARE:
        return True
    for c in conditions:
        series, other = c.get("series"), c.get("value_series")
        if other is not None and other == series:
            return True  # a series compared with itself
        if _inside_band(c):
            return True
        level = PRICE_LEVELS.match(str(series)) and other is None
        band = {series, other} & set(PRICES) and any(BANDS.match(str(x)) for x in (series, other))
        if level or band:
            alone = _share(frame, rows, [c], "ALL")
            if alone is None:
                continue
            if alone >= DEGENERATE_SHARE or (level and alone == 0):
                return True
    return False


def _flattened_or(conditions: Sequence[dict], match: str) -> bool:
    """ "A and (B or C)" written as one ANY: one series both ways (the "or") next to another
    series (the "and"), so any day of A alone counts (set 4 U12, set 2 N11)."""
    if match != "ANY":
        return False
    series = {c.get("series") for c in conditions}
    if len(series) < 2:
        return False
    for name in series:
        ops = {c.get("op") for c in conditions if c.get("series") == name}
        if ops & set(UP_OPS) and ops & set(DOWN_OPS):
            return True
    return False


def _call_defects(name: str, arguments: dict, frames: Frames) -> set[str]:
    """Defects of one condition call; raises ``_Unevaluable`` when the data cannot say."""
    periods = [p for p in arguments.get("periods") or [] if isinstance(p, dict)]
    ticker = arguments.get("ticker")
    if not isinstance(ticker, str) or not periods:
        raise _Unevaluable("no ticker or period")
    try:
        start = min(p["start"] for p in periods)
        end = max(p["end"] for p in periods)
    except (KeyError, TypeError) as exc:
        raise _Unevaluable("period without dates") from exc
    frame = frames(ticker, start, end)
    if frame is None:
        raise _Unevaluable("no data")
    rows = _rows(frame, periods)
    if len(rows) == 0:
        raise _Unevaluable("empty period")
    found = set()
    sets = [(arguments.get("conditions") or [], arguments.get("match") or "ALL")]
    if name == "backtest_rule" and arguments.get("exit_conditions"):
        sets.append((arguments["exit_conditions"], arguments.get("exit_match") or "ANY"))
    if any(_degenerate(frame, rows, conds, match) for conds, match in sets):
        found.add("degenerate")
    if _flattened_or(arguments.get("conditions") or [], arguments.get("match") or "ALL"):
        found.add("flattened_or")
    return found


def _condition_calls(prompt: TurnPrompt, output: str | dict):
    return [c for c in reply_calls(prompt, output) if c.name in CONDITION_TOOLS]


def condition_defects(prompt: TurnPrompt, output: str | dict, frames: Frames) -> set[str]:
    """The defects of a reply's condition calls (an unevaluable call adds none)."""
    found: set[str] = set()
    for call in _condition_calls(prompt, output):
        try:
            found |= _call_defects(call.name, dict(call.arguments), frames)
        except _Unevaluable:
            continue
    return found


@dataclass
class ConditionReview:
    turns: int = 0
    calls: int = 0  # condition calls
    defective_turns: int = 0
    by_defect: dict = field(default_factory=dict)
    unparsed: int = 0  # the reply looks like a call that cannot be read
    no_call: int = 0  # the reply has no tool call
    unevaluable: int = 0  # condition calls the data cannot judge
    defective_ids: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def condition_review(
    prompts: Sequence[TurnPrompt], outputs: Sequence[str | dict], frames: Frames
) -> ConditionReview:
    if len(prompts) != len(outputs):
        raise ValueError("one output per prompt")
    review = ConditionReview(turns=len(prompts))
    counts: Counter = Counter()
    for prompt, output in zip(prompts, outputs, strict=True):
        calls = reply_calls(prompt, output)
        if not calls:
            text = _text(output)
            if any(mark in text for mark in _CALL_MARKS):
                review.unparsed += 1
            else:
                review.no_call += 1
            continue
        found: set[str] = set()
        for call in calls:
            if call.name not in CONDITION_TOOLS:
                continue
            review.calls += 1
            try:
                found |= _call_defects(call.name, dict(call.arguments), frames)
            except _Unevaluable:
                review.unevaluable += 1
        if found:
            review.defective_turns += 1
            review.defective_ids.append(prompt.record_id)
            counts.update(found)
    review.by_defect = dict(counts)
    return review

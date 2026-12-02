"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Tool definitions of the planned path (design 2026-12-02 §5 and §8).

``TOOL_SCHEMAS`` (the legacy table) is not changed: a legacy run's requests stay
byte-identical. The planned path offers the composable tools below and one overlay of an
existing tool (``detect_reversal_events`` with a 20-day horizon). ``semantic_problem`` adds the
checks a JSON schema cannot express (a condition has exactly one comparison value, periods are
ordered, ``hold_days`` is in range); the harness rejects such a call and the model retries.
"""

from __future__ import annotations

import copy
import re

from bist_harness.tools.analytics import AT, HORIZONS, MEASURES, OPS, SERIES
from bist_harness.tools.schemas import TOOL_SCHEMAS, _obj

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_HOLD_DAYS = 60

_PERIODS = {
    "type": "array",
    "description": (
        "Date ranges of the sub-question, each with a label, e.g. two regimes or in-sample "
        "and out-of-sample."
    ),
    "items": {
        "type": "object",
        "properties": {
            "label": {"type": "string"},
            "start": {"type": "string", "description": "YYYY-MM-DD"},
            "end": {"type": "string", "description": "YYYY-MM-DD"},
        },
        "required": ["label", "start", "end"],
    },
}
_CONDITIONS = {
    "type": "array",
    "description": (
        "Conditions on one trading day, each compared with a number (value) or with another "
        "series (value_series), e.g. RSI_14 <= 30 and LOW <= BB_LOWER."
    ),
    "items": {
        "type": "object",
        "properties": {
            "series": {"type": "string", "enum": list(SERIES)},
            "op": {"type": "string", "enum": list(OPS)},
            "value": {"type": "number", "description": "A number to compare with."},
            "value_series": {
                "type": "string",
                "enum": list(SERIES),
                "description": "Or a series to compare with.",
            },
        },
        "required": ["series", "op"],
    },
}
_FORWARD = {
    "type": "array",
    "items": {"type": "integer", "enum": list(HORIZONS)},
    "description": "Trading days after each event for the forward return.",
}
_TICKER = {"type": "string", "description": "Stock ticker of the study universe, or XU100."}
_SPLIT = {
    "type": "object",
    "description": (
        "Optional: group the events by a condition on another ticker on the event day, e.g. "
        "XU100 CLOSE > SMA_200 (market regime above or below its 200-day average)."
    ),
    "properties": {
        "ticker": {"type": "string", "description": "Ticker or index, e.g. XU100."},
        "series": {"type": "string", "enum": list(SERIES)},
        "op": {"type": "string", "enum": [o for o in OPS if not o.startswith("CROSSES")]},
        "value": {"type": "number"},
        "value_series": {"type": "string", "enum": list(SERIES)},
    },
    "required": ["ticker", "series", "op"],
}
MIN_LOOKBACK, MAX_LOOKBACK = 5, 250
_DATE = {"type": "string", "description": "YYYY-MM-DD"}
_MATCH = {"type": "string", "enum": ["ALL", "ANY"], "description": "ALL: every condition holds."}

NEW_TOOL_SCHEMAS: dict[str, dict] = {
    "window_stats": {
        "description": (
            "Price statistics of stocks or the index over periods: return, peak and trough "
            "with dates, maximum drawdown, the rise from the period low to the following high "
            "with its length in trading days. With compare_with, the first ticker's return "
            "minus the other's (excess return). Several tickers come ranked by return."
        ),
        "parameters": _obj(
            {
                "tickers": {"type": "array", "items": {"type": "string"}},
                "periods": _PERIODS,
                "measures": {"type": "array", "items": {"type": "string", "enum": list(MEASURES)}},
                "compare_with": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Stocks or XU100 to compare the first ticker with.",
                },
            },
            ["tickers", "periods", "measures"],
        ),
    },
    "indicator_values": {
        "description": (
            "Indicator values of one stock at the period's end, peak, trough or given dates "
            "(RSI, Bollinger bands and %B, band width, volume versus its 20-day average, moving "
            "averages, MACD), plus a period summary: RSI maximum and minimum with dates, days "
            "with RSI above 70 or 80 or below 30, days closing outside the bands, share of days "
            "above SMA200."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "periods": _PERIODS,
                "at": {"type": "string", "enum": list(AT)},
                "dates": {"type": "array", "items": {"type": "string"}},
                "fields": {"type": "array", "items": {"type": "string", "enum": list(SERIES)}},
            },
            ["ticker", "periods", "at", "fields"],
        ),
    },
    "scan_events": {
        "description": (
            "Days on which the conditions hold, grouped into events, with their dates, "
            "indicator values and forward returns; per period: event count, mean and median "
            "forward return, success rate (success = forward return in the given direction)."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "periods": _PERIODS,
                "conditions": _CONDITIONS,
                "match": _MATCH,
                "forward_days": _FORWARD,
                "success": {"type": "string", "enum": ["UP", "DOWN"]},
                "split": _SPLIT,
            },
            ["ticker", "periods", "conditions", "match", "forward_days"],
        ),
    },
    "laggard_catchup": {
        "description": (
            "Sector laggards at each month end and whether they caught up: a member stock is a "
            "laggard when its return over the last lookback_days is below the sector "
            "benchmark's (a sector index such as XBANK, or the members' median); with market "
            "(e.g. XU100), only month ends on which the benchmark beat the market count. Per "
            "horizon: excess return of laggards and of leaders versus the benchmark (mean, "
            "median, success rate = caught up, count), and the laggards of each month end."
        ),
        "parameters": _obj(
            {
                "sector": {
                    "type": "string",
                    "description": "Sector name, e.g. Banking (optional with a sector index).",
                },
                "benchmark": {
                    "type": "string",
                    "description": "Sector index to measure the members against, e.g. XBANK.",
                },
                "market": {
                    "type": "string",
                    "description": "Index the benchmark must beat at the month end, e.g. XU100.",
                },
                "start": _DATE,
                "end": _DATE,
                "lookback_days": {
                    "type": "integer",
                    "description": "Trading days of the return that marks a laggard (default 60).",
                },
                "forward_days": _FORWARD,
            },
            ["start", "end", "forward_days"],
        ),
    },
    "backtest_rule": {
        "description": (
            "Backtest a user-defined trading rule on one stock: enter when the conditions hold, "
            "exit after hold_days trading days, 0.15% cost per side. Per period: trades, win "
            "rate, total return after costs, buy-and-hold return."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "periods": _PERIODS,
                "conditions": _CONDITIONS,
                "match": _MATCH,
                "entry": {"type": "string", "enum": ["NEXT_OPEN", "SAME_CLOSE"]},
                "hold_days": {"type": "integer"},
            },
            ["ticker", "periods", "conditions", "match", "entry", "hold_days"],
        ),
    },
    "find_squeezes": {
        "description": (
            "Bollinger squeezes (narrowest band width, (upper - lower) / middle) of one stock, "
            "the direction of the first breakout after each, whether it failed (fake breakout) "
            "and the return after it. Returns the definition used."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "start": _DATE,
                "end": _DATE,
                "width_percentile": {
                    "type": "number",
                    "description": (
                        "Band width at or below this percentile of the period (default 15)."
                    ),
                },
                "forward_days": {
                    "type": "integer",
                    "description": "Trading days after the breakout (default 20).",
                },
            },
            ["ticker", "start", "end"],
        ),
    },
    "find_divergences": {
        "description": (
            "RSI divergence candidates of one stock: BEARISH = price makes an equal or higher "
            "peak while RSI makes a lower peak; BULLISH the mirror. Lists every checked pivot "
            "with why it is or is not a candidate, the definition used and the forward return "
            "after each candidate."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "start": _DATE,
                "end": _DATE,
                "side": {"type": "string", "enum": ["BEARISH", "BULLISH"]},
                "pivot_window": {
                    "type": "integer",
                    "description": "Days on each side of a pivot (default 5).",
                },
                "min_rsi_gap": {
                    "type": "number",
                    "description": "Minimum RSI difference between the pivots (default 3).",
                },
                "forward_days": {
                    "type": "integer",
                    "description": "Trading days after the candidate (default 20).",
                },
            },
            ["ticker", "start", "end", "side"],
        ),
    },
}
PLANNED_TOOLS: tuple[str, ...] = tuple(NEW_TOOL_SCHEMAS)


def _overlays() -> dict[str, dict]:
    reversal = copy.deepcopy(TOOL_SCHEMAS["detect_reversal_events"])
    reversal["parameters"]["properties"]["forward_days"]["enum"] = [1, 3, 5, 10, 20]
    return {"detect_reversal_events": reversal}


PLANNED_SCHEMAS: dict[str, dict] = {**TOOL_SCHEMAS, **_overlays(), **NEW_TOOL_SCHEMAS}


def _period_problem(period: dict) -> str | None:
    start, end = period.get("start"), period.get("end")
    if not (isinstance(start, str) and _ISO.match(start)):
        return f"period {period.get('label')!r}: start must be YYYY-MM-DD"
    if not (isinstance(end, str) and _ISO.match(end)):
        return f"period {period.get('label')!r}: end must be YYYY-MM-DD"
    if start > end:
        return f"period {period.get('label')!r}: start must not be after end"
    return None


def semantic_problem(name: str, arguments: dict) -> str | None:
    """What the schema cannot say: ranges, non-empty lists, one comparison value."""
    if name not in NEW_TOOL_SCHEMAS:
        return None
    for key in ("tickers", "periods", "measures", "conditions", "forward_days"):
        if key in arguments and not arguments[key]:
            return f"{key} must not be empty"
    for period in arguments.get("periods") or []:
        problem = _period_problem(period)
        if problem:
            return problem
    for key in ("start", "end"):
        if key in arguments and not _ISO.match(str(arguments[key])):
            return f"{key} must be YYYY-MM-DD"
    if "start" in arguments and "end" in arguments and arguments["start"] > arguments["end"]:
        return "start must not be after end"
    for condition in arguments.get("conditions") or []:
        has_value = condition.get("value") is not None
        has_series = condition.get("value_series") is not None
        if has_value == has_series:
            return (
                f"condition {condition.get('series')} {condition.get('op')}: give exactly one "
                "of value or value_series"
            )
    split = arguments.get("split")
    if isinstance(split, dict) and (split.get("value") is None) == (
        split.get("value_series") is None
    ):
        return "split: give exactly one of value or value_series"
    if name == "laggard_catchup" and not (arguments.get("sector") or arguments.get("benchmark")):
        return "give a sector or benchmark (a sector index such as XBANK)"
    lookback = arguments.get("lookback_days")
    if lookback is not None and not MIN_LOOKBACK <= lookback <= MAX_LOOKBACK:
        return f"lookback_days must be between {MIN_LOOKBACK} and {MAX_LOOKBACK}"
    hold = arguments.get("hold_days")
    if hold is not None and not 1 <= hold <= MAX_HOLD_DAYS:
        return f"hold_days must be between 1 and {MAX_HOLD_DAYS}"
    if arguments.get("at") == "DATES" and not arguments.get("dates"):
        return "dates must be given when at is DATES"
    for date in arguments.get("dates") or []:
        if not _ISO.match(str(date)):
            return "dates must be YYYY-MM-DD"
    percentile = arguments.get("width_percentile")
    if percentile is not None and not 1 <= percentile <= 50:
        return "width_percentile must be between 1 and 50"
    pivot = arguments.get("pivot_window")
    if pivot is not None and not 2 <= pivot <= 20:
        return "pivot_window must be between 2 and 20"
    forward = arguments.get("forward_days")
    if isinstance(forward, int) and not 1 <= forward <= 60:
        return "forward_days must be between 1 and 60"
    return None

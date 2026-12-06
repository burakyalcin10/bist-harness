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

from bist_harness.tools.analytics import (
    AGREEMENT_INDICATORS,
    AT,
    MEASURES,
    OPS,
    RSI_MODES,
    SERIES,
)
from bist_harness.tools.schemas import TOOL_SCHEMAS, _obj

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_HOLD_DAYS = 60
MAX_HOLD_WITH_EXIT = 250  # a trend rule with an exit condition holds longer (G-19)
CONFIDENCE = (90, 95, 99)
MAX_EXCLUDE_DAYS = 20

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
        "series (value_series); series is the left side: series op value. E.g. RSI_14 <= 30, "
        "and LOW <= BB_LOWER (the low touches the lower band; CLOSE < BB_LOWER: the close is "
        "below it). RETURN_1D is the day's close change in percent (RETURN_1D > 0: a "
        "positive close; RETURN_1D >= 5: a rise of at least 5%)."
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
MAX_FORWARD, MAX_HORIZONS = 120, 6  # free horizons (G-26)
_FORWARD = {
    "type": "array",
    "items": {"type": "integer", "minimum": 1, "maximum": MAX_FORWARD},
    "maxItems": MAX_HORIZONS,
    "description": (
        "Trading days after each event for the forward return, 1 to 120 (at most 6 horizons)."
    ),
}
_TICKER = {"type": "string", "description": "Stock ticker of the study universe, or XU100."}
SPLIT_LEVELS = ("SMA_20", "SMA_50", "SMA_100", "SMA_200", "BB_MIDDLE")
_SPLIT = {
    "type": "object",
    "description": (
        "Optional: split the events into two groups by whether a ticker closed above a moving "
        "average on the event day: the scanned stock itself (above or below its own 200-day "
        "average) or another ticker such as XU100 (the market above or below its 200-day "
        "average)."
    ),
    "properties": {
        "ticker": {
            "type": "string",
            "description": "The scanned stock itself, or another ticker or index.",
        },
        "close_above": {"type": "string", "enum": list(SPLIT_LEVELS)},
    },
    "required": ["ticker", "close_above"],
}
MIN_LOOKBACK, MAX_LOOKBACK = 5, 250
MIN_WINDOW_DAYS, MAX_WINDOW_DAYS = 2, 250
_DATE = {"type": "string", "description": "YYYY-MM-DD"}
_MATCH = {
    "type": "string",
    "enum": ["ALL", "ANY"],
    "description": (
        'ALL: every condition holds. ANY: at least one condition holds. For "A and (B or '
        'C)", e.g. high volume and a rise above 5% or a fall below -5%, make separate calls '
        "with ALL (A and B; A and C): one call per group."
    ),
}

NEW_TOOL_SCHEMAS: dict[str, dict] = {
    "window_stats": {
        "description": (
            "Price statistics of stocks or the index over periods: return, peak and trough "
            "with dates, maximum drawdown, the rise from the period low to the following high "
            "with its length in trading days, the best or worst N-trading-day window "
            "(BEST_WINDOW / WORST_WINDOW with window_days). With compare_with, the first "
            "ticker's return minus the other's (excess return). Several tickers come ranked "
            "by return."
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
                "window_days": {
                    "type": "integer",
                    "description": (
                        "Length in trading days of BEST_WINDOW / WORST_WINDOW (2 to 250; 20 "
                        "when left out)."
                    ),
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
            "exit after hold_days trading days or, with exit_conditions, at the first close on "
            "which they hold (e.g. a channel breakout: enter CLOSE > CHANNEL_HIGH_20, exit "
            "CLOSE < CHANNEL_LOW_10); 0.15% cost per side. Per period: trades, win rate, total "
            "return after costs, buy-and-hold return."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "periods": _PERIODS,
                "conditions": _CONDITIONS,
                "match": _MATCH,
                "entry": {"type": "string", "enum": ["NEXT_OPEN", "SAME_CLOSE"]},
                "hold_days": {
                    "type": "integer",
                    "description": "Holding days; with exit_conditions the longest hold.",
                },
                "exit_conditions": {
                    **_CONDITIONS,
                    "description": "Optional: close the trade at the first close they hold.",
                },
                "exit_match": {
                    "type": "string",
                    "enum": ["ALL", "ANY"],
                    "description": "ANY (default): one exit condition is enough.",
                },
                "exit_timing": {
                    "type": "string",
                    "enum": ["SAME_CLOSE", "NEXT_OPEN"],
                    "description": (
                        "With exit_conditions: sell at the close on which they hold "
                        "(SAME_CLOSE, used when left out) or at the next day's open (NEXT_OPEN)."
                    ),
                },
            },
            ["ticker", "periods", "conditions", "match", "entry", "hold_days"],
        ),
    },
    "seasonality": {
        "description": (
            "Monthly and seasonal returns of one stock or index: each month's return, the "
            "mean, median and positive share of each calendar month over the years (best and "
            "worst month of the year), and each year's return."
        ),
        "parameters": _obj(
            {"ticker": _TICKER, "start": _DATE, "end": _DATE}, ["ticker", "start", "end"]
        ),
    },
    "return_distribution": {
        "description": (
            "Daily return distribution and risk of one stock or index over a period: "
            "volatility (daily and annual), historical VaR and CVaR (expected shortfall) at "
            "the given confidence levels, the best and worst days with dates, and the period's "
            "return without its best or worst N days."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "start": _DATE,
                "end": _DATE,
                "confidence": {
                    "type": "array",
                    "items": {"type": "number", "enum": list(CONFIDENCE)},
                    "description": "VaR confidence levels in percent (95 and 99 when left out).",
                },
                "exclude_days": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": (
                        "N of 'without the best / worst N days' (5 and 10 when left out)."
                    ),
                },
            },
            ["ticker", "start", "end"],
        ),
    },
    "correlation": {
        "description": (
            "Correlation of daily or weekly returns between stocks or indices over a period, "
            "for every pair, and each ticker's beta against the first ticker (e.g. put XU100 "
            "first for the market beta)."
        ),
        "parameters": _obj(
            {
                "tickers": {"type": "array", "items": {"type": "string"}},
                "start": _DATE,
                "end": _DATE,
                "frequency": {"type": "string", "enum": ["DAILY", "WEEKLY"]},
            },
            ["tickers", "start", "end"],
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
                    "description": "Trading days after the breakout, 1 to 120 (default 20).",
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
                    "description": "Trading days after the candidate, 1 to 120 (default 20).",
                },
            },
            ["ticker", "start", "end", "side"],
        ),
    },
    "indicator_agreement": {
        "description": (
            "Whether RSI, MACD and the Bollinger middle band point the same way day by day in "
            "a period of one stock: days of agreement and disagreement, the most frequent "
            "disagreement patterns, and which indicator's direction matched the return over "
            "the next N trading days (hit rate on disagreement days and on all days), the "
            "majority vote, the agreement days and the base rate. Returns the definition used."
        ),
        "parameters": _obj(
            {
                "ticker": _TICKER,
                "start": _DATE,
                "end": _DATE,
                "indicators": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(AGREEMENT_INDICATORS)},
                    "description": "At least two; all three when left out.",
                },
                "rsi_mode": {
                    "type": "string",
                    "enum": list(RSI_MODES),
                    "description": (
                        "TREND (default): RSI above 50 up, below 50 down; EXTREMES: below 30 "
                        "up (oversold), above 70 down (overbought), otherwise neutral."
                    ),
                },
                "forward_days": {
                    **_FORWARD,
                    "description": "Horizons; 10 and 20 trading days when left out.",
                },
            },
            ["ticker", "start", "end"],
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


# price levels are always above 0 (decision G-30): compared with 0 or less they hold on every
# day or on none, which is never what a question means
PRICE_LEVELS = tuple(
    s
    for s in SERIES
    if s in ("CLOSE", "OPEN", "HIGH", "LOW", "BB_UPPER", "BB_MIDDLE", "BB_LOWER")
    or s.startswith(("SMA_", "CHANNEL_"))
)


def _level_problem(condition: dict, kind: str) -> str | None:
    series, value = condition.get("series"), condition.get("value")
    if series not in PRICE_LEVELS or not isinstance(value, int | float) or value > 0:
        return None
    return (
        f"{kind} {series} {condition.get('op')} {value}: {series} is a price level and always "
        "above 0, so this holds on every day or on none. Compare it with another series "
        "through value_series, e.g. LOW <= BB_LOWER (low touches the lower band) or "
        "CLOSE < BB_LOWER (close below it)"
    )


def semantic_problem(name: str, arguments: dict) -> str | None:
    """What the schema cannot say: ranges, non-empty lists, one comparison value."""
    if name not in NEW_TOOL_SCHEMAS:
        return None
    for key in (
        "tickers",
        "periods",
        "measures",
        "conditions",
        "forward_days",
        "exit_conditions",
        "indicators",
    ):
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
        problem = _level_problem(condition, "condition")
        if problem:
            return problem
    if name == "laggard_catchup" and not (arguments.get("sector") or arguments.get("benchmark")):
        return "give a sector or benchmark (a sector index such as XBANK)"
    lookback = arguments.get("lookback_days")
    if lookback is not None and not MIN_LOOKBACK <= lookback <= MAX_LOOKBACK:
        return f"lookback_days must be between {MIN_LOOKBACK} and {MAX_LOOKBACK}"
    hold = arguments.get("hold_days")
    longest = MAX_HOLD_WITH_EXIT if arguments.get("exit_conditions") else MAX_HOLD_DAYS
    if hold is not None and not 1 <= hold <= longest:
        extra = "" if arguments.get("exit_conditions") else " (up to 250 with exit_conditions)"
        return f"hold_days must be between 1 and {longest}{extra}"
    for condition in arguments.get("exit_conditions") or []:
        if (condition.get("value") is None) == (condition.get("value_series") is None):
            return (
                f"exit condition {condition.get('series')} {condition.get('op')}: give exactly "
                "one of value or value_series"
            )
        problem = _level_problem(condition, "exit condition")
        if problem:
            return problem
    chosen = arguments.get("indicators")
    if name == "indicator_agreement" and chosen is not None and len(set(chosen)) < 2:
        return "give at least two indicators (RSI, MACD, BB)"
    if arguments.get("exit_timing") is not None and not arguments.get("exit_conditions"):
        return "exit_timing applies only with exit_conditions"
    if name == "correlation" and len(arguments.get("tickers") or []) < 2:
        return "correlation needs at least two tickers"
    for n in arguments.get("exclude_days") or []:
        if not 1 <= n <= MAX_EXCLUDE_DAYS:
            return f"exclude_days must be between 1 and {MAX_EXCLUDE_DAYS}"
    if arguments.get("at") == "DATES" and not arguments.get("dates"):
        return "dates must be given when at is DATES"
    for date in arguments.get("dates") or []:
        if not _ISO.match(str(date)):
            return "dates must be YYYY-MM-DD"
    percentile = arguments.get("width_percentile")
    if percentile is not None and not 1 <= percentile <= 50:
        return "width_percentile must be between 1 and 50"
    window = arguments.get("window_days")
    if window is not None and not MIN_WINDOW_DAYS <= window <= MAX_WINDOW_DAYS:
        return f"window_days must be between {MIN_WINDOW_DAYS} and {MAX_WINDOW_DAYS}"
    pivot = arguments.get("pivot_window")
    if pivot is not None and not 2 <= pivot <= 20:
        return "pivot_window must be between 2 and 20"
    forward = arguments.get("forward_days")
    horizons = [forward] if isinstance(forward, int) else forward or []
    if any(not 1 <= h <= MAX_FORWARD for h in horizons):
        return f"forward_days must be between 1 and {MAX_FORWARD}"
    if len(horizons) > MAX_HORIZONS:
        return f"give at most {MAX_HORIZONS} forward_days"
    return None

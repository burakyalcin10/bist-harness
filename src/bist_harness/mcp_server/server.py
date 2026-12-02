"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

MCP server exposing the deterministic analysis tools (project brief, section 22).

Tools read the active market-data snapshot and never download. Every tool
* returns a summary, never a raw series,
* rounds percentages and prices to two decimals,
* reports bad input as ``{"error": {"code", "message"}}`` instead of raising,
* names the ``snapshot_id`` it read and carries a ``result_id`` that is identical for
  identical input and data.

Run over stdio:  uv run python -m bist_harness.mcp_server.server
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import inspect
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from mcp.server.mcpserver import MCPServer

from bist_harness.backtest.periods import TEST as TEST_PERIOD
from bist_harness.backtest.runner import run_variant
from bist_harness.backtest.strategies import FEATURE_FILTERS, StrategyContext
from bist_harness.data import fundamentals as fundamentals_data
from bist_harness.data import kap as kap_data
from bist_harness.data import macro as macro_data
from bist_harness.data import peers, snapshot
from bist_harness.data.market import DATA_SOURCE
from bist_harness.data.raw_prices import load_raw
from bist_harness.errors import DataUnavailableError
from bist_harness.features.table import build_feature_table
from bist_harness.harness import evidence, session
from bist_harness.quality.checks import check_price_series
from bist_harness.speech import features as speech_features
from bist_harness.speech import sources as speech_sources
from bist_harness.speech import verify as speech_verify
from bist_harness.speech.quality import LOW_QUALITY_WER
from bist_harness.tools import analytics, calendar_patterns, events, support_resistance
from bist_harness.tools.disclosure import quarter_reactions, summarize_reactions
from bist_harness.tools.fundamentals import fundamental_change, fundamental_metrics
from bist_harness.tools.indicators import add_all_indicators, indicator_state
from bist_harness.tools.macro import macro_context
from bist_harness.tools.news import TOPICS as NEWS_TOPICS
from bist_harness.tools.news import news_events
from bist_harness.tools.schemas import (
    INDICATORS,
    REVERSAL_EVENT_TYPES,
    STRATEGY_VARIANTS,
    WEEKDAY_PATTERNS,
    schema_table,
    validate_tool_call,
)
from bist_harness.tools.sector import rank_sector_relative_strength as rank_sector
from bist_harness.tools.sector import rank_sectors_vs_index as rank_sectors
from bist_harness.universe import REPO_ROOT, is_in_universe, load_universe, normalize_ticker

# 20 is offered only on the planned path (design 2026-12-02 §5); a legacy call never sends it
# (the harness rejects it there), so the outputs of existing calls are unchanged
FORWARD_DAYS = (1, 3, 5, 10, 20)
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
SECTOR_HORIZONS = (5, 10, 20, 60)
BENCHMARK = "XU100"
COVERAGE_SLACK_DAYS = 7

server = MCPServer(
    "bist-harness",
    instructions=(
        "Deterministic analysis tools for an educational BIST 100 research system. "
        "Outputs are historical evidence only, not investment advice."
    ),
)


def load_history(symbol: str) -> pd.DataFrame:
    """Full daily history of one stock or index from the active snapshot."""
    return snapshot.load_history(symbol)


def current_snapshot_id() -> str:
    return snapshot.active_snapshot_id()


def current_adjustments_id() -> str:
    return snapshot.adjustments_id()


def current_layers_id() -> str:
    return snapshot.layers_id()


def _parse_date(text: str) -> date | None:
    """A date written exactly as YYYY-MM-DD, or ``None``."""
    if not isinstance(text, str) or not _ISO_DATE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _versions() -> dict:
    """What identifies the data behind a result: snapshot, corrections file, the macro,
    fundamental and KAP layers with their reference tables, and the source."""
    return {
        "snapshot_id": current_snapshot_id(),
        "adjustments_id": current_adjustments_id(),
        "layers_id": current_layers_id(),
        "data_source": DATA_SOURCE,
    }


def _error(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def _with_result_id(tool: str, args: dict, output: dict) -> dict:
    canonical = json.dumps(
        {"tool": tool, "args": args, "output": output}, sort_keys=True, default=str
    )
    return {**output, "result_id": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]}


def _tool(fn):
    """Register ``fn`` as an MCP tool behind the strict argument check.

    Every call, from MCP or from Python, first goes through ``validate_tool_call``; a
    problem comes back as an ``INVALID_ARGUMENT`` error object. The MCP layer would
    otherwise convert arguments to the annotated types (``"5"`` becomes ``5``), so the
    registered entry takes the raw arguments and the published input schema is the one
    of ``TOOL_SCHEMAS``.
    """
    name = fn.__name__
    signature = inspect.signature(fn)
    # The server checks every call against the planned table: the legacy table plus the
    # planned path's overlays and tools (design 2026-12-02 §8). The model-facing legacy
    # definitions are not this table: a legacy run never sends what only it accepts.
    schemas = schema_table(planned=True)
    required = schemas[name]["parameters"]["required"]

    def refusal(given: dict) -> dict | None:
        # An optional argument sent as null is an argument left out.
        given = {k: v for k, v in given.items() if v is not None or k in required}
        problem = validate_tool_call(name, given, planned=True)
        return _error("INVALID_ARGUMENT", problem) if problem else None

    @functools.wraps(fn)
    def checked(*args, **kwargs):
        # A direct Python call may rely on the function's defaults; those count as given.
        try:
            bound = signature.bind(*args, **kwargs)
        except TypeError as exc:
            return _error("INVALID_ARGUMENT", str(exc))
        bound.apply_defaults()
        return refusal(dict(bound.arguments)) or fn(*args, **kwargs)

    def entry(**arguments):
        # Over MCP the arguments are exactly what the model sent: the schema decides.
        return refusal(arguments) or fn(**arguments)

    entry.__name__ = name
    entry.__doc__ = fn.__doc__
    entry.__signature__ = signature.replace(  # type: ignore[attr-defined]
        parameters=[p.replace(annotation=Any) for p in signature.parameters.values()],
        return_annotation=dict,
    )
    server.tool(description=schemas[name]["description"])(entry)
    registered = server._tool_manager.get_tool(name)
    registered.parameters = schemas[name]["parameters"]
    # Keep the arguments as the model sent them: no JSON pre-parsing of strings.
    object.__setattr__(registered.fn_metadata, "pre_parse_json", lambda data: data)
    return checked


def _coverage(history: pd.DataFrame, start: str, end: str) -> dict:
    """Say which dates the cached data really covers, and warn if the request goes beyond.

    The snapshot is only refreshed on purpose, so a request can ask for days it does not
    hold. The output must show that instead of silently answering for a shorter period.
    """
    first_day, last_day = history.index[0].date(), history.index[-1].date()
    first, last = str(first_day), str(last_day)
    # A few days without bars at either edge are weekends or holidays, not missing data.
    slack = timedelta(days=COVERAGE_SLACK_DAYS)
    starts_early = date.fromisoformat(start) < first_day - slack
    ends_late = date.fromisoformat(end) > last_day + slack
    warning = None
    if starts_early or ends_late:
        warning = (
            f"Requested period {start} to {end} extends beyond the available data "
            f"({first} to {last}); results cover the available part only."
        )
    return {"data_first_date": first, "data_last_date": last, "coverage_warning": warning}


def _load_window(
    symbol: str, start: str, end: str, *, index: bool = False
) -> tuple[str, pd.DataFrame, dict] | dict:
    """Validate the request; return (symbol, history up to ``end``, metadata) or an error.

    The metadata (data coverage, snapshot id, data source) goes into every tool output.
    A stock tool (``index=False``) also takes an index code: one price series either way
    (30 Nov design, Part A); a universe stock's output is unchanged.
    """
    if index:
        if normalize_ticker(symbol) not in snapshot.INDEX_SYMBOLS:
            known = ", ".join(snapshot.INDEX_SYMBOLS)
            return _error("UNKNOWN_INDEX", f"{symbol!r} is not available; indices: {known}.")
    elif not is_in_universe(symbol) and not snapshot.is_index(symbol):
        return _error("UNKNOWN_TICKER", f"{symbol!r} is not one of the 30 study-universe stocks.")
    start_date, end_date = _parse_date(start), _parse_date(end)
    if start_date is None or end_date is None:
        return _error("INVALID_DATE", "Dates must be written as YYYY-MM-DD.")
    if start_date >= end_date:
        return _error("INVALID_DATE_RANGE", "start must be earlier than end.")
    if end_date > date.today():
        return _error("FUTURE_DATE", "end is in the future; tools only report history.")
    name = normalize_ticker(symbol)
    try:
        history = load_history(name)
        versions = _versions()
    except (DataUnavailableError, ValueError) as exc:  # ValueError: a broken corrections file
        return _error("DATA_UNAVAILABLE", str(exc))
    meta = {**_coverage(history, start, end), **versions}
    history = history.loc[: pd.Timestamp(end)]
    if history.loc[pd.Timestamp(start) :].empty:
        return _error("DATA_UNAVAILABLE", f"No market data for {name} between {start} and {end}.")
    return name, history, meta


def _history_summary(tool: str, key: str, symbol: str, start: str, end: str) -> dict:
    loaded = _load_window(symbol, start, end, index=key == "index")
    if isinstance(loaded, dict):
        return loaded
    name, history, meta = loaded
    close = history.loc[pd.Timestamp(start) :, "Close"]
    first, last = float(close.iloc[0]), float(close.iloc[-1])
    args = {key: name, "start": start, "end": end}
    output = {
        **args,
        "rows": int(len(close)),
        "first_date": str(close.index[0].date()),
        "last_date": str(close.index[-1].date()),
        "first_close": round(first, 2),
        "last_close": round(last, 2),
        "period_return_pct": round((last / first - 1) * 100, 2),
        **meta,
    }
    return _with_result_id(tool, args, output)


@_tool
def get_stock_history(ticker: str, start: str, end: str) -> dict:
    return _history_summary("get_stock_history", "ticker", ticker, start, end)


@_tool
def get_index_history(index: str, start: str, end: str) -> dict:
    return _history_summary("get_index_history", "index", index, start, end)


@_tool
def calculate_indicators(ticker: str, start: str, end: str, indicators: list[str]) -> dict:
    loaded = _load_window(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, history, meta = loaded
    unknown = [i for i in indicators if i not in INDICATORS]
    if unknown:
        return _error("INVALID_ARGUMENT", f"indicators must be chosen from {INDICATORS}.")
    groups = list(indicators) or list(INDICATORS)
    args = {"ticker": name, "start": start, "end": end, "indicators": groups}
    output = {**args, **indicator_state(add_all_indicators(history), groups), **meta}
    return _with_result_id("calculate_indicators", args, output)


SUPPORT_RESISTANCE_METHOD = (
    "Pivot highs and lows of an 11-day centred window, known 5 trading days after they "
    "happen; pivots within the tolerance form one level. Strength = touches + 1.5 x "
    "touches in the last 60 trading days + 1.2 x high-volume reactions + one point per 5% "
    "of average move away from the level (at most 3). The list holds the strongest levels; "
    "the nearest support and resistance are taken from all levels found."
)
MAX_TOLERANCE = 0.10
MAX_LEVELS = 6


@_tool
def find_support_resistance(ticker: str, start: str, end: str, tolerance: float = 0.015) -> dict:
    loaded = _load_window(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, history, meta = loaded
    if not 0 < tolerance <= MAX_TOLERANCE:
        return _error("INVALID_ARGUMENT", f"tolerance must be above 0 and at most {MAX_TOLERANCE}.")
    window = history.loc[pd.Timestamp(start) :]
    found = support_resistance.find_support_resistance(window, tolerance=tolerance, max_levels=None)
    supports = [lv["level"] for lv in found if lv["kind"] == "support"]
    resistances = [lv["level"] for lv in found if lv["kind"] == "resistance"]
    warnings = []
    if len(window) < support_resistance.MIN_ROWS:
        warnings.append(
            f"TOO_FEW_BARS: the period has {len(window)} trading days; levels need at "
            f"least {support_resistance.MIN_ROWS}."
        )
    args = {"ticker": name, "start": start, "end": end, "tolerance": tolerance}
    output = {
        **args,
        "last_close": round(float(window["Close"].iloc[-1]), 2),
        "levels_found": len(found),
        "levels": found[:MAX_LEVELS],
        "nearest_support": max(supports) if supports else None,
        "nearest_resistance": min(resistances) if resistances else None,
        "warnings": warnings,
        "method": SUPPORT_RESISTANCE_METHOD,
        **meta,
    }
    return _with_result_id("find_support_resistance", args, output)


@_tool
def detect_reversal_events(
    ticker: str,
    start: str,
    end: str,
    event_type: str,
    forward_days: int = 5,
    direction: str = "BULLISH",
) -> dict:
    loaded = _load_window(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, history, meta = loaded
    if event_type not in REVERSAL_EVENT_TYPES:
        return _error("INVALID_ARGUMENT", f"event_type must be one of {REVERSAL_EVENT_TYPES}.")
    if forward_days not in FORWARD_DAYS:
        return _error("INVALID_ARGUMENT", f"forward_days must be one of {list(FORWARD_DAYS)}.")
    if direction not in events.DIRECTIONS:
        return _error("INVALID_ARGUMENT", f"direction must be one of {list(events.DIRECTIONS)}.")

    result = events.detect_events(
        history, event_type, direction, forward_days=forward_days, since=start
    )
    args = {
        "ticker": name,
        "start": start,
        "end": end,
        "event_type": event_type,
        "forward_days": forward_days,
        "direction": result["direction"],
    }
    return _with_result_id("detect_reversal_events", args, {**args, **result, **meta})


@_tool
def test_weekday_pattern(ticker: str, pattern: str, start: str, end: str) -> dict:
    loaded = _load_window(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, history, meta = loaded
    if pattern not in WEEKDAY_PATTERNS:
        return _error("INVALID_ARGUMENT", f"pattern must be one of {WEEKDAY_PATTERNS}.")
    result = calendar_patterns.evaluate_pattern(history, pattern, since=start)
    args = {"ticker": name, "pattern": pattern, "start": start, "end": end}
    return _with_result_id("test_weekday_pattern", args, {**args, **result, **meta})


def _check_as_of(as_of: str) -> dict | None:
    day = _parse_date(as_of)
    if day is None:
        return _error("INVALID_DATE", "Dates must be written as YYYY-MM-DD.")
    if day > date.today():
        return _error("FUTURE_DATE", "as_of is in the future; tools only report history.")
    return None


@_tool
def rank_sector_relative_strength(sector: str, horizon_days: int, as_of: str) -> dict:
    problem = _check_as_of(as_of)
    if problem:
        return problem
    if horizon_days not in SECTOR_HORIZONS:
        return _error("INVALID_ARGUMENT", f"horizon_days must be one of {list(SECTOR_HORIZONS)}.")
    try:
        group = peers.resolve_sector(sector)
    except KeyError:
        names = ", ".join(peers.load_peer_groups())
        return _error("UNKNOWN_SECTOR", f"{sector!r} is not a sector of the universe: {names}.")
    try:
        versions = _versions()
    except DataUnavailableError as exc:
        return _error("DATA_UNAVAILABLE", str(exc))

    closes: dict[str, pd.Series] = {}
    for symbol in (*group.members, BENCHMARK):
        try:
            closes[symbol] = load_history(symbol)["Close"]
        except DataUnavailableError:
            continue
        except ValueError as exc:  # a broken corrections file must not pass silently
            return _error("DATA_UNAVAILABLE", str(exc))
    result = rank_sector(
        closes, group, horizon_days=horizon_days, as_of=as_of, benchmark=closes.get(BENCHMARK)
    )
    if not result["members"]:
        return _error("DATA_UNAVAILABLE", f"No market data for the {group.name} group on {as_of}.")
    args = {"sector": group.name, "horizon_days": horizon_days, "as_of": as_of}
    output = {**result, "benchmark": BENCHMARK, **versions}
    return _with_result_id("rank_sector_relative_strength", args, output)


@_tool
def rank_sectors_vs_index(horizon_days: int, as_of: str) -> dict:
    """Every sector against XU100 (30 Nov design, Part B); only data up to ``as_of``."""
    problem = _check_as_of(as_of)
    if problem:
        return problem
    if horizon_days not in SECTOR_HORIZONS:
        return _error("INVALID_ARGUMENT", f"horizon_days must be one of {list(SECTOR_HORIZONS)}.")
    try:
        groups = peers.load_peer_groups()
        versions = _versions()
    except DataUnavailableError as exc:
        return _error("DATA_UNAVAILABLE", str(exc))

    closes: dict[str, pd.Series] = {}
    symbols = dict.fromkeys(m for group in groups.values() for m in group.members)
    for symbol in (*symbols, BENCHMARK):
        try:
            closes[symbol] = load_history(symbol)["Close"]
        except DataUnavailableError:
            continue
        except ValueError as exc:  # a broken corrections file must not pass silently
            return _error("DATA_UNAVAILABLE", str(exc))
    result = rank_sectors(
        closes,
        groups.values(),
        horizon_days=horizon_days,
        as_of=as_of,
        benchmark=closes.get(BENCHMARK),
        benchmark_name=BENCHMARK,
    )
    if result["benchmark_return_pct"] is None or not result["sectors"]:
        return _error(
            "DATA_UNAVAILABLE",
            f"No {horizon_days}-day ranking of the sectors against {BENCHMARK} on {as_of}.",
        )
    args = {"horizon_days": horizon_days, "as_of": as_of}
    return _with_result_id("rank_sectors_vs_index", args, {**result, **versions})


def load_statements() -> pd.DataFrame:
    """Statement items of every stock from the active snapshot."""
    return fundamentals_data.load_statements()


def load_disclosure_calendar() -> pd.DataFrame:
    return fundamentals_data.load_disclosure_calendar()


FUNDAMENTAL_SOURCES = (
    "Statements: İş Yatırım public financial-statement service (cumulative values per "
    "reporting period). Publication times: KAP financial-report disclosures. A period is "
    "used from the first trading day whose close follows its publication."
)
MAX_QUARTERS = 8


def _fundamental_inputs(ticker: str, as_of: str) -> dict | tuple:
    """Validate and load what both fundamental tools need, or return an error object."""
    if not is_in_universe(ticker):
        return _error("UNKNOWN_TICKER", f"{ticker!r} is not one of the 30 study-universe stocks.")
    problem = _check_as_of(as_of)
    if problem:
        return problem
    name = normalize_ticker(ticker)
    try:
        statements, calendar = load_statements(), load_disclosure_calendar()
        versions = _versions()
    except (DataUnavailableError, ValueError) as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    try:
        cpi = macro_data.cpi_index(load_macro("cpi"))
    except DataUnavailableError:
        cpi = None
    try:
        close = load_history(name)["Close"]
    except (DataUnavailableError, ValueError):
        close = None
    versions["data_source"] = FUNDAMENTAL_SOURCES
    return name, statements, calendar, cpi, close, versions


def _no_statement(name: str, as_of: str) -> dict:
    return _error("DATA_UNAVAILABLE", f"No financial statement of {name} was public on {as_of}.")


def _add_reactions(result: dict, name: str, calendar, close, as_of: str) -> None:
    """Attach the post-disclosure price reaction to each quarter and a summary of all."""
    fields = (
        ("reaction_1d_pct", "return_1d_pct"),
        ("reaction_5d_pct", "return_5d_pct"),
        ("reaction_20d_pct", "return_20d_pct"),
        ("abnormal_vs_index_5d_pct", "abnormal_vs_index_5d_pct"),
        ("abnormal_vs_peers_5d_pct", "abnormal_vs_peers_5d_pct"),
    )
    if close is None:
        for quarter in result["quarters"]:
            quarter.update({key: None for key, _ in fields})
        result["reaction_summary"] = None
        return
    peer_closes: dict[str, pd.Series] = {}
    for member in peers.peer_group_of(name).members:
        if member != name:
            try:
                peer_closes[member] = load_history(member)["Close"]
            except (DataUnavailableError, ValueError):
                continue
    try:
        benchmark = load_history(BENCHMARK)["Close"]
    except (DataUnavailableError, ValueError):
        benchmark = None
    known = calendar[calendar["ticker"] == name]
    table = quarter_reactions(known, close, benchmark=benchmark, peers=peer_closes, as_of=as_of)
    by_period = {row["period"]: row for row in table.to_dict("records")}
    for quarter in result["quarters"]:
        row = by_period.get(quarter["period"], {})
        for key, column in fields:
            value = row.get(column)
            quarter[key] = None if value is None or pd.isna(value) else float(value)
    result["reaction_summary"] = summarize_reactions(table)


@_tool
def get_fundamental_metrics(ticker: str, as_of: str) -> dict:
    loaded = _fundamental_inputs(ticker, as_of)
    if isinstance(loaded, dict):
        return loaded
    name, statements, calendar, cpi, close, versions = loaded
    result = fundamental_metrics(
        statements,
        calendar,
        ticker=name,
        as_of=as_of,
        close=close,
        cpi=cpi,
        raw_prices=load_raw(name),
    )
    if result is None:
        return _no_statement(name, as_of)
    args = {"ticker": name, "as_of": as_of}
    return _with_result_id("get_fundamental_metrics", args, {**result, **versions})


@_tool
def calculate_fundamental_change(ticker: str, as_of: str, periods: int = 4) -> dict:
    loaded = _fundamental_inputs(ticker, as_of)
    if isinstance(loaded, dict):
        return loaded
    name, statements, calendar, cpi, close, versions = loaded
    if (
        isinstance(periods, bool)
        or not isinstance(periods, int)
        or not 1 <= periods <= MAX_QUARTERS
    ):
        return _error(
            "INVALID_ARGUMENT", f"periods must be a whole number from 1 to {MAX_QUARTERS}."
        )
    result = fundamental_change(
        statements, calendar, ticker=name, as_of=as_of, periods=periods, cpi=cpi
    )
    if result is None:
        return _no_statement(name, as_of)
    _add_reactions(result, name, calendar, close, as_of)
    args = {"ticker": name, "as_of": as_of, "periods": periods}
    return _with_result_id("calculate_fundamental_change", args, {**args, **result, **versions})


def load_disclosures() -> pd.DataFrame:
    """KAP disclosure metadata from the active snapshot."""
    return kap_data.load_disclosures()


NEWS_SOURCE = (
    "KAP (public disclosure platform) material-event disclosures: metadata only, with "
    "the official publication time. Context, not a substitute for numerical data."
)


@_tool
def get_news_events(
    start: str, end: str, ticker: str | None = None, topic: str | None = None
) -> dict:
    problem = _period_problem(start, end)
    if problem:
        return problem
    if ticker is not None and not is_in_universe(ticker):
        return _error("UNKNOWN_TICKER", f"{ticker!r} is not one of the 30 study-universe stocks.")
    if topic is not None and topic not in NEWS_TOPICS:
        return _error("INVALID_ARGUMENT", f"topic must be one of {list(NEWS_TOPICS)}.")
    try:
        disclosures = load_disclosures()
        versions = _versions()
    except DataUnavailableError as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    result = news_events(disclosures, start=start, end=end, ticker=ticker, topic=topic)
    first_held = disclosures["published_at"].min() if len(disclosures) else None
    result["data_first_date"] = None if first_held is None else str(first_held.date())
    if first_held is not None and pd.Timestamp(start) < first_held.normalize():
        result["warnings"].append(
            f"COVERAGE_STARTS_LATER: disclosures are held from {first_held.date()}; "
            "earlier days are not covered, which is not the same as no disclosure."
        )
    versions["data_source"] = NEWS_SOURCE
    args = {"start": start, "end": end, "ticker": result["ticker"], "topic": topic}
    return _with_result_id("get_news_events", args, {**result, **versions})


def study_results_path() -> Path | None:
    """The recorded test-period result file: ``BIST_STUDY_RESULTS`` if set (a missing
    file is ``None``), else the first ``runs/study-test-*.json``, else ``None``."""
    override = os.environ.get("BIST_STUDY_RESULTS")
    if override:
        path = Path(override)
        return path if path.is_file() else None
    return next(iter(sorted((REPO_ROOT / "runs").glob("study-test-*.json"))), None)


STRATEGY_METRICS = (
    "trades",
    "win_rate_pct",
    "average_trade_return_pct",
    "cumulative_return_pct",
    "max_drawdown_pct",
    "benchmark_xu100_return_pct",
    "excess_vs_xu100_pct",
    "benchmark_buy_and_hold_return_pct",
    "excess_vs_buy_and_hold_pct",
)
# Row fields copied from the file when it holds them (never computed): the signal count,
# the CAGR and the Sharpe ratio. They are added after the result id (see below).
STRATEGY_EXTRAS = ("signals", "cagr_pct", "sharpe")


def get_preregistered_strategy_results() -> dict:
    """Read-only view of the recorded pre-registered test run. Harness only: not an MCP
    tool and not in ``TOOL_SCHEMAS``; it never runs a backtest."""
    path = study_results_path()
    if path is None:
        return _error("DATA_UNAVAILABLE", "No recorded study-test results file was found.")
    try:
        raw = path.read_bytes()
        data = json.loads(raw)
        backtests = data["backtests"]
        first = next(iter(backtests.values()))
        output = {
            "source_file": path.name,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "start": data["start"],
            "end": data["end"],
            "universe_size": len(first["universe"]),
            "holding_days": first["holding_days"],
            "cost_per_side_pct": first["cost_per_side_pct"],
            "universe_wide": True,
            # each rule verbatim (None when the file has none); each recorded caveat
            # prefixed with its strategy code
            "strategies": [
                {
                    "strategy": name,
                    "rule": row.get("rule"),
                    **{m: row[m] for m in STRATEGY_METRICS},
                }
                for name, row in backtests.items()
            ],
            "warnings": [
                f"{name}: {text}"
                for name, row in backtests.items()
                for text in row.get("warnings") or []
                if isinstance(text, str) and text
            ],
        }
        extras = [{m: row[m] for m in STRATEGY_EXTRAS if m in row} for row in backtests.values()]
    except (OSError, ValueError, KeyError, TypeError, StopIteration, AttributeError):
        return _error("DATA_UNAVAILABLE", f"{path.name} could not be read as study results.")
    output = _with_result_id("get_preregistered_strategy_results", {}, output)
    # signals, cagr_pct and sharpe are added to each row AFTER the result id, so they are not
    # hashed (as effective_end in run_backtest): the recorded runs that read this file (a
    # refused advice question's past record) were hashed without them and must still replay
    # MATCH. A field the file does not hold is left out, never filled in.
    for row, more in zip(output["strategies"], extras, strict=True):
        row.update(more)
    return output


def _period_problem(start: str, end: str) -> dict | None:
    """Error object for a bad period, or ``None``."""
    start_date, end_date = _parse_date(start), _parse_date(end)
    if start_date is None or end_date is None:
        return _error("INVALID_DATE", "Dates must be written as YYYY-MM-DD.")
    if start_date >= end_date:
        return _error("INVALID_DATE_RANGE", "start must be earlier than end.")
    if end_date > date.today():
        return _error("FUTURE_DATE", "end is in the future; tools only report history.")
    return None


def load_macro(name: str) -> pd.DataFrame:
    """One macro series from the active snapshot."""
    return macro_data.load_macro(name)


MACRO_SOURCES = (
    "USD/TRY and EUR/TRY: Yahoo Finance daily closes. Policy rate: TCMB one-week repo "
    "decision table. Fed target range: Federal Reserve open-market page. CPI: TCMB "
    "consumer-price table (TÜİK figures), counted from its release day."
)


@_tool
def get_macro_context(start: str, end: str) -> dict:
    problem = _period_problem(start, end)
    if problem:
        return problem
    series: dict[str, pd.DataFrame] = {}
    missing = None
    for name in macro_data.SERIES:
        try:
            series[name] = load_macro(name)
        except DataUnavailableError as exc:
            missing = exc
    if not series:
        return _error("DATA_UNAVAILABLE", str(missing))
    try:
        versions = _versions()
    except DataUnavailableError as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    args = {"start": start, "end": end}
    output = {**macro_context(series, start=start, end=end), **versions}
    output["data_source"] = MACRO_SOURCES
    return _with_result_id("get_macro_context", args, output)


def _feature_layers(strategy: str) -> dict:
    """Load the layers a variant needs for its feature table, or return an error object."""
    try:
        layers: dict = {
            "statements": load_statements(),
            "calendar": load_disclosure_calendar(),
            "disclosures": None,
        }
    except (DataUnavailableError, ValueError) as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    macro: dict[str, pd.DataFrame] = {}
    for name in macro_data.SERIES:
        try:
            macro[name] = load_macro(name)
        except DataUnavailableError as exc:
            if name == "policy_rate" and "macro" in FEATURE_FILTERS[strategy]:
                return _error("DATA_UNAVAILABLE", str(exc))
    layers["macro"] = macro
    layers["cpi_index"] = macro_data.cpi_index(macro["cpi"]) if "cpi" in macro else None
    if "news" in FEATURE_FILTERS[strategy]:
        try:
            layers["disclosures"] = load_disclosures()
        except DataUnavailableError as exc:
            return _error("DATA_UNAVAILABLE", str(exc))
    return layers


@_tool
def run_backtest(strategy: str, universe: list[str], start: str, end: str) -> dict:
    problem = _period_problem(start, end)
    if problem:
        return problem
    if strategy not in STRATEGY_VARIANTS:
        return _error("INVALID_ARGUMENT", f"strategy must be one of {STRATEGY_VARIANTS}.")
    if not isinstance(universe, list) or not all(isinstance(t, str) for t in universe):
        return _error("INVALID_ARGUMENT", "universe must be a list of tickers (empty for all).")
    unknown = [t for t in universe if not is_in_universe(t)]
    if unknown:
        return _error("UNKNOWN_TICKER", f"{unknown} are not among the 30 study-universe stocks.")
    needs_features = strategy in FEATURE_FILTERS
    effective_start = start
    if needs_features and end < TEST_PERIOD[0]:
        return _error(
            "INVALID_DATE_RANGE",
            f"{strategy} uses fundamentals and is defined from {TEST_PERIOD[0]} on.",
        )
    tickers = [normalize_ticker(t) for t in universe] or list(load_universe()["ticker"])
    tickers = list(dict.fromkeys(tickers))

    try:
        versions = _versions()
        benchmark_all = load_history(BENCHMARK)["Close"]
        benchmark = benchmark_all.loc[: pd.Timestamp(end)]
    except (DataUnavailableError, ValueError) as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    warnings: list[str] = []
    histories: dict[str, pd.DataFrame] = {}
    peer_closes: dict[str, pd.Series] = {}
    for ticker in tickers:
        try:
            histories[ticker] = load_history(ticker).loc[: pd.Timestamp(end)]
        except DataUnavailableError:
            warnings.append(f"NO_DATA: {ticker} is not in the snapshot and was left out.")
            continue
        except ValueError as exc:
            return _error("DATA_UNAVAILABLE", str(exc))
        for member in peers.peer_group_of(ticker).members:
            if member not in peer_closes:
                try:
                    peer_closes[member] = load_history(member)["Close"].loc[: pd.Timestamp(end)]
                except (DataUnavailableError, ValueError):
                    continue
    in_period = [t for t, h in histories.items() if not h.loc[pd.Timestamp(start) :].empty]
    if not in_period or benchmark.loc[pd.Timestamp(start) :].empty:
        return _error("DATA_UNAVAILABLE", f"No market data between {start} and {end}.")

    data_first = benchmark.index[0]
    if pd.Timestamp(start) < data_first - timedelta(days=COVERAGE_SLACK_DAYS):
        warnings.append(
            f"DATA_STARTS_LATER: market data begin on {data_first.date()}; the backtest "
            f"covers the part of the period from that day on."
        )
    features = None
    if needs_features:
        # The Sprint 3 warning about a restating statement source is gone: the layer is
        # rebuilt from the as-published KAP reports (K-055).
        if start < TEST_PERIOD[0]:
            effective_start = TEST_PERIOD[0]
            warnings.append(
                f"NOT_AVAILABLE_BEFORE_2025: {strategy} uses fundamentals; signals before "
                f"{TEST_PERIOD[0]} were not traded."
            )
        layers = _feature_layers(strategy)
        if "error" in layers:
            return layers
        features = {
            t: build_feature_table(
                t, histories[t], peer_closes=peer_closes, benchmark=benchmark, **layers
            )
            for t in in_period
        }
    context = StrategyContext(
        histories={t: histories[t] for t in in_period},
        peer_closes=peer_closes,
        benchmark=benchmark,
        features=features,
        disclosure_calendar=None if features is None else layers["calendar"],
    )
    result = run_variant(strategy, context, start=effective_start, end=end)
    result["effective_start"] = effective_start
    result["data_first_date"] = str(data_first.date())
    args = {"strategy": strategy, "universe": tickers, "start": start, "end": end}
    output = {**args, **result, "benchmark": BENCHMARK, "warnings": warnings, **versions}
    output = _with_result_id("run_backtest", args, output)
    # effective_end is a derived field added AFTER the result id, so it is not hashed: the
    # recorded runs were hashed without it and must still replay MATCH. It is the window end
    # when the data cover it, else the last data date inside the window (None: no data).
    if len(benchmark_all) and benchmark_all.index[-1] >= pd.Timestamp(end):
        output["effective_end"] = end
    else:
        output["effective_end"] = str(benchmark.index[-1].date()) if len(benchmark) else None
    return output


APPROVED_VIDEOS = speech_sources.APPROVED_PATH
SPEECH_DIR = speech_sources.SPEECH_DIR  # patched in tests; the repo's files are never read there
SPEECH_SOURCE = (
    "Approved public speech segments from the publisher's own site (list: "
    "approved_videos.csv). Audio transcribed locally (faster-whisper small, int8, CPU); "
    "topics, claims, stance and uncertainty are a deterministic keyword and pattern pass. "
    "Rate claims are checked against the system's own rate series. Context only."
)
SPEECH_LIST_UNAVAILABLE = (
    "The approved speech source list (approved_videos.csv) is missing, empty or invalid."
)
LOW_TRANSCRIPT_WARNING = (
    "LOW_TRANSCRIPT_QUALITY: Video transcript quality is low (WER {wer:.2f} > "
    f"{LOW_QUALITY_WER:.2f} against the official transcript)."
)
NO_RATE_SERIES_WARNING = (
    "NO_RATE_SERIES: the {series} series is not in the snapshot; the rate claims of this "
    "speech are unverifiable."
)


def _speech_unavailable(source_id: str, reason: str) -> dict:
    return _error("DATA_UNAVAILABLE", f"The transcript of {source_id} cannot be used: {reason}.")


def _rate_table(series: str) -> pd.DataFrame | None:
    try:
        return load_macro(series)
    except DataUnavailableError:
        return None


@_tool
def get_speech_features(source_id: str) -> dict:
    try:
        sources = speech_sources.load_sources(APPROVED_VIDEOS)
    except (OSError, ValueError, TypeError, AttributeError):  # a short row has None cells
        return _error("DATA_UNAVAILABLE", SPEECH_LIST_UNAVAILABLE)
    if not sources:
        return _error("DATA_UNAVAILABLE", SPEECH_LIST_UNAVAILABLE)
    source = sources.get(source_id)
    if source is None:
        return _error("UNKNOWN_SOURCE", f"{source_id!r} is not an approved video source.")
    path = SPEECH_DIR / "transcripts" / f"{source_id}.json"
    try:
        raw = path.read_bytes()
        transcript = json.loads(raw)
        segments = transcript["segments"]
        wer = float(transcript["wer"])
        if not isinstance(segments, list):
            raise TypeError("segments is not a list")
        sents = speech_features.sentences(segments)
    except FileNotFoundError:
        return _speech_unavailable(source_id, "there is no transcript file")
    except (OSError, ValueError, KeyError, TypeError):
        return _speech_unavailable(source_id, "the transcript file is damaged")
    words = sum(len(str(seg.get("text", "")).split()) for seg in segments)
    table = _rate_table(source.rate_series)
    claims = []
    for claim in speech_features.numeric_claims(sents):
        status, checked_against = speech_verify.verify_claim(
            claim, meeting_date=source.meeting_date, rate_series=source.rate_series, table=table
        )
        claims.append({**claim, "verification": status, "checked_against": checked_against})
    low_quality = wer > LOW_QUALITY_WER
    warnings = []
    if low_quality:
        warnings.append(LOW_TRANSCRIPT_WARNING.format(wer=wer))
    if table is None:
        warnings.append(NO_RATE_SERIES_WARNING.format(series=source.rate_series))
    try:
        versions = _versions()
    except DataUnavailableError as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    row = json.dumps(dataclasses.asdict(source), sort_keys=True).encode("utf-8")
    speech_id = hashlib.sha256(raw + row).hexdigest()[:8]
    args = {"source_id": source_id}
    output = {
        **args,
        "title": source.title,
        "speaker": source.speaker,
        "channel": source.channel,
        "page_url": source.page_url,
        "media_url": source.media_url,
        "published_at": source.published_at,
        "meeting_date": source.meeting_date,
        "language": source.language,
        "segment_start_s": source.segment_start_s,
        "segment_end_s": source.segment_end_s,
        "words": words,
        "asr_wer": round(wer, 4),
        "asr_wer_threshold": LOW_QUALITY_WER,
        "asr_low_quality": low_quality,
        **speech_features.stance(sents),
        **speech_features.uncertainty(sents, words),
        "context_only": True,
        "speech_id": speech_id,
        "topics": speech_features.topics(sents),
        "claims": claims,
        "warnings": warnings,
        **versions,
        "data_source": SPEECH_SOURCE,
    }
    return _with_result_id("get_speech_features", args, output)


@_tool
def build_evidence_bundle(analysis_id: str) -> dict:
    analysis = session.resolve(analysis_id)
    if analysis is None:
        return _error("UNKNOWN_ANALYSIS", f"{analysis_id!r} is not a known analysis.")
    intent = analysis.intent or {}
    scenario = intent.get("scenario")
    language = intent.get("language") if intent.get("language") in ("tr", "en") else "en"
    items = evidence.build_evidence(analysis, language=language)
    args = {"analysis_id": analysis_id}
    output = {
        **args,
        "scenario": scenario,
        "language": language,
        "evidence": [dataclasses.asdict(item) for item in items],
        "committed_labels": [item.label for item in items if item.committed],
        "missing_requirements": evidence.missing_requirements(items, scenario),
        "warnings": evidence.collect_warnings(analysis, language=language),
        **_versions(),
    }
    return _with_result_id("build_evidence_bundle", args, output)


def _tool_tickers(arguments: dict) -> list[str]:
    tickers = []
    if isinstance(arguments.get("ticker"), str):
        tickers.append(arguments["ticker"])
    # ``tickers`` and ``compare_with``: the planned path's window_stats (no legacy tool has them)
    for key in ("universe", "tickers", "compare_with"):
        if isinstance(arguments.get(key), list):
            tickers.extend(t for t in arguments[key] if isinstance(t, str))
    return tickers


def _periods_end(arguments: dict) -> str | None:
    """The last end date of a planned call's ``periods`` (no legacy tool has them)."""
    ends = [
        p.get("end")
        for p in arguments.get("periods") or []
        if isinstance(p, dict) and isinstance(p.get("end"), str)
    ]
    return max(ends) if ends else None


def _finding(code: str, severity: str, message: str, count: int, source: str) -> dict:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "count": count,
        "source": source,
    }


def _quality_findings(analysis: session.Analysis) -> tuple[list[dict], list[dict]]:
    """Series checks for every stock and period of the analysis, plus tool warnings.

    Only calls that ran count: a rejected proposal (``allowed=False``, never executed) and a
    call whose output is an error describe no data the analysis uses, the same rule as the
    gate's ``_usable``.
    """
    findings: list[dict] = []
    periods: dict[tuple[str, str], None] = {}
    for call in analysis.tool_calls:
        if not call.allowed or (isinstance(call.output, dict) and "error" in call.output):
            continue
        end = (
            call.arguments.get("end") or call.arguments.get("as_of") or _periods_end(call.arguments)
        )
        if isinstance(end, str):
            for ticker in _tool_tickers(call.arguments):
                # an index used as the subject is checked like a stock (Part A)
                if is_in_universe(ticker) or snapshot.is_index(ticker):
                    periods[(normalize_ticker(ticker), end)] = None
        output = call.output if isinstance(call.output, dict) else {}
        texts = [output.get("coverage_warning"), output.get("sample_warning")]
        texts += output.get("warnings") or []
        for text in texts:
            if isinstance(text, str) and text:
                findings.append(
                    _finding("TOOL_WARNING", "soft", text, 1, f"{call.tool} #{call.seq}")
                )
    try:
        calendar = load_history(BENCHMARK).index
    except (DataUnavailableError, ValueError):
        calendar = None
    checked: list[dict] = []
    for ticker, end in periods:
        subject = f"{ticker} to {end}"
        try:
            history = load_history(ticker).loc[: pd.Timestamp(end)]
            series = check_price_series(history, as_of=end, expected_days=calendar)
        except (DataUnavailableError, ValueError) as exc:
            checked.append({"ticker": ticker, "as_of": end, "rows": 0})
            findings.append(_finding("DATA_UNAVAILABLE", "hard", str(exc), 1, subject))
            continue
        checked.append({"ticker": ticker, "as_of": end, "rows": int(len(history))})
        findings += [_finding(f.code, f.severity, f.message, f.count, subject) for f in series]
    return findings, checked


@_tool
def check_data_quality(analysis_id: str) -> dict:
    analysis = session.resolve(analysis_id)
    if analysis is None:
        return _error("UNKNOWN_ANALYSIS", f"{analysis_id!r} is not a known analysis.")
    try:
        versions = _versions()
    except DataUnavailableError as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    findings, checked = _quality_findings(analysis)
    if any(f["severity"] == "hard" for f in findings):
        status = "HARD_BLOCK"
    else:
        status = "PASS_WITH_WARNINGS" if findings else "PASS"
    args = {"analysis_id": analysis_id}
    output = {**args, "status": status, "findings": findings, "checked": checked, **versions}
    return _with_result_id("check_data_quality", args, output)


# --- planned path: composable tools over one engine (design 2026-12-02 §5) ----------------
def _planned_frame(symbol: str, start: str, end: str):
    """``(name, series frame over the whole history, metadata)`` or an error.

    The frame keeps the days after ``end``: forward returns of an event near a period's end
    read them (history, not a forecast; every definition says so)."""
    loaded = _load_window(symbol, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, _, meta = loaded
    try:
        frame = analytics.series_frame(load_history(name))
    except (DataUnavailableError, ValueError) as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    return name, frame, meta


def _span(periods: list[dict]) -> tuple[str, str]:
    return min(p["start"] for p in periods), max(p["end"] for p in periods)


def _planned_output(tool: str, args: dict, result: dict, meta: dict) -> dict:
    return _with_result_id(tool, args, {**args, **result, **meta})


@_tool
def window_stats(
    tickers: list[str],
    periods: list[dict],
    measures: list[str],
    compare_with: list[str] | None = None,
    window_days: int | None = None,
) -> dict:
    start, end = _span(periods)
    frames, meta = {}, {}
    for symbol in [*tickers, *(compare_with or [])]:
        loaded = _planned_frame(symbol, start, end)
        if isinstance(loaded, dict):
            return loaded
        name, frame, meta = loaded
        frames.setdefault(name, frame)
    others = [normalize_ticker(t) for t in compare_with or []]
    args = {
        "tickers": [normalize_ticker(t) for t in tickers],
        "periods": periods,
        "measures": measures,
        "compare_with": others,
    }
    if window_days is not None:  # only then: a call without it keeps its result id
        args["window_days"] = window_days
    result = analytics.window_stats(
        frames, periods, measures, others, window_days or analytics.WINDOW_DAYS
    )
    return _planned_output("window_stats", args, result, meta)


@_tool
def indicator_values(
    ticker: str,
    periods: list[dict],
    at: str,
    fields: list[str],
    dates: list[str] | None = None,
) -> dict:
    loaded = _planned_frame(ticker, *_span(periods))
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    args = {"ticker": name, "periods": periods, "at": at, "fields": fields, "dates": dates or []}
    result = analytics.indicator_values(frame, periods, at, dates, fields)
    return _planned_output("indicator_values", args, result, meta)


@_tool
def scan_events(
    ticker: str,
    periods: list[dict],
    conditions: list[dict],
    match: str,
    forward_days: list[int],
    success: str = "UP",
    split: dict | None = None,
) -> dict:
    loaded = _planned_frame(ticker, *_span(periods))
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    args = {
        "ticker": name,
        "periods": periods,
        "conditions": conditions,
        "match": match,
        "forward_days": forward_days,
        "success": success,
    }
    extra: dict = {}
    if split is not None:
        other = _planned_frame(split["ticker"], *_span(periods))
        if isinstance(other, dict):
            return other
        other_name, other_frame, _ = other
        level = split["close_above"]
        condition = {"series": "CLOSE", "op": ">", "value_series": level}
        holds = analytics.condition_mask(other_frame, [condition], "ALL").astype(float)
        defined = other_frame["CLOSE"].notna() & other_frame[level].notna()
        args["split"] = {"ticker": other_name, "close_above": level}
        extra = {
            "split": holds.where(defined),
            "split_rule": f"{other_name} {analytics.describe_condition(condition)}",
        }
    result = analytics.scan_events(
        frame, periods, conditions, match, forward_days, success, **extra
    )
    return _planned_output("scan_events", args, result, meta)


# The sector a sector index measures (the only sector index with a peer group).
INDEX_SECTOR = {"XBANK": "Banking"}


@_tool
def laggard_catchup(
    start: str,
    end: str,
    forward_days: list[int],
    sector: str | None = None,
    benchmark: str | None = None,
    market: str | None = None,
    lookback_days: int = 60,
) -> dict:
    """Sector laggards at month ends and their excess return afterwards (decision G-18).

    The members are the sector's peer group: its study stocks and its reference stocks (a
    sector study needs the whole sector; no label is given on a reference stock)."""
    for code in (benchmark, market):
        if code is not None and not snapshot.is_index(code):
            known = ", ".join(snapshot.INDEX_SYMBOLS)
            return _error("UNKNOWN_INDEX", f"{code!r} is not an index; indices: {known}.")
    bench_name = normalize_ticker(benchmark) if benchmark else None
    wanted = sector or INDEX_SECTOR.get(bench_name or "")
    group_name = peers.sector_group(wanted) if wanted else None
    if group_name is None:
        return _error("UNKNOWN_SECTOR", f"{wanted!r} names no sector peer group.")
    group = peers.resolve_sector(group_name)
    loaded = _load_window(bench_name or group.universe[0], start, end, index=bool(bench_name))
    if isinstance(loaded, dict):
        return loaded
    _, _, meta = loaded
    try:
        closes = {t: load_history(t)["Close"] for t in group.members}
        bench = load_history(bench_name)["Close"] if bench_name else None
        market_name = normalize_ticker(market) if market else None
        mkt = load_history(market_name)["Close"] if market_name else None
    except (DataUnavailableError, ValueError, KeyError) as exc:
        return _error("DATA_UNAVAILABLE", str(exc))
    args = {
        "sector": group.name,
        "benchmark": bench_name,
        "market": market_name,
        "start": start,
        "end": end,
        "lookback_days": lookback_days,
        "forward_days": forward_days,
    }
    result = analytics.laggard_catchup(
        closes,
        start,
        end,
        lookback_days,
        forward_days,
        benchmark=bench,
        benchmark_name=bench_name or "SECTOR_MEDIAN",
        market=mkt,
        market_name=market_name,
        reference=group.reference,
    )
    return _planned_output("laggard_catchup", args, result, meta)


@_tool
def backtest_rule(
    ticker: str,
    periods: list[dict],
    conditions: list[dict],
    match: str,
    entry: str,
    hold_days: int,
    exit_conditions: list[dict] | None = None,
    exit_match: str | None = None,
    exit_timing: str | None = None,
) -> dict:
    loaded = _planned_frame(ticker, *_span(periods))
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    args = {
        "ticker": name,
        "periods": periods,
        "conditions": conditions,
        "match": match,
        "entry": entry,
        "hold_days": hold_days,
    }
    if exit_conditions:  # only then: a rule without them keeps its result id
        args["exit_conditions"] = exit_conditions
        args["exit_match"] = exit_match or "ANY"
    if exit_timing is not None:  # only then: a rule without it keeps its result id
        args["exit_timing"] = exit_timing
    result = analytics.backtest_rule(
        frame,
        periods,
        conditions,
        match,
        entry,
        hold_days,
        exit_conditions=exit_conditions,
        exit_match=exit_match or "ANY",
        exit_timing=exit_timing or "SAME_CLOSE",
    )
    return _planned_output("backtest_rule", args, result, meta)


@_tool
def seasonality(ticker: str, start: str, end: str) -> dict:
    loaded = _planned_frame(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    args = {"ticker": name, "start": start, "end": end}
    return _planned_output("seasonality", args, analytics.seasonality(frame, start, end), meta)


@_tool
def return_distribution(
    ticker: str,
    start: str,
    end: str,
    confidence: list[float] | None = None,
    exclude_days: list[int] | None = None,
) -> dict:
    loaded = _planned_frame(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    levels = confidence or [95, 99]
    excluded = exclude_days or [5, 10]
    args = {
        "ticker": name,
        "start": start,
        "end": end,
        "confidence": levels,
        "exclude_days": excluded,
    }
    result = analytics.return_distribution(frame, start, end, levels, excluded)
    return _planned_output("return_distribution", args, result, meta)


@_tool
def correlation(tickers: list[str], start: str, end: str, frequency: str = "DAILY") -> dict:
    closes, meta = {}, {}
    for symbol in tickers:
        loaded = _planned_frame(symbol, start, end)
        if isinstance(loaded, dict):
            return loaded
        name, frame, meta = loaded
        closes.setdefault(name, frame["CLOSE"])
    args = {"tickers": list(closes), "start": start, "end": end, "frequency": frequency}
    result = analytics.correlation(closes, start, end, frequency)
    return _planned_output("correlation", args, result, meta)


@_tool
def find_squeezes(
    ticker: str,
    start: str,
    end: str,
    width_percentile: float = 15,
    forward_days: int = 20,
) -> dict:
    loaded = _planned_frame(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    args = {
        "ticker": name,
        "start": start,
        "end": end,
        "width_percentile": width_percentile,
        "forward_days": forward_days,
    }
    result = analytics.find_squeezes(
        frame, start, end, width_percentile=width_percentile, forward_days=forward_days
    )
    return _planned_output("find_squeezes", args, result, meta)


@_tool
def find_divergences(
    ticker: str,
    start: str,
    end: str,
    side: str,
    pivot_window: int = 5,
    min_rsi_gap: float = 3,
    forward_days: int = 20,
) -> dict:
    loaded = _planned_frame(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    args = {
        "ticker": name,
        "start": start,
        "end": end,
        "side": side,
        "pivot_window": pivot_window,
        "min_rsi_gap": min_rsi_gap,
        "forward_days": forward_days,
    }
    result = analytics.find_divergences(
        frame,
        start,
        end,
        side,
        pivot_window=pivot_window,
        min_rsi_gap=min_rsi_gap,
        forward_days=forward_days,
    )
    return _planned_output("find_divergences", args, result, meta)


@_tool
def indicator_agreement(
    ticker: str,
    start: str,
    end: str,
    indicators: list[str] | None = None,
    rsi_mode: str = "TREND",
    forward_days: list[int] | None = None,
) -> dict:
    loaded = _planned_frame(ticker, start, end)
    if isinstance(loaded, dict):
        return loaded
    name, frame, meta = loaded
    chosen = [
        i for i in analytics.AGREEMENT_INDICATORS if i in (indicators or ["RSI", "MACD", "BB"])
    ]
    horizons = sorted(set(forward_days or [10, 20]))
    args = {
        "ticker": name,
        "start": start,
        "end": end,
        "indicators": chosen,
        "rsi_mode": rsi_mode,
        "forward_days": horizons,
    }
    result = analytics.indicator_agreement(frame, start, end, chosen, rsi_mode, horizons)
    return _planned_output("indicator_agreement", args, result, meta)


def unwrap_tool_result(result) -> dict:
    """Turn an MCP ``CallToolResult`` back into the tool's own dictionary.

    When MCP itself rejects the call (arguments that do not fit the tool's signature),
    the result carries an error text instead of JSON. That becomes an ``INVALID_ARGUMENT``
    error object, so a bad call from the model is reported back rather than crashing.
    """
    texts = [
        t for t in (getattr(b, "text", None) for b in getattr(result, "content", None) or []) if t
    ]
    if getattr(result, "is_error", False):
        detail = texts[0].strip().splitlines()[0][:200] if texts else "the call was rejected"
        return _error("INVALID_ARGUMENT", f"The tool rejected the call: {detail}")
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        if set(structured) == {"result"} and isinstance(structured["result"], dict):
            return structured["result"]
        return structured
    for text in texts:
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            return _error("INVALID_ARGUMENT", "The tool returned a reply that is not JSON.")
        if isinstance(value, dict):
            return value
    return _error("EMPTY_RESULT", "The tool returned no content.")


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()

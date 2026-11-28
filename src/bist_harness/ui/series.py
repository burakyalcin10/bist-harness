"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Display-only time series for the local UI's price charts (``GET /api/series``).

The builder reads the adjusted closes of the active snapshot through the same loader the
tools use (``mcp_server.server.load_history``) and computes bands, averages and RSI with the
same feature code (``tools.indicators``, ``tools.events``); it never reimplements indicator
math. The period, ticker and event settings come from the stored analysis itself (the
arguments of its own tool calls), never from the request. Reversal markers use the tool's own
event mask and are shown only when their count equals the count the tool recorded; disclosure
markers come from the recorded fundamental output. Nothing here enters the answer: chart
numbers are display data, and the series never runs past the analysis's end or ``today``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from bist_harness.data import peers
from bist_harness.errors import DataUnavailableError
from bist_harness.harness import session
from bist_harness.mcp_server import server as tools_server
from bist_harness.tools import events
from bist_harness.tools.indicators import add_all_indicators
from bist_harness.ui.charts import _EVENT_TYPE_TR
from bist_harness.ui.labels import long_date

MAX_POINTS = 600
BENCHMARK = "XU100"
PROVENANCE = "Data: price snapshot {snapshot_id}"

_SCENARIO_TOOLS: dict[str, tuple[str, ...]] = {
    "TECHNICAL_REVERSAL": ("detect_reversal_events", "calculate_indicators", "get_stock_history"),
    "SECTOR_LAGGARD": ("rank_sector_relative_strength",),
    "CALENDAR_PATTERN": ("test_weekday_pattern",),
    "FUNDAMENTAL_REACTION": ("calculate_fundamental_change", "get_fundamental_metrics"),
    "BACKTEST": ("run_backtest",),
    "PRICE_SUMMARY": ("get_stock_history", "calculate_indicators"),
}


def _history(symbol: str) -> pd.DataFrame:
    """Adjusted daily bars, loaded the way the tools load them (patched in tests)."""
    return tools_server.load_history(symbol)


def _snapshot_id() -> str:
    return tools_server.current_snapshot_id()


# --- what the stored analysis says -----------------------------------------------------------
def _call(analysis: session.Analysis, tools: tuple[str, ...]) -> session.ToolCallRecord | None:
    """The first allowed, error-free call of the first tool in ``tools`` that has one."""
    for tool in tools:
        for call in analysis.tool_calls:
            out = call.output
            if call.tool == tool and call.allowed and isinstance(out, dict) and "error" not in out:
                return call
    return None


def _iso(value: Any) -> str | None:
    if isinstance(value, str) and len(value) >= 10:
        try:
            return str(pd.Timestamp(value[:10]).date())
        except ValueError:
            return None
    return None


def _period(analysis: session.Analysis, call: session.ToolCallRecord | None, today: str):
    """(ticker, start, end) as the tools used them; ``end`` never passes ``today``."""
    intent = analysis.intent or {}
    args = call.arguments if call else {}
    ticker = args.get("ticker") or intent.get("ticker")
    start = _iso(args.get("start")) or _iso(intent.get("start"))
    end = _iso(args.get("end")) or _iso(args.get("as_of")) or _iso(intent.get("end"))
    end = _iso(intent.get("as_of")) if end is None else end
    end = today if end is None else min(end, today)
    return (str(ticker).upper() if ticker else None), start, end


def _window(frame: pd.DataFrame, start: str | None, end: str) -> pd.DataFrame:
    """The bars inside the period: the first and last row are the effective trading days."""
    part = frame.loc[: pd.Timestamp(end)]
    return part if start is None else part.loc[pd.Timestamp(start) :]


# --- shaping -----------------------------------------------------------------------------------
def _round(values: pd.Series, digits: int = 2) -> list[float | None]:
    return [None if pd.isna(v) else round(float(v), digits) for v in values]


def _keep_indices(n: int, forced: set[int]) -> list[int]:
    """At most MAX_POINTS indices, evenly spread, keeping first, last and the forced ones."""
    if n <= MAX_POINTS:
        return list(range(n))
    room = max(MAX_POINTS - len(forced) - 2, 2)
    step = (n - 1) / (room + 1)
    kept = {0, n - 1, *forced, *(round(i * step) for i in range(room + 2))}
    return sorted(i for i in kept if 0 <= i < n)


def _shape(
    analysis: session.Analysis,
    *,
    variant: str,
    title: str,
    ticker: str | None,
    index: pd.Index,
    lines: list[tuple[str, str, str, pd.Series]],
    markers: list[dict],
    rsi: pd.Series | None = None,
    note: str | None = None,
    snapshot_id: str,
) -> dict:
    """The JSON of one series chart: ISO dates, lines, markers, caption and provenance."""
    dates = [str(ts.date()) for ts in index]
    where = {d: i for i, d in enumerate(dates)}
    forced = {where[m["date"]] for m in markers if m["date"] in where}
    keep = _keep_indices(len(dates), forced)
    first, last = dates[0], dates[-1]
    language = (analysis.intent or {}).get("language")
    payload = {
        "kind": "price_series",
        "variant": variant,
        "title": title,
        "caption": f"{long_date(first)} to {long_date(last)}",
        "provenance": PROVENANCE.format(snapshot_id=snapshot_id),
        "language": "tr" if language == "tr" else "en",
        "ticker": ticker,
        "first_date": first,
        "last_date": last,
        "points": len(dates),
        "shown_points": len(keep),
        "dates": [dates[i] for i in keep],
        "lines": [],
        "markers": markers,
        "rsi": None if rsi is None else [_round(rsi)[i] for i in keep],
        "note": note,
    }
    for key, label, style, values in lines:
        rounded = _round(values)
        payload["lines"].append(
            {"key": key, "label": label, "style": style, "values": [rounded[i] for i in keep]}
        )
    return payload


def _marker(index: pd.Index, close: pd.Series, day: pd.Timestamp, label: str, kind: str) -> dict:
    return {
        "date": str(day.date()),
        "label": label,
        "kind": kind,
        "value": round(float(close.loc[day]), 2),
    }


# --- scenarios ---------------------------------------------------------------------------------
def _reversal(call, frame_full, window):
    args = call.arguments if call and call.tool == "detect_reversal_events" else {}
    frame = add_all_indicators(frame_full)
    view = frame.loc[window.index]
    lines = [
        ("close", "Close", "price", view["Close"]),
        ("bb_upper", "Upper band", "band", view["BB_Upper"]),
        ("bb_middle", "Middle band (20-day average)", "mid", view["BB_Middle"]),
        ("bb_lower", "Lower band", "band", view["BB_Lower"]),
    ]
    markers: list[dict] = []
    note = None
    event_type = args.get("event_type")
    if event_type in events.EVENT_TYPES:
        direction = events.effective_direction(event_type, args.get("direction") or "BULLISH")
        mask = events.counted_mask(frame, event_type, direction)
        in_period = mask & (frame.index >= window.index[0]) & (frame.index <= window.index[-1])
        days = frame.index[in_period]
        out = call.output
        recorded = int(out.get("event_count", 0)) + int(out.get("pending_events", 0))
        if len(days) == recorded:
            label = _EVENT_TYPE_TR.get(event_type, event_type)
            markers = [_marker(window.index, view["Close"], d, label, "event") for d in days]
        else:
            note = "Event markers are left out: they do not match the recorded event count."
    return "bollinger", "Close with Bollinger bands", lines, markers, view["RSI"], note


def _indexed(series: pd.Series) -> pd.Series:
    return series / series.iloc[0] * 100


def _sector_chart(call, ticker, end):
    horizon = int(call.arguments.get("horizon_days") or 0) if call else 0
    sector = call.arguments.get("sector") if call else None
    try:
        group = peers.resolve_sector(sector) if sector else peers.peer_group_of(ticker or "")
    except KeyError:
        return None
    if horizon < 1:
        return None
    closes: dict[str, pd.Series] = {}
    for symbol in (*group.members, BENCHMARK):
        try:
            cut = _history(symbol)["Close"].loc[: pd.Timestamp(end)]
        except (DataUnavailableError, ValueError):
            continue
        if len(cut) > horizon:
            closes[symbol] = cut.iloc[-(horizon + 1) :]
    bench = closes.get(BENCHMARK)
    if bench is None:
        return None
    index = bench.index
    own = closes.get(ticker) if ticker else None
    others = [s.reindex(index) for k, s in closes.items() if k not in (BENCHMARK, ticker)]
    if not others:
        return None
    median = pd.concat([_indexed(s.ffill().bfill()) for s in others], axis=1).median(axis=1)
    lines = []
    if own is not None:
        lines.append(("stock", ticker, "price", _indexed(own.reindex(index).ffill().bfill())))
    lines.append(("sector", f"Sector median ({group.name})", "mid", median))
    lines.append(("index", BENCHMARK, "ref", _indexed(bench)))
    return index, lines


def _fundamental_markers(call, window: pd.DataFrame, close: pd.Series) -> list[dict]:
    """Disclosure markers from the recorded output: ``known_from`` of each quarter."""
    out = call.output if call else {}
    days: dict[str, str] = {}
    for quarter in out.get("quarters") or []:
        if isinstance(quarter, dict) and _iso(quarter.get("known_from")):
            days[_iso(quarter["known_from"])] = f"{quarter.get('period', 'Report')} disclosed"
    if _iso(out.get("known_from")) and _iso(out["known_from"]) not in days:
        days[_iso(out["known_from"])] = f"{out.get('period', 'Report')} disclosed"
    markers = []
    for iso, label in sorted(days.items()):
        pos = window.index.searchsorted(pd.Timestamp(iso))
        if pos < len(window.index) and window.index[pos] <= pd.Timestamp(iso) + pd.Timedelta(
            days=7
        ):
            markers.append(_marker(window.index, close, window.index[pos], label, "disclosure"))
    return markers


# --- public entry point ------------------------------------------------------------------------
def build_series(analysis: session.Analysis, *, today: str) -> dict | None:
    """The series chart of one stored analysis, or ``None`` when its scenario has none.

    ``today`` is the UI's reference date; an analysis made with an earlier date keeps it.
    """
    intent = analysis.intent or {}
    scenario = intent.get("scenario")
    tools = _SCENARIO_TOOLS.get(scenario or "")
    if tools is None:
        return None
    cap = min(today, analysis.today) if analysis.today else today
    call = _call(analysis, tools)
    ticker, start, end = _period(analysis, call, cap)
    current = _snapshot_id()
    used = analysis.snapshot_id or current
    # the analysis's own snapshot; both when the chart is drawn from a newer one
    snapshot_id = used if used == current else f"{used} (analysis; chart drawn from {current})"
    try:
        return _build(analysis, scenario, call, ticker, start, end, snapshot_id)
    except (DataUnavailableError, ValueError, KeyError):
        return None


def _build(analysis, scenario, call, ticker, start, end, snapshot_id) -> dict | None:
    if scenario == "SECTOR_LAGGARD":
        built = _sector_chart(call, ticker, end)
        if built is None:
            return None
        index, lines = built
        return _shape(
            analysis,
            variant="sector_index",
            title="Stock vs sector median vs XU100 (indexed to 100)",
            ticker=ticker,
            index=index,
            lines=lines,
            markers=[],
            snapshot_id=snapshot_id,
        )
    name = ticker
    note = None
    if scenario == "BACKTEST":
        out = call.output if call else {}
        start = _iso(out.get("effective_start")) or start
        universe = (call.arguments.get("universe") if call else None) or []
        name = name or (universe[0] if len(universe) == 1 else BENCHMARK)
        note = (
            "The recorded backtest output holds no equity curve, so the close line is shown."
            if name != BENCHMARK
            else "The recorded backtest output holds no equity curve; the index close is shown."
        )
    if name is None:
        return None
    if scenario == "FUNDAMENTAL_REACTION" and start is None:
        start = str((pd.Timestamp(end) - pd.Timedelta(days=400)).date())
    full = _history(name).loc[: pd.Timestamp(end)]
    window = _window(full, start, end)
    if window.empty:
        return None
    close = window["Close"]
    if scenario == "TECHNICAL_REVERSAL":
        variant, title, lines, markers, rsi, note = _reversal(call, full, window)
    else:
        frame = add_all_indicators(full).loc[window.index]
        lines = [("close", "Close", "price", close)]
        markers, rsi = [], None
        variant, title = "close", "Close"
        if scenario == "PRICE_SUMMARY":
            variant, title = "sma", "Close with 20 and 50-day averages"
            lines += [
                ("sma_20", "SMA 20", "mid", frame["SMA_20"]),
                ("sma_50", "SMA 50", "ref", frame["SMA_50"]),
            ]
        elif scenario == "FUNDAMENTAL_REACTION":
            variant, title = "disclosures", "Close with disclosure dates"
            markers = _fundamental_markers(call, window, close)
        elif scenario == "CALENDAR_PATTERN":
            title = "Close over the period"
        elif scenario == "BACKTEST":
            title = "Close over the backtest period"
    return _shape(
        analysis,
        variant=variant,
        title=title,
        ticker=name,
        index=window.index,
        lines=lines,
        markers=markers,
        rsi=rsi,
        note=note,
        snapshot_id=snapshot_id,
    )

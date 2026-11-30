"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Chart data for the local UI: each tool output is reduced to a fixed ``kind`` and flat fields
that ``charts.js`` draws as is (design spec section 5, with the section 10.6 number format and
the 10.11 chart contracts). Pure functions: no I/O, no tool calls.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from bist_harness.ui.labels import GATE_TR, NO_DATA, number_text, quality_text, tool_text_tr

KINDS: tuple[str, ...] = (
    "sector_bars",
    "weekday_bars",
    "reversal_split",
    "levels",
    "quarter_reaction",
    "stat_tiles",
    "backtest_bars",
    "return_pair",
    "rsi_gauge",
    "macro_tiles",
    "speech_topics",
    "news_topics",
    "quality",
    "table",
)

# Scenario -> chart kinds in priority order (spec section 5, "main chart choice").
MAIN_PREFERENCE: dict[str, tuple[str, ...]] = {
    "SECTOR_LAGGARD": ("sector_bars",),
    "CALENDAR_PATTERN": ("weekday_bars",),
    "TECHNICAL_REVERSAL": ("reversal_split", "levels"),
    "FUNDAMENTAL_REACTION": ("quarter_reaction",),
    "BACKTEST": ("backtest_bars",),
    "PRICE_SUMMARY": ("return_pair",),
    "MACRO_CONTEXT": ("macro_tiles",),
    "NEWS_CONTEXT": ("speech_topics", "news_topics"),
}

TABLE_SKIP_KEYS = frozenset(
    {"snapshot_id", "adjustments_id", "layers_id", "data_source", "result_id"}
)
TABLE_MAX_ROWS = 24
TABLE_MAX_TEXT = 80

_WEEKDAY_TR = {
    "Mon": "Mon",
    "Tue": "Tue",
    "Wed": "Wed",
    "Thu": "Thu",
    "Fri": "Fri",
    "Sat": "Sat",
    "Sun": "Sun",
}
_WEEKDAY_ORDER = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_RSI_STATE_TR = {
    "Local High": "at a confirmed local high (turning point)",
    "Local Low": "at a confirmed local low (turning point)",
    "Overbought": "in the overbought zone",
    "Oversold": "in the oversold zone",
    "Neutral": "no turning point (Neutral)",
}
_MACD_STATE_TR = {"Bullish": "bullish", "Bearish": "bearish", "Neutral": "neutral"}
_SMA_STATE_TR = {"Above": "above", "Below": "below", "At": "at"}
_TREND_TR = {
    "Improving": "Improving",
    "Deteriorating": "Deteriorating",
    "Mixed": "Mixed",
    "Stable": "Stable",
}
_STANCE_TR = {"hawkish": "Hawkish", "dovish": "Dovish", "neutral": "Neutral"}
_VERIFICATION_TR = {
    "verified": "Verified",
    "contradicted": "Contradicted",
    "unverifiable": "Unverifiable",
}
_TOPIC_TR = {
    "balance_sheet": "Balance sheet",
    "financial_stability": "Financial stability",
    "employment": "Employment",
    "growth": "Growth",
    "inflation": "Inflation",
    "interest_rates": "Interest rates",
}
# KAP disclosure topics (data/kap.py TOPICS, the news tool's topic list)
_NEWS_TOPIC_TR = {
    "regulation_legal": "Lawsuits, fines and regulatory",
    "management": "Management and general assembly",
    "credit_rating": "Credit rating",
    "structured_products": "Warrants and structured products",
    "share_transactions": "Share transactions",
    "buyback": "Share buyback",
    "dividend": "Dividend",
    "merger_acquisition": "Mergers and acquisitions",
    "capital_increase": "Capital increase",
    "financing": "Borrowing and financing",
    "contract": "Contracts and tenders",
    "investment": "Investment",
    "earnings": "Financial report",
    "other": "Other",
}
_EVENT_TYPE_TR = {
    "BOLLINGER_LOWER_TOUCH": "Bollinger lower band touch",
    "BOLLINGER_MIDDLE_TEST": "Bollinger middle band test",
    "BOLLINGER_UPPER_TOUCH": "Bollinger upper band touch",
    "RSI_LOCAL_TROUGH": "RSI local trough",
    "RSI_LOCAL_PEAK": "RSI local peak",
    "SUPERTREND_FLIP": "Supertrend flip",
    "KAMA_TURN": "KAMA turn",
    "ICHIMOKU_BREAKOUT": "Ichimoku breakout",
    "SUPPORT_RESISTANCE_TOUCH": "Support/resistance touch",
}
_URL_RE = re.compile(r"https?://\S+|www\.\S+")


# The analysis language ("en" or "tr") of the chart being built; it sets only the number format
# (chart numbers follow the question's language, the chrome text is English).
_LANGUAGE: ContextVar[str] = ContextVar("chart_language", default="en")


def number_tr(value: float | None, digits: int = 2, **kw: Any) -> str:
    """A number in the analysis language of the chart being built."""
    return number_text(value, digits, language=_LANGUAGE.get(), **kw)


def _pct(value: float | None, *, signed: bool = False) -> str:
    return number_tr(value, 2, percent=True, signed=signed)


def _num(out: dict, key: str) -> float | None:
    value = out.get(key)
    return value if isinstance(value, int | float) and not isinstance(value, bool) else None


def _tool_warnings(out: dict) -> list[str]:
    """Tool warnings as the page words them where the text is known, else marked as the tool's."""
    return [tool_text_tr(w) for w in (out.get("warnings") or []) if w]


def _base(kind: str, title: str, caption: str, **fields: Any) -> dict:
    return {
        "kind": kind,
        "title": title,
        "caption": caption,
        "language": _LANGUAGE.get(),
        **fields,
    }


# --- one builder per tool -------------------------------------------------------------


def _sector_bars(out: dict, subject: str | None) -> dict | None:
    members = out.get("members")
    if not isinstance(members, list):
        return None
    rows = [
        {
            "ticker": m.get("ticker"),
            "return_pct": m.get("return_pct"),
            "lag_score_pct": m.get("lag_score_pct"),
            "subject": subject is not None and m.get("ticker") == subject,
        }
        for m in members
        if isinstance(m, dict)
    ]
    rows.sort(key=lambda r: (r["return_pct"] is None, -(r["return_pct"] or 0.0)))
    horizon = out.get("horizon_days")
    end = out.get("effective_date") or out.get("as_of") or NO_DATA
    sector = out.get("sector")
    return _base(
        "sector_bars",
        (f"Last {horizon} trading days, ending {end}" if horizon is not None else f"Ending {end}"),
        f"Period return of the members of the {sector} group; median and index reference lines.",
        members=rows,
        median_pct=out.get("sector_median_return_pct"),
        benchmark_pct=out.get("benchmark_return_pct"),
        benchmark=out.get("benchmark") or "XU100",
        sector=sector,
        horizon_days=horizon,
        as_of=out.get("as_of"),
        warnings=_tool_warnings(out),
    )


def _sector_overview_bars(out: dict, _subject: str | None) -> dict | None:
    """Every ranked sector's mean return as one bar of the sector-bars chart (30 Nov design,
    Part B): the index is the reference line; there is no single-sector median."""
    sectors = out.get("sectors")
    if not isinstance(sectors, list):
        return None
    rows = [
        {
            "ticker": s.get("sector"),
            "return_pct": s.get("mean_return_pct"),
            "lag_score_pct": None,
            "subject": False,
        }
        for s in sectors
        if isinstance(s, dict)
    ]
    horizon = out.get("horizon_days")
    end = out.get("effective_date") or out.get("as_of") or NO_DATA
    benchmark = out.get("benchmark") or "XU100"
    return _base(
        "sector_bars",
        (f"Last {horizon} trading days, ending {end}" if horizon is not None else f"Ending {end}"),
        f"Equal-weight mean return of each sector's members; {benchmark} reference line.",
        members=rows,
        median_pct=None,
        benchmark_pct=out.get("benchmark_return_pct"),
        benchmark=benchmark,
        sector=None,
        horizon_days=horizon,
        as_of=out.get("as_of"),
        warnings=_tool_warnings(out),
    )


def _weekday_bars(out: dict, subject: str | None) -> dict | None:
    weekdays = out.get("weekdays")
    if not isinstance(weekdays, list):
        return None
    ordered = sorted(
        (w for w in weekdays if isinstance(w, dict)),
        key=lambda w: (
            _WEEKDAY_ORDER.index(w["weekday"]) if w.get("weekday") in _WEEKDAY_ORDER else 9
        ),
    )
    days = [
        {
            "name_tr": _WEEKDAY_TR.get(w.get("weekday"), w.get("weekday")),
            "average_pct": w.get("average_return_pct"),
            "observations": w.get("observations"),
        }
        for w in ordered
    ]

    def tr(day: str | None) -> str | None:
        return _WEEKDAY_TR.get(day, day) if day else None

    return _base(
        "weekday_bars",
        "Average daily return by weekday",
        f"{out.get('ticker') or subject or ''} from {out.get('start')} to {out.get('end')}; "
        "the gold line is the trading cost.".strip(),
        days=days,
        cost_pct=out.get("transaction_cost_pct"),
        best_tr=tr(out.get("best_day")),
        worst_tr=tr(out.get("worst_day")),
        p_value=out.get("p_value"),
        p_bonferroni=out.get("p_value_bonferroni"),
    )


def _sample_warning(text: str | None) -> str | None:
    if not text:
        return None
    return tool_text_tr(text)


def _reversal_split(out: dict, _subject: str | None) -> dict | None:
    if "event_count" not in out:
        return None
    events = out.get("event_count") or 0
    successful = out.get("successful_events") or 0
    pending = out.get("pending_events") or 0
    return _base(
        "reversal_split",
        f"{_EVENT_TYPE_TR.get(out.get('event_type'), out.get('event_type'))} events",
        f"{successful} of {events} events reversed within {out.get('forward_days')} trading days.",
        event_type=out.get("event_type"),
        events=events,
        successful=successful,
        pending=pending,
        failed=events - successful - pending,
        success_pct=out.get("success_rate_pct"),
        threshold_pct=50.0,
        average_pct=out.get("average_forward_return_pct"),
        median_pct=out.get("median_forward_return_pct"),
        forward_days=out.get("forward_days"),
        direction=out.get("direction"),
        warning=_sample_warning(out.get("sample_warning")),
    )


def _levels(out: dict, _subject: str | None) -> dict | None:
    levels = out.get("levels")
    if not isinstance(levels, list):
        return None
    rows = [
        {
            "price": lv.get("level"),
            "kind_tr": "support" if lv.get("kind") == "support" else "resistance",
            "strength": lv.get("strength"),
            "touches": lv.get("touches"),
            "nearest": lv.get("level")
            in (out.get("nearest_support"), out.get("nearest_resistance")),
        }
        for lv in levels
        if isinstance(lv, dict)
    ]
    # The nearest levels the sentences cite are not always among the strongest ones; a row
    # is added for each so the chart draws and marks the same numbers.
    for key, kind in (("nearest_support", "support"), ("nearest_resistance", "resistance")):
        price = out.get(key)
        if isinstance(price, (int, float)) and not any(r["price"] == price for r in rows):
            rows.append(
                {
                    "price": price,
                    "kind_tr": kind,
                    "strength": None,
                    "touches": None,
                    "nearest": True,
                }
            )
    return _base(
        "levels",
        "Support and resistance levels",
        f"Last close {number_tr(out.get('last_close'))}; the thicker line is the stronger "
        "level, and the nearest support and resistance are marked.",
        levels=rows,
        last_close=out.get("last_close"),
        nearest_support=out.get("nearest_support"),
        nearest_resistance=out.get("nearest_resistance"),
    )


def _quarter_reaction(out: dict, subject: str | None) -> dict | None:
    quarters = out.get("quarters")
    if not isinstance(quarters, list):
        return None
    rows = [
        {
            "period": q.get("period"),
            "reaction_5d_pct": q.get("reaction_5d_pct"),
            "reaction_1d_pct": q.get("reaction_1d_pct"),
            "net_profit_yoy_pct": q.get("net_profit_q_yoy_pct"),
        }
        for q in reversed([q for q in quarters if isinstance(q, dict)])
    ]
    trend = out.get("fundamental_trend")
    return _base(
        "quarter_reaction",
        "Five-day reaction after earnings",
        f"{out.get('ticker') or subject or ''} by quarter, oldest to newest.".strip(),
        quarters=rows,
        trend_tr=_TREND_TR.get(trend, trend) if trend else None,
    )


def _tile(label: str, value: float | None, **kw: Any) -> dict:
    return {"label": label, "value_text": number_tr(value, **kw)}


def _fundamental_tiles(out: dict, subject: str | None) -> dict | None:
    tiles = [
        _tile("Net profit (million)", _num(out, "net_profit_mn"), digits=1),
        _tile("Revenue (million)", _num(out, "revenue_mn"), digits=1),
        _tile(
            "Net profit, year on year", _num(out, "net_profit_yoy_pct"), percent=True, signed=True
        ),
        _tile("EBITDA margin", _num(out, "ebitda_margin_pct"), percent=True),
        _tile("Net margin", _num(out, "net_margin_pct"), percent=True),
        _tile("Return on equity", _num(out, "roe_pct"), percent=True),
    ]
    return _base(
        "stat_tiles",
        f"Fundamental metrics, {out.get('period') or NO_DATA}",
        f"{out.get('ticker') or subject or ''}, last reported period.".strip(),
        tiles=tiles[:6],
    )


def _backtest_bars(out: dict, subject: str | None) -> dict | None:
    if "cumulative_return_pct" not in out and "trades" not in out:
        return None
    candidates = (
        (
            f"Strategy {str(out.get('strategy') or '').split('_')[0]}".strip(),
            "cumulative_return_pct",
            "strategy",
        ),
        ("Buy-and-hold", "benchmark_buy_and_hold_return_pct", "benchmark"),
        ("XU100", "benchmark_xu100_return_pct", "benchmark"),
        ("Sector", "benchmark_sector_peers_return_pct", "benchmark"),
    )
    bars = [
        {"name": name, "pct": out[key], "role": role}
        for name, key, role in candidates
        if _num(out, key) is not None
    ]
    stats = [
        {"label": "Trades", "value_text": number_tr(_num(out, "trades"), 0)},
        {
            "label": "Win rate",
            "value_text": number_tr(_num(out, "win_rate_pct"), percent=True),
        },
        {"label": "Sharpe", "value_text": number_tr(_num(out, "sharpe"))},
        {
            "label": "Maximum drawdown",
            "value_text": number_tr(_num(out, "max_drawdown_pct"), percent=True),
        },
    ]
    return _base(
        "backtest_bars",
        "Strategy and benchmark returns",
        f"Cumulative return from {out.get('start')} to {out.get('end')}, trading costs included.",
        bars=bars,
        stats=stats,
        start=out.get("start"),
        end=out.get("end"),
    )


def _return_pair(out: dict, subject: str | None) -> dict | None:
    if "period_return_pct" not in out:
        return None
    is_index = "index" in out
    name = out.get("index") if is_index else out.get("ticker")
    return _base(
        "return_pair",
        "Period return",
        f"From {out.get('start')} to {out.get('end')}.",
        bars=[
            {
                "name": name,
                "pct": out.get("period_return_pct"),
                "role": "benchmark" if is_index else "subject",
            }
        ],
        start=out.get("start"),
        end=out.get("end"),
    )


def merge_return_pair(a: dict, b: dict) -> dict:
    """Merge two ``return_pair`` charts into one: the subject bar first, then the benchmark."""
    bars = [*a.get("bars", []), *b.get("bars", [])]
    bars.sort(key=lambda bar: bar.get("role") != "subject")
    return {**a, "bars": bars}


def _indicator_tiles(out: dict, subject: str | None) -> dict | None:
    tiles: list[dict] = []
    for label, key, digits in (
        ("RSI", "rsi", 1),
        ("MACD", "macd", 2),
        ("SMA 20", "sma_20", 2),
        ("Close", "close", 2),
        ("ATR percent", "atr_pct", 2),
        ("Volume ratio", "volume_ratio", 2),
    ):
        value = _num(out, key)
        if value is not None:
            tiles.append(_tile(label, value, digits=digits))
    states = (
        ("MACD state", out.get("macd_state"), _MACD_STATE_TR),
        ("RSI state", out.get("rsi_state"), _RSI_STATE_TR),
    )
    for label, raw, mapping in states:
        if raw:
            tiles.append({"label": label, "value_text": mapping.get(raw, raw)})
    if not tiles:
        return None
    return _base(
        "stat_tiles",
        f"Technical indicators, {out.get('as_of') or NO_DATA}",
        f"{out.get('ticker') or subject or ''}, the requested indicators.".strip(),
        tiles=tiles[:6],
    )


def _rsi_gauge(out: dict, subject: str | None) -> dict | None:
    rsi = _num(out, "rsi")
    if rsi is None:
        return _indicator_tiles(out, subject)
    notes: list[str] = []
    macd_state = out.get("macd_state")
    if macd_state:
        notes.append(f"MACD {_MACD_STATE_TR.get(macd_state, macd_state)}")
    vs_sma = out.get("close_vs_sma_20")
    if vs_sma:
        notes.append(f"Close {_SMA_STATE_TR.get(vs_sma, vs_sma)} the 20-day average")
    state = out.get("rsi_state")
    return _base(
        "rsi_gauge",
        f"RSI {number_tr(rsi, 1)}, {out.get('as_of') or NO_DATA}",
        f"{out.get('ticker') or subject or ''}, the 30 and 70 lines are the reference.".strip(),
        rsi=rsi,
        low=30,
        high=70,
        state_tr=_RSI_STATE_TR.get(state, state) if state else None,
        notes=notes,
    )


def _macro_tiles(out: dict, subject: str | None) -> dict | None:
    def fx(label: str, prefix: str) -> dict:
        return {
            "label": label,
            "value_text": _pct(_num(out, f"{prefix}_change_pct"), signed=True),
            "detail": f"{number_tr(_num(out, f'{prefix}_start'), 4)} at the start, "
            f"{number_tr(_num(out, f'{prefix}_end'), 4)} at the end",
        }

    start, end = _num(out, "policy_rate_start"), _num(out, "policy_rate_end")
    change = _num(out, "policy_rate_change_pp")
    if start is None and end is None and change is None:
        policy = {"label": "Policy rate", "value_text": number_tr(None), "detail": ""}
    else:
        detail = f"Start {_pct(start)}"
        if change is not None:
            detail += f"; {number_tr(change, signed=True)} points"
        policy = {"label": "Policy rate", "value_text": _pct(end), "detail": detail}
    tiles = [
        fx("USD/TRY change", "usdtry"),
        fx("EUR/TRY change", "eurtry"),
        policy,
        {
            "label": "CPI, annual",
            "value_text": _pct(_num(out, "cpi_annual_pct")),
            "detail": out.get("cpi_period") or NO_DATA,
        },
    ]
    return _base(
        "macro_tiles",
        "Macro context",
        "Start and end of the period; missing values read 'no data'.",
        tiles=tiles,
    )


def _scrub_urls(text: str) -> str:
    return _URL_RE.sub("", text).strip()


def _speech_topics(out: dict, subject: str | None) -> dict | None:
    topics = out.get("topics")
    if not isinstance(topics, list):
        return None
    rows = [
        {"name_tr": _TOPIC_TR.get(t.get("topic"), t.get("topic")), "mentions": t.get("mentions")}
        for t in topics
        if isinstance(t, dict)
    ]
    claims = [
        {
            "text": _scrub_urls(str(c.get("sentence") or "")),
            "status_tr": _VERIFICATION_TR.get(c.get("verification"), c.get("verification")),
        }
        for c in (out.get("claims") or [])
        if isinstance(c, dict)
    ][:6]
    stance = out.get("stance")
    return _base(
        "speech_topics",
        _scrub_urls(str(out.get("title") or "Speech")),
        "Mentions per topic; claims with their verification status.",
        topics=rows,
        stance_tr=_STANCE_TR.get(stance, stance) if stance else None,
        wer=out.get("asr_wer"),
        low_quality=bool(out.get("asr_low_quality")),
        claims=claims,
        speaker=out.get("speaker"),
        warnings=_tool_warnings(out),
        published=str(out.get("published_at") or "")[:10] or None,
    )


def _news_topics(out: dict, subject: str | None) -> dict | None:
    by_topic = out.get("by_topic")
    if not isinstance(by_topic, dict):
        return None
    topics = [
        {"name": name, "name_tr": _NEWS_TOPIC_TR.get(name, name), "count": count}
        for name, count in by_topic.items()
    ]
    topics.sort(key=lambda t: -(t["count"] or 0))
    total = out.get("total") or 0
    warnings = _tool_warnings(out)
    title = "KAP disclosures" if total else "No KAP disclosures in this period"
    return _base(
        "news_topics",
        title,
        f"{total} disclosures in total, by topic.",
        topics=topics,
        total=total,
        warnings=warnings,
    )


def _finding_text(finding: dict) -> str | None:
    return quality_text(finding.get("code"), finding.get("message"), finding.get("count"))


def _quality(out: dict, subject: str | None) -> dict | None:
    if "status" not in out:
        return None
    status = out.get("status")
    findings = [
        {"severity": f.get("severity"), "message": _finding_text(f)}
        for f in (out.get("findings") or [])
        if isinstance(f, dict)
    ]
    return _base(
        "quality",
        f"Data quality: {GATE_TR.get(status, status)}",
        f"{len(findings)} findings.",
        status=status,
        findings=findings,
    )


_BUILDERS: dict[str, Callable[[dict, str | None], dict | None]] = {
    "rank_sector_relative_strength": _sector_bars,
    "rank_sectors_vs_index": _sector_overview_bars,
    "test_weekday_pattern": _weekday_bars,
    "detect_reversal_events": _reversal_split,
    "find_support_resistance": _levels,
    "calculate_fundamental_change": _quarter_reaction,
    "get_fundamental_metrics": _fundamental_tiles,
    "run_backtest": _backtest_bars,
    "get_stock_history": _return_pair,
    "get_index_history": _return_pair,
    "calculate_indicators": _rsi_gauge,
    "get_macro_context": _macro_tiles,
    "get_speech_features": _speech_topics,
    "get_news_events": _news_topics,
    "check_data_quality": _quality,
}


# --- table fallback -------------------------------------------------------------------


def _flatten(prefix: str, value: Any, rows: list[list[str]]) -> None:
    if len(rows) >= TABLE_MAX_ROWS:
        return
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in TABLE_SKIP_KEYS:
                continue
            _flatten(f"{prefix}.{key}" if prefix else str(key), inner, rows)
        return
    if isinstance(value, list):
        rows.append([prefix, f"{len(value)} items"])
    elif value is None:
        rows.append([prefix, number_tr(None)])
    elif isinstance(value, bool):
        rows.append([prefix, "yes" if value else "no"])
    elif isinstance(value, int | float):
        rows.append([prefix, number_tr(value, 0 if isinstance(value, int) else 2)])
    elif isinstance(value, str):
        if len(value) <= TABLE_MAX_TEXT:
            rows.append([prefix, value])


def _table(tool: str, out: dict) -> dict:
    rows: list[list[str]] = []
    _flatten("", out, rows)
    return _base(
        "table",
        tool,
        "Number and short-text fields of the tool output.",
        rows=rows[:TABLE_MAX_ROWS],
    )


# --- public entry points --------------------------------------------------------------


def chart_for(
    tool: str, output: dict | None, *, subject: str | None = None, language: str = "en"
) -> dict | None:
    """Chart data for one tool output; ``None`` for errors, no output and the evidence bundle.

    ``language`` is the analysis language: it sets the number format of the chart's tiles,
    axes and tables ("en": -12.06%, "tr": %-12,06); all chrome text stays English.
    """
    if not isinstance(output, dict) or "error" in output or tool == "build_evidence_bundle":
        return None
    token = _LANGUAGE.set("tr" if language == "tr" else "en")
    try:
        builder = _BUILDERS.get(tool)
        if builder is None:
            return _table(tool, output)
        return builder(output, subject) or _table(tool, output)
    finally:
        _LANGUAGE.reset(token)


def main_chart(scenario: str | None, cards: list[dict]) -> dict | None:
    """Pick the main chart by scenario preference; else the last non-table card chart."""
    charts = [(c.get("chart") if isinstance(c, dict) else None) for c in cards]
    charts = [ch for ch in charts if isinstance(ch, dict)]
    for kind in MAIN_PREFERENCE.get(scenario or "", ()):
        for chart in charts:
            if chart.get("kind") == kind:
                return chart
    for chart in reversed(charts):
        if chart.get("kind") != "table":
            return chart
    return None

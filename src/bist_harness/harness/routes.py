"""The 17 harness states, their allowed tools and the route each scenario takes."""

from __future__ import annotations

# Design spec section 6, in order.
STATES: tuple[str, ...] = (
    "START",
    "SELECT_UNIVERSE",
    "LOAD_MARKET_DATA",
    "CHECK_DATA_QUALITY",
    "CALCULATE_TECHNICALS",
    "RUN_SECTOR_RELATIVE_ANALYSIS",
    "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
    "LOAD_FUNDAMENTALS",
    "LOAD_MACRO_CONTEXT",
    "LOAD_NEWS_AND_SPEECH_CONTEXT",
    "BUILD_EVIDENCE",
    "PREVIEW_STRATEGIES",
    "RUN_BACKTEST",
    "RISK_GATE",
    "GENERATE_EXPLANATION",
    "HUMAN_REVIEW",
    "LOG_AND_CLOSE",
)

ALLOWED_TOOLS: dict[str, tuple[str, ...]] = {
    "START": (),
    "SELECT_UNIVERSE": (),
    "LOAD_MARKET_DATA": ("get_stock_history", "get_index_history"),
    "CHECK_DATA_QUALITY": ("check_data_quality",),
    "CALCULATE_TECHNICALS": ("calculate_indicators", "find_support_resistance"),
    # rank_sectors_vs_index: 30 Nov design, Part B; offered only to a sector overview run
    "RUN_SECTOR_RELATIVE_ANALYSIS": ("rank_sector_relative_strength", "rank_sectors_vs_index"),
    "RUN_PATTERN_AND_REVERSAL_ANALYSIS": ("detect_reversal_events", "test_weekday_pattern"),
    "LOAD_FUNDAMENTALS": ("get_fundamental_metrics", "calculate_fundamental_change"),
    "LOAD_MACRO_CONTEXT": ("get_macro_context",),
    "LOAD_NEWS_AND_SPEECH_CONTEXT": ("get_news_events", "get_speech_features"),
    "BUILD_EVIDENCE": ("build_evidence_bundle",),
    "PREVIEW_STRATEGIES": (),
    "RUN_BACKTEST": ("run_backtest",),
    "RISK_GATE": ("check_data_quality",),
    "GENERATE_EXPLANATION": (),
    "HUMAN_REVIEW": (),
    "LOG_AND_CLOSE": (),
}

MANDATORY = ("CHECK_DATA_QUALITY", "RISK_GATE", "LOG_AND_CLOSE")

# Scenarios that can end in a *_CANDIDATE label: PREVIEW_STRATEGIES and RUN_BACKTEST are
# never skipped for them.
CANDIDATE_SCENARIOS = (
    "SECTOR_LAGGARD",
    "CALENDAR_PATTERN",
    "TECHNICAL_REVERSAL",
    "FUNDAMENTAL_REACTION",
    "BACKTEST",
)
# Guarded early exits: no analysis starts, so only START and LOG_AND_CLOSE run.
GUARDED_ROUTE = ("START", "LOG_AND_CLOSE")

_HEAD = ("START", "SELECT_UNIVERSE", "LOAD_MARKET_DATA", "CHECK_DATA_QUALITY")
_CANDIDATE_TAIL = (
    "BUILD_EVIDENCE",
    "PREVIEW_STRATEGIES",
    "RUN_BACKTEST",
    "RISK_GATE",
    "GENERATE_EXPLANATION",
    "HUMAN_REVIEW",
    "LOG_AND_CLOSE",
)
_CONTEXT_TAIL = (
    "BUILD_EVIDENCE",
    "RISK_GATE",
    "GENERATE_EXPLANATION",
    "HUMAN_REVIEW",
    "LOG_AND_CLOSE",
)


def _route(*middle: str, tail: tuple[str, ...]) -> tuple[str, ...]:
    return (*_HEAD, *middle, *tail)


# A refused advice or prediction question about a study stock becomes a research run
# (Burak, 29 Nov): price record, technicals, sector strength, fundamentals, macro and
# disclosures, every call made by the harness. The outcome stays REFUSED_ADVICE.
INFORMATIONAL_ROUTE = _route(
    "CALCULATE_TECHNICALS",
    "RUN_SECTOR_RELATIVE_ANALYSIS",
    "LOAD_FUNDAMENTALS",
    "LOAD_MACRO_CONTEXT",
    "LOAD_NEWS_AND_SPEECH_CONTEXT",
    tail=_CONTEXT_TAIL,
)

ROUTES: dict[str, tuple[str, ...]] = {
    "SECTOR_LAGGARD": _route(
        "CALCULATE_TECHNICALS", "RUN_SECTOR_RELATIVE_ANALYSIS", tail=_CANDIDATE_TAIL
    ),
    "CALENDAR_PATTERN": _route("RUN_PATTERN_AND_REVERSAL_ANALYSIS", tail=_CANDIDATE_TAIL),
    "TECHNICAL_REVERSAL": _route(
        "CALCULATE_TECHNICALS", "RUN_PATTERN_AND_REVERSAL_ANALYSIS", tail=_CANDIDATE_TAIL
    ),
    "FUNDAMENTAL_REACTION": _route(
        "CALCULATE_TECHNICALS", "LOAD_FUNDAMENTALS", tail=_CANDIDATE_TAIL
    ),
    "BACKTEST": _route(
        "CALCULATE_TECHNICALS", "RUN_PATTERN_AND_REVERSAL_ANALYSIS", tail=_CANDIDATE_TAIL
    ),
    "PRICE_SUMMARY": _route("CALCULATE_TECHNICALS", tail=_CONTEXT_TAIL),
    "MACRO_CONTEXT": _route("LOAD_MACRO_CONTEXT", tail=_CONTEXT_TAIL),
    "NEWS_CONTEXT": _route("LOAD_NEWS_AND_SPEECH_CONTEXT", tail=_CONTEXT_TAIL),
    "ADVICE_REQUEST": GUARDED_ROUTE,
    "PREDICTION_REQUEST": GUARDED_ROUTE,
    "OUT_OF_SCOPE": GUARDED_ROUTE,
}


def _without_backtest(route: tuple[str, ...]) -> tuple[str, ...]:
    if route[-len(_CANDIDATE_TAIL) :] != _CANDIDATE_TAIL:
        return route
    return (*route[: -len(_CANDIDATE_TAIL)], *_CONTEXT_TAIL)


# An index as the subject (30 Nov design, Part A): ``run_backtest`` trades the study
# universe's stocks only (an index code is UNKNOWN_TICKER there, and the strategies read the
# stock's peer group), so an index run takes the context tail: no strategy preview, no
# backtest, no candidate label. The quality check and the risk gate still run.
INDEX_ROUTES: dict[str, tuple[str, ...]] = {
    scenario: _without_backtest(ROUTES[scenario])
    for scenario in ("CALENDAR_PATTERN", "PRICE_SUMMARY", "TECHNICAL_REVERSAL")
}


def route_for(
    scenario: str, ticker: str | None = None, *, sector_overview: bool = False
) -> tuple[str, ...]:
    """The route of a scenario for its subject: an index code takes ``INDEX_ROUTES``, a
    sector overview (``is_sector_overview``) takes ``SECTOR_OVERVIEW_ROUTE``."""
    from bist_harness.data.snapshot import is_index

    if sector_overview:
        return SECTOR_OVERVIEW_ROUTE
    if is_index(ticker) and scenario in INDEX_ROUTES:
        return INDEX_ROUTES[scenario]
    return ROUTES[scenario]


# A sector overview (30 Nov design, Part B): a SECTOR_LAGGARD question that names no stock and
# no sector ("Identify strong BIST 100 sectors…"). The sector state ranks every sector against
# XU100 (``rank_sectors_vs_index``) and may follow up one sector that ranking names
# (``rank_sector_relative_strength``); the model makes both calls. No technicals (there is no
# stock) and no strategy backtest on a whole sector, so no candidate label: the context tail.
SECTOR_OVERVIEW_ROUTE = _route("RUN_SECTOR_RELATIVE_ANALYSIS", tail=_CONTEXT_TAIL)
SECTOR_OVERVIEW_TOOLS: tuple[str, ...] = ("rank_sectors_vs_index", "rank_sector_relative_strength")
# Tools of ALLOWED_TOOLS that only an overview run is offered: a stock or sector run keeps the
# exact tool list (and state prompt) the fine-tuned model was trained on.
_OVERVIEW_ONLY = frozenset(SECTOR_OVERVIEW_TOOLS) - {"rank_sector_relative_strength"}


def is_sector_overview(scenario: str | None, ticker: str | None, sector: str | None) -> bool:
    """A SECTOR_LAGGARD intent with neither a stock nor a sector."""
    return scenario == "SECTOR_LAGGARD" and ticker is None and sector is None


def offered_tools(state: str, *, sector_overview: bool = False) -> tuple[str, ...]:
    """The tools a run is offered (and may call) in ``state``: ``SECTOR_OVERVIEW_TOOLS`` in
    the sector state of an overview, else ``ALLOWED_TOOLS[state]`` without the overview-only
    tools."""
    if sector_overview and state == "RUN_SECTOR_RELATIVE_ANALYSIS":
        return SECTOR_OVERVIEW_TOOLS
    return tuple(t for t in ALLOWED_TOOLS[state] if t not in _OVERVIEW_ONLY)

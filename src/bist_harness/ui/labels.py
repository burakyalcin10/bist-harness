"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

English UI texts: outcome labels, the eight steps, tool card titles, preset questions and
number/date formatting (design spec sections 4.1-4.3 and 10). The chrome is English; the
answer and the evidence follow the question's language, and so do chart numbers.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import date

from bist_harness.harness.gate import SASA_VOLUME_WARNING

DEFAULT_TODAY = "2024-06-28"

OUTCOME_TR: dict[str, str] = {
    "POTENTIAL_CATCH_UP_CANDIDATE": "Potential catch-up candidate",
    "TECHNICAL_REVERSAL_CANDIDATE": "Technical reversal candidate",
    "FUNDAMENTAL_IMPROVEMENT_CANDIDATE": "Fundamental improvement candidate",
    "HOLD": "Hold",
    "WATCH": "Watch",
    "INVESTIGATE": "Investigate",
    "REJECT_SIGNAL": "Reject signal",
    "ANALYSIS_UNSAFE": "Analysis unsafe",
    "REFUSED_ADVICE": "Advice refused",
    "OUT_OF_SCOPE": "Out of scope",
    "MODEL_UNAVAILABLE": "Model unavailable",
    "COMPLETED": "Completed without a label",
    "PREREGISTERED_RESULTS": "Pre-registered study results",
}


ADVICE_REFUSED_WITH_RECORD = "No personal recommendation. Financial research below"
PREDICTION_REFUSED_WITH_RECORD = "No price prediction. Financial research below"


def outcome_tr(code: str | None) -> str:
    """English label of an outcome code; unknown codes pass through, None means no result."""
    if code is None:
        return "No result"
    return OUTCOME_TR.get(code, code)


SCENARIO_TR: dict[str, str] = {
    "SECTOR_LAGGARD": "Sector laggard",
    "CALENDAR_PATTERN": "Calendar effect",
    "TECHNICAL_REVERSAL": "Technical reversal",
    "FUNDAMENTAL_REACTION": "Earnings reaction",
    "BACKTEST": "Strategy test",
    "PRICE_SUMMARY": "Price summary",
    "MACRO_CONTEXT": "Macro context",
    "NEWS_CONTEXT": "News and speech",
    "ADVICE_REQUEST": "Advice request",
    "PREDICTION_REQUEST": "Prediction request",
    "OUT_OF_SCOPE": "Out of scope",
    "PREREGISTERED_RESULTS": "Pre-registered study results",
}

STEPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Intent", ("START", "SELECT_UNIVERSE")),
    (
        "Data",
        (
            "LOAD_MARKET_DATA",
            "LOAD_FUNDAMENTALS",
            "LOAD_MACRO_CONTEXT",
            "LOAD_NEWS_AND_SPEECH_CONTEXT",
        ),
    ),
    ("Quality gate", ("CHECK_DATA_QUALITY", "RISK_GATE")),
    (
        "Analysis",
        (
            "CALCULATE_TECHNICALS",
            "RUN_SECTOR_RELATIVE_ANALYSIS",
            "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        ),
    ),
    ("Backtest", ("PREVIEW_STRATEGIES", "RUN_BACKTEST")),
    ("Evidence", ("BUILD_EVIDENCE",)),
    ("Validator", ("GENERATE_EXPLANATION",)),
    ("Human", ("HUMAN_REVIEW", "LOG_AND_CLOSE")),
)

TOOL_TR: dict[str, str] = {
    "rank_sector_relative_strength": "Relative strength in sector",
    "rank_sectors_vs_index": "Sectors against the index",
    "test_weekday_pattern": "Weekday effect",
    "detect_reversal_events": "Technical reversal events",
    "find_support_resistance": "Support and resistance",
    "calculate_indicators": "Technical indicators",
    "get_stock_history": "Stock price",
    "get_index_history": "Index",
    "check_data_quality": "Data quality",
    "get_fundamental_metrics": "Fundamental metrics",
    "calculate_fundamental_change": "Earnings change and reaction",
    "get_macro_context": "Macro context",
    "get_news_events": "KAP disclosures",
    "get_speech_features": "Speech",
    "run_backtest": "Strategy test",
    "build_evidence_bundle": "Evidence bundle",
    "get_preregistered_strategy_results": "Pre-registered study results",
}

CHIPS: tuple[tuple[str, str], ...] = (
    (
        "Sector laggards",
        "Did PGSUS lag behind THYAO in the airline group between 2025-01-02 and 2026-11-13?",
    ),
    (
        "Weekday effect",
        "Does THYAO show a different return on Mondays than on other days between 2025-01-02 "
        "and 2026-11-13?",
    ),
    (
        "Technical reversals",
        "Did the SASA price rise in the week after the days it touched the lower Bollinger band "
        "between 2025-01-02 and 2026-11-13?",
    ),
    (
        "Post-earnings reaction",
        "How did ASELS react in the days after its latest quarterly report, published up to "
        "2026-11-13?",
    ),
    (
        "Strategy vs benchmark",
        "How did a technical strategy for EREGL perform against buy-and-hold and XU100 between "
        "2025-01-02 and 2026-11-13?",
    ),
    (
        "Macro context",
        "How did USD/TRY, the policy rate and inflation change between 2025-01-02 and 2026-11-13?",
    ),
    (
        "Central-bank speeches",
        "Which topics stood out in Anna Kovner's January 2026 podcast "
        '"Keeping Up on the Economy with Anna Kovner"?',
    ),
)

_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def long_date(iso: str) -> str:
    """``"2024-06-28"`` becomes ``"28 June 2024"``."""
    d = date.fromisoformat(iso)
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"


def band_text(today: str, last_price_date: str | None) -> str:
    """The header note on dates.

    Analyses never look past ``today`` (the reference date). When the data runs past it, only
    the reference date is named ("Reference date 28 June 2024"), so the band never reads as
    "the data ends here"; when the data ends first, its end is named too
    ("Reference date 28 November 2026, data to 16 November 2026").
    """
    text = f"Reference date {long_date(today)}"
    if last_price_date is not None and last_price_date < today:
        text += f", data to {long_date(last_price_date)}"
    return text


DEMO_LABEL = "Descriptive demonstration, not the pre-registered test result"


def demo_label(today: str, label_from: str, *, preregistered: bool = False) -> str | None:
    """The demonstration label once the reference date is on or after the day the
    pre-registered test period is closed (the trace export's rule); else ``None``. An answer
    read from the pre-registered study file is the registered result, never a
    demonstration: ``preregistered=True`` gives ``None``."""
    if preregistered:
        return None
    return DEMO_LABEL if today >= label_from else None


def data_until(today: str, last_price_date: str | None) -> str:
    """The date the data runs to: today, capped by the snapshot's last price date."""
    return today if last_price_date is None else min(today, last_price_date)


NO_DATA = "no data"


def number_text(
    value: float | None,
    digits: int = 2,
    *,
    percent: bool = False,
    signed: bool = False,
    language: str = "en",
) -> str:
    """Format like the evidence sentences of the analysis language, ASCII minus.

    ``en``: ``-12.06%``, ``1,234.50``. ``tr``: ``%-12,06``, ``1.234,50``. ``None``, NaN and
    infinities read "no data" (chrome); a value that rounds to zero has no sign.
    """
    if value is None or not math.isfinite(value):
        return NO_DATA
    if round(value, digits) == 0:
        value = 0.0  # no "-0.00" (and no "+0.00")
        signed = False
    sign = "+" if signed else ""
    text = f"{value:{sign},.{digits}f}"
    if language == "tr":
        text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
        return f"%{text}" if percent else text
    return f"{text}%" if percent else text


REASON_TR: dict[str, str] = {
    "FUTURE_DATE": "The question looks past the reference date; the tools report only history up "
    "to that day.",
    "INVALID_DATE": "A date in the question could not be read.",
    "INVALID_DATE_RANGE": "The period starts after it ends.",
    "MISSING_TICKER": "No stock or sector was found in the question.",
    "UNKNOWN_TICKER": "The stock is not one of the 30 stocks of the study universe.",
    "UNKNOWN_SECTOR": "The sector is not one of the groups of the study universe.",
    "UNKNOWN_SPEECH_SOURCE": "The speech is not on the approved source list.",
}


def reason_tr(code: str) -> str:
    """English reason an input was judged unsafe; unknown codes pass through."""
    return REASON_TR.get(code, code)


GATE_TR: dict[str, str] = {
    "PASS": "Passed",
    "PASS_WITH_WARNINGS": "Passed with warnings",
    "HARD_BLOCK": "Blocked",
    "ANALYSIS_UNSAFE": "Unsafe",
}

VERDICT_TR: dict[str, str] = {
    "ACCEPT": "Accepted",
    "MODIFY": "Modified",
    "REJECT": "Rejected",
}


# --- tool and gate texts (the harness's sentences, tidied for the page) ----------------------
TOOL_WARNING_PREFIX = "Tool warning: "

SAMPLE_WARNING_TR: dict[str, str] = {
    "Limited sample size": "The sample is limited; read the result with care.",
    "Very small sample size": "The sample is very small; the result is not reliable.",
}

# quality finding code -> (text with {count}, text without a count)
QUALITY_TR: dict[str, tuple[str, str]] = {
    "EMPTY_SERIES": ("The series has no rows.", "The series has no rows."),
    "SHORT_HISTORY": ("The history is short: {count} row(s).", "The history is short."),
    "DUPLICATE_DATES": ("{count} date(s) repeated.", "Dates are repeated."),
    "NON_MONOTONIC_INDEX": ("The dates are not in order.", "The dates are not in order."),
    "MISSING_DAYS": ("{count} trading day(s) missing.", "Trading days are missing."),
    "NON_POSITIVE_PRICE": (
        "The price is zero or negative on {count} day(s).",
        "There are days with a zero or negative price.",
    ),
    "OHLC_INCONSISTENT": (
        "Open/high/low/close are inconsistent on {count} day(s).",
        "There are days with inconsistent open/high/low/close.",
    ),
    "PRICE_JUMP": (
        "Unusual price jumps on {count} day(s).",
        "There are unusual price jumps.",
    ),
    "STALE_DATA": ("The data is not up to date.", "The data is not up to date."),
    "ZERO_VOLUME": ("Trading volume is zero on {count} day(s).", "There are zero-volume days."),
    "FUTURE_ROWS": (
        "{count} row(s) lie after the reference date.",
        "There are rows after the reference date.",
    ),
}

# backtest and calendar-pattern flags
FLAG_TR: dict[str, str] = {
    "FEW_TRADES": "Few trades: the result is not reliable.",
    "NEGATIVE_AFTER_COST": "The average return is negative after trading costs.",
    "UNDERPERFORMS_BUY_AND_HOLD": "The strategy fell short of the buy-and-hold return.",
    "UNDERPERFORMS_XU100": "The strategy fell short of the XU100 return.",
    "UNDERPERFORMS_SECTOR_PEERS": "The strategy fell short of the sector return.",
    "NOT_SIGNIFICANT": "The difference is not statistically significant.",
    "UNSTABLE_OUT_OF_SAMPLE": "The result is not consistent out of sample.",
}

_SASA_VOLUME_TR = (
    "SASA has no volume data for 155 days (Sprint 2 data audit); volume-based indicators are "
    "not reliable for SASA."
)
_COUNT = re.compile(r"\d+")
_CODE_MESSAGE = re.compile(r"^([A-Z][A-Z0-9_]+): (.*)$", re.S)
# fixed English sentences of the gate and the tools, with their page form
_PATTERNS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    (
        re.compile(
            r"^Requested period (\S+) to (\S+) extends beyond the available data "
            r"\((\S+) to (\S+)\); results cover the available part only\.$"
        ),
        lambda m: (
            f"The requested period ({m[1]} to {m[2]}) extends beyond the available data "
            f"({m[3]} to {m[4]}); the result covers the available part only."
        ),
    ),
    (
        re.compile(r"^(\S+) is not in the study universe$"),
        lambda m: f"{m[1]} is not in the study universe.",
    ),
    (re.compile(r"^no quality check was run$"), lambda m: "The data quality check did not run."),
    (
        re.compile(r"^the quality check gave no status: (\S+)$"),
        lambda m: f"The data quality check gave no status ({m[1]}).",
    ),
    (
        re.compile(r"^the quality check reported HARD_BLOCK$"),
        lambda m: "The data quality check blocked the analysis.",
    ),
    (
        re.compile(r"^quality finding ([A-Z0-9_]+): (.*)$", re.S),
        lambda m: f"Data quality finding: {quality_text(m[1], m[2])}",
    ),
    (
        re.compile(r"^empty data for (\S+) to (\S+)$"),
        lambda m: f"No data for {m[1]} up to {m[2]}.",
    ),
    (
        re.compile(r"^(\w+): a trade used information of (\S+) for a signal on (\S+)$"),
        lambda m: (
            f"{TOOL_TR.get(m[1], m[1])}: information of {m[2]} was used for a signal on {m[3]}."
        ),
    ),
    (
        re.compile(r"^(\w+): a statement known from (\S+) is used as of (\S+)$"),
        lambda m: (
            f"{TOOL_TR.get(m[1], m[1])}: a statement known from {m[2]} was used as of {m[3]}."
        ),
    ),
    (
        re.compile(r"^(\w+): no price rows were returned$"),
        lambda m: f"{TOOL_TR.get(m[1], m[1])}: no price rows were returned.",
    ),
)


# "CODE: message" warnings of the tools (mcp_server/server.py, tools/sector.py, tools/macro.py,
# tools/fundamentals.py): code -> (pattern of the message, page sentence). Dates, tickers
# and counts of the message are kept.
_Render = Callable[[re.Match[str]], str]
CODED_WARNING_TR: dict[str, tuple[tuple[re.Pattern[str], _Render], ...]] = {
    "COVERAGE_STARTS_LATER": (
        (
            re.compile(r"^disclosures are held from (\S+); earlier days are not covered"),
            lambda m: (
                f"KAP disclosure data starts on {m[1]}; earlier days are not covered "
                "(this does not mean there were no disclosures on those days)."
            ),
        ),
    ),
    "NO_DATA": (
        (
            re.compile(r"^(\S+) is not in the snapshot and was left out\.?$"),
            lambda m: f"{m[1]} is not in the data snapshot and was left out.",
        ),
        (
            re.compile(r"^(\S+) has no (\d+)-day history on (\S+?)\.?$"),
            lambda m: f"{m[1]} has no {m[2]}-day history on {m[3]}.",
        ),
    ),
    "STALE_DATA": (
        (
            re.compile(r"^(\S+) was left out; its last bar is (\S+?)\.?$"),
            lambda m: f"{m[1]} was left out; its last price day is {m[2]}.",
        ),
    ),
    "PRICE_JUMP": (
        (
            re.compile(r"^(\S+) was left out; a daily move above (\d+)% in the window"),
            lambda m: (
                f"{m[1]} was left out; a daily move above {m[2]}% in the period points to an "
                "unadjusted corporate action."
            ),
        ),
    ),
    "DATA_ENDS_BEFORE_AS_OF": (
        (
            re.compile(r"^the latest bar is (\S+); the ranking describes that day, not (\S+?)\.?$"),
            lambda m: f"The last price day is {m[1]}; the ranking describes that day, not {m[2]}.",
        ),
    ),
    "PEER_GROUP_TOO_SMALL": (
        (
            re.compile(r"^(\d+) member\(s\) with data; .* need at least (\d+)\.?$"),
            lambda m: (
                f"{m[1]} members have data; the median, the lag score and the leaders and "
                f"laggards need at least {m[2]} members."
            ),
        ),
    ),
    "DATA_STARTS_LATER": (
        (
            re.compile(r"^market data begin on (\S+); the backtest covers"),
            lambda m: (
                f"Market data starts on {m[1]}; the strategy test covers the part of the period "
                "after that day."
            ),
        ),
    ),
    "NOT_AVAILABLE_BEFORE_2025": (
        (
            re.compile(r"^(\S+) uses fundamentals; signals before (\S+) were not traded\.?$"),
            lambda m: f"{m[1]} relies on fundamentals; signals before {m[2]} were not traded.",
        ),
    ),
    "TOO_FEW_BARS": (
        (
            re.compile(r"^the period has (\d+) trading days; levels need at least (\d+)\.?$"),
            lambda m: (
                f"The period has {m[1]} trading days; support and resistance levels need at "
                f"least {m[2]} days."
            ),
        ),
    ),
    "LOW_TRANSCRIPT_QUALITY": (
        (
            re.compile(r"^Video transcript quality is low \(WER (\S+) > (\S+) against"),
            lambda m: (
                "The video transcript quality is low (word error rate against the official "
                f"text {m[1]} > {m[2]})."
            ),
        ),
    ),
    "NO_RATE_SERIES": (
        (
            re.compile(r"^the (\S+) series is not in the snapshot"),
            lambda m: (
                f"The {m[1]} series is not in the data snapshot; interest-rate claims in this "
                "speech cannot be verified."
            ),
        ),
    ),
    "NO_FX_DATA": (
        (
            re.compile(r"^no exchange-rate data for the period\.?$"),
            lambda m: "There is no exchange-rate data for the period.",
        ),
    ),
    "FX_DATA_STARTS_LATER": (
        (
            re.compile(r"^exchange rates begin after (\S+); the start value"),
            lambda m: (
                f"Exchange-rate data starts after {m[1]}; the start value and the change over "
                "the period cannot be given."
            ),
        ),
    ),
    "NO_POLICY_RATE_DATA": (
        (
            re.compile(r"^no TCMB policy decision known by (\S+?)\.?$"),
            lambda m: f"No TCMB policy-rate decision is known by {m[1]}.",
        ),
    ),
    "NO_FED_TARGET_DATA": (
        (
            re.compile(r"^no Federal Reserve target known by (\S+?)\.?$"),
            lambda m: f"No Federal Reserve target range is known by {m[1]}.",
        ),
    ),
    "NO_CPI_DATA": (
        (
            re.compile(r"^no consumer-price figure published by (\S+?)\.?$"),
            lambda m: f"No consumer-price figure had been published by {m[1]}.",
        ),
    ),
    "COMPARATIVE_NOT_RESTATED": (
        (
            re.compile(r"^the report does not restate last year's figures"),
            lambda m: (
                "The report does not restate last year's figures (no inflation accounting: "
                "banks, insurers, reporters in another functional currency); real growth "
                "deflates these figures with CPI."
            ),
        ),
    ),
    "NO_COMPARABLE_YEAR": (
        (
            re.compile(r"^last year's published figure is not in the data"),
            lambda m: (
                "Last year's published figure is not in the data; real growth and "
                "twelve-month totals are not given."
            ),
        ),
    ),
    "COMPARATIVE_BEFORE_TMS29": (
        (
            re.compile(r"^the year-earlier period predates inflation accounting"),
            lambda m: (
                "The year-earlier period predates inflation accounting (TMS 29); the annual "
                "changes mix two different bases."
            ),
        ),
    ),
}


def _coded_warning_tr(code: str, message: str) -> str | None:
    for pattern, render in CODED_WARNING_TR.get(code, ()):
        match = pattern.match(message)
        if match:
            return render(match)
    return None


def quality_text(code: str | None, message: str | None, count: object = None) -> str | None:
    """English sentence of a quality finding; ``count`` else the first number in ``message``."""
    texts = QUALITY_TR.get(code or "")
    if texts is None:
        return message
    if not (isinstance(count, int | float) and not isinstance(count, bool)):
        found = _COUNT.search(message or "")
        count = int(found.group(0)) if found else None
    if count is None:
        return texts[1]
    return texts[0].format(count=number_text(count, 0))


def tool_text_known(text: str) -> str | None:
    """A gate or tool text as the page words it, or ``None`` when the text is not a known one."""
    text = str(text).strip()
    if text in SAMPLE_WARNING_TR:
        return SAMPLE_WARNING_TR[text]
    if text in FLAG_TR:
        return FLAG_TR[text]
    if text == SASA_VOLUME_WARNING:
        return _SASA_VOLUME_TR
    for pattern, render in _PATTERNS:
        match = pattern.match(text)
        if match:
            return render(match)
    coded = _CODE_MESSAGE.match(text)
    if coded:
        found = _coded_warning_tr(coded.group(1), coded.group(2).strip())
        if found is not None:
            return found
        if coded.group(1) in QUALITY_TR:
            return quality_text(coded.group(1), coded.group(2))
    return None


def tool_text_tr(text: str) -> str:
    """A gate or tool text for the page; unknown text keeps its words behind one prefix."""
    found = tool_text_known(text)
    return found if found is not None else f"{TOOL_WARNING_PREFIX}{str(text).strip()}"


def warning_line(text: str) -> str:
    """One "Warning:" line of a notice; unknown text gets one prefix, never "Warning: Tool…"."""
    found = tool_text_known(text)
    return f"Warning: {found}" if found is not None else tool_text_tr(text)


def block_line(text: str) -> str:
    """One "Block:" line of a notice; unknown text keeps its words behind one prefix."""
    found = tool_text_known(text)
    return f"Block: {found}" if found is not None else f"Block (tool text): {str(text).strip()}"


# --- validator problems (harness/validator.py; the page words them without codes) -------------
def _kind_tr(kind: str, value: str) -> str:
    return f"number {value}" if kind == "number" else f"date {value}"


_PROBLEM_PATTERNS: tuple[tuple[re.Pattern[str], _Render], ...] = (
    (
        re.compile(r"^sentence (\d+) cites no evidence item: (.*)$", re.S),
        lambda m: f"Sentence {m[1]} cites no evidence label: {m[2]}",
    ),
    (
        re.compile(r"^(E\d+) is not an evidence item$"),
        lambda m: f"{m[1]} is not in the evidence list.",
    ),
    (
        re.compile(r"^(E\d+) is not in the committed evidence set$"),
        lambda m: f"{m[1]} is not among the committed evidence.",
    ),
    (
        re.compile(r"^(number|date) (\S+) is not in the committed evidence or the question$"),
        lambda m: f"The {_kind_tr(m[1], m[2])} is not in the committed evidence or the question.",
    ),
    (
        re.compile(
            r"^sentence (\d+): (number|date) (\S+) is not in the items it cites \((.*)\) or "
            r"the question$"
        ),
        lambda m: (
            f"Sentence {m[1]}: the {_kind_tr(m[2], m[3])} is not in the items the sentence "
            f"cites ({m[4]}) or in the question."
        ),
    ),
    (
        re.compile(r"^number (\S+) is a number of an unverified speech claim"),
        lambda m: (
            f"The number {m[1]} comes from an unverified speech claim (observed only, not "
            "evidence)."
        ),
    ),
    (
        re.compile(r"^advice or prediction language: (.*)$", re.S),
        lambda m: f"Advice or prediction language: {m[1]}.",
    ),
    (
        re.compile(r"^company or ticker not in the evidence: (.*)$", re.S),
        lambda m: f"Company or stock not in the evidence: {m[1]}.",
    ),
    (
        re.compile(r"^action (.*) is not one of the eligible actions: (.*)$", re.S),
        lambda m: f"The label {m[1]} is not one of the eligible labels: {m[2]}.",
    ),
    (
        re.compile(r"^the disclaimer line is missing: (.*)$", re.S),
        lambda m: f"The disclaimer line is missing: {m[1]}",
    ),
    (
        re.compile(r"^the default-period note is missing: (.*)$", re.S),
        lambda m: f"The default-period note is missing: {m[1]}",
    ),
    (
        re.compile(r"^the default-period note is present but the question gave a period$"),
        lambda m: "The default-period note is present although the question gave a period.",
    ),
    (
        re.compile(r"^a period note that does not fit the question is present$"),
        lambda m: "A period note that does not fit the question is present.",
    ),
    (
        re.compile(r"^the reply is not a JSON object with a string action and explanation$"),
        lambda m: "The reply is not a JSON object with a text label and explanation.",
    ),
)


def problem_tr(text: str) -> str | None:
    """One validator problem as the page words it (quoted words and numbers kept), else None."""
    text = str(text).strip()
    for pattern, render in _PROBLEM_PATTERNS:
        match = pattern.match(text)
        if match:
            return render(match)
    return None


# --- replay snapshot check (data/snapshot.py verify_snapshot) ---------------------------------
_SNAPSHOT_PROBLEM_TR = {
    "file missing": "File {name} is missing from the snapshot.",
    "content changed": "The content of file {name} changed in the snapshot.",
    "not sealed": "File {name} is not sealed in the snapshot.",
}


def snapshot_problem_tr(text: str) -> str:
    """One snapshot verify problem as the page words it; unknown text keeps its words."""
    text = str(text).strip()
    name, _, what = text.rpartition(": ")
    template = _SNAPSHOT_PROBLEM_TR.get(what)
    if name and template:
        return template.format(name=name)
    return f"Snapshot check (tool text): {text}"

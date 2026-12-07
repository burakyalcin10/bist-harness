"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The plan turn of the planned path (design 2026-12-02 §1).

The model splits the question into sub-questions (what is asked, about which tickers and
periods); it computes nothing. The harness only normalises formats (partial dates, ticker
spelling, a period end after the data end) and marks what cannot be answered (a ticker
outside the universe, an unreadable or future period, a plan longer than ``MAX_TOOL_SUBQ``),
never overriding the model's reading. ``kind`` is a hint: ``JUDGEMENT`` sub-questions get no
tool turn, ``BACKTEST``/``LABEL`` keep the candidate tail; nothing else depends on it.
"""

# ruff: noqa: E501  (the plan prompt is one line per rule)

from __future__ import annotations

import calendar
import dataclasses
import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

from bist_harness.data import snapshot
from bist_harness.harness import session
from bist_harness.harness.intent import DEFAULT_PERIOD_DAYS
from bist_harness.universe import is_in_universe, normalize_ticker

KINDS = ("RETURN", "EXTREMES", "LEVEL", "EVENTS", "BACKTEST", "PATTERN", "LABEL", "JUDGEMENT")
DIRECTED_KINDS = ("EVENTS", "PATTERN", "LABEL")
DIRECTIONS = ("UP", "DOWN")
MAX_TOOL_SUBQ = 8  # sub-questions that get tool turns; the rest are answered as too long

PLAN_PROMPT = """You plan the analysis step of an educational BIST 100 analysis harness. Split the user's question into the sub-questions it asks, in order. Do not answer them and do not compute anything.
Answer with one JSON object: {{"subquestions": [...]}}.
Each sub-question has:
- id: S1, S2, ...
- ask: the sub-question, short, in the question's language.
- kind: one of RETURN (return over a period, a ranking, or a comparison with another stock or the index; also sector laggards at month ends and whether they caught up, returns by calendar month or season, the distribution of daily returns (volatility, VaR, CVaR, best and worst days, the return without them), and the correlation or beta between stocks or the index), EXTREMES (peak, trough, maximum drawdown, the size and length of a rise or fall, the best or worst N-day window), LEVEL (indicator values or position on a date), EVENTS (days or events that meet a condition and what followed them: their count, the returns N days after them, success or negative-return rates, the same statistics per group such as a market regime; also whether or when a condition happened in a period, such as RSI above 80 or a band touch; also whether indicators such as RSI, MACD and Bollinger agree or disagree and which of them matched the later returns), BACKTEST (a trading rule tested with entry and exit, such as a channel breakout with an exit rule), PATTERN (Bollinger squeeze and breakout, or RSI divergence), LABEL (whether an analytical label such as TECHNICAL_REVERSAL_CANDIDATE can be given), JUDGEMENT (an interpretation that follows from the other sub-questions: is it the same, why, which indicator, is it validated).
  Keep one computation in one sub-question: finding events, grouping them and their statistics are one EVENTS sub-question.
- tickers: the stock tickers or the index (XU100) it is about.
- periods: the date ranges it is about, each {{"label", "start", "end"}} in YYYY-MM-DD. A named month runs from its first to its last day. A range "from X to Y" is one period from X to Y; a move from the low or peak of a month to a later date is one period from the first day of that month to that date (not two periods). A sub-question that continues an earlier one ("in this period") uses the same period. Give two or more periods when the question compares periods, regimes, or in-sample and out-of-sample.
- direction (EVENTS, PATTERN or LABEL only, optional): UP when the sub-question asks about a rise or an upward reversal, DOWN when it asks about a fall or a downward reversal; leave it out when it names no side.
Today is {today}; price data ends {data_end}."""

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "subquestions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "ask": {"type": "string"},
                    "kind": {"type": "string", "enum": list(KINDS)},
                    "tickers": {"type": "array", "items": {"type": "string"}},
                    "direction": {"type": "string", "enum": ["UP", "DOWN"]},
                    "periods": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "start": {"type": "string"},
                                "end": {"type": "string"},
                            },
                            "required": ["label", "start", "end"],
                        },
                    },
                },
                "required": ["id", "ask", "kind", "tickers", "periods"],
            },
        }
    },
    "required": ["subquestions"],
}

# Why a sub-question gets no tool turn; the answer's harness sentence names the reason.
UNKNOWN_TICKER = "UNKNOWN_TICKER"
NO_TICKER = "NO_TICKER"
INVALID_DATE = "INVALID_DATE"
FUTURE_DATE = "FUTURE_DATE"
INVALID_DATE_RANGE = "INVALID_DATE_RANGE"
PLAN_TOO_LONG = "PLAN_TOO_LONG"
REASONS = {
    UNKNOWN_TICKER: {
        "tr": "sorulan sembol 30 hisselik çalışma evreninde ya da endeks listesinde değil",
        "en": "the symbol asked about is not in the 30-stock study universe or the index list",
    },
    NO_TICKER: {
        "tr": "alt soru bir hisse ya da endeks adı vermiyor",
        "en": "the sub-question names no stock or index",
    },
    INVALID_DATE: {"tr": "tarih okunamadı", "en": "a date could not be read"},
    FUTURE_DATE: {
        "tr": "dönem verinin bittiği tarihten sonra başlıyor",
        "en": "the period starts after the data ends",
    },
    INVALID_DATE_RANGE: {
        "tr": "dönemin başlangıcı bitişinden sonra",
        "en": "the period starts after it ends",
    },
    PLAN_TOO_LONG: {
        "tr": f"soru {MAX_TOOL_SUBQ} alt sorudan uzun; fazlası hesaplanmadı",
        "en": f"the question has more than {MAX_TOOL_SUBQ} sub-questions; the rest were not computed",
    },
}


@dataclass(frozen=True)
class SubQuestion:
    id: str
    ask: str
    kind: str
    tickers: tuple[str, ...]
    periods: tuple[dict, ...]
    unanswerable: str | None = None  # a reason code of ``REASONS``
    detail: str | None = None  # e.g. the unknown symbol
    direction: str | None = None  # UP / DOWN: the side an EVENTS, PATTERN or LABEL asks (G-17)


@dataclass(frozen=True)
class Plan:
    subquestions: tuple[SubQuestion, ...]
    failed: bool = False  # the model's plan could not be read: S1 = the whole question
    raw: str = ""
    notes: tuple[str, ...] = field(default=())  # normalisations the harness made

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def get(self, sub_id: str) -> SubQuestion | None:
        return next((s for s in self.subquestions if s.id == sub_id), None)

    def tool_subquestions(self) -> list[SubQuestion]:
        """Sub-questions that get tool turns: answerable and not a judgement."""
        return [s for s in self.subquestions if s.unanswerable is None and s.kind != "JUDGEMENT"]

    def tickers(self) -> set[str]:
        return {t for s in self.subquestions for t in s.tickers}

    def has_kind(self, *kinds: str) -> bool:
        return any(s.kind in kinds for s in self.subquestions)


_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_MONTH = re.compile(r"^(\d{4})-(\d{1,2})$")
_YEAR = re.compile(r"^(\d{4})$")
_DOTTED = re.compile(r"^(\d{1,2})[./](\d{1,2})[./](\d{4})$")


def normalise_date(text: object, *, bound: str) -> str | None:
    """ISO date from ``YYYY-MM-DD``, ``YYYY-MM``, ``YYYY`` or ``DD.MM.YYYY``; a partial date
    becomes the first day (``bound="start"``) or the last day (``"end"``) it covers."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    try:
        if m := _ISO.match(text):
            year, month, day = (int(g) for g in m.groups())
        elif m := _DOTTED.match(text):
            day, month, year = (int(g) for g in m.groups())
        elif m := _MONTH.match(text):
            year, month = int(m.group(1)), int(m.group(2))
            day = 1 if bound == "start" else calendar.monthrange(year, month)[1]
        elif m := _YEAR.match(text):
            year = int(m.group(1))
            month, day = (1, 1) if bound == "start" else (12, 31)
        else:
            return None
        return f"{year:04d}-{month:02d}-{day:02d}" if _valid(year, month, day) else None
    except ValueError:
        return None


def _valid(year: int, month: int, day: int) -> bool:
    return 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]


def normalise_period(
    period: dict, n: int, *, data_end: str | None, today: str
) -> tuple[dict | None, str | None, list[str]]:
    """``(period, reason, notes)``: an ISO period with a label, or the reason it cannot be
    used. An end after the data end (or today) is clipped and noted."""
    notes: list[str] = []
    label = str(period.get("label") or f"p{n}").strip() or f"p{n}"
    start = normalise_date(period.get("start"), bound="start")
    end = normalise_date(period.get("end"), bound="end")
    if start is None or end is None:
        return None, INVALID_DATE, notes
    limit = min(d for d in (data_end, today) if d)
    if start > limit:
        return None, FUTURE_DATE, notes
    if end > limit:
        notes.append(f"{label}: end {end} clipped to {limit}")
        end = limit
    if start > end:
        return None, INVALID_DATE_RANGE, notes
    if (start, end) != (period.get("start"), period.get("end")):
        notes.append(f"{label}: {period.get('start')}..{period.get('end')} read as {start}..{end}")
    return {"label": label, "start": start, "end": end}, None, notes


AS_OF_DAYS = 365  # the as-of period of a single day when the scenario has no default period


def _as_of(period: dict, intent) -> dict:
    """A single-day period is the question's as-of date. The tools need start < end, so the
    period runs over the default period the scenario path gives that date
    (``intent.DEFAULT_PERIOD_DAYS``); the day the model wrote stays the end."""
    days = DEFAULT_PERIOD_DAYS.get(getattr(intent, "scenario", None), AS_OF_DAYS)
    start = (date.fromisoformat(period["end"]) - timedelta(days=days)).isoformat()
    return {**period, "start": start}


def _known(symbol: str) -> bool:
    return is_in_universe(symbol) or snapshot.is_index(symbol)


def _subquestion(raw: dict, n: int, intent, *, data_end, today) -> tuple[SubQuestion, list[str]]:
    notes: list[str] = []
    kind = raw.get("kind") if raw.get("kind") in KINDS else "EVENTS"
    ask = str(raw.get("ask") or "").strip()
    tickers: list[str] = []
    unknown = None
    for value in raw.get("tickers") or []:
        if not isinstance(value, str) or not value.strip():
            continue
        symbol = normalize_ticker(value).replace(" ", "")
        if _known(symbol):
            if symbol not in tickers:
                tickers.append(symbol)
        elif unknown is None:
            unknown = symbol
    if not tickers and unknown is None and intent.ticker:
        tickers = [intent.ticker]
        notes.append(f"S{n}: ticker taken from the intent ({intent.ticker})")
    periods: list[dict] = []
    reason = None
    raw_periods = [p for p in raw.get("periods") or [] if isinstance(p, dict)]
    if not raw_periods and intent.start and intent.end:
        raw_periods = [{"label": "period", "start": intent.start, "end": intent.end}]
        notes.append(f"S{n}: period taken from the intent ({intent.start}..{intent.end})")
    for k, period in enumerate(raw_periods, 1):
        normalised, problem, period_notes = normalise_period(
            period, k, data_end=data_end, today=today
        )
        notes += [f"S{n}: {note}" for note in period_notes]
        if problem or normalised is None:
            reason = reason or problem
            notes.append(f"S{n}: period {k} dropped ({problem})")
        elif normalised["label"] in {p["label"] for p in periods}:
            periods.append({**normalised, "label": f"{normalised['label']}-{k}"})
        else:
            periods.append(normalised)
    detail = None
    if kind == "JUDGEMENT":
        reason = None  # a judgement reads the other sub-questions' evidence
    elif unknown is not None and not tickers:
        reason, detail = UNKNOWN_TICKER, unknown
    elif not tickers:
        reason = NO_TICKER
    elif periods:
        reason = None  # a usable period remains; the dropped one is noted
    else:
        reason = reason or INVALID_DATE
    if unknown is not None and tickers:  # answered for the known symbols; the answer says so
        detail = unknown
        notes.append(f"S{n}: {unknown} is outside the universe; answered for {', '.join(tickers)}")
    direction = raw.get("direction") if kind in DIRECTED_KINDS else None
    direction = direction if direction in DIRECTIONS else None
    return (
        SubQuestion(f"S{n}", ask, kind, tuple(tickers), tuple(periods), reason, detail, direction),
        notes,
    )


def fallback_plan(question: str, intent, raw: str = "") -> Plan:
    """The whole question as one sub-question with the intent's ticker and period."""
    tickers = (intent.ticker,) if intent.ticker else ()
    periods = (
        ({"label": "period", "start": intent.start, "end": intent.end},)
        if intent.start and intent.end
        else ()
    )
    reason = None if tickers and periods else NO_TICKER
    sub = SubQuestion("S1", question.strip(), "EVENTS", tickers, periods, reason)
    return Plan((sub,), failed=True, raw=raw)


_DAY_FIRST = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")


def _day_first_dates(question: str) -> set[str]:
    """The ISO dates the question writes day first (10.09.2026 = 10 September)."""
    dates = set()
    for day, month, year in _DAY_FIRST.findall(question):
        if _valid(int(year), int(month), int(day)):
            dates.add(f"{year}-{int(month):02d}-{int(day):02d}")
    return dates


def _swapped(iso: str) -> str:
    year, month, day = iso.split("-")
    return f"{year}-{day}-{month}"


def _read_day_first(item: dict, written: set[str], n: int) -> tuple[dict, list[str]]:
    """A plan date that is a day-first date of the question with day and month swapped
    (2026-10-09 for 10.09.2026) is read as the question writes it (G-44); a date the
    question also writes the other way is left alone."""
    swaps = {_swapped(d): d for d in written if _swapped(d) not in written}
    notes: list[str] = []
    periods = []
    for period in item.get("periods") or []:
        if isinstance(period, dict):
            fixed = dict(period)
            for bound in ("start", "end"):
                value = fixed.get(bound)
                if isinstance(value, str) and value in swaps:
                    fixed[bound] = swaps[value]
                    notes.append(f"S{n}: {bound} {value} read day first as {swaps[value]}")
            period = fixed
        periods.append(period)
    return ({**item, "periods": periods} if notes else item), notes


def read_plan(content: str, question: str, intent, *, today: str, data_end: str | None) -> Plan:
    """The normalised plan of a model reply (or the fallback plan)."""
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return fallback_plan(question, intent, content or "")
    items = data.get("subquestions") if isinstance(data, dict) else None
    items = [i for i in items or [] if isinstance(i, dict) and str(i.get("ask") or "").strip()]
    if not items:
        return fallback_plan(question, intent, content)
    subquestions, notes = [], []
    turned = 0
    written = _day_first_dates(question)
    for n, item in enumerate(items, 1):
        item, date_notes = _read_day_first(item, written, n)
        sub, sub_notes = _subquestion(item, n, intent, data_end=data_end, today=today)
        notes += date_notes + sub_notes
        if sub.unanswerable is None and sub.kind != "JUDGEMENT":
            turned += 1
            if turned > MAX_TOOL_SUBQ:
                sub = dataclasses.replace(sub, unanswerable=PLAN_TOO_LONG)
        subquestions.append(sub)
    return Plan(tuple(subquestions), failed=False, raw=content, notes=tuple(notes))


def data_end_date() -> str | None:
    """The last trading day of the active snapshot (the XU100 calendar), or None."""
    try:
        return str(snapshot.load_history("XU100").index[-1].date())
    except Exception:  # no snapshot: the plan prompt and clipping use today alone
        return None


def plan_feedback(plan: Plan) -> list[str]:
    """What the model is told once about its plan (decision G-16): a one-day period of a
    RETURN or EXTREMES sub-question measures nothing (its return, rise and drawdown are 0),
    and a one-day LABEL period holds no events to judge a label on."""
    found = []
    for sub in plan.subquestions:
        if sub.unanswerable is not None or sub.kind not in ("RETURN", "EXTREMES", "LABEL"):
            continue
        for period in sub.periods:
            if period["start"] != period["end"]:
                continue
            head = f"{sub.id}: the period '{period['label']}' is one day ({period['start']}); "
            if sub.kind == "LABEL":
                found.append(
                    head + "a label is judged on the events of a history window that ends on "
                    "that date, so give that window (for example the question's period up to "
                    "that date)."
                )
            else:
                found.append(
                    head + "a return, rise or drawdown over one day is 0. If the sub-question "
                    "means a move up to that date, give one period that ends on that date."
                )
    return found


def as_of_periods(plan: Plan, intent) -> Plan:
    """The final plan with every one-day period read as of that day (``_as_of``): no tool
    runs on start == end. Applied after the model's last word (G-16 asks it first)."""
    subquestions, notes = [], []
    for sub in plan.subquestions:
        periods = []
        for period in sub.periods:
            if period["start"] == period["end"]:
                widened = _as_of(period, intent)
                notes.append(
                    f"{sub.id}: {period['label']}: one day {period['end']} read as of "
                    f"{period['end']} ({widened['start']}..{widened['end']})"
                )
                period = widened
            periods.append(period)
        subquestions.append(dataclasses.replace(sub, periods=tuple(periods)))
    if not notes:
        return plan
    return dataclasses.replace(plan, subquestions=tuple(subquestions), notes=(*plan.notes, *notes))


def make_plan(question: str, client, intent, *, today: str, data_end: str | None = None) -> Plan:
    """The plan turn (a model server error propagates). A plan with ``plan_feedback`` gets
    one more turn with that feedback; the second plan stands, as the model gives it."""
    data_end = data_end or data_end_date()
    prompt = PLAN_PROMPT.format(today=today, data_end=data_end or today)
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": question}]

    def turn(messages):
        result = client.chat(
            messages,
            response_format=PLAN_SCHEMA,
            temperature=session.TEMPERATURE,
            seed=session.SEED,
        )
        plan = read_plan(result.content, question, intent, today=today, data_end=data_end)
        return result.content, plan

    content, plan = turn(messages)
    feedback = [] if plan.failed else plan_feedback(plan)
    if not feedback:
        return as_of_periods(plan, intent)
    _, plan2 = turn(
        [
            *messages,
            {"role": "assistant", "content": content},
            {
                "role": "user",
                "content": "Check your plan: " + " ".join(feedback) + " Answer again with the "
                "whole plan JSON.",
            },
        ]
    )
    if plan2.failed:
        kept = dataclasses.replace(plan, notes=(*plan.notes, "replan unreadable; first plan kept"))
        return as_of_periods(kept, intent)
    replanned = dataclasses.replace(plan2, notes=(*plan2.notes, "replanned: " + " ".join(feedback)))
    return as_of_periods(replanned, intent)


def reason_text(sub: SubQuestion, language: str) -> str:
    text = REASONS.get(sub.unanswerable or "", {}).get(language, sub.unanswerable or "")
    return f"{text} ({sub.detail})" if sub.detail else text

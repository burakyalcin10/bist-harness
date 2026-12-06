"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Tool states of the planned path (design 2026-12-02 §2–§4).

The route is the scenario's route plus the three computing states; in each tool state the
model gets one turn per answerable sub-question (``JUDGEMENT`` ones get none; in RUN_BACKTEST
only ``BACKTEST`` ones), offered the curated planned tools of the state. A call is checked by
schema (planned table), the state's tools and the plan (``plan_problem``: tickers of the plan,
the intent, XU100 or a plan ticker's peer group; real dates not after today), never by the
intent's dates or event type. A reply without a call is accepted (``no_call``); an identical
call already executed is linked instead of run again. The harness's own calls of the state
(``harness_calls``) follow the model turns, so the scenario minimum (the label's evidence)
and the quality check's data stay as on the legacy path.

This module does not import ``machine`` (``machine`` imports it); the run object and the
harness calls come in as arguments.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import date

from bist_harness.data import peers, snapshot
from bist_harness.harness import session
from bist_harness.harness.plan import Plan, SubQuestion
from bist_harness.harness.routes import STATES
from bist_harness.tools.events import SINGLE_DIRECTION
from bist_harness.tools.schemas import to_ollama_tools, validate_tool_call
from bist_harness.universe import is_in_universe, normalize_ticker

PLANNED_SCENARIOS = (
    "TECHNICAL_REVERSAL",
    "CALENDAR_PATTERN",
    "PRICE_SUMMARY",
    "BACKTEST",
    "SECTOR_LAGGARD",
    "FUNDAMENTAL_REACTION",
)
PLANNED_STATE_TOOLS: dict[str, tuple[str, ...]] = {
    "LOAD_MARKET_DATA": (
        "window_stats",
        "laggard_catchup",
        "seasonality",
        "return_distribution",
        "correlation",
    ),
    "CALCULATE_TECHNICALS": (
        "indicator_values",
        "find_support_resistance",
        "indicator_agreement",
    ),
    "RUN_PATTERN_AND_REVERSAL_ANALYSIS": (
        "scan_events",
        "laggard_catchup",
        "seasonality",
        "find_squeezes",
        "find_divergences",
        "detect_reversal_events",
        "test_weekday_pattern",
        "indicator_agreement",
    ),
    "RUN_BACKTEST": ("backtest_rule",),
}
COMPUTING_STATES = ("LOAD_MARKET_DATA", "CALCULATE_TECHNICALS", "RUN_PATTERN_AND_REVERSAL_ANALYSIS")
CANDIDATE_TAIL_STATES = ("PREVIEW_STRATEGIES", "RUN_BACKTEST")
BENCHMARK = "XU100"
TOOL_STATE_PROMPT = "You are the tool-calling step of an educational BIST 100 analysis harness."
MALFORMED_TOOL = "(malformed)"


# --- route ------------------------------------------------------------------------------
def planned_route(route: Sequence[str], plan: Plan, *, index_subject: bool) -> tuple[str, ...]:
    """The scenario's ``route`` with the computing states added (PDF order); the candidate
    tail when a sub-question is BACKTEST or LABEL (not for an index); RUN_BACKTEST alone for
    an index with a BACKTEST sub-question (a rule test needs no peer group)."""
    states = set(route) | set(COMPUTING_STATES)
    if not index_subject and (plan.has_kind("BACKTEST") or plan.has_kind("LABEL")):
        states |= set(CANDIDATE_TAIL_STATES)
    if index_subject and plan.has_kind("BACKTEST"):
        states.add("RUN_BACKTEST")
    return tuple(s for s in STATES if s in states)


# --- prompt -----------------------------------------------------------------------------
def planned_state_prompt(state: str, *, today: str, data_end: str | None) -> str:
    tools = ", ".join(PLANNED_STATE_TOOLS[state])
    end = f" Price data ends {data_end}." if data_end else ""
    return "\n".join(
        [
            TOOL_STATE_PROMPT,
            f"Current state: {state}. The tools of this state: {tools}.",
            "Call the tools of this state that compute the sub-question below; if none of "
            "them does, answer with no tool call.",
            f"Today is {today}.{end} Use the sub-question's tickers and periods.",
            "Answer with tool calls only (or no call), never with text.",
        ]
    )


def _sub_json(sub: SubQuestion) -> str:
    return json.dumps(
        {
            "id": sub.id,
            "ask": sub.ask,
            "kind": sub.kind,
            "tickers": list(sub.tickers),
            "periods": list(sub.periods),
            **({"direction": sub.direction} if sub.direction else {}),
        },
        ensure_ascii=False,
    )


# The date ranges a window_stats result names: (output key, start key, end key, words).
RANGE_KEYS = (
    ("rise_from_low", "low_date", "high_date", "rise from the low"),
    ("fall_from_high", "high_date", "low_date", "fall from the high"),
    ("max_drawdown", "peak_date", "trough_date", "maximum drawdown"),
    ("best_window", "start_date", "end_date", "best window"),
    ("worst_window", "start_date", "end_date", "worst window"),
)


def found_ranges(analysis) -> list[str]:
    """The date ranges that earlier allowed model calls found (decision G-34): a later
    sub-question about "this move" or "the same date range" cannot have them in the plan,
    which is written before any tool runs."""
    lines: list[str] = []
    for call in analysis.tool_calls:
        if call.tool != "window_stats" or not call.allowed or call.source != "model":
            continue
        for row in (call.output or {}).get("results") or []:
            for name, first, last, words in RANGE_KEYS:
                move = row.get(name)
                if not isinstance(move, dict) or not (move.get(first) and move.get(last)):
                    continue
                line = (
                    f"{row.get('ticker')} {row.get('label')}: {words} {move[first]} → "
                    f"{move[last]} ({move.get('pct')}%)"
                )
                if line not in lines:
                    lines.append(line)
    return lines


def _turn_text(question: str, sub: SubQuestion, ranges: Sequence[str]) -> str:
    text = f"{question}\n\nSub-question: {_sub_json(sub)}"
    if not ranges:
        return text
    listed = "\n".join(f"- {line}" for line in ranges)
    return (
        f"{text}\n\nDate ranges found by earlier tool calls (a sub-question about 'this "
        f"move' or 'the same date range' may use one of them as its period):\n{listed}"
    )


# --- call checks ------------------------------------------------------------------------
_TICKER_KEYS = ("ticker", "index")
_TICKER_LISTS = ("tickers", "compare_with", "universe")
_DATE_KEYS = ("start", "end", "as_of")
# Lists whose order does not change the output's content: compared as sets.
_UNORDERED = ("measures", "fields", "forward_days")


def _peers_of(ticker: str) -> tuple[str, ...]:
    try:
        return peers.peer_group_of(ticker).universe
    except KeyError:
        return ()


def allowed_tickers(plan: Plan, intent) -> set[str]:
    """The plan's and the intent's tickers, XU100, and the study stocks of the plan's peer
    groups (sector peers for comparisons; a reference peer is outside the study universe and
    would block the gate); a sector intent adds its group's study stocks."""
    allowed = {BENCHMARK, *plan.tickers()}
    ticker = getattr(intent, "ticker", None)
    if ticker:
        allowed.add(ticker)
    for name in list(allowed):
        allowed |= set(_peers_of(name))
    sector = getattr(intent, "sector", None)
    if sector:
        group = peers.sector_group(sector)
        if group:
            allowed |= set(peers.resolve_sector(group).universe)
    return allowed


def _dates_of(arguments: dict) -> list[str]:
    found = [arguments[k] for k in _DATE_KEYS if isinstance(arguments.get(k), str)]
    for period in arguments.get("periods") or []:
        if isinstance(period, dict):
            found += [period[k] for k in ("start", "end") if isinstance(period.get(k), str)]
    found += [d for d in arguments.get("dates") or [] if isinstance(d, str)]
    return found


def plan_problem(
    arguments: dict,
    plan: Plan,
    intent,
    analysis_id: str,
    *,
    today: str,
    data_start: str | None = None,
) -> str | None:
    """Do the tickers and dates of a call fit the plan? (design §4; replaces the intent
    check on the planned path)."""
    if "analysis_id" in arguments and arguments["analysis_id"] != analysis_id:
        return f"analysis_id must be {analysis_id}"
    names = [arguments[k] for k in _TICKER_KEYS if isinstance(arguments.get(k), str)]
    for key in _TICKER_LISTS:
        names += [t for t in arguments.get(key) or [] if isinstance(t, str)]
    allowed = allowed_tickers(plan, intent)
    for name in names:
        symbol = normalize_ticker(name)
        if symbol not in allowed:
            listed = ", ".join(sorted(allowed))
            if not is_in_universe(symbol) and not snapshot.is_index(symbol):
                return f"ticker {symbol} is outside the study universe (use {listed})"
            return f"ticker {symbol} is not in the plan (use {listed})"
    for text in _dates_of(arguments):
        try:
            day = date.fromisoformat(text)
        except ValueError:
            return f"{text!r} is not a date (YYYY-MM-DD)"
        if day.isoformat() > today:
            return f"{text} is after today ({today})"
        if data_start and day.isoformat() < data_start:
            return f"{text} is before the price data starts ({data_start})"
    return None


# The side a plan direction asks for (decision G-17) and each one-sided family's mirror.
SIDE = {"UP": "BULLISH", "DOWN": "BEARISH"}
MIRROR = {
    "RSI_LOCAL_TROUGH": "RSI_LOCAL_PEAK",
    "RSI_LOCAL_PEAK": "RSI_LOCAL_TROUGH",
    "BOLLINGER_LOWER_TOUCH": "BOLLINGER_UPPER_TOUCH",
    "BOLLINGER_UPPER_TOUCH": "BOLLINGER_LOWER_TOUCH",
}


def _side(arguments: dict) -> str:
    family = str(arguments.get("event_type"))
    return SINGLE_DIRECTION.get(family, str(arguments.get("direction") or "BULLISH"))


def direction_problem(name: str, arguments: dict, sub: SubQuestion | None) -> str | None:
    """A reversal call on the other side than the sub-question's direction (G-17)."""
    if name != "detect_reversal_events" or sub is None or sub.direction not in SIDE:
        return None
    wanted = SIDE[sub.direction]
    if _side(arguments) == wanted:
        return None
    families = ", ".join(f for f, side in SINGLE_DIRECTION.items() if side == wanted)
    return (
        f"{sub.id} asks for the {sub.direction} side: use a {wanted} family ({families}) or a "
        f"two-sided family with direction {wanted}"
    )


def directed_reversal(arguments: dict, direction: str | None) -> dict:
    """The harness's reversal call on the side of the plan's direction: a one-sided family
    of the other side becomes its mirror; a two-sided family takes the direction."""
    if direction not in SIDE or _side(arguments) == SIDE[direction]:
        return arguments
    family = str(arguments.get("event_type"))
    if family in MIRROR:
        return {**arguments, "event_type": MIRROR[family]}
    return {**arguments, "direction": SIDE[direction]}


def plan_direction(plan: Plan) -> str | None:
    """The direction of the plan's LABEL sub-question (the label evidence's side)."""
    return next((s.direction for s in plan.subquestions if s.kind == "LABEL" and s.direction), None)


def check_planned_call(
    state: str,
    name: str,
    arguments: dict,
    plan: Plan,
    intent,
    *,
    analysis_id: str,
    today: str,
    data_start: str | None = None,
    sub: SubQuestion | None = None,
) -> tuple[str, str] | None:
    """``(code, message)`` of a rejected planned call, ``None`` for a valid one."""
    problem = validate_tool_call(name, arguments, planned=True)
    if problem is not None:
        return "INVALID_CALL", f"{name}: {problem}."
    permitted = PLANNED_STATE_TOOLS.get(state, ())
    if name not in permitted:
        return "TOOL_NOT_ALLOWED", (
            f"{name} is not allowed in {state}; call one of: {', '.join(permitted)}."
        )
    problem = plan_problem(arguments, plan, intent, analysis_id, today=today, data_start=data_start)
    problem = problem or direction_problem(name, arguments, sub)
    if problem is not None:
        return "PLAN_MISMATCH", f"{name}: {problem}."
    return None


def _clean(arguments: dict) -> dict:
    """Arguments without null values (an omitted optional argument)."""
    return {k: v for k, v in arguments.items() if v is not None}


def call_key(tool: str, arguments: dict) -> str:
    """Tool and arguments as the tool reads them (ticker case, nulls dropped)."""

    def norm(value):
        if isinstance(value, dict):
            return {k: norm(v) for k, v in value.items() if v is not None}
        if isinstance(value, list):
            return [norm(v) for v in value]
        return value

    args: dict = norm(dict(arguments))  # type: ignore[assignment]
    for key in _TICKER_KEYS:
        if isinstance(args.get(key), str):
            args[key] = normalize_ticker(args[key])
    for key in _TICKER_LISTS:
        if isinstance(args.get(key), list):
            args[key] = [normalize_ticker(t) if isinstance(t, str) else t for t in args[key]]
    for key in _UNORDERED:
        if isinstance(args.get(key), list):
            args[key] = sorted(args[key], key=str)
    return tool + json.dumps(args, sort_keys=True, ensure_ascii=False)


# --- the state --------------------------------------------------------------------------
# The states in which a sub-question of each kind gets a model turn (decision G-11, the
# design's tuning option, set on the dev set): a turn in a state whose tools cannot compute
# the sub-question only adds noise calls and wrong calls (dev D09: four empty event scans
# for a return question). Every other state still runs its harness calls.
KIND_STATES: dict[str, tuple[str, ...]] = {
    "RETURN": ("LOAD_MARKET_DATA",),
    "EXTREMES": ("LOAD_MARKET_DATA",),
    "LEVEL": ("CALCULATE_TECHNICALS",),
    "EVENTS": ("CALCULATE_TECHNICALS", "RUN_PATTERN_AND_REVERSAL_ANALYSIS"),
    "PATTERN": ("RUN_PATTERN_AND_REVERSAL_ANALYSIS",),
    "BACKTEST": ("RUN_BACKTEST",),
    "LABEL": ("CALCULATE_TECHNICALS", "RUN_PATTERN_AND_REVERSAL_ANALYSIS"),
}


def turn_subquestions(state: str, plan: Plan) -> list[SubQuestion]:
    """The sub-questions that get a model turn in ``state``."""
    return [s for s in plan.tool_subquestions() if state in KIND_STATES.get(s.kind, ())]


# G-40 (set 7 X08: the death cross was "answered" with the golden cross's call): in the
# condition states, a reply whose every call is already linked to another sub-question is asked
# about once. The second reply is taken as it is (K-163): a repeat links, a new call runs.
DUPLICATE_STATES = ("RUN_PATTERN_AND_REVERSAL_ANALYSIS", "RUN_BACKTEST")
DUPLICATE_NOTE = (
    "This is the same call {earlier} used. If {sub} asks for something {earlier} does not "
    "(another condition, direction, ticker or period), make that call; if the same call "
    "answers {sub}, repeat it."
)


def run_planned_state(
    run,
    client,
    call_tool,
    state: str,
    intent,
    plan: Plan,
    question: str,
    max_attempts: int,
    *,
    today: str,
    data_end: str | None,
    harness_calls: Callable[[], list[tuple[str, dict]]],
    data_start: str | None = None,
) -> None:
    """One planned tool state: a model turn per sub-question, then the harness's calls."""
    analysis = run.analysis
    offered = PLANNED_STATE_TOOLS[state]
    tools = to_ollama_tools(offered, planned=True)
    system = planned_state_prompt(state, today=today, data_end=data_end)
    executed: dict[str, int] = {
        call_key(c.tool, c.arguments): c.seq
        for c in analysis.tool_calls
        if c.allowed and isinstance(c.arguments, dict)
    }
    links: dict[str, list[int]] = {}
    no_call: list[str] = []
    failed: list[str] = []
    duplicates_asked: list[str] = []
    attempts = rejected = 0
    for sub in turn_subquestions(state, plan):
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": _turn_text(question, sub, found_ranges(analysis))},
        ]
        linked: list[int] = []
        repeat_of: list[int] = []  # G-40: the first reply's links while it is asked again
        for attempt in range(max_attempts):
            attempts += 1
            result = client.chat(
                messages, tools=tools, temperature=session.TEMPERATURE, seed=session.SEED
            )
            errors: list[str] = []
            refused: list[tuple[str, dict, str]] = []  # (tool, arguments, reason) of this reply
            if result.malformed_tool_call:
                message = f"The tool call could not be parsed; call one of: {', '.join(offered)}."
                run.record(
                    state,
                    MALFORMED_TOOL,
                    {},
                    {"error": {"code": "MALFORMED_CALL", "message": message}},
                    allowed=False,
                    source="model",
                )
                rejected += 1
                errors.append(message)
            elif not result.tool_calls:
                if not repeat_of:
                    no_call.append(sub.id)
                break
            for proposal in result.tool_calls if not result.malformed_tool_call else ():
                arguments = _clean(dict(proposal.arguments))
                problem = check_planned_call(
                    state,
                    proposal.name,
                    arguments,
                    plan,
                    intent,
                    analysis_id=analysis.analysis_id,
                    today=today,
                    data_start=data_start,
                    sub=sub,
                )
                if problem is not None:
                    code, message = problem
                    run.record(
                        state,
                        proposal.name,
                        arguments,
                        {"error": {"code": code, "message": message}},
                        allowed=False,
                        source="model",
                    )
                    rejected += 1
                    errors.append(message)
                    refused.append((proposal.name, dict(proposal.arguments), message))
                    continue
                key = call_key(proposal.name, arguments)
                if key not in executed:
                    record = run.execute(call_tool, state, proposal.name, arguments, "model")
                    executed[key] = record.seq
                if executed[key] not in linked:
                    linked.append(executed[key])
            earlier = [s for s, seqs in links.items() if set(linked) & set(seqs)]
            shared = {seq for seqs in links.values() for seq in seqs}
            if (
                state in DUPLICATE_STATES
                and attempt == 0
                and attempt + 1 < max_attempts
                and linked
                and set(linked) <= shared
            ):
                duplicates_asked.append(sub.id)
                repeat_of, linked = linked, []
                messages = [
                    *messages,
                    {
                        "role": "assistant",
                        "content": result.content or "",
                        "tool_calls": [
                            {"function": {"name": p.name, "arguments": dict(p.arguments)}}
                            for p in result.tool_calls
                        ],
                    },
                    {
                        "role": "user",
                        "content": DUPLICATE_NOTE.format(earlier=", ".join(earlier), sub=sub.id),
                    },
                ]
                continue
            if linked:
                break
            if refused:
                # the model sees its own rejected calls and why, as tool results (K-175)
                messages = [
                    *messages,
                    {
                        "role": "assistant",
                        "content": result.content or "",
                        "tool_calls": [
                            {"function": {"name": name, "arguments": arguments}}
                            for name, arguments, _ in refused
                        ],
                    },
                    *(
                        {"role": "tool", "tool_name": name, "content": "Rejected: " + reason}
                        for name, _, reason in refused
                    ),
                ]
            elif errors:
                messages = [
                    *messages,
                    {"role": "assistant", "content": result.content},
                    {"role": "user", "content": "Rejected: " + " ".join(errors)},
                ]
        else:
            if not linked and not repeat_of:
                failed.append(sub.id)
        if not linked:
            # G-40: asked again, the model offered no other valid call (the 9B answers
            # "the same call" with no call): its first reading stays linked
            linked = repeat_of
        if linked:
            links[sub.id] = linked
    topped_up: list[str] = []
    for name, arguments in harness_calls():
        key = call_key(name, arguments)
        if key in executed:
            continue
        record = run.execute(call_tool, state, name, arguments, "harness")
        executed[key] = record.seq
        topped_up.append(name)
    run.mark(
        state,
        "RAN",
        planned=True,
        attempts=attempts,
        rejected=rejected,
        text_replies=0,
        fallback=False,
        subquestion_calls=links,
        no_call=no_call,
        failed=failed,
        **({"topped_up": topped_up} if topped_up else {}),
        **({"duplicates_asked": duplicates_asked} if duplicates_asked else {}),
    )


def is_planned_run(intent, *, informational: bool, sector_overview: bool) -> bool:
    """Design §1b: analysis scenarios with a stock, sector or index subject."""
    if informational or sector_overview:
        return False
    return intent.scenario in PLANNED_SCENARIOS and bool(intent.ticker or intent.sector)


def known_symbol(name: str) -> bool:
    return is_in_universe(name) or snapshot.is_index(name)

"""Tool states of the planned path (design 2026-12-02 §2–§4)."""

import dataclasses
from types import SimpleNamespace

import pytest

from bist_harness.harness import planned as pd
from bist_harness.harness import session
from bist_harness.harness.intent import Intent
from bist_harness.harness.plan import UNKNOWN_TICKER, Plan, SubQuestion
from bist_harness.harness.routes import ROUTES, route_for
from bist_harness.llm.client import ToolCall

INTENT = Intent("TECHNICAL_REVERSAL", "ASELS", None, "2025-01-01", "2025-12-31", None, "tr")
P = {"label": "a", "start": "2025-01-01", "end": "2025-06-30"}
S1 = SubQuestion("S1", "getiri?", "RETURN", ("ASELS",), (P,))
S2 = SubQuestion("S2", "karşılaştırma?", "RETURN", ("ASELS",), (P,))
S3 = SubQuestion("S3", "yorum?", "JUDGEMENT", (), ())
S4 = SubQuestion("S4", "HEKTS?", "RETURN", (), (), UNKNOWN_TICKER, "HEKTS")
BT = SubQuestion("S5", "kural?", "BACKTEST", ("ASELS",), (P,))
TODAY = "2026-11-28"
WS = {"tickers": ["ASELS"], "periods": [P], "measures": ["RETURN"]}


def test_route_adds_computing_states_and_tails():
    price = route_for("PRICE_SUMMARY", "ASELS")
    plain = pd.planned_route(price, Plan((S1,)), index_subject=False)
    assert "RUN_PATTERN_AND_REVERSAL_ANALYSIS" in plain and "RUN_BACKTEST" not in plain
    with_bt = pd.planned_route(price, Plan((S1, BT)), index_subject=False)
    assert {"PREVIEW_STRATEGIES", "RUN_BACKTEST"} <= set(with_bt)
    index = pd.planned_route(route_for("PRICE_SUMMARY", "XU100"), Plan((BT,)), index_subject=True)
    assert "RUN_BACKTEST" in index and "PREVIEW_STRATEGIES" not in index
    full = pd.planned_route(ROUTES["SECTOR_LAGGARD"], Plan((S1,)), index_subject=False)
    assert "RUN_SECTOR_RELATIVE_ANALYSIS" in full and full[-1] == "LOG_AND_CLOSE"


def test_plan_problem_outside_universe_names_the_allowed_tickers():
    found = pd.plan_problem({"tickers": ["GARAN"]}, Plan((S1,)), INTENT, "AN-1", today=TODAY)
    assert "GARAN is outside the study universe" in found
    assert "ASELS, XU100" in found
    assert "sector peer" not in found


def test_plan_problem_in_universe_lists_allowed_tickers():
    found = pd.plan_problem({"tickers": ["THYAO"]}, Plan((S1,)), INTENT, "AN-1", today=TODAY)
    assert "THYAO is not in the plan" in found
    assert "ASELS, XU100" in found
    assert "sector peer" not in found


@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        ({"tickers": ["ASELS", "XU100"]}, None),
        ({"tickers": ["thyao"]}, "THYAO is not in the plan"),
        ({"periods": [{"label": "a", "start": "2025-01-01", "end": "2027-01-01"}]}, "after today"),
        ({"start": "2025-02-30"}, "is not a date"),
        ({"analysis_id": "AN-x"}, "analysis_id must be"),
    ],
)
def test_plan_problem(arguments, problem):
    found = pd.plan_problem(arguments, Plan((S1,)), INTENT, "AN-1", today=TODAY)
    assert (found is None) if problem is None else (problem in found)


def test_sector_peer_is_allowed_but_reference_peer_is_not():
    plan = Plan((SubQuestion("S1", "x", "RETURN", ("THYAO",), (P,)),))
    assert pd.plan_problem({"compare_with": ["PGSUS"]}, plan, INTENT, "AN-1", today=TODAY) is None
    assert pd.plan_problem({"compare_with": ["TAVHL"]}, plan, INTENT, "AN-1", today=TODAY)


def test_check_planned_call_codes():
    def check(state, name, args):
        found = pd.check_planned_call(
            state, name, args, Plan((S1,)), INTENT, analysis_id="AN-1", today=TODAY
        )
        return found and found[0]

    assert check("LOAD_MARKET_DATA", "window_stats", WS) is None
    assert check("LOAD_MARKET_DATA", "scan_events", {}) == "INVALID_CALL"
    assert check("CALCULATE_TECHNICALS", "window_stats", WS) == "TOOL_NOT_ALLOWED"
    other = dict(WS, tickers=["KCHOL"])
    assert check("LOAD_MARKET_DATA", "window_stats", other) == "PLAN_MISMATCH"


class FakeRun:
    def __init__(self):
        self.analysis = session.Analysis(
            analysis_id="AN-1",
            question="soru",
            created_at="2026-12-02T00:00:00+00:00",
            model="fake",
            snapshot_id="s",
            adjustments_id="a",
        )

    def record(self, state, tool, arguments, output, **flags):
        return session.record_call(
            self.analysis, state=state, tool=tool, arguments=arguments, output=output, **flags
        )

    def execute(self, call_tool, state, tool, arguments, source):
        return self.record(state, tool, arguments, call_tool(tool, arguments), source=source)

    def mark(self, state, status, /, **detail):
        self.analysis.trail.append(session.StateRecord(state, status, detail))


def _reply(*calls, malformed=False):
    return SimpleNamespace(
        content="",
        tool_calls=tuple(ToolCall(n, a) for n, a in calls),
        malformed_tool_call=malformed,
    )


class Script:
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def chat(self, messages, **kwargs):
        self.seen.append((messages, kwargs))
        return self.replies.pop(0)


def test_state_turns_per_subquestion_dedupes_and_tops_up():
    run = FakeRun()
    ran = []

    def call_tool(name, arguments):
        ran.append(name)
        return {"result_id": f"r{len(ran)}", "ok": True}

    bad = dict(WS, tickers=["KCHOL"])
    client = Script(
        _reply(("window_stats", dict(WS, extra_null=None) | {"compare_with": None})),  # S1
        _reply(("window_stats", bad)),  # S2, rejected
        _reply(("window_stats", WS)),  # S2 retry: same call as S1
    )
    harness = [("get_stock_history", {"ticker": "ASELS", "start": "a", "end": "b"})]
    plan = Plan((S1, S2, S3, S4))
    pd.run_planned_state(
        run,
        client,
        call_tool,
        "LOAD_MARKET_DATA",
        INTENT,
        plan,
        "soru",
        2,
        today=TODAY,
        data_end="2026-11-13",
        harness_calls=lambda: harness,
    )
    assert ran == ["window_stats", "get_stock_history"]
    (record,) = run.analysis.trail
    assert record.detail["subquestion_calls"] == {"S1": [1], "S2": [1]}
    assert record.detail["rejected"] == 1 and record.detail["topped_up"] == ["get_stock_history"]
    assert len(client.seen) == 3  # no turn for the judgement or the unanswerable one
    system = client.seen[0][0][0]["content"]
    assert "answer with no tool call" in system and "Price data ends 2026-11-13" in system
    assert '"id": "S1"' in client.seen[0][0][1]["content"]


def test_a_retry_shows_the_rejected_call_and_why():
    """The retry turn carries the model's own rejected call and one tool message with the
    reason (K-175); before, the call was dropped and the model saw only an empty reply."""
    run = FakeRun()
    bad = dict(WS, tickers=["KCHOL"])
    client = Script(
        _reply(("window_stats", WS)),  # S1
        _reply(("window_stats", bad)),  # S2, rejected
        _reply(("window_stats", WS)),  # S2 retry
    )
    pd.run_planned_state(
        run,
        client,
        lambda n, a: {"result_id": "r1", "ok": True},
        "LOAD_MARKET_DATA",
        INTENT,
        Plan((S1, S2, S3, S4)),
        "soru",
        2,
        today=TODAY,
        data_end="2026-11-13",
        harness_calls=lambda: [],
    )
    first, retry = client.seen[1][0], client.seen[2][0]
    assert retry[: len(first)] == first
    assistant, tool = retry[len(first) :]
    assert assistant["role"] == "assistant"
    assert assistant["tool_calls"] == [{"function": {"name": "window_stats", "arguments": bad}}]
    assert tool["role"] == "tool" and tool["tool_name"] == "window_stats"
    assert tool["content"].startswith("Rejected: ") and "KCHOL" in tool["content"]


def test_a_malformed_reply_is_retried_with_a_text_note():
    run = FakeRun()
    client = Script(_reply(malformed=True), _reply(("window_stats", WS)))
    pd.run_planned_state(
        run,
        client,
        lambda n, a: {"result_id": "r1", "ok": True},
        "LOAD_MARKET_DATA",
        INTENT,
        Plan((S1,)),
        "soru",
        2,
        today=TODAY,
        data_end="2026-11-13",
        harness_calls=lambda: [],
    )
    note = client.seen[1][0][-1]
    assert note["role"] == "user" and note["content"].startswith("Rejected: ")


def test_no_call_is_accepted_and_backtest_state_only_turns_backtest_subs():
    run = FakeRun()
    client = Script(_reply())
    pd.run_planned_state(
        run,
        client,
        lambda n, a: {"result_id": "x"},
        "RUN_BACKTEST",
        INTENT,
        Plan((S1, BT)),
        "soru",
        2,
        today=TODAY,
        data_end=None,
        harness_calls=lambda: [],
    )
    (record,) = run.analysis.trail
    assert record.detail["no_call"] == ["S5"] and len(client.seen) == 1


LBL = SubQuestion("S6", "aşağı yönlü etiket?", "LABEL", ("ASELS",), (P,), direction="DOWN")
REV = {"ticker": "ASELS", "start": "2025-01-01", "end": "2025-06-30"}


@pytest.mark.parametrize(
    ("arguments", "ok"),
    [
        ({**REV, "event_type": "RSI_LOCAL_TROUGH"}, False),
        ({**REV, "event_type": "BOLLINGER_LOWER_TOUCH"}, False),
        ({**REV, "event_type": "RSI_LOCAL_PEAK"}, True),
        ({**REV, "event_type": "SUPERTREND_FLIP"}, False),  # two-sided, default BULLISH
        ({**REV, "event_type": "SUPERTREND_FLIP", "direction": "BEARISH"}, True),
    ],
)
def test_a_reversal_call_must_take_the_side_the_subquestion_asks(arguments, ok):
    found = pd.check_planned_call(
        "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        "detect_reversal_events",
        arguments,
        Plan((LBL,)),
        INTENT,
        analysis_id="AN-1",
        today=TODAY,
        sub=LBL,
    )
    assert (found is None) == ok, found
    if not ok:
        assert found[0] == "PLAN_MISMATCH" and "BEARISH" in found[1]


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"event_type": "RSI_LOCAL_TROUGH"}, {"event_type": "RSI_LOCAL_PEAK"}),
        ({"event_type": "BOLLINGER_LOWER_TOUCH"}, {"event_type": "BOLLINGER_UPPER_TOUCH"}),
        ({"event_type": "RSI_LOCAL_PEAK"}, {"event_type": "RSI_LOCAL_PEAK"}),
        ({"event_type": "KAMA_TURN"}, {"event_type": "KAMA_TURN", "direction": "BEARISH"}),
    ],
)
def test_the_harness_reversal_call_follows_the_plans_direction(arguments, expected):
    out = pd.directed_reversal({**REV, **arguments, "forward_days": 5}, "DOWN")
    assert out == {**REV, **expected, "forward_days": 5}
    assert pd.directed_reversal({**REV, **arguments}, None) == {**REV, **arguments}


def test_indicator_agreement_is_offered_for_technicals_and_patterns():
    from bist_harness.harness.plan import PLAN_PROMPT
    from bist_harness.harness.planned_evidence import KIND_TOOLS

    assert "indicator_agreement" in pd.PLANNED_STATE_TOOLS["CALCULATE_TECHNICALS"]
    assert "indicator_agreement" in pd.PLANNED_STATE_TOOLS["RUN_PATTERN_AND_REVERSAL_ANALYSIS"]
    assert "indicator_agreement" in KIND_TOOLS["EVENTS"]
    assert "indicator_agreement" in KIND_TOOLS["PATTERN"]
    assert "agree" in PLAN_PROMPT


RISE = {
    "results": [
        {
            "ticker": "FROTO",
            "label": "a",
            "rise_from_low": {"low_date": "2025-05-30", "high_date": "2026-02-16", "pct": 78.56},
            "max_drawdown": {"peak_date": "2025-01-10", "trough_date": "2025-05-30", "pct": -20.1},
        }
    ]
}


def _state_turns(plan, outputs, *replies):
    run = FakeRun()
    client = Script(*replies)
    pd.run_planned_state(
        run,
        client,
        lambda name, arguments: outputs.pop(0),
        "LOAD_MARKET_DATA",
        INTENT,
        plan,
        "soru",
        2,
        today=TODAY,
        data_end=None,
        harness_calls=lambda: [],
    )
    return [messages[1]["content"] for messages, _ in client.seen]


def test_a_later_subquestion_sees_the_date_ranges_found_by_earlier_calls():
    """Decision G-34: "compare with TOASO in the same date range" (set 3 T02, set 4 U04)
    refers to the rise S1 found; the plan cannot hold that range, so the later turn is told
    it. The model still picks the period (K-163)."""
    move = dict(WS, measures=["RISE_FROM_LOW"])
    turns = _state_turns(
        Plan((S1, S2)),
        [RISE, {"results": []}],
        _reply(("window_stats", move)),
        _reply(("window_stats", WS)),
    )
    assert "Date ranges found" not in turns[0]
    assert "FROTO a: rise from the low 2025-05-30 → 2026-02-16 (78.56%)" in turns[1]
    assert "maximum drawdown 2025-01-10 → 2025-05-30 (-20.1%)" in turns[1]
    assert "may use one of them as its period" in turns[1]


def test_without_found_ranges_the_turn_is_unchanged():
    turns = _state_turns(
        Plan((S1, S2)),
        [{"results": [{"ticker": "ASELS", "label": "a", "return_pct": 3.0}]}, {}],
        _reply(("window_stats", WS)),
        _reply(("window_stats", dict(WS, measures=["PEAK"]))),
    )
    assert turns[1] == f"soru\n\nSub-question: {pd._sub_json(S2)}"


def test_found_ranges_come_only_from_allowed_model_calls():
    analysis = FakeRun().analysis
    session.record_call(
        analysis, state="X", tool="window_stats", arguments={}, output=RISE, source="harness"
    )
    session.record_call(
        analysis, state="X", tool="window_stats", arguments={}, output=RISE, allowed=False
    )
    assert pd.found_ranges(analysis) == []
    session.record_call(analysis, state="X", tool="window_stats", arguments={}, output=RISE)
    session.record_call(analysis, state="X", tool="window_stats", arguments={}, output=RISE)
    assert len(pd.found_ranges(analysis)) == 2  # one per range, repeated calls once


# --- G-40: a call that repeats another sub-question's call is asked about once -------------
EV1 = SubQuestion("S1", "aşırı satım olayları?", "EVENTS", ("ASELS",), (P,))
EV2 = SubQuestion("S2", "aşırı alım olayları?", "EVENTS", ("ASELS",), (P,))
SCAN = {
    "ticker": "ASELS",
    "periods": [P],
    "conditions": [{"series": "RSI_14", "op": "<", "value": 30}],
    "match": "ALL",
    "forward_days": [5],
}
OTHER = dict(SCAN, conditions=[{"series": "RSI_14", "op": ">", "value": 70}])
RULE = {k: v for k, v in SCAN.items() if k != "forward_days"} | {
    "entry": "NEXT_OPEN",
    "hold_days": 10,
}


def _condition_state(state, plan, *replies, max_attempts=2):
    run, client, ran = FakeRun(), Script(*replies), []

    def call_tool(name, arguments):
        ran.append(arguments)
        return {"result_id": f"r{len(ran)}"}

    pd.run_planned_state(
        run,
        client,
        call_tool,
        state,
        INTENT,
        plan,
        "soru",
        max_attempts,
        today=TODAY,
        data_end=None,
        harness_calls=lambda: [],
    )
    (record,) = run.analysis.trail
    return record.detail, client, ran


def test_a_repeated_condition_call_is_asked_once_and_a_new_call_runs():
    """Set 7 X08: the death cross was "answered" with the golden cross's call."""
    detail, client, ran = _condition_state(
        "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        Plan((EV1, EV2)),
        _reply(("scan_events", SCAN)),  # S1
        _reply(("scan_events", SCAN)),  # S2 repeats S1's call
        _reply(("scan_events", OTHER)),  # S2 after the note
    )
    assert ran == [SCAN, OTHER]
    assert detail["subquestion_calls"] == {"S1": [1], "S2": [2]}
    assert detail["duplicates_asked"] == ["S2"]
    *_, reply, note = client.seen[2][0]
    assert reply["role"] == "assistant" and reply["tool_calls"]
    assert note == {"role": "user", "content": pd.DUPLICATE_NOTE.format(earlier="S1", sub="S2")}


def test_a_second_repeat_is_linked_as_before():
    detail, client, ran = _condition_state(
        "RUN_BACKTEST",
        Plan((BT, dataclasses.replace(BT, id="S6"))),
        _reply(("backtest_rule", RULE)),
        _reply(("backtest_rule", RULE)),
        _reply(("backtest_rule", RULE)),
    )
    assert len(ran) == 1
    assert detail["subquestion_calls"] == {"S5": [1], "S6": [1]}
    assert detail["duplicates_asked"] == ["S6"]
    assert len(client.seen) == 3  # exactly one extra chat call


def test_no_duplicate_question_outside_the_condition_states():
    detail, client, _ = _condition_state(
        "LOAD_MARKET_DATA",
        Plan((S1, S2)),
        _reply(("window_stats", WS)),
        _reply(("window_stats", WS)),
    )
    assert detail["subquestion_calls"] == {"S1": [1], "S2": [1]}
    assert "duplicates_asked" not in detail and len(client.seen) == 2


def test_no_duplicate_question_without_a_second_attempt():
    detail, client, _ = _condition_state(
        "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        Plan((EV1, EV2)),
        _reply(("scan_events", SCAN)),
        _reply(("scan_events", SCAN)),
        max_attempts=1,
    )
    assert detail["subquestion_calls"] == {"S1": [1], "S2": [1]}
    assert "duplicates_asked" not in detail and len(client.seen) == 2


def test_a_re_asked_turn_with_no_call_keeps_its_first_call():
    """Set 1-4 (G-40 measurement): asked about a legitimate share, the 9B made no call
    instead of repeating it (N03 S3 lost the event lines it asked for); the first reply,
    the model's own reading, stays linked."""
    detail, client, ran = _condition_state(
        "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        Plan((EV1, EV2)),
        _reply(("scan_events", SCAN)),
        _reply(("scan_events", SCAN)),
        _reply(),  # no call after the note
    )
    assert ran == [SCAN]
    assert detail["subquestion_calls"] == {"S1": [1], "S2": [1]}
    assert detail["no_call"] == [] and detail["duplicates_asked"] == ["S2"]


def test_a_re_asked_turn_whose_new_call_is_rejected_keeps_its_first_call():
    detail, _, ran = _condition_state(
        "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        Plan((EV1, EV2)),
        _reply(("scan_events", SCAN)),
        _reply(("scan_events", SCAN)),
        _reply(("scan_events", dict(OTHER, ticker="KCHOL"))),  # outside the plan
    )
    assert ran == [SCAN]
    assert detail["subquestion_calls"] == {"S1": [1], "S2": [1]}
    assert detail["failed"] == [] and detail["rejected"] == 1

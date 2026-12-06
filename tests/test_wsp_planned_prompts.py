"""Planned-path turn prompts rebuilt from run records (WSP-2, plan Task 1)."""

import json
from types import SimpleNamespace

from bist_harness.harness import planned as pd
from bist_harness.harness import session
from bist_harness.harness.intent import Intent
from bist_harness.harness.plan import Plan, SubQuestion
from bist_harness.wsp.planned_prompts import CONDITION_TOOLS, planned_turn_prompts

INTENT = Intent("TECHNICAL_REVERSAL", "ASELS", None, "2025-01-01", "2025-12-31", None, "tr")
P = {"label": "a", "start": "2025-01-01", "end": "2025-06-30"}
EV = SubQuestion("S1", "alt banda dokunuş olayları?", "EVENTS", ("ASELS",), (P,), direction="UP")
RET = SubQuestion("S2", "getiri?", "RETURN", ("ASELS",), (P,))
BT = SubQuestion("S3", "RSI 30 altı al kuralı?", "BACKTEST", ("ASELS",), (P,))
PATTERN = "RUN_PATTERN_AND_REVERSAL_ANALYSIS"
TODAY = "2026-11-28"


class _Run:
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

    def mark(self, *args, **kwargs):
        pass


class _Silent:
    def __init__(self):
        self.seen = []

    def chat(self, messages, **kwargs):
        self.seen.append((messages, kwargs))
        return SimpleNamespace(content="", tool_calls=(), malformed_tool_call=False)


def _record(plan, states, rid="D99"):
    return json.loads(
        json.dumps(
            {
                "id": rid,
                "question": "soru",
                "plan": plan.to_dict(),
                "trail": [
                    {"state": s, "status": "RAN", "subquestion_calls": {}, "no_call": []}
                    for s in states
                ],
                "model_calls": [{"tool": "scan_events", "arguments": {}, "state": PATTERN}],
            },
            ensure_ascii=False,
        )
    )


def test_prompt_matches_what_run_planned_state_sends():
    plan = Plan((EV,))
    client = _Silent()
    pd.run_planned_state(
        _Run(),
        client,
        lambda name, arguments: {},
        PATTERN,
        INTENT,
        plan,
        "soru",
        1,
        today=TODAY,
        data_end="2026-11-27",
        harness_calls=lambda: [],
    )
    sent_messages, kwargs = client.seen[0]
    built = planned_turn_prompts([_record(plan, [PATTERN])], today=TODAY, data_end="2026-11-27")
    (prompt,) = built.prompts
    assert prompt.messages == sent_messages
    assert prompt.tools == kwargs["tools"]
    assert prompt.kind == "tool"
    assert prompt.record_id == f"D99:{PATTERN}:S1"
    assert prompt.reference["state"] == PATTERN
    assert prompt.reference["question"] == "soru"


def test_only_states_offering_condition_tools():
    assert CONDITION_TOOLS == ("scan_events", "backtest_rule")
    plan = Plan((EV, RET, BT))
    record = _record(plan, ["LOAD_MARKET_DATA", "CALCULATE_TECHNICALS", PATTERN, "RUN_BACKTEST"])
    built = planned_turn_prompts([record], today=TODAY, data_end=None)
    assert [p.record_id for p in built.prompts] == [f"D99:{PATTERN}:S1", "D99:RUN_BACKTEST:S3"]


def test_records_whose_plan_gives_no_turn_are_counted_not_raised():
    """A state the run visited, but no sub-question of the plan gets a turn there now."""
    built = planned_turn_prompts([_record(Plan((RET,)), [PATTERN])], today=TODAY, data_end=None)
    assert built.prompts == []
    assert built.skipped["no_turn"] == 1


def test_ranges_callback_lines_are_in_the_user_message():
    line = "ASELS a: rise from the low 2025-02-03 → 2025-05-30 (40.1%)"
    built = planned_turn_prompts(
        [_record(Plan((EV,)), [PATTERN])],
        today=TODAY,
        data_end=None,
        ranges=lambda record: [line],
    )
    (prompt,) = built.prompts
    assert f"- {line}" in prompt.messages[1]["content"]
    assert "ranges_not_replayed" not in built.skipped


def test_without_a_ranges_callback_the_skip_is_counted():
    built = planned_turn_prompts([_record(Plan((EV,)), [PATTERN])], today=TODAY, data_end=None)
    assert built.skipped["ranges_not_replayed"] == 1


def test_replayed_ranges_rerun_the_records_window_stats_calls():
    from bist_harness.wsp.planned_prompts import replayed_ranges

    args = {"tickers": ["ASELS"], "periods": [P], "measures": ["RISE_FROM_LOW"]}
    record = _record(Plan((EV,)), [PATTERN])
    record["model_calls"] = [
        {"tool": "window_stats", "arguments": args, "state": "LOAD_MARKET_DATA"},
        {"tool": "scan_events", "arguments": {}, "state": PATTERN},
    ]
    seen = []

    def window_stats(**kwargs):
        seen.append(kwargs)
        move = {"low_date": "2025-02-03", "high_date": "2025-05-30", "pct": 40.1}
        return {"results": [{"ticker": "ASELS", "label": "a", "rise_from_low": move}]}

    assert replayed_ranges(record, window_stats) == [
        "ASELS a: rise from the low 2025-02-03 → 2025-05-30 (40.1%)"
    ]
    assert seen == [args]


def test_prompts_round_trip_through_json():
    from bist_harness.wsp.planned_prompts import prompt_from_dict, prompt_to_dict

    (prompt,) = planned_turn_prompts(
        [_record(Plan((EV,)), [PATTERN])], today=TODAY, data_end=None
    ).prompts
    again = prompt_from_dict(json.loads(json.dumps(prompt_to_dict(prompt), ensure_ascii=False)))
    assert again == prompt


def test_reference_carries_plan_intent_and_sub():
    record = _record(Plan((EV,)), [PATTERN])
    record.update({"scenario": "TECHNICAL_REVERSAL", "ticker": "ASELS"})
    ref = planned_turn_prompts([record], today=TODAY, data_end=None).prompts[0].reference
    assert ref["plan"] == record["plan"]
    assert ref["intent"] == {"scenario": "TECHNICAL_REVERSAL", "ticker": "ASELS"}
    assert ref["sub_id"] == "S1"
    assert ref["kind"] == "EVENTS"
    assert ref["today"] == TODAY


def test_reference_intent_is_none_when_record_has_no_intent():
    record = _record(Plan((EV,)), [PATTERN])
    ref = planned_turn_prompts([record], today=TODAY, data_end=None).prompts[0].reference
    assert ref["intent"] == {"scenario": None, "ticker": None}

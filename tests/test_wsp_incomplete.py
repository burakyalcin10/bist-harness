"""Incomplete-condition turns of the planned path (WSP-3, plan Task 2)."""

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from bist_harness.harness.plan import Plan, SubQuestion
from bist_harness.harness.planned import check_planned_call
from bist_harness.wsp.incomplete import (
    COUNTER,
    DEFECTS,
    TARGETS,
    incomplete_review,
    turn_findings,
)
from bist_harness.wsp.practice import TurnPrompt

PATTERN = "RUN_PATTERN_AND_REVERSAL_ANALYSIS"
BACKTEST = "RUN_BACKTEST"
TODAY = "2026-11-28"
P = {"label": "a", "start": "2025-01-01", "end": "2025-12-31"}
DAYS = pd.bdate_range("2024-06-01", "2025-12-31")
EV = SubQuestion("S1", "olaylar?", "EVENTS", ("ASELS",), (P,))
PAT = SubQuestion("S2", "desen?", "PATTERN", ("ASELS",), (P,))
BT = SubQuestion("S3", "kural?", "BACKTEST", ("ASELS",), (P,))
PLAN = Plan((EV, PAT, BT))


def _frame() -> pd.DataFrame:
    n = len(DAYS)
    close = pd.Series(50 + 10 * np.sin(np.arange(n) / 9), index=DAYS)
    frame = pd.DataFrame(index=DAYS)
    frame["CLOSE"] = close
    frame["LOW"] = close - 1
    frame["RSI_14"] = 50 + 25 * np.sin(np.arange(n) / 7)
    frame["BB_LOWER"] = close - 6
    return frame


FRAME = _frame()


def frames(ticker, start, end):
    return FRAME if ticker == "ASELS" else None


def no_frames(ticker, start, end):
    return None


def _prompt(sub=EV, state=PATTERN, plan=PLAN):
    return TurnPrompt(
        record_id=f"D1:{state}:{sub.id}",
        kind="tool",
        messages=[{"role": "user", "content": "soru"}],
        tools=[],
        reference={
            "state": state,
            "question": "soru",
            "plan": json.loads(json.dumps(plan.to_dict())),
            "intent": {"scenario": "TECHNICAL_REVERSAL", "ticker": "ASELS"},
            "sub_id": sub.id,
            "kind": sub.kind,
            "today": TODAY,
        },
    )


RSI_LOW = {"series": "RSI_14", "op": "<", "value": 30}


def _scan(*conditions, **overrides):
    arguments = {
        "ticker": "ASELS",
        "periods": [P],
        "conditions": list(conditions) or [RSI_LOW],
        "match": "ALL",
        "forward_days": [5],
        **overrides,
    }
    return {"name": "scan_events", "arguments": arguments}


def _backtest(**overrides):
    arguments = {
        "ticker": "ASELS",
        "periods": [P],
        "conditions": [RSI_LOW],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": 10,
        **overrides,
    }
    return {"name": "backtest_rule", "arguments": arguments}


def _other():
    return {
        "name": "detect_reversal_events",
        "arguments": {"ticker": "ASELS", "start": "2025-01-01", "end": "2025-12-31"},
    }


def _reply(*calls):
    return {"tool_calls": [{"function": c} for c in calls]}


def test_names():
    assert DEFECTS == ("invalid", "no_call", "unevaluable")
    assert COUNTER == ("unparsed", "degenerate", "flattened_or", "wrong_tool")
    assert TARGETS == {PATTERN: ("EVENTS", "scan_events"), BACKTEST: ("BACKTEST", "backtest_rule")}


def test_valid_scan_is_clean():
    assert turn_findings(_prompt(), _reply(_scan()), frames) == (set(), set())


def test_rejected_scan_is_invalid():
    defects, counter = turn_findings(_prompt(), _reply(_scan(ticker="THYAO")), frames)
    assert defects == {"invalid"}
    assert counter == set()


def test_events_sub_without_a_call_is_no_call():
    assert turn_findings(_prompt(), "Bu soruda olay yok.", frames) == ({"no_call"}, set())


def test_backtest_sub_without_a_call_is_no_call():
    assert turn_findings(_prompt(BT, BACKTEST), "", frames) == ({"no_call"}, set())


def test_pattern_sub_without_a_call_is_not_a_defect():
    assert turn_findings(_prompt(PAT), "", frames) == (set(), set())


def test_valid_call_on_missing_data_is_unevaluable():
    assert turn_findings(_prompt(), _reply(_scan()), no_frames) == ({"unevaluable"}, set())


def test_degenerate_valid_call_is_counter_evidence_not_defect():
    call = _scan({"series": "BB_LOWER", "op": "<=", "value_series": "CLOSE"})
    assert turn_findings(_prompt(), _reply(call), frames) == (set(), {"degenerate"})


def test_events_sub_answered_with_another_tool_is_wrong_tool():
    assert turn_findings(_prompt(), _reply(_other()), frames) == (set(), {"wrong_tool"})


def test_unparsed_reply_is_counter_evidence():
    broken = '<tool_call>\n{"name": "scan_events", "arguments": {"ticker": '
    assert turn_findings(_prompt(), broken, frames) == (set(), {"unparsed"})


def test_null_arguments_are_dropped_like_the_harness():
    """The harness drops null values (an omitted optional argument) before its check."""
    assert turn_findings(_prompt(), _reply(_scan(split=None)), frames) == (set(), set())


def test_analysis_id_in_a_call_is_judged_like_the_harness():
    """The planned schema has no analysis_id: the harness rejects it, so does the detector."""
    call = _scan(analysis_id="AN-9")
    defects, _ = turn_findings(_prompt(), _reply(call), frames)
    assert defects == {"invalid"}


def test_one_rejected_call_makes_the_turn_defective_once():
    reply = _reply(_scan(), _scan(ticker="THYAO"))
    review = incomplete_review([_prompt()], [reply], frames)
    assert review.defective_turns == 1
    assert review.by_defect == {"invalid": 1}
    assert review.calls == 2


def test_other_tool_on_a_pattern_sub_is_neither_defect_nor_escape():
    assert turn_findings(_prompt(PAT), _reply(_other()), frames) == (set(), set())


def test_invalid_is_exactly_what_check_planned_call_rejects():
    calls = [
        _scan(),
        _scan(ticker="THYAO"),
        _scan(periods=[{"label": "a", "start": "2025-01-01", "end": "2027-01-01"}]),
        _scan(conditions="RSI_14 < 30"),
        _backtest(),
        _backtest(hold_days=None),
    ]
    intent = SimpleNamespace(ticker="ASELS", sector=None)
    for call in calls:
        state, sub = (BACKTEST, BT) if call["name"] == "backtest_rule" else (PATTERN, EV)
        arguments = {k: v for k, v in call["arguments"].items() if v is not None}
        rejected = check_planned_call(
            state,
            call["name"],
            arguments,
            PLAN,
            intent,
            analysis_id="",
            today=TODAY,
            sub=sub,
        )
        defects, _ = turn_findings(_prompt(sub, state), _reply(call), frames)
        assert ("invalid" in defects) == (rejected is not None), call


def test_review_counts_turns_once_and_is_json_ready():
    review = incomplete_review(
        [_prompt(), _prompt(PAT), _prompt(BT, BACKTEST), _prompt()],
        [
            _reply(_scan(ticker="THYAO")),
            "",
            "",
            _reply(_other()),
        ],
        frames,
    )
    data = json.loads(json.dumps(review.to_dict()))
    assert data["turns"] == 4
    assert data["target_turns"] == 3
    assert data["defective_turns"] == 2
    assert data["by_defect"] == {"invalid": 1, "no_call": 1}
    assert data["counter"] == {"wrong_tool": 1}
    assert data["counter_total"] == 1
    assert data["defective_ids"] == [
        f"D1:{PATTERN}:S1",
        f"D1:{BACKTEST}:S3",
    ]
    assert data["counter_ids"] == [f"D1:{PATTERN}:S1"]


def test_prompt_without_plan_asks_for_a_rebuild():
    old = TurnPrompt("D1:x:S1", "tool", [], [], {"state": PATTERN, "question": "soru"})
    with pytest.raises(ValueError, match="wsp3_prompts.py"):
        turn_findings(old, "", frames)


def test_review_wants_one_output_per_prompt():
    with pytest.raises(ValueError, match="one output per prompt"):
        incomplete_review([_prompt()], [], frames)


def _with_original(prompt, *calls):
    original = [{"tool": c["name"], "arguments": c["arguments"], "state": PATTERN} for c in calls]
    return TurnPrompt(
        prompt.record_id,
        prompt.kind,
        prompt.messages,
        prompt.tools,
        {**prompt.reference, "original_calls": original},
    )


def test_proxy_fidelity_counts_same_tool_and_same_conditions():
    from bist_harness.wsp.incomplete import proxy_fidelity

    high = {"series": "RSI_14", "op": ">", "value": 70}
    prompts = [_with_original(_prompt(), _scan(RSI_LOW)), _with_original(_prompt(), _scan(high))]
    outputs = [_reply(_scan(RSI_LOW)), _reply(_scan(RSI_LOW))]
    assert proxy_fidelity(prompts, outputs) == {"n": 2, "same_tool": 2, "same_conditions": 1}

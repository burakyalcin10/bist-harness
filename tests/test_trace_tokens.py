"""Token breakdown per model call and per tool."""

import copy

from bist_harness.harness.trace_tokens import token_summary


def _ts(sec: str) -> str:
    return f"2026-11-29T19:02:{sec}+00:00"


def _call(t_end, prompt, completion, chose=()):
    return {
        "t_start": _ts("19.000"),
        "t_end": _ts(t_end),
        "tokens": {"prompt": prompt, "completion": completion},
        "response": {"tool_calls": [{"name": n} for n in chose]},
    }


def _export(calls, tool_calls, events):
    return {"calls": calls, "tool_calls": tool_calls, "timestamps": {"events": events}}


_STATES = [
    ("START", "20.581"),
    ("SELECT_UNIVERSE", "20.596"),
    ("LOAD_MARKET_DATA", "22.566"),
    ("CHECK_DATA_QUALITY", "22.598"),
    ("CALCULATE_TECHNICALS", "24.682"),
    ("BUILD_EVIDENCE", "24.698"),
    ("RISK_GATE", "24.735"),
    ("GENERATE_EXPLANATION", "27.498"),
    ("HUMAN_REVIEW", "27.498"),
    ("LOG_AND_CLOSE", "27.498"),
]


def _events():
    return [{"kind": "state", "t": _ts(t), "state": s} for s, t in _STATES]


def _tools():
    rows = [
        (1, "LOAD_MARKET_DATA", "get_stock_history", "model"),
        (2, "LOAD_MARKET_DATA", "get_index_history", "model"),
        (3, "CHECK_DATA_QUALITY", "check_data_quality", "harness"),
        (4, "CALCULATE_TECHNICALS", "calculate_indicators", "model"),
        (5, "CALCULATE_TECHNICALS", "find_support_resistance", "model"),
        (6, "BUILD_EVIDENCE", "build_evidence_bundle", "harness"),
        (7, "RISK_GATE", "check_data_quality", "harness"),
    ]
    return [{"seq": a, "state": b, "tool": c, "source": d} for a, b, c, d in rows]


def _calls():
    return [
        _call("20.576", 198, 43),
        _call("22.427", 617, 138, ["get_stock_history", "get_index_history"]),
        _call("24.604", 734, 151, ["calculate_indicators", "find_support_resistance"]),
        _call("27.498", 466, 232),
    ]


def _summary(calls=None, tools=None, events=None):
    return token_summary(
        _export(
            _calls() if calls is None else calls,
            _tools() if tools is None else tools,
            _events() if events is None else events,
        )
    )


def test_calls_map_to_the_state_that_follows_them():
    s = _summary()
    assert [c["state"] for c in s["calls"]] == [
        "START",
        "LOAD_MARKET_DATA",
        "CALCULATE_TECHNICALS",
        "GENERATE_EXPLANATION",
    ]
    assert s["calls"][1]["total"] == 755
    assert s["calls"][1]["tools"] == ["get_stock_history", "get_index_history"]


def test_totals():
    assert _summary()["totals"] == {
        "prompt": 2015,
        "completion": 564,
        "total": 2579,
        "calls": 4,
        "complete": True,
    }


def test_tools_get_the_tokens_of_the_call_that_chose_them():
    tools = {t["seq"]: t for t in _summary()["tools"]}
    assert (tools[1]["call"], tools[1]["tokens"], tools[1]["shared_with"]) == (2, 755, 1)
    assert (tools[4]["call"], tools[4]["tokens"], tools[4]["shared_with"]) == (3, 885, 1)
    for seq in (3, 6):
        t = tools[seq]
        assert t["source"] == "harness"
        assert t["tokens"] == 0
        assert t["call"] is None
        assert t["shared_with"] == 0


def test_unmatched_model_tool_has_no_tokens():
    tools = _tools() + [{"seq": 8, "state": "RISK_GATE", "tool": "mystery", "source": "model"}]
    t = _summary(tools=tools)["tools"][-1]
    assert t["call"] is None and t["tokens"] is None


def test_missing_counts_mark_the_total_incomplete():
    calls = _calls()
    calls[1] = copy.deepcopy(calls[1])
    calls[1]["tokens"] = {"prompt": 617, "completion": None}
    s = _summary(calls=calls)
    assert s["calls"][1]["total"] is None
    t = s["totals"]
    assert (t["prompt"], t["completion"], t["total"], t["complete"]) == (
        2015,
        426,
        2441,
        False,
    )


def test_error_call_has_no_tokens_and_keeps_the_error():
    calls = _calls()
    calls[1] = {
        "t_start": _ts("19.000"),
        "t_end": _ts("22.427"),
        "error": "ReadTimeout: x",
    }
    s = _summary(calls=calls)
    row = s["calls"][1]
    assert row["prompt"] is None and row["total"] is None
    assert row["error"] == "ReadTimeout: x"
    assert row["state"] == "LOAD_MARKET_DATA"
    assert s["totals"]["complete"] is False


def test_call_after_the_last_state_takes_the_last_state():
    s = _summary(calls=[_call("59.000", 1, 2)])
    assert s["calls"][0]["state"] == "LOG_AND_CLOSE"


def test_no_state_events_gives_none():
    s = _summary(events=[])
    assert all(c["state"] is None for c in s["calls"])


def test_no_calls_key_is_none():
    assert token_summary({}) is None


def test_zero_calls():
    s = token_summary({"calls": []})
    assert s["totals"] == {
        "prompt": 0,
        "completion": 0,
        "total": 0,
        "calls": 0,
        "complete": True,
    }


def test_repeated_tool_names_match_in_order():
    calls = [
        _call("20.576", 10, 5, ["get_stock_history"]),
        _call("22.427", 20, 5, ["get_stock_history"]),
    ]
    tools = [
        {"seq": 1, "state": "LOAD_MARKET_DATA", "tool": "get_stock_history", "source": "model"},
        {"seq": 2, "state": "LOAD_MARKET_DATA", "tool": "get_stock_history", "source": "model"},
    ]
    rows = _summary(calls=calls, tools=tools)["tools"]
    assert [r["call"] for r in rows] == [1, 2]


def test_error_call_with_counts_is_still_incomplete():
    calls = _calls()
    calls[0] = {**calls[0], "error": "ReadTimeout: x"}
    s = _summary(calls=calls)
    assert s["totals"]["complete"] is False
    assert s["calls"][0]["error"] == "ReadTimeout: x"


def test_tolerates_none_tokens_none_response_and_missing_seq():
    calls = [{"t_end": _ts("20.000"), "tokens": None, "response": None}]
    tools = [{"state": "START", "tool": "x", "source": "model"}]
    s = _summary(calls=calls, tools=tools)
    assert s["calls"][0]["total"] is None
    assert s["tools"][0]["tokens"] is None


def test_non_list_tool_calls_means_no_chosen_tools():
    calls = [
        {
            "t_end": _ts("20.000"),
            "tokens": {"prompt": 1, "completion": 2},
            "response": {"tool_calls": 5},
        }
    ]
    s = token_summary({"calls": calls})
    assert s["calls"][0]["tools"] == [] and s["calls"][0]["total"] == 3


def test_non_list_calls_is_no_data():
    # a corrupt row whose ``calls`` is not a list is treated as no data (None), never a raise
    assert token_summary({"calls": 5}) is None

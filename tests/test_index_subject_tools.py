"""Part A of the 30 Nov design, on the seeded golden snapshot: the price-series tools take an
index code, the quality check covers it, and the weekday question about BIST 100 runs to a
real outcome with the model's own tool calls."""

from __future__ import annotations

import dataclasses
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from bist_harness.harness import machine, session
from bist_harness.harness.actions import eligible_actions
from bist_harness.harness.intent import DEFAULT_PERIOD_DAYS
from bist_harness.mcp_server import server as srv

from .test_machine import ScriptedClient, call, intent, record_of, visited
from .test_machine_integration import golden_data, real_tools  # noqa: F401 (autouse fixture)

TODAY = "2026-11-17"
PERIOD = {"start": "2025-01-02", "end": "2025-06-30"}
WEEKDAY_QUESTION = (
    "Test weekday effects in BIST 100 daily returns. Compare mean and median returns, "
    "volatility and positive-return frequency for each weekday; Cite data dates and "
    "Evidence IDs; no investment advice."
)

TICKER_TOOLS = {
    "get_stock_history": {},
    "calculate_indicators": {"indicators": []},
    "find_support_resistance": {},
    "detect_reversal_events": {"event_type": "BOLLINGER_LOWER_TOUCH", "forward_days": 5},
    "test_weekday_pattern": {"pattern": "WEEKDAY_MEANS"},
}


@pytest.mark.parametrize("tool", sorted(TICKER_TOOLS))
@pytest.mark.parametrize("code", ["XU100", "xu030"])
def test_a_price_series_tool_accepts_an_index_code(tool, code):
    output = getattr(srv, tool)(ticker=code, **PERIOD, **TICKER_TOOLS[tool])
    assert "error" not in output, output
    assert output["ticker"] == code.upper()
    assert output["snapshot_id"] and output["result_id"]


@pytest.mark.parametrize("tool", sorted(TICKER_TOOLS))
@pytest.mark.parametrize("code", ["ZZZZ", "XU999", "AAPL"])
def test_a_price_series_tool_still_rejects_an_unknown_symbol(tool, code):
    output = getattr(srv, tool)(ticker=code, **PERIOD, **TICKER_TOOLS[tool])
    assert output["error"]["code"] == "UNKNOWN_TICKER"


def test_an_index_held_by_the_list_but_not_by_the_snapshot_is_data_unavailable():
    output = srv.get_stock_history(ticker="XBANK", **PERIOD)  # the golden data has no XBANK
    assert output["error"]["code"] == "DATA_UNAVAILABLE"


def test_tools_that_need_a_stock_still_reject_an_index():
    assert srv.get_fundamental_metrics("XU100", PERIOD["end"])["error"]["code"] == (
        "UNKNOWN_TICKER"
    )
    backtest = srv.run_backtest("A_TECHNICAL", ["XU100"], **PERIOD)
    assert backtest["error"]["code"] == "UNKNOWN_TICKER"


def test_the_index_tool_is_unchanged():
    assert "error" not in srv.get_index_history("XU100", **PERIOD)
    assert srv.get_index_history("ASELS", **PERIOD)["error"]["code"] == "UNKNOWN_INDEX"


def test_the_quality_check_covers_an_index_series_the_analysis_used():
    analysis = session.new_analysis("q", model="fake")
    analysis.tool_calls.append(
        session.ToolCallRecord(
            1, "LOAD_MARKET_DATA", "get_stock_history", {"ticker": "XU100", **PERIOD}, {}, "r1"
        )
    )
    session._LIVE[analysis.analysis_id] = analysis
    output = srv.check_data_quality(analysis.analysis_id)
    assert {"ticker": "XU100", "as_of": PERIOD["end"]} == {
        k: output["checked"][0][k] for k in ("ticker", "as_of")
    }
    assert output["checked"][0]["rows"] > 0
    assert output["status"] != "HARD_BLOCK"


# --- the weekday question, end to end, the model making the calls -------------------------
def labelled_explanation(analysis, client, evidence, gate):
    """The first eligible label with a plain text (the explanation model is not under test)."""
    eligible = eligible_actions(analysis, evidence, gate)
    return SimpleNamespace(
        action=eligible[0], text="Weekday returns of XU100 are summarised in the evidence."
    )


def test_the_bist_100_weekday_question_runs_on_xu100_with_the_models_calls():
    end = TODAY
    start = date.fromisoformat(TODAY) - timedelta(days=DEFAULT_PERIOD_DAYS["CALENDAR_PATTERN"])
    period = {"start": start.isoformat(), "end": end}
    client = ScriptedClient(
        intent(scenario="CALENDAR_PATTERN", ticker=None, start=None, end=None),
        [call("get_index_history", index="XU100", **period)],
        [call("test_weekday_pattern", ticker="XU100", pattern="WEEKDAY_MEANS", **period)],
    )
    analysis = machine.run_analysis(
        WEEKDAY_QUESTION,
        client,
        call_tool=real_tools,
        today=TODAY,
        explain_fn=labelled_explanation,
    )
    assert analysis.intent["ticker"] == "XU100"
    assert analysis.intent["grounded"]["ticker"] == [None, "XU100"]
    assert analysis.outcome != machine.ANALYSIS_UNSAFE
    assert analysis.gate_status in ("PASS", "PASS_WITH_WARNINGS")
    # the model made the calls; the harness did not fall back
    model = [(c.state, c.tool, c.arguments) for c in analysis.tool_calls if c.source == "model"]
    assert (
        "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        "test_weekday_pattern",
        {"ticker": "XU100", "pattern": "WEEKDAY_MEANS", **period},
    ) in model
    assert all(c.allowed for c in analysis.tool_calls if c.source == "model")
    assert record_of(analysis, "RUN_PATTERN_AND_REVERSAL_ANALYSIS").detail["fallback"] is False
    weekday = next(c for c in analysis.tool_calls if c.tool == "test_weekday_pattern")
    assert "error" not in weekday.output
    # an index run has no strategy backtest; the answer says why
    assert "RUN_BACKTEST" not in visited(analysis)
    assert "PREVIEW_STRATEGIES" not in visited(analysis)
    assert not any(c.tool == "run_backtest" for c in analysis.tool_calls)
    assert {"CHECK_DATA_QUALITY", "RISK_GATE", "LOG_AND_CLOSE"} <= set(visited(analysis))
    assert analysis.outcome in ("REJECT_SIGNAL", "HOLD", "WATCH", "INVESTIGATE")
    assert machine.INDEX_NO_BACKTEST["en"] in analysis.answer
    # the prompt of the tool state carried the index code
    pattern_turn = client.tool_turns()[-1]["messages"][0]["content"]
    assert "ticker=XU100" in pattern_turn


def test_an_index_run_is_never_offered_a_candidate_label():
    client = ScriptedClient(
        intent(scenario="TECHNICAL_REVERSAL", ticker="XU100", **PERIOD),
        [call("get_stock_history", ticker="XU100", **PERIOD)],
        [call("calculate_indicators", ticker="XU100", **PERIOD, indicators=[])],
        [
            call(
                "detect_reversal_events",
                ticker="XU100",
                **PERIOD,
                event_type="BOLLINGER_LOWER_TOUCH",
                forward_days=5,
            )
        ],
    )
    seen: list[tuple[str, ...]] = []
    as_stock: list[tuple[str, ...]] = []

    def explain(analysis, client, evidence, gate):
        seen.append(eligible_actions(analysis, evidence, gate))
        # the same evidence read as a stock run: its missing backtest leaves INVESTIGATE only
        stock = dataclasses.replace(analysis, intent={**analysis.intent, "ticker": "ASELS"})
        as_stock.append(eligible_actions(stock, evidence, gate))
        return labelled_explanation(analysis, client, evidence, gate)

    analysis = machine.run_analysis(
        "How did XU100 behave after lower Bollinger band touches from 2025-01-02 to 2025-06-30?",
        client,
        call_tool=real_tools,
        today=TODAY,
        explain_fn=explain,
    )
    assert analysis.outcome != machine.ANALYSIS_UNSAFE
    # complete evidence without a backtest: the base labels, never a candidate
    assert seen == [("HOLD", "WATCH", "INVESTIGATE")]
    assert as_stock == [("INVESTIGATE",)]
    # the trace says why the backtest did not run
    assert record_of(analysis, "START").detail["index_subject"] is True
    for state in ("PREVIEW_STRATEGIES", "RUN_BACKTEST"):
        record = record_of(analysis, state)
        assert record.status == "NOT_APPLICABLE"
        assert record.detail == {"reason": "NO_BACKTEST_ON_INDEX"}


def test_a_stock_run_records_no_index_subject():
    client = ScriptedClient(
        intent(scenario="PRICE_SUMMARY", ticker="ASELS", **PERIOD),
        [call("get_stock_history", ticker="ASELS", **PERIOD)],
        [call("calculate_indicators", ticker="ASELS", **PERIOD, indicators=[])],
    )
    analysis = machine.run_analysis(
        "How did ASELS trade from 2025-01-02 to 2025-06-30?",
        client,
        call_tool=real_tools,
        today=TODAY,
        explain_fn=labelled_explanation,
    )
    assert "index_subject" not in record_of(analysis, "START").detail
    assert record_of(analysis, "RUN_BACKTEST").detail == {}


@pytest.mark.parametrize(
    ("question", "noted"),
    [
        (WEEKDAY_QUESTION, True),  # it asks for volatility
        ("Test weekday effects in BIST 100 daily returns.", False),
    ],
)
def test_a_weekday_answer_says_volatility_is_not_computed_when_asked(question, noted):
    end = TODAY
    start = date.fromisoformat(TODAY) - timedelta(days=DEFAULT_PERIOD_DAYS["CALENDAR_PATTERN"])
    period = {"start": start.isoformat(), "end": end}
    client = ScriptedClient(
        intent(scenario="CALENDAR_PATTERN", ticker=None, start=None, end=None),
        [call("get_index_history", index="XU100", **period)],
        [call("test_weekday_pattern", ticker="XU100", pattern="WEEKDAY_MEANS", **period)],
    )
    analysis = machine.run_analysis(
        question, client, call_tool=real_tools, today=TODAY, explain_fn=labelled_explanation
    )
    assert (machine.WEEKDAY_VOLATILITY_NOTE["en"] in analysis.answer) is noted

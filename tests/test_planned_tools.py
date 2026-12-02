"""The planned path's MCP tools over the shared engine (design 2026-12-02 §5)."""

import pytest

from bist_harness.mcp_server import server as srv

from .synth import ohlcv

P = [{"label": "a", "start": "2021-01-01", "end": "2021-12-31"}]
TWO = [
    {"label": "in", "start": "2021-01-01", "end": "2021-12-31"},
    {"label": "out", "start": "2022-01-01", "end": "2022-06-30"},
]
RSI40 = {"series": "RSI_14", "op": "<", "value": 40}


@pytest.fixture(autouse=True)
def offline_history(monkeypatch):
    frame = ohlcv(1200, 4)
    monkeypatch.setattr(srv, "load_history", lambda ticker: frame)
    return frame


CALLS = [
    ("window_stats", {"tickers": ["ASELS", "THYAO"], "periods": P, "measures": ["RETURN"]}),
    (
        "indicator_values",
        {"ticker": "ASELS", "periods": P, "at": "PERIOD_END", "fields": ["RSI_14"]},
    ),
    (
        "scan_events",
        {
            "ticker": "ASELS",
            "periods": TWO,
            "conditions": [RSI40],
            "match": "ALL",
            "forward_days": [5, 20],
        },
    ),
    (
        "backtest_rule",
        {
            "ticker": "ASELS",
            "periods": TWO,
            "conditions": [RSI40],
            "match": "ALL",
            "entry": "NEXT_OPEN",
            "hold_days": 10,
        },
    ),
    ("find_squeezes", {"ticker": "ASELS", "start": "2021-01-01", "end": "2022-06-30"}),
    (
        "find_divergences",
        {"ticker": "ASELS", "start": "2021-01-01", "end": "2022-06-30", "side": "BEARISH"},
    ),
]


@pytest.mark.parametrize(("name", "arguments"), CALLS)
def test_tool_runs_with_result_id_definition_and_snapshot(name, arguments):
    out = getattr(srv, name)(**arguments)
    assert "error" not in out, out
    assert len(out["result_id"]) == 12
    assert out["snapshot_id"] == "test-snapshot"
    assert out["definition"]
    assert getattr(srv, name)(**arguments)["result_id"] == out["result_id"]


def test_unknown_ticker_and_invalid_rule_are_errors():
    out = srv.scan_events("NOPE", P, [RSI40], "ALL", [5])
    assert out["error"]["code"] == "UNKNOWN_TICKER"
    out = srv.backtest_rule("ASELS", P, [], "ALL", "NEXT_OPEN", 10)
    assert out["error"]["code"] == "INVALID_ARGUMENT"
    out = srv.backtest_rule("ASELS", P, [{"series": "RSI_14", "op": "<"}], "ALL", "NEXT_OPEN", 10)
    assert "exactly one of value" in out["error"]["message"]


def test_index_code_is_accepted():
    out = srv.window_stats(["XU100"], P, ["RETURN", "MAX_DRAWDOWN"])
    assert "error" not in out, out
    assert out["results"][0]["ticker"] == "XU100"


def test_existing_reversal_call_is_unchanged_and_twenty_days_works():
    five = srv.detect_reversal_events("ASELS", "2021-01-01", "2021-12-31", "BOLLINGER_LOWER_TOUCH")
    assert five["forward_days"] == 5
    twenty = srv.detect_reversal_events(
        "ASELS", "2021-01-01", "2021-12-31", "BOLLINGER_LOWER_TOUCH", forward_days=20
    )
    assert "error" not in twenty and twenty["forward_days"] == 20


def test_quality_check_reads_planned_tickers_and_periods():
    assert srv._tool_tickers({"tickers": ["ASELS"], "compare_with": ["XU100"]}) == [
        "ASELS",
        "XU100",
    ]
    assert srv._periods_end({"periods": TWO}) == "2022-06-30"

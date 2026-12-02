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
    (
        "scan_events",
        {
            "ticker": "ASELS",
            "periods": P,
            "conditions": [RSI40],
            "match": "ALL",
            "forward_days": [5, 20],
            "success": "DOWN",
            "split": {"ticker": "XU100", "close_above": "SMA_200"},
        },
    ),
    (
        "laggard_catchup",
        {
            "benchmark": "XBANK",
            "market": "XU100",
            "start": "2021-01-01",
            "end": "2022-06-30",
            "lookback_days": 60,
            "forward_days": [20, 60],
        },
    ),
    ("indicator_agreement", {"ticker": "ASELS", "start": "2021-01-01", "end": "2022-06-30"}),
    (
        "indicator_agreement",
        {
            "ticker": "ASELS",
            "start": "2021-01-01",
            "end": "2022-06-30",
            "indicators": ["RSI", "BB"],
            "rsi_mode": "EXTREMES",
            "forward_days": [5],
        },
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


def test_scan_events_split_reports_groups_and_rule():
    out = srv.scan_events(
        "ASELS",
        P,
        [RSI40],
        "ALL",
        [5],
        split={"ticker": "XU100", "close_above": "SMA_200"},
    )
    assert "error" not in out, out
    assert out["split"] == "XU100 CLOSE > SMA_200"
    assert [g["holds"] for g in out["periods"][0]["groups"]][:2] == [True, False]


def test_scan_events_split_errors():
    bad = {"ticker": "NOPE", "close_above": "SMA_200"}
    out = srv.scan_events("ASELS", P, [RSI40], "ALL", [5], split=bad)
    assert out["error"]["code"] == "UNKNOWN_TICKER"
    missing = {"ticker": "XU100"}
    out = srv.scan_events("ASELS", P, [RSI40], "ALL", [5], split=missing)
    assert out["error"]["code"] == "INVALID_ARGUMENT"
    odd = {"ticker": "XU100", "close_above": "RSI_14"}
    out = srv.scan_events("ASELS", P, [RSI40], "ALL", [5], split=odd)
    assert out["error"]["code"] == "INVALID_ARGUMENT"


def test_laggard_catchup_resolves_the_sector_from_its_index():
    out = srv.laggard_catchup(
        start="2021-01-01", end="2022-06-30", forward_days=[20], benchmark="XBANK"
    )
    assert "error" not in out, out
    assert out["sector"] == "Banking"
    assert out["members"][0] == "AKBNK"
    assert set(out["reference_members"]) == {"GARAN", "ISCTR", "YKBNK", "HALKB", "VAKBN"}


def test_laggard_catchup_by_sector_name_uses_the_member_median():
    out = srv.laggard_catchup(
        start="2021-01-01", end="2022-06-30", forward_days=[20], sector="bankacılık"
    )
    assert "error" not in out, out
    assert out["benchmark"] == "SECTOR_MEDIAN"


def test_laggard_catchup_errors():
    out = srv.laggard_catchup(start="2021-01-01", end="2022-06-30", forward_days=[20])
    assert out["error"]["code"] == "INVALID_ARGUMENT"
    out = srv.laggard_catchup(
        start="2021-01-01", end="2022-06-30", forward_days=[20], sector="uzay"
    )
    assert out["error"]["code"] == "UNKNOWN_SECTOR"
    out = srv.laggard_catchup(
        start="2021-01-01", end="2022-06-30", forward_days=[20], benchmark="ASELS"
    )
    assert out["error"]["code"] == "UNKNOWN_INDEX"


G19_CALLS = [
    ("seasonality", {"ticker": "ASELS", "start": "2021-01-01", "end": "2022-06-30"}),
    (
        "return_distribution",
        {
            "ticker": "ASELS",
            "start": "2021-01-01",
            "end": "2022-06-30",
            "confidence": [95, 99],
            "exclude_days": [5, 10],
        },
    ),
    (
        "correlation",
        {"tickers": ["ASELS", "XU100"], "start": "2021-01-01", "end": "2022-06-30"},
    ),
    (
        "backtest_rule",
        {
            "ticker": "ASELS",
            "periods": TWO,
            "conditions": [{"series": "CLOSE", "op": ">", "value_series": "CHANNEL_HIGH_20"}],
            "match": "ALL",
            "entry": "NEXT_OPEN",
            "hold_days": 120,
            "exit_conditions": [{"series": "CLOSE", "op": "<", "value_series": "CHANNEL_LOW_10"}],
        },
    ),
]
CALLS += G19_CALLS


def test_backtest_rule_long_hold_needs_exit_conditions():
    rule = dict(G19_CALLS[3][1])
    rule.pop("exit_conditions")
    out = srv.backtest_rule(**rule)
    assert out["error"]["code"] == "INVALID_ARGUMENT"
    assert "hold_days" in out["error"]["message"]


def test_correlation_weekly_and_unknown_ticker():
    out = srv.correlation(["ASELS", "THYAO", "XU100"], "2021-01-01", "2022-06-30", "WEEKLY")
    assert "error" not in out, out
    assert len(out["pairs"]) == 3
    out = srv.correlation(["ASELS", "NOPE"], "2021-01-01", "2022-06-30")
    assert out["error"]["code"] == "UNKNOWN_TICKER"


def test_scan_events_accepts_a_daily_return_condition():
    up = {"series": "RETURN_1D", "op": ">", "value": 0}
    out = srv.scan_events("ASELS", P, [up], "ALL", [5])
    assert "error" not in out, out
    assert out["periods"][0]["event_days"] > 0


def test_window_stats_window_days_enters_the_id_only_when_given():
    plain = srv.window_stats(["ASELS"], P, ["RETURN"])
    assert "window_days" not in plain
    best = srv.window_stats(["ASELS"], P, ["BEST_WINDOW"], window_days=40)
    assert "error" not in best, best
    assert best["window_days"] == 40
    assert best["results"][0]["best_window"]["trading_days"] == 40
    assert best["result_id"] != srv.window_stats(["ASELS"], P, ["BEST_WINDOW"])["result_id"]


def test_scan_events_free_horizons_and_none_past_the_data():
    late = [{"label": "a", "start": "2024-03-01", "end": "2024-08-07"}]  # synth data ends here
    out = srv.scan_events(
        "ASELS", late, [{"series": "RETURN_1D", "op": ">", "value": 0}], "ALL", [40, 120]
    )
    assert "error" not in out, out
    episode = out["periods"][0]["episodes"][-1]
    assert set(episode["forward"]) == {"40", "120"}
    assert episode["forward"]["120"] is None


def test_backtest_rule_exit_timing_enters_the_id_only_when_given():
    rule = {
        "ticker": "ASELS",
        "periods": TWO,
        "conditions": [{"series": "CLOSE", "op": ">", "value_series": "CHANNEL_HIGH_20"}],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": 100,
        "exit_conditions": [{"series": "CLOSE", "op": "<", "value_series": "CHANNEL_LOW_10"}],
    }
    plain = srv.backtest_rule(**rule)
    assert "exit_timing" not in plain
    late = srv.backtest_rule(**rule, exit_timing="NEXT_OPEN")
    assert "error" not in late, late
    assert late["exit_timing"] == "NEXT_OPEN"
    assert late["result_id"] != plain["result_id"]

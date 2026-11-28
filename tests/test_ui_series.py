"""The display-only series builder (ui/series.py): synthetic bars, no snapshot, no model."""

from __future__ import annotations

import pandas as pd
import pytest

from bist_harness.harness import session
from bist_harness.tools import events
from bist_harness.tools.indicators import add_all_indicators
from bist_harness.ui import series

from .synth import ohlcv

TODAY = "2026-11-28"


@pytest.fixture(autouse=True)
def bars(monkeypatch):
    """Every symbol gets its own seeded walk from 2020-01-02 (1500 business days, to 2025)."""
    frames = {}

    def history(symbol):
        if symbol not in frames:
            frames[symbol] = ohlcv(1500, seed=sum(map(ord, symbol)))
        return frames[symbol]

    monkeypatch.setattr(series, "_history", history)
    monkeypatch.setattr(series, "_snapshot_id", lambda: "snap-test")
    return history


def analysis(scenario, calls=(), *, language="en", today=None, **intent):
    a = session.Analysis(
        analysis_id="AN-series00001",
        question="q",
        created_at="t",
        model="m",
        snapshot_id="snap-test",
        adjustments_id="adj",
        intent={"scenario": scenario, "language": language, **intent},
        today=today,
    )
    for tool, args, output in calls:
        session.record_call(a, state="X", tool=tool, arguments=args, output=output)
    return a


def reversal_call(
    history, start="2024-06-01", end="2024-12-31", event_type="BOLLINGER_LOWER_TOUCH"
):
    frame = add_all_indicators(history)
    mask = events.counted_mask(frame, event_type, "BULLISH")
    inside = mask & (frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end))
    args = {
        "ticker": "THYAO",
        "start": start,
        "end": end,
        "event_type": event_type,
        "forward_days": 5,
        "direction": "BULLISH",
    }
    out = {**args, "event_count": int(inside.sum()), "pending_events": 0, "result_id": "r1"}
    return ("detect_reversal_events", args, out), list(frame.index[inside])


def test_reversal_series_has_bands_markers_and_provenance(bars):
    call, days = reversal_call(bars("THYAO"))
    assert days, "the synthetic walk must touch the band"
    got = series.build_series(analysis("TECHNICAL_REVERSAL", [call]), today=TODAY)
    assert got["variant"] == "bollinger"
    assert [line["key"] for line in got["lines"]] == [
        "close",
        "bb_upper",
        "bb_middle",
        "bb_lower",
    ]
    assert got["provenance"] == "Data: price snapshot snap-test"
    assert [m["date"] for m in got["markers"]] == [str(d.date()) for d in days]
    assert got["rsi"] is not None and len(got["rsi"]) == len(got["dates"])
    # the bands are the tool's own numbers
    frame = add_all_indicators(bars("THYAO"))
    last = got["lines"][1]["values"][-1]
    assert last == round(float(frame.loc[got["last_date"], "BB_Upper"]), 2)


def test_the_provenance_shows_both_snapshots_when_they_differ(bars, monkeypatch):
    call, _ = reversal_call(bars("THYAO"))
    monkeypatch.setattr(series, "_snapshot_id", lambda: "snap-new")
    got = series.build_series(analysis("TECHNICAL_REVERSAL", [call]), today=TODAY)
    assert got["provenance"] == (
        "Data: price snapshot snap-test (analysis; chart drawn from snap-new)"
    )


def test_the_period_is_the_effective_trading_days_not_the_requested_dates(bars):
    # 2024-06-01 is a Saturday; 2024-12-31 a Tuesday
    call, _ = reversal_call(bars("THYAO"), start="2024-06-01", end="2024-12-31")
    got = series.build_series(analysis("TECHNICAL_REVERSAL", [call]), today=TODAY)
    assert got["first_date"] == "2024-06-03"
    assert got["last_date"] == "2024-12-31"
    assert got["caption"] == "3 June 2024 to 31 December 2024"
    assert pd.Timestamp(got["first_date"]).weekday() < 5


def test_the_series_never_passes_the_end_or_today(bars):
    call, _ = reversal_call(bars("THYAO"), end="2024-12-31")
    got = series.build_series(analysis("TECHNICAL_REVERSAL", [call]), today="2024-09-13")
    assert got["last_date"] <= "2024-09-13"
    # an analysis made earlier keeps its own reference date
    got = series.build_series(
        analysis("TECHNICAL_REVERSAL", [call], today="2024-08-01"), today=TODAY
    )
    assert got["last_date"] <= "2024-08-01"
    assert max(got["dates"]) <= "2024-08-01"


def test_markers_are_left_out_when_the_count_does_not_match_the_recorded_one(bars):
    call, days = reversal_call(bars("THYAO"))
    call[2]["event_count"] += 1
    got = series.build_series(analysis("TECHNICAL_REVERSAL", [call]), today=TODAY)
    assert got["markers"] == [] and "do not match" in got["note"]


def test_a_long_series_is_downsampled_but_keeps_ends_and_marker_days(bars):
    call, days = reversal_call(bars("THYAO"), start="2020-03-01", end="2025-08-01")
    got = series.build_series(analysis("TECHNICAL_REVERSAL", [call]), today=TODAY)
    assert got["points"] > series.MAX_POINTS
    assert got["shown_points"] <= series.MAX_POINTS + len(days)
    assert len(got["dates"]) == got["shown_points"]
    assert got["dates"][0] == got["first_date"] and got["dates"][-1] == got["last_date"]
    assert {m["date"] for m in got["markers"]} <= set(got["dates"])
    assert all(len(line["values"]) == len(got["dates"]) for line in got["lines"])


def test_price_summary_has_sma_lines(bars):
    args = {"ticker": "THYAO", "start": "2024-01-02", "end": "2024-12-31"}
    got = series.build_series(
        analysis("PRICE_SUMMARY", [("get_stock_history", args, {**args, "result_id": "r"})]),
        today=TODAY,
    )
    assert [line["key"] for line in got["lines"]] == ["close", "sma_20", "sma_50"]
    frame = add_all_indicators(bars("THYAO"))
    assert got["lines"][1]["values"][-1] == round(float(frame.loc[got["last_date"], "SMA_20"]), 2)
    assert got["markers"] == [] and got["rsi"] is None


def test_calendar_pattern_is_a_close_line():
    args = {
        "ticker": "THYAO",
        "pattern": "WEEKDAY_MEANS",
        "start": "2023-02-01",
        "end": "2024-12-31",
    }
    got = series.build_series(
        analysis("CALENDAR_PATTERN", [("test_weekday_pattern", args, {**args, "result_id": "r"})]),
        today=TODAY,
    )
    assert got["variant"] == "close" and len(got["lines"]) == 1


def test_fundamental_reaction_marks_the_disclosure_days():
    args = {"ticker": "THYAO", "as_of": "2024-12-31", "periods": 4}
    out = {
        **args,
        "period": "2024Q3",
        "known_from": "2024-11-05",
        "quarters": [
            {"period": "2024Q3", "known_from": "2024-11-05"},
            {"period": "2024Q2", "known_from": "2024-08-08"},
            {"period": "2023Q4", "known_from": "2024-03-01"},
        ],
        "result_id": "r",
    }
    got = series.build_series(
        analysis(
            "FUNDAMENTAL_REACTION",
            [("calculate_fundamental_change", args, out)],
            start="2024-01-02",
            end="2024-12-31",
        ),
        today=TODAY,
    )
    assert got["variant"] == "disclosures"
    assert [m["date"] for m in got["markers"]] == ["2024-03-01", "2024-08-08", "2024-11-05"]
    assert got["markers"][1]["label"] == "2024Q2 disclosed"


def test_sector_laggard_indexes_stock_sector_and_index_to_100():
    from bist_harness.data import peers

    group = peers.peer_group_of("THYAO")
    args = {"sector": group.name, "horizon_days": 60, "as_of": "2024-12-31"}
    got = series.build_series(
        analysis(
            "SECTOR_LAGGARD",
            [("rank_sector_relative_strength", args, {**args, "result_id": "r"})],
            ticker="THYAO",
        ),
        today=TODAY,
    )
    assert got["variant"] == "sector_index" and got["points"] == 61
    assert [line["key"] for line in got["lines"]] == ["stock", "sector", "index"]
    assert all(line["values"][0] == 100.0 for line in got["lines"])
    assert got["last_date"] == "2024-12-31"


def test_backtest_without_an_equity_curve_shows_the_close_line_and_says_so():
    args = {
        "strategy": "A_TECHNICAL",
        "universe": ["THYAO"],
        "start": "2024-01-02",
        "end": "2024-12-31",
    }
    out = {**args, "effective_start": "2024-03-04", "result_id": "r"}
    got = series.build_series(analysis("BACKTEST", [("run_backtest", args, out)]), today=TODAY)
    assert got["variant"] == "close" and got["first_date"] == "2024-03-04"
    assert "no equity curve" in got["note"]


def test_a_scenario_without_a_price_chart_gives_none():
    assert series.build_series(analysis("MACRO_CONTEXT"), today=TODAY) is None
    assert series.build_series(analysis(None), today=TODAY) is None


def test_the_language_follows_the_analysis(bars):
    call, _ = reversal_call(bars("THYAO"))
    got = series.build_series(analysis("TECHNICAL_REVERSAL", [call], language="tr"), today=TODAY)
    assert got["language"] == "tr" and got["caption"].endswith("December 2024")

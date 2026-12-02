"""The shared analytics engine of the planned path (design 2026-12-02 §5)."""

import numpy as np
import pandas as pd
import pytest

from bist_harness.tools import analytics as an
from bist_harness.tools.indicators import add_bollinger_bands, add_rsi
from tests.synth import ohlcv


def _flat_then(values, start="2024-01-01"):
    close = np.array(values, dtype=float)
    index = pd.bdate_range(start, periods=len(close))
    return pd.DataFrame(
        {
            "Open": close,
            "High": close * 1.01,
            "Low": close * 0.99,
            "Close": close,
            "Volume": np.full(len(close), 1000.0),
        },
        index=index,
    )


def _period(frame, label="p", a=0, b=-1):
    return {"label": label, "start": str(frame.index[a].date()), "end": str(frame.index[b].date())}


def test_series_frame_matches_existing_indicators():
    history = ohlcv(400, seed=3)
    frame = an.series_frame(history)
    assert set(an.SERIES) <= set(frame.columns)
    pd.testing.assert_series_equal(
        frame["RSI_14"].iloc[14:], add_rsi(history)["RSI"].iloc[14:], check_names=False
    )
    assert frame["RSI_14"].iloc[:14].isna().all()
    bands = add_bollinger_bands(history)
    pd.testing.assert_series_equal(frame["BB_UPPER"], bands["BB_Upper"], check_names=False)
    width = (bands["BB_Upper"] - bands["BB_Lower"]) / bands["BB_Middle"]
    pd.testing.assert_series_equal(frame["BB_WIDTH"], width, check_names=False)


def test_condition_mask_value_series_and_cross():
    frame = an.series_frame(_flat_then([10, 11, 12, 11, 13, 14, 12, 15]))
    above = an.condition_mask(frame, [{"series": "CLOSE", "op": ">", "value": 12}], "ALL")
    assert list(above) == [False, False, False, False, True, True, False, True]
    cross = an.condition_mask(
        frame, [{"series": "CLOSE", "op": "CROSSES_ABOVE", "value": 12}], "ALL"
    )
    # previous day at or below 12 and the day above it
    assert list(cross) == [False, False, False, False, True, False, False, True]
    both = an.condition_mask(
        frame,
        [{"series": "CLOSE", "op": ">", "value": 12}, {"series": "CLOSE", "op": "<", "value": 14}],
        "ALL",
    )
    assert list(both) == [False, False, False, False, True, False, False, False]
    anyof = an.condition_mask(
        frame,
        [{"series": "CLOSE", "op": "<", "value": 11}, {"series": "CLOSE", "op": ">", "value": 14}],
        "ANY",
    )
    assert list(anyof) == [True, False, False, False, False, False, False, True]
    rel = an.condition_mask(frame, [{"series": "HIGH", "op": ">", "value_series": "CLOSE"}], "ALL")
    assert rel.all()


def test_window_stats_return_drawdown_rise_and_ranking():
    a = _flat_then([100, 120, 90, 95, 130, 110])
    b = _flat_then([50, 50, 55, 60, 60, 60])
    frames = {"AAA": an.series_frame(a), "BBB": an.series_frame(b)}
    out = an.window_stats(
        frames,
        [_period(a)],
        ["RETURN", "PEAK", "TROUGH", "MAX_DRAWDOWN", "RISE_FROM_LOW"],
        compare_with=["BBB"],
    )
    first = next(r for r in out["results"] if r["ticker"] == "AAA")
    assert first["return_pct"] == 10.0
    assert first["peak"]["close"] == 130.0
    assert first["trough"]["close"] == 90.0
    assert first["max_drawdown"]["pct"] == -25.0
    assert first["max_drawdown"]["peak_date"] == str(a.index[1].date())
    assert first["rise_from_low"]["pct"] == pytest.approx(44.44, abs=0.01)
    assert first["rise_from_low"]["trading_days"] == 2
    assert out["ranking"][0]["order"][0]["ticker"] == "BBB"  # +20 % beats +10 %
    assert out["excess"][0] == {"period": "p", "ticker": "AAA", "versus": "BBB", "excess_pp": -10.0}
    assert "definition" in out


def test_indicator_values_summary_counts_rsi_days():
    history = ohlcv(500, seed=7, vol=0.04)
    frame = an.series_frame(history)
    period = _period(frame, a=250)
    out = an.indicator_values(frame, [period], "PERIOD_END", None, ["RSI_14", "BB_PERCENT_B"])
    row = out["periods"][0]
    rsi = frame["RSI_14"].iloc[250:]
    assert row["summary"]["days_rsi_above_70"] == int((rsi > 70).sum())
    assert row["summary"]["rsi_max"]["value"] == round(float(rsi.max()), 2)
    assert row["values"][0]["date"] == str(frame.index[-1].date())
    assert set(row["values"][0]) >= {"date", "RSI_14", "BB_PERCENT_B"}


def test_scan_events_episodes_use_first_day_and_horizons():
    close = [100] * 30 + [80, 79, 100, 100, 100, 100, 100, 100, 100, 100] + [90] + [100] * 30
    frame = an.series_frame(_flat_then(close))
    out = an.scan_events(
        frame,
        [_period(frame)],
        [{"series": "CLOSE", "op": "<", "value": 95}],
        "ALL",
        [1, 5],
        "UP",
    )
    period = out["periods"][0]
    assert period["event_days"] == 3
    assert period["episode_count"] == 2  # 2 adjacent days, then one day 9 rows later
    first = period["episodes"][0]
    assert first["start"] == str(frame.index[30].date())
    assert first["forward"]["1"] == pytest.approx(-1.25, abs=0.01)  # 80 -> 79
    stats = {h["days"]: h for h in period["horizons"]}
    assert stats[5]["count"] == 2
    assert stats[5]["success_rate_pct"] == 100.0


def test_backtest_rule_next_open_hold_and_costs():
    close = [100.0] * 25 + [90.0] + [95.0] * 12 + [100.0] * 25
    history = _flat_then(close)
    frame = an.series_frame(history)
    out = an.backtest_rule(
        frame,
        [_period(frame, label="all")],
        [{"series": "CLOSE", "op": "<", "value": 92}],
        "ALL",
        "NEXT_OPEN",
        10,
    )
    period = out["periods"][0]
    assert period["trade_count"] == 1
    trade = period["trades"][0]
    assert trade["entry_date"] == str(frame.index[26].date())
    assert trade["exit_date"] == str(frame.index[36].date())  # 10th trading day after entry
    gross = 95.0 / 95.0
    assert trade["net_return_pct"] == round((gross * (1 - an.COST) ** 2 - 1) * 100, 2)
    assert period["buy_and_hold_pct"] == 0.0


def test_find_squeezes_reports_breakout_direction():
    rng = np.random.default_rng(1)
    noisy = list(100 + rng.normal(0, 3, 60))
    quiet = list(100 + rng.normal(0, 0.2, 30))
    burst = [104, 108, 112, 115, 118, 120, 121, 122, 123, 124] + [124] * 30
    frame = an.series_frame(_flat_then(noisy + quiet + burst))
    out = an.find_squeezes(frame, str(frame.index[40].date()), str(frame.index[-1].date()))
    assert out["squeezes"], out
    assert any(s.get("breakout", {}).get("direction") == "UP" for s in out["squeezes"])
    assert "definition" in out


def test_find_divergences_lists_checked_pivots():
    up = list(np.linspace(100, 140, 30))
    down = list(np.linspace(140, 120, 10))
    up2 = list(np.linspace(120, 141, 8))  # slow second push to a slightly higher peak
    tail = list(np.linspace(141, 110, 30))
    frame = an.series_frame(_flat_then(up + down + up2 + tail))
    out = an.find_divergences(
        frame, str(frame.index[0].date()), str(frame.index[-1].date()), "BEARISH"
    )
    assert out["checked"], out
    assert all("reason" in row for row in out["checked"])
    assert "definition" in out


def test_short_period_no_crash():
    frame = an.series_frame(_flat_then([10, 11, 12, 11, 13]))
    period = [_period(frame)]
    out = an.indicator_values(frame, period, "PERIOD_END", None, ["RSI_14", "SMA_200"])
    assert out["periods"][0]["values"][0]["SMA_200"] is None
    out = an.scan_events(
        frame, period, [{"series": "RSI_14", "op": ">", "value": 70}], "ALL", [5], "UP"
    )
    assert out["periods"][0]["event_days"] == 0
    assert an.find_squeezes(frame, period[0]["start"], period[0]["end"])["squeezes"] == []


def test_scan_events_split_groups_episodes_by_another_series():
    """G-18: events grouped by a condition on another series (e.g. XU100 above SMA200)."""
    close = [100] * 30 + [80] + [100] * 20 + [80] + [100] * 30
    frame = an.series_frame(_flat_then(close))
    split = pd.Series(np.nan, index=frame.index)
    split.iloc[:40] = 1.0
    split.iloc[40:] = 0.0
    out = an.scan_events(
        frame,
        [_period(frame)],
        [{"series": "CLOSE", "op": "<", "value": 95}],
        "ALL",
        [1, 5],
        "DOWN",
        split=split,
        split_rule="XU100 CLOSE > SMA_200",
    )
    period = out["periods"][0]
    assert out["split"] == "XU100 CLOSE > SMA_200"
    assert [e["split"] for e in period["episodes"]] == [True, False]
    groups = {g["holds"]: g for g in period["groups"]}
    assert groups[True]["episode_count"] == 1
    assert groups[False]["episode_count"] == 1
    five = {h["days"]: h for h in groups[True]["horizons"]}[5]
    assert five["count"] == 1
    assert five["success_rate_pct"] == 0.0  # 80 -> 100 is a rise: not a DOWN success
    assert five["negative_rate_pct"] == 0.0  # reported whatever the success direction
    assert "XU100 CLOSE > SMA_200" in out["definition"]


def test_scan_events_split_unknown_value_is_its_own_group():
    close = [100] * 30 + [80] + [100] * 30
    frame = an.series_frame(_flat_then(close))
    split = pd.Series(np.nan, index=frame.index)  # e.g. SMA200 not yet defined
    out = an.scan_events(
        frame,
        [_period(frame)],
        [{"series": "CLOSE", "op": "<", "value": 95}],
        "ALL",
        [1],
        split=split,
        split_rule="XU100 CLOSE > SMA_200",
    )
    period = out["periods"][0]
    assert period["episodes"][0]["split"] is None
    assert [g["holds"] for g in period["groups"]] == [True, False, None]
    assert period["groups"][2]["episode_count"] == 1


def test_scan_events_without_split_has_no_groups():
    frame = an.series_frame(_flat_then([100] * 30 + [80] + [100] * 30))
    out = an.scan_events(
        frame, [_period(frame)], [{"series": "CLOSE", "op": "<", "value": 95}], "ALL", [1]
    )
    assert "split" not in out
    assert "groups" not in out["periods"][0]


def _growth(rate, n=120, start="2024-01-01"):
    index = pd.bdate_range(start, periods=n)
    return pd.Series(100 * (1 + rate) ** np.arange(n), index=index)


def test_laggard_catchup_month_ends_gate_and_forward_excess():
    bench = _growth(0.01)
    out = an.laggard_catchup(
        {"AAA": _growth(0.01), "BBB": _growth(0.005)},
        "2024-01-01",
        "2024-06-30",
        20,
        [5],
        benchmark=bench,
        benchmark_name="XBANK",
        market=_growth(0.0),
        market_name="XU100",
        reference=("BBB",),
    )
    # month ends Jan..May (the last data row is not a known month end)
    assert out["dates_checked"] == 5
    assert out["dates_used"] == 5
    assert out["reference_members"] == ["BBB"]
    first = out["dates"][0]
    assert first["date"] == "2024-01-31"
    assert [lag["ticker"] for lag in first["laggards"]] == ["BBB"]
    groups = {g["group"]: g for g in out["groups"]}
    lag5 = groups["LAGGARD"]["horizons"][0]
    assert lag5["count"] == 5
    assert lag5["mean_excess_pp"] == pytest.approx((1.005**5 - 1.01**5) * 100, abs=0.01)
    assert lag5["success_rate_pct"] == 0.0
    lead5 = groups["LEADER"]["horizons"][0]
    assert lead5["count"] == 5
    assert lead5["mean_excess_pp"] == pytest.approx(0.0, abs=0.01)
    assert "overlap" in out["definition"]


def test_laggard_catchup_gate_skips_dates_the_benchmark_does_not_win():
    out = an.laggard_catchup(
        {"AAA": _growth(0.01), "BBB": _growth(0.005)},
        "2024-01-01",
        "2024-06-30",
        20,
        [5],
        benchmark=_growth(0.01),
        benchmark_name="XBANK",
        market=_growth(0.02),
        market_name="XU100",
    )
    assert out["dates_checked"] == 5
    assert out["dates_used"] == 0
    assert all(not d["gate"] for d in out["dates"])
    assert {g["group"]: g["horizons"][0]["count"] for g in out["groups"]} == {
        "LAGGARD": 0,
        "LEADER": 0,
    }


def test_laggard_catchup_without_benchmark_uses_member_median():
    out = an.laggard_catchup(
        {"AAA": _growth(0.01), "BBB": _growth(0.005), "CCC": _growth(0.0)},
        "2024-01-01",
        "2024-06-30",
        20,
        [5],
    )
    assert out["benchmark"] == "SECTOR_MEDIAN"
    # median = BBB's return: only CCC lags it
    assert [lag["ticker"] for lag in out["dates"][0]["laggards"]] == ["CCC"]

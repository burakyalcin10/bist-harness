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


@pytest.mark.parametrize("measure", ["RISE_FROM_LOW", "FALL_FROM_HIGH"])
def test_window_moves_carry_the_indicator_state_at_both_ends(measure):
    """Decision G-33: "RSI at the peak, Bollinger position and the volume ratio" of a rise
    wave (set 3 T02, set 4 U04) come with the move itself; an EXTREMES sub-question has no
    indicator turn, and the peak's date is not known when the plan is written."""
    history = ohlcv(400, seed=11, vol=0.03)
    frame = an.series_frame(history)
    period = _period(frame, a=150)
    out = an.window_stats({"AAA": frame}, [period], [measure])
    move = out["results"][0][measure.lower()]
    for end in ("low", "high"):
        day = pd.Timestamp(move[f"{end}_date"])
        state = move[f"at_{end}"]
        assert state == {
            "RSI_14": round(float(frame.loc[day, "RSI_14"]), 2),
            "BB_PERCENT_B": round(float(frame.loc[day, "BB_PERCENT_B"]), 2),
            "VOLUME_RATIO_20": round(float(frame.loc[day, "VOLUME_RATIO_20"]), 2),
        }
    first, last = sorted([move["low_date"], move["high_date"]])
    span = frame.loc[pd.Timestamp(first) : pd.Timestamp(last), "VOLUME_RATIO_20"]
    assert move["mean_volume_ratio"] == round(float(span.mean()), 2)


def test_window_move_state_is_none_where_an_indicator_has_no_value():
    frame = an.series_frame(_flat_then([100, 90, 95, 130, 110]))
    out = an.window_stats({"AAA": frame}, [_period(frame)], ["RISE_FROM_LOW"])
    move = out["results"][0]["rise_from_low"]
    assert move["at_high"] == {"RSI_14": None, "BB_PERCENT_B": None, "VOLUME_RATIO_20": None}
    assert move["mean_volume_ratio"] is None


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


# --- G-19: seasonality, return distribution, correlation, channel breakout -------------------
def _monthly(values_by_month):
    """One close per business day; each month's closes are flat at the given level."""
    parts = []
    for month, level in values_by_month:
        days = pd.bdate_range(f"{month}-01", pd.Timestamp(f"{month}-01") + pd.offsets.MonthEnd(0))
        parts.append(pd.Series(float(level), index=days))
    close = pd.concat(parts)
    return pd.DataFrame(
        {"Open": close, "High": close, "Low": close, "Close": close, "Volume": 1000.0},
        index=close.index,
    )


def test_seasonality_month_returns_and_calendar_month_stats():
    levels = [("2023-12", 100), ("2024-01", 110), ("2024-02", 99), ("2024-12", 100)]
    levels += [("2025-01", 120), ("2025-02", 120)]
    frame = an.series_frame(_monthly(levels))
    out = an.seasonality(frame, "2024-01-01", "2025-02-28")
    months = {m["month"]: m for m in out["months"]}
    assert months["2024-01"]["return_pct"] == 10.0  # Dec close 100 -> Jan close 110
    assert months["2024-02"]["return_pct"] == -10.0
    jan = next(c for c in out["calendar_months"] if c["month_of_year"] == 1)
    assert jan["count"] == 2
    assert jan["mean_pct"] == 15.0  # 10% and 20%
    assert jan["positive_rate_pct"] == 100.0
    assert jan["best"] == {"month": "2025-01", "return_pct": 20.0}
    assert out["best_month_of_year"] == 1
    assert "previous month" in out["definition"]


def test_return_distribution_var_cvar_and_excluding_days():
    returns = [0.10, -0.10, 0.02, -0.02, 0.01, -0.01, 0.0, 0.0, 0.0, 0.0]
    close = [100.0]
    for r in returns:
        close.append(close[-1] * (1 + r))
    frame = an.series_frame(_flat_then(close))
    out = an.return_distribution(frame, "2024-01-01", "2024-12-31", [90], [1])
    assert out["days"] == 10
    var = out["var"][0]
    assert var["confidence"] == 90
    assert var["var_pct"] == pytest.approx(-2.8, abs=0.01)  # 10th percentile, linear interpolation
    assert var["cvar_pct"] == pytest.approx(-10.0, abs=0.01)  # mean of returns at or below it
    assert out["worst_days"][0]["return_pct"] == -10.0
    assert out["best_days"][0]["return_pct"] == 10.0
    excl = out["excluding"][0]
    assert excl["n"] == 1
    total = np.prod([1 + r for r in returns]) - 1
    no_best = np.prod([1 + r for r in returns if r != 0.10]) - 1
    assert out["total_return_pct"] == pytest.approx(total * 100, abs=0.01)
    assert excl["without_best_pct"] == pytest.approx(no_best * 100, abs=0.01)


def test_correlation_pairs_and_beta():
    index = pd.bdate_range("2024-01-01", periods=60)
    rng = np.random.default_rng(3)
    base = rng.normal(0, 0.01, 60)
    a = pd.Series(100 * np.cumprod(1 + base), index=index)
    b = pd.Series(100 * np.cumprod(1 + 2 * base), index=index)  # twice the moves
    c = pd.Series(100 * np.cumprod(1 - base), index=index)  # opposite moves
    out = an.correlation({"AAA": a, "BBB": b, "CCC": c}, "2024-01-01", "2024-12-31", "DAILY")
    pairs = {(p["a"], p["b"]): p for p in out["pairs"]}
    assert pairs[("AAA", "BBB")]["correlation"] == pytest.approx(1.0, abs=0.01)
    assert pairs[("AAA", "CCC")]["correlation"] == pytest.approx(-1.0, abs=0.01)
    assert pairs[("AAA", "BBB")]["observations"] == 59
    beta = {r["ticker"]: r["beta"] for r in out["betas"]}
    assert beta["BBB"] == pytest.approx(2.0, abs=0.05)  # versus the first ticker


def test_channel_series_use_the_previous_days_only():
    close = [100.0] * 25 + [120.0] + [100.0] * 5
    frame = an.series_frame(_flat_then(close))
    day = frame.index[25]
    assert frame.loc[day, "CHANNEL_HIGH_20"] == pytest.approx(101.0)  # highs of the 20 days before
    assert frame.loc[frame.index[26], "CHANNEL_HIGH_20"] == pytest.approx(121.2)


def test_backtest_rule_exit_conditions_close_the_trade_early():
    close = [100.0] * 25 + [120.0, 125.0, 130.0, 90.0] + [95.0] * 30
    frame = an.series_frame(_flat_then(close))
    out = an.backtest_rule(
        frame,
        [_period(frame, label="all")],
        [{"series": "CLOSE", "op": ">", "value_series": "CHANNEL_HIGH_20"}],
        "ALL",
        "SAME_CLOSE",
        100,
        exit_conditions=[{"series": "CLOSE", "op": "<", "value_series": "CHANNEL_LOW_10"}],
    )
    trade = out["periods"][0]["trades"][0]
    assert trade["entry_date"] == str(frame.index[25].date())
    assert trade["exit_date"] == str(frame.index[28].date())  # 90 closes below the 10-day low
    assert trade["exit_reason"] == "EXIT_CONDITION"
    assert "exit" in out["definition"].lower()


def test_return_1d_is_the_daily_close_change_in_percent():
    frame = an.series_frame(_flat_then([100.0, 110.0, 99.0]))
    assert "RETURN_1D" in an.SERIES
    assert np.isnan(frame["RETURN_1D"].iloc[0])
    assert frame["RETURN_1D"].iloc[1:].round(6).tolist() == [10.0, -10.0]


def _directions_frame(rsi, macd_up, close, bb_up):
    """A frame with hand-set indicator directions: MACD above or below its signal, the close
    above or below the middle band (None: on it)."""
    index = pd.bdate_range("2024-01-01", periods=len(close))
    close = pd.Series(close, index=index, dtype=float)
    side = pd.Series([0 if b is None else (1 if b else -1) for b in bb_up], index=index)
    return pd.DataFrame(
        {
            "CLOSE": close,
            "RSI_14": rsi,
            "MACD": [np.nan if m is None else (1.0 if m else -1.0) for m in macd_up],
            "MACD_SIGNAL": 0.0,
            "BB_MIDDLE": close - side,
        },
        index=index,
    )


# up-up-up, down-down-down, two (+,-,+) days, one (-,+,-) day, one unclear day
AGREE = _directions_frame(
    rsi=[60, 40, 60, 60, 40, 50],
    macd_up=[True, False, False, False, True, True],
    close=[100, 101, 99, 100, 102, 101],
    bb_up=[True, False, True, True, False, None],
)


def _agree(frame, **kwargs):
    start, end = str(frame.index[0].date()), str(frame.index[-1].date())
    return an.indicator_agreement(frame, start, end, **kwargs)


def test_indicator_agreement_classifies_days():
    out = _agree(AGREE, forward_days=[1])
    assert out["days"] == 6
    assert out["counts"] == {
        "disagreement": 3,
        "agreement": 2,
        "agreement_up": 1,
        "agreement_down": 1,
        "unclear": 1,
    }
    assert out["disagreement_episodes"] == 1
    assert out["patterns"] == [
        {"pattern": {"RSI": 1, "MACD": -1, "BB": 1}, "days": 2},
        {"pattern": {"RSI": -1, "MACD": 1, "BB": -1}, "days": 1},
    ]
    assert "overlap" in out["definition"]


def test_indicator_agreement_hit_rates_and_base_rate():
    (h,) = _agree(AGREE, forward_days=[1])["horizons"]
    assert h["days"] == 1 and h["observed"] == 5  # the last day has no next close
    assert h["base_rate_pct"] == 60.0
    by_name = {row["indicator"]: row for row in h["indicators"]}
    assert (by_name["RSI"]["hit_pct"], by_name["RSI"]["days"]) == (100.0, 5)
    assert (by_name["MACD"]["hit_pct"], by_name["MACD"]["hit_pct_disagreement"]) == (40.0, 0.0)
    assert by_name["MACD"]["days_disagreement"] == 3
    assert (h["majority_hit_pct"], h["majority_days"]) == (100.0, 3)
    assert (h["agreement_hit_pct"], h["agreement_days"]) == (100.0, 2)
    assert (h["agreement_up_mean_pct"], h["agreement_up_days"]) == (1.0, 1)
    assert (h["agreement_down_mean_pct"], h["agreement_down_days"]) == (-1.98, 1)


def test_indicator_agreement_extremes_tie_is_left_out():
    frame = _directions_frame(
        rsi=[50, 50], macd_up=[True, True], close=[100, 101], bb_up=[False, False]
    )
    out = _agree(frame, rsi_mode="EXTREMES", forward_days=[1])
    assert out["counts"]["disagreement"] == 2  # RSI neutral, MACD up, BB down
    (h,) = out["horizons"]
    assert h["majority_days"] == 0 and h["majority_hit_pct"] is None


def test_indicator_agreement_skips_undefined_days():
    frame = AGREE.copy()
    frame.iloc[0, frame.columns.get_loc("MACD")] = np.nan
    out = _agree(frame, forward_days=[1])
    assert out["days"] == 5
    assert out["first_date"] == str(frame.index[0].date())
    only_two = _agree(frame, indicators=["RSI", "BB"], forward_days=[1])
    assert only_two["days"] == 6


def test_window_stats_best_and_worst_window():
    frame = an.series_frame(_flat_then([100.0, 100.0, 120.0, 120.0, 90.0, 90.0, 100.0]))
    period = _period(frame)
    out = an.window_stats({"X": frame}, [period], ["BEST_WINDOW", "WORST_WINDOW"], window_days=2)
    row = out["results"][0]
    assert row["best_window"] == {
        "start_date": str(frame.index[0].date()),
        "start_close": 100.0,
        "end_date": str(frame.index[2].date()),
        "end_close": 120.0,
        "pct": 20.0,
        "trading_days": 2,
    }
    assert row["worst_window"]["start_date"] == str(frame.index[2].date())
    assert row["worst_window"]["pct"] == -25.0
    assert "window" in out["definition"]


def test_window_stats_window_longer_than_period_gives_none():
    frame = an.series_frame(_flat_then([100.0, 101.0, 102.0]))
    out = an.window_stats({"X": frame}, [_period(frame)], ["BEST_WINDOW"], window_days=3)
    assert "best_window" not in out["results"][0]


def _breakout(close, **kwargs):
    frame = an.series_frame(_flat_then(close))
    frame.iloc[-1 if len(close) == 29 else 29, frame.columns.get_loc("OPEN")] = 93.0
    out = an.backtest_rule(
        frame,
        [_period(frame, label="all")],
        [{"series": "CLOSE", "op": ">", "value_series": "CHANNEL_HIGH_20"}],
        "ALL",
        "SAME_CLOSE",
        100,
        exit_conditions=[{"series": "CLOSE", "op": "<", "value_series": "CHANNEL_LOW_10"}],
        **kwargs,
    )
    return frame, out


def test_backtest_rule_exit_at_next_open():
    frame, out = _breakout(
        [100.0] * 25 + [120.0, 125.0, 130.0, 90.0] + [95.0] * 30, exit_timing="NEXT_OPEN"
    )
    trade = out["periods"][0]["trades"][0]
    assert trade["exit_date"] == str(frame.index[29].date())  # the day after the exit signal
    assert trade["exit_price"] == 93.0
    assert trade["exit_reason"] == "EXIT_CONDITION"
    assert "next day's open" in out["definition"]
    _, same = _breakout([100.0] * 25 + [120.0, 125.0, 130.0, 90.0] + [95.0] * 30)
    assert same["periods"][0]["trades"][0]["exit_price"] == 90.0  # default unchanged


def test_backtest_rule_next_open_exit_on_last_row():
    frame, out = _breakout([100.0] * 25 + [120.0, 125.0, 130.0, 90.0], exit_timing="NEXT_OPEN")
    trade = out["periods"][0]["trades"][0]
    assert trade["exit_date"] == str(frame.index[28].date())
    assert trade["exit_price"] == 90.0
    assert trade["exit_note"] == "NO_NEXT_DAY"


def test_sma_100_series():
    history = ohlcv(130, seed=5)
    frame = an.series_frame(history)
    assert "SMA_100" in an.SERIES
    assert np.isnan(frame["SMA_100"].iloc[98])
    expected = history["Close"].iloc[30:130].mean()
    assert frame["SMA_100"].iloc[129] == pytest.approx(expected)


# --- G-36: excess for every ticker, the drawdown's recovery date, volatility ---------------
def _three():
    a = _flat_then([100, 104, 108, 112, 116, 120])  # +20 %
    b = _flat_then([50, 52, 48, 51, 49, 50])  # 0 %
    x = _flat_then([10, 10, 10.5, 10.5, 11, 11])  # +10 %
    frames = {t: an.series_frame(f) for t, f in (("AAA", a), ("BBB", b), ("XU100", x))}
    return frames, _period(a)


def test_excess_for_every_ticker_against_the_benchmark():
    frames, period = _three()
    out = an.window_stats(frames, [period], ["RETURN"], compare_with=["XU100"])
    assert [(r["ticker"], r["versus"], r["excess_pp"]) for r in out["excess"]] == [
        ("AAA", "XU100", 10.0),
        ("BBB", "XU100", -10.0),
    ]


def test_without_compare_with_the_first_ticker_stays_the_subject():
    frames, period = _three()
    out = an.window_stats(frames, [period], ["RETURN"])
    assert [(r["ticker"], r["versus"]) for r in out["excess"]] == [
        ("AAA", "BBB"),
        ("AAA", "XU100"),
    ]


def test_recovery_date_and_volatility_with_max_drawdown():
    frame = _flat_then([10, 12, 9, 11, 12.5, 12])
    out = an.window_stats({"AAA": an.series_frame(frame)}, [_period(frame)], ["MAX_DRAWDOWN"])
    row = out["results"][0]
    assert row["max_drawdown"]["pct"] == -25.0
    assert row["max_drawdown"]["recovery_date"] == str(frame.index[4].date())
    returns = frame["Close"].pct_change().dropna()
    assert row["volatility_pct"] == pytest.approx(returns.std(ddof=1) * 252**0.5 * 100, abs=0.01)
    assert "252" in out["definition"]


def test_volatility_comes_only_with_max_drawdown():
    frame = _flat_then([10, 12, 9, 11, 12.5, 12])
    out = an.window_stats({"AAA": an.series_frame(frame)}, [_period(frame)], ["RETURN"])
    assert "volatility_pct" not in out["results"][0]


def test_a_drawdown_that_never_recovers_has_no_recovery_date():
    frame = _flat_then([10, 12, 9, 10, 11, 11.5])
    out = an.window_stats({"AAA": an.series_frame(frame)}, [_period(frame)], ["MAX_DRAWDOWN"])
    assert out["results"][0]["max_drawdown"]["recovery_date"] is None


def test_a_period_that_never_fell_has_no_recovery_date():
    frame = _flat_then([10, 11, 12, 13, 14, 15])
    out = an.window_stats({"AAA": an.series_frame(frame)}, [_period(frame)], ["MAX_DRAWDOWN"])
    assert out["results"][0]["max_drawdown"]["recovery_date"] is None


def test_one_day_period_has_no_volatility():
    import json

    frame = _flat_then([10, 12, 9, 11, 12.5, 12])
    out = an.window_stats(
        {"AAA": an.series_frame(frame)}, [_period(frame, a=2, b=2)], ["MAX_DRAWDOWN"]
    )
    row = out["results"][0]
    assert row["volatility_pct"] is None
    assert row["max_drawdown"]["recovery_date"] is None
    json.dumps(out, allow_nan=False)  # no NaN reaches the output

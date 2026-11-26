"""Scenario reports (``bist_harness.reports``): layout, labels and Scenario 1 numbers.

Synthetic prices only: no test reads the real data folder or the recorded test run.
"""

from __future__ import annotations

import json
import re

import numpy as np
import pandas as pd
import pytest

from bist_harness.backtest import scenarios
from bist_harness.data.peers import PeerGroup
from bist_harness.harness import validator
from bist_harness.reports import common, scenario1
from tests.synth import ohlcv

DAYS = 1650  # 2020-01-02 to mid-2026: the data end lies in the test period


def _inputs() -> scenario1.Inputs:
    """Two sectors of three universe stocks and one reference stock each, and XU100."""
    sectors = {
        "Alpha": PeerGroup("Alpha", ("AAA", "AAB", "AAC"), ("AAR",)),
        "Beta": PeerGroup("Beta", ("BBA", "BBB", "BBC"), ("BBR",)),
    }
    closes, groups = {}, {}
    for seed, group in enumerate(sectors.values(), start=1):
        for offset, member in enumerate(group.members):
            closes[member] = ohlcv(DAYS, seed=10 * seed + offset)["Close"]
        groups.update({ticker: group for ticker in group.universe})
    policy = pd.DataFrame(
        {
            "effective_date": pd.to_datetime(
                ["2019-06-01", "2020-09-25", "2021-09-24", "2023-06-23", "2024-12-27"]
            ),
            "rate": [12.0, 10.25, 18.0, 15.0, 47.5],
        }
    )
    return scenario1.Inputs(
        closes=closes,
        groups=groups,
        benchmark=ohlcv(DAYS, seed=99)["Close"],
        policy_rate=policy,
    )


@pytest.fixture(scope="module")
def built():
    inputs = _inputs()
    closes, peer_closes, lags = scenario1.laggard_frames(inputs)
    preregistered = scenarios.laggard_study(
        closes, peer_closes, lags, start="2020-01-01", end="2024-12-31"
    )
    test_numbers = {"source": None, "note": common.TEST_RESULTS_POINTER}
    report = scenario1.build(inputs, preregistered=preregistered, test_numbers=test_numbers)
    return inputs, report


def _section_numbers(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"^## (\d+)\. ", text, flags=re.MULTILINE)]


def test_report_numbers_sections():
    report = common.Report("Title", note=["Educational use only."])
    report.section("Settings")
    report.value("Cost", 0.1, "one-way transaction cost in percent")
    report.section("Results")
    report.line("Nothing to show.")
    text = report.render()
    assert _section_numbers(text) == [1, 2]
    assert "0.10" in text and "one-way transaction cost in percent" in text


def test_scenario1_sections_start_at_1_and_are_consecutive(built):
    _, report = built
    numbers = _section_numbers(report.render())
    assert numbers == list(range(1, len(numbers) + 1)) and len(numbers) >= 8


def test_value_lists_are_separated_from_the_next_block():
    report = common.Report("Title")
    report.section("One")
    report.value("Days", 5, "trading days")
    report.line("A paragraph.")
    report.value("Days", 6, "trading days")
    report.section("Two")
    text = report.render()
    assert "trading days\n\nA paragraph." in text
    assert "trading days\n\n## 2. Two" in text


def test_value_requires_an_english_comment():
    report = common.Report("Title")
    report.section("One")
    with pytest.raises(ValueError):
        report.value("Hit rate", 51.0, "")


def test_table_renders_markdown_rows():
    report = common.Report("Title")
    report.section("One")
    report.table([{"a": 1, "b": 2.5}, {"a": None, "b": "x"}], ["a", "b"])
    text = report.render()
    assert "| a | b |" in text and "| 1 | 2.50 |" in text and "| n/a | x |" in text


def test_report_is_deterministic(built):
    inputs, report = built
    closes, peer_closes, lags = scenario1.laggard_frames(inputs)
    preregistered = scenarios.laggard_study(
        closes, peer_closes, lags, start="2020-01-01", end="2024-12-31"
    )
    again = scenario1.build(
        inputs,
        preregistered=preregistered,
        test_numbers={"source": None, "note": common.TEST_RESULTS_POINTER},
    )
    assert again.render().encode("utf-8") == report.render().encode("utf-8")


def test_reports_carry_no_advice_language(built):
    _, report = built
    assert validator.advice_language(report.render()) == []


def test_window_bounds():
    end = "2026-06-30"
    since, two, one = (common.window_bounds(w, end=end) for w in common.WINDOWS)
    assert since == ("2020-01-01", end)
    assert two == ("2024-06-30", end)
    assert one == ("2025-06-30", end)


def test_windows_overlapping_the_test_period_are_labelled(built):
    assert common.window_note("2023-01-01", "2024-12-31") == ""
    assert common.window_note("2024-06-30", "2025-03-01") == common.PREREG_NOTE
    _, report = built
    text = report.render()
    window_headings = [
        h for h in re.findall(r"^## \d+\. .*$", text, flags=re.MULTILINE) if "window" in h.lower()
    ]
    assert len(window_headings) == len(common.WINDOWS)
    assert all(common.PREREG_NOTE in heading for heading in window_headings)


def test_test_period_numbers_are_read_from_the_recorded_run(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    assert common.test_period_numbers(1, runs_dir=runs) == {
        "source": None,
        "note": common.TEST_RESULTS_POINTER,
    }
    numbers = {"primary": {"hit_rate_pct": 54.97}}
    (runs / "study-test-20261117-211858.json").write_text(
        json.dumps({"start": "2025-01-01", "end": "2026-11-13", "scenario_1": numbers}),
        encoding="utf-8",
    )
    found = common.test_period_numbers(1, runs_dir=runs)
    assert found["source"] == "runs/study-test-20261117-211858.json"
    assert found["numbers"] == numbers
    assert found["period"] == ("2025-01-01", "2026-11-13")


def test_scenario1_quotes_the_test_period_and_never_recomputes_it(built):
    _, report = built
    text = report.render()
    assert common.TEST_RESULTS_POINTER in text


def test_scenario1_horizons_are_5_10_20(built):
    assert scenario1.HORIZONS == (5, 10, 20)
    _, report = built
    text = report.render()
    lines = text.splitlines()
    for horizon in scenario1.HORIZONS:
        # the horizon is the row header of the catch-up and false-positive tables
        for label in (scenario1.PRIMARY_LABEL, scenario1.SECONDARY_LABEL):
            assert any(line.startswith(f"| {label} | {horizon} | ") for line in lines)
        assert any(line.startswith(f"| {horizon} | ") for line in lines)
    assert "| Definition | Horizon (days) |" in text


def test_policy_rate_regime_uses_only_decisions_on_or_before_the_day():
    calendar = pd.bdate_range("2021-01-01", periods=200)
    policy = pd.DataFrame(
        {
            "effective_date": pd.to_datetime(["2020-06-01", "2021-05-03", "2021-08-02"]),
            "rate": [10.0, 12.0, 9.0],
        }
    )
    labels = scenario1.policy_rate_regime(policy, calendar)
    lookback = scenario1.MACRO_LOOKBACK_DAYS
    assert labels.iloc[:lookback].isna().all()  # no bar sixty days back yet
    hike = calendar.get_loc(pd.Timestamp("2021-05-03"))
    cut = calendar.get_loc(pd.Timestamp("2021-08-02"))
    # a decision is unknown the day before it and counts from its own date
    assert labels.iloc[hike - 1] == "not rising" and labels.iloc[hike] == "rising"
    # sixty bars after the hike both ends of the comparison hold the new rate
    end = hike + lookback
    assert labels.iloc[end - 1] == "rising" and labels.iloc[end] == "not rising"
    assert labels.iloc[-1] == "not rising"  # 9 now against 12 sixty bars earlier
    # the same labels when the table holds only decisions dated on or before each day
    for position in (*range(lookback, len(calendar), 9), hike - 1, hike, cut - 1, cut):
        known = policy[policy["effective_date"] <= calendar[position]]
        past_only = scenario1.policy_rate_regime(known, calendar[: position + 1])
        assert labels.iloc[position] == past_only.iloc[-1], calendar[position]


def test_scenario1_has_a_policy_rate_regime_breakdown(built):
    _, report = built
    text = report.render()
    assert re.search(r"^## \d+\. Macro regime breakdown", text, flags=re.MULTILINE)
    assert "| rising |" in text and "| not rising |" in text
    assert "macro" in text.lower() and "market-wide" in text


def test_scenario1_never_claims_macro_evidence_is_missing(built):
    _, report = built
    assert "fundamental and macro evidence" not in report.render().lower()


def test_sign_test_wording_fits_the_number_of_passes():
    assert scenario1.passes_wording(1, 6) == "A single pass among 6 tests is weak evidence."
    assert scenario1.passes_wording(2, 6).startswith("2 passes among 6 tests")
    assert "single" not in scenario1.passes_wording(2, 6)


def test_persistence_section_says_episodes_are_counted_per_row(built):
    _, report = built
    text = report.render()
    section = text[text.index("Persistent and temporary laggards") :]
    section = section[: section.index("\n## ")]
    assert "counted inside each row" in section


def test_scenario1_false_positive_rate_is_one_minus_hit_rate_on_the_same_set(built):
    inputs, _ = built
    obs = scenario1.laggard_observations(
        *scenario1.laggard_frames(inputs), start="2020-01-01", end="2024-12-31"
    )
    for horizon in scenario1.HORIZONS:
        for primary in (True, False):
            row = scenario1.horizon_summary(obs, horizon, primary=primary)
            assert row["laggard_days"] > 0
            values = obs.loc[obs[f"out_{horizon}"].notna(), f"out_{horizon}"]
            if primary:
                values = values[obs["primary"]]
            assert len(values) == row["laggard_days"]
            assert row["false_positive_rate_pct"] == round(100 * (values <= 0).mean(), 2)
            assert row["hit_rate_pct"] == round(100 * (values > 0).mean(), 2)
            assert round(row["hit_rate_pct"] + row["false_positive_rate_pct"], 2) == 100.0


def test_scenario1_10_day_numbers_match_the_preregistered_study(built):
    inputs, _ = built
    frames = scenario1.laggard_frames(inputs)
    study = scenarios.laggard_study(*frames, start="2020-01-01", end="2024-12-31")
    obs = scenario1.laggard_observations(*frames, start="2020-01-01", end="2024-12-31")
    for name, primary in (("primary", True), ("secondary", False)):
        ours = scenario1.horizon_summary(obs, 10, primary=primary)
        for key in (
            "laggard_days",
            "episodes",
            "hit_rate_pct",
            "median_catch_up_pct",
            "false_positive_rate_pct",
        ):
            assert ours[key] == study[name][key], (name, key)


def test_persistent_laggards_use_only_past_days():
    index = pd.bdate_range("2021-01-01", periods=100)
    lag = pd.Series(-0.01, index=index)
    lag.iloc[10] = 0.01  # breaks the run
    run = scenario1.lag_run_days(lag)
    assert run.iloc[9] == 10 and run.iloc[10] == 0 and run.iloc[11] == 1
    assert run.iloc[-1] == 100 - 11
    assert scenario1.PERSISTENT_AFTER_DAYS == 60


def test_binomial_p_value():
    assert scenario1.binomial_p_value(5, 10) == pytest.approx(1.0)
    assert scenario1.binomial_p_value(10, 10) == pytest.approx(2 / 1024)
    assert scenario1.binomial_p_value(0, 0) is None


def test_scenario1_counts_its_sign_tests_against_chance(built):
    _, report = built
    text = report.render()
    tests = 2 * len(scenario1.HORIZONS)
    assert f"{tests} sign tests" in text
    assert f"{tests * scenario1.ALPHA:.1f} expected by chance alone" in text


def test_p_values_show_three_decimals():
    assert scenario1.format_p(0.04712) == "0.047"
    assert scenario1.format_p(None) == "n/a"


def test_cli_refuses_unknown_scenarios(capsys):
    from bist_harness.reports.__main__ import main

    assert main(["9"]) == 2


# --- Scenario 2: weekday and multi-day patterns ------------------------------------------


def _scenario2_inputs():
    from bist_harness.reports import scenario2

    sectors = {
        "Alpha": PeerGroup("Alpha", ("THYAO", "AAA", "AAB"), ("AAR",)),
        "Beta": PeerGroup("Beta", ("BBA",), ("BBR",)),
    }
    histories, closes, groups = {}, {}, {}
    for seed, group in enumerate(sectors.values(), start=1):
        for offset, member in enumerate(group.members):
            frame = ohlcv(DAYS, seed=10 * seed + offset)
            closes[member] = frame["Close"]
            if member in group.universe:
                histories[member] = frame
        groups.update({ticker: group for ticker in group.universe})
    return scenario2.Inputs(
        histories=histories, closes=closes, groups=groups, benchmark=ohlcv(DAYS, seed=99)["Close"]
    )


def _recorded_scenario2_rows():
    def numbers(p, p_bonf, edge):
        return {
            "occurrences": 100,
            "p_value": p,
            "p_value_bonferroni": p_bonf,
            "edge_pct": edge,
            "best_weekday": None,
        }

    return [
        {  # significant after the correction, sign flipped in the test period
            "ticker": "AAA",
            "pattern": "MON_WEAK_FRI_STRONG",
            "preregistered": True,
            "discovery": numbers(0.001, 0.005, 0.30),
            "test": numbers(0.5, 1.0, -0.10),
            "supported": False,
        },
        {  # significant after the correction and kept its sign: supported
            "ticker": "BBA",
            "pattern": "POST_LARGE_DOWN_REVERSION",
            "preregistered": True,
            "discovery": numbers(0.002, 0.01, 0.50),
            "test": numbers(0.2, 1.0, 0.40),
            "supported": True,
        },
        {  # significant only before the correction, sign flipped
            "ticker": "AAB",
            "pattern": "THREE_DOWN_TWO_UP",
            "preregistered": True,
            "discovery": numbers(0.03, 0.15, 0.20),
            "test": numbers(0.6, 1.0, -0.30),
            "supported": False,
        },
        {  # never significant
            "ticker": "THYAO",
            "pattern": "END_OF_WEEK_CONTINUATION",
            "preregistered": False,
            "discovery": numbers(0.4, 1.0, 0.05),
            "test": numbers(0.7, 1.0, -0.02),
            "supported": False,
        },
    ]


@pytest.fixture(scope="module")
def scenario2_built():
    from bist_harness.reports import scenario2

    inputs = _scenario2_inputs()
    preregistered = scenarios.calendar_study(
        inputs.histories, discovery=("2020-01-01", "2024-12-31")
    )
    rows = _recorded_scenario2_rows()
    test_numbers = {
        "source": "runs/study-test-20261117-211858.json",
        "period": ("2025-01-01", "2026-11-13"),
        "numbers": {
            "rows": rows,
            "counts": scenarios.pattern_counts(rows, stocks=4),
            "supported": [
                {"ticker": "BBA", "pattern": "POST_LARGE_DOWN_REVERSION", "preregistered": True}
            ],
        },
    }
    report = scenario2.build(inputs, preregistered=preregistered, test_numbers=test_numbers)
    return inputs, report


def test_scenario2_reports_the_number_of_tests_and_expected_false_passes(scenario2_built):
    from bist_harness.reports import scenario2
    from bist_harness.tools.calendar_patterns import PATTERNS

    inputs, report = scenario2_built
    stocks, sectors = len(inputs.histories), len({g.name for g in inputs.groups.values()})
    counted = scenario2.multiple_testing(stocks=stocks, sectors=sectors)
    tests = len(PATTERNS) * (stocks + sectors)
    assert counted["tests"] == tests
    assert counted["expected_before"] == pytest.approx(tests * 0.05)
    assert counted["expected_after"] == pytest.approx(tests * 0.05 / len(PATTERNS))
    text = report.render()
    assert re.search(r"^## \d+\. Multiple testing", text, flags=re.MULTILINE)
    assert f"{tests} pattern tests" in text
    assert f"{tests * 0.05:.1f} would pass at 5% by chance alone" in text
    assert f"{tests * 0.05 / len(PATTERNS):.1f} after the correction" in text
    assert validator.advice_language(text) == []


def test_scenario2_marks_patterns_lost_out_of_sample(scenario2_built):
    from bist_harness.reports import scenario2

    lost = scenario2.lost_out_of_sample(_recorded_scenario2_rows())
    assert [(r["ticker"], r["pattern"], r["level"]) for r in lost] == [
        ("AAA", "MON_WEAK_FRI_STRONG", "after the correction"),
        ("AAB", "THREE_DOWN_TWO_UP", "before the correction only"),
    ]
    _, report = scenario2_built
    text = report.render()
    section = text[text.index("Seen in discovery, lost in the test period") :]
    section = section[: section.index("\n## ")]
    lost_part, kept_part = section.split("Kept their sign")
    assert "| AAA | MON_WEAK_FRI_STRONG |" in lost_part
    assert "| AAB | THREE_DOWN_TWO_UP |" in lost_part
    assert "BBA" not in lost_part  # the supported row is not called lost
    assert "| BBA | POST_LARGE_DOWN_REVERSION |" in kept_part


def test_scenario2_discovery_tables_ignore_bars_after_discovery(scenario2_built):
    from bist_harness.reports import scenario2

    inputs, _ = scenario2_built
    report = scenario2.build(
        inputs,
        preregistered=scenarios.calendar_study(
            inputs.histories, discovery=("2020-01-01", "2024-12-31")
        ),
        test_numbers={"source": None},
    )
    histories = {t: _with_extreme_bars_after_discovery(h) for t, h in inputs.histories.items()}
    closes = {
        m: _with_extreme_bars_after_discovery(s.to_frame("Close"))["Close"]
        for m, s in inputs.closes.items()
    }
    benchmark = _with_extreme_bars_after_discovery(inputs.benchmark.to_frame("Close"))["Close"]
    changed = scenario2.Inputs(histories, closes, inputs.groups, benchmark)
    again = scenario2.build(
        changed,
        preregistered=scenarios.calendar_study(histories, discovery=("2020-01-01", "2024-12-31")),
        test_numbers={"source": None},
    )
    before, after = _discovery_sections(report.render()), _discovery_sections(again.render())
    assert len(before) >= 5 and before == after


def test_scenario2_sector_index_needs_the_day_before():
    from bist_harness.reports._calendar import sector_frame

    days = pd.bdate_range("2021-01-04", periods=5)
    a = pd.Series([100.0, 110.0, 121.0, 133.1, 146.41], index=days)  # +10% a day
    b = pd.Series([100.0, None, 100.0, 100.0, 100.0], index=days).dropna()  # gap on day 2
    index = sector_frame({"A": a, "B": b}, PeerGroup("G", ("A",), ("B",)))["Close"]
    returns = (index / index.shift(1) - 1).dropna().round(4).tolist()
    # day 3: B has no close on day 2, so only the +10% of A counts (no 2-day return of B)
    assert returns == [0.1, 0.05, 0.05]


def test_scenario2_layout_and_labels(scenario2_built):
    _, report = scenario2_built
    text = report.render()
    numbers = _section_numbers(text)
    assert numbers == list(range(1, len(numbers) + 1))
    windows = [h for h in re.findall(r"^## \d+\. .*$", text, flags=re.MULTILINE) if "Window" in h]
    assert len(windows) == len(common.WINDOWS)
    assert all(common.PREREG_NOTE in h for h in windows)
    assert "K-014" in text and "THYAO" in text


# --- Scenario 3: technical reversal events -----------------------------------------------


def _scenario3_inputs():
    from bist_harness.reports import scenario3

    histories = {t: ohlcv(DAYS, seed=s) for t, s in (("ASELS", 3), ("AAA", 4), ("AAB", 5))}
    return scenario3.Inputs(histories=histories, benchmark=ohlcv(DAYS, seed=99)["Close"])


@pytest.fixture(scope="module")
def scenario3_built():
    from bist_harness.reports import scenario3

    inputs = _scenario3_inputs()
    preregistered = scenarios.event_study(
        inputs.histories, inputs.benchmark, start="2020-01-01", end="2024-12-31"
    )
    test_numbers = {
        "source": "runs/study-test-20261117-211858.json",
        "period": ("2025-01-01", "2026-11-13"),
        "numbers": {
            "BOLLINGER_LOWER_TOUCH:BULLISH": {
                "events": 40,
                "evaluated_5d": 40,
                "bounce_rate_5d_pct": 45.0,
                "mean_5d_return_pct": -0.2,
                "median_5d_return_pct": -0.1,
            }
        },
    }
    report = scenario3.build(inputs, preregistered=preregistered, test_numbers=test_numbers)
    return inputs, report


def _records(directions, five_day):
    return pd.DataFrame(
        {
            "family": "X",
            "direction": directions,
            "date": [str(d.date()) for d in pd.bdate_range("2021-01-04", periods=len(five_day))],
            **{f"forward_{h}d_return_pct": five_day for h in (1, 3, 5, 10)},
            "reversal_strength_pct": [1.0] * len(five_day),
        }
    )


def test_scenario3_counts_include_cost_and_out_of_sample_split(scenario3_built):
    from bist_harness.reports import scenario3

    row = scenario3.family_summary(_records(["BULLISH"] * 3, [1.0, -0.5, 2.0]))
    assert row["evaluated"] == 3 and row["bounces"] == 2 and row["failures"] == 1
    assert row["directional_5d_after_cost_pct"] == round((2.5 / 3) - scenario3.COST_PCT, 2)
    bearish = scenario3.family_summary(_records(["BEARISH"] * 2, [-1.0, 0.5]))
    assert bearish["bounces"] == 1
    assert bearish["directional_5d_after_cost_pct"] == round(0.25 - scenario3.COST_PCT, 2)
    assert scenario3.COST_PCT == 0.1

    days = pd.bdate_range("2020-01-01", "2024-12-31")
    split = scenario3.split_labels(pd.Series(days), calendar=days)
    cut = int(len(days) * scenario3.TRAIN_RATIO)
    assert (split.iloc[:cut] == "in-sample").all()
    assert (split.iloc[cut:] == "out-of-sample").all()

    _, report = scenario3_built
    text = report.render()
    assert "after cost" in text and "0.10" in text
    assert re.search(r"^## \d+\. Out-of-sample split", text, flags=re.MULTILINE)
    assert "In-sample bounce rate %" in text and "Out-of-sample bounce rate %" in text
    assert validator.advice_language(text) == []


def test_scenario3_flags_small_samples(scenario3_built):
    from bist_harness.reports import scenario3

    assert scenario3.SMALL_SAMPLE == 30
    assert "n < 30" in scenario3.sample_note(29)
    assert scenario3.sample_note(30) == ""
    assert scenario3.sample_note(3)  # the very small warning is kept
    row = scenario3.family_summary(_records(["BULLISH"] * 25, [0.5] * 25))
    assert "n < 30" in row["sample_note"]
    _, report = scenario3_built
    assert "n < 30" in report.render()  # combined events on three stocks are rare


def test_scenario3_sign_test_uses_the_unconditional_share():
    from bist_harness.reports import scenario3

    for successes, trials in ((10, 10), (5, 10), (3, 17), (0, 4)):
        assert scenario3.binomial_p_value(successes, trials) == pytest.approx(
            scenario1.binomial_p_value(successes, trials)
        )
    # 60 of 100 is far from 50% but exactly the yardstick when 60% of all moves are up
    assert scenario3.binomial_p_value(60, 100, 0.6) == pytest.approx(1.0)
    assert scenario3.binomial_p_value(60, 100, 0.5) < 0.06
    bullish = scenario3.family_summary(
        _records(["BULLISH"] * 40, [1.0] * 24 + [-1.0] * 16), up_share=60.0
    )
    bearish = scenario3.family_summary(
        _records(["BEARISH"] * 40, [-1.0] * 16 + [1.0] * 24), up_share=60.0
    )
    assert bullish["yardstick_pct"] == 60.0 and bearish["yardstick_pct"] == 40.0
    assert bullish["p_value"] == pytest.approx(1.0) and bearish["p_value"] == pytest.approx(1.0)


def test_scenario3_trend_regime_is_unknown_during_the_warm_up():
    from bist_harness.reports import scenario3
    from bist_harness.reports._reversals import trend_regime

    close = ohlcv(400, seed=5)["Close"]
    labels = trend_regime(close)
    assert (labels.iloc[:199] == "unknown").all()
    assert labels.iloc[199:].isin(["XU100 above 200-day", "XU100 below 200-day"]).all()
    table, _ = scenario3.event_table(_scenario3_inputs(), start="2020-01-01", end="2024-12-31")
    early = pd.to_datetime(table["date"]) < pd.Timestamp("2020-10-01")
    assert early.any() and (table.loc[early, "trend_regime"] == "unknown").all()


def test_scenario3_has_no_kama_price_cross_family(scenario3_built):
    from bist_harness.reports import scenario3

    frame = scenario3.add_all_indicators(ohlcv(300, seed=3))
    assert not any(k.startswith("KAMA_PRICE_CROSS") for k in scenario3.family_masks(frame))
    _, report = scenario3_built
    assert "KAMA_PRICE_CROSS" not in report.render()


def _with_extreme_bars_after_discovery(frame):
    """The same data with wild prices after 2024-12-31."""
    out = frame.copy()
    later = out.index > pd.Timestamp("2024-12-31")
    factor = np.where(np.arange(later.sum()) % 2 == 0, 3.0, 0.2)
    for column in ("Open", "High", "Low", "Close"):
        if column in out:
            out.loc[later, column] = out.loc[later, column].to_numpy() * factor
    return out


def _discovery_sections(text: str) -> list[str]:
    parts = re.split(r"(?m)^## \d+\. ", text)
    return [p for p in parts if p.split("\n", 1)[0].rstrip().endswith("(discovery)")]


def test_scenario3_discovery_tables_ignore_bars_after_discovery(scenario3_built):
    from bist_harness.reports import scenario3

    inputs, report = scenario3_built
    changed = scenario3.Inputs(
        histories={t: _with_extreme_bars_after_discovery(h) for t, h in inputs.histories.items()},
        benchmark=_with_extreme_bars_after_discovery(inputs.benchmark.to_frame("Close"))["Close"],
    )
    again = scenario3.build(
        changed,
        preregistered=scenarios.event_study(
            changed.histories, changed.benchmark, start="2020-01-01", end="2024-12-31"
        ),
        test_numbers={"source": None},
    )
    before, after = _discovery_sections(report.render()), _discovery_sections(again.render())
    assert len(before) >= 10 and before == after


def test_scenario3_layout_and_labels(scenario3_built):
    _, report = scenario3_built
    text = report.render()
    numbers = _section_numbers(text)
    assert numbers == list(range(1, len(numbers) + 1))
    windows = [h for h in re.findall(r"^## \d+\. .*$", text, flags=re.MULTILINE) if "Window" in h]
    assert len(windows) == len(common.WINDOWS)
    assert all(common.PREREG_NOTE in h for h in windows)
    assert "ASELS" in text and "Strong combined reversal" in text
    assert "runs/study-test-20261117-211858.json" in text


# --- Scenario 4: quarterly fundamentals and price reaction -------------------------------

_INDUSTRIAL_FLOWS = {
    "revenue": 1000.0,
    "operating_profit": 150.0,
    "net_profit": 100.0,
    "parent_net_profit": 90.0,
    "depreciation": 30.0,
    "operating_cash_flow": 120.0,
}
_INDUSTRIAL_BALANCES = {
    "current_assets": 2000.0,
    "cash": 500.0,
    "short_term_investments": 50.0,
    "inventories": 400.0,
    "total_assets": 8000.0,
    "short_term_liabilities": 1500.0,
    "short_term_debt": 700.0,
    "long_term_debt": 1200.0,
    "equity": 4000.0,
    "parent_equity": 3800.0,
    "paid_in_capital": 100.0,
}
_BANK_FLOWS = {"revenue": 900.0, "net_profit": 400.0, "parent_net_profit": 400.0}
_BANK_BALANCES = {
    "total_assets": 60000.0,
    "equity": 6000.0,
    "parent_equity": 6000.0,
    "paid_in_capital": 500.0,
}


def _fundamentals():
    from bist_harness.data.fundamentals import Period

    periods = [Period(y, q) for y in (2023, 2024, 2025, 2026) for q in (1, 2, 3, 4)]
    periods = [p for p in periods if Period(2023, 1) <= p <= Period(2026, 2)]
    periods = [Period(2022, 4), *periods]
    statements, calendar = [], []
    for ticker, flows, balances, growth in (
        ("THYAO", _INDUSTRIAL_FLOWS, _INDUSTRIAL_BALANCES, 0.06),
        ("AKBNK", _BANK_FLOWS, _BANK_BALANCES, 0.04),
    ):
        for step, period in enumerate(periods):
            scale = (1 + growth) ** step
            for field, base in flows.items():
                cumulative = base * scale * period.quarter
                statements.append((ticker, period.year, period.quarter, field, cumulative))
            for field, base in balances.items():
                statements.append((ticker, period.year, period.quarter, field, base * scale))
            known = pd.bdate_range(period.end_date + pd.Timedelta(days=45), periods=1)[0]
            calendar.append(
                {
                    "ticker": ticker,
                    "year": period.year,
                    "quarter": period.quarter,
                    "published_at": known - pd.Timedelta(hours=6),
                    "known_from": known,
                    "period_end": period.end_date,
                }
            )
    statements = pd.DataFrame(
        statements, columns=["ticker", "year", "quarter", "item_code", "value"]
    ).assign(item_name="")
    return statements, pd.DataFrame(calendar)


def _scenario4_inputs():
    from bist_harness.reports import scenario4

    statements, calendar = _fundamentals()
    histories = {"THYAO": ohlcv(DAYS, seed=7), "AKBNK": ohlcv(DAYS, seed=8)}
    closes = {t: h["Close"] for t, h in histories.items()}
    closes["PGSUS"] = ohlcv(DAYS, seed=17)["Close"]
    closes["GARAN"] = ohlcv(DAYS, seed=18)["Close"]
    groups = {
        "THYAO": PeerGroup("Airlines / Transport", ("THYAO",), ("PGSUS",)),
        "AKBNK": PeerGroup("Banking", ("AKBNK",), ("GARAN",)),
    }
    return scenario4.Inputs(
        statements=statements,
        calendar=calendar,
        histories=histories,
        closes=closes,
        benchmark=ohlcv(DAYS, seed=99)["Close"],
        cpi=None,
        raw_prices={},
        groups=groups,
    )


def _recorded_reactions(calendar):
    rows = []
    trends = ["Improving", "Deteriorating", "Mixed", None]
    in_test = calendar[calendar["known_from"] >= pd.Timestamp("2025-01-01")]
    for i, row in enumerate(in_test.itertuples()):
        event = pd.Timestamp(row.known_from)
        entry = {
            "ticker": row.ticker,
            "event_day": str(event.date()),
            "base_day": str((event - pd.offsets.BDay(1)).date()),
            "peers_used": 1,
            "period": f"{row.year}Q{row.quarter}",
            "fundamental_trend": trends[i % len(trends)],
        }
        for h in (1, 5, 20):
            entry[f"return_{h}d_pct"] = round(0.3 * ((i % 5) - 2) + h * 0.1, 2)
            entry[f"abnormal_vs_index_{h}d_pct"] = round(0.2 * ((i % 3) - 1), 2)
            entry[f"abnormal_vs_peers_{h}d_pct"] = round(0.1 * ((i % 4) - 1.5), 2)
        rows.append(entry)
    return rows


@pytest.fixture(scope="module")
def scenario4_built():
    from bist_harness.reports import scenario4

    inputs = _scenario4_inputs()
    events = _recorded_reactions(inputs.calendar)
    test_numbers = {
        "source": "runs/study-test-20261117-211858.json",
        "period": ("2025-01-01", "2026-11-13"),
        "numbers": {
            "summary": {"events": len(events), "horizons": {}, "by_group": {}},
            "events": events,
        },
    }
    return inputs, events, scenario4.build(inputs, test_numbers=test_numbers)


def test_scenario4_states_sample_size_first(scenario4_built):
    inputs, _, report = scenario4_built
    known = inputs.calendar["known_from"]
    expected = int(((known >= "2023-01-01") & (known <= "2024-12-31")).sum())
    assert expected > 0
    text = report.render()
    first = re.search(r"^## 1\. (.*)$", text, flags=re.MULTILINE)
    assert first and "Sample" in first[1]
    body = text[first.end() :]
    body = body[: body.index("\n## ")]
    first_value = next(line for line in body.splitlines() if line.startswith("- "))
    assert first_value.startswith("- Disclosures in discovery")
    assert f"**{expected}**" in first_value
    assert "sample limit" in body.lower()
    assert validator.advice_language(text) == []


def test_scenario4_bank_ratios_differ_from_industrials(scenario4_built):
    from bist_harness.reports import scenario4

    industrial = dict(scenario4.metric_columns("industrial"))
    bank = dict(scenario4.metric_columns("bank"))
    for key in ("ebitda_margin_pct", "net_debt_to_ebitda", "current_ratio"):
        assert key in industrial and key not in bank
    for key in ("roa_pct", "equity_to_assets_pct"):
        assert key in bank
    assert "net interest income" in " ".join(bank.values()).lower()
    inputs, _, report = scenario4_built
    table = scenario4.breakdown_table(inputs)
    banks = table[table["financial_group"] == "bank"]
    assert len(banks) and banks["ebitda_margin_pct"].isna().all()
    assert banks["equity_to_assets_pct"].notna().all()
    text = report.render()
    section = text[text.index("Banks and insurers") :]
    section = section[: section.index("\n## ")]
    tables = "\n".join(line for line in section.splitlines() if line.startswith("|"))
    assert "EBITDA" not in tables and "Current ratio" not in tables
    assert "Equity / assets" in tables and "ROA" in tables


def test_scenario4_extra_breakdowns_are_labelled_descriptive(scenario4_built):
    from bist_harness.reports import scenario4

    _, _, report = scenario4_built
    text = report.render()
    headings = re.findall(r"^## \d+\. (.*)$", text, flags=re.MULTILINE)
    framing = ("Sample", "Settings", "Pre-registered", "Interpretation")
    extra = [h for h in headings if not h.startswith(framing)]
    assert len(extra) >= 7
    assert all(scenario4.DESCRIPTIVE in h for h in extra), extra
    assert "not causation" in text.lower()
    numbers = _section_numbers(text)
    assert numbers == list(range(1, len(numbers) + 1))


def test_scenario4_breakdowns_use_discovery_reports_only(scenario4_built):
    from bist_harness.reports import scenario4

    inputs, recorded, report = scenario4_built
    events = scenario4.discovery_events(inputs)
    assert events and all("2023-01-01" <= e["event_day"] < "2025-01-01" for e in events)
    table = scenario4.breakdown_table(inputs)
    assert len(table) == len(events)
    assert (pd.to_datetime(table["event_day"]) < pd.Timestamp("2025-01-01")).all()
    # no horizon reaches past the end of discovery
    days = pd.bdate_range("2020-01-02", periods=DAYS)
    for event in events:
        base = days.get_loc(pd.Timestamp(event["base_day"]))
        if event["return_20d_pct"] is not None:
            assert days[base + 21] <= pd.Timestamp("2024-12-31")
    # the recorded test-period events feed no breakdown: they are only quoted
    assert not {e["event_day"] for e in recorded} & set(table["event_day"])
    text = report.render()
    windows = text[text.index("Window since 2020") :].split("Interpretation and limits")[0]
    assert "vs XU100" not in windows


def test_test_period_numbers_can_read_another_key(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "study-test-20261117-211858.json").write_text(
        json.dumps({"start": "a", "end": "b", "reactions": {"summary": {"events": 3}}}),
        encoding="utf-8",
    )
    found = common.test_period_numbers(4, runs_dir=runs, key="reactions")
    assert found["numbers"] == {"summary": {"events": 3}}


def test_cli_knows_every_report():
    from bist_harness.reports.__main__ import REPORTS

    assert list(REPORTS) == ["1", "2", "3", "4", "backtest", "macro", "ml"]

"""Scenario reports (``bist_harness.reports``): layout, labels and Scenario 1 numbers.

Synthetic prices only: no test reads the real data folder or the recorded test run.
"""

from __future__ import annotations

import json
import re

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

"""Strategy and benchmark comparison report (EC-036, K-108): synthetic data only."""

from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd
import pytest

from bist_harness.backtest import runner, strategies
from bist_harness.backtest.periods import DISCOVERY
from bist_harness.data.peers import peer_group_of
from bist_harness.harness import validator
from bist_harness.mcp_server import server
from bist_harness.reports import backtest_comparison as bc
from bist_harness.reports import common

from .synth import ohlcv

TICKERS = ("AKBNK", "THYAO")
S, E = "2021-01-04", "2022-12-30"
VARIANTS = ("A_TECHNICAL", "B_TECH_SECTOR", "C_TECH_SECTOR_FUND", "D_FULL_STRUCTURED")


def _history(symbol: str, days: int = 1000, start: str = "2020-01-02") -> pd.DataFrame:
    return ohlcv(days, seed=sum(map(ord, symbol)), start=start)


def _members() -> list[str]:
    return sorted({m for t in TICKERS for m in peer_group_of(t).members})


def _features(first: str | None, days: int = 1000) -> dict[str, pd.DataFrame]:
    """Feature columns the C and D filters read; the trend is filled from ``first`` on."""
    out = {}
    for ticker in TICKERS:
        index = _history(ticker, days).index
        trend = pd.Series(None, index=index, dtype=object)
        if first is not None:
            trend[index >= pd.Timestamp(first)] = "Improving"
        out[ticker] = pd.DataFrame(
            {
                "fundamental_trend": trend,
                "fundamental_known_from": pd.NaT,
                "policy_rate_raised_60d": False,
                "kap_regulation_legal_5d": False,
            },
            index=index,
        )
    return out


@pytest.fixture
def context() -> strategies.StrategyContext:
    return strategies.StrategyContext(
        histories={t: _history(t) for t in TICKERS},
        peer_closes={m: _history(m)["Close"] for m in _members()},
        benchmark=_history("XU100")["Close"],
    )


def _inputs(first: str | None = "2023-03-10", days: int = 1000) -> bc.Inputs:
    return bc.Inputs(
        histories={t: _history(t, days) for t in TICKERS},
        peer_closes={m: _history(m, days)["Close"] for m in _members()},
        benchmark=_history("XU100", days)["Close"],
        layers=None,
        features=_features(first, days),
    )


# ---- runner -------------------------------------------------------------------------


def test_run_variant_is_the_summary_of_the_detail(context):
    detail = runner.run_variant_detail("A_TECHNICAL", context, start=S, end=E)
    assert runner.run_variant("A_TECHNICAL", context, start=S, end=E) == detail.summary
    assert list(detail.daily.columns) == ["return", "open_trades"]


def test_cost_changes_each_trade_by_the_cost_factor(context):
    free = runner.run_variant_detail("A_TECHNICAL", context, start=S, end=E, cost=0.0)
    dear = runner.run_variant_detail("A_TECHNICAL", context, start=S, end=E, cost=0.0030)
    assert len(free.trades) == len(dear.trades) > 0
    for a, b in zip(free.trades, dear.trades, strict=True):
        assert abs((1 + a.return_pct / 100) * (1 - 0.0030) ** 2 - (1 + b.return_pct / 100)) < 1e-5
    assert dear.summary["cost_per_side_pct"] == 0.3


# ---- inputs and windows -------------------------------------------------------------


def test_discovery_inputs_end_at_discovery_end():
    long = 1900  # 2020 to mid-2027: well past the discovery end
    inputs = bc.discovery_inputs(
        {t: _history(t, long) for t in TICKERS},
        {m: _history(m, long)["Close"] for m in _members()},
        _history("XU100", long)["Close"],
    )
    assert max(h.index.max() for h in inputs.histories.values()) <= pd.Timestamp("2024-12-31")
    assert inputs.benchmark.index.max() <= pd.Timestamp("2024-12-31")
    assert max(s.index.max() for s in inputs.peer_closes.values()) <= pd.Timestamp("2024-12-31")


def test_fundamental_coverage_counts_rows_before_2025():
    index = pd.bdate_range("2022-06-01", "2025-06-30")
    trend = pd.Series(None, index=index, dtype=object)
    trend[index >= pd.Timestamp("2023-03-10")] = "Improving"  # also filled through 2025
    features = {"AKBNK": pd.DataFrame({"fundamental_trend": trend}, index=index)}
    cov = bc.fundamental_coverage(features)
    assert cov["first_day"] == "2023-03-10" and cov["tickers"] == 1
    expected = int(((index >= "2023-03-10") & (index <= DISCOVERY[1])).sum())
    assert cov["rows_with_trend"] == expected


def test_fundamental_coverage_of_an_empty_layer():
    index = pd.bdate_range("2022-06-01", "2025-06-30")
    only_after = pd.Series(None, index=index, dtype=object)
    only_after[index >= pd.Timestamp("2025-02-03")] = "Mixed"
    cov = bc.fundamental_coverage({"AKBNK": pd.DataFrame({"fundamental_trend": only_after})})
    assert cov == {"rows_with_trend": 0, "first_day": None, "tickers": 0}


def test_discovery_windows():
    cov = {"rows_with_trend": 900, "first_day": "2023-03-10", "tickers": 2}
    none = {"rows_with_trend": 0, "first_day": None, "tickers": 0}
    assert bc.discovery_window("A_TECHNICAL", cov) == DISCOVERY
    assert bc.discovery_window("B_TECH_SECTOR", none) == DISCOVERY
    assert bc.discovery_window("C_TECH_SECTOR_FUND", cov) == ("2023-03-10", DISCOVERY[1])
    early = {"rows_with_trend": 900, "first_day": "2022-12-30", "tickers": 2}
    assert bc.discovery_window("D_FULL_STRUCTURED", early) == ("2023-01-01", DISCOVERY[1])
    assert bc.discovery_window("E_FULL_CONTEXTUAL", cov) is None


def test_e_never_runs_on_discovery():
    cov = {"rows_with_trend": 900, "first_day": "2023-03-10", "tickers": 2}
    assert bc.discovery_window("E_FULL_CONTEXTUAL", cov) is None
    runs = bc.discovery_runs(_inputs())
    assert runs["E_FULL_CONTEXTUAL"] is None
    text = _report(runs, cov).render()
    assert "KAP disclosures start in 2025" in text


def test_discovery_runs_cover_every_cost_and_cut_c_and_d_at_the_window():
    runs = bc.discovery_runs(_inputs("2023-03-10"))
    assert list(runs) == list(strategies.VARIANTS)
    for variant in VARIANTS:
        assert sorted(runs[variant]) == sorted(bc.COSTS)
    for variant in ("C_TECH_SECTOR_FUND", "D_FULL_STRUCTURED"):
        trades = runs[variant][0.0015].trades
        assert all(t.signal_date >= "2023-03-10" for t in trades)
        assert all(t.exit_date <= DISCOVERY[1] for t in trades)
    a = runs["A_TECHNICAL"]
    assert a[0.0015].summary["cost_per_side_pct"] == 0.15
    assert a[0.0].summary["cumulative_return_pct"] > a[0.0030].summary["cumulative_return_pct"]


def test_c_and_d_have_no_discovery_counterpart_without_coverage():
    runs = bc.discovery_runs(_inputs(first=None))
    assert runs["C_TECH_SECTOR_FUND"] is None and runs["D_FULL_STRUCTURED"] is None
    cov = {"rows_with_trend": 0, "first_day": None, "tickers": 0}
    assert bc.discovery_window("C_TECH_SECTOR_FUND", cov) is None
    text = _report(runs, cov).render()
    assert text.count("no discovery counterpart") >= 2


# ---- report -------------------------------------------------------------------------


def _test_numbers(trades=(485, 33, 33, 34)) -> dict:
    def row(name, n, cumulative, excess=-10.0):
        return {
            "strategy": name,
            "trades": n,
            "cumulative_return_pct": cumulative,
            "sharpe": -0.56,
            "max_drawdown_pct": -47.33,
            "win_rate_pct": 49.28,
            "excess_vs_buy_and_hold_pct": excess,
            "excess_vs_xu100_pct": -5.5,
            "excess_vs_sector_peers_pct": -6.5,
            "flags": ["UNDERPERFORMS_BUY_AND_HOLD"],
            "sample_warning": None,
        }

    rows = {
        "A_TECHNICAL": row("A_TECHNICAL", trades[0], -30.51, -65.84),
        "B_TECH_SECTOR": row("B_TECH_SECTOR", 120, -12.0),
        "C_TECH_SECTOR_FUND": row("C_TECH_SECTOR_FUND", trades[1], -3.0),
        "D_FULL_STRUCTURED": row("D_FULL_STRUCTURED", trades[2], -3.5),
        "E_FULL_CONTEXTUAL": row("E_FULL_CONTEXTUAL", trades[3], -4.0),
    }
    return {
        "source": "runs/study-test-20261117-211858.json",
        "period": ("2025-01-01", "2026-11-13"),
        "numbers": rows,
    }


COVERAGE = {"rows_with_trend": 900, "first_day": "2023-03-10", "tickers": 2}


def _report(runs=None, coverage=COVERAGE, test_numbers=None):
    runs = bc.discovery_runs(_inputs()) if runs is None else runs
    return bc.build(test_numbers or _test_numbers(), runs, coverage)


def test_test_period_rows_are_quoted_from_the_recorded_run(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("the report must not run a backtest")

    monkeypatch.setattr(server, "run_backtest", boom)
    monkeypatch.setattr(runner, "run_variant", boom)
    monkeypatch.setattr(runner, "run_variant_detail", boom)
    runs = {v: None for v in strategies.VARIANTS}
    text = bc.build(_test_numbers(), runs, COVERAGE).render()
    assert "485" in text and "-30.51" in text
    assert "runs/study-test-20261117-211858.json" in text


def test_discovery_c_d_rows_are_labelled_exploratory():
    text = _report().render()
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    labelled = [h for h in headings if common.EXPLORATORY_NOTE in h]
    assert len(labelled) == 1 and "C and D" in labelled[0]


def test_k108_count_is_written_before_the_c_and_d_rows():
    text = _report().render()
    assert "900" in text and "2023-03-10" in text
    assert text.index("2023-03-10") < text.index("no discovery counterpart") or (
        "no discovery counterpart" not in text
    )


def test_conclusion_selects_no_best_variant():
    text = _report().render()
    assert "No variant is selected as the best" in text
    assert text.lower().count("best") == 1


def test_conclusion_trailing_sentence_needs_every_excess_negative():
    text = _report().render()
    assert "every variant trailed buy-and-hold in the test period" in text
    numbers = _test_numbers()
    numbers["numbers"]["B_TECH_SECTOR"]["excess_vs_buy_and_hold_pct"] = 4.0
    text = _report(test_numbers=numbers).render()
    assert "every variant trailed buy-and-hold" not in text


def test_c_d_e_trade_counts_are_read_from_the_recorded_run():
    text = _report(test_numbers=_test_numbers(trades=(485, 31, 33, 36))).render()
    assert "31, 33 and 36 trades" in text
    assert "differ by at most 5 trades" in text


def test_report_states_the_a_definition_difference():
    text = _report().render()
    for phrase in ("MACD", "support/resistance", "RSI local trough"):
        assert phrase in text
    assert "not changed after pre-registration" in text
    assert "equal weight" in text and "optimi" in text


def test_cost_sensitivity_has_three_costs():
    text = _report().render()
    header = [line for line in text.splitlines() if "0.00%" in line and line.startswith("|")]
    assert header and all("0.15%" in h and "0.30%" in h for h in header)


def test_report_is_deterministic_and_png_byte_identical(tmp_path):
    inputs = _inputs()
    runs = bc.discovery_runs(inputs)
    assert _report(runs).render() == _report(runs).render()
    first = bc.equity_figure(
        {v: r[0.0015] for v, r in runs.items() if r}, tmp_path / "one" / "equity.png"
    )
    second = bc.equity_figure(
        {v: r[0.0015] for v, r in runs.items() if r}, tmp_path / "two" / "equity.png"
    )
    digests = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (first, second)]
    assert digests[0] == digests[1]
    assert first.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_report_carries_no_advice_language():
    assert validator.advice_language(_report().render()) == []


def test_exploratory_note_constant():
    assert common.EXPLORATORY_NOTE == "exploratory discovery analysis, not pre-registered"


# ---- real data ----------------------------------------------------------------------


@pytest.mark.real_data
def test_real_discovery_a_and_b_match_the_recorded_results():
    runs = bc.discovery_runs(bc.load_inputs())
    assert runs["A_TECHNICAL"][0.0015].summary["cumulative_return_pct"] == 244.98
    assert runs["B_TECH_SECTOR"][0.0015].summary["cumulative_return_pct"] == 225.02
    assert np.isfinite(runs["A_TECHNICAL"][0.0].summary["sharpe"])


# ---- why C and D can be identical (M11) ----------------------------------------------


def test_rate_rise_filter_days_are_the_flagged_days_of_the_window():
    index = pd.bdate_range("2024-02-01", "2024-12-31")
    flag = pd.Series(False, index=index)
    flag[(index >= "2024-02-01") & (index <= "2024-05-21")] = True
    features = {"AKBNK": pd.DataFrame({"policy_rate_raised_60d": flag}, index=index)}
    blocked = bc.rate_rise_filter_days(features, ("2024-02-02", "2024-12-31"))
    assert blocked["first"] == "2024-02-02" and blocked["last"] == "2024-05-21"
    assert blocked["days"] == int(flag.loc["2024-02-02":].sum())
    assert bc.rate_rise_filter_days({}, ("2024-02-02", "2024-12-31"))["days"] == 0


def test_the_report_explains_why_c_and_d_are_identical():
    runs = bc.discovery_runs(_inputs())
    assert runs["C_TECH_SECTOR_FUND"] and runs["C_TECH_SECTOR_FUND"][0.0015].trades
    runs["D_FULL_STRUCTURED"] = runs["C_TECH_SECTOR_FUND"]  # the identical case
    trades = runs["C_TECH_SECTOR_FUND"][0.0015].trades
    blocked = {"days": 72, "first": "2020-01-01", "last": "2020-02-01"}
    text = bc.build(_test_numbers(), runs, COVERAGE, rate_rise=blocked).render()
    assert f"C and D made the same {len(trades)} trades" in text
    assert "removed none" in text and "2020-02-01" in text and "72 days" in text
    # different trade sets: no such sentence
    runs["D_FULL_STRUCTURED"] = None
    assert "made the same" not in bc.build(_test_numbers(), runs, COVERAGE).render()

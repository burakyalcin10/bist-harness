"""Optional ML prediction study (EC-038, K-107): synthetic data only; real-data check marked."""

from __future__ import annotations

import hashlib
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bist_harness.backtest import engine
from bist_harness.backtest.periods import DISCOVERY
from bist_harness.data.peers import peer_group_of
from bist_harness.harness import validator
from bist_harness.ml import dataset, model, signals
from bist_harness.reports import backtest_comparison as bc
from bist_harness.reports import common
from bist_harness.reports import ml_prediction as mlp

from .synth import ohlcv

TICKERS = ("AKBNK", "THYAO", "PGSUS", "KCHOL", "EREGL", "KRDMD")
DAYS = 1650  # 2020-01-02 to mid-2026: the data end lies in the test period
CALENDAR = pd.date_range("2020-01-02", periods=DAYS, freq="B")
SRC = Path(__file__).resolve().parents[1] / "src"


def _members() -> list[str]:
    return sorted({m for t in TICKERS for m in peer_group_of(t).members})


def _layers() -> dict:
    rng = np.random.default_rng(5)
    level = 6.0 * np.exp(np.cumsum(rng.normal(0.001, 0.01, DAYS)))
    periods = pd.date_range("2019-12-31", periods=80, freq="ME")
    cpi = pd.DataFrame(
        {
            "period": periods,
            "annual_pct": np.linspace(10.0, 80.0, len(periods)),
            "monthly_pct": 1.0,
            "published": periods + pd.Timedelta(days=3),
        }
    )
    policy = pd.DataFrame(
        {
            "effective_date": pd.to_datetime(
                ["2019-06-01", "2020-09-25", "2021-09-24", "2023-06-23", "2024-12-27"]
            ),
            "rate": [12.0, 10.25, 18.0, 15.0, 47.5],
        }
    )
    fx = pd.DataFrame({"USDTRY": level}, index=CALENDAR)
    return {"macro": {"fx": fx, "policy_rate": policy, "cpi": cpi}}


def _bars(symbol: str) -> pd.DataFrame:
    return ohlcv(DAYS, seed=sum(map(ord, symbol)))


def _inputs(layers: dict | None = None, *, tickers=TICKERS) -> bc.Inputs:
    histories = {t: _bars(t) for t in tickers}
    peers = {m: _bars(m)["Close"] for m in _members()}
    return bc.discovery_inputs(
        histories, peers, _bars("XU100")["Close"], _layers() if layers is None else layers
    )


@pytest.fixture(scope="module")
def inputs() -> bc.Inputs:
    return _inputs()


@pytest.fixture(scope="module")
def xu100() -> pd.DataFrame:
    return _bars("XU100")


@pytest.fixture(scope="module")
def data(inputs, xu100) -> pd.DataFrame:
    return dataset.build_dataset(inputs, benchmark_bars=xu100)


@pytest.fixture(scope="module")
def counted(inputs, xu100):
    return dataset.build_dataset_counted(inputs, benchmark_bars=xu100)


@pytest.fixture(scope="module")
def calendar(inputs) -> pd.DatetimeIndex:
    return inputs.benchmark.index


@pytest.fixture(scope="module")
def results(inputs, xu100) -> dict:
    return mlp.study(inputs, benchmark_bars=xu100)


# ---- labels -----------------------------------------------------------------------------


def test_labels_follow_the_engine_timing():
    # stock opens 100 on t+1 and closes 110 on t+10; XU100 opens 100, closes 105
    stock = ohlcv(40, seed=3)
    xu100 = ohlcv(40, seed=4)
    t = stock.index[5]
    for frame, last in ((stock, 110.0), (xu100, 105.0)):
        frame.iloc[6, frame.columns.get_loc("Open")] = 100.0
        frame.iloc[15, frame.columns.get_loc("Close")] = last
    # next day: the stock lags the index
    stock.iloc[7, stock.columns.get_loc("Open")] = 100.0
    stock.iloc[16, stock.columns.get_loc("Close")] = 101.0
    xu100.iloc[7, xu100.columns.get_loc("Open")] = 100.0
    xu100.iloc[16, xu100.columns.get_loc("Close")] = 104.0
    labels = dataset.labels(stock, xu100)
    assert labels.loc[t] == 1.0
    assert labels.loc[stock.index[6]] == 0.0


def test_labels_are_missing_when_the_window_leaves_the_data():
    stock, xu100 = ohlcv(40, seed=3), ohlcv(40, seed=4)
    labels = dataset.labels(stock, xu100)
    assert labels.iloc[-dataset.HORIZON :].isna().all()
    assert labels.iloc[: -dataset.HORIZON].notna().all()


def test_labels_never_use_prices_after_discovery():
    inputs = _inputs()
    data = dataset.build_dataset(inputs, benchmark_bars=_bars("XU100"))
    calendar = inputs.benchmark.index
    last = data["date"].max()
    assert last <= pd.Timestamp("2024-12-31")
    # the label window of the last row ends inside discovery
    assert calendar.get_loc(last) + dataset.HORIZON <= calendar.get_loc(pd.Timestamp("2024-12-31"))
    # a day later than that is dropped, not filled with 2025 prices
    assert data["date"].max() < pd.Timestamp("2024-12-31")


# ---- dataset ----------------------------------------------------------------------------


def test_dataset_columns_and_dropped_rows(data, counted):
    frame, counts = counted
    assert not frame.attrs and not data.attrs  # the counts are explicit, not in df.attrs
    assert list(data.columns) == ["ticker", "date", *dataset.FEATURES, "label"]
    assert set(data["label"].unique()) <= {0.0, 1.0}
    assert not data[[*dataset.NUMERIC, *dataset.CATEGORICAL, "label"]].isna().any().any()
    assert data["date"].min() >= pd.Timestamp(DISCOVERY[0])
    dropped = counts.dropped
    assert dropped > 0
    assert counts.dropped_features + counts.dropped_label == dropped
    assert counts.candidates == len(data) + dropped
    # the last ten days of discovery lose their label window
    assert counts.dropped_label >= dataset.HORIZON * len(TICKERS)


def test_feature_columns_exclude_fundamentals_and_kap(data):
    assert not [c for c in data.columns if c.startswith(("fundamental_", "kap_"))]
    assert not [c for c in dataset.FEATURE_COLUMNS if c.startswith(("fundamental_", "kap_"))]


def test_rows_without_macro_layer_are_dropped_and_counted():
    frame, counts = dataset.build_dataset_counted(_inputs(layers={}), benchmark_bars=_bars("XU100"))
    assert frame.empty
    assert counts.dropped == counts.candidates > 0
    assert counts.dropped_by_column["usdtry_change_20d_pct"] > 0


def test_one_hot_columns_are_the_same_in_every_fold(data, calendar):
    seen = set()
    for fold in dataset.folds(data, calendar):
        for part in (fold.train, fold.valid):
            seen.add(tuple(dataset.feature_matrix(data.loc[part]).columns))
    assert seen == {tuple(dataset.FEATURE_COLUMNS)}
    assert len(dataset.FEATURE_COLUMNS) == (
        len(dataset.NUMERIC)
        + len(dataset.BOOLEAN)
        + sum(len(v) for v in dataset.CATEGORIES.values())
    )


def test_feature_matrix_rejects_an_unknown_category(data):
    bad = data.head(3).copy()
    bad["rsi_state"] = "Mystery"
    with pytest.raises(ValueError, match="rsi_state"):
        dataset.feature_matrix(bad)


def test_folds_expand_and_embargo_the_start_of_each_validation_year(data, calendar):
    fs = dataset.folds(data, calendar)
    assert [f.year for f in fs] == [2022, 2023, 2024]
    for f in fs:
        assert data.loc[f.train, "date"].max() < pd.Timestamp(f"{f.year}-01-01")
        assert data.loc[f.train, "date"].min() >= pd.Timestamp("2020-01-01")
        first_valid = data.loc[f.valid, "date"].min()
        assert first_valid == calendar[calendar.year == f.year][dataset.EMBARGO_DAYS]
        assert data.loc[f.valid, "date"].max() <= pd.Timestamp(f"{f.year}-12-31")
        assert not set(f.train) & set(f.valid)
    assert len(fs[0].train) < len(fs[1].train) < len(fs[2].train)


def test_training_labels_end_before_the_first_validation_day(data, calendar):
    """The embargo: no training label window reaches the first validation signal day."""
    for fold in dataset.folds(data, calendar):
        last_train = data.loc[fold.train, "date"].max()
        first_valid = data.loc[fold.valid, "date"].min()
        assert calendar.get_loc(last_train) + dataset.HORIZON < calendar.get_loc(first_valid)


# ---- model, baselines and metrics ----------------------------------------------------------


def test_fit_predict_returns_probabilities_and_is_repeatable(data, calendar):
    fold = dataset.folds(data, calendar)[0]
    train, valid = data.loc[fold.train], data.loc[fold.valid]
    first, second = model.fit_predict(train, valid), model.fit_predict(train, valid)
    assert first.shape == (len(valid),)
    assert ((first >= 0) & (first <= 1)).all()
    assert np.array_equal(first, second)


def test_baselines_majority_and_seeded_random():
    labels = pd.Series([1.0] * 70 + [0.0] * 30)
    first = model.baselines(labels, 1000)
    second = model.baselines(labels, 1000)
    assert set(first) == {"majority", "random"}
    assert (first["majority"] == 1).all() and len(first["majority"]) == 1000
    assert np.array_equal(first["random"], second["random"])
    assert abs(first["random"].mean() - 0.7) < 0.05
    other = model.baselines(labels, 1000, seed=model.SEED + 1)
    assert not np.array_equal(first["random"], other["random"])
    assert (model.baselines(pd.Series([0.0, 0.0, 1.0]), 5)["majority"] == 0).all()


def test_classification_metrics_match_a_hand_count():
    metrics = model.classification_metrics([1, 0, 1, 1], [1, 0, 0, 1])
    assert metrics["accuracy"] == 0.75
    assert metrics["precision"] == 1.0
    assert metrics["recall"] == pytest.approx(2 / 3)
    assert metrics["f1"] == pytest.approx(0.8)
    assert metrics["confusion"] == [[1, 0], [1, 2]]


def test_metrics_with_no_predicted_positives_use_zero_division():
    metrics = model.classification_metrics([1, 0, 1], [0, 0, 0])
    assert metrics["precision"] == 0.0 and metrics["f1"] == 0.0
    assert metrics["confusion"] == [[1, 0], [2, 0]]


# ---- signals ----------------------------------------------------------------------------


def _day_frame(n: int, day: str = "2022-03-01") -> tuple[pd.DataFrame, np.ndarray]:
    tickers = [f"T{i:02d}" for i in range(n)]
    frame = pd.DataFrame({"ticker": tickers, "date": pd.Timestamp(day)})
    proba = np.linspace(0.2, 0.8, n)[np.random.default_rng(1).permutation(n)]
    return frame, proba


def test_top_share_signals_pick_per_day_top_decile():
    frame, proba = _day_frame(30)
    picked = signals.top_share_signals(frame, proba)
    chosen = sorted(t for t, s in picked.items() if s.any())
    assert len(chosen) == 3 == math.ceil(dataset.TOP_SHARE * 30)
    expected = sorted(frame["ticker"].to_numpy()[np.argsort(-proba)[:3]])
    assert chosen == expected


def test_top_share_is_chosen_each_day_from_that_days_rows_only():
    first, p1 = _day_frame(30, "2022-03-01")
    second, p2 = _day_frame(30, "2022-03-02")
    # day two is uniformly more confident; a year-wide cutoff would pick only day two
    frame = pd.concat([first, second], ignore_index=True)
    proba = np.concatenate([p1, p2 + 5.0])
    picked = signals.top_share_signals(frame, proba)
    by_day = {
        day: sum(bool(s.get(pd.Timestamp(day), False)) for s in picked.values())
        for day in ("2022-03-01", "2022-03-02")
    }
    assert by_day == {"2022-03-01": 3, "2022-03-02": 3}


def test_top_share_signals_round_the_count_up():
    frame, proba = _day_frame(5)
    picked = signals.top_share_signals(frame, proba)
    assert sum(s.any() for s in picked.values()) == 1


def test_signal_backtest_uses_engine_timing_and_cost():
    history = ohlcv(60, seed=9)
    benchmark = ohlcv(60, seed=10)["Close"]
    day = history.index[20]
    picked = {"AAA": pd.Series([True], index=pd.DatetimeIndex([day]))}
    summary = signals.signal_backtest(
        picked,
        {"AAA": history},
        benchmark,
        start=str(day.date()),
        end=str(history.index[-1].date()),
    )
    trade = summary["trade_sample"][0]
    entry, exit_ = history["Open"].iloc[21], history["Close"].iloc[30]
    assert trade["signal_date"] == str(day.date())
    assert trade["entry_date"] == str(history.index[21].date())
    assert trade["exit_date"] == str(history.index[20 + engine.HOLDING_DAYS].date())
    assert trade["return_pct"] == round((exit_ / entry * (1 - engine.COST) ** 2 - 1) * 100, 4)
    assert summary["trades"] == 1 and summary["signals"] == 1
    assert "benchmark_buy_and_hold_return_pct" in summary and "excess_vs_xu100_pct" in summary


def test_signal_backtest_follows_a_trade_past_the_window_end():
    history = ohlcv(60, seed=9)
    benchmark = ohlcv(60, seed=10)["Close"]
    day = history.index[20]
    picked = {"AAA": pd.Series([True], index=pd.DatetimeIndex([day]))}
    summary = signals.signal_backtest(
        picked, {"AAA": history}, benchmark, start=str(day.date()), end=str(day.date())
    )
    assert summary["trades"] == 1
    assert summary["window"][1] == str(history.index[30].date())


# ---- report -----------------------------------------------------------------------------


def _sections(text: str) -> dict[str, str]:
    parts = re.split(r"^## \d+\. ", text, flags=re.M)[1:]
    return {part.split("\n", 1)[0]: part for part in parts}


def _section(text: str, start: str) -> str:
    found = [body for title, body in _sections(text).items() if title.startswith(start)]
    assert len(found) == 1, start
    return found[0]


def test_study_results_cover_every_fold(results):
    assert [f["year"] for f in results["folds"]] == [2022, 2023, 2024]
    for fold in results["folds"]:
        assert set(fold["ml"]) == {"model", "majority", "random"}
        assert fold["finance"]["signals"] > 0
    assert (
        results["dropped"]["total"] == results["dropped"]["features"] + results["dropped"]["label"]
    )
    assert results["last_row"] <= "2024-12-31"


def test_ml_report_separates_ml_and_finance_metrics(results):
    text = mlp.build(results).render()
    ml = _section(text, "ML metrics")
    finance = _section(text, "Finance metrics")
    assert "Sharpe" not in ml and "Sharpe" in finance
    assert "F1" in ml and "F1" not in finance
    assert "Accuracy" in ml and "Accuracy" not in finance
    confusion = _section(text, "Confusion matrices")
    assert "Sharpe" not in confusion
    for title in _sections(text):
        if title.startswith(("Question", "Features", "Splits")):
            assert "Sharpe" not in _section(text, title)


def test_ml_report_has_the_two_explanations_and_no_test_period(results):
    text = mlp.build(results).render()
    assert "Prediction ≠ profitable strategy" in text
    assert "LLM confidence ≠ statistical probability" in text
    assert "not evaluated on the test period (K-107)" in text
    assert not re.search(r"202[56]", text)
    assert common.EXPLORATORY_NOTE in text and common.EDUCATIONAL_NOTE in text
    assert "PREDICTION_REQUEST" in text
    assert "dropped" in text.lower()


def test_ml_report_names_the_dropped_rows_and_their_reason(results):
    text = mlp.build(results).render()
    section = _section(text, "Features")
    assert f"{results['dropped']['total']:,}" in section
    assert "label window" in section
    assert "fundamental" in section.lower() and "KAP" in section


def test_ml_report_carries_no_advice_language(results):
    assert validator.advice_language(mlp.build(results).render()) == []


def test_ml_report_is_deterministic(inputs, xu100):
    first = mlp.build(mlp.study(inputs, benchmark_bars=xu100)).render().encode("utf-8")
    second = mlp.build(mlp.study(inputs, benchmark_bars=xu100)).render().encode("utf-8")
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()


def test_ml_report_warns_about_few_signals(results):
    text = mlp.build(results).render()
    finance = _section(text, "Finance metrics")
    assert "signals" in finance.lower()


# ---- isolation --------------------------------------------------------------------------


def test_harness_never_imports_ml_or_sklearn():
    code = (
        "import sys\n"
        "import bist_harness.harness.machine, bist_harness.mcp_server.server\n"
        "import bist_harness.demo\n"
        "bad = [m for m in sys.modules if m == 'sklearn' or m.startswith('sklearn.') "
        "or m == 'bist_harness.ml' or m.startswith('bist_harness.ml.')]\n"
        "print(bad)\n"
        "sys.exit(1 if bad else 0)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_only_ml_model_imports_sklearn():
    pattern = re.compile(r"^\s*(import|from)\s+sklearn\b", re.M)
    found = sorted(
        path.relative_to(SRC).as_posix()
        for path in SRC.rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
    )
    assert found == ["bist_harness/ml/model.py"]


def test_cli_knows_every_report():
    from bist_harness.reports.__main__ import CHOICES, REPORTS

    assert list(REPORTS) == ["1", "2", "3", "4", "backtest", "macro", "ml"]
    assert list(CHOICES)[-2:] == ["ml", "all"]
    assert REPORTS["ml"] is mlp.generate


@pytest.mark.skipif(os.environ.get("BIST_REAL_DATA") != "1", reason="real data only")
@pytest.mark.real_data
def test_real_report_is_deterministic_and_stays_in_discovery(tmp_path):
    digests = []
    for name in ("a", "b"):
        path = mlp.generate(tmp_path / name)
        digests.append(hashlib.sha256(path.read_bytes()).hexdigest())
    assert digests[0] == digests[1]
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"202[56]", text)
    assert validator.advice_language(text) == []


# ---- fix round 1 ------------------------------------------------------------------------


def test_signal_backtest_takes_a_fixed_window_end():
    history = ohlcv(60, seed=9)
    benchmark = ohlcv(60, seed=10)["Close"]
    day = history.index[20]
    picked = {"AAA": pd.Series([True], index=pd.DatetimeIndex([day]))}
    fixed = str(history.index[40].date())
    summary = signals.signal_backtest(
        picked,
        {"AAA": history},
        benchmark,
        start=str(day.date()),
        end=str(day.date()),
        window_end=fixed,
    )
    assert summary["window"][1] == fixed
    with pytest.raises(ValueError, match="window_end"):
        signals.signal_backtest(
            picked,
            {"AAA": history},
            benchmark,
            start=str(day.date()),
            end=str(day.date()),
            window_end=str(history.index[25].date()),
        )


def test_model_and_control_share_one_benchmark_window_per_fold(results):
    for fold in results["folds"]:
        model_run, control = fold["finance"], fold["finance_random_picks"]
        assert model_run["window"] == control["window"] == tuple(fold["window"])
        for key in (
            "benchmark_buy_and_hold_return_pct",
            "benchmark_xu100_return_pct",
        ):
            assert model_run[key] == control[key]
        assert fold["window"][1] <= DISCOVERY[1]
        assert fold["window"][0] == fold["valid_start"]


def test_report_shows_the_window_and_its_length_in_both_finance_tables(results):
    text = mlp.build(results).render()
    finance = _section(text, "Finance metrics")
    assert finance.count("Window") >= 2 and finance.count("Days") >= 2
    for fold in results["folds"]:
        assert fold["window"][0] in finance and fold["window"][1] in finance


def test_report_states_the_majority_baseline_headline_from_the_numbers(results):
    text = mlp.build(results).render()
    folds = results["folds"]
    wins = sum(f["ml"]["model"]["accuracy"] > f["ml"]["majority"]["accuracy"] for f in folds)
    sentence = (
        f"The model's accuracy is above the majority-class baseline in {wins} of {len(folds)} folds"
    )
    assert sentence in _section(text, "ML metrics")
    assert sentence in text.split("## 1.")[0]  # the summary before section 1


def test_headline_follows_the_numbers_when_the_model_wins():
    fold = {
        "year": 2022,
        "ml": {
            "model": {"accuracy": 0.6},
            "majority": {"accuracy": 0.5},
            "random": {"accuracy": 0.5},
        },
    }
    assert "in 1 of 1 folds" in mlp.majority_headline([fold])
    fold["ml"]["model"]["accuracy"] = 0.4
    assert "in 0 of 1 folds" in mlp.majority_headline([fold])


def test_inflation_caveat_sits_under_the_finance_tables(results):
    finance = _section(mlp.build(results).render(), "Finance metrics")
    assert "nominal lira" in finance and "high-inflation" in finance


def test_single_class_training_falls_back_to_that_class(data):
    """Documented order: a training set with one class returns that class's constant
    probability, before any model is fitted."""
    train = data.head(50).copy()
    train["label"] = 1.0
    valid = data.tail(7)
    first, second = model.fit_predict(train, valid), model.fit_predict(train, valid)
    assert np.array_equal(first, second) and (first == 1.0).all() and len(first) == 7
    train["label"] = 0.0
    assert (model.fit_predict(train, valid) == 0.0).all()


def _merged_blocks(text: str) -> list[str]:
    """Markdown lines that would render glued to the line above (no blank line between a
    paragraph and a following paragraph, list or table, or a list or table and a paragraph)."""

    def kind(line: str) -> str:
        if line.startswith("|"):
            return "table"
        if line.startswith("- "):
            return "list"
        if line.startswith(("#", ">")):
            return line[0]
        return "text"

    lines, found = text.splitlines(), []
    for before, now in zip(lines, lines[1:], strict=False):
        if not before.strip() or not now.strip():
            continue
        a, b = kind(before), kind(now)
        if a == b and a in ("table", "list", ">"):
            continue
        if a == "#" or b == "#":
            continue
        found.append(now[:60])
    return found


def test_the_report_has_blank_lines_between_blocks(results):
    assert _merged_blocks(mlp.build(results).render()) == []

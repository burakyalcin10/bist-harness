"""Optional ML prediction study on the discovery period (EC-038, K-107, design 4.4 and 8.6).

A logistic regression predicts whether a stock beats XU100 over the engine's 10-day trade
window. It is a course-requested comparison, not part of the harness: nothing in the
harness imports it, the ``PREDICTION_REQUEST`` refusal is unchanged, and no test-period
price is read. ML metrics and finance metrics are separate sections. Walk-forward folds
(validation years 2022, 2023, 2024), expanding training window from 2020, a 10-trading-day
embargo at the start of each validation year, majority-class and random baselines.

    uv run python -m bist_harness.reports ml
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
import pandas as pd

from bist_harness.backtest import engine
from bist_harness.backtest.periods import DISCOVERY
from bist_harness.errors import DataUnavailableError
from bist_harness.ml import dataset, signals
from bist_harness.reports import backtest_comparison
from bist_harness.reports.common import EDUCATIONAL_NOTE, EXPLORATORY_NOTE, Report

FILENAME = "ml-prediction.md"
MODELS = (("model", "Logistic regression"), ("majority", "Majority class"), ("random", "Random"))
FEW_SIGNALS = "few signals: read the finance numbers as noise"
FEATURE_GROUPS = (
    ("Event counts (60 days)", "bullish_events_60d, bearish_events_60d"),
    (
        "Sector lag scores",
        "lag_score_5d_pct, lag_score_10d_pct, lag_score_20d_pct, lag_score_60d_pct",
    ),
    ("Sector strength and entry event", "sector_strong_20d, entry_event"),
    ("Technical states (one-hot)", ", ".join(dataset.CATEGORICAL)),
    (
        "USD/TRY, policy rate, CPI",
        "usdtry_change_20d_pct, policy_rate, policy_rate_raised_60d, cpi_annual_pct",
    ),
)


def _date(value) -> str:
    return str(pd.Timestamp(value).date())


def study(
    inputs: backtest_comparison.Inputs,
    *,
    benchmark_bars: pd.DataFrame | None = None,
    timings: dict[int, float] | None = None,
) -> dict:
    """Run the study on discovery inputs and return plain numbers for ``build``.

    ``benchmark_bars`` are the XU100 Open and Close bars (default: the data layer's).
    ``timings`` receives the seconds each fold took.
    """
    from bist_harness.ml import model

    data, counts = dataset.build_dataset_counted(inputs, benchmark_bars=benchmark_bars)
    if data.empty:
        raise DataUnavailableError(
            "the ML study has no complete rows: the macro layers or the price history are missing"
        )
    benchmark = inputs.benchmark
    folds = []
    for fold in dataset.folds(data, benchmark.index):
        started = time.perf_counter()
        train, valid = data.loc[fold.train], data.loc[fold.valid]
        proba = model.fit_predict(train, valid)
        truth = valid["label"].to_numpy()
        guesses = {
            "model": (proba >= model.THRESHOLD).astype(int),
            **model.baselines(train["label"], len(valid)),
        }
        picked = signals.top_share_signals(valid, proba)
        first_day, year_end = _date(valid["date"].min()), f"{fold.year}-12-31"
        control = signals.top_share_signals(
            valid, np.random.default_rng(dataset.SEED).random(len(valid))
        )
        # One window per fold: from the first validation day to the later of the two runs'
        # last exits, so model, control and both benchmarks cover the same days.
        trial = [
            signals.signal_backtest(s, inputs.histories, benchmark, start=first_day, end=year_end)
            for s in (picked, control)
        ]
        window = (first_day, min(max(t["window"][1] for t in trial), DISCOVERY[1]))
        runs = [
            signals.signal_backtest(
                s, inputs.histories, benchmark, start=first_day, end=year_end, window_end=window[1]
            )
            for s in (picked, control)
        ]
        folds.append(
            {
                "year": fold.year,
                "train_rows": len(train),
                "valid_rows": len(valid),
                "train_positive_pct": float(train["label"].mean() * 100),
                "valid_positive_pct": float(valid["label"].mean() * 100),
                "train_end": _date(train["date"].max()),
                "valid_start": first_day,
                "valid_end": _date(valid["date"].max()),
                "window": window,
                "window_days": int(
                    len(benchmark.loc[pd.Timestamp(window[0]) : pd.Timestamp(window[1])])
                ),
                "ml": {k: model.classification_metrics(truth, v) for k, v in guesses.items()},
                "finance": runs[0],
                "finance_random_picks": runs[1],
            }
        )
        if timings is not None:
            timings[fold.year] = round(time.perf_counter() - started, 2)
    return {
        "rows": len(data),
        "tickers": int(data["ticker"].nunique()),
        "first_row": _date(data["date"].min()),
        "last_row": _date(data["date"].max()),
        "positive_pct": float(data["label"].mean() * 100),
        "candidates": counts.candidates,
        "dropped": {
            "total": counts.dropped,
            "features": counts.dropped_features,
            "label": counts.dropped_label,
            "by_column": dict(counts.dropped_by_column),
        },
        "folds": folds,
    }


def majority_headline(folds: Sequence[Mapping]) -> str:
    """Plain sentence, from the numbers, on how often the model beats the majority class."""
    wins = sum(f["ml"]["model"]["accuracy"] > f["ml"]["majority"]["accuracy"] for f in folds)
    sentence = (
        f"The model's accuracy is above the majority-class baseline in {wins} of {len(folds)} folds"
    )
    if wins == 0:
        return sentence + ": it does not beat the baseline of always predicting the majority class."
    return sentence + "."


def _finance_row(fold: Mapping, summary: Mapping, note: str) -> tuple:
    window = fold["window"]
    return (
        str(fold["year"]),
        f"{window[0]} to {window[1]}",
        fold["window_days"],
        summary["signals"],
        summary["trades"],
        summary["skipped_overlapping"],
        summary["cumulative_return_pct"],
        summary["sharpe"],
        summary["max_drawdown_pct"],
        summary["win_rate_pct"],
        summary["benchmark_buy_and_hold_return_pct"],
        summary["excess_vs_buy_and_hold_pct"],
        summary["benchmark_xu100_return_pct"],
        summary["excess_vs_xu100_pct"],
        note,
    )


def _warning(summary: Mapping) -> str:
    notes = []
    if summary["sample_warning"]:
        notes.append(FEW_SIGNALS)
    notes += [flag for flag in summary["flags"] if flag != "FEW_TRADES"]
    return "; ".join(notes) or "none"


class _BlockReport(Report):
    """A report whose paragraphs, lists and tables never render glued to each other: a blank
    line separates blocks of different kinds and two paragraphs."""

    @staticmethod
    def _kind(line: str) -> str:
        if line.startswith("|"):
            return "table"
        if line.startswith("- "):
            return "list"
        return "text"

    def _add(self, text: str) -> None:
        last = self._lines[-1] if self._lines else ""
        if text and last and not last.startswith(("#", ">")):
            kind = self._kind(text)
            if kind != self._kind(last) or kind == "text":
                self._lines.append("")
        super()._add(text)


def build(results: Mapping) -> Report:
    folds = results["folds"]
    dropped = results["dropped"]
    report = _BlockReport(
        "Optional ML study: predicting a 10-day outperformance label",
        note=[
            EXPLORATORY_NOTE,
            EDUCATIONAL_NOTE,
            f"Discovery period only ({DISCOVERY[0]} to {DISCOVERY[1]}); "
            "not evaluated on the test period (K-107).",
        ],
    )

    report.line(majority_headline(folds))
    report.line()
    report.section("Question and label")
    report.line(
        "The question is the course's optional prediction exercise (EC-038): can a standard "
        "classifier, given what was known at the close of day t, tell which stocks beat XU100 "
        "over the next ten trading days? It sets no rule and replaces nothing in the harness."
    )
    report.line(
        "The label follows the backtest engine's trade: the signal is read at the close of "
        f"day t, the position opens at the open of day t+1 and closes at the close of day "
        f"t+{dataset.HORIZON}. The label is 1 when the stock's gross return over that window "
        "is higher than XU100's over the same days (open of t+1 to close of t+"
        f"{dataset.HORIZON}), otherwise 0. Costs are not part of the label."
    )
    report.value(
        "Stock-days used",
        results["rows"],
        f"complete rows of {results['tickers']} stocks, pooled, "
        f"{results['first_row']} to {results['last_row']}",
    )
    report.value(
        "Positive label share (%)",
        results["positive_pct"],
        "share of stock-days on which the stock beat XU100 over the window",
    )

    report.section("Features and what is left out")
    report.line(
        "Every feature is a column of the point-in-time feature table that is filled across "
        "the discovery period. All are known at the close of day t."
    )
    report.table(FEATURE_GROUPS, ["Group", "Columns"])
    report.line(
        "Left out: the fundamental columns and the KAP disclosure columns. The fundamental "
        "layer covers only a short part of the discovery period and the KAP layer starts "
        "after it, so including them leaves almost no rows."
    )
    report.value(
        "Candidate stock-days",
        results["candidates"],
        "every stock-day of the discovery period before any row is dropped",
    )
    report.value(
        "Rows dropped",
        dropped["total"],
        "stock-days left out of the study because a feature or the label is missing",
    )
    report.value(
        "Dropped: a feature is missing",
        dropped["features"],
        "mostly the warm-up of the indicators and the lag scores at the start of each "
        "history, and any day a macro layer has no value yet",
    )
    report.value(
        "Dropped: the label window leaves the discovery period",
        dropped["label"],
        f"the last {dataset.HORIZON} trading days of every stock: the label window would "
        "need prices after the discovery end, which are never read (K-107)",
    )
    report.table(
        [(name, count) for name, count in dropped["by_column"].items() if count],
        ["Feature that was missing", "Rows (a row can miss several)"],
    )

    report.section("Splits and embargo")
    report.line(
        "Walk-forward by calendar year: the model is fitted on every row from the start of "
        "2020 up to the validation year (an expanding window) and validated on that year. "
        f"The first {dataset.EMBARGO_DAYS} trading days of each validation year are held out "
        "(embargo): the label windows of the last training rows end before the first "
        f"validation signal day. The seed is fixed ({dataset.SEED})."
    )
    report.table(
        [
            (
                str(f["year"]),
                f["train_rows"],
                f["train_positive_pct"],
                f["train_end"],
                f["valid_rows"],
                f["valid_positive_pct"],
                f["valid_start"],
                f["valid_end"],
            )
            for f in folds
        ],
        [
            "Fold (validation year)",
            "Training rows",
            "Training positive (%)",
            "Training ends",
            "Validation rows",
            "Validation positive (%)",
            "Validation starts",
            "Validation ends",
        ],
    )

    report.section("ML metrics")
    report.line(
        "Each fold compares the model with two baselines on the validation rows: the "
        "training period's majority class, and a seeded coin flip at the training positive "
        "rate. The model predicts class 1 when its probability is at least 0.5. These "
        "numbers say how well the label is classified, not whether anything is profitable."
    )
    rows = []
    for fold in folds:
        for key, name in MODELS:
            m = fold["ml"][key]
            rows.append(
                (str(fold["year"]), name, m["accuracy"], m["precision"], m["recall"], m["f1"])
            )
    report.table(rows, ["Fold", "Model", "Accuracy", "Precision", "Recall", "F1"])
    report.line(majority_headline(folds))

    report.section("Confusion matrices (ML)")
    report.line("Counts of validation rows by true and predicted class (1 = beat XU100).")
    rows = []
    for fold in folds:
        for key, name in MODELS:
            (tn, fp), (fn, tp) = fold["ml"][key]["confusion"]
            rows.append((str(fold["year"]), name, tn, fp, fn, tp))
    report.table(
        rows,
        ["Fold", "Model", "True 0, predicted 0", "True 0, predicted 1",
         "True 1, predicted 0", "True 1, predicted 1"],
    )  # fmt: skip

    report.section("Finance metrics")
    report.line(
        "The finance side is a separate evaluation. For every day of the validation year the "
        f"{dataset.TOP_SHARE:.0%} of that day's stocks with the highest model probability "
        "(rounded up, so 3 of 28 to 30) become signals; the share is applied day by day, never "
        "across the year. The signals run through the same backtest engine as the "
        "strategy variants: decided at the close of day t, entered at the open of day t+1, "
        f"left at the close of day t+{engine.HOLDING_DAYS}, "
        f"{engine.COST * 100:.2f}% cost per side, one trade per stock at a time, equal "
        "weight, cash earns nothing, Sharpe computed with a zero rate on cash. A trade is followed "
        "to its exit, so a window can run past the end of its year, but never past the "
        "discovery period. Buy-and-hold is the equal-weight basket of the same stocks "
        "held without trading."
    )
    header = [
        "Fold", "Window", "Days", "Signals", "Trades", "Skipped (overlap)", "Cumulative (%)",
        "Sharpe", "Max drawdown (%)", "Hit rate (%)", "Buy-and-hold (%)", "Difference (pp)",
        "XU100 (%)", "Difference to XU100 (pp)", "Warnings",
    ]  # fmt: skip
    report.line("Top decile by model probability:")
    report.table(
        [_finance_row(f, f["finance"], _warning(f["finance"])) for f in folds],
        header,
    )
    report.line(
        "Control: the same rule with random scores instead of the model's probabilities "
        "(seeded), to see what the model adds beyond picking stocks at random."
    )
    report.table(
        [
            _finance_row(f, f["finance_random_picks"], _warning(f["finance_random_picks"]))
            for f in folds
        ],
        header,
    )
    beat = [
        sum(f["finance"][f"excess_vs_{name}_pct"] > 0 for f in folds)
        for name in ("buy_and_hold", "xu100")
    ]
    over_random = sum(
        f["finance"]["cumulative_return_pct"] > f["finance_random_picks"]["cumulative_return_pct"]
        for f in folds
    )
    report.line(
        f"In {beat[0]} of {len(folds)} folds the top decile ends above buy-and-hold, in "
        f"{beat[1]} above XU100, and in {over_random} above the random-score control."
    )
    report.line(
        "A fold with few trades is a small sample; its cumulative return and Sharpe are "
        "noisy and say little. Each fold has one window, shared by the model's run, the "
        "random control, buy-and-hold and XU100, so their benchmark numbers are identical "
        "within a fold; the windows are about one year each, so no figure here is a "
        "multi-year result."
    )
    report.line(
        "Read the 2022 row with care: all returns are nominal lira returns, and 2022 was a "
        "high-inflation year in which every nominal figure, buy-and-hold and XU100 "
        "included, is large. Only the differences to the benchmarks and to the random "
        "control carry information, and three one-year windows are a small sample."
    )

    report.section("Prediction ≠ profitable strategy")
    report.line(
        "A classifier that is right more often than a coin does not make a profitable "
        "trading rule, for four reasons that this study shows side by side."
    )
    report.line(
        "- The ML metrics score every stock-day equally; a strategy acts on a few of them. "
        "Accuracy over all rows can improve while the stocks at the top of the ranking do "
        "no better than the rest."
    )
    report.line(
        "- Hitting the label is not earning money: the label ignores cost, and the engine "
        f"charges {engine.COST * 100:.2f}% on entry and on exit. A small statistical edge is "
        "removed by costs."
    )
    report.line(
        "- Returns are asymmetric: precision counts wins, not their size. A few large "
        "losses outweigh many small hits, and drawdown and risk do not appear in any ML metric."
    )
    report.line(
        "- Portfolio rules matter: one trade per stock at a time, overlapping signals "
        "skipped, equal weights and idle cash change what the signals earn. Folds are "
        "single years, so market regime dominates."
    )
    report.line(
        "That is why the two sets of numbers are reported separately and why the finance "
        "numbers are set against buy-and-hold, XU100 and random picks. Nothing here is a "
        "forecast of any price."
    )

    report.section("LLM confidence ≠ statistical probability")
    report.line(
        "The model's probability is the output of a fitted function over past labelled "
        "rows, and it can be checked against outcomes. A confidence an LLM states in words "
        "or as a percentage is generated text: it is not calibrated against outcomes and "
        "has no frequency interpretation. The harness therefore never turns an LLM's "
        "confidence into a number and never shows this model's probability in an answer; "
        "answers carry evidence, labels and checked facts only."
    )
    report.line(
        "Even the logistic model's probabilities are not calibrated here: they were "
        "fitted for classification, were not recalibrated, and a probability of 0.6 is not "
        "a 60% chance in any year that was not seen in training."
    )

    report.section("Limits")
    report.line(
        "- The model is not evaluated on the test period (K-107): this report reads "
        "discovery data only."
    )
    report.line(
        "- It is not connected to the harness. The harness imports neither this package nor "
        "scikit-learn, and the `PREDICTION_REQUEST` guard that refuses price forecasts is "
        "unchanged."
    )
    report.line(
        "- One model family (logistic regression) and one seed; no tuning, no other "
        "model was tried, so no model comparison is claimed."
    )
    report.line(
        "- Three validation years; the same stocks are pooled across days, so rows are "
        "correlated and the effective sample is smaller than the row count."
    )
    report.line(
        "- Rows with a missing feature or label are dropped (section 2); the study does "
        "not describe days the features cannot describe."
    )
    report.line(
        "- All returns are nominal lira returns in a high-inflation market; the large "
        "buy-and-hold figures are largely a price-level effect, which is why the label and "
        "the comparison are relative to XU100 and to the same stocks held."
    )
    report.line(
        "- The label is relative to XU100 and gross of costs; a stock can beat the index "
        "and still lose money."
    )
    return report


def generate(out_dir: Path) -> Path:
    """Write the report from the real data (no model server, no network)."""
    inputs = backtest_comparison.load_inputs(with_features=False)
    if not inputs.layers or "macro" not in inputs.layers:
        raise DataUnavailableError("the ML study needs the macro layers (policy rate, CPI, FX)")
    timings: dict[int, float] = {}
    report = build(study(inputs, timings=timings))
    for year, seconds in timings.items():
        print(f"fold {year}: {seconds} s")
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILENAME
    path.write_text(report.render(), encoding="utf-8", newline="\n")
    return path

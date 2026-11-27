"""Labelled stock-day dataset and walk-forward folds of the optional ML study (EC-038).

One row per stock and trading day of the discovery period. The label is the engine's own
trade: signal at the close of day t, entry at the open of t+1, exit at the close of
t+``HORIZON``; the label is 1 when the stock's gross return over that window beats XU100's
over the same days. No label window may reach past the discovery end (K-107): the last
``HORIZON`` days of every stock have no label and are dropped, never filled with later
prices. Fundamental and KAP columns are left out: they exist only for a short part of
the discovery period.

This module does not import ``sklearn``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from bist_harness.backtest.engine import HOLDING_DAYS
from bist_harness.backtest.periods import DISCOVERY
from bist_harness.features.table import build_feature_table
from bist_harness.reports.backtest_comparison import Inputs

NUMERIC = (
    "bullish_events_60d",
    "bearish_events_60d",
    "lag_score_5d_pct",
    "lag_score_10d_pct",
    "lag_score_20d_pct",
    "lag_score_60d_pct",
    "usdtry_change_20d_pct",
    "policy_rate",
    "cpi_annual_pct",
)
BOOLEAN = ("entry_event", "sector_strong_20d", "policy_rate_raised_60d")
CATEGORICAL = ("rsi_state", "supertrend_state", "kama_slope", "ichimoku_state", "volume_regime")
# The labels ``tools.events.state_frame`` writes; fixed, so the one-hot columns never change.
CATEGORIES = {
    "rsi_state": ("Local Low", "Local High", "Neutral"),
    "supertrend_state": ("Bullish", "Bearish"),
    "kama_slope": ("Rising", "Falling", "Flattening"),
    "ichimoku_state": ("Above Cloud", "Below Cloud", "In Cloud"),
    "volume_regime": ("High", "Low", "Normal"),
}
FEATURES = (*NUMERIC, *BOOLEAN, *CATEGORICAL)
ONE_HOT = tuple(f"{name}={label}" for name in CATEGORICAL for label in CATEGORIES[name])
FEATURE_COLUMNS = (*NUMERIC, *BOOLEAN, *ONE_HOT)

HORIZON = HOLDING_DAYS
VALIDATION_YEARS = (2022, 2023, 2024)
EMBARGO_DAYS = 10
SEED = 42
TOP_SHARE = 0.10


def labels(history: pd.DataFrame, benchmark: pd.DataFrame, *, horizon: int = HORIZON) -> pd.Series:
    """1.0 where the stock beats the index from the open of t+1 to the close of t+horizon.

    ``history`` and ``benchmark`` hold ``Open`` and ``Close``; positions are those of the
    stock's own bars, as in the backtest engine. NaN where the window leaves the data.
    """
    days = history.index
    stock = history["Close"].shift(-horizon) / history["Open"].shift(-1)
    bench_open = benchmark["Open"].reindex(days).shift(-1)
    index = benchmark["Close"].reindex(days).shift(-horizon) / bench_open
    known = stock.notna() & index.notna()
    return (stock > index).astype(float).where(known)


def _numeric(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame[list(NUMERIC)].apply(pd.to_numeric, errors="coerce").astype(float)
    return out.replace([np.inf, -np.inf], np.nan)


@dataclass(frozen=True)
class DropCounts:
    """How many candidate stock-days were dropped, and why (stored explicitly, F15)."""

    candidates: int
    dropped_features: int  # a feature is missing
    dropped_label: int  # the label is missing, the features are complete
    dropped_by_column: dict[str, int]

    @property
    def dropped(self) -> int:
        return self.dropped_features + self.dropped_label


def build_dataset(inputs: Inputs, *, benchmark_bars: pd.DataFrame | None = None) -> pd.DataFrame:
    """The dataset of ``build_dataset_counted`` without the drop counts."""
    return build_dataset_counted(inputs, benchmark_bars=benchmark_bars)[0]


def build_dataset_counted(
    inputs: Inputs, *, benchmark_bars: pd.DataFrame | None = None
) -> tuple[pd.DataFrame, DropCounts]:
    """Pooled stock-days of the discovery period with features and the label.

    ``inputs`` must be cut at the discovery end (``discovery_inputs``). The XU100 open
    is needed for the label: ``benchmark_bars`` (Open and Close) or, by default, the
    data layer's XU100 history. A row with a missing feature or label is dropped; the
    returned ``DropCounts`` has ``candidates``, ``dropped`` (all), ``dropped_features``,
    ``dropped_label`` (label missing, features complete) and ``dropped_by_column``.
    """
    if benchmark_bars is None:
        from bist_harness.data import snapshot

        benchmark_bars = snapshot.load_history("XU100")
    end = pd.Timestamp(DISCOVERY[1])
    bars = benchmark_bars.loc[:end]
    macro = (inputs.layers or {}).get("macro") or {}
    first = pd.Timestamp(DISCOVERY[0])
    pieces: list[pd.DataFrame] = []
    candidates = dropped_features = dropped_label = 0
    by_column = dict.fromkeys((*NUMERIC, *CATEGORICAL), 0)
    for ticker in sorted(inputs.histories):
        history = inputs.histories[ticker].loc[:end]
        table = build_feature_table(
            ticker,
            history,
            peer_closes=inputs.peer_closes,
            benchmark=inputs.benchmark,
            macro=macro,
        )
        frame = table[list(FEATURES)].copy()
        frame[list(NUMERIC)] = _numeric(frame)
        frame[list(BOOLEAN)] = frame[list(BOOLEAN)].astype(bool)
        frame["label"] = labels(history, bars)
        frame = frame.loc[first:]
        missing = pd.DataFrame({c: frame[c].isna() for c in (*NUMERIC, *CATEGORICAL)})
        feature_gap = missing.any(axis=1)
        label_gap = frame["label"].isna() & ~feature_gap
        candidates += len(frame)
        dropped_features += int(feature_gap.sum())
        dropped_label += int(label_gap.sum())
        for column in by_column:
            by_column[column] += int(missing[column].sum())
        kept = frame.loc[~feature_gap & ~label_gap].copy()
        kept.insert(0, "date", kept.index)
        kept.insert(0, "ticker", ticker)
        pieces.append(kept)
    data = (
        pd.concat(pieces, ignore_index=True)
        if pieces
        else pd.DataFrame(columns=["ticker", "date", *FEATURES, "label"])
    )
    data = data.sort_values(["date", "ticker"], kind="stable").reset_index(drop=True)
    data["date"] = pd.to_datetime(data["date"]).astype("datetime64[ns]")
    return data, DropCounts(candidates, dropped_features, dropped_label, by_column)


def feature_matrix(frame: pd.DataFrame) -> pd.DataFrame:
    """Model input: numbers, booleans as 0/1 and the fixed one-hot columns."""
    out = frame[list(NUMERIC)].astype(float).copy()
    for name in BOOLEAN:
        out[name] = frame[name].astype(float)
    for name in CATEGORICAL:
        unknown = set(frame[name].dropna()) - set(CATEGORIES[name])
        if unknown:
            raise ValueError(f"{name}: unknown state {sorted(unknown)}")
        for label in CATEGORIES[name]:
            out[f"{name}={label}"] = (frame[name] == label).astype(float)
    return out[list(FEATURE_COLUMNS)]


@dataclass(frozen=True)
class Fold:
    year: int
    train: pd.Index
    valid: pd.Index


def folds(
    data: pd.DataFrame,
    calendar: pd.DatetimeIndex,
    *,
    years=VALIDATION_YEARS,
    embargo_days: int = EMBARGO_DAYS,
) -> list[Fold]:
    """Expanding-window folds: train from the discovery start to the validation year's
    start; validate on that year without its first ``embargo_days`` trading days.

    The embargo sits at the start of the validation year (§8.6): the last training rows'
    label windows end before the first validation signal day.
    """
    dates = data["date"]
    first = pd.Timestamp(DISCOVERY[0])
    out = []
    for year in years:
        days = calendar[calendar.year == year]
        if len(days) <= embargo_days:
            raise ValueError(f"{year}: fewer trading days than the embargo")
        start, valid_from = pd.Timestamp(f"{year}-01-01"), days[embargo_days]
        train = data.index[(dates >= first) & (dates < start)]
        valid = data.index[(dates >= valid_from) & (dates <= pd.Timestamp(f"{year}-12-31"))]
        out.append(Fold(year, train, valid))
    return out

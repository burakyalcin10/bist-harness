"""Computation behind the Scenario 3 report (``reports/scenario3.py``): every event family
of every stock with its regime labels, the per-family summary with cost and sign test,
and the instructor's 70/30 split."""

from __future__ import annotations

from math import exp, lgamma, log
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from bist_harness.backtest import scenarios
from bist_harness.backtest.scenarios import REGIME_DAYS
from bist_harness.tools.calendar_patterns import TRAIN_RATIO, TRANSACTION_COST
from bist_harness.tools.events import (
    DIRECTIONS,
    EVENT_TYPES,
    _cloud_rejections,
    counted_mask,
    effective_direction,
    event_records,
    sample_warning,
)
from bist_harness.tools.indicators import add_all_indicators

if TYPE_CHECKING:
    from bist_harness.reports.scenario3 import Inputs

IN_SAMPLE, OUT_OF_SAMPLE = "in-sample", "out-of-sample"


HORIZONS = scenarios.HORIZONS


PRIMARY = 5


COST_PCT = round(TRANSACTION_COST * 100, 2)


SMALL_SAMPLE = 30


ALPHA = 0.05


VOLATILITY_DAYS = 20  # XU100 realised volatility window


VOLATILITY_LOOKBACK = 250  # its trailing median: above it is "high"


def sample_note(count: int) -> str:
    """Sample-size warning of this report: every count below 30 is flagged."""
    if count >= SMALL_SAMPLE:
        return ""
    return f"{sample_warning(count) or 'Small sample size'} (n < {SMALL_SAMPLE})"


def _round(value) -> float | None:
    return scenarios._round(value)


def binomial_p_value(successes: int, trials: int, rate: float = 0.5) -> float | None:
    """Exact two-sided binomial test: is a success share different from ``rate``?

    The two-sided p-value sums the probabilities of every outcome no more likely than the
    observed one (at ``rate`` = 0.5 it equals ``scenario1.binomial_p_value``).
    """
    if trials == 0 or not 0 < rate < 1:
        return None
    logs = [
        lgamma(trials + 1)
        - lgamma(k + 1)
        - lgamma(trials - k + 1)
        + k * log(rate)
        + (trials - k) * log(1 - rate)
        for k in range(trials + 1)
    ]
    observed = logs[successes]
    return min(1.0, sum(exp(v) for v in logs if v <= observed + 1e-7))


def family_summary(records: pd.DataFrame, *, up_share: float | None = None) -> dict:
    """What followed the events of one family: counts, bounce rate, forward returns, the
    5-day return in the event's direction before and after the cost, and a sign test
    against ``up_share`` (the unconditional share of positive 5-day returns, in percent;
    a bearish family is tested against its complement). Without it the test is not run."""
    sign = np.where(records["direction"].to_numpy() == "BULLISH", 1.0, -1.0)
    five = pd.to_numeric(records[f"forward_{PRIMARY}d_return_pct"], errors="coerce").to_numpy(
        dtype=float
    )
    done = ~np.isnan(five)
    directional = (sign * five)[done]
    evaluated = int(done.sum())
    bounces = int((directional > 0).sum())
    out: dict = {
        "events": int(len(records)),
        "evaluated": evaluated,
        "bounces": bounces,
        "failures": evaluated - bounces,
        "bounce_rate_pct": _round(bounces / evaluated * 100) if evaluated else None,
    }
    for horizon in HORIZONS:
        values = pd.to_numeric(records[f"forward_{horizon}d_return_pct"], errors="coerce")
        values = values.dropna()
        out[f"mean_{horizon}d_pct"] = _round(values.mean()) if len(values) else None
        out[f"median_{horizon}d_pct"] = _round(values.median()) if len(values) else None
    strength = pd.to_numeric(records["reversal_strength_pct"], errors="coerce").dropna()
    out["mean_strength_pct"] = _round(strength.mean()) if len(strength) else None
    out["median_strength_pct"] = _round(strength.median()) if len(strength) else None
    mean = directional.mean() if evaluated else None
    out["directional_5d_pct"] = _round(mean)
    out["directional_5d_after_cost_pct"] = None if mean is None else _round(mean - COST_PCT)
    for share in (10, 25, 75, 90):
        out[f"p{share}_5d_pct"] = _round(np.percentile(five[done], share)) if evaluated else None
    p_value = None
    if up_share is not None and evaluated:
        bullish = records["direction"].iloc[0] == "BULLISH"
        rate = up_share / 100 if bullish else 1 - up_share / 100
        out["yardstick_pct"] = _round(rate * 100)
        p_value = binomial_p_value(bounces, evaluated, rate)
    out["p_value"] = None if p_value is None else round(p_value, 4)
    out["sample_note"] = sample_note(evaluated)
    return out


def split_labels(dates: pd.Series, *, calendar: pd.DatetimeIndex) -> pd.Series:
    """The instructor's 70/30 time split: an event before the first day of the last 30% of
    ``calendar`` (the period's XU100 bars) is in-sample, the rest out-of-sample."""
    if len(calendar) == 0:
        return pd.Series(OUT_OF_SAMPLE, index=dates.index, dtype=object)
    cut = calendar[int(len(calendar) * TRAIN_RATIO)]
    days = pd.to_datetime(dates)
    return pd.Series(np.where(days < cut, IN_SAMPLE, OUT_OF_SAMPLE), index=dates.index)


def volatility_regime(benchmark: pd.Series) -> pd.Series:
    """ "high" when XU100's 20-day realised volatility is above its trailing 250-day median,
    "low" otherwise, "unknown" during the warm-up. Uses closes up to each day only."""
    close = benchmark.dropna()
    volatility = (close / close.shift(1) - 1).rolling(VOLATILITY_DAYS).std()
    median = volatility.rolling(VOLATILITY_LOOKBACK).median()
    label = pd.Series(np.where(volatility > median, "high", "low"), index=close.index)
    label[volatility.isna() | median.isna()] = "unknown"
    return label.astype(object)


ABOVE, BELOW, UNKNOWN = "XU100 above 200-day", "XU100 below 200-day", "unknown"


def trend_regime(benchmark: pd.Series) -> pd.Series:
    """XU100 above or below its 200-day average on each day, "unknown" until 200 closes
    exist (as ``periods.market_regime``). Uses closes up to each day only."""
    close = benchmark.dropna()
    average = close.rolling(REGIME_DAYS).mean()
    label = pd.Series(np.where(close > average, ABOVE, BELOW), index=close.index)
    label[average.isna()] = UNKNOWN
    return label.astype(object)


def family_masks(frame: pd.DataFrame) -> dict[str, tuple[str, str, str, pd.Series]]:
    """Every family of one stock: key -> (kind, event, direction, mask)."""
    out: dict[str, tuple[str, str, str, pd.Series]] = {}
    for event_type in EVENT_TYPES:
        for direction in DIRECTIONS:
            actual = effective_direction(event_type, direction)
            key = f"{event_type}:{actual}"
            if key not in out:
                out[key] = ("single", event_type, actual, counted_mask(frame, event_type, actual))
    volume = frame["Volume_Rise"].fillna(False).astype(bool)
    trough = out["RSI_LOCAL_TROUGH:BULLISH"][3]
    trend = (
        out["SUPERTREND_FLIP:BULLISH"][3]
        | out["ICHIMOKU_BREAKOUT:BULLISH"][3]
        | out["KAMA_TURN:BULLISH"][3]
    )
    lower = out["BOLLINGER_LOWER_TOUCH:BULLISH"][3]
    for name, mask in (
        ("RSI_TROUGH_VOLUME", trough & volume),
        ("TREND_REVERSAL", trend),
        ("STRONG_REVERSAL", lower & trough & volume & trend),
    ):
        out[f"{name}:BULLISH"] = ("combined", name, "BULLISH", mask.astype(bool))
    return out


def event_table(inputs: Inputs, *, start: str, end: str) -> tuple[pd.DataFrame, dict]:
    """Every event of every family on every stock in the period, with its labels, and the
    Ichimoku rejection counts per direction."""
    last = pd.Timestamp(end)
    index = inputs.benchmark[inputs.benchmark.index <= last].dropna()
    trend = {str(day.date()): label for day, label in trend_regime(index).items()}
    volatility = {str(day.date()): label for day, label in volatility_regime(index).items()}
    calendar = index.loc[pd.Timestamp(start) :].index
    parts, rejections = [], {"BULLISH": 0, "BEARISH": 0}
    for ticker, history in inputs.histories.items():
        frame = add_all_indicators(history[history.index <= last])
        for key, (kind, event, direction, mask) in family_masks(frame).items():
            records = event_records(
                frame,
                mask,
                ticker=ticker,
                event_type=event,
                direction=direction,
                horizons=HORIZONS,
                since=start,
            )
            if records.empty:
                continue
            records.insert(0, "kind", kind)
            records.insert(0, "family", key)
            parts.append(records)
            if event == "ICHIMOKU_BREAKOUT":
                forward = frame["Close"].shift(-PRIMARY)
                evaluated = mask & forward.notna() & (frame.index >= pd.Timestamp(start))
                rejections[direction] += _cloud_rejections(
                    frame, evaluated, PRIMARY, direction == "BULLISH"
                )
    if not parts:
        return pd.DataFrame(), rejections
    table = pd.concat(parts, ignore_index=True)
    table["trend_regime"] = [trend.get(d, UNKNOWN) for d in table["date"]]
    table["volatility_regime"] = [volatility.get(d, "unknown") for d in table["date"]]
    table["split"] = split_labels(table["date"], calendar=calendar).to_numpy()
    return table, rejections


def _summaries(table: pd.DataFrame, up_share: float | None = None) -> dict[str, dict]:
    if table.empty:
        return {}
    order = list(dict.fromkeys(table["family"]))
    return {key: family_summary(table[table["family"] == key], up_share=up_share) for key in order}


def _unconditional_share(inputs: Inputs, *, start: str, end: str) -> float | None:
    """Share of all stock-days in the period whose 5-day forward return was positive."""
    positive = total = 0
    last = pd.Timestamp(end)
    for history in inputs.histories.values():
        close = history["Close"][history.index <= last]
        forward = (close.shift(-PRIMARY) / close - 1).loc[pd.Timestamp(start) :].dropna()
        positive += int((forward > 0).sum())
        total += int(len(forward))
    return _round(positive / total * 100) if total else None


def sign_test_wording(passes: int, tests: int) -> str:
    """How to read ``passes`` sign tests passing at 5% among ``tests`` families."""
    expected = tests * ALPHA
    if passes == 0:
        return f"No family passes among {tests} tests ({expected:.1f} expected by chance)."
    if passes == 1:
        return f"A single pass among {tests} tests is weak evidence ({expected:.1f} expected)."
    return (
        f"{passes} passes among {tests} tests, against {expected:.1f} expected by chance; "
        "families overlap (a combined event is also a single one) and share market days, so "
        "the count overstates the independent evidence."
    )

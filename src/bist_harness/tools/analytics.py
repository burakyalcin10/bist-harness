"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The shared engine of the planned path's composable tools (design 2026-12-02 §5).

Every function takes price frames prepared by ``series_frame`` (the snapshot's adjusted daily
prices with the existing indicator implementations, so values match
``calculate_indicators``) and returns a plain summary dictionary with a ``definition`` text.
Periods are ``{"label", "start", "end"}``; conditions are ``{"series", "op", "value"}`` or
``{"series", "op", "value_series"}``. Listed rows are capped at ``MAX_ROWS``; totals are
always complete. Forward returns may read trading days after a period's end (they are
history, not a forecast); the definition says so.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from bist_harness.backtest.engine import COST
from bist_harness.tools.indicators import (
    MACD_MIN_ROWS,
    RSI_MIN_ROWS,
    add_bollinger_bands,
    add_macd,
    add_rsi,
)

SERIES = (
    "CLOSE",
    "OPEN",
    "HIGH",
    "LOW",
    "VOLUME_RATIO_20",
    "RSI_14",
    "BB_UPPER",
    "BB_MIDDLE",
    "BB_LOWER",
    "BB_PERCENT_B",
    "BB_WIDTH",
    "SMA_20",
    "SMA_50",
    "SMA_100",
    "SMA_200",
    "MACD",
    "MACD_SIGNAL",
    # price channels (decision G-19): the highest high / lowest low of the N trading days
    # before the day (the day itself is not in its own channel, so a close can break it)
    "CHANNEL_HIGH_10",
    "CHANNEL_HIGH_20",
    "CHANNEL_HIGH_55",
    "CHANNEL_LOW_10",
    "CHANNEL_LOW_20",
    "CHANNEL_LOW_55",
    # the day's close change in percent (decision G-23); the first day has none
    "RETURN_1D",
)
CHANNEL_WINDOWS = (10, 20, 55)
OPS = ("<", "<=", ">", ">=", "CROSSES_ABOVE", "CROSSES_BELOW")
HORIZONS = (1, 3, 5, 10, 20, 60)
MEASURES = (
    "RETURN",
    "PEAK",
    "TROUGH",
    "MAX_DRAWDOWN",
    "RISE_FROM_LOW",
    "FALL_FROM_HIGH",
    "BEST_WINDOW",
    "WORST_WINDOW",
)
WINDOW_DAYS = 20  # default length of BEST_WINDOW / WORST_WINDOW (G-25)
AT = ("PERIOD_END", "PERIOD_PEAK", "PERIOD_TROUGH", "DATES")
MAX_ROWS = 15
EPISODE_GAP = 3  # event days at most this many trading days apart form one episode
SQUEEZE_GAP = 5
FAKE_BREAKOUT_DAYS = 5
MIN_PIVOT_GAP = 10  # trading days between the two pivots of a divergence
MAX_CHECKED = 40  # checked pivots listed (a question may ask about any peak of the period)

COST_PCT = COST * 100


def _r(value) -> float | None:
    if value is None:
        return None
    value = float(value)
    return None if np.isnan(value) or np.isinf(value) else round(value, 2)


def _d(ts) -> str:
    return str(pd.Timestamp(ts).date())


def series_frame(history: pd.DataFrame) -> pd.DataFrame:
    """The named series of ``SERIES`` over the whole history (indicators need its past)."""
    df = add_macd(add_rsi(add_bollinger_bands(history)))
    close = df["Close"]
    frame = pd.DataFrame(index=df.index)
    frame["CLOSE"] = close
    frame["OPEN"] = df["Open"]
    frame["HIGH"] = df["High"]
    frame["LOW"] = df["Low"]
    volume_ma = df["Volume"].rolling(20).mean()
    frame["VOLUME_RATIO_20"] = df["Volume"] / volume_ma.replace(0, np.nan)
    frame["RSI_14"] = df["RSI"]
    frame["BB_UPPER"] = df["BB_Upper"]
    frame["BB_MIDDLE"] = df["BB_Middle"]
    frame["BB_LOWER"] = df["BB_Lower"]
    span = df["BB_Upper"] - df["BB_Lower"]
    frame["BB_PERCENT_B"] = (close - df["BB_Lower"]) / span.replace(0, np.nan)
    frame["BB_WIDTH"] = span / df["BB_Middle"]
    for window in (20, 50, 100, 200):
        frame[f"SMA_{window}"] = close.rolling(window).mean()
    frame["MACD"] = df["MACD"]
    frame["MACD_SIGNAL"] = df["MACD_Signal"]
    for window in CHANNEL_WINDOWS:
        frame[f"CHANNEL_HIGH_{window}"] = df["High"].shift(1).rolling(window).max()
        frame[f"CHANNEL_LOW_{window}"] = df["Low"].shift(1).rolling(window).min()
    frame["RETURN_1D"] = (close / close.shift(1) - 1) * 100
    # too few rows for a meaningful value: the same minimums as ``calculate_indicators``
    frame.iloc[: RSI_MIN_ROWS - 1, frame.columns.get_loc("RSI_14")] = np.nan
    for column in ("MACD", "MACD_SIGNAL"):
        frame.iloc[: MACD_MIN_ROWS - 1, frame.columns.get_loc(column)] = np.nan
    return frame


# --- conditions -----------------------------------------------------------------------------
def describe_condition(condition: dict) -> str:
    other = condition.get("value_series")
    target = other if other is not None else condition.get("value")
    return f"{condition['series']} {condition['op']} {target}"


def condition_mask(frame: pd.DataFrame, conditions: Sequence[dict], match: str) -> pd.Series:
    """Days on which the conditions hold (``ALL`` or ``ANY``); NaN never holds."""
    masks = []
    for condition in conditions:
        left = frame[condition["series"]]
        if condition.get("value_series") is not None:
            right = frame[condition["value_series"]]
        else:
            right = pd.Series(float(condition["value"]), index=frame.index)
        op = condition["op"]
        valid = left.notna() & right.notna()
        if op == "<":
            mask = left < right
        elif op == "<=":
            mask = left <= right
        elif op == ">":
            mask = left > right
        elif op == ">=":
            mask = left >= right
        else:
            prev_left, prev_right = left.shift(1), right.shift(1)
            valid &= prev_left.notna() & prev_right.notna()
            if op == "CROSSES_ABOVE":
                mask = (prev_left <= prev_right) & (left > right)
            else:
                mask = (prev_left >= prev_right) & (left < right)
        masks.append(mask & valid)
    if not masks:
        return pd.Series(False, index=frame.index)
    combined = masks[0]
    for mask in masks[1:]:
        combined = combined & mask if match == "ALL" else combined | mask
    return combined.astype(bool)


def _in_period(frame: pd.DataFrame, period: dict) -> pd.DataFrame:
    return frame.loc[pd.Timestamp(period["start"]) : pd.Timestamp(period["end"])]


def _forward(frame: pd.DataFrame, position: int, days: int) -> float | None:
    if position + days >= len(frame):
        return None
    close = frame["CLOSE"]
    return _r((close.iloc[position + days] / close.iloc[position] - 1) * 100)


def _episodes(positions: Sequence[int], gap: int) -> list[list[int]]:
    groups: list[list[int]] = []
    for position in positions:
        if groups and position - groups[-1][-1] <= gap:
            groups[-1].append(position)
        else:
            groups.append([position])
    return groups


def _period_head(frame: pd.DataFrame, period: dict) -> dict:
    rows = _in_period(frame, period)
    head = {"label": period.get("label", ""), "start": period["start"], "end": period["end"]}
    if not rows.empty:
        head["first_date"], head["last_date"] = _d(rows.index[0]), _d(rows.index[-1])
    head["rows"] = int(len(rows))
    return head


# --- window_stats ---------------------------------------------------------------------------
def _windows(close: pd.Series, measures: Sequence[str], window_days: int) -> dict:
    """The ``window_days``-day close-to-close span with the highest / lowest return."""
    out: dict = {}
    if len(close) <= window_days:
        return out
    change = close / close.shift(window_days) - 1
    for name, key, end in (
        ("BEST_WINDOW", "best_window", change.idxmax),
        ("WORST_WINDOW", "worst_window", change.idxmin),
    ):
        if name not in measures:
            continue
        last = close.index.get_loc(end())
        first = last - window_days
        out[key] = {
            "start_date": _d(close.index[first]),
            "start_close": _r(close.iloc[first]),
            "end_date": _d(close.index[last]),
            "end_close": _r(close.iloc[last]),
            "pct": _r((close.iloc[last] / close.iloc[first] - 1) * 100),
            "trading_days": window_days,
        }
    return out


MOVE_STATE = ("RSI_14", "BB_PERCENT_B", "VOLUME_RATIO_20")


def _move_state(rows: pd.DataFrame, low, high) -> dict:
    """RSI, %B and the volume ratio on the move's low and high day, and the mean volume
    ratio over the move (decision G-33: a wave question asks for the state at its peak)."""
    first, last = sorted([low, high])
    mean = rows.loc[first:last, "VOLUME_RATIO_20"].mean()
    return {
        "at_low": {name: _r(rows.loc[low, name]) for name in MOVE_STATE},
        "at_high": {name: _r(rows.loc[high, name]) for name in MOVE_STATE},
        "mean_volume_ratio": _r(mean),
    }


def _stats(
    frame: pd.DataFrame, period: dict, measures: Sequence[str], window_days: int = WINDOW_DAYS
) -> dict:
    rows = _in_period(frame, period)
    out = _period_head(frame, period)
    if rows.empty:
        return out
    close = rows["CLOSE"]
    out["first_close"], out["last_close"] = _r(close.iloc[0]), _r(close.iloc[-1])
    out["return_pct"] = _r((close.iloc[-1] / close.iloc[0] - 1) * 100)
    if "PEAK" in measures:
        out["peak"] = {"date": _d(close.idxmax()), "close": _r(close.max())}
    if "TROUGH" in measures:
        out["trough"] = {"date": _d(close.idxmin()), "close": _r(close.min())}
    if "MAX_DRAWDOWN" in measures:
        drawdown = close / close.cummax() - 1
        trough = drawdown.idxmin()
        peak = close.loc[:trough].idxmax()
        # G-36: the first close back at the peak after the trough, inside the period
        back = close.loc[trough:].iloc[1:]
        back = back[back >= close.loc[peak]]
        out["max_drawdown"] = {
            "pct": _r(drawdown.min() * 100),
            "peak_date": _d(peak),
            "peak_close": _r(close.loc[peak]),
            "trough_date": _d(trough),
            "trough_close": _r(close.loc[trough]),
            "recovery_date": _d(back.index[0]) if drawdown.min() < 0 and len(back) else None,
        }
        # G-36: a risk measure, given with the drawdown only
        returns = close.pct_change().dropna()
        out["volatility_pct"] = (
            _r(returns.std(ddof=1) * np.sqrt(252) * 100) if len(returns) > 1 else None
        )
    if "RISE_FROM_LOW" in measures:
        low = close.idxmin()
        after = close.loc[low:]
        high = after.idxmax()
        out["rise_from_low"] = {
            "low_date": _d(low),
            "low_close": _r(close.loc[low]),
            "high_date": _d(high),
            "high_close": _r(close.loc[high]),
            "pct": _r((close.loc[high] / close.loc[low] - 1) * 100),
            "trading_days": int(len(close.loc[low:high]) - 1),
            **_move_state(rows, low, high),
        }
    out.update(_windows(close, measures, window_days))
    if "FALL_FROM_HIGH" in measures:
        high = close.idxmax()
        after = close.loc[high:]
        low = after.idxmin()
        out["fall_from_high"] = {
            "high_date": _d(high),
            "high_close": _r(close.loc[high]),
            "low_date": _d(low),
            "low_close": _r(close.loc[low]),
            "pct": _r((close.loc[low] / close.loc[high] - 1) * 100),
            "trading_days": int(len(close.loc[high:low]) - 1),
            **_move_state(rows, low, high),
        }
    return out


def window_stats(
    frames: dict[str, pd.DataFrame],
    periods: Sequence[dict],
    measures: Sequence[str],
    compare_with: Sequence[str] | None = None,
    window_days: int = WINDOW_DAYS,
) -> dict:
    """Return, peak, trough, maximum drawdown, rise from the low, per ticker and period.

    ``frames`` is ordered: the first ticker is the subject. With ``compare_with`` (tickers also
    in ``frames``), every other ticker is compared with each of them (G-36); without it, the
    subject is compared with the rest."""
    tickers = list(frames)
    others = [t for t in (compare_with or []) if t in frames and t != tickers[0]]
    subjects = [t for t in tickers if t not in others] if others else tickers[:1]
    if not others and len(tickers) > 1:
        others = tickers[1:]
    results = []
    for period in periods:
        for ticker in tickers:
            stats = _stats(frames[ticker], period, measures, window_days)
            results.append({"ticker": ticker, **stats})
    ranking, excess = [], []
    for period in periods:
        label = period.get("label", "")
        rows = [r for r in results if r["label"] == label and r.get("return_pct") is not None]
        if len(rows) > 1:
            ordered = sorted(rows, key=lambda r: -r["return_pct"])
            ranking.append(
                {
                    "period": label,
                    "order": [
                        {"rank": n + 1, "ticker": r["ticker"], "return_pct": r["return_pct"]}
                        for n, r in enumerate(ordered)
                    ],
                }
            )
        for name in subjects:
            subject = next((r for r in rows if r["ticker"] == name), None)
            for other in others:
                row = next((r for r in rows if r["ticker"] == other), None)
                if subject is not None and row is not None:
                    excess.append(
                        {
                            "period": label,
                            "ticker": name,
                            "versus": other,
                            "excess_pp": _r(subject["return_pct"] - row["return_pct"]),
                        }
                    )
    return {
        "results": results,
        "ranking": ranking,
        "excess": excess,
        "definition": (
            "Closing prices inside each period; return = last close / first close - 1; "
            "maximum drawdown = largest fall from a running peak of the closes; rise from low "
            "= period's lowest close to the highest close after it, in trading days (a rise or "
            "fall also gives RSI(14), %B and the volume / 20-day average volume on its low and "
            "high day, and the mean volume ratio over it); excess "
            "= a ticker's return minus the other's, in percentage points (with compare_with, "
            "every other ticker against each compare_with ticker)."
            + (
                " With the maximum drawdown: recovery date = the first day after the trough, "
                "inside the period, whose close is at or above the peak close (none if it did "
                "not get back); volatility = sample standard deviation of the period's daily "
                "close-to-close returns x sqrt(252) x 100, annualised, in percent."
                if "MAX_DRAWDOWN" in measures
                else ""
            )
            + (
                f" Best / worst window = the {window_days}-trading-day close-to-close span "
                "inside the period with the highest / lowest return (first one on a tie)."
                if {"BEST_WINDOW", "WORST_WINDOW"} & set(measures)
                else ""
            )
        ),
    }


# --- indicator_values -----------------------------------------------------------------------
def _dates_listed(index) -> list[str]:
    return [_d(d) for d in index[:MAX_ROWS]]


def _summary(rows: pd.DataFrame) -> dict:
    rsi, close = rows["RSI_14"], rows["CLOSE"]
    summary: dict = {}
    if rsi.notna().any():
        summary["rsi_max"] = {"value": _r(rsi.max()), "date": _d(rsi.idxmax())}
        summary["rsi_min"] = {"value": _r(rsi.min()), "date": _d(rsi.idxmin())}
    for name, mask in (
        ("rsi_above_70", rsi > 70),
        ("rsi_above_80", rsi > 80),
        ("rsi_below_30", rsi < 30),
        ("rsi_below_20", rsi < 20),
        ("close_above_upper_band", close > rows["BB_UPPER"]),
        ("close_below_lower_band", close < rows["BB_LOWER"]),
    ):
        summary[f"days_{name}"] = int(mask.sum())
        summary[f"dates_{name}"] = _dates_listed(rows.index[mask])
    sma200 = rows["SMA_200"]
    known = sma200.notna()
    if known.any():
        summary["share_close_above_sma200_pct"] = _r((close[known] > sma200[known]).mean() * 100)
        summary["share_sma50_above_sma200_pct"] = _r(
            (rows["SMA_50"][known] > sma200[known]).mean() * 100
        )
    ratio = rows["VOLUME_RATIO_20"]
    if ratio.notna().any():
        summary["volume_ratio_max"] = {"value": _r(ratio.max()), "date": _d(ratio.idxmax())}
    return summary


def _nearest_on_or_before(frame: pd.DataFrame, text: str):
    before = frame.loc[: pd.Timestamp(text)]
    return None if before.empty else before.index[-1]


def indicator_values(
    frame: pd.DataFrame,
    periods: Sequence[dict],
    at: str,
    dates: Sequence[str] | None,
    fields: Sequence[str],
) -> dict:
    """Indicator values at a point of each period plus a summary of the whole period."""
    fields = list(fields) or ["CLOSE", "RSI_14", "BB_PERCENT_B", "VOLUME_RATIO_20"]
    out = []
    for period in periods:
        rows = _in_period(frame, period)
        head = _period_head(frame, period)
        if rows.empty:
            out.append(head)
            continue
        if at == "PERIOD_PEAK":
            points = [rows["CLOSE"].idxmax()]
        elif at == "PERIOD_TROUGH":
            points = [rows["CLOSE"].idxmin()]
        elif at == "DATES":
            points = [
                p for p in (_nearest_on_or_before(frame, d) for d in dates or []) if p is not None
            ]
        else:
            points = [rows.index[-1]]
        values = []
        for point in points[:MAX_ROWS]:
            row = frame.loc[point]
            values.append({"date": _d(point), **{f: _r(row[f]) for f in fields}})
        out.append({**head, "at": at, "values": values, "summary": _summary(rows)})
    return {
        "periods": out,
        "definition": (
            "RSI 14 (Wilder), Bollinger 20/2 (%B = (close - lower) / (upper - lower), width = "
            "(upper - lower) / middle), SMA 20/50/200, MACD 12/26/9, volume / its 20-day average; "
            "the summary counts the period's trading days (at most 15 dates listed)."
        ),
    }


# --- scan_events ----------------------------------------------------------------------------
def _horizon_stats(episodes: Sequence[dict], horizons: Sequence[int], success: str) -> list[dict]:
    stats = []
    for h in horizons:
        values = [e["forward"][str(h)] for e in episodes if e["forward"][str(h)] is not None]
        if values:
            hits = [v > 0 for v in values] if success == "UP" else [v < 0 for v in values]
            stats.append(
                {
                    "days": h,
                    "count": len(values),
                    "mean_pct": _r(np.mean(values)),
                    "median_pct": _r(np.median(values)),
                    "success_rate_pct": _r(np.mean(hits) * 100),
                    "negative_rate_pct": _r(np.mean([v < 0 for v in values]) * 100),
                }
            )
        else:
            stats.append({"days": h, "count": 0})
    return stats


def _split_value(split: pd.Series, ts) -> bool | None:
    """The split condition on a day: the last known value on or before it (another series
    may trade on other days); ``None`` when it is not defined (e.g. SMA200 too short)."""
    known = split.loc[:ts]
    if known.empty or pd.isna(known.iloc[-1]):
        return None
    return bool(known.iloc[-1])


def scan_events(
    frame: pd.DataFrame,
    periods: Sequence[dict],
    conditions: Sequence[dict],
    match: str,
    forward_days: Sequence[int],
    success: str = "UP",
    *,
    split: pd.Series | None = None,
    split_rule: str | None = None,
) -> dict:
    """Days on which the conditions hold, grouped into episodes, and what followed them.

    With ``split`` (1 / 0 / NaN per day of another series, decision G-18) each episode is
    put in the group of the split condition on its first day, and every group gets the same
    statistics: events in two market regimes, for instance."""
    mask = condition_mask(frame, conditions, match)
    horizons = sorted(set(int(h) for h in forward_days))
    position = {ts: n for n, ts in enumerate(frame.index)}
    out = []
    for period in periods:
        rows = _in_period(frame, period)
        head = _period_head(frame, period)
        days = [position[ts] for ts in rows.index[mask.loc[rows.index]]] if not rows.empty else []
        groups = _episodes(days, EPISODE_GAP)
        episodes = []
        for group in groups:
            first = group[0]
            row = frame.iloc[first]
            episode = {
                "start": _d(frame.index[first]),
                "end": _d(frame.index[group[-1]]),
                "days": len(group),
                "close": _r(row["CLOSE"]),
                "rsi": _r(row["RSI_14"]),
                "percent_b": _r(row["BB_PERCENT_B"]),
                "forward": {str(h): _forward(frame, first, h) for h in horizons},
            }
            if split is not None:
                episode["split"] = _split_value(split, frame.index[first])
            episodes.append(episode)
        result = {
            **head,
            "event_days": len(days),
            "episode_count": len(episodes),
            "episodes": episodes[:MAX_ROWS],
            "horizons": _horizon_stats(episodes, horizons, success),
        }
        if split is not None:
            result["groups"] = []
            for holds in (True, False, None):
                members = [e for e in episodes if e["split"] is holds]
                if holds is None and not members:
                    continue
                result["groups"].append(
                    {
                        "holds": holds,
                        "episode_count": len(members),
                        "first_days": [e["start"] for e in members][:MAX_ROWS],
                        "horizons": _horizon_stats(members, horizons, success),
                    }
                )
        out.append(result)
    rule = f" {match} ".join(describe_condition(c) for c in conditions)
    definition = (
        f"Event day = a trading day on which {rule}. Event days at most {EPISODE_GAP} "
        "trading days apart form one episode; statistics use each episode's first day "
        "(independent events). Forward return = close N trading days later / close of that "
        f"day - 1 (may use days after the period's end). Success = forward return "
        f"{'above' if success == 'UP' else 'below'} 0."
    )
    extra: dict = {}
    if split is not None:
        extra["split"] = split_rule
        definition += (
            f" Groups: whether {split_rule} held on the episode's first day (the last close on "
            "or before it); undefined values form their own group."
        )
    return {
        "conditions": rule,
        "success": success,
        **extra,
        "periods": out,
        "definition": definition,
    }


# --- laggard_catchup ------------------------------------------------------------------------
MAX_DATES = 24


def _month_ends(index: pd.DatetimeIndex) -> list[int]:
    """Positions of the last trading day of each month; the last row only counts when a
    later row shows the month changed (it never does), so it is left out."""
    months = index.to_period("M")
    return [n for n in range(len(index) - 1) if months[n] != months[n + 1]]


def _change(series: pd.Series, a: int, b: int) -> float | None:
    if a < 0 or b >= len(series):
        return None
    first, last = series.iloc[a], series.iloc[b]
    if pd.isna(first) or pd.isna(last) or first == 0:
        return None
    return float(last / first - 1)


def laggard_catchup(
    closes: dict[str, pd.Series],
    start: str,
    end: str,
    lookback_days: int,
    forward_days: Sequence[int],
    *,
    benchmark: pd.Series | None = None,
    benchmark_name: str = "SECTOR_MEDIAN",
    market: pd.Series | None = None,
    market_name: str | None = None,
    reference: Sequence[str] = (),
) -> dict:
    """Sector laggards at month ends and their excess return over the next days.

    At each month end in [start, end]: a member is a laggard when its return over the last
    ``lookback_days`` is below the benchmark's (a sector index, or the members' median);
    with ``market``, only month ends on which the benchmark's return beat the market's
    count. Excess = member's forward return minus the benchmark's, in percentage points;
    success = excess above 0 (the laggard caught up). Leaders (the other members) are the
    control group."""
    calendar = pd.DatetimeIndex(
        (benchmark if benchmark is not None else next(iter(closes.values()))).index
    )
    aligned = {t: s.reindex(calendar, method="ffill") for t, s in closes.items()}
    bench = benchmark.reindex(calendar) if benchmark is not None else None
    mkt = market.reindex(calendar, method="ffill") if market is not None else None
    horizons = sorted(set(int(h) for h in forward_days))
    lo, hi = pd.Timestamp(start), pd.Timestamp(end)
    dates, observations = [], {"LAGGARD": [], "LEADER": []}
    checked = used = 0
    for p in _month_ends(calendar):
        if not lo <= calendar[p] <= hi:
            continue
        back = {t: _change(s, p - lookback_days, p) for t, s in aligned.items()}
        known = [v for v in back.values() if v is not None]
        if bench is not None:
            bench_back = _change(bench, p - lookback_days, p)
        else:
            bench_back = float(np.median(known)) if known else None
        if bench_back is None:
            continue
        checked += 1
        row: dict = {"date": _d(calendar[p]), "benchmark_lookback_pct": _r(bench_back * 100)}
        gate = True
        if mkt is not None:
            market_back = _change(mkt, p - lookback_days, p)
            row["market_lookback_pct"] = _r(market_back * 100) if market_back is not None else None
            gate = market_back is not None and bench_back > market_back
        row["gate"] = gate
        row["laggards"] = []
        if gate:
            used += 1
            forward_members = {
                h: {t: _change(s, p, p + h) for t, s in aligned.items()} for h in horizons
            }
            bench_forward = {}
            for h in horizons:
                if bench is not None:
                    bench_forward[h] = _change(bench, p, p + h)
                else:
                    values = [v for v in forward_members[h].values() if v is not None]
                    bench_forward[h] = float(np.median(values)) if values else None
            for ticker, value in back.items():
                if value is None:
                    continue
                group = "LAGGARD" if value < bench_back else "LEADER"
                excess = {}
                for h in horizons:
                    mine, theirs = forward_members[h][ticker], bench_forward[h]
                    excess[str(h)] = (
                        _r((mine - theirs) * 100)
                        if mine is not None and theirs is not None
                        else None
                    )
                observations[group].append({"date": row["date"], "forward": excess})
                if group == "LAGGARD":
                    row["laggards"].append(
                        {"ticker": ticker, "lookback_pct": _r(value * 100), "excess": excess}
                    )
        dates.append(row)
    groups = []
    for name, rows in observations.items():
        stats = []
        for h in horizons:
            values = [r["forward"][str(h)] for r in rows if r["forward"][str(h)] is not None]
            item: dict = {"days": h, "count": len(values)}
            if values:
                item.update(
                    {
                        "dates": len({r["date"] for r in rows if r["forward"][str(h)] is not None}),
                        "mean_excess_pp": _r(np.mean(values)),
                        "median_excess_pp": _r(np.median(values)),
                        "success_rate_pct": _r(np.mean([v > 0 for v in values]) * 100),
                    }
                )
            stats.append(item)
        groups.append({"group": name, "horizons": stats})
    gate_text = (
        f" Only month ends on which the {benchmark_name} return over the same "
        f"{lookback_days} days beat the {market_name} return count."
        if market is not None
        else ""
    )
    return {
        "members": list(closes),
        "reference_members": [t for t in closes if t in set(reference)],
        "benchmark": benchmark_name,
        "market": market_name,
        "lookback_days": lookback_days,
        "forward_days": horizons,
        "dates_checked": checked,
        "dates_used": used,
        "dates": dates[:MAX_DATES],
        "groups": groups,
        "definition": (
            f"At each month end (last trading day of the month) from {start} to {end}: a "
            f"member is a laggard when its return over the last {lookback_days} trading days "
            f"is below the {benchmark_name} return over the same days; the other members are "
            f"leaders (control group).{gate_text} Excess = member's return N trading days "
            f"later minus the {benchmark_name} return, in percentage points (may use days "
            "after the period's end); success = excess above 0 (caught up). Observations of "
            "consecutive month ends overlap when N is longer than a month, so they are not "
            "independent."
        ),
    }


# --- backtest_rule --------------------------------------------------------------------------
def backtest_rule(
    frame: pd.DataFrame,
    periods: Sequence[dict],
    conditions: Sequence[dict],
    match: str,
    entry: str,
    hold_days: int,
    *,
    exit_conditions: Sequence[dict] | None = None,
    exit_match: str = "ANY",
    exit_timing: str = "SAME_CLOSE",
) -> dict:
    """A user rule: enter when the conditions hold, exit after ``hold_days`` trading days.

    With ``exit_conditions`` (G-19) the trade closes at the first close after entry on which
    they hold, at the latest after ``hold_days``; a trade still open at the period's end
    closes at its last close. With ``exit_timing`` NEXT_OPEN (G-27) an exit condition sells at
    the next day's open instead (at the close when the data has no next day)."""
    mask = condition_mask(frame, conditions, match)
    exits = condition_mask(frame, exit_conditions, exit_match) if exit_conditions else None
    position = {ts: n for n, ts in enumerate(frame.index)}
    out = []
    for period in periods:
        rows = _in_period(frame, period)
        head = _period_head(frame, period)
        if rows.empty:
            out.append({**head, "trade_count": 0, "trades": []})
            continue
        last = position[rows.index[-1]]
        trades, skipped, free_from = [], 0, 0
        for ts in rows.index[mask.loc[rows.index]]:
            signal = position[ts]
            if signal < free_from:
                continue
            start = signal + 1 if entry == "NEXT_OPEN" else signal
            stop = start + hold_days
            reason = "HOLD_DAYS"
            if exits is not None:
                if start > last:
                    skipped += 1
                    continue
                first_exit = start if entry == "NEXT_OPEN" else start + 1  # a close after the entry
                window = range(first_exit, min(stop, last) + 1)
                hit = next((k for k in window if exits.iloc[k]), None)
                if hit is not None:
                    stop, reason = hit, "EXIT_CONDITION"
                elif stop > last:
                    stop, reason = last, "PERIOD_END"
            elif stop > last:
                skipped += 1
                continue
            price_in = (
                frame["OPEN"].iloc[start] if entry == "NEXT_OPEN" else frame["CLOSE"].iloc[start]
            )
            price_out = frame["CLOSE"].iloc[stop]
            note: dict = {}
            if reason == "EXIT_CONDITION" and exit_timing == "NEXT_OPEN":
                if stop + 1 < len(frame):
                    stop += 1
                    price_out = frame["OPEN"].iloc[stop]
                else:
                    note = {"exit_note": "NO_NEXT_DAY"}
            gross = price_out / price_in
            net = gross * (1 - COST) ** 2 - 1
            trades.append(
                {
                    "signal_date": _d(frame.index[signal]),
                    "entry_date": _d(frame.index[start]),
                    "exit_date": _d(frame.index[stop]),
                    "entry_price": _r(price_in),
                    "exit_price": _r(price_out),
                    "net_return_pct": _r(net * 100),
                    **({"exit_reason": reason} if exits is not None else {}),
                    **note,
                }
            )
            free_from = stop + (1 if entry == "SAME_CLOSE" else 0)
        close = rows["CLOSE"]
        nets = [t["net_return_pct"] / 100 for t in trades]
        result = {
            **head,
            "trade_count": len(trades),
            "trades": trades[:MAX_ROWS],
            "signals_not_traded": skipped,
            "buy_and_hold_pct": _r((close.iloc[-1] / close.iloc[0] - 1) * 100),
        }
        if trades:
            wins = sum(1 for n in nets if n > 0)
            result.update(
                {
                    "wins": wins,
                    "win_rate_pct": _r(wins / len(trades) * 100),
                    "total_net_return_pct": _r((np.prod([1 + n for n in nets]) - 1) * 100),
                    "average_trade_pct": _r(np.mean(nets) * 100),
                }
            )
            result["excess_vs_buy_and_hold_pp"] = _r(
                result["total_net_return_pct"] - result["buy_and_hold_pct"]
            )
        out.append(result)
    rule = f" {match} ".join(describe_condition(c) for c in conditions)
    timing = "the next day's open" if entry == "NEXT_OPEN" else "the signal day's close"
    extra: dict = {}
    if exits is not None:
        exit_rule = f" {exit_match} ".join(describe_condition(c) for c in exit_conditions or [])
        extra["exit_conditions"] = exit_rule
        when = (
            f"exit at the next day's open after the first close after entry on which "
            f"{exit_rule} (at that close when the data has no next day)"
            if exit_timing == "NEXT_OPEN"
            else f"exit at the first close after entry on which {exit_rule}"
        )
        exit_text = (
            f"{when}, at the latest at the "
            f"close of the {hold_days}th trading day after entry (a trade open at the period's "
            "end closes at its last close)"
        )
        tail = ""
    else:
        exit_text = f"exit at the close of the {hold_days}th trading day after entry"
        tail = " Signals whose exit falls after the period's end are not traded."
    return {
        "conditions": rule,
        "entry": entry,
        "hold_days": hold_days,
        **extra,
        "periods": out,
        "definition": (
            f"Signal = a trading day on which {rule}; entry at {timing}; {exit_text}; no "
            f"overlapping trades; {COST_PCT:.2f}% cost per side; returns compounded; "
            f"buy-and-hold = period's first close to last close.{tail}"
        ),
    }


# --- seasonality (G-19) ---------------------------------------------------------------------
def seasonality(frame: pd.DataFrame, start: str, end: str) -> dict:
    """Each month's return and the statistics of each calendar month over the years."""
    close = frame["CLOSE"].dropna()
    month_end = close.groupby(close.index.to_period("M")).last()
    returns = month_end.pct_change() * 100
    lo, hi = pd.Timestamp(start).to_period("M"), pd.Timestamp(end).to_period("M")
    returns = returns[(returns.index >= lo) & (returns.index <= hi)].dropna()
    months = [{"month": str(m), "return_pct": _r(v)} for m, v in returns.items()]
    calendar = []
    for number in range(1, 13):
        values = returns[[m.month == number for m in returns.index]]
        if values.empty:
            continue
        best, worst = values.idxmax(), values.idxmin()
        calendar.append(
            {
                "month_of_year": number,
                "count": int(len(values)),
                "mean_pct": _r(values.mean()),
                "median_pct": _r(values.median()),
                "positive_rate_pct": _r((values > 0).mean() * 100),
                "best": {"month": str(best), "return_pct": _r(values[best])},
                "worst": {"month": str(worst), "return_pct": _r(values[worst])},
            }
        )
    years = []
    year_end = close.groupby(close.index.year).last()
    for year, value in (year_end.pct_change() * 100).items():
        if lo.year <= int(year) <= hi.year and not pd.isna(value):
            years.append({"year": int(year), "return_pct": _r(value)})
    ranked = sorted(calendar, key=lambda c: -(c["mean_pct"] or 0))
    return {
        "start": start,
        "end": end,
        "month_count": len(months),
        "months": months[-36:],
        "calendar_months": calendar,
        "years": years,
        "best_month_of_year": ranked[0]["month_of_year"] if ranked else None,
        "worst_month_of_year": ranked[-1]["month_of_year"] if ranked else None,
        "definition": (
            "Month return = the month's last close / the previous month's last close - 1 "
            "(adjusted closes); calendar-month statistics pool the same month of every year in "
            "the range (count = number of years); year return = last close of the year / last "
            "close of the previous year - 1; at most the last 36 months are listed."
        ),
    }


# --- return_distribution (G-19) -------------------------------------------------------------
MAX_EXTREME_DAYS = 10


def return_distribution(
    frame: pd.DataFrame,
    start: str,
    end: str,
    confidence: Sequence[float],
    exclude_days: Sequence[int],
) -> dict:
    """Daily returns of a period: volatility, historical VaR and CVaR, best and worst days,
    and the period's return without its best or worst N days."""
    close = frame["CLOSE"].dropna()
    rows = close.loc[pd.Timestamp(start) : pd.Timestamp(end)]
    position = close.index.get_indexer(rows.index[:1])
    base = close.iloc[position[0] - 1 : position[0]] if len(position) and position[0] > 0 else None
    series = pd.concat([base, rows]) if base is not None else rows
    daily = series.pct_change().dropna()
    out: dict = {"start": start, "end": end, "days": int(len(daily))}
    if daily.empty:
        return {**out, "definition": "No daily returns in the period."}
    growth = (1 + daily).prod()
    out.update(
        {
            "first_date": _d(daily.index[0]),
            "last_date": _d(daily.index[-1]),
            "total_return_pct": _r((growth - 1) * 100),
            "mean_daily_pct": _r(daily.mean() * 100),
            "volatility_daily_pct": _r(daily.std() * 100),
            "volatility_annual_pct": _r(daily.std() * np.sqrt(252) * 100),
            "positive_days": int((daily > 0).sum()),
            "negative_days": int((daily < 0).sum()),
        }
    )
    var = []
    for level in confidence:
        cut = float(np.quantile(daily, 1 - float(level) / 100))
        tail = daily[daily <= cut]
        var.append(
            {
                "confidence": level,
                "var_pct": _r(cut * 100),
                "cvar_pct": _r(tail.mean() * 100),
                "tail_days": int(len(tail)),
            }
        )
    out["var"] = var
    ordered = daily.sort_values()
    out["worst_days"] = [
        {"date": _d(d), "return_pct": _r(v * 100)}
        for d, v in ordered.iloc[:MAX_EXTREME_DAYS].items()
    ]
    out["best_days"] = [
        {"date": _d(d), "return_pct": _r(v * 100)}
        for d, v in ordered.iloc[::-1].iloc[:MAX_EXTREME_DAYS].items()
    ]
    excluding = []
    for n in sorted(set(int(k) for k in exclude_days)):
        if n <= 0 or n >= len(daily):
            continue
        without_best = (1 + ordered.iloc[:-n]).prod() - 1
        without_worst = (1 + ordered.iloc[n:]).prod() - 1
        without_both = (1 + ordered.iloc[n:-n]).prod() - 1 if 2 * n < len(daily) else None
        excluding.append(
            {
                "n": n,
                "without_best_pct": _r(without_best * 100),
                "without_worst_pct": _r(without_worst * 100),
                "without_both_pct": _r(without_both * 100) if without_both is not None else None,
            }
        )
    out["excluding"] = excluding
    out["definition"] = (
        "Daily return = close / previous close - 1 (adjusted closes; the first day uses the "
        "close before the period); annual volatility = daily standard deviation x sqrt(252); "
        "historical VaR at confidence c = the (100 - c)th percentile of the daily returns "
        "(linear interpolation), CVaR = the mean of the daily returns at or below it; return "
        "without the best (worst) N days = the period's daily returns compounded with those N "
        "days left out; at most 10 best and worst days are listed."
    )
    return out


# --- correlation (G-19) ---------------------------------------------------------------------
def correlation(closes: dict[str, pd.Series], start: str, end: str, frequency: str) -> dict:
    """Pairwise correlation of returns and each ticker's beta against the first ticker."""
    lo, hi = pd.Timestamp(start), pd.Timestamp(end)
    table = pd.DataFrame({t: s for t, s in closes.items()}).sort_index()
    table = table.loc[:hi].ffill()
    if frequency == "WEEKLY":
        table = table.resample("W-FRI").last()
    returns = table.pct_change().loc[lo:hi]
    tickers = list(closes)
    pairs = []
    for i, a in enumerate(tickers):
        for b in tickers[i + 1 :]:
            both = returns[[a, b]].dropna()
            pairs.append(
                {
                    "a": a,
                    "b": b,
                    "observations": int(len(both)),
                    "correlation": _r(both[a].corr(both[b])) if len(both) > 2 else None,
                }
            )
    first = tickers[0]
    betas = []
    for other in tickers[1:]:
        both = returns[[first, other]].dropna()
        variance = both[first].var()
        beta = both[other].cov(both[first]) / variance if len(both) > 2 and variance else None
        betas.append({"ticker": other, "versus": first, "beta": _r(beta)})
    unit = "weekly (Friday close)" if frequency == "WEEKLY" else "daily"
    return {
        "tickers": tickers,
        "start": start,
        "end": end,
        "frequency": frequency,
        "pairs": pairs,
        "betas": betas,
        "definition": (
            f"Pearson correlation of {unit} close-to-close returns on the dates both series "
            f"have; beta of a ticker = covariance of its returns with {first}'s / variance of "
            f"{first}'s returns (sensitivity to {first})."
        ),
    }


# --- find_squeezes --------------------------------------------------------------------------
def find_squeezes(
    frame: pd.DataFrame,
    start: str,
    end: str,
    width_percentile: float = 15,
    breakout_within_days: int = 40,
    forward_days: int = 20,
) -> dict:
    """Bollinger band squeezes and the first breakout after each."""
    rows = frame.loc[pd.Timestamp(start) : pd.Timestamp(end)]
    width = rows["BB_WIDTH"].dropna()
    base = {
        "start": start,
        "end": end,
        "width_percentile": width_percentile,
        "definition": (
            "Band width = (upper - lower) / middle of Bollinger 20/2; squeeze days = width at "
            f"or below the period's {width_percentile:g}th percentile, days at most "
            f"{SQUEEZE_GAP} trading days apart form one squeeze; breakout = first close above "
            f"the upper (UP) or below the lower (DOWN) band within {breakout_within_days} "
            f"trading days after the squeeze; fake = a close back through the middle band "
            f"within {FAKE_BREAKOUT_DAYS} days; forward return over {forward_days} trading "
            "days from the breakout close."
        ),
    }
    if len(width) < 2:
        return {**base, "squeezes": [], "squeeze_count": 0}
    threshold = float(np.percentile(width, width_percentile))
    position = {ts: n for n, ts in enumerate(frame.index)}
    days = [position[ts] for ts in width.index[width <= threshold]]
    squeezes = []
    for group in _episodes(days, SQUEEZE_GAP):
        span = frame.iloc[group[0] : group[-1] + 1]
        narrow = span["BB_WIDTH"].idxmin()
        item = {
            "start": _d(frame.index[group[0]]),
            "end": _d(frame.index[group[-1]]),
            "narrowest_date": _d(narrow),
            "narrowest_width": _r(span["BB_WIDTH"].min() * 100),
        }
        for k in range(group[-1] + 1, min(group[-1] + 1 + breakout_within_days, len(frame))):
            row = frame.iloc[k]
            direction = (
                "UP"
                if row["CLOSE"] > row["BB_UPPER"]
                else "DOWN"
                if row["CLOSE"] < row["BB_LOWER"]
                else None
            )
            if direction is None:
                continue
            after = frame.iloc[k + 1 : k + 1 + FAKE_BREAKOUT_DAYS]
            middle = row["BB_MIDDLE"]
            fake = bool(
                (after["CLOSE"] < middle).any()
                if direction == "UP"
                else (after["CLOSE"] > middle).any()
            )
            item["breakout"] = {
                "date": _d(frame.index[k]),
                "direction": direction,
                "close": _r(row["CLOSE"]),
                "fake": fake,
                "forward_pct": _forward(frame, k, forward_days),
            }
            break
        squeezes.append(item)
    narrowest = width.idxmin()
    return {
        **base,
        "width_threshold_pct": _r(threshold * 100),
        "narrowest_date": _d(narrowest),
        "narrowest_width_pct": _r(width.min() * 100),
        "squeeze_count": len(squeezes),
        "squeezes": squeezes[:MAX_ROWS],
    }


# --- find_divergences -----------------------------------------------------------------------
def find_divergences(
    frame: pd.DataFrame,
    start: str,
    end: str,
    side: str,
    pivot_window: int = 5,
    min_rsi_gap: float = 3,
    price_tolerance_pct: float = 1,
    max_gap_days: int = 60,
    forward_days: int = 20,
) -> dict:
    """RSI divergence candidates with every checked pivot and why it is or is not one."""
    bearish = side == "BEARISH"
    price = frame["HIGH"] if bearish else frame["LOW"]
    rsi = frame["RSI_14"]
    lo, hi = pd.Timestamp(start), pd.Timestamp(end)
    pivots = []
    for i in range(pivot_window, len(frame) - pivot_window):
        window = price.iloc[i - pivot_window : i + pivot_window + 1]
        value = price.iloc[i]
        if (bearish and value == window.max()) or (not bearish and value == window.min()):
            pivots.append(i)
    checked, candidates = [], []
    for k, i in enumerate(pivots):
        if not lo <= frame.index[i] <= hi:
            continue
        row = {"date": _d(frame.index[i]), "price": _r(price.iloc[i]), "rsi": _r(rsi.iloc[i])}
        earlier = [p for p in reversed(pivots[:k]) if MIN_PIVOT_GAP <= i - p <= max_gap_days]
        if not earlier:
            too_far = any(i - p > max_gap_days for p in pivots[:k])
            checked.append(
                {**row, "reason": "PIVOTS_TOO_FAR_APART" if too_far else "NO_EARLIER_PIVOT"}
            )
            continue
        tolerance = price_tolerance_pct / 100
        p1, r1 = price.iloc[i], rsi.iloc[i]
        reason, chosen = None, earlier[0]
        for previous in earlier:  # the latest earlier pivot that makes a divergence, if any
            p0, r0 = price.iloc[previous], rsi.iloc[previous]
            price_ok = p1 >= p0 * (1 - tolerance) if bearish else p1 <= p0 * (1 + tolerance)
            rsi_ok = (r1 <= r0 - min_rsi_gap) if bearish else (r1 >= r0 + min_rsi_gap)
            if price_ok and rsi_ok:
                reason, chosen = "CANDIDATE", previous
                break
            if previous == earlier[0]:
                if not price_ok:
                    reason = "PRICE_NOT_HIGHER" if bearish else "PRICE_NOT_LOWER"
                else:
                    reason = "RSI_NOT_LOWER" if bearish else "RSI_NOT_HIGHER"
        row["previous"] = {
            "date": _d(frame.index[chosen]),
            "price": _r(price.iloc[chosen]),
            "rsi": _r(rsi.iloc[chosen]),
        }
        if reason == "CANDIDATE":
            candidates.append({**row, "forward_pct": _forward(frame, i, forward_days)})
        checked.append({**row, "reason": reason})
    forwards = [c["forward_pct"] for c in candidates if c["forward_pct"] is not None]
    word = "higher or equal" if bearish else "lower or equal"
    rsi_word = "lower" if bearish else "higher"
    return {
        "start": start,
        "end": end,
        "side": side,
        "candidate_count": len(candidates),
        "candidates": candidates[:MAX_ROWS],
        "checked_count": len(checked),
        "checked": checked[:MAX_CHECKED],
        "forward_days": forward_days,
        "forward_mean_pct": _r(np.mean(forwards)) if forwards else None,
        "forward_median_pct": _r(np.median(forwards)) if forwards else None,
        "definition": (
            f"Pivot = the {'highest high' if bearish else 'lowest low'} within {pivot_window} "
            f"trading days on each side; each pivot is compared with the earlier pivots "
            f"{MIN_PIVOT_GAP} to {max_gap_days} trading days before it; {side} candidate = "
            f"price {word} (tolerance {price_tolerance_pct:g}%) while RSI 14 is {rsi_word} by "
            f"at least {min_rsi_gap:g} points; forward return over {forward_days} trading days "
            "from the candidate's close."
        ),
    }


# --- indicator_agreement (decision G-24) ----------------------------------------------------
AGREEMENT_INDICATORS = ("RSI", "MACD", "BB")
RSI_MODES = ("TREND", "EXTREMES")
AGREEMENT_PATTERNS = 5  # the most frequent disagreement patterns listed
_AGREEMENT_SOURCES = {
    "RSI": ("RSI_14",),
    "MACD": ("MACD", "MACD_SIGNAL"),
    "BB": ("CLOSE", "BB_MIDDLE"),
}


def _directions(rows: pd.DataFrame, indicators: Sequence[str], rsi_mode: str) -> pd.DataFrame:
    """+1 up, -1 down, 0 neutral per indicator and day."""
    out = pd.DataFrame(index=rows.index)
    for name in indicators:
        if name == "RSI" and rsi_mode == "EXTREMES":
            rsi = rows["RSI_14"]
            out[name] = np.where(rsi < 30, 1, np.where(rsi > 70, -1, 0))
        elif name == "RSI":
            out[name] = np.sign(rows["RSI_14"] - 50)
        elif name == "MACD":
            out[name] = np.sign(rows["MACD"] - rows["MACD_SIGNAL"])
        else:
            out[name] = np.sign(rows["CLOSE"] - rows["BB_MIDDLE"])
    return out.astype(int)


def _hit_pct(direction: pd.Series, forward: pd.Series) -> tuple[float | None, int]:
    """Share of days whose direction has the sign of the forward return (neutral days and
    days without a forward return are left out)."""
    known = (direction != 0) & forward.notna()
    n = int(known.sum())
    if n == 0:
        return None, 0
    return _r(((direction[known] * forward[known]) > 0).mean() * 100), n


def _mean_pct(values: pd.Series) -> tuple[float | None, int]:
    values = values.dropna()
    return (_r(values.mean()), int(len(values))) if len(values) else (None, 0)


def indicator_agreement(
    frame: pd.DataFrame,
    start: str,
    end: str,
    indicators: Sequence[str] = AGREEMENT_INDICATORS,
    rsi_mode: str = "TREND",
    forward_days: Sequence[int] = (10, 20),
) -> dict:
    """Do RSI, MACD and the Bollinger middle band point the same way, and which one matched
    the following returns? Descriptive statistics over the days of one period."""
    indicators = [name for name in AGREEMENT_INDICATORS if name in indicators]
    columns = sorted({c for name in indicators for c in _AGREEMENT_SOURCES[name]})
    period = _in_period(frame, {"start": start, "end": end})
    rows = period[period[columns].notna().all(axis=1)]
    out: dict = {"start": start, "end": end, "indicators": indicators, "rsi_mode": rsi_mode}
    if not period.empty:
        out["first_date"], out["last_date"] = _d(period.index[0]), _d(period.index[-1])
    out["days"] = int(len(rows))
    directions = _directions(rows, indicators, rsi_mode)
    up = (directions > 0).any(axis=1)
    down = (directions < 0).any(axis=1)
    disagreement = up & down
    total = directions.sum(axis=1)
    agreement = ~disagreement & ((directions != 0).sum(axis=1) >= 2)
    out["counts"] = {
        "disagreement": int(disagreement.sum()),
        "agreement": int(agreement.sum()),
        "agreement_up": int((agreement & up).sum()),
        "agreement_down": int((agreement & down).sum()),
        "unclear": int((~disagreement & ~agreement).sum()),
    }
    positions = [frame.index.get_loc(day) for day in rows.index[disagreement]]
    out["disagreement_episodes"] = len(_episodes(positions, EPISODE_GAP))
    patterns = directions[disagreement].value_counts(sort=False)
    ordered = sorted(patterns.items(), key=lambda item: (-item[1], [-v for v in item[0]]))
    out["patterns"] = [
        {"pattern": dict(zip(indicators, (int(v) for v in key), strict=True)), "days": int(n)}
        for key, n in ordered[:AGREEMENT_PATTERNS]
    ]
    horizons = []
    for h in sorted(set(int(d) for d in forward_days)):
        forward = pd.Series(
            [_forward(frame, frame.index.get_loc(day), h) for day in rows.index],
            index=rows.index,
            dtype=float,
        )
        row: dict = {"days": h, "observed": int(forward.notna().sum())}
        row["base_rate_pct"] = _hit_pct(pd.Series(1, index=rows.index), forward)[0]
        row["indicators"] = []
        for name in indicators:
            hit, n = _hit_pct(directions[name], forward)
            hit_dis, n_dis = _hit_pct(directions[name][disagreement], forward[disagreement])
            row["indicators"].append(
                {
                    "indicator": name,
                    "hit_pct": hit,
                    "days": n,
                    "hit_pct_disagreement": hit_dis,
                    "days_disagreement": n_dis,
                }
            )
        majority = np.sign(total[disagreement])
        row["majority_hit_pct"], row["majority_days"] = _hit_pct(majority, forward[disagreement])
        row["agreement_hit_pct"], row["agreement_days"] = _hit_pct(
            np.sign(total[agreement]), forward[agreement]
        )
        row["agreement_up_mean_pct"], row["agreement_up_days"] = _mean_pct(forward[agreement & up])
        row["agreement_down_mean_pct"], row["agreement_down_days"] = _mean_pct(
            forward[agreement & down]
        )
        horizons.append(row)
    out["horizons"] = horizons
    rsi_rule = (
        "RSI 14 below 30 up, above 70 down, otherwise neutral"
        if rsi_mode == "EXTREMES"
        else "RSI 14 above 50 up, below 50 down"
    )
    out["definition"] = (
        f"Direction per day: {rsi_rule}; MACD above its signal line up, below down; close "
        "above the Bollinger middle band (20-day average) up, below down. Disagreement = at "
        "least one indicator up and one down; agreement = at least two non-neutral indicators, "
        "all the same way; the rest unclear. Days on which an indicator is not yet defined are "
        f"left out. Hit = the direction has the sign of the return over the next N trading "
        "days (from the day's close; neutral days and days without N later closes are left "
        "out); majority = the sign of the sum of the directions (ties left out); base rate = "
        "share of days with a positive N-day return. Disagreement episodes: disagreement days "
        f"at most {EPISODE_GAP} trading days apart. Daily observations overlap (consecutive "
        "days share most of their forward window), so they are not independent."
    )
    return out

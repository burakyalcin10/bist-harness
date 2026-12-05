"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the sixth plan-first held-out set (``heldout6.md``, the
WSP-2 measurement set).

Pandas only, on the snapshot prices; like ``heldout_reference.py`` it does not import
``bist_harness.tools`` (the engine it checks) and reuses that script's definitions (RSI 14
Wilder, Bollinger 20 / 2 sample deviation, SMA n, volume / its 20-day mean, forward return,
episodes of event days at most 3 trading days apart, 0.15 % cost per side). A lower band
"touch" is a low at or below the lower band. Where a question names days ("günleri") the days
are counted, not episodes. MACD is 12 / 26 / 9 on closes and EMA n is exponential with
adjust=False. A rule's signal is read at a close and filled at the next open; a trade still
open at the period's end is closed at its last close. A rise is the largest close-to-later-close
gain in the period (from the lowest close before the high). Written and committed before the
planned path ran on the set.

    uv run python scripts/heldout6_reference.py > eval/plan_first/heldout6_reference.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from heldout_reference import (  # noqa: E402
    COST,
    episodes,
    frame,
    max_drawdown,
    r2,
    stats,
    total_return,
    window,
)

END = "2026-11-13"  # the data range the question writer was given


def _iso(ts) -> str:
    return pd.Timestamp(ts).date().isoformat()


def _forward(df: pd.DataFrame, n: int) -> pd.Series:
    c = df["Close"]
    return (c.shift(-n) / c - 1) * 100


def _horizon(values: pd.Series) -> dict:
    v = values.dropna()
    return {
        "count": int(len(v)),
        "mean": r2(v.mean()) if len(v) else None,
        "median": r2(v.median()) if len(v) else None,
        "up_rate": r2((v > 0).mean() * 100) if len(v) else None,
    }


def _days_stats(df: pd.DataFrame, days, horizons) -> dict:
    out = {"events": len(days), "dates": [_iso(d) for d in days]}
    for n in horizons:
        out[f"h{n}"] = _horizon(_forward(df, n).loc[days])
    return out


def _percent_b(row) -> float | None:
    return r2((row["Close"] - row["lo"]) / (row["up"] - row["lo"]))


def _macd(c: pd.Series) -> tuple[pd.Series, pd.Series]:
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    return macd, macd.ewm(span=9, adjust=False).mean()


def _rise(c: pd.Series) -> tuple[pd.Timestamp, pd.Timestamp]:
    """(low day, high day) of the largest close-to-later-close rise."""
    gain = c / c.cummin()
    high = gain.idxmax()
    low = c.loc[:high].idxmin()
    return low, high


def _trades_summary(trades: list[float], holds: list[int] | None = None) -> dict:
    out = {
        "trades": len(trades),
        "win_rate": r2(np.mean([x > 0 for x in trades]) * 100) if trades else None,
        "total_net": r2((np.prod([1 + x for x in trades]) - 1) * 100) if trades else 0.0,
    }
    if holds is not None:
        out["average_hold_days"] = r2(np.mean(holds)) if holds else None
    return out


def _equity_drawdown(trades: list[float]) -> float | None:
    if not trades:
        return None
    equity = pd.Series(np.cumprod([1.0] + [1 + x for x in trades]))
    return r2((equity / equity.cummax() - 1).min() * 100)


def _run_rule(w: pd.DataFrame, signal: pd.Series, exit_at) -> tuple[list[float], list[int]]:
    """Signal at a close, buy the next open; ``exit_at(w, entry)`` gives the exit position and
    whether it fills at that day's open (True) or close (False)."""
    idx, trades, holds, i = list(w.index), [], [], 0
    while i < len(idx) - 1:
        if not signal.loc[idx[i]]:
            i += 1
            continue
        entry = i + 1
        j, at_open = exit_at(w, entry)
        price = w["Open"].iloc[j] if at_open else w["Close"].iloc[j]
        trades.append(price / w["Open"].iloc[entry] * (1 - COST) ** 2 - 1)
        holds.append(j - entry)
        i = j + (0 if at_open else 1)
    return trades, holds


def _pivots(series: pd.Series, lowest: bool) -> list[int]:
    out = []
    for i in range(5, len(series) - 5):
        part = series.iloc[i - 5 : i + 6]
        if series.iloc[i] == (part.min() if lowest else part.max()):
            out.append(i)
    return out


def w01() -> dict:  # Q1
    df = frame("THYAO")
    xu = frame("XU100")
    w = window(df, "2022-01-01", "2026-06-30")
    event = w["Low"] <= w["lo"]
    above = w["Close"] > w["sma200"]
    below = w["Close"] < w["sma200"]
    xu_above = (xu["Close"] > xu["sma200"]).reindex(w.index)
    xu_below = (xu["Close"] < xu["sma200"]).reindex(w.index)
    h = (5, 10, 20)
    return {
        "all": stats(df, episodes(event), h),
        "above_sma200": stats(df, episodes(event & above), h),
        "below_sma200": stats(df, episodes(event & below), h),
        "xu100_above_sma200": stats(df, episodes(event & (xu_above == True)), h),  # noqa: E712
        "xu100_below_sma200": stats(df, episodes(event & (xu_below == True)), h),  # noqa: E712
    }


def w02() -> dict:  # Q2
    """Signal: close below SMA50 and RSI(14) < 28; sell at the first close from the entry day on
    with RSI > 55, at the latest the close 15 trading days after the entry."""
    df = frame("EREGL")
    signal = (df["Close"] < df["sma50"]) & (df["rsi"] < 28)

    def exit_at(w, entry):
        last = min(entry + 15, len(w) - 1)
        j = next((k for k in range(entry, last + 1) if w["rsi"].iloc[k] > 55), last)
        return j, False

    out = {}
    for name, (s, e) in (
        ("in_sample", ("2021-01-01", "2024-12-31")),
        ("out_of_sample", ("2025-01-01", "2026-10-30")),
    ):
        w = window(df, s, e)
        trades, _ = _run_rule(w, signal, exit_at)
        out[name] = {
            **_trades_summary(trades),
            "max_drawdown_of_trades": _equity_drawdown(trades),
            "buy_and_hold": r2(total_return(w["Close"])),
            "buy_and_hold_max_drawdown": max_drawdown(w["Close"])["pct"],
        }
    return out


def w03() -> dict:  # Q3
    """Squeeze days: band width in the period's narrowest 10 % (quantile 0.10); days at most 5
    trading days apart form one squeeze. Breakout: the first close outside the bands within 40
    trading days after the squeeze's last day; fake: a close back inside the bands within the
    next 5 trading days; f15 / f30 from the breakout close."""
    df = frame("FROTO")
    df["width"] = (df["up"] - df["lo"]) / df["mid"]
    f15, f30 = _forward(df, 15), _forward(df, 30)
    w = window(df, "2024-01-01", "2026-08-31")
    limit = w["width"].quantile(0.10)
    days = list(np.flatnonzero((w["width"] <= limit).to_numpy()))
    groups: list[list[int]] = []
    for i in days:
        if groups and i - groups[-1][-1] <= 5:
            groups[-1].append(i)
        else:
            groups.append([i])
    out = []
    for group in groups:
        first, last = w.index[group[0]], w.index[group[-1]]
        item = {"start": _iso(first), "end": _iso(last)}
        pos = df.index.get_loc(last)
        for k in range(pos + 1, min(pos + 41, len(df))):
            row = df.iloc[k]
            side = (
                "UP" if row["Close"] > row["up"] else "DOWN" if row["Close"] < row["lo"] else None
            )
            if side is None:
                continue
            after = df.iloc[k + 1 : k + 6]
            inside = (after["Close"] <= after["up"]) & (after["Close"] >= after["lo"])
            item["breakout"] = {
                "date": _iso(df.index[k]),
                "direction": side,
                "fake": bool(inside.any()),
                "f15": r2(f15.iloc[k]),
                "f30": r2(f30.iloc[k]),
            }
            break
        out.append(item)
    return {"threshold_width_pct": r2(limit * 100), "squeezes": out}


def w04() -> dict:  # Q4
    """Bullish RSI divergence: a pivot low (lowest low within 5 days on each side) at or below
    an earlier pivot low 10-60 trading days before it while RSI is higher by at least 3 points.
    Largest rise: the highest high of the next N days over the candidate's close."""
    df = frame("SASA")
    w = window(df, "2023-01-01", "2026-09-30")
    low = w["Low"]
    pivots = _pivots(low, lowest=True)
    candidates = []
    for n, i in enumerate(pivots):
        for j in pivots[:n]:
            if 10 <= i - j <= 60 and low.iloc[i] <= low.iloc[j]:
                if w["rsi"].iloc[i] >= w["rsi"].iloc[j] + 3:
                    candidates.append(w.index[i])
                    break
    out = {"candidates": len(candidates), "dates": [_iso(d) for d in candidates]}
    for n in (10, 25):
        out[f"h{n}"] = _horizon(_forward(df, n).loc[candidates])
        best = []
        for d in candidates:
            pos = df.index.get_loc(d)
            ahead = df["High"].iloc[pos + 1 : pos + 1 + n]
            if len(ahead) == n:
                best.append((ahead.max() / df["Close"].iloc[pos] - 1) * 100)
        out[f"max_rise_{n}"] = {"mean": r2(np.mean(best)) if best else None, "count": len(best)}
    return out


def w05() -> dict:  # Q5
    df = frame("BIMAS")
    w = window(df, "2023-01-01", "2025-12-31")
    days = list(w.index[(w["vratio"] >= 2) & (w["ret"] > 0.03)])
    wave = window(df, "2024-01-01", "2024-12-31")
    low, high = _rise(wave["Close"])
    move = wave.loc[low:high]
    row = df.loc[high]
    pct = r2((df.loc[high, "Close"] / df.loc[low, "Close"] - 1) * 100)
    out = {
        "spike_days": _days_stats(df, days, (5, 15)),
        "wave_2024": {
            "low": _iso(low),
            "high": _iso(high),
            "pct": pct,
            "trading_days": len(move) - 1,
            "rsi_at_high": r2(row["rsi"]),
            "percent_b_at_high": _percent_b(row),
            "mean_volume_ratio": r2(move["vratio"].mean()),
        },
    }
    for t in ("MGROS", "XU100"):
        c = window(frame(t), _iso(low), _iso(high))["Close"]
        r = total_return(c)
        out["wave_2024"][f"{t}_return"] = r2(r)
        out["wave_2024"][f"abnormal_vs_{t}"] = r2(pct - r)
    return out


def w06() -> dict:  # Q9
    """Buy the next open after MACD crosses above its signal (with MACD < 0 for the filtered
    rule); sell the next open after MACD crosses below its signal or a close at least 8 %
    under the entry price."""
    df = frame("TOASO")
    macd, sig = _macd(df["Close"])
    up = (macd.shift(1) <= sig.shift(1)) & (macd > sig)
    down = (macd.shift(1) >= sig.shift(1)) & (macd < sig)

    def exit_at(w, entry):
        price = w["Open"].iloc[entry]
        for k in range(entry, len(w) - 1):
            day = w.index[k]
            if down.loc[day] or w["Close"].iloc[k] <= price * 0.92:
                return k + 1, True
        return len(w) - 1, False

    out = {}
    for name, (s, e) in (
        ("in_sample", ("2022-01-01", "2025-06-30")),
        ("out_of_sample", ("2025-07-01", END)),
    ):
        w = window(df, s, e)
        for rule, signal in (("below_zero", up & (macd < 0)), ("no_filter", up)):
            trades, _ = _run_rule(w, signal, exit_at)
            out[f"{name}_{rule}"] = {
                **_trades_summary(trades),
                "buy_and_hold": r2(total_return(w["Close"])),
            }
    return out


def w07() -> dict:  # Q11
    df = frame("PETKM")
    w = window(df, "2021-01-01", "2026-08-31")
    days = list(w.index[(w["ret"] <= -0.05) & (w["rsi"] < 35)])
    out = _days_stats(df, days, (5, 10, 20))
    f20 = _forward(df, 20).loc[days].dropna()
    for name, day in (("best", f20.idxmax()), ("worst", f20.idxmin())) if len(f20) else ():
        row = df.loc[day]
        out[name] = {
            "date": _iso(day),
            "f20": r2(f20.loc[day]),
            "close_above_sma50": bool(row["Close"] > row["sma50"]),
            "close_above_sma200": bool(row["Close"] > row["sma200"]),
            "volume_ratio": r2(row["vratio"]),
            "percent_b": _percent_b(row),
            "rsi": r2(row["rsi"]),
        }
    return out


def w08() -> dict:  # Q12
    df = frame("EKGYO")
    xu = frame("XU100")
    w = window(df, "2023-03-01", "2025-09-30")
    neg = df["ret"] < 0
    three = neg & neg.shift(1, fill_value=False) & neg.shift(2, fill_value=False)
    event = (three & (df["Close"] < df["lo"])).loc[w.index]
    firsts = episodes(event)
    out = stats(df, firsts, (5, 15))
    for n in (5, 15):
        own = _forward(df, n).loc[firsts]
        idx = _forward(xu, n).reindex(firsts)
        out[f"abnormal_vs_xu100_h{n}"] = _horizon(own - idx.to_numpy())
    out["period_return"] = r2(total_return(w["Close"]))
    out["period_max_drawdown"] = max_drawdown(w["Close"])
    return out


def w09() -> dict:  # Q13
    df = frame("TURSG")
    y = window(df, "2025-01-01", "2025-12-31")["Close"]
    low = y.idxmin()
    after = window(df, _iso(low), END)["Close"]
    w = window(df, "2024-01-01", END)
    hot = w["rsi"] > 75
    groups: list[list[int]] = []  # hot days at most 3 trading days apart (as ``episodes``)
    for i in np.flatnonzero(hot.to_numpy()):
        if groups and i - groups[-1][-1] <= 3:
            groups[-1].append(int(i))
        else:
            groups.append([int(i)])
    f15, f30 = _forward(df, 15), _forward(df, 30)
    periods = []
    for group in groups:
        d = w.index[group[0]]
        span = w.iloc[group[0] : group[-1] + 1]
        periods.append(
            {
                "start": _iso(d),
                "end": _iso(span.index[-1]),
                "close_above_upper_band": bool((span["Close"] > span["up"]).any()),
                "f15": r2(f15.loc[d]),
                "f30": r2(f30.loc[d]),
            }
        )
    last = df.loc[:END].iloc[-1]
    return {
        "low_2025": _iso(low),
        "return_from_low": r2(total_return(after)),
        "peak_after_low": _iso(after.idxmax()),
        "rsi_above_75": periods,
        "as_of": {
            "date": _iso(df.loc[:END].index[-1]),
            "rsi": r2(last["rsi"]),
            "percent_b": _percent_b(last),
            "close_above_sma200": bool(last["Close"] > last["sma200"]),
            "return_60d": r2(total_return(df.loc[:END]["Close"].iloc[-61:])),
        },
    }


def w10() -> dict:  # Q14
    """Buy the next open after a close above the upper band with volume >= 1.5x its 20-day
    mean; sell the next open after the first close below the middle band."""
    df = frame("ASELS")
    signal = (df["Close"] > df["up"]) & (df["vratio"] >= 1.5)

    def exit_at(w, entry):
        for k in range(entry, len(w) - 1):
            if w["Close"].iloc[k] < w["mid"].iloc[k]:
                return k + 1, True
        return len(w) - 1, False

    xu = frame("XU100")
    out = {}
    for name, (s, e) in (
        ("in_sample", ("2023-01-01", "2024-12-31")),
        ("out_of_sample", ("2025-01-01", END)),
    ):
        w = window(df, s, e)
        trades, holds = _run_rule(w, signal, exit_at)
        out[name] = {
            **_trades_summary(trades, holds),
            "buy_and_hold": r2(total_return(w["Close"])),
            "xu100_buy_and_hold": r2(total_return(window(xu, s, e)["Close"])),
        }
    return out


def w11() -> dict:  # Q15
    """Drawdown after the peak: the lowest close after the period's highest close. Bearish
    RSI divergence on the best stock: a pivot high (highest high within 5 days on each side)
    at or above an earlier pivot high 10-60 trading days before it while RSI is lower by at
    least 3 points."""
    s, e = "2023-01-01", "2026-09-30"
    out: dict = {"stocks": {}}
    for t in ("MPARK", "ECILC", "MAVI"):
        c = window(frame(t), s, e)["Close"]
        peak = c.idxmax()
        out["stocks"][t] = {
            "return": r2(total_return(c)),
            "peak": _iso(peak),
            "drawdown_after_peak": r2((c.loc[peak:].min() / c.loc[peak] - 1) * 100),
        }
    ranked = sorted(out["stocks"], key=lambda t: out["stocks"][t]["return"], reverse=True)
    out["ranking"] = ranked
    best = ranked[0]
    df = frame(best)
    w = window(df, s, e)
    high = w["High"]
    pivots = _pivots(high, lowest=False)
    candidates = []
    for n, i in enumerate(pivots):
        for j in pivots[:n]:
            if 10 <= i - j <= 60 and high.iloc[i] >= high.iloc[j]:
                if w["rsi"].iloc[i] <= w["rsi"].iloc[j] - 3:
                    candidates.append(w.index[i])
                    break
    peak = w["Close"].idxmax()
    out["divergence"] = {
        "stock": best,
        "candidates": len(candidates),
        "dates": [_iso(d) for d in candidates],
        "h20": _horizon(_forward(df, 20).loc[candidates]),
        "h40": _horizon(_forward(df, 40).loc[candidates]),
        "peak_within_5_days_of_a_candidate": any(
            abs(w.index.get_loc(d) - w.index.get_loc(peak)) <= 5 for d in candidates
        ),
    }
    return out


def w12() -> dict:  # Q16
    s, e = "2024-01-01", "2026-09-30"
    df = frame("AKSEN")
    c = df["Close"]
    e20, e50 = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
    cross = ((e20.shift(1) <= e50.shift(1)) & (e20 > e50)).loc[window(df, s, e).index]
    days = list(cross.index[cross])
    out: dict = {"crosses": _days_stats(df, days, (10, 30))}
    for t in ("ENJSA", "XU100"):
        other = frame(t)
        for n in (10, 30):
            own = _forward(df, n).loc[days]
            ref = _forward(other, n).reindex(days)
            out["crosses"][f"abnormal_vs_{t}_h{n}"] = _horizon(own - ref.to_numpy())
    w = window(df, s, e)
    low, high = _rise(w["Close"])
    move = w.loc[low:high]
    pct = r2((c.loc[high] / c.loc[low] - 1) * 100)
    out["largest_rise"] = {
        "low": _iso(low),
        "high": _iso(high),
        "pct": pct,
        "trading_days": len(move) - 1,
        "mean_volume_ratio": r2(move["vratio"].mean()),
    }
    for t in ("ENJSA", "XU100"):
        r = total_return(window(frame(t), _iso(low), _iso(high))["Close"])
        out["largest_rise"][f"{t}_return"] = r2(r)
        out["largest_rise"][f"abnormal_vs_{t}"] = r2(pct - r)
    return out


def main() -> int:
    answers = {f"W{n:02d}": globals()[f"w{n:02d}"]() for n in range(1, 13)}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

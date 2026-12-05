"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the seventh plan-first held-out set (``heldout7.md``,
written after K-174 – K-176).

Pandas only, on the snapshot prices; like ``heldout_reference.py`` it does not import
``bist_harness.tools`` (the engine it checks) and reuses the definitions of that script and of
``heldout6_reference.py`` (RSI 14 Wilder, Bollinger 20 / 2 sample deviation, SMA n, MACD
12 / 26 / 9 with adjust=False, volume / its 20-day mean, forward return, episodes of event days
at most 3 trading days apart, 0.15 % cost per side). A lower band "touch" is a low at or below
the lower band. Where a question names days ("günleri") the days are counted, not episodes;
where it says consecutive days count as one event, runs of adjacent trading days are one event.
A rule's signal is read at a close and filled at the next open; a trade still open at the
period's end is closed at its last close. Written and committed before the planned path ran on
the set.

    uv run python scripts/heldout7_reference.py > eval/plan_first/heldout7_reference.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

from heldout6_reference import (  # noqa: E402
    _days_stats,
    _forward,
    _horizon,
    _iso,
    _macd,
    _percent_b,
    _pivots,
    _run_rule,
    _trades_summary,
)
from heldout_reference import (  # noqa: E402
    episodes,
    frame,
    max_drawdown,
    r2,
    stats,
    total_return,
    window,
)

END = "2026-11-13"  # the data range the question writer was given


def _runs(mask: pd.Series) -> list[pd.Timestamp]:
    """First days of runs of adjacent event days ("ardışık günleri tek olay")."""
    m = mask.to_numpy()
    return [mask.index[i] for i in np.flatnonzero(m) if i == 0 or not m[i - 1]]


def _bullish_divergences(w: pd.DataFrame) -> list[pd.Timestamp]:
    """A pivot low (lowest low within 5 days on each side) at or below an earlier pivot low
    10-60 trading days before it while RSI is higher by at least 3 points (as set 6 W04)."""
    low = w["Low"]
    pivots = _pivots(low, lowest=True)
    out = []
    for n, i in enumerate(pivots):
        for j in pivots[:n]:
            if 10 <= i - j <= 60 and low.iloc[i] <= low.iloc[j]:
                if w["rsi"].iloc[i] >= w["rsi"].iloc[j] + 3:
                    out.append(w.index[i])
                    break
    return out


def x01() -> dict:  # Q1
    s, e = "2022-01-01", "2024-12-31"
    xu = r2(total_return(window(frame("XU100"), s, e)["Close"]))
    stocks = {}
    for t in ("BIMAS", "MGROS", "CCOLA", "MAVI"):
        r = r2(total_return(window(frame(t), s, e)["Close"]))
        stocks[t] = {"return": r, "relative_to_xu100": r2(r - xu)}
    ranking = sorted(stocks, key=lambda t: stocks[t]["return"], reverse=True)
    return {"stocks": stocks, "xu100_return": xu, "ranking": ranking}


def x02() -> dict:  # Q2
    df = frame("THYAO")
    w = window(df, "2021-01-01", "2026-06-30")
    event = w["Close"] > w["up"]
    h = (10, 20)
    return {
        "all": stats(df, episodes(event), h),
        "above_sma200": stats(df, episodes(event & (w["Close"] > w["sma200"])), h),
        "below_sma200": stats(df, episodes(event & (w["Close"] < w["sma200"])), h),
    }


def x03() -> dict:  # Q3
    """Buy the next open after MACD crosses above its signal with the close above SMA50; sell at
    the close 15 trading days after the entry day."""
    df = frame("FROTO")
    macd, sig = _macd(df["Close"])
    signal = (macd.shift(1) <= sig.shift(1)) & (macd > sig) & (df["Close"] > df["sma50"])

    def exit_at(w, entry):
        return min(entry + 15, len(w) - 1), False

    out = {}
    for name, (s, e) in (
        ("in_sample", ("2021-01-01", "2024-12-31")),
        ("out_of_sample", ("2025-01-01", END)),
    ):
        w = window(df, s, e)
        trades, _ = _run_rule(w, signal, exit_at)
        out[name] = {**_trades_summary(trades), "buy_and_hold": r2(total_return(w["Close"]))}
    return out


def x04() -> dict:  # Q4
    df = frame("EREGL")
    w = window(df, "2022-01-01", "2026-09-30")
    candidates = _bullish_divergences(w)
    bottom = w["Close"].idxmin()
    out = {
        "candidates": len(candidates),
        "dates": [_iso(d) for d in candidates],
        "lowest_close": {
            "date": _iso(bottom),
            "close": r2(w["Close"].loc[bottom]),
            "candidate_within_5_days": any(
                abs(w.index.get_loc(d) - w.index.get_loc(bottom)) <= 5 for d in candidates
            ),
        },
    }
    for n in (15, 30):
        out[f"h{n}"] = _horizon(_forward(df, n).loc[candidates])
    return out


def x05() -> dict:  # Q5
    """The 20-trading-day close-to-close window of 2024 with the largest gain. Volume: the mean
    volume of the window's days over the mean of the 20 trading days before it."""
    df = frame("AKBNK")
    y = window(df, "2024-01-01", "2024-12-31")
    c = y["Close"]
    gains = (c.shift(-20) / c - 1).dropna()
    start = gains.idxmax()
    i = df.index.get_loc(start)
    end = df.index[i + 20]
    pct = r2(gains.loc[start] * 100)
    move = df.iloc[i + 1 : i + 21]
    before = df.iloc[i - 20 : i]
    row = df.loc[end]
    out = {
        "start": _iso(start),
        "end": _iso(end),
        "pct": pct,
        "rsi_at_end": r2(row["rsi"]),
        "percent_b_at_end": _percent_b(row),
        "close_above_upper_band_at_end": bool(row["Close"] > row["up"]),
        "volume_ratio_to_prior_20": r2(move["Volume"].mean() / before["Volume"].mean()),
    }
    peers = []
    for t in ("GARAN", "ISCTR", "YKBNK", "XU100"):
        r = total_return(window(frame(t), _iso(start), _iso(end))["Close"])
        out[f"{t}_return"] = r2(r)
        if t != "XU100":
            peers.append(r)
    sector = float(np.mean(peers))
    out["sector_mean_return"] = r2(sector)
    out["abnormal_vs_sector"] = r2(pct - sector)
    out["abnormal_vs_XU100"] = r2(pct - out["XU100_return"])
    return out


def x06() -> dict:  # Q9
    df = frame("TOASO")
    w = window(df, "2023-01-01", "2025-12-31")
    firsts = _runs((w["rsi"] < 30) & (w["Low"] < w["lo"]))
    out = stats(df, firsts, (5, 10, 20))
    for n in (5, 10, 20):
        v = _forward(df, n).loc[firsts].dropna()
        out[f"h{n}"]["up_count"] = int((v > 0).sum())
    return out


def x07() -> dict:  # Q11
    df = frame("EKGYO")
    w = window(df, "2023-01-01", "2026-09-30")
    firsts = episodes((w["rsi"] < 30) & (w["Low"] <= w["lo"]))
    out = stats(df, firsts, (20,))
    f20 = _forward(df, 20).loc[firsts].dropna()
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


def x08() -> dict:  # Q12
    """Golden cross: SMA50 crosses above SMA200; death cross: below. Success: a rise after a
    golden cross, a fall after a death cross."""
    df = frame("PETKM")
    w = window(df, "2021-01-01", "2026-06-30")
    a, b = df["sma50"], df["sma200"]
    golden = ((a.shift(1) <= b.shift(1)) & (a > b)).loc[w.index]
    death = ((a.shift(1) >= b.shift(1)) & (a < b)).loc[w.index]
    out = {}
    for name, mask in (("golden_cross", golden), ("death_cross", death)):
        days = list(mask.index[mask])
        item = _days_stats(df, days, (20, 60))
        for n in (20, 60):
            v = _forward(df, n).loc[days].dropna()
            ok = (v > 0) if name == "golden_cross" else (v < 0)
            item[f"h{n}"]["success_rate"] = r2(ok.mean() * 100) if len(v) else None
        out[name] = item
    return out


def x09() -> dict:  # Q13
    """Annualised volatility: the standard deviation of daily close returns times sqrt(252).
    The widest gap: the day the two cumulative returns from the period's first close differ
    most (percentage points)."""
    s, e = "2023-03-01", "2026-08-31"
    xu = total_return(window(frame("XU100"), s, e)["Close"])
    out: dict = {"xu100_return": r2(xu), "stocks": {}}
    cum = {}
    for t in ("ENJSA", "AKSEN"):
        c = window(frame(t), s, e)["Close"]
        r = total_return(c)
        out["stocks"][t] = {
            "return": r2(r),
            "annualised_volatility": r2(c.pct_change().std() * np.sqrt(252) * 100),
            "max_drawdown": max_drawdown(c),
            "relative_to_xu100": r2(r - xu),
        }
        cum[t] = (c / c.iloc[0] - 1) * 100
    gap = (cum["ENJSA"] - cum["AKSEN"]).dropna()
    day = gap.abs().idxmax()
    out["widest_gap"] = {"date": _iso(day), "enjsa_minus_aksen": r2(gap.loc[day])}
    return out


def x10() -> dict:  # Q14
    df = frame("OYAKC")
    w = window(df, "2023-01-01", "2026-06-30")
    days = list(w.index[(w["vratio"] >= 3) & (w["ret"] > 0.04)])
    return _days_stats(df, days, (5, 10, 20))


def x11() -> dict:  # Q15
    """Signal: close below the lower band and RSI(14) < 35; sell at the first close from the
    entry day on with RSI > 55, at the latest the close 20 trading days after the entry."""
    df = frame("ASELS")
    signal = (df["Close"] < df["lo"]) & (df["rsi"] < 35)

    def exit_at(w, entry):
        last = min(entry + 20, len(w) - 1)
        j = next((k for k in range(entry, last + 1) if w["rsi"].iloc[k] > 55), last)
        return j, False

    out = {}
    for name, (s, e) in (
        ("in_sample", ("2020-06-01", "2023-12-31")),
        ("out_of_sample", ("2024-01-01", END)),
    ):
        w = window(df, s, e)
        trades, _ = _run_rule(w, signal, exit_at)
        out[name] = {**_trades_summary(trades), "buy_and_hold": r2(total_return(w["Close"]))}
    return out


def x12() -> dict:  # Q16
    """XU100's largest close drawdown of the period, peak close to trough close; the recovery
    is the trough close to the close 30 trading days later."""
    xu = frame("XU100")
    w = window(xu, "2024-01-01", "2026-08-31")
    dd = max_drawdown(w["Close"])
    peak, trough = pd.Timestamp(dd["peak"]), pd.Timestamp(dd["trough"])
    after = xu.index[xu.index.get_loc(trough) + 30]
    out: dict = {
        "drawdown": dd,
        "recovery_end": _iso(after),
        "returns": {},
    }
    for t in ("XU100", "ARCLK", "ECILC", "ISMEN", "MPARK", "TURSG"):
        c = frame(t)["Close"]
        out["returns"][t] = {
            "decline": r2((c.loc[trough] / c.loc[peak] - 1) * 100),
            "recovery_30d": r2((c.loc[after] / c.loc[trough] - 1) * 100),
        }
    stocks = [t for t in out["returns"] if t != "XU100"]
    out["most_defensive"] = max(stocks, key=lambda t: out["returns"][t]["decline"])
    out["strongest_recovery"] = max(stocks, key=lambda t: out["returns"][t]["recovery_30d"])
    return out


def main() -> int:
    answers = {f"X{n:02d}": globals()[f"x{n:02d}"]() for n in range(1, 13)}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

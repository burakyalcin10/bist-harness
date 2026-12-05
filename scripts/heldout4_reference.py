"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the fourth plan-first held-out set (``heldout4.md``).

Pandas only, on the snapshot prices; like ``heldout_reference.py`` it does not import
``bist_harness.tools`` (the engine it checks) and reuses that script's definitions (RSI 14
Wilder, Bollinger 20 / 2 sample deviation, SMA n, volume / its 20-day mean, forward return,
episodes of event days at most 3 trading days apart, 0.15 % cost per side). A lower band
"touch" is a low at or below the lower band. Where a question fixes a rule itself (consecutive
days as one event, a daily-move threshold) the question's rule is used. Written and committed
before the planned path ran on the set.

    uv run python scripts/heldout4_reference.py > eval/plan_first/heldout4_reference.json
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


def _runs(mask: pd.Series) -> list[pd.Timestamp]:
    """First days of runs of consecutive event days."""
    m = mask.fillna(False).astype(bool)
    return list(m.index[m & ~m.shift(fill_value=False)])


def _rise(c: pd.Series) -> tuple[pd.Timestamp, pd.Timestamp]:
    """The largest close-to-close rise from a low to a later high."""
    ratio = c / c.cummin()
    peak = ratio.idxmax()
    return c.loc[:peak].idxmin(), peak


def _percent_b(row) -> float | None:
    return r2((row["Close"] - row["lo"]) / (row["up"] - row["lo"]))


def u01() -> dict:  # Q1
    s, e = "2023-01-01", "2025-12-31"
    rows = {
        t: r2(total_return(window(frame(t), s, e)["Close"]))
        for t in ("BIMAS", "MGROS", "CCOLA", "MAVI")
    }
    xu = r2(total_return(window(frame("XU100"), s, e)["Close"]))
    return {
        "returns": rows,
        "xu100_return": xu,
        "ranking": sorted(rows, key=lambda t: -rows[t]),
        "beat_xu100": sorted(t for t in rows if rows[t] > xu),
    }


def u02() -> dict:  # Q2
    c = window(frame("THYAO"), "2022-01-02", END)["Close"]
    dd = max_drawdown(c)
    out = {"total_return": r2(total_return(c)), "max_drawdown": dd}
    if dd["recovered"]:
        idx = c.index
        peak, trough, back = (
            idx.get_loc(pd.Timestamp(dd[k])) for k in ("peak", "trough", "recovered")
        )
        out["recovery_days"] = {
            "trough_to_recovered": back - trough,
            "peak_to_recovered": back - peak,
        }
    return out


def u03() -> dict:  # Q3
    df = frame("SASA")
    out = {}
    for name, (s, e) in (("a", ("2021-01-01", "2022-12-31")), ("b", ("2023-01-01", "2025-12-31"))):
        w = window(df, s, e)
        firsts = episodes((w["rsi"] < 35) & (w["Low"] <= w["lo"]))
        out[name] = stats(df, firsts, (10, 20))
        out[name]["share_close_above_sma200"] = r2((w["Close"] > w["sma200"]).mean() * 100)
    return out


def u04() -> dict:  # Q4
    df, toaso, xu = frame("FROTO"), frame("TOASO"), frame("XU100")
    c = window(df, "2025-03-01", "2026-08-31")["Close"]
    start, end = _rise(c)
    rise = (c.loc[end] / c.loc[start] - 1) * 100
    span = df.loc[start:end]
    t_ret = total_return(toaso["Close"].loc[start:end])
    x_ret = total_return(xu["Close"].loc[start:end])
    row = df.loc[end]
    return {
        "largest_low_to_high": {
            "low": _iso(start),
            "high": _iso(end),
            "pct": r2(rise),
            "trading_days": int(len(span) - 1),
            "rsi_at_high": r2(row["rsi"]),
            "percent_b_at_high": _percent_b(row),
            "volume_ratio_at_high": r2(row["vratio"]),
            "mean_volume_ratio": r2(span["vratio"].mean()),
        },
        "toaso_return": r2(t_ret),
        "xu100_return": r2(x_ret),
        "abnormal_vs_toaso": r2(rise - t_ret),
        "abnormal_vs_xu100": r2(rise - x_ret),
    }


def u05() -> dict:  # Q5
    """The three narrowest squeezes: the narrowest width day, then the narrowest at least 20
    trading days from every earlier pick; breakout = the first close outside the bands within
    40 trading days; fake = the close returns past the middle band within 5 days."""
    df = frame("TCELL")
    df["width"] = (df["up"] - df["lo"]) / df["mid"]
    f15, f30 = _forward(df, 15), _forward(df, 30)
    w = window(df, "2024-01-01", "2026-08-31")
    width = w["width"].copy()
    picks = []
    while len(picks) < 3 and width.notna().any():
        day = width.idxmin()
        picks.append(day)
        pos = w.index.get_loc(day)
        width.iloc[max(0, pos - 20) : pos + 21] = np.nan
    out = []
    for day in sorted(picks):
        item = {"date": _iso(day), "width_pct": r2(df.loc[day, "width"] * 100)}
        pos = df.index.get_loc(day)
        for k in range(pos + 1, min(pos + 41, len(df))):
            row = df.iloc[k]
            side = (
                "UP" if row["Close"] > row["up"] else "DOWN" if row["Close"] < row["lo"] else None
            )
            if side is None:
                continue
            after = df.iloc[k + 1 : k + 6]["Close"]
            fake = bool((after < row["mid"]).any() if side == "UP" else (after > row["mid"]).any())
            item["breakout"] = {
                "date": _iso(df.index[k]),
                "direction": side,
                "volume_ratio": r2(row["vratio"]),
                "fake": fake,
                "f15": r2(f15.iloc[k]),
                "f30": r2(f30.iloc[k]),
            }
            break
        out.append(item)
    return {"squeezes": out}


def u06() -> dict:  # Q9
    df = frame("EKGYO")
    w = window(df, "2026-07-01", END)
    c = w["Close"]
    last = w.index[-1]
    low, high = c.idxmin(), c.idxmax()
    row = df.loc[last]
    return {
        "low": {"date": _iso(low), "close": r2(c.loc[low])},
        "high": {"date": _iso(high), "close": r2(c.loc[high])},
        "last": {"date": _iso(last), "close": r2(c.loc[last])},
        "rise_from_low_pct": r2((c.loc[last] / c.loc[low] - 1) * 100),
        "fall_from_high_pct": r2((c.loc[last] / c.loc[high] - 1) * 100),
        "rsi_max": r2(w["rsi"].max()),
        "rsi_min": r2(w["rsi"].min()),
        "days_rsi_above_75": int((w["rsi"] > 75).sum()),
        "days_rsi_below_30": int((w["rsi"] < 30).sum()),
        "rsi_last": r2(row["rsi"]),
        "percent_b_last": _percent_b(row),
    }


def u07() -> dict:  # Q11
    s, e = "2024-01-01", "2025-12-31"
    rows = {}
    for t in ("AKBNK", "GARAN", "ISCTR", "YKBNK", "HALKB", "VAKBN", "XU100"):
        df = frame(t)
        c = window(df, s, e)["Close"]
        r = df["ret"].loc[c.index[1] : c.index[-1]]
        rows[t] = {
            "return": r2(total_return(c)),
            "volatility_annual": r2(r.std() * np.sqrt(252) * 100),
            "max_drawdown": max_drawdown(c)["pct"],
        }
    peers = np.mean([rows[t]["return"] for t in ("GARAN", "ISCTR", "YKBNK", "HALKB", "VAKBN")])
    banks = np.mean([rows[t]["return"] for t in rows if t != "XU100"])
    return {
        "rows": rows,
        "peer_mean_return": r2(peers),
        "bank_mean_return_with_akbnk": r2(banks),
        "akbnk_excess_vs_peers": r2(rows["AKBNK"]["return"] - peers),
        "akbnk_excess_vs_xu100": r2(rows["AKBNK"]["return"] - rows["XU100"]["return"]),
    }


def u08() -> dict:  # Q12
    df = frame("TTKOM")
    df["ema50"] = df["Close"].ewm(span=50, adjust=False).mean()
    w = window(df, "2023-03-01", "2026-09-30")
    firsts = _runs((w["Close"] < w["ema50"]) & (w["rsi"] < 35))
    return _days_stats(df, firsts, (5, 10, 20))


def u09() -> dict:  # Q13
    """Signal at a close; buy the next open; sell at the first close (from the entry day on)
    with RSI > 55, at the latest the close 15 trading days after the entry."""
    df = frame("OYAKC")
    signal = (df["rsi"] < 28) & (df["vratio"] >= 1.5)
    out = {}
    for name, (s, e) in (
        ("in_sample", ("2022-01-01", "2024-12-31")),
        ("out_of_sample", ("2025-01-01", "2026-10-30")),
    ):
        w = window(df, s, e)
        idx, trades, i = list(w.index), [], 0
        while i < len(idx) - 1:
            if signal.loc[idx[i]]:
                entry = i + 1
                last = entry + 15
                if last >= len(idx):
                    break
                j = next((k for k in range(entry, last + 1) if w["rsi"].iloc[k] > 55), last)
                gross = w["Close"].iloc[j] / w["Open"].iloc[entry]
                trades.append(gross * (1 - COST) ** 2 - 1)
                i = j + 1
            else:
                i += 1
        out[name] = {
            "trades": len(trades),
            "win_rate": r2(np.mean([x > 0 for x in trades]) * 100) if trades else None,
            "average_trade": r2(np.mean(trades) * 100) if trades else None,
            "total_net": r2((np.prod([1 + x for x in trades]) - 1) * 100) if trades else 0.0,
            "buy_and_hold": r2(total_return(w["Close"])),
        }
    return out


def u10() -> dict:  # Q14
    s, e = "2024-03-01", "2026-08-31"
    xu = total_return(window(frame("XU100"), s, e)["Close"])
    out, closes = {"xu100_return": r2(xu)}, {}
    for t in ("ENJSA", "AKSEN"):
        c = window(frame(t), s, e)["Close"]
        closes[t] = c
        ret = total_return(c)
        out[t] = {
            "return": r2(ret),
            "max_drawdown": max_drawdown(c),
            "peak_close_date": _iso(c.idxmax()),
            "relative_to_xu100": r2(ret - xu),
        }
    both = pd.DataFrame(closes).dropna()
    daily = both.pct_change().dropna()
    out["daily_return_correlation"] = r2(daily["ENJSA"].corr(daily["AKSEN"]))
    r60 = (both / both.shift(60) - 1) * 100
    gap = (r60["ENJSA"] - r60["AKSEN"]).abs()
    end = gap.idxmax()
    start = both.index[both.index.get_loc(end) - 60]
    out["widest_60_day_gap"] = {
        "start": _iso(start),
        "end": _iso(end),
        "enjsa": r2(r60.loc[end, "ENJSA"]),
        "aksen": r2(r60.loc[end, "AKSEN"]),
        "gap": r2(gap.loc[end]),
    }
    return out


def u11() -> dict:  # Q15
    df = frame("ASELS")
    w = window(df, "2020-01-02", "2026-07-31")
    above = (w["sma50"] > w["sma200"]).where(w["sma200"].notna())
    prev = above.shift()
    golden = list(w.index[(above == 1) & (prev == 0)])
    death = list(w.index[(above == 0) & (prev == 1)])
    f20, f60 = _forward(df, 20), _forward(df, 60)
    return {
        kind: [{"date": _iso(d), "f20": r2(f20.loc[d]), "f60": r2(f60.loc[d])} for d in days]
        for kind, days in (("golden", golden), ("death", death))
    }


def u12() -> dict:  # Q16
    df = frame("ISMEN")
    w = window(df, "2023-01-01", "2026-09-30")
    loud = w["vratio"] >= 2.5
    move = w["ret"] * 100
    return {
        "up_days": _days_stats(df, list(w.index[loud & (move > 5)]), (5, 20)),
        "down_days": _days_stats(df, list(w.index[loud & (move < -5)]), (5, 20)),
    }


def main() -> int:
    answers = {f"U{n:02d}": globals()[f"u{n:02d}"]() for n in range(1, 13)}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

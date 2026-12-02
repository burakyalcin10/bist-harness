"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the third plan-first held-out set (``heldout3.md``).

Pandas only, on the snapshot prices; like ``heldout_reference.py`` it does not import
``bist_harness.tools`` (the engine it checks) and reuses that script's definitions (RSI 14
Wilder, Bollinger 20 / 2 sample deviation, SMA n, volume / its 20-day mean, forward return,
episodes of event days at most 3 trading days apart, 0.15 % cost per side). A lower band
"touch" is a low at or below the lower band; an event's regime is read on the first day of
its episode. Written and committed before the planned path ran on the set.

    uv run python scripts/heldout3_reference.py > eval/plan_first/heldout3_reference.json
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


def _macd(c: pd.Series) -> tuple[pd.Series, pd.Series]:
    line = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    return line, line.ewm(span=9, adjust=False).mean()


def _split(df: pd.DataFrame, firsts, holds: pd.Series, horizons) -> dict:
    yes = [d for d in firsts if bool(holds.loc[d])]
    no = [d for d in firsts if not bool(holds.loc[d])]
    return {"holds": stats(df, yes, horizons), "not": stats(df, no, horizons)}


def _rise(c: pd.Series) -> tuple[pd.Timestamp, pd.Timestamp]:
    """The largest close-to-close rise from a low to a later high."""
    ratio = c / c.cummin()
    peak = ratio.idxmax()
    return c.loc[:peak].idxmin(), peak


def t01() -> dict:
    df = frame("THYAO")
    w = window(df, "2022-01-01", "2026-06-30")
    firsts = episodes(w["Low"] <= w["lo"])
    return _split(df, firsts, df["Close"] > df["sma50"], (5, 15))


def t02() -> dict:
    df, toaso, xu = frame("FROTO"), frame("TOASO"), frame("XU100")
    c = window(df, "2024-01-01", "2026-09-30")["Close"]
    out = {}
    low = c.idxmin()
    high = c.loc[low:].idxmax()
    out["rise_from_period_low"] = {
        "low": _iso(low),
        "high": _iso(high),
        "pct": r2((c.loc[high] / c.loc[low] - 1) * 100),
        "trading_days": int(len(c.loc[low:high]) - 1),
    }
    start, end = _rise(c)
    rise = (c.loc[end] / c.loc[start] - 1) * 100
    span = df.loc[start:end]
    t_ret = total_return(toaso["Close"].loc[start:end])
    x_ret = total_return(xu["Close"].loc[start:end])
    row = df.loc[end]
    out["largest_low_to_high"] = {
        "low": _iso(start),
        "high": _iso(end),
        "pct": r2(rise),
        "trading_days": int(len(span) - 1),
        "rsi_at_high": r2(row["rsi"]),
        "percent_b_at_high": r2((row["Close"] - row["lo"]) / (row["up"] - row["lo"])),
        "mean_volume_ratio": r2(span["vratio"].mean()),
        "toaso_return": r2(t_ret),
        "xu100_return": r2(x_ret),
        "abnormal_vs_toaso": r2(rise - t_ret),
        "abnormal_vs_xu100": r2(rise - x_ret),
    }
    return out


def t03() -> dict:
    df = frame("TCELL")
    df["width"] = (df["up"] - df["lo"]) / df["mid"]
    f10, f20 = _forward(df, 10), _forward(df, 20)
    w = window(df, "2024-03-01", "2025-08-31")
    narrow = w["width"].idxmin()
    out = {"narrowest": {"date": _iso(narrow), "width_pct": r2(w["width"].min() * 100)}}
    pos = df.index.get_loc(narrow)
    for k in range(pos + 1, min(pos + 41, len(df))):
        row = df.iloc[k]
        side = "UP" if row["Close"] > row["up"] else "DOWN" if row["Close"] < row["lo"] else None
        if side is None:
            continue
        after = df.iloc[k + 1 : k + 6]["Close"]
        fake = bool((after < row["mid"]).any() if side == "UP" else (after > row["mid"]).any())
        out["first_breakout"] = {
            "date": _iso(df.index[k]),
            "direction": side,
            "volume_ratio": r2(row["vratio"]),
            "fake": fake,
            "f10": r2(f10.iloc[k]),
            "f20": r2(f20.iloc[k]),
        }
        break
    return out


def t04() -> dict:
    s, e = "2023-01-01", "2025-12-31"
    rows = {}
    for t in ("AKBNK", "GARAN", "ISCTR", "YKBNK", "XU100"):
        df = frame(t)
        c = window(df, s, e)["Close"]
        r = df["ret"].loc[c.index[1] : c.index[-1]]
        rows[t] = {
            "return": r2(total_return(c)),
            "volatility_annual": r2(r.std() * np.sqrt(252) * 100),
            "max_drawdown": max_drawdown(c)["pct"],
        }
    order = sorted(rows, key=lambda t: -rows[t]["return"])
    peers = np.mean([rows[t]["return"] for t in ("GARAN", "ISCTR", "YKBNK")])
    return {
        "rows": rows,
        "ranking": order,
        "akbnk_excess_vs_xu100": r2(rows["AKBNK"]["return"] - rows["XU100"]["return"]),
        "peer_mean_return": r2(peers),
        "akbnk_excess_vs_peers": r2(rows["AKBNK"]["return"] - peers),
    }


def t05() -> dict:
    """Bullish RSI divergence: a pivot low (lowest low within 5 days on each side) whose low is
    at or below an earlier pivot low 10-60 trading days before it while RSI is higher by at
    least 3 points."""
    df = frame("EREGL")
    f15, f30 = _forward(df, 15), _forward(df, 30)
    w = window(df, "2022-01-01", "2026-09-30")
    low = w["Low"]
    pivots = [i for i in range(5, len(w) - 5) if low.iloc[i] == low.iloc[i - 5 : i + 6].min()]
    candidates = []
    for n, i in enumerate(pivots):
        for j in pivots[:n]:
            if 10 <= i - j <= 60 and low.iloc[i] <= low.iloc[j]:
                if w["rsi"].iloc[i] >= w["rsi"].iloc[j] + 3:
                    candidates.append(w.index[i])
                    break
    v15 = f15.loc[candidates].dropna()
    v30 = f30.loc[candidates].dropna()
    deepest = w["Close"].idxmin()
    return {
        "candidates": len(candidates),
        "dates": [_iso(d) for d in candidates],
        "deepest_close": _iso(deepest),
        "deepest_is_candidate_within_5_days": any(
            abs(w.index.get_loc(d) - w.index.get_loc(deepest)) <= 5 for d in candidates
        ),
        "f15": {"mean": r2(v15.mean()), "up_rate": r2((v15 > 0).mean() * 100)},
        "f30": {"mean": r2(v30.mean()), "up_rate": r2((v30 > 0).mean() * 100)},
    }


def t06() -> dict:  # Q9
    df = frame("SASA")
    w = window(df, "2023-01-01", "2026-09-30")
    firsts = episodes((w["rsi"] < 35) & (w["Low"] <= w["lo"]))
    f20 = df.loc[firsts, "f20"].dropna()
    out = {"events": len(firsts)}
    for name, day in (("best", f20.idxmax()), ("worst", f20.idxmin())):
        row = df.loc[day]
        out[name] = {
            "date": _iso(day),
            "f20": r2(row["f20"]),
            "close_above_sma50": bool(row["Close"] > row["sma50"]),
            "close_above_sma200": bool(row["Close"] > row["sma200"]),
            "volume_ratio": r2(row["vratio"]),
        }
    return out


def t07() -> dict:  # Q11
    df = frame("TTKOM")
    w = window(df, "2022-03-01", "2025-12-31")
    return stats(df, episodes((w["rsi"] <= 30) & (w["Low"] <= w["lo"])), (10, 20))


def t08() -> dict:  # Q12
    df = frame("ASELS")
    f25 = _forward(df, 25)
    w = window(df, "2024-01-01", "2026-09-30")
    hot = w["rsi"] > 75
    firsts = episodes(hot)
    above = w["Close"] > w["up"]
    out = stats(df, firsts, (10,))
    out["days_rsi_above_75"] = int(hot.sum())
    out["days_close_above_upper_while_rsi_above_75"] = int((hot & above).sum())
    v25 = f25.loc[firsts].dropna()
    out["h25"] = {
        "count": int(len(v25)),
        "mean": r2(v25.mean()),
        "median": r2(v25.median()),
        "up_rate": r2((v25 > 0).mean() * 100),
    }
    return out


def t09() -> dict:  # Q13
    df = frame("KCHOL")
    line, sig = _macd(df["Close"])
    up = (line > sig) & (line.shift() <= sig.shift())
    down = (line < sig) & (line.shift() >= sig.shift())
    enter = up & (df["rsi"] < 60)
    out = {}
    for name, (s, e) in (
        ("in_sample", ("2020-01-02", "2023-12-31")),
        ("out_of_sample", ("2024-01-01", END)),
    ):
        w = window(df, s, e)
        idx, trades, holds, i = list(w.index), [], [], 0
        while i < len(idx) - 1:
            if enter.loc[idx[i]]:
                entry = i + 1
                j = entry
                while j < len(idx) - 1 and not down.loc[idx[j]]:
                    j += 1
                exit_ = min(j + 1, len(idx) - 1)
                gross = w["Open"].iloc[exit_] / w["Open"].iloc[entry]
                trades.append(gross * (1 - COST) ** 2 - 1)
                holds.append(exit_ - entry)
                i = exit_ + 1
            else:
                i += 1
        equity = pd.Series(np.cumprod([1 + x for x in trades])) if trades else pd.Series([1.0])
        out[name] = {
            "trades": len(trades),
            "win_rate": r2(np.mean([x > 0 for x in trades]) * 100) if trades else None,
            "average_hold_days": r2(np.mean(holds)) if holds else None,
            "total_net": r2((equity.iloc[-1] - 1) * 100),
            "trade_equity_max_drawdown": r2(
                (equity / equity.cummax().clip(lower=1) - 1).min() * 100
            ),
            "buy_and_hold": r2(total_return(w["Close"])),
        }
    return out


def t10() -> dict:  # Q14
    df, aksen, xu = frame("ENJSA"), frame("AKSEN"), frame("XU100")
    c = window(df, "2023-07-01", "2026-06-30")["Close"]
    dd = max_drawdown(c)
    peak, trough = pd.Timestamp(dd["peak"]), pd.Timestamp(dd["trough"])
    span = df.loc[peak:trough]
    fall = dd["pct"]
    a_ret = total_return(aksen["Close"].loc[peak:trough])
    x_ret = total_return(xu["Close"].loc[peak:trough])
    return {
        "max_drawdown": dd,
        "trading_days": int(len(span) - 1),
        "min_rsi": r2(span["rsi"].min()),
        "days_close_below_lower": int((span["Close"] < span["lo"]).sum()),
        "mean_volume_ratio": r2(span["vratio"].mean()),
        "aksen_return": r2(a_ret),
        "xu100_return": r2(x_ret),
        "abnormal_vs_aksen": r2(fall - a_ret),
        "abnormal_vs_xu100": r2(fall - x_ret),
    }


def t11() -> dict:  # Q15
    df, xu = frame("EKGYO"), frame("XU100")
    w = window(df, "2021-01-01", "2026-09-30")
    firsts = episodes((w["Close"] > w["up"]) & (w["vratio"] >= 2))
    bull = (xu["Close"] > xu["sma100"]).reindex(df.index)
    return _split(df, firsts, bull.fillna(False), (5, 20))


def t12() -> dict:  # Q16
    df = frame("PETKM")
    w = window(df, "2025-01-01", END)
    c = w["Close"]
    high = c.idxmax()
    span = w.loc[high:]
    last = w.index[-1]
    row = df.loc[last]
    return {
        "high": {"date": _iso(high), "close": r2(c.loc[high])},
        "last": {"date": _iso(last), "close": r2(c.loc[last])},
        "fall_pct": r2((c.loc[last] / c.loc[high] - 1) * 100),
        "min_rsi": r2(span["rsi"].min()),
        "days_rsi_below_30": int((span["rsi"] < 30).sum()),
        "days_close_below_lower": int((span["Close"] < span["lo"]).sum()),
        "rsi_last": r2(row["rsi"]),
        "percent_b_last": r2((row["Close"] - row["lo"]) / (row["up"] - row["lo"])),
    }


def main() -> int:
    answers = {f"T{n:02d}": globals()[f"t{n:02d}"]() for n in range(1, 13)}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

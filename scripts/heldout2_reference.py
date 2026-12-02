"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the second plan-first held-out set (``heldout2.md``).

Pandas only, on the snapshot prices; like ``heldout_reference.py`` it does not import
``bist_harness.tools`` (the engine it checks) and reuses that script's definitions (RSI 14
Wilder, Bollinger 20 / 2 sample deviation, SMA n, volume / its 20-day mean, forward return,
episodes of event days at most 3 trading days apart, 0.15 % cost per side). Written and
committed before the planned path ran on the set.

    uv run python scripts/heldout2_reference.py > eval/plan_first/heldout2_reference.json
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


def _iso(ts) -> str:
    return pd.Timestamp(ts).date().isoformat()


def _macd(c: pd.Series) -> tuple[pd.Series, pd.Series]:
    line = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    return line, line.ewm(span=9, adjust=False).mean()


def n01() -> dict:
    s, e = "2023-03-01", "2025-06-30"
    bench = total_return(window(frame("XU100"), s, e)["Close"])
    rows = {}
    for t in ("BIMAS", "MPARK", "TURSG", "ISMEN"):
        df = frame(t)
        c = window(df, s, e)["Close"]
        r = df["ret"].loc[c.index[1] : c.index[-1]]
        rows[t] = {
            "return": r2(total_return(c)),
            "volatility_annual": r2(r.std() * np.sqrt(252) * 100),
            "excess_vs_xu100": r2(total_return(c) - bench),
        }
    order = sorted(rows, key=lambda t: -rows[t]["return"])
    return {"stocks": rows, "ranking": order, "xu100_return": r2(bench)}


def n02() -> dict:
    c = window(frame("SASA"), "2022-01-01", "2026-11-13")["Close"]
    return {"total_return": r2(total_return(c)), "max_drawdown": max_drawdown(c)}


def n03() -> dict:
    df = frame("THYAO")
    out = {}
    for name, (s, e) in (("a", ("2022-01-01", "2023-12-31")), ("b", ("2024-01-01", "2026-09-30"))):
        w = window(df, s, e)
        firsts = episodes(w["Close"] > w["up"])
        st = stats(df, firsts, (5, 15))
        known = w["sma200"].notna()
        st["share_close_above_sma200"] = r2((w["Close"][known] > w["sma200"][known]).mean() * 100)
        out[name] = st
    return out


def n04() -> dict:
    df, toaso, xu = frame("FROTO"), frame("TOASO"), frame("XU100")
    c = df["Close"]
    year = c.loc["2025-01-01":"2025-12-31"]
    best, best_r = None, -np.inf
    for i in range(20, len(year)):
        r = year.iloc[i] / year.iloc[i - 20] - 1
        if r > best_r:
            best, best_r = i, r
    start, end = year.index[best - 20], year.index[best]
    span = df.loc[start:end]
    before = df["Volume"].loc[:start].iloc[-21:-1]
    froto = best_r * 100
    t_ret = total_return(toaso["Close"].loc[start:end])
    x_ret = total_return(xu["Close"].loc[start:end])
    return {
        "start": _iso(start),
        "end": _iso(end),
        "rise": r2(froto),
        "max_rsi": r2(span["rsi"].max()),
        "percent_b_end": r2(
            (df.loc[end, "Close"] - df.loc[end, "lo"]) / (df.loc[end, "up"] - df.loc[end, "lo"])
        ),
        "volume_ratio_window_vs_prior_20": r2(span["Volume"].iloc[1:].mean() / before.mean()),
        "toaso_return": r2(t_ret),
        "xu100_return": r2(x_ret),
        "abnormal_vs_toaso": r2(froto - t_ret),
        "abnormal_vs_xu100": r2(froto - x_ret),
    }


def n05() -> dict:
    df = frame("EREGL")
    df["width"] = (df["up"] - df["lo"]) / df["mid"]
    w = window(df, "2025-07-01", "2026-09-30")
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
            "f15": r2(row["f15"]),
        }
        break
    return out


def n06() -> dict:
    df = frame("PETKM")
    w = window(df, "2022-03-01", "2026-09-30")
    return stats(df, episodes((w["rsi"] <= 25) & (w["Close"] < w["lo"])), (5, 10, 20))


def n07() -> dict:
    df = frame("TCELL")
    w = window(df, "2023-01-01", "2026-09-30")
    firsts = episodes((w["rsi"] < 30) & (w["Close"] <= w["lo"]))
    f20 = df.loc[firsts, "f20"].dropna()
    out = {"events": len(firsts)}
    for name, day in (("best", f20.idxmax()), ("worst", f20.idxmin())):
        row = df.loc[day]
        out[name] = {
            "date": _iso(day),
            "f20": r2(row["f20"]),
            "close_above_sma50": bool(row["Close"] > row["sma50"]),
            "close_above_sma200": bool(row["Close"] > row["sma200"]),
            "sma50_above_sma200": bool(row["sma50"] > row["sma200"]),
            "volume_ratio": r2(row["vratio"]),
        }
    return out


def n08() -> dict:
    df = frame("ASELS")
    line, sig = _macd(df["Close"])
    up = (line > sig) & (line.shift() <= sig.shift())
    down = (line < sig) & (line.shift() >= sig.shift())
    enter = up & (df["Close"] > df["sma200"])
    out = {}
    for name, (s, e) in (
        ("in_sample", ("2021-03-01", "2024-06-30")),
        ("out_of_sample", ("2024-07-01", "2026-09-30")),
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
        out[name] = {
            "trades": len(trades),
            "average_hold_days": r2(np.mean(holds)) if holds else None,
            "win_rate": r2(np.mean([x > 0 for x in trades]) * 100) if trades else None,
            "total_net": r2((np.prod([1 + x for x in trades]) - 1) * 100) if trades else 0.0,
            "buy_and_hold": r2(total_return(w["Close"])),
        }
    return out


def n09() -> dict:
    s, e = "2024-01-01", "2026-06-30"
    frames = {t: frame(t) for t in ("AKBNK", "GARAN", "ISCTR", "YKBNK", "XU100")}
    rows = {}
    for t, df in frames.items():
        c = window(df, s, e)["Close"]
        rows[t] = {"return": r2(total_return(c)), "max_drawdown": max_drawdown(c)["pct"]}
    ak = frames["AKBNK"]["Close"]
    monthly = ak.resample("ME").last().pct_change().loc[s:e] * 100
    worst = monthly.idxmin()
    month = worst.to_period("M")
    in_month = {}
    for t, df in frames.items():
        m = df["Close"].resample("ME").last().pct_change() * 100
        in_month[t] = r2(m.loc[worst])
    peers = np.mean([rows[t]["return"] for t in ("GARAN", "ISCTR", "YKBNK")])
    return {
        "returns": rows,
        "akbnk_worst_month": {"month": str(month), "return": r2(monthly.min())},
        "returns_in_that_month": in_month,
        "akbnk_excess_vs_peer_mean": r2(rows["AKBNK"]["return"] - peers),
        "akbnk_excess_vs_xu100": r2(rows["AKBNK"]["return"] - rows["XU100"]["return"]),
    }


def n10() -> dict:
    df = frame("EKGYO")
    df["f60"] = (df["Close"].shift(-60) / df["Close"] - 1) * 100
    w = window(df, "2021-01-01", "2026-07-31")
    a, b = w["sma50"], w["sma200"]
    golden = (a > b) & (a.shift() <= b.shift())
    death = (a < b) & (a.shift() >= b.shift())
    out = {}
    for name, mask, success in (("golden", golden, 1), ("death", death, -1)):
        days = list(w.index[mask])
        row = {"count": len(days), "dates": [_iso(d) for d in days]}
        for n in (20, 60):
            v = df.loc[days, f"f{n}"].dropna()
            row[f"h{n}"] = {
                "count": int(len(v)),
                "mean": r2(v.mean()) if len(v) else None,
                "median": r2(v.median()) if len(v) else None,
                "success_rate": r2(((v * success) > 0).mean() * 100) if len(v) else None,
            }
        out[name] = row
    return out


def n11() -> dict:
    df = frame("OYAKC")
    w = window(df, "2022-06-01", "2026-09-30")
    big = w["vratio"] >= 3
    out = {}
    groups = (("positive", big & (w["ret"] > 0.05)), ("negative", big & (w["ret"] < -0.05)))
    for name, mask in groups:
        days = list(w.index[mask])
        row = {"days": len(days), "dates": [_iso(d) for d in days]}
        for n in (5, 10, 20):
            v = df.loc[days, f"f{n}"].dropna()
            row[f"h{n}"] = {
                "count": int(len(v)),
                "mean": r2(v.mean()) if len(v) else None,
                "median": r2(v.median()) if len(v) else None,
            }
        out[name] = row
    return out


def n12() -> dict:
    xu = frame("XU100")
    frames = {t: frame(t) for t in ("ENJSA", "AKSEN")}
    out = {}
    for name, (s, e) in (("a", ("2023-01-01", "2024-06-30")), ("b", ("2024-07-01", "2026-09-30"))):
        bench = total_return(window(xu, s, e)["Close"])
        row = {}
        for t, df in frames.items():
            c = window(df, s, e)["Close"]
            row[t] = {
                "return": r2(total_return(c)),
                "max_drawdown": max_drawdown(c)["pct"],
                "excess_vs_xu100": r2(total_return(c) - bench),
            }
        a = window(frames["ENJSA"], s, e)["ret"]
        b = window(frames["AKSEN"], s, e)["ret"]
        row["daily_return_correlation"] = r2(a.corr(b))
        row["return_gap_enjsa_minus_aksen"] = r2(row["ENJSA"]["return"] - row["AKSEN"]["return"])
        out[name] = row
    return out


def main() -> int:
    answers = {f"N{n:02d}": globals()[f"n{n:02d}"]() for n in range(1, 13)}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

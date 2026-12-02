"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the plan-first held-out set (design 2026-12-02 §9).

Pandas only, on the snapshot prices; it does not import ``bist_harness.tools`` (the engine it
checks). Indicator definitions are the harness's: RSI(14) Wilder; Bollinger 20 / 2 with the
sample standard deviation (ddof=1); SMA n; volume / its 20-day mean; forward return N =
close N trading days later / close - 1; an event's statistics use the first day of an
episode (event days at most 3 trading days apart are one episode); success = forward > 0;
costs 0.15 % per side. Written and committed before the planned path ran on the set; the
system's held-out answers are measured against it, never tuned on.

    uv run python scripts/heldout_reference.py > eval/plan_first/heldout_reference.json
"""

from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

from bist_harness.data.snapshot import load_history

COST = 0.0015
GAP = 3


def frame(symbol: str) -> pd.DataFrame:
    df = load_history(symbol).copy()
    df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    c = df["Close"]
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    df["rsi"] = 100 - 100 / (1 + up / dn)
    mid = c.rolling(20).mean()
    sd = c.rolling(20).std()
    df["mid"], df["lo"], df["up"] = mid, mid - 2 * sd, mid + 2 * sd
    for n in (50, 100, 200):
        df[f"sma{n}"] = c.rolling(n).mean()
    df["vratio"] = df["Volume"] / df["Volume"].rolling(20).mean()
    for n in (5, 10, 15, 20):
        df[f"f{n}"] = (c.shift(-n) / c - 1) * 100
    df["ret"] = c.pct_change()
    return df


def window(df: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    return df.loc[pd.Timestamp(start) : pd.Timestamp(end)]


def r2(x) -> float | None:
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 2)


def episodes(mask: pd.Series) -> list[pd.Timestamp]:
    """First days of episodes (event days at most ``GAP`` trading days apart)."""
    days = list(np.flatnonzero(mask.to_numpy()))
    firsts, last = [], None
    for i in days:
        if last is None or i - last > GAP:
            firsts.append(mask.index[i])
        last = i
    return firsts


def stats(df: pd.DataFrame, firsts, horizons) -> dict:
    out = {"events": len(firsts), "dates": [d.date().isoformat() for d in firsts]}
    for n in horizons:
        v = df.loc[firsts, f"f{n}"].dropna()
        out[f"h{n}"] = {
            "count": int(len(v)),
            "mean": r2(v.mean()) if len(v) else None,
            "median": r2(v.median()) if len(v) else None,
            "up_rate": r2((v > 0).mean() * 100) if len(v) else None,
        }
    return out


def total_return(c: pd.Series) -> float:
    return (c.iloc[-1] / c.iloc[0] - 1) * 100


def max_drawdown(c: pd.Series) -> dict:
    dd = c / c.cummax() - 1
    trough = dd.idxmin()
    peak = c.loc[:trough].idxmax()
    after = c.loc[trough:]
    back = after[after >= c.loc[peak]]
    return {
        "pct": r2(dd.min() * 100),
        "peak": peak.date().isoformat(),
        "trough": trough.date().isoformat(),
        "recovered": back.index[0].date().isoformat() if len(back) else None,
    }


def rule_trades(df, start, end, signal, hold):
    """Signal day close; buy next open; sell close ``hold`` trading days after entry."""
    w = window(df, start, end)
    idx = list(w.index)
    trades, i = [], 0
    while i < len(idx):
        if signal.loc[idx[i]] and i + 1 + hold < len(idx):
            entry, exit_ = idx[i + 1], idx[i + 1 + hold]
            gross = w.loc[exit_, "Close"] / w.loc[entry, "Open"]
            trades.append(gross * (1 - COST) ** 2 - 1)
            i = i + 1 + hold + 1
        else:
            i += 1
    return trades


def rule_summary(df, start, end, signal, hold) -> dict:
    t = rule_trades(df, start, end, signal, hold)
    w = window(df, start, end)
    return {
        "trades": len(t),
        "win_rate": r2(np.mean([x > 0 for x in t]) * 100) if t else None,
        "total_net": r2((np.prod([1 + x for x in t]) - 1) * 100) if t else 0.0,
        "buy_and_hold": r2(total_return(w["Close"])),
    }


def h01() -> dict:
    df = frame("THYAO")
    w = window(df, "2022-01-01", "2026-09-30")
    event = w["Close"] < w["lo"]
    bull = event & (w["Close"] > w["sma200"])
    bear = event & (w["Close"] <= w["sma200"])
    return {
        "bull_regime": stats(df, episodes(bull), (5, 15)),
        "bear_regime": stats(df, episodes(bear), (5, 15)),
    }


def h02() -> dict:
    df = frame("EREGL")
    w = window(df, "2023-01-01", "2026-06-30")
    low = w["Close"].idxmin()
    return {"deepest_close": {"date": low.date().isoformat(), "close": r2(w["Close"].min())}}


def h03() -> dict:
    df = frame("AKBNK")
    signal = (df["Close"] < df["lo"]) & (df["rsi"] < 28)
    return {
        "in_sample": rule_summary(df, "2021-01-01", "2024-12-31", signal, 10),
        "out_of_sample": rule_summary(df, "2025-01-01", "2026-11-13", signal, 10),
    }


def h04() -> dict:
    df = frame("SASA")
    w = window(df, "2023-01-01", "2026-08-31")
    mask = (w["rsi"] < 30) & (w["Close"] <= w["lo"])
    firsts = episodes(mask)
    return {
        "episodes": [
            {"date": d.date().isoformat(), "rsi": r2(df.loc[d, "rsi"]), "f20": r2(df.loc[d, "f20"])}
            for d in firsts
        ]
    }


def h05() -> dict:
    c = window(frame("KCHOL"), "2022-01-01", "2025-12-31")["Close"]
    full = frame("KCHOL")["Close"]
    dd = max_drawdown(c)
    after = full.loc[pd.Timestamp(dd["trough"]) :]
    back = after[after >= c.loc[pd.Timestamp(dd["peak"])]]
    dd["recovered_any_time"] = back.index[0].date().isoformat() if len(back) else None
    return {"total_return": r2(total_return(c)), "max_drawdown": dd}


def h06() -> dict:
    df, xu = frame("ECILC"), frame("XU100")
    w = window(df, "2020-01-02", "2026-08-31")
    event = (w["rsi"] > 70) & (w["Close"] > w["up"])
    above = (xu["Close"] > xu["sma100"]).reindex(w.index).fillna(False)
    out = {}
    for name, mask in (("xu100_above_sma100", event & above), ("below", event & ~above)):
        s = stats(df, episodes(mask), (5, 20))
        for n in (5, 20):
            s[f"h{n}"]["down_rate"] = (
                None if s[f"h{n}"]["up_rate"] is None else r2(100 - s[f"h{n}"]["up_rate"])
            )
        out[name] = s
    return out


def h07() -> dict:
    df = frame("TRALT")
    hi20 = df["Close"].shift(1).rolling(20).max()
    lo10 = df["Close"].shift(1).rolling(10).min()
    enter = (df["Close"] > hi20) & (df["vratio"] >= 1.5)
    leave = df["Close"] < lo10
    out = {}
    for name, (start, end) in (
        ("in_sample", ("2021-01-01", "2024-06-30")),
        ("out_of_sample", ("2024-07-01", "2026-11-13")),
    ):
        w = window(df, start, end)
        idx, trades, i = list(w.index), [], 0
        while i < len(idx) - 1:
            if enter.loc[idx[i]]:
                entry_i = i + 1
                j = entry_i
                while j < len(idx) - 1 and not leave.loc[idx[j]]:
                    j += 1
                exit_i = min(j + 1, len(idx) - 1)
                gross = w["Open"].iloc[exit_i] / w["Open"].iloc[entry_i]
                trades.append(gross * (1 - COST) ** 2 - 1)
                i = exit_i + 1
            else:
                i += 1
        out[name] = {
            "trades": len(trades),
            "win_rate": r2(np.mean([x > 0 for x in trades]) * 100) if trades else None,
            "total_net": r2((np.prod([1 + x for x in trades]) - 1) * 100) if trades else 0.0,
            "buy_and_hold": r2(total_return(w["Close"])),
        }
    return out


def h08() -> dict:
    out = {}
    xu = frame("XU100")
    frames = {t: frame(t) for t in ("THYAO", "PGSUS")}
    for year in ("2024", "2025"):
        s, e = f"{year}-01-01", f"{year}-12-31"
        bench = total_return(window(xu, s, e)["Close"])
        row = {}
        for t, df in frames.items():
            c = window(df, s, e)["Close"]
            row[t] = {
                "return": r2(total_return(c)),
                "max_drawdown": max_drawdown(c)["pct"],
                "excess_vs_xu100": r2(total_return(c) - bench),
            }
        a = window(frames["THYAO"], s, e)["ret"]
        b = window(frames["PGSUS"], s, e)["ret"]
        row["daily_return_correlation"] = r2(a.corr(b))
        gaps = {}
        for q in range(1, 5):
            qs = pd.Timestamp(f"{year}-{3 * q - 2:02d}-01")
            qe = qs + pd.offsets.QuarterEnd(0)
            ra = total_return(window(frames["THYAO"], qs, qe)["Close"])
            rb = total_return(window(frames["PGSUS"], qs, qe)["Close"])
            gaps[f"Q{q}"] = r2(ra - rb)
        row["quarter_gap_thyao_minus_pgsus"] = gaps
        out[year] = row
    return out


def h09() -> dict:
    out = {}
    for t in ("THYAO", "PGSUS"):
        c = window(frame(t), "2020-01-01", "2026-10-31")["Close"]
        monthly = c.resample("ME").last().pct_change().dropna() * 100
        by = monthly.groupby(monthly.index.month)
        out[t] = {
            int(m): {
                "mean": r2(v.mean()),
                "median": r2(v.median()),
                "positive_rate": r2((v > 0).mean() * 100),
            }
            for m, v in by
        }
    return out


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    high, low, close = df["High"], df["Low"], df["Close"]
    up, down = high.diff(), -low.diff()
    plus = np.where((up > down) & (up > 0), up, 0.0)
    minus = np.where((down > up) & (down > 0), down, 0.0)
    tr = pd.concat(
        [high - low, (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1
    ).max(axis=1)
    atr = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(plus, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    mdi = 100 * pd.Series(minus, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def h10() -> dict:
    df = frame("MPARK")
    df["adx"] = adx(df)
    w = window(df, "2022-04-01", "2026-08-31")
    event = w["rsi"] < 35
    firsts = episodes(event)
    weak = [d for d in firsts if df.loc[d, "adx"] < 20]
    strong = [d for d in firsts if df.loc[d, "adx"] >= 25]
    return {"adx_below_20": stats(df, weak, (10, 20)), "adx_25_up": stats(df, strong, (10, 20))}


def h11() -> dict:
    out = {}
    for t in ("KCHOL", "XU100"):
        w = window(frame(t), "2021-01-01", "2025-12-31")
        r = w["ret"].dropna()
        total = (np.prod(1 + r) - 1) * 100
        best, worst = r.nlargest(10).index, r.nsmallest(10).index
        var = np.percentile(r, 5) * 100
        out[t] = {
            "total_return": r2(total),
            "without_best_10": r2((np.prod(1 + r.drop(best)) - 1) * 100),
            "without_worst_10": r2((np.prod(1 + r.drop(worst)) - 1) * 100),
            "var_5pct": r2(var),
            "cvar_5pct": r2(r[r * 100 <= var].mean() * 100),
        }
    return out


def main() -> int:
    answers = {}
    for name in ("h01", "h02", "h03", "h04", "h05", "h06", "h07", "h08", "h09", "h10", "h11"):
        answers[name.upper()] = globals()[name]()
    answers["H12"] = {"note": "cross-sectional momentum portfolios: not computed by this script"}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

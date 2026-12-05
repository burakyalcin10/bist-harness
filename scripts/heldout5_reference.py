"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the fifth plan-first held-out set (``heldout5.md``).

Pandas only, on the snapshot prices; like ``heldout_reference.py`` it does not import
``bist_harness.tools`` (the engine it checks) and reuses that script's definitions (RSI 14
Wilder, Bollinger 20 / 2 sample deviation, SMA n, volume / its 20-day mean, forward return,
episodes of event days at most 3 trading days apart, 0.15 % cost per side). A lower band
"touch" is a low at or below the lower band. Where a question names days ("günleri") the days
are counted, not episodes. MACD is 12 / 26 / 9 on closes (exponential, adjust=False); RSI(7)
is Wilder over 7 days. Written and committed before the planned path ran on the set.

    uv run python scripts/heldout5_reference.py > eval/plan_first/heldout5_reference.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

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


def _rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + up / dn)


def v01() -> dict:  # Q1
    s, e = "2023-03-01", "2025-10-31"
    rows = {
        t: r2(total_return(window(frame(t), s, e)["Close"]))
        for t in ("BIMAS", "MGROS", "CCOLA", "MAVI")
    }
    xu = r2(total_return(window(frame("XU100"), s, e)["Close"]))
    return {
        "returns": rows,
        "xu100_return": xu,
        "ranking": sorted(rows, key=lambda t: -rows[t]),
        "relative_to_xu100": {t: r2(rows[t] - xu) for t in rows},
    }


def v02() -> dict:  # Q2
    c = window(frame("SASA"), "2022-01-01", "2025-06-30")["Close"]
    return {"total_return": r2(total_return(c)), "max_drawdown": max_drawdown(c)}


def v03() -> dict:  # Q3
    df = frame("FROTO")
    w = window(df, "2021-01-01", "2026-08-31")
    event = w["Close"] > w["up"]
    above = w["Close"] > w["sma200"]
    below = w["Close"] < w["sma200"]
    return {
        "above_sma200": stats(df, episodes(event & above), (5, 15)),
        "below_sma200": stats(df, episodes(event & below), (5, 15)),
    }


def v04() -> dict:  # Q4
    """The best 20-trading-day close-to-close window; volume = mean volume of the window's 20
    days over the mean volume of the 20 days before it."""
    df, tcell, xu = frame("TTKOM"), frame("TCELL"), frame("XU100")
    w = window(df, "2024-04-01", "2026-09-30")
    c = w["Close"]
    change = c / c.shift(20) - 1
    end = change.idxmax()
    pos = df.index.get_loc(end)
    start = df.index[pos - 20]
    pct = (df.loc[end, "Close"] / df.loc[start, "Close"] - 1) * 100
    vol = df["Volume"]
    inside = vol.iloc[pos - 19 : pos + 1].mean()
    before = vol.iloc[pos - 39 : pos - 19].mean()

    def ret(other: pd.DataFrame) -> float:
        return (other.loc[end, "Close"] / other.loc[start, "Close"] - 1) * 100

    t_ret, x_ret = ret(tcell), ret(xu)
    row = df.loc[end]
    return {
        "best_window": {
            "start": _iso(start),
            "end": _iso(end),
            "pct": r2(pct),
            "rsi_at_end": r2(row["rsi"]),
            "percent_b_at_end": _percent_b(row),
            "volume_vs_prior_20": r2(inside / before),
        },
        "tcell_return": r2(t_ret),
        "xu100_return": r2(x_ret),
        "abnormal_vs_tcell": r2(pct - t_ret),
        "abnormal_vs_xu100": r2(pct - x_ret),
    }


def v05() -> dict:  # Q5
    """Squeeze days: band width in the period's narrowest 5 % (quantile 0.05); days at most 5
    trading days apart form one squeeze. Breakout: the first close outside the bands within 40
    trading days after the squeeze's last day; fake: within the next 5 days the close returns
    past the middle band; f15 from the breakout close."""
    df = frame("ARCLK")
    df["width"] = (df["up"] - df["lo"]) / df["mid"]
    f15 = _forward(df, 15)
    w = window(df, "2024-06-01", "2026-09-30")
    limit = w["width"].quantile(0.05)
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
        narrowest = w["width"].iloc[group[0] : group[-1] + 1].idxmin()
        item = {
            "start": _iso(first),
            "end": _iso(last),
            "narrowest_width_pct": r2(df.loc[narrowest, "width"] * 100),
        }
        pos = df.index.get_loc(last)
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
                "fake": fake,
                "f15": r2(f15.iloc[k]),
            }
            break
        out.append(item)
    return {"threshold_width_pct": r2(limit * 100), "squeezes": out}


def v06() -> dict:  # Q9
    df = frame("ASELS")
    year = window(df, "2026-01-01", END)
    low = year["Close"].idxmin()
    span = window(df, _iso(low), END)
    last = span.index[-1]
    row = df.loc[last]
    return {
        "rise": {
            "low_date": _iso(low),
            "low_close": r2(df.loc[low, "Close"]),
            "end_date": _iso(last),
            "end_close": r2(row["Close"]),
            "pct": r2((row["Close"] / df.loc[low, "Close"] - 1) * 100),
            "trading_days": int(len(span) - 1),
        },
        "rsi": {
            "max": r2(span["rsi"].max()),
            "max_date": _iso(span["rsi"].idxmax()),
            "days_above_75": int((span["rsi"] > 75).sum()),
        },
        "at_end": {
            "rsi": r2(row["rsi"]),
            "percent_b": _percent_b(row),
            "upper": r2(row["up"]),
            "middle": r2(row["mid"]),
            "lower": r2(row["lo"]),
        },
    }


def v07() -> dict:  # Q11
    df = frame("MPARK")
    df["rsi7"] = _rsi(df["Close"], 7)
    w = window(df, "2023-03-01", "2026-09-30")
    hot = w["rsi7"] > 85
    days = list(w.index[hot])
    firsts = episodes(hot)
    out = stats(df, firsts, (10, 20))
    out["days"] = [_iso(d) for d in days]
    out["days_closing_above_upper"] = int((w.loc[days, "Close"] > w.loc[days, "up"]).sum())
    return {"rsi7_above_85": out}


def v08() -> dict:  # Q12
    df = frame("EREGL")
    w = window(df, "2022-04-01", "2026-09-30")
    firsts = episodes((w["rsi"] < 30) & (w["Low"] <= w["lo"]))
    f20 = df.loc[firsts, "f20"].dropna()

    def describe(day) -> dict:
        row = df.loc[day]
        return {
            "date": _iso(day),
            "f20": r2(row["f20"]),
            "rsi": r2(row["rsi"]),
            "percent_b": _percent_b(row),
            "volume_ratio": r2(row["vratio"]),
            "close_vs_sma200_pct": r2((row["Close"] / row["sma200"] - 1) * 100),
        }

    return {
        "events": {"count": len(firsts), "dates": [_iso(d) for d in firsts]},
        "best": describe(f20.idxmax()),
        "worst": describe(f20.idxmin()),
    }


def v09() -> dict:  # Q13
    s, e = "2024-01-01", END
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
    peers = np.mean([rows[t]["return"] for t in ("GARAN", "ISCTR", "YKBNK")])
    return {
        "rows": rows,
        "peer_mean_return": r2(peers),
        "akbnk_excess_vs_peers": r2(rows["AKBNK"]["return"] - peers),
        "akbnk_excess_vs_xu100": r2(rows["AKBNK"]["return"] - rows["XU100"]["return"]),
    }


def v10() -> dict:  # Q14
    df = frame("OYAKC")
    w = window(df, "2022-09-01", "2026-08-31")
    loud = w["vratio"] >= 3
    return {
        "positive_close": _days_stats(df, list(w.index[loud & (w["ret"] > 0)]), (5, 10, 20)),
        "negative_close": _days_stats(df, list(w.index[loud & (w["ret"] < 0)]), (5, 10, 20)),
    }


def v11() -> dict:  # Q15
    s, e = "2023-01-01", END
    xu = r2(total_return(window(frame("XU100"), s, e)["Close"]))
    out: dict = {"xu100_return": xu}
    for t in ("ENJSA", "AKSEN"):
        df = frame(t)
        c = window(df, s, e)["Close"]
        row = df.loc[c.index[-1]]
        ret = r2(total_return(c))
        out[t] = {
            "return": ret,
            "max_drawdown": max_drawdown(c)["pct"],
            "peak_date": _iso(c.idxmax()),
            "peak_close": r2(c.max()),
            "relative_to_xu100": r2(ret - xu),
            "rsi_last": r2(row["rsi"]),
            "percent_b_last": _percent_b(row),
            "close_vs_sma200_pct": r2((row["Close"] / row["sma200"] - 1) * 100),
        }
    return out


def v12() -> dict:  # Q16
    df = frame("KCHOL")
    c = df["Close"]
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    signal = macd.ewm(span=9, adjust=False).mean()
    cross = (macd.shift(1) <= signal.shift(1)) & (macd > signal)
    w = window(df, "2021-05-01", "2026-09-30")
    days = cross.loc[w.index]
    below = list(w.index[days & (macd.loc[w.index] < 0)])
    above = list(w.index[days & (macd.loc[w.index] >= 0)])
    return {
        "below_zero": _days_stats(df, below, (10, 20)),
        "above_zero": _days_stats(df, above, (10, 20)),
    }


def main() -> int:
    answers = {f"V{n:02d}": globals()[f"v{n:02d}"]() for n in range(1, 13)}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

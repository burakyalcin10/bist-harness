"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Independent reference answers for the eighth plan-first held-out set (``heldout8.md``,
written 6 Dec 2026 before the planned-path prompt work).

Pandas only, on the snapshot prices; like ``heldout_reference.py`` it does not import
``bist_harness.tools`` (the engine it checks) and reuses the definitions of that script and of
``heldout6_reference.py`` / ``heldout7_reference.py`` (RSI n Wilder, Bollinger 20 / 2 sample
deviation, SMA n, EMA n with adjust=False, MACD 12 / 26 / 9, volume / its 20-day mean, forward
close-to-close return, 0.15 % cost per side). A lower band "touch" is a low at or below the
lower band; a band "break" is a close above the band after a close at or below it. Where a
question names days ("günleri") the days are counted; where it says repeats within k trading
days are one event, an event day within k trading days of the previous event day joins it
(the first day is the event). A rule's signal is read at a close and filled at the next open;
a trade still open at the period's end is closed at its last close. Written and committed
before the planned path ran on the set.

    uv run python scripts/heldout8_reference.py > eval/plan_first/heldout8_reference.json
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
    _equity_drawdown,
    _forward,
    _horizon,
    _iso,
    _percent_b,
    _pivots,
    _run_rule,
    _trades_summary,
)
from heldout7_reference import _runs  # noqa: E402
from heldout_reference import (  # noqa: E402
    frame,
    max_drawdown,
    r2,
    total_return,
    window,
)

END = "2026-11-13"  # the data range the question writer was given


def _rsi(c: pd.Series, n: int) -> pd.Series:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + up / dn)


def _ema(c: pd.Series, n: int) -> pd.Series:
    return c.ewm(span=n, adjust=False).mean()


def _grouped(mask: pd.Series, gap: int) -> list[pd.Timestamp]:
    """First days of events: an event day within ``gap`` trading days of the previous event
    day belongs to the same event."""
    firsts, last = [], None
    for i in np.flatnonzero(mask.to_numpy()):
        if last is None or i - last > gap:
            firsts.append(mask.index[i])
        last = i
    return firsts


def _crosses_above(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a.shift(1) <= b.shift(1)) & (a > b)


def _crosses_below(a: pd.Series, b: pd.Series) -> pd.Series:
    return (a.shift(1) >= b.shift(1)) & (a < b)


def _abnormal(df: pd.DataFrame, bench: pd.DataFrame, days, n: int) -> float | None:
    """Mean of (stock forward return - benchmark forward return) over the event days."""
    v = (_forward(df, n) - _forward(bench, n).reindex(df.index)).loc[days].dropna()
    return r2(v.mean()) if len(v) else None


def y01() -> dict:  # Q4
    """Positive divergence: a pivot low (lowest low within 5 days on each side) at or below an
    earlier pivot low 10-60 trading days before it with RSI higher by at least 3 points."""
    df = frame("SASA")
    w = window(df, "2023-01-01", END)
    low = w["Low"]
    pivots = _pivots(low, lowest=True)
    candidates = []
    for n, i in enumerate(pivots):
        for j in pivots[:n]:
            if 10 <= i - j <= 60 and low.iloc[i] <= low.iloc[j]:
                if w["rsi"].iloc[i] >= w["rsi"].iloc[j] + 3:
                    candidates.append(w.index[i])
                    break
    dd = max_drawdown(w["Close"])
    trough = pd.Timestamp(dd["trough"])
    out = {
        "candidates": len(candidates),
        "dates": [_iso(d) for d in candidates],
        "max_drawdown": dd,
        "trough_is_candidate_within_5_days": any(
            abs(w.index.get_loc(d) - w.index.get_loc(trough)) <= 5 for d in candidates
        ),
    }
    for n in (10, 20):
        out[f"h{n}"] = _horizon(_forward(df, n).loc[candidates])
    return out


def y02() -> dict:  # Q1
    df = frame("THYAO")
    w = window(df, "2022-01-01", END)
    event = _crosses_above(df["Close"], df["up"]).loc[w.index] & (w["vratio"] >= 1.5)
    h = (5, 10, 20)
    return {
        "all": _days_stats(df, list(w.index[event]), h),
        "above_sma200": _days_stats(df, list(w.index[event & (w["Close"] > w["sma200"])]), h),
        "below_sma200": _days_stats(df, list(w.index[event & (w["Close"] < w["sma200"])]), h),
    }


def y03() -> dict:  # Q12
    df = frame("PETKM")
    xu = frame("XU100")
    out = {}
    for name, (s, e) in (("a", ("2021-01-01", "2022-12-31")), ("b", ("2023-01-01", "2025-12-31"))):
        w = window(df, s, e)
        firsts = _grouped((w["rsi"] <= 28) & (w["Low"] <= w["lo"]), 5)
        item = _days_stats(df, firsts, (10, 20))
        for n in (10, 20):
            item[f"h{n}"]["relative_to_xu100"] = _abnormal(df, xu, firsts, n)
        out[name] = item
    return out


def y04() -> dict:  # Q5
    """Buy the next open after EMA20 crosses above EMA50 with RSI(14) < 65; sell at the first
    close from the entry day on with EMA20 below EMA50, at the latest the close 20 trading days
    after the entry. Max drawdown: of the compounded trade returns, and of buy-and-hold."""
    df = frame("FROTO")
    e20, e50 = _ema(df["Close"], 20), _ema(df["Close"], 50)
    signal = _crosses_above(e20, e50) & (df["rsi"] < 65)
    below = e20 < e50

    def exit_at(w, entry):
        last = min(entry + 20, len(w) - 1)
        j = next((k for k in range(entry, last + 1) if below.loc[w.index[k]]), last)
        return j, False

    out = {}
    for name, (s, e) in (
        ("in_sample", ("2020-01-02", "2023-12-31")),
        ("out_of_sample", ("2024-01-01", END)),
    ):
        w = window(df, s, e)
        trades, _ = _run_rule(w, signal, exit_at)
        out[name] = {
            **_trades_summary(trades),
            "trade_equity_max_drawdown": _equity_drawdown(trades),
            "buy_and_hold": r2(total_return(w["Close"])),
            "buy_and_hold_max_drawdown": max_drawdown(w["Close"])["pct"],
        }
    return out


def y05() -> dict:  # Q16
    """Breakout: the close above the highest close of the previous 50 trading days with volume
    at least twice its 20-day mean; event days within 10 trading days join the first."""
    xu = frame("XU100")
    stocks = {}
    for t in ("CCOLA", "MPARK", "TURSG", "OYAKC"):
        df = frame(t)
        prior_high = df["Close"].shift(1).rolling(50).max()
        w = window(df, "2023-06-01", END)
        mask = ((df["Close"] > prior_high) & (df["vratio"] >= 2)).loc[w.index]
        firsts = _grouped(mask, 10)
        item = _days_stats(df, firsts, (10, 20))
        for n in (10, 20):
            item[f"h{n}"]["abnormal_vs_xu100"] = _abnormal(df, xu, firsts, n)
        stocks[t] = item
    ranking = sorted(
        stocks,
        key=lambda t: -np.inf if stocks[t]["h20"]["mean"] is None else stocks[t]["h20"]["mean"],
        reverse=True,
    )
    return {"stocks": stocks, "ranking_by_h20_mean": ranking}


def y06() -> dict:  # Q14
    """Golden cross: SMA50 crosses above SMA200; death cross: below. Success: a rise after a
    golden cross, a fall after a death cross."""
    xu = frame("XU100")
    out = {}
    for t in ("ENJSA", "AKSEN"):
        df = frame(t)
        w = window(df, "2021-01-01", END)
        item = {}
        for name, mask in (
            ("golden_cross", _crosses_above(df["sma50"], df["sma200"]).loc[w.index]),
            ("death_cross", _crosses_below(df["sma50"], df["sma200"]).loc[w.index]),
        ):
            days = list(mask.index[mask])
            stats = _days_stats(df, days, (20, 60))
            for n in (20, 60):
                v = _forward(df, n).loc[days].dropna()
                ok = (v > 0) if name == "golden_cross" else (v < 0)
                stats[f"h{n}"]["success_rate"] = r2(ok.mean() * 100) if len(v) else None
                stats[f"h{n}"]["abnormal_vs_xu100"] = _abnormal(df, xu, days, n)
            item[name] = stats
        out[t] = item
    return out


def y07() -> dict:  # Q3
    """Squeeze days: band width in the period's narrowest 10 % (quantile 0.10); days at most 5
    trading days apart form one squeeze. Breakout: the first close outside the bands within 40
    trading days after the squeeze's last day; false: a close back inside the bands within the
    next 5 trading days; f15 / f30 from the breakout close."""
    df = frame("EREGL")
    df["width"] = (df["up"] - df["lo"]) / df["mid"]
    f15, f30 = _forward(df, 15), _forward(df, 30)
    w = window(df, "2023-03-01", "2025-06-30")
    limit = w["width"].quantile(0.10)
    groups: list[list[int]] = []
    for i in np.flatnonzero((w["width"] <= limit).to_numpy()):
        if groups and i - groups[-1][-1] <= 5:
            groups[-1].append(i)
        else:
            groups.append([i])
    squeezes = []
    for group in groups:
        item = {"start": _iso(w.index[group[0]]), "end": _iso(w.index[group[-1]])}
        pos = df.index.get_loc(w.index[group[-1]])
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
                "false_breakout": bool(inside.any()),
                "f15": r2(f15.iloc[k]),
                "f30": r2(f30.iloc[k]),
            }
            break
        squeezes.append(item)
    by_direction = {}
    for side in ("UP", "DOWN"):
        b = [s["breakout"] for s in squeezes if s.get("breakout", {}).get("direction") == side]
        by_direction[side] = {
            "breakouts": len(b),
            "false_breakouts": sum(x["false_breakout"] for x in b),
            "f15_mean": r2(np.mean([x["f15"] for x in b if x["f15"] is not None])) if b else None,
            "f30_mean": r2(np.mean([x["f30"] for x in b if x["f30"] is not None])) if b else None,
        }
    return {
        "threshold_width_pct": r2(limit * 100),
        "squeezes": squeezes,
        "by_direction": by_direction,
    }


def y08() -> dict:  # Q2
    """Jump days: the close-to-close return above 5 % with volume at least twice its 20-day
    mean. The best event: the one with the largest return over the next 20 trading days; its
    window runs from the event close to the close 20 trading days later."""
    df = frame("BIMAS")
    w = window(df, "2024-01-01", "2025-12-31")
    days = list(w.index[(w["ret"] > 0.05) & (w["vratio"] >= 2)])
    out = _days_stats(df, days, (10, 20))
    f20 = _forward(df, 20).loc[days].dropna()
    if len(f20):
        best = f20.idxmax()
        end = df.index[df.index.get_loc(best) + 20]
        row = df.loc[end]
        pct = f20.loc[best]
        rets = {
            t: total_return(window(frame(t), _iso(best), _iso(end))["Close"])
            for t in ("MGROS", "XU100")
        }
        out["best"] = {
            "event": _iso(best),
            "end": _iso(end),
            "rise_pct": r2(pct),
            "rsi_at_end": r2(row["rsi"]),
            "percent_b_at_end": _percent_b(row),
            "close_above_upper_band_at_end": bool(row["Close"] > row["up"]),
            "MGROS_return": r2(rets["MGROS"]),
            "XU100_return": r2(rets["XU100"]),
            "abnormal_vs_MGROS": r2(pct - rets["MGROS"]),
            "abnormal_vs_XU100": r2(pct - rets["XU100"]),
        }
    return out


def y09() -> dict:  # Q9
    """Events: the close at least 25 % below the period's running close high with RSI(14) < 30;
    event days within 10 trading days join the first. A clear rebound: f60 above 10 %."""
    df = frame("ARCLK")
    w = window(df, "2021-06-01", "2026-09-30")
    c = w["Close"]
    firsts = _grouped((c <= 0.75 * c.cummax()) & (w["rsi"] < 30), 10)
    out = {
        "total_return": r2(total_return(c)),
        "peak_close_date": _iso(c.idxmax()),
        "max_drawdown": max_drawdown(c),
        **_days_stats(df, firsts, (20, 60)),
    }
    f60 = _forward(df, 60).loc[firsts].dropna()
    out["rebound_over_10pct_in_60d"] = int((f60 > 10).sum())
    return out


def y10() -> dict:  # Q13
    """Buy the next open after RSI(7) < 20 with the close at least 6 % below SMA20; sell at the
    first close from the entry day on with RSI(7) > 60, at the latest the close 15 trading days
    after the entry."""
    df = frame("MAVI")
    rsi7 = _rsi(df["Close"], 7)
    signal = (rsi7 < 20) & (df["Close"] <= 0.94 * df["mid"])

    def exit_at(w, entry):
        last = min(entry + 15, len(w) - 1)
        j = next((k for k in range(entry, last + 1) if rsi7.loc[w.index[k]] > 60), last)
        return j, False

    out = {}
    for name, (s, e) in (
        ("in_sample", ("2020-01-02", "2023-06-30")),
        ("out_of_sample", ("2023-07-01", END)),
    ):
        w = window(df, s, e)
        trades, _ = _run_rule(w, signal, exit_at)
        out[name] = {
            **_trades_summary(trades),
            "mean_trade": r2(np.mean(trades) * 100) if trades else None,
            "buy_and_hold": r2(total_return(w["Close"])),
        }
    return out


def y11() -> dict:  # Q11
    """Events: runs of adjacent days with RSI(14) >= 75 (the first day is the event). Outside
    the upper band: a close above it on any day of the run; volume ratio of the first day."""
    df = frame("EKGYO")
    w = window(df, "2022-03-01", "2025-06-30")
    hot = w["rsi"] >= 75
    firsts = _runs(hot)
    events = []
    m = hot.to_numpy()
    for d in firsts:
        i = w.index.get_loc(d)
        j = i
        while j + 1 < len(w) and m[j + 1]:
            j += 1
        run = w.iloc[i : j + 1]
        events.append(
            {
                "start": _iso(d),
                "end": _iso(w.index[j]),
                "close_above_upper_band": bool((run["Close"] > run["up"]).any()),
                "volume_ratio": r2(w.loc[d, "vratio"]),
                "f5": r2(_forward(df, 5).loc[d]),
                "f10": r2(_forward(df, 10).loc[d]),
                "f20": r2(_forward(df, 20).loc[d]),
            }
        )
    out = {"events": len(firsts), "list": events}
    for n in (5, 10, 20):
        out[f"h{n}"] = _horizon(_forward(df, n).loc[firsts])
    return out


def y12() -> dict:  # Q15
    """Selling-pressure days: the close-to-close return at or below -5 % with volume at least
    2.5 times its 20-day mean."""
    df = frame("GUBRF")
    w = window(df, "2023-01-01", "2026-10-30")
    days = list(w.index[(w["ret"] <= -0.05) & (w["vratio"] >= 2.5)])
    out = _days_stats(df, days, (5, 10, 20))
    if days:
        top = w.loc[days, "vratio"].idxmax()
        i = df.index.get_loc(top)
        after = df.iloc[i + 1 : i + 21]
        out["highest_volume_event"] = {
            "date": _iso(top),
            "volume_ratio": r2(df.loc[top, "vratio"]),
            "f20": r2(_forward(df, 20).loc[top]),
            "rsi_at_event": r2(df.loc[top, "rsi"]),
            "rsi_after_min": r2(after["rsi"].min()),
            "rsi_after_max": r2(after["rsi"].max()),
            "rsi_after_20d": r2(df["rsi"].iloc[i + 20]) if i + 20 < len(df) else None,
        }
    last = df.loc[:"2026-10-30"].iloc[-1]
    out["as_of_2026_10_30"] = {
        "close": r2(last["Close"]),
        "rsi": r2(last["rsi"]),
        "percent_b": _percent_b(last),
    }
    return out


def main() -> int:
    answers = {f"Y{n:02d}": globals()[f"y{n:02d}"]() for n in range(1, 13)}
    json.dump(answers, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

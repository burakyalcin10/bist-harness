"""Top-decile signals and their finance evaluation with the engine's timing and cost."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import pandas as pd

from bist_harness.backtest.engine import COST, portfolio_returns, run_trades, summarize_backtest
from bist_harness.backtest.periods import market_regime
from bist_harness.backtest.runner import _buy_and_hold_returns
from bist_harness.ml.dataset import TOP_SHARE


def top_share_signals(
    valid: pd.DataFrame, proba: np.ndarray, *, share: float = TOP_SHARE
) -> dict[str, pd.Series]:
    """For every day, the ``ceil(share * n)`` stocks with the highest probability among
    that day's ``n`` rows. Each pick uses only that day's rows; the share applies to
    every call (every fold) separately. Ties go to the earlier ticker.

    Returns one boolean series per ticker, indexed by its days in ``valid``.
    """
    if len(proba) != len(valid):
        raise ValueError("one probability per row is needed")
    frame = pd.DataFrame(
        {
            "ticker": valid["ticker"].to_numpy(),
            "date": pd.to_datetime(valid["date"]).to_numpy(),
            "proba": np.asarray(proba, dtype=float),
        }
    ).sort_values(["date", "proba", "ticker"], ascending=[True, False, True], kind="stable")
    size = frame.groupby("date")["ticker"].transform("size")
    wanted = np.ceil(np.round(share * size.to_numpy(dtype=float), 9)).astype(int)
    frame["pick"] = frame.groupby("date").cumcount().to_numpy() < wanted
    return {
        ticker: pd.Series(
            part["pick"].to_numpy(), index=pd.DatetimeIndex(part["date"]), name=ticker
        ).sort_index()
        for ticker, part in frame.groupby("ticker")
    }


def signal_backtest(
    signals: Mapping[str, pd.Series],
    histories: Mapping[str, pd.DataFrame],
    benchmark: pd.Series,
    *,
    start: str,
    end: str,
    window_end: str | None = None,
) -> dict:
    """The engine's backtest of the signal days (signal at close t, entry open t+1, exit
    close t+10, ``COST`` per side, one trade per stock at a time).

    Benchmarks are an equal-weight basket of all ``histories`` bought once
    (``buy_and_hold``) and ``xu100``. A trade is followed to its exit even when that lies
    after ``end``; the portfolio window then ends on the last exit (``window``).
    ``window_end`` fixes the window's last day instead (it must not precede the last
    exit), so runs that share it share their benchmarks.
    """
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    runs = []
    for ticker, flag in sorted(signals.items()):
        history = histories[ticker]
        days = flag.reindex(history.index, fill_value=False).astype(bool)
        mask = (history.index >= first) & (history.index <= last)
        runs.append(run_trades(history, days & mask, ticker=ticker, cost=COST))
    trades = [trade for run in runs for trade in run.trades]
    if trades:
        last = max(last, max(pd.Timestamp(t.exit_date) for t in trades))
    if window_end is not None:
        if pd.Timestamp(window_end) < last:
            raise ValueError(f"window_end {window_end} precedes the last exit {last.date()}")
        last = pd.Timestamp(window_end)
    calendar = benchmark.loc[first:last].index
    for history in histories.values():
        calendar = calendar.union(history.loc[first:last].index)
    closes = {t: h["Close"] for t, h in histories.items()}
    opens = {t: h["Open"] for t, h in histories.items()}
    daily = portfolio_returns(trades, closes, opens, calendar, cost=COST)
    benchmarks = {
        "buy_and_hold": _buy_and_hold_returns(closes, calendar),
        "xu100": benchmark.pct_change().reindex(calendar).fillna(0.0),
    }
    summary = summarize_backtest(runs, daily, benchmarks, regimes=market_regime(benchmark))
    summary["window"] = (
        (str(calendar[0].date()), str(calendar[-1].date())) if len(calendar) else None
    )
    summary["cost_per_side_pct"] = round(COST * 100, 2)
    return summary

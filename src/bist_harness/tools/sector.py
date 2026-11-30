"""Sector relative strength (project brief, sections 6 and 13; Scenario 1).

A stock's lag score is its return over the horizon minus the median return of its peer
group. The group holds the universe stocks of the sector plus reference stocks from
outside the universe. Leaders and laggards rank every member that has data; a member's
``role`` ("universe" or "reference") says whether it is a study stock or only a peer.

Nothing after ``as_of`` is used: every series is cut at ``as_of`` first, and the return
runs from the close ``horizon_days`` trading days earlier to the last close on or
before ``as_of``.

``rank_sectors_vs_index`` (30 Nov design, Part B) ranks every peer group at once: the
equal-weight mean return of its members against XU100 over the same window, by the same
member rules.
"""

from __future__ import annotations

from collections.abc import Iterable

import pandas as pd

from bist_harness.data.peers import MIN_PEERS, PeerGroup
from bist_harness.quality.checks import JUMP_LIMIT

MAX_ROWS = 12
STALE_AFTER_CALENDAR_DAYS = 7
STALE_AFTER_BARS = 5  # the same tolerance counted in trading days


def _window(series: pd.Series | None, as_of: pd.Timestamp, horizon_days: int) -> pd.Series | None:
    """The last ``horizon_days + 1`` closes on or before ``as_of`` (or None if too few)."""
    if series is None:
        return None
    cut = series.loc[:as_of].dropna()
    return cut.iloc[-(horizon_days + 1) :] if len(cut) > horizon_days else None


def _return(window: pd.Series) -> float:
    return float(window.iloc[-1] / window.iloc[0] - 1)


def lag_score_series(
    closes: dict[str, pd.Series],
    group: PeerGroup,
    ticker: str,
    *,
    horizon_days: int,
    benchmark: pd.Series | None = None,
) -> pd.DataFrame:
    """Daily lag score of one stock: the ranking of every day at once.

    Columns: ``lag_score`` and ``sector_median`` (fractions) and ``sector_strong``.
    Same rules as ``rank_sector_relative_strength``: a member counts on a day only with
    a full window, no corporate-action jump inside it and a bar no more than a few days
    old; with fewer than ``MIN_PEERS`` such members the lag score is undefined and the
    sector is not called strong. Each value uses closes up to its own day only.
    """
    index = closes[ticker].index

    def window_return(series: pd.Series) -> pd.Series:
        own = series.dropna()
        value = own / own.shift(horizon_days) - 1
        jump = own.pct_change().abs().rolling(horizon_days).max() > JUMP_LIMIT
        return value.where(~jump).reindex(index, method="ffill", limit=STALE_AFTER_BARS)

    returns = pd.DataFrame(
        {m: window_return(closes[m]) for m in group.members if m in closes}, index=index
    )
    enough = returns.notna().sum(axis=1) >= MIN_PEERS
    median = returns.median(axis=1).where(enough)
    strong = pd.Series(False, index=index)
    if benchmark is not None:
        strong = (median > window_return(benchmark)).fillna(False)
    return pd.DataFrame(
        {
            "lag_score": returns[ticker] - median,
            "sector_median": median,
            "sector_strong": strong.astype(bool),
        }
    )


def rank_sector_relative_strength(
    closes: dict[str, pd.Series],
    group: PeerGroup,
    *,
    horizon_days: int,
    as_of: str,
    benchmark: pd.Series | None = None,
) -> dict:
    """Rank the members of ``group`` by return over ``horizon_days`` up to ``as_of``."""
    day = pd.Timestamp(as_of)
    warnings: list[str] = []
    windows: dict[str, pd.Series] = {}
    for ticker in group.members:
        window = _window(closes.get(ticker), day, horizon_days)
        if window is None:
            warnings.append(f"NO_DATA: {ticker} has no {horizon_days}-day history on {as_of}.")
        else:
            windows[ticker] = window

    effective = max((w.index[-1] for w in windows.values()), default=None)
    returns: dict[str, float] = {}
    for ticker, window in windows.items():
        if (effective - window.index[-1]).days > STALE_AFTER_CALENDAR_DAYS:
            last = window.index[-1].date()
            warnings.append(f"STALE_DATA: {ticker} was left out; its last bar is {last}.")
        elif (window.pct_change().abs() > JUMP_LIMIT).any():
            warnings.append(
                f"PRICE_JUMP: {ticker} was left out; a daily move above {JUMP_LIMIT:.0%} in "
                "the window points to an unadjusted corporate action."
            )
        else:
            returns[ticker] = _return(window)

    if effective is not None and (day - effective).days > STALE_AFTER_CALENDAR_DAYS:
        warnings.append(
            f"DATA_ENDS_BEFORE_AS_OF: the latest bar is {effective.date()}; "
            f"the ranking describes that day, not {as_of}."
        )
    median = float(pd.Series(returns).median()) if returns else None
    large_enough = len(returns) >= MIN_PEERS
    if not large_enough:
        warnings.append(
            f"PEER_GROUP_TOO_SMALL: {len(returns)} member(s) with data; a median, a lag "
            f"score and leaders or laggards need at least {MIN_PEERS}."
        )

    benchmark_window = _window(benchmark, day, horizon_days)
    benchmark_return = None if benchmark_window is None else _return(benchmark_window)
    sector_strong = None
    if median is not None and benchmark_return is not None and large_enough:
        sector_strong = median > benchmark_return

    ordered = sorted(returns, key=lambda t: (-returns[t], t))
    members = [
        {
            "ticker": ticker,
            "role": "universe" if ticker in group.universe else "reference",
            "return_pct": round(returns[ticker] * 100, 2),
            "lag_score_pct": (round((returns[ticker] - median) * 100, 2) if large_enough else None),
            "rank": rank,
        }
        for rank, ticker in enumerate(ordered, start=1)
    ]
    return {
        "sector": group.name,
        "horizon_days": horizon_days,
        "as_of": as_of,
        "effective_date": None if effective is None else str(effective.date()),
        "sector_median_return_pct": None if median is None else round(median * 100, 2),
        "benchmark_return_pct": None
        if benchmark_return is None
        else round(benchmark_return * 100, 2),
        "sector_strong": sector_strong,
        "members": members[:MAX_ROWS],
        "leaders": [row["ticker"] for row in members if large_enough and row["lag_score_pct"] > 0],
        "laggards": [
            row["ticker"] for row in reversed(members) if large_enough and row["lag_score_pct"] < 0
        ],
        "warnings": warnings,
    }


def _usable_returns(
    closes: dict[str, pd.Series],
    members: tuple[str, ...],
    effective: pd.Timestamp,
    horizon_days: int,
    left_out: dict[str, list[str]],
) -> dict[str, float]:
    """Window returns of the members that count, ending on or before ``effective``.

    The rules of ``rank_sector_relative_strength``: a full window, a last bar no more than
    ``STALE_AFTER_CALENDAR_DAYS`` before ``effective`` and no daily move above
    ``JUMP_LIMIT`` inside the window. A member left out is added to ``left_out`` by reason.
    """
    returns: dict[str, float] = {}
    for ticker in members:
        window = _window(closes.get(ticker), effective, horizon_days)
        if window is None:
            left_out["NO_DATA"].append(ticker)
        elif (effective - window.index[-1]).days > STALE_AFTER_CALENDAR_DAYS:
            left_out["STALE_DATA"].append(f"{ticker} ({window.index[-1].date()})")
        elif (window.pct_change().abs() > JUMP_LIMIT).any():
            left_out["PRICE_JUMP"].append(ticker)
        else:
            returns[ticker] = _return(window)
    return returns


def rank_sectors_vs_index(
    closes: dict[str, pd.Series],
    groups: Iterable[PeerGroup],
    *,
    horizon_days: int,
    as_of: str,
    benchmark: pd.Series | None,
    benchmark_name: str = "XU100",
) -> dict:
    """Rank every peer group by the equal-weight mean return of its members against the index.

    30 Nov design, Part B. The window is the last ``horizon_days`` trading days of the index
    on or before ``as_of`` (its last bar is ``effective_date``); every member's return ends
    on or before that bar, so nothing after ``as_of`` is read. A group needs ``MIN_PEERS``
    members with a usable return to be ranked; ``sectors`` lists the ``MAX_ROWS`` strongest,
    best excess return first.
    """
    day = pd.Timestamp(as_of)
    warnings: list[str] = []
    index_window = _window(benchmark, day, horizon_days)
    result: dict = {
        "horizon_days": horizon_days,
        "as_of": as_of,
        "effective_date": None,
        "window_start_date": None,
        "benchmark": benchmark_name,
        "benchmark_return_pct": None,
        "sector_count": 0,
        "strong_sector_count": 0,
        "sectors": [],
        "strong_sectors": [],
        "warnings": warnings,
    }
    if index_window is None:
        warnings.append(f"NO_DATA: {benchmark_name} has no {horizon_days}-day history on {as_of}.")
        return result
    effective = index_window.index[-1]
    index_return = _return(index_window)
    left_out: dict[str, list[str]] = {"NO_DATA": [], "STALE_DATA": [], "PRICE_JUMP": []}
    means: dict[str, tuple[float, list[str]]] = {}
    too_small: list[str] = []
    for group in groups:
        returns = _usable_returns(closes, group.members, effective, horizon_days, left_out)
        if len(returns) < MIN_PEERS:
            too_small.append(f"{group.name} ({len(returns)})")
            continue
        means[group.name] = (sum(returns.values()) / len(returns), list(returns))

    reasons = {
        "NO_DATA": f"no {horizon_days}-day history on {effective.date()}",
        "STALE_DATA": "their last bar is too old",
        "PRICE_JUMP": (
            f"a daily move above {JUMP_LIMIT:.0%} in the window points to an unadjusted "
            "corporate action"
        ),
    }
    for code, tickers in left_out.items():
        if tickers:
            warnings.append(
                f"{code}: {len(tickers)} member(s) were left out, {reasons[code]}: "
                f"{', '.join(tickers)}."
            )
    if too_small:
        warnings.append(
            f"SECTOR_TOO_SMALL: {len(too_small)} sector(s) have fewer than {MIN_PEERS} members "
            f"with data and are not ranked: {', '.join(too_small)}."
        )
    if (day - effective).days > STALE_AFTER_CALENDAR_DAYS:
        warnings.append(
            f"DATA_ENDS_BEFORE_AS_OF: the latest {benchmark_name} bar is {effective.date()}; "
            f"the ranking describes that day, not {as_of}."
        )

    ordered = sorted(means, key=lambda name: (-(means[name][0] - index_return), name))
    rows = []
    for rank, name in enumerate(ordered, start=1):
        mean, tickers = means[name]
        rows.append(
            {
                "sector": name,
                "rank": rank,
                "mean_return_pct": round(mean * 100, 2),
                "excess_return_pct": round((mean - index_return) * 100, 2),
                "outperforms_index": bool(mean > index_return),
                "member_count": len(tickers),
                "tickers": tickers,
            }
        )
    shown = rows[:MAX_ROWS]
    if len(rows) > MAX_ROWS:  # the cut is said, never silent (Part B fix round 1)
        left = ", ".join(row["sector"] for row in rows[MAX_ROWS:])
        warnings.append(
            f"ROWS_LIMITED: {len(rows)} sectors ranked; the {MAX_ROWS} with the largest excess "
            f"return are listed; not listed: {left}."
        )
    result.update(
        effective_date=str(effective.date()),
        window_start_date=str(index_window.index[0].date()),
        benchmark_return_pct=round(index_return * 100, 2),
        sector_count=len(rows),
        strong_sector_count=sum(row["outperforms_index"] for row in rows),
        sectors=shown,
        strong_sectors=[row["sector"] for row in shown if row["outperforms_index"]],
    )
    return result

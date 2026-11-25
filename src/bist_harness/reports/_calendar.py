"""Computation behind the Scenario 2 report (``reports/scenario2.py``): pattern results
per stock and sector, the multiple-testing yardstick, the recorded run's discovery-versus-
test comparison and the XU100 regime of each pattern unit."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import pandas as pd

from bist_harness.backtest import scenarios
from bist_harness.backtest.periods import market_regime
from bist_harness.data.peers import PeerGroup
from bist_harness.tools.calendar_patterns import (
    ALPHA,
    PATTERNS,
    WEEKDAYS,
    _day_units,
    _week_units,
    evaluate_pattern,
    prepare,
    weekly_table,
)

UP, DOWN, UNKNOWN = "XU100 above 200-day average", "XU100 below 200-day average", "unknown"
AFTER, BEFORE_ONLY = "after the correction", "before the correction only"


def sector_frame(closes: Mapping[str, pd.Series], group: PeerGroup) -> pd.DataFrame | None:
    """Equal-weight index of a peer group: each day the mean daily return of the members
    that traded that day and the day before (universe and reference stocks). Days are those
    of the members' joint calendar; a member without a close on the day before has no
    return that day, so no return spans a gap."""
    found = {m: closes[m] for m in group.members if m in closes}
    if not found:
        return None
    frame = pd.DataFrame(found)
    returns = frame / frame.shift(1) - 1
    mean = returns.mean(axis=1).dropna()
    return pd.DataFrame({"Close": 100 * (1 + mean).cumprod()})


def evaluate(frame: pd.DataFrame, *, start: str, end: str) -> dict[str, dict]:
    """Every pattern on one price series, as ``scenarios.calendar_study`` evaluates it."""
    cut = frame[frame.index <= pd.Timestamp(end)]
    return {pattern: evaluate_pattern(cut, pattern, since=start) for pattern in PATTERNS}


def _numbers(result: Mapping, pattern: str) -> dict:
    return scenarios._pattern_numbers(result, pattern)


def multiple_testing(*, stocks: int, sectors: int, patterns: int = len(PATTERNS)) -> dict:
    """How many pattern tests were run and how many would pass by chance alone."""
    tests = patterns * (stocks + sectors)
    return {
        "tests": tests,
        "expected_before": tests * ALPHA,
        "expected_after": tests * ALPHA / patterns,
    }


def _level(discovery: Mapping) -> str | None:
    adjusted, raw = discovery.get("p_value_bonferroni"), discovery.get("p_value")
    if adjusted is not None and adjusted < ALPHA:
        return AFTER
    if raw is not None and raw < ALPHA:
        return BEFORE_ONLY
    return None


def _same_sign(row: Mapping) -> bool:
    before, after = row["discovery"].get("edge_pct"), (row.get("test") or {}).get("edge_pct")
    if before is None or after is None or before == 0 or after == 0:
        return False
    return (before > 0) == (after > 0)


def _discovery_rows(rows: Sequence[Mapping]) -> list[dict]:
    out = []
    for row in rows:
        level = _level(row.get("discovery") or {})
        if level is None or "test" not in row:
            continue
        test = row.get("test") or {}
        after = test.get("edge_pct")
        out.append(
            {
                "ticker": row["ticker"],
                "pattern": row["pattern"],
                "level": level,
                "kept": _same_sign(row),
                "supported": bool(row.get("supported")),
                "preregistered": bool(row.get("preregistered", True)),
                "discovery_edge_pct": row["discovery"].get("edge_pct"),
                "discovery_p": row["discovery"].get("p_value"),
                "discovery_p_bonferroni": row["discovery"].get("p_value_bonferroni"),
                "test_edge_pct": after,
                "status": "sign flipped" if after not in (None, 0) else "no edge in test",
            }
        )
    out.sort(key=lambda r: (r["level"] != AFTER, r["ticker"], r["pattern"]))
    return out


def lost_out_of_sample(rows: Sequence[Mapping]) -> list[dict]:
    """Recorded rows that passed at 5% in discovery and did not keep their sign in the test
    period (the pre-registered run's own discovery-versus-test comparison)."""
    return [row for row in _discovery_rows(rows) if not row["kept"]]


def kept_out_of_sample(rows: Sequence[Mapping]) -> list[dict]:
    """Recorded rows that passed at 5% in discovery and kept their sign in the test period."""
    return [row for row in _discovery_rows(rows) if row["kept"]]


def chance_wording(observed: int, expected: float) -> str:
    """How ``observed`` passes compare with the ``expected`` number under chance alone."""
    if expected <= 0:
        return "no pass is expected by chance"
    ratio = observed / expected
    if ratio < 0.67:
        return "fewer than chance alone gives"
    if ratio <= 1.5:
        return "about what chance alone gives"
    return f"about {ratio:.1f} times what chance alone gives"


def _regime_before(regime: pd.Series, anchors: Sequence) -> list[str]:
    """Regime label of the last XU100 bar strictly before each anchor day."""
    known = regime.dropna()
    labels = known.map({"Uptrend": UP, "Downtrend": DOWN}).to_numpy()
    positions = known.index.searchsorted(pd.DatetimeIndex(anchors), side="left") - 1
    return [labels[p] if p >= 0 else UNKNOWN for p in positions]


def regime_units(
    histories: Mapping[str, pd.DataFrame], benchmark: pd.Series, *, start: str, end: str
) -> pd.DataFrame:
    """Units of the four conditional patterns, pooled across stocks, with the XU100 regime
    known before the unit starts (week patterns: the bar before Monday; the large-drop
    pattern: the drop day)."""
    regime = market_regime(benchmark[benchmark.index <= pd.Timestamp(end)].dropna())
    frames = []
    for ticker, history in histories.items():
        full = prepare(history[history.index <= pd.Timestamp(end)])
        prepared = full.loc[pd.Timestamp(start) :]
        if prepared.empty:
            continue
        weekly = weekly_table(prepared)
        for pattern in PATTERNS[1:]:
            if pattern == "POST_LARGE_DOWN_REVERSION":
                units = _day_units(full)
                units = units[units.index >= prepared.index[0]]
                anchors = pd.to_datetime(units["date"])
            else:
                units = _week_units(weekly, pattern)
                anchors = pd.to_datetime(units["date"]) - pd.Timedelta(days=4)
            frames.append(
                pd.DataFrame(
                    {
                        "ticker": ticker,
                        "pattern": pattern,
                        "weight": units["weight"].to_numpy(dtype=float),
                        "outcome": units["outcome"].to_numpy(dtype=float),
                        "regime": _regime_before(regime, anchors),
                    }
                )
            )
    if not frames:
        return pd.DataFrame(columns=["ticker", "pattern", "weight", "outcome", "regime"])
    return pd.concat(frames, ignore_index=True)


def _regime_rows(units: pd.DataFrame) -> list[dict]:
    rows = []
    for pattern in PATTERNS[1:]:
        signed = pattern == "END_OF_WEEK_CONTINUATION"
        for regime in (UP, DOWN):
            part = units[(units["pattern"] == pattern) & (units["regime"] == regime)]
            if signed:
                chosen = part["weight"] * part["outcome"]
            else:
                chosen = part.loc[part["weight"] == 1, "outcome"]
            mean = chosen.mean() * 100 if len(chosen) else None
            base = part["outcome"].mean() * 100 if len(part) else None
            edge = mean if signed else (None if mean is None else mean - base)
            rows.append(
                {
                    "Pattern": pattern,
                    "Regime": regime,
                    "Occurrences": int(len(chosen)),
                    "Mean outcome %": None if mean is None else round(mean, 3),
                    "All units mean %": None if base is None else round(base, 3),
                    "Edge (pp)": None if edge is None else round(edge, 3),
                }
            )
    return rows


def _weekday_regime_rows(
    histories: Mapping[str, pd.DataFrame], benchmark: pd.Series, *, start: str, end: str
) -> tuple[list[dict], int]:
    """Pooled weekday means by the regime of the previous XU100 bar, and the number of
    stock-days left out because that regime is not known yet (200-day warm-up)."""
    regime = market_regime(benchmark[benchmark.index <= pd.Timestamp(end)].dropna())
    parts = []
    for history in histories.values():
        prepared = prepare(history[history.index <= pd.Timestamp(end)]).loc[pd.Timestamp(start) :]
        parts.append(
            pd.DataFrame(
                {
                    "Weekday": prepared["Weekday"].to_numpy(),
                    "Return": prepared["Return"].to_numpy(),
                    "regime": _regime_before(regime, prepared.index),
                }
            )
        )
    pooled = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    rows = []
    for day in WEEKDAYS:
        row: dict = {"Weekday": day}
        for regime_name, label in ((UP, "above"), (DOWN, "below")):
            values = pooled.loc[
                (pooled["Weekday"] == day) & (pooled["regime"] == regime_name), "Return"
            ]
            row[f"Days, {label}"] = int(len(values))
            row[f"Mean %, {label}"] = round(values.mean() * 100, 3) if len(values) else None
        rows.append(row)
    unknown = int((pooled["regime"] == UNKNOWN).sum()) if len(pooled) else 0
    return rows, unknown


def weekday_rows(prepared: pd.DataFrame) -> list[dict]:
    """The instructor's weekday statistics, in percent."""
    rows = []
    for day in WEEKDAYS:
        values = prepared.loc[prepared["Weekday"] == day, "Return"]
        rows.append(
            {
                "Weekday": day,
                "Observations": int(len(values)),
                "Average %": round(values.mean() * 100, 3) if len(values) else None,
                "Median %": round(values.median() * 100, 3) if len(values) else None,
                "Std dev %": round(values.std() * 100, 3) if len(values) > 1 else None,
                "Positive rate %": round((values > 0).mean() * 100, 2) if len(values) else None,
            }
        )
    return rows


def condition_counts(prepared: pd.DataFrame, full: pd.DataFrame) -> dict:
    """How often each condition occurred in a window (no outcome is measured)."""
    weekly = weekly_table(prepared)
    complete = weekly[weekly["complete"].astype(bool)]
    mon_down = complete["Mon"] < 0
    three_down = (complete[["Mon", "Tue", "Wed"]] < 0).all(axis=1)
    full_pattern = three_down & (complete[["Thu", "Fri"]] > 0).all(axis=1)
    days = _day_units(full)
    days = days[days.index >= prepared.index[0]] if len(prepared) else days.iloc[:0]
    return {
        "complete_weeks": int(len(complete)),
        "monday_down_weeks": int(mon_down.sum()),
        "three_down_weeks": int(three_down.sum()),
        "instructor_full_pattern_weeks": int(full_pattern.sum()),
        "large_drop_days": int((days["weight"] == 1).sum()),
    }

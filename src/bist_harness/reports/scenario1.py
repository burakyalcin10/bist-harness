"""Scenario 1 report: sector laggards and their catch-up (EC-032, design 4.6).

The laggard rule is the pre-registered one (``backtest/scenarios.laggard_study``): on day
t the sector is strong (peer median 20-day return above XU100's) and the stock's 20-day
lag score (``tools/sector.lag_score_series``) is at or below -5 percentage points. The
outcome is the stock's forward return minus its peers' median (stock excluded), the
window ending inside the period. This report adds 5- and 20-day horizons and sector,
year and persistence breakdowns, all on the discovery period. Test-period numbers are
quoted from the recorded run (K-064); the instructor's windows are descriptive (K-094).

    uv run python -m bist_harness.reports 1
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from math import exp, lgamma, log
from pathlib import Path

import numpy as np
import pandas as pd

from bist_harness.backtest import scenarios, study
from bist_harness.backtest.periods import DISCOVERY, TEST
from bist_harness.backtest.scenarios import EPISODE_GAP_DAYS, LAG_PRIMARY, OUTCOME_DAYS
from bist_harness.data import macro, peers, snapshot
from bist_harness.data.peers import MIN_PEERS, PeerGroup
from bist_harness.errors import DataUnavailableError
from bist_harness.reports.common import (
    EDUCATIONAL_NOTE,
    TEST_RESULTS_POINTER,
    WINDOWS,
    Report,
    test_period_numbers,
    window_bounds,
    window_note,
)
from bist_harness.tools.events import sample_warning
from bist_harness.tools.macro import _in_effect
from bist_harness.tools.sector import lag_score_series, rank_sector_relative_strength
from bist_harness.universe import load_universe

FILENAME = "scenario-1-sector-laggards.md"
HORIZONS = (5, 10, 20)
LAG_DAYS = 20  # the lag score's window, as in study.scenario_1
PERSISTENT_AFTER_DAYS = 60  # a lag running longer than this many trading days is persistent
MACRO_LOOKBACK_DAYS = 60  # policy rate now against its level this many XU100 bars earlier
ALPHA = 0.05
BREAKDOWN_HORIZON = OUTCOME_DAYS
_LEFT_OUT = re.compile(r"^(NO_DATA|STALE_DATA|PRICE_JUMP): (\S+) ")
_LEFT_OUT_REASON = {
    "NO_DATA": "no full window",
    "STALE_DATA": "stale data",
    "PRICE_JUMP": "price jump",
}
PRIMARY_LABEL = "lag ≤ −5 pp"
SECONDARY_LABEL = "lag < 0"


@dataclass(frozen=True)
class Inputs:
    """Closing prices of the universe and its reference stocks, the groups, and XU100."""

    closes: dict[str, pd.Series]
    groups: dict[str, PeerGroup]  # universe ticker -> its peer group
    benchmark: pd.Series
    policy_rate: pd.DataFrame | None = None  # TCMB decisions: effective_date, rate


def load_inputs() -> Inputs:
    """The real data (``BIST_DATA_DIR``), loaded as ``study.scenario_1`` loads it."""
    closes: dict[str, pd.Series] = {}
    groups: dict[str, PeerGroup] = {}
    for ticker in load_universe()["ticker"]:
        group = peers.peer_group_of(ticker)
        groups[ticker] = group
        for member in group.members:
            if member in closes:
                continue
            try:
                closes[member] = snapshot.load_history(member)["Close"]
            except DataUnavailableError:
                continue
    try:
        policy_rate = macro.load_macro("policy_rate")
    except DataUnavailableError:
        policy_rate = None
    return Inputs(closes, groups, snapshot.load_history("XU100")["Close"], policy_rate)


def policy_rate_regime(policy_rate: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series:
    """ "rising" when the policy rate in effect on a day is above the one in effect
    ``MACRO_LOOKBACK_DAYS`` bars earlier, else "not rising"; empty without both.

    A decision counts from its effective date, as in ``tools/macro`` (``_in_effect``), so
    each label uses only decisions dated on or before its own day.
    """
    labels = pd.Series(None, index=calendar, dtype=object)
    for position in range(MACRO_LOOKBACK_DAYS, len(calendar)):
        now = _in_effect(policy_rate, calendar[position])
        before = _in_effect(policy_rate, calendar[position - MACRO_LOOKBACK_DAYS])
        if now is not None and before is not None:
            labels.iloc[position] = "rising" if now["rate"] > before["rate"] else "not rising"
    return labels


def laggard_frames(inputs: Inputs) -> tuple[dict, dict, dict]:
    """Closes, peer closes and daily lag scores, as ``study.scenario_1`` builds them."""
    closes, peer_closes, lags = {}, {}, {}
    for ticker, group in inputs.groups.items():
        members = {m: inputs.closes[m] for m in group.members if m in inputs.closes}
        if ticker not in members:
            continue
        closes[ticker] = members[ticker]
        peer_closes[ticker] = {m: s for m, s in members.items() if m != ticker}
        lags[ticker] = lag_score_series(
            members, group, ticker, horizon_days=LAG_DAYS, benchmark=inputs.benchmark
        )
    return closes, peer_closes, lags


def lag_run_days(score: pd.Series) -> pd.Series:
    """Trading days in a row, up to and including each day, with a lag score below 0.

    Uses past days only, so it can label a laggard day without looking at its outcome.
    """
    negative = (score < 0).fillna(False).astype(bool)
    return negative.groupby((~negative).cumsum()).cumsum().astype(int)


def laggard_observations(
    closes: Mapping[str, pd.Series],
    peer_closes: Mapping[str, Mapping[str, pd.Series]],
    lags: Mapping[str, pd.DataFrame],
    *,
    start: str,
    end: str,
    horizons: tuple[int, ...] = HORIZONS,
    sectors: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """Every laggard day (secondary definition) in the period with its outcomes.

    Same construction as ``scenarios.laggard_study``, one column ``out_<h>`` per horizon
    (percentage points; empty when the window ends after ``end``). ``primary`` marks the
    days that also meet the pre-registered -5 pp threshold.
    """
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    frames = []
    for ticker, close in closes.items():
        if ticker not in lags:
            continue
        close = close[close.index <= last]
        lag = lags[ticker].reindex(close.index)
        strong = lag["sector_strong"].fillna(False).astype(bool).to_numpy()
        score = lag["lag_score"].to_numpy(dtype=float)
        chosen = (close.index >= first) & strong & np.nan_to_num(score < 0, nan=False)
        positions = np.flatnonzero(chosen)
        cut = {
            m: series[series.index <= last].reindex(close.index, method="ffill")
            for m, series in peer_closes.get(ticker, {}).items()
        }
        frame = pd.DataFrame(
            {
                "ticker": ticker,
                "sector": (sectors or {}).get(ticker, ""),
                "date": close.index[positions],
                "position": positions,
                "lag_score": score[positions],
                "run_days": lag_run_days(lag["lag_score"]).to_numpy()[positions],
                "primary": score[positions] <= LAG_PRIMARY,
            }
        )
        for horizon in horizons:
            forward = close.shift(-horizon) / close - 1
            peer_forward = pd.DataFrame(
                {m: s.shift(-horizon) / s - 1 for m, s in cut.items()}, index=close.index
            )
            outcome = (forward - peer_forward.median(axis=1)) * 100
            frame[f"out_{horizon}"] = outcome.to_numpy()[positions]
        frames.append(frame)
    if not frames:
        columns = ["ticker", "sector", "date", "position", "lag_score", "run_days", "primary"]
        return pd.DataFrame(columns=columns + [f"out_{h}" for h in horizons])
    obs = pd.concat(frames, ignore_index=True)
    obs["year"] = pd.DatetimeIndex(obs["date"]).year
    obs["persistence"] = np.where(
        obs["run_days"] > PERSISTENT_AFTER_DAYS, "persistent", "temporary"
    )
    return obs


def binomial_p_value(successes: int, trials: int) -> float | None:
    """Exact two-sided binomial test against 50%: is a hit rate different from a coin flip?"""
    if trials == 0:
        return None
    logs = [
        lgamma(trials + 1) - lgamma(k + 1) - lgamma(trials - k + 1) - trials * log(2)
        for k in range(trials + 1)
    ]
    observed = logs[successes]
    return min(1.0, sum(exp(v) for v in logs if v <= observed + 1e-9))


def _episode_starts(subset: pd.DataFrame) -> pd.Series:
    """First day of each episode: a new one starts after ``EPISODE_GAP_DAYS`` without."""
    ordered = subset.sort_values(["ticker", "position"])
    gap = ordered.groupby("ticker")["position"].diff() - 1
    starts = gap.isna() | (gap >= EPISODE_GAP_DAYS)
    return starts.reindex(subset.index)


def horizon_summary(obs: pd.DataFrame, horizon: int, *, primary: bool = True) -> dict:
    """The Scenario 1 metrics of one horizon on one set of laggard days."""
    column = f"out_{horizon}"
    subset = obs[obs[column].notna()]
    if primary:
        subset = subset[subset["primary"].astype(bool)]
    values = subset[column].to_numpy(dtype=float)
    starts = _episode_starts(subset) if len(subset) else pd.Series(dtype=bool)
    first_days = subset.loc[starts[starts].index, column].to_numpy(dtype=float)
    episodes = len(first_days)
    p_value = binomial_p_value(int((first_days > 0).sum()), episodes)
    warning = sample_warning(episodes)
    rnd = scenarios._round
    return {
        "horizon": horizon,
        "laggard_days": len(values),
        "episodes": episodes,
        "mean_relative_return_pct": rnd(values.mean()) if len(values) else None,
        "hit_rate_pct": rnd((values > 0).mean() * 100) if len(values) else None,
        "median_catch_up_pct": rnd(np.median(values)) if len(values) else None,
        "false_positive_rate_pct": rnd((values <= 0).mean() * 100) if len(values) else None,
        "median_false_positive_pct": rnd(np.median(values[values <= 0]))
        if (values <= 0).any()
        else None,
        "median_hit_pct": rnd(np.median(values[values > 0])) if (values > 0).any() else None,
        "episode_hit_rate_pct": rnd((first_days > 0).mean() * 100) if episodes else None,
        "p_value": None if p_value is None else round(p_value, 4),
        "sample_warning": warning,
        "weak": p_value is None or p_value >= ALPHA or warning is not None,
    }


def passes_wording(passes: int, tests: int) -> str:
    """How to read ``passes`` sign tests passing at 5% among ``tests``."""
    if passes == 1:
        return f"A single pass among {tests} tests is weak evidence."
    return (
        f"{passes} passes among {tests} tests, against {tests * ALPHA:.1f} expected by chance; "
        "they share laggard days and are not independent, so they remain weak evidence."
    )


def format_p(p_value: float | None) -> str:
    """A p-value with three decimals, so 0.047 and 0.053 are not both shown as 0.05."""
    return "n/a" if p_value is None else f"{p_value:.3f}"


def _verdict(row: dict) -> str:
    return "statistically weak" if row["weak"] else "differs from 50% at 5%"


def _summary_row(row: dict, label: str) -> dict:
    return {
        "Definition": label,
        "Horizon (days)": row["horizon"],
        "Laggard days": row["laggard_days"],
        "Episodes": row["episodes"],
        "Mean relative return (pp)": row["mean_relative_return_pct"],
        "Hit rate %": row["hit_rate_pct"],
        "Median catch-up (pp)": row["median_catch_up_pct"],
        "False positives %": row["false_positive_rate_pct"],
        "Episode-start hit rate %": row["episode_hit_rate_pct"],
        "Sign test p": format_p(row["p_value"]),
        "Verdict": _verdict(row),
    }


BREAKDOWN_COLUMNS = [
    "Group",
    "Laggard days",
    "Episodes",
    "Hit rate %",
    "Median catch-up (pp)",
    "False positives %",
    "Sample warning",
]


def _breakdown(obs: pd.DataFrame, key: str, horizon: int) -> list[dict]:
    rows = []
    for name in sorted(obs[key].unique(), key=str):
        row = horizon_summary(obs[obs[key] == name], horizon)
        if not row["laggard_days"]:
            continue
        rows.append(
            {
                "Group": name,
                "Laggard days": row["laggard_days"],
                "Episodes": row["episodes"],
                "Hit rate %": row["hit_rate_pct"],
                "Median catch-up (pp)": row["median_catch_up_pct"],
                "False positives %": row["false_positive_rate_pct"],
                "Sample warning": row["sample_warning"] or "",
            }
        )
    return rows


def _groups_in_order(inputs: Inputs) -> list[PeerGroup]:
    seen: dict[str, PeerGroup] = {}
    for group in inputs.groups.values():
        seen.setdefault(group.name, group)
    return list(seen.values())


def _window_section(report: Report, inputs: Inputs, window: tuple, data_end: str) -> None:
    start, end = window_bounds(window, end=data_end)
    note = window_note(start, end)
    title = f"Window {window[2]}: stock return minus sector median ({start} to {end})"
    report.section(f"{title} — {note}" if note else title)
    bars = inputs.benchmark.dropna().loc[start:end]
    horizon = max(len(bars) - 1, 1)
    report.value(
        "Trading days in the window",
        horizon,
        "XU100 bars after the window's first bar: the length of each return",
    )
    report.line(
        "Descriptive statistics only: no rule is evaluated here. A stock's lag is its return "
        "over the window minus the median return of its peer group (reference stocks "
        "included); stocks with a daily move above the corporate-action limit or without "
        "a full window are left out by the sector tool."
    )
    report.line()
    sector_rows, stock_rows, left_out = [], [], []
    for group in _groups_in_order(inputs):
        members = {m: inputs.closes[m] for m in group.members if m in inputs.closes}
        ranked = rank_sector_relative_strength(
            members, group, horizon_days=horizon, as_of=end, benchmark=inputs.benchmark
        )
        # The study reports its own stocks only; the tool also ranks reference peers.
        study = {m["ticker"] for m in ranked["members"] if m["role"] == "universe"}
        sector_rows.append(
            {
                "Sector": group.name,
                "Sector median %": ranked["sector_median_return_pct"],
                "XU100 %": ranked["benchmark_return_pct"],
                "Sector strong": ranked["sector_strong"],
                "Leaders": ", ".join(t for t in ranked["leaders"] if t in study) or "-",
                "Laggards": ", ".join(t for t in ranked["laggards"] if t in study) or "-",
            }
        )
        for row in ranked["members"]:
            if row["role"] == "universe":
                stock_rows.append(
                    {
                        "Ticker": row["ticker"],
                        "Sector": group.name,
                        "Return %": row["return_pct"],
                        "Minus sector median (pp)": row["lag_score_pct"],
                        "Rank in group": row["rank"],
                    }
                )
        for warning in ranked["warnings"]:
            if match := _LEFT_OUT.match(warning):
                left_out.append(f"{match[2]} ({_LEFT_OUT_REASON[match[1]]})")
    report.line(
        "Sector table: the peer-group median return, XU100's return, whether the median "
        "beat XU100 (the 'strong' flag), and the universe stocks above (leaders) and below "
        "(laggards) the median. Percentages are window returns."
    )
    report.line()
    report.table(
        sector_rows,
        ["Sector", "Sector median %", "XU100 %", "Sector strong", "Leaders", "Laggards"],
    )
    stock_rows.sort(
        key=lambda r: (
            r["Minus sector median (pp)"] is None,
            r["Minus sector median (pp)"] or 0.0,
            r["Ticker"],
        )
    )
    report.line(
        "Stock table, most lagging first: the window return, the return minus the sector "
        "median in percentage points, and the rank by return inside the peer group."
    )
    report.line()
    report.table(
        stock_rows, ["Ticker", "Sector", "Return %", "Minus sector median (pp)", "Rank in group"]
    )
    if left_out:
        report.line("Left out by the sector tool: " + "; ".join(sorted(set(left_out))) + ".")
        report.line()


def build(inputs: Inputs, *, preregistered: Mapping, test_numbers: Mapping) -> Report:
    """The Scenario 1 report from prices (discovery) and the recorded test run."""
    start, end = DISCOVERY
    frames = laggard_frames(inputs)
    sectors = {ticker: group.name for ticker, group in inputs.groups.items()}
    obs = laggard_observations(*frames, start=start, end=end, sectors=sectors)
    if inputs.policy_rate is not None and not inputs.policy_rate.empty:
        regime = policy_rate_regime(inputs.policy_rate, inputs.benchmark.dropna().index)
        obs["policy_regime"] = obs["date"].map(regime).fillna("unknown")
    data_end = str(inputs.benchmark.dropna().index.max().date())
    primary = {h: horizon_summary(obs, h, primary=True) for h in HORIZONS}
    secondary = {h: horizon_summary(obs, h, primary=False) for h in HORIZONS}

    report = Report(
        "Scenario 1 — Sector laggards and their catch-up",
        note=[
            "CSE-481 Engineering Economics, Scenario 1: when a sector is strong and one of "
            "its stocks lags, did the stock catch up with its peers over the next 5, 10 and "
            "20 trading days?",
            EDUCATIONAL_NOTE,
            f"Every rule is evaluated on the discovery period only ({start} to {end}). "
            "Test-period figures are quoted from the pre-registered run, not recomputed "
            "(K-064); the full results are in docs/results/2026-11-17-test-period.md. The "
            "instructor's three windows overlap the test period and are descriptive (K-094).",
            "Lagging the sector describes past relative returns. This report does not treat "
            "a laggard as a trading signal.",
        ],
    )

    report.section("Settings")
    report.value("Discovery period", f"{start} to {end}", "every rule below is evaluated here")
    report.value("Test period", f"{TEST[0]} to {TEST[1]}", "run once; its numbers are only quoted")
    report.value("Data end", data_end, "last XU100 bar; the descriptive windows end here")
    report.value("Lag score window", LAG_DAYS, "trading days; stock return minus peer median")
    report.value(
        "Primary laggard threshold",
        LAG_PRIMARY * 100,
        "lag score in percentage points, at or below (pre-registered)",
    )
    report.value("Secondary laggard threshold", 0.0, "lag score below 0 (pre-registered)")
    report.value(
        "Strong sector",
        "peer median > XU100",
        "20-day median return of the peer group above XU100's 20-day return",
    )
    report.value(
        "Outcome horizons", ", ".join(map(str, HORIZONS)), "trading days after the laggard day"
    )
    report.value(
        "Pre-registered horizon", OUTCOME_DAYS, "trading days; the 5- and 20-day ones are added"
    )
    report.value("Episode gap", EPISODE_GAP_DAYS, "days without the condition before a new episode")
    report.value(
        "Persistent lag", PERSISTENT_AFTER_DAYS, "trading days in a row with a lag score below 0"
    )
    report.value("Minimum peer group", MIN_PEERS, "members with data, the stock included")

    report.section("Peer groups")
    report.line(
        "Reference stocks are outside the 30-stock universe: they enter the sector median "
        "but are never ranked as leaders or laggards."
    )
    report.line()
    report.table(
        [
            {
                "Sector": g.name,
                "Universe stocks": ", ".join(g.universe),
                "Reference stocks": ", ".join(g.reference) or "-",
                "Members with data": sum(m in inputs.closes for m in g.members),
            }
            for g in _groups_in_order(inputs)
        ],
        ["Sector", "Universe stocks", "Reference stocks", "Members with data"],
    )

    for window in WINDOWS:
        _window_section(report, inputs, window, data_end)

    report.section("Catch-up after laggard days, 5, 10 and 20 days (discovery)")
    report.line(
        "Outcome: the stock's return over the next h trading days minus the median return "
        "of its peers over the same days (stock excluded), from the close of the laggard "
        "day; only windows ending inside the discovery period count. Hit rate: share of "
        "laggard days with an outcome above 0. False positives: share at or below 0, on "
        "the same days, so the two add up to 100%. Daily laggard days of one episode "
        "overlap, so the sign test uses one day per episode (its first day)."
    )
    report.line()
    for h in HORIZONS:
        row = primary[h]
        report.value(
            f"Hit rate, {h} days, {PRIMARY_LABEL}",
            row["hit_rate_pct"],
            f"percent of {row['laggard_days']:,} laggard days whose stock beat its peer "
            "median; 50% is a coin flip",
        )
        report.value(
            f"Median catch-up, {h} days, {PRIMARY_LABEL}",
            row["median_catch_up_pct"],
            "percentage points of return over the peer median, the middle laggard day",
        )
    report.line()
    report.table(
        [_summary_row(primary[h], PRIMARY_LABEL) for h in HORIZONS]
        + [_summary_row(secondary[h], SECONDARY_LABEL) for h in HORIZONS],
        list(_summary_row(primary[HORIZONS[0]], "").keys()),
    )
    for h in HORIZONS:
        row = primary[h]
        if row["weak"]:
            report.line(
                f"- {h} days: statistically weak. The episode-start sign test gives "
                f"p = {format_p(row['p_value'])} on "
                f"{row['episodes']:,} episodes, so the hit rate cannot be told apart from a "
                "coin flip."
            )
        else:
            report.line(
                f"- {h} days: the episode-start hit rate differs from 50% at the 5% level "
                f"(p = {format_p(row['p_value'])}), but the median catch-up is "
                f"{row['median_catch_up_pct']} pp, and episodes of one sector overlap in "
                "time, so the p-value is optimistic."
            )
    tested = [(PRIMARY_LABEL, primary[h]) for h in HORIZONS] + [
        (SECONDARY_LABEL, secondary[h]) for h in HORIZONS
    ]
    passed = [(label, row) for label, row in tested if not row["weak"]]
    report.line(
        f"- {len(tested)} sign tests (two definitions, three horizons) were run; "
        f"{len(passed)} passed at the 5% level, against {len(tested) * ALPHA:.1f} expected by "
        "chance alone if laggards had no tendency either way."
    )
    for label, row in passed:
        report.line(
            f"- Passing: {label} at {row['horizon']} days (episode-start hit rate "
            f"{row['episode_hit_rate_pct']}%, p = {format_p(row['p_value'])}, median catch-up "
            f"{row['median_catch_up_pct']} pp)."
        )
    if passed:
        report.line("- " + passes_wording(len(passed), len(tested)))
    report.line()

    report.section("Pre-registered 10-day study on the discovery period")
    report.line(
        "The same numbers from the pre-registered runner (study.scenario_1 / "
        "scenarios.laggard_study) on the current data; they must equal the 10-day rows above."
    )
    report.line()
    report.table(
        [
            {"Definition": label, **{c: preregistered[key].get(k) for k, c in PREREG_KEYS.items()}}
            for key, label in (("primary", PRIMARY_LABEL), ("secondary", SECONDARY_LABEL))
        ],
        ["Definition", *PREREG_KEYS.values()],
    )
    same = all(
        preregistered[key].get(k) == ours[OUTCOME_DAYS][k]
        for key, ours in (("primary", primary), ("secondary", secondary))
        for k in PREREG_KEYS
    )
    report.value(
        "Matches this report's 10-day rows", same, "the added horizons reuse one definition"
    )

    report.section("False positives")
    report.line(
        "A false positive is a laggard day (lag ≤ −5 pp) after which the stock did not beat "
        "its peer median. The size of the miss matters as much as its frequency."
    )
    report.line()
    report.table(
        [
            {
                "Horizon (days)": h,
                "Laggard days": primary[h]["laggard_days"],
                "False positives %": primary[h]["false_positive_rate_pct"],
                "Median outcome of false positives (pp)": primary[h]["median_false_positive_pct"],
                "Median outcome of hits (pp)": primary[h]["median_hit_pct"],
            }
            for h in HORIZONS
        ],
        [
            "Horizon (days)",
            "Laggard days",
            "False positives %",
            "Median outcome of false positives (pp)",
            "Median outcome of hits (pp)",
        ],
    )

    breakdown_note = (
        f"{BREAKDOWN_HORIZON}-day outcome, lag ≤ −5 pp; episodes are counted inside each "
        "row. No cell is significance-tested: with this many cells some look strong or weak "
        "by chance alone, and cells with fewer than 20 episodes carry a sample warning."
    )
    report.section("Sector breakdown (discovery)")
    report.line(breakdown_note)
    report.line()
    report.table(_breakdown(obs, "sector", BREAKDOWN_HORIZON), BREAKDOWN_COLUMNS)

    report.section("Period breakdown by year (discovery)")
    report.line(breakdown_note + " The year is that of the laggard day.")
    report.line()
    report.table(_breakdown(obs, "year", BREAKDOWN_HORIZON), BREAKDOWN_COLUMNS)

    report.section("Persistent and temporary laggards (discovery)")
    report.line(
        f"Criterion (price only): a laggard day is persistent when the stock's 20-day lag "
        f"score has been below 0 for more than {PERSISTENT_AFTER_DAYS} trading days in a "
        "row up to that day, and temporary otherwise. It looks only at past days, so it does "
        "not peek at the outcome. Fundamental evidence for a structural lag is unavailable "
        "here: the point-in-time fundamental layer starts with the test period, not "
        "discovery (K-055). Macro series (TCMB policy rate, CPI) do cover discovery, but "
        "they are market-wide: they describe the regime every stock faced on a day, not "
        "why one stock lagged, so they enter as a regime breakdown in the next section. "
        "Episodes are counted inside each row, so temporary and persistent episodes can add "
        "up to more than the totals of the catch-up table."
    )
    report.line()
    persistence_rows = []
    for h in HORIZONS:
        for kind in ("temporary", "persistent"):
            row = horizon_summary(obs[obs["persistence"] == kind], h)
            persistence_rows.append(
                {
                    "Horizon (days)": h,
                    "Kind": kind,
                    "Laggard days": row["laggard_days"],
                    "Episodes": row["episodes"],
                    "Hit rate %": row["hit_rate_pct"],
                    "Median catch-up (pp)": row["median_catch_up_pct"],
                    "False positives %": row["false_positive_rate_pct"],
                    "Sign test p": format_p(row["p_value"]),
                    "Verdict": _verdict(row),
                }
            )
    report.table(persistence_rows, list(persistence_rows[0].keys()))

    report.section("Macro regime breakdown: policy rate (discovery)")
    if inputs.policy_rate is None or inputs.policy_rate.empty:
        report.line("The policy-rate series is not in the data snapshot; no regime breakdown.")
        report.line()
    else:
        report.line(
            f"Regime on the laggard day: 'rising' when the TCMB policy rate in effect that day "
            f"is above the rate in effect {MACRO_LOOKBACK_DAYS} XU100 bars earlier, 'not "
            "rising' otherwise. A decision counts from its effective date, so the label uses "
            "only decisions known on or before the day. The regime is market-wide: it "
            "describes the setting of every laggard on that day, not a stock's own reasons. "
            f"'unknown' marks days with fewer than {MACRO_LOOKBACK_DAYS} earlier XU100 bars "
            "in the data (the price history starts in January 2020). " + breakdown_note
        )
        report.line()
        report.table(_breakdown(obs, "policy_regime", BREAKDOWN_HORIZON), BREAKDOWN_COLUMNS)

    report.section("Test period (quoted from the pre-registered run)")
    if test_numbers.get("source"):
        period = test_numbers.get("period") or (None, None)
        report.line(
            f"Quoted from {test_numbers['source']} ({period[0]} to {period[1]}), the one "
            "pre-registered test run; nothing here is recomputed (K-064). Full results: "
            "docs/results/2026-11-17-test-period.md."
        )
        report.line()
        numbers = test_numbers.get("numbers") or {}
        report.table(
            [
                {
                    "Definition": label,
                    **{c: (numbers.get(key) or {}).get(k) for k, c in PREREG_KEYS.items()},
                }
                for key, label in (("primary", PRIMARY_LABEL), ("secondary", SECONDARY_LABEL))
            ],
            ["Definition", *PREREG_KEYS.values()],
        )
        hit = (numbers.get("primary") or {}).get("hit_rate_pct")
        report.value(
            "Test-period hit rate, 10 days, lag ≤ −5 pp",
            hit,
            "percent of laggard days that beat the peer median; quoted, 50% is a coin flip",
        )
    else:
        report.line(TEST_RESULTS_POINTER + " (the recorded run file was not found).")
        report.line()

    report.section("Interpretation and limits")
    weak = [h for h in HORIZONS if primary[h]["weak"]]
    if len(weak) == len(HORIZONS):
        report.line(
            "- In the discovery period the catch-up of laggards in strong sectors is "
            "statistically weak at every horizon: the hit rates stay close to a coin flip."
        )
    else:
        strong_h = ", ".join(str(h) for h in HORIZONS if h not in weak)
        report.line(
            f"- The hit rate differs from 50% at the 5% level only at {strong_h} days; "
            "the size of the catch-up, not only its frequency, decides whether it matters, "
            "and the sign test treats overlapping episodes as independent."
        )
    report.line(
        f"- The pre-registered 10-day hit rate is {primary[OUTCOME_DAYS]['hit_rate_pct']}% "
        f"with a median catch-up of {primary[OUTCOME_DAYS]['median_catch_up_pct']} pp "
        "before any transaction cost; outcomes are gross relative returns."
    )
    report.line(
        "- A laggard is a description of the past twenty days. This study does not show that "
        "lagging stocks are cheap, nor that the lag closes; it reports how often it did."
    )
    report.line(
        "- Sector and year cells are small and not corrected for multiple comparisons. The "
        "structural versus temporary split rests on a price criterion only (K-055)."
    )
    report.line(
        "- The three instructor windows overlap the test period: they describe returns and "
        "evaluate no rule (K-094)."
    )
    return report


PREREG_KEYS = {
    "laggard_days": "Laggard days",
    "episodes": "Episodes",
    "hit_rate_pct": "Hit rate %",
    "median_catch_up_pct": "Median catch-up (pp)",
    "false_positive_rate_pct": "False positives %",
}


def generate(out_dir: Path) -> Path:
    """Write the report from the real data and the recorded test run."""
    report = build(
        load_inputs(),
        preregistered=study.scenario_1(*DISCOVERY),
        test_numbers=test_period_numbers(1),
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILENAME
    path.write_text(report.render(), encoding="utf-8", newline="\n")
    return path

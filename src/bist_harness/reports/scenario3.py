"""Scenario 3 report: technical reversal events (EC-034, design 4.6).

The event families are those of ``tools/events.py`` (the instructor's Scenario 3 script
and their mirror images) with the script's indicator parameters: Bollinger (20, 2), RSI
14 (Wilder), KAMA (10, 2, 30), ATR 10, Supertrend (10, 3.0), Ichimoku 9/26/52, volume
against its 20-day mean, support and resistance pivots of window 5 with a 1.5% tolerance.
The script's combined events (RSI trough with volume, any trend reversal, the strong
combined reversal) are added here; they are not pre-registered.

Every statistic is computed on the discovery period across the 30 stocks; ASELS, the
instructor's stock, is shown separately. A 0.10% cost is subtracted from the 5-day
return in the event's direction, and the instructor's 70/30 time split is applied inside
discovery. Test-period figures are quoted from the recorded run (K-064); the instructor's
three windows count events only (K-094).

    uv run python -m bist_harness.reports 3
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from bist_harness.backtest import scenarios
from bist_harness.backtest.periods import DISCOVERY, TEST
from bist_harness.data import snapshot
from bist_harness.errors import DataUnavailableError
from bist_harness.reports._reversals import (  # noqa: F401 - helpers re-exported
    ABOVE,
    ALPHA,
    BELOW,
    COST_PCT,
    HORIZONS,
    IN_SAMPLE,
    OUT_OF_SAMPLE,
    PRIMARY,
    SMALL_SAMPLE,
    UNKNOWN,
    VOLATILITY_DAYS,
    VOLATILITY_LOOKBACK,
    _round,
    _summaries,
    _unconditional_share,
    binomial_p_value,
    event_table,
    family_masks,
    family_summary,
    sample_note,
    sign_test_wording,
    split_labels,
    trend_regime,
)
from bist_harness.reports.common import (
    EDUCATIONAL_NOTE,
    TEST_RESULTS_POINTER,
    WINDOWS,
    Report,
    test_period_numbers,
    window_bounds,
    window_note,
)
from bist_harness.reports.scenario1 import format_p
from bist_harness.tools.calendar_patterns import TRAIN_RATIO
from bist_harness.tools.events import (
    DEFINITIONS,
    EVENT_TYPES,
    LEVEL_PIVOT_WINDOW,
    LEVEL_TOLERANCE,
)
from bist_harness.tools.indicators import RSI_PEAK_LEVEL, RSI_TROUGH_LEVEL, add_all_indicators
from bist_harness.universe import load_universe

FILENAME = "scenario-3-technical-reversals.md"
SHOWN = "ASELS"  # the instructor's stock

COMBINED = {
    "RSI_TROUGH_VOLUME": (
        "RSI trough + volume",
        "An RSI local trough on a day whose volume is above its 20-day mean.",
    ),
    "TREND_REVERSAL": (
        "Trend reversal event",
        "A bullish Supertrend flip, Ichimoku breakout or KAMA turn (any of the three).",
    ),
    "STRONG_REVERSAL": (
        "Strong combined reversal",
        "A lower-band Bollinger reversal, an RSI local trough, volume above its 20-day mean "
        "and a trend reversal event, all on the same day.",
    ),
}
# The instructor's comparison table: (label, family key)
INSTRUCTOR_TABLE = (
    ("Bollinger reversal", "BOLLINGER_LOWER_TOUCH:BULLISH"),
    ("RSI local trough", "RSI_LOCAL_TROUGH:BULLISH"),
    ("RSI trough + volume", "RSI_TROUGH_VOLUME:BULLISH"),
    ("KAMA bullish turn", "KAMA_TURN:BULLISH"),
    ("Supertrend bullish flip", "SUPERTREND_FLIP:BULLISH"),
    ("Ichimoku bullish breakout", "ICHIMOKU_BREAKOUT:BULLISH"),
    ("Trend reversal event", "TREND_REVERSAL:BULLISH"),
    ("Strong combined reversal", "STRONG_REVERSAL:BULLISH"),
)


@dataclass(frozen=True)
class Inputs:
    """Daily bars of the universe and XU100's close."""

    histories: dict[str, pd.DataFrame]
    benchmark: pd.Series


def load_inputs() -> Inputs:
    """The real data (``BIST_DATA_DIR``), loaded as ``study.scenario_3`` loads it."""
    histories = {}
    for ticker in load_universe()["ticker"]:
        try:
            histories[ticker] = snapshot.load_history(ticker)
        except DataUnavailableError:
            continue
    return Inputs(histories, snapshot.load_history("XU100")["Close"])


MAIN_COLUMNS = [
    "Family",
    "Events",
    "Evaluated",
    "Bounces",
    "Failures",
    "Bounce rate %",
    "Mean 5d %",
    "Median 5d %",
    "Mean strength %",
    "Directional 5d %",
    "After cost %",
    "Sample warning",
]


def _main_row(key: str, row: Mapping) -> dict:
    return {
        "Family": key,
        "Events": row["events"],
        "Evaluated": row["evaluated"],
        "Bounces": row["bounces"],
        "Failures": row["failures"],
        "Bounce rate %": row["bounce_rate_pct"],
        "Mean 5d %": row[f"mean_{PRIMARY}d_pct"],
        "Median 5d %": row[f"median_{PRIMARY}d_pct"],
        "Mean strength %": row["mean_strength_pct"],
        "Directional 5d %": row["directional_5d_pct"],
        "After cost %": row["directional_5d_after_cost_pct"],
        "Sample warning": row["sample_note"],
    }


def _focus(report: Report, summaries: Mapping[str, dict], rows: Sequence[tuple[str, str]]) -> None:
    """A small table of selected families: label, events, bounces, failures, rates."""
    out = []
    for label, key in rows:
        row = summaries.get(key)
        if row is None:
            out.append({"Event": label, "Family": key, "Evaluated": 0})
            continue
        out.append(
            {
                "Event": label,
                "Family": key,
                "Evaluated": row["evaluated"],
                "Success": row["bounces"],
                "Failure": row["failures"],
                "Success rate %": row["bounce_rate_pct"],
                "Mean 5d %": row[f"mean_{PRIMARY}d_pct"],
                "Median 5d %": row[f"median_{PRIMARY}d_pct"],
                "Mean strength %": row["mean_strength_pct"],
                "Sample warning": row["sample_note"],
            }
        )
    report.table(
        out,
        [
            "Event",
            "Family",
            "Evaluated",
            "Success",
            "Failure",
            "Success rate %",
            "Mean 5d %",
            "Median 5d %",
            "Mean strength %",
            "Sample warning",
        ],
    )


def _regime_rows(table: pd.DataFrame, column: str, labels: Sequence[str]) -> list[dict]:
    rows = []
    for key in dict.fromkeys(table["family"]):
        row: dict = {"Family": key}
        for label in labels:
            part = table[(table["family"] == key) & (table[column] == label)]
            found = family_summary(part) if len(part) else None
            row[f"n, {label}"] = found["evaluated"] if found else 0
            row[f"Bounce %, {label}"] = found["bounce_rate_pct"] if found else None
        rows.append(row)
    return rows


def _window_section(report: Report, inputs: Inputs, window: tuple, data_end: str) -> None:
    start, end = window_bounds(window, end=data_end)
    note = window_note(start, end)
    title = f"Window {window[2]}: {SHOWN} event counts ({start} to {end})"
    report.section(f"{title} — {note}" if note else title)
    if SHOWN not in inputs.histories:
        report.line(f"{SHOWN} is not in the price data.")
        report.line()
        return
    history = inputs.histories[SHOWN]
    frame = add_all_indicators(history[history.index <= pd.Timestamp(end)])
    close = frame["Close"].loc[pd.Timestamp(start) :]
    report.line(
        "Descriptive statistics only: how often each event occurred in the window. No "
        "forward return is measured, so no event is evaluated on the test period; the "
        "pre-registered test-period figures are quoted further down."
    )
    report.line()
    report.value("Daily bars", int(len(close)), f"{SHOWN} trading days in the window")
    if len(close) > 1:
        report.value(
            "Price change",
            _round((close.iloc[-1] / close.iloc[0] - 1) * 100),
            "percent from the first to the last close of the window (adjusted prices)",
        )
        report.value(
            "Daily volatility",
            _round((close / close.shift(1) - 1).std() * 100),
            "standard deviation of daily returns, percent",
        )
    counts = []
    for key, (kind, _event, _direction, mask) in family_masks(frame).items():
        counts.append(
            {
                "Family": key,
                "Kind": kind,
                "Events": int(mask[mask.index >= pd.Timestamp(start)].sum()),
            }
        )
    report.table(counts, ["Family", "Kind", "Events"])


def build(inputs: Inputs, *, preregistered: Mapping, test_numbers: Mapping) -> Report:
    """The Scenario 3 report from prices (discovery) and the recorded test run."""
    start, end = DISCOVERY
    data_end = str(inputs.benchmark.dropna().index.max().date())
    table, rejections = event_table(inputs, start=start, end=end)
    up_share = _unconditional_share(inputs, start=start, end=end)
    summaries = _summaries(table, up_share)
    shown = _summaries(table[table["ticker"] == SHOWN]) if len(table) else {}
    single = [k for k in summaries if table.loc[table["family"] == k, "kind"].iloc[0] == "single"]

    report = Report(
        "Scenario 3 — Technical reversal events",
        note=[
            "CSE-481 Engineering Economics, Scenario 3: what followed each technical reversal "
            "event historically, how often, and by how much? ASELS, the instructor's example, "
            "is shown separately.",
            EDUCATIONAL_NOTE,
            f"Every statistic is computed on the discovery period only ({start} to {end}). "
            "Test-period figures are quoted from the pre-registered run, not recomputed "
            "(K-064); the full results are in docs/results/2026-11-17-test-period.md. The "
            "instructor's three windows overlap the test period and only count events (K-094).",
            "An event is a historical observation to be tested, not a trading signal.",
        ],
    )

    report.section("Settings")
    report.value("Discovery period", f"{start} to {end}", "every statistic below is computed here")
    report.value("Test period", f"{TEST[0]} to {TEST[1]}", "run once; its numbers are only quoted")
    report.value("Data end", data_end, "last XU100 bar; the descriptive windows end here")
    report.value("Stocks", len(inputs.histories), "universe stocks with price data")
    report.value("Bollinger bands", "20, 2", "window and standard deviations")
    report.value(
        "RSI", "14, Wilder", f"trough below {RSI_TROUGH_LEVEL}, peak above {RSI_PEAK_LEVEL}"
    )
    report.value("KAMA", "10, 2, 30", "efficiency window, fast and slow constants")
    report.value("ATR and Supertrend", "10; 10, 3.0", "ATR period; Supertrend period, multiplier")
    report.value("Ichimoku", "9, 26, 52", "conversion, base and span periods")
    report.value("Volume", "20-day mean", "volume above it counts as a volume rise")
    report.value(
        "Support and resistance",
        f"pivot window {LEVEL_PIVOT_WINDOW}, tolerance {LEVEL_TOLERANCE * 100:g}%",
        "a level is known five days after its pivot",
    )
    report.value("Primary horizon", PRIMARY, "trading days; 1, 3 and 10 days are also reported")
    report.value(
        "Success",
        "5-day return in the event's direction > 0",
        "above 0 for a bullish event, below 0 for a bearish one",
    )
    report.value("Transaction cost", COST_PCT, "percent, subtracted from the directional return")
    report.value("In-sample share", TRAIN_RATIO * 100, "percent of the discovery days (70/30)")
    report.value("Small sample", SMALL_SAMPLE, "evaluated events below this carry a warning")
    report.value(
        "Regimes",
        "XU100 vs 200-day average; XU100 volatility",
        f"{VOLATILITY_DAYS}-day volatility above its {VOLATILITY_LOOKBACK}-day median is high",
    )

    report.section("Event definitions")
    for event in EVENT_TYPES:
        report.line(f"- {event}: {DEFINITIONS[event]}")
    for event, (label, text) in COMBINED.items():
        report.line(f"- {event} ({label}, the instructor's combined event): {text}")
    report.line(
        "Supertrend: the instructor's script produces no Supertrend values (K-023), so its "
        "own run reports no flips; this report uses the tool's implementation, which starts "
        "the bands on the first ATR day."
    )
    report.line()
    report.line(
        "Reversal strength: the best move in the event's direction within the next five "
        "days, from the event close. Directional 5-day return: the 5-day return, sign-flipped "
        "for bearish events; after cost: minus the 0.10% cost."
    )
    report.line()

    report.section("All event families, 5-day outcome (discovery)")
    report.line(
        "Pooled across the stocks. Events: days on which the event occurred; evaluated: "
        "those with five later bars inside discovery. Bounces and failures add up to the "
        "evaluated events. Mean and median 5d are raw returns; directional 5d counts them "
        "in the event's direction."
    )
    report.line()
    report.table([_main_row(k, r) for k, r in summaries.items()], MAIN_COLUMNS)
    report.value(
        "Unconditional share of positive 5-day returns",
        up_share,
        "percent of all stock-days in discovery; the market rose, so this is the yardstick "
        "for bullish bounce rates rather than 50%",
    )

    report.section("Forward return distribution (discovery)")
    report.line(
        "Mean and median raw forward return at each horizon, and the spread of the 5-day "
        "return (10th to 90th percentile). When mean and median differ much, a few large "
        "moves drive the mean."
    )
    report.line()
    report.table(
        [
            {
                "Family": key,
                **{f"Mean {h}d %": row[f"mean_{h}d_pct"] for h in HORIZONS},
                **{f"Median {h}d %": row[f"median_{h}d_pct"] for h in HORIZONS},
                "P10 5d %": row["p10_5d_pct"],
                "P25 5d %": row["p25_5d_pct"],
                "P75 5d %": row["p75_5d_pct"],
                "P90 5d %": row["p90_5d_pct"],
            }
            for key, row in summaries.items()
        ],
        [
            "Family",
            *(f"Mean {h}d %" for h in HORIZONS),
            *(f"Median {h}d %" for h in HORIZONS),
            "P10 5d %",
            "P25 5d %",
            "P75 5d %",
            "P90 5d %",
        ],
    )

    report.section("Bollinger band touches (discovery)")
    report.line(
        "Lower band: a close back above the band after one at or below it; success is a "
        "bounce. Upper band: the mirror image. Middle band: a test of the 20-day mean after "
        "five closes on one side; success is continuation of that trend, failure a rejection."
    )
    report.line()
    _focus(
        report,
        summaries,
        (
            ("Lower-band reversal", "BOLLINGER_LOWER_TOUCH:BULLISH"),
            ("Middle-band test from above", "BOLLINGER_MIDDLE_TEST:BULLISH"),
            ("Middle-band test from below", "BOLLINGER_MIDDLE_TEST:BEARISH"),
            ("Upper-band reversal", "BOLLINGER_UPPER_TOUCH:BEARISH"),
        ),
    )

    report.section("RSI troughs and peaks (discovery)")
    _focus(
        report,
        summaries,
        (
            (f"RSI trough below {RSI_TROUGH_LEVEL}", "RSI_LOCAL_TROUGH:BULLISH"),
            (f"RSI peak above {RSI_PEAK_LEVEL}", "RSI_LOCAL_PEAK:BEARISH"),
            ("RSI trough + volume", "RSI_TROUGH_VOLUME:BULLISH"),
        ),
    )

    report.section("Supertrend flips: continuation (discovery)")
    report.line(
        "Success here is continuation: the 5-day return goes the way of the new Supertrend "
        "direction."
    )
    report.line()
    _focus(
        report,
        summaries,
        (
            ("Flip to bullish", "SUPERTREND_FLIP:BULLISH"),
            ("Flip to bearish", "SUPERTREND_FLIP:BEARISH"),
        ),
    )

    report.section("KAMA turns (discovery)")
    report.line(
        "A KAMA turn is a change of sign of the one-day KAMA slope. A price cross (the close "
        "crossing KAMA) is not a separate event: KAMA moves a share of the gap between the "
        "close and its previous value, so the slope has the sign of the close minus the "
        "previous KAMA, and a cross and a turn fall on almost the same days."
    )
    report.line()
    _focus(
        report,
        summaries,
        (
            ("Slope turns up", "KAMA_TURN:BULLISH"),
            ("Slope turns down", "KAMA_TURN:BEARISH"),
        ),
    )

    report.section("Ichimoku breakouts and rejections (discovery)")
    report.line(
        "A rejection is a breakout followed, within five days, by a close back at or inside "
        "the cloud. Rejections are counted on the evaluated breakouts."
    )
    report.line()
    _focus(
        report,
        summaries,
        (
            ("Breakout above the cloud", "ICHIMOKU_BREAKOUT:BULLISH"),
            ("Breakout below the cloud", "ICHIMOKU_BREAKOUT:BEARISH"),
        ),
    )
    for direction, label in (("BULLISH", "above"), ("BEARISH", "below")):
        evaluated = summaries.get(f"ICHIMOKU_BREAKOUT:{direction}", {}).get("evaluated", 0)
        report.value(
            f"Rejections of breakouts {label} the cloud",
            rejections[direction],
            f"of {evaluated:,} evaluated breakouts, back at or inside the cloud within 5 days",
        )

    report.section("Regimes: XU100 trend and volatility (discovery)")
    report.line(
        "Bounce rate (5-day success) by the regime on the event day: XU100 above or below "
        f"its 200-day average, and XU100's {VOLATILITY_DAYS}-day volatility above (high) or "
        f"below (low) its trailing {VOLATILITY_LOOKBACK}-day median. Untested: no cell carries "
        "a p-value; regime stability means the bounce rate stays on the same side of the "
        "yardstick in both regimes. Events on days whose regime is not yet known (fewer than "
        f"200 XU100 closes, or fewer than {VOLATILITY_DAYS + VOLATILITY_LOOKBACK} for the "
        "volatility regime; the price history starts in January 2020) are left out of the "
        "tables and counted below."
    )
    report.line()
    if len(table):
        rows = _regime_rows(table, "trend_regime", [ABOVE, BELOW])
        report.table(rows, list(rows[0].keys()))
        report.value(
            "Events with an unknown trend regime",
            int((table["trend_regime"] == UNKNOWN).sum()),
            f"of {len(table):,} events; left out of the table above",
        )
        rows = _regime_rows(table, "volatility_regime", ["high", "low"])
        report.table(rows, list(rows[0].keys()))
        report.value(
            "Events with an unknown volatility regime",
            int((table["volatility_regime"] == UNKNOWN).sum()),
            f"of {len(table):,} events; left out of the table above",
        )

    report.section(f"Single and combined events: {SHOWN} and all stocks (discovery)")
    report.line(
        "The instructor's comparison table. Adding filters makes an event rarer; it does not "
        "by itself make what followed it different, and the strong combined event is too rare "
        "to judge on one stock."
    )
    report.line()
    combined_rows = []
    for label, key in INSTRUCTOR_TABLE:
        mine, everyone = shown.get(key), summaries.get(key)
        combined_rows.append(
            {
                "Event": label,
                f"{SHOWN} evaluated": mine["evaluated"] if mine else 0,
                f"{SHOWN} success %": mine["bounce_rate_pct"] if mine else None,
                f"{SHOWN} mean 5d %": mine[f"mean_{PRIMARY}d_pct"] if mine else None,
                f"{SHOWN} median 5d %": mine[f"median_{PRIMARY}d_pct"] if mine else None,
                f"{SHOWN} warning": (mine["sample_note"] if mine else sample_note(0)),
                "All evaluated": everyone["evaluated"] if everyone else 0,
                "All success %": everyone["bounce_rate_pct"] if everyone else None,
                "All mean 5d %": everyone[f"mean_{PRIMARY}d_pct"] if everyone else None,
                "All warning": everyone["sample_note"] if everyone else sample_note(0),
            }
        )
    report.table(combined_rows, list(combined_rows[0].keys()))

    report.section("Out-of-sample split (70/30 inside discovery)")
    report.line(
        "The instructor's time split: events before the first day of the last 30% of the "
        "discovery bars are in-sample, the rest out-of-sample. Stable: both parts on the same "
        "side of 50%. 50% is the instructor's reading, not the right yardstick: the market "
        f"drifted up ({up_share}% of all 5-day returns were positive), so bullish families "
        "tend to sit above 50% and bearish ones below it whatever the event. A 5-day window "
        "of a late in-sample event can reach into the out-of-sample part."
    )
    report.line()
    split_rows = []
    for key in summaries:
        part = table[table["family"] == key]
        first = family_summary(part[part["split"] == IN_SAMPLE])
        second = family_summary(part[part["split"] == OUT_OF_SAMPLE])
        both = first["bounce_rate_pct"], second["bounce_rate_pct"]
        split_rows.append(
            {
                "Family": key,
                "In-sample n": first["evaluated"],
                "In-sample bounce rate %": both[0],
                "In-sample after cost %": first["directional_5d_after_cost_pct"],
                "Out-of-sample n": second["evaluated"],
                "Out-of-sample bounce rate %": both[1],
                "Out-of-sample after cost %": second["directional_5d_after_cost_pct"],
                "Stable": None if None in both else (both[0] > 50) == (both[1] > 50),
                "Sample warning": second["sample_note"],
            }
        )
    report.table(split_rows, list(split_rows[0].keys()) if split_rows else ["Family"])
    unstable = [r["Family"] for r in split_rows if r["Stable"] is False]
    report.value(
        "Families that changed side of 50%",
        len(unstable),
        f"of {len(split_rows)}: " + (", ".join(unstable) or "none"),
    )

    report.section("Sign tests against chance (discovery)")
    tested = [k for k, r in summaries.items() if r["p_value"] is not None]
    passed = [(k, summaries[k]) for k in tested if summaries[k]["p_value"] < ALPHA]
    report.line(
        "Exact two-sided binomial test of each family's bounce rate against the unconditional "
        f"share of 5-day moves in its direction: {up_share}% for bullish families (positive "
        "returns) and its complement for bearish ones. 50% would be the wrong yardstick: the "
        "market rose over discovery, so a bullish label alone starts above 50% and a bearish "
        "one below. Events of different stocks fall on the same days, so the p-values are "
        "optimistic."
    )
    report.line()
    report.value("Families tested", len(tested), "single and combined families")
    report.value(
        "Expected to pass by chance", round(len(tested) * ALPHA, 1), "at 5%, if none had an effect"
    )
    report.value("Passing at 5%", len(passed), "bounce rate differs from the yardstick")
    for key, row in passed:
        side = "above" if row["bounce_rate_pct"] > row["yardstick_pct"] else "below"
        report.line(
            f"- {key}: bounce rate {row['bounce_rate_pct']}%, {side} the yardstick of "
            f"{row['yardstick_pct']}%, on {row['evaluated']:,} events, p = "
            f"{format_p(row['p_value'])}, directional 5d after cost "
            f"{row['directional_5d_after_cost_pct']}%."
        )
    below = sum(r["bounce_rate_pct"] < r["yardstick_pct"] for _, r in passed)
    if passed:
        report.line(
            f"- {below} of the {len(passed)} passes lie below the yardstick: after those events "
            "a move in the event's direction was rarer than on an ordinary day."
        )
    report.line(f"- {sign_test_wording(len(passed), len(tested))}")
    report.line()

    report.section("Pre-registered event study on the discovery period")
    report.line(
        "The same numbers from the pre-registered runner (study.scenario_3 / "
        "scenarios.event_study) on the current data; they must equal this report's single "
        "families."
    )
    report.line()
    same = True
    check_rows = []
    for key in single:
        theirs = preregistered.get(key, {})
        ours = summaries[key]
        match = (
            theirs.get("events") == ours["events"]
            and theirs.get("bounce_rate_5d_pct") == ours["bounce_rate_pct"]
            and theirs.get("mean_5d_return_pct") == ours[f"mean_{PRIMARY}d_pct"]
        )
        same &= match
        check_rows.append(
            {
                "Family": key,
                "Events": theirs.get("events"),
                "Bounce rate %": theirs.get("bounce_rate_5d_pct"),
                "Mean 5d %": theirs.get("mean_5d_return_pct"),
                "Sample warning": theirs.get("sample_warning") or "",
            }
        )
    report.table(check_rows, ["Family", "Events", "Bounce rate %", "Mean 5d %", "Sample warning"])
    report.value("Matches this report's single families", same, "events, bounce rate and mean 5d")

    for window in WINDOWS:
        _window_section(report, inputs, window, data_end)

    report.section("Test period (quoted from the pre-registered run)")
    numbers = test_numbers.get("numbers") or {}
    if test_numbers.get("source"):
        period = test_numbers.get("period") or (None, None)
        report.line(
            f"Quoted from {test_numbers['source']} ({period[0]} to {period[1]}), the one "
            "pre-registered test run; nothing here is recomputed (K-064). The discovery "
            "column is this report's. A family 'crossed 50%' when its bounce rate is on "
            "different sides of 50% in the two periods; as in the results document, 50% is not "
            "the right yardstick when the market drifts, so a crossing can reflect a change of "
            "drift between the periods rather than of the event. Combined families were not "
            "part of the run."
        )
        report.line()
        quoted = []
        for key, row in numbers.items():
            before = summaries.get(key, {}).get("bounce_rate_pct")
            after = row.get("bounce_rate_5d_pct")
            quoted.append(
                {
                    "Family": key,
                    "Test events": row.get("events"),
                    "Test evaluated": row.get("evaluated_5d"),
                    "Test bounce rate %": after,
                    "Test mean 5d %": row.get("mean_5d_return_pct"),
                    "Test median 5d %": row.get("median_5d_return_pct"),
                    "Discovery bounce rate %": before,
                    "Crossed 50%": None
                    if before is None or after is None
                    else (before > 50) != (after > 50),
                    "Sample warning": sample_note(int(row.get("evaluated_5d") or 0)),
                }
            )
        report.table(quoted, list(quoted[0].keys()) if quoted else ["Family"])
        crossed = [r["Family"] for r in quoted if r["Crossed 50%"]]
        report.value(
            "Families that crossed 50%",
            len(crossed),
            f"of {len(quoted)} quoted: " + (", ".join(crossed) or "none"),
        )
    else:
        report.line(TEST_RESULTS_POINTER + " (the recorded run file was not found).")
        report.line()

    report.section("Interpretation and limits")
    report.line(
        f"- {len(passed)} of {len(tested)} families have a bounce rate that differs from the "
        f"unconditional share at 5%, against {len(tested) * ALPHA:.1f} expected by chance; "
        "the shared days make that comparison generous."
    )
    report.line(
        f"- {len(unstable)} of {len(split_rows)} families changed side of 50% between the "
        "first 70% and the last 30% of discovery."
    )
    report.line(
        "- The directional return after a 0.10% cost is the size that matters; a bounce rate "
        "above 50% with a near-zero directional return describes frequent small moves."
    )
    report.line(
        "- Combined events are rare: the strong combined reversal carries a small-sample "
        "warning, so no conclusion is drawn from it. Regime cells are untested; the windows "
        "count events and evaluate none (K-094)."
    )
    report.line(
        "- The sign tests in section 13 count a zero return as a success (no tie handling), "
        "which tilts the bearish test slightly toward a pass."
    )
    return report


def generate(out_dir: Path) -> Path:
    """Write the report from the real data and the recorded test run."""
    inputs = load_inputs()
    report = build(
        inputs,
        preregistered=scenarios.event_study(
            inputs.histories, inputs.benchmark, start=DISCOVERY[0], end=DISCOVERY[1]
        ),
        test_numbers=test_period_numbers(3),
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILENAME
    path.write_text(report.render(), encoding="utf-8", newline="\n")
    return path

"""Scenario 2 report: weekday and multi-day patterns (EC-033, design 4.6).

The patterns are those of ``tools/calendar_patterns.py`` (the instructor's Scenario 2
script, with one deliberate difference, K-014: a condition reads only days before the
measured outcome; the script's own Mon-Wed down / Thu-Fri up pattern makes its "return
after the pattern" positive by construction, so only its count is shown). Every pattern
is tested on the discovery period for each of the 30 stocks and for each sector (an
equal-weight index of the peer group); THYAO, the instructor's stock, is shown
separately. Test-period figures are quoted from the recorded run (K-064), including the
patterns that passed in discovery and lost their sign in the test period; the
instructor's three windows are descriptive (K-094).

    uv run python -m bist_harness.reports 2
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from bist_harness.backtest import scenarios
from bist_harness.backtest.periods import DISCOVERY, TEST
from bist_harness.data import peers, snapshot
from bist_harness.data.peers import PeerGroup
from bist_harness.errors import DataUnavailableError
from bist_harness.reports._calendar import (
    UNKNOWN,
    _numbers,
    _regime_rows,
    _weekday_regime_rows,
    chance_wording,
    condition_counts,
    evaluate,
    kept_out_of_sample,
    lost_out_of_sample,
    multiple_testing,
    regime_units,
    sector_frame,
    weekday_rows,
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
from bist_harness.tools.calendar_patterns import (
    ALPHA,
    DEFINITIONS,
    LARGE_DROP_SIGMAS,
    PATTERNS,
    PERMUTATIONS,
    SEED,
    TRAIN_RATIO,
    TRANSACTION_COST,
    VOLATILITY_WINDOW,
    prepare,
)
from bist_harness.universe import load_universe

FILENAME = "scenario-2-weekday-patterns.md"
SHOWN = "THYAO"  # the instructor's stock


@dataclass(frozen=True)
class Inputs:
    """Daily bars of the universe, closes of every peer-group member, the groups, XU100."""

    histories: dict[str, pd.DataFrame]  # universe ticker -> OHLCV
    closes: dict[str, pd.Series]  # every peer-group member with data
    groups: dict[str, PeerGroup]  # universe ticker -> its peer group
    benchmark: pd.Series


def load_inputs() -> Inputs:
    """The real data (``BIST_DATA_DIR``), loaded as ``study.scenario_2`` loads it."""
    histories: dict[str, pd.DataFrame] = {}
    closes: dict[str, pd.Series] = {}
    groups: dict[str, PeerGroup] = {}
    for ticker in load_universe()["ticker"]:
        try:
            histories[ticker] = snapshot.load_history(ticker)
        except DataUnavailableError:
            pass
        group = peers.peer_group_of(ticker)
        groups[ticker] = group
        for member in group.members:
            if member in closes:
                continue
            try:
                closes[member] = snapshot.load_history(member)["Close"]
            except DataUnavailableError:
                continue
    return Inputs(histories, closes, groups, snapshot.load_history("XU100")["Close"])


def _groups_in_order(groups: Mapping[str, PeerGroup]) -> list[PeerGroup]:
    seen: dict[str, PeerGroup] = {}
    for group in groups.values():
        seen.setdefault(group.name, group)
    return list(seen.values())


WEEKDAY_COLUMNS = [
    "Weekday",
    "Observations",
    "Average %",
    "Median %",
    "Std dev %",
    "Positive rate %",
]


def _flags(result: Mapping) -> str:
    return ", ".join(result.get("interpretation_flags") or []) or "-"


def _pattern_row(pattern: str, result: Mapping) -> dict:
    numbers = _numbers(result, pattern)
    train, test = result.get("train") or {}, result.get("test") or {}
    if pattern == "WEEKDAY_MEANS":
        return {
            "Pattern": pattern,
            "Occurrences": result.get("occurrences"),
            "Conditional mean %": None,
            "Conditional median %": None,
            "Positive rate %": None,
            "Unconditional mean %": None,
            "Edge (pp)": numbers["edge_pct"],
            "After cost %": result.get("mean_after_cost_pct"),
            "In-sample (70%)": train.get("best_day"),
            "Out-of-sample (30%)": test.get("best_day"),
            "p": format_p(result.get("p_value")),
            "Bonferroni p": format_p(result.get("p_value_bonferroni")),
            "Flags": _flags(result),
        }
    signed = pattern == "END_OF_WEEK_CONTINUATION"
    return {
        "Pattern": pattern,
        "Occurrences": result.get("occurrences"),
        "Conditional mean %": result.get("conditional_mean_return_pct"),
        "Conditional median %": result.get("conditional_median_return_pct"),
        "Positive rate %": result.get("positive_rate_pct"),
        "Unconditional mean %": result.get("unconditional_mean_return_pct"),
        "Edge (pp)": numbers["edge_pct"],
        "After cost %": result.get("mean_after_cost_pct"),
        "In-sample (70%)": scenarios._round(scenarios._edge(train, signed))
        if train.get("conditional_mean_return_pct") is not None
        else None,
        "Out-of-sample (30%)": scenarios._round(scenarios._edge(test, signed))
        if test.get("conditional_mean_return_pct") is not None
        else None,
        "p": format_p(result.get("p_value")),
        "Bonferroni p": format_p(result.get("p_value_bonferroni")),
        "Flags": _flags(result),
    }


PATTERN_COLUMNS = [
    "Pattern",
    "Occurrences",
    "Conditional mean %",
    "Conditional median %",
    "Positive rate %",
    "Unconditional mean %",
    "Edge (pp)",
    "After cost %",
    "In-sample (70%)",
    "Out-of-sample (30%)",
    "p",
    "Bonferroni p",
    "Flags",
]


def _passes(results: Mapping[str, Mapping[str, Mapping]], pattern: str) -> tuple[int, int]:
    before = after = 0
    for result in results.values():
        found = result[pattern]
        if found.get("p_value") is not None and found["p_value"] < ALPHA:
            before += 1
        if found.get("p_value_bonferroni") is not None and found["p_value_bonferroni"] < ALPHA:
            after += 1
    return before, after


def _family_rows(results: Mapping[str, Mapping[str, Mapping]]) -> list[dict]:
    """One row per pattern across the stocks (or sectors) of ``results``."""
    count = len(results)
    rows = []
    for pattern in PATTERNS:
        edges = [_numbers(r[pattern], pattern)["edge_pct"] for r in results.values()]
        edges = [e for e in edges if e is not None]
        costs = [r[pattern].get("mean_after_cost_pct") for r in results.values()]
        before, after = _passes(results, pattern)
        rows.append(
            {
                "Pattern": pattern,
                "Tested": count,
                "Pass at 5%": before,
                "Expected by chance": round(count * ALPHA, 2),
                "Pass after correction": after,
                "Expected after correction": round(count * ALPHA / len(PATTERNS), 2),
                "Median edge (pp)": round(float(np.median(edges)), 3) if edges else None,
                "Positive edge": sum(e > 0 for e in edges),
                "Positive after cost": sum(c is not None and c > 0 for c in costs),
                "Unstable 70/30": sum(
                    "UNSTABLE_OUT_OF_SAMPLE" in (r[pattern].get("interpretation_flags") or [])
                    for r in results.values()
                ),
            }
        )
    return rows


FAMILY_COLUMNS = [
    "Pattern",
    "Tested",
    "Pass at 5%",
    "Expected by chance",
    "Pass after correction",
    "Expected after correction",
    "Median edge (pp)",
    "Positive edge",
    "Positive after cost",
    "Unstable 70/30",
]


def _cell(result: Mapping, pattern: str) -> str:
    numbers = _numbers(result, pattern)
    edge, adjusted = numbers["edge_pct"], result.get("p_value_bonferroni")
    if edge is None:
        return "n/a"
    mark = "*" if adjusted is not None and adjusted < ALPHA else ""
    return f"{edge:+.2f} ({format_p(adjusted)}){mark}"


def _grid(results: Mapping[str, Mapping[str, Mapping]], names: Mapping[str, str]) -> list[dict]:
    rows = []
    for key in sorted(results):
        row = {"Name": key, "Group": names.get(key, "")}
        row.update({pattern: _cell(results[key][pattern], pattern) for pattern in PATTERNS})
        rows.append(row)
    return rows


def _discovery_table(rows: Sequence[Mapping], *, lost: bool) -> list[dict]:
    return [
        {
            "Ticker": r["ticker"],
            "Pattern": r["pattern"],
            "Passed in discovery": r["level"],
            "Discovery edge (pp)": r["discovery_edge_pct"],
            "Discovery p": format_p(r["discovery_p"]),
            "Discovery Bonferroni p": format_p(r["discovery_p_bonferroni"]),
            "Test edge (pp)": r["test_edge_pct"],
            "Status": r["status"]
            if lost
            else ("supported" if r["supported"] else "same sign, not supported"),
            "Pre-registered": r["preregistered"],
        }
        for r in rows
    ]


DISCOVERY_TABLE_COLUMNS = [
    "Ticker",
    "Pattern",
    "Passed in discovery",
    "Discovery edge (pp)",
    "Discovery p",
    "Discovery Bonferroni p",
    "Test edge (pp)",
    "Status",
    "Pre-registered",
]


def _window_section(report: Report, inputs: Inputs, window: tuple, data_end: str) -> None:
    start, end = window_bounds(window, end=data_end)
    note = window_note(start, end)
    title = f"Window {window[2]}: {SHOWN} weekday statistics ({start} to {end})"
    report.section(f"{title} — {note}" if note else title)
    if SHOWN not in inputs.histories:
        report.line(f"{SHOWN} is not in the price data.")
        report.line()
        return
    full = prepare(inputs.histories[SHOWN][inputs.histories[SHOWN].index <= pd.Timestamp(end)])
    prepared = full.loc[pd.Timestamp(start) :]
    report.line(
        f"Descriptive statistics only: {SHOWN}'s mean daily return by weekday in the window "
        "and how often each pattern's condition occurred. This is not a pre-registered "
        "test: no p-value, no edge and no outcome after a pattern is computed here; the "
        "pre-registered test-period result is quoted further down."
    )
    report.line()
    report.value("Daily observations", int(len(prepared)), "daily returns in the window")
    report.table(weekday_rows(prepared), WEEKDAY_COLUMNS)
    counts = condition_counts(prepared, full)
    report.value("Complete weeks", counts["complete_weeks"], "weeks with all five trading days")
    report.value(
        "Weeks with Monday down",
        counts["monday_down_weeks"],
        "condition of MON_WEAK_FRI_STRONG; Friday's outcome is not measured here",
    )
    report.value(
        "Weeks with Monday to Wednesday down",
        counts["three_down_weeks"],
        "condition of THREE_DOWN_TWO_UP",
    )
    report.value(
        "Weeks matching the instructor's full pattern",
        counts["instructor_full_pattern_weeks"],
        "Mon, Tue, Wed down and Thu, Fri up: a count only (K-014)",
    )
    report.value(
        "Large-drop days",
        counts["large_drop_days"],
        f"daily return below −{LARGE_DROP_SIGMAS:g} standard deviations of the previous "
        f"{VOLATILITY_WINDOW} returns",
    )


def build(inputs: Inputs, *, preregistered: Mapping, test_numbers: Mapping) -> Report:
    """The Scenario 2 report from prices (discovery) and the recorded test run."""
    start, end = DISCOVERY
    data_end = str(inputs.benchmark.dropna().index.max().date())
    stock_results = {t: evaluate(h, start=start, end=end) for t, h in inputs.histories.items()}
    groups = _groups_in_order(inputs.groups)
    sector_results = {}
    for group in groups:
        frame = sector_frame(inputs.closes, group)
        if frame is not None and len(frame):
            sector_results[group.name] = evaluate(frame, start=start, end=end)
    sector_of = {t: g.name for t, g in inputs.groups.items()}
    members = {g.name: ", ".join(m for m in g.members if m in inputs.closes) for g in groups}

    report = Report(
        "Scenario 2 — Weekday and multi-day patterns",
        note=[
            "CSE-481 Engineering Economics, Scenario 2: do weekday and multi-day return "
            "patterns hold beyond chance, after a transaction cost and out of sample, for the "
            "30 stocks and their sectors? THYAO, the instructor's example, is shown separately.",
            EDUCATIONAL_NOTE,
            f"Every pattern is tested on the discovery period only ({start} to {end}). "
            "Test-period figures are quoted from the pre-registered run, not recomputed "
            "(K-064); the full results are in docs/results/2026-11-17-test-period.md. The "
            "instructor's three windows overlap the test period and are descriptive (K-094).",
            "A calendar pattern describes past returns; this report does not treat one as a "
            "trading signal.",
        ],
    )

    report.section("Settings")
    report.value("Discovery period", f"{start} to {end}", "every pattern below is tested here")
    report.value("Test period", f"{TEST[0]} to {TEST[1]}", "run once; its numbers are only quoted")
    report.value("Data end", data_end, "last XU100 bar; the descriptive windows end here")
    report.value("Patterns", len(PATTERNS), "the pre-registered family, tested together")
    report.value("Stocks", len(inputs.histories), "universe stocks with price data")
    report.value("Sectors", len(sector_results), "peer groups, each as an equal-weight index")
    report.value(
        "Transaction cost", TRANSACTION_COST * 100, "percent, subtracted once from each outcome"
    )
    report.value(
        "In-sample share", TRAIN_RATIO * 100, "percent of the days for the instructor's split"
    )
    report.value("Permutations", PERMUTATIONS, f"shuffles of the outcomes, seed {SEED}")
    report.value("Significance level", ALPHA, "two-sided, before and after the correction")
    report.value(
        "Bonferroni factor", len(PATTERNS), "p-values are multiplied by the number of patterns"
    )
    report.value(
        "Market regime",
        "XU100 vs its 200-day average",
        "label of the last XU100 bar before a unit starts",
    )

    report.section("Patterns and how to read them")
    for pattern in PATTERNS:
        report.line(f"- {pattern}: {DEFINITIONS[pattern]}")
    report.line(
        "Difference from the instructor's script (K-014): the script defines its pattern as "
        "Mon, Tue, Wed down **and** Thu, Fri up, then reports the Thu-Fri return of those "
        "weeks as the return after the pattern. That return is positive by construction "
        "(its positive rate is always 100%). Here a condition reads only days before the "
        "outcome; the script's full-pattern weeks are only counted."
    )
    report.line()
    report.line(
        "- Edge: what the pattern claims, the conditional mean minus the mean of all units "
        "(for the direction pattern, the mean in the week's direction; for weekdays, the "
        "best weekday's mean minus the all-days mean)."
    )
    report.line(
        "- Positive rate measures frequency, not size: small gains and large losses can give "
        "a high positive rate with a negative mean. Read it with the event count: 1 of 1 and "
        "100 of 100 are both 100%, with very different evidence."
    )
    report.line("- Mean and median: when they differ much, a few extreme days drive the mean.")
    report.line(
        "- Random comparison: the p-value shuffles the outcomes against the conditions "
        f"{PERMUTATIONS:,} times and asks how often a random assignment looks at least as "
        "strong. The all-units mean is the unconditional comparison."
    )
    report.line(
        "- After cost: the conditional mean minus a 0.10% cost, as in the instructor's "
        "script. In-sample and out-of-sample: the first 70% and the last 30% of the "
        "discovery days (the instructor's split)."
    )

    report.section(f"{SHOWN} weekday statistics (discovery)")
    report.line(
        f"{SHOWN}'s calendar results were seen before the protocol was written, so its rows "
        "are not pre-registered; it is shown because it is the instructor's example."
    )
    report.line()
    if SHOWN in inputs.histories:
        history = inputs.histories[SHOWN]
        prepared = prepare(history[history.index <= pd.Timestamp(end)]).loc[pd.Timestamp(start) :]
        report.value("Daily observations", int(len(prepared)), "daily returns in discovery")
        report.table(weekday_rows(prepared), WEEKDAY_COLUMNS)
        report.line(
            "A positive weekday average is not a rule: when the standard deviation is ten "
            "times the average, single days vary far more than the weekday effect."
        )
        report.line()

        report.section(f"{SHOWN} patterns (discovery)")
        results = stock_results[SHOWN]
        report.table([_pattern_row(p, results[p]) for p in PATTERNS], PATTERN_COLUMNS)
        three = results["THREE_DOWN_TWO_UP"]
        report.value(
            "Instructor's full-pattern weeks",
            three.get("instructor_full_pattern_count"),
            "Mon, Tue, Wed down and Thu, Fri up; counted, not used as an outcome (K-014)",
        )
        report.value(
            "THREE_DOWN_TWO_UP occurrences",
            three.get("occurrences"),
            "weeks with Mon to Wed down; their Thu-Fri return is the outcome",
        )
        report.line(
            "In-sample and out-of-sample columns show the edge (pp) of each part; for "
            "weekdays, the best weekday of each part. A sign change between them is flagged "
            "UNSTABLE_OUT_OF_SAMPLE."
        )
        report.line()
    else:
        report.line(f"{SHOWN} is not in the price data.")
        report.line()
        report.section(f"{SHOWN} patterns (discovery)")
        report.line(f"{SHOWN} is not in the price data.")
        report.line()

    for window in WINDOWS:
        _window_section(report, inputs, window, data_end)

    report.section("Thirty stocks (discovery)")
    report.line(
        "Each pattern tested on each stock. 'Expected by chance' is the number of stocks "
        "that would pass if no pattern had any effect: 5% of the stocks before the "
        "correction and 1% after it. Positive after cost: stocks whose conditional mean "
        "minus the 0.10% cost is above 0. Unstable 70/30: the edge changes sign between the "
        "first 70% and the last 30% of discovery."
    )
    report.line()
    report.table(_family_rows(stock_results), FAMILY_COLUMNS)
    report.line(
        "Per stock: edge in percentage points and, in brackets, the Bonferroni p-value; "
        "an asterisk marks a pass after the correction."
    )
    report.line()
    report.table(_grid(stock_results, sector_of), ["Name", "Group", *PATTERNS])
    ours = scenarios.pattern_counts(
        [
            {"pattern": p, "discovery": _numbers(r[p], p)}
            for r in stock_results.values()
            for p in PATTERNS
        ],
        stocks=len(stock_results),
    )
    report.value(
        "Matches the pre-registered runner",
        ours == preregistered.get("counts"),
        "the pass counts equal scenarios.calendar_study on the current data",
    )
    recorded = test_numbers.get("numbers") or {}
    if recorded.get("counts"):
        report.value(
            "Matches the recorded run's discovery half",
            ours == recorded["counts"],
            "the pass counts equal those in the pre-registered run's file",
        )

    report.section("Sectors (discovery)")
    report.line(
        "Each sector is an equal-weight index of its peer group (universe and reference "
        "stocks with data): each day the mean daily return of the members that traded that "
        "day and the day before. The same patterns and tests as for the stocks."
    )
    report.line()
    report.table(_family_rows(sector_results), FAMILY_COLUMNS)
    report.table(_grid(sector_results, members), ["Name", "Group", *PATTERNS])

    counted = multiple_testing(stocks=len(stock_results), sectors=len(sector_results))
    passes_before = sum(
        _passes(stock_results, p)[0] + _passes(sector_results, p)[0] for p in PATTERNS
    )
    passes_after = sum(
        _passes(stock_results, p)[1] + _passes(sector_results, p)[1] for p in PATTERNS
    )
    report.section("Multiple testing")
    report.value(
        "Pattern tests",
        counted["tests"],
        f"{len(PATTERNS)} patterns × ({len(stock_results)} stocks + {len(sector_results)} sectors)",
    )
    report.value(
        "Expected passes at 5% by chance",
        round(counted["expected_before"], 1),
        "if no pattern had any effect",
    )
    report.value("Observed passes at 5%", passes_before, "before the correction")
    report.value(
        "Expected passes after the correction",
        round(counted["expected_after"], 1),
        "Bonferroni over the five patterns of each stock or sector",
    )
    report.value("Observed passes after the correction", passes_after, "stocks and sectors")
    report.line(
        f"Before the correction the observed passes are "
        f"{chance_wording(passes_before, counted['expected_before'])}; after it they are "
        f"{chance_wording(passes_after, counted['expected_after'])}."
    )
    report.line()
    report.line(
        f"{counted['tests']} pattern tests were tried. If none of the patterns had any "
        f"effect, about {counted['expected_before']:.1f} would pass at 5% by chance alone, "
        f"and about {counted['expected_after']:.1f} after the correction. The tests are not "
        "independent: stocks share market days and each sector index contains stocks tested "
        "on their own, so passes cluster and the chance numbers are only a yardstick. The "
        "instructor's windows and THYAO's separate table add no tests; they are descriptive."
    )
    report.line()

    report.section("Market regime breakdown (discovery)")
    report.line(
        "Units of the four conditional patterns pooled across the stocks, split by the XU100 "
        "regime known before the unit starts (week patterns: the last bar before Monday; the "
        "large-drop pattern: the drop day). Untested: no cell carries a p-value, and the two "
        "regimes have different lengths. Edge: conditional mean minus the mean of all units "
        "of that regime (the direction pattern: its signed mean). Percent per unit."
    )
    report.line()
    units = regime_units(inputs.histories, inputs.benchmark, start=start, end=end)
    report.table(
        _regime_rows(units),
        ["Pattern", "Regime", "Occurrences", "Mean outcome %", "All units mean %", "Edge (pp)"],
    )
    report.value(
        "Units with an unknown regime",
        int((units["regime"] == UNKNOWN).sum()),
        f"of {len(units):,} units: fewer than 200 XU100 closes before them (the price history "
        "starts in January 2020); left out of the table above",
    )
    report.line("Weekday means by regime (the regime of the previous XU100 bar), pooled:")
    report.line()
    weekday_regime, unknown_days = _weekday_regime_rows(
        inputs.histories, inputs.benchmark, start=start, end=end
    )
    report.table(weekday_regime, list(weekday_regime[0].keys()))
    report.value(
        "Stock-days with an unknown regime",
        unknown_days,
        "the 200-day warm-up of XU100; left out of the table above",
    )

    report.section("Test period (quoted from the pre-registered run)")
    if test_numbers.get("source"):
        period = test_numbers.get("period") or (None, None)
        report.line(
            f"Quoted from {test_numbers['source']} ({period[0]} to {period[1]}), the one "
            "pre-registered test run; nothing here is recomputed (K-064). A pattern is "
            "supported for a stock only if it passed after the correction in discovery and "
            "its edge kept the same sign in the test period."
        )
        report.line()
        supported = recorded.get("supported") or []
        report.table(
            [
                {
                    "Pattern": pattern,
                    "Pass after correction (discovery)": (recorded.get("counts") or {})
                    .get(pattern, {})
                    .get("significant_after_correction"),
                    "Supported in test": sum(s["pattern"] == pattern for s in supported),
                }
                for pattern in PATTERNS
            ],
            ["Pattern", "Pass after correction (discovery)", "Supported in test"],
        )
        report.value(
            "Supported stock-pattern pairs",
            len(supported),
            "passed after the correction in discovery and kept the sign in the test period",
        )
        for row in supported:
            flag = "" if row.get("preregistered", True) else " (not pre-registered)"
            report.line(f"- Supported: {row['ticker']} {row['pattern']}{flag}.")
        report.line()
    else:
        report.line(TEST_RESULTS_POINTER + " (the recorded run file was not found).")
        report.line()

    report.section("Seen in discovery, lost in the test period (quoted)")
    rows = recorded.get("rows") or []
    lost, kept = lost_out_of_sample(rows), kept_out_of_sample(rows)
    report.line(
        "From the pre-registered run's own discovery-versus-test comparison: stock-pattern "
        "pairs that passed at 5% in discovery (after the correction, or before it only) and "
        "whose edge did not keep its sign in the test period. The sector indices were not "
        "part of that run."
    )
    report.line()
    report.value(
        "Lost after a discovery pass",
        len(lost),
        f"of {len(lost) + len(kept)} stock-pattern pairs that passed at 5% in discovery",
    )
    if lost:
        report.table(_discovery_table(lost, lost=True), DISCOVERY_TABLE_COLUMNS)
    report.line("Kept their sign in the test period:")
    report.line()
    if kept:
        report.table(_discovery_table(kept, lost=False), DISCOVERY_TABLE_COLUMNS)
    else:
        report.line("None.")
        report.line()

    report.section("Interpretation and limits")
    edges = [
        _numbers(r["WEEKDAY_MEANS"], "WEEKDAY_MEANS")["edge_pct"] for r in stock_results.values()
    ]
    edges = [e for e in edges if e is not None]
    weekday_edge = round(float(np.median(edges)), 2) if edges else None
    spreads = [
        prepare(h[h.index <= pd.Timestamp(end)]).loc[pd.Timestamp(start) :]["Return"].std() * 100
        for h in inputs.histories.values()
    ]
    daily_std = round(float(np.nanmedian(spreads)), 2) if spreads else None
    report.line(
        f"- {counted['tests']} tests gave {passes_before} passes at 5% before the correction "
        f"(about {counted['expected_before']:.1f} expected by chance: "
        f"{chance_wording(passes_before, counted['expected_before'])}) and {passes_after} "
        f"after it (about {counted['expected_after']:.1f} expected: "
        f"{chance_wording(passes_after, counted['expected_after'])})."
    )
    report.line(
        f"- In the pre-registered run, {len(lost)} of {len(lost) + len(kept)} discovery "
        "passes lost their sign in the test period; a pattern that is strong in-sample but "
        "weak out of sample may be overfit or regime-dependent."
    )
    report.line(
        "- Outcomes are gross returns of single days or weeks; the 0.10% cost is the only "
        f"friction applied. The median weekday edge across the stocks is {weekday_edge} pp, "
        f"against a median daily standard deviation of {daily_std}%: single days vary far "
        "more than any weekday effect."
    )
    report.line(
        "- Regime cells are untested; the windows describe returns and evaluate no pattern "
        "(K-094). THYAO's rows are not pre-registered."
    )
    return report


def generate(out_dir: Path) -> Path:
    """Write the report from the real data and the recorded test run."""
    inputs = load_inputs()
    report = build(
        inputs,
        preregistered=scenarios.calendar_study(inputs.histories, discovery=DISCOVERY),
        test_numbers=test_period_numbers(2),
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILENAME
    path.write_text(report.render(), encoding="utf-8", newline="\n")
    return path

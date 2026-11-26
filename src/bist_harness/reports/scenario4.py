"""Scenario 4 report: quarterly fundamentals and the price reaction (EC-035, design 4.6).

The pre-registered study (``tools/disclosure.reaction_study`` on the test period, run once
in the recorded test run) is only quoted (K-064). Every breakdown is computed on the
discovery side of the fundamental layer: the reports that became usable between
2023-01-01 (the layer starts with the 2022Q4 reports) and 2024-12-31. Their reactions come
from the same ``reaction_study``, cut at 2024-12-31, so a December 2024 report has no
20-day horizon. The breakdowns are labelled "descriptive, not pre-registered" (K-094) and
set no rule. The fundamentals of each event are those public on its event day
(``tools/fundamentals``). Banks and insurers are not measured with industrial ratios.

    uv run python -m bist_harness.reports 4
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from bist_harness.backtest.periods import DISCOVERY, TEST
from bist_harness.data import fundamentals, macro, peers, raw_prices, snapshot
from bist_harness.data.peers import PeerGroup
from bist_harness.errors import DataUnavailableError
from bist_harness.reports._quarterly import (
    CHANGES,
    DISTRIBUTION_COLUMNS,
    _distribution_rows,
    _mean,
    _median,
    _numbers,
    _reaction_columns,
    correlation_wording,
    event_fundamentals,
    metric_columns,
    rank_correlation,
    reaction_row,
)
from bist_harness.reports.common import (
    EDUCATIONAL_NOTE,
    PREREG_NOTE,
    TEST_RESULTS_POINTER,
    WINDOWS,
    Report,
    test_period_numbers,
    window_bounds,
    window_note,
)
from bist_harness.reports.scenario3 import SMALL_SAMPLE, sample_note
from bist_harness.tools.disclosure import HORIZONS, reaction_study
from bist_harness.universe import load_universe

FILENAME = "scenario-4-quarterly-reactions.md"
DESCRIPTIVE = "descriptive, not pre-registered"
SAMPLE = ("2023-01-01", DISCOVERY[1])  # the discovery side of the fundamental layer
SAMPLE_LABEL = "2023–2024"
GROUPS = ("industrial", "bank", "insurance")
GROUP_LABEL = {"industrial": "Industrial", "bank": "Bank", "insurance": "Insurer"}
MARKET_CLOSE_HOUR = 18
TRENDS = ("Improving", "Mixed", "Deteriorating")
STATES = ("Bullish", "Bearish")


@dataclass(frozen=True)
class Inputs:
    """Statements and disclosure calendar, daily bars of the universe, closes of every
    peer-group member, XU100, CPI, the unadjusted closes (for market values) and the
    peer groups."""

    statements: pd.DataFrame
    calendar: pd.DataFrame
    histories: dict[str, pd.DataFrame]
    closes: dict[str, pd.Series]
    benchmark: pd.Series
    cpi: pd.Series | None
    raw_prices: dict[str, pd.DataFrame | None]
    groups: dict[str, PeerGroup]


def load_inputs() -> Inputs:
    """The real data (``BIST_DATA_DIR``), loaded as ``study.reactions`` loads it."""
    histories, closes, raw, groups = {}, {}, {}, {}
    for ticker in load_universe()["ticker"]:
        try:
            histories[ticker] = snapshot.load_history(ticker)
        except DataUnavailableError:
            continue
        raw[ticker] = raw_prices.load_raw(ticker)
        groups[ticker] = peers.peer_group_of(ticker)
        for member in groups[ticker].members:
            if member in closes:
                continue
            try:
                closes[member] = snapshot.load_history(member)["Close"]
            except DataUnavailableError:
                continue
    try:
        cpi = macro.cpi_index(macro.load_macro("cpi"))
    except DataUnavailableError:
        cpi = None
    return Inputs(
        fundamentals.load_statements(),
        fundamentals.load_disclosure_calendar(),
        histories,
        closes,
        snapshot.load_history("XU100")["Close"],
        cpi,
        raw,
        groups,
    )


def discovery_study(inputs: Inputs) -> dict:
    """``reaction_study`` on the reports usable in ``SAMPLE``: nothing after its end is used
    (prices are cut there, so late reports lose their longer horizons)."""
    closes = {t: h["Close"] for t, h in inputs.histories.items()}
    peer_closes = {
        ticker: {
            m: inputs.closes[m]
            for m in inputs.groups[ticker].members
            if m != ticker and m in inputs.closes
        }
        for ticker in closes
        if ticker in inputs.groups
    }
    return reaction_study(
        inputs.statements,
        inputs.calendar,
        closes=closes,
        benchmark=inputs.benchmark,
        peer_closes=peer_closes,
        cpi=inputs.cpi,
        start=SAMPLE[0],
        end=SAMPLE[1],
    )


def discovery_events(inputs: Inputs) -> list[dict]:
    """The reaction of every report usable in ``SAMPLE``, one dict per report."""
    events = discovery_study(inputs)["events"]
    return events.astype(object).where(events.notna(), None).to_dict("records")


def breakdown_table(inputs: Inputs, events: list[dict] | None = None) -> pd.DataFrame:
    """The sample of every breakdown: discovery reports with their fundamentals."""
    events = discovery_events(inputs) if events is None else events
    if not events:
        return pd.DataFrame()
    return event_fundamentals(inputs, events, end=SAMPLE[1])


def _section(report: Report, title: str) -> None:
    report.section(f"{title} ({SAMPLE_LABEL}) — {DESCRIPTIVE}")


def _window_section(report: Report, inputs: Inputs, window: tuple, data_end: str) -> None:
    start, end = window_bounds(window, end=data_end)
    note = window_note(start, end) or "descriptive window"
    report.section(f"Window {window[2]}: disclosures ({start} to {end}) — {DESCRIPTIVE}; {note}")
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    known = pd.to_datetime(inputs.calendar["known_from"])
    inside = inputs.calendar[(known >= first) & (known <= last)]
    report.line(
        "Counts only: how many reports became usable in the window, by statement layout. No "
        "reaction is shown, because the window overlaps the test period."
    )
    report.line()
    report.value("Disclosures in the layer", int(len(inside)), "reports that became usable here")
    layouts = (
        inside["ticker"].map(lambda t: fundamentals.financial_group(t)).value_counts().to_dict()
        if len(inside)
        else {}
    )
    for group in GROUPS:
        report.value(
            f"{GROUP_LABEL[group]} reports",
            int(layouts.get(group, 0)),
            "statement layout of the stock",
        )


def build(inputs: Inputs, *, test_numbers: Mapping) -> Report:
    """The Scenario 4 report: discovery-side breakdowns and the quoted test-period study."""
    recorded = test_numbers.get("numbers") or {}
    events = discovery_events(inputs)
    table = breakdown_table(inputs, events)
    data_end = str(inputs.benchmark.dropna().index.max().date())
    first, last = pd.Timestamp(SAMPLE[0]), pd.Timestamp(SAMPLE[1])
    known = pd.to_datetime(inputs.calendar["known_from"])
    in_sample = inputs.calendar[(known >= first) & (known <= last)].copy()
    by_group = table["financial_group"].value_counts().to_dict() if len(table) else {}
    per_stock = table.groupby("ticker").size() if len(table) else pd.Series(dtype=int)
    longest = f"abnormal_vs_index_{HORIZONS[-1]}d_pct"
    no_long = int(table[longest].isna().sum()) if len(table) else 0
    no_trend = int((table["fundamental_trend"] == "No trend").sum()) if len(table) else 0
    most = int(per_stock.max()) if len(per_stock) else 0

    report = Report(
        "Scenario 4 — Quarterly fundamentals and the price reaction",
        note=[
            "CSE-481 Engineering Economics, Scenario 4: were improving and deteriorating "
            "quarters followed by different price reactions around the report's publication?",
            EDUCATIONAL_NOTE,
            "The protocol's Scenario 4 study is a descriptive test-period study; its one run is "
            "quoted, not recomputed (K-064). Every breakdown here is computed on the discovery "
            f"side of the fundamental layer: the reports usable from {SAMPLE[0]} to {SAMPLE[1]} "
            f"(the layer starts with the 2022Q4 reports). The breakdowns are '{DESCRIPTIVE}' "
            "(K-094) and set no rule.",
            "A report's figures and the price move after it are described side by side; no "
            "section claims that one caused the other.",
        ],
    )

    report.section("Sample and its limits")
    report.value(
        f"Disclosures in discovery ({SAMPLE_LABEL})",
        int(len(in_sample)),
        f"reports that became usable from {SAMPLE[0]} to {SAMPLE[1]}; the breakdown sample",
    )
    report.value(
        "With a price reaction",
        len(events),
        "reports with a close before and after the event day inside the sample period",
    )
    report.value("Stocks", int(per_stock.size), "universe stocks with at least one report")
    for group in GROUPS:
        report.value(
            f"{GROUP_LABEL[group]} reports",
            int(by_group.get(group, 0)),
            "statement layout of the stock (banks and insurers report in their own formats)",
        )
    report.value("Reports per stock, at most", most, "quarters of one stock in the sample")
    report.value(
        f"Reports without a {HORIZONS[-1]}-day reaction",
        no_long,
        f"prices are cut at {SAMPLE[1]}: reports of late 2024 lose their longer horizons",
    )
    report.value(
        "Reports without a fundamental trend",
        no_trend,
        "fewer than three comparable checks against the same quarter a year earlier",
    )
    report.value(
        "Test-period reports (quoted only)",
        (recorded.get("summary") or {}).get("events"),
        "the pre-registered run's sample; no breakdown uses them",
    )
    report.line(
        f"Sample limit: at most {most} quarters per stock, so nothing is claimed for a single "
        f"stock; cells with fewer than {SMALL_SAMPLE} reports carry a warning, and no "
        "breakdown below is tested for significance. Where a relation is weak, the text says "
        "so."
    )
    report.line()
    report.line("Data risks of the discovery side:")
    report.line()
    report.line(
        "- The layer starts with 2022Q4, so the 2023 Q1 to Q3 reports have no year-ago "
        "quarter in the layer: their year-on-year changes and fundamental trend are mostly "
        "missing ('No trend' rows)."
    )
    report.line(
        "- Inflation accounting (TMS 29) starts with the 2023 annual reports: earlier "
        "industrial statements are not restated, so nominal changes inside the sample mix "
        "adjusted and unadjusted statements, and changes against a pre-TMS 29 comparative "
        "are not on one price level."
    )
    report.line(
        f"- Prices are cut at {SAMPLE[1]}, so December 2024 reports have no {HORIZONS[-1]}-day "
        "reaction and some lack the 5-day one."
    )

    report.section("Settings")
    report.value("Breakdown sample", f"{SAMPLE[0]} to {SAMPLE[1]}", "reports usable in discovery")
    report.value("Test period", f"{TEST[0]} to {TEST[1]}", "the recorded run's period; quoted")
    report.value(
        "Event day",
        "first close after publication",
        f"published before {MARKET_CLOSE_HOUR}:00 on a trading day: that day; else the next",
    )
    report.value(
        "Reaction horizons",
        ", ".join(str(h) for h in HORIZONS),
        "trading days after the event day, from the close before it",
    )
    report.value(
        "Abnormal return",
        "stock minus XU100; stock minus sector",
        "sector: equal-weight mean of the peer-group members other than the stock",
    )
    report.value(
        "Fundamental trend",
        "Improving / Mixed / Deteriorating",
        "share of improvement checks against the same quarter a year earlier, public on the "
        "event day (tools/fundamentals)",
    )
    report.value(
        "Technical state",
        "Supertrend (10, 3.0) on the base day",
        "bullish or bearish at the close before the event day",
    )
    report.value("Small sample", SMALL_SAMPLE, "reports below this carry a warning")

    report.section("Pre-registered reaction study (quoted from the recorded run)")
    if test_numbers.get("source"):
        period = test_numbers.get("period") or (None, None)
        summary = recorded.get("summary") or {}
        report.line(
            f"Quoted from {test_numbers['source']} ({period[0]} to {period[1]}), the one "
            "pre-registered test run; nothing here is recomputed (K-064)."
        )
        report.line()
        horizon_rows = [
            {"Horizon": name, **values} for name, values in (summary.get("horizons") or {}).items()
        ]
        if horizon_rows:
            report.table(
                horizon_rows,
                [
                    "Horizon",
                    "events",
                    "mean_return_pct",
                    "median_return_pct",
                    "positive_rate_pct",
                    "mean_abnormal_vs_index_pct",
                    "mean_abnormal_vs_peers_pct",
                ],
            )
        group_rows = [
            {"Trend": name, **values} for name, values in (summary.get("by_group") or {}).items()
        ]
        if group_rows:
            report.table(
                group_rows,
                [
                    "Trend",
                    "events",
                    *(f"mean_abnormal_vs_index_{h}d_pct" for h in HORIZONS),
                    *(f"mean_abnormal_vs_peers_{h}d_pct" for h in HORIZONS),
                ],
            )
        report.value(
            "Recorded events",
            summary.get("events"),
            "the protocol makes no significance claim for this scenario",
        )
    else:
        report.line(TEST_RESULTS_POINTER + " (the recorded run file was not found).")
        report.line()

    if table.empty:
        report.section("Interpretation and limits")
        report.line("No discovery report with a reaction: nothing to break down.")
        return report

    # --- alignment to the disclosure date ----------------------------------------------
    _section(report, "Alignment to the disclosure date")
    published = pd.to_datetime(in_sample["published_at"])
    same_day = published.dt.normalize() == pd.to_datetime(in_sample["known_from"])
    lag = (published.dt.normalize() - pd.to_datetime(in_sample["period_end"])).dt.days
    annual = in_sample["quarter"] == 4
    report.line(
        "Each reaction is aligned to the event day: the first trading day whose close follows "
        "the KAP publication time. A report published during the session counts from that "
        "day; one published after the close or on a holiday counts from the next session."
    )
    report.line()
    report.value("Reports usable in the sample", int(len(in_sample)), "in the layer")
    report.value(
        "Event day = publication day",
        int(same_day.sum()),
        f"published before {MARKET_CLOSE_HOUR}:00 on a trading day",
    )
    report.value(
        "Event day after the publication day",
        int((~same_day).sum()),
        "published after the close, at a weekend or on a holiday",
    )
    report.value(
        "Days from period end to publication, interim (median)",
        float(lag[~annual].median()) if (~annual).any() else None,
        "calendar days, quarters 1 to 3",
    )
    report.value(
        "Days from period end to publication, annual (median)",
        float(lag[annual].median()) if annual.any() else None,
        "calendar days, year-end reports",
    )
    match = (table["computed_trend"].fillna("No trend") == table["fundamental_trend"]).mean()
    report.value(
        "Trend recomputed per event = study's trend",
        round(float(match) * 100, 2),
        "percent of events; a consistency check of the two code paths",
    )

    # --- reaction by trend ------------------------------------------------------------
    _section(report, "Reaction by fundamental trend")
    report.line(
        "The pre-registered grouping applied to the discovery-side reports: mean abnormal "
        "return by the quarter's fundamental trend. Percent; the share column counts reports "
        f"whose {HORIZONS[-1]}-day return beat XU100."
    )
    report.line()
    report.table(
        [
            reaction_row(table[table["fundamental_trend"] == trend], trend)
            for trend in (*TRENDS, "No trend")
            if (table["fundamental_trend"] == trend).any()
        ],
        _reaction_columns(),
    )

    # --- quarterly and yearly changes ---------------------------------------------------
    industrial = table[table["financial_group"] == "industrial"]
    _section(report, "Quarterly and yearly changes: revenue, EBITDA and net income (industrial)")
    report.line(
        "Industrial companies, at the report of each event. Quarter on quarter and quarter "
        "year on year compare the quarter's own figure with the previous quarter and with the "
        "same quarter a year earlier; year to date compares the cumulative figure with last "
        "year's. Nominal changes carry inflation; real changes use the restated comparative "
        "(TMS 29) or the CPI. A change against a negative base is not computed. Before the "
        "2023 annual reports the statements are not inflation-adjusted (see the data risks)."
    )
    report.line()
    report.table(
        _distribution_rows(
            industrial,
            [
                c
                for c in metric_columns("industrial")
                if c[0].endswith("yoy_pct") or c[0].endswith("qoq_pct")
            ],
        ),
        DISTRIBUTION_COLUMNS,
    )

    # --- profitability, liquidity and leverage -----------------------------------------
    _section(report, "Profitability, liquidity and leverage (industrial)")
    report.line(
        "Level at the report and change against the same quarter a year earlier. ROE uses "
        "twelve-month profit over the parent's equity; net debt / EBITDA uses twelve-month "
        "EBITDA."
    )
    report.line()
    levels = [
        c
        for c in metric_columns("industrial")
        if c[0]
        in (
            "roe_pct",
            "ebitda_margin_pct",
            "net_margin_pct",
            "current_ratio",
            "quick_ratio",
            "debt_to_equity",
            "net_debt_to_ebitda",
        )
    ]
    report.table(_distribution_rows(industrial, levels), DISTRIBUTION_COLUMNS)
    report.table(
        _distribution_rows(industrial, [(k, label) for k, _m, label in CHANGES["industrial"]]),
        DISTRIBUTION_COLUMNS,
    )

    # --- banks and insurers -------------------------------------------------------------
    _section(report, "Banks and insurers: their own metrics")
    report.line(
        "Banks and insurers report in their own formats: EBITDA, net debt and the liquidity "
        "ratios do not exist for them and industrial ratios are not applied (K-041). A bank's "
        "revenue line is net interest income and an insurer's is gross written premiums; "
        "their balance-sheet strength is read as equity over assets."
    )
    report.line()
    for group in ("bank", "insurance"):
        part = table[table["financial_group"] == group]
        report.value(
            f"{GROUP_LABEL[group]} reports",
            int(len(part)),
            ", ".join(sorted(part["ticker"].unique())) or "none in the universe",
        )
        if len(part):
            report.table(_distribution_rows(part, metric_columns(group)), DISTRIBUTION_COLUMNS)
            report.table(
                _distribution_rows(part, [(k, label) for k, _m, label in CHANGES[group]]),
                DISTRIBUTION_COLUMNS,
            )

    # --- valuation ------------------------------------------------------------------------
    _section(report, "Valuation before and after the disclosure")
    report.line(
        "Before: at the close before the event day, with the previous report (the last one "
        "public then). After: at the event-day close, with the new report. Market value is "
        "the unadjusted close times the paid-in capital; ratios are withheld when a bonus "
        "issue changed the share count after the period end (K-060). The change mixes the "
        "new figures with the event day's price move."
    )
    report.line()
    valuation_rows = []
    for key, label, groups in (
        ("pe", "P/E", GROUPS),
        ("pb", "P/B", GROUPS),
        ("ev_ebitda", "EV/EBITDA", ("industrial",)),
    ):
        part = table[table["financial_group"].isin(groups)]
        before, after = (
            pd.to_numeric(part[f"{key}_{w}"], errors="coerce") for w in ("before", "after")
        )
        both = before.notna() & after.notna()
        valuation_rows.append(
            {
                "Ratio": label,
                "Layouts": ", ".join(GROUP_LABEL[g] for g in groups),
                "Events with both": int(both.sum()),
                "Median before": _median(before[both]),
                "Median after": _median(after[both]),
                "Median change": _median((after - before)[both]),
                "Withheld or missing": int((~both).sum()),
                "Sample warning": sample_note(int(both.sum())),
            }
        )
    report.table(valuation_rows, list(valuation_rows[0].keys()))

    # --- abnormal return --------------------------------------------------------------
    _section(report, "Abnormal return against XU100 and the sector")
    report.line(
        "Mean abnormal return of the discovery-side reports, by statement layout and by peer "
        f"group. Percent; the share column counts reports whose {HORIZONS[-1]}-day return beat "
        "XU100."
    )
    report.line()
    report.table(
        [reaction_row(table, "All")]
        + [
            reaction_row(table[table["financial_group"] == g], GROUP_LABEL[g])
            for g in GROUPS
            if (table["financial_group"] == g).any()
        ],
        _reaction_columns(),
    )
    report.table(
        [
            reaction_row(table[table["sector"] == sector], sector)
            for sector in sorted(table["sector"].unique())
        ],
        _reaction_columns(),
    )

    # --- trend x technical state -------------------------------------------------------
    _section(report, "Fundamental trend and technical state")
    report.line(
        "A positive fundamental surprise is read here as an 'Improving' quarter and a "
        "negative one as 'Deteriorating' (no analyst forecast is available); the technical "
        "state is the Supertrend (10, 3.0) direction at the close before the event day."
    )
    report.line()
    cells = []
    for trend in TRENDS:
        for state in STATES:
            part = table[
                (table["fundamental_trend"] == trend) & (table["technical_state"] == state)
            ]
            cells.append(reaction_row(part, f"{trend}, {state.lower()} Supertrend"))
    report.table(cells, _reaction_columns())
    horizon = HORIZONS[-1]
    pair = {
        (t, s): _mean(
            table.loc[
                (table["fundamental_trend"] == t) & (table["technical_state"] == s),
                f"abnormal_vs_index_{horizon}d_pct",
            ]
        )
        for t in TRENDS
        for s in STATES
    }
    sizes = {
        (t, s): int(((table["fundamental_trend"] == t) & (table["technical_state"] == s)).sum())
        for t in TRENDS
        for s in STATES
    }
    report.value(
        "Improving quarter, bearish Supertrend",
        pair[("Improving", "Bearish")],
        f"mean {horizon}-day return minus XU100, percent, {sizes[('Improving', 'Bearish')]} "
        "reports",
    )
    report.value(
        "Deteriorating quarter, bullish Supertrend",
        pair[("Deteriorating", "Bullish")],
        f"mean {horizon}-day return minus XU100, percent, "
        f"{sizes[('Deteriorating', 'Bullish')]} reports",
    )
    spread = _numbers(table[f"abnormal_vs_index_{horizon}d_pct"])
    deviation = round(float(spread.std(ddof=1)), 2) if len(spread) > 1 else None
    report.value(
        f"Standard deviation of the {horizon}-day abnormal return",
        deviation,
        "percentage points across all discovery-side reports",
    )
    error = None if deviation is None else round(deviation / SMALL_SAMPLE**0.5, 2)
    report.value(
        f"Standard error of a {SMALL_SAMPLE}-report cell mean",
        error,
        "percentage points: the yardstick for reading a cell difference",
    )
    report.line(
        "No cell is tested. A cell mean of about thirty reports moves by about one standard "
        "error from chance alone, so differences of a few percentage points between these "
        "cells describe this sample only and support no rule."
    )
    report.line()

    # --- correlation ----------------------------------------------------------------------
    _section(report, "Rank correlation of fundamental change and reaction")
    report.line(
        "Spearman rank correlation across the discovery-side reports between a fundamental "
        "change and the abnormal return against XU100. It describes co-movement in this "
        "sample: correlation, not causation. Both the report and the price respond to the "
        "same news, sector and market."
    )
    report.line()
    trend_score = table["fundamental_trend"].map({"Improving": 1, "Mixed": 0, "Deteriorating": -1})
    measures = (
        ("Trend score (+1, 0, -1)", trend_score),
        ("Net income, quarter year on year %", table["net_profit_q_yoy_pct"]),
        ("Revenue line, quarter year on year %", table["revenue_q_yoy_pct"]),
    )
    correlation_rows = []
    for label, values in measures:
        for h in (5, horizon):
            n, rho = rank_correlation(values, table[f"abnormal_vs_index_{h}d_pct"])
            correlation_rows.append(
                {
                    "Measure": label,
                    "Outcome": f"vs XU100 {h}d",
                    "Pairs": n,
                    "Spearman rho": rho,
                    "Reading": correlation_wording(rho),
                }
            )
    report.table(correlation_rows, ["Measure", "Outcome", "Pairs", "Spearman rho", "Reading"])
    strongest = max(
        (r for r in correlation_rows if r["Spearman rho"] is not None),
        key=lambda r: abs(r["Spearman rho"]),
        default=None,
    )
    if strongest is None:
        report.line("No correlation could be computed.")
    elif abs(strongest["Spearman rho"]) < 0.3:
        report.line(
            f"The relation is weak: the largest rank correlation is {strongest['Spearman rho']} "
            f"({strongest['Measure']} against the {strongest['Outcome']} reaction). The "
            "fundamental change of a quarter tells little about the price move after its report "
            "in this sample."
        )
    else:
        report.line(
            f"The largest rank correlation is {strongest['Spearman rho']} ({strongest['Measure']} "
            f"against the {strongest['Outcome']} reaction), {strongest['Reading']}. It is "
            "correlation, not causation, on one period and untested."
        )
    report.line()

    for window in WINDOWS:
        _window_section(report, inputs, window, data_end)

    report.section("Interpretation and limits")
    report.line(
        f"- {len(events)} discovery-side reports over {int(per_stock.size)} stocks in two "
        "years: a descriptive sample, not a test. The pre-registered study is the quoted "
        "test-period section; every breakdown is descriptive and not pre-registered (K-094)."
    )
    report.line(
        f"- {no_trend} reports have no fundamental trend (mostly 2023 Q1 to Q3, without a "
        "year-ago quarter in the layer), and statements before the 2023 annual reports are "
        "not inflation-adjusted: nominal changes overstate real change, so real changes are "
        "shown beside nominal ones where the layer allows."
    )
    report.line(
        "- Banks and insurers are described with their own metrics only; industrial ratios "
        "are not applied to them (K-041)."
    )
    report.line(
        "- A rank correlation or a cell difference here is correlation, not causation, and "
        f"cells under {SMALL_SAMPLE} reports carry a warning. The instructor's windows overlap "
        f"the test period and only count reports: {PREREG_NOTE} (K-094)."
    )
    report.line(
        '- Text caveats: the "No trend" count includes the 2022 Q4 annual reports (30 of the '
        "120), whose year-ago quarter is outside the layer; the risk line carries no counts; "
        "and the small-sample warning labels are not worded the same in every section."
    )
    return report


def generate(out_dir: Path) -> Path:
    """Write the report from the real data and the recorded test run."""
    report = build(load_inputs(), test_numbers=test_period_numbers(4, key="reactions"))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILENAME
    path.write_text(report.render(), encoding="utf-8", newline="\n")
    return path

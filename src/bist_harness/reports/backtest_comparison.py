"""Strategy-variant and benchmark comparison report (EC-036, K-108, design 4.2).

The pre-registered test-period results of variants A to E are only quoted from the one
recorded run (K-064); this module never runs a backtest on the test period. The discovery
side is computed here by calling the engine directly (the MCP ``run_backtest`` refuses
variants C to E before 2025 by design): A and B on 2020-2024, C and D only on the days
their fundamental layer exists, E never (KAP disclosures start in 2025). Every extra
discovery analysis (cost sensitivity, year and regime breakdowns, equity curves) is
labelled exploratory and sets no rule. No variant is picked as the best one.

    uv run python -m bist_harness.reports backtest
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from matplotlib.figure import Figure

from bist_harness.backtest import engine, strategies
from bist_harness.backtest.periods import DISCOVERY, REGIME_WINDOW, TEST
from bist_harness.backtest.runner import EXECUTION, VariantRun, run_variant_detail
from bist_harness.backtest.strategies import FEATURE_FILTERS, RULES, StrategyContext
from bist_harness.data import peers, snapshot
from bist_harness.errors import DataUnavailableError
from bist_harness.features.table import build_feature_table
from bist_harness.reports.common import (
    EDUCATIONAL_NOTE,
    EXPLORATORY_NOTE,
    TEST_RESULTS_POINTER,
    Report,
    test_period_numbers,
)
from bist_harness.universe import load_universe

FILENAME = "backtest-benchmark-comparison.md"
IMAGE = "img/backtest-discovery-equity.png"
COSTS = (0.0, 0.0015, 0.0030)  # one way, as a fraction
MAIN_COST = engine.COST
# Earliest day a C or D window may start; the real first usable day comes from the data (K-108).
FUNDAMENTAL_START = "2023-01-01"
NO_COUNTERPART = "no discovery counterpart"
LABEL = {
    "A_TECHNICAL": "A technical",
    "B_TECH_SECTOR": "B technical + sector",
    "C_TECH_SECTOR_FUND": "C + fundamentals",
    "D_FULL_STRUCTURED": "D + macro",
    "E_FULL_CONTEXTUAL": "E + context",
}
DISCOVERY_LABEL = f"{DISCOVERY[0][:4]}–{DISCOVERY[1][:4]}"


@dataclass(frozen=True)
class Inputs:
    """Daily bars of the universe, closes of every peer-group member, XU100, the feature
    layers and, for variants C and D, the feature table of each stock. Every series ends
    on the discovery end."""

    histories: dict[str, pd.DataFrame]
    peer_closes: dict[str, pd.Series]
    benchmark: pd.Series
    layers: dict | None
    features: dict[str, pd.DataFrame] | None = None


def _cut(series):
    return series.loc[: pd.Timestamp(DISCOVERY[1])]


def discovery_inputs(
    histories: Mapping[str, pd.DataFrame],
    peer_closes: Mapping[str, pd.Series],
    benchmark: pd.Series,
    layers: dict | None = None,
    features: Mapping[str, pd.DataFrame] | None = None,
) -> Inputs:
    """The inputs with every series cut at the end of the discovery period."""
    return Inputs(
        histories={t: _cut(h) for t, h in histories.items()},
        peer_closes={m: _cut(s) for m, s in peer_closes.items()},
        benchmark=_cut(benchmark),
        layers=layers,
        features=None if features is None else {t: _cut(f) for t, f in features.items()},
    )


def load_inputs(*, with_features: bool = True) -> Inputs:
    """The real data (``BIST_DATA_DIR``), loaded as ``server.run_backtest`` loads it.

    ``with_features=False`` skips the per-stock feature tables (the ML study builds its
    own, without the fundamental layer)."""
    from bist_harness.mcp_server import server

    histories: dict[str, pd.DataFrame] = {}
    peer_closes: dict[str, pd.Series] = {}
    for ticker in load_universe()["ticker"]:
        try:
            histories[ticker] = snapshot.load_history(ticker)
        except DataUnavailableError:
            continue
        for member in peers.peer_group_of(ticker).members:
            if member in peer_closes:
                continue
            try:
                peer_closes[member] = snapshot.load_history(member)["Close"]
            except DataUnavailableError:
                continue
    layers = server._feature_layers("D_FULL_STRUCTURED")
    if "error" in layers:
        layers = None
    inputs = discovery_inputs(
        histories, peer_closes, snapshot.load_history("XU100")["Close"], layers
    )
    if layers is None or not with_features:
        return inputs
    features = {
        ticker: build_feature_table(
            ticker,
            history,
            peer_closes=inputs.peer_closes,
            benchmark=inputs.benchmark,
            **layers,
        )
        for ticker, history in inputs.histories.items()
    }
    return dataclasses.replace(inputs, features=features)


def fundamental_coverage(features: Mapping[str, pd.DataFrame]) -> dict:
    """K-108: rows with a fundamental trend on or before the discovery end."""
    rows, tickers, first = 0, 0, None
    end = pd.Timestamp(DISCOVERY[1])
    for table in features.values():
        trend = table.loc[table.index <= end, "fundamental_trend"].dropna()
        if trend.empty:
            continue
        rows += len(trend)
        tickers += 1
        day = trend.index.min()
        first = day if first is None else min(first, day)
    return {
        "rows_with_trend": int(rows),
        "first_day": None if first is None else str(first.date()),
        "tickers": tickers,
    }


def rate_rise_filter_days(features: Mapping[str, pd.DataFrame], window: tuple[str, str]) -> dict:
    """The days of ``window`` on which D's macro condition blocks an entry (the policy rate
    was raised in the 60 calendar days before): their number and first and last day."""
    days: set[pd.Timestamp] = set()
    start, end = pd.Timestamp(window[0]), pd.Timestamp(window[1])
    for table in features.values():
        if "policy_rate_raised_60d" not in table:
            continue
        flag = table["policy_rate_raised_60d"].astype(bool)
        days |= set(flag.index[flag & (flag.index >= start) & (flag.index <= end)])
    return {
        "days": len(days),
        "first": str(min(days).date()) if days else None,
        "last": str(max(days).date()) if days else None,
    }


def _same_trades_sentence(discovery: Mapping, blocked: Mapping | None) -> str | None:
    """When C and D made the same trades: why D's extra condition removed none."""
    c, d = _main(discovery, "C_TECH_SECTOR_FUND"), _main(discovery, "D_FULL_STRUCTURED")
    if c is None or d is None or blocked is None or not c.trades:
        return None
    key = [(t.ticker, t.signal_date) for t in c.trades]
    if key != [(t.ticker, t.signal_date) for t in d.trades]:
        return None
    signals = sorted(t.signal_date for t in c.trades)
    blocked_text = (
        f"the condition blocks entries on {blocked.get('days', 0)} days"
        + (f" ({blocked['first']} to {blocked['last']})" if blocked.get("days") else "")
        if blocked
        else ""
    )
    return (
        f"C and D made the same {len(c.trades)} trades. D adds one condition to C: the TCMB "
        "policy rate was not raised in the 60 calendar days before the signal day. In this "
        f"window {blocked_text}, while the signal days of C's trades run from {signals[0]} to "
        f"{signals[-1]} and none falls on a blocked day, so the condition removed none of C's "
        "signals. The two rows are one sample, not two results."
    )


def discovery_window(variant: str, coverage: Mapping) -> tuple[str, str] | None:
    """The discovery days a variant can be run on, or ``None`` (no counterpart)."""
    if variant in ("A_TECHNICAL", "B_TECH_SECTOR"):
        return DISCOVERY
    if variant in ("C_TECH_SECTOR_FUND", "D_FULL_STRUCTURED"):
        if not coverage.get("rows_with_trend") or not coverage.get("first_day"):
            return None
        return (max(str(coverage["first_day"]), FUNDAMENTAL_START), DISCOVERY[1])
    return None


def discovery_runs(inputs: Inputs, *, costs=COSTS) -> dict[str, dict[float, VariantRun] | None]:
    """Every variant on its discovery window at every cost; ``None`` where it has none.

    Calls the engine directly: ``run_backtest`` refuses C to E before 2025 (design 8.2).
    """
    coverage = fundamental_coverage(inputs.features or {})
    calendar = None if inputs.layers is None else inputs.layers.get("calendar")
    out: dict[str, dict[float, VariantRun] | None] = {}
    for variant in strategies.VARIANTS:
        window = discovery_window(variant, coverage)
        if window is None:
            out[variant] = None
            continue
        needs = variant in FEATURE_FILTERS
        context = StrategyContext(
            histories=inputs.histories,
            peer_closes=inputs.peer_closes,
            benchmark=inputs.benchmark,
            features=inputs.features if needs else None,
            disclosure_calendar=calendar if needs else None,
        )
        out[variant] = {
            cost: run_variant_detail(variant, context, start=window[0], end=window[1], cost=cost)
            for cost in costs
        }
    return out


def equity_figure(runs: Mapping[str, VariantRun], path: Path) -> Path:
    """Equity curves of the runs, buy-and-hold and XU100, on a log scale (a fixed PNG:
    no timestamp, so two runs write the same bytes)."""
    figure = Figure(figsize=(10, 5.5), dpi=110)
    axes = figure.subplots()
    widest = max(runs.values(), key=lambda r: len(r.daily))
    for name, run in runs.items():
        axes.plot((1 + run.daily["return"]).cumprod(), label=LABEL.get(name, name), linewidth=1.4)
    for key, label in (("buy_and_hold", "Buy and hold (same stocks)"), ("xu100", "XU100")):
        axes.plot(
            (1 + widest.benchmarks[key]).cumprod(), label=label, linestyle="--", linewidth=1.2
        )
    axes.set_yscale("log")
    axes.set_ylabel("Growth of 1 (log scale)")
    axes.set_title(f"Discovery period equity curves, {MAIN_COST * 100:.2f}% cost per side")
    axes.grid(True, alpha=0.3)
    axes.legend(loc="upper left", fontsize=8)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, format="png", metadata={"Software": None})
    return path


# ---- report ---------------------------------------------------------------------------


def _pct_cost(cost: float) -> str:
    return f"{cost * 100:.2f}%"


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _recorded(test_numbers: Mapping) -> dict[str, dict]:
    numbers = test_numbers.get("numbers")
    return dict(numbers) if isinstance(numbers, Mapping) else {}


def _flags(summary: Mapping) -> str:
    flags = list(summary.get("flags") or [])
    return ", ".join(flags) if flags else "none"


def _main(discovery: Mapping, variant: str) -> VariantRun | None:
    runs = discovery.get(variant)
    return runs.get(MAIN_COST) if runs else None


def _window_text(variant: str, run: VariantRun) -> str:
    index = run.daily.index
    return f"{index[0].date()} to {index[-1].date()}" if len(index) else "n/a"


def _trailing_sentence(recorded: Mapping[str, Mapping]) -> str | None:
    """Written only when every variant's recorded excess over buy-and-hold is negative."""
    if set(recorded) != set(strategies.VARIANTS):
        return None
    excess = [recorded[v].get("excess_vs_buy_and_hold_pct") for v in strategies.VARIANTS]
    if any(e is None or pd.isna(e) or e >= 0 for e in excess):
        return None
    return "In short, every variant trailed buy-and-hold in the test period."


def _count_sentence(recorded: Mapping[str, Mapping]) -> str | None:
    names = ("C_TECH_SECTOR_FUND", "D_FULL_STRUCTURED", "E_FULL_CONTEXTUAL")
    if not all(n in recorded and recorded[n].get("trades") is not None for n in names):
        return None
    counts = [int(recorded[n]["trades"]) for n in names]
    spread = max(counts) - min(counts)
    return (
        f"Variants C, D and E made {counts[0]}, {counts[1]} and {counts[2]} trades in the test "
        f"period: they differ by at most {_plural(spread, 'trade')}, so the three rows are "
        "close to one sample seen through three filters, not three independent results."
    )


def build(
    test_numbers: Mapping,
    discovery: Mapping,
    coverage: Mapping,
    *,
    image: str = IMAGE,
    rate_rise: Mapping | None = None,
) -> Report:
    recorded = _recorded(test_numbers)
    period = test_numbers.get("period") or TEST
    source = test_numbers.get("source")
    report = Report(
        "Strategy variants and benchmarks: A to E",
        note=[
            EDUCATIONAL_NOTE,
            "Test-period rows are quoted from the one recorded pre-registered run; nothing "
            "in this report runs a backtest on the test period.",
        ],
    )

    # 1. settings and rules
    report.section("Settings and rules")
    report.value(
        "Holding period (trading days)",
        engine.HOLDING_DAYS,
        f"exit at the close of day t+{engine.HOLDING_DAYS}",
    )
    report.value(
        "Cost per side (%)",
        MAIN_COST * 100,
        "commission and slippage together (engine cost), paid on entry and on exit",
    )
    report.value(
        "Discovery period", f"{DISCOVERY[0]} to {DISCOVERY[1]}", "definitions may be compared here"
    )
    report.value("Test period", f"{period[0]} to {period[1]}", "run once, quoted only")
    report.line()
    report.table([(LABEL[v], RULES[v]) for v in strategies.VARIANTS], ["Variant", "Entry rule"])
    report.line(EXECUTION.split(" Sharpe")[0])
    report.line()
    report.line(
        f"Equal weight, the {engine.HOLDING_DAYS}-day holding period and zero-return cash are "
        "pre-registered "
        "choices. They were not optimised on any result, and none is changed here."
    )

    # 2. definition of A
    report.section("Definition of A: assignment text and implemented rule")
    report.line(
        "The assignment text describes variant A with MACD, a trend condition, "
        "support/resistance and volume. The implemented A is different: an RSI local trough "
        "or a lower-Bollinger-band reversal at the close of day t (`RSI_LOCAL_TROUGH`, "
        "`BOLLINGER_LOWER_TOUCH`), the two bullish reversal events of Scenario 3."
    )
    report.line()
    report.line(
        "The difference was fixed in the pre-registration before any result existed. "
        "A is not changed after pre-registration; the numbers below describe the implemented "
        "A, not the assignment's wording."
    )

    # 3. test period, quoted
    report.section(f"Test period {period[0]} to {period[1]} (quoted from the recorded run)")
    if recorded:
        report.line(f"Source: `{source}`. Numbers are copied, not recomputed.")
        report.line()
        report.table(
            [
                (
                    LABEL[v],
                    row.get("trades"),
                    row.get("cumulative_return_pct"),
                    row.get("sharpe"),
                    row.get("max_drawdown_pct"),
                    row.get("win_rate_pct"),
                    row.get("excess_vs_buy_and_hold_pct"),
                    row.get("excess_vs_xu100_pct"),
                    row.get("excess_vs_sector_peers_pct"),
                    _flags(row),
                )
                for v in strategies.VARIANTS
                if (row := recorded.get(v))
            ],
            [
                "Variant",
                "Trades",
                "Cumulative return (%)",
                "Sharpe",
                "Max drawdown (%)",
                "Win rate (%)",
                "vs buy-and-hold (pp)",
                "vs XU100 (pp)",
                "vs sector peers (pp)",
                "Flags",
            ],
        )
        report.line(
            f"Sharpe uses daily returns, {engine.TRADING_DAYS_PER_YEAR} days a year and a "
            "zero rate for cash. "
            "Sector peers do not apply to A."
        )
    else:
        report.line(f"The recorded test run is not available here. {TEST_RESULTS_POINTER}")

    # 4. discovery A and B
    report.section(f"Discovery period, variants A and B, {DISCOVERY_LABEL}")
    rows = []
    for variant in ("A_TECHNICAL", "B_TECH_SECTOR"):
        run = _main(discovery, variant)
        if run is not None:
            rows.append(_discovery_row(variant, run))
    report.line(
        f"Computed with {_pct_cost(MAIN_COST)} per side on {DISCOVERY[0]} to {DISCOVERY[1]}. "
        "The returns are nominal: the period had high inflation."
    )
    report.line()
    report.table(rows, DISCOVERY_COLUMNS)

    # 5. discovery C and D
    report.section(f"Discovery period, variants C and D ({EXPLORATORY_NOTE})")
    report.line(
        f"Fundamental columns before 2025 (K-108): {coverage.get('rows_with_trend', 0):,} "
        f"stock-days with a fundamental trend, first day {coverage.get('first_day') or 'none'}, "
        f"{coverage.get('tickers', 0)} stocks."
    )
    report.line()
    rows = []
    for variant in ("C_TECH_SECTOR_FUND", "D_FULL_STRUCTURED"):
        run = _main(discovery, variant)
        if run is None:
            report.line(
                f"- {LABEL[variant]}: {NO_COUNTERPART}: no fundamental trend exists before 2025, "
                "so the rule cannot be evaluated on the discovery period."
            )
        else:
            rows.append(_discovery_row(variant, run))
    if rows:
        report.line(
            "Only the days on which the fundamental layer exists are used; the window starts "
            f"with its first usable day (not before {FUNDAMENTAL_START}) and ends on "
            f"{DISCOVERY[1]}."
        )
        report.line()
        report.table(rows, DISCOVERY_COLUMNS)
        same = _same_trades_sentence(discovery, rate_rise)
        if same:
            report.line(same)
            report.line()
        window = discovery_window("C_TECH_SECTOR_FUND", coverage) or (None, DISCOVERY[1])
        report.line(
            f"The window runs {window[0]} to {window[1]}. Statements are inflation-adjusted "
            "under TMS 29 only from the 2024 year-end on (pre-registration section 1), and a "
            "report for that period is public only in 2025. Every statement behind these rows "
            "therefore describes a period before the adjustment began; the test period reads "
            "adjusted statements, a different basis. Read these rows as exploratory."
        )

    # 6. E
    report.section("Variant E on the discovery period")
    report.line(
        f"E has {NO_COUNTERPART}: KAP disclosures start in 2025, so the news condition "
        "cannot be evaluated before the test period. E is quoted from the test run only."
    )

    # 7. cost sensitivity
    report.section("Cost sensitivity, discovery")
    report.line(f"Label: {EXPLORATORY_NOTE}.")
    report.line()
    report.line(
        "The same signals and trades at three one-way costs. Entry and exit each pay the cost."
    )
    report.line()
    for title, getter in (
        ("Cumulative return (%)", lambda r: r.summary["cumulative_return_pct"]),
        ("Sharpe", lambda r: r.summary["sharpe"]),
        ("Win rate (%)", lambda r: r.summary["win_rate_pct"]),
    ):
        columns = [f"Variant: {title}", "Window", *(_pct_cost(c) for c in COSTS)]
        table = []
        for variant, by_cost in discovery.items():
            if not by_cost or MAIN_COST not in by_cost:
                continue
            table.append(
                (
                    LABEL[variant],
                    _window_text(variant, by_cost[MAIN_COST]),
                    *(getter(by_cost[c]) if c in by_cost else None for c in COSTS),
                )
            )
        report.table(table, columns)

    # 8. by year
    report.section("By year, discovery")
    report.line(f"Label: {EXPLORATORY_NOTE}.")
    report.line()
    rows = []
    for variant in strategies.VARIANTS:
        run = _main(discovery, variant)
        if run is None:
            continue
        for year, stats in engine._grouped(run.trades, lambda t: t.signal_date[:4]).items():
            rows.append(
                (
                    LABEL[variant],
                    year,
                    stats["trades"],
                    stats["win_rate_pct"],
                    stats["average_trade_return_pct"],
                )
            )
    report.line(f"Trades grouped by the year of their signal day, {_pct_cost(MAIN_COST)} per side.")
    report.line()
    report.table(rows, ["Variant", "Year", "Trades", "Win rate (%)", "Mean trade return (%)"])

    # 9. by regime
    report.section("By market regime")
    report.line(f"Label: {EXPLORATORY_NOTE}.")
    report.line()
    report.line(
        "Regime on the signal day: XU100 above (Uptrend) or below (Downtrend) its "
        f"{REGIME_WINDOW}-day average; days before {REGIME_WINDOW} closes exist are Undefined."
    )
    report.line()
    rows = []
    for variant in strategies.VARIANTS:
        run = _main(discovery, variant)
        if run is not None:
            rows += _regime_rows(f"{LABEL[variant]} (discovery)", run.summary)
    for variant in strategies.VARIANTS:
        if variant in recorded:
            rows += _regime_rows(f"{LABEL[variant]} (test, quoted)", recorded[variant])
    report.table(rows, ["Variant", "Regime", "Trades", "Win rate (%)", "Mean trade return (%)"])

    # 10. sample warnings
    report.section("Signal counts and sample warnings")
    rows = []
    for variant in strategies.VARIANTS:
        run = _main(discovery, variant)
        if run is not None:
            rows.append(_warning_row(variant, "discovery", run.summary))
        elif variant in ("C_TECH_SECTOR_FUND", "D_FULL_STRUCTURED", "E_FULL_CONTEXTUAL"):
            rows.append((LABEL[variant], "discovery", None, NO_COUNTERPART, "none"))
        if variant in recorded:
            rows.append(_warning_row(variant, "test (quoted)", recorded[variant]))
    report.table(rows, ["Variant", "Period", "Trades", "Sample warning", "Flags"])
    sentence = _count_sentence(recorded)
    if sentence:
        report.line(sentence)

    # 11. equity curves
    report.section("Equity curves")
    report.line(f"Label: {EXPLORATORY_NOTE}.")
    report.line()
    report.line(f"![Discovery equity curves]({image})")
    report.line()
    report.line(
        f"Growth of 1 at {_pct_cost(MAIN_COST)} per side on the discovery period, log scale, "
        "with equal-weight buy-and-hold of the same stocks and XU100 as dashed lines. C and D "
        "start on the first day of their window."
    )

    # 12. reading and limits
    report.section("Reading and limits")
    report.line("- No variant is selected as the best; all five are reported side by side.")
    trailing = _trailing_sentence(recorded)
    if trailing:
        report.line(f"- {trailing}")
    report.line(
        "- Discovery rows describe past prices under rules fixed in advance. They set no "
        "rule, and they were not used to change a rule."
    )
    report.line(
        "- Returns are nominal. Inflation was high in both periods, so a basket that is always "
        "invested gains from the price level alone; the strategies are in the market only part "
        "of the days."
    )
    report.line(
        "- C and D rest on a short window and few trades; E rests on the test period alone. "
        "Differences of a few trades are noise."
    )
    report.line(
        "- Costs, the holding period and the weighting are the pre-registered choices; the "
        "cost table shows how much the cost assumption moves the numbers."
    )
    return report


DISCOVERY_COLUMNS = [
    "Variant",
    "Window",
    "Trades",
    "Cumulative return (%)",
    "CAGR (%)",
    "Sharpe",
    "Max drawdown (%)",
    "Win rate (%)",
    "Mean trade return (%)",
    "Buy-and-hold (%)",
    "XU100 (%)",
    "Sector peers (%)",
    "Flags",
]


def _discovery_row(variant: str, run: VariantRun) -> tuple:
    s = run.summary
    return (
        LABEL[variant],
        _window_text(variant, run),
        s["trades"],
        s["cumulative_return_pct"],
        s["cagr_pct"],
        s["sharpe"],
        s["max_drawdown_pct"],
        s["win_rate_pct"],
        s["average_trade_return_pct"],
        s["benchmark_buy_and_hold_return_pct"],
        s["benchmark_xu100_return_pct"],
        s.get("benchmark_sector_peers_return_pct"),
        _flags(s),
    )


def _regime_rows(label: str, summary: Mapping) -> list[tuple]:
    return [
        (label, regime, stats["trades"], stats["win_rate_pct"], stats["average_trade_return_pct"])
        for regime, stats in (summary.get("by_regime") or {}).items()
    ]


def _warning_row(variant: str, period: str, summary: Mapping) -> tuple:
    return (
        LABEL[variant],
        period,
        summary.get("trades"),
        summary.get("sample_warning") or "none",
        _flags(summary),
    )


def generate(out_dir: Path) -> Path:
    """Write the report and its figure from the real data and the recorded test run."""
    inputs = load_inputs()
    discovery = discovery_runs(inputs)
    coverage = fundamental_coverage(inputs.features or {})
    window = discovery_window("C_TECH_SECTOR_FUND", coverage)
    rate_rise = rate_rise_filter_days(inputs.features or {}, window) if window else None
    report = build(
        test_period_numbers(0, key="backtests"), discovery, coverage, rate_rise=rate_rise
    )
    figure_runs = {v: runs[MAIN_COST] for v, runs in discovery.items() if runs}
    equity_figure(figure_runs, out_dir / IMAGE)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILENAME
    path.write_text(report.render(), encoding="utf-8", newline="\n")
    return path

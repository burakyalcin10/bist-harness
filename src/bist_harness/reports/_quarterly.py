"""Computation behind the Scenario 4 report (``reports/scenario4.py``): the fundamentals
public on each recorded event day, by statement layout (banks and insurers get their own
metrics), the valuation before and after, distributions and rank correlations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from bist_harness.data.fundamentals import Period
from bist_harness.reports._reversals import sample_note
from bist_harness.tools.disclosure import HORIZONS
from bist_harness.tools.events import state_frame
from bist_harness.tools.fundamentals import (
    Book,
    _growth,
    _ratio,
    fundamental_change,
    fundamental_metrics,
    latest_known_period,
    period_metrics,
)
from bist_harness.tools.indicators import add_all_indicators

if TYPE_CHECKING:
    from bist_harness.reports.scenario4 import Inputs


_FLOW_LABEL = {
    "industrial": "Revenue",
    "bank": "Net interest income",
    "insurance": "Gross written premiums",
}


def metric_columns(group: str) -> list[tuple[str, str]]:
    """The metrics shown for a statement layout: (key, label). Banks and insurers get their
    own list; EBITDA, liquidity and net-debt ratios do not exist for them (K-041)."""
    flow = _FLOW_LABEL[group]
    common = [
        ("revenue_qoq_pct", f"{flow}, quarter on quarter %"),
        ("revenue_q_yoy_pct", f"{flow}, quarter year on year %"),
        ("net_profit_qoq_pct", "Net income, quarter on quarter %"),
        ("net_profit_q_yoy_pct", "Net income, quarter year on year %"),
        ("revenue_yoy_pct", f"{flow}, year to date, nominal YoY %"),
        ("revenue_real_yoy_pct", f"{flow}, year to date, real YoY %"),
        ("net_profit_yoy_pct", "Net income, year to date, nominal YoY %"),
        ("net_profit_real_yoy_pct", "Net income, year to date, real YoY %"),
        ("roe_pct", "ROE %"),
    ]
    if group == "industrial":
        return [
            *common[:4],
            ("ebitda_qoq_pct", "EBITDA, quarter on quarter %"),
            ("ebitda_q_yoy_pct", "EBITDA, quarter year on year %"),
            *common[4:8],
            ("ebitda_yoy_pct", "EBITDA, year to date, nominal YoY %"),
            ("ebitda_real_yoy_pct", "EBITDA, year to date, real YoY %"),
            common[8],
            ("ebitda_margin_pct", "EBITDA margin %"),
            ("net_margin_pct", "Net margin %"),
            ("current_ratio", "Current ratio"),
            ("quick_ratio", "Quick ratio"),
            ("debt_to_equity", "Debt / equity"),
            ("net_debt_to_ebitda", "Net debt / EBITDA"),
        ]
    return [*common, ("roa_pct", "ROA %"), ("equity_to_assets_pct", "Equity / assets %")]


# year-on-year change of a ratio: (key of the change, metric, label per layout)
CHANGES = {
    "industrial": (
        ("roe_change_pp", "roe_pct", "ROE change (pp)"),
        ("ebitda_margin_change_pp", "ebitda_margin_pct", "EBITDA margin change (pp)"),
        ("net_margin_change_pp", "net_margin_pct", "Net margin change (pp)"),
        ("current_ratio_change", "current_ratio", "Current ratio change"),
        ("debt_to_equity_change", "debt_to_equity", "Debt / equity change"),
        ("net_debt_to_ebitda_change", "net_debt_to_ebitda", "Net debt / EBITDA change"),
    ),
    "bank": (
        ("roe_change_pp", "roe_pct", "ROE change (pp)"),
        ("roa_change_pp", "roa_pct", "ROA change (pp)"),
        ("equity_to_assets_change_pp", "equity_to_assets_pct", "Equity / assets change (pp)"),
    ),
}


CHANGES["insurance"] = CHANGES["bank"]


def _equity_to_assets(book: Book, period: Period) -> float | None:
    return _ratio(book.value(period, "equity"), book.value(period, "total_assets"), scale=100)


def _metrics(book: Book, period: Period, cpi: pd.Series | None) -> dict:
    out = period_metrics(book, period, cpi)
    out["equity_to_assets_pct"] = _equity_to_assets(book, period)
    return out


def _quarter_growth(book: Book, period: Period, cpi: pd.Series | None) -> dict:
    """Quarter-on-quarter and quarter year-on-year change of the three flows, each quarter
    on its own report's price level (as ``fundamental_change`` computes it)."""
    out = {}
    for field in ("revenue", "ebitda", "net_profit"):
        now = book.quarter(period, field, cpi)
        out[f"{field}_qoq_pct"] = _growth(now, book.quarter(period.previous(), field, cpi))
        out[f"{field}_q_yoy_pct"] = _growth(now, book.quarter(period.year_earlier(), field, cpi))
    return out


def _technical_state(frames: dict, ticker: str, day: str) -> str | None:
    """Supertrend (10, 3.0) state at the close before the event day: known before the
    report reached the price."""
    states = frames.get(ticker)
    if states is None:
        return None
    known = states.loc[: pd.Timestamp(day)]
    return None if known.empty else known["supertrend_state"].iloc[-1]


def _trend(value) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "No trend"
    return str(value)


def event_fundamentals(
    inputs: Inputs, events: Sequence[Mapping], *, end: str | None = None
) -> pd.DataFrame:
    """One row per event of ``reaction_study``: its reaction, the fundamentals public on its
    event day, the valuation before and after it and the technical state. Prices after
    ``end`` are not read (the indicators look back only, so this changes no value)."""
    books: dict[str, Book] = {}
    last = pd.Timestamp(end) if end is not None else None
    frames = {
        ticker: state_frame(
            add_all_indicators(history if last is None else history[history.index <= last])
        )
        for ticker, history in inputs.histories.items()
        if ticker in {e["ticker"] for e in events}
    }
    rows = []
    for event in events:
        ticker, day = event["ticker"], event["event_day"]
        book = books.setdefault(ticker, Book(inputs.statements, ticker, inputs.calendar))
        period = latest_known_period(inputs.calendar, ticker, day)
        row: dict = {
            "ticker": ticker,
            "event_day": day,
            "base_day": event.get("base_day"),
            "period": event.get("period"),
            "financial_group": book.group,
            "sector": inputs.groups[ticker].name if ticker in inputs.groups else "",
            "fundamental_trend": _trend(event.get("fundamental_trend")),
            "technical_state": _technical_state(frames, ticker, event.get("base_day") or day)
            or "unknown",
        }
        for horizon in HORIZONS:
            for kind in ("return", "abnormal_vs_index", "abnormal_vs_peers"):
                key = f"{kind}_{horizon}d_pct"
                row[key] = event.get(key)
        if period is not None:
            now = _metrics(book, period, inputs.cpi)
            year_ago = _metrics(book, period.year_earlier(), inputs.cpi)
            row.update({key: now.get(key) for key, _ in metric_columns("industrial")})
            row.update({key: now.get(key) for key, _ in metric_columns("bank")})
            row.update(_quarter_growth(book, period, inputs.cpi))
            for change, metric, _label in CHANGES[book.group]:
                a, b = now.get(metric), year_ago.get(metric)
                row[change] = None if a is None or b is None else round(a - b, 2)
            change = fundamental_change(
                inputs.statements, inputs.calendar, ticker=ticker, as_of=day, cpi=inputs.cpi
            )
            row["computed_trend"] = None if change is None else change["fundamental_trend"]
        raw = inputs.raw_prices.get(ticker)
        for when, as_of in (("before", event.get("base_day") or day), ("after", day)):
            found = fundamental_metrics(
                inputs.statements,
                inputs.calendar,
                ticker=ticker,
                as_of=as_of,
                cpi=inputs.cpi,
                raw_prices=raw,
            )
            for key in ("pe", "pb", "ev_ebitda"):
                row[f"{key}_{when}"] = None if found is None else found.get(key)
            row[f"valuation_period_{when}"] = None if found is None else found.get("period")
        rows.append(row)
    table = pd.DataFrame(rows)
    for key, _ in [*metric_columns("industrial"), *metric_columns("bank")]:
        if key not in table:
            table[key] = None
    return table


def _numbers(values) -> np.ndarray:
    return pd.to_numeric(pd.Series(values), errors="coerce").dropna().to_numpy(dtype=float)


def distribution(values) -> dict:
    """n, median, quartiles and the share above zero of a set of values."""
    found = _numbers(values)
    if not len(found):
        return {"n": 0, "median": None, "p25": None, "p75": None, "positive_pct": None}
    return {
        "n": int(len(found)),
        "median": round(float(np.median(found)), 2),
        "p25": round(float(np.percentile(found, 25)), 2),
        "p75": round(float(np.percentile(found, 75)), 2),
        "positive_pct": round(float((found > 0).mean() * 100), 2),
    }


def _distribution_rows(table: pd.DataFrame, columns: Sequence[tuple[str, str]]) -> list[dict]:
    rows = []
    for key, label in columns:
        found = distribution(table[key]) if key in table else distribution([])
        rows.append(
            {
                "Metric": label,
                "n": found["n"],
                "Median": found["median"],
                "P25": found["p25"],
                "P75": found["p75"],
                "Share > 0 %": found["positive_pct"],
                "Sample warning": sample_note(found["n"]),
            }
        )
    return rows


DISTRIBUTION_COLUMNS = ["Metric", "n", "Median", "P25", "P75", "Share > 0 %", "Sample warning"]


def _mean(values) -> float | None:
    found = _numbers(values)
    return round(float(found.mean()), 2) if len(found) else None


def reaction_row(part: pd.DataFrame, label: str) -> dict:
    """Mean abnormal returns of a set of events against XU100 and against the sector."""
    row: dict = {"Group": label, "Events": int(len(part))}
    for horizon in HORIZONS:
        row[f"vs XU100 {horizon}d %"] = _mean(part[f"abnormal_vs_index_{horizon}d_pct"])
    for horizon in HORIZONS:
        row[f"vs sector {horizon}d %"] = _mean(part[f"abnormal_vs_peers_{horizon}d_pct"])
    twenty = _numbers(part[f"abnormal_vs_index_{HORIZONS[-1]}d_pct"])
    row[f"Share > 0 vs XU100 {HORIZONS[-1]}d %"] = (
        round(float((twenty > 0).mean() * 100), 2) if len(twenty) else None
    )
    row["Sample warning"] = sample_note(int(len(part)))
    return row


def _reaction_columns() -> list[str]:
    return [
        "Group",
        "Events",
        *(f"vs XU100 {h}d %" for h in HORIZONS),
        *(f"vs sector {h}d %" for h in HORIZONS),
        f"Share > 0 vs XU100 {HORIZONS[-1]}d %",
        "Sample warning",
    ]


def rank_correlation(x, y) -> tuple[int, float | None]:
    """Spearman rank correlation of two aligned series and the number of pairs used."""
    pairs = pd.DataFrame(
        {
            "x": pd.to_numeric(pd.Series(x), errors="coerce").to_numpy(),
            "y": pd.to_numeric(pd.Series(y), errors="coerce").to_numpy(),
        }
    ).dropna()
    if len(pairs) < 3 or pairs["x"].nunique() < 2 or pairs["y"].nunique() < 2:
        return len(pairs), None
    rho = pairs["x"].rank().corr(pairs["y"].rank())
    return len(pairs), round(float(rho), 3)


def correlation_wording(rho: float | None) -> str:
    """Plain words for the strength of a rank correlation; never a causal claim."""
    if rho is None:
        return "not computable"
    size = abs(rho)
    if size < 0.1:
        return "no visible relation"
    if size < 0.3:
        return "weak"
    if size < 0.5:
        return "moderate"
    return "strong in this sample"


def _median(values) -> float | None:
    found = _numbers(values)
    return round(float(np.median(found)), 2) if len(found) else None

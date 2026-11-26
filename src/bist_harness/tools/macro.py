"""Macro context for a period (project brief, section 15).

Every value is what was public on the date it is reported for: a policy decision counts
from its date, a CPI figure from its release day. Nothing dated or released after the
period's end is used.
"""

from __future__ import annotations

import pandas as pd


def _empty(columns: list[str]) -> pd.DataFrame:
    return pd.DataFrame(columns=columns)


def _in_effect(table: pd.DataFrame, day: pd.Timestamp) -> pd.Series | None:
    """Last row with an effective date on or before ``day``."""
    rows = table[table["effective_date"] <= day]
    return rows.iloc[-1] if len(rows) else None


CLAIM_GRACE_DAYS = 2  # a speech may describe a decision that takes effect just after it


def ranges_around(
    table: pd.DataFrame, day: pd.Timestamp, *, grace_days: int = CLAIM_GRACE_DAYS
) -> list[tuple[float, float]]:
    """The ranges a statement made on ``day`` can be checked against.

    The range in effect on ``day`` and the ranges that take effect up to ``grace_days``
    calendar days after it (a decision announced on the day applies from the next day).
    In date order, without repeats; ``(rate, rate)`` for a table with a single ``rate``
    column; values rounded to two decimals.
    """
    if table is None or table.empty or "effective_date" not in table:
        return []
    day = pd.Timestamp(day)
    ordered = table.sort_values("effective_date")
    rows = []
    current = _in_effect(ordered, day)
    if current is not None:
        rows.append(current)
    ahead = ordered[
        (ordered["effective_date"] > day)
        & (ordered["effective_date"] <= day + pd.Timedelta(days=grace_days))
    ]
    rows.extend(row for _, row in ahead.iterrows())
    two_sided = "lower" in ordered and "upper" in ordered
    found: list[tuple[float, float]] = []
    for row in rows:
        low, high = (row["lower"], row["upper"]) if two_sided else (row["rate"], row["rate"])
        pair = (round(float(low), 2), round(float(high), 2))
        if pair not in found:
            found.append(pair)
    return found


def _number(row: pd.Series | None, column: str) -> float | None:
    return None if row is None else round(float(row[column]), 2)


def macro_context(series: dict[str, pd.DataFrame], *, start: str, end: str) -> dict:
    """Summarise FX, policy rate, Fed target and CPI between ``start`` and ``end``.

    ``series`` may lack any of ``fx``, ``policy_rate``, ``fed_target``, ``cpi``; a missing
    one gives ``None`` values and a warning.
    """
    first, last = pd.Timestamp(start), pd.Timestamp(end)
    warnings: list[str] = []
    output: dict = {"start": start, "end": end}

    fx = series.get("fx")
    starts_later = False
    for name in ("USDTRY", "EURTRY"):
        key = name.lower()
        values = fx[name].dropna() if fx is not None and name in fx else pd.Series(dtype=float)
        at_end, at_start = values.loc[:last], values.loc[:first]
        output.update({f"{key}_start": None, f"{key}_end": None, f"{key}_change_pct": None})
        if at_end.empty:
            continue
        output[f"{key}_end"] = round(float(at_end.iloc[-1]), 4)
        if at_start.empty:  # the period begins before the series does
            starts_later = True
            continue
        begin, finish = float(at_start.iloc[-1]), float(at_end.iloc[-1])
        output[f"{key}_start"] = round(begin, 4)
        output[f"{key}_change_pct"] = round((finish / begin - 1) * 100, 2)
    if output["usdtry_end"] is None and output["eurtry_end"] is None:
        warnings.append("NO_FX_DATA: no exchange-rate data for the period.")
    elif starts_later:
        warnings.append(
            f"FX_DATA_STARTS_LATER: exchange rates begin after {start}; the start value "
            "and the change over the period are not available."
        )

    policy = series.get("policy_rate")
    if policy is None:
        policy = _empty(["effective_date", "rate"])
    at_start, at_end = _in_effect(policy, first), _in_effect(policy, last)
    if at_end is None:
        warnings.append(f"NO_POLICY_RATE_DATA: no TCMB policy decision known by {end}.")
    inside = policy[(policy["effective_date"] > first) & (policy["effective_date"] <= last)]
    output["policy_rate_start"] = _number(at_start, "rate")
    output["policy_rate_end"] = _number(at_end, "rate")
    output["policy_rate_change_pp"] = (
        None
        if at_start is None or at_end is None
        else round(float(at_end["rate"] - at_start["rate"]), 2)
    )
    output["policy_rate_changes"] = int(len(inside))
    output["last_policy_decision_date"] = (
        None if at_end is None else str(pd.Timestamp(at_end["effective_date"]).date())
    )

    fed = series.get("fed_target")
    if fed is None:
        fed = _empty(["effective_date", "lower", "upper"])
    fed_start, fed_end = _in_effect(fed, first), _in_effect(fed, last)
    if fed_end is None:
        warnings.append(f"NO_FED_TARGET_DATA: no Federal Reserve target known by {end}.")
    output["fed_target_lower_start"] = _number(fed_start, "lower")
    output["fed_target_upper_start"] = _number(fed_start, "upper")
    output["fed_target_lower_end"] = _number(fed_end, "lower")
    output["fed_target_upper_end"] = _number(fed_end, "upper")
    output["fed_changes"] = int(
        ((fed["effective_date"] > first) & (fed["effective_date"] <= last)).sum()
    )

    cpi = series.get("cpi")
    if cpi is None:
        cpi = _empty(["period", "annual_pct", "monthly_pct", "published"])
    public = cpi[cpi["published"] <= last]
    latest = public.sort_values("period").iloc[-1] if len(public) else None
    if latest is None:
        warnings.append(f"NO_CPI_DATA: no consumer-price figure published by {end}.")
    output["cpi_period"] = (
        None if latest is None else pd.Timestamp(latest["period"]).strftime("%Y-%m")
    )
    output["cpi_annual_pct"] = _number(latest, "annual_pct")
    output["cpi_monthly_pct"] = _number(latest, "monthly_pct")
    output["cpi_published"] = (
        None if latest is None else str(pd.Timestamp(latest["published"]).date())
    )
    output["warnings"] = warnings
    return output

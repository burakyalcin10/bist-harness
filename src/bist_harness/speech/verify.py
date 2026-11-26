"""Check a speech claim against the system's own rate series (EC-017b, spec 8.1).

Only a policy-rate statement can be checked: a target range for the Fed series, a single
level for the TCMB series. Everything else (other topics, projections, changes) has no
counterpart in the data and is ``unverifiable``; it is never forced into ``verified``.
"""

from __future__ import annotations

import math

import pandas as pd

from bist_harness.speech.features import has_rate_phrase
from bist_harness.tools.macro import ranges_around

VERIFIED, CONTRADICTED, UNVERIFIABLE = "verified", "contradicted", "unverifiable"
_CHECKED_KIND = {"fed_target": "range", "policy_rate": "level"}
_TOLERANCE = 0.005  # the series are stored at two decimals


def verify_claim(
    claim: dict, *, meeting_date: str, rate_series: str, table: pd.DataFrame | None
) -> tuple[str, str | None]:
    """``(status, checked_against)``: the claim against the range in force on ``meeting_date``
    or taking effect within ``CLAIM_GRACE_DAYS`` after it."""
    checkable = (
        claim.get("topic") == "interest_rates"
        and claim.get("unit") == "percent"
        and claim.get("kind") == _CHECKED_KIND.get(rate_series)
        and has_rate_phrase(str(claim.get("sentence", "")))
    )
    if not checkable or table is None:
        return UNVERIFIABLE, None
    ranges = ranges_around(table, pd.Timestamp(meeting_date))
    if not ranges:
        return UNVERIFIABLE, None
    lower, upper = float(claim["lower"]), float(claim["upper"])
    for low, high in ranges:
        if math.isclose(low, lower, abs_tol=_TOLERANCE) and math.isclose(
            high, upper, abs_tol=_TOLERANCE
        ):
            return VERIFIED, rate_series
    return CONTRADICTED, rate_series

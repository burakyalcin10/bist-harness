"""Condition defects of planned-path tool turns (WSP-2, plan Task 2)."""

import json

import numpy as np
import pandas as pd

from bist_harness.wsp.conditions import DEGENERATE_SHARE, condition_defects, condition_review
from bist_harness.wsp.practice import TurnPrompt

P = {"label": "a", "start": "2025-01-01", "end": "2025-12-31"}
DAYS = pd.bdate_range("2024-06-01", "2025-12-31")


def _frame() -> pd.DataFrame:
    n = len(DAYS)
    close = pd.Series(50 + 10 * np.sin(np.arange(n) / 9), index=DAYS)
    frame = pd.DataFrame(index=DAYS)
    frame["CLOSE"] = close
    frame["LOW"] = close - 1
    frame["RSI_14"] = 50 + 25 * np.sin(np.arange(n) / 7)
    # the lower band sits under the low except on every 16th day, where the low touches it
    lower = close - 6
    touch = np.arange(n) % 16 == 0
    lower[touch] = close[touch] - 0.5
    frame["BB_LOWER"] = lower
    return frame


FRAME = _frame()


def frames(ticker, start, end):
    return FRAME if ticker == "ASELS" else None


def _prompt():
    return TurnPrompt(
        record_id="D1:RUN_PATTERN_AND_REVERSAL_ANALYSIS:S1",
        kind="tool",
        messages=[{"role": "user", "content": "soru"}],
        tools=[],
        reference={"state": "RUN_PATTERN_AND_REVERSAL_ANALYSIS", "question": "soru"},
    )


def _scan(*conditions, match="ALL", ticker="ASELS", periods=(P,)):
    return {
        "name": "scan_events",
        "arguments": {
            "ticker": ticker,
            "periods": list(periods),
            "conditions": list(conditions),
            "match": match,
            "forward_days": [5],
        },
    }


def _reply(*calls):
    return {"tool_calls": [{"function": c} for c in calls]}


def test_band_left_of_price_that_holds_almost_every_day_is_degenerate():
    """Dev D08/D10 without G-32: BB_LOWER <= CLOSE (the close is above its lower band)."""
    call = _scan({"series": "BB_LOWER", "op": "<=", "value_series": "CLOSE"})
    assert DEGENERATE_SHARE == 0.9
    assert condition_defects(_prompt(), _reply(call), frames) == {"degenerate"}


def test_close_below_tiny_constant_is_degenerate():
    """Set 5 V03: CLOSE <= 2 on a stock that trades at 40-60."""
    call = _scan(
        {"series": "RSI_14", "op": ">", "value": 70}, {"series": "CLOSE", "op": "<=", "value": 2}
    )
    assert condition_defects(_prompt(), _reply(call), frames) == {"degenerate"}


def test_low_touches_lower_band_is_not_a_defect():
    call = _scan({"series": "LOW", "op": "<=", "value_series": "BB_LOWER"})
    assert condition_defects(_prompt(), _reply(call), frames) == set()


def test_degenerate_exit_conditions_count_too():
    call = _scan({"series": "RSI_14", "op": "<", "value": 30})
    call = {
        "name": "backtest_rule",
        "arguments": {
            **call["arguments"],
            "entry": "NEXT_OPEN",
            "hold_days": 10,
            "exit_conditions": [{"series": "CLOSE", "op": ">", "value": 1}],
        },
    }
    assert condition_defects(_prompt(), _reply(call), frames) == {"degenerate"}


def test_unknown_ticker_or_empty_period_is_not_a_defect():
    bad_ticker = _scan({"series": "CLOSE", "op": "<=", "value": 2}, ticker="HEKTS")
    empty = _scan(
        {"series": "CLOSE", "op": "<=", "value": 2},
        periods=({"label": "x", "start": "2030-01-01", "end": "2030-06-30"},),
    )
    review = condition_review([_prompt(), _prompt()], [_reply(bad_ticker), _reply(empty)], frames)
    assert review.defective_turns == 0
    assert review.unevaluable == 2
    assert review.calls == 2


def test_unparsed_and_no_call_are_counter_evidence():
    review = condition_review(
        [_prompt(), _prompt(), _prompt()],
        [
            "",  # no call
            '<tool_call>\n{"name": "scan_events", "arguments": {"ticker": ',  # broken
            _reply(_scan({"series": "BB_LOWER", "op": "<=", "value_series": "CLOSE"})),
        ],
        frames,
    )
    assert review.turns == 3
    assert review.no_call == 1
    assert review.unparsed == 1
    assert review.defective_turns == 1
    assert review.by_defect == {"degenerate": 1}


def test_review_is_json_ready():
    review = condition_review([_prompt()], [""], frames)
    assert json.loads(json.dumps(review.to_dict()))["no_call"] == 1


def test_band_left_of_price_inside_an_all_set_is_degenerate():
    """Dev D08 (practice C009): RSI_14 < 30 and BB_LOWER <= CLOSE. The set is rare because
    of RSI, but the band condition alone holds on almost every day: it is reversed."""
    call = _scan(
        {"series": "RSI_14", "op": "<", "value": 30},
        {"series": "BB_LOWER", "op": "<=", "value_series": "CLOSE"},
    )
    assert condition_defects(_prompt(), _reply(call), frames) == {"degenerate"}


def test_a_series_compared_with_itself_is_degenerate():
    """Practice C036: MACD_SIGNAL CROSSES_ABOVE MACD_SIGNAL never holds."""
    call = _scan({"series": "RSI_14", "op": "CROSSES_ABOVE", "value_series": "RSI_14"})
    assert condition_defects(_prompt(), _reply(call), frames) == {"degenerate"}


def test_any_over_volume_and_two_returns_is_flattened_or():
    """Set 4 U12 (practice C055): "volume >= 2.5x and (return >= 5% or <= -5%)" written as
    one ANY over all three conditions: any high-volume day counts."""
    call = _scan(
        {"series": "RSI_14", "op": ">=", "value": 70},
        {"series": "LOW", "op": ">=", "value": 55},
        {"series": "LOW", "op": "<=", "value": 42},
        match="ANY",
    )
    assert condition_defects(_prompt(), _reply(call), frames) == {"flattened_or"}


def test_any_over_one_series_both_ways_is_not_flattened_or():
    """Golden and death cross in one ANY (practice C054) is one series both ways: no A."""
    call = _scan(
        {"series": "RSI_14", "op": "CROSSES_ABOVE", "value": 70},
        {"series": "RSI_14", "op": "CROSSES_BELOW", "value": 30},
        match="ANY",
    )
    assert condition_defects(_prompt(), _reply(call), frames) == set()


def test_price_inside_a_band_is_degenerate_whatever_the_share():
    """Practice C009: in a sell-off window BB_LOWER <= CLOSE held on 84% of the days, under
    the share threshold. An event is the outside of a band (below the lower, above the
    upper); a static comparison that puts the price inside it is not one."""
    stressed = FRAME.copy()
    stressed["BB_LOWER"] = stressed["CLOSE"] + np.where(np.arange(len(FRAME)) % 2 == 0, 1, -1)

    def half(ticker, start, end):
        return stressed

    for condition in (
        {"series": "BB_LOWER", "op": "<=", "value_series": "CLOSE"},
        {"series": "CLOSE", "op": ">", "value_series": "BB_LOWER"},
    ):
        assert condition_defects(_prompt(), _reply(_scan(condition)), half) == {"degenerate"}
    outside = _scan({"series": "CLOSE", "op": "<", "value_series": "BB_LOWER"})
    assert condition_defects(_prompt(), _reply(outside), half) == set()


def test_ema_series_are_price_levels():
    from bist_harness.wsp.conditions import PRICE_LEVELS

    assert PRICE_LEVELS.match("EMA_50") and PRICE_LEVELS.match("SMA_200")
    assert not PRICE_LEVELS.match("RSI_14")

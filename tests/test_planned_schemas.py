"""Tool definitions and call checks of the planned path (design 2026-12-02 §4, §5, §8)."""

import copy

import pytest

from bist_harness.tools.planned_schemas import PLANNED_SCHEMAS, PLANNED_TOOLS, semantic_problem
from bist_harness.tools.schemas import TOOL_SCHEMAS, to_ollama_tools, validate_tool_call

P = [{"label": "a", "start": "2024-01-01", "end": "2024-12-31"}]
RSI30 = {"series": "RSI_14", "op": "<", "value": 30}


def test_legacy_table_and_tools_are_unchanged():
    assert set(PLANNED_TOOLS).isdisjoint(TOOL_SCHEMAS)
    assert TOOL_SCHEMAS["detect_reversal_events"]["parameters"]["properties"]["forward_days"][
        "enum"
    ] == [1, 3, 5, 10]
    legacy = to_ollama_tools()
    assert [t["function"]["name"] for t in legacy] == list(TOOL_SCHEMAS)
    for tool in legacy:
        assert (
            tool["function"]["parameters"] == TOOL_SCHEMAS[tool["function"]["name"]]["parameters"]
        )


def test_planned_overlay_accepts_twenty_days_only_on_the_planned_path():
    call = {
        "ticker": "PGSUS",
        "start": "2024-01-01",
        "end": "2024-12-31",
        "event_type": "BOLLINGER_LOWER_TOUCH",
        "forward_days": 20,
    }
    assert validate_tool_call("detect_reversal_events", call) is not None
    assert validate_tool_call("detect_reversal_events", call, planned=True) is None
    planned = to_ollama_tools(["detect_reversal_events", "scan_events"], planned=True)
    enum = planned[0]["function"]["parameters"]["properties"]["forward_days"]["enum"]
    assert enum == [1, 3, 5, 10, 20]
    with pytest.raises(KeyError):
        to_ollama_tools(["scan_events"])  # not offered on the legacy path


def _scan(**overrides):
    call = {
        "ticker": "PGSUS",
        "periods": copy.deepcopy(P),
        "conditions": [dict(RSI30)],
        "match": "ALL",
        "forward_days": [5, 10],
    }
    call.update(overrides)
    return call


def test_valid_planned_calls_pass():
    assert validate_tool_call("scan_events", _scan(), planned=True) is None
    rule = {
        "ticker": "KRDMD",
        "periods": P,
        "conditions": [RSI30, {"series": "CLOSE", "op": "<", "value_series": "BB_LOWER"}],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": 10,
    }
    assert validate_tool_call("backtest_rule", rule, planned=True) is None
    stats = {"tickers": ["TUPRS", "KRDMD"], "periods": P, "measures": ["RETURN"]}
    assert validate_tool_call("window_stats", stats, planned=True) is None


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"conditions": []}, "conditions must not be empty"),
        ({"conditions": [{"series": "RSI_14", "op": "<"}]}, "exactly one of value"),
        (
            {"conditions": [{"series": "RSI_14", "op": "<", "value": 30, "value_series": "CLOSE"}]},
            "exactly one of value",
        ),
        ({"periods": []}, "periods must not be empty"),
        ({"periods": [{"label": "a", "start": "2025-01-01", "end": "2024-01-01"}]}, "not be after"),
        ({"periods": [{"label": "a", "start": "2024-01", "end": "2024-12-31"}]}, "YYYY-MM-DD"),
        ({"periods": [{"label": "a", "start": "2024-01-01"}]}, "misses key"),
        ({"conditions": [{"series": "RSI", "op": "<", "value": 30}]}, "must be one of"),
        ({"conditions": [{"series": "RSI_14", "op": "<", "value": 30, "x": 1}]}, "unexpected key"),
        ({"forward_days": [0]}, "between 1 and 120"),
        ({"forward_days": [121]}, "between 1 and 120"),
        ({"forward_days": [1, 2, 3, 4, 5, 6, 7]}, "at most 6"),
    ],
)
def test_semantic_checks(overrides, fragment):
    problem = validate_tool_call("scan_events", _scan(**overrides), planned=True)
    assert problem is not None and fragment in problem


@pytest.mark.parametrize("hold", [0, 61])
def test_hold_days_range(hold):
    rule = {
        "ticker": "KRDMD",
        "periods": P,
        "conditions": [RSI30],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": hold,
    }
    assert "hold_days" in validate_tool_call("backtest_rule", rule, planned=True)


def test_dates_required_for_at_dates():
    call = {"ticker": "PGSUS", "periods": P, "at": "DATES", "fields": ["RSI_14"]}
    assert "dates" in validate_tool_call("indicator_values", call, planned=True)


def test_planned_table_is_legacy_plus_new():
    assert set(PLANNED_SCHEMAS) == set(TOOL_SCHEMAS) | set(PLANNED_TOOLS)


def test_laggard_and_split_semantic_checks():
    base = {"start": "2025-01-01", "end": "2026-06-30", "forward_days": [20, 60]}
    assert "sector or benchmark" in semantic_problem("laggard_catchup", base)
    assert semantic_problem("laggard_catchup", {**base, "benchmark": "XBANK"}) is None
    assert "lookback_days" in semantic_problem(
        "laggard_catchup", {**base, "benchmark": "XBANK", "lookback_days": 1}
    )
    split = {"ticker": "XU100", "close_above": "SMA_200"}
    assert validate_tool_call("scan_events", {**_scan(), "split": split}, planned=True) is None
    split_100 = {"ticker": "XU100", "close_above": "SMA_100"}
    assert validate_tool_call("scan_events", {**_scan(), "split": split_100}, planned=True) is None
    old_shape = {"ticker": "XU100", "series": "SMA_200", "op": "<"}
    assert validate_tool_call("scan_events", {**_scan(), "split": old_shape}, planned=True)
    assert (
        validate_tool_call("laggard_catchup", {**base, "benchmark": "XBANK"}, planned=True) is None
    )


def test_g19_semantic_checks():
    rule = {
        "ticker": "PGSUS",
        "periods": P,
        "conditions": [{"series": "CLOSE", "op": ">", "value_series": "CHANNEL_HIGH_20"}],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": 120,
    }
    assert "up to 250" in validate_tool_call("backtest_rule", rule, planned=True)
    exit_rule = [{"series": "CLOSE", "op": "<", "value_series": "CHANNEL_LOW_10"}]
    assert (
        validate_tool_call("backtest_rule", {**rule, "exit_conditions": exit_rule}, planned=True)
        is None
    )
    one = {"tickers": ["PGSUS"], "start": "2024-01-01", "end": "2024-12-31"}
    assert "two tickers" in validate_tool_call("correlation", one, planned=True)
    dist = {"ticker": "PGSUS", "start": "2024-01-01", "end": "2024-12-31", "exclude_days": [50]}
    assert "exclude_days" in validate_tool_call("return_distribution", dist, planned=True)


AGREE = {"ticker": "ASELS", "start": "2024-11-28", "end": "2026-11-16"}


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({}, None),
        ({"indicators": ["RSI", "MACD"], "rsi_mode": "EXTREMES", "forward_days": [10]}, None),
        ({"indicators": []}, "indicators must not be empty"),
        ({"indicators": ["RSI"]}, "at least two indicators"),
        ({"indicators": ["RSI", "STOCH"]}, "must be one of"),
        ({"rsi_mode": "LEVEL"}, "must be one of"),
    ],
)
def test_indicator_agreement_checks(overrides, fragment):
    problem = validate_tool_call("indicator_agreement", {**AGREE, **overrides}, planned=True)
    if fragment is None:
        assert problem is None
    else:
        assert problem is not None and fragment in problem


@pytest.mark.parametrize(("days", "ok"), [(2, True), (250, True), (1, False), (251, False)])
def test_window_days_range(days, ok):
    stats = {"tickers": ["ASELS"], "periods": P, "measures": ["BEST_WINDOW"], "window_days": days}
    problem = validate_tool_call("window_stats", stats, planned=True)
    assert (problem is None) == ok, problem


def test_forward_days_are_free_between_1_and_120():
    items = PLANNED_SCHEMAS["scan_events"]["parameters"]["properties"]["forward_days"]["items"]
    assert "enum" not in items
    assert validate_tool_call("scan_events", _scan(forward_days=[2, 40, 120]), planned=True) is None
    squeeze = {"ticker": "ASELS", "start": "2024-01-01", "end": "2024-12-31", "forward_days": 120}
    assert validate_tool_call("find_squeezes", squeeze, planned=True) is None
    problem = validate_tool_call("find_squeezes", {**squeeze, "forward_days": 121}, planned=True)
    assert problem is not None and "between 1 and 120" in problem


def test_exit_timing_needs_exit_conditions():
    rule = {
        "ticker": "ASELS",
        "periods": P,
        "conditions": [RSI30],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": 10,
        "exit_timing": "NEXT_OPEN",
    }
    problem = validate_tool_call("backtest_rule", rule, planned=True)
    assert problem is not None and "only with exit_conditions" in problem
    exit_rsi = [{"series": "RSI_14", "op": ">", "value": 70}]
    assert (
        validate_tool_call("backtest_rule", {**rule, "exit_conditions": exit_rsi}, planned=True)
        is None
    )


@pytest.mark.parametrize(
    "condition",
    [
        {"series": "BB_LOWER", "op": "<=", "value": 0},
        {"series": "CLOSE", "op": "<", "value": 0},
        {"series": "LOW", "op": ">=", "value": 0},
        {"series": "SMA_50", "op": "CROSSES_BELOW", "value": -1},
        {"series": "CHANNEL_HIGH_20", "op": ">", "value": 0.0},
    ],
)
def test_price_level_against_zero_is_rejected_with_a_hint(condition):
    # G-30: a price level is always above 0, so the condition holds on every day or on none
    problem = validate_tool_call("scan_events", _scan(conditions=[condition]), planned=True)
    assert problem is not None
    assert f"{condition['series']} is a price level" in problem
    assert "value_series" in problem and "LOW <= BB_LOWER" in problem
    rule = {
        "ticker": "KRDMD",
        "periods": P,
        "conditions": [RSI30],
        "match": "ALL",
        "entry": "NEXT_OPEN",
        "hold_days": 10,
        "exit_conditions": [condition],
    }
    problem = validate_tool_call("backtest_rule", rule, planned=True)
    assert problem is not None and "price level" in problem


@pytest.mark.parametrize(
    "condition",
    [
        {"series": "MACD", "op": "CROSSES_ABOVE", "value": 0},
        {"series": "RETURN_1D", "op": "<", "value": 0},
        {"series": "RSI_14", "op": "<=", "value": 30},
        {"series": "BB_PERCENT_B", "op": "<=", "value": 0},
        {"series": "CLOSE", "op": ">", "value": 100},
        {"series": "LOW", "op": "<=", "value_series": "BB_LOWER"},
    ],
)
def test_signed_series_and_positive_levels_still_pass(condition):
    assert validate_tool_call("scan_events", _scan(conditions=[condition]), planned=True) is None


@pytest.mark.parametrize("tool", ["scan_events", "backtest_rule"])
def test_descriptions_explain_any_and_the_left_side_of_a_condition(tool):
    """Decision G-32: "A and (B or C)" is not one flat match (set 2 N11, set 4 U12 used ANY
    over all three), and "the low touches the lower band" is LOW <= BB_LOWER, not
    BB_LOWER <= CLOSE (dev D10)."""
    (spec,) = to_ollama_tools([tool], planned=True)
    properties = spec["function"]["parameters"]["properties"]
    match = properties["match"]["description"]
    assert "ANY: at least one condition holds" in match
    assert "separate calls with ALL" in match
    conditions = properties["conditions"]["description"]
    assert "series is the left side" in conditions
    assert "LOW <= BB_LOWER" in conditions and "touches the lower band" in conditions


def test_window_stats_description_does_not_list_the_move_indicators():
    """Decision K-172: naming RSI(14), %B and the volume ratio of the move in the tool
    description made the model ask for all eight measures (dev D02, D11) and move D08 off
    scan_events; with only that sentence taken out, D02/D08/D11 called what they needed.
    The output still carries the move's indicator state (G-33)."""
    (spec,) = to_ollama_tools(["window_stats"], planned=True)
    description = spec["function"]["description"]
    assert "RSI" not in description and "%B" not in description
    assert "volume ratio" not in description


def test_split_description_names_the_stock_itself_and_the_market():
    """G-39: set 7 X02 split a stock's regime by XU100, the schema's only example; the
    example now names the scanned stock itself and the market, and no stock code to copy."""
    import re

    from bist_harness.harness.planned import known_symbol

    split = PLANNED_SCHEMAS["scan_events"]["parameters"]["properties"]["split"]
    text = " ".join([split["description"], split["properties"]["ticker"]["description"]])
    assert "itself" in split["description"] and "XU100" in split["description"]
    codes = {w for w in re.findall(r"\b[A-Z][A-Z0-9]{2,5}\b", text) if known_symbol(w)}
    assert codes == {"XU100"}

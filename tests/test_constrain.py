"""The intent-bound tool-call schema of the constrained tool turn (EC-056, K-096)."""

import itertools
import json

import pytest

from bist_harness.data import peers
from bist_harness.harness import machine
from bist_harness.harness.constrain import MAX_CALLS, parse_constrained, tool_call_schema
from bist_harness.harness.intent import Intent
from bist_harness.harness.routes import ALLOWED_TOOLS
from bist_harness.tools.schemas import TOOL_SCHEMAS, to_ollama_tools

PERIOD = {"start": "2025-01-02", "end": "2025-06-30"}
THYAO = Intent("PRICE_SUMMARY", "THYAO", None, *PERIOD.values(), None, "en")
AIRLINES = Intent("SECTOR_LAGGARD", None, "Airlines", *PERIOD.values(), "2025-06-27", "en")
BANKING = Intent("SECTOR_LAGGARD", None, "Banking", *PERIOD.values(), None, "en")
UNDATED = Intent("SECTOR_LAGGARD", None, None, None, None, None, "en")
BANKS = list(peers.resolve_sector("Banking").universe)
# states the model answers (the harness runs check_data_quality and build_evidence_bundle)
MODEL_STATES = [
    state
    for state, tools in ALLOWED_TOOLS.items()
    if tools
    and not any("analysis_id" in TOOL_SCHEMAS[t]["parameters"]["properties"] for t in tools)
]


def branches(schema: dict) -> dict[str, dict]:
    """Each tool of the schema with its ``arguments`` schema (state order)."""
    calls = schema["properties"]["calls"]["items"]["anyOf"]
    return {b["properties"]["tool"]["const"]: b["properties"]["arguments"] for b in calls}


def reply(*calls: tuple[str, dict]) -> str:
    return json.dumps({"calls": [{"tool": n, "arguments": a} for n, a in calls]})


def test_schema_enumerates_only_the_states_allowed_tools():
    state = "LOAD_MARKET_DATA"
    schema = tool_call_schema(state, THYAO, to_ollama_tools(ALLOWED_TOOLS[state]))
    assert schema["type"] == "object"
    assert schema["required"] == ["calls"]
    assert schema["additionalProperties"] is False
    calls = schema["properties"]["calls"]
    assert (calls["type"], calls["minItems"], calls["maxItems"]) == ("array", 1, MAX_CALLS)
    assert list(branches(schema)) == list(ALLOWED_TOOLS[state])
    for branch in calls["items"]["anyOf"]:  # a tool and its arguments belong together
        assert branch["required"] == ["tool", "arguments"]
        assert branch["additionalProperties"] is False
    # a tool offered but not allowed in the state is left out; so is one not offered
    offered = to_ollama_tools(["run_backtest", "get_index_history"])
    assert list(branches(tool_call_schema(state, THYAO, offered))) == ["get_index_history"]
    # every branch is the tool's own parameter schema, closed to other keys
    for name, arguments in branches(schema).items():
        params = TOOL_SCHEMAS[name]["parameters"]
        assert arguments["required"] == params["required"]
        assert set(arguments["properties"]) == set(params["properties"])
        assert arguments["additionalProperties"] is False


def test_schema_pins_ticker_and_dates_to_the_intent():
    tools = to_ollama_tools()
    market = branches(tool_call_schema("LOAD_MARKET_DATA", THYAO, tools))
    stock = market["get_stock_history"]["properties"]
    assert stock["ticker"]["const"] == "THYAO"
    assert (stock["start"]["const"], stock["end"]["const"]) == tuple(PERIOD.values())
    assert "const" not in market["get_index_history"]["properties"]["index"]
    backtest = branches(tool_call_schema("RUN_BACKTEST", THYAO, tools))["run_backtest"]
    assert backtest["properties"]["universe"]["items"]["const"] == "THYAO"
    # as_of is the date the call check requires: the intent's as_of, else its end
    funds = branches(tool_call_schema("LOAD_FUNDAMENTALS", THYAO, tools))
    assert funds["get_fundamental_metrics"]["properties"]["as_of"]["const"] == PERIOD["end"]
    sector = branches(tool_call_schema("RUN_SECTOR_RELATIVE_ANALYSIS", AIRLINES, tools))
    ranking = sector["rank_sector_relative_strength"]["properties"]
    assert ranking["as_of"]["const"] == "2025-06-27"
    # the sector is an enum: the intent's own name, its peer group and the parts of the
    # group's name that mean it; the call check accepts every one
    assert ranking["sector"]["enum"][:2] == ["Airlines", "Airlines / Transport"]
    assert {peers.sector_group(n) for n in ranking["sector"]["enum"]} == {"Airlines / Transport"}
    # a stock-only intent: the stock's group
    own = branches(tool_call_schema("RUN_SECTOR_RELATIVE_ANALYSIS", THYAO, tools))
    assert own["rank_sector_relative_strength"]["properties"]["sector"]["enum"][:2] == [
        "Airlines / Transport",
        "Airlines",
    ]
    # a sector question: any stock of the group, in a ticker and in a backtest universe
    banking = branches(tool_call_schema("RUN_BACKTEST", BANKING, tools))["run_backtest"]
    assert banking["properties"]["universe"]["items"]["enum"] == BANKS
    technicals = branches(tool_call_schema("CALCULATE_TECHNICALS", BANKING, tools))
    assert technicals["calculate_indicators"]["properties"]["ticker"]["enum"] == BANKS


def test_schema_pins_the_event_the_question_names():
    tools = to_ollama_tools()
    question = "Did THYAO fall after touching the upper Bollinger band (bearish)?"
    pattern = "RUN_PATTERN_AND_REVERSAL_ANALYSIS"
    event = branches(tool_call_schema(pattern, THYAO, tools, question=question))[
        "detect_reversal_events"
    ]
    assert event["properties"]["event_type"]["enum"] == ["BOLLINGER_UPPER_TOUCH"]
    free = branches(tool_call_schema(pattern, THYAO, tools))["detect_reversal_events"]
    assert (
        free["properties"]["event_type"]
        == (TOOL_SCHEMAS["detect_reversal_events"]["parameters"]["properties"]["event_type"])
    )


def test_schema_leaves_unset_intent_fields_free():
    tools = to_ollama_tools()
    for state in ("LOAD_MARKET_DATA", "RUN_SECTOR_RELATIVE_ANALYSIS", "LOAD_FUNDAMENTALS"):
        for name, arguments in branches(tool_call_schema(state, UNDATED, tools)).items():
            assert arguments == TOOL_SCHEMAS[name]["parameters"]
    # a sector question names no stock: the ticker is any stock of the group
    stock = branches(tool_call_schema("LOAD_MARKET_DATA", AIRLINES, tools))["get_stock_history"]
    assert "const" not in stock["properties"]["ticker"]
    assert stock["properties"]["start"]["const"] == PERIOD["start"]
    # the tool's own schemas are not changed by pinning
    ticker = TOOL_SCHEMAS["get_stock_history"]["parameters"]["properties"]["ticker"]
    assert "const" not in ticker and "enum" not in ticker
    assert (
        "const" not in TOOL_SCHEMAS["run_backtest"]["parameters"]["properties"]["universe"]["items"]
    )


def _values(spec: dict) -> list:
    """Every value a pinned property allows, else one valid stand-in."""
    if "const" in spec:
        return [spec["const"]]
    if "enum" in spec:
        return list(spec["enum"])
    if spec["type"] == "array":
        return (
            [[value] for value in _values(spec["items"])]
            if spec["items"].keys()
            & {
                "const",
                "enum",
            }
            else [[]]
        )
    return {"string": ["XU100"], "integer": [4], "number": [0.015]}[spec["type"]]


def _calls(arguments: dict) -> list[dict]:
    """One call per allowed value of each property, the other properties at their first."""
    choices = {key: _values(spec) for key, spec in arguments["properties"].items()}
    first = {key: values[0] for key, values in choices.items()}
    return [{**first, key: value} for key, values in choices.items() for value in values]


QUESTIONS = ["", "Did the stock bounce after touching the lower Bollinger band?"]


@pytest.mark.parametrize(
    ("intent", "question"),
    list(itertools.product([THYAO, BANKING, AIRLINES], QUESTIONS))
    + [(THYAO, "Was there a bearish RSI or Bollinger signal?")],
)
def test_every_schema_valid_call_passes_the_call_check(intent, question):
    tools = to_ollama_tools()
    checked = 0
    for state in MODEL_STATES:
        schema = tool_call_schema(state, intent, tools, question=question)
        for name, arguments in branches(schema).items():
            for call in _calls(arguments):
                assert parse_constrained(reply((name, call)), schema) == [(name, call)]
                problem = machine.check_call(
                    state, name, call, intent, analysis_id="AN-x", question=question
                )
                assert problem is None, (state, name, call, problem)
                checked += 1
    assert checked > 50


def test_parse_constrained_reads_a_valid_reply_and_rejects_others():
    schema = tool_call_schema("LOAD_MARKET_DATA", THYAO, to_ollama_tools())
    stock = ("get_stock_history", {"ticker": "THYAO", **PERIOD})
    index = ("get_index_history", {"index": "XU100", **PERIOD})
    assert parse_constrained(reply(stock), schema) == [stock]
    assert parse_constrained("\n " + reply(stock, index) + "\n", schema) == [stock, index]
    good = {"tool": stock[0], "arguments": stock[1]}
    bad = [
        "",
        "THYAO rose 12%.",
        '{"calls": [{"tool": "get_stock_history", "arguments": {',
        "[]",
        json.dumps({}),
        json.dumps({"calls": []}),  # no call
        reply(*[stock] * (MAX_CALLS + 1)),  # too many calls
        json.dumps(good),  # a bare call, not a list of calls
        json.dumps({"calls": [good], "note": "x"}),  # a key outside the schema
        json.dumps({"calls": [{"tool": stock[0]}]}),
        json.dumps({"calls": [{**good, "note": "x"}]}),
        reply(("run_backtest", stock[1])),  # not a tool of the state
        reply(("get_index_history", stock[1])),  # the arguments of another tool
        reply(("get_stock_history", {"ticker": "ASELS", **PERIOD})),  # another stock
        reply(("get_stock_history", {"ticker": "THYAO", "start": PERIOD["start"]})),
        reply(("get_stock_history", {**stock[1], "extra": 1})),
        reply(("get_stock_history", {**stock[1], "start": 20250102})),
        json.dumps({"calls": [{"tool": stock[0], "arguments": []}]}),
        reply(stock, ("get_stock_history", {"ticker": "ASELS", **PERIOD})),  # one bad call
    ]
    for content in bad:
        assert parse_constrained(content, schema) is None, content

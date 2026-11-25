"""The intent-bound tool-call schema of the constrained tool turn (EC-056, K-096)."""

import json

from bist_harness.harness import machine
from bist_harness.harness.constrain import parse_constrained, tool_call_schema
from bist_harness.harness.intent import Intent
from bist_harness.harness.routes import ALLOWED_TOOLS
from bist_harness.tools.schemas import TOOL_SCHEMAS, to_ollama_tools

PERIOD = {"start": "2025-01-02", "end": "2025-06-30"}
THYAO = Intent("PRICE_SUMMARY", "THYAO", None, *PERIOD.values(), None, "en")
AIRLINES = Intent("SECTOR_LAGGARD", None, "Airlines", *PERIOD.values(), "2025-06-27", "en")
UNDATED = Intent("SECTOR_LAGGARD", None, None, None, None, None, "en")


def branches(schema: dict) -> dict[str, dict]:
    """Each tool of the enum with its ``arguments`` branch (same order)."""
    names = schema["properties"]["tool"]["enum"]
    return dict(zip(names, schema["properties"]["arguments"]["anyOf"], strict=True))


def test_schema_enumerates_only_the_states_allowed_tools():
    state = "LOAD_MARKET_DATA"
    schema = tool_call_schema(state, THYAO, to_ollama_tools(ALLOWED_TOOLS[state]))
    assert schema["type"] == "object"
    assert schema["required"] == ["tool", "arguments"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["tool"]["enum"] == list(ALLOWED_TOOLS[state])
    # a tool offered but not allowed in the state is left out; so is one not offered
    offered = to_ollama_tools(["run_backtest", "get_index_history"])
    narrowed = tool_call_schema(state, THYAO, offered)
    assert narrowed["properties"]["tool"]["enum"] == ["get_index_history"]
    assert len(narrowed["properties"]["arguments"]["anyOf"]) == 1
    # every branch is the tool's own parameter schema, closed to other keys
    for name, branch in branches(schema).items():
        params = TOOL_SCHEMAS[name]["parameters"]
        assert branch["required"] == params["required"]
        assert set(branch["properties"]) == set(params["properties"])
        assert branch["additionalProperties"] is False


def test_schema_pins_ticker_and_dates_to_the_intent():
    market = branches(tool_call_schema("LOAD_MARKET_DATA", THYAO, to_ollama_tools()))
    stock = market["get_stock_history"]["properties"]
    assert stock["ticker"]["const"] == "THYAO"
    assert (stock["start"]["const"], stock["end"]["const"]) == tuple(PERIOD.values())
    assert "const" not in market["get_index_history"]["properties"]["index"]
    # as_of is the date the call check requires: the intent's as_of, else its end
    funds = branches(tool_call_schema("LOAD_FUNDAMENTALS", THYAO, to_ollama_tools()))
    assert funds["get_fundamental_metrics"]["properties"]["as_of"]["const"] == PERIOD["end"]
    sector = branches(
        tool_call_schema("RUN_SECTOR_RELATIVE_ANALYSIS", AIRLINES, to_ollama_tools())
    )["rank_sector_relative_strength"]["properties"]
    assert sector["as_of"]["const"] == "2025-06-27"
    # the sector is an enum: the intent's own name and its peer group, both accepted
    assert sector["sector"]["enum"] == ["Airlines", "Airlines / Transport"]
    for name in sector["sector"]["enum"]:
        arguments = {"sector": name, "horizon_days": 20, "as_of": "2025-06-27"}
        problem = machine.check_call(
            "RUN_SECTOR_RELATIVE_ANALYSIS",
            "rank_sector_relative_strength",
            arguments,
            AIRLINES,
            analysis_id="AN-x",
        )
        assert problem is None


def test_schema_leaves_unset_intent_fields_free():
    tools = to_ollama_tools()
    for state in ("LOAD_MARKET_DATA", "RUN_SECTOR_RELATIVE_ANALYSIS", "LOAD_FUNDAMENTALS"):
        for name, branch in branches(tool_call_schema(state, UNDATED, tools)).items():
            assert branch["properties"] == TOOL_SCHEMAS[name]["parameters"]["properties"]
    # a sector question names no stock: the ticker keeps the tool's own schema
    stock = branches(tool_call_schema("LOAD_MARKET_DATA", AIRLINES, tools))["get_stock_history"]
    assert (
        stock["properties"]["ticker"]
        == TOOL_SCHEMAS["get_stock_history"]["parameters"]["properties"]["ticker"]
    )
    assert stock["properties"]["start"]["const"] == PERIOD["start"]
    # the tool's own schemas are not changed by pinning
    assert "const" not in TOOL_SCHEMAS["get_stock_history"]["parameters"]["properties"]["ticker"]


def test_parse_constrained_reads_a_valid_reply_and_rejects_others():
    schema = tool_call_schema("LOAD_MARKET_DATA", THYAO, to_ollama_tools())
    good = {"tool": "get_stock_history", "arguments": {"ticker": "THYAO", **PERIOD}}
    assert parse_constrained(json.dumps(good), schema) == (
        "get_stock_history",
        {"ticker": "THYAO", **PERIOD},
    )
    assert parse_constrained("\n " + json.dumps(good) + "\n", schema) is not None
    index = {"tool": "get_index_history", "arguments": {"index": "XU100", **PERIOD}}
    assert parse_constrained(json.dumps(index), schema) == ("get_index_history", index["arguments"])
    bad = [
        "",
        "THYAO rose 12%.",
        '{"tool": "get_stock_history", "arguments": {',
        "[]",
        json.dumps({}),
        json.dumps({"tool": "get_stock_history"}),
        json.dumps({**good, "note": "x"}),  # a key outside the schema
        json.dumps({**good, "tool": "run_backtest"}),  # not a tool of the state
        json.dumps({**good, "arguments": {"ticker": "ASELS", **PERIOD}}),  # another stock
        json.dumps({**good, "arguments": {"ticker": "THYAO", "start": PERIOD["start"]}}),
        json.dumps({**good, "arguments": {**good["arguments"], "extra": 1}}),
        json.dumps({**good, "arguments": {**good["arguments"], "start": 20250102}}),
        json.dumps({**good, "arguments": []}),
    ]
    for content in bad:
        assert parse_constrained(content, schema) is None, content

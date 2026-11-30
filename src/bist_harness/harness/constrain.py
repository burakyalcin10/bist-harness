"""The intent-bound tool-call schema of the constrained tool turn (EC-056, K-096).

With ``constrained_tools`` a tool state asks the model for one JSON object
``{"calls": [{"tool": ..., "arguments": {...}}, ...]}`` under a JSON schema instead of
native tool calls: Ollama returns no native tool call when a ``format`` schema is set, so
the turn is a JSON content turn. The schema does more than fix the format. Every rejected
call of the Sprint 5 comparison was an ``INTENT_MISMATCH``, none a format error, so the
schema pins what the call check (``machine.check_call``) compares with the grounded intent:

- each call is one ``anyOf`` branch per allowed tool, ``{"tool": const, "arguments":
  <the tool's own parameter schema>}``, so a tool and its arguments belong together;
- ``ticker``: ``const`` of the intent's stock; without one, an ``enum`` of the intent
  group's universe (a sector question);
- ``universe`` items of ``run_backtest``: the same as ``ticker``;
- ``sector``: an ``enum`` of the intent's sector name and its peer group, or of the
  stock's group for a stock-only intent;
- ``start``, ``end``: ``const``; ``as_of``: ``const`` of ``intent.as_of or intent.end``;
- ``event_type`` and ``direction``: what the question names (``reversal_grounding``).

A value the intent (or question) leaves open keeps the tool's own schema.
``parse_constrained`` reads a reply against the same schema; each call it returns goes
through ``machine.check_call`` like a native call.
"""

from __future__ import annotations

import copy
import json

from bist_harness.data import peers
from bist_harness.harness.intent import Intent, reversal_grounding
from bist_harness.harness.routes import ALLOWED_TOOLS, is_sector_overview, offered_tools
from bist_harness.tools.events import SINGLE_DIRECTION
from bist_harness.tools.schemas import REVERSAL_EVENT_TYPES

MAX_CALLS = 4  # calls one constrained reply may carry

# The last line of the tool-state prompt in constrained mode (``machine._state_prompt``); with
# ``roles=True`` the state's role instruction follows it as the very last line.
JSON_DIRECTIVE = (
    'Answer only with one JSON object {"calls": [{"tool": <tool name>, "arguments": '
    "{...}}, ...]}: one or more calls of these tools, never text."
)


def intent_group(intent: Intent) -> str | None:
    """The peer group the question is about: its sector, else its stock's group."""
    if intent.sector:
        return peers.sector_group(intent.sector)
    if intent.ticker:
        try:
            return peers.peer_group_of(intent.ticker).name
        except KeyError:
            return None
    return None


def _event_pins(question: str) -> dict[str, dict]:
    """``event_type`` (and ``direction``) the question names; ``{}`` when it names none."""
    if not question:
        return {}
    types, direction = reversal_grounding(question)
    if not types and not direction:
        return {}
    candidates = list(types or REVERSAL_EVENT_TYPES)
    if direction:
        candidates = [t for t in candidates if SINGLE_DIRECTION.get(t, direction) == direction]
    pins = {"event_type": {"enum": candidates}}
    if direction:
        pins["direction"] = {"const": direction}
    return pins


def _pins(intent: Intent, question: str) -> dict[str, dict]:
    """The intent's values as schema keywords, for the fields the intent decides."""
    pins: dict[str, dict] = {}
    group = intent_group(intent)
    if intent.ticker:
        pins["ticker"] = {"const": intent.ticker}
    elif group:
        pins["ticker"] = {"enum": list(peers.resolve_sector(group).universe)}
    for key in ("start", "end"):
        value = getattr(intent, key)
        if value:
            pins[key] = {"const": value}
    as_of = intent.as_of or intent.end  # the date the call check requires
    if as_of:
        pins["as_of"] = {"const": as_of}
    names = [intent.sector] if intent.sector else []
    if group:  # the group and each part of its name that means it ("Airlines")
        parts = [part.strip() for part in group.split("/")]
        names += [group, *(part for part in parts if peers.sector_group(part) == group)]
    if names:  # every name resolves to the intent group, which the call check requires
        pins["sector"] = {"enum": list(dict.fromkeys(names))}
    pins.update(_event_pins(question))
    return pins


def _pinned_arguments(parameters: dict, pins: dict[str, dict]) -> dict:
    """A copy of a tool's parameter schema with the pins applied."""
    schema = copy.deepcopy(parameters)
    for key, spec in schema["properties"].items():
        if key in pins:
            spec.update(pins[key])
        elif key == "universe" and "ticker" in pins:
            spec["items"].update(pins["ticker"])
    if pins.get("direction") == {"const": "BEARISH"} and "direction" in schema["properties"]:
        # an omitted direction means BULLISH to the tool, so a bearish question names it
        schema["required"] = [*schema["required"], "direction"]
    return schema


def tool_call_schema(state: str, intent: Intent, tools: list[dict], *, question: str = "") -> dict:
    """The JSON schema of one reply in ``state``: one to ``MAX_CALLS`` calls of the tools
    of ``ALLOWED_TOOLS[state]`` that the run may call (``routes.offered_tools``: the sector
    overview tool only in an overview) and that are also among the offered ``tools``
    (Ollama tool definitions), with intent-bound arguments. The offered definitions are
    not changed."""
    offered = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    permitted = offered_tools(
        state, sector_overview=is_sector_overview(intent.scenario, intent.ticker, intent.sector)
    )
    pins = _pins(intent, question)
    branches = [
        {
            "type": "object",
            "properties": {
                "tool": {"type": "string", "const": name},
                "arguments": _pinned_arguments(offered[name], pins),
            },
            "required": ["tool", "arguments"],
            "additionalProperties": False,
        }
        for name in ALLOWED_TOOLS[state]
        if name in offered and name in permitted
    ]
    return {
        "type": "object",
        "properties": {
            "calls": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_CALLS,
                "items": {"anyOf": branches},
            }
        },
        "required": ["calls"],
        "additionalProperties": False,
    }


_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
}


def _conforms(value: object, schema: dict) -> bool:
    """Does ``value`` fit ``schema``? The keywords the tool schemas and
    ``tool_call_schema`` use: type, enum, const, properties, required,
    additionalProperties (false), items, minItems, maxItems and anyOf."""
    if "anyOf" in schema and not any(_conforms(value, s) for s in schema["anyOf"]):
        return False
    kind = schema.get("type")
    if kind is not None and not _TYPES[kind](value):
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, dict) and kind == "object":
        properties = schema.get("properties", {})
        if any(key not in value for key in schema.get("required", ())):
            return False
        for key, item in value.items():
            if key in properties:
                if not _conforms(item, properties[key]):
                    return False
            elif schema.get("additionalProperties") is False:
                return False
    if isinstance(value, list) and kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            return False
        if "items" in schema and not all(_conforms(item, schema["items"]) for item in value):
            return False
    return True


def parse_constrained(content: str, schema: dict) -> list[tuple[str, dict]] | None:
    """The ``(tool, arguments)`` calls of a constrained reply, in order, or ``None`` when
    the content is not JSON or does not fit ``schema``."""
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or not _conforms(data, schema):
        return None
    return [(call["tool"], dict(call["arguments"])) for call in data["calls"]]

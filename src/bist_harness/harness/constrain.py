"""The intent-bound tool-call schema of the constrained tool turn (EC-056, K-096).

With ``constrained_tools`` a tool state asks the model for one JSON object
``{"tool": ..., "arguments": {...}}`` under a JSON schema instead of a native tool call:
Ollama returns no native tool call when a ``format`` schema is set, so the turn is a JSON
content turn. The schema does more than fix the format. Every rejected call of the
Sprint 5 comparison was an ``INTENT_MISMATCH``, none a format error, so the schema pins
the values the call check compares with the grounded intent:

- ``tool`` is one of the state's allowed tools that were offered;
- ``arguments`` is one ``anyOf`` branch per tool, the tool's own parameter schema;
- ``ticker``, ``start``, ``end`` and ``as_of`` become ``const`` and ``sector`` an
  ``enum`` when the intent has them and the tool takes them; an unset intent field
  leaves the tool's own schema in place.

``parse_constrained`` reads a reply against the same schema; the call it returns goes
through ``machine.check_call`` like a native call.
"""

from __future__ import annotations

import copy
import json

from bist_harness.data import peers
from bist_harness.harness.intent import Intent
from bist_harness.harness.routes import ALLOWED_TOOLS

# One line added to the tool-state prompt in constrained mode.
JSON_DIRECTIVE = (
    'Answer with one JSON object {"tool": <tool name>, "arguments": {...}} and nothing else.'
)


def _pins(intent: Intent) -> dict[str, dict]:
    """The intent's values as schema keywords, for the fields the intent has."""
    pins: dict[str, dict] = {}
    if intent.ticker:
        pins["ticker"] = {"const": intent.ticker}
    for key in ("start", "end"):
        value = getattr(intent, key)
        if value:
            pins[key] = {"const": value}
    as_of = intent.as_of or intent.end  # the date the call check requires
    if as_of:
        pins["as_of"] = {"const": as_of}
    if intent.sector:
        # the question's own name and its peer group; the call check accepts both
        names = [intent.sector, peers.sector_group(intent.sector)]
        pins["sector"] = {"enum": list(dict.fromkeys(n for n in names if n))}
    return pins


def tool_call_schema(state: str, intent: Intent, tools: list[dict]) -> dict:
    """The JSON schema of one call in ``state``: a tool of ``ALLOWED_TOOLS[state]`` that is
    also among the offered ``tools`` (Ollama tool definitions), with intent-bound
    arguments. The offered definitions are not changed."""
    offered = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    names = [name for name in ALLOWED_TOOLS[state] if name in offered]
    pins = _pins(intent)
    branches = []
    for name in names:
        branch = copy.deepcopy(offered[name])
        for key, spec in branch["properties"].items():
            if key in pins:
                spec.update(pins[key])
        branches.append(branch)
    return {
        "type": "object",
        "properties": {
            "tool": {"type": "string", "enum": names},
            "arguments": {"anyOf": branches},
        },
        "required": ["tool", "arguments"],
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
    additionalProperties (false), items and anyOf."""
    if "anyOf" in schema and not any(_conforms(value, s) for s in schema["anyOf"]):
        return False
    kind = schema.get("type")
    if kind is not None and not _TYPES[kind](value):
        return False
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if kind == "object":
        properties = schema.get("properties", {})
        if any(key not in value for key in schema.get("required", ())):  # type: ignore[operator]
            return False
        for key, item in value.items():  # type: ignore[union-attr]
            if key in properties:
                if not _conforms(item, properties[key]):
                    return False
            elif schema.get("additionalProperties") is False:
                return False
    if kind == "array" and "items" in schema:
        return all(_conforms(item, schema["items"]) for item in value)  # type: ignore[union-attr]
    return True


def parse_constrained(content: str, schema: dict) -> tuple[str, dict] | None:
    """The ``(tool, arguments)`` of a constrained reply, or ``None`` when the content is
    not JSON or does not fit ``schema``."""
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or not _conforms(data, schema):
        return None
    return data["tool"], dict(data["arguments"])

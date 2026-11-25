"""Scoring of practice turns and named defects (EC-057).

``score_turn`` gives 0 or 1 for one model reply to a ``TurnPrompt``, with the harness's
own code wherever the harness has it:

- intent: the reply is read like the harness reads it (``intent._intent_from_payload``:
  strict JSON, ticker normalised) and ``ticker``, ``scenario``, ``start`` and ``end`` must
  equal the reference's;
- tool: the calls must equal the reference's calls as a multiset, name and arguments, with
  the normalisation of ``machine.check_call`` (a ticker in any case or with ``.IS`` is the
  same stock; a sector is compared by the peer group it resolves to);
- explanation: ``validator.validate_explanation`` finds no problem.

A reply is a string (what ``forward.generate`` returns: the chat template's
``<tool_call><function=...>`` text for a call) or a message dict (``content`` and/or
native ``tool_calls``, as in a record's target).

``DEFECTS`` names the defects a target can be chosen from; ``defect_rate`` is the share of
the turns a defect can occur in that show it.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Sequence

from bist_harness.data.peers import sector_group
from bist_harness.finetune.teacher import _explanation_flags, _listed_evidence
from bist_harness.harness.intent import _intent_from_payload, named_dates_in_order
from bist_harness.harness.validator import _parse, validate_explanation
from bist_harness.llm.client import ToolCall, parse_tool_calls
from bist_harness.universe import normalize_ticker
from bist_harness.wsp.practice import TurnPrompt

__all__ = [
    "DEFECTS",
    "DEFECT_KINDS",
    "INTENT_FIELDS",
    "call_key",
    "defect_rate",
    "reply_calls",
    "score_turn",
]

INTENT_FIELDS = ("ticker", "scenario", "start", "end")
_THINK = re.compile(r"^\s*<think>.*?</think>\s*", re.DOTALL)
# the Qwen3.5 chat template's call format
_FUNCTION = re.compile(r"<function=([^>\n]+)>(.*?)</function>", re.DOTALL)
_PARAMETER = re.compile(r"<parameter=([^>\n]+)>\n?(.*?)\n?</parameter>", re.DOTALL)
_PY_LITERALS = {"True": True, "False": False, "None": None}


# --- reading a reply ----------------------------------------------------------------------------
def _text(output: str | dict) -> str:
    text = output if isinstance(output, str) else output.get("content")
    return _THINK.sub("", text).strip() if isinstance(text, str) else ""


def _param_types(tools: Sequence[dict], name: str) -> dict:
    for tool in tools:
        function = tool.get("function") or {}
        if function.get("name") == name:
            properties = (function.get("parameters") or {}).get("properties") or {}
            return {key: spec.get("type") for key, spec in properties.items()}
    return {}


def _value(raw: str, kind: object):
    """A parameter value as the template wrote it: strings as they are, the rest as JSON."""
    types = [kind] if isinstance(kind, str) else list(kind or [])
    if "string" in types and not (raw == "null" and "null" in types):
        return raw
    try:
        return json.loads(raw)
    except ValueError:
        return _PY_LITERALS.get(raw, raw)


def reply_calls(prompt: TurnPrompt, output: str | dict) -> list[ToolCall]:
    """The tool calls of a reply: native ``tool_calls``, template XML calls or JSON calls."""
    if isinstance(output, dict):
        native = output if isinstance(output.get("name"), str) else None
        calls = parse_tool_calls({"tool_calls": [native]} if native else output)
        if calls:
            return list(calls)
    text = _text(output)
    found = []
    for name, body in _FUNCTION.findall(text):
        types = _param_types(prompt.tools, name.strip())
        arguments = {
            key.strip(): _value(raw, types.get(key.strip()))
            for key, raw in _PARAMETER.findall(body)
        }
        found.append(ToolCall(name.strip(), arguments))
    return found or list(parse_tool_calls({"content": text}))


def _json_object(text: str) -> dict | None:
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def call_key(name: str, arguments: dict) -> tuple[str, str]:
    """A call as ``check_call`` compares it: tickers normalised, sectors by peer group."""
    args = dict(arguments)
    if isinstance(args.get("ticker"), str):
        args["ticker"] = normalize_ticker(args["ticker"])
    if isinstance(args.get("universe"), list):
        args["universe"] = sorted(
            normalize_ticker(t) if isinstance(t, str) else t for t in args["universe"]
        )
    if isinstance(args.get("sector"), str):
        args["sector"] = sector_group(args["sector"]) or args["sector"]
    return name, json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)


# --- scores ---------------------------------------------------------------------------------------
def _score_intent(prompt: TurnPrompt, output: str | dict) -> bool:
    reply = _intent_from_payload(_text(output))
    wanted = _intent_from_payload(_text(prompt.reference["target"]))
    if wanted is None:
        raise ValueError(f"{prompt.record_id}: the reference intent does not parse")
    return reply is not None and all(
        getattr(reply, key) == getattr(wanted, key) for key in INTENT_FIELDS
    )


def _keys(prompt: TurnPrompt, output: str | dict) -> Counter:
    return Counter(call_key(c.name, c.arguments) for c in reply_calls(prompt, output))


def _score_tool(prompt: TurnPrompt, output: str | dict) -> bool:
    wanted = _keys(prompt, prompt.reference["target"])
    return bool(wanted) and _keys(prompt, output) == wanted


def _explanation_problems(prompt: TurnPrompt, output: str | dict) -> list[str]:
    try:
        eligible = list(prompt.reference["eligible"])
        question, committed = _listed_evidence(prompt.messages[1]["content"])
        language, defaulted, bound = _explanation_flags(prompt.messages[0]["content"], eligible)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError(
            f"{prompt.record_id}: the explanation prompt cannot be read: {exc}"
        ) from exc
    parsed = _parse(_text(output))
    if parsed is None:
        return ["the reply is not a JSON object with a string action and explanation"]
    action, text = parsed
    return validate_explanation(
        text,
        action=action,
        eligible=eligible,
        evidence=committed,
        question=question,
        language=language,
        defaulted_period=defaulted,
        defaulted_bound=bound,
    )


def score_turn(prompt: TurnPrompt, output: str | dict) -> float:
    """1.0 when the reply is right for its turn kind, else 0.0 (see the module doc)."""
    if prompt.kind == "intent":
        ok = _score_intent(prompt, output)
    elif prompt.kind == "tool":
        ok = _score_tool(prompt, output)
    elif prompt.kind == "explanation":
        ok = not _explanation_problems(prompt, output)
    else:
        raise ValueError(f"unknown turn kind {prompt.kind!r}")
    return 1.0 if ok else 0.0


# --- defects --------------------------------------------------------------------------------------
_TICKER_SPLIT = re.compile(r"[\s,;/&+|]+")
_CODE = re.compile(r"[A-Z]{3,6}")
_FOLD = str.maketrans("ÇĞİÖŞÜçğıöşü", "CGIOSUcgiosu")


def _names(prompt: TurnPrompt, output: str | dict) -> Counter:
    return Counter(c.name for c in reply_calls(prompt, output))


def _wrong_tool(prompt: TurnPrompt, output: str | dict) -> bool:
    """The called tools differ from the reference's (no parsable call counts as wrong)."""
    return _names(prompt, output) != _names(prompt, prompt.reference["target"])


def _wrong_argument(prompt: TurnPrompt, output: str | dict) -> bool:
    """The right tools, but some argument differs after the check_call normalisation."""
    return not _wrong_tool(prompt, output) and not _score_tool(prompt, output)


def _field_values(prompt: TurnPrompt, output: str | dict, field: str) -> list[str]:
    """The raw string values the reply gives a field (``universe`` items count as tickers)."""
    if prompt.kind == "intent":
        data = _json_object(_text(output)) or {}
        values = [data.get(field)]
    else:
        values = []
        for call in reply_calls(prompt, output):
            values.append(call.arguments.get(field))
            if field == "ticker" and isinstance(call.arguments.get("universe"), list):
                values += call.arguments["universe"]
    return [v for v in values if isinstance(v, str) and v.strip()]


def _merged(value: str) -> bool:
    parts = _TICKER_SPLIT.split(value.strip().translate(_FOLD).upper())
    return sum(1 for part in parts if _CODE.fullmatch(part)) >= 2


def _ticker_merge(prompt: TurnPrompt, output: str | dict) -> bool:
    """Two ticker codes in one ticker field, e.g. ``"TCELL TTKOM"``."""
    return any(_merged(v) for v in _field_values(prompt, output, "ticker"))


def _unknown_sector(prompt: TurnPrompt, output: str | dict) -> bool:
    """A sector that ``peers.sector_group`` does not resolve to one peer group."""
    return any(sector_group(v) is None for v in _field_values(prompt, output, "sector"))


def _date_swap(prompt: TurnPrompt, output: str | dict) -> bool:
    """Start and end are two dates the question names, in the reverse of its written order.

    A reply equal to the reference's start and end is never a swap.
    """
    data = _json_object(_text(output)) or {}
    start, end = data.get("start"), data.get("end")
    wanted = _json_object(_text(prompt.reference["target"])) or {}
    if start == end or (start, end) == (wanted.get("start"), wanted.get("end")):
        return False
    question = next((m["content"] for m in prompt.messages if m.get("role") == "user"), "")
    order = named_dates_in_order(question)
    return start in order and end in order and order.index(start) > order.index(end)


def _invalid_explanation(prompt: TurnPrompt, output: str | dict) -> bool:
    """``validate_explanation`` finds a problem (or the reply does not parse)."""
    return bool(_explanation_problems(prompt, output))


DEFECTS: dict[str, Callable[[TurnPrompt, str | dict], bool]] = {
    "wrong_tool": _wrong_tool,
    "wrong_argument": _wrong_argument,
    "ticker_merge": _ticker_merge,
    "unknown_sector": _unknown_sector,
    "date_swap": _date_swap,
    "invalid_explanation": _invalid_explanation,
}
# the turn kinds a defect can occur in: the denominator of its rate
DEFECT_KINDS: dict[str, tuple[str, ...]] = {
    "wrong_tool": ("tool",),
    "wrong_argument": ("tool",),
    "ticker_merge": ("intent", "tool"),
    "unknown_sector": ("intent", "tool"),
    "date_swap": ("intent",),
    "invalid_explanation": ("explanation",),
}


def defect_rate(prompts: Sequence[TurnPrompt], outputs: Sequence[str | dict], defect: str) -> float:
    """Share of the prompts of the defect's turn kinds whose reply shows ``defect``."""
    if defect not in DEFECTS:
        raise ValueError(f"unknown defect {defect!r}; known: {', '.join(DEFECTS)}")
    if len(prompts) != len(outputs):
        raise ValueError(f"{len(prompts)} prompts but {len(outputs)} outputs")
    pairs = [
        (p, o) for p, o in zip(prompts, outputs, strict=True) if p.kind in DEFECT_KINDS[defect]
    ]
    if not pairs:
        raise ValueError(f"no prompt of the kinds {defect} can occur in: {DEFECT_KINDS[defect]}")
    return sum(DEFECTS[defect](p, o) for p, o in pairs) / len(pairs)

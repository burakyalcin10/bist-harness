"""Scoring of practice turns and named defects (EC-057).

``score_turn`` gives 0 or 1 for one model reply to a ``TurnPrompt``, with the harness's
own code wherever the harness has it:

- intent: the reply is read like the harness reads it (``intent._intent_from_payload``:
  strict JSON, ticker normalised) and ``ticker``, ``scenario``, ``start`` and ``end`` must
  equal the reference's;
- tool: the calls must equal the reference's calls as a multiset, name and arguments, under
  ``call_key`` (the normalisation of ``machine.check_call`` plus schema defaults, list order
  and int/float equality);
- explanation: ``validator.validate_explanation`` finds no problem.

A reply is a string (what ``forward.generate`` returns: the chat template's
``<tool_call><function=...>`` text for a call) or a message dict (``content`` and/or
native ``tool_calls``, as in a record's target).

Defects (``DEFECTS``; ``defect_rate`` counts them over the turns where each can occur,
``ELIGIBLE``). The tool-turn defects say what the harness would do with a reply; the
reference calls of the turn are its canonical calls:

- ``unparsed``: no call can be read from the reply (text, or a malformed call). The other
  tool defects are not counted for such a reply.
- ``wrong_tool``: a call of a tool the state does not allow (``routes.ALLOWED_TOOLS``;
  unknown names included). The harness rejects it.
- ``extra_call``: a call of an allowed tool that is not among the canonical tools. The
  harness runs it.
- ``missing_call``: a canonical tool the reply does not call at all. The harness tops it up.
- ``wrong_argument``: a call of a canonical tool that ``check_call`` rejects (schema or
  intent), after dropping arguments equal to their defaults (``ARGUMENT_DEFAULTS``).
- ``ticker_merge``: two universe codes in one ticker field ("TCELL TTKOM").
- ``unknown_sector``: a sector ``peers.sector_group`` does not resolve.
- ``date_swap``: start and end in the reverse of the order the question writes them.
- ``invalid_explanation``: ``validate_explanation`` finds a problem.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from bist_harness.data.peers import sector_group
from bist_harness.finetune.teacher import (
    Gold,
    TeacherClient,
    _explanation_flags,
    _listed_evidence,
)
from bist_harness.harness.intent import Intent, _intent_from_payload, named_dates_in_order
from bist_harness.harness.machine import check_call
from bist_harness.harness.routes import ALLOWED_TOOLS
from bist_harness.harness.validator import _parse, validate_explanation
from bist_harness.llm.client import ToolCall, parse_tool_calls
from bist_harness.tools.schemas import ARGUMENT_DEFAULTS
from bist_harness.universe import is_in_universe, normalize_ticker
from bist_harness.wsp.practice import TurnPrompt

__all__ = [
    "DEFECTS",
    "ELIGIBLE",
    "INTENT_FIELDS",
    "CallReview",
    "DefectRate",
    "call_key",
    "defect_rate",
    "reply_calls",
    "review_calls",
    "score_turn",
]

INTENT_FIELDS = ("ticker", "scenario", "start", "end")
_THINK = re.compile(r"^\s*<think>.*?</think>\s*", re.DOTALL)
# the Qwen3.5 chat template's call format
_FUNCTION = re.compile(r"<function=([^>\n]+)>(.*?)</function>", re.DOTALL)
_PARAMETER = re.compile(r"<parameter=([^>\n]+)>\n?(.*?)\n?</parameter>", re.DOTALL)
_PY_LITERALS = {"True": True, "False": False, "None": None}
_MISSING = object()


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


def _norm(value):
    """Integral floats as ints; lists in a fixed order (no tool list argument is ordered)."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, list):
        items = [_norm(v) for v in value]
        return sorted(items, key=lambda v: json.dumps(v, sort_keys=True, default=str))
    if isinstance(value, dict):
        return {key: _norm(v) for key, v in value.items()}
    return value


def _without_defaults(name: str, arguments: dict) -> dict:
    """The arguments without those equal to the tool's default (``ARGUMENT_DEFAULTS``)."""
    defaults = ARGUMENT_DEFAULTS.get(name, {})
    return {
        key: value
        for key, value in arguments.items()
        if _norm(defaults.get(key, _MISSING)) != _norm(value)
        or isinstance(value, bool) != isinstance(defaults.get(key), bool)
    }


def call_key(name: str, arguments: dict) -> tuple[str, str]:
    """A call as the harness tells calls apart.

    ``check_call``'s normalisation (a ticker in any case or with ``.IS`` is the same stock,
    a sector is its peer group), arguments equal to their default dropped, lists compared
    without order and 5 == 5.0.
    """
    args = _without_defaults(name, arguments)
    if isinstance(args.get("ticker"), str):
        args["ticker"] = normalize_ticker(args["ticker"])
    if isinstance(args.get("universe"), list):
        args["universe"] = [
            normalize_ticker(t) if isinstance(t, str) else t for t in args["universe"]
        ]
    if isinstance(args.get("sector"), str):
        args["sector"] = sector_group(args["sector"]) or args["sector"]
    return name, json.dumps(_norm(args), sort_keys=True, ensure_ascii=False, default=str)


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


# --- what the harness would do with the calls of a reply ------------------------------------------
@dataclass(frozen=True)
class CallReview:
    parsed: bool  # at least one call could be read
    wrong_tool: tuple[str, ...]  # tools the state does not allow
    extra: tuple[str, ...]  # allowed tools outside the canonical set
    missing: tuple[str, ...]  # canonical tools not called at all
    wrong_argument: tuple[str, ...]  # "tool: CODE: message" of rejected canonical calls


def _question(prompt: TurnPrompt) -> str:
    return next((m["content"] for m in prompt.messages if m.get("role") == "user"), "")


def _state_intent(prompt: TurnPrompt) -> tuple[str, Intent]:
    """The state and intent the tool-state prompt renders (the teacher's own reading)."""
    gold = Gold(
        {
            "scenario": prompt.reference["scenario"],
            "ticker": None,
            "sector": None,
            "start": None,
            "end": None,
            "as_of": None,
            "language": prompt.reference["language"],
        }
    )
    try:
        return TeacherClient(gold)._state_intent(prompt.messages[0]["content"])
    except (KeyError, IndexError, ValueError) as exc:
        raise ValueError(
            f"{prompt.record_id}: the tool-state prompt cannot be read: {exc}"
        ) from exc


def review_calls(prompt: TurnPrompt, output: str | dict) -> CallReview:
    """Sort the calls of a reply by what the harness would do with them."""
    if prompt.kind != "tool":
        raise ValueError(f"{prompt.record_id}: not a tool turn")
    state, intent = _state_intent(prompt)
    canonical = reply_calls(prompt, prompt.reference["target"])
    names = {c.name for c in canonical}
    analysis_id = next(
        (c.arguments["analysis_id"] for c in canonical if "analysis_id" in c.arguments), ""
    )
    calls = reply_calls(prompt, output)
    wrong_tool, extra, wrong_argument = [], [], []
    for call in calls:
        if call.name not in ALLOWED_TOOLS.get(state, ()):
            wrong_tool.append(call.name)
        elif call.name not in names:
            extra.append(call.name)
        else:
            problem = check_call(
                state,
                call.name,
                _without_defaults(call.name, call.arguments),
                intent,
                analysis_id=str(analysis_id),
                question=_question(prompt),
            )
            if problem is not None:
                wrong_argument.append(f"{call.name}: {problem[0]}: {problem[1]}")
    called = {c.name for c in calls}
    return CallReview(
        parsed=bool(calls),
        wrong_tool=tuple(wrong_tool),
        extra=tuple(extra),
        missing=tuple(sorted(names - called)),
        wrong_argument=tuple(wrong_argument),
    )


# --- defects --------------------------------------------------------------------------------------
_TICKER_SPLIT = re.compile(r"[\s,;/&+|]+")


def _unparsed(prompt: TurnPrompt, output: str | dict) -> bool:
    return not review_calls(prompt, output).parsed


def _review_defect(field: str) -> Callable[[TurnPrompt, str | dict], bool]:
    def defect(prompt: TurnPrompt, output: str | dict) -> bool:
        review = review_calls(prompt, output)
        return review.parsed and bool(getattr(review, field))

    defect.__name__ = f"_{field}"
    return defect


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
    """At least two parts of the value are universe tickers (company names are not)."""
    parts = _TICKER_SPLIT.split(value.strip())
    return sum(1 for part in parts if part and is_in_universe(part)) >= 2


def _ticker_merge(prompt: TurnPrompt, output: str | dict) -> bool:
    """Two universe codes in one ticker field, e.g. ``"TCELL TTKOM"``."""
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
    order = named_dates_in_order(_question(prompt))
    return start in order and end in order and order.index(start) > order.index(end)


def _invalid_explanation(prompt: TurnPrompt, output: str | dict) -> bool:
    """``validate_explanation`` finds a problem (or the reply does not parse)."""
    return bool(_explanation_problems(prompt, output))


DEFECTS: dict[str, Callable[[TurnPrompt, str | dict], bool]] = {
    "unparsed": _unparsed,
    "wrong_tool": _review_defect("wrong_tool"),
    "extra_call": _review_defect("extra"),
    "missing_call": _review_defect("missing"),
    "wrong_argument": _review_defect("wrong_argument"),
    "ticker_merge": _ticker_merge,
    "unknown_sector": _unknown_sector,
    "date_swap": _date_swap,
    "invalid_explanation": _invalid_explanation,
}


# --- where a defect can occur: the denominator of its rate --------------------------------------
def _tool_turn(prompt: TurnPrompt, output: str | dict) -> bool:
    return prompt.kind == "tool"


def _ticker_turn(prompt: TurnPrompt, output: str | dict) -> bool:
    return prompt.kind in ("intent", "tool")


def _sector_turn(prompt: TurnPrompt, output: str | dict) -> bool:
    """An intent or tool turn whose reply or reference fills a sector field."""
    if prompt.kind not in ("intent", "tool"):
        return False
    return bool(
        _field_values(prompt, output, "sector")
        or _field_values(prompt, prompt.reference["target"], "sector")
    )


def _two_date_turn(prompt: TurnPrompt, output: str | dict) -> bool:
    """An intent turn whose question names at least two dates."""
    return prompt.kind == "intent" and len(named_dates_in_order(_question(prompt))) >= 2


def _explanation_turn(prompt: TurnPrompt, output: str | dict) -> bool:
    return prompt.kind == "explanation"


ELIGIBLE: dict[str, Callable[[TurnPrompt, str | dict], bool]] = {
    "unparsed": _tool_turn,
    "wrong_tool": _tool_turn,
    "extra_call": _tool_turn,
    "missing_call": _tool_turn,
    "wrong_argument": _tool_turn,
    "ticker_merge": _ticker_turn,
    "unknown_sector": _sector_turn,
    "date_swap": _two_date_turn,
    "invalid_explanation": _explanation_turn,
}


@dataclass(frozen=True)
class DefectRate:
    defect: str
    count: int  # eligible turns that show the defect
    eligible: int  # turns where the defect can occur
    rate: float  # count / eligible; NaN when no turn is eligible


def defect_rate(
    prompts: Sequence[TurnPrompt], outputs: Sequence[str | dict], defect: str
) -> DefectRate:
    """How many of the turns where ``defect`` can occur (``ELIGIBLE``) show it."""
    if defect not in DEFECTS:
        raise ValueError(f"unknown defect {defect!r}; known: {', '.join(DEFECTS)}")
    if len(prompts) != len(outputs):
        raise ValueError(f"{len(prompts)} prompts but {len(outputs)} outputs")
    pairs = [(p, o) for p, o in zip(prompts, outputs, strict=True) if ELIGIBLE[defect](p, o)]
    count = sum(1 for p, o in pairs if DEFECTS[defect](p, o))
    rate = count / len(pairs) if pairs else math.nan
    return DefectRate(defect=defect, count=count, eligible=len(pairs), rate=rate)

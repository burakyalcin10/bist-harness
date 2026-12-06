"""Incomplete-condition turns of the planned path (WSP-3).

In the condition states (``RUN_PATTERN_AND_REVERSAL_ANALYSIS``, ``RUN_BACKTEST``) the first
attempt of a sub-question is defective when

- **invalid**: the harness's own ``check_planned_call`` rejects one of its ``scan_events`` /
  ``backtest_rule`` calls (schema, G-30, plan). The detector calls the same function, after
  the same ``_clean`` (null values dropped), so a defect is exactly a harness rejection;
- **no_call**: the sub-question is the state's target kind (``EVENTS`` in the pattern state,
  ``BACKTEST`` in the backtest state) and the reply has no tool call;
- **unevaluable**: a valid condition call the data cannot judge (WSP-2's counter).

Counter-evidence is counted next to it and must not rise with an edit: an unparsed reply, the
WSP-2 defects of a valid call (degenerate, flattened_or) and a wrong-tool escape (a target
sub-question answered with calls, none of them its condition tool). An edit cannot "fix" a
turn by breaking the call or by emptying the condition.

Run records keep neither the ``analysis_id`` nor a sector intent: the call's own
``analysis_id`` is passed (the planned schema rejects the argument anyway) and the intent has
the record's ticker and no sector.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from types import SimpleNamespace

from bist_harness.harness import planned as hp
from bist_harness.wsp.conditions import _CALL_MARKS, Frames, _call_defects, _Unevaluable
from bist_harness.wsp.planned_prompts import plan_of
from bist_harness.wsp.practice import TurnPrompt
from bist_harness.wsp.score import _text, reply_calls

__all__ = [
    "COUNTER",
    "DEFECTS",
    "TARGETS",
    "IncompleteReview",
    "incomplete_review",
    "proxy_fidelity",
    "turn_findings",
]

# state -> (its target sub-question kind, the condition tool that kind needs)
TARGETS = {
    "RUN_PATTERN_AND_REVERSAL_ANALYSIS": ("EVENTS", "scan_events"),
    "RUN_BACKTEST": ("BACKTEST", "backtest_rule"),
}
DEFECTS = ("invalid", "no_call", "unevaluable")
COUNTER = ("unparsed", "degenerate", "flattened_or", "wrong_tool")
CONDITION_TOOLS = ("scan_events", "backtest_rule")


def _context(prompt: TurnPrompt):
    reference = prompt.reference
    if "plan" not in reference:
        raise ValueError(
            f"{prompt.record_id}: the prompt has no plan; rebuild the prompts with wsp3_prompts.py"
        )
    plan = plan_of({"plan": reference["plan"]})
    sub = next((s for s in plan.subquestions if s.id == reference.get("sub_id")), None)
    intent = SimpleNamespace(ticker=(reference.get("intent") or {}).get("ticker"), sector=None)
    return reference["state"], plan, sub, intent, reference["today"]


def _counted(prompt: TurnPrompt, output: str | dict, frames: Frames):
    """``(defects, counter, condition calls)`` of one turn."""
    state, plan, sub, intent, today = _context(prompt)
    target_kind, target_tool = TARGETS.get(state, (None, None))
    is_target = sub is not None and sub.kind == target_kind
    calls = reply_calls(prompt, output)
    defects: set[str] = set()
    counter: set[str] = set()
    if not calls:
        if any(mark in _text(output) for mark in _CALL_MARKS):
            counter.add("unparsed")
        elif is_target:
            defects.add("no_call")
        return defects, counter, 0
    conditions = [c for c in calls if c.name in CONDITION_TOOLS]
    for call in conditions:
        arguments = hp._clean(dict(call.arguments))
        rejected = hp.check_planned_call(
            state,
            call.name,
            arguments,
            plan,
            intent,
            analysis_id=str(arguments.get("analysis_id", "")),
            today=today,
            data_start=None,
            sub=sub,
        )
        if rejected is not None:
            defects.add("invalid")
            continue
        try:
            counter |= _call_defects(call.name, arguments, frames)
        except _Unevaluable:
            defects.add("unevaluable")
    if is_target and not any(c.name == target_tool for c in calls):
        counter.add("wrong_tool")
    return defects, counter, len(conditions)


def turn_findings(
    prompt: TurnPrompt, output: str | dict, frames: Frames
) -> tuple[set[str], set[str]]:
    """``(defects, counter-evidence)`` of one first-attempt reply."""
    defects, counter, _ = _counted(prompt, output, frames)
    return defects, counter


@dataclass
class IncompleteReview:
    turns: int = 0
    target_turns: int = 0  # EVENTS sub-questions of the pattern state, BACKTEST of the backtest
    calls: int = 0  # condition calls
    defective_turns: int = 0
    by_defect: dict = field(default_factory=dict)  # turns per defect
    counter: dict = field(default_factory=dict)  # turns per counter-evidence kind
    counter_total: int = 0  # the rule's counter-evidence: the sum of ``counter``
    defective_ids: list = field(default_factory=list)
    counter_ids: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def incomplete_review(
    prompts: Sequence[TurnPrompt], outputs: Sequence[str | dict], frames: Frames
) -> IncompleteReview:
    if len(prompts) != len(outputs):
        raise ValueError("one output per prompt")
    review = IncompleteReview(turns=len(prompts))
    defect_counts: Counter = Counter()
    counter_counts: Counter = Counter()
    for prompt, output in zip(prompts, outputs, strict=True):
        state, _, sub, _, _ = _context(prompt)
        if sub is not None and sub.kind == TARGETS.get(state, (None,))[0]:
            review.target_turns += 1
        defects, counter, calls = _counted(prompt, output, frames)
        review.calls += calls
        if defects:
            review.defective_turns += 1
            review.defective_ids.append(prompt.record_id)
            defect_counts.update(defects)
        if counter:
            review.counter_ids.append(prompt.record_id)
            counter_counts.update(counter)
    review.by_defect = dict(defect_counts)
    review.counter = dict(counter_counts)
    review.counter_total = sum(counter_counts.values())
    return review


def _condition_key(conditions) -> list[str]:
    return sorted(json.dumps(c, sort_keys=True) for c in conditions or [] if isinstance(c, dict))


def proxy_fidelity(prompts: Sequence[TurnPrompt], outputs: Sequence[str | dict]) -> dict:
    """How often the 4-bit proxy's first condition call matches the delivered model's.

    A prompt counts for ``same_tool`` when the proxy's first condition call uses a tool the
    record's model called in the same state (``reference["original_calls"]``), and for
    ``same_conditions`` when one of those calls also has the same conditions (order ignored).
    """
    if len(prompts) != len(outputs):
        raise ValueError("one output per prompt")
    same_tool = same_conditions = 0
    for prompt, output in zip(prompts, outputs, strict=True):
        first = next((c for c in reply_calls(prompt, output) if c.name in CONDITION_TOOLS), None)
        if first is None:
            continue
        state = prompt.reference.get("state")
        original = [
            c
            for c in prompt.reference.get("original_calls") or []
            if c.get("state") == state and c.get("tool") == first.name
        ]
        if not original:
            continue
        same_tool += 1
        mine = _condition_key(dict(first.arguments).get("conditions"))
        if any(
            _condition_key((c.get("arguments") or {}).get("conditions")) == mine for c in original
        ):
            same_conditions += 1
    return {"n": len(prompts), "same_tool": same_tool, "same_conditions": same_conditions}

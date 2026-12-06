"""Planned-path turn prompts rebuilt from run records (WSP-2).

A planned run record keeps the question, the model's plan and the states the run went
through, not the messages. The first-attempt messages of a state's turn are a function of
those (``harness.planned.run_planned_state``): the state prompt, the sub-question and the
date ranges earlier ``window_stats`` calls found (G-34). This module rebuilds them with the
harness's own functions, so a prompt is what the harness sends today.

Only the states that offer a condition tool (``scan_events``, ``backtest_rule``) are rebuilt:
the WSP-2 target is how the model writes conditions there.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from types import SimpleNamespace

from bist_harness.harness import planned as pd
from bist_harness.harness.plan import Plan, SubQuestion
from bist_harness.tools.schemas import to_ollama_tools
from bist_harness.wsp.practice import TurnPrompt

__all__ = [
    "CONDITION_TOOLS",
    "PlannedPrompts",
    "plan_of",
    "planned_turn_prompts",
    "prompt_from_dict",
    "prompt_to_dict",
    "replayed_ranges",
]

CONDITION_TOOLS = ("scan_events", "backtest_rule")
CONDITION_STATES = tuple(
    state
    for state, tools in pd.PLANNED_STATE_TOOLS.items()
    if any(t in tools for t in CONDITION_TOOLS)
)


@dataclass
class PlannedPrompts:
    prompts: list[TurnPrompt] = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)


def plan_of(record: dict) -> Plan:
    """The run's plan, from the record's ``Plan.to_dict()`` (JSON turns tuples into lists)."""
    raw = record["plan"]
    subs = tuple(
        SubQuestion(**{**s, "tickers": tuple(s["tickers"]), "periods": tuple(s["periods"])})
        for s in raw["subquestions"]
    )
    return Plan(subs, failed=raw.get("failed", False), raw=raw.get("raw", ""))


def _turn_states(record: dict) -> list[str]:
    """Condition states in which the run gave the model turns (their trail entry has
    ``subquestion_calls``), in run order."""
    return [
        entry["state"]
        for entry in record.get("trail") or []
        if entry.get("state") in CONDITION_STATES and "subquestion_calls" in entry
    ]


def planned_turn_prompts(
    records: Iterable[dict],
    *,
    today: str,
    data_end: str | None,
    ranges: Callable[[dict], list[str]] | None = None,
) -> PlannedPrompts:
    """The first-attempt prompt of every condition-state turn of ``records``.

    ``ranges`` gives a record's ``found_ranges`` lines (replayed ``window_stats`` calls);
    every condition state comes after ``LOAD_MARKET_DATA``, so one list serves all of a
    record's turns. Without it the lines are left out and the record is counted in
    ``skipped["ranges_not_replayed"]``.
    """
    out = PlannedPrompts()
    for record in records:
        states = _turn_states(record)
        if not states:
            continue
        plan = plan_of(record)
        if ranges is None:
            found: list[str] = []
            out.skipped["ranges_not_replayed"] += 1
        else:
            found = list(ranges(record))
        for state in states:
            subs = pd.turn_subquestions(state, plan)
            if not subs:
                out.skipped["no_turn"] += 1
                continue
            system = pd.planned_state_prompt(
                state, today=today, data_end=data_end, ranges=bool(found)
            )
            tools = to_ollama_tools(pd.PLANNED_STATE_TOOLS[state], planned=True)
            original = [c for c in record.get("model_calls") or [] if c.get("state") == state]
            for sub in subs:
                out.prompts.append(
                    TurnPrompt(
                        record_id=f"{record['id']}:{state}:{sub.id}",
                        kind="tool",
                        messages=[
                            {"role": "system", "content": system},
                            {
                                "role": "user",
                                "content": pd._turn_text(record["question"], sub, found),
                            },
                        ],
                        tools=tools,
                        reference={
                            "state": state,
                            "sub": pd._sub_json(sub),
                            "question": record["question"],
                            "tickers": list(sub.tickers),
                            "periods": [dict(p) for p in sub.periods],
                            "original_calls": original,
                            # what harness.planned.check_planned_call needs (WSP-3)
                            "plan": record["plan"],
                            "intent": {
                                "scenario": record.get("scenario"),
                                "ticker": record.get("ticker"),
                            },
                            "sub_id": sub.id,
                            "kind": sub.kind,
                            "today": today,
                        },
                    )
                )
    return out


def replayed_ranges(record: dict, window_stats: Callable[..., dict]) -> list[str]:
    """``found_ranges`` of a record: its model ``window_stats`` calls run again (the record
    keeps arguments, not outputs). The data is the same snapshot, so the ranges are too."""
    calls = [
        SimpleNamespace(
            tool="window_stats",
            allowed=True,
            source="model",
            output=window_stats(**call["arguments"]),
        )
        for call in record.get("model_calls") or []
        if call.get("tool") == "window_stats"
    ]
    return pd.found_ranges(SimpleNamespace(tool_calls=calls))


def prompt_to_dict(prompt: TurnPrompt) -> dict:
    return asdict(prompt)


def prompt_from_dict(data: dict) -> TurnPrompt:
    return TurnPrompt(**data)

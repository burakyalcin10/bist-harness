"""Practice prompts and the editor's session budget (EC-057).

A practice prompt is one model turn of a training record: the messages and tool schemas
exactly as the harness sent them (the training data was built from them) and the expected
reply. The editor sees only these, drawn from ``val.jsonl``.

``Session`` is the editor's budget: it refuses to start while an evaluation set is on disk
in plain form (``seal.assert_sealed``) and counts forward passes (at most
``FORWARD_PASSES``, each of at most ``MAX_PROMPTS`` prompts).
"""

from __future__ import annotations

import copy
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from bist_harness.finetune.record import TrainingRecord
from bist_harness.wsp.seal import assert_sealed

__all__ = ["FORWARD_PASSES", "KINDS", "MAX_PROMPTS", "Session", "TurnPrompt", "turn_prompts"]

KINDS = ("intent", "tool", "explanation")
# the record's turn kind for each practice kind
_TURN = {"intent": "intent", "tool": "tool_call", "explanation": "explanation"}
FORWARD_PASSES = 25
MAX_PROMPTS = 64  # one forward pass; sized for the 4 GB laptop GPU
CODE_RUNS = 300  # counted by the session's runner, not here


@dataclass(frozen=True)
class TurnPrompt:
    record_id: str
    kind: str  # one of KINDS
    messages: list[dict]  # as the harness sent them
    tools: list[dict]  # the tool schemas offered ([] for intent and explanation)
    # {"target": the expected reply, "state": tool state or None,
    #  "eligible": eligible labels of an explanation or None,
    #  "scenario" and "language" of the record (to read the intent of a tool-state prompt)}
    reference: dict


def _prompt(record: TrainingRecord, kind: str) -> TurnPrompt:
    return TurnPrompt(
        record_id=record.record_id,
        kind=kind,
        messages=copy.deepcopy(record.messages),
        tools=copy.deepcopy(record.tools),
        reference={
            "target": copy.deepcopy(record.target),
            "state": record.state,
            "eligible": list(record.meta["eligible"]) if "eligible" in record.meta else None,
            "scenario": record.scenario,
            "language": record.language,
        },
    )


def turn_prompts(
    records: Sequence[TrainingRecord],
    *,
    kinds: Sequence[str] = KINDS,
    limit: int,
    seed: int = 42,
) -> list[TurnPrompt]:
    """At most ``limit`` prompts, taken in turn from each kind so every kind is covered.

    Within a kind the records are shuffled with ``seed`` (from their ``record_id`` order),
    so the same records and seed always give the same prompts.
    """
    unknown = [k for k in kinds if k not in _TURN]
    if unknown:
        raise ValueError(f"unknown turn kind {unknown}; use {', '.join(KINDS)}")
    rng = random.Random(seed)
    pools: list[list[TurnPrompt]] = []
    for kind in kinds:
        chosen = sorted((r for r in records if r.turn == _TURN[kind]), key=lambda r: r.record_id)
        rng.shuffle(chosen)
        pools.append([_prompt(r, kind) for r in chosen])
    out: list[TurnPrompt] = []
    depth = 0
    while len(out) < limit and any(depth < len(pool) for pool in pools):
        for pool in pools:
            if depth < len(pool) and len(out) < limit:
                out.append(pool[depth])
        depth += 1
    return out


class Session:
    """One editor session: starts only when sealed, then counts its forward passes."""

    def __init__(self, root: Path, *, passes: int = FORWARD_PASSES):
        assert_sealed(root)
        self.root = Path(root)
        self.passes = passes
        self.used = 0

    @property
    def remaining(self) -> int:
        return self.passes - self.used

    def spend(self, prompts: int) -> int:
        """Count one forward pass of ``prompts`` prompts; return the passes left.

        The seal is checked again on every pass, not only at the start.
        """
        assert_sealed(self.root)
        if prompts > MAX_PROMPTS:
            raise ValueError(f"a forward pass takes at most {MAX_PROMPTS} prompts, not {prompts}")
        if self.remaining <= 0:
            raise RuntimeError(f"the forward-pass budget ({self.passes}) is spent")
        self.used += 1
        return self.remaining

"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Run the plan-first evaluation (design 2026-12-02 §9): every question of a set file
(``eval/plan_first/dev.md`` or ``heldout.md``; lines ``<id> <question>``) through the real
harness with the real model, on the planned path or the legacy path, and write one JSON line
per question: the plan, the calls (model / harness / rejected), the gate, the outcome, the
answer, the explanation's problems and the latency. Scoring against the reference answers is
a separate step (``eval/plan_first/score_*.md``); the held-out answers are only measured.

    uv run python scripts/plan_first_eval.py <set file> --path planned|legacy --out <jsonl>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from bist_harness import demo
from bist_harness.eval.run_eval import _server_call_tool
from bist_harness.harness import machine

TODAY = "2026-11-28"
_LINE = re.compile(r"^([A-Z]\d{2})\s+(?:\[[^\]]+\]\s+)?(.+)$")


def read_set(path: Path) -> list[tuple[str, str]]:
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _LINE.match(line.strip())
        if match:
            found.append((match[1], match[2]))
    return found


def summary(analysis, latency: float) -> dict:
    calls = analysis.tool_calls
    start = next((r for r in analysis.trail if r.state == "START"), None)
    explain = next((r for r in analysis.trail if r.state == "GENERATE_EXPLANATION"), None)
    return {
        "plan": (start.detail.get("plan") if start else None),
        "scenario": (analysis.intent or {}).get("scenario"),
        "ticker": (analysis.intent or {}).get("ticker"),
        "model_calls": [
            {"tool": c.tool, "arguments": c.arguments, "state": c.state}
            for c in calls
            if c.allowed and c.source == "model"
        ],
        "harness_calls": [c.tool for c in calls if c.allowed and c.source == "harness"],
        "rejected": [
            {"tool": c.tool, "error": (c.output or {}).get("error")} for c in calls if not c.allowed
        ],
        "trail": [
            {"state": r.state, "status": r.status, **_brief(r.detail)} for r in analysis.trail
        ],
        "gate": analysis.gate_status,
        "outcome": analysis.outcome,
        "fallback": (explain.detail.get("fallback") if explain else None),
        "problems": (explain.detail.get("problems") if explain else None),
        "answer": analysis.answer,
        "latency_s": round(latency, 1),
    }


def evidence_map(evidence) -> dict[str, str]:
    """The committed evidence sentences by label, so a judgement paragraph that only restates
    them can be told from a verdict (``plan_first_judgements.py``, K-179)."""
    return {e.label: e.sentence for e in evidence if e.committed and e.label}


def _keep_evidence(kept: dict):
    """Wrap ``machine.planned_evidence`` to keep what the explanation was given."""
    original = machine.planned_evidence

    def wrapped(*args, **kwargs):
        evidence, groups = original(*args, **kwargs)
        kept["evidence"] = evidence
        return evidence, groups

    return wrapped


def _brief(detail: dict) -> dict:
    keys = (
        "subquestion_calls",
        "no_call",
        "failed",
        "rejected",
        "topped_up",
        "duplicates_asked",
        "reason",
    )
    return {k: detail[k] for k in keys if k in detail}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("set_file", type=Path)
    parser.add_argument("--path", choices=("planned", "legacy"), default="planned")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--only", nargs="*", help="question ids to run")
    parser.add_argument("--model", default=None)
    args = parser.parse_args(argv)
    client = demo._make_client(args.model)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    questions = [(i, q) for i, q in read_set(args.set_file) if not args.only or i in args.only]
    kept: dict = {}
    machine.planned_evidence = _keep_evidence(kept)
    with args.out.open("a", encoding="utf-8") as out:
        for qid, question in questions:
            started = time.perf_counter()
            analysis = machine.run_analysis(
                question,
                client,
                call_tool=_server_call_tool,
                today=TODAY,
                planned=args.path == "planned",
            )
            record = {"id": qid, "path": args.path, "question": question}
            record.update(summary(analysis, time.perf_counter() - started))
            record["evidence"] = evidence_map(kept.pop("evidence", []))
            out.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            out.flush()
            print(f"[{qid}] {record['outcome']} {record['latency_s']}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

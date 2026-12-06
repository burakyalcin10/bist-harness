"""Judgement probe (decision G-35): run the judgement turn's variants over the same inputs.

Usage:
  uv run python scripts/judgement_probe.py capture <set.md> --only <ids...> --out <inputs.pkl>
  uv run python scripts/judgement_probe.py run <inputs.pkl> --variant base|A|B --out <rows.jsonl>

``capture`` runs the planned analysis of each question up to GENERATE_EXPLANATION and keeps
what the explanation would be given (evidence, groups, plan, eligible labels), without its
model turns. ``run`` then asks every JUDGEMENT sub-question's turn once per variant, so the
variants see exactly the same evidence:

* ``base``: the explanation prompt as main has it (``judgement=None``);
* ``A``: the explanation prompt and the verdict rules;
* ``B``: A's rules and a ``verdict`` field in the JSON schema.

A row is a verdict when its text, after the harness drops the lines that restate an earlier
paragraph, is not empty, not the copy or not-computed note, and not only evidence sentences.
Whether the verdict is right is read by hand against the reference.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import pickle
import re
import sys
from pathlib import Path

from bist_harness import demo
from bist_harness.eval.run_eval import _server_call_tool
from bist_harness.harness import machine
from bist_harness.harness import planned_explain as px
from bist_harness.harness.actions import eligible_actions
from bist_harness.harness.evidence import LANGUAGES

_LABELS = re.compile(r"(\s*\[E\d+(?:,\s*E\d+)*\][,;]?)+\s*$")


class _Captured(Exception):
    """Raised by the patched explanation step with its inputs."""


def _eval_module():
    spec = importlib.util.spec_from_file_location(
        "plan_first_eval", Path(__file__).with_name("plan_first_eval.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def is_verdict(text: str | None, language: str, sentences: set[str]) -> bool:
    if not text or not text.strip():
        return False
    body = text.strip()
    if body.startswith(px.NOT_COMPUTED[language]):
        return False
    if px.JUDGEMENT_COPIED[language].split("{")[0] in body:
        return False
    lines = [_LABELS.sub("", line).strip() for line in body.splitlines() if line.strip()]
    if px._is_question(lines[0]):
        return False  # the ask echoed back answers nothing
    return not all(line in sentences for line in lines)


def shown_before(plan, groups: dict, sentence_of: dict, sub_id: str) -> dict[str, str]:
    """The sentences the paragraphs before ``sub_id`` showed, as the harness tracks them: the
    groups of the earlier answerable sub-questions that get their own turn."""
    shown: dict[str, str] = {}
    for sub in plan.subquestions:
        if sub.id == sub_id:
            break
        if sub.kind in ("JUDGEMENT", "LABEL") or sub.unanswerable:
            continue
        for label in groups.get(sub.id, []):
            shown.setdefault(sentence_of.get(label, label), sub.id)
    return shown


def summary(rows: list[dict]) -> dict:
    return {
        "turns": len(rows),
        "verdicts": sum(bool(row["verdict"]) for row in rows),
        "rejected": sum(len(row["problems"]) for row in rows),
        "fallbacks": sum(row["raw"] is None for row in rows),
    }


def capture(set_file: Path, only: list[str], out: Path, model: str | None) -> None:
    eval_mod = _eval_module()
    client = demo._make_client(model)
    original = machine.planned_explanation

    def grab(analysis, _client, evidence, groups, plan, gate, label_ev):
        intent = analysis.intent or {}
        language = str(intent.get("language")) if intent.get("language") in LANGUAGES else "en"
        raise _Captured(
            {
                "question": analysis.question,
                "language": language,
                "scenario": intent.get("scenario"),
                "evidence": list(evidence),
                "groups": groups,
                "plan": plan,
                "eligible": list(eligible_actions(analysis, list(label_ev), gate)),
            }
        )

    captured = []
    machine.planned_explanation = grab
    try:
        for qid, question in eval_mod.read_set(set_file):
            if qid not in only:
                continue
            try:
                machine.run_analysis(
                    question,
                    client,
                    call_tool=_server_call_tool,
                    today=eval_mod.TODAY,
                    planned=True,
                )
            except _Captured as done:
                captured.append({"id": qid, **done.args[0]})
                print(f"[{qid}] captured", flush=True)
            else:
                print(f"[{qid}] no explanation turn", flush=True)
    finally:
        machine.planned_explanation = original
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(pickle.dumps(captured))


def run(inputs: Path, variant: str, out: Path, model: str | None) -> dict:
    client = demo._make_client(model)
    rows: list[dict] = []
    # The pickle is this script's own ``capture`` output under runs/ (Evidence and Plan
    # dataclasses); never point ``run`` at a file from anywhere else.
    for item in pickle.loads(inputs.read_bytes()):
        plan, groups, evidence = item["plan"], item["groups"], item["evidence"]
        language = item["language"]
        sentence_of = {e.label: e.sentence for e in evidence}
        sentences = {s.strip() for s in sentence_of.values()}
        for sub in plan.subquestions:
            if sub.kind != "JUDGEMENT" or sub.unanswerable:
                continue
            labels = px._judgement_labels(plan, groups, sub, evidence)
            if not labels:
                continue  # the harness writes the not-computed line without a turn
            raw, problems = px._turn(
                client,
                ask=sub.ask,
                labels=labels,
                evidence=evidence,
                eligible=item["eligible"],
                language=language,
                question=item["question"],
                scenario=item["scenario"],
                judgement=None if variant == "base" else variant,
            )
            text = raw
            if raw is not None and raw != px.NOT_COMPUTED[language]:
                shown = shown_before(plan, groups, sentence_of, sub.id)
                text, earlier = px._drop_restated(px._drop_questions(raw), shown)
                text = text or px.JUDGEMENT_COPIED[language].format(sub=", ".join(earlier))
            rows.append(
                {
                    "id": item["id"],
                    "sub": sub.id,
                    "ask": sub.ask,
                    "evidence": {label: sentence_of.get(label) for label in labels},
                    "raw": raw,
                    "text": text,
                    "problems": problems,
                    "verdict": is_verdict(text, language, sentences),
                }
            )
            print(f"[{item['id']} {sub.id}] verdict={rows[-1]['verdict']}", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
    )
    return summary(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("set_file", type=Path)
    cap.add_argument("--only", nargs="+", required=True)
    cap.add_argument("--out", type=Path, required=True)
    cap.add_argument("--model")
    ask = sub.add_parser("run")
    ask.add_argument("inputs", type=Path)
    ask.add_argument("--variant", choices=("base", "A", "B"), required=True)
    ask.add_argument("--out", type=Path, required=True)
    ask.add_argument("--model")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "capture":
        capture(args.set_file, args.only, args.out, args.model)
    else:
        result = run(args.inputs, args.variant, args.out, args.model)
        print(f"{args.variant}: " + ", ".join(f"{k} {v}" for k, v in result.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

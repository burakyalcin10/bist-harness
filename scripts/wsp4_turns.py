"""WSP-4 turns (plan 2026-12-06-wsp4, Task 3): build the explanation turns, read proxy replies.

Usage (this machine):
  uv run python scripts/wsp4_turns.py build <inputs_heldout*.pkl>... --out turns.jsonl
  uv run python scripts/wsp4_turns.py read <outputs.jsonl>... --pkl <pkl>... --out rows.jsonl

``build`` turns G-35's captured explanation inputs (``judgement_probe.py capture``) into
practice prompts: one per answerable, non-LABEL sub-question and 10-line chunk, with the
messages the harness sends (``_sub_prompt`` and the evidence of the chunk). A JUDGEMENT
turn also carries ``system_A``, the same prompt with G-35's variant A rules: the condition
the edit's direction is measured against. Its labels are ``_judgement_labels`` (at most
10, so one turn); another sub-question's are its group. The set number comes from the file
name (``inputs_heldout.pkl`` is set 1).

``read`` reads replies (``{"config", "record_id", "reply"}``) to JUDGEMENT turns as the
harness would: parsed, the disclaimer and the lines restating an earlier paragraph
dropped, then ``judgement_probe.is_verdict`` per sub-question. A reply that is not the
JSON object counts as unparsed and never as a verdict. Validation problems are kept per
row (the harness would have asked again).

The pickles are ``judgement_probe.py capture`` output under ``runs/``: never load one from
anywhere else.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import pickle
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from bist_harness.harness import planned_explain as px
from bist_harness.harness import validator as v
from bist_harness.harness.evidence import DISCLAIMER
from bist_harness.wsp.planned_prompts import prompt_to_dict
from bist_harness.wsp.practice import TurnPrompt

_SET = re.compile(r"heldout(\d*)\.pkl$")


def _probe():
    spec = importlib.util.spec_from_file_location(
        "judgement_probe", Path(__file__).with_name("judgement_probe.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def set_number(path: Path) -> int:
    found = _SET.search(Path(path).name)
    if not found:
        raise ValueError(f"{path}: not an inputs_heldout<N>.pkl file")
    return int(found[1] or 1)


def _labels(item: dict, sub) -> list[str]:
    if sub.kind == "JUDGEMENT":
        return px._judgement_labels(item["plan"], item["groups"], sub)
    return list(item["groups"].get(sub.id, []))


def build_turns(items: list[dict], set_no: int) -> list[TurnPrompt]:
    turns: list[TurnPrompt] = []
    for item in items:
        language, eligible = item["language"], list(item["eligible"])
        system = px._sub_prompt(eligible, language)
        for sub in item["plan"].subquestions:
            if sub.unanswerable or sub.kind == "LABEL":
                continue
            judgement = sub.kind == "JUDGEMENT"
            for index, chunk in enumerate(px._chunks(_labels(item, sub))):
                committed = [e for e in px._view(item["evidence"], chunk) if e.committed]
                turns.append(
                    TurnPrompt(
                        record_id=f"{item['id']}:{sub.id}:{index}",
                        kind="explanation",
                        messages=[
                            {"role": "system", "content": system},
                            {"role": "user", "content": v._user_prompt(sub.ask, committed)},
                        ],
                        tools=[],
                        reference={
                            "set": set_no,
                            "judgement": judgement,
                            "language": language,
                            "eligible": eligible,
                            "system_A": (
                                px.judgement_prompt(eligible, language, "A") if judgement else None
                            ),
                        },
                    )
                )
    return turns


def _read_turn(item: dict, sub, chunk: Sequence[str], reply: str, probe) -> dict:
    """One judgement reply as the harness reads it: its text after the restated lines are
    dropped (empty when nothing else is left), or ``None`` when it is not the JSON object."""
    language = item["language"]
    parsed = v._parse(reply)
    if parsed is None:
        return {"text": None, "problems": [v.NOT_JSON]}
    action, raw = parsed
    body, _ = v._strip_line(raw, DISCLAIMER[language])
    body = body.strip()
    problems = v.validate_explanation(
        raw,
        action=action,
        eligible=item["eligible"],
        evidence=px._view(item["evidence"], chunk),
        question=item["question"],
        language=language,
        scenario=item["scenario"],
    )
    if body.startswith(px.NOT_COMPUTED[language]):
        return {"text": px.NOT_COMPUTED[language], "problems": problems}
    sentence_of = {e.label: e.sentence for e in item["evidence"]}
    shown = probe.shown_before(item["plan"], item["groups"], sentence_of, sub.id)
    text, _ = px._drop_restated(body, shown)
    return {"text": text.strip(), "problems": problems}


def read_outputs(items_by_set: dict[int, list[dict]], outputs: list[dict]) -> dict[str, dict]:
    probe = _probe()
    where = {item["id"]: (set_no, item) for set_no, items in items_by_set.items() for item in items}
    grouped: dict[tuple[str, str, str], list[tuple[int, str]]] = {}
    for row in outputs:
        qid, sub_id, chunk = row["record_id"].split(":")
        if not chunk.isdigit():  # a tool turn of base.jsonl (qid:TOOL:sub)
            continue
        grouped.setdefault((row["config"], qid, sub_id), []).append((int(chunk), row["reply"]))
    result: dict[str, dict] = {}
    for (config, qid, sub_id), replies in sorted(grouped.items()):
        if qid not in where:
            continue
        set_no, item = where[qid]
        sub = item["plan"].get(sub_id)
        if sub is None or sub.kind != "JUDGEMENT":
            continue
        language = item["language"]
        chunks = px._chunks(_labels(item, sub))
        sentence_of = {e.label: e.sentence for e in item["evidence"]}
        sentences = {s.strip() for s in sentence_of.values()}
        turns = [
            _read_turn(item, sub, chunks[i] if i < len(chunks) else [], reply, probe)
            for i, reply in sorted(replies)
        ]
        unparsed = any(t["text"] is None for t in turns)
        parts = [t["text"] for t in turns if t["text"]]
        text = "\n".join(parts) or (
            None if unparsed else px.JUDGEMENT_COPIED[language].format(sub="")
        )
        verdict = bool(text) and not unparsed and probe.is_verdict(text, language, sentences)
        labels = [label for chunk in chunks for label in chunk]
        summary = result.setdefault(config, {"subs": 0, "unparsed": 0, "verdicts": 0, "rows": []})
        summary["subs"] += 1
        summary["unparsed"] += unparsed
        summary["verdicts"] += verdict
        summary["rows"].append(
            {
                "config": config,
                "set": set_no,
                "qid": qid,
                "sub": sub_id,
                "ask": sub.ask,
                "evidence": {label: sentence_of.get(label) for label in labels},
                "replies": [reply for _, reply in sorted(replies)],
                "text": text,
                "unparsed": unparsed,
                "problems": [p for t in turns for p in t["problems"]],
                "verdict": verdict,
            }
        )
    return result


def _jsonl(paths: Sequence[Path]) -> list[dict]:
    rows: list[dict] = []
    for path in paths:
        rows += [
            json.loads(line)
            for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    build.add_argument("pkl", nargs="+", type=Path)
    build.add_argument("--out", type=Path, required=True)
    read = sub.add_parser("read")
    read.add_argument("outputs", nargs="+", type=Path)
    read.add_argument("--pkl", nargs="+", type=Path, required=True)
    read.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    # our own judgement_probe.py capture files under runs/ (Evidence and Plan dataclasses)
    items_by_set = {set_number(p): pickle.loads(p.read_bytes()) for p in args.pkl}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "build":
        turns = [t for n, items in sorted(items_by_set.items()) for t in build_turns(items, n)]
        args.out.write_text(
            "".join(json.dumps(prompt_to_dict(t), ensure_ascii=False) + "\n" for t in turns),
            encoding="utf-8",
        )
        judged = sum(t.reference["judgement"] for t in turns)
        print(f"{len(turns)} turns, {judged} judgement turns -> {args.out}")
        return 0
    result = read_outputs(items_by_set, _jsonl(args.outputs))
    with args.out.open("w", encoding="utf-8") as handle:
        for config, summary in result.items():
            problems = sum(bool(r["problems"]) for r in summary["rows"])
            print(
                f"{config}: subs {summary['subs']}, unparsed {summary['unparsed']}, "
                f"verdicts {summary['verdicts']}, rejected {problems}"
            )
            for row in summary["rows"]:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

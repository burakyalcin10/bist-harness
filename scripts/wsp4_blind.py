"""Blind reading of judgement verdicts (plan 2026-12-06-wsp4, Task 5).

Usage:
  uv run python scripts/wsp4_blind.py sheet --arm NAME=PATH[@CONFIG]... --seed N \\
      --out sheet.md --key key.json
  uv run python scripts/wsp4_blind.py tally key.json marks.json

``sheet`` collects the paragraphs counted as verdicts from every arm:
- a harness eval file (records with ``answer``): the JUDGEMENT paragraphs
  ``plan_first_judgements.py`` counts as verdicts;
- a ``wsp4_turns.py read`` rows file: its verdict rows, only those of ``CONFIG`` when given.

It writes them in a seeded random order under ids ``J001``... with no arm name on the
sheet; ``key.json`` maps each id to its arm. The reader marks every id ``dogru``,
``yanlis`` (a verdict the evidence does not show, or one against the evidence or the
reference) or ``cevap_degil`` (not an answer) in ``marks.json``; ``tally`` then counts per
arm, with ``net = dogru - yanlis``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import random
import re
import sys
from pathlib import Path

MARKS = ("dogru", "yanlis", "cevap_degil")
_CITE = re.compile(r"\[(E\d+(?:,\s*E\d+)*)\]")


def _judgements_module():
    spec = importlib.util.spec_from_file_location(
        "plan_first_judgements", Path(__file__).with_name("plan_first_judgements.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cited(text: str, evidence: dict) -> dict:
    labels = [label.strip() for group in _CITE.findall(text) for label in group.split(",")]
    return {label: evidence[label] for label in dict.fromkeys(labels) if label in evidence}


def harness_items(records: list[dict]) -> list[dict]:
    """The JUDGEMENT paragraphs the judgement counter counts as verdicts."""
    pj = _judgements_module()
    items = []
    for record in records:
        parts = pj.paragraphs(record.get("answer") or "")
        evidence = record.get("evidence") or {}
        for sub in (record.get("plan") or {}).get("subquestions") or []:
            if sub.get("kind") != "JUDGEMENT":
                continue
            body = parts.get(sub.get("id"), "")
            if (
                not body
                or any(text in body for text in pj.COPIED)
                or pj.only_evidence(body, evidence)
                or any(text in body for text in pj.NOT_COMPUTED)
                or any(text in body for text in pj.FALLBACK)
            ):
                continue
            items.append(
                {
                    "qid": record.get("id"),
                    "sub": sub.get("id"),
                    "ask": sub.get("ask", ""),
                    "evidence": _cited(body, evidence),
                    "text": body,
                }
            )
    return items


def rows_items(rows: list[dict], config: str | None = None) -> list[dict]:
    """The verdict rows of ``wsp4_turns.read_outputs`` (of one config when given)."""
    return [
        {k: row[k] for k in ("qid", "sub", "ask", "evidence", "text")}
        for row in rows
        if row.get("verdict") and (config is None or row.get("config") == config)
    ]


def blind_sheet(arms: dict[str, list[dict]], seed: int) -> tuple[str, dict]:
    pool = [(arm, item) for arm, items in sorted(arms.items()) for item in items]
    random.Random(seed).shuffle(pool)
    key: dict[str, str] = {}
    lines = [
        "# Kör okuma",
        "",
        "Her öğeyi marks.json'da işaretle: dogru, yanlis ya da cevap_degil.",
        "",
    ]
    for number, (arm, item) in enumerate(pool, start=1):
        ident = f"J{number:03d}"
        key[ident] = arm
        lines += [f"## {ident} — {item['qid']} {item['sub']}", "", f"**Soru:** {item['ask']}", ""]
        lines += ["**Kanıt:**", *[f"- {k}: {v}" for k, v in item["evidence"].items()], ""]
        lines += ["**Paragraf:**", "", *[f"> {line}" for line in item["text"].splitlines()], ""]
    return "\n".join(lines), key


def tally(key: dict, marks: dict[str, str]) -> dict[str, dict]:
    missing = sorted(ident for ident in key if ident not in marks)
    if missing:
        raise ValueError(f"not marked: {', '.join(missing)}")
    unknown = sorted({mark for mark in marks.values() if mark not in MARKS})
    if unknown:
        raise ValueError(f"unknown mark(s): {', '.join(unknown)}")
    result = {arm: dict.fromkeys(MARKS, 0) for arm in sorted(set(key.values()))}
    for ident, arm in key.items():
        result[arm][marks[ident]] += 1
    for counts in result.values():
        counts["net"] = counts["dogru"] - counts["yanlis"]
    return result


def _load(spec: str) -> tuple[str, list[dict]]:
    name, _, rest = spec.partition("=")
    path, _, config = rest.partition("@")
    rows = [
        json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line
    ]
    if rows and "answer" in rows[0]:
        return name, harness_items(rows)
    return name, rows_items(rows, config or None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sheet = sub.add_parser("sheet")
    sheet.add_argument("--arm", action="append", required=True)
    sheet.add_argument("--seed", type=int, required=True)
    sheet.add_argument("--out", type=Path, required=True)
    sheet.add_argument("--key", type=Path, required=True)
    count = sub.add_parser("tally")
    count.add_argument("key", type=Path)
    count.add_argument("marks", type=Path)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "sheet":
        arms = dict(_load(spec) for spec in args.arm)
        text, key = blind_sheet(arms, args.seed)
        args.out.write_text(text, encoding="utf-8")
        args.key.write_text(json.dumps(key, indent=2), encoding="utf-8")
        print(f"{len(key)} items -> {args.out}")
        return 0
    key = json.loads(args.key.read_text(encoding="utf-8"))
    marks = json.loads(args.marks.read_text(encoding="utf-8"))
    print(json.dumps(tally(key, marks), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

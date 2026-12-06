"""Count judgement verdicts, rejections and fallbacks in plan-first run records (K-179).

Usage: uv run python scripts/plan_first_judgements.py <records.jsonl> [<records.jsonl> ...]

The number scorer cannot see a verdict, so a judgement paragraph is read by its fixed harness
texts: a paragraph that is the "restated the evidence" note, the "same evidence as" note, the
"cannot be computed" note or the fallback evidence sentences is not a verdict; a missing or empty
paragraph is not one either. Everything else counts as a verdict (its correctness is read by hand).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from bist_harness.harness import planned_explain as px

_PARAGRAPH = re.compile(r"(?ms)^(S\d+): (.*?)(?=^S\d+: |\Z)")


def _before(template: str) -> str:
    return template.split("{")[0]


COPIED = tuple(_before(t) for t in (*px.JUDGEMENT_COPIED.values(), *px.SAME_AS.values()))
NOT_COMPUTED = tuple(px.NOT_COMPUTED.values())
FALLBACK = tuple(px.FALLBACK_HEAD.values())
LABEL_HEADS = tuple(f"{head}:" for head in px.LABEL_HEADING.values())


def read_records(path: str | Path) -> list[dict]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def paragraphs(answer: str) -> dict[str, str]:
    """Sub-question paragraphs; the label section after the last one is cut off."""
    found = {}
    for sub, body in _PARAGRAPH.findall(answer or ""):
        for head in LABEL_HEADS:
            body = body.split(head)[0]
        found[sub] = body.strip()
    return found


def only_evidence(body: str, evidence: dict) -> bool:
    """Every line of the paragraph is an evidence sentence with its labels: the model restated
    evidence that no earlier paragraph had shown, so the harness kept it. Records written before
    sprint 10 carry no ``evidence`` and are read by hand."""
    sentences = {sentence.strip() for sentence in evidence.values()}
    lines = [_LABELS.sub("", line).strip() for line in body.splitlines() if line.strip()]
    return bool(sentences) and bool(lines) and all(line in sentences for line in lines)


_LABELS = re.compile(r"\s*\[E\d+(?:,\s*E\d+)*\]\s*$")


def judgement_counts(records: list[dict]) -> dict:
    counts = dict.fromkeys(("subs", "verdicts", "copied", "not_computed", "fallback", "missing"), 0)
    for record in records:
        parts = paragraphs(record.get("answer") or "")
        evidence = record.get("evidence") or {}
        for sub in (record.get("plan") or {}).get("subquestions") or []:
            if sub.get("kind") != "JUDGEMENT":
                continue
            counts["subs"] += 1
            body = parts.get(sub.get("id"), "")
            if not body:
                counts["missing"] += 1
            elif any(text in body for text in COPIED) or only_evidence(body, evidence):
                counts["copied"] += 1
            elif any(text in body for text in NOT_COMPUTED):
                counts["not_computed"] += 1
            elif any(text in body for text in FALLBACK):
                counts["fallback"] += 1
            else:
                counts["verdicts"] += 1
    return counts


def run_counts(records: list[dict]) -> dict:
    counts = dict.fromkeys(("rejected", "fallback_records", "fallback_paragraphs", "no_call"), 0)
    for record in records:
        counts["rejected"] += len(record.get("rejected") or [])
        counts["fallback_records"] += bool(record.get("fallback"))
        counts["fallback_paragraphs"] += sum(
            any(text in body for text in FALLBACK)
            for body in paragraphs(record.get("answer") or "").values()
        )
        counts["no_call"] += sum(
            len(turn.get("no_call") or []) for turn in record.get("trail") or []
        )
    return counts


def _line(name: str, records: list[dict]) -> str:
    judged, run = judgement_counts(records), run_counts(records)
    return (
        f"{name}: {len(records)} q | judgement "
        + ", ".join(f"{k} {v}" for k, v in judged.items())
        + " | run "
        + ", ".join(f"{k} {v}" for k, v in run.items())
    )


def main(argv: list[str] | None = None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    everything: list[dict] = []
    for path in paths:
        records = read_records(path)
        everything += records
        print(_line(Path(path).name, records))
    if len(paths) > 1:
        print(_line("total", everything))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

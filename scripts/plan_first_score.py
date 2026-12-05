"""Score plan-first evaluation answers against the independent held-out reference.

Usage: uv run python scripts/plan_first_score.py <answers.jsonl> <reference.json> [--out X.md]

For every question of the reference, each group (a second-level key, e.g. ``bull_regime``)
is checked against the answer text:

* a scalar number matches when a number in the answer is within ``TOLERANCE`` of it
  (integers exactly); Turkish ("2,94") and English ("2.94") decimals both count;
* a date ``YYYY-MM-DD`` matches when it appears in the answer;
* a list of dates is reported as recall (found / total);
* a list of records (e.g. three squeezes) is scored leaf by leaf like scalars.

This is a proxy for the design's per-sub-question scoring (design 2026-12-02 §9): a group that
misses numbers is read by hand to tell a wrong answer from a disclosed definition difference.
No question text is read or stored here; only the ids, the answers and the reference values.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TOLERANCE = 0.05
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def numbers_in(text: str) -> list[float]:
    """Every number in the text, read both as Turkish and as English decimals."""
    text = re.sub(r"\d{4}-\d{2}-\d{2}", " ", text)  # dates are matched separately
    text = re.sub(r"\[E\d+\]", " ", text)  # evidence citations are labels, not numbers
    found: list[float] = []
    for raw in re.findall(r"-?\d[\d.,]*", text):
        raw = raw.rstrip(".,")
        for candidate in {raw.replace(".", "").replace(",", "."), raw.replace(",", "")}:
            try:
                found.append(float(candidate))
            except ValueError:
                continue
    return found


def _leaves(value, path: str):
    """Scalar leaves; a list of records is walked record by record (``[i]`` in the path),
    a list of plain values (dates) is one leaf."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from _leaves(inner, f"{path}.{key}" if path else key)
    elif isinstance(value, list) and any(isinstance(item, dict | list) for item in value):
        for n, item in enumerate(value):
            yield from _leaves(item, f"{path}[{n}]")
    else:
        yield path, value


def score_group(answer: str, group) -> dict:
    numbers = numbers_in(answer)
    scalars = hit = 0
    dates = dates_hit = 0
    missed: list[str] = []
    for path, value in _leaves(group, ""):
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and _DATE.match(item):
                    dates += 1
                    dates_hit += item in answer
            continue
        scalars += 1
        if isinstance(value, str):
            ok = _DATE.match(value) is not None and value in answer
        elif isinstance(value, int):
            ok = any(abs(n - value) < 1e-9 for n in numbers)
        else:
            ok = any(abs(n - value) <= TOLERANCE for n in numbers)
        hit += ok
        if not ok:
            missed.append(f"{path}={value}")
    return {
        "scalars": scalars,
        "hit": hit,
        "dates": dates,
        "dates_hit": dates_hit,
        "missed": missed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("answers")
    parser.add_argument("reference")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    answers = {}
    for line in Path(args.answers).read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            answers[record["id"]] = record
    reference = json.loads(Path(args.reference).read_text(encoding="utf-8"))
    lines = [
        "| Soru | Grup | Sayı eşleşmesi | Tarih listesi | Eksik |",
        "|---|---|---|---|---|",
    ]
    total = total_hit = 0
    for qid, groups in reference.items():
        record = answers.get(qid)
        if not isinstance(groups, dict):
            continue
        for name, group in groups.items():
            if record is None:
                lines.append(f"| {qid} | {name} | koşu yok | | |")
                continue
            result = score_group(record.get("answer") or "", group)
            total += result["scalars"]
            total_hit += result["hit"]
            dates = f"{result['dates_hit']}/{result['dates']}" if result["dates"] else ""
            missed = ", ".join(result["missed"][:6])
            lines.append(
                f"| {qid} | {name} | {result['hit']}/{result['scalars']} | {dates} | {missed} |"
            )
    lines.append("")
    share = f"{100 * total_hit / total:.1f}" if total else "0"
    lines.append(f"Toplam sayı eşleşmesi: {total_hit}/{total} (%{share})")
    text = "\n".join(lines)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

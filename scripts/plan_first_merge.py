"""Merge a partial plan-first re-run into the previous step's records (K-179).

Usage: uv run python scripts/plan_first_merge.py <base.jsonl> <new.jsonl> --out <merged.jsonl>

A record of ``new`` replaces the record with the same id; the order of ``base`` is kept and an
id that ``base`` does not have goes to the end.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def read_records(path: str | Path) -> list[dict]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def merge(base: list[dict], new: list[dict]) -> list[dict]:
    fresh = {record["id"]: record for record in new}
    merged = [fresh.pop(record["id"], record) for record in base]
    return merged + [record for record in new if record["id"] in fresh]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base")
    parser.add_argument("new")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    merged = merge(read_records(args.base), read_records(args.new))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in merged),
        encoding="utf-8",
    )
    print(f"{len(merged)} records -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

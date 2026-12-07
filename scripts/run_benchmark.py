"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Run the sealed benchmark set through every model of the lineup, one ``run_eval`` per model.

    uv run python scripts/run_benchmark.py [--run-dir DIR] [--group 9b|0p8b] [--dry-run]

Experiment D, one repeat, ``--today 2026-11-28``. Models whose directory already holds 36 D
records are skipped (resume). A failed model is printed as ``not run`` and the next starts.
Two concurrent processes (one per group) need the same explicit --run-dir: the default
stamp differs per process. The model address is only passed through the environment;
it is never printed or written.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bist_harness.eval import benchmark_models, benchmark_set  # noqa: E402
from bist_harness.eval.benchmark_models import ModelEntry  # noqa: E402
from bist_harness.ui.models import LOCAL_OLLAMA_URL  # noqa: E402

TODAY = "2026-11-28"
EXPECTED = 36


def _good_records(records_path: Path) -> int:
    """D records of one run that carry a real answer path (no error, model reachable)."""
    good = 0
    for line in records_path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except ValueError:  # a run killed mid-write leaves a truncated last line
            continue
        if not isinstance(record, dict) or record.get("experiment") != "D":
            continue
        if record.get("error") or record.get("outcome") == "MODEL_UNAVAILABLE":
            continue
        good += 1
    return good


def _complete(model_root: Path) -> bool:
    """A model counts as run only when some eval dir holds a good D record per question."""
    return any(_good_records(r) >= EXPECTED for r in model_root.glob("eval-*/records.jsonl"))


def plan(run_dir: Path, group: str | None, models: tuple[ModelEntry, ...]) -> list[ModelEntry]:
    """The models still to run: in the group (if given) and without a complete run."""
    return [
        m
        for m in models
        if (group is None or m.group == group)
        and not _complete(run_dir / benchmark_models.entry_dir(m))
    ]


def command(entry: ModelEntry, run_dir: Path, questions: Path) -> list[str]:
    return [
        sys.executable,
        "-m",
        "bist_harness.eval.run_eval",
        "--experiments",
        "D",
        "--repeats",
        "1",
        "--today",
        TODAY,
        "--questions-file",
        str(questions),
        "--model",
        entry.tag,
        "--out",
        str(run_dir / benchmark_models.entry_dir(entry)),
        *(["--planned"] if entry.planned else []),
    ]


def environment(entry: ModelEntry, base: Mapping[str, str]) -> dict[str, str]:
    env = dict(base)
    if entry.source == "local":
        env["BIST_LLM_BASE_URL"] = LOCAL_OLLAMA_URL
        env["BIST_LLM_API"] = "ollama"
    return env


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    parser.add_argument("--run-dir", type=Path, default=ROOT / "runs" / f"benchmark-{stamp}")
    parser.add_argument("--group", choices=sorted(benchmark_models.GROUPS))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        benchmark_set.verify()
    except ValueError as exc:
        print(f"refusing to run: {exc}", file=sys.stderr)
        return 2

    todo = plan(args.run_dir, args.group, benchmark_models.MODELS)
    print(f"run dir: {args.run_dir}")
    for entry in todo:
        print(f"  {entry.group}: {entry.tag} ({entry.role})")
    if not todo:
        print("nothing to run")
    if args.dry_run:
        return 0

    for entry in todo:
        print(f"running {entry.tag} ...", flush=True)
        result = subprocess.run(  # noqa: S603
            command(entry, args.run_dir, benchmark_set.PATH),
            env=environment(entry, os.environ),
            check=False,
        )
        if result.returncode != 0:
            print(f"{entry.tag}: not run (exit {result.returncode})")
        elif not _complete(args.run_dir / benchmark_models.entry_dir(entry)):
            print(f"{entry.tag}: not run (model unavailable or errors in the records)")
        else:
            print(f"{entry.tag}: done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

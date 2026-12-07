"""Run the scenario example questions through the real model, with a full trace each.

    uv run python scripts/run_examples.py [--today 2026-11-28] [--out runs/examples-<ts>]

Same path as the UI (``demo.run_question``, real gateway client, ``constrained_tools=False``).
Writes ``<id>.trace.json``, ``summary.md``, ``README.md`` and a dedicated ``store.sqlite``.
A failed run is recorded as is; nothing is substituted. One retry only for MODEL_UNAVAILABLE.
The configured model address is never written (checked before every write).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bist_harness import demo, trace_export  # noqa: E402
from bist_harness.config import Settings  # noqa: E402
from bist_harness.errors import LLMUnavailableError  # noqa: E402
from bist_harness.eval import run_eval  # noqa: E402
from bist_harness.harness import model_card  # noqa: E402
from bist_harness.harness.trace import scrub  # noqa: E402
from bist_harness.storage import db  # noqa: E402

SCENARIOS = ROOT / "data" / "examples" / "scenarios.jsonl"
MODEL_TAG = "bist-r16-e2"
README = (
    "Scenario example runs by the group's own model (descriptive demonstration, not the "
    "pre-registered test result). Each `<id>.trace.json` holds the full trace of one run; "
    "`summary.md` lists the outcomes.\n"
)


def code_state(repo: Path = ROOT) -> dict:
    """The short git commit and whether tracked files differ from it (``dirty``)."""

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8"
        )
        return done.stdout.strip() if done.returncode == 0 else ""

    commit = git("rev-parse", "--short", "HEAD") or "unknown"
    return {
        "commit": commit,
        "dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "path": "plan-first" if demo.live_planned() else "scenario",
    }


def code_line(state: dict | None) -> str:
    if not state:
        return ""
    tree = "dirty" if state["dirty"] else "clean"
    line = f"Code: git commit {state['commit']}, working tree {tree}."
    path = {
        "plan-first": "plan-first path (the CLI and UI default)",
        "scenario": f"scenario path ({demo.PLANNED_PATH_ENV}=0)",
    }.get(state.get("path"))
    return f"{line} Harness path: {path}." if path else line


def load_questions(path: Path = SCENARIOS) -> list[dict]:
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return rows


def secrets() -> list[str]:
    url = Settings.from_env().llm_base_url
    parsed = urlparse(url)
    found = {url, url.rstrip("/"), parsed.netloc, parsed.hostname or ""}
    return sorted((s for s in found if s), key=len, reverse=True)


def assert_clean(files: dict[str, str], bad: list[str]) -> None:
    """Fail loudly (without printing the address) if any file text holds a secret."""
    for name, text in files.items():
        low = text.lower()
        if any(s.lower() in low for s in bad):
            raise RuntimeError(f"model address found in {name}; nothing written")


def _first_sentence(text: str | None) -> str:
    text = " ".join((text or "").split())
    match = re.search(r"(?<=[.!?])\s", text)
    return (text[: match.start()] if match else text)[:240]


def _attempt(row, make_client, conn, call_tool, today):
    client = make_client()
    start = time.monotonic()
    try:
        analysis = demo.run_question(
            row["question"],
            client=client,
            conn=conn,
            call_tool=call_tool,
            today=today,
            planned=demo.live_planned(),  # the path the CLI and UI run
        )
        error = None
    except LLMUnavailableError as exc:
        analysis, error = None, ("MODEL_UNAVAILABLE", str(exc))
    except Exception as exc:  # recorded as is
        analysis, error = None, (f"CRASH:{type(exc).__name__}", str(exc))
    return client, analysis, error, time.monotonic() - start


def run_one(row, make_client, conn, call_tool, today, bad):
    retried = False
    client, analysis, error, latency = _attempt(row, make_client, conn, call_tool, today)
    unavailable = error and error[0] == "MODEL_UNAVAILABLE"
    if unavailable or (analysis is not None and analysis.outcome == "MODEL_UNAVAILABLE"):
        retried = True
        client, analysis, error, latency = _attempt(row, make_client, conn, call_tool, today)
    tag = getattr(client, "model", None)
    card = model_card.model_card(tag) if tag else {}
    sha = card.get("adapter_sha256")
    if analysis is not None:
        export = trace_export.export_analysis(conn, analysis.analysis_id)
        outcome = analysis.outcome or "ANSWERED"
        answer = export.get("final_answer")
    else:
        export = {
            "question": row["question"],
            "today": today,
            "label": trace_export.LABEL,
            "model": {"tag": tag},
            "error": error[0],
            "error_detail": scrub(error[1], bad),
        }
        outcome, answer = error[0], None
    return {
        "row": row,
        "export": scrub(export, bad),
        "outcome": outcome,
        "latency": latency,
        "tag": tag,
        "sha": sha,
        "first": _first_sentence(answer),
        "retried": retried,
    }


def notes_md(rows: list[dict]) -> str:
    """One line per question that carries a note (a rephrase after an earlier run); empty
    when none does."""
    lines = [f"- {r['id']}: {r['note']}" for r in rows if r.get("note")]
    if not lines:
        return ""
    return chr(10).join(["", "## Question notes", "", *lines]) + chr(10)


def summary_md(results: list[dict], state: dict | None = None) -> str:
    lines = [
        "# Scenario example runs",
        "",
        "Descriptive demonstration, not the pre-registered test result.",
        "",
        *([code_line(state), ""] if state else []),
        "| id | scenario | language | outcome | latency | model | adapter sha256 | first sentence"
        " |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        row = r["row"]
        outcome = r["outcome"] + (" (retried once after MODEL_UNAVAILABLE)" if r["retried"] else "")
        first = r["first"].replace("|", chr(92) + "|") or "-"
        sha = (r["sha"] or "-")[:12]
        lines.append(
            f"| {row['id']} | {row['scenario']} | {row['lang']} | {outcome} | "
            f"{r['latency']:.1f}s | {r['tag'] or '-'} | {sha} | {first} |"
        )
    return chr(10).join(lines) + chr(10) + notes_md([r["row"] for r in results])


def run_examples(
    questions, *, out_dir: Path, make_client, call_tool, today: str, state: dict | None = None
) -> Path:
    out_dir = Path(out_dir)
    bad = secrets()
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = db.connect(out_dir / "store.sqlite")
    results = [run_one(q, make_client, conn, call_tool, today, bad) for q in questions]
    files = {
        f"{r['row']['id']}.trace.json": json.dumps(r["export"], ensure_ascii=False, indent=2)
        for r in results
    }
    files["summary.md"] = summary_md(results, state)
    files["README.md"] = (
        README
        + (code_line(state) + chr(10) if state else "")
        + notes_md([r["row"] for r in results])
    )
    conn.close()
    # The store is binary: scan its bytes too (the address could sit in a stored question).
    files["store.sqlite"] = (out_dir / "store.sqlite").read_bytes().decode("utf-8", "ignore")
    assert_clean(files, bad)
    for name, text in files.items():
        if name != "store.sqlite":
            (out_dir / name).write_text(text, encoding="utf-8")
    return out_dir


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--today", default="2026-11-28")
    parser.add_argument("--out")
    parser.add_argument("--model", default=MODEL_TAG)
    args = parser.parse_args(argv)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else ROOT / "runs" / f"examples-{stamp}"
    run_examples(
        load_questions(),
        out_dir=out,
        make_client=lambda: demo._make_client(args.model),
        call_tool=run_eval._server_call_tool,
        today=args.today,
        state=code_state(),
    )
    print(f"examples written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

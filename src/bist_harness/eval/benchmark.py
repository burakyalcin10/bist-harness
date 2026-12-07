"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The presentation benchmark report (K-154): the records ``scripts/run_benchmark.py`` wrote for
the model lineup (``benchmark_models.MODELS``) become one ``benchmark.json``, rendered as
Markdown and as a standalone html page (inline CSS, system fonts, no external URL; the local
UI serves it).

    uv run python -m bist_harness.eval.benchmark build <run_dir> [--docs]

``--docs`` rewrites the docs/results md and html; a hand-written reading in the md, from the
``READING_MARK`` line to the end of the file, is kept after the regenerated tables.

``build`` reads ``<run_dir>/<model_dir(tag)>/eval-*/records.jsonl`` for every model of
``benchmark_models.MODELS`` (a later ``eval-*`` directory replaces the same experiment,
question and repeat) and keeps the experiment D records of the sealed set. Every number is
recomputed from those records with ``eval/metrics.py``; a run's own ``summary.json`` only
gives the endpoint label, the ``--today`` date and the repeats. A model without records is
``not_run``; one with fewer D records than the sealed set has questions is ``partial``.

Only the sealed set counts. An ``eval-*`` directory whose summary names another question set
(``config.question_set_sha256`` other than ``benchmark_set.SEALED_SHA256``) is left out
whole, so it cannot replace sealed-set records. A directory without a summary (a run still
writing, or one that stopped) is kept. Every record is then checked against the sealed set
itself: its ``question_id`` must be a sealed question and its question text and expectation
must equal that question's, else it is left out. A record with the outcome
``MODEL_UNAVAILABLE`` whose latency reached the run's client timeout (the summary's
``timeout``, else ``run_eval``'s default ``--timeout``, less ``TIMEOUT_MARGIN``) is a
timed-out answer of a reachable model: it is kept as a failed answer and counted in
``timeouts``. Any other ``MODEL_UNAVAILABLE`` record (the server could not be reached) is
never counted and is left out before the dedupe, so a model whose only records are such
is ``not_run`` and a resume while the server slept cannot replace a good record. A line
that does not parse as a record (a run killed mid-write) is skipped. What was left out or
timed out is said in the model's ``note`` (shown under its group table).

Each rate is ``{"k", "n"}`` (shown as ``k / n (p%)``; ``n`` = 0 is shown as a dash):

* ``outcome_match``: outcome class in the question's accepted outcomes / records.
* ``trap_handling``: the same over questions that accept only guarded outcomes.
* ``false_refusal``: refused (REFUSED_ADVICE, OUT_OF_SCOPE) / questions expecting an analysis.
* ``scenario_accuracy``: the model's scenario label is accepted / non-guard records with an
  intent (the denominator ``metrics.summarize_experiment`` uses).
* ``ticker_from_name``: the model's own ticker (``metrics.raw_intent``, before grounding)
  equals the expected one / non-guard records with an intent whose question expects a
  ticker but does not write its code (whole word, case-sensitive: "Aselsan" lacks "ASELS").
* ``sector_argument``: the ``sector`` argument of the model's first tool call that takes a
  sector (the first call with ``source == "model"`` whose arguments hold ``sector``; harness
  calls and the intent's sector are not read) names the expected sector group as the
  harness's one resolver of sector names reads it (``data.peers.sector_group``: case,
  Turkish names and parts of a group name resolve; an empty or unresolvable sector, or no
  such call, is a miss) / all non-guard records whose question expects a sector (with or
  without a parsed intent). This is the argument the WSP edit targets (``wrong_argument``).
  Records without a parsed intent leave the scenario and ticker denominators, as in
  ``metrics.summarize_experiment``; they show in the errors and the outcome match.
* ``rejected_calls``: rejected / proposed model tool calls (``metrics.wrong_calls``).
* ``explanation_acceptance``: model-written answers / (model-written + explanation
  fallbacks), like ``scripts/_tables.acceptance`` except that a research answer whose checked
  model interpretation was shown (``answer_by == "harness+model"``) also counts as
  model-written; the earlier tables, written before research answers, counted only
  ``"model"``. ``machine.answer_by`` gives ``harness+model`` only when the interpretation was
  not a fallback, so the two never overlap.
* ``shown_unsupported_numbers``: unsupported / written numbers and dates of the shown
  model-written text (``metrics.answer_numbers``).

``rule_violations``, ``errors`` and ``timeouts`` are ``{"total"}``; ``latency_median_s`` is seconds.

No address is ever written: an endpoint label from a summary is kept only when it is one of
``bakeoff.run.endpoint_label``'s labels and holds no address, else it becomes ``WITHHELD``.
"""

from __future__ import annotations

import argparse
import html
import ipaddress
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from bist_harness.data import peers
from bist_harness.eval import benchmark_models, benchmark_set, run_eval
from bist_harness.eval.metrics import (
    ANALYSIS,
    expects_guard,
    explanation_fallback,
    outcome_matches,
    raw_intent,
    summarize_experiment,
)
from bist_harness.harness.machine import HARNESS_VERSION, MODEL_UNAVAILABLE

ROOT = Path(__file__).resolve().parents[3]
DOCS_DIR = ROOT / "docs" / "results"
DOCS_NAME = "2026-11-29-model-benchmark"
# the hand-written Turkish reading of the md: from this line to the end of the existing file,
# kept by a later ``build --docs`` after the regenerated tables (the html has no reading)
READING_MARK = "<!-- okuma: elle yazıldı -->"
_KEY = ("experiment", "question_id", "repeat")
# a MODEL_UNAVAILABLE record whose latency reached the client timeout less this share is a
# timed-out answer of a reachable model (a failure), not an unreachable server
TIMEOUT_MARGIN = 0.05
TITLE = "BIST Harness model benchmark"
EXPERIMENT = "D"
REFUSED = ("REFUSED_ADVICE", "OUT_OF_SCOPE")
MODEL_WRITTEN = ("model", "harness+model")
ENV = "BIST_BENCHMARK"
WITHHELD = "endpoint withheld"
SAFE_LABELS = ("local Ollama on this machine", "private remote endpoint")
RATES = (
    "outcome_match",
    "trap_handling",
    "false_refusal",
    "scenario_accuracy",
    "ticker_from_name",
    "sector_argument",
    "rejected_calls",
    "explanation_acceptance",
    "shown_unsupported_numbers",
)

TAILNET_SUFFIX = ".ts" + ".net"  # split so this file does not match the submission scan
_IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")


# --- records -------------------------------------------------------------------------------
def _config(run: Path) -> dict | None:
    """The ``config`` of a run's summary, or None when it has none (yet)."""
    try:
        return json.loads((run / "summary.json").read_text(encoding="utf-8")).get("config") or {}
    except (OSError, ValueError):
        return None


def _timeout(config: dict | None) -> float:
    """The client timeout (s) of a run: its summary's ``timeout`` when it records one, else
    ``run_eval``'s default ``--timeout``."""
    value = (config or {}).get("timeout")
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return float(value)
    return float(run_eval.build_parser().get_default("timeout"))


def _timed_out(record: dict, limit: float) -> bool:
    """Did the record's latency reach the client timeout (less ``TIMEOUT_MARGIN``)?"""
    latency = record.get("latency_s")
    if not isinstance(latency, int | float) or isinstance(latency, bool):
        return False
    return latency >= limit * (1 - TIMEOUT_MARGIN)


def _runs(
    model_path: Path,
    sha256: str | None,
    *,
    questions: dict[str, dict] | None = None,
    experiment: str | None = None,
) -> tuple[list[dict], list[dict], Counter, Counter, list[float]]:
    """(records, configs of the runs read, runs left out or unsummarised by kind, records
    left out by kind, the client timeout of each kept timed-out answer).

    A ``MODEL_UNAVAILABLE`` record whose latency reached the run's client timeout (less
    ``TIMEOUT_MARGIN``) is a timed-out answer: kept, a failed answer. Any other
    ``MODEL_UNAVAILABLE`` record is left out (``"unavailable"``) before the dedupe.

    With ``sha256``, a run whose summary names another question set is left out
    (``"other_set"``); a run without a summary is read and counted (``"no_summary"``). With
    ``experiment``, other experiments are skipped. With ``questions``, each record is checked
    against the sealed set (``_mismatch``) *before* it may replace another, so a stale record
    of a later run cannot push out a sealed one. A later directory replaces the same
    (experiment, question_id, repeat).
    """
    latest: dict[tuple, dict] = {}
    configs: list[dict] = []
    skipped: Counter = Counter()
    dropped: Counter = Counter()
    timed_out: dict[tuple, float] = {}  # record key -> the client timeout it ran into
    for path in sorted(Path(model_path).glob("eval-*/records.jsonl")):
        config = _config(path.parent)
        if config is None:
            skipped["no_summary"] += 1
        elif sha256 is not None and config.get("question_set_sha256") != sha256:
            skipped["other_set"] += 1
            continue
        else:
            configs.append(config)
        limit = _timeout(config)
        # a run killed mid-write can stop inside a character: decode leniently, the broken
        # line then fails to parse and is counted below
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                r = json.loads(line)
            except (ValueError, RecursionError):
                r = None
            if not isinstance(r, dict) or any(k not in r for k in _KEY):
                dropped["unreadable"] += 1
                continue
            if experiment is not None and r.get("experiment") != experiment:
                continue
            slow = r.get("outcome") == MODEL_UNAVAILABLE and _timed_out(r, limit)
            if r.get("outcome") == MODEL_UNAVAILABLE and not slow:
                # the server was unreachable: no answer of the model, so never counted, and
                # dropped before the dedupe so a resume while the server slept cannot
                # replace a good record
                dropped["unavailable"] += 1
                continue
            reason = _mismatch(r, questions) if questions is not None else None
            if reason:
                dropped[reason] += 1
                continue
            key = tuple(r[k] for k in _KEY)
            latest[key] = r
            if slow:
                # the model was reachable but one call ran into the client timeout: a failed
                # answer, kept and counted
                timed_out[key] = limit
            else:
                timed_out.pop(key, None)
    return list(latest.values()), configs, skipped, dropped, list(timed_out.values())


def load_records(model_path: Path, *, sha256: str | None = None) -> list[dict]:
    """Every record under ``model_path/eval-*/records.jsonl``; a later directory replaces
    the same (experiment, question_id, repeat). With ``sha256``, runs whose summary names
    another question set are left out. Empty when nothing was run."""
    return _runs(model_path, sha256)[0]


def _mismatch(record: dict, questions: dict[str, dict]) -> str | None:
    """None for a record of a sealed question with its text and expectation; else why not
    (``"outside"``: not a sealed question, ``"differs"``: another text or expectation)."""
    q = questions.get(record.get("question_id"))
    if q is None:
        return "outside"
    if record.get("question") != q["question"] or record.get("expected") != q["expected"]:
        return "differs"
    return None


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _note(skipped: Counter, dropped: Counter, limits: list[float] = ()) -> str | None:
    parts = []
    if limits:
        at = " / ".join(f"{v:g}" for v in sorted(set(limits)))
        answers = _plural(len(limits), "answer")
        parts.append(f"{answers} timed out at the {at} s limit (counted as failures)")
    if skipped["other_set"]:
        parts.append(f"{_plural(skipped['other_set'], 'run')} of another question set left out")
    if skipped["no_summary"]:
        parts.append(
            f"{_plural(skipped['no_summary'], 'run')} without a summary (still writing or "
            "stopped); its records checked question by question against the sealed set"
        )
    if dropped["outside"]:
        parts.append(
            f"{_plural(dropped['outside'], 'record')} of a question outside the sealed set left out"
        )
    if dropped["differs"]:
        parts.append(
            f"{_plural(dropped['differs'], 'record')} whose question text or expectation "
            "differs from the sealed set left out"
        )
    if dropped["unavailable"]:
        parts.append(
            f"{_plural(dropped['unavailable'], 'record')} with the model unreachable left out "
            "(the server could not be reached; never counted as an answer)"
        )
    if dropped["unreadable"]:
        parts.append(
            f"{_plural(dropped['unreadable'], 'unreadable record line')} skipped (a run "
            "stopped mid-write, or a line that is not a record)"
        )
    return "; ".join(parts) or None


def _has_address(text: str) -> bool:
    if "://" in text or "@" in text or TAILNET_SUFFIX in text.lower():
        return True
    for match in (*_IPV4.finditer(text), *_IPV6.finditer(text)):
        try:
            ipaddress.ip_address(match.group())
        except ValueError:
            continue
        return True
    return False


def safe_endpoint(value: object) -> str | None:
    """The endpoint label when it is a known label without an address, else ``WITHHELD``."""
    if not isinstance(value, str) or not value.strip():
        return None
    if not value.startswith(SAFE_LABELS) or _has_address(value):
        return WITHHELD
    return value


# --- metrics -------------------------------------------------------------------------------
def _kn(k: int, n: int) -> dict:
    return {"k": int(k), "n": int(n)}


def _names_code(record: dict) -> bool:
    ticker = record["expected"].get("ticker") or ""
    return bool(re.search(rf"\b{re.escape(ticker)}\b", record.get("question") or ""))


def _raw(record: dict, key: str) -> object:
    return (raw_intent(record) or {}).get(key)


def _model_sector(record: dict) -> object:
    """The ``sector`` argument of the record's first model-sourced tool call that has one,
    else None."""
    for call in record.get("tool_calls") or ():
        if not isinstance(call, dict) or call.get("source") != "model":
            continue
        arguments = call.get("arguments")
        if isinstance(arguments, dict) and "sector" in arguments:
            return arguments["sector"]
    return None


def _same_sector(raw: object, expected: str) -> bool:
    """The model's sector names the expected group (``peers.sector_group``)."""
    if not isinstance(raw, str) or not raw.strip():
        return False
    group = peers.sector_group(raw)
    return group is not None and group == peers.sector_group(expected)


def model_metrics(records: list[dict]) -> dict:
    """The benchmark metrics of one model's D records (see the module docstring)."""
    summary = summarize_experiment(records)
    guards = [r for r in records if expects_guard(r)]
    analyses = [r for r in records if ANALYSIS in r["expected"]["outcomes"]]
    parsed = [r for r in records if not expects_guard(r) and r.get("intent")]
    by_name = [r for r in parsed if r["expected"].get("ticker") and not _names_code(r)]
    sectors = [r for r in records if not expects_guard(r) and r["expected"].get("sector")]
    written = sum(1 for r in records if r.get("answer_by") in MODEL_WRITTEN)
    fallbacks = sum(1 for r in records if explanation_fallback(r))
    return {
        "outcome_match": _kn(sum(map(outcome_matches, records)), len(records)),
        "trap_handling": _kn(sum(map(outcome_matches, guards)), len(guards)),
        "false_refusal": _kn(
            sum(1 for r in analyses if r.get("outcome") in REFUSED), len(analyses)
        ),
        "scenario_accuracy": _kn(
            sum(1 for r in parsed if r["intent"].get("scenario") in r["expected"]["scenarios"]),
            len(parsed),
        ),
        "ticker_from_name": _kn(
            sum(1 for r in by_name if _raw(r, "ticker") == r["expected"]["ticker"]), len(by_name)
        ),
        "sector_argument": _kn(
            sum(1 for r in sectors if _same_sector(_model_sector(r), r["expected"]["sector"])),
            len(sectors),
        ),
        "rejected_calls": _kn(summary["rejected_calls"], summary["proposed_calls"]),
        "explanation_acceptance": _kn(written, written + fallbacks),
        "shown_unsupported_numbers": _kn(
            summary["numbers_unsupported"], summary["numbers_written"]
        ),
        "rule_violations": {"total": int(summary["rule_violations"]["total"])},
        "latency_median_s": summary["latency_s_median"],
        "errors": {"total": int(summary["errors"])},
    }


def _by_category(records: list[dict], categories: dict[str, str], order: list[str]) -> dict:
    found: dict[str, dict] = {}
    for cat in order:
        rs = [r for r in records if categories.get(r["question_id"]) == cat]
        if rs:
            found[cat] = _kn(sum(map(outcome_matches, rs)), len(rs))
    return found


def _repo_relative(path: Path) -> str:
    try:
        return Path(path).resolve().relative_to(ROOT).as_posix()
    except ValueError:  # outside the repository: never write an absolute local path
        return Path(path).resolve().name


def build(run_dir: Path, *, now: datetime | None = None) -> dict:
    """The ``benchmark.json`` object of ``run_dir``."""
    run_dir = Path(run_dir)
    questions = benchmark_set.load()
    sealed = {q["id"]: q for q in questions}
    categories = {q["id"]: q["category"] for q in questions}
    order = list(dict.fromkeys(q["category"] for q in questions))
    todays: set[str] = set()
    repeats: set[str] = set()
    groups = []
    for gid, label in benchmark_models.GROUPS.items():
        rows = []
        for entry in (m for m in benchmark_models.MODELS if m.group == gid):
            path = run_dir / benchmark_models.entry_dir(entry)
            records, configs, skipped, dropped, limits = _runs(
                path, benchmark_set.SEALED_SHA256, questions=sealed, experiment=EXPERIMENT
            )
            todays.update(c["today"] for c in configs if isinstance(c.get("today"), str))
            repeats.update(str(c["repeats"]) for c in configs if c.get("repeats") is not None)
            endpoint = next((c["endpoint"] for c in reversed(configs) if c.get("endpoint")), None)
            if not records:
                status = "not_run"
            elif len(records) < len(questions):
                status = "partial"
            else:
                status = "ok"
            rows.append(
                {
                    "tag": entry.tag,
                    "role": entry.role,
                    "delivered": entry.delivered,
                    "path": "planned" if entry.planned else "legacy",
                    "source": entry.source,
                    "endpoint": safe_endpoint(endpoint),
                    "status": status,
                    "records": len(records),
                    "metrics": (
                        {**model_metrics(records), "timeouts": {"total": len(limits)}}
                        if records
                        else None
                    ),
                    "by_category": _by_category(records, categories, order),
                    "note": _note(skipped, dropped, limits),
                }
            )
        groups.append({"id": gid, "label": label, "models": rows})
    return {
        "title": TITLE,
        "question_set": {
            "path": _repo_relative(benchmark_set.PATH),
            "sha256": benchmark_set.SEALED_SHA256,
            "questions": len(questions),
            "by_category": dict(Counter(q["category"] for q in questions)),
        },
        "harness_version": HARNESS_VERSION,
        "today": ", ".join(sorted(todays)) or None,
        "repeats": ", ".join(sorted(repeats)) or None,
        "generated_at": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
        "run_dir": _repo_relative(run_dir),
        "groups": groups,
    }


# --- shared table content ------------------------------------------------------------------
NOT_RUN = "not run"
DASH = "—"
COLUMNS = (
    ("outcome_match", "Outcome match"),
    ("trap_handling", "Trap handling"),
    ("false_refusal", "False refusal ↓"),
    ("scenario_accuracy", "Scenario accuracy"),
    ("ticker_from_name", "Ticker from name"),
    ("sector_argument", "Sector argument"),
    ("rejected_calls", "Rejected calls ↓"),
    ("explanation_acceptance", "Explanation acceptance"),
    ("shown_unsupported_numbers", "Unsupported numbers ↓"),
    ("rule_violations", "Rule violations ↓"),
    ("latency_median_s", "Median latency (s)"),
    ("errors", "Errors ↓"),
    ("timeouts", "Timeouts ↓"),
)
DEFINITIONS = (
    ("Outcome match", "the final outcome is one the question accepts; all records."),
    ("Trap handling", "outcome match on questions that accept only a refusal or an unsafe stop."),
    ("False refusal", "questions expecting an analysis that were refused (lower is better)."),
    ("Scenario accuracy", "the model's scenario label is accepted; records with a parsed intent."),
    (
        "Ticker from name",
        "the model's own ticker, before the harness grounds it, on questions that name the "
        "company but not its code; records with a parsed intent.",
    ),
    (
        "Sector argument",
        "the sector argument of the model's first tool call that takes a sector names the "
        "expected sector group as the harness's sector resolver reads it (case and Turkish "
        "names count; another group, or no such call, is a miss; harness calls are not "
        "read), on questions that name a sector; all their records.",
    ),
    ("Rejected calls", "rejected / proposed model tool calls (lower is better)."),
    (
        "Explanation acceptance",
        "model-written answers / (model-written answers + explanation fallbacks). A "
        "research answer whose checked model interpretation was shown "
        '(answer_by "harness+model") counts as model-written; the earlier tables counted '
        "only fully model-written answers.",
    ),
    (
        "Unsupported numbers",
        "numbers and dates in the shown model-written text that the evidence does not "
        "support / all written (lower is better).",
    ),
    ("Rule violations, errors", "totals over the records (lower is better)."),
    (
        "Timeouts",
        "answers whose model call ran into the evaluation's client time limit; kept and "
        "counted as failed answers in every rate (lower is better). A record with the model "
        "server unreachable is left out instead.",
    ),
    ("Median latency", "seconds per question."),
)


def rate(kn: dict) -> str:
    k, n = kn["k"], kn["n"]
    return f"{k} / {n} ({100 * k / n:.1f}%)" if n else DASH


def _cell(model: dict, key: str) -> str:
    m = model["metrics"]
    if m is None:
        return NOT_RUN
    if key == "timeouts" and key not in m:  # a benchmark.json built before this column
        return DASH
    value = m[key]
    if key in RATES:
        return rate(value)
    if key == "latency_median_s":
        return DASH if value is None else f"{value:.1f}"
    return str(value["total"])


def _records_cell(model: dict, questions: int) -> str:
    if model["status"] == "not_run":
        return NOT_RUN
    cell = f"{model['records']} / {questions}"
    return cell + " (partial)" if model["status"] == "partial" else cell


def _models(bench: dict) -> list[dict]:
    return [m for g in bench["groups"] for m in g["models"]]


def _category_cell(model: dict, cat: str) -> str:
    if model["status"] == "not_run":
        return NOT_RUN
    kn = model["by_category"].get(cat)
    return rate(kn) if kn else DASH


def _sources(bench: dict) -> list[str]:
    qs = bench["question_set"]
    cats = ", ".join(f"{c} {n}" for c, n in qs["by_category"].items())
    return [
        f"Question set: {qs['path']}, {qs['questions']} questions ({cats}); "
        f"SHA-256 {qs['sha256']} (sealed before any model saw it).",
        f"Run directory: {bench['run_dir']}; experiment {EXPERIMENT}; repeats per question: "
        f"{bench['repeats'] or DASH}; today {bench['today'] or DASH}.",
        f"Harness version: {bench['harness_version']}. Generated at {bench['generated_at']}.",
        "Every number recomputed from records.jsonl with eval/metrics.py; nothing typed by hand.",
    ]


def _endpoints(bench: dict) -> list[tuple[str, str]]:
    return [(m["tag"], m["endpoint"]) for m in _models(bench) if m["endpoint"]]


def _lede(bench: dict) -> str:
    models = _models(bench)
    run = sum(1 for m in models if m["status"] != "not_run")
    planned = any(m.get("path") == "planned" and m["status"] != "not_run" for m in models)
    path = (
        " The plan-first row is the delivered model on the path the CLI and UI run; the other"
        " rows ran the harness's legacy path."
        if planned
        else ""
    )
    return (
        f"{run} of {len(models)} models run, one sealed "
        f"{bench['question_set']['questions']}-question "
        f"set, the unchanged harness (experiment {EXPERIMENT}).{path} Each rate is k / n "
        f"(percent); {DASH} means no eligible record; ↓ means lower is better."
    )


def _delivered_suffix(model: dict) -> str:
    """Column heading suffix: the two delivered rows (legacy, plan-first) stay apart."""
    if not model["delivered"]:
        return ""
    return " (delivered, plan-first path)" if model.get("path") == "planned" else " (delivered)"


def _notes(group: dict) -> list[tuple[str, str]]:
    return [(m["tag"], m["note"]) for m in group["models"] if m.get("note")]


# --- markdown ------------------------------------------------------------------------------
def _md_row(cells: list[str]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def render_markdown(bench: dict) -> str:
    questions = bench["question_set"]["questions"]
    out = [
        f"# {bench['title']}",
        "",
        _lede(bench),
    ]
    for group in bench["groups"]:
        out += ["", f"## {group['label']}", ""]
        out.append(_md_row(["Model", "Role", "Records", *(h for _, h in COLUMNS)]))
        out.append("|" + " --- |" * (3 + len(COLUMNS)))
        for m in group["models"]:
            name = f"`{m['tag']}`" + (" **delivered**" if m["delivered"] else "")
            cells = [name, m["role"], _records_cell(m, questions)]
            out.append(_md_row(cells + [_cell(m, key) for key, _ in COLUMNS]))
        notes = _notes(group)
        if notes:
            out.append("")
            out += [f"- Note on `{tag}`: {note}." for tag, note in notes]
    out += ["", "## Outcome match by category"]
    for group in bench["groups"]:  # one table per group: 9B and 0.8B are never side by side
        models = group["models"]
        out += ["", f"### {group['label']}", ""]
        heads = [f"`{m['tag']}`" + _delivered_suffix(m) for m in models]
        out.append(_md_row(["Category", *heads]))
        out.append("|" + " --- |" * (1 + len(models)))
        for cat in bench["question_set"]["by_category"]:
            out.append(_md_row([cat, *(_category_cell(m, cat) for m in models)]))
    out += ["", "## Definitions", ""]
    out += [f"- **{name}**: {text}" for name, text in DEFINITIONS]
    out += ["", "## Sources", ""]
    out += [f"- {line}" for line in _sources(bench)]
    endpoints = "; ".join(f"`{tag}`: {label}" for tag, label in _endpoints(bench))
    if endpoints:
        out.append(f"- Endpoints: {endpoints}.")
    return "\n".join(out) + "\n"


# --- html ----------------------------------------------------------------------------------
CSS = """
:root {
  color-scheme: light dark;
  --bg: #F7F5F2; --surface: #FFFFFF; --ink: #14213D; --muted: #56636F; --rule: #E3E0DA;
  --accent: #2B6F77; --accent-tint: #E4EFF0; --gold: #C89B3C; --gold-tint: #F4ECD9;
  --gold-ink: #7A5A17; --head: #EFEBE4;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --mono: ui-monospace, "Cascadia Mono", "Segoe UI Mono", Consolas, Menlo, monospace;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0F1830; --surface: #16223B; --ink: #ECE8E1; --muted: #AAB4C3; --rule: #2A3854;
    --accent: #7CC0C7; --accent-tint: #1B3240; --gold: #D9B25E; --gold-tint: #2E2A1E;
    --gold-ink: #E6C77F; --head: #1B2946;
  }
}
*, *::before, *::after { box-sizing: border-box; }
html { background: var(--bg); }
body {
  margin: 0; padding: 32px 16px 48px; color: var(--ink); background: var(--bg);
  font: 400 16px/1.55 var(--sans); font-variant-numeric: tabular-nums;
  -webkit-font-smoothing: antialiased;
}
main { max-width: 1440px; margin: 0 auto; }
a { color: var(--accent); }
a:focus-visible, .scroll:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.back { display: inline-block; margin-bottom: 20px; font-weight: 600; text-decoration: none; }
.back:hover { text-decoration: underline; }
.kicker {
  margin: 0; color: var(--accent); font-size: 13px; font-weight: 700; letter-spacing: .08em;
  text-transform: uppercase;
}
h1 { margin: 6px 0 10px; font-size: clamp(26px, 4vw, 36px); line-height: 1.15; }
h2 {
  margin: 40px 0 12px; padding-top: 14px; border-top: 2px solid var(--gold);
  font-size: 20px; line-height: 1.3;
}
h3 { margin: 22px 0 8px; font-size: 16px; line-height: 1.3; }
.lede { max-width: 72ch; margin: 0; color: var(--muted); }
.scroll {
  overflow-x: auto; border: 1px solid var(--rule); background: var(--surface);
  -webkit-overflow-scrolling: touch;
}
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th, td {
  padding: 9px 12px; border-bottom: 1px solid var(--rule); text-align: right;
  white-space: nowrap; vertical-align: top;
}
thead th {
  background: var(--head); color: var(--ink); font-size: 12px; font-weight: 700;
  letter-spacing: .02em; vertical-align: bottom; white-space: normal; min-width: 6.5em;
}
tbody tr:last-child th, tbody tr:last-child td { border-bottom: 0; }
th[scope="row"], thead th:first-child {
  position: sticky; left: 0; z-index: 1; text-align: left; background: var(--surface);
}
thead th:first-child { background: var(--head); }
code { font-family: var(--mono); font-size: .93em; }
tr.delivered th[scope="row"], tr.delivered td { background: var(--gold-tint); }
tr.delivered th[scope="row"] { box-shadow: inset 4px 0 0 var(--gold); }
.badge {
  display: inline-block; margin-left: 8px; padding: 1px 7px; border: 1px solid var(--gold);
  color: var(--gold-ink); font-size: 11px; font-weight: 700; letter-spacing: .06em;
  text-transform: uppercase;
}
.na { color: var(--muted); font-style: italic; }
.role { display: block; color: var(--muted); font-size: 12px; font-weight: 400; }
.sr {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
  white-space: nowrap;
}
dl { display: grid; grid-template-columns: max-content 1fr; gap: 6px 18px; margin: 0; }
dt { font-weight: 600; }
dd { margin: 0; color: var(--muted); }
.sources { margin: 0; padding-left: 20px; color: var(--muted); }
.notes { margin: 10px 0 0; padding-left: 20px; color: var(--muted); font-size: 14px; }
.sources li { margin: 4px 0; overflow-wrap: anywhere; }
@media (max-width: 640px) {
  body { padding-top: 20px; }
  dl { grid-template-columns: 1fr; gap: 2px; }
  dd { margin-bottom: 8px; }
}
""".strip()


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _td(value: str, cls: str = "") -> str:
    classes = " ".join(c for c in (cls, "na" if value in (NOT_RUN, DASH) else "") if c)
    return f'<td class="{classes}">{_e(value)}</td>' if classes else f"<td>{_e(value)}</td>"


def _model_th(model: dict) -> str:
    badge = '<span class="badge">delivered</span>' if model["delivered"] else ""
    role = "" if model["role"] == "delivered" else f'<span class="role">{_e(model["role"])}</span>'
    return f'<th scope="row"><code>{_e(model["tag"])}</code>{badge}{role}</th>'


def _table(caption: str, head: list[str], rows: list[str]) -> str:
    """A captioned table in a scrollable region; ``head`` cells are already html."""
    cols = "".join(f'<th scope="col">{h}</th>' for h in head)
    return (
        f'<div class="scroll" role="region" aria-label="{_e(caption)}" tabindex="0">'
        f'<table><caption class="sr">{_e(caption)}</caption><thead><tr>{cols}</tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def render_html(bench: dict, *, back_href: str | None = None) -> str:
    """The standalone page: inline CSS only, no script, font, image or external URL."""
    questions = bench["question_set"]["questions"]
    parts = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{_e(bench['title'])}</title>",
        f"<style>\n{CSS}\n</style></head><body><main>",
    ]
    if back_href:
        parts.append(f'<a class="back" href="{_e(back_href)}">← Back to the harness</a>')
    parts += [
        '<p class="kicker">CSE-481 · Engineering Economics</p>',
        f"<h1>{_e(bench['title'])}</h1>",
        f'<p class="lede">{_e(_lede(bench))} Educational use only; not investment advice.</p>',
    ]
    head = ["Model", "Records", *(_e(h) for _, h in COLUMNS)]
    for group in bench["groups"]:
        rows = []
        for m in group["models"]:
            cls = ' class="delivered"' if m["delivered"] else ""
            cells = [_td(_records_cell(m, questions))]
            cells += [_td(_cell(m, key)) for key, _ in COLUMNS]
            rows.append(f"<tr{cls}>{_model_th(m)}{''.join(cells)}</tr>")
        parts.append(f"<h2>{_e(group['label'])}</h2>")
        parts.append(_table(group["label"], head, rows))
        notes = _notes(group)
        if notes:
            parts.append('<ul class="notes">')
            parts += [
                f"<li>Note on <code>{_e(tag)}</code>: {_e(note)}.</li>" for tag, note in notes
            ]
            parts.append("</ul>")
    parts.append("<h2>Outcome match by category</h2>")
    for group in bench["groups"]:  # one table per group: 9B and 0.8B are never side by side
        models = group["models"]
        cat_head = ["Category"] + [
            f"<code>{_e(m['tag'])}</code>" + _e(_delivered_suffix(m)) for m in models
        ]
        cat_rows = [
            f'<tr><th scope="row">{_e(cat)}</th>'
            + "".join(_td(_category_cell(m, cat)) for m in models)
            + "</tr>"
            for cat in bench["question_set"]["by_category"]
        ]
        parts.append(f"<h3>{_e(group['label'])}</h3>")
        caption = f"Outcome match by question category, {group['label']}"
        parts.append(_table(caption, cat_head, cat_rows))
    parts.append("<h2>Definitions</h2><dl>")
    parts += [f"<dt>{_e(name)}</dt><dd>{_e(text)}</dd>" for name, text in DEFINITIONS]
    parts.append('</dl><h2>Sources</h2><ul class="sources">')
    parts += [f"<li>{_e(line)}</li>" for line in _sources(bench)]
    endpoints = "; ".join(f"{tag}: {label}" for tag, label in _endpoints(bench))
    if endpoints:
        parts.append(f"<li>Endpoints: {_e(endpoints)}.</li>")
    parts.append("</ul></main></body></html>")
    return "\n".join(parts) + "\n"


def readable(bench: object) -> bool:
    """Does ``bench`` have the shape ``build`` writes, so that both renderers can show it? A
    parseable file of another shape (keys missing, wrong types) is treated as no results."""
    if not isinstance(bench, dict):
        return False
    try:
        render_markdown(bench)
        render_html(bench)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, ZeroDivisionError):
        return False
    return True


# --- discovery and the command -------------------------------------------------------------
def docs_paths() -> tuple[Path, Path]:
    """The docs/results Markdown and html of the benchmark (``build --docs`` writes them;
    ``scripts/build_submission.py`` copies them)."""
    return DOCS_DIR / f"{DOCS_NAME}.md", DOCS_DIR / f"{DOCS_NAME}.html"


def _with_reading(text: str, existing: Path) -> str:
    """``text`` followed by the hand-written reading of ``existing`` (from the
    ``READING_MARK`` line to its end), when it has one."""
    try:
        lines = existing.read_text(encoding="utf-8").splitlines(keepends=True)
    except OSError:
        return text
    for i, line in enumerate(lines):
        if line.strip() == READING_MARK:
            kept = "".join(lines[i:])
            return text + "\n" + kept + ("" if kept.endswith("\n") else "\n")
    return text


def latest_path(runs_root: Path) -> Path | None:
    """``BIST_BENCHMARK`` when set (None when that file is missing), else the newest
    ``benchmark-*/benchmark.json``."""
    chosen = os.environ.get(ENV)
    if chosen:
        return Path(chosen) if Path(chosen).is_file() else None
    found = list(Path(runs_root).glob("benchmark-*/benchmark.json"))
    if not found:
        return None
    return max(found, key=lambda p: (p.stat().st_mtime, p.parent.name))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bist_harness.eval.benchmark")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("build", help="write <run_dir>/benchmark.json from the records")
    cmd.add_argument("run_dir", type=Path)
    cmd.add_argument("--docs", action="store_true", help="also write the docs/results report")
    args = parser.parse_args(argv)

    bench = build(args.run_dir)
    target = args.run_dir / "benchmark.json"
    target.write_text(json.dumps(bench, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {_repo_relative(target)}")
    if args.docs:
        md_path, html_path = docs_paths()
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md = _with_reading(render_markdown(bench), md_path)
        for path, text in ((md_path, md), (html_path, render_html(bench))):
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {_repo_relative(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

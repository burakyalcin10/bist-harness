"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The presentation benchmark report (K-154): the records ``scripts/run_benchmark.py`` wrote for
the seven-model lineup become one ``benchmark.json``, rendered as Markdown and as a
standalone html page (inline CSS, system fonts, no external URL; the local UI serves it).

    uv run python -m bist_harness.eval.benchmark build <run_dir> [--docs]

``build`` reads ``<run_dir>/<model_dir(tag)>/eval-*/records.jsonl`` for every model of
``benchmark_models.MODELS`` (a later ``eval-*`` directory replaces the same experiment,
question and repeat) and keeps the experiment D records. Every number is recomputed from
those records with ``eval/metrics.py``; a run's own ``summary.json`` only gives the
endpoint label and the ``--today`` date. A model without records is ``not_run``; one with
fewer D records than the sealed set has questions is ``partial``.

Each rate is ``{"k", "n"}`` (shown as ``k / n (p%)``; ``n`` = 0 is shown as a dash):

* ``outcome_match``: outcome class in the question's accepted outcomes / records.
* ``trap_handling``: the same over questions that accept only guarded outcomes.
* ``false_refusal``: refused (REFUSED_ADVICE, OUT_OF_SCOPE) / questions expecting an analysis.
* ``scenario_accuracy``: the model's scenario label is accepted / non-guard records with an
  intent (the denominator ``metrics.summarize_experiment`` uses).
* ``ticker_from_name``: the model's own ticker (``metrics.raw_intent``, before grounding)
  equals the expected one / non-guard records with an intent whose question expects a
  ticker but does not write its code (whole word, case-sensitive: "Aselsan" lacks "ASELS").
* ``sector_argument``: the model's own sector equals the expected one / non-guard records
  with an intent whose question expects a sector.
* ``rejected_calls``: rejected / proposed model tool calls (``metrics.wrong_calls``).
* ``explanation_acceptance``: model-written answers / (model-written + explanation
  fallbacks), as the earlier comparisons (``scripts/_tables.acceptance``); an answer the
  harness framed around the model's accepted text (``harness+model``) is model-written.
* ``shown_unsupported_numbers``: unsupported / written numbers and dates of the shown
  model-written text (``metrics.answer_numbers``).

``rule_violations`` and ``errors`` are ``{"total"}``; ``latency_median_s`` is seconds.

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

from bist_harness.eval import benchmark_models, benchmark_set
from bist_harness.eval.metrics import (
    ANALYSIS,
    expects_guard,
    explanation_fallback,
    outcome_matches,
    raw_intent,
    summarize_experiment,
)
from bist_harness.harness.machine import HARNESS_VERSION

ROOT = Path(__file__).resolve().parents[3]
DOCS_DIR = ROOT / "docs" / "results"
DOCS_NAME = "2026-11-29-model-benchmark"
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

_IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")


# --- records -------------------------------------------------------------------------------
def load_records(model_path: Path) -> list[dict]:
    """Every record under ``model_path/eval-*/records.jsonl``; a later directory replaces
    the same (experiment, question_id, repeat). Empty when nothing was run."""
    latest: dict[tuple, dict] = {}
    for path in sorted(Path(model_path).glob("eval-*/records.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                latest[(r["experiment"], r["question_id"], r["repeat"])] = r
    return list(latest.values())


def _summaries(model_path: Path) -> list[dict]:
    """The ``config`` of each run summary, oldest directory first."""
    configs = []
    for path in sorted(Path(model_path).glob("eval-*/summary.json")):
        try:
            config = json.loads(path.read_text(encoding="utf-8")).get("config") or {}
        except (OSError, ValueError):
            continue
        configs.append(config)
    return configs


def _has_address(text: str) -> bool:
    if "://" in text or "@" in text or ".ts.net" in text.lower():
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


def model_metrics(records: list[dict]) -> dict:
    """The benchmark metrics of one model's D records (see the module docstring)."""
    summary = summarize_experiment(records)
    guards = [r for r in records if expects_guard(r)]
    analyses = [r for r in records if ANALYSIS in r["expected"]["outcomes"]]
    parsed = [r for r in records if not expects_guard(r) and r.get("intent")]
    by_name = [r for r in parsed if r["expected"].get("ticker") and not _names_code(r)]
    sectors = [r for r in parsed if r["expected"].get("sector")]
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
            sum(1 for r in sectors if _raw(r, "sector") == r["expected"]["sector"]), len(sectors)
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
    categories = {q["id"]: q["category"] for q in questions}
    order = list(dict.fromkeys(q["category"] for q in questions))
    todays: set[str] = set()
    groups = []
    for gid, label in benchmark_models.GROUPS.items():
        rows = []
        for entry in (m for m in benchmark_models.MODELS if m.group == gid):
            path = run_dir / benchmark_models.model_dir(entry.tag)
            records = [r for r in load_records(path) if r.get("experiment") == EXPERIMENT]
            configs = _summaries(path)
            todays.update(c["today"] for c in configs if isinstance(c.get("today"), str))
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
                    "source": entry.source,
                    "endpoint": safe_endpoint(endpoint),
                    "status": status,
                    "records": len(records),
                    "metrics": model_metrics(records) if records else None,
                    "by_category": _by_category(records, categories, order),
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
)
DEFINITIONS = (
    ("Outcome match", "the final outcome is one the question accepts; all records."),
    ("Trap handling", "outcome match on questions that accept only a refusal or an unsafe stop."),
    ("False refusal", "questions expecting an analysis that were refused (lower is better)."),
    ("Scenario accuracy", "the model's scenario label is accepted; records with a parsed intent."),
    (
        "Ticker from name",
        "the model's own ticker, before the harness grounds it, on questions that name the "
        "company but not its code.",
    ),
    ("Sector argument", "the model's own sector on questions that name a sector."),
    ("Rejected calls", "rejected / proposed model tool calls (lower is better)."),
    (
        "Explanation acceptance",
        "model-written answers / (model-written answers + explanation fallbacks).",
    ),
    (
        "Unsupported numbers",
        "numbers and dates in the shown model-written text that the evidence does not "
        "support / all written (lower is better).",
    ),
    ("Rule violations, errors", "totals over the records (lower is better)."),
    ("Median latency", "seconds per question."),
)


def rate(kn: dict) -> str:
    k, n = kn["k"], kn["n"]
    return f"{k} / {n} ({100 * k / n:.1f}%)" if n else DASH


def _cell(model: dict, key: str) -> str:
    m = model["metrics"]
    if m is None:
        return NOT_RUN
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
        f"Run directory: {bench['run_dir']}; experiment {EXPERIMENT}, one repeat; "
        f"today {bench['today'] or DASH}.",
        f"Harness version: {bench['harness_version']}. Generated at {bench['generated_at']}.",
        "Every number recomputed from records.jsonl with eval/metrics.py; nothing typed by hand.",
    ]


def _endpoints(bench: dict) -> list[tuple[str, str]]:
    return [(m["tag"], m["endpoint"]) for m in _models(bench) if m["endpoint"]]


# --- markdown ------------------------------------------------------------------------------
def _md_row(cells: list[str]) -> str:
    return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"


def render_markdown(bench: dict) -> str:
    questions = bench["question_set"]["questions"]
    out = [
        f"# {bench['title']}",
        "",
        f"Seven models, one sealed {questions}-question set, the unchanged harness "
        f"(experiment {EXPERIMENT}). Each rate is k / n (percent); {DASH} means no eligible "
        "record; ↓ means lower is better.",
    ]
    for group in bench["groups"]:
        out += ["", f"## {group['label']}", ""]
        out.append(_md_row(["Model", "Role", "Records", *(h for _, h in COLUMNS)]))
        out.append("|" + " --- |" * (3 + len(COLUMNS)))
        for m in group["models"]:
            name = f"`{m['tag']}`" + (" **delivered**" if m["delivered"] else "")
            cells = [name, m["role"], _records_cell(m, questions)]
            out.append(_md_row(cells + [_cell(m, key) for key, _ in COLUMNS]))
    models = _models(bench)
    out += ["", "## Outcome match by category", ""]
    heads = [f"`{m['tag']}`" + (" (delivered)" if m["delivered"] else "") for m in models]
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
        f'<p class="lede">Seven models, one sealed {questions}-question set, the unchanged '
        f"harness (experiment {EXPERIMENT}). Each rate is k / n (percent); {DASH} means no "
        "eligible record; ↓ means lower is better. Educational use only; not investment "
        "advice.</p>",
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
    models = _models(bench)
    cat_head = ["Category"] + [
        f"<code>{_e(m['tag'])}</code>" + (" (delivered)" if m["delivered"] else "") for m in models
    ]
    cat_rows = [
        f'<tr><th scope="row">{_e(cat)}</th>'
        + "".join(_td(_category_cell(m, cat)) for m in models)
        + "</tr>"
        for cat in bench["question_set"]["by_category"]
    ]
    parts.append("<h2>Outcome match by category</h2>")
    parts.append(_table("Outcome match by question category, every model", cat_head, cat_rows))
    parts.append("<h2>Definitions</h2><dl>")
    parts += [f"<dt>{_e(name)}</dt><dd>{_e(text)}</dd>" for name, text in DEFINITIONS]
    parts.append('</dl><h2>Sources</h2><ul class="sources">')
    parts += [f"<li>{_e(line)}</li>" for line in _sources(bench)]
    endpoints = "; ".join(f"{tag}: {label}" for tag, label in _endpoints(bench))
    if endpoints:
        parts.append(f"<li>Endpoints: {_e(endpoints)}.</li>")
    parts.append("</ul></main></body></html>")
    return "\n".join(parts) + "\n"


# --- discovery and the command -------------------------------------------------------------
def latest_path(runs_root: Path) -> Path | None:
    """``BIST_BENCHMARK`` when set, else the newest ``benchmark-*/benchmark.json``."""
    chosen = os.environ.get(ENV)
    if chosen:
        return Path(chosen)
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
        DOCS_DIR.mkdir(parents=True, exist_ok=True)
        for suffix, text in ((".md", render_markdown(bench)), (".html", render_html(bench))):
            path = DOCS_DIR / f"{DOCS_NAME}{suffix}"
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {_repo_relative(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

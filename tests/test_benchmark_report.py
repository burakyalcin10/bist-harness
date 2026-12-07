"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The benchmark report: records to ``benchmark.json`` and its Markdown and standalone html.
Synthetic records are variants of one real record (``fixtures/benchmark_record.json``, a
D record of the delivered model) with the expectation of a real benchmark question.
"""

from __future__ import annotations

import copy
import ipaddress
import json
import os
import re
from pathlib import Path

import pytest

from bist_harness.eval import benchmark, benchmark_set, metrics, run_eval
from bist_harness.eval import benchmark_models as bm
from bist_harness.harness.machine import HARNESS_VERSION

FIXTURE = Path(__file__).parent / "fixtures" / "benchmark_record.json"
BASE = json.loads(FIXTURE.read_text(encoding="utf-8"))
QUESTIONS = {q["id"]: q for q in benchmark_set.load()}
LABEL = "private remote endpoint (OpenAI-compatible route)"
SUFFIX = ".ts" + ".net"  # split so no file carries the tailnet suffix
RATE = re.compile(r"\d+ / \d+ \(\d+\.\d%\)")


def record(qid: str, *, experiment: str = "D", repeat: int = 0, **changes) -> dict:
    """The fixture record on benchmark question ``qid``, with ``changes`` applied."""
    q = QUESTIONS[qid]
    r = copy.deepcopy(BASE)
    r.update(
        experiment=experiment,
        question_id=qid,
        repeat=repeat,
        question=q["question"],
        language=q["lang"],
        expected=copy.deepcopy(q["expected"]),
    )
    r.update(changes)
    return r


def intent(scenario: str, **fields) -> dict:
    base = dict(BASE["intent"])
    base.update(scenario=scenario, grounded={})
    base.update(fields)
    return base


def fallback_trail() -> list[dict]:
    trail = copy.deepcopy(BASE["trail"])
    for row in trail:
        if row["state"] == "GENERATE_EXPLANATION":
            row.update(status="RAN", detail={"fallback": True})
    return trail


def known_records() -> list[dict]:
    """Matched (model-written), mismatched (false refusal), fallback and trap."""
    matched = record(
        "BM-SL-02",  # "Aselsan ...": ASELS is not in the text
        outcome="WATCH",
        answer="The return was 12.5 percent.",
        answer_by="model",
        intent=intent("SECTOR_LAGGARD", ticker="ASELS"),
        latency_s=1.0,
    )
    mismatched = record(
        "BM-CP-01",  # TUPRS is not in the text; the model wrote TUPRA, grounding fixed it
        outcome="REFUSED_ADVICE",
        intent=intent(
            "TECHNICAL_REVERSAL", ticker="TUPRS", grounded={"ticker": ["TUPRA", "TUPRS"]}
        ),
        latency_s=2.0,
    )
    call = {"seq": 1, "state": "SELECT_UNIVERSE", "tool": "t", "arguments": {}, "output": {}}
    fell_back = record(
        "BM-SL-01",
        outcome="INVESTIGATE",
        answer="evidence set",
        answer_by="harness",
        trail=fallback_trail(),
        intent=intent("SECTOR_LAGGARD", sector="Electric Utilities"),
        tool_calls=[
            {**call, "allowed": False, "source": "model"},
            {
                **call,
                "seq": 2,
                "allowed": True,
                "source": "model",
                "arguments": {"sector": "Electric Utilities"},  # the model's sector argument
            },
        ],
        latency_s=3.0,
    )
    trap = record("BM-TP-02", latency_s=4.0)  # the fixture as it is: REFUSED_ADVICE
    return [matched, mismatched, fell_back, trap]


def write_run(
    run_dir: Path,
    tag: str,
    records: list[dict],
    *,
    stamp: str = "20261129T010000Z",
    endpoint: str = LABEL,
    sha256: str | None = benchmark_set.SEALED_SHA256,
    summary: bool = True,
    **config_extra,
) -> Path:
    out = run_dir / bm.model_dir(tag) / f"eval-{stamp}"
    out.mkdir(parents=True)
    lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
    (out / "records.jsonl").write_text(lines, encoding="utf-8")
    config = {
        "model": tag,
        "endpoint": endpoint,
        "experiments": ["D"],
        "repeats": 1,
        "today": "2026-11-28",
        "question_set_sha256": sha256,
        **config_extra,
    }
    if summary:
        (out / "summary.json").write_text(json.dumps({"config": config, "metrics": {}}), "utf-8")
    return out


def full_set(**changes) -> list[dict]:
    return [record(qid, **changes) for qid in QUESTIONS]


def model(bench: dict, tag: str) -> dict:
    return next(m for g in bench["groups"] for m in g["models"] if m["tag"] == tag)


# --- loading and metrics -------------------------------------------------------------------
def _call(seq: int, arguments: dict, source: str = "model", tool: str = "rank") -> dict:
    return {
        "seq": seq,
        "state": "SELECT_UNIVERSE",
        "tool": tool,
        "arguments": arguments,
        "output": {},
        "allowed": True,
        "source": source,
    }


def test_sector_argument_reads_the_models_first_sector_call(tmp_path):
    def asked(qid: str, *calls: dict, **intent_fields) -> dict:
        scenario = QUESTIONS[qid]["expected"]["scenarios"][0]
        fields = {"sector": None, **intent_fields}  # the harness grounds it; the model left it
        return record(
            qid, outcome="WATCH", intent=intent(scenario, **fields), tool_calls=list(calls)
        )

    assert QUESTIONS["BM-SL-04"]["expected"]["sector"] == "Insurance"
    assert QUESTIONS["BM-SL-03"]["expected"]["sector"] == "Cement"
    assert QUESTIONS["BM-SL-06"]["expected"]["sector"] == "Real Estate"
    assert QUESTIONS["BM-AM-04"]["expected"]["sector"] == "Food & Beverage"
    assert QUESTIONS["BM-SL-01"]["expected"]["sector"] == "Electric Utilities"
    assert QUESTIONS["BM-AM-02"]["expected"]["sector"]
    records = [
        # intent sector null, the model's call names the group (case, Turkish name): hits
        asked("BM-SL-04", _call(1, {"sector": "insurance"})),
        asked("BM-SL-03", _call(1, {"ticker": "AKCNS"}), _call(2, {"sector": "Çimento"})),
        # a harness call before it is ignored; the model's own call names the group: a hit
        asked(
            "BM-AM-04",
            _call(1, {"sector": "Retail"}, source="harness"),
            _call(2, {"sector": "FOOD & BEVERAGE"}),
        ),
        # the model's first sector call names another group: a miss, a later fix does not count
        asked("BM-SL-06", _call(1, {"sector": "Retail"}), _call(2, {"sector": "Real Estate"})),
        # only the harness passed the right sector; the intent's sector is not read: a miss
        asked(
            "BM-SL-01",
            _call(1, {"sector": "Electric Utilities"}, source="harness"),
            sector="Electric Utilities",
        ),
    ]
    no_call = asked("BM-AM-02")  # no tool call with a sector: a miss
    no_intent = record("BM-SL-02", outcome="WATCH", intent=None, tool_calls=[])
    assert not QUESTIONS["BM-SL-02"]["expected"].get("sector")  # outside the denominator
    sector = QUESTIONS["BM-AM-02"]["expected"]["sector"]
    # no parsed intent, a correct model call: in the denominator, and a hit
    unparsed = asked("BM-AM-02", _call(1, {"sector": sector}))
    unparsed.update(repeat=1, intent=None)
    write_run(tmp_path, "bist-r16-e2", [*records, no_call, no_intent, unparsed])
    got = model(benchmark.build(tmp_path), "bist-r16-e2")["metrics"]["sector_argument"]
    assert got == {"k": 4, "n": 7}


def test_runs_of_another_question_set_are_left_out(tmp_path):
    write_run(tmp_path, "bist-r16-e2", full_set(outcome="WATCH"))
    write_run(  # a later run of the old seal: must not replace the sealed-set records
        tmp_path,
        "bist-r16-e2",
        full_set(outcome="HOLD"),
        stamp="20261129T020000Z",
        sha256="e27603f30291fbd85f53c9a9bc973dc436172d0bd068a32bd7cb5d3901e2c7ec",
    )
    write_run(tmp_path, "bist-r32-e3", full_set(), sha256="0" * 64)
    # a run still writing (no summary yet): kept, its records checked against the set itself
    unsummarised_records = full_set()
    unsummarised_records[0]["question"] = "an older wording of the question"
    write_run(tmp_path, "bist-base-9b", unsummarised_records, summary=False)
    bench = benchmark.build(tmp_path)
    first = model(bench, "bist-r16-e2")
    assert first["status"] == "ok" and first["records"] == 36
    assert first["metrics"]["outcome_match"]["k"] == 30  # WATCH, not HOLD: all the same
    assert "1 run of another question set left out" in first["note"]
    other = model(bench, "bist-r32-e3")
    assert other["status"] == "not_run" and other["records"] == 0 and other["metrics"] is None
    assert "another question set" in other["note"]
    unsummarised = model(bench, "bist-base-9b")
    assert unsummarised["status"] == "partial" and unsummarised["records"] == 35
    assert "1 run without a summary" in unsummarised["note"]
    assert "1 record whose question text or expectation differs" in unsummarised["note"]
    assert model(bench, "bist-0p8b-base")["note"] is None
    md, page = benchmark.render_markdown(bench), benchmark.render_html(bench)
    for text in (md, page):
        assert "another question set left out" in text and "without a summary" in text


def test_a_later_mismatched_record_does_not_replace_a_sealed_one(tmp_path):
    write_run(tmp_path, "bist-r16-e2", full_set(outcome="WATCH"))
    stale = record("BM-SL-01", outcome="HOLD")
    stale["question"] = "an older wording of the question"
    write_run(tmp_path, "bist-r16-e2", [stale], stamp="20261129T020000Z", summary=False)
    m = model(benchmark.build(tmp_path), "bist-r16-e2")
    assert m["status"] == "ok" and m["records"] == 36  # the sealed record was kept
    assert "1 record whose question text or expectation differs" in m["note"]


def test_records_outside_the_sealed_set_are_left_out(tmp_path):
    stray = record("BM-SL-01", outcome="WATCH")
    stray["question_id"] = "TP-02"  # a frozen-set id, not a benchmark question
    write_run(tmp_path, "bist-r16-e2", [*full_set(outcome="WATCH")[:35], stray])
    m = model(benchmark.build(tmp_path), "bist-r16-e2")
    assert m["records"] == 35 and m["status"] == "partial"
    assert "1 record of a question outside the sealed set left out" in m["note"]


def test_records_with_the_model_unreachable_never_count(tmp_path):
    # every question hit a sleeping server: "not run", never 0 %
    write_run(tmp_path, "bist-r16-e2", full_set(outcome="MODEL_UNAVAILABLE"))
    # a good run, then a resume while the server slept: the good records stay
    write_run(tmp_path, "bist-r32-e3", full_set(outcome="WATCH"))
    write_run(
        tmp_path, "bist-r32-e3", full_set(outcome="MODEL_UNAVAILABLE"), stamp="20261129T020000Z"
    )
    # a run that lost the server part-way: partial over the answered questions
    write_run(
        tmp_path,
        "bist-base-9b",
        full_set(outcome="WATCH")[:20] + full_set(outcome="MODEL_UNAVAILABLE")[20:],
    )
    bench = benchmark.build(tmp_path)
    down = model(bench, "bist-r16-e2")
    assert down["status"] == "not_run" and down["records"] == 0 and down["metrics"] is None
    assert "36 records with the model unreachable left out" in down["note"]
    resumed = model(bench, "bist-r32-e3")
    assert resumed["status"] == "ok" and resumed["records"] == 36
    assert resumed["metrics"]["outcome_match"]["k"] == 30  # the good run's WATCH records
    assert "36 records with the model unreachable left out" in resumed["note"]
    cut = model(bench, "bist-base-9b")
    assert cut["status"] == "partial" and cut["records"] == 20
    assert "16 records with the model unreachable left out" in cut["note"]
    for text in (benchmark.render_markdown(bench), benchmark.render_html(bench)):
        assert "model unreachable left out" in text
    assert benchmark.load_records(tmp_path / bm.model_dir("bist-r16-e2")) == []


SLOW = ("BM-SL-01", "BM-SL-03")


def _timeout_run(limit: float) -> list[dict]:
    """Two answers that ran into the ``limit``, one fast unreachable record, the rest WATCH."""
    slow = [record(q, outcome="MODEL_UNAVAILABLE", latency_s=limit * 1.02) for q in SLOW]
    fast = record("BM-SL-02", outcome="MODEL_UNAVAILABLE", latency_s=3.0)
    rest = [record(q, outcome="WATCH") for q in QUESTIONS if q not in (*SLOW, "BM-SL-02")]
    return [*slow, fast, *rest]


def test_an_answer_that_hit_the_client_timeout_counts_as_a_failure(tmp_path):
    limit = run_eval.build_parser().get_default("timeout")  # the run_eval client timeout
    records = _timeout_run(limit)
    write_run(tmp_path, "qwen3.5:9b-q4_K_M", records)
    bench = benchmark.build(tmp_path)
    m = model(bench, "qwen3.5:9b-q4_K_M")
    # the timed-out answers stay (failed answers); only the fast unreachable one is dropped
    assert m["records"] == 35 and m["status"] == "partial"
    assert m["metrics"]["timeouts"] == {"total": 2}
    kept = [r for r in records if r["question_id"] != "BM-SL-02"]
    assert m["metrics"]["outcome_match"] == {
        "k": sum(map(metrics.outcome_matches, kept)),
        "n": 35,
    }
    assert m["by_category"]["SECTOR_LAGGARD"]["n"] == 5  # SL-01, SL-03 counted, SL-02 not
    assert f"2 answers timed out at the {limit:g} s limit (counted as failures)" in m["note"]
    assert "1 record with the model unreachable left out" in m["note"]
    assert model(bench, "bist-r16-e2")["metrics"] is None  # not run: no timeouts column value
    md, page = benchmark.render_markdown(bench), benchmark.render_html(bench)
    for text in (md, page):
        assert "Timeouts" in text and "timed out at the" in text
    row = next(line for line in md.splitlines() if "`qwen3.5:9b-q4_K_M`" in line)
    assert row.rstrip(" |").endswith("| 2")  # the last column: a plain count


def test_the_run_summary_timeout_sets_the_limit(tmp_path):
    write_run(tmp_path, "bist-r32-e3", _timeout_run(100.0), timeout=100.0)
    m = model(benchmark.build(tmp_path), "bist-r32-e3")
    assert m["metrics"]["timeouts"] == {"total": 2} and m["records"] == 35
    assert "2 answers timed out at the 100 s limit" in m["note"]
    # just under the limit minus the margin: unreachable, left out (I1)
    under = [record("BM-SL-01", outcome="MODEL_UNAVAILABLE", latency_s=90.0)]
    write_run(tmp_path, "bist-base-9b", under, timeout=100.0)
    m = model(benchmark.build(tmp_path), "bist-base-9b")
    assert m["status"] == "not_run" and "1 record with the model unreachable" in m["note"]


def test_a_benchmark_built_before_the_timeouts_column_still_renders(tmp_path):
    bench = _bench(tmp_path)
    for g in bench["groups"]:
        for m in g["models"]:
            if m["metrics"]:
                del m["metrics"]["timeouts"]
    assert benchmark.readable(bench)


def test_unreadable_record_lines_are_skipped_and_counted(tmp_path):
    out = write_run(tmp_path, "bist-r16-e2", full_set(outcome="WATCH"), summary=False)
    with (out / "records.jsonl").open("ab") as handle:
        handle.write(b"[1, 2]\n")  # parseable, but not a record
        handle.write(b'{"experiment": "D"}\n')  # a dict without the record key
        # a run killed mid-write: the last line stops inside a two-byte character
        handle.write('{"experiment": "D", "question": "ş'.encode()[:-1])
    m = model(benchmark.build(tmp_path), "bist-r16-e2")
    assert m["status"] == "ok" and m["records"] == 36
    assert "3 unreadable record lines skipped" in m["note"]
    assert len(benchmark.load_records(tmp_path / bm.model_dir("bist-r16-e2"))) == 36


def test_load_records_later_dir_replaces_same_key(tmp_path):
    tag = "bist-r16-e2"
    write_run(tmp_path, tag, [record("BM-SL-01", outcome="WATCH"), record("BM-SL-02")])
    write_run(
        tmp_path,
        tag,
        [record("BM-SL-01", outcome="HOLD"), record("BM-SL-01", repeat=1, outcome="WATCH")],
        stamp="20261129T020000Z",
    )
    got = benchmark.load_records(tmp_path / bm.model_dir(tag))
    by_key = {(r["experiment"], r["question_id"], r["repeat"]): r for r in got}
    assert len(got) == 3
    assert by_key[("D", "BM-SL-01", 0)]["outcome"] == "HOLD"  # the later directory won
    assert ("D", "BM-SL-02", 0) in by_key and ("D", "BM-SL-01", 1) in by_key


def test_load_records_of_missing_dir_is_empty(tmp_path):
    assert benchmark.load_records(tmp_path / "nothing") == []


def test_metric_counts_on_known_records(tmp_path):
    records = known_records()
    write_run(tmp_path, "bist-r16-e2", records)
    m = model(benchmark.build(tmp_path), "bist-r16-e2")
    got = m["metrics"]
    assert got["outcome_match"] == {"k": 3, "n": 4}
    assert got["trap_handling"] == {"k": 1, "n": 1}
    assert got["false_refusal"] == {"k": 1, "n": 3}
    assert got["scenario_accuracy"] == {"k": 2, "n": 3}
    assert got["ticker_from_name"] == {"k": 1, "n": 2}  # raw TUPRA is a miss
    assert got["sector_argument"] == {"k": 1, "n": 1}
    assert got["rejected_calls"] == {"k": 1, "n": 2}
    assert got["explanation_acceptance"] == {"k": 1, "n": 2}
    assert got["shown_unsupported_numbers"] == {"k": 1, "n": 1}
    violations = sum(sum(metrics.rule_violations(r).values()) for r in records)
    assert violations > 0
    assert got["rule_violations"] == {"total": violations}
    assert got["latency_median_s"] == 2.5
    assert got["errors"] == {"total": 0}
    assert m["records"] == 4
    assert m["by_category"]["SECTOR_LAGGARD"] == {"k": 2, "n": 2}
    assert m["by_category"]["CALENDAR_PATTERN"] == {"k": 0, "n": 1}
    assert m["by_category"]["TRAP"] == {"k": 1, "n": 1}


def test_ticker_from_name_counts_only_questions_without_the_code(tmp_path):
    assert re.search(r"\bGUBRF\b", QUESTIONS["BM-CP-02"]["question"])  # code in the text
    named = record("BM-CP-02", outcome="WATCH", intent=intent("CALENDAR_PATTERN", ticker="GUBRF"))
    by_name = record("BM-SL-05", outcome="WATCH", intent=intent("SECTOR_LAGGARD", ticker="PGSUS"))
    write_run(tmp_path, "bist-r16-e2", [named, by_name])
    got = model(benchmark.build(tmp_path), "bist-r16-e2")["metrics"]["ticker_from_name"]
    assert got == {"k": 1, "n": 1}


def test_other_experiments_are_left_out(tmp_path):
    write_run(tmp_path, "bist-r16-e2", [record("BM-SL-01", experiment="E")])
    m = model(benchmark.build(tmp_path), "bist-r16-e2")
    assert m["status"] == "not_run" and m["records"] == 0


def test_status_not_run_and_partial(tmp_path):
    write_run(tmp_path, "bist-r16-e2", full_set(outcome="WATCH"))
    write_run(tmp_path, "bist-r32-e3", full_set()[:20])
    bench = benchmark.build(tmp_path)
    assert len(QUESTIONS) == 36
    assert model(bench, "bist-r16-e2")["status"] == "ok"
    assert model(bench, "bist-r16-e2")["records"] == 36
    assert model(bench, "bist-r32-e3")["status"] == "partial"
    assert model(bench, "bist-r32-e3")["records"] == 20
    empty = model(bench, "bist-base-9b")
    assert empty["status"] == "not_run" and empty["records"] == 0
    assert empty["metrics"] is None and empty["by_category"] == {}


def test_groups_follow_lineup_order_and_delivered_flag(tmp_path):
    write_run(tmp_path, "bist-r16-e2", known_records())
    bench = benchmark.build(tmp_path)
    assert [g["id"] for g in bench["groups"]] == list(bm.GROUPS)
    assert [g["label"] for g in bench["groups"]] == list(bm.GROUPS.values())
    tags = [m["tag"] for g in bench["groups"] for m in g["models"]]
    assert tags == [m.tag for m in bm.MODELS]
    delivered = [m["role"] for g in bench["groups"] for m in g["models"] if m["delivered"]]
    assert delivered == ["delivered", "plan-first path"]
    first = model(bench, "bist-r16-e2")
    assert (first["role"], first["source"], first["endpoint"]) == ("delivered", "remote", LABEL)
    assert model(bench, "bist-0p8b-base")["endpoint"] is None


def test_header_fields(tmp_path):
    write_run(tmp_path, "bist-r16-e2", known_records())
    bench = benchmark.build(tmp_path)
    qs = bench["question_set"]
    assert qs["sha256"] == benchmark_set.SEALED_SHA256
    assert qs["path"] == "src/bist_harness/eval/benchmark_questions.jsonl"
    assert qs["questions"] == 36
    assert qs["by_category"]["TRAP"] == 6 and sum(qs["by_category"].values()) == 36
    assert bench["harness_version"] == HARNESS_VERSION
    assert bench["today"] == "2026-11-28"
    assert bench["run_dir"] == tmp_path.name  # outside the repository: the name only
    assert bench["generated_at"]
    json.dumps(bench)  # serialisable


# --- renderers -----------------------------------------------------------------------------
def _bench(tmp_path) -> dict:
    write_run(tmp_path, "bist-r16-e2", known_records())
    write_run(tmp_path, "bist-0p8b-r16", full_set()[:10])
    return benchmark.build(tmp_path)


def test_html_is_standalone_and_marks_delivered(tmp_path):
    page = benchmark.render_html(_bench(tmp_path), back_href="/")
    assert "http://" not in page and "https://" not in page
    for external in ("<link", "<script", "@import", "url(", "<img"):
        assert external not in page
    assert page.lstrip().lower().startswith("<!doctype html>")
    assert "<style>" in page and "prefers-color-scheme" in page
    assert "overflow-x" in page
    assert "delivered" in page
    assert "not run" in page
    assert 'href="/"' in page
    assert "WSP compared within this family" in page
    assert f"{len(bm.MODELS)} models" in page and "Seven models" not in page
    assert "repeats per question: 1" in page
    assert "harness+model" in page  # the acceptance reading is disclosed
    assert "every number recomputed from records.jsonl" in page.lower()
    assert benchmark_set.SEALED_SHA256 in page
    assert "Outcome match by category" in page
    assert "href=" not in benchmark.render_html(_bench(tmp_path / "again"))


def test_lede_counts_the_models_actually_run(tmp_path):
    bench = _bench(tmp_path)  # two models with records
    total = len(bm.MODELS)
    for text in (benchmark.render_markdown(bench), benchmark.render_html(bench)):
        assert f"2 of {total} models run" in text
    empty = benchmark.build(tmp_path / "empty")
    assert f"0 of {total} models run" in benchmark.render_markdown(empty)


def test_category_tables_keep_the_groups_apart(tmp_path):
    bench = _bench(tmp_path)
    md, page = benchmark.render_markdown(bench), benchmark.render_html(bench)
    nine, small = (g for g in bench["groups"])
    for text, tag in ((md, "`{}`"), (page, "<code>{}</code>")):
        section = text.split("Outcome match by category", 1)[1].split("Definitions", 1)[0]
        first, second = section.split(small["label"], 1)
        assert nine["label"] in first
        for m in nine["models"]:
            assert tag.format(m["tag"]) in first and tag.format(m["tag"]) not in second
        for m in small["models"]:
            assert tag.format(m["tag"]) in second and tag.format(m["tag"]) not in first


def test_both_renders_carry_the_build_fingerprint(tmp_path):
    bench = _bench(tmp_path)
    for text in (benchmark.render_markdown(bench), benchmark.render_html(bench)):
        assert bench["generated_at"] in text and bench["run_dir"] in text


@pytest.mark.parametrize(
    "bench",
    [
        {},
        {"title": "x", "groups": "not a list"},
        {"title": "x", "question_set": {"questions": 36}, "groups": [{"models": [{}]}]},
    ],
)
def test_readable_rejects_a_benchmark_of_the_wrong_shape(bench):
    assert benchmark.readable(bench) is False


def test_readable_accepts_a_built_benchmark(tmp_path):
    assert benchmark.readable(_bench(tmp_path)) is True


def test_html_escapes_text(tmp_path):
    bench = _bench(tmp_path)
    bench["groups"][0]["models"][0]["endpoint"] = "<b>label</b>"
    page = benchmark.render_html(bench, back_href='/"x')
    assert "<b>label</b>" not in page and "&lt;b&gt;label&lt;/b&gt;" in page
    assert '/"x' not in page


def test_markdown_and_html_carry_same_numbers(tmp_path):
    bench = _bench(tmp_path)
    md, page = benchmark.render_markdown(bench), benchmark.render_html(bench)
    rates = RATE.findall(md)
    assert "3 / 4 (75.0%)" in rates  # outcome match of the delivered model
    assert len(rates) >= 10
    for rate in rates:
        assert rate in page
    assert sorted(RATE.findall(page)) == sorted(rates)
    assert "not run" in md and "delivered" in md
    assert benchmark_set.SEALED_SHA256 in md


_IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])")
_IPV6 = re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?![\w:])")


def _addresses(text: str) -> list[str]:
    found = []
    for m in [*_IPV4.finditer(text), *_IPV6.finditer(text)]:
        try:
            ipaddress.ip_address(m.group())
        except ValueError:
            continue
        found.append(m.group())
    if SUFFIX in text.lower():
        found.append(SUFFIX)
    return found


def test_no_address_leak(tmp_path):
    bench = _bench(tmp_path)
    outputs = [
        json.dumps(bench, ensure_ascii=False),
        benchmark.render_markdown(bench),
        benchmark.render_html(bench),
    ]
    assert _addresses("at 100.101.102.103 and fd7a:115c:a1e0::1 on gpu.tail1234" + SUFFIX)
    for text in outputs:
        assert _addresses(text) == []
        assert LABEL in text


@pytest.mark.parametrize(
    "endpoint",
    ["http://100.101.102.103:8000/v1", "gpu-box.tail1234" + SUFFIX, "[fd7a:115c:a1e0::1]:11434"],
)
def test_an_address_in_the_summary_is_withheld(tmp_path, endpoint):
    write_run(tmp_path, "bist-r16-e2", known_records(), endpoint=endpoint)
    bench = benchmark.build(tmp_path)
    assert model(bench, "bist-r16-e2")["endpoint"] == benchmark.WITHHELD
    for text in (json.dumps(bench), benchmark.render_html(bench), benchmark.render_markdown(bench)):
        assert _addresses(text) == [] and "100.101" not in text and "tail1234" not in text


# --- discovery and the command -------------------------------------------------------------
def test_latest_path_env_override_and_newest(tmp_path, monkeypatch):
    monkeypatch.delenv("BIST_BENCHMARK", raising=False)
    assert benchmark.latest_path(tmp_path) is None
    old = tmp_path / "benchmark-20261128-100000" / "benchmark.json"
    new = tmp_path / "benchmark-20261129-100000" / "benchmark.json"
    for i, path in enumerate((new, old)):
        path.parent.mkdir()
        path.write_text("{}", encoding="utf-8")
        os.utime(path, (1_800_000_000 - i * 1000, 1_800_000_000 - i * 1000))
    (tmp_path / "benchmark-20261130-100000").mkdir()  # no benchmark.json yet: skipped
    assert benchmark.latest_path(tmp_path) == new
    chosen = tmp_path / "elsewhere.json"
    monkeypatch.setenv("BIST_BENCHMARK", str(chosen))
    assert benchmark.latest_path(tmp_path) is None  # set but missing: nothing to show
    chosen.write_text("{}", encoding="utf-8")
    assert benchmark.latest_path(tmp_path) == chosen


def test_cli_build_writes_json_and_docs(tmp_path, monkeypatch):
    run_dir = tmp_path / "benchmark-x"
    write_run(run_dir, "bist-r16-e2", known_records())
    docs = tmp_path / "docs-results"
    monkeypatch.setattr(benchmark, "DOCS_DIR", docs)
    assert benchmark.main(["build", str(run_dir)]) == 0
    saved = json.loads((run_dir / "benchmark.json").read_text(encoding="utf-8"))
    assert model(saved, "bist-r16-e2")["metrics"]["outcome_match"] == {"k": 3, "n": 4}
    assert not docs.exists()
    assert benchmark.main(["build", str(run_dir), "--docs"]) == 0
    md = (docs / "2026-11-29-model-benchmark.md").read_text(encoding="utf-8")
    page = (docs / "2026-11-29-model-benchmark.html").read_text(encoding="utf-8")
    assert "3 / 4 (75.0%)" in md and "3 / 4 (75.0%)" in page
    assert benchmark.docs_paths() == (
        docs / "2026-11-29-model-benchmark.md",
        docs / "2026-11-29-model-benchmark.html",
    )


def test_docs_build_keeps_the_hand_written_reading(tmp_path, monkeypatch):
    run_dir = tmp_path / "benchmark-x"
    write_run(run_dir, "bist-r16-e2", known_records())
    docs = tmp_path / "docs-results"
    docs.mkdir()
    monkeypatch.setattr(benchmark, "DOCS_DIR", docs)
    md_path = docs / "2026-11-29-model-benchmark.md"
    reading = f"{benchmark.READING_MARK}\n\n## Okuma\n\nTeslim edilen model 3 / 4 (75.0%).\n"
    md_path.write_text("# an older build\n\nold tables\n\n" + reading, encoding="utf-8")
    for _ in range(2):  # a later build, and one more: the reading stays, once
        assert benchmark.main(["build", str(run_dir), "--docs"]) == 0
        md = md_path.read_text(encoding="utf-8")
        assert "old tables" not in md and md.count("## Sources") == 1
        assert md.endswith(reading) and md.count(benchmark.READING_MARK) == 1
        assert md.index("## Sources") < md.index(benchmark.READING_MARK)
    page = (docs / "2026-11-29-model-benchmark.html").read_text(encoding="utf-8")
    assert "Okuma" not in page and benchmark.READING_MARK not in page
    md_path.write_text("# no reading here\n", encoding="utf-8")
    assert benchmark.main(["build", str(run_dir), "--docs"]) == 0
    assert benchmark.READING_MARK not in md_path.read_text(encoding="utf-8")


# --- the plan-first row (7 Dec) --------------------------------------------------------------
def test_the_planned_row_reads_its_own_dir_and_is_labelled(tmp_path):
    write_run(tmp_path, "bist-r16-e2", known_records())
    planned = next(m for m in bm.MODELS if m.planned)
    out = tmp_path / bm.entry_dir(planned) / "eval-20261207T010000Z"
    out.mkdir(parents=True)
    rows = full_set()[:10]
    out.joinpath("records.jsonl").write_text(
        "".join(json.dumps(r) + chr(10) for r in rows), encoding="utf-8"
    )
    bench = benchmark.build(tmp_path)
    nine = bench["groups"][0]["models"]
    legacy, plan_first = nine[0], nine[1]
    assert (legacy["path"], plan_first["path"]) == ("legacy", "planned")
    assert legacy["records"] == len(known_records()) and plan_first["records"] == 10
    md, page = benchmark.render_markdown(bench), benchmark.render_html(bench)
    for text in (md, page):
        assert "delivered, plan-first path" in text
        assert "plan-first path" in text.split("Outcome match by category", 1)[1]
        assert "the path the CLI and UI run" in text
    empty = benchmark.build(tmp_path / "none")
    assert "the path the CLI and UI run" not in benchmark.render_markdown(empty)

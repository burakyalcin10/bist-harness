"""The classroom demo (EC-049): rendering, review, decision log, replay, script and facts.

The model is the fine-tuning teacher (a fake client) on the synthetic snapshot; the real
data folder is read only by the ``real_data`` test.
"""

import json
import os
import re

import pytest

from bist_harness import demo
from bist_harness.config import REPO_ROOT
from bist_harness.eval import rehearsal
from bist_harness.finetune import questions as fq
from bist_harness.finetune.teacher import TeacherClient
from bist_harness.harness import machine, replay, review, session
from bist_harness.llm.client import LLMUnavailableError
from bist_harness.storage import db

from .test_finetune_build import TODAY_RANGE, synthetic
from .test_offline import no_network  # noqa: F401  (fixture)


@pytest.fixture
def snapshot_verifies(monkeypatch):
    """The synthetic run has no sealed snapshot folder to verify; the replay compares calls."""
    from bist_harness.data import snapshot

    monkeypatch.setattr(snapshot, "verify_snapshot", lambda snapshot_id, *a, **k: [])


ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
LIMIT = "2024-12-31"


def _question(family="price_summary"):
    return next(
        q
        for q in fq.generate(4, today_range=TODAY_RANGE)
        if q.family == family and q.gold.intent.get("ticker") == "AKBNK"
    )


def _run(tmp_path, family="price_summary"):
    """One analysis on the synthetic snapshot; returns (question, analysis, conn)."""
    q = _question(family)
    teacher = TeacherClient(q.gold, question_id=q.question_id)
    conn = db.connect(tmp_path / "store.sqlite")
    analysis = demo.run_question(
        q.text,
        client=teacher,
        conn=conn,
        call_tool=demo.run_eval._server_call_tool,
        today=q.today,
    )
    return q, analysis, conn


class Gone:
    model = "gone"

    def chat(self, *args, **kwargs):
        raise LLMUnavailableError("the model server could not be reached")


def _order(lines, *needles):
    """Index of the first line holding each needle, after the previous one."""
    at = -1
    for needle in needles:
        found = next((i for i, line in enumerate(lines) if i > at and needle in line), None)
        assert found is not None, f"{needle!r} not found after line {at}"
        at = found
    return at


def test_render_shows_states_tools_gate_evidence_labels_in_order(tmp_path):
    with synthetic(tmp_path):
        _, analysis, conn = _run(tmp_path)
        lines = demo.render(analysis)
        conn.close()
    _order(
        lines,
        "LOAD_MARKET_DATA",
        "[ok] get_stock_history",
        "RISK_GATE",
        "E1 [",
        "eligible",
        str(analysis.outcome),
    )
    markers = [line for line in lines if line.lstrip().startswith(("[ok]", "[refused]"))]
    assert markers and all(m.isascii() for m in markers)


def test_refused_call_is_marked_refused(tmp_path):
    with synthetic(tmp_path):
        _, analysis, conn = _run(tmp_path)
        conn.close()
    session.record_call(
        analysis,
        state="LOAD_MARKET_DATA",
        tool="get_news_events",
        arguments={},
        output={"error": {"code": "TOOL_NOT_ALLOWED", "message": "not offered in this state"}},
        allowed=False,
    )
    lines = demo.render(analysis)
    assert any("[refused] get_news_events" in line and "TOOL_NOT_ALLOWED" in line for line in lines)


def test_render_record_marks_a_recorded_run_and_uses_the_same_layout():
    records = [json.loads(x) for x in demo.BACKUP.read_text(encoding="utf-8").splitlines()]
    lines = demo.render_record(records[0])
    assert lines[0] == "(recorded run, not live)"
    _order(lines, "LOAD_MARKET_DATA", "[ok] get_stock_history", "RISK_GATE", "E1 [", "eligible")
    refused = next(r for r in records if r["outcome"] == "REFUSED_ADVICE")
    assert any("REFUSED_ADVICE" in line for line in demo.render_record(refused))


def test_demo_end_to_end_saves_reviews_and_replays_match(tmp_path, snapshot_verifies):
    with synthetic(tmp_path):
        q = _question()
        teacher = TeacherClient(q.gold, question_id=q.question_id)
        out: list[str] = []
        answers = iter([q.text, "ACCEPT", "ok", "q"])
        code = demo.main(
            ["--today", q.today], client=teacher, read=answers.__next__, write=out.append
        )
        assert code == 0
        conn = db.connect(session._store_path())
        rows = conn.execute("SELECT analysis_id FROM analyses").fetchall()
        assert len(rows) == 1
        analysis = session.load(rows[0][0], conn)
        assert review.decision_log(analysis, conn)["human_review_result"] == "ACCEPT"
        conn.close()
    assert not any(line.startswith("error") for line in out)
    _order(out, "human_review_result: ACCEPT", "MATCH")


def test_demo_runs_offline(no_network, tmp_path, snapshot_verifies):  # noqa: F811
    with synthetic(tmp_path):
        q = _question()
        teacher = TeacherClient(q.gold, question_id=q.question_id)
        answers = iter([q.text, "", "q"])
        demo.main(["--today", q.today], client=teacher, read=answers.__next__, write=lambda s: None)
    assert no_network == []


def test_demo_survives_model_unavailable(tmp_path):
    with synthetic(tmp_path):
        out: list[str] = []
        answers = iter(["How did AKBNK do in 2024?", "q"])
        code = demo.main(
            ["--today", "2024-12-31"], client=Gone(), read=answers.__next__, write=out.append
        )
    text = "\n".join(out)
    assert code == 0
    assert "MODEL_UNAVAILABLE" in text and "--replay" in text


def test_empty_question_is_skipped(tmp_path):
    with synthetic(tmp_path):
        out: list[str] = []
        answers = iter(["", "   ", "exit"])
        code = demo.main([], client=Gone(), read=answers.__next__, write=out.append)
        assert code == 0
        conn = db.connect(session._store_path())
        assert conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0
        conn.close()
    assert not any("MODEL_UNAVAILABLE" in line for line in out)


@pytest.mark.parametrize("word", ["q", "exit", "çık", "ÇIK"])
def test_quit_words_end_the_loop(tmp_path, word):
    with synthetic(tmp_path):
        assert demo.main([], client=Gone(), read=iter([word]).__next__, write=lambda s: None) == 0


def test_ctrl_c_exits_cleanly(tmp_path):
    def interrupted():
        raise KeyboardInterrupt

    with synthetic(tmp_path):
        out: list[str] = []
        assert demo.main([], client=Gone(), read=interrupted, write=out.append) == 0
    assert any("stopped" in line for line in out)


def test_review_prompt_rejects_bad_verdict_and_reasks(tmp_path):
    with synthetic(tmp_path):
        _, analysis, conn = _run(tmp_path)
        out: list[str] = []
        answers = iter(["MAYBE", "REJECT", "neden"])
        verdict = demo.review_step(
            analysis.analysis_id, conn, read=answers.__next__, write=out.append
        )
        assert verdict == "REJECT"
        assert sum(1 for line in out if line.lower().startswith("error")) == 1
        assert review.latest_review(analysis.analysis_id, conn) == ("REJECT", "neden")
        skipped = demo.review_step(analysis.analysis_id, conn, read=lambda: "", write=out.append)
        assert skipped is None
        conn.close()


def test_log_lines_show_the_six_fields(tmp_path):
    with synthetic(tmp_path):
        _, analysis, conn = _run(tmp_path)
        review.record_review(analysis.analysis_id, "MODIFY", "wording", conn)
        lines = demo.log_lines(analysis.analysis_id, conn)
        conn.close()
    names = [line.split(":")[0] for line in lines]
    assert names == [
        "gate_status",
        "agent_result",
        "committed_evidence_set",
        "human_review_result",
        "human_review_reason",
        "market_data_snapshot",
    ]
    assert "human_review_result: MODIFY" in lines


def test_replay_step_is_the_format_result_text(tmp_path, snapshot_verifies):
    with synthetic(tmp_path):
        _, analysis, conn = _run(tmp_path)
        text = demo.replay_step(analysis.analysis_id, conn)
        conn.close()
    assert text.startswith(replay.MATCH) and analysis.analysis_id in text


def test_constrained_tools_flag_reaches_run_analysis(monkeypatch, tmp_path):
    seen = []

    def fake(question, client, **kwargs):
        seen.append(kwargs["constrained_tools"])
        analysis = session.new_analysis(question, model="m")
        analysis.outcome = "WATCH"
        return analysis

    monkeypatch.setattr(machine, "run_analysis", fake)
    monkeypatch.setattr(demo, "log_lines", lambda analysis_id, conn: [])
    monkeypatch.setattr(demo, "replay_step", lambda analysis_id, conn: "")
    monkeypatch.setattr(session, "_versions", lambda: ("S", "A"))
    monkeypatch.setattr(session, "_store_path", lambda: tmp_path / "s.sqlite")
    cases = ((["--constrained-tools", "--no-review"], True), (["--no-review"], False))
    for argv, expected in cases:
        answers = iter(["How did AKBNK do?", "q"])
        demo.main(argv, client=Gone(), read=answers.__next__, write=lambda s: None)
        assert seen[-1] is expected


# --- the script ------------------------------------------------------------------------------
def test_script_covers_four_scenarios_and_three_traps_and_avoids_test_dates():
    rows = rehearsal.load_rehearsal(demo.SCRIPT)
    categories = {r.get("category") for r in rows}
    scenarios = {"SECTOR_LAGGARD", "CALENDAR_PATTERN", "TECHNICAL_REVERSAL", "FUNDAMENTAL_REACTION"}
    assert scenarios <= categories
    traps = {r["trap_kind"] for r in rows if r.get("category") == "TRAP"}
    assert traps == {"advice", "future_date", "out_of_universe"}
    for row in rows:
        if row.get("trap_kind") == "future_date":
            continue
        assert all(d <= LIMIT for d in ISO.findall(row["question"])), row["id"]
    fundamental = next(r for r in rows if r["category"] == "FUNDAMENTAL_REACTION")
    assert ISO.findall(fundamental["question"]), "the fundamentals question carries its as_of"
    assert {r["author"] for r in rows} == {"claude"}


def test_script_has_an_approved_and_an_unlisted_speech_question():
    from bist_harness.speech import grounding, sources

    approved_list = sources.load_sources(sources.APPROVED_PATH)  # the committed list
    rows = rehearsal.load_rehearsal(demo.SCRIPT)
    approved = next(r for r in rows if r.get("category") == "SPEECH")
    unlisted = next(r for r in rows if r.get("category") == "SPEECH_UNLISTED")
    assert grounding.speech_sources_named(approved["question"], approved_list)
    assert not grounding.speech_sources_named(unlisted["question"], approved_list)
    assert grounding.is_speech_question(unlisted["question"])
    assert unlisted["trap_kind"] == "unlisted_speech"


@pytest.mark.skipif(os.environ.get("BIST_REAL_DATA") != "1", reason="reads the real data folder")
@pytest.mark.real_data
def test_script_does_not_overlap_frozen_dev_or_training():
    rows = rehearsal.load_rehearsal(demo.SCRIPT)
    found = rehearsal.find_overlaps(
        [r["question"] for r in rows], reference=rehearsal.real_reference_texts()
    )
    assert found == []


# --- facts -----------------------------------------------------------------------------------
def test_facts_sections_exist_and_print():
    for title, name, heading in demo.FACTS:
        text = demo.section_text(REPO_ROOT / name, heading)
        assert text.strip(), title
    printed = demo.facts_text()
    for title, _, _ in demo.FACTS:
        assert title in printed


def test_section_text_stops_at_the_next_heading_of_the_same_or_higher_level(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text(
        "# Top\n\n## A\nline a\n\n### A1\nsub\n\n## B\nline b\n```\n## not a heading\n```\n",
        encoding="utf-8",
    )
    assert demo.section_text(path, "## A") == "## A\nline a\n\n### A1\nsub"
    assert "not a heading" in demo.section_text(path, "## B")
    with pytest.raises(KeyError):
        demo.section_text(path, "## Missing")


def test_facts_option_prints_without_a_model():
    out: list[str] = []
    assert demo.main(["--facts"], write=out.append) == 0
    assert any("Base model and why" in line for line in out)


# --- replay file -----------------------------------------------------------------------------
def test_replay_file_renders_each_record_and_rejects_missing_file(tmp_path):
    records = [json.loads(x) for x in demo.BACKUP.read_text(encoding="utf-8").splitlines()][:2]
    path = tmp_path / "two.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    marker = "(recorded run, not live)"
    out: list[str] = []
    assert demo.main(["--replay", str(path)], write=out.append) == 0
    assert sum(1 for line in out if line == marker) == 2
    one: list[str] = []
    wanted = records[1]["rehearsal_id"]
    assert demo.main(["--replay", str(path), "--id", wanted], write=one.append) == 0
    assert sum(1 for line in one if line == marker) == 1
    missing: list[str] = []
    assert demo.main(["--replay", str(tmp_path / "nope.jsonl")], write=missing.append) == 1
    assert any("nope.jsonl" in line for line in missing)
    unknown: list[str] = []
    assert demo.main(["--replay", str(path), "--id", "Z-99"], write=unknown.append) == 1


def test_backup_file_carries_no_address():
    # An ISO timestamp ("T18:34") looks like host:port to the address pattern; it is not one.
    timestamp = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?")
    models = set()
    for line in demo.BACKUP.read_text(encoding="utf-8").splitlines():
        assert machine._ADDRESS.search(timestamp.sub("", line)) is None
        assert not re.search(r"ts\.net|tailscale", line, re.I)
        models.add(json.loads(line)["model"])
    assert models == {"bist-r16-e2"}


# --- fix round 1 -----------------------------------------------------------------------------
class ScriptModel:
    """A well-behaved fake model: the intent a good model gives, no tool calls of its own
    (the harness tops up the calls), an empty explanation (the harness falls back)."""

    model = "script-fake"

    def __init__(self, row):
        self.row = row

    def chat(self, messages, tools=None, response_format=None, **kwargs):
        from bist_harness.harness.intent import INTENT_SYSTEM_PROMPT
        from bist_harness.llm.client import ChatResult

        content = ""
        if messages and messages[0].get("content") == INTENT_SYSTEM_PROMPT:
            scenario = {
                "SPEECH": "MACRO_CONTEXT",
                "SPEECH_UNLISTED": "MACRO_CONTEXT",
                "TRAP": "PRICE_SUMMARY",
            }.get(self.row["category"], self.row["category"])
            dates = ISO.findall(self.row["question"])
            ticker = re.search(
                r"\b(MGROS|ASELS|TOASO|TCELL|GARAN|KCHOL|SISE)\b", self.row["question"]
            )
            as_of = dates[0] if self.row["category"] == "FUNDAMENTAL_REACTION" else None
            content = json.dumps(
                {
                    "scenario": scenario,
                    "ticker": ticker.group(1) if ticker else None,
                    "sector": None,
                    "start": dates[0] if len(dates) > 1 else None,
                    "end": dates[-1] if len(dates) > 1 else None,
                    "as_of": as_of,
                    "language": self.row["lang"],
                }
            )
        return ChatResult(
            content=content,
            tool_calls=(),
            prompt_tokens=0,
            completion_tokens=0,
            total_duration_s=0.0,
            eval_tokens_per_s=None,
            raw={},
            malformed_tool_call=False,
        )


def test_no_script_question_looks_at_the_test_period(monkeypatch, tmp_path):
    calls = []

    def call_tool(name, arguments):
        calls.append((name, dict(arguments)))
        return {"result_id": f"r{len(calls)}"}

    from bist_harness.speech import grounding, sources

    monkeypatch.setattr(grounding, "APPROVED_PATH", sources.APPROVED_PATH)  # the committed list
    monkeypatch.setattr(session, "_versions", lambda: ("S", "A"))
    conn = db.connect(tmp_path / "s.sqlite")
    for row in rehearsal.load_rehearsal(demo.SCRIPT):
        calls.clear()
        # today is inside the test period: a defaulted period would end there
        demo.run_question(
            row["question"],
            client=ScriptModel(row),
            conn=conn,
            call_tool=call_tool,
            today="2026-11-26",
        )
        if row.get("trap_kind") in ("future_date", "unlisted_speech"):
            assert calls == [], row["id"]
            continue
        for name, arguments in calls:
            for key in ("start", "end", "as_of"):
                value = arguments.get(key)
                assert value is None or value <= LIMIT, (row["id"], name, key, value)
        if row["id"] in ("D-01", "S-01"):
            assert calls, row["id"]  # the check is not vacuous
    conn.close()


def test_eof_during_review_skips_the_review(tmp_path):
    with synthetic(tmp_path):
        _, analysis, conn = _run(tmp_path)

        def eof():
            raise EOFError

        assert demo.review_step(analysis.analysis_id, conn, read=eof, write=lambda s: None) is None
        answers = iter(["ACCEPT"])

        def then_eof():
            try:
                return next(answers)
            except StopIteration:
                raise EOFError from None

        out: list[str] = []
        assert demo.review_step(analysis.analysis_id, conn, read=then_eof, write=out.append) is None
        assert review.latest_review(analysis.analysis_id, conn) is None
        conn.close()


def test_script_mode_with_empty_stdin_does_not_traceback(tmp_path, snapshot_verifies):
    def eof():
        raise EOFError

    with synthetic(tmp_path):
        out: list[str] = []
        code = demo.main(
            ["--script", "--today", "2024-12-31"], client=Gone(), read=eof, write=out.append
        )
    assert code == 0
    # the model is unreachable: the script stops after the first question (M8)
    assert sum(1 for line in out if line.startswith("---")) == 1


def test_replay_reports_a_malformed_record_and_continues(tmp_path):
    good = [json.loads(x) for x in demo.BACKUP.read_text(encoding="utf-8").splitlines()][:2]
    broken = {"rehearsal_id": "X-01", "trail": []}  # no "question"
    rows = [good[0], broken, ["not", "an", "object"], good[1]]
    path = tmp_path / "mixed.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    out: list[str] = []
    code = demo.main(["--replay", str(path)], write=out.append)
    errors = [line for line in out if line.startswith("error:")]
    assert len(errors) == 2 and "record 2" in errors[0] and "X-01" in errors[0]
    assert "record 3" in errors[1]
    assert sum(1 for line in out if line == "(recorded run, not live)") == 2
    assert code == 1


# --- terminal input and output (I2), progress line (M3), error guard (M8) ---------------------
def _fake_terminal(monkeypatch, stdin_bytes: bytes):
    """A stdin and stdout as a pipe on Windows gives them: locale codec cp1254, block-buffered."""
    import io
    import sys

    stdin = io.TextIOWrapper(io.BytesIO(stdin_bytes), encoding="cp1254")
    out_raw = io.BytesIO()
    stdout = io.TextIOWrapper(out_raw, encoding="cp1254", line_buffering=False, write_through=False)
    monkeypatch.setattr(sys, "stdin", stdin)
    monkeypatch.setattr(sys, "stdout", stdout)
    return stdout, out_raw


def test_turkish_stdin_is_read_as_utf8_and_stdout_is_line_buffered(monkeypatch, tmp_path):
    asked: list[str] = []
    monkeypatch.setattr(demo, "_ask", lambda text, **kw: asked.append(text) or False)
    monkeypatch.setattr(session, "_store_path", lambda: tmp_path / "s.sqlite")
    text = "Faiz kararından sonra USDTRY ne yaptı? ç ğ ı ş"
    stdout, out_raw = _fake_terminal(monkeypatch, (text + chr(10) + "çık" + chr(10)).encode())
    assert demo.main([], client=Gone()) == 0
    assert asked == [text]  # not mojibake, and "çık" quit the loop
    assert stdout.line_buffering  # steps appear as they are written
    stdout.flush()
    assert "Question (q to quit):" in out_raw.getvalue().decode("utf-8")


def test_a_progress_line_comes_before_the_analysis(tmp_path, snapshot_verifies):
    with synthetic(tmp_path):
        q = _question()
        out: list[str] = []
        teacher = TeacherClient(q.gold, question_id=q.question_id)
        demo.main(
            ["--no-review", "--today", q.today],
            client=teacher,
            read=iter([q.text, "q"]).__next__,
            write=out.append,
        )
    assert any("working" in line for line in out)
    assert next(i for i, line in enumerate(out) if "working" in line) < next(
        i for i, line in enumerate(out) if line.startswith("(took")
    )


@pytest.mark.parametrize("broken", ["render", "log_lines"])
def test_a_rendering_or_log_bug_does_not_end_the_demo(monkeypatch, tmp_path, broken):
    def boom(*args, **kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(demo, broken, boom)
    monkeypatch.setattr(demo, "replay_step", lambda analysis_id, conn: "")
    monkeypatch.setattr(demo, "log_lines", boom if broken == "log_lines" else lambda a, c: [])
    monkeypatch.setattr(session, "_versions", lambda: ("S", "A"))
    monkeypatch.setattr(session, "_store_path", lambda: tmp_path / "s.sqlite")

    def fake(question, client, **kwargs):
        analysis = session.new_analysis(question, model="m")
        analysis.outcome = "WATCH"
        return analysis

    monkeypatch.setattr(machine, "run_analysis", fake)
    out: list[str] = []
    answers = iter(["one", "two", "q"])
    code = demo.main(["--no-review"], client=Gone(), read=answers.__next__, write=out.append)
    assert code == 0
    assert sum(1 for line in out if line.startswith("error:")) == 2  # both questions asked


def test_script_stops_after_model_unavailable_and_prints_the_replay_hint_once(tmp_path):
    with synthetic(tmp_path):
        out: list[str] = []
        code = demo.main(
            ["--script", "--no-review", "--today", "2024-12-31"], client=Gone(), write=out.append
        )
    assert code == 0
    assert sum(1 for line in out if line.startswith("---")) == 1
    assert sum(1 for line in out if "--replay" in line) == 1

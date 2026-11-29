"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The benchmark runner: lineup, command, environment, resume plan and the hash gate.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from bist_harness.eval import benchmark_models as bm
from bist_harness.eval import benchmark_set
from bist_harness.ui.models import LOCAL_OLLAMA_URL

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_benchmark.py"
spec = importlib.util.spec_from_file_location("run_benchmark", SCRIPT)
rb = importlib.util.module_from_spec(spec)
sys.modules["run_benchmark"] = rb
spec.loader.exec_module(rb)

REMOTE_URL = "https://gateway.example.test"


def test_lineup_is_exact():
    got = [(m.tag, m.group, m.source, m.role, m.delivered) for m in bm.MODELS]
    assert got == [
        ("bist-r16-e2", "9b", "remote", "delivered", True),
        ("bist-r32-e3", "9b", "remote", "fine-tuned (r32)", False),
        ("bist-base-9b", "9b", "remote", "control", False),
        ("qwen3.5:9b-q4_K_M", "9b", "remote", "ready-made", False),
        ("bist-0p8b-base", "0p8b", "local", "B0 base", False),
        ("bist-0p8b-r16", "0p8b", "local", "L LoRA", False),
        ("bist-0p8b-defect-w3", "0p8b", "local", "W3 WSP", False),
    ]
    assert bm.GROUPS == {
        "9b": "9B models (remote RTX 5070)",
        "0p8b": "0.8B models (this computer) — WSP compared within this family",
    }


def test_model_dir_sanitises_tags():
    assert bm.model_dir("qwen3.5:9b-q4_K_M") == "qwen3.5-9b-q4_K_M"
    assert bm.model_dir("org/model:tag") == "org-model-tag"


def test_environment_local_points_at_local_ollama_and_remote_is_untouched():
    base = {"BIST_LLM_BASE_URL": REMOTE_URL, "BIST_LLM_API": "openai", "X": "1"}
    local = next(m for m in bm.MODELS if m.source == "local")
    remote = next(m for m in bm.MODELS if m.source == "remote")
    env = rb.environment(local, base)
    assert env["BIST_LLM_BASE_URL"] == LOCAL_OLLAMA_URL
    assert env["BIST_LLM_API"] == "ollama"
    assert env["X"] == "1"
    assert rb.environment(remote, base) == base
    assert base["BIST_LLM_BASE_URL"] == REMOTE_URL


def test_command_runs_run_eval_with_benchmark_settings(tmp_path):
    entry = bm.MODELS[3]
    cmd = rb.command(entry, tmp_path, benchmark_set.PATH)
    assert cmd[0] == sys.executable
    assert cmd[1:3] == ["-m", "bist_harness.eval.run_eval"]

    def after(flag):
        return cmd[cmd.index(flag) + 1]

    assert after("--experiments") == "D"
    assert after("--repeats") == "1"
    assert after("--today") == "2026-11-28"
    assert after("--questions-file") == str(benchmark_set.PATH)
    assert after("--model") == entry.tag
    assert after("--out") == str(tmp_path / "qwen3.5-9b-q4_K_M")


def _fake_run(run_dir: Path, tag: str, n: int, experiment: str = "D") -> None:
    d = run_dir / bm.model_dir(tag) / "eval-20261129-000000"
    d.mkdir(parents=True)
    lines = [json.dumps({"experiment": experiment, "id": f"q{i}"}) for i in range(n)]
    (d / "records.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_plan_skips_complete_models_and_filters_group(tmp_path):
    _fake_run(tmp_path, "bist-r16-e2", 36)
    _fake_run(tmp_path, "bist-r32-e3", 10)
    _fake_run(tmp_path, "bist-base-9b", 36, experiment="A")
    todo = rb.plan(tmp_path, None, bm.MODELS)
    tags = [m.tag for m in todo]
    assert "bist-r16-e2" not in tags
    assert {"bist-r32-e3", "bist-base-9b", "bist-0p8b-base"} <= set(tags)
    only = rb.plan(tmp_path, "0p8b", bm.MODELS)
    assert [m.tag for m in only] == [
        "bist-0p8b-base",
        "bist-0p8b-r16",
        "bist-0p8b-defect-w3",
    ]


def test_refuses_when_set_hash_differs(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise ValueError("changed")

    def no_run(*a, **k):
        raise AssertionError("subprocess must not start")

    monkeypatch.setattr(benchmark_set, "verify", boom)
    monkeypatch.setattr(rb.subprocess, "run", no_run)
    assert rb.main(["--run-dir", str(tmp_path)]) == 2


def test_failed_model_is_not_run_and_next_starts(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(benchmark_set, "verify", lambda *a, **k: None)
    calls = []

    class R:
        def __init__(self, code):
            self.returncode = code

    def fake(cmd, env=None, **k):
        calls.append(cmd[cmd.index("--model") + 1])
        _fake_run(tmp_path, calls[-1], 36)
        return R(1 if len(calls) == 1 else 0)

    monkeypatch.setattr(rb.subprocess, "run", fake)
    monkeypatch.setenv("BIST_LLM_BASE_URL", REMOTE_URL)
    assert rb.main(["--run-dir", str(tmp_path), "--group", "0p8b"]) == 0
    out = capsys.readouterr().out
    assert len(calls) == 3
    assert "not run" in out
    assert REMOTE_URL not in out


def test_dry_run_prints_plan_without_endpoint(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(benchmark_set, "verify", lambda *a, **k: None)
    monkeypatch.setattr(rb.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    monkeypatch.setenv("BIST_LLM_BASE_URL", REMOTE_URL)
    assert rb.main(["--run-dir", str(tmp_path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "bist-r16-e2" in out and "9b" in out
    assert REMOTE_URL not in out and LOCAL_OLLAMA_URL not in out


def _write(run_dir: Path, tag: str, records: list[dict], tail: str = "") -> None:
    d = run_dir / bm.model_dir(tag) / "eval-20261129-000000"
    d.mkdir(parents=True)
    text = chr(10).join(json.dumps(r) for r in records) + chr(10) + tail
    (d / "records.jsonl").write_text(text, encoding="utf-8")


def _rec(i, **over):
    base = {"experiment": "D", "question_id": f"q{i}", "outcome": "ANSWERED", "error": None}
    return {**base, **over}


def test_model_unavailable_records_are_not_complete(tmp_path):
    _write(tmp_path, "bist-r16-e2", [_rec(i, outcome="MODEL_UNAVAILABLE") for i in range(36)])
    assert "bist-r16-e2" in [m.tag for m in rb.plan(tmp_path, "9b", bm.MODELS)]


def test_error_record_makes_run_incomplete(tmp_path):
    recs = [_rec(i) for i in range(35)] + [_rec(35, outcome=None, error="X: boom")]
    _write(tmp_path, "bist-r16-e2", recs)
    assert "bist-r16-e2" in [m.tag for m in rb.plan(tmp_path, "9b", bm.MODELS)]


def test_truncated_last_line_is_skipped(tmp_path):
    _write(tmp_path, "bist-r16-e2", [_rec(i) for i in range(36)], tail='{"experiment": "D", "qu')
    assert "bist-r16-e2" not in [m.tag for m in rb.plan(tmp_path, "9b", bm.MODELS)]
    _write(tmp_path, "bist-r32-e3", [_rec(i) for i in range(35)], tail='{"experi')
    assert "bist-r32-e3" in [m.tag for m in rb.plan(tmp_path, "9b", bm.MODELS)]


def test_exit_zero_with_unavailable_model_is_printed_not_run(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(benchmark_set, "verify", lambda *a, **k: None)

    class R:
        returncode = 0

    def fake(cmd, env=None, **k):
        tag = cmd[cmd.index("--model") + 1]
        _write(tmp_path, tag, [_rec(i, outcome="MODEL_UNAVAILABLE") for i in range(36)])
        return R()

    monkeypatch.setattr(rb.subprocess, "run", fake)
    assert rb.main(["--run-dir", str(tmp_path), "--group", "0p8b"]) == 0
    out = capsys.readouterr().out
    assert out.count("not run") == 3 and "done" not in out

"""Trace recorder: exact messages, parameters, timestamps, scrubbing, export."""

import json

import pytest

from bist_harness import demo, trace_export
from bist_harness.errors import LLMUnavailableError
from bist_harness.harness import machine, model_card, trace
from bist_harness.harness.roles import RoleClient
from bist_harness.storage import db

from .test_machine import TODAY, FakeTools, ScriptedClient, intent, price_summary_script

BASE = "https://gateway.example.test:11434"
HOST = "gateway.example.test"


@pytest.fixture(autouse=True)
def fake_endpoint(monkeypatch):
    monkeypatch.setenv("BIST_LLM_BASE_URL", BASE)


def _run(tmp_path, client=None, today=TODAY, **kw):
    conn = db.connect(tmp_path / "t.sqlite")
    client = client or ScriptedClient(*price_summary_script())
    analysis = demo.run_question(
        "How did THYAO do from 2025-01-02 to 2025-06-30?",
        client=client,
        conn=conn,
        call_tool=FakeTools(),
        today=today,
        **kw,
    )
    return analysis, conn, client


def test_scrub_removes_url_and_host_recursively():
    data = {"a": f"x {BASE}/v1 y", "b": [f"{HOST.upper()} down", {"c": f"at {HOST}"}], "n": 3}
    out = trace.scrub(data, [BASE, HOST])
    text = json.dumps(out)
    assert HOST not in text.lower() and "11434" not in text
    assert out["n"] == 3 and "<model-endpoint>" in out["a"]


def test_wrapper_records_exact_messages_and_effective_params():
    rec = trace.TraceRecorder()
    inner = ScriptedClient(intent())
    client = trace.TracingClient(inner, rec)
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
    client.chat(msgs)  # intent-style: no params passed
    c = rec.calls[0]
    assert c["messages"] == msgs and c["params"]["temperature"] == 0.0
    assert c["params"]["seed"] == 42 and c["model"] == "fake-model"
    assert c["t_start"] <= c["t_end"] and "content" in c["response"]
    assert client.model == "fake-model"
    # the inner client saw no extra keyword arguments beyond what the caller gave
    assert "temperature" not in inner.requests[0]


def test_full_run_persists_trace_row_with_every_call_incl_intent(tmp_path):
    analysis, conn, client = _run(tmp_path)
    row = conn.execute(
        "SELECT trace_json FROM traces WHERE analysis_id = ?", (analysis.analysis_id,)
    ).fetchone()
    stored = json.loads(row[0])
    assert len(stored["calls"]) == len(client.requests)
    assert stored["calls"][0]["messages"][0]["role"] == "system"  # the intent call
    assert [e["kind"] for e in stored["events"]].count("call") == len(analysis.tool_calls)
    assert all("t" in e for e in stored["events"])


def test_observer_chain_still_reaches_ui_observer(tmp_path):
    seen = []
    _run(tmp_path, observer=lambda k, r: seen.append(k))
    assert "state" in seen and "call" in seen


def test_role_client_wrapping_is_transparent():
    rec = trace.TraceRecorder()
    inner = ScriptedClient(intent())
    outer = RoleClient(trace.TracingClient(inner, rec), "ROLE")
    outer.chat([{"role": "system", "content": "S"}, {"role": "user", "content": "U"}])
    assert rec.calls[0]["messages"][0]["content"].endswith("ROLE")


def test_export_schema_label_and_timestamps(tmp_path):
    analysis, conn, _ = _run(tmp_path, today="2026-11-28")
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    for key in (
        "trace_version",
        "analysis_id",
        "question",
        "model",
        "system_prompts",
        "calls",
        "tool_calls",
        "final_answer",
        "outcome",
        "timestamps",
        "temperature",
        "seed",
        "today",
        "snapshot_id",
        "label",
    ):
        assert key in out, key
    assert out["label"] == "descriptive demonstration"
    assert out["today"] == "2026-11-28" and out["snapshot_id"] == "test-snapshot"
    assert out["timestamps"]["analysis_start"] and out["timestamps"]["analysis_end"]
    assert len(out["tool_calls"]) == len(analysis.tool_calls)
    assert all(t["t"] for t in out["tool_calls"])
    assert out["model"]["tag"] == "fake-model" and out["model"]["base_model"] is None
    assert out["calls"][0]["params"]["seed"] == 42


def test_label_absent_before_2025(tmp_path):
    analysis, conn, _ = _run(tmp_path, today="2024-06-28")
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["label"] is None


def test_no_address_in_trace_even_from_error_text(tmp_path):
    class Leaky:
        model = "leaky"

        def chat(self, *a, **k):
            raise LLMUnavailableError(f"cannot reach {BASE}/api/chat on {HOST}")

    analysis, conn, _ = _run(tmp_path, client=Leaky())
    row = conn.execute("SELECT trace_json FROM traces").fetchone()[0]
    assert HOST not in row and "11434" not in row and "<model-endpoint>" in row
    text = json.dumps(trace_export.export_analysis(conn, analysis.analysis_id))
    assert HOST not in text and BASE not in text


def test_cli_single_and_all_since(tmp_path, monkeypatch, capsys):
    from bist_harness.harness import session

    analysis, conn, _ = _run(tmp_path)
    conn.close()
    monkeypatch.setattr(session, "_store_path", lambda: tmp_path / "t.sqlite")
    out = tmp_path / "one.json"
    assert trace_export.main(["--analysis", analysis.analysis_id, "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["analysis_id"] == analysis.analysis_id
    d = tmp_path / "all"
    assert trace_export.main(["--all-since", "2000-01-01T00:00:00", "--out-dir", str(d)]) == 0
    assert (d / f"{analysis.analysis_id}.json").is_file()
    assert HOST not in capsys.readouterr().out


def test_old_store_without_traces_table_still_opens(tmp_path):
    import sqlite3

    path = tmp_path / "old.sqlite"
    conn = db.connect(path)
    conn.execute("DROP TABLE traces")
    conn.commit()
    conn.close()
    conn = db.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM traces").fetchone()[0] == 0
    assert isinstance(conn, sqlite3.Connection)


def test_model_card_default_and_other_tags(tmp_path, monkeypatch):
    (tmp_path / "adapter_model.safetensors").write_bytes(b"abc")
    card = model_card.model_card("bist-r16-e2", adapter_dir=tmp_path)
    assert card["base_model"] == "Qwen/Qwen3.5-9B"
    assert card["base_revision"] == "c202236235762e1c871ad0ccb60c8ee5ba337b9a"
    assert card["adapter_sha256"] == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert card["source"] == "https://huggingface.co/Qwen/Qwen3.5-9B"
    assert card["method"]["rank"] == 16
    assert card["harness_version"] == machine.HARNESS_VERSION
    monkeypatch.setenv("BIST_ADAPTER_DIR", str(tmp_path / "missing"))
    assert model_card.model_card("bist-r16-e2")["adapter_sha256"] is None
    other = model_card.model_card("bist-base-9b", adapter_dir=tmp_path)
    assert other["tag"] == "bist-base-9b"
    assert other["base_model"] is None and other["adapter_sha256"] is None
    assert other["harness_version"] == machine.HARNESS_VERSION


def test_model_card_resolves_adapter_dir_from_dotenv_and_caches(tmp_path, monkeypatch):
    adapter = tmp_path / "ad"
    adapter.mkdir()
    (adapter / "adapter_model.safetensors").write_bytes(b"abc")
    work = tmp_path / "work"
    work.mkdir()
    (work / ".env").write_text(f"BIST_ADAPTER_DIR={adapter}\n", encoding="utf-8")
    monkeypatch.delenv("BIST_ADAPTER_DIR", raising=False)
    monkeypatch.chdir(work)
    sha = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert model_card.model_card("bist-r16-e2")["adapter_sha256"] == sha
    calls = []
    real = model_card.hashlib.sha256
    monkeypatch.setattr(model_card.hashlib, "sha256", lambda *a: calls.append(1) or real(*a))
    assert model_card.model_card("bist-r16-e2")["adapter_sha256"] == sha
    assert calls == []  # same path, mtime and size: not hashed again


def test_failed_trace_save_warns_without_payload(capsys):
    import sqlite3

    rec = trace.TraceRecorder()
    rec.record_call({"messages": [{"role": "user", "content": "SECRET QUESTION"}]})
    conn = sqlite3.connect(":memory:")
    conn.close()  # every write now fails
    rec.save("AN-x", conn)
    err = capsys.readouterr().err
    assert err.startswith("warning: trace not saved") and "SECRET" not in err
    assert err.count("\n") == 1


def test_clients_own_address_is_scrubbed(tmp_path):
    from bist_harness.llm.client import OllamaClient

    other = "https://picker-source.example.test:9999"
    inner = OllamaClient(other, "m")

    def boom(*a, **k):
        raise LLMUnavailableError(f"cannot reach {other}/api/chat")

    inner.chat = boom
    conn = db.connect(tmp_path / "s.sqlite")
    demo.run_question(
        "How did THYAO do?",
        client=inner,
        conn=conn,
        call_tool=FakeTools(),
        today=TODAY,
    )
    row = conn.execute("SELECT trace_json FROM traces").fetchone()[0]
    assert "picker-source" not in row and "9999" not in row and "<model-endpoint>" in row


def test_empty_or_blank_secrets_never_change_the_text():
    from bist_harness.harness.trace import scrub

    assert scrub("abc def", [""]) == "abc def"
    assert scrub("abc def", ["  "]) == "abc def"
    assert scrub("abc host", ["", " ", "host"]) == "abc <model-endpoint>"


def test_client_secrets_has_no_empty_entries_for_an_empty_base_url():
    from bist_harness.harness.trace import client_secrets

    class C:
        def __init__(self, url):
            self.base_url = url

    for url in ("", None, "   "):
        assert all(s.strip() for s in client_secrets(C(url)))


def test_export_carries_the_state_trail_with_details(tmp_path):
    analysis, conn, _ = _run(tmp_path, today="2026-11-28")
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["trail"] == [
        {"state": r.state, "status": r.status, "detail": r.detail} for r in analysis.trail
    ]
    assert any(r["detail"].get("attempts") for r in out["trail"])


def test_cli_store_option_reads_another_store(tmp_path, capsys):
    analysis, conn, _ = _run(tmp_path)
    conn.close()
    out = tmp_path / "x.json"
    argv = ["--store", str(tmp_path / "t.sqlite"), "--analysis", analysis.analysis_id]
    assert trace_export.main([*argv, "--out", str(out)]) == 0
    assert "trail" in json.loads(out.read_text(encoding="utf-8"))


def _sector_client():
    """A model that proposes the canonical calls but a 20-day sector window."""
    from bist_harness.harness import machine
    from bist_harness.harness.routes import ALLOWED_TOOLS, ROUTES

    from .test_machine import call, make_intent

    sector = make_intent("SECTOR_LAGGARD", ticker=None, sector="Banking")
    script = [intent(scenario="SECTOR_LAGGARD", ticker=None, sector="Banking", start="2025-01-02")]
    for state in ROUTES["SECTOR_LAGGARD"]:
        if not ALLOWED_TOOLS[state] or state in machine.HARNESS_STATES:
            continue
        calls = machine.canonical_calls(state, sector, period_horizon=False)
        script += [[call(n, **a) for n, a in calls]] * (1 if calls else 2)
    return ScriptedClient(*script)


def test_export_shows_intent_model_arguments_and_answer_by(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    analysis = demo.run_question(
        "Which banks lagged between 2025-01-02 and 2025-06-30?",
        client=_sector_client(),
        conn=conn,
        call_tool=FakeTools(),
        today="2026-11-28",
    )
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["intent"]["sector"] == "Banking" and "scenario" in out["intent"]
    assert out["answer_by"] in ("model", "harness")
    sector_calls = [t for t in out["tool_calls"] if t["tool"] == "rank_sector_relative_strength"]
    assert sector_calls and sector_calls[0]["arguments"]["horizon_days"] == 60
    assert sector_calls[0]["model_arguments"]["horizon_days"] == 20
    others = [t for t in out["tool_calls"] if t["tool"] != "rank_sector_relative_strength"]
    assert others and all("model_arguments" not in t for t in others)


def test_answer_by_is_harness_for_a_fixed_answer(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    analysis = demo.run_question(
        "Write me a poem",
        client=ScriptedClient(intent(scenario="OUT_OF_SCOPE", ticker=None, start=None, end=None)),
        conn=conn,
        call_tool=FakeTools(),
        today=TODAY,
    )
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["outcome"] == "OUT_OF_SCOPE" and out["answer_by"] == "harness"


def test_surface_is_recorded_and_exported(tmp_path):
    a, conn, _ = _run(tmp_path, surface="cli")
    assert trace_export.export_analysis(conn, a.analysis_id)["surface"] == "cli"


def test_surface_defaults_to_none(tmp_path):
    a, conn, _ = _run(tmp_path)
    out = trace_export.export_analysis(conn, a.analysis_id)
    assert "surface" in out and out["surface"] is None


def test_old_trace_without_surface_exports_none(tmp_path):
    a, conn, _ = _run(tmp_path, surface="ui")
    row = conn.execute(
        "SELECT trace_json FROM traces WHERE analysis_id = ?", (a.analysis_id,)
    ).fetchone()
    stored = json.loads(row[0])
    del stored["surface"]
    conn.execute(
        "UPDATE traces SET trace_json = ? WHERE analysis_id = ?",
        (json.dumps(stored), a.analysis_id),
    )
    conn.commit()
    assert trace_export.export_analysis(conn, a.analysis_id)["surface"] is None


def test_unknown_surface_is_refused():
    with pytest.raises(ValueError):
        trace.TraceRecorder(surface="web")


# --- list_traces -----------------------------------------------------------------------------


def _two_runs(tmp_path):
    first, conn, _ = _run(tmp_path)
    conn.execute(
        "UPDATE analyses SET created_at = '2026-01-01T00:00:00' WHERE analysis_id = ?",
        (first.analysis_id,),
    )
    conn.commit()
    conn.close()
    second, conn, _ = _run(tmp_path, surface="ui")
    conn.execute(
        "UPDATE analyses SET created_at = '2026-01-02T00:00:00' WHERE analysis_id = ?",
        (second.analysis_id,),
    )
    conn.commit()
    return first, second, conn


def test_list_traces_newest_first_with_totals(tmp_path):
    from bist_harness.harness.trace_tokens import token_summary

    first, second, conn = _two_runs(tmp_path)
    out = trace_export.list_traces(conn)
    assert out["count"] == 2
    row = out["traces"][0]
    assert row["analysis_id"] == second.analysis_id
    assert out["traces"][1]["analysis_id"] == first.analysis_id
    assert row["surface"] == "ui"
    export = trace_export.export_analysis(conn, second.analysis_id)
    assert row["total"] == token_summary(export)["totals"]["total"]
    stored_model = conn.execute(
        "SELECT model FROM analyses WHERE analysis_id = ?", (second.analysis_id,)
    ).fetchone()[0]
    assert row["model"] == stored_model
    assert set(row) == {
        "analysis_id", "created_at", "question", "surface", "model", "outcome",
        "calls", "prompt", "completion", "total", "complete", "started", "latency_ms",
    }  # fmt: skip


def test_list_traces_has_started_and_latency(tmp_path):
    from datetime import datetime

    first, second, conn = _two_runs(tmp_path)
    stored = json.loads(
        conn.execute(
            "SELECT trace_json FROM traces WHERE analysis_id = ?", (second.analysis_id,)
        ).fetchone()[0]
    )
    row = trace_export.list_traces(conn)["traces"][0]
    assert row["analysis_id"] == second.analysis_id
    assert row["started"] == stored["t_start"]
    span = datetime.fromisoformat(stored["t_end"]) - datetime.fromisoformat(stored["t_start"])
    assert row["latency_ms"] == round(span.total_seconds() * 1000)
    assert isinstance(row["latency_ms"], int)

    # a known span: 7.882 s
    stored["t_start"] = "2026-11-29T19:02:19.630+00:00"
    stored["t_end"] = "2026-11-29T19:02:27.512+00:00"
    conn.execute(
        "UPDATE traces SET trace_json = ? WHERE analysis_id = ?",
        (json.dumps(stored), second.analysis_id),
    )
    # no end time (and, for the older run, no start time either) -> no latency
    old = json.loads(
        conn.execute(
            "SELECT trace_json FROM traces WHERE analysis_id = ?", (first.analysis_id,)
        ).fetchone()[0]
    )
    old.pop("t_end")
    conn.execute(
        "UPDATE traces SET trace_json = ? WHERE analysis_id = ?",
        (json.dumps(old), first.analysis_id),
    )
    conn.commit()
    rows = {r["analysis_id"]: r for r in trace_export.list_traces(conn)["traces"]}
    assert rows[second.analysis_id]["latency_ms"] == 7882
    assert rows[second.analysis_id]["started"] == "2026-11-29T19:02:19.630+00:00"
    assert rows[first.analysis_id]["latency_ms"] is None
    assert rows[first.analysis_id]["started"] == old["t_start"]
    old.pop("t_start")
    old["t_end"] = "garbage"
    conn.execute(
        "UPDATE traces SET trace_json = ? WHERE analysis_id = ?",
        (json.dumps(old), first.analysis_id),
    )
    conn.commit()
    rows = {r["analysis_id"]: r for r in trace_export.list_traces(conn)["traces"]}
    assert rows[first.analysis_id]["started"] is None
    assert rows[first.analysis_id]["latency_ms"] is None


def test_list_traces_caps_and_counts(tmp_path):
    _, _, conn = _two_runs(tmp_path)
    out = trace_export.list_traces(conn, limit=1)
    assert len(out["traces"]) == 1 and out["count"] == 2


def test_list_traces_skips_corrupt_rows(tmp_path):
    first, second, conn = _two_runs(tmp_path)
    conn.execute("UPDATE traces SET trace_json = '{' WHERE analysis_id = ?", (first.analysis_id,))
    conn.commit()
    out = trace_export.list_traces(conn)
    ids = [r["analysis_id"] for r in out["traces"]]
    assert ids == [second.analysis_id]


def test_list_traces_scrubs_the_endpoint(tmp_path):
    first, _, conn = _two_runs(tmp_path)
    conn.execute(
        "UPDATE analyses SET question = ? WHERE analysis_id = ?",
        (f"why {BASE} and {HOST}?", first.analysis_id),
    )
    conn.commit()
    text = json.dumps(trace_export.list_traces(conn))
    assert BASE not in text and HOST not in text and "<model-endpoint>" in text

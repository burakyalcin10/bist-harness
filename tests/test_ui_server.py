"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The local UI server: real server on port 0, a background thread, ``http.client``.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import re
import sqlite3
import subprocess
import threading
import time

import pytest

from bist_harness import demo
from bist_harness.config import REPO_ROOT
from bist_harness.finetune import questions as fq
from bist_harness.finetune.teacher import TeacherClient
from bist_harness.harness import session
from bist_harness.storage import db
from bist_harness.ui import __main__ as ui_main
from bist_harness.ui import jobs, server

from .test_demo import snapshot_verifies, synthetic  # noqa: F401
from .test_finetune_build import TODAY_RANGE
from .test_offline import no_network  # noqa: F401  (fixture)
from .test_ui_english import NODE as _NODE

TODAY = "2024-06-28"


def _analysis(outcome: str = "WATCH") -> session.Analysis:
    a = session.Analysis(
        analysis_id="a1",
        question="q",
        created_at="t",
        model="m",
        snapshot_id="s",
        adjustments_id="j",
    )
    a.outcome = outcome
    return a


def _fake_run(question, observer):
    observer("state", session.StateRecord("START", "RAN", {"scenario": "SECTOR_LAGGARD"}))
    return _analysis()


@pytest.fixture(autouse=True)
def _simple_view(request, monkeypatch):
    if request.node.name == "test_end_to_end_offline":
        return  # the real view is wanted there
    monkeypatch.setattr(
        jobs.view,
        "build_view",
        lambda a, *, today, review=None, data_until=None: {
            "id": a.analysis_id,
            "question": a.question,
        },
    )


class Live:
    """A running server and a tiny client."""

    def __init__(
        self,
        runner,
        *,
        probe=lambda: "ready",
        store=None,
        models=None,
        lock_model=False,
        today=TODAY,
    ):
        self.runner = runner
        self.srv = server.make_server(
            runner=runner,
            model_label="m:1",
            today=today,
            constrained_tools=False,
            model_probe=probe,
            store=store or (lambda: pytest.fail("store not expected")),
            port=0,
            models=models,
            lock_model=lock_model,
        )
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)
        self.thread.start()

    def request(self, method, path, body=None, headers=None, *, raw=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if host is not None:
            h["Host"] = host
        data = raw
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=h)
        resp = conn.getresponse()
        payload = resp.read()
        out = (resp.status, dict(resp.getheaders()), payload)
        conn.close()
        return out

    def json(self, method, path, body=None, **kw):
        status, _, payload = self.request(method, path, body, **kw)
        return status, json.loads(payload.decode("utf-8")) if payload else None

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def live():
    made = []

    def make(run=_fake_run, **kw):
        today = kw.pop("today", TODAY)
        runner = jobs.JobRunner(run, today=today)
        item = Live(runner, today=today, **kw)
        made.append(item)
        return item

    yield make
    for item in made:
        item.close()


def _stream(lv, job_id):
    conn = http.client.HTTPConnection("127.0.0.1", lv.port, timeout=10)
    conn.request("GET", f"/api/stream?job={job_id}")
    resp = conn.getresponse()
    body = resp.read().decode("utf-8")
    conn.close()
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    return resp, events


def _env_url() -> str | None:
    env = REPO_ROOT / ".env"
    if not env.is_file():
        return None
    for line in env.read_text(encoding="utf-8").splitlines():
        if line.startswith("BIST_LLM_BASE_URL="):
            return line.split("=", 1)[1].strip().strip("'\"") or None
    return None


def test_status_has_no_address(live):
    lv = live()
    status, _, payload = lv.request("GET", "/api/status")
    text = payload.decode("utf-8")
    assert status == 200
    assert "://" not in text
    assert not re.search(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", text)
    url = _env_url()
    if url:
        assert url not in text
    data = json.loads(text)
    assert data["model_state"] == "ready"
    assert data["model"] == "m:1"
    assert data["today"] == TODAY
    assert data["band"] == "Reference date 28 June 2024"
    assert "data_until_tr" not in data
    assert len(data["chips"]) == 7
    assert data["busy"] is False
    assert data["constrained_tools"] is False


def test_status_does_not_block_when_model_is_down(live):
    calls = []

    def probe():
        calls.append(1)
        time.sleep(0.1)
        return "down"

    lv = live(probe=probe)
    start = time.monotonic()
    for _ in range(2):
        _, data = lv.json("GET", "/api/status")
        assert data["model_state"] == "down"
    assert time.monotonic() - start < 3
    assert len(calls) == 1


def test_probe_exception_is_down(live):
    def probe():
        raise RuntimeError("boom")

    _, data = live(probe=probe).json("GET", "/api/status")
    assert data["model_state"] == "down"


def test_review_and_replay_409_while_running(live):
    release = threading.Event()

    def slow(question, observer):
        release.wait(5)
        return _analysis()

    lv = live(run=slow)
    status, _ = lv.json("POST", "/api/ask", {"question": "soru"})
    assert status == 202
    try:
        for path, body in (
            ("/api/review", {"analysis_id": "a1", "verdict": "ACCEPT", "reason": "x"}),
            ("/api/replay", {"analysis_id": "a1"}),
        ):
            status, data = lv.json("POST", path, body)
            assert status == 409 and data == {"error": "busy"}
    finally:
        release.set()


def test_second_ask_while_busy_is_409(live):
    release = threading.Event()

    def slow(question, observer):
        release.wait(5)
        return _analysis()

    lv = live(run=slow)
    first, _ = lv.json("POST", "/api/ask", {"question": "bir"})
    second, data = lv.json("POST", "/api/ask", {"question": "iki"})
    release.set()
    assert (first, second) == (202, 409)
    assert data["error"] == "busy"


def test_ask_validation(live):
    lv = live()
    for bad in (
        {"question": ""},
        {"question": "   "},
        {"question": 5},
        {},
        {"question": "x" * (server.MAX_QUESTION + 1)},
    ):
        assert lv.json("POST", "/api/ask", bad)[0] == 400, bad
    json_type = {"Content-Type": "application/json"}
    assert lv.request("POST", "/api/ask", raw=b"{nope", headers=json_type)[0] == 400
    assert lv.request("POST", "/api/ask", raw=b"[1]", headers=json_type)[0] == 400
    text_type = {"Content-Type": "text/plain"}
    assert lv.request("POST", "/api/ask", raw=b'{"question": "x"}', headers=text_type)[0] == 415
    assert lv.request("POST", "/api/ask", raw=b'{"question": "x"}')[0] == 415
    big = b'{"question": "' + b"x" * 17000 + b'"}'
    assert lv.request("POST", "/api/ask", raw=big, headers=json_type)[0] == 413
    assert lv.json("POST", "/api/ask", {"question": "x" * server.MAX_QUESTION})[0] == 202


def test_a_long_multi_part_question_is_accepted(live):
    # a question with several numbered parts (periods, metrics, a comparison) runs past 500 characters
    lv = live()
    assert server.MAX_QUESTION >= 1500
    assert lv.json("POST", "/api/ask", {"question": "x" * 1500})[0] == 202


def test_a_turkish_question_at_the_limit_fits_the_body_limit(live):
    # json.dumps escapes each non-ASCII letter to six bytes: the longest question must still pass MAX_BODY
    lv = live()
    assert lv.json("POST", "/api/ask", {"question": "ş" * server.MAX_QUESTION})[0] == 202


def test_the_page_states_the_server_question_limit():
    static = REPO_ROOT / "src" / "bist_harness" / "ui" / "static"
    page = (static / "index.html").read_text(encoding="utf-8")
    box = re.search(r'<input id="q"[^>]*>', page).group(0)
    assert f'maxlength="{server.MAX_QUESTION}"' in box
    script = (static / "app.js").read_text(encoding="utf-8")
    assert f"at most {server.MAX_QUESTION} characters" in script


def _echo(question, observer):
    a = _analysis()
    a.question = question
    return a


def test_ask_with_turkish_and_markup_roundtrips(live):
    question = 'İş "Bankası" <script>'
    lv = live(run=_echo)
    status, data = lv.json("POST", "/api/ask", {"question": question})
    assert status == 202
    resp, events = _stream(lv, data["job_id"])
    assert resp.getheader("Content-Type") == "text/event-stream; charset=utf-8"
    assert events[-1]["type"] == "done"
    assert events[-1]["view"]["question"] == question


def test_stream_sends_events_then_done(live):
    lv = live()
    _, data = lv.json("POST", "/api/ask", {"question": "soru"})
    _, events = _stream(lv, data["job_id"])
    assert [e["type"] for e in events] == ["state", "done"]
    _, again = _stream(lv, data["job_id"])  # a late subscriber gets everything
    assert again == events
    assert lv.request("GET", "/api/stream?job=nope")[0] == 404
    assert lv.request("GET", "/api/stream")[0] == 404


def test_host_and_origin_checks(live):
    lv = live()
    assert lv.request("GET", "/api/status", host="evil.example:80")[0] == 421
    assert lv.request("GET", "/api/status", host=f"localhost:{lv.port}")[0] == 200
    assert lv.request("GET", "/api/status", host=f"127.0.0.1:{lv.port}")[0] == 200
    assert lv.request("GET", "/api/status", host="127.0.0.1:1")[0] == 421
    evil = {"Origin": "http://evil.example"}
    assert lv.request("POST", "/api/ask", {"question": "x"}, headers=evil)[0] == 403
    own = {"Origin": f"http://127.0.0.1:{lv.port}"}
    assert lv.request("POST", "/api/ask", {"question": "x"}, headers=own)[0] == 202


def test_static_traversal_404(live):
    lv = live()
    for path in (
        "/static/../server.py",
        "/static/%2e%2e/server.py",
        "/static/..%2fserver.py",
        "/static/fonts/../../server.py",
        "/static/nope.js",
        "/static/fonts",
        "/static/index.py",
        "/nope",
        "/api/nope",
    ):
        assert lv.request("GET", path)[0] == 404, path


CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; font-src 'self'; frame-ancestors 'none'"
)


def test_security_headers(live):
    lv = live()
    for path in ("/", "/api/status", "/nope", "/static/app.css"):
        _, headers, _ = lv.request("GET", path)
        assert headers["Content-Security-Policy"] == CSP
        assert headers["X-Content-Type-Options"] == "nosniff"
    assert lv.request("GET", "/api/status")[1]["Cache-Control"] == "no-store"


def test_static_types(live):
    lv = live()
    expect = {
        "/": "text/html; charset=utf-8",
        "/static/app.css": "text/css; charset=utf-8",
        "/static/app.js": "text/javascript; charset=utf-8",
        "/static/charts.js": "text/javascript; charset=utf-8",
        "/static/fonts/Tektur-latin.woff2": "font/woff2",
        "/static/fonts/OFL-Tektur.txt": "text/plain; charset=utf-8",
    }
    for path, ctype in expect.items():
        status, headers, _ = lv.request("GET", path)
        assert status == 200, path
        assert headers["Content-Type"] == ctype


def test_port_in_use_raises(live):
    lv = live()
    with pytest.raises(OSError):
        server.make_server(
            runner=lv.runner,
            model_label="m",
            today=TODAY,
            constrained_tools=False,
            model_probe=lambda: "ready",
            store=lambda: None,
            port=lv.port,
        )


def test_binds_loopback_only(live):
    assert live().srv.server_address[0] == "127.0.0.1"


def test_replay_skipped_for_model_unavailable(live, tmp_path):
    with synthetic(tmp_path):
        conn = db.connect(session._store_path())
        session.save(_analysis("MODEL_UNAVAILABLE"), conn)
        conn.close()
        lv = live(store=lambda: db.connect(session._store_path()))
        status, data = lv.json("POST", "/api/replay", {"analysis_id": "a1"})
    assert (status, data) == (200, {"status": "SKIPPED"})


def test_replay_exception_is_error_status(live, tmp_path, monkeypatch):
    with synthetic(tmp_path):
        conn = db.connect(session._store_path())
        a = _analysis()
        a.tool_calls.append(session.ToolCallRecord(1, "S", "t", {}, {}, "r", allowed=True))
        session.save(a, conn)
        conn.close()

        def boom(analysis):
            raise RuntimeError("down at http://10.1.2.3:11434 now")

        monkeypatch.setattr(server.replay, "replay", boom)
        lv = live(store=lambda: db.connect(session._store_path()))
        status, data = lv.json("POST", "/api/replay", {"analysis_id": "a1"})
    assert status == 200 and data["status"] == "ERROR"
    assert "10.1.2.3" not in data["message"]
    assert data["message"] == "The replay could not be run."
    assert data["detail"].startswith("RuntimeError: down at ")
    assert "10.1.2.3" not in data["detail"]


def test_replay_mismatch_is_shown_in_turkish(live, tmp_path, monkeypatch):
    with synthetic(tmp_path):
        conn = db.connect(session._store_path())
        a = _analysis()
        a.tool_calls.append(session.ToolCallRecord(1, "S", "t", {}, {}, "r", allowed=True))
        session.save(a, conn)
        conn.close()

        def mismatch(analysis):
            return server.replay.ReplayResult(
                analysis_id=analysis.analysis_id,
                status="MISMATCH",
                snapshot_id="s",
                current_snapshot_id="s",
                today=None,
                replayed=2,
                snapshot_problems=[
                    "AKBNK: content changed",
                    "kap_layer: not sealed",
                    "XU100: file missing",
                    "odd",
                ],
                differences=[
                    server.replay.Difference(1, "get_stock_history", "r", "q", "changed output"),
                    server.replay.Difference(2, "new_tool", "r", None, "tool failed: boom"),
                ],
            )

        monkeypatch.setattr(server.replay, "replay", mismatch)
        lv = live(store=lambda: db.connect(session._store_path()))
        status, data = lv.json("POST", "/api/replay", {"analysis_id": "a1"})
    assert status == 200 and data["status"] == "MISMATCH"
    assert [d["tool_tr"] for d in data["differences"]] == ["Stock price", "new_tool"]
    assert data["snapshot_problems_tr"] == [
        "The content of file AKBNK changed in the snapshot.",
        "File kap_layer is not sealed in the snapshot.",
        "File XU100 is missing from the snapshot.",
        "Snapshot check (tool text): odd",
    ]


def test_review_validation_and_unknown(live, tmp_path):
    with synthetic(tmp_path):
        lv = live(store=lambda: db.connect(session._store_path()))
        ok = {"analysis_id": "zzz", "verdict": "ACCEPT", "reason": "iyi"}
        assert lv.json("POST", "/api/review", ok)[0] == 404
        assert lv.json("POST", "/api/review", {**ok, "reason": "  "})[0] == 400
        assert lv.json("POST", "/api/review", {**ok, "verdict": "MAYBE"})[0] == 400
        assert lv.json("POST", "/api/review", {"verdict": "ACCEPT", "reason": "x"})[0] == 400
        assert lv.json("POST", "/api/replay", {"analysis_id": "zzz"})[0] == 404
        assert lv.json("POST", "/api/replay", {})[0] == 400


def test_database_busy_is_503(live):
    def store():
        raise sqlite3.OperationalError("database is locked")

    lv = live(store=store)
    body = {"analysis_id": "a", "verdict": "ACCEPT", "reason": "x"}
    status, data = lv.json("POST", "/api/review", body)
    assert status == 503
    assert data["message"] == "The database is busy, try again shortly."


def test_end_to_end_offline(live, tmp_path, no_network, snapshot_verifies):  # noqa: F811
    with synthetic(tmp_path):
        q = next(
            x for x in fq.generate(4, today_range=TODAY_RANGE) if x.family == "sector_laggard_dated"
        )
        teacher = TeacherClient(q.gold, question_id=q.question_id)

        def run(question, observer):
            conn = db.connect(session._store_path())
            try:
                return demo.run_question(
                    question,
                    client=teacher,
                    conn=conn,
                    call_tool=demo.run_eval._server_call_tool,
                    today=q.today,
                    observer=observer,
                )
            finally:
                conn.close()

        lv = live(run=run, today=q.today, store=lambda: db.connect(session._store_path()))
        status, data = lv.json("POST", "/api/ask", {"question": q.text})
        assert status == 202
        _, events = _stream(lv, data["job_id"])
        assert events[-1]["type"] == "done", events[-1]
        view = events[-1]["view"]
        assert "sector_bars" in json.dumps(view)
        aid = view["analysis_id"]
        body = {"analysis_id": aid, "verdict": "ACCEPT", "reason": "tamam"}
        status, data = lv.json("POST", "/api/review", body)
        assert status == 200
        assert data["verdict_tr"] == "Accepted"
        assert list(data["log"]) == list(demo.LOG_FIELDS)
        assert data["log"]["human_review_result"] == "ACCEPT"
        status, data = lv.json("POST", "/api/replay", {"analysis_id": aid})
        assert status == 200 and data["status"] == "MATCH", data


def test_ui_job_marks_the_surface_as_ui(monkeypatch, tmp_path):
    monkeypatch.setenv("BIST_LLM_BASE_URL", "https://gateway.example.test")
    monkeypatch.setenv("BIST_LLM_API", "openai")
    monkeypatch.setattr(session, "_store_path", lambda: tmp_path / "store.sqlite")
    seen = {}
    monkeypatch.setattr(ui_main, "make_server", lambda **kw: seen.update(kw) or _FakeServer())
    kwargs = {}
    monkeypatch.setattr(demo, "run_question", lambda q, **kw: kwargs.update(kw, question=q))
    assert ui_main.main(["--no-browser"]) == 0
    seen["runner"]._run("a question", lambda *a: None)
    assert kwargs["surface"] == "ui" and kwargs["question"] == "a question"


def test_main_rejects_bad_today():
    assert ui_main.main(["--today", "28-06-2024"]) == 2
    assert ui_main.main(["--today", "2024-13-40"]) == 2


class _FakeServer:
    server_address = ("127.0.0.1", 8765)

    def serve_forever(self):
        raise KeyboardInterrupt

    def server_close(self):
        pass


def test_main_prints_no_address(monkeypatch, capsys):
    monkeypatch.setenv("BIST_LLM_BASE_URL", "http://10.9.8.7:11434")
    opened = []
    monkeypatch.setattr(ui_main, "make_server", lambda **kw: _FakeServer())
    monkeypatch.setattr(ui_main.webbrowser, "open", lambda url: opened.append(url))
    assert ui_main.main(["--today", TODAY]) == 0
    out = capsys.readouterr()
    assert "http://127.0.0.1:8765/" in out.out
    assert TODAY in out.out
    assert "10.9.8.7" not in out.out + out.err
    assert opened == ["http://127.0.0.1:8765/"]
    opened.clear()
    assert ui_main.main(["--no-browser"]) == 0
    assert opened == []


def test_probe_states():
    class Fake:
        def __init__(self, names=None, exc=None):
            self.names, self.exc = names, exc

        def list_models(self):
            if self.exc:
                raise self.exc
            return self.names

    probe = ui_main.make_probe
    assert probe(Fake(["m:1", "x"]), "m:1", "ollama")() == "ready"
    assert probe(Fake(["x"]), "m:1", "ollama")() == "missing"
    assert probe(Fake(exc=OSError("no")), "m:1", "ollama")() == "down"
    # The OpenAI-compatible route is probed too (the gateway passes /v1/models, K-083).
    assert probe(Fake(["m:1"]), "m:1", "openai")() == "ready"
    assert probe(Fake(["x"]), "m:1", "openai")() == "missing"
    assert probe(Fake(exc=OSError("no")), "m:1", "openai")() == "down"


def _raw(lv, data: bytes) -> bytes:
    import socket

    with socket.create_connection(("127.0.0.1", lv.port), timeout=5) as s:
        s.sendall(data)
        out = b""
        while chunk := s.recv(4096):
            out += chunk
    return out


@pytest.mark.parametrize(
    ("line", "code"), [(b"GET / HTTP/9.9", b" 505 "), (b"BAD LINE WITH FOUR WORDS", b" 400 ")]
)
def test_malformed_request_line_gets_error_and_one_log_line(live, capfd, line, code):
    lv = live()
    capfd.readouterr()
    out = _raw(lv, line + b"\r\nHost: x\r\n\r\n")
    assert out.startswith(b"HTTP/1.") and code in out.split(b"\r\n")[0]
    assert b"Content-Security-Policy" in out and b"nosniff" in out
    time.sleep(0.2)
    err = capfd.readouterr().err
    assert "Traceback" not in err and "AttributeError" not in err
    assert len([x for x in err.splitlines() if x.strip()]) == 1


def test_overlong_request_line_gets_414(live, capfd):
    out = _raw(live(), b"GET /" + b"a" * 70000 + b" HTTP/1.1\r\n\r\n")
    assert b" 414 " in out.split(b"\r\n")[0]
    assert "Traceback" not in capfd.readouterr().err


def test_unsupported_method_has_security_headers(live):
    lv = live()
    for method in ("PUT", "OPTIONS"):
        status, headers, _ = lv.request(method, "/api/status")
        assert status == 501
        assert headers["Content-Security-Policy"] == CSP
        assert headers["X-Content-Type-Options"] == "nosniff"


def test_deeply_nested_json_is_400(live):
    raw = b"[" * 8000 + b"]" * 8000
    status, _, _ = live().request(
        "POST", "/api/ask", raw=raw, headers={"Content-Type": "application/json"}
    )
    assert status == 400


def test_unexpected_exception_is_bare_500(live, monkeypatch):
    def boom(self):
        raise RuntimeError("secret http://10.1.1.1")

    monkeypatch.setattr(server._Handler, "_status", boom)
    status, _, payload = live().request("GET", "/api/status")
    assert status == 500 and b"secret" not in payload and b"10.1.1.1" not in payload


def test_stalled_body_times_out(live):
    import socket

    assert server._Handler.timeout == 30
    lv = live()
    with socket.create_connection(("127.0.0.1", lv.port), timeout=5) as s:
        s.sendall(
            b"POST /api/ask HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
            b"Content-Type: application/json\r\nContent-Length: 50\r\n\r\n{" % lv.port
        )  # only part of the body; the timeout itself is checked by the attribute


def test_stream_with_bad_host_is_421(live):
    assert live().request("GET", "/api/stream?job=x", host="evil.example")[0] == 421


def test_main_builds_a_two_source_model_choice(monkeypatch):
    monkeypatch.setenv("BIST_LLM_BASE_URL", "https://gateway.test")
    monkeypatch.setenv("BIST_LLM_API", "openai")
    seen = {}

    def fake_make_server(**kw):
        seen.update(kw)
        return _FakeServer()

    monkeypatch.setattr(ui_main, "make_server", fake_make_server)
    assert ui_main.main(["--no-browser", "--model", "bist-r16-e2"]) == 0
    choice = seen["models"]
    assert choice.current() == ("remote", "bist-r16-e2")
    assert choice.source_label("remote") == "Remote machine"
    assert choice.source_label("local") == "This computer"
    client = choice.client()
    assert (client.model, client.api) == ("bist-r16-e2", "openai")


def test_main_rejects_bad_port():
    assert ui_main.main(["--port", "70000"]) == 2
    assert ui_main.main(["--port", "-1"]) == 2


def _view_with_steps(a, *, today, review=None, data_until=None):
    steps = [
        {"n": n, "status": "done", "detail": "", "tools": [], "labels": []} for n in range(1, 8)
    ]
    steps.append(
        {"n": 8, "status": "waiting", "detail": "Waiting for you", "tools": [], "labels": []}
    )
    return {"analysis_id": a.analysis_id, "reviewable": True, "steps": steps}


def test_done_event_carries_the_latest_review(live, monkeypatch):
    monkeypatch.setattr(jobs.view, "build_view", _view_with_steps)
    seen = []

    def latest(analysis_id, conn):
        seen.append(analysis_id)
        return ("REJECT", "gerekçe") if len(seen) > 1 else None

    monkeypatch.setattr(server.review, "latest_review", latest)
    lv = live(store=lambda: sqlite3.connect(":memory:"))
    _, data = lv.json("POST", "/api/ask", {"question": "soru"})
    _, first = _stream(lv, data["job_id"])
    assert first[-1]["view"]["steps"][7]["status"] == "waiting"
    _, again = _stream(lv, data["job_id"])  # e.g. a page refresh after a saved decision
    step8 = again[-1]["view"]["steps"][7]
    assert step8["status"] == "reviewed" and step8["detail"] == "Rejected"
    assert seen == ["a1", "a1"]
    # the buffered event itself is not changed
    assert lv.runner.events(data["job_id"], 0, timeout=0)[-1]["view"]["steps"][7]["status"] == (
        "waiting"
    )


def test_done_event_survives_a_busy_store(live, monkeypatch):
    monkeypatch.setattr(jobs.view, "build_view", _view_with_steps)

    def locked():
        raise sqlite3.OperationalError("database is locked")

    lv = live(store=locked)
    _, data = lv.json("POST", "/api/ask", {"question": "soru"})
    _, events = _stream(lv, data["job_id"])
    assert events[-1]["type"] == "done"
    assert events[-1]["view"]["steps"][7]["status"] == "waiting"


# --- model picker -------------------------------------------------------------------------


def _model_choice(local_down=False):
    from bist_harness.ui import models

    class Fake:
        def __init__(self, base_url, model, *, timeout_s, api):
            self.base_url, self.model = base_url, model

        def list_models(self):
            if self.base_url.startswith("http://127.0.0.1"):
                if local_down:
                    raise OSError("down")
                return ["wsp-defect-w2"]
            return ["m:1", "bist-base-9b:latest"]

    sources = [
        models.Source("remote", "Remote machine", "https://gateway.test", "openai"),
        models.Source("local", "This computer", "http://127.0.0.1:11434", "ollama"),
    ]
    return models.ModelChoice(sources, "remote", "m:1", client_factory=Fake)


def test_models_listing_has_no_address(live):
    lv = live(models=_model_choice())
    status, data = lv.json("GET", "/api/models")
    assert status == 200
    assert data["current"] == {"source": "remote", "model": "m:1"}
    assert [s["id"] for s in data["sources"]] == ["remote", "local"]
    assert data["sources"][1]["models"] == ["wsp-defect-w2"]
    text = json.dumps(data)
    assert "://" not in text and "gateway.test" not in text and "127.0.0.1" not in text


def test_select_model_switches_status(live):
    lv = live(models=_model_choice())
    status, data = lv.json("POST", "/api/model", {"source": "local", "model": "wsp-defect-w2"})
    assert status == 200
    assert data["current"] == {"source": "local", "model": "wsp-defect-w2"}
    _, st = lv.json("GET", "/api/status")
    assert st["model"] == "wsp-defect-w2"
    assert st["source_label"] == "This computer"
    assert st["model_state"] == "ready"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"source": "remote", "model": "nope"}, "unknown_model"),
        ({"source": "elsewhere", "model": "m:1"}, "unknown_source"),
        ({"source": "remote"}, "bad_model"),
        ({"source": 1, "model": "m:1"}, "bad_model"),
    ],
)
def test_select_model_validation(live, body, code):
    lv = live(models=_model_choice())
    status, data = lv.json("POST", "/api/model", body)
    assert status == 400 and data["error"] == code
    assert lv.json("GET", "/api/status")[1]["model"] == "m:1"


def test_select_model_on_down_source_is_rejected(live):
    lv = live(models=_model_choice(local_down=True))
    status, data = lv.json("POST", "/api/model", {"source": "local", "model": "wsp-defect-w2"})
    assert status == 400 and data["error"] == "source_down"


def test_select_model_while_busy_is_409(live):
    release = threading.Event()

    def slow(question, observer):
        release.wait(5)
        return _analysis()

    lv = live(run=slow, models=_model_choice())
    assert lv.json("POST", "/api/ask", {"question": "x"})[0] == 202
    status, data = lv.json("POST", "/api/model", {"source": "local", "model": "wsp-defect-w2"})
    release.set()
    assert status == 409 and data["error"] == "busy"


def test_models_endpoint_without_a_choice_is_404(live):
    lv = live()
    assert lv.json("GET", "/api/models")[0] == 404


def test_the_band_data_end_is_the_last_stock_price_date_not_the_index_date(monkeypatch):
    from bist_harness.data import snapshot

    series = (
        snapshot.SeriesInfo("THYAO", 10, "2020-01-02", "2026-11-13", "x"),
        snapshot.SeriesInfo("AKBNK", 10, "2020-01-02", "2026-11-12", "x"),
        snapshot.SeriesInfo("XU100", 10, "2020-01-02", "2026-11-16", "x"),
        snapshot.SeriesInfo("XBANK", 10, "2020-01-02", "2026-11-16", "x"),
    )
    manifest = snapshot.Manifest("snap", "t", "src", "2020-01-01", series)
    monkeypatch.setattr(snapshot, "load_manifest", lambda *a, **k: manifest)
    assert ui_main._last_price_date() == "2026-11-13"


# --- GET /api/series ---------------------------------------------------------------------------
def _stored_price_analysis(conn, today="2024-06-28"):
    a = _analysis()
    a.intent = {"scenario": "PRICE_SUMMARY", "language": "en", "ticker": "THYAO"}
    a.today = today
    args = {"ticker": "THYAO", "start": "2024-01-02", "end": "2024-12-31"}
    session.record_call(
        a, state="X", tool="get_stock_history", arguments=args, output={**args, "result_id": "r1"}
    )
    session.save(a, conn)
    return a


def test_series_endpoint_serves_the_stored_analysis(live, tmp_path, monkeypatch):
    from bist_harness.ui import series

    from .synth import ohlcv

    monkeypatch.setattr(series, "_history", lambda symbol: ohlcv(1500, seed=3))
    monkeypatch.setattr(series, "_snapshot_id", lambda: "snap-x")
    with synthetic(tmp_path):
        conn = db.connect(session._store_path())
        _stored_price_analysis(conn)
        conn.close()
        lv = live(store=lambda: db.connect(session._store_path()))
        status, headers, body = lv.request("GET", "/api/series?analysis=a1")
        data = json.loads(body)
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert headers["Content-Security-Policy"] == CSP
    assert data["provenance"] == "Data: price snapshot s (analysis; chart drawn from snap-x)"
    assert data["last_date"] <= TODAY and data["last_date"] <= "2024-06-28"  # analysis.today caps
    assert data["shown_points"] <= 600


def test_series_endpoint_unknown_and_missing_analysis_is_404(live, tmp_path):
    with synthetic(tmp_path):
        lv = live(store=lambda: db.connect(session._store_path()))
        assert lv.request("GET", "/api/series?analysis=AN-nope")[0] == 404
        assert lv.request("GET", "/api/series")[0] == 404


def test_series_endpoint_checks_host_and_ignores_free_parameters(live, tmp_path, monkeypatch):
    from bist_harness.ui import series

    from .synth import ohlcv

    seen = []
    monkeypatch.setattr(series, "_history", lambda s: seen.append(s) or ohlcv(1500, seed=3))
    monkeypatch.setattr(series, "_snapshot_id", lambda: "snap-x")
    with synthetic(tmp_path):
        conn = db.connect(session._store_path())
        _stored_price_analysis(conn)
        conn.close()
        lv = live(store=lambda: db.connect(session._store_path()))
        assert lv.request("GET", "/api/series?analysis=a1", host="evil.example:80")[0] == 421
        assert (
            lv.request("GET", "/api/series?analysis=a1", headers={"Origin": "http://evil.example"})[
                0
            ]
            == 403
        )
        status, data = lv.json("GET", "/api/series?analysis=a1&ticker=AKBNK&end=2030-01-01")
    assert status == 200 and set(seen) == {"THYAO"}
    assert data["ticker"] == "THYAO" and data["last_date"] <= "2024-06-28"


def test_series_endpoint_without_a_price_chart_is_null(live, tmp_path):
    with synthetic(tmp_path):
        conn = db.connect(session._store_path())
        a = _analysis()
        a.intent = {"scenario": "MACRO_CONTEXT", "language": "en"}
        session.save(a, conn)
        conn.close()
        lv = live(store=lambda: db.connect(session._store_path()))
        status, data = lv.json("GET", "/api/series?analysis=a1")
    assert (status, data) == (200, None)


# --- demo label, wrong-model guard, model lock -------------------------------------------
def test_status_has_the_demo_label_from_2025_on(live):
    _, old = live(today="2024-12-31").json("GET", "/api/status")
    assert old["demo_label"] is None
    _, new = live(today="2026-11-28").json("GET", "/api/status")
    assert new["demo_label"] == "Descriptive demonstration, not the pre-registered test result"
    _, edge = live(today="2025-01-01").json("GET", "/api/status")
    assert edge["demo_label"]


def test_status_says_whether_the_selected_model_is_the_delivered_one(live):
    from bist_harness.harness import model_card

    _, data = live().json("GET", "/api/status")
    assert data["model"] == "m:1" and data["delivered"] is False
    choice = _model_choice()
    choice.select("remote", "bist-base-9b:latest")
    _, other = live(models=choice).json("GET", "/api/status")
    assert other["delivered"] is False
    assert model_card.DEPLOYED_TAG == "bist-r16-e2"


def test_the_delivered_tag_is_delivered_with_or_without_latest(live):
    from bist_harness.harness import model_card

    srv_cls = server.UIServer
    for tag in (model_card.DEPLOYED_TAG, model_card.DEPLOYED_TAG + ":latest"):
        fake = type("S", (), {"model_label": tag})()
        assert srv_cls.delivered(fake) is True


def test_a_locked_model_cannot_be_switched(live):
    lv = live(models=_model_choice(), lock_model=True)
    status, data = lv.json("POST", "/api/model", {"source": "local", "model": "wsp-defect-w2"})
    assert status == 409 and data == {"error": "model_locked"}
    _, st = lv.json("GET", "/api/status")
    assert st["model"] == "m:1" and st["model_locked"] is True
    assert live().json("GET", "/api/status")[1]["model_locked"] is False


@pytest.mark.parametrize(("flags", "locked"), [([], False), (["--lock-model"], True)])
def test_main_passes_the_lock_model_flag(monkeypatch, flags, locked):
    monkeypatch.setenv("BIST_LLM_BASE_URL", "https://gateway.test")
    seen = {}

    def fake_make_server(**kw):
        seen.update(kw)
        return _FakeServer()

    monkeypatch.setattr(ui_main, "make_server", fake_make_server)
    assert ui_main.main(["--no-browser", "--model", "bist-r16-e2", *flags]) == 0
    assert seen["lock_model"] is locked


# --- the read-only Benchmark page ------------------------------------------------------------
def _benchmark_file(tmp_path, monkeypatch):
    from bist_harness.eval import benchmark

    from .test_benchmark_report import _bench

    bench = _bench(tmp_path / "run")
    path = tmp_path / "benchmark.json"
    path.write_text(json.dumps(bench), encoding="utf-8")
    monkeypatch.setenv(benchmark.ENV, str(path))
    return bench


def _no_benchmark(lv, tmp_path, monkeypatch):
    monkeypatch.delenv("BIST_BENCHMARK", raising=False)
    lv.srv.runs_root = tmp_path / "empty-runs"


def test_benchmark_api_returns_latest_json(live, tmp_path, monkeypatch):
    bench = _benchmark_file(tmp_path, monkeypatch)
    status, data = live().json("GET", "/api/benchmark")
    assert status == 200 and data == bench


def test_benchmark_api_404_without_results(live, tmp_path, monkeypatch):
    lv = live()
    _no_benchmark(lv, tmp_path, monkeypatch)
    assert lv.json("GET", "/api/benchmark") == (404, {"error": "no_benchmark"})


def test_benchmark_page_renders_table_and_back_link(live, tmp_path, monkeypatch):
    _benchmark_file(tmp_path, monkeypatch)
    status, headers, body = live().request("GET", "/benchmark")
    page = body.decode("utf-8")
    assert status == 200 and headers["Content-Type"].startswith("text/html")
    assert "<table" in page and 'href="/"' in page and "Back to" in page
    # the inline style block is allowed by hash alone: no unsafe-inline, no scripts
    csp = headers["Content-Security-Policy"]
    style = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
    digest = base64.b64encode(hashlib.sha256(style.encode("utf-8")).digest()).decode()
    assert f"style-src 'sha256-{digest}'" in csp
    assert "unsafe-inline" not in csp and "script-src 'self'" in csp
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp


def test_benchmark_page_without_results_says_so(live, tmp_path, monkeypatch):
    lv = live()
    _no_benchmark(lv, tmp_path, monkeypatch)
    status, headers, body = lv.request("GET", "/benchmark")
    assert status == 200 and "No benchmark results yet." in body.decode("utf-8")
    assert "unsafe-inline" not in headers["Content-Security-Policy"]


@pytest.mark.parametrize(
    "shape",
    [
        {},
        {"title": "x", "groups": "not a list"},
        {"title": "x", "question_set": {"questions": 36}, "groups": [{"models": [{}]}]},
    ],
)
def test_benchmark_of_the_wrong_shape_is_no_results(live, tmp_path, monkeypatch, shape):
    path = tmp_path / "benchmark.json"
    path.write_text(json.dumps(shape), encoding="utf-8")
    monkeypatch.setenv("BIST_BENCHMARK", str(path))
    lv = live()
    assert lv.json("GET", "/api/benchmark") == (404, {"error": "no_benchmark"})
    status, headers, body = lv.request("GET", "/benchmark")
    page = body.decode("utf-8")
    assert status == 200 and "No benchmark results yet." in page
    assert "Error" not in page and "Traceback" not in page


def test_benchmark_works_with_locked_model(live, tmp_path, monkeypatch):
    _benchmark_file(tmp_path, monkeypatch)
    lv = live(models=_model_choice(), lock_model=True)
    before = lv.json("GET", "/api/status")[1]["model"]
    assert lv.request("GET", "/benchmark")[0] == 200
    assert lv.json("GET", "/api/benchmark")[0] == 200
    assert lv.json("GET", "/api/status")[1]["model"] == before


# --- trace page ---------------------------------------------------------------------------


def _traced_store(tmp_path, question=None):
    from .test_machine import TODAY as MTODAY
    from .test_machine import FakeTools, ScriptedClient, price_summary_script

    path = tmp_path / "t.sqlite"
    conn = db.connect(path)
    a = demo.run_question(
        "How did THYAO do from 2025-01-02 to 2025-06-30?",
        client=ScriptedClient(*price_summary_script()),
        conn=conn,
        call_tool=FakeTools(),
        today=MTODAY,
        surface="ui",
    )
    if question is not None:  # same stored run, a different stored question text
        conn.execute(
            "UPDATE analyses SET question = ? WHERE analysis_id = ?", (question, a.analysis_id)
        )
        conn.commit()
    conn.close()
    return path, a.analysis_id


def test_api_traces_lists_the_store(live, tmp_path):
    path, aid = _traced_store(tmp_path)
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", "/api/traces")
    assert status == 200 and data["count"] == 1
    row = data["traces"][0]
    assert row["analysis_id"] == aid and {"total", "surface", "model", "complete"} <= set(row)


def test_api_trace_detail_has_tokens(live, tmp_path):
    path, aid = _traced_store(tmp_path)
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", f"/api/trace?id={aid}")
    assert status == 200
    assert "totals" in data["tokens"] and data["surface"] == "ui"


def test_api_trace_bad_id_is_400(live):
    lv = live()
    for q in ("/api/trace?id=x", "/api/trace?id=AN-ZZ", "/api/trace"):
        status, data = lv.json("GET", q)
        assert status == 400 and data["error"] == "bad_id"


def test_api_trace_unknown_is_404(live, tmp_path):
    path, _ = _traced_store(tmp_path)
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", "/api/trace?id=AN-000000000000")
    assert status == 404 and data["error"] == "no_trace"


def test_api_trace_corrupt_is_404(live, tmp_path):
    path, aid = _traced_store(tmp_path)
    conn = db.connect(path)
    conn.execute("UPDATE traces SET trace_json = '{' WHERE analysis_id = ?", (aid,))
    conn.commit()
    conn.close()
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", f"/api/trace?id={aid}")
    assert status == 404 and data["error"] == "no_trace"


def test_trace_page_is_served(live):
    lv = live()
    status, headers, body = lv.request("GET", "/trace")
    text = body.decode("utf-8")
    assert status == 200 and "text/html" in headers["Content-Type"]
    assert "trace.js" in text and "trace.css" in text
    assert headers["Content-Security-Policy"] == server.CSP


def test_traces_db_busy_is_503(live):
    def store():
        raise sqlite3.OperationalError("database is locked")

    lv = live(store=store)
    assert lv.json("GET", "/api/traces")[0] == 503
    assert lv.json("GET", "/api/trace?id=AN-000000000000")[0] == 503


def test_trace_text_round_trips(live, tmp_path):
    q = "<b>THYAO</b> nasıl? </script>"
    path, _ = _traced_store(tmp_path, question=q)
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", "/api/traces")
    assert status == 200 and data["traces"][0]["question"] == q


@pytest.mark.parametrize("bad", ["[]", "5", '{"calls": 5}', '{"calls": [1]}'])
def test_api_trace_wrong_shape_is_404(live, tmp_path, bad):
    path, aid = _traced_store(tmp_path)
    conn = db.connect(path)
    conn.execute("UPDATE traces SET trace_json = ? WHERE analysis_id = ?", (bad, aid))
    conn.commit()
    conn.close()
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", f"/api/trace?id={aid}")
    assert status == 404 and data["error"] == "no_trace"
    assert lv.json("GET", "/api/traces")[0] == 200


def test_api_traces_without_a_traces_table_is_empty_and_read_only(live, tmp_path):
    path = tmp_path / "empty.sqlite"
    raw = sqlite3.connect(path)  # not db.connect: that creates the traces table itself
    raw.execute("CREATE TABLE analyses (analysis_id TEXT, created_at TEXT, question TEXT)")
    raw.commit()
    raw.close()
    lv = live(store=lambda: sqlite3.connect(path))
    status, data = lv.json("GET", "/api/traces")
    assert (status, data) == (200, {"count": 0, "traces": []})
    raw = sqlite3.connect(path)
    tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master")}
    raw.close()
    assert "traces" not in tables


# --- the trace page (static/trace.html, trace.js, trace.css) ---------------------------------
DISCLAIMER = "CSE-481 Engineering Economics — Educational use only. Not investment advice."


def _static(name: str) -> str:
    return (server.STATIC / name).read_text(encoding="utf-8")


def test_trace_page_assets_are_served(live):
    lv = live()
    for path, ctype in (
        ("/static/trace.js", "text/javascript; charset=utf-8"),
        ("/static/trace.css", "text/css; charset=utf-8"),
    ):
        status, headers, body = lv.request("GET", path)
        assert status == 200, path
        assert headers["Content-Type"] == ctype
        assert headers["Content-Security-Policy"] == server.CSP
        assert len(body) > 2000, path  # the real page, not a placeholder


def test_trace_js_never_writes_html():
    source = _static("trace.js")
    assert "textContent" in source and "createElement" in source
    for needle in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert needle not in source, needle
    assert "new Function" not in source
    assert not re.search(r"""setAttribute\(\s*["']style["']""", source)
    assert not re.search(r"""\bstyle\s*=\s*["']""", source)


def test_trace_html_has_no_inline_script_or_style():
    html = _static("trace.html")
    scripts = re.findall(r"<script\b[^>]*>", html, re.IGNORECASE)
    assert scripts and all("src=" in tag for tag in scripts)
    assert not re.search(r"<script\b[^>]*>\s*[^\s<]", html, re.IGNORECASE)  # no script body
    assert "<style" not in html.lower()
    assert not re.search(r"\sstyle\s*=", html, re.IGNORECASE)
    assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE)  # no inline handlers
    # the main page's tokens and font first, then the page's own rules
    assert html.index("/static/app.css") < html.index("/static/trace.css")
    assert '<html lang="en">' in html and 'href="/"' in html
    assert 'aria-live="polite"' in html


def test_index_links_the_trace_page():
    html = _static("index.html")
    bench = html.index('<a class="navlink" href="/benchmark">Benchmark</a>')
    trace = html.index('<a class="navlink" href="/trace">Trace</a>')
    assert trace > bench


def test_trace_files_carry_the_disclaimer():
    for name in ("trace.html", "trace.js", "trace.css"):
        assert DISCLAIMER in _static(name), name


def test_trace_js_uses_the_cli_wording_and_states():
    source = _static("trace.js")
    for text in (
        " runs",
        "No runs yet.",
        "No trace was stored for this analysis.",
        "Could not load the traces.",
        "Retry",
        "shared by ",
        "0 · harness tool",
        "some counts were not reported",
        "≥",
        "hashchange",
        "/api/traces",
        "/api/trace?id=",
        '"details"',  # long system prompts and outputs are collapsed
    ):
        assert text in source, text
    assert re.search(r"\^AN-\[0-9a-f\]\{12\}\$", source)  # the server's id pattern


def test_trace_js_has_the_runs_table_and_the_trace_view():
    source = _static("trace.js")
    for text in (
        # runs table: columns, sorting, search, source filter
        "Question", "Source", "Outcome", "Model", "Started", "Latency", "Tokens",
        "aria-sort", "aria-pressed",
        # trace view: node types, tabs, tree semantics, skipped steps
        '"LLM"', '"TOOL"', '"CHAIN"', '"harness"',
        '"Input"', '"Output"', '"Metadata"', '"Tokens"',
        '"treeitem"', "aria-selected", "aria-expanded", "aria-level",
        '"tab"', '"tabpanel"', "Show skipped steps",
        "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Enter",
    ):  # fmt: skip
        assert text in source, text
    html = _static("trace.html")
    assert 'type="search"' in html and "<table" in html and "← All runs" in html
    assert re.search(r"<label\b[^>]*>[\s\S]*?<input[^>]+id=\"search\"", html)  # labelled


def test_trace_css_marks_the_selected_node_and_draws_thin_bars():
    css = _static("trace.css")
    assert re.search(r'\[aria-selected="true"\][^{]*\{[^}]*var\(--petrol\)', css)
    assert ".wbar" in css and ".wdot" in css  # duration bar and tool point
    assert "monospace" in css
    assert "max-width: 959px" in css or "min-width: 960px" in css  # two panes from 960px


# The shape of AN-d55eab1e92ba (store, 29 Nov 2026), trimmed to what the tree reads.
_EV = "2026-11-29T19:02:"
_D55 = {
    "analysis_id": "AN-d55eab1e92ba",
    "trail": [
        {"state": s, "status": st, "detail": {}}
        for s, st in (
            ("START", "RAN"), ("SELECT_UNIVERSE", "RAN"), ("LOAD_MARKET_DATA", "RAN"),
            ("CHECK_DATA_QUALITY", "RAN"), ("CALCULATE_TECHNICALS", "RAN"),
            ("RUN_SECTOR_RELATIVE_ANALYSIS", "NOT_APPLICABLE"),
            ("RUN_PATTERN_AND_REVERSAL_ANALYSIS", "NOT_APPLICABLE"),
            ("LOAD_FUNDAMENTALS", "NOT_APPLICABLE"), ("LOAD_MACRO_CONTEXT", "NOT_APPLICABLE"),
            ("LOAD_NEWS_AND_SPEECH_CONTEXT", "NOT_APPLICABLE"), ("BUILD_EVIDENCE", "RAN"),
            ("PREVIEW_STRATEGIES", "NOT_APPLICABLE"), ("RUN_BACKTEST", "NOT_APPLICABLE"),
            ("RISK_GATE", "RAN"), ("GENERATE_EXPLANATION", "RAN"), ("HUMAN_REVIEW", "RAN"),
            ("LOG_AND_CLOSE", "RAN"),
        )
    ],
    "calls": [
        {"t_start": _EV + "19.632+00:00", "t_end": _EV + "20.576+00:00", "model": "m"},
        {"t_start": _EV + "20.596+00:00", "t_end": _EV + "22.427+00:00", "model": "m"},
        {"t_start": _EV + "22.598+00:00", "t_end": _EV + "24.604+00:00", "model": "m"},
        {"t_start": _EV + "24.735+00:00", "t_end": _EV + "27.498+00:00", "model": "m"},
    ],
    "tool_calls": [
        {"seq": q, "state": s, "tool": t, "source": src, "allowed": True, "t": _EV + tt}
        for q, s, t, src, tt in (
            (2, "LOAD_MARKET_DATA", "get_index_history", "model", "22.543+00:00"),
            (1, "LOAD_MARKET_DATA", "get_stock_history", "model", "22.521+00:00"),
            (3, "CHECK_DATA_QUALITY", "check_data_quality", "harness", "22.598+00:00"),
            (4, "CALCULATE_TECHNICALS", "calculate_indicators", "model", "24.653+00:00"),
            (5, "CALCULATE_TECHNICALS", "find_support_resistance", "model", "24.681+00:00"),
            (6, "BUILD_EVIDENCE", "build_evidence_bundle", "harness", "24.698+00:00"),
            (7, "RISK_GATE", "check_data_quality", "harness", "24.735+00:00"),
        )
    ],
    "timestamps": {
        "analysis_start": "2026-11-29T19:02:19+00:00",
        "trace_start": _EV + "19.630+00:00",
        "analysis_end": _EV + "27.512+00:00",
        "events": [
            {"kind": k, "t": _EV + t, "state": s}
            for k, t, s in (
                ("state", "20.581+00:00", "START"),
                ("state", "20.596+00:00", "SELECT_UNIVERSE"),
                ("call", "22.521+00:00", "LOAD_MARKET_DATA"),
                ("call", "22.543+00:00", "LOAD_MARKET_DATA"),
                ("state", "22.566+00:00", "LOAD_MARKET_DATA"),
                ("call", "22.598+00:00", "CHECK_DATA_QUALITY"),
                ("state", "22.598+00:00", "CHECK_DATA_QUALITY"),
                ("call", "24.653+00:00", "CALCULATE_TECHNICALS"),
                ("call", "24.681+00:00", "CALCULATE_TECHNICALS"),
                ("state", "24.682+00:00", "CALCULATE_TECHNICALS"),
                ("call", "24.698+00:00", "BUILD_EVIDENCE"),
                ("state", "24.698+00:00", "BUILD_EVIDENCE"),
                ("call", "24.735+00:00", "RISK_GATE"),
                ("state", "24.735+00:00", "RISK_GATE"),
                ("state", "27.498+00:00", "GENERATE_EXPLANATION"),
                ("state", "27.498+00:00", "HUMAN_REVIEW"),
                ("state", "27.498+00:00", "LOG_AND_CLOSE"),
            )
        ],
    },
    "tokens": {
        "calls": [
            {"n": 1, "state": "START", "prompt": 199, "completion": 43, "total": 242},
            {"n": 2, "state": "LOAD_MARKET_DATA", "prompt": 618, "completion": 138, "total": 756},
            {"n": 3, "state": "CALCULATE_TECHNICALS", "prompt": 735, "completion": 151,
             "total": 886},
            {"n": 4, "state": "GENERATE_EXPLANATION", "prompt": 467, "completion": 232,
             "total": 699},
        ],
        "tools": [],
        "totals": {"prompt": 2019, "completion": 564, "total": 2583, "calls": 4,
                   "complete": True},
    },
}  # fmt: skip


def _ms(stamp: str) -> int:
    from datetime import datetime

    return round(datetime.fromisoformat(stamp).timestamp() * 1000)


def _run_tree(tmp_path, data: dict, show_skipped: bool) -> dict:
    source = _static("trace.js")
    script = tmp_path / "tree.js"
    script.write_text(
        _js_function(source, "tms")
        + "\n"
        + _js_function(source, "isShownStatus")
        + "\n"
        + _js_function(source, "buildTree")
        + "\nconst data = "
        + json.dumps(data)
        + ";\nconst root = buildTree(data, "
        + ("true" if show_skipped else "false")
        + ");\n"
        + """
function slim(n) {
  return {type: n.type, kind: n.kind, name: n.name, status: n.status === undefined ? null : n.status,
          start: n.start, end: n.end, duration: n.duration, at: n.at, tokens: n.tokens,
          complete: n.complete, source: n.source === undefined ? null : n.source,
          children: n.children.map(slim)};
}
console.log(JSON.stringify(slim(root)));
""",
        encoding="utf-8",
    )
    out = subprocess.run(
        [_NODE, str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    ).stdout
    return json.loads(out)


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_trace_tree_follows_the_trail_with_calls_and_tools(tmp_path):
    root = _run_tree(tmp_path, _D55, show_skipped=False)
    ts = _D55["timestamps"]
    assert (root["type"], root["kind"], root["name"]) == ("CHAIN", "root", "Analysis")
    assert root["start"] == _ms(ts["trace_start"]) and root["end"] == _ms(ts["analysis_end"])
    assert root["duration"] == 7882 and root["tokens"] == 2583 and root["complete"] is True

    shown = [r["state"] for r in _D55["trail"] if r["status"] != "NOT_APPLICABLE"]
    assert [c["name"] for c in root["children"]] == shown  # trail order, skipped hidden
    assert all(c["type"] == "CHAIN" and c["kind"] == "state" for c in root["children"])
    states = {c["name"]: c for c in root["children"]}

    llm_parents = [name for name, s in states.items() for c in s["children"] if c["type"] == "LLM"]
    assert llm_parents == ["START", "LOAD_MARKET_DATA", "CALCULATE_TECHNICALS",
                           "GENERATE_EXPLANATION"]  # fmt: skip
    llm = [c for s in states.values() for c in s["children"] if c["type"] == "LLM"]
    assert [c["tokens"] for c in llm] == [242, 756, 886, 699]
    for node, call in zip(llm, _D55["calls"], strict=True):
        assert node["start"] == _ms(call["t_start"]) and node["end"] == _ms(call["t_end"])
        assert node["duration"] == node["end"] - node["start"]

    # tools under their states, by seq; a point in time, never a duration
    load = [c for c in states["LOAD_MARKET_DATA"]["children"] if c["type"] == "TOOL"]
    assert [c["name"] for c in load] == ["get_stock_history", "get_index_history"]
    tools = [c for s in states.values() for c in s["children"] if c["type"] == "TOOL"]
    assert len(tools) == 7
    for node in tools:
        assert node["duration"] is None and node["start"] is None and node["end"] is None
        assert isinstance(node["at"], int)
    assert load[0]["at"] == _ms(_EV + "22.521+00:00")
    gate = [c for c in states["RISK_GATE"]["children"]]
    assert [(c["type"], c["source"]) for c in gate] == [("TOOL", "harness")]
    # within a state: its model calls first, then its tools
    assert [c["type"] for c in states["LOAD_MARKET_DATA"]["children"]] == ["LLM", "TOOL", "TOOL"]

    # a state runs from the previous state event to its own event
    assert states["START"]["start"] == _ms(ts["trace_start"])
    assert states["START"]["end"] == _ms(_EV + "20.581+00:00")
    assert states["LOAD_MARKET_DATA"]["start"] == _ms(_EV + "20.596+00:00")
    assert states["LOAD_MARKET_DATA"]["end"] == _ms(_EV + "22.566+00:00")
    # state tokens roll up its model calls (tools share them, so they are not added again)
    assert states["LOAD_MARKET_DATA"]["tokens"] == 756
    assert states["CHECK_DATA_QUALITY"]["tokens"] == 0

    every = _run_tree(tmp_path, _D55, show_skipped=True)
    assert [c["name"] for c in every["children"]] == [r["state"] for r in _D55["trail"]]
    skipped = [c for c in every["children"] if c["status"] == "NOT_APPLICABLE"]
    assert len(skipped) == 7
    assert all(c["start"] is None and c["duration"] is None for c in skipped)


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_trace_tree_shows_failed_steps_and_partial_tokens(tmp_path):
    data = json.loads(json.dumps(_D55))
    data["trail"][14]["status"] = "FAILED"  # GENERATE_EXPLANATION
    data["calls"][3] = {"t_start": _EV + "24.735+00:00", "t_end": _EV + "27.498+00:00",
                        "error": "timeout"}  # fmt: skip
    data["tokens"]["calls"][3].update(prompt=None, completion=None, total=None)
    data["tokens"]["totals"].update(total=1884, complete=False)
    data["tool_calls"].append(
        {"seq": 8, "state": "NOWHERE", "tool": "odd", "source": "model", "t": None}
    )
    root = _run_tree(tmp_path, data, show_skipped=False)
    states = {c["name"]: c for c in root["children"]}
    failed = states["GENERATE_EXPLANATION"]
    assert failed["status"] == "FAILED"
    assert failed["tokens"] is None and failed["complete"] is False  # nothing was counted
    assert failed["children"][0]["tokens"] is None
    assert root["tokens"] == 1884 and root["complete"] is False
    # a tool whose state is not in the tree hangs under the root; no time -> no point
    orphan = [c for c in root["children"] if c["type"] == "TOOL"]
    assert [(c["name"], c["at"]) for c in orphan] == [("odd", None)]


def _js_function(source: str, name: str) -> str:
    """The text of ``function name(`` up to the next function of the IIFE."""
    start = source.index(f"function {name}(")
    end = source.find("\n  function ", start + 1)
    return source[start:end]


def test_trace_js_renders_state_details_as_text_not_objects():
    # a trail detail is usually a dict: it must never reach the page as "[object Object]"
    source = _static("trace.js")
    assert "detailText(row.detail)" in source
    assert "row.detail ||" not in source and "String(row.detail" not in source


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_trace_detail_text_mirrors_the_cli_scalars(tmp_path):
    source = _static("trace.js")
    script = tmp_path / "detail.js"
    script.write_text(
        _js_function(source, "json")
        + "\n"
        + _js_function(source, "detailText")
        + """
const cases = [
  null, undefined, "", {}, "plain text", 7,
  {ticker: "THYAO", rows: 120, ok: true, missing: null},
  {gate: {passed: false, reasons: ["gap"]}, items: [1, 2]},
];
for (const c of cases) console.log(JSON.stringify(detailText(c)));
""",
        encoding="utf-8",
    )
    out = subprocess.run(
        [_NODE, str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",  # the " · " separator; the Windows default codec would garble it
        check=True,
        timeout=60,
    ).stdout
    lines = [json.loads(line) for line in out.strip().splitlines()]
    assert lines[:6] == ["", "", "", "", "plain text", "7"]
    assert lines[6] == "ticker: THYAO · rows: 120 · ok: true · missing: null"
    assert lines[7] == 'gate: {"passed":false,"reasons":["gap"]} · items: [1,2]'
    assert all("[object Object]" not in line for line in lines)


def test_trace_detail_header_is_not_the_page_header():
    # app.css styles every <header> as the flex page header; the detail head must not be one
    source = _static("trace.js")
    assert 'el("header"' not in source
    css = _static("trace.css")
    assert "auto-fill" in css and ".dfacts" in css


# classes the trace page shares with the main page on purpose (band, links, helpers)
_SHARED_WITH_APP = {"band", "brand", "foot", "linkbtn", "nav", "navlink", "skip", "sr"}


def _bare_class_selectors(css: str) -> set[str]:
    """Classes that app.css styles on their own (``.x``, ``.x:hover``, ``.a .x``), so any element
    carrying that class picks the rule up; compounds like ``.led.bad`` do not count."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found: set[str] = set()
    for selector in re.findall(r"([^{}]+)\{", css):
        for part in selector.split(","):
            for compound in re.split(r"[\s>+~]+", part.strip()):
                m = re.fullmatch(r"\.([A-Za-z][\w-]*)((?::{1,2}[\w-]+(?:\([^)]*\))?)*)", compound)
                if m:
                    found.add(m.group(1))
    return found


def _trace_page_classes() -> set[str]:
    css = re.sub(r"/\*.*?\*/", "", _static("trace.css"), flags=re.S)
    names = set(re.findall(r"\.([A-Za-z][\w-]*)", re.sub(r"\{[^{}]*\}", "{}", css)))
    source = _static("trace.js")
    for literal in re.findall(r'\bel\(\s*"[a-z0-9]+"\s*,\s*"([^"]*)"', source):
        names.update(literal.split())
    for literal in re.findall(r'classList\.add\(\s*"([^"]*)"', source):
        names.update(literal.split())
    for literal in re.findall(r'\b(?:cell|paragraphs)\([^;]*?,\s*"([^"]*)"\s*\)', source):
        names.update(literal.split())
    for attr in re.findall(r'class="([^"]*)"', _static("trace.html")):
        names.update(attr.split())
    return names


def test_trace_page_classes_do_not_pick_up_main_page_rules():
    # app.css is loaded first: a class the page reuses by accident inherits its look
    # (.chip was navy and clickable, .code had an 18px top margin, .chips was indented)
    clash = (_trace_page_classes() & _bare_class_selectors(_static("app.css"))) - _SHARED_WITH_APP
    assert not clash, sorted(clash)
    css = _static("trace.css")
    rule = re.search(r"\n\.ntype\s*\{([^}]*)\}", css)
    assert rule, "the type chip has its own class"
    assert "background:" in rule.group(1) and "cursor:" in rule.group(1)
    assert "pointer" not in rule.group(1)


def test_trace_tab_bar_never_shows_a_vertical_scrollbar():
    css = _static("trace.css")
    rule = re.search(r"\n\.tabs\s*\{([^}]*)\}", css).group(1)
    assert "overflow-y: hidden" in rule


def test_trace_js_only_remembers_well_formed_ids():
    source = _static("trace.js")
    for match in re.finditer(r"lastOpened = (?!null;)(\w+);", source):
        before = source[max(0, match.start() - 60) : match.start()]
        assert f"ID.test({match.group(1)})" in before, match.group(0)


def _repeat_fixture() -> dict:
    t = "2026-11-29T10:00:0"
    return {
        "trail": [
            {"state": s, "status": st, "detail": {}}
            for s, st in (
                ("START", "RAN"), ("LOAD", "RAN"), ("CHECK", "RAN"),
                ("SKIPPY", "SKIPPED"), ("LOAD", "RAN"), ("UNUSED", "NOT_APPLICABLE"),
            )
        ],
        "calls": [
            {"t_start": t + "1.200+00:00", "t_end": t + "1.800+00:00"},
            {"t_start": t + "3.600+00:00", "t_end": t + "3.900+00:00"},
        ],
        "tool_calls": [
            {"seq": 1, "state": "LOAD", "tool": "a", "source": "model", "t": t + "1.900+00:00"},
            {"seq": 2, "state": "LOAD", "tool": "b", "source": "model", "t": t + "3.950+00:00"},
            {"seq": 3, "state": "LOAD", "tool": "c", "source": "model", "t": None},
        ],
        "timestamps": {
            "trace_start": t + "0.500+00:00",
            "analysis_end": t + "4.500+00:00",
            "events": [
                {"kind": "state", "t": t + s, "state": n}
                for s, n in (
                    ("1.000+00:00", "START"), ("2.000+00:00", "LOAD"), ("3.000+00:00", "CHECK"),
                    ("3.500+00:00", "SKIPPY"), ("4.000+00:00", "LOAD"),
                )
            ],
        },
        "tokens": {
            "calls": [
                {"n": 1, "state": "LOAD", "total": 10},
                {"n": 2, "state": "LOAD", "total": 20},
            ],
            "tools": [],
            "totals": {"total": 30, "complete": True},
        },
    }  # fmt: skip


@pytest.mark.skipif(_NODE is None, reason="node is not installed")
def test_trace_tree_places_calls_in_the_right_run_of_a_repeated_state(tmp_path):
    data = _repeat_fixture()
    root = _run_tree(tmp_path, data, show_skipped=False)
    t = "2026-11-29T10:00:0"
    # only RAN/FAILED by default: SKIPPED and NOT_APPLICABLE wait behind the toggle
    assert [c["name"] for c in root["children"]] == ["START", "LOAD", "CHECK", "LOAD"]
    first, second = root["children"][1], root["children"][3]
    assert (first["start"], first["end"]) == (_ms(t + "1.000+00:00"), _ms(t + "2.000+00:00"))
    # the hidden SKIPPED step still ends a window: the second LOAD starts at its event
    assert (second["start"], second["end"]) == (_ms(t + "3.500+00:00"), _ms(t + "4.000+00:00"))
    # each call and tool joins the run of the state whose time holds it; no time -> the first
    assert [(c["type"], c["name"]) for c in first["children"]] == [
        ("LLM", "Model call 1"), ("TOOL", "a"), ("TOOL", "c"),
    ]  # fmt: skip
    assert [(c["type"], c["name"]) for c in second["children"]] == [
        ("LLM", "Model call 2"), ("TOOL", "b"),
    ]  # fmt: skip
    assert (first["tokens"], second["tokens"]) == (10, 20)

    every = _run_tree(tmp_path, data, show_skipped=True)
    names = [(c["name"], c["status"]) for c in every["children"]]
    assert names == [(r["state"], r["status"]) for r in data["trail"]]
    skippy = every["children"][3]
    assert (skippy["start"], skippy["end"]) == (_ms(t + "3.000+00:00"), _ms(t + "3.500+00:00"))
    assert every["children"][5]["start"] is None  # NOT_APPLICABLE has no time


def test_trace_js_counts_every_hidden_status_in_the_toggle():
    source = _static("trace.js")
    toggle = _js_function(source, "renderTrace")
    assert "Show skipped steps (" in toggle
    assert 'status === "NOT_APPLICABLE"' not in toggle  # SKIPPED and others are counted too
    assert "isShownStatus(" in toggle


def _store_with_non_list_tool_calls(tmp_path):
    path, aid = _traced_store(tmp_path)
    conn = db.connect(path)
    text = conn.execute("SELECT trace_json FROM traces WHERE analysis_id = ?", (aid,)).fetchone()[0]
    stored = json.loads(text)
    stored["calls"][0]["response"] = {"tool_calls": 5}
    conn.execute(
        "UPDATE traces SET trace_json = ? WHERE analysis_id = ?", (json.dumps(stored), aid)
    )
    conn.commit()
    conn.close()
    return path, aid


def test_api_trace_non_list_tool_calls_never_500s(live, tmp_path):
    path, aid = _store_with_non_list_tool_calls(tmp_path)
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", f"/api/trace?id={aid}")
    assert status == 200 and data["tokens"]["calls"][0]["tools"] == []
    assert lv.json("GET", "/api/traces")[0] == 200


def test_api_trace_token_summary_shape_error_is_404(live, tmp_path, monkeypatch):
    path, aid = _traced_store(tmp_path)

    def boom(export):
        raise TypeError("corrupt row")

    monkeypatch.setattr(server, "token_summary", boom)
    lv = live(store=lambda: db.connect(path))
    status, data = lv.json("GET", f"/api/trace?id={aid}")
    assert status == 404 and data["error"] == "no_trace"
    assert lv.json("GET", "/api/traces")[0] == 200

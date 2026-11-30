"""CSE-481 Engineering Economics — Educational use only. Not investment advice."""

from __future__ import annotations

import threading

import pytest

from bist_harness.harness import session
from bist_harness.ui import jobs


def _analysis() -> session.Analysis:
    return session.Analysis(
        analysis_id="a1",
        question="q",
        created_at="t",
        model="m",
        snapshot_id="s",
        adjustments_id="j",
    )


def _fake_run(question, observer):
    observer("state", session.StateRecord("START", "RAN", {"scenario": "SECTOR_LAGGARD"}))
    observer("state", session.StateRecord("LOAD_MARKET_DATA", "RAN"))
    observer(
        "call",
        session.ToolCallRecord(
            1,
            "LOAD_MARKET_DATA",
            "get_price_history",
            {"x": 1},
            {"error": "NO_DATA", "rows": [1]},
            "r1",
        ),
    )
    return _analysis()


@pytest.fixture(autouse=True)
def _simple_view(monkeypatch):
    monkeypatch.setattr(
        jobs.view,
        "build_view",
        lambda a, *, today, review=None, data_until=None: {"id": a.analysis_id},
    )


def _wait(runner, job_id):
    events, after = [], 0
    while True:
        batch = runner.events(job_id, after, timeout=5)
        assert batch, "timed out waiting for events"
        events += batch
        after += len(batch)
        if batch[-1]["type"] in ("done", "error"):
            return events


def test_events_in_order_and_done_last():
    r = jobs.JobRunner(_fake_run, today="2024-06-28")
    ev = _wait(r, r.start("q"))
    assert [e["type"] for e in ev] == ["state", "state", "call", "done"]
    assert ev[-1]["view"] == {"id": "a1"}


def test_next_step_follows_the_route():
    r = jobs.JobRunner(_fake_run, today="2024-06-28")
    ev = _wait(r, r.start("q"))
    assert ev[1]["state"] == "LOAD_MARKET_DATA" and ev[1]["step"] == 2
    assert ev[1]["next_step"] == 3
    assert ev[0]["state"] == "START" and ev[0]["next_step"] == 1


def test_next_step_of_an_index_run_skips_the_backtest():
    """30 Nov design, Part A: an index subject's route has no backtest, so the step after
    BUILD_EVIDENCE is the risk gate, not the strategy preview."""

    def run(question, observer):
        detail = {"scenario": "CALENDAR_PATTERN", "index_subject": True}
        observer("state", session.StateRecord("START", "RAN", detail))
        observer("state", session.StateRecord("SELECT_UNIVERSE", "RAN", {"ticker": "XU100"}))
        observer("state", session.StateRecord("BUILD_EVIDENCE", "RAN"))
        return _analysis()

    r = jobs.JobRunner(run, today="2024-06-28")
    ev = _wait(r, r.start("q"))
    assert ev[2]["state"] == "BUILD_EVIDENCE"
    assert ev[2]["next_step"] == jobs._STEP_OF_STATE["RISK_GATE"]
    assert ev[2]["next_step"] != jobs._STEP_OF_STATE["PREVIEW_STRATEGIES"]


def test_call_event_has_no_output():
    r = jobs.JobRunner(_fake_run, today="2024-06-28")
    call = _wait(r, r.start("q"))[2]
    assert call["error"] == "NO_DATA" and call["tool"] == "get_price_history"
    assert call["step"] == 2 and call["allowed"] is True and call["source"] == "model"
    assert not {"output", "arguments"} & set(call)


def test_late_subscriber_gets_all_events():
    r = jobs.JobRunner(_fake_run, today="2024-06-28")
    job = r.start("q")
    first = _wait(r, job)
    assert r.finished(job)
    assert r.events(job, 0) == first


def test_busy_while_running():
    gate = threading.Event()

    def slow(q, obs):
        gate.wait(5)
        return _analysis()

    r = jobs.JobRunner(slow, today="2024-06-28")
    job = r.start("q")
    assert r.busy
    with pytest.raises(jobs.Busy):
        r.start("q2")
    gate.set()
    _wait(r, job)
    assert not r.busy


def test_exclusive_refuses_while_running():
    gate = threading.Event()

    def slow(q, obs):
        gate.wait(5)
        return _analysis()

    r = jobs.JobRunner(slow, today="2024-06-28")
    job = r.start("q")
    with r.exclusive() as got:
        assert got is False
    gate.set()
    _wait(r, job)
    r.events(job, 0)
    with r.exclusive() as got:
        assert got is True


def test_run_exception_becomes_error_event():
    def boom(q, obs):
        raise RuntimeError("cannot reach http://10.1.2.3:11434 now")

    r = jobs.JobRunner(boom, today="2024-06-28")
    last = _wait(r, r.start("q"))[-1]
    assert last["type"] == "error" and last["error"] == "RuntimeError"
    assert "<address>" in last["message"] and "10.1.2.3" not in last["message"]


def test_unknown_job_is_none():
    assert jobs.JobRunner(_fake_run, today="2024-06-28").events("nope") is None


def test_keeps_only_last_jobs():
    r = jobs.JobRunner(_fake_run, today="2024-06-28", keep=2)
    ids = []
    for _ in range(3):
        j = r.start("q")
        _wait(r, j)
        assert r.finished(j)
        ids.append(j)
        _release(r)
    assert r.events(ids[0], 0) is None
    assert r.events(ids[2], 0) is not None


def _release(r):
    # the lock is released just after the done event; wait for it
    for _ in range(500):
        if not r.busy:
            return
        threading.Event().wait(0.01)


def test_base_exception_in_run_ends_the_stream():
    def bail(q, obs):
        raise SystemExit("stop")

    r = jobs.JobRunner(bail, today="2024-06-28")
    job = r.start("q")
    last = _wait(r, job)[-1]
    assert last["type"] == "error" and last["error"] == "SystemExit"
    assert r.finished(job) and not r.busy


def test_thread_start_failure_frees_the_lock(monkeypatch):
    class BadThread:
        def __init__(self, *a, **k):
            pass

        def start(self):
            raise RuntimeError("no threads")

    r = jobs.JobRunner(_fake_run, today="2024-06-28")
    monkeypatch.setattr(jobs.threading, "Thread", BadThread)
    with pytest.raises(RuntimeError):
        r.start("q")
    assert not r.busy and not r._jobs
    monkeypatch.undo()
    _wait(r, r.start("q"))


def test_events_times_out_with_empty_list_while_running():
    gate = threading.Event()

    def slow(q, obs):
        gate.wait(5)
        return _analysis()

    r = jobs.JobRunner(slow, today="2024-06-28")
    job = r.start("q")
    assert r.events(job, 0, timeout=0.05) == []
    assert r.events(job, -5, timeout=0.05) == []
    gate.set()
    _wait(r, job)


def test_call_event_carries_turkish_tool_name(monkeypatch):
    def run(question, observer):
        for seq, tool in ((1, "get_stock_history"), (2, "odd_tool")):
            observer(
                "call",
                session.ToolCallRecord(seq, "LOAD_MARKET_DATA", tool, {}, {"rows": 1}, f"r{seq}"),
            )
        return _analysis()

    r = jobs.JobRunner(run, today="2024-06-28")
    calls = [e for e in _wait(r, r.start("q")) if e["type"] == "call"]
    assert [c["tool_tr"] for c in calls] == ["Stock price", "odd_tool"]
    assert [c["tool"] for c in calls] == ["get_stock_history", "odd_tool"]

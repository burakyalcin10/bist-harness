"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The optional observer hook of the harness: live state and call events for the UI.
"""

import pytest

from bist_harness import demo
from bist_harness.finetune import questions as fq
from bist_harness.finetune.teacher import TeacherClient
from bist_harness.storage import db

from .test_finetune_build import TODAY_RANGE, synthetic

FAMILIES = ["price_summary", "sector_laggard"]


def _question(family):
    return next(q for q in fq.generate(4, today_range=TODAY_RANGE) if q.family.startswith(family))


def _go(tmp_path, name, family, observer=None):
    q = _question(family)
    conn = db.connect(tmp_path / f"{name}.sqlite")
    try:
        return demo.run_question(
            q.text,
            client=TeacherClient(q.gold, question_id=q.question_id),
            conn=conn,
            call_tool=demo.run_eval._server_call_tool,
            today=q.today,
            observer=observer,
        )
    finally:
        conn.close()


def _shape(a):
    return (
        a.outcome,
        a.answer,
        a.gate_status,
        # harness-made calls (data quality, evidence) embed the analysis id, which differs per run
        [
            (
                c.tool,
                {k: v for k, v in c.arguments.items() if k != "analysis_id"},
                None if c.source == "harness" else c.result_id,
                c.allowed,
                c.source,
            )
            for c in a.tool_calls
        ],
        [(r.state, r.status) for r in a.trail],
    )


@pytest.mark.parametrize("family", FAMILIES)
def test_observer_sees_every_mark_and_call(tmp_path, family):
    events = []
    with synthetic(tmp_path):
        analysis = _go(tmp_path, "a", family, lambda kind, rec: events.append((kind, rec)))
    calls = [r for k, r in events if k == "call"]
    assert calls and len(calls) == len(analysis.tool_calls)
    assert all(a is b for a, b in zip(calls, analysis.tool_calls, strict=True))
    seen = [r.state for k, r in events if k == "state"]
    expected = [r.state for r in analysis.trail if r.status != "NOT_APPLICABLE"]
    assert seen == expected
    assert seen[-1] == "LOG_AND_CLOSE"


def test_observer_does_not_change_the_analysis(tmp_path):
    with synthetic(tmp_path):
        plain = _go(tmp_path, "plain", "price_summary")
        hooked = _go(tmp_path, "hooked", "price_summary", lambda kind, rec: None)
    assert _shape(plain) == _shape(hooked)


def test_observer_error_is_swallowed(tmp_path):
    def boom(kind, rec):
        raise RuntimeError("observer failed")

    with synthetic(tmp_path):
        plain = _go(tmp_path, "plain", "price_summary")
        hooked = _go(tmp_path, "hooked", "price_summary", boom)
    assert hooked.outcome == plain.outcome
    assert _shape(plain) == _shape(hooked)


def test_demo_run_question_passes_observer(tmp_path):
    events = []
    with synthetic(tmp_path):
        _go(tmp_path, "a", "price_summary", lambda kind, rec: events.append(kind))
    assert {"state", "call"} <= set(events)

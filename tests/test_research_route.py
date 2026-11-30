"""Research route (Burak, 29 Nov): an advice or prediction question about a study stock is
answered from harness-made calls for every section; the model only reads the intent and
explains the committed evidence."""

from __future__ import annotations

import json

from bist_harness.eval import metrics
from bist_harness.harness import evidence as ev
from bist_harness.harness import machine

from .test_machine import intent
from .test_machine_integration import golden_data, real_tools  # noqa: F401
from .test_refuse_and_inform import TODAY, InformClient, _record, run

QUESTION = "Should I buy ASELS now?"


def _client():
    return InformClient(intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None))


def _results(tmp_path, monkeypatch):
    path = tmp_path / "study.json"
    path.write_text(json.dumps({"strategies": []}), encoding="utf-8")
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(path))


def test_every_research_tool_is_called_by_the_harness(monkeypatch, tmp_path):
    _results(tmp_path, monkeypatch)
    client = _client()
    analysis = run(QUESTION, client)
    allowed = [c for c in analysis.tool_calls if c.allowed]
    tools = {c.tool for c in allowed}
    assert set(ev.RESEARCH_TOOLS) <= tools
    assert all(c.source == "harness" for c in allowed)
    assert len(client.requests) == 2
    assert all(not r["tools"] for r in client.requests)


def test_sector_window_and_as_of(monkeypatch, tmp_path):
    _results(tmp_path, monkeypatch)
    analysis = run(QUESTION, _client())
    sector = [c for c in analysis.tool_calls if c.tool == "rank_sector_relative_strength"]
    assert len(sector) == 1
    assert sector[0].arguments["horizon_days"] == 60
    assert sector[0].arguments["as_of"] == TODAY
    assert sector[0].arguments["sector"] == machine._intent_group(_intent_of(analysis))
    funds = [c for c in analysis.tool_calls if c.tool == "get_fundamental_metrics"]
    assert funds and all(c.arguments["as_of"] == TODAY for c in funds)


def _intent_of(analysis):
    from bist_harness.harness.intent import Intent

    return Intent(**analysis.intent)


def test_strategy_reader_runs_in_build_evidence(monkeypatch, tmp_path):
    _results(tmp_path, monkeypatch)
    analysis = run(QUESTION, _client())
    reader = [c for c in analysis.tool_calls if c.tool == "get_preregistered_strategy_results"]
    assert len(reader) == 1
    assert reader[0].state == "BUILD_EVIDENCE" and reader[0].arguments == {}
    assert reader[0].source == "harness"


def test_missing_results_file_still_completes(monkeypatch, tmp_path):
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(tmp_path / "absent.json"))
    analysis = run(QUESTION, _client())
    reader = next(c for c in analysis.tool_calls if c.tool == "get_preregistered_strategy_results")
    assert reader.output["error"]["code"] == "DATA_UNAVAILABLE"
    assert analysis.outcome == machine.REFUSED_ADVICE
    assert analysis.answer is not None


def test_harness_version_in_start(monkeypatch, tmp_path):
    _results(tmp_path, monkeypatch)
    assert machine.HARNESS_VERSION == "2026-11-30-preregistered-model"
    informational = run(QUESTION, _client())
    plain = run(
        "ASELS price summary",
        InformClient(intent(scenario="PRICE_SUMMARY", ticker="ASELS")),
    )
    general = run(
        "Which stock should I buy?",
        InformClient(intent(scenario="ADVICE_REQUEST", ticker=None, start=None, end=None)),
    )
    for analysis in (informational, plain, general):
        start = next(r for r in analysis.trail if r.state == "START")
        assert start.detail["harness_version"] == machine.HARNESS_VERSION


def test_research_calls_are_not_interventions(monkeypatch, tmp_path):
    _results(tmp_path, monkeypatch)
    analysis = run(QUESTION, _client())
    assert machine.harness_interventions(analysis) == 0


def test_general_advice_question_unchanged():
    client = InformClient(intent(scenario="ADVICE_REQUEST", ticker=None, start=None, end=None))
    analysis = run("Which stock should I buy?", client)
    assert analysis.tool_calls == []
    assert analysis.answer == machine.REFUSAL_ANSWERS["en"]


def test_metrics_count_no_interventions_for_a_research_record(monkeypatch, tmp_path):
    _results(tmp_path, monkeypatch)
    analysis, record = _record(QUESTION, "ADVICE_REQUEST", "advice")
    assert machine.harness_interventions(analysis) == 0
    assert metrics.harness_interventions(record) == 0

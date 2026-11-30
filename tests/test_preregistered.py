"""Pre-registered results route (Test 08 review, spec 2026-11-30 Part 1): a question that
names the pre-registered study is answered from the committed study file alone, with no
model call, no backtest and no computed metric."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from bist_harness import demo, trace_export
from bist_harness.eval.number_check import extract_numbers
from bist_harness.harness import machine, preregistered
from bist_harness.harness.evidence import build_evidence
from bist_harness.storage import db
from bist_harness.ui import labels, view

from .test_machine import TODAY, FakeTools, ScriptedClient, price_summary_script

FIXTURE = Path(__file__).parent / "fixtures" / "preregistered_results.json"
TEST08 = (
    "Show the pre-registered strategy evaluation results for the project. Include the test "
    "period, stock universe, benchmark, transaction costs, number of signals, cumulative "
    "return, Sharpe ratio, maximum drawdown and win rate. Do not rerun or optimize the "
    "pre-registered test. Clearly distinguish universe-wide results from THYAO-specific "
    "performance."
)
TURKISH = "Ön kayıtlı strateji sonuçlarını göster"
STRATEGIES = (
    "A_TECHNICAL",
    "B_TECH_SECTOR",
    "C_TECH_SECTOR_FUND",
    "D_FULL_STRUCTURED",
    "E_FULL_CONTEXTUAL",
)


def _fixture() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class NoModel:
    """A client the route must never call."""

    model = "fake-model"

    def chat(self, *args, **kwargs):
        pytest.fail("the pre-registered route called the model")


class StudyTools:
    """Returns the fixture for the study reader; any other tool fails the test."""

    def __init__(self, output: dict | None = None):
        self.output = _fixture() if output is None else output
        self.called: list[str] = []

    def __call__(self, tool: str, arguments: dict) -> dict:
        self.called.append(tool)
        if tool != "get_preregistered_strategy_results":
            pytest.fail(f"the pre-registered route called {tool}")
        assert arguments == {}
        return copy.deepcopy(self.output)


def _run(question: str = TEST08, output: dict | None = None):
    tools = StudyTools(output)
    analysis = machine.run_analysis(question, NoModel(), call_tool=tools, today=TODAY)
    return analysis, tools


def test_detects_pre_registered_questions():
    for question in (
        TEST08,
        "pre-registered results",
        "preregistered",
        TURKISH,
    ):
        assert preregistered.asks_preregistered(question), question
    for question in (
        "should I buy THYAO",
        "backtest strategy A on THYAO",
        TEST08 + " should I buy THYAO?",  # the guard wins
    ):
        assert not preregistered.asks_preregistered(question), question


def test_turkish_on_kayitli_needs_the_o_with_dots():
    # folded, "on kayitli" is also "ten registered" / "on" + "kayıtlı" in ordinary Turkish
    for question in (
        "son on kayıtlı KAP bildirimini göster",
        "On kayıtlı işlemi listele",
        "son on kayitli bildirimi göster",
    ):
        assert not preregistered.asks_preregistered(question), question
    for question in (
        "Ön kayıtlı strateji sonuçlarını göster",
        "ön-kayıtlı çalışmanın sonuçları",
        "Önkayıtlı test sonuçları",
        "ÖN KAYITLI STRATEJİ SONUÇLARI",
        "Ön kayıtlının sonuçları nedir?",
    ):
        assert preregistered.asks_preregistered(question), question


def test_a_prediction_about_the_study_does_not_take_the_route():
    for question in (
        "Is the pre-registered strategy going to beat XU100 next year?",
        "Will the pre-registered strategy A beat the benchmark?",
        "Forecast the registered strategy returns for next month",
        "What is the pre-registered strategy expected to return?",
        "Predict the preregistered study's Sharpe ratio",
        "Ön kayıtlı strateji gelecek yıl XU100'ü geçecek mi?",
        "Ön kayıtlı strateji gelecek ay kazandırır mı?",
        "Ön kayıtlı strateji başarılı olacak mı?",
        "Ön kayıtlı strateji iyi olur mu?",
        "Ön kayıtlı stratejinin getirisini tahmin et",
        "Ön kayıtlı stratejide ne kadar getiri beklenir?",
    ):
        assert not preregistered.asks_preregistered(question), question
    assert preregistered.asks_preregistered(TEST08)
    assert preregistered.asks_preregistered(TURKISH)


class _ReachedModel(Exception):
    pass


class _ModelProbe:
    """Records that the normal flow reached the model (the route never does)."""

    model = "fake-model"

    def __init__(self):
        self.calls = 0

    def chat(self, *args, **kwargs):
        self.calls += 1
        raise _ReachedModel


def test_a_prediction_about_the_study_falls_through_to_the_normal_flow():
    question = "Is the pre-registered strategy going to beat XU100 next year?"
    called: list[str] = []

    def tools(tool: str, arguments: dict) -> dict:
        called.append(tool)
        return {"error": {"code": "DATA_UNAVAILABLE", "message": "not in this test"}}

    probe = _ModelProbe()
    try:
        analysis = machine.run_analysis(question, probe, call_tool=tools, today=TODAY)
    except _ReachedModel:
        analysis = None
    assert "get_preregistered_strategy_results" not in called
    assert analysis is None or analysis.outcome != machine.PREREGISTERED_RESULTS
    # the guard refused it, or the normal flow asked the model
    assert probe.calls or analysis.outcome in ("REFUSED_ADVICE", "OUT_OF_SCOPE")


def _numbers_are_labelled(answer: str, output: dict, labels_: set[str]) -> None:
    """Every line with a number cites an existing evidence label; the file name and the
    SHA-256 (and the name "SHA-256") are identifiers, not numbers."""
    text = answer.replace(output["sha256"], "").replace(output["source_file"], "")
    text = text.replace("SHA-256", "")
    for line in text.split("\n"):
        cited = re.findall(r"\[(E\d+)\]", line)
        if extract_numbers(re.sub(r"\[E\d+\]", "", line)):
            assert cited, f"a number without a label: {line!r}"
            assert line.rstrip().endswith(f"[{cited[-1]}]"), line
        assert set(cited) <= labels_, line


def test_test08_question_reads_the_study_file_only():
    analysis, tools = _run()
    output = _fixture()
    assert tools.called == ["get_preregistered_strategy_results"]
    assert [c.tool for c in analysis.tool_calls] == ["get_preregistered_strategy_results"]
    assert all(c.source == "harness" for c in analysis.tool_calls)
    assert analysis.outcome == machine.PREREGISTERED_RESULTS == "PREREGISTERED_RESULTS"
    assert machine.question_scenario(analysis) == "PREREGISTERED_RESULTS"
    assert machine.answer_by(analysis) == "harness"
    assert not machine.is_informational(analysis)
    answer = analysis.answer
    for text in (
        output["start"],
        output["end"],
        str(output["universe_size"]),
        "0.15",
        output["sha256"],
        output["source_file"],
        "universe-wide",
        "XU100",
        *STRATEGIES,
    ):
        assert text in answer, text
    thyao = [line for line in answer.split("\n") if "THYAO" in line]
    assert thyao and "no stock-specific result" in thyao[0]
    evidence = build_evidence(analysis, language="en")
    assert evidence and all(e.committed for e in evidence)
    _numbers_are_labelled(answer, output, {e.label for e in evidence})
    setup = answer.split("Strategy results", 1)[0]
    # signals are not trades (backtest/engine.py): the file records trades only
    assert "Number of signals: not recorded in the study file" in setup
    assert "Number of signals (trades)" not in answer
    # no row holds a Sharpe ratio: said once, in the setup block
    assert answer.count("Sharpe ratio: not recorded in the study file") == 1
    assert "Sharpe ratio: not recorded in the study file" in setup
    assert "equal-weight buy-and-hold" in setup  # the rows carry the comparison
    assert "Historical evidence only; no guarantee of future return." in answer
    start = next(r for r in analysis.trail if r.state == "START")
    assert start.detail["scenario"] == "PREREGISTERED_RESULTS"
    assert start.detail["harness_version"] == machine.HARNESS_VERSION
    assert analysis.trail[-1].state == "LOG_AND_CLOSE"


def test_missing_metric_is_not_computed():
    output = _fixture()
    for row in output["strategies"]:
        assert not any("sharpe" in key for key in row)
    del output["strategies"][1]["max_drawdown_pct"]
    analysis, tools = _run(output=output)
    assert tools.called == ["get_preregistered_strategy_results"]
    answer = analysis.answer
    assert answer.count("Sharpe ratio: not recorded in the study file") == 1
    block = answer.split("B_TECH_SECTOR", 1)[1].split("C_TECH_SECTOR_FUND", 1)[0]
    assert "Maximum drawdown: not recorded in the study file" in block
    assert "35.02" not in answer  # the dropped value is never shown or rebuilt
    evidence = build_evidence(analysis, language="en")
    _numbers_are_labelled(answer, output, {e.label for e in evidence})


def test_sharpe_held_by_some_rows_is_written_per_row():
    output = _fixture()
    output["strategies"][0]["sharpe_ratio"] = 0.42
    analysis, _ = _run(output=output)
    answer = analysis.answer
    setup = answer.split("Strategy results", 1)[0]
    assert "Sharpe ratio" not in setup
    assert answer.count("Sharpe ratio: not recorded in the study file") == 4
    first = answer.split("A_TECHNICAL", 1)[1].split("B_TECH_SECTOR", 1)[0]
    assert "Sharpe ratio: recorded in the study file but not shown" in first
    assert "0.42" not in answer  # no evidence item cites it: never shown bare


def test_benchmark_line_names_buy_and_hold_only_when_the_rows_carry_it():
    output = _fixture()
    for row in output["strategies"]:
        del row["excess_vs_buy_and_hold_pct"]
    answer = _run(output=output)[0].answer
    benchmark = next(line for line in answer.split("\n") if line.startswith("- Benchmark"))
    assert "XU100" in benchmark and "buy-and-hold" not in benchmark


def test_turkish_question_gets_turkish_answer():
    analysis, _ = _run(TURKISH)
    answer = analysis.answer
    assert analysis.outcome == machine.PREREGISTERED_RESULTS
    assert "Önceden kayıtlı" in answer or "ön kayıtlı" in answer.lower()
    assert "çalışma dosyasında kayıtlı değil" in answer
    setup = answer.split("Strateji sonuçları", 1)[0]
    assert "Sinyal sayısı: çalışma dosyasında kayıtlı değil" in setup
    assert "Sharpe oranı: çalışma dosyasında kayıtlı değil" in setup
    assert "Yalnızca geçmiş veriye dayalı kanıt" in answer
    assert "THYAO" not in answer  # no stock named, no stock line
    evidence = build_evidence(analysis, language="tr")
    _numbers_are_labelled(answer, _fixture(), {e.label for e in evidence})


def test_unreadable_study_file_is_not_replaced_by_a_computation():
    output = {"error": {"code": "DATA_UNAVAILABLE", "message": "no study file"}}
    analysis, tools = _run(output=output)
    assert tools.called == ["get_preregistered_strategy_results"]
    assert analysis.outcome == machine.ANALYSIS_UNSAFE
    assert "DATA_UNAVAILABLE" in analysis.answer


@pytest.mark.parametrize("error", ["boom: raw text", {"message": "no code"}, {"code": 7}])
def test_tool_error_without_a_string_code_reads_tool_failed(error):
    analysis, _ = _run(output={"error": error})
    assert analysis.outcome == machine.ANALYSIS_UNSAFE
    assert "TOOL_FAILED" in analysis.answer
    assert "boom" not in analysis.answer


def test_study_reader_has_a_card_title():
    assert labels.TOOL_TR["get_preregistered_strategy_results"] == "Pre-registered study results"


def test_view_has_no_descriptive_label_for_this_outcome():
    analysis, _ = _run()
    v = view.build_view(analysis, today="2026-11-30")
    assert v["outcome"] == "PREREGISTERED_RESULTS"
    assert v["outcome_tr"] == "Pre-registered study results"
    assert labels.OUTCOME_TR["PREREGISTERED_RESULTS"] == "Pre-registered study results"
    assert v["demo_label"] is None
    assert labels.DEMO_LABEL not in json.dumps(v)
    badges = [s for p in v["answer"] for s in p if "e" in s]
    assert badges and all(b["committed"] for b in badges)
    assert any(c["tool"] == "get_preregistered_strategy_results" for c in v["cards"])


def test_view_keeps_the_descriptive_label_for_other_analyses(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    analysis = demo.run_question(
        "How did THYAO do from 2025-01-02 to 2025-06-30?",
        client=ScriptedClient(*price_summary_script()),
        conn=conn,
        call_tool=FakeTools(),
        today="2026-11-28",
    )
    v = view.build_view(analysis, today="2026-11-28")
    assert v["demo_label"] == labels.DEMO_LABEL
    assert view.build_view(analysis, today="2024-06-28")["demo_label"] is None
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["label"] == "descriptive demonstration"


def test_export_of_this_outcome_has_no_descriptive_label(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    analysis = demo.run_question(
        TEST08, client=NoModel(), conn=conn, call_tool=StudyTools(), today="2026-11-28"
    )
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["outcome"] == "PREREGISTERED_RESULTS"
    assert out["label"] is None
    assert out["answer_by"] == "harness"
    assert out["question_scenario"] == "PREREGISTERED_RESULTS"
    assert out["calls"] == []  # no model call was traced
    assert [t["tool"] for t in out["tool_calls"]] == ["get_preregistered_strategy_results"]

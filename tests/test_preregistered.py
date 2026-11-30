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


# The study file's own values (runs/study-test-20261117-211858.json, backtests/<code>; the
# same table as docs/results/2026-11-17-test-period.md): signals, Sharpe, CAGR %.
RECORDED = {
    "A_TECHNICAL": {"signals": 1031, "sharpe": -0.56, "cagr_pct": -17.8},
    "B_TECH_SECTOR": {"signals": 186, "sharpe": 0.3, "cagr_pct": 4.47},
    "C_TECH_SECTOR_FUND": {"signals": 51, "sharpe": 0.45, "cagr_pct": 7.9},
    "D_FULL_STRUCTURED": {"signals": 51, "sharpe": 0.45, "cagr_pct": 7.9},
    "E_FULL_CONTEXTUAL": {"signals": 49, "sharpe": 0.11, "cagr_pct": -0.06},
}
WORDING = {
    "en": {"signals": "signals", "sharpe": "Sharpe ratio", "cagr_pct": "CAGR"},
    "tr": {"signals": "sinyal", "sharpe": "Sharpe oranı", "cagr_pct": "CAGR"},
}


def _written(value: object, language: str) -> str:
    if isinstance(value, int):
        return str(value)
    text = f"{value:.2f}"
    return text.replace(".", ",") if language == "tr" else text


def _block(answer: str, code: str) -> list[str]:
    """The lines under the strategy's own heading line, up to the next heading or gap."""
    lines = answer.split("\n")
    start = lines.index(code) + 1
    block = []
    for line in lines[start:]:
        if not line.startswith("- "):
            break
        block.append(line)
    return block


def _strategy_values_are_cited(answer: str, evidence: list, language: str) -> None:
    """Each strategy's signals, Sharpe ratio and CAGR are written with their name and end
    with the label of the evidence item that holds exactly that value."""
    by_label = {e.label: e for e in evidence}
    for code, values in RECORDED.items():
        block = _block(answer, code)
        for field, value in values.items():
            word = WORDING[language][field]
            text = _written(value, language)
            line = next((ln for ln in block if word in ln and text in ln), None)
            assert line is not None, f"{code} {field} {text!r} not in {block}"
            label = re.findall(r"\[(E\d+)\]", line)[-1]
            item = by_label[label]
            assert item.field == f"strategies[{code}].{field}", (code, field, item.field)
            assert item.value == value and item.committed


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
    # the file records signals and Sharpe ratios: nothing about them is "not recorded"
    assert "Number of signals: not recorded" not in answer
    assert "Sharpe ratio: not recorded" not in answer
    assert "not recorded in the study file" not in answer
    assert "Number of signals (trades)" not in answer
    # signals are not trades (backtest/engine.py): one line says why the counts differ
    assert answer.count("a signal during an open trade, or without a full holding window") == 1
    assert "equal-weight buy-and-hold" in setup  # the rows carry the comparison
    _strategy_values_are_cited(answer, evidence, "en")
    assert "Historical evidence only; no guarantee of future return." in answer
    start = next(r for r in analysis.trail if r.state == "START")
    assert start.detail["scenario"] == "PREREGISTERED_RESULTS"
    assert start.detail["harness_version"] == machine.HARNESS_VERSION
    assert analysis.trail[-1].state == "LOG_AND_CLOSE"


def _without(output: dict, *fields: str) -> dict:
    for row in output["strategies"]:
        for field in fields:
            row.pop(field, None)
    return output


def test_missing_metric_is_not_computed():
    output = _without(_fixture(), "sharpe")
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


def test_a_study_file_without_sharpe_says_not_recorded():
    output = _without(_fixture(), "sharpe")
    analysis, _ = _run(output=output)
    answer = analysis.answer
    setup = answer.split("Strategy results", 1)[0]
    assert answer.count("Sharpe ratio: not recorded in the study file") == 1
    assert "Sharpe ratio: not recorded in the study file" in setup
    for value in ("-0.56", "0.30", "0.45", "0.11"):  # the fixture's Sharpe values
        assert f"Sharpe ratio of {value}" not in answer
    assert "1031" in answer  # the signals are still cited
    evidence = build_evidence(analysis, language="en")
    assert not [e for e in evidence if e.field.endswith(".sharpe")]
    _numbers_are_labelled(answer, output, {e.label for e in evidence})
    tr = _run(TURKISH, output=output)[0].answer
    assert "Sharpe oranı: çalışma dosyasında kayıtlı değil" in tr.split("Strateji sonuçları")[0]


def test_a_study_file_without_signals_says_not_recorded():
    output = _without(_fixture(), "signals")
    analysis, _ = _run(output=output)
    answer = analysis.answer
    setup = answer.split("Strategy results", 1)[0]
    assert "Number of signals: not recorded in the study file" in setup
    assert answer.count("Number of signals: not recorded") == 1
    assert "Sharpe ratio: not recorded" not in answer
    evidence = build_evidence(analysis, language="en")
    _numbers_are_labelled(answer, output, {e.label for e in evidence})


def test_sharpe_held_by_some_rows_is_written_per_row():
    output = _without(_fixture(), "sharpe")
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
    # every metric is in the file: nothing is "not recorded"
    assert "çalışma dosyasında kayıtlı değil" not in answer
    assert "açık bir işlem sırasında ya da tam bir elde tutma penceresi olmadan" in answer
    assert "Yalnızca geçmiş veriye dayalı kanıt" in answer
    assert "THYAO" not in answer  # no stock named, no stock line
    evidence = build_evidence(analysis, language="tr")
    _numbers_are_labelled(answer, _fixture(), {e.label for e in evidence})
    _strategy_values_are_cited(answer, evidence, "tr")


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


# --- replay safety: the new row fields are not hashed and change no other scenario -------
EXTRAS = ("signals", "sharpe", "cagr_pct")
# The reader's result id over the committed study file, recorded before the rows carried
# signals, Sharpe and CAGR (the fixture's own result_id); it must not move.
RECORDED_RESULT_ID = "7ef34aa16592"


def _study_file(tmp_path: Path) -> Path:
    """A study file built from the fixture's rows plus the recorded extras."""
    from bist_harness.mcp_server import server

    fixture = _fixture()
    backtests = {
        row["strategy"]: {
            "rule": row["rule"],
            "universe": [f"S{n:02d}" for n in range(fixture["universe_size"])],
            "holding_days": fixture["holding_days"],
            "cost_per_side_pct": fixture["cost_per_side_pct"],
            **{m: row[m] for m in server.STRATEGY_METRICS},
            **RECORDED[row["strategy"]],
            "warnings": [],
        }
        for row in fixture["strategies"]
    }
    path = tmp_path / "study-test-x.json"
    path.write_text(
        json.dumps({"start": fixture["start"], "end": fixture["end"], "backtests": backtests}),
        encoding="utf-8",
    )
    return path


def test_the_new_row_fields_are_read_from_the_file_and_not_hashed(tmp_path, monkeypatch):
    from bist_harness.mcp_server import server

    monkeypatch.setenv("BIST_STUDY_RESULTS", str(_study_file(tmp_path)))
    out = server.get_preregistered_strategy_results()
    for row in out["strategies"]:
        assert {m: row[m] for m in EXTRAS} == RECORDED[row["strategy"]]
    # the result id is the hash of the output WITHOUT the new fields
    plain = copy.deepcopy(out)
    plain.pop("result_id")
    _without(plain, *EXTRAS)
    again = server._with_result_id("get_preregistered_strategy_results", {}, plain)
    assert again["result_id"] == out["result_id"]


def test_a_study_file_without_the_new_fields_still_reads(tmp_path, monkeypatch):
    from bist_harness.mcp_server import server

    path = _study_file(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for row in data["backtests"].values():
        for field in EXTRAS:
            del row[field]
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(path))
    out = server.get_preregistered_strategy_results()
    assert "error" not in out
    assert not any(field in row for row in out["strategies"] for field in EXTRAS)


def test_the_committed_study_file_keeps_its_recorded_result_id(monkeypatch):
    from bist_harness.mcp_server import server

    monkeypatch.delenv("BIST_STUDY_RESULTS", raising=False)
    if server.study_results_path() is None:
        pytest.skip("no recorded test-period file")
    out = server.get_preregistered_strategy_results()
    assert out["result_id"] == RECORDED_RESULT_ID == _fixture()["result_id"]
    assert {r["strategy"]: {m: r[m] for m in EXTRAS} for r in out["strategies"]} == RECORDED


def _analysis_of(output: dict, scenario: str, *, informational: bool = False):
    from bist_harness.harness import session

    from .test_evidence import make_analysis

    analysis = make_analysis(
        tools=(preregistered.TOOL,),
        scenario=scenario,
        outputs={preregistered.TOOL: copy.deepcopy(output)},
    )
    if informational:  # a refused advice question's research answer (past record)
        detail = {"informational": True, "scenario": "ADVICE_REQUEST"}
        analysis.trail.append(session.StateRecord("START", "RAN", detail))
    return analysis


@pytest.mark.parametrize(
    ("scenario", "informational"),
    [
        ("ADVICE_REQUEST", True),
        ("PREDICTION_REQUEST", True),
        ("PRICE_SUMMARY", False),
        ("BACKTEST", False),
    ],
)
@pytest.mark.parametrize("language", ["en", "tr"])
def test_other_scenarios_get_exactly_the_old_evidence(scenario, informational, language):
    new = _fixture()
    assert all(all(f in row for f in EXTRAS) for row in new["strategies"])
    old = _without(_fixture(), *EXTRAS)
    before = build_evidence(
        _analysis_of(old, scenario, informational=informational), language=language
    )
    after = build_evidence(
        _analysis_of(new, scenario, informational=informational), language=language
    )
    assert before and after == before


def test_the_pre_registered_scenario_adds_items_after_the_old_ones():
    old = build_evidence(
        _analysis_of(_without(_fixture(), *EXTRAS), "PREREGISTERED_RESULTS"), language="en"
    )
    new = build_evidence(_analysis_of(_fixture(), "PREREGISTERED_RESULTS"), language="en")
    assert new[: len(old)] == old
    added = {e.field for e in new[len(old) :]}
    assert added == {f"strategies[{code}].{f}" for code in RECORDED for f in EXTRAS}
    assert all(e.committed for e in new)

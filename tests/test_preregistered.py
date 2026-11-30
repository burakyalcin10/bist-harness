"""Pre-registered results route (Test 08 review, spec 2026-11-30 Part 1 and its revision): a
question that names the pre-registered study is read by the model (intent), routed by the
harness to the committed study file (never a backtest, never a computed metric), and the
model interprets the file's evidence items after the harness's sections."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from bist_harness import demo, trace_export
from bist_harness.errors import LLMUnavailableError
from bist_harness.eval.number_check import extract_numbers
from bist_harness.harness import machine, preregistered, research
from bist_harness.harness.evidence import DISCLAIMER, build_evidence
from bist_harness.storage import db
from bist_harness.ui import labels, view

from .test_machine import (
    TODAY,
    FakeTools,
    ScriptedClient,
    intent,
    price_summary_script,
    reply,
)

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


# The Test 08 mistake: the model reads the question as a THYAO backtest.
BACKTEST_THYAO = intent(scenario="BACKTEST", ticker="THYAO", start="2025-01-01", end="2026-11-13")


def _items(prompt: str) -> list[tuple[str, str]]:
    """``(label, sentence)`` of the evidence lines of an explanation prompt."""
    return re.findall(r"^(E\d+): (.+)$", prompt, flags=re.MULTILINE)


def plain_interpretation(prompt: str, language: str) -> str:
    """A checked interpretation without numbers: one sentence citing the first item."""
    first = _items(prompt)[0][0]
    sentence = {
        "en": f"The study file records universe-wide results for every strategy [{first}].",
        "tr": f"Çalışma dosyası her strateji için evren geneli sonuçları kaydeder [{first}].",
    }[language]
    return f"{sentence}\n{DISCLAIMER[language]}"


def interpretation_of_test08(prompt: str, language: str) -> str:
    """A plausible interpretation of the Test 08 evidence: real numbers, real labels."""
    items = _items(prompt)

    def label(*words: str) -> str:
        return next(lab for lab, sentence in items if all(w in sentence for w in words))

    a = label("A_TECHNICAL strategy", "made")
    c = label("C_TECH_SECTOR_FUND strategy", "made")
    return "\n".join(
        [
            "Over the whole universe the A_TECHNICAL strategy ended with a cumulative return "
            f"of -30.51% and differed by -50.98 points from XU100 [{a}].",
            "The C_TECH_SECTOR_FUND strategy had a cumulative return of 15.17% and still "
            f"differed by -5.30 points from XU100 [{c}].",
            f"These figures describe the whole universe, not a single stock [{label('covers')}].",
            DISCLAIMER["en"],
        ]
    )


class StudyClient:
    """The model in the loop: the intent turn answers ``intent_json`` (the Test 08 mistake by
    default), every later turn is an explanation turn answering ``explain(prompt, language)``.
    ``fail`` raises the model-server error at that turn number (1 = the intent turn)."""

    model = "fake-model"

    def __init__(self, intent_json: str = BACKTEST_THYAO, explain=plain_interpretation, *, fail=0):
        self.intent_json = intent_json
        self.explain = explain
        self.fail = fail
        self.requests: list[dict] = []

    def chat(self, messages, tools=None, **kwargs):
        self.requests.append({"messages": messages, "tools": tools, **kwargs})
        if len(self.requests) == self.fail:
            raise LLMUnavailableError("the model server is down")
        if len(self.requests) == 1:
            return reply(self.intent_json)
        assert not tools, "the pre-registered route offered the model a tool"
        prompt = next(m["content"] for m in messages if m["role"] == "user")
        system = messages[0]["content"]
        language = "tr" if "Turkish" in system else "en"
        text = self.explain(prompt, language)
        return reply(json.dumps({"action": "INVESTIGATE", "explanation": text}))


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


def _run(question: str = TEST08, output: dict | None = None, client: StudyClient | None = None):
    tools = StudyTools(output)
    client = StudyClient() if client is None else client
    analysis = machine.run_analysis(question, client, call_tool=tools, today=TODAY)
    return analysis, tools


def rejected_explanation(prompt: str, language: str) -> str:
    """A number no evidence item holds: the validator rejects it on both attempts."""
    return f"The strategies returned 99.99% on average.\n{DISCLAIMER[language]}"


def _sections(question: str = TEST08, output: dict | None = None):
    """The harness's sections: the answer when the model's explanation was rejected."""
    return _run(question, output, StudyClient(explain=rejected_explanation))


def restating(count: int | None = None):
    """The fine-tuned model's habit: each evidence sentence copied with its label, one per
    line (the first ``count`` items, or all), then the disclaimer."""

    def explain(prompt: str, language: str) -> str:
        items = _items(prompt)[:count]
        return "\n".join([*(f"{s} [{lab}]" for lab, s in items), DISCLAIMER[language]])

    return explain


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
    analysis, tools = _sections()
    output = _fixture()
    assert tools.called == ["get_preregistered_strategy_results"]
    assert [c.tool for c in analysis.tool_calls] == ["get_preregistered_strategy_results"]
    assert all(c.source == "harness" for c in analysis.tool_calls)
    assert analysis.outcome == machine.PREREGISTERED_RESULTS == "PREREGISTERED_RESULTS"
    assert machine.question_scenario(analysis) == "PREREGISTERED_RESULTS"
    assert machine.answer_by(analysis) == "harness"  # the model's text was rejected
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
    analysis, tools = _sections(output=output)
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
    analysis, _ = _sections(output=output)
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
    tr = _sections(TURKISH, output=output)[0].answer
    assert "Sharpe oranı: çalışma dosyasında kayıtlı değil" in tr.split("Strateji sonuçları")[0]


def test_a_study_file_without_signals_says_not_recorded():
    output = _without(_fixture(), "signals")
    analysis, _ = _sections(output=output)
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
    analysis, _ = _sections(output=output)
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
    answer = _sections(output=output)[0].answer
    benchmark = next(line for line in answer.split("\n") if line.startswith("- Benchmark"))
    assert "XU100" in benchmark and "buy-and-hold" not in benchmark


def test_turkish_question_gets_turkish_answer():
    analysis, _ = _sections(TURKISH)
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
        TEST08, client=StudyClient(), conn=conn, call_tool=StudyTools(), today="2026-11-28"
    )
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["outcome"] == "PREREGISTERED_RESULTS"
    assert out["label"] is None
    assert out["answer_by"] == "harness+model"
    assert out["question_scenario"] == "PREREGISTERED_RESULTS"
    assert len(out["calls"]) == 2  # the intent turn and the explanation turn
    assert [t["tool"] for t in out["tool_calls"]] == ["get_preregistered_strategy_results"]


# --- the model stays in the loop (spec "Part 1 revision") -------------------------------
def _sections_then_interpretation(answer: str, language: str = "en") -> tuple[str, str]:
    """The harness's sections and the text under the Interpretation heading."""
    heading = research.INTERPRETATION[language]
    lines = answer.split("\n")
    assert lines.count(heading) == 1, answer
    at = lines.index(heading)
    return "\n".join(lines[:at]), "\n".join(lines[at + 1 :])


def _body_and_frame(answer: str, model_text: str) -> tuple[str, str]:
    """The body (the lines after the opening line and its gap, up to the frame) and the
    frame after it; the body is as many lines as the model's text without its disclaimer."""
    lines = answer.split("\n")
    assert lines[1] == "", answer
    size = len(model_text.removesuffix(f"\n{DISCLAIMER['en']}").split("\n"))
    return "\n".join(lines[2 : 2 + size]), "\n".join(lines[2 + size :])


def _every_item_once(answer: str, evidence: list) -> None:
    """Every committed study item's label appears in the answer exactly once."""
    for item in evidence:
        assert len(re.findall(rf"\b{item.label}\b", answer)) == 1, item.label


def test_restating_model_text_is_the_body():
    # the real-model run (AN-b0ed10d900ba): the model copied evidence sentences with labels
    client = StudyClient(BACKTEST_THYAO, restating(6))
    analysis, _ = _run(client=client)
    evidence = build_evidence(analysis, language="en")
    prompt = next(m["content"] for m in client.requests[1]["messages"] if m["role"] == "user")
    model_text = restating(6)(prompt, "en")
    lines = analysis.answer.split("\n")
    assert preregistered.is_opening(lines[0], "en") and lines[1] == ""
    # the model's six restated lines are shown as written: nothing is dropped
    assert lines[2:8] == [f"{e.sentence} [{e.label}]" for e in evidence[:6]]
    assert lines[8:10] == ["", "Not covered by the model's text"]
    block = lines[10 : 10 + len(evidence) - 6]
    assert block == [f"- {e.sentence} [{e.label}]" for e in evidence[6:]]
    assert [e.label for e in evidence[6:]] == [f"E{n}" for n in range(7, 22)]
    _every_item_once(analysis.answer, evidence)
    assert "only restated the evidence" not in analysis.answer
    assert analysis.answer.endswith(DISCLAIMER["en"])
    assert analysis.answer.count(DISCLAIMER["en"]) == 1
    assert "THYAO: the pre-registered study recorded no stock-specific result" in analysis.answer
    assert machine.answer_by(analysis) == "harness+model"
    assert research.model_part(analysis.answer, "en") == model_text
    _numbers_are_labelled(analysis.answer, _fixture(), {e.label for e in evidence})


def test_model_citing_every_item_leaves_no_block():
    analysis, _ = _run(client=StudyClient(BACKTEST_THYAO, restating()))
    evidence = build_evidence(analysis, language="en")
    assert "Not covered by the model's text" not in analysis.answer
    _every_item_once(analysis.answer, evidence)
    explained = next(r for r in analysis.trail if r.state == "GENERATE_EXPLANATION")
    assert explained.detail["not_covered"] == []
    assert machine.answer_by(analysis) == "harness+model"


def test_the_frame_keeps_what_the_file_does_not_record():
    output = _without(_fixture(), "sharpe")
    del output["strategies"][1]["max_drawdown_pct"]
    analysis, _ = _run(output=output)
    answer = analysis.answer
    assert "Study file notes" in answer.split("\n")
    assert answer.count("Sharpe ratio: not recorded in the study file") == 1
    assert "- B_TECH_SECTOR: Maximum drawdown: not recorded in the study file." in answer
    assert "35.02" not in answer
    benchmark = next(ln for ln in answer.split("\n") if ln.startswith("- Benchmark"))
    assert "XU100" in benchmark
    assert answer.count("a signal during an open trade, or without a full holding window") == 1
    assert machine.answer_by(analysis) == "harness+model"


def test_test08_calls_the_model_for_intent_and_explanation(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    client = StudyClient(BACKTEST_THYAO, interpretation_of_test08)
    tools = StudyTools()
    analysis = demo.run_question(TEST08, client=client, conn=conn, call_tool=tools, today=TODAY)
    # the model read it as a THYAO backtest; the harness routed it to the study file
    assert tools.called == ["get_preregistered_strategy_results"]
    assert "run_backtest" not in [c.tool for c in analysis.tool_calls]
    assert analysis.outcome == machine.PREREGISTERED_RESULTS
    start = next(r for r in analysis.trail if r.state == "START")
    assert start.detail["model_scenario"] == "BACKTEST"
    assert start.detail["routed"] == "preregistered"
    assert start.detail["scenario"] == "PREREGISTERED_RESULTS"
    assert machine.is_preregistered(analysis)
    # two model turns: the intent, then the explanation over the study file's items only
    assert len(client.requests) == 2
    assert all(not r["tools"] for r in client.requests)
    prompt = next(m["content"] for m in client.requests[1]["messages"] if m["role"] == "user")
    evidence = build_evidence(analysis, language="en")
    assert [label for label, _ in _items(prompt)] == [e.label for e in evidence]
    assert all(e.tool == "get_preregistered_strategy_results" for e in evidence)
    explained = next(r for r in analysis.trail if r.state == "GENERATE_EXPLANATION")
    assert explained.status == "RAN" and explained.detail["fallback"] is False
    # the answer: the opening line, the model's checked text as the body, then the frame
    model_text = interpretation_of_test08(prompt, "en")
    body, frame = _body_and_frame(analysis.answer, model_text)
    assert body == model_text.removesuffix(f"\n{DISCLAIMER['en']}")
    opening = analysis.answer.split("\n")[0]
    assert opening.startswith("These are the pre-registered study results")
    assert "not re-run or optimised" in opening and _fixture()["sha256"] in opening
    assert "universe-wide results" in frame
    assert any("THYAO" in ln and "no stock-specific result" in ln for ln in frame.split("\n"))
    assert "Interpretation" not in analysis.answer.split("\n")
    # the items the model did not cite follow it, each once; the cited ones are not repeated
    cited = {"E1", "E2", "E4"}
    assert explained.detail["not_covered"] == [e.label for e in evidence if e.label not in cited]
    _every_item_once(analysis.answer, evidence)
    assert analysis.answer.endswith(DISCLAIMER["en"])
    assert analysis.answer.count(DISCLAIMER["en"]) == 1
    _numbers_are_labelled(frame, _fixture(), {e.label for e in evidence})
    assert machine.answer_by(analysis) == "harness+model"
    # the trace export lists both model chat calls and the one harness read
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["answer_by"] == "harness+model"
    assert len(out["calls"]) == 2
    assert [t["tool"] for t in out["tool_calls"]] == ["get_preregistered_strategy_results"]
    assert [t["source"] for t in out["tool_calls"]] == ["harness"]
    # the model-written part is exactly the model's text (the evaluation's rule)
    assert research.model_part(analysis.answer, "en") == model_text


@pytest.mark.parametrize("scenario", ["BACKTEST", "PRICE_SUMMARY", "OUT_OF_SCOPE"])
def test_whatever_the_model_reads_the_route_is_the_study_file(scenario):
    client = StudyClient(intent(scenario=scenario, ticker="THYAO"))
    analysis, tools = _run(client=client)
    assert tools.called == ["get_preregistered_strategy_results"]
    assert analysis.outcome == machine.PREREGISTERED_RESULTS
    start = next(r for r in analysis.trail if r.state == "START")
    assert start.detail["model_scenario"] == scenario


def test_rejected_interpretation_keeps_the_sections():
    def uncited(prompt: str, language: str) -> str:  # a number no evidence item holds
        return f"The strategies returned 99.99% on average.\n{DISCLAIMER[language]}"

    client = StudyClient(BACKTEST_THYAO, uncited)
    analysis, tools = _run(client=client)
    assert tools.called == ["get_preregistered_strategy_results"]
    assert analysis.outcome == machine.PREREGISTERED_RESULTS
    assert len(client.requests) == 3  # the intent turn and two rejected explanations
    explained = next(r for r in analysis.trail if r.state == "GENERATE_EXPLANATION")
    assert explained.detail["fallback"] is True and explained.detail["problems"]
    sections, interpretation = _sections_then_interpretation(analysis.answer)
    assert sections.startswith("These are the pre-registered study results")
    assert interpretation == research.no_interpretation("en")
    assert "99.99" not in analysis.answer
    assert machine.answer_by(analysis) == "harness"


def test_explanation_server_failure_keeps_the_sections():
    analysis, _ = _run(client=StudyClient(fail=2))
    assert analysis.outcome == machine.PREREGISTERED_RESULTS
    explained = next(r for r in analysis.trail if r.state == "GENERATE_EXPLANATION")
    assert explained.status == "FAILED"
    _, interpretation = _sections_then_interpretation(analysis.answer)
    assert interpretation == research.no_interpretation("en")
    assert machine.answer_by(analysis) == "harness"


def test_model_unavailable_at_intent_is_model_unavailable():
    analysis, tools = _run(client=StudyClient(fail=1))
    assert tools.called == []  # no study read, no harness-only answer
    assert analysis.outcome == machine.MODEL_UNAVAILABLE
    assert analysis.answer == machine.MODEL_UNAVAILABLE_ANSWERS["en"]
    assert machine.answer_by(analysis) == "harness"


def test_turkish_body_and_frame():
    analysis, _ = _run(TURKISH)
    lines = analysis.answer.split("\n")
    assert lines[0].startswith("Bunlar ön kayıtlı çalışmanın sonuçlarıdır")
    assert lines[2].startswith("Çalışma dosyası her strateji için evren geneli sonuçları")
    assert "Modelin metninde yer almayanlar" in lines
    assert "Çalışma dosyası notları" in lines
    assert analysis.answer.endswith(DISCLAIMER["tr"])
    assert analysis.answer.count(DISCLAIMER["tr"]) == 1
    _every_item_once(analysis.answer, build_evidence(analysis, language="tr"))
    assert machine.answer_by(analysis) == "harness+model"


def test_view_shows_the_headings_and_the_models_reading():
    analysis, _ = _run()
    v = view.build_view(analysis, today="2026-11-30")
    lines = [ln.strip() for ln in analysis.answer.split("\n") if ln.strip()]
    headed = [lines[i] for i in v["answer_headings"]]
    assert headed == ["Not covered by the model's text", "Study file notes"]
    assert v["answer_full"] is True
    first = v["steps"][0]["detail"]
    assert "model read Strategy test" in first, first
    rejected, _ = _sections()
    v = view.build_view(rejected, today="2026-11-30")
    lines = [ln.strip() for ln in rejected.answer.split("\n") if ln.strip()]
    headed = [lines[i] for i in v["answer_headings"]]
    assert headed == ["Test setup", "Strategy results (universe-wide)", "Interpretation"]


SHOWN_PARTS = {
    "opening": "harness",
    "body": "model",
    "not_covered": "harness",
    "notes": "harness",
    "closing": "harness",
}
SECTIONS_PARTS = {"opening": "harness", "sections": "harness", "interpretation": "harness"}


@pytest.mark.parametrize(
    ("explain", "parts"),
    [(plain_interpretation, SHOWN_PARTS), (rejected_explanation, SECTIONS_PARTS)],
)
def test_export_says_who_wrote_each_part(tmp_path, explain, parts):
    conn = db.connect(tmp_path / "t.sqlite")
    client = StudyClient(BACKTEST_THYAO, explain)
    analysis = demo.run_question(
        TEST08, client=client, conn=conn, call_tool=StudyTools(), today=TODAY
    )
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert out["answer_parts"] == parts


def test_export_of_an_unreadable_study_file_has_no_answer_parts(tmp_path):
    conn = db.connect(tmp_path / "t.sqlite")
    tools = StudyTools({"error": {"code": "DATA_UNAVAILABLE", "message": "no study file"}})
    analysis = demo.run_question(
        TEST08, client=StudyClient(), conn=conn, call_tool=tools, today=TODAY
    )
    assert analysis.outcome == machine.ANALYSIS_UNSAFE
    out = trace_export.export_analysis(conn, analysis.analysis_id)
    assert "answer_parts" not in out


def test_eval_record_validates_only_the_interpretation():
    from bist_harness.eval import metrics, run_eval

    client = StudyClient(BACKTEST_THYAO, interpretation_of_test08)
    analysis, _ = _run(client=client)
    row = {"id": "T08", "question": TEST08, "expected": {"scenarios": ["PREREGISTERED_RESULTS"]}}
    record = run_eval.make_record("E", row, 1, analysis, latency_s=1.0)
    assert record["answer_by"] == "harness+model"
    assert record["validation"] == []  # the model's part, checked as the validator did
    assert metrics._model_text(record).startswith("Over the whole universe")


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

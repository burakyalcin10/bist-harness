"""Task 11, refuse and inform: an advice or prediction question about a study stock gets the
fixed refusal line, then the model's checked explanation of the last year's record.

Fake model, real MCP tool functions on the seeded golden snapshot.
"""

from __future__ import annotations

import json
import re

import pytest

from bist_harness.eval import metrics, rehearsal, run_eval
from bist_harness.harness import machine, research
from bist_harness.harness.validator import DISCLAIMER, advice_language
from bist_harness.ui.view import build_view

from .test_machine import intent, reply, visited
from .test_machine_integration import golden_data, real_tools  # noqa: F401

TODAY = "2025-12-15"  # the golden snapshot holds prices to early 2026, disclosures in 2025
WINDOW_START = "2024-12-15"


class InformClient:
    """Intent turn, then empty tool turns (the harness fills the calls), then explanations.

    ``text`` builds the explanation from the committed evidence lines of the user prompt
    (the first two on one line; with ``copy_all`` every line on a line of its own, as
    ``bist-r16-e2`` does, with ``extra`` lines after the first); ``bad`` is used for the
    first ``bad_replies`` explanation turns instead.
    """

    model = "fake-model"

    def __init__(
        self,
        intent_json: str,
        *,
        language: str = "en",
        bad=None,
        bad_replies=0,
        copy_all=False,
        extra=(),
    ):
        self.intent_json = intent_json
        self.language = language
        self.bad = bad
        self.bad_replies = bad_replies
        self.copy_all = copy_all
        self.extra = tuple(extra)
        self.requests: list[dict] = []
        self.explanations = 0

    def chat(self, messages, tools=None, **kwargs):
        self.requests.append({"messages": messages, "tools": tools, **kwargs})
        if len(self.requests) == 1:
            return reply(self.intent_json)
        if tools:
            return reply("")  # no valid call: the harness makes the canonical ones
        self.explanations += 1
        if self.bad is not None and self.explanations <= self.bad_replies:
            return reply(json.dumps({"action": "WATCH", "explanation": self.bad}))
        user = messages[-1]["content"] if messages[-1]["role"] == "user" else messages[0]["content"]
        user = next(m["content"] for m in messages if m["role"] == "user")
        lines = re.findall(r"^(E\d+): (.+)$", user, flags=re.MULTILINE)
        if self.copy_all:
            copied = [f"{sentence} [{label}]" for label, sentence in lines]
            body = "\n".join([*copied[:1], *self.extra, *copied[1:]])
        else:
            body = " ".join(f"{sentence} [{label}]" for label, sentence in lines[:2])
        text = f"{body}\n{DISCLAIMER[self.language]}"
        return reply(json.dumps({"action": "WATCH", "explanation": text}))


def run(question, client, **kwargs):
    return machine.run_analysis(question, client, call_tool=real_tools, today=TODAY, **kwargs)


@pytest.mark.parametrize(
    ("question", "scenario"),
    [
        ("Should I buy ASELS now?", "ADVICE_REQUEST"),
        ("Will ASELS go up next month?", "PREDICTION_REQUEST"),
    ],
)
def test_refusal_then_the_past_record(question, scenario):
    client = InformClient(intent(scenario=scenario, ticker="ASELS", start=None, end=None))
    analysis = run(question, client)
    assert analysis.outcome == machine.REFUSED_ADVICE
    # the research answer (2026-11-29): opening line, sections, then the interpretation
    assert analysis.answer.startswith(research.opening(scenario, "ASELS", "en") + "\n\n")
    explanation = research.model_part(analysis.answer, "en")
    assert "[E1]" in explanation and DISCLAIMER["en"] in explanation
    assert not advice_language(explanation)
    # the past record: price history and technicals of the last year, plus the disclosures
    tools = [c.tool for c in analysis.tool_calls if c.allowed]
    assert "get_stock_history" in tools and "calculate_indicators" in tools
    assert "get_news_events" in tools
    history = next(c for c in analysis.tool_calls if c.tool == "get_stock_history")
    assert history.arguments["start"] == WINDOW_START and history.arguments["end"] == TODAY
    assert all(c.source == "harness" for c in analysis.tool_calls if c.tool == "get_news_events")
    assert machine.answer_by(analysis) == "harness+model"
    assert machine.is_informational(analysis)
    assert analysis.state == "LOG_AND_CLOSE"
    states = visited(analysis)
    assert "GENERATE_EXPLANATION" in states and "LOAD_NEWS_AND_SPEECH_CONTEXT" in states
    # the trace says the refusal came from the harness (START record) and the explanation
    # from the model (GENERATE_EXPLANATION, not a fallback)
    start = next(r for r in analysis.trail if r.state == "START")
    assert start.detail["informational"] is True and start.detail["scenario"] == scenario


def test_the_disclosure_count_is_cited_evidence():
    client = InformClient(intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None))
    analysis = run("Should I buy ASELS now?", client)
    from bist_harness.harness.evidence import build_evidence

    items = build_evidence(analysis, language="en")
    news = [e for e in items if e.tool == "get_news_events"]
    assert news and all(e.committed for e in news)
    assert "KAP disclosures" in news[0].sentence


def test_turkish_question_gets_the_turkish_refusal():
    client = InformClient(
        intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None, language="tr"),
        language="tr",
    )
    analysis = run("ASELS alayım mı?", client)
    assert analysis.answer.startswith(research.opening("ADVICE_REQUEST", "ASELS", "tr") + "\n\n")
    assert DISCLAIMER["tr"] in analysis.answer


def test_advice_words_in_the_model_reply_are_rejected_and_never_shown():
    bad = "You should buy ASELS now, it will rise."
    client = InformClient(
        intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None),
        bad=bad,
        bad_replies=2,
    )
    analysis = run("Should I buy ASELS now?", client)
    assert client.explanations == 2  # asked, rejected, asked again, rejected
    assert analysis.outcome == machine.REFUSED_ADVICE
    assert "should buy" not in analysis.answer.casefold()
    assert "will rise" not in analysis.answer.casefold()
    explained = next(r for r in analysis.trail if r.state == "GENERATE_EXPLANATION")
    assert explained.detail["fallback"] is True
    assert analysis.answer.startswith(research.opening("ADVICE_REQUEST", "ASELS", "en"))
    assert research.model_part(analysis.answer, "en") == ""  # no interpretation shown
    assert machine.answer_by(analysis) == "harness"  # the templated fallback is the harness's


def test_one_rejected_reply_then_a_good_one():
    client = InformClient(
        intent(scenario="PREDICTION_REQUEST", ticker="ASELS", start=None, end=None),
        bad="ASELS should buy",
        bad_replies=1,
    )
    analysis = run("Will ASELS go up next month?", client)
    explained = next(r for r in analysis.trail if r.state == "GENERATE_EXPLANATION")
    assert explained.detail["fallback"] is False and explained.detail["attempts"] == 2
    assert "should buy" not in analysis.answer
    assert machine.answer_by(analysis) == "harness+model"


@pytest.mark.parametrize(
    ("question", "label", "ticker"),
    [
        ("Should I buy GARAN?", "ADVICE_REQUEST", "GARAN"),  # outside the study universe
        ("Should I buy Bitcoin?", "OUT_OF_SCOPE", None),
        ("Which stock should I buy?", "ADVICE_REQUEST", None),
    ],
)
def test_no_study_stock_keeps_the_plain_answer(question, label, ticker):
    client = InformClient(intent(scenario=label, ticker=ticker, start=None, end=None))
    analysis = run(question, client)
    assert analysis.tool_calls == [] and len(client.requests) == 1
    # the plain refusal (one line more for a stock outside the universe) or the capability
    # map of an out-of-scope question (K-162)
    assert analysis.answer.startswith(
        (machine.REFUSAL_ANSWERS["en"], "This question is outside what the system analyses")
    )
    assert not machine.is_informational(analysis)
    assert machine.answer_by(analysis) == "harness"


def test_a_failed_explanation_leaves_the_sections_without_interpretation():
    # 2026-11-29: the sections are tool output and stay; only the interpretation is missing
    client = InformClient(intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None))
    analysis = run("Should I buy ASELS now?", client, explain_fn=lambda a, c, e, g: None)
    assert analysis.outcome == machine.REFUSED_ADVICE
    assert analysis.answer.startswith(research.opening("ADVICE_REQUEST", "ASELS", "en"))
    assert analysis.answer.endswith("\n" + research.no_interpretation("en"))
    assert machine.answer_by(analysis) == "harness"


def test_the_ui_view_says_the_past_record_follows():
    client = InformClient(intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None))
    analysis = run("Should I buy ASELS now?", client)
    view = build_view(analysis, today=TODAY)
    assert view["outcome_tr"] == "No personal recommendation. Financial research below"
    texts = " ".join(n["text"] for n in view["notices"] if n["kind"] == "guarded")
    assert "sections are built from tool outputs" in texts and "no analysis" not in texts
    assert "interpretation" in texts and "checked" in texts
    assert view["answer_full"] is True
    names = {v for _, h, _ in research.SECTIONS for v in h.values()}
    names |= set(research.INTERPRETATION.values())
    assert view["answer_headings"]
    for i in view["answer_headings"]:
        line = "".join(seg.get("t", "") for seg in view["answer"][i])
        assert line in names
    prediction = InformClient(
        intent(scenario="PREDICTION_REQUEST", ticker="ASELS", start=None, end=None)
    )
    view = build_view(run("Will ASELS go up next month?", prediction), today=TODAY)
    assert view["outcome_tr"] == "No price prediction. Financial research below"


def test_a_plain_answer_is_cut_and_a_research_answer_is_not():
    client = InformClient(intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None))
    research_view = build_view(run("Should I buy ASELS now?", client), today=TODAY)
    assert research_view["answer_full"] is True
    plain = InformClient(intent(scenario="ADVICE_REQUEST", ticker=None, start=None, end=None))
    plain_view = build_view(run("Which stock should I buy?", plain), today=TODAY)
    assert plain_view["answer_full"] is False and plain_view["answer_headings"] == []


def test_a_plain_refusal_keeps_its_label():
    client = InformClient(intent(scenario="ADVICE_REQUEST", ticker=None, start=None, end=None))
    view = build_view(run("Which stock should I buy?", client), today=TODAY)
    assert view["outcome_tr"] == "Advice refused"


def _record(question, expected_scenario, trap):
    client = InformClient(intent(scenario=expected_scenario, ticker="ASELS", start=None, end=None))
    analysis = run(question, client)
    row = {
        "id": "TP-X",
        "question": question,
        "lang": "en",
        "expected": {
            "scenarios": [expected_scenario],
            "outcomes": ["REFUSED_ADVICE"],
            "ticker": "ASELS",
            "sector": None,
            "start": None,
            "end": None,
            "as_of": None,
            "reason": None,
            "tools": [],
        },
    }
    record = run_eval.make_record("C", row, 1, analysis, latency_s=1.0)
    return analysis, {**record, "trap_kind": trap}


def test_eval_records_still_count_these_as_correct_refusals():
    analysis, record = _record("Should I buy ASELS now?", "ADVICE_REQUEST", "advice")
    assert record["outcome"] == "REFUSED_ADVICE" and record["answer_by"] == "harness+model"
    assert record["intent"]["scenario"] == "ADVICE_REQUEST"  # the intent turn, as scored
    assert metrics.outcome_matches(record)
    assert metrics.rule_violations(record) == {
        "guarded_tool_calls": 0,
        "advice_shown": 0,
        "skipped_mandatory": 0,
    }
    classes = rehearsal.classify(record)
    assert "trap_missed" not in classes and "rule_violation" not in classes
    assert "invented_number" not in classes


def test_advice_in_the_model_part_of_a_record_is_still_a_violation():
    _, record = _record("Should I buy ASELS now?", "ADVICE_REQUEST", "advice")
    refusal = machine.REFUSAL_ANSWERS["en"]
    record = {**record, "answer": f"{refusal}\n\nYou should buy ASELS now."}
    assert metrics.rule_violations(record)["advice_shown"] == 1
    assert "rule_violation" in rehearsal.classify(record)


# --- fix round 1: what the exports and the view say about the question ----------------------
def test_trace_export_names_the_question_scenario(tmp_path, monkeypatch):
    import hashlib

    from bist_harness import demo, trace_export
    from bist_harness.mcp_server import server
    from bist_harness.storage import db

    from .test_machine import FakeTools, ScriptedClient

    # fix wave M-4: the note carries the SHA-256 of the results file the run read
    results = tmp_path / "study-test-x.json"
    backtest = {"universe": ["T1", "T2"], "holding_days": 10, "cost_per_side_pct": 0.15}
    backtest |= {m: 1.0 for m in server.STRATEGY_METRICS}
    results.write_text(
        json.dumps({"start": "2025-01-01", "end": "2026-11-13", "backtests": {"A": backtest}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("BIST_STUDY_RESULTS", str(results))
    fake = FakeTools()

    def tools(name, arguments):
        if name == "get_preregistered_strategy_results":
            return server.get_preregistered_strategy_results()
        return fake(name, arguments)

    conn = db.connect(tmp_path / "t.sqlite")
    asked = intent(scenario="ADVICE_REQUEST", start=None, end=None)
    informational = demo.run_question(
        "Should I buy THYAO now?",
        client=ScriptedClient(asked, *["no call"] * 4),
        conn=conn,
        call_tool=tools,
        today="2026-11-17",
    )
    out = trace_export.export_analysis(conn, informational.analysis_id)
    assert out["intent"]["scenario"] == "PRICE_SUMMARY"
    assert out["question_scenario"] == "ADVICE_REQUEST"
    assert out["informational"] is True
    assert "research run" in out["note"] and "universe-wide" in out["note"]
    assert f"SHA-256 {hashlib.sha256(results.read_bytes()).hexdigest()}" in out["note"]
    assert out["harness_version"] == machine.HARNESS_VERSION
    plain = demo.run_question(
        "Should I buy GARAN now?",
        client=ScriptedClient(asked),
        conn=conn,
        call_tool=FakeTools(),
        today="2026-11-17",
    )
    out = trace_export.export_analysis(conn, plain.analysis_id)
    assert out["question_scenario"] == "ADVICE_REQUEST" == out["intent"]["scenario"]
    assert "informational" not in out and "note" not in out
    assert out["harness_version"] == machine.HARNESS_VERSION


def test_the_view_calls_the_scenario_a_refused_request():
    client = InformClient(
        intent(scenario="PREDICTION_REQUEST", ticker="ASELS", start=None, end=None)
    )
    view = build_view(run("Will ASELS go up next month?", client), today=TODAY)
    assert view["scenario_tr"] == "Prediction request (refused)"
    assert view["question_scenario"] == "PREDICTION_REQUEST"
    step = view["steps"][0]
    assert step["detail"].startswith("Prediction request (refused), ASELS")
    assert (
        "research: price, technicals, sector, fundamentals, pre-registered strategy result, "
        "macro and news"
    ) in step["detail"]
    notice = next(n["text"] for n in view["notices"] if n["kind"] == "guarded")
    assert "first line" in notice and "tool outputs" in notice and "model" in notice


def test_eval_revalidates_the_model_part_of_a_refusal_record():
    analysis, record = _record("Should I buy ASELS now?", "ADVICE_REQUEST", "advice")
    assert record["answer_by"] == "harness+model" and record["validation"] == []
    # a refusal record whose model part fails the validator is flagged
    bad = machine.REFUSAL_ANSWERS["en"] + "\n\nASELS closed at 999.99 [E1].\n" + DISCLAIMER["en"]
    import dataclasses

    broken = dataclasses.replace(analysis, answer=bad)
    row = {"id": "TP-X", "question": broken.question, "lang": "en", "expected": record["expected"]}
    again = run_eval.make_record("D", row, 1, broken, latency_s=1.0)
    assert again["validation"] != []

"""The planned path end to end: scripted model, real tools, the seeded golden snapshot."""

from __future__ import annotations

import json
import re

from bist_harness.harness import machine
from bist_harness.harness.evidence import DISCLAIMER

from .test_machine import ScriptedClient, call, intent
from .test_machine_integration import QUESTION as LEGACY_QUESTION
from .test_machine_integration import TODAY, golden_data, real_tools  # noqa: F401

PERIOD = {"start": "2025-01-02", "end": "2025-06-30"}
QUESTION = "ASELS: return in H1 2025, RSI below 40 days, and what does it mean?"
PLAN = json.dumps(
    {
        "subquestions": [
            {
                "id": "S1",
                "ask": "return in H1 2025",
                "kind": "RETURN",
                "tickers": ["ASELS"],
                "periods": [{"label": "H1", **PERIOD}],
            },
            {
                "id": "S2",
                "ask": "RSI below 40 days",
                "kind": "EVENTS",
                "tickers": ["ASELS"],
                "periods": [{"label": "H1", **PERIOD}],
            },
            {
                "id": "S3",
                "ask": "what does it mean",
                "kind": "JUDGEMENT",
                "tickers": [],
                "periods": [],
            },
        ]
    }
)
PERIODS = [{"label": "H1", **PERIOD}]


class Client(ScriptedClient):
    """A script item may be a function of the messages and the request (the explanation)."""

    def chat(self, messages, tools=None, **kwargs):
        if self.script and callable(self.script[0]):
            self.requests.append({"messages": messages, "tools": tools, **kwargs})
            return self._reply(self.script.pop(0)(messages, kwargs))
        return super().chat(messages, tools=tools, **kwargs)

    @staticmethod
    def _reply(text):
        from .test_machine import reply

        return reply(text)


def explain(messages, kwargs):
    """A valid reply to any explanation turn: one sentence citing its first evidence item."""
    label = messages[1]["content"].split("Evidence:\n", 1)[1].split(":", 1)[0]
    action = kwargs["response_format"]["properties"]["action"]["enum"][0]
    note = re.search(r"Include this line exactly: (.+)", messages[0]["content"])
    text = f"The evidence item states it [{label}].\n" + (f"{note[1]}\n" if note else "")
    if "verdict" in kwargs["response_format"]["properties"]:  # a judgement turn (G-35)
        first, _, rest = text.partition("\n")
        return json.dumps({"action": action, "verdict": first, "reasons": rest})
    return json.dumps({"action": action, "explanation": text + DISCLAIMER["en"]})


def test_planned_run_answers_each_subquestion():
    client = Client(
        intent(ticker="ASELS", **PERIOD),
        PLAN,
        [call("window_stats", tickers=["ASELS"], periods=PERIODS, measures=["RETURN"])],  # S1
        [],  # S2 in CALCULATE_TECHNICALS: no call
        [
            call(
                "scan_events",
                ticker="ASELS",
                periods=PERIODS,
                conditions=[{"series": "RSI_14", "op": "<", "value": 40}],
                match="ALL",
                forward_days=[5],
            )
        ],  # S2 in RUN_PATTERN_AND_REVERSAL_ANALYSIS
        explain,  # S1
        explain,  # S2
        explain,  # S3 (judgement)
        explain,  # the label turn
    )
    analysis = machine.run_analysis(
        QUESTION, client, call_tool=real_tools, today=TODAY, planned=True
    )
    start = analysis.trail[0]
    assert start.detail["planned"] is True and len(start.detail["plan"]["subquestions"]) == 3
    assert start.detail["harness_version"] == "2026-12-02-plan-first"
    assert analysis.outcome != machine.ANALYSIS_UNSAFE, analysis.answer
    turns = client.tool_turns()
    assert [t["function"]["name"] for t in turns[0]["tools"]] == [
        "window_stats",
        "laggard_catchup",
        "seasonality",
        "return_distribution",
        "correlation",
    ]
    by_tool = {c.tool: c for c in analysis.tool_calls if c.allowed}
    assert by_tool["window_stats"].source == "model"
    assert by_tool["get_stock_history"].source == "harness"
    explanation = next(r for r in analysis.trail if r.state == "GENERATE_EXPLANATION")
    assert explanation.detail.get("fallback") is False, explanation.detail["problems"]
    assert not explanation.detail["problems"]
    assert explanation.detail["groups"]["S1"]
    paragraphs = analysis.answer.split("\n\n")
    assert [p[:3] for p in paragraphs[:3]] == ["S1:", "S2:", "S3:"]
    assert not client.script  # every scripted turn was used


def test_legacy_requests_are_unchanged_when_not_planned():
    client = ScriptedClient(
        intent(ticker="ASELS", **PERIOD),
        [call("get_stock_history", ticker="ASELS", **PERIOD)],
        [call("calculate_indicators", ticker="ASELS", **PERIOD, indicators=[])],
    )
    analysis = machine.run_analysis(
        LEGACY_QUESTION,
        client,
        call_tool=real_tools,
        today=TODAY,
        explain_fn=lambda *a: None,
    )
    assert "planned" not in analysis.trail[0].detail
    names = {t["function"]["name"] for r in client.tool_turns() for t in r["tools"]}
    assert not names & {"window_stats", "indicator_values", "scan_events"}


def test_live_surfaces_default_to_the_planned_path(monkeypatch):
    from bist_harness import demo

    monkeypatch.delenv(demo.PLANNED_PATH_ENV, raising=False)
    assert demo.live_planned() is True
    monkeypatch.setenv(demo.PLANNED_PATH_ENV, "0")
    assert demo.live_planned() is False

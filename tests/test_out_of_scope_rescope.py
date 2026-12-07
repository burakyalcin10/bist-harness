"""G-44: a question the model reads as out of scope but that asks for the system's own analysis
output (labels, gate status, evidence set) about study stocks runs on the planned path."""

from __future__ import annotations

import json

import pytest

from bist_harness.harness import machine
from bist_harness.harness.plan import PLAN_PROMPT

from .test_machine import FakeTools, ScriptedClient, intent, private_store  # noqa: F401

TODAY = "2026-11-28"
OUTPUT_QUESTION = (
    "15.06.2026 itibarıyla ASELS için gözlenen bağlamı, kanıt setini (E1, E2) ve kapı sonucunu "
    "ver. TECHNICAL_REVERSAL_CANDIDATE verilebilir mi?"
)
OUT = intent(
    scenario="OUT_OF_SCOPE", ticker=None, start=None, end=None, as_of="2026-06-15", language="tr"
)
PLAN_HEAD = PLAN_PROMPT.split("{", 1)[0][:60]


def _run(question, client, *, planned):
    return machine.run_analysis(
        question,
        client,
        call_tool=FakeTools(),
        today=TODAY,
        explain_fn=lambda *a: None,
        planned=planned,
    )


def test_an_output_request_read_out_of_scope_goes_to_the_plan_turn():
    client = ScriptedClient(OUT)  # the plan turn is not scripted: asking for it ends the test
    with pytest.raises(AssertionError, match="more often than scripted"):
        _run(OUTPUT_QUESTION, client, planned=True)
    assert len(client.requests) == 2
    assert client.requests[1]["messages"][0]["content"].startswith(PLAN_HEAD)


def test_the_rescoped_intent_keeps_the_model_reading_and_the_as_of_period():
    from bist_harness.harness import intent as im

    first = im.Intent("OUT_OF_SCOPE", None, None, None, None, "2026-06-15", "tr")
    again = im.rescope_intent(first, "TECHNICAL_REVERSAL", OUTPUT_QUESTION, today=TODAY)
    assert again.scenario == "TECHNICAL_REVERSAL"
    assert again.grounded["scenario"] == ["OUT_OF_SCOPE", "TECHNICAL_REVERSAL"]
    assert again.end == "2026-06-15" and again.start is not None


def test_without_the_planned_path_an_out_of_scope_reading_stays_out_of_scope():
    analysis = _run(OUTPUT_QUESTION, ScriptedClient(OUT), planned=False)
    assert analysis.outcome == "OUT_OF_SCOPE"


def test_an_out_of_scope_question_without_output_words_stays_out_of_scope():
    analysis = _run("ASELS'in genel merkezi hangi şehirde?", ScriptedClient(OUT), planned=True)
    assert analysis.outcome == "OUT_OF_SCOPE"


def test_a_rescoped_catch_up_question_without_a_stock_plans_instead_of_ranking_sectors():
    # SECTOR_LAGGARD with no stock is a sector overview; a rescoped question names its stocks,
    # so the plan turn fills the stock (the stock a LABEL sub-question asks about first)
    question = (
        "15.06.2026 itibarıyla EREGL ve KRDMD için kanıt setini (E1, E2) ver. KRDMD için "
        "POTENTIAL_CATCH_UP_CANDIDATE verilebilir mi?"
    )
    client = ScriptedClient(OUT)
    with pytest.raises(AssertionError, match="more often than scripted"):
        _run(question, client, planned=True)
    assert client.requests[1]["messages"][0]["content"].startswith(PLAN_HEAD)


def test_a_one_day_period_in_a_plan_that_fills_the_stock_is_read_as_of_that_day():
    # G-46 through the machine: the plan that fills the stock is read again with that stock,
    # and the sub-question the model gets must not carry a one-day period (start == end)
    question = (
        "15.06.2026 itibarıyla EREGL ve KRDMD için kanıt setini (E1, E2) ver. KRDMD için "
        "POTENTIAL_CATCH_UP_CANDIDATE verilebilir mi?"
    )
    day = {"label": "15.06.2026", "start": "2026-06-15", "end": "2026-06-15"}
    plan = json.dumps(
        {
            "subquestions": [
                {
                    "id": "S1",
                    "ask": "KRDMD close",
                    "kind": "LEVEL",
                    "tickers": ["KRDMD"],
                    "periods": [day],
                },
                {
                    "id": "S2",
                    "ask": "the label for KRDMD",
                    "kind": "LABEL",
                    "tickers": ["KRDMD"],
                    "periods": [day],
                },
            ]
        }
    )
    client = ScriptedClient(OUT, plan, plan)  # the second plan answers the G-16 feedback
    with pytest.raises(AssertionError, match="more often than scripted"):
        _run(question, client, planned=True)
    sub = json.loads(client.requests[3]["messages"][-1]["content"].split("Sub-question: ", 1)[1])
    assert sub["id"] == "S1"
    # SECTOR_LAGGARD reads 180 days up to the day
    assert sub["periods"] == [{"label": "15.06.2026", "start": "2025-12-17", "end": "2026-06-15"}]

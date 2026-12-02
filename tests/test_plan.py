"""The plan turn of the planned path (design 2026-12-02 §1)."""

import json
from types import SimpleNamespace

import pytest

from bist_harness.harness import plan as pl
from bist_harness.harness.intent import Intent

INTENT = Intent("TECHNICAL_REVERSAL", "PGSUS", None, "2025-11-28", "2026-11-28", None, "tr")
TODAY = "2026-11-28"
DATA_END = "2026-11-13"


def _read(subquestions, intent=INTENT):
    content = json.dumps({"subquestions": subquestions})
    return pl.read_plan(content, "soru", intent, today=TODAY, data_end=DATA_END)


def _sub(**kw):
    base = {"id": "S1", "ask": "getiri?", "kind": "RETURN", "tickers": ["PGSUS"], "periods": []}
    base.update(kw)
    return base


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2024-01", "2025-03", ("2024-01-01", "2025-03-31")),
        ("2025", "2025", ("2025-01-01", "2025-12-31")),
        ("01.03.2025", "10.09.2026", ("2025-03-01", "2026-09-10")),
        ("2024-02", "2024-02", ("2024-02-01", "2024-02-29")),
    ],
)
def test_normalise_partial_dates(start, end, expected):
    plan = _read([_sub(periods=[{"label": "a", "start": start, "end": end}])])
    period = plan.subquestions[0].periods[0]
    assert (period["start"], period["end"]) == expected
    assert plan.subquestions[0].unanswerable is None
    assert plan.notes  # the normalisation is recorded


def test_end_after_data_end_is_clipped_and_future_start_is_unanswerable():
    plan = _read([_sub(periods=[{"label": "a", "start": "2026-01-01", "end": "2026-12-31"}])])
    assert plan.subquestions[0].periods[0]["end"] == DATA_END
    plan = _read([_sub(periods=[{"label": "a", "start": "2027-01-01", "end": "2027-02-01"}])])
    assert plan.subquestions[0].unanswerable == pl.FUTURE_DATE


def test_outside_universe_unanswerable():
    plan = _read([_sub(tickers=["HEKTS"])])
    sub = plan.subquestions[0]
    assert (sub.unanswerable, sub.detail) == (pl.UNKNOWN_TICKER, "HEKTS")
    mixed = _read([_sub(tickers=["KRDMD", "HEKTS"])]).subquestions[0]
    assert mixed.unanswerable is None and mixed.tickers == ("KRDMD",) and mixed.detail == "HEKTS"


def test_empty_tickers_and_periods_come_from_the_intent():
    sub = _read([_sub(tickers=[], periods=[])]).subquestions[0]
    assert sub.tickers == ("PGSUS",)
    assert sub.periods == ({"label": "period", "start": "2025-11-28", "end": DATA_END},)


def test_index_and_suffix_are_normalised():
    sub = _read([_sub(tickers=["xu100", "tuprs.is"])]).subquestions[0]
    assert sub.tickers == ("XU100", "TUPRS")


def test_judgement_needs_no_ticker_and_gets_no_turn():
    plan = _read([_sub(), _sub(id="S2", kind="JUDGEMENT", tickers=[], periods=[])])
    assert plan.subquestions[1].unanswerable is None
    assert [s.id for s in plan.tool_subquestions()] == ["S1"]


def test_ids_are_renumbered_in_order():
    plan = _read([_sub(id="A"), _sub(id="B")])
    assert [s.id for s in plan.subquestions] == ["S1", "S2"]


def test_cap_marks_the_rest_too_long():
    plan = _read([_sub(id=f"S{n}") for n in range(1, 11)])
    reasons = [s.unanswerable for s in plan.subquestions]
    assert reasons[:8] == [None] * 8
    assert reasons[8:] == [pl.PLAN_TOO_LONG] * 2


@pytest.mark.parametrize("content", ["not json", "{}", '{"subquestions": []}'])
def test_plan_failure_falls_back_to_the_whole_question(content):
    plan = pl.read_plan(content, "bütün soru", INTENT, today=TODAY, data_end=DATA_END)
    assert plan.failed
    (sub,) = plan.subquestions
    assert (sub.id, sub.ask, sub.tickers) == ("S1", "bütün soru", ("PGSUS",))


def test_make_plan_sends_schema_and_dates():
    seen = {}

    class Client:
        def chat(self, messages, **kwargs):
            seen["messages"], seen["kwargs"] = messages, kwargs
            return SimpleNamespace(content=json.dumps({"subquestions": [_sub()]}))

    plan = pl.make_plan("soru", Client(), INTENT, today=TODAY, data_end=DATA_END)
    assert plan.subquestions[0].tickers == ("PGSUS",)
    assert seen["kwargs"]["response_format"] == pl.PLAN_SCHEMA
    assert "price data ends 2026-11-13" in seen["messages"][0]["content"]
    assert seen["kwargs"]["temperature"] == 0

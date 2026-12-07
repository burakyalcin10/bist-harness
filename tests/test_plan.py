"""The plan turn of the planned path (design 2026-12-02 §1)."""

import dataclasses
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


class Replies:
    def __init__(self, *plans):
        self.plans, self.seen = list(plans), []

    def chat(self, messages, **kwargs):
        self.seen.append(messages)
        return SimpleNamespace(content=json.dumps({"subquestions": self.plans.pop(0)}))


ONE_DAY = [
    _sub(
        kind="EXTREMES",
        periods=[
            {"label": "Mart", "start": "2026-03-01", "end": "2026-03-31"},
            {"label": "son", "start": "2026-06-15", "end": "2026-06-15"},
        ],
    )
]
ONE_PERIOD = [
    _sub(kind="EXTREMES", periods=[{"label": "p", "start": "2026-03-01", "end": "2026-06-15"}])
]


def test_a_one_day_return_period_gets_one_feedback_turn_and_the_new_plan():
    client = Replies(ONE_DAY, ONE_PERIOD)
    plan = pl.make_plan("soru", client, INTENT, today=TODAY, data_end=DATA_END)
    assert len(client.seen) == 2
    feedback = client.seen[1][-1]["content"]
    assert "S1" in feedback and "2026-06-15" in feedback
    assert [p["start"] for p in plan.subquestions[0].periods] == ["2026-03-01"]
    assert any("replanned" in note for note in plan.notes)


def test_the_second_plan_stands_even_if_the_model_keeps_the_one_day_period():
    client = Replies(ONE_DAY, ONE_DAY)
    plan = pl.make_plan("soru", client, INTENT, today=TODAY, data_end=DATA_END)
    assert len(client.seen) == 2  # no third turn: the model's reading stands
    assert len(plan.subquestions[0].periods) == 2


def test_a_one_day_level_period_needs_no_feedback():
    level = [
        _sub(kind="LEVEL", periods=[{"label": "d", "start": "2026-06-15", "end": "2026-06-15"}])
    ]
    client = Replies(level)
    pl.make_plan("soru", client, INTENT, today=TODAY, data_end=DATA_END)
    assert len(client.seen) == 1


def test_direction_is_read_for_label_events_and_pattern_only():
    plan = _read(
        [
            _sub(
                kind="LABEL",
                direction="DOWN",
                periods=[{"label": "p", "start": "2026-01-01", "end": "2026-06-30"}],
            ),
            _sub(id="S2", kind="RETURN", direction="UP"),
            _sub(id="S3", kind="EVENTS", direction="sideways"),
        ]
    )
    assert [s.direction for s in plan.subquestions] == ["DOWN", None, None]
    item = pl.PLAN_SCHEMA["properties"]["subquestions"]["items"]
    assert item["properties"]["direction"]["enum"] == ["UP", "DOWN"]
    assert "direction" not in item["required"]


def test_a_one_day_label_period_gets_feedback():
    one_day = [
        _sub(kind="LABEL", periods=[{"label": "d", "start": "2026-06-15", "end": "2026-06-15"}])
    ]
    plan = _read(one_day)
    (found,) = pl.plan_feedback(plan)
    assert "S1" in found and "window" in found


def _read_q(question, subquestions, intent=INTENT):
    content = json.dumps({"subquestions": subquestions})
    return pl.read_plan(content, question, intent, today=TODAY, data_end=DATA_END)


def test_a_day_first_date_the_plan_swapped_is_read_day_first():
    # the question writes 05.03.2026 (5 March); the plan wrote 2026-05-03 (day and month swapped)
    plan = _read_q(
        "05.03.2026 itibarıyla PGSUS nasıl?",
        [_sub(periods=[{"label": "as of", "start": "2026-01-01", "end": "2026-05-03"}])],
    )
    period = plan.subquestions[0].periods[0]
    assert (period["start"], period["end"]) == ("2026-01-01", "2026-03-05")
    assert any("2026-05-03" in note and "2026-03-05" in note for note in plan.notes)


def test_a_date_the_question_writes_both_ways_is_kept():
    plan = _read_q(
        "PGSUS 05.03.2026 ile 03.05.2026 arasında",
        [_sub(periods=[{"label": "a", "start": "2026-03-05", "end": "2026-05-03"}])],
    )
    period = plan.subquestions[0].periods[0]
    assert (period["start"], period["end"]) == ("2026-03-05", "2026-05-03")


def test_a_plan_date_the_question_does_not_write_day_first_is_kept():
    plan = _read_q(
        "PGSUS 2026-05-03 tarihinde",
        [_sub(periods=[{"label": "a", "start": "2026-01-01", "end": "2026-05-03"}])],
    )
    assert plan.subquestions[0].periods[0]["end"] == "2026-05-03"


# --- a single-day period left after the model's last word is read "as of that day" ---------
# The tools need start < end. G-16 asks the model once about one-day RETURN, EXTREMES and LABEL
# periods; whatever one-day period its final plan still holds (or a LEVEL one, which gets no
# feedback) runs over the scenario path's default period for that date, ending on it.
def _level(start, end):
    return [_sub(kind="LEVEL", periods=[{"label": "as of", "start": start, "end": end}])]


def _final(question, *plans, intent=INTENT):
    client = Replies(*plans)
    plan = pl.make_plan(question, client, intent, today=TODAY, data_end=DATA_END)
    return plan, client


def test_a_one_day_level_period_runs_as_of_that_day_over_the_scenario_default_period():
    plan, client = _final(
        "2026-09-10 itibarıyla PGSUS göstergeleri", _level("2026-09-10", "2026-09-10")
    )
    assert len(client.seen) == 1  # LEVEL gets no feedback turn (G-16)
    assert plan.subquestions[0].periods[0] == {
        "label": "as of",
        "start": "2025-09-10",  # TECHNICAL_REVERSAL: 365 days
        "end": "2026-09-10",
    }
    assert plan.subquestions[0].unanswerable is None
    assert any("2026-09-10" in note and "as of" in note for note in plan.notes)


def test_a_one_day_period_the_model_keeps_after_feedback_runs_as_of_that_day():
    plan, client = _final("soru", ONE_DAY, ONE_DAY)
    assert len(client.seen) == 2  # the model was asked first; its reading stands
    son = plan.subquestions[0].periods[1]
    assert (son["label"], son["start"], son["end"]) == ("son", "2025-06-15", "2026-06-15")


def test_a_one_day_period_of_a_sector_question_takes_180_days():
    intent = dataclasses.replace(INTENT, scenario="SECTOR_LAGGARD")
    plan, _ = _final("soru", _level("2026-09-10", "2026-09-10"), intent=intent)
    assert plan.subquestions[0].periods[0]["start"] == "2026-03-14"


def test_a_one_day_period_without_a_scenario_default_takes_a_year():
    intent = dataclasses.replace(INTENT, scenario="OUT_OF_SCOPE")
    plan, _ = _final("soru", _level("2026-09-10", "2026-09-10"), intent=intent)
    assert plan.subquestions[0].periods[0]["start"] == "2025-09-10"


def test_a_period_of_two_days_is_kept():
    plan, _ = _final("soru", _level("2026-09-09", "2026-09-10"))
    period = plan.subquestions[0].periods[0]
    assert (period["start"], period["end"]) == ("2026-09-09", "2026-09-10")


def test_a_swapped_one_day_as_of_date_is_read_day_first_then_as_of():
    # "10.09.2026 itibarıyla": the plan wrote 2026-10-09 for both bounds
    plan, _ = _final("10.09.2026 itibarıyla PGSUS", _level("2026-10-09", "2026-10-09"))
    period = plan.subquestions[0].periods[0]
    assert (period["start"], period["end"]) == ("2025-09-10", "2026-09-10")

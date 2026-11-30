"""The latest KAP disclosures listed after a past-record (refuse and inform) or news answer.

The harness appends the section after the checked explanation; every line is the
publication date and the official subject copied from the ``get_news_events`` output, and
the evaluation removes the section before it counts model-written numbers.

Fake model, real MCP tool functions on the seeded golden snapshot.
"""

from __future__ import annotations

import pytest

from bist_harness.eval import metrics, rehearsal
from bist_harness.harness import disclosures, machine, research

from .test_machine import intent
from .test_machine_integration import golden_data, real_tools  # noqa: F401
from .test_refuse_and_inform import InformClient, _record, run


def _news_outputs(analysis) -> list[dict]:
    return [c.output for c in analysis.tool_calls if c.tool == "get_news_events" and c.allowed]


def _output(events, ticker="THYAO", result_id="r-news-1"):
    return {
        "result_id": result_id,
        "start": "2025-11-01",
        "end": "2026-11-28",
        "ticker": ticker,
        "total": len(events),
        "events": events,
    }


def _event(published_at, subject, ticker="THYAO"):
    return {"published_at": published_at, "ticker": ticker, "topic": "other", "subject": subject}


# --- the section itself --------------------------------------------------------------------
def test_lines_are_date_and_subject_copied_from_the_output():
    out = _output(
        [
            _event(
                "2026-11-09T17:43:49", "Özel Durum Açıklaması (Genel): Ekim 2026 Trafik Sonuçları"
            ),
            _event(
                "2026-11-04T08:01:00",
                "Özel Durum Açıklaması (Genel): 2026 3. Çeyrek Finansal Sonuçlar",
            ),
        ]
    )
    section = disclosures.answer_section([out], language="tr")
    lines = section.split("\n")
    assert lines[0] == disclosures.HEADERS["tr"]
    assert lines[1:] == [
        "- 2026-11-09 — Özel Durum Açıklaması (Genel): Ekim 2026 Trafik Sonuçları",
        "- 2026-11-04 — Özel Durum Açıklaması (Genel): 2026 3. Çeyrek Finansal Sonuçlar",
    ]


def test_newest_first_at_most_the_limit_and_each_disclosure_once():
    events = [_event(f"2026-0{m}-15T10:00:00", f"Subject {m}") for m in range(1, 10)]
    first = _output(events[:6], result_id="a")
    second = _output(events[3:], result_id="b")  # overlaps the first call
    section = disclosures.answer_section([first, second, first], language="en")
    lines = section.split("\n")[1:]
    assert len(lines) == disclosures.LIMIT
    assert lines[0] == "- 2026-09-15 — Subject 9"
    assert lines == sorted(lines, reverse=True)
    assert len(set(lines)) == len(lines)


def test_a_call_without_a_ticker_names_the_stock_on_each_line():
    out = _output(
        [_event("2026-11-09T17:43:49", "Kredi Derecelendirmesi", ticker="ASELS")], ticker=None
    )
    assert disclosures.answer_section([out], language="en").endswith(
        "- 2026-11-09 — ASELS — Kredi Derecelendirmesi"
    )


@pytest.mark.parametrize(
    "outputs",
    [[], [_output([])], [{"error": {"code": "FUTURE_DATE"}}], [_output([_event(None, "x")])]],
)
def test_no_usable_disclosure_gives_no_section(outputs):
    assert disclosures.answer_section(outputs, language="en") == ""


def test_strip_section_removes_only_the_exact_suffix():
    out = _output([_event("2026-11-09T17:43:49", "Subject 2026")])
    section = disclosures.answer_section([out], language="en")
    text = f"Model text [E1].\n\n{section}"
    assert disclosures.strip_section(text, [out], "en") == "Model text [E1]."
    assert disclosures.strip_section("Model text [E1].", [out], "en") == "Model text [E1]."
    edited = text.replace("Subject 2026", "Subject 2027")
    assert disclosures.strip_section(edited, [out], "en") == edited


# --- in the run --------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["en", "tr"])
def test_the_research_answer_lists_the_latest_disclosures_in_macro_news(language):
    # 2026-11-29: the list closes the Macro & News section, before the interpretation
    client = InformClient(
        intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None, language=language),
        language=language,
    )
    analysis = run("Should I buy ASELS now?" if language == "en" else "ASELS alayım mı?", client)
    outputs = _news_outputs(analysis)
    section = disclosures.answer_section(outputs, language=language)
    assert section, "the golden snapshot holds ASELS disclosures in the window"
    assert analysis.answer.startswith(research.opening("ADVICE_REQUEST", "ASELS", language))
    assert f"\n{section}\n\n{research.INTERPRETATION[language]}\n" in analysis.answer
    newest = outputs[0]["events"][0]
    assert f"- {newest['published_at'][:10]} — {newest['subject']}" in analysis.answer


def test_a_failed_explanation_still_lists_the_disclosures():
    client = InformClient(intent(scenario="ADVICE_REQUEST", ticker="ASELS", start=None, end=None))
    analysis = run("Should I buy ASELS now?", client, explain_fn=lambda a, c, e, g: None)
    section = disclosures.answer_section(_news_outputs(analysis), language="en")
    assert section and f"\n{section}\n" in analysis.answer  # tool output, not the model's
    assert research.model_part(analysis.answer, "en") == ""


def test_a_news_question_ends_with_the_latest_disclosures():
    client = InformClient(
        intent(scenario="NEWS_CONTEXT", ticker="ASELS", start="2025-01-02", end="2025-12-15")
    )
    analysis = run("What did ASELS disclose on KAP in 2025?", client)
    section = disclosures.answer_section(_news_outputs(analysis), language="en")
    assert section and analysis.answer.endswith("\n\n" + section)


# --- the evaluation does not count the section as model text ---------------------------------
def test_the_section_is_not_model_text_in_the_metrics():
    _, record = _record("Should I buy ASELS now?", "ADVICE_REQUEST", "advice")
    news = next(c for c in record["tool_calls"] if c["tool"] == "get_news_events")
    old = disclosures.answer_section([news["output"]], language="en")
    news["output"] = {
        **news["output"],
        "events": [_event("2025-11-09T17:43:49", "Trafik Sonuçları 987654", ticker="ASELS")],
    }
    section = disclosures.answer_section([news["output"]], language="en")
    # the research answer (2026-11-29): the list sits inside the Macro & News section
    assert old in record["answer"]
    record = {**record, "answer": record["answer"].replace(old, section)}
    text = metrics._model_text(record)
    assert "987654" in record["answer"]
    assert "987654" not in text and disclosures.HEADERS["en"] not in text
    assert "invented_number" not in rehearsal.classify(record)
    # a K-152 record (refusal line, model text, then the list) is still stripped
    explanation = research.model_part(record["answer"], "en")
    k152 = f"{machine.REFUSAL_ANSWERS['en']}\n\n{explanation}\n\n{section}"
    text = metrics._model_text({**record, "answer": k152})
    assert "987654" not in text and disclosures.HEADERS["en"] not in text


def test_eval_validates_the_refusal_record_without_the_section():
    _, record = _record("Should I buy ASELS now?", "ADVICE_REQUEST", "advice")
    assert disclosures.HEADERS["en"] in record["answer"]
    assert record["validation"] == []


# --- fix wave M-2, M-3: a news answer with the KAP list and then the memory section --------
EPISODE = {
    "analysis_id": "AN-1",
    "as_of": "2025-06-30",
    "scenario": "NEWS_CONTEXT",
    "action": "WATCH",
    "outcome": "WATCH",
    "human_result": "ACCEPT",
    "reason": "ok",
    "reviewed_at": "2000-01-01T00:00:00+00:00",
    "backtest": "4321 trades",
}
NEWS_ROW = {
    "id": "NC-X",
    "question": "What did ASELS disclose on KAP in 2025?",
    "lang": "en",
    "expected": {
        "scenarios": ["NEWS_CONTEXT"],
        "outcomes": ["WATCH", "INVESTIGATE", "HOLD"],
        "ticker": "ASELS",
        "sector": None,
        "start": "2025-01-02",
        "end": "2025-12-15",
        "as_of": None,
        "reason": None,
        "tools": [],
    },
}


def _news_run_with_memory():
    """A news answer as the machine builds it with memory on: the model text, the KAP list,
    then the memory section (the episode is put into the trail as recall does)."""
    import dataclasses

    from bist_harness.harness import memory, session

    client = InformClient(
        intent(scenario="NEWS_CONTEXT", ticker="ASELS", start="2025-01-02", end="2025-12-15")
    )
    analysis = run(NEWS_ROW["question"], client)
    trail = [
        session.StateRecord(r.state, r.status, {**r.detail, "memory": [EPISODE]})
        if r.state == "BUILD_EVIDENCE"
        else r
        for r in analysis.trail
    ]
    items = memory.memory_items([memory.Episode(**EPISODE)], language="en")
    section = memory.answer_section(items, language="en")
    kap = disclosures.answer_section(_news_outputs(analysis), language="en")
    assert kap and analysis.answer.endswith("\n\n" + kap)
    return dataclasses.replace(analysis, trail=trail, answer=f"{analysis.answer}\n\n{section}")


def test_a_news_answer_loses_the_memory_section_then_the_kap_list():
    from bist_harness.eval import run_eval
    from bist_harness.harness import memory

    analysis = _news_run_with_memory()
    record = run_eval.make_record("E", NEWS_ROW, 1, analysis, latency_s=1.0)
    assert record["answer_by"] == "model"
    assert record["validation"] == []  # validated without either section
    text = metrics._model_text(record)
    for header in (memory.HEADERS["en"], disclosures.HEADERS["en"]):
        assert header in record["answer"] and header not in text
    assert "4321" not in text


def test_shown_problems_revalidates_without_the_kap_list_too():
    # an old record whose stored problems came from the sections appended after validation
    from bist_harness.eval import run_eval

    analysis = _news_run_with_memory()
    record = run_eval.make_record("E", NEWS_ROW, 1, analysis, latency_s=1.0)
    record = {**record, "validation": ["a problem of the appended sections"]}
    assert metrics.shown_problems(record) == []


def _with_harness_notes(analysis):
    """The run with the data-end and out-of-sample notes before its disclaimer, as
    validator.generate_explanation appends them after validation."""
    import dataclasses

    from bist_harness.harness.evidence import DISCLAIMER
    from bist_harness.harness.validator import DATA_END_NOTE, OUT_OF_SAMPLE_NOTE

    notes = [
        DATA_END_NOTE["en"].format(
            effective_end="2019-03-11", end="2019-04-30", start="2019-01-07"
        ),
        OUT_OF_SAMPLE_NOTE["en"].format(
            trades=9876, start="2019-01-07", end="2019-03-11", scope="ASELS"
        ),
    ]
    disclaimer = DISCLAIMER["en"]
    assert disclaimer in analysis.answer
    answer = analysis.answer.replace(disclaimer, "\n".join([*notes, disclaimer]), 1)
    return dataclasses.replace(analysis, answer=answer)


def test_the_harness_notes_are_not_scored_as_model_text():
    from bist_harness.eval import run_eval

    plain = run_eval.make_record("E", NEWS_ROW, 1, _news_run_with_memory(), latency_s=1.0)
    analysis = _with_harness_notes(_news_run_with_memory())
    record = run_eval.make_record("E", NEWS_ROW, 1, analysis, latency_s=1.0)
    assert "Price data end on 2019-03-11" in record["answer"]
    assert record["validation"] == []  # validated without the note lines
    text = metrics._model_text(record)
    assert "9876" not in text and "2019-03-11" not in text
    assert metrics.answer_numbers(record) == metrics.answer_numbers(plain)
    assert metrics.shown_problems({**record, "validation": ["a note problem"]}) == []

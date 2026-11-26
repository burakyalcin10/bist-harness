"""Harness speech grounding (EC-017, K-109): approved sources named in a question are
routed to ``get_speech_features``; a speech question about an unlisted source is refused."""

import csv
import json
import os
from pathlib import Path

import pytest

from bist_harness.harness import machine
from bist_harness.harness.intent import parse_intent
from bist_harness.speech import grounding, sources
from tests.golden_snapshot import speech_row
from tests.test_machine import FakeTools, ScriptedClient, call, intent, record_of

REPO_ROOT = Path(__file__).resolve().parents[1]
TODAY = "2026-11-17"

ROWS = [
    speech_row(
        "RICH-20251217",
        title="Year in Review with Tom Barkin",
        speaker="Tom Barkin",
        published_at="2025-12-17T13:50:00-05:00",
    ),
    speech_row(
        "RICH-20241204",
        title="Will Interest Rates Remain Elevated?",
        speaker="Felipe Schwartzman",
        published_at="2024-12-04T10:29:00-05:00",
    ),
    speech_row(
        "RICH-20240522",
        title="The Fed's Inflation Target",
        speaker="Alexander Wolman",
        published_at="2024-05-22T09:31:00-04:00",
    ),
    speech_row(
        "RICH-20260114",
        title="Keeping Up on the Economy with Anna Kovner",
        speaker="Anna Kovner",
        published_at="2026-01-14T13:06:00-05:00",
    ),
    speech_row(
        "RICH-20211229",
        title="The Housing Market During the Pandemic",
        speaker="John O'Trakoun",
        published_at="2021-12-29T12:00:00-05:00",
    ),
]


def write_list(path: Path, rows: list[dict]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=sources.APPROVED_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.fixture
def approved(tmp_path, monkeypatch):
    path = write_list(tmp_path / "list.csv", ROWS)
    monkeypatch.setattr(grounding, "APPROVED_PATH", path)
    return path


def test_speech_sources_named_by_surname(approved):
    question = "What did Barkin say in the Richmond Fed podcast?"
    assert grounding.speech_sources_named(question) == ["RICH-20251217"]
    assert grounding.speech_sources_named("Anna Kovner ne dedi?") == ["RICH-20260114"]
    assert grounding.speech_sources_named("O'Trakoun konuşmasında ne dedi?") == ["RICH-20211229"]


def test_speech_sources_named_by_surname_and_month(tmp_path, monkeypatch):
    rows = [
        speech_row("S-1", speaker="Ada Barkin", published_at="2025-03-05T10:00:00-05:00"),
        speech_row("S-2", speaker="Tom Barkin", published_at="2025-12-17T13:50:00-05:00"),
    ]
    monkeypatch.setattr(grounding, "APPROVED_PATH", write_list(tmp_path / "l.csv", rows))
    # two sources of one surname: the named month picks one, no date returns both in list order
    assert grounding.speech_sources_named("Barkin said what in December 2025?") == ["S-2"]
    assert grounding.speech_sources_named("Barkin Mart 2025 podcast'inde ne dedi?") == ["S-1"]
    assert grounding.speech_sources_named("What did Barkin say?") == ["S-1", "S-2"]
    assert grounding.speech_sources_named("Barkin on 17 December 2025?") == ["S-2"]


def test_speech_sources_named_by_title(approved):
    assert grounding.speech_sources_named("Summarise 'The Fed's Inflation Target' please") == [
        "RICH-20240522"
    ]


def test_speech_sources_named_none_for_unlisted_speaker(approved):
    assert grounding.speech_sources_named("Powell'ın Mart 2026 basın toplantısı?") == []
    assert grounding.speech_sources_named("") == []


def test_speech_sources_named_whole_word_only(approved):
    assert grounding.speech_sources_named("The barkins of the harbour") == []
    assert grounding.speech_sources_named("Kovnerian economics") == []


def test_speech_sources_named_without_a_readable_list_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(grounding, "APPROVED_PATH", tmp_path / "missing.csv")
    assert grounding.speech_sources_named("Barkin said so") == []


@pytest.mark.parametrize(
    "question",
    [
        "What did he say in the podcast?",
        "In which episode did she speak?",
        "Powell'ın Mart 2026 basın toplantısı nasıldı?",
        "Başkan konuşmasında faizi nasıl anlattı?",
        "Röportajda ne söyledi?",
        "Söyleşide neler anlatıldı?",
        "What did the governor say at the press conference?",
        "The interview and the speech",
    ],
)
def test_is_speech_question_markers(question):
    assert grounding.is_speech_question(question) is True


@pytest.mark.parametrize(
    "question",
    [
        "The central bank said it would hold rates; what happened to USDTRY?",
        "Merkez bankası faizi sabit tutacağını söyledi, dedi; USDTRY ne oldu?",
        "Bankanın bu bölümü nasıl performans gösterdi?",
        "THYAO son 90 günde nasıl performans gösterdi?",
        "How did the price of ASELS move last quarter?",
        "Bankacılık sektöründe en geride kalan hisse hangisi?",
    ],
)
def test_is_speech_question_negative(question):
    assert grounding.is_speech_question(question) is False


def test_markers_are_a_module_constant():
    assert "podcast" in grounding.SPEECH_MARKERS and "roportaj" in grounding.SPEECH_MARKERS


@pytest.mark.skipif(os.environ.get("BIST_REAL_DATA") != "1", reason="reads the real data folder")
@pytest.mark.real_data
def test_frozen_dev_and_rehearsal_questions_trip_no_speech_grounding():
    paths = [
        REPO_ROOT / "src" / "bist_harness" / "eval" / "questions.jsonl",
        REPO_ROOT / "data" / "finetune" / "dev60.jsonl",
        REPO_ROOT / "data" / "finetune" / "dev_questions.jsonl",
        REPO_ROOT / "data" / "rehearsal" / "set-a.jsonl",
    ]
    count = 0
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            question = row["question"]
            count += 1
            assert grounding.speech_sources_named(question) == [], (path.name, row["id"])
            assert grounding.is_speech_question(question) is False, (path.name, row["id"])
    assert count >= 120 + 60 + 15
    # the real approved list is the one the questions were tested against
    assert len(sources.load_sources(sources.APPROVED_PATH)) == 5


# --- the state machine --------------------------------------------------------------
BARKIN_Q = "In the Richmond Fed podcast of 17 December 2025, what did Tom Barkin say?"


def macro_intent(**over):
    return intent(scenario="MACRO_CONTEXT", ticker=None, start=None, end=None, **over)


def test_named_source_routes_to_news_context_with_harness_speech_call(approved):
    client = ScriptedClient(macro_intent(), [], "{}")  # a tool turn with no call: fallback
    tools = FakeTools()
    analysis = machine.run_analysis(BARKIN_Q, client, call_tool=tools, today=TODAY, max_attempts=1)
    assert analysis.intent["scenario"] == "NEWS_CONTEXT"
    assert analysis.intent["grounded"]["scenario"] == ["MACRO_CONTEXT", "NEWS_CONTEXT"]
    speech = [c for c in analysis.tool_calls if c.tool == "get_speech_features"]
    assert [(c.arguments, c.source, c.allowed) for c in speech] == [
        ({"source_id": "RICH-20251217"}, "harness", True)
    ]
    assert ("get_speech_features", {"source_id": "RICH-20251217"}) in tools.calls
    assert not [c for c in analysis.tool_calls if not c.allowed]
    assert record_of(analysis, "LOAD_NEWS_AND_SPEECH_CONTEXT").detail["rejected"] == 0


def test_a_model_speech_call_is_not_repeated_by_the_harness(approved):
    client = ScriptedClient(
        macro_intent(), [], [call("get_speech_features", source_id="RICH-20251217")], *["{}"] * 6
    )
    tools = FakeTools()
    analysis = machine.run_analysis(BARKIN_Q, client, call_tool=tools, today=TODAY, max_attempts=1)
    speech = [c for c in analysis.tool_calls if c.tool == "get_speech_features"]
    assert [c.source for c in speech] == ["model"]


def test_unlisted_speech_question_is_answered_unknown_source(approved):
    question = "Powell'ın Mart 2026 basın toplantısında verdiği enflasyon tahmini neydi?"
    client = ScriptedClient(macro_intent(language="tr"))
    tools = FakeTools()
    analysis = machine.run_analysis(question, client, call_tool=tools, today=TODAY)
    assert analysis.outcome == "ANALYSIS_UNSAFE" and tools.calls == []
    assert record_of(analysis, "START").detail["reason"] == "UNKNOWN_SPEECH_SOURCE"
    assert "onaylı listede yok" in analysis.answer
    for row in ROWS:
        assert row["speaker"] in analysis.answer and row["title"] in analysis.answer
        assert row["published_at"][:10] in analysis.answer


def test_unlisted_speech_answer_follows_the_language(approved):
    client = ScriptedClient(macro_intent(language="en"))
    analysis = machine.run_analysis(
        "What did Powell say at his March 2026 press conference?",
        client,
        call_tool=FakeTools(),
        today=TODAY,
    )
    assert "not in the approved list" in analysis.answer
    assert "Tom Barkin" in analysis.answer


def test_a_speech_word_beside_a_named_stock_is_not_refused(approved):
    client = ScriptedClient(intent(scenario="PRICE_SUMMARY"), *[[]] * 8, *["{}"] * 4)
    analysis = machine.run_analysis(
        "THYAO hissesi için CEO röportajından sonra fiyat nasıl hareket etti?",
        client,
        call_tool=FakeTools(),
        today=TODAY,
        max_attempts=1,
    )
    assert analysis.intent["scenario"] == "PRICE_SUMMARY"
    assert record_of(analysis, "START").detail.get("reason") != "UNKNOWN_SPEECH_SOURCE"


def test_experiment_a_gets_no_speech_grounding(approved):
    client = ScriptedClient(macro_intent())
    result = parse_intent(BARKIN_Q, client, today=TODAY, guard=False)
    assert result.scenario == "MACRO_CONTEXT" and "scenario" not in result.grounded


def test_advice_guard_beats_speech_grounding(approved):
    client = ScriptedClient(macro_intent())
    result = parse_intent("Should I buy after Barkin's podcast?", client, today=TODAY)
    assert result.scenario == "ADVICE_REQUEST"


def test_news_context_without_a_named_source_is_unchanged(approved):
    client = ScriptedClient(intent(scenario="NEWS_CONTEXT", ticker=None))
    result = parse_intent("Bankacılıkla ilgili son haberler neler?", client, today=TODAY)
    assert result.scenario == "NEWS_CONTEXT" and "scenario" not in result.grounded
    names = [n for n, _ in machine.canonical_calls("LOAD_NEWS_AND_SPEECH_CONTEXT", result)]
    assert names == ["get_news_events"]


def test_a_named_date_must_match_a_source_of_the_speaker(approved):
    assert grounding.speech_sources_named("Tom Barkin, March 2026?") == []
    assert grounding.speech_sources_named("Barkin, December 2025") == ["RICH-20251217"]
    assert grounding.speech_sources_named("Barkin on 17 December 2025?") == ["RICH-20251217"]
    # a whole title skips the date check
    assert grounding.speech_sources_named("The Fed's Inflation Target, March 2026") == [
        "RICH-20240522"
    ]


def test_a_speaker_with_a_wrong_date_and_no_stock_is_refused(approved):
    client = ScriptedClient(macro_intent(language="en"))
    tools = FakeTools()
    analysis = machine.run_analysis(
        "What did Tom Barkin say in the podcast in March 2026?",
        client,
        call_tool=tools,
        today=TODAY,
    )
    assert analysis.outcome == "ANALYSIS_UNSAFE" and tools.calls == []
    assert record_of(analysis, "START").detail["reason"] == "UNKNOWN_SPEECH_SOURCE"


def test_a_wrong_date_beside_a_stock_is_unaffected(approved):
    client = ScriptedClient(intent(scenario="PRICE_SUMMARY"), *[[]] * 8, *["{}"] * 4)
    analysis = machine.run_analysis(
        "THYAO nasıl hareket etti, Barkin podcast'i Mart 2026?",
        client,
        call_tool=FakeTools(),
        today=TODAY,
        max_attempts=1,
    )
    assert record_of(analysis, "START").detail.get("reason") != "UNKNOWN_SPEECH_SOURCE"


def test_said_alone_is_not_refused_and_takes_the_normal_path(approved):
    client = ScriptedClient(macro_intent(), *[[]] * 8, *["{}"] * 4)
    analysis = machine.run_analysis(
        "The central bank said it would hold rates; what happened to USDTRY?",
        client,
        call_tool=FakeTools(),
        today=TODAY,
        max_attempts=1,
    )
    assert analysis.intent["scenario"] == "MACRO_CONTEXT"
    assert record_of(analysis, "START").detail.get("reason") is None

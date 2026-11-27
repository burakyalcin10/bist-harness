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
        "Enflasyon hakkında konuşmak ister misin?",
        "Dün faiz hakkında konuştu ama USDTRY ne yaptı?",
        "Merkez bankası genelde faiz hakkında konuşur; kur nasıl?",
        "Faiz üzerine konuşmaktadır, USDTRY nasıl?",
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
    assert grounding.speech_sources_named("The Fed's Inflation Target episode, March 2026") == [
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


# --- Task 4c: transcript facts in the answer; speech calls bound to the named source ----
FACTS = {
    "title": "Year in Review",
    "channel": "Speaking of the Economy (podcast)",
    "published_at": "2025-12-17T13:50:00-05:00",
    "segment_start_s": 75.0,
    "segment_end_s": 3725.0,
    "words": 9000,
    "stance": "dovish",
    "stance_method": "heuristic lexicon",
    "uncertainty_terms": 31,
    "uncertainty_per_100_words": 0.34,
    "topics": [
        {"topic": "inflation", "mentions": 5, "first_at_s": 80.0},
        {"topic": "interest_rates", "mentions": 12, "first_at_s": 90.0},
        {"topic": "employment", "mentions": 5, "first_at_s": 100.0},
    ],
}
SECRET_SENTENCE = "He said the sticker price of rents rose 7.3 percent."


def facts_analysis(language="en"):
    from tests.test_evidence import make_analysis, speech_output

    output = {**speech_output(), **FACTS}
    output["claims"] = [
        *output["claims"],
        {
            "at_s": 40.0,
            "topic": "other",
            "unit": "percent",
            "kind": "level",
            "lower": 7.3,
            "upper": 7.3,
            "verification": "unverifiable",
            "checked_against": None,
            "sentence": SECRET_SENTENCE,
        },
    ]
    return make_analysis(
        ("get_news_events", "get_speech_features"),
        scenario="NEWS_CONTEXT",
        language=language,
        outputs={"get_speech_features": output},
    )


def test_speech_result_commits_transcript_facts():
    from bist_harness.harness.evidence import build_evidence

    items = build_evidence(facts_analysis(), language="en")
    speech = {i.field: i for i in items if i.tool == "get_speech_features"}
    kinds = [
        "transcript[facts].source",
        "transcript[facts].topics",
        "transcript[facts].stance_note",
        "transcript[facts].uncertainty_note",
        "transcript[facts].claims_summary",
    ]
    for field in kinds:
        assert speech[field].committed and speech[field].sentence.endswith("(context only).")
    assert "Jane Speaker" in speech[kinds[0]].sentence
    assert "01:15" in speech[kinds[0]].sentence and "62:05" in speech[kinds[0]].sentence
    assert "2025-12-17" in speech[kinds[0]].sentence
    assert "interest rates (12), employment (5), inflation (5)" in speech[kinds[1]].sentence
    assert "heuristic" in speech[kinds[2]].sentence and "dovish" in speech[kinds[2]].sentence
    assert "31" in speech[kinds[3]].sentence and "0.34" in speech[kinds[3]].sentence
    claims = speech[kinds[4]].sentence
    assert "1 verified, 1 contradicted, 2 unverifiable" in claims
    assert "unverified statements are not used as evidence" in claims
    others = [i for i in speech.values() if i.field.startswith("other_claims")]
    assert others and not any(i.committed for i in others)


def test_speech_facts_are_committed_only_in_news_context_and_keep_the_minimum():
    from bist_harness.harness import evidence as ev

    items = ev.build_evidence(facts_analysis(), language="en")
    assert ev.missing_requirements(items, "NEWS_CONTEXT") == []
    assert ev.MINIMUM["NEWS_CONTEXT"] == (("news_count", (("get_news_events", "total"),)),)
    other = facts_analysis()
    other.intent = {"scenario": "MACRO_CONTEXT", "language": "en"}
    assert not any(
        i.committed for i in ev.build_evidence(other, language="en") if "transcript" in i.field
    )


@pytest.mark.parametrize("language", ["en", "tr"])
def test_speech_lines_precede_kap_line_in_template_answer(language):
    from bist_harness.harness.evidence import build_evidence
    from bist_harness.harness.validator import fallback_answer

    items = build_evidence(facts_analysis(language), language=language)
    committed = [i for i in items if i.committed]
    text = fallback_answer(committed, language, False)
    kap = "KAP"
    lines = text.splitlines()
    first_kap = next(n for n, line in enumerate(lines) if kap in line and "E" in line[:4])
    speech_lines = [n for n, line in enumerate(lines) if "Jane Speaker" in line]
    assert speech_lines and max(speech_lines) < first_kap
    context = "yalnızca bağlam" if language == "tr" else "context only"
    assert context in lines[speech_lines[0]]


def test_unverified_claim_number_never_in_shown_answer():
    from bist_harness.harness.evidence import build_evidence
    from bist_harness.harness.validator import DISCLAIMER, fallback_answer, validate_explanation

    items = build_evidence(facts_analysis(), language="en")
    committed = [i for i in items if i.committed]
    shown = fallback_answer(committed, "en", False)
    assert "7.3" not in shown and "5.25" not in shown and SECRET_SENTENCE not in shown
    labels = " ".join(f"[{i.label}]" for i in committed if "transcript" in i.field)
    text = f"The transcript segment was analysed {labels}.\n{DISCLAIMER['en']}"
    problems = validate_explanation(
        text,
        action="WATCH",
        eligible=("WATCH", "INVESTIGATE"),
        evidence=items,
        question="What did the speaker say?",
        language="en",
    )
    assert problems == []


def named_intent():
    from bist_harness.harness.intent import Intent

    return Intent("NEWS_CONTEXT", None, None, "2026-08-19", "2026-11-17", None, "en")


def test_model_speech_call_with_other_source_id_is_rejected_when_sources_named(approved):
    bad = machine.check_call(
        "LOAD_NEWS_AND_SPEECH_CONTEXT",
        "get_speech_features",
        {"source_id": "richmond_fed_jan_2026"},
        named_intent(),
        analysis_id="AN-1",
        question=BARKIN_Q,
    )
    assert bad is not None and bad[0] == "INTENT_MISMATCH" and "RICH-20251217" in bad[1]
    good = machine.check_call(
        "LOAD_NEWS_AND_SPEECH_CONTEXT",
        "get_speech_features",
        {"source_id": "RICH-20251217"},
        named_intent(),
        analysis_id="AN-1",
        question=BARKIN_Q,
    )
    assert good is None


def test_a_rejected_model_speech_call_is_a_wrong_call_and_the_harness_call_runs(approved):
    client = ScriptedClient(
        macro_intent(),
        [],
        [call("get_speech_features", source_id="invented_id")],
        *["{}"] * 6,
    )
    tools = FakeTools()
    analysis = machine.run_analysis(BARKIN_Q, client, call_tool=tools, today=TODAY, max_attempts=1)
    wrong = [c for c in analysis.tool_calls if not c.allowed]
    assert [(c.tool, c.arguments["source_id"], c.source) for c in wrong] == [
        ("get_speech_features", "invented_id", "model")
    ]
    ran = [c for c in analysis.tool_calls if c.allowed and c.tool == "get_speech_features"]
    assert [(c.arguments["source_id"], c.source) for c in ran] == [("RICH-20251217", "harness")]


def test_model_speech_call_unconstrained_without_named_source(approved):
    problem = machine.check_call(
        "LOAD_NEWS_AND_SPEECH_CONTEXT",
        "get_speech_features",
        {"source_id": "anything"},
        named_intent(),
        analysis_id="AN-1",
        question="Bankacılıkla ilgili son haberler neler?",
    )
    assert problem is None


# --- final fix wave: M2, M5, M6 ---------------------------------------------------------------
def test_a_malformed_list_row_means_no_list_not_an_exception(tmp_path, monkeypatch):
    path = write_list(tmp_path / "list.csv", ROWS)
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[2] = ",".join(lines[2].split(",")[:3])  # a short row: the other cells are missing
    path.write_text(chr(10).join(lines) + chr(10), encoding="utf-8", newline="")
    with pytest.raises(ValueError):
        sources.load_sources(path)
    monkeypatch.setattr(grounding, "APPROVED_PATH", path)
    assert grounding.speech_sources_named("Barkin said so") == []
    assert grounding.unknown_source_answer("en").startswith("This speech is not")


def test_an_exact_title_alone_does_not_ground_an_ordinary_macro_question(approved):
    assert grounding.speech_sources_named("What is the Fed's inflation target?") == []
    assert grounding.speech_sources_named("Fed'in inflation target nedir?") == []
    # with a speech noun, or in quotation marks, the title routes
    for question in (
        "What did the Fed's Inflation Target podcast say?",
        "The Fed's Inflation Target episode: summary?",
        "The Fed's Inflation Target röportajında ne söylendi?",
        'Summarise "The Fed\'s Inflation Target"',
        "Summarise “The Fed's Inflation Target”",
    ):
        assert grounding.speech_sources_named(question) == ["RICH-20240522"], question


def test_a_listed_speaker_with_an_unmatched_date_is_told_which_dates_exist(approved):
    client = ScriptedClient(macro_intent(language="en"))
    tools = FakeTools()
    question = (
        "What did Wolman say in the podcast, and how did XU100 move between "
        "2024-06-01 and 2024-06-28?"
    )
    analysis = machine.run_analysis(question, client, call_tool=tools, today=TODAY)
    assert analysis.outcome == "ANALYSIS_UNSAFE" and tools.calls == []  # no other date grounds
    assert "not in the approved list" not in analysis.answer
    assert "Alexander Wolman" in analysis.answer and "2024-05-22" in analysis.answer
    assert "Tom Barkin" not in analysis.answer  # only the speaker's own episodes
    turkish = machine.run_analysis(
        "Wolman podcast'inde ne dedi, XU100 2024-06-01 ile 2024-06-28 arasında?",
        ScriptedClient(macro_intent(language="tr")),
        call_tool=FakeTools(),
        today=TODAY,
    )
    assert "onaylı listede yok" not in turkish.answer and "2024-05-22" in turkish.answer
    # a really unlisted speaker keeps the old answer
    other = machine.run_analysis(
        "What did Powell say at his March 2026 press conference?",
        ScriptedClient(macro_intent(language="en")),
        call_tool=FakeTools(),
        today=TODAY,
    )
    assert "not in the approved list" in other.answer


@pytest.mark.parametrize(
    "question",
    [
        "Başkan faiz hakkında konuşmadı, USDTRY ne yaptı?",
        "Merkez bankası bu konuda konuşmayacak; kur nasıl?",
        "Fed faiz hakkında konuşmalı mı, XU100 ne yaptı?",
        "Kimse enflasyondan konuşmamış, USDTRY nasıl?",
        "Fed faiz konusunda konuşmaz; kur ne oldu?",
        "Konuşmadığı halde USDTRY yükseldi mi?",
    ],
)
def test_other_forms_of_the_verb_konusmak_are_not_a_speech_question(question):
    # re-review N2: negative, future, necessity and evidential forms of "konuşmak" start
    # with "konuşma" too, but they are the verb, not the noun "konuşma" (speech)
    assert grounding.is_speech_question(question) is False


@pytest.mark.parametrize(
    "question",
    [
        "Powell'ın konuşmasında faiz nasıl anlatıldı?",
        "Basın toplantısındaki konuşmada ne söylendi?",
        "Başkanın konuşmalarında enflasyon geçiyor mu?",
        "Son konuşmadan sonra kur ne yaptı?",
    ],
)
def test_the_noun_konusma_with_its_suffixes_is_still_a_speech_question(question):
    assert grounding.is_speech_question(question) is True


def test_the_verb_konusmak_does_not_count_as_a_title_noun(approved):
    question = "Faiz hakkında konuşmak istiyorum, The Fed's Inflation Target nedir?"
    assert grounding.speech_sources_named(question) == []

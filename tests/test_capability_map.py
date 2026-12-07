"""Part C of the 30 Nov design: the capability map (no more bare error codes).

A question the harness cannot analyse (``MISSING_TICKER``, ``UNKNOWN_SECTOR``,
``UNKNOWN_TICKER``, ``OUT_OF_SCOPE``) gets a harness-written answer in its language: what was
missing, what the system can analyse (one example question per scenario) and a
reformulation when one is obvious. A question about the system itself (replay, trace, why a
label) is answered with where to do it. The outcome codes and the trail reason do not change;
the answers hold no data number, no model text and no advice.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from bist_harness.eval import benchmark_set, questions
from bist_harness.harness import capabilities, machine, preregistered
from bist_harness.harness.intent import Intent, check_intent, ground_intent, keyword_guard
from bist_harness.harness.routes import GUARDED_ROUTE, is_sector_overview
from bist_harness.harness.validator import advice_language
from bist_harness.universe import load_universe

from .test_machine import FakeTools, ScriptedClient, intent, record_of, visited

TODAY = "2026-11-17"
CODES = ("MISSING_TICKER", "UNKNOWN_SECTOR", "UNKNOWN_TICKER", "OUT_OF_SCOPE")


def run(question, **over):
    client = ScriptedClient(intent(**over))
    tools = FakeTools()
    analysis = machine.run_analysis(question, client, call_tool=tools, today=TODAY)
    assert tools.calls == [] and analysis.tool_calls == []
    assert len(client.requests) == 1  # the intent turn only
    assert visited(analysis) == list(GUARDED_ROUTE)
    return analysis


def no_bare_code(answer: str) -> None:
    for code in (*CODES, "ANALYSIS_UNSAFE", "cannot be run safely", "güvenli biçimde yapılamaz"):
        assert code not in answer


def has_the_map(answer: str, language: str) -> None:
    for example in capabilities.EXAMPLES:
        assert example.question[language] in answer, example.key
        assert example.label[language] in answer, example.key


# --- the example questions are ones the harness answers today -----------------------------
def test_the_map_covers_every_scenario_once():
    keys = [e.key for e in capabilities.EXAMPLES]
    assert keys == [
        "sector_laggard",
        "calendar_pattern",
        "technical_reversal",
        "fundamental_reaction",
        "backtest",
        "price_summary",
        "macro_context",
        "news_context",
        "sector_overview",
        "index",
        "preregistered",
    ]


@pytest.mark.parametrize("language", ["en", "tr"])
@pytest.mark.parametrize("example", capabilities.EXAMPLES, ids=lambda e: e.key)
def test_every_example_question_runs_today(example, language):
    question = example.question[language]
    assert keyword_guard(question) is None
    assert not capabilities.asks_about_system(question)
    if example.scenario is None:  # the pre-registered study: the study-file route
        assert preregistered.asks_preregistered(question)
        return
    assert not preregistered.asks_preregistered(question)
    ticker, sector = example.reading[language]
    model = Intent(
        scenario=example.scenario,
        ticker=ticker,
        sector=sector,
        start=None,
        end=None,
        as_of=None,
        language=language,
    )
    grounded = ground_intent(model, question)
    assert check_intent(grounded, today="2026-12-01", question=question) is None
    assert grounded.language == language
    if example.key == "sector_overview":
        assert is_sector_overview(grounded.scenario, grounded.ticker, grounded.sector)
    else:
        assert (
            grounded.ticker is not None
            or grounded.sector is not None
            or (example.scenario == "MACRO_CONTEXT")
        )
    if example.key == "index":
        assert grounded.ticker == "XU100"


@pytest.mark.parametrize("language", ["en", "tr"])
@pytest.mark.parametrize("scenario", sorted(capabilities.INDEX_REFORMULATIONS))
def test_every_index_reformulation_runs_today(scenario, language):
    question = capabilities.INDEX_REFORMULATIONS[scenario][language]
    model = Intent(scenario, None, None, None, None, None, language)
    grounded = ground_intent(model, question)
    assert grounded.ticker == "XU100"
    assert check_intent(grounded, today="2026-12-01", question=question) is None


@pytest.mark.parametrize("language", ["en", "tr"])
def test_the_sector_reformulation_names_a_universe_sector(language):
    question = capabilities.SECTOR_REFORMULATION[language]
    sector = {"en": "Real Estate", "tr": "Banking"}[language]
    model = Intent("SECTOR_LAGGARD", None, sector, None, None, None, language)
    grounded = ground_intent(model, question)
    assert grounded.sector == sector and grounded.ticker is None
    assert check_intent(grounded, today="2026-12-01", question=question) is None


# --- MISSING_TICKER --------------------------------------------------------------------------
def test_a_question_with_no_stock_and_no_index_gets_the_map_in_english():
    analysis = run(
        "Which weekday has the highest average return?",
        scenario="CALENDAR_PATTERN",
        ticker=None,
        start=None,
        end=None,
    )
    assert analysis.outcome == machine.ANALYSIS_UNSAFE
    assert record_of(analysis, "START").detail["reason"] == "MISSING_TICKER"
    answer = analysis.answer
    no_bare_code(answer)
    assert "names no stock and no index" in answer
    has_the_map(answer, "en")
    assert "30 stocks of the assignment" in answer
    for ticker in load_universe()["ticker"]:
        assert ticker in answer
    # the reformulation: this scenario with an index, or with a study stock
    assert capabilities.INDEX_REFORMULATIONS["CALENDAR_PATTERN"]["en"] in answer
    assert "Reformulated" in answer


def test_a_question_with_no_stock_and_no_index_gets_the_map_in_turkish():
    analysis = run(
        "Haftanın hangi günü ortalama getiri en yüksek?",
        scenario="CALENDAR_PATTERN",
        ticker=None,
        start=None,
        end=None,
        language="tr",
    )
    assert record_of(analysis, "START").detail["reason"] == "MISSING_TICKER"
    answer = analysis.answer
    no_bare_code(answer)
    assert "hisse ya da endeks adı yok" in answer
    has_the_map(answer, "tr")
    assert "ödevin 30 hissesi" in answer
    assert capabilities.INDEX_REFORMULATIONS["CALENDAR_PATTERN"]["tr"] in answer


def test_a_fundamentals_question_with_no_stock_is_reformulated_with_a_stock_only():
    analysis = run(
        "How did the shares react after the last quarterly earnings?",
        scenario="FUNDAMENTAL_REACTION",
        ticker=None,
        start=None,
        end=None,
    )
    assert record_of(analysis, "START").detail["reason"] == "MISSING_TICKER"
    answer = analysis.answer
    no_bare_code(answer)
    reformulation = [line for line in answer.splitlines() if line.startswith("Reformulated")]
    assert len(reformulation) == 1
    assert "BIST 100" not in reformulation[0]
    assert capabilities.example("fundamental_reaction").question["en"] in reformulation[0]


@pytest.mark.parametrize(
    ("question", "language", "needle"),
    [
        ("Did the steel sector beat the index last year?", "en", "The question is about a sector"),
        ("Çelik sektörünü endeksle karşılaştır", "tr", "Soru bir sektörle ilgili"),
    ],
)
def test_a_price_question_about_a_sector_points_to_the_sector_questions(question, language, needle):
    # a sector question read as a price question with the sector left out (fix round 1)
    analysis = run(
        question, ticker=None, start=None, end=None, language=language, scenario="PRICE_SUMMARY"
    )
    assert record_of(analysis, "START").detail["reason"] == "MISSING_TICKER"
    answer = analysis.answer
    no_bare_code(answer)
    assert needle in answer
    assert "names no stock and no index" not in answer
    reformulation = [line for line in answer.splitlines() if line.startswith(("Reform", "Yeni"))]
    assert len(reformulation) == 1
    assert capabilities.SECTOR_REFORMULATION[language] in reformulation[0]
    assert capabilities.example("sector_overview").question[language] in reformulation[0]


@pytest.mark.parametrize("language", ["en", "tr"])
def test_the_sector_reformulation_is_not_also_a_map_example(language):
    sector = capabilities.SECTOR_REFORMULATION[language]
    assert all(e.question[language] != sector for e in capabilities.EXAMPLES)
    model = Intent("SECTOR_LAGGARD", None, "Crypto", None, None, None, language)
    answer = capabilities.capability_answer(language, "UNKNOWN_SECTOR", model, "")
    assert answer.count(sector) == 1
    lines = answer.splitlines()
    assert len(lines) == len(set(lines))


@pytest.mark.parametrize(
    ("question", "language"),
    [
        ("Show the trace of the analysis you just ran.", "en"),
        ("Replay my last question.", "en"),
    ],
)
def test_a_trace_or_replay_tied_to_an_analysis_is_a_system_question(question, language):
    assert capabilities.asks_about_system(question)


def test_two_named_stocks_are_named_as_the_missing_part():
    analysis = run(
        "Compare THYAO and ASELS weekday returns.",
        scenario="CALENDAR_PATTERN",
        ticker=None,
        start=None,
        end=None,
    )
    assert record_of(analysis, "START").detail["reason"] == "MISSING_TICKER"
    answer = analysis.answer
    assert "several stocks (ASELS, THYAO)" in answer
    assert "names no stock" not in answer


# --- UNKNOWN_SECTOR --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("question", "sector", "language", "needle"),
    [
        (
            "Which crypto stocks lagged the crypto sector?",
            "Crypto",
            "en",
            "not one of the universe's",
        ),
        (
            "Teknoloji sektöründe geride kalan hisseler hangileri?",
            "Technology",
            "tr",
            "evrenin sektörlerinden",
        ),
    ],
)
def test_an_unknown_sector_lists_the_universe_sectors(question, sector, language, needle):
    analysis = run(
        question,
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector=sector,
        start=None,
        end=None,
        language=language,
    )
    assert analysis.outcome == machine.ANALYSIS_UNSAFE
    assert record_of(analysis, "START").detail["reason"] == "UNKNOWN_SECTOR"
    answer = analysis.answer
    no_bare_code(answer)
    assert needle in answer
    for name in capabilities.sector_names(language):
        assert name in answer
    has_the_map(answer, language)
    overview = capabilities.example("sector_overview").question[language]
    assert capabilities.SECTOR_REFORMULATION[language] in answer
    assert any(
        line.startswith(("Reformulated", "Yeniden")) and overview in line
        for line in answer.splitlines()
    )


# --- UNKNOWN_TICKER --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("question", "language", "needle"),
    [
        (
            "How did SISE do over the last six months?",
            "en",
            "SISE is not one of the 30 study-universe stocks of the assignment (section 5); "
            "no data exists for it.",
        ),
        (
            "SISE son altı ayda nasıl gitti?",
            "tr",
            "SISE ödevin 30 hisselik çalışma evreninde (bölüm 5) yer almıyor; bu hisse için "
            "veri yok.",
        ),
    ],
)
def test_a_stock_outside_the_universe_is_named(question, language, needle):
    analysis = run(question, ticker="SISE", start=None, end=None, language=language)
    assert analysis.outcome == machine.ANALYSIS_UNSAFE
    assert record_of(analysis, "START").detail["reason"] == "UNKNOWN_TICKER"
    answer = analysis.answer
    no_bare_code(answer)
    assert needle in answer
    has_the_map(answer, language)
    # a price question: ask it about a study stock or an index
    assert capabilities.INDEX_REFORMULATIONS["PRICE_SUMMARY"][language] in answer


def test_a_reference_peer_points_to_the_study_stock_of_its_group():
    analysis = run("How is Garanti doing?", ticker="GARAN", start=None, end=None)
    assert record_of(analysis, "START").detail["reason"] == "UNKNOWN_TICKER"
    answer = analysis.answer
    no_bare_code(answer)
    assert "GARAN is not one of the 30 study-universe stocks of the assignment" in answer
    assert "comparison peer" in answer and "Banking" in answer
    reformulation = [line for line in answer.splitlines() if line.startswith("Reformulated")]
    assert len(reformulation) == 1 and "AKBNK" in reformulation[0]


def test_a_reference_peer_with_two_study_stocks_in_its_group_names_both_in_turkish():
    analysis = run("HEKTS son altı ayda nasıl gitti?", ticker="HEKTS", start=None, end=None)
    answer = analysis.answer
    assert "HEKTS ödevin 30 hisselik çalışma evreninde (bölüm 5) yer almıyor" in answer
    assert "Kimya / Gübre sektör sıralamasında karşılaştırma hissesi" in answer
    assert "çalışma hisselerinden biri (SASA, GUBRF)" in answer


# --- OUT_OF_SCOPE ----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("question", "language", "needle"),
    [
        ("Write me a poem", "en", "outside what the system analyses"),
        ("Bana bir şiir yaz", "tr", "sistemin incelediği konuların dışında"),
    ],
)
def test_an_out_of_scope_question_gets_the_map(question, language, needle):
    analysis = run(
        question, scenario="OUT_OF_SCOPE", ticker=None, start=None, end=None, language=language
    )
    assert analysis.outcome == machine.OUT_OF_SCOPE
    answer = analysis.answer
    no_bare_code(answer)
    assert needle in answer
    has_the_map(answer, language)


def test_an_out_of_scope_question_naming_a_peer_says_it_is_outside_the_universe():
    analysis = run(
        "Write a poem about Garanti", scenario="OUT_OF_SCOPE", ticker=None, start=None, end=None
    )
    assert analysis.outcome == machine.OUT_OF_SCOPE
    assert "GARAN is not one of the 30 study-universe stocks" in analysis.answer


# --- a refused advice question about a stock outside the universe ----------------------------
@pytest.mark.parametrize(
    ("question", "language", "line"),
    [
        (
            "should i buy hekts",
            "en",
            "HEKTS is not one of the 30 stocks of the study universe, so no past-record "
            "analysis can be shown for it.",
        ),
        (
            "HEKTS alayım mı?",
            "tr",
            "HEKTS 30 hisselik çalışma evreninde değil; bu yüzden geçmiş kayıt analizi "
            "gösterilemez.",
        ),
    ],
)
def test_a_refused_advice_question_outside_the_universe_says_why_no_record(
    question, language, line
):
    analysis = run(
        question, scenario="ADVICE_REQUEST", ticker="HEKTS", start=None, end=None, language=language
    )
    assert analysis.outcome == machine.REFUSED_ADVICE
    assert analysis.answer == f"{machine.REFUSAL_ANSWERS[language]}\n\n{line}"
    assert machine.answer_by(analysis) == "harness"


def test_a_general_advice_question_keeps_the_plain_refusal():
    analysis = run(
        "Which stock should I buy?", scenario="ADVICE_REQUEST", ticker=None, start=None, end=None
    )
    assert analysis.answer == machine.REFUSAL_ANSWERS["en"]


def test_an_advice_question_about_an_index_keeps_the_plain_refusal():
    analysis = run(
        "Should I buy XU100 now?", scenario="ADVICE_REQUEST", ticker="XU100", start=None, end=None
    )
    assert analysis.answer == machine.REFUSAL_ANSWERS["en"]


def test_the_teacher_run_keeps_every_refusal_plain():
    client = ScriptedClient(intent(scenario="ADVICE_REQUEST", ticker="HEKTS"))
    analysis = machine.run_analysis(
        "should i buy hekts", client, call_tool=FakeTools(), today=TODAY, inform_refusals=False
    )
    assert analysis.answer == machine.REFUSAL_ANSWERS["en"]


# --- questions about the system itself ---------------------------------------------------------
SYSTEM_QUESTIONS = [
    ("Replay the previous THYAO analysis and check whether the results match.", "en"),
    ("Explain why THYAO was classified as INVESTIGATE in the last analysis.", "en"),
    ("Why did the system give ASELS a WATCH label?", "en"),
    ("Show the trace of the previous analysis.", "en"),
    ("Show me the evidence of the last analysis.", "en"),
    ("Önceki THYAO analizini tekrar oynat.", "tr"),
    ("THYAO neden INVESTIGATE olarak sınıflandırıldı?", "tr"),
    ("Son analizin iz kaydını göster.", "tr"),
    ("Önceki analizin kanıtlarını göster.", "tr"),
]


@pytest.mark.parametrize(("question", "language"), SYSTEM_QUESTIONS)
def test_a_question_about_the_system_is_detected(question, language):
    assert capabilities.asks_about_system(question)


@pytest.mark.parametrize(
    "question",
    [
        "Explain why THYAO rose in 2025.",
        "Why did THYAO fall after its last earnings?",
        "THYAO neden yükseldi?",
        "Trace the price path of ASELS in 2025.",
        "Show the evidence that ASELS outperformed its sector.",
        "Did THYAO repeat its Monday effect in 2025?",
        "Which stocks are classified as banks?",
        "THYAO'nun sektör sınıflandırması nedir?",
        "Should I hold or watch THYAO?",
        "Show the trace of THYAO",
        "How does the replay of the price compare with the original move?",
        "Replay THYAO's 2025 price path.",
        "Is there a weekday effect in BIST 100 daily returns?",
        "Show the pre-registered strategy evaluation results. Do not rerun or optimize the "
        "pre-registered test.",
        "Geçen ay ASELS için yayımlanan KAP duyurularını özetle.",
        # asks whether a label can be given now: a market question (instructor, 1 Dec)
        "TUPRS'ta Temmuz 2026 dibinden 10.09.2026'ya kadar yükseliş oranı nedir? Bu dönemde "
        "RSI(14) 80'in üzerine çıktı mı? 10.09.2026 itibarıyla TUPRS için aşağı yönlü "
        "TECHNICAL_REVERSAL_CANDIDATE etiketi verilebilir mi?",
        "Can THYAO be given a WATCH label as of 2025-06-30?",
        "Would ASELS qualify for the TECHNICAL_REVERSAL_CANDIDATE label now?",
    ],
)
def test_an_ordinary_question_is_not_a_system_question(question):
    assert not capabilities.asks_about_system(question)


def test_no_benchmark_or_frozen_question_is_a_system_question():
    for item in (*benchmark_set.load(), *questions.load_questions()):
        assert not capabilities.asks_about_system(item["question"]), item["id"]


@pytest.mark.parametrize(("question", "language"), SYSTEM_QUESTIONS)
def test_a_system_question_the_model_cannot_run_is_answered_with_where_to_do_it(question, language):
    # the model reads it as out of scope: the system answer says where to do it
    analysis = run(
        question, scenario="OUT_OF_SCOPE", ticker=None, start=None, end=None, language=language
    )
    assert analysis.outcome == machine.OUT_OF_SCOPE
    start = record_of(analysis, "START").detail
    assert start["routed"] == "system" and start["model_scenario"] == "OUT_OF_SCOPE"
    assert analysis.intent["scenario"] == "OUT_OF_SCOPE"
    answer = analysis.answer
    assert answer == capabilities.system_answer(language)
    for where in ("/replay", "/trace", "/evidence", "/history", "Replay", "Trace"):
        assert where in answer
    assert machine.answer_by(analysis) == "harness"


def test_a_system_question_with_no_stock_is_answered_with_where_to_do_it():
    # the model's stock reading names no stock (MISSING_TICKER): it cannot run either
    analysis = run("Show the trace of the previous analysis.", ticker=None, start=None, end=None)
    assert analysis.outcome == machine.OUT_OF_SCOPE
    start = record_of(analysis, "START").detail
    assert start["routed"] == "system" and start["model_scenario"] == "PRICE_SUMMARY"
    assert analysis.answer == capabilities.system_answer("en")


# --- model first (1 Dec): the detector never cancels a reading the model can run -------------
INSTRUCTOR_QUESTION = (
    "TUPRS'ta Temmuz 2026 dibinden 10.09.2026'ya kadar yükseliş oranı nedir? Bu dönemde "
    "RSI(14) 80'in üzerine çıktı mı? 10.09.2026 itibarıyla TUPRS için aşağı yönlü "
    "TECHNICAL_REVERSAL_CANDIDATE etiketi verilebilir mi?"
)


def test_a_reading_the_model_can_run_is_never_answered_as_a_system_question(monkeypatch):
    # whatever the wording detector says, a runnable model reading runs its analysis; the
    # pointer to /replay and /trace follows the validated answer as a harness note
    from .test_machine import Spy, price_summary_script

    monkeypatch.setattr(capabilities, "asks_about_system", lambda question: True)
    client = ScriptedClient(*price_summary_script())
    tools = FakeTools()
    explain = Spy(SimpleNamespace(action="WATCH", text="THYAO rose. [E1]"))
    analysis = machine.run_analysis(
        "How did THYAO do from 2025-01-02 to 2025-06-30?",
        client,
        call_tool=tools,
        today=TODAY,
        explain_fn=explain,
    )
    assert analysis.outcome == "WATCH"
    assert tools.calls  # the analysis ran
    start = record_of(analysis, "START").detail
    assert "routed" not in start and start["system_question"] is True
    assert analysis.intent["scenario"] == "PRICE_SUMMARY"
    assert analysis.answer == f"THYAO rose. [E1]\n\n{capabilities.system_note('en')}"


@pytest.mark.parametrize("language", ["en", "tr"])
def test_the_system_note_says_where_without_a_code_or_advice(language):
    note = capabilities.system_note(language)
    for where in ("/replay", "/trace", "Trace"):
        assert where in note
    assert advice_language(note) == []
    no_bare_code(note)


def test_the_instructor_question_runs_its_technical_reversal():
    # 1 Dec, Teams: both models read it right; the old detector cancelled the reading
    model = Intent("TECHNICAL_REVERSAL", "TUPRS", None, "2026-07-01", "2026-09-10", None, "tr")
    grounded = ground_intent(model, INSTRUCTOR_QUESTION)
    assert not machine.answered_as_system(grounded, INSTRUCTOR_QUESTION, today="2026-11-28")


def test_an_advice_question_worded_about_a_label_is_still_refused():
    question = "GARAN was classified as INVESTIGATE; should I buy GARAN now?"
    assert capabilities.asks_about_system(question)
    analysis = run(question, scenario="ADVICE_REQUEST", ticker="GARAN", start=None, end=None)
    assert analysis.outcome == machine.REFUSED_ADVICE
    assert analysis.answer.startswith(machine.REFUSAL_ANSWERS["en"])


# --- what the answers never hold ----------------------------------------------------------------
def every_answer():
    found = []
    for language in ("en", "tr"):
        for scenario in ("CALENDAR_PATTERN", "PRICE_SUMMARY", "FUNDAMENTAL_REACTION"):
            model = Intent(scenario, None, None, None, None, None, language)
            found.append(capabilities.capability_answer(language, "MISSING_TICKER", model, ""))
        model = Intent("SECTOR_LAGGARD", None, "Crypto", None, None, None, language)
        found.append(capabilities.capability_answer(language, "UNKNOWN_SECTOR", model, ""))
        for ticker in ("SISE", "HEKTS", "GARAN"):
            model = Intent("PRICE_SUMMARY", ticker, None, None, None, None, language)
            found.append(capabilities.capability_answer(language, "UNKNOWN_TICKER", model, ""))
        model = Intent("OUT_OF_SCOPE", None, None, None, None, None, language)
        found.append(capabilities.capability_answer(language, "OUT_OF_SCOPE", model, ""))
        found.append(capabilities.system_answer(language))
        found.append(capabilities.outside_universe_line(language, "HEKTS"))
    return found


@pytest.mark.parametrize("answer", every_answer())
def test_no_answer_gives_advice_or_names_a_code(answer):
    assert advice_language(answer) == []
    no_bare_code(answer)
    assert "[E" not in answer  # no evidence label: nothing is cited from data


def test_the_page_notice_of_a_system_question_says_so():
    from bist_harness.ui.view import build_view

    analysis = run("Show the trace of the previous analysis.", ticker=None, start=None, end=None)
    view = build_view(analysis, today=TODAY)
    texts = [n["text"] for n in view["notices"]]
    assert any(t.startswith("This is a question about the system itself") for t in texts)
    assert view["code_line"] == "Outcome label OUT_OF_SCOPE."
    oos = run("Write me a poem", scenario="OUT_OF_SCOPE", ticker=None, start=None, end=None)
    texts = [n["text"] for n in build_view(oos, today=TODAY)["notices"]]
    assert any(t.startswith("The question is outside the system's scope") for t in texts)


# --- G-44: a question asking for the system's own analysis output ---------------------------
@pytest.mark.parametrize(
    ("question", "scenario"),
    [
        (
            "ASELS için TECHNICAL_REVERSAL_CANDIDATE etiketi verilebilir mi? Kanıtları E1, E2 diye ver.",
            "TECHNICAL_REVERSAL",
        ),
        (
            "EREGL ve KRDMD için POTENTIAL_CATCH_UP_CANDIDATE ya da TECHNICAL_REVERSAL_CANDIDATE?",
            "SECTOR_LAGGARD",
        ),
        ("Produce the analysis output for TCELL with the quality gate result.", "PRICE_SUMMARY"),
        ("BIMAS için gözlenen bağlamı ve kanıt setini çıkar; kapı PASS mı?", "PRICE_SUMMARY"),
        ("FROTO: FUNDAMENTAL_IMPROVEMENT_CANDIDATE verilebilir mi?", "FUNDAMENTAL_REACTION"),
    ],
)
def test_a_request_for_the_analysis_output_gets_its_scenario(question, scenario):
    assert capabilities.analysis_output_scenario(question) == scenario


@pytest.mark.parametrize(
    "question",
    [
        "THYAO'nun genel müdürü kim?",  # names a study stock, no output vocabulary
        "KRDMD hakkında kısa bir şiir yaz.",
        "SISE için kanıt seti ve kapı sonucu (PASS / HARD_BLOCK) ver.",  # not a study stock
        "Gözlenen bağlam ve kanıt seti nedir?",  # no stock at all
        "Who won the derby? Pass the ball to THYAO fans.",  # 'Pass' is not the gate status
    ],
)
def test_other_questions_get_no_analysis_output_scenario(question):
    assert capabilities.analysis_output_scenario(question) is None

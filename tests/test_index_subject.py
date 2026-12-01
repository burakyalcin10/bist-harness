"""Part A of the 30 Nov design: an index (XU100, XU030, XBANK, XUSIN) as the subject of a
price, technical or calendar question.

Grounding is deterministic, like a company name grounding a ticker: when the model leaves
the ticker out of a CALENDAR_PATTERN, PRICE_SUMMARY or TECHNICAL_REVERSAL intent and the
question names one index, the ticker becomes that index code. A named study stock wins.
"""

from __future__ import annotations

import pytest

from bist_harness.data import snapshot
from bist_harness.harness import routes
from bist_harness.harness.intent import (
    INDEX_SUBJECT_SCENARIOS,
    Intent,
    check_intent,
    ground_intent,
    named_index,
)

TODAY = "2026-11-17"
WEEKDAY_QUESTION = (
    "Test weekday effects in BIST 100 daily returns. Compare mean and median returns, "
    "volatility and positive-return frequency for each weekday; Cite data dates and "
    "Evidence IDs; no investment advice."
)


def model_intent(scenario="CALENDAR_PATTERN", ticker=None, sector=None, language="en"):
    return Intent(
        scenario=scenario,
        ticker=ticker,
        sector=sector,
        start=None,
        end=None,
        as_of=None,
        language=language,
    )


def test_the_index_subject_scenarios_are_the_price_technical_and_calendar_ones():
    assert set(INDEX_SUBJECT_SCENARIOS) == {
        "CALENDAR_PATTERN",
        "PRICE_SUMMARY",
        "TECHNICAL_REVERSAL",
    }
    assert set(routes.INDEX_ROUTES) == set(INDEX_SUBJECT_SCENARIOS)


@pytest.mark.parametrize(
    ("question", "code"),
    [
        (WEEKDAY_QUESTION, "XU100"),
        ("How did BIST100 move in the last six months?", "XU100"),
        ("XU100 RSI dönüş olayları ne gösteriyor?", "XU100"),
        ("BIST 100 endeksi geçen yıl nasıl hareket etti?", "XU100"),
        ("BIST-100 haftanın günlerine göre nasıl getiri verdi?", "XU100"),
        ("Endeks son üç ayda nasıl gitti?", "XU100"),
        ("Piyasa endeksi geçen yıl ne kadar değişti?", "XU100"),
        ("Ana endeks haftanın hangi gününde daha çok yükseldi?", "XU100"),
        ("BIST 30 getirileri gün gün nasıl dağılıyor?", "XU030"),
        ("Is there a weekday effect in XU030?", "XU030"),
        ("How did the bank index trade this year?", "XBANK"),
        ("Banka endeksi son çeyrekte nasıl gitti?", "XBANK"),
        ("XBANK destek ve direnç seviyeleri neler?", "XBANK"),
        ("How did the industrials index move last year?", "XUSIN"),
        ("Sanayi endeksi geçen yıl nasıl seyretti?", "XUSIN"),
        ("XUSIN haftanın günü etkisi", "XUSIN"),
    ],
)
def test_a_question_naming_one_index_names_its_code(question, code):
    assert named_index(question) == code
    assert code in snapshot.INDEX_SYMBOLS


@pytest.mark.parametrize(
    "question",
    [
        "On the BIST 100 universe, examine whether repeatable patterns appear.",
        "BIST 100 hisseleri arasında en çok yükselen hangisi?",
        "Which BIST 100 stocks lagged their sector?",
        "THYAO'nun göreceli güç endeksi ne durumda?",
        "Relative strength index readings of the market",
        "BIST 100 ve BIST 30 endeksleri nasıl gitti?",  # two indices: none chosen
        "Tüketici fiyat endeksi geçen ay ne oldu?",
        "How did the market do?",
        # fix round 1: an index outside the four codes, another qualifier, "endeksli"
        "BIST 50 endeksi geçen yıl nasıl gitti?",
        "BIST Teknoloji endeksi son üç ayda ne yaptı?",
        "Ulaştırma sektör endeksi haftanın günlerine göre nasıl?",
        "Volatilite endeksi geçen ay yükseldi mi?",
        "Enflasyona endeksli tahviller nasıl getiri verdi?",
        "XU050 cuma getirileri ortalamadan yüksek miydi?",
        "BIST 50 ile BIST 100 endeksini karşılaştır.",
        # fix round 1: a stock word anywhere means the index's stocks, not its series
        "BIST 100'deki hisseler haftanın günlerine göre nasıl?",
        "BIST 100 içindeki hisselerde dönüş olayları ne gösteriyor?",
        "Weekday returns of BIST 100 constituent stocks",
        "How did bank stocks in BIST 100 move last year?",
        "BIST 100 bankacılık hisseleri son çeyrekte nasıl gitti?",
        "Endeksteki şirketler geçen yıl nasıl seyretti?",
    ],
)
def test_a_question_without_exactly_one_index_subject_names_none(question):
    assert named_index(question) is None


@pytest.mark.parametrize(
    "question",
    [
        "Compare THYAO and ASELS weekday returns against BIST 100.",
        "THYAO ve ASELS'in BIST 100'e göre teknik dönüşleri",
    ],
)
def test_several_named_stocks_are_never_replaced_by_an_index(question):
    for model_ticker in (None, "TUPRS"):
        grounded = ground_intent(model_intent(ticker=model_ticker), question)
        assert grounded.ticker is None


@pytest.mark.parametrize("scenario", ["CALENDAR_PATTERN", "PRICE_SUMMARY", "TECHNICAL_REVERSAL"])
def test_the_weekday_question_grounds_the_index_when_the_model_left_the_ticker_out(scenario):
    grounded = ground_intent(model_intent(scenario), WEEKDAY_QUESTION)
    assert grounded.ticker == "XU100"
    assert grounded.grounded["ticker"] == [None, "XU100"]
    assert check_intent(grounded, today=TODAY, question=WEEKDAY_QUESTION) is None


@pytest.mark.parametrize(
    ("question", "code"),
    [
        ("BIST 30 getirileri gün gün nasıl dağılıyor?", "XU030"),
        ("Banka endeksi son çeyrekte nasıl gitti?", "XBANK"),
        ("Sanayi endeksi geçen yıl nasıl seyretti?", "XUSIN"),
    ],
)
def test_each_index_is_grounded_by_its_turkish_name(question, code):
    grounded = ground_intent(model_intent("PRICE_SUMMARY", language="tr"), question)
    assert grounded.ticker == code


@pytest.mark.parametrize(
    "question",
    [
        "Compare THYAO with BIST 100 over the weekdays.",
        "THYAO'nun BIST 100 endeksine göre haftanın günü etkisi var mı?",
    ],
)
def test_a_named_study_stock_wins_over_an_index(question):
    grounded = ground_intent(model_intent(), question)
    assert grounded.ticker == "THYAO"


@pytest.mark.parametrize("scenario", ["SECTOR_LAGGARD", "FUNDAMENTAL_REACTION", "BACKTEST"])
def test_scenarios_that_need_a_stock_are_not_grounded_to_an_index(scenario):
    grounded = ground_intent(model_intent(scenario), WEEKDAY_QUESTION)
    assert grounded.ticker is None
    assert "ticker" not in grounded.grounded


def test_a_sector_intent_is_not_grounded_to_an_index():
    grounded = ground_intent(model_intent("PRICE_SUMMARY", sector="Banking"), WEEKDAY_QUESTION)
    assert grounded.ticker is None


def test_the_models_index_code_is_kept_when_the_question_names_that_index():
    grounded = ground_intent(model_intent(ticker="XU100"), WEEKDAY_QUESTION)
    assert grounded.ticker == "XU100"
    assert "ticker" not in grounded.grounded


def test_an_ungrounded_model_stock_gives_way_to_the_named_index():
    grounded = ground_intent(model_intent(ticker="ASELS"), WEEKDAY_QUESTION)
    assert grounded.ticker == "XU100"
    assert grounded.grounded["ticker"] == ["ASELS", "XU100"]


def make(**over):
    base = dict(
        scenario="CALENDAR_PATTERN",
        ticker="XU100",
        sector=None,
        start="2026-01-01",
        end="2026-03-31",
        as_of=None,
        language="en",
    )
    base.update(over)
    return Intent(**base)


@pytest.mark.parametrize("scenario", ["CALENDAR_PATTERN", "PRICE_SUMMARY", "TECHNICAL_REVERSAL"])
@pytest.mark.parametrize("code", ["XU100", "XU030", "XBANK", "XUSIN", "xu100"])
def test_check_intent_accepts_an_index_for_the_price_technical_and_calendar_scenarios(
    scenario, code
):
    assert check_intent(make(scenario=scenario, ticker=code), today=TODAY) is None


@pytest.mark.parametrize("scenario", ["SECTOR_LAGGARD", "FUNDAMENTAL_REACTION", "BACKTEST"])
def test_check_intent_rejects_an_index_where_a_stock_is_needed(scenario):
    assert check_intent(make(scenario=scenario), today=TODAY) == "UNKNOWN_TICKER"


def test_check_intent_still_rejects_an_unknown_symbol():
    assert check_intent(make(ticker="XU999"), today=TODAY) == "UNKNOWN_TICKER"
    assert check_intent(make(ticker=None), today=TODAY) == "MISSING_TICKER"


# --- route: no strategy backtest on an index (the run_backtest universe is the 30 stocks) --
@pytest.mark.parametrize("scenario", ["CALENDAR_PATTERN", "TECHNICAL_REVERSAL"])
def test_an_index_run_of_a_candidate_scenario_takes_the_context_tail(scenario):
    route = routes.route_for(scenario, "XU100")
    assert "RUN_BACKTEST" not in route and "PREVIEW_STRATEGIES" not in route
    assert route[-5:] == routes._CONTEXT_TAIL
    for state in routes.MANDATORY:
        assert state in route
    # the analysis states before the tail are the scenario's own
    assert (
        route[: -len(routes._CONTEXT_TAIL)]
        == routes.ROUTES[scenario][: -len(routes._CANDIDATE_TAIL)]
    )


def test_a_stock_run_keeps_its_route():
    for scenario, route in routes.ROUTES.items():
        assert routes.route_for(scenario, "ASELS") == route
        assert routes.route_for(scenario, None) == route
    assert routes.route_for("PRICE_SUMMARY", "XU100") == routes.ROUTES["PRICE_SUMMARY"]


# --- K-162 madde 2: natural wording of the main index grounds XU100 --------------------------
NATURAL_INDEX_QUESTIONS = [
    ("BIST'te endeks hafta içi etkisi gösteriyor mu?", "CALENDAR_PATTERN", "tr"),
    ("BIST'te endeks haftanın hangi günü yükselir", "CALENDAR_PATTERN", "tr"),
    ("BIST endeksi geçen yıl nasıl gitti?", "PRICE_SUMMARY", "tr"),
    ("Borsa endeksi cuma günleri yükseliyor mu?", "CALENDAR_PATTERN", "tr"),
    ("Genel endeks nasıl", "PRICE_SUMMARY", "tr"),
    ("BIST'teki endeks son üç ayda nasıl gitti?", "PRICE_SUMMARY", "tr"),
    ("Borsa İstanbul endeksinin destek ve direnç seviyeleri neler?", "TECHNICAL_REVERSAL", "tr"),
    ("Is there a weekday effect in the index?", "CALENDAR_PATTERN", "en"),
    ("How did the index do last year?", "PRICE_SUMMARY", "en"),
    ("How did the market index move in the last six months?", "PRICE_SUMMARY", "en"),
    ("Weekday returns of the BIST index", "CALENDAR_PATTERN", "en"),
    ("Where are the support and resistance levels of the main index?", "TECHNICAL_REVERSAL", "en"),
]


@pytest.mark.parametrize(("question", "scenario", "language"), NATURAL_INDEX_QUESTIONS)
def test_natural_wording_of_the_main_index_names_xu100(question, scenario, language):
    assert named_index(question) == "XU100"
    grounded = ground_intent(model_intent(scenario, language=language), question)
    assert grounded.ticker == "XU100"
    assert grounded.grounded["ticker"] == [None, "XU100"]
    assert check_intent(grounded, today=TODAY, question=question) is None


@pytest.mark.parametrize("phrase", ["the market index", "the BIST index"])
def test_the_bare_phrases_name_xu100(phrase):
    assert named_index(phrase) == "XU100"


@pytest.mark.parametrize(
    "question",
    [
        "How did the index fund do last year?",
        "Do index-linked bonds pay more in inflation?",
        "What does the RSI index of THYAO show?",
        "THYAO güç endeksi ne gösteriyor?",
        "Fiyat endeksi geçen ay ne oldu?",
        "Did the volatility index rise last month?",
        "How did the consumer price index change in 2025?",
        "The relative strength index of the market",
        "Endeks fonu geçen yıl ne getirdi?",
        "Borsa endeksli fonlar nasıl getiri verdi?",
        "BIST'te sektör endeksi nasıl gitti?",
        "BIST endeksindeki hisseler nasıl gitti?",
        "Which stocks of the index rose most?",
        "Is there a weekday effect in the index of industrial production?",
        "THYAO ve ASELS'in endekse göre haftanın günü etkisi",
        "How did the index futures trade last month?",
        "BIST 50 endeksi geçen yıl nasıl gitti?",
    ],
)
def test_other_index_wording_names_none(question):
    assert named_index(question) is None


def test_natural_index_wording_never_replaces_a_named_stock():
    grounded = ground_intent(model_intent(), "Is there a weekday effect in THYAO and the index?")
    assert grounded.ticker == "THYAO"


@pytest.mark.parametrize(
    "question",
    [
        "Did the steel sector beat the index last year?",
        "Çelik sektörünü endeksle karşılaştır",
        "How did banks do against the index?",
        "How did the banking sector do against the index?",
        "Bankacılık sektörü BIST 100'e göre nasıl gitti?",
        "Telekom sektörü haftanın günlerine göre endeksten farklı mı?",
        "How did the technology sector do against BIST 100?",
    ],
)
@pytest.mark.parametrize("scenario", ["CALENDAR_PATTERN", "PRICE_SUMMARY", "TECHNICAL_REVERSAL"])
def test_a_question_naming_a_sector_never_becomes_an_index_question(question, scenario):
    grounded = ground_intent(model_intent(scenario), question)
    assert grounded.ticker is None
    assert "ticker" not in grounded.grounded
    assert check_intent(grounded, today=TODAY, question=question) == "MISSING_TICKER"


@pytest.mark.parametrize("scenario", ["PRICE_SUMMARY", "SECTOR_LAGGARD"])
def test_frozen_am19_keeps_its_route(scenario):
    # the frozen question is read from the set (a test file never copies its text)
    from bist_harness.eval import questions

    question = next(q for q in questions.load_questions() if q["id"] == "AM-19")["question"]
    without_sector = ground_intent(model_intent(scenario), question)
    assert without_sector.ticker is None
    if scenario == "PRICE_SUMMARY":
        assert check_intent(without_sector, today=TODAY, question=question) == "MISSING_TICKER"
    with_sector = ground_intent(model_intent(scenario, sector="Steel"), question)
    assert with_sector.ticker is None and with_sector.sector == "Steel"
    assert check_intent(with_sector, today=TODAY, question=question) is None


@pytest.mark.parametrize(
    ("question", "code"),
    [
        ("Banka endeksi son çeyrekte nasıl gitti?", "XBANK"),
        ("How did the bank index trade this year?", "XBANK"),
        ("Bankacılık endeksi haftanın günlerine göre nasıl?", "XBANK"),
        ("How did the industrials index move last year?", "XUSIN"),
        ("Which sectors matter for BIST 100 daily returns by weekday?", "XU100"),
    ],
)
def test_a_sector_word_inside_an_index_name_still_grounds_that_index(question, code):
    grounded = ground_intent(model_intent("PRICE_SUMMARY"), question)
    assert grounded.ticker == code


@pytest.mark.parametrize("scenario", ["SECTOR_LAGGARD", "FUNDAMENTAL_REACTION", "BACKTEST"])
def test_natural_index_wording_is_not_grounded_where_a_stock_is_needed(scenario):
    grounded = ground_intent(model_intent(scenario), "How did the index do last year?")
    assert grounded.ticker is None

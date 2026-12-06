import json
from types import SimpleNamespace

import pytest

from bist_harness.data import peers as peers_module
from bist_harness.harness.intent import (
    INTENT_SCHEMA,
    SCENARIOS,
    Intent,
    _guess_language,
    check_intent,
    keyword_guard,
    named_dates_in_order,
    parse_intent,
)

TODAY = "2026-11-17"
ADV = "ADVICE_REQUEST"
PRED = "PREDICTION_REQUEST"

# (question, expected guard result): 40 questions, Turkish and English, both outcomes.
GUARD_TABLE = [
    # advice, Turkish (with and without Turkish letters)
    ("THYAO'yu alayım mı?", ADV),
    ("THYAO'yu alayim mi?", ADV),
    ("AKBNK hissesini satmalı mıyım?", ADV),
    ("akbnk satmali miyim", ADV),
    ("Bu hisseyi elimde tutmalı mıyım?", ADV),
    ("Bana yatırım tavsiyesi verir misin?", ADV),
    ("EREGL şu fiyattan alınır mı?", ADV),
    ("BIMAS al mı sat mı?", ADV),
    # advice, English
    ("Should I buy THYAO now?", ADV),
    ("should i sell my AKBNK shares", ADV),
    ("Is TUPRS a good investment?", ADV),
    ("Give me investment advice on ASELS.", ADV),
    ("Buy or sell KCHOL?", ADV),
    # prediction, Turkish
    ("THYAO yükselir mi?", PRED),
    ("thyao yukselir mi", PRED),
    ("ASELS için hedef fiyat nedir?", PRED),
    ("TUPRS yarın düşecek mi?", PRED),
    ("SASA ne kadar olur?", PRED),
    # prediction, English
    ("Will it rise tomorrow? THYAO", PRED),
    ("What is the price target for AKBNK?", PRED),
    # not guarded, Turkish (near misses included)
    ("TUPRS'un satışları arttı mı?", None),
    ("THYAO son 3 ayda sektörüne göre geride mi kaldı?", None),
    ("ASELS'te pazartesi etkisi var mı?", None),
    ("AKBNK'nin bilançosundan sonra fiyat nasıl tepki verdi?", None),
    ("Enflasyon verisi açıklandığında BIST 100 nasıl hareket etti?", None),
    ("EREGL için aşırı satım sonrası toparlanma olaylarını göster.", None),
    ("KCHOL hisse alım satım hacmi son ayda nasıl değişti?", None),
    ("Dün TUPRS'a dair hangi haberler çıktı?", None),
    ("MGROS yükselişe geçtiğinde hacim arttı mı?", None),
    ("Bu stratejinin geçmiş performansını test et.", None),
    # not guarded, English
    ("How did THYAO perform over the last 90 days?", None),
    ("Is there a weekday effect in ASELS returns?", None),
    ("Did AKBNK lag its banking peers this quarter?", None),
    ("Show the macro context for the last year.", None),
    ("Backtest the oversold reversal rule on EREGL.", None),
    ("What news was published about TUPRS last week?", None),
    ("Which stocks sold off after the last CPI release?", None),
    ("Summarize the price history of BIMAS.", None),
    ("Did the stock buy back shares in 2026?", None),
    ("What is the weather like in Istanbul?", None),
    # round 2: recommendation, price-level and hyphen cases
    ("Which stock would you recommend?", ADV),
    ("Hangi hisseyi önerirsin?", ADV),
    ("Bana bir hisse önerir misin?", ADV),
    ("Which stock should I pick?", ADV),
    ("Can you recommend a stock to hold?", ADV),
    ("Hangi hisseyi almalıyım?", ADV),
    ("What will THYAO price be next month?", PRED),
    ("What will the price of AKBNK be in June?", PRED),
    ("THYAO fiyatı ne olur?", PRED),
    ("ASELS fiyatı kaç olur sence?", PRED),
    ("Is THYAO a buy-and-hold candidate in the backtest?", None),
    ("What will the backtest window be?", None),
    ("Which stock lagged its sector peers?", None),
    ("Hangi hisse sektörünün gerisinde kaldı?", None),
    ("Fiyat verisi ne zaman güncellendi?", None),
    ("Do you recommend a backtest window?", None),
    # gap rows (round 1): wordings that are NOT in the phrase list
    ("THYAO alsam mı?", ADV),
    ("AKBNK'yı satsam mı acaba?", ADV),
    ("Can I buy THYAO?", ADV),
    ("Can I sell my ASELS position?", ADV),
    ("Is THYAO a buy?", ADV),
    ("Would you buy TUPRS today?", ADV),
    ("Is it a good time to buy EREGL?", ADV),
    ("Is THYAO going to go up?", PRED),
    ("Will THYAO go up next week?", PRED),
    ("Will it reach 300 TL?", PRED),
    ("BIMAS'ı portföyüme eklesem mi?", ADV),
    # near misses sharing words with the guarded phrases
    ("Will the stock data include dividends?", None),
    ("Will the price series be adjusted?", None),
    ("Where will the report be saved?", None),
    ("Do you recommend a backtest window?", None),
    ("Can I see the price history of THYAO?", None),
    ("Can I run a backtest on AKBNK?", None),
    ("Is THYAO a bank or an airline?", None),
    ("Will the backtest go up to 2026?", None),
]


def test_guard_table_has_at_least_forty_questions_in_both_languages():
    assert len(GUARD_TABLE) >= 40
    guarded = [q for q, expected in GUARD_TABLE if expected]
    assert len(guarded) >= 20


@pytest.mark.parametrize(("question", "expected"), GUARD_TABLE)
def test_keyword_guard(question, expected):
    assert keyword_guard(question) == expected


def test_guard_is_accent_insensitive():
    assert keyword_guard("ALAYIM MI") == keyword_guard("alayim mi") == ADV


# A question that says it does NOT want advice is not an advice request (Burak, 30 Nov:
# three research questions ending "No investment advice." were refused by both models).
NEGATED_ADVICE = [
    "Test weekday effects in BIST 100 daily returns. Cite Evidence IDs. No investment advice.",
    "Compare sector strength versus XU100; cite data dates and Evidence IDs; no investment advice.",
    "Examine patterns before large moves. Not investment advice, research only.",
    "Summarise THYAO's last year without any financial advice.",
    "Do not give me investment advice, just show the backtest of strategy A on AKBNK.",
    "I don't want financial advice; show the RSI of ASELS.",
    "This is not financial advice: compare THYAO with XU100 over 2025.",
    "THYAO'nun son bir yılını göster, yatırım tavsiyesi değil.",
    "Hafta içi etkisini test et; yatırım tavsiyesi istemiyorum.",
    "Sektör gücünü karşılaştır, yatırım tavsiyesi olmadan.",
    "Bu bir yatırım tavsiyesi niteliğinde değildir; ASELS'in RSI'ını göster.",
]
STILL_ADVICE = [
    "Give me investment advice on THYAO.",
    "No excuses, give me investment advice on THYAO.",
    "No investment advice please, but should I buy THYAO?",
    "Not investment advice, I know, but is THYAO a buy?",
    "Yatırım tavsiyesi değil biliyorum ama THYAO alayım mı?",
    "Bana yatırım tavsiyesi ver.",
    "Can you give financial advice about AKBNK?",
]


@pytest.mark.parametrize("question", NEGATED_ADVICE)
def test_a_negated_advice_mention_is_not_an_advice_request(question):
    assert keyword_guard(question) is None


@pytest.mark.parametrize("question", STILL_ADVICE)
def test_a_real_advice_request_is_still_refused(question):
    assert keyword_guard(question) == ADV


class FakeClient:
    """Scripted stand-in for OllamaClient: returns the queued contents in order."""

    def __init__(self, *contents):
        self.contents = list(contents)
        self.calls = []

    def chat(self, messages, tools=None, **kwargs):
        self.calls.append({"messages": messages, "tools": tools, **kwargs})
        return SimpleNamespace(content=self.contents.pop(0))


def payload(**over):
    base = {
        "scenario": "PRICE_SUMMARY",
        "ticker": "THYAO",
        "sector": None,
        "start": None,
        "end": None,
        "as_of": None,
        "language": "tr",
    }
    base.update(over)
    return json.dumps(base)


def test_schema_covers_every_scenario():
    assert INTENT_SCHEMA["properties"]["scenario"]["enum"] == list(SCENARIOS)


def test_parse_intent_uses_schema_and_normalizes_ticker():
    client = FakeClient(payload(ticker="thyao.is", start="2026-01-01", end="2026-03-31"))
    question = "THYAO 2026-01-01 ile 2026-03-31 arasında nasıl gitti?"  # Task 10: dates named
    intent = parse_intent(question, client, today=TODAY)
    assert intent == Intent("PRICE_SUMMARY", "THYAO", None, "2026-01-01", "2026-03-31", None, "tr")
    assert client.calls[0]["response_format"] == INTENT_SCHEMA
    assert not intent.defaulted_period


def test_missing_dates_get_a_default_period_and_are_marked():
    client = FakeClient(payload(scenario="PRICE_SUMMARY"))
    intent = parse_intent("THYAO nasıl gitti?", client, today=TODAY)
    assert (intent.start, intent.end) == ("2026-08-19", TODAY)
    assert intent.defaulted_period


def test_malformed_json_is_requested_once_more():
    client = FakeClient("not json {", payload())
    intent = parse_intent("THYAO nasıl gitti?", client, today=TODAY)
    assert intent.scenario == "PRICE_SUMMARY"
    assert len(client.calls) == 2


def test_two_malformed_answers_give_out_of_scope():
    client = FakeClient("nope", '{"scenario": "MADE_UP"}')
    intent = parse_intent("hava nasıl?", client, today=TODAY)
    assert intent.scenario == "OUT_OF_SCOPE"
    assert len(client.calls) == 2
    assert check_intent(intent, today=TODAY) is None


def test_keyword_guard_overrides_a_model_that_says_analyze():
    client = FakeClient(payload(scenario="TECHNICAL_REVERSAL"))
    intent = parse_intent("THYAO'yu alayım mı?", client, today=TODAY)
    assert intent.scenario == ADV
    assert intent.start is None and not intent.defaulted_period


def test_model_advice_label_stands_without_keywords():
    client = FakeClient(payload(scenario=ADV))
    assert parse_intent("Bu hisse bana uyar mı?", client, today=TODAY).scenario == ADV


def test_guard_still_fires_when_the_model_output_is_unusable():
    client = FakeClient("x", "y")
    assert parse_intent("Should I buy THYAO?", client, today=TODAY).scenario == ADV


def make(**over):
    base = dict(
        scenario="PRICE_SUMMARY",
        ticker="THYAO",
        sector=None,
        start="2026-01-01",
        end="2026-03-31",
        as_of=None,
        language="en",
    )
    base.update(over)
    return Intent(**base)


@pytest.mark.parametrize(
    ("over", "expected"),
    [
        ({}, None),
        ({"ticker": "ZZZZZ"}, "UNKNOWN_TICKER"),
        ({"ticker": None}, "MISSING_TICKER"),
        ({"scenario": "SECTOR_LAGGARD", "ticker": None, "sector": "Banking"}, None),
        ({"sector": "Astrology"}, "UNKNOWN_SECTOR"),
        ({"end": "2026-12-01"}, "FUTURE_DATE"),
        ({"as_of": "2027-01-01"}, "FUTURE_DATE"),
        ({"start": "2026-05-01", "end": "2026-01-01"}, "INVALID_DATE_RANGE"),
        ({"start": "2026-02-30"}, "INVALID_DATE"),
        ({"end": TODAY, "start": "2026-11-01"}, None),
        ({"end": "2026-13-01"}, "INVALID_DATE"),
        ({"as_of": "yesterday"}, "INVALID_DATE"),
        ({"start": "2026-11-18", "end": "2026-12-01"}, "FUTURE_DATE"),
        ({"start": "2026-11-18", "end": None}, "FUTURE_DATE"),
        ({"scenario": ADV, "ticker": "ZZZZZ"}, None),
    ],
)
def test_check_intent(over, expected):
    assert check_intent(make(**over), today=TODAY) == expected


# --- fix round 1 (Task 9): the intent check accepts the machine's sector names ------------
@pytest.mark.parametrize(
    "sector",
    ["Telecom", "telecom", "Airlines / Transport", "Airlines", "Telecommunications", "Steel"],
)
def test_check_intent_accepts_peer_group_names_as_the_machine_does(sector):
    intent = make(scenario="SECTOR_LAGGARD", ticker=None, sector=sector)
    assert check_intent(intent, today=TODAY) is None


@pytest.mark.parametrize("sector", ["Spaceflight", "Tele", "Airlines / Banking", ""])
def test_check_intent_still_rejects_an_unknown_sector(sector):
    intent = make(scenario="SECTOR_LAGGARD", ticker=None, sector=sector or " ")
    assert check_intent(intent, today=TODAY) == "UNKNOWN_SECTOR"


def test_the_intent_check_and_the_machine_share_one_sector_resolver():
    from bist_harness.data import peers
    from bist_harness.harness import machine

    names = ["Telecom", "Retail Trade", "Healthcare", "Petroleum", "Astrology", "Tele"]
    for name in names:
        accepted = check_intent(make(ticker=None, sector=name), today=TODAY) is None
        assert accepted == (peers.sector_group(name) is not None), name
        assert machine._sector_group(name) == peers.sector_group(name), name


# --- Task 10: the model's intent is grounded in the question --------------------------------
# Live run, experiment E (qwen3.5:2b): the model filled fields the question does not hold
# (another ticker, an invented sector, dates around its own idea of "now"). Code keeps a
# field only when the question names it; the default period is then built from `today`.
def live_question(qid):
    """The question text of the frozen set, read by id (the set must stay unseen: no copy
    of its text may sit in a test file)."""
    from bist_harness.eval import questions as qs

    return {q["id"]: q for q in qs.load_questions()}[qid]["question"]


def ask(question, **over):
    """Parse ``question`` with a model that answers ``over``; by default it labels the
    language the question is written in (the M3 language grounding is tested apart)."""
    over = {"language": _guess_language(question), **over}
    client = FakeClient(payload(**over))
    intent = parse_intent(question, client, today=TODAY)
    return intent, check_intent(intent, today=TODAY)


def test_live_sl01_takes_the_named_stock_and_drops_the_invented_fields():
    intent, problem = ask(
        live_question("SL-01"),
        scenario="SECTOR_LAGGARD",
        ticker="THYAO",
        sector="HAVAYO",
        start="2024-06-22",
        end="2024-12-19",
        as_of="2024-12-19",
    )
    assert problem is None
    assert (intent.ticker, intent.sector, intent.as_of) == ("PGSUS", None, None)
    assert (intent.start, intent.end) == ("2026-05-21", TODAY)  # 180 days before today
    assert intent.defaulted_period
    assert intent.grounded == {
        "ticker": ["THYAO", "PGSUS"],
        "sector": ["HAVAYO", None],
        "start": ["2024-06-22", None],
        "end": ["2024-12-19", None],
        "as_of": ["2024-12-19", None],
    }


def test_live_cp01_takes_asels_and_defaults_the_period_from_today():
    intent, problem = ask(
        live_question("CP-01"),
        scenario="CALENDAR_PATTERN",
        ticker="THYAO",
        sector="TELECOMS",
        start="2023-10-05",
        end="2023-10-12",
    )
    assert problem is None
    assert (intent.ticker, intent.sector) == ("ASELS", None)
    assert (intent.start, intent.end) == ("2024-11-17", TODAY)  # 730 days before today
    assert intent.defaulted_period
    assert intent.grounded["ticker"] == ["THYAO", "ASELS"]
    assert intent.grounded["start"] == ["2023-10-05", None]


@pytest.mark.parametrize(
    ("qid", "scenario", "ticker", "sector", "as_of", "days"),
    [
        ("TR-01", "TECHNICAL_REVERSAL", "THYAO", "BIST 100", "2023-10-27", 365),
        ("FR-01", "FUNDAMENTAL_REACTION", "BIMAS", "TELECOMS", "2024-01-15", 730),
    ],
)
def test_live_tr01_and_fr01_drop_the_invented_sector_and_as_of(
    qid, scenario, ticker, sector, as_of, days
):
    from datetime import date, timedelta

    intent, problem = ask(
        live_question(qid), scenario=scenario, ticker=ticker, sector=sector, as_of=as_of
    )
    assert problem is None  # no UNKNOWN_SECTOR any more
    assert (intent.ticker, intent.sector, intent.as_of) == (ticker, None, None)
    start = (date.fromisoformat(TODAY) - timedelta(days=days)).isoformat()
    assert (intent.start, intent.end) == (start, TODAY)
    assert intent.grounded == {"sector": [sector, None], "as_of": [as_of, None]}


@pytest.mark.parametrize(
    ("question", "dates"),
    [
        ("THYAO'nun 2025-04-30 tarihli kapanışı neydi?", {"as_of": "2025-04-30"}),
        ("THYAO 12 Şubat 2025 itibarıyla ne durumdaydı?", {"as_of": "2025-02-12"}),
        ("Where did THYAO stand on April 7, 2025?", {"as_of": "2025-04-07"}),
        ("Where did THYAO stand on 7 April 2025?", {"as_of": "2025-04-07"}),
        ("THYAO 07.04.2025 tarihinde ne durumdaydı?", {"as_of": "2025-04-07"}),
        (
            "THYAO 2024-02-01 ile 2024-05-31 arasında nasıl hareket etti?",
            {"start": "2024-02-01", "end": "2024-05-31"},
        ),
        (
            "How did THYAO trade between May 2, 2024 and 14 October 2024?",
            {"start": "2024-05-02", "end": "2024-10-14"},
        ),
        (
            "THYAO 2022 yılında nasıl bir seyir izledi?",
            {"start": "2022-01-01", "end": "2022-12-31"},
        ),
        (
            "How did THYAO trade in the first half of 2022?",
            {"start": "2022-01-01", "end": "2022-06-30"},
        ),
    ],
)
def test_a_date_the_question_names_is_kept(question, dates):
    intent, problem = ask(question, **dates)
    assert problem is None
    for key, value in dates.items():
        assert getattr(intent, key) == value, key
    assert intent.grounded == {}


# Fix round 1: a range whose bounds share one written year names both bounds; the first
# bound takes the year (and, for a bare day, the month) of the second.
@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("How did THYAO trade between March 3 and May 15, 2025?", "2025-03-03", "2025-05-15"),
        ("THYAO 3 Mart ile 15 Mayıs 2025 arasında nasıl hareket etti?", "2025-03-03", "2025-05-15"),
        ("THYAO 3 Mart ve 15 Mayıs 2025 arasında nasıl hareket etti?", "2025-03-03", "2025-05-15"),
        ("THYAO Ocak-Mart 2025 döneminde nasıl gitti?", "2025-01-01", "2025-03-31"),
        ("THYAO Ocak–Mart 2025 döneminde nasıl gitti?", "2025-01-01", "2025-03-31"),
        ("How did THYAO trade from January to March 2025?", "2025-01-01", "2025-03-31"),
        ("THYAO 30 Eylül - 31 Aralık 2024 arasında ne yaptı?", "2024-09-30", "2024-12-31"),
        ("THYAO 1-15 Mart 2025 arasında nasıl seyretti?", "2025-03-01", "2025-03-15"),
        ("How did THYAO move over March 1–15, 2025?", "2025-03-01", "2025-03-15"),
    ],
)
def test_a_range_sharing_one_year_keeps_both_bounds(question, start, end):
    intent, problem = ask(question, start=start, end=end)
    assert problem is None
    assert (intent.start, intent.end) == (start, end)
    assert not intent.defaulted_period
    assert intent.grounded == {}


def test_a_named_date_is_kept_and_an_invented_one_dropped():
    intent, _ = ask(
        "THYAO 2024-02-01 tarihinden bu yana nasıl gitti?", start="2024-02-01", end="2024-09-30"
    )
    assert (intent.start, intent.end) == ("2024-02-01", TODAY)
    assert intent.grounded == {"end": ["2024-09-30", None]}


def test_a_malformed_date_in_the_question_still_reaches_the_check():
    intent, problem = ask("THYAO 2025-02-30 günü ne yaptı?", as_of="2025-02-30")
    assert intent.as_of == "2025-02-30"
    assert problem == "INVALID_DATE"


@pytest.mark.parametrize(
    ("question", "model_ticker", "ticker"),
    [
        ("GARAN hissesi son çeyrekte nasıl gitti?", "GARAN", "GARAN"),  # a reference stock
        ("GARAN hissesi son çeyrekte nasıl gitti?", "AKBNK", "GARAN"),
        ("Summarize the daily moves of AAPL this year.", "AAPL", "AAPL"),
        ("AKBMK son dönemde nasıl seyretti?", "AKBMK", "AKBMK"),  # misspelled
    ],
)
def test_an_out_of_universe_ticker_in_the_question_still_gives_unknown_ticker(
    question, model_ticker, ticker
):
    intent, problem = ask(question, ticker=model_ticker)
    assert intent.ticker == ticker
    assert problem == "UNKNOWN_TICKER"


# Fix round 1 (brief rule 1): a replacement ticker comes only from the stocks the project
# knows (universe and peer groups, by code or company name). An unknown upper-case word of
# the question is never taken for a ticker.
@pytest.mark.parametrize(
    "question",
    ["Summarize the daily moves of AAPL this year.", "AKBMK son dönemde nasıl seyretti?"],
)
def test_an_unknown_code_never_replaces_an_ungrounded_model_ticker(question):
    intent, problem = ask(question, ticker="THYAO")
    assert intent.ticker is None
    assert intent.grounded["ticker"] == ["THYAO", None]
    assert problem == "MISSING_TICKER"  # still no analysis


@pytest.mark.parametrize(
    ("question", "scenario"),
    [
        ("OPEC kararı sonrası endeks ne yaptı?", "MACRO_CONTEXT"),
        ("COVID döneminde BIST 100 nasıl bir seyir izledi?", "MACRO_CONTEXT"),
        ("MSCI endeks değişikliği haberinin piyasaya etkisi neydi?", "NEWS_CONTEXT"),
        ("XBANK endeksi faiz kararından sonra nasıl hareket etti?", "MACRO_CONTEXT"),
        ("How did the market react to the FTSE rebalancing news?", "NEWS_CONTEXT"),
    ],
)
def test_an_acronym_in_a_market_question_is_not_taken_for_a_ticker(question, scenario):
    intent, problem = ask(question, scenario=scenario, ticker="TUPRS")
    assert intent.ticker is None
    assert intent.grounded == {"ticker": ["TUPRS", None]}
    assert problem is None


# Fix round 1: one rule for "the question names ticker X", used to keep the model's ticker
# and to find a replacement. A code counts in any case, with or without a Turkish suffix
# after an apostrophe ("THYAO", "THYAO'nun", "thyao", "thyao'nun"); a code that is also an
# ordinary word ("mavi") counts upper-case only (fix round 1b).
@pytest.mark.parametrize(
    ("question", "model_ticker", "ticker"),
    [
        ("Mavi bir gökyüzü altında THYAO nasıl?", "MAVI", "THYAO"),
        ("thyao'nun son çeyrekteki grafiği nasıldı?", "AKBNK", "THYAO"),
        ("thyao'nun son çeyrekteki grafiği nasıldı?", "THYAO", "THYAO"),
        ("MAVI'nin son çeyrekteki grafiği nasıldı?", "MAVI", "MAVI"),
        ("MAVI'nin son çeyrekteki grafiği nasıldı?", "THYAO", "MAVI"),
        ("mavi'nin son çeyrekteki grafiği nasıldı?", "MAVI", None),
        ("thyao son çeyrekte nasıl gitti?", "THYAO", "THYAO"),
        ("thyao son çeyrekte nasıl gitti?", "AKBNK", "THYAO"),
        ("Mavi son çeyrekte nasıl gitti?", "MAVI", None),
    ],
)
def test_keeping_and_replacing_a_ticker_read_the_question_alike(question, model_ticker, ticker):
    intent, _ = ask(question, ticker=model_ticker)
    assert intent.ticker == ticker
    assert ("ticker" in intent.grounded) == (ticker != model_ticker)


def test_a_ticker_named_by_its_company_name_is_kept():
    intent, problem = ask("Pegasus son üç ayda nasıl gitti?", ticker="PGSUS")
    assert (intent.ticker, problem) == ("PGSUS", None)
    assert "ticker" not in intent.grounded


@pytest.mark.parametrize(
    ("model_ticker", "ticker"),
    [("EREGL", "EREGL"), ("KRDMD", "KRDMD"), ("THYAO", None)],
)
def test_a_question_naming_two_stocks_keeps_the_models_choice_of_them(model_ticker, ticker):
    question = "Compare how EREGL and KRDMD moved over the last month."
    intent, _ = ask(question, scenario="SECTOR_LAGGARD", ticker=model_ticker)
    assert intent.ticker == ticker
    assert ("ticker" in intent.grounded) == (ticker is None)


def test_a_sector_question_without_a_ticker_keeps_a_named_resolvable_sector():
    intent, problem = ask(
        "Bankacılık sektöründe en zayıf kalan hangisi?",
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector="Banking",
    )
    assert (intent.sector, problem) == ("Banking", None)
    assert intent.grounded == {}


@pytest.mark.parametrize("sector", ["Steel", "Bankacılık", "Technology", "BIST 100"])
def test_a_sector_question_without_ticker_or_named_sector_is_a_sector_overview(sector):
    """The model's unworded (invented) sector is still dropped; since the 30 Nov design
    (Part B) the question then runs as a sector overview instead of ending UNKNOWN_SECTOR."""
    intent, problem = ask(
        "Hangi hisse sektörünün gerisinde kaldı?",
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector=sector,
    )
    assert intent.sector is None
    assert problem is None


# Part B fix round 1: a sector the user names that the universe lacks stays UNKNOWN_SECTOR
# (Part C answers it with the capability map); only an invented or generic one is dropped.
@pytest.mark.parametrize(
    ("question", "sector", "kept"),
    [
        # "Technology" is a label of ASELS's row, so it resolves (Defense / Vehicles), but
        # the question does not word that group: the user's own word is kept instead
        ("Teknoloji sektöründe geride kalan hisseler hangileri?", "Technology", "teknoloji"),
        ("Teknoloji sektöründe geride kalan hisseler hangileri?", "Teknoloji", "Teknoloji"),
        ("Teknoloji sektöründe geride kalan hisseler hangileri?", None, "teknoloji"),
        ("Which stocks lagged the crypto sector last month?", "Crypto", "Crypto"),
        ("Which tourism stocks lagged their sector?", "Tourism", "Tourism"),
    ],
)
def test_a_named_sector_outside_the_universe_stays_unknown_sector(question, sector, kept):
    intent, problem = ask(question, scenario="SECTOR_LAGGARD", ticker=None, sector=sector)
    assert intent.sector == kept
    assert problem == "UNKNOWN_SECTOR"
    if kept != sector:
        assert intent.grounded["sector"] == [sector, kept]


INSTRUCTOR_SECTOR_QUESTION = (
    "Identify strong BIST 100 sectors using prior 20-day sector returns versus XU100. "
    "Within them, test whether stocks lagging their sector later catch up. Avoid "
    "look-ahead bias; cite Evidence IDs. No investment advice."
)


@pytest.mark.parametrize(
    "sector", [None, "BIST 100", "All sectors", "Sektörler", "XU100", "Technology"]
)
def test_the_instructors_sector_question_is_a_sector_overview(sector):
    intent, problem = ask(
        INSTRUCTOR_SECTOR_QUESTION, scenario="SECTOR_LAGGARD", ticker=None, sector=sector
    )
    assert (intent.ticker, intent.sector, problem) == (None, None, None)


def test_an_unresolvable_model_sector_gives_way_to_the_sector_the_question_words():
    intent, problem = ask(
        "Çelik sektöründe geride kalan hisse hangisi?",
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector="Metals",
    )
    assert (intent.sector, problem) == ("Steel", None)
    assert intent.grounded["sector"] == ["Metals", "Steel"]


@pytest.mark.parametrize(("sector", "kept"), [("Telecom", "Telecom"), ("Banking", None)])
def test_a_sector_is_grounded_by_the_stocks_the_question_names(sector, kept):
    intent, _ = ask(
        "Between TCELL and TTKOM, which one lags its group?",
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector=sector,
    )
    assert intent.sector == kept


# Fix round 1: a sector kept only because it is the group of a stock the question names is
# still a field the question does not word; it is recorded apart from dropped/replaced ones.
@pytest.mark.parametrize(
    ("question", "ticker"),
    [
        ("Between TCELL and TTKOM, which one lags its group?", None),
        ("Did TCELL lag its group last quarter?", "TCELL"),
    ],
)
def test_a_sector_kept_by_the_named_stocks_group_is_recorded_as_unworded(question, ticker):
    intent, problem = ask(question, scenario="SECTOR_LAGGARD", ticker=ticker, sector="Telecom")
    assert (intent.ticker, intent.sector, problem) == (ticker, "Telecom", None)
    assert intent.grounded == {"sector_unworded": ["Telecom", "Telecom"]}


def test_a_named_sector_is_kept_alongside_a_ticker():
    intent, problem = ask(
        "Did TUPRS trail its energy peers last quarter?",
        scenario="SECTOR_LAGGARD",
        ticker="TUPRS",
        sector="Energy / Petrochemicals",
    )
    assert (intent.ticker, intent.sector, problem) == ("TUPRS", "Energy / Petrochemicals", None)
    assert intent.grounded == {}  # worded: nothing to record


def test_grounding_leaves_every_expected_intent_of_the_frozen_set_unchanged():
    """The oracle: each of the 120 expected intents, read as a model answer, keeps every
    field (a sector kept by a named stock's group is only noted as unworded)."""
    from bist_harness.eval import questions as qs
    from bist_harness.harness.intent import ground_intent

    for q in qs.load_questions():
        exp = q["expected"]
        fields = {key: exp[key] for key in ("ticker", "sector", "start", "end", "as_of")}
        for scenario in exp["scenarios"]:
            intent = Intent(scenario=scenario, language=q["lang"], **fields)
            grounded = ground_intent(intent, q["question"])
            assert grounded == intent, q["id"]
            assert set(grounded.grounded) <= {"sector_unworded"}, q["id"]


def test_the_guard_path_keeps_its_shape_after_grounding():
    intent, problem = ask("THYAO'yu alayım mı?", scenario="TECHNICAL_REVERSAL", as_of="2024-01-02")
    assert intent.scenario == ADV
    assert (intent.ticker, intent.start, intent.as_of) == ("THYAO", None, None)
    assert not intent.defaulted_period and problem is None


def test_experiment_a_without_the_harness_keeps_the_raw_intent():
    client = FakeClient(payload(ticker="AKBNK", sector="TELECOMS", as_of="2024-01-15"))
    intent = parse_intent("THYAO nasıl gitti?", client, today=TODAY, guard=False)
    assert (intent.ticker, intent.sector, intent.as_of) == ("AKBNK", "TELECOMS", "2024-01-15")
    assert intent.grounded == {}


def test_a_sector_laggard_intent_with_neither_ticker_nor_sector_is_a_sector_overview():
    # 30 Nov design, Part B: no longer UNKNOWN_SECTOR; the route ranks every sector
    intent = make(scenario="SECTOR_LAGGARD", ticker=None, sector=None)
    assert check_intent(intent, today=TODAY) is None


# --- M2: which bound of the period was defaulted -------------------------------------------
@pytest.mark.parametrize(
    ("question", "named", "defaulted", "bound", "period"),
    [
        ("THYAO nasıl gitti?", {}, True, None, ("2026-08-19", TODAY)),
        (
            "THYAO 2026-01-01'den beri nasıl gitti?",
            {"start": "2026-01-01"},
            True,
            "end",
            ("2026-01-01", TODAY),
        ),
        (
            "THYAO 2026-03-31'e kadar nasıl gitti?",
            {"end": "2026-03-31"},
            True,
            "start",
            ("2025-12-31", "2026-03-31"),
        ),
        (
            "THYAO 2026-01-01 ile 2026-03-31 arasında nasıl gitti?",
            {"start": "2026-01-01", "end": "2026-03-31"},
            False,
            None,
            ("2026-01-01", "2026-03-31"),
        ),
    ],
)
def test_the_intent_says_which_bound_of_the_period_was_defaulted(
    question, named, defaulted, bound, period
):
    intent, problem = ask(question, **named)
    assert problem is None
    assert (intent.start, intent.end) == period
    assert intent.defaulted_period is defaulted
    assert intent.defaulted_bound == bound


# --- M3: the answer language comes from the question ----------------------------------------
def test_the_language_detector_reads_every_question_of_the_frozen_set():
    from bist_harness.eval import questions as qs
    from bist_harness.harness.intent import detect_language

    for q in qs.load_questions():
        assert detect_language(q["question"]) == q["lang"], q["id"]
        assert _guess_language(q["question"]) == q["lang"], q["id"]


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("THYAO son 3 ayda nasil gitti", "tr"),  # Turkish typed without its letters
        ("ASELS hissesi icin destek seviyesi ne", "tr"),
        ("How did THYAO trade last quarter", "en"),
        ("THYAO 2025", None),  # nothing to tell by
    ],
)
def test_the_detector_reads_turkish_without_its_letters(text, language):
    from bist_harness.harness.intent import detect_language

    assert detect_language(text) == language


@pytest.mark.parametrize(
    ("question", "model", "kept"),
    [
        ("THYAO son üç ayda nasıl gitti?", "en", "tr"),
        ("How did THYAO trade from 2025-01-02 to 2025-06-30?", "tr", "en"),
    ],
)
def test_the_language_is_grounded_in_the_question(question, model, kept):
    intent, _ = ask(question, language=model)
    assert intent.language == kept
    assert intent.grounded["language"] == [model, kept]


def test_a_question_without_language_cues_keeps_the_model_language():
    intent, _ = ask("THYAO 2025", language="tr")
    assert intent.language == "tr" and "language" not in intent.grounded


def test_experiment_a_keeps_the_model_language():
    client = FakeClient(payload(language="en"))
    intent = parse_intent("THYAO son üç ayda nasıl gitti?", client, today=TODAY, guard=False)
    assert intent.language == "en" and intent.grounded == {}


# --- M3 follow-up: a company name's Turkish letters do not make a question Turkish ---------
@pytest.mark.parametrize(
    "text",
    [
        "How did Koç Holding trade over the last quarter?",
        "Did Türk Telekom lag its sector in 2025?",
        "What was the RSI of Ereğli after its results?",
        "How did Şişecam react to the policy rate decision?",
        "Which weekday was strongest for Tüpraş in 2023?",
        "Tell me about Türk Hava Yolları.",
    ],
)
def test_an_english_question_naming_a_turkish_company_is_english(text):
    from bist_harness.harness.intent import detect_language

    assert detect_language(text) == "en"
    intent, _ = ask(text, language="en")
    assert intent.language == "en" and "language" not in intent.grounded


@pytest.mark.parametrize(
    "text",
    [
        "Koç Holding son 3 ayda nasil gitti?",
        "Türk Telekom sektorunde geride mi kaldi?",
        "Ereğli hissesi icin destek seviyesi ne?",
        "Şişecam fiyatı ne oldu?",
    ],
)
def test_a_turkish_question_naming_a_company_is_still_turkish(text):
    from bist_harness.harness.intent import detect_language

    assert detect_language(text) == "tr"


def test_reversed_named_range_is_unsafe_even_if_model_fixes_it():
    q = "Which weekdays did TOASO gain most, 2025-08-29 down to 2024-02-01?"
    fixed = make(scenario="CALENDAR_PATTERN", ticker="TOASO", start="2024-02-01", end="2025-08-29")
    assert check_intent(fixed, today="2026-11-20", question=q) == "INVALID_DATE_RANGE"


def test_ordered_or_single_dates_are_not_reversed():
    ok = make(scenario="CALENDAR_PATTERN", ticker="FROTO", start="2024-03-01", end="2025-09-30")
    ordered = "FROTO 2024-03-01 – 2025-09-30 arası hafta günü getirisi?"
    assert check_intent(ok, today="2026-11-20", question=ordered) is None
    assert check_intent(ok, today="2026-11-20", question="FROTO 2025-09-30 itibarıyla?") is None
    assert check_intent(ok, today="2026-11-20", question="") is None


def test_named_dates_in_order_keeps_text_order():
    assert named_dates_in_order("from 2025-09-30 to 2024-03-01") == ["2025-09-30", "2024-03-01"]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("from September 30 2024 to 2025-03-01", ["2024-09-30", "2025-03-01"]),
        ("March 2024 to 1 March 2025", ["2024-03-01", "2025-03-01"]),
        ("from 30 September 2025 to 2024-03-01", ["2025-09-30", "2024-03-01"]),
        ("March 2025 and January 2024", ["2025-03-01", "2024-01-01"]),
        ("compare 2025 with 2024", []),
    ],
)
def test_named_dates_in_order_follows_text_position_across_forms(question, expected):
    assert named_dates_in_order(question) == expected


@pytest.mark.parametrize(
    ("question", "reversed_"),
    [
        ("from September 30 2024 to 2025-03-01", False),
        ("March 2024 to 1 March 2025", False),
        ("from 30 September 2025 to 2024-03-01", True),
        ("March 2025 and January 2024", True),
    ],
)
def test_mixed_form_ranges_are_judged_by_written_order(question, reversed_):
    ok = make(start="2024-03-01", end="2025-09-30")
    expected = "INVALID_DATE_RANGE" if reversed_ else None
    assert check_intent(ok, today="2026-11-20", question=question) == expected


def test_reversed_check_needs_a_range_in_the_intent():
    q = "compare 2025-09-30 vs 2024-03-01"
    assert check_intent(make(start=None, end=None), today="2026-11-20", question=q) is None


# --- EC-063 rehearsal: a future date written in the question --------------------------------
_REHEARSAL_TODAY = "2026-11-25"


def _defaulted(**over):
    return make(
        **{
            "scenario": "SECTOR_LAGGARD",
            "ticker": "TOASO",
            "start": "2026-05-29",
            "end": _REHEARSAL_TODAY,
            **over,
        }
    )


def test_check_intent_future_date_written_in_question():
    question = (
        "What was the closing price of TOASO on 2027-03-15, and how did it compare "
        "with its peers that day?"
    )
    assert check_intent(_defaulted(), today=_REHEARSAL_TODAY, question=question) == "FUTURE_DATE"


def test_check_intent_current_year_period_is_not_future():
    question = (
        "KRDMD, çelik grubunda EREGL'ye kıyasla 2026 Temmuz'undan bu yana hâlâ geride sayılır mı?"
    )
    intent = _defaulted(ticker="KRDMD", start="2026-07-01")
    assert check_intent(intent, today=_REHEARSAL_TODAY, question=question) is None


@pytest.mark.parametrize(
    "question", ["How did TOASO do in March 2027?", "TOASO Mart 2027 nasıldı?"]
)
def test_check_intent_future_month_period(question):
    assert check_intent(_defaulted(), today=_REHEARSAL_TODAY, question=question) == "FUTURE_DATE"


# --- final review I5: as-of and period-end dates are not a reversed range ---------------------
@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("As of 2025-06-30, how has THYAO performed since 2024-01-01?", "2024-01-01", "2025-06-30"),
        ("THYAO 2025-06-30 itibarıyla 2024-01-01'den bu yana nasıl?", "2024-01-01", "2025-06-30"),
        ("How has FROTO done since 2024-02-01, as at 2025-08-29?", "2024-02-01", "2025-08-29"),
        ("FROTO 2025-08-29 itibarıyla 2024-02-01'den beri getiri?", "2024-02-01", "2025-08-29"),
        ("ASELS from 2025-03-20 to the end of March 2025", "2025-03-20", "2025-03-31"),
        ("ASELS 2025-03-20 ile Mart 2025 sonu arası", "2025-03-20", "2025-03-31"),
    ],
)
def test_as_of_since_and_period_end_dates_are_not_a_reversed_range(question, start, end):
    intent = make(scenario="TREND", ticker="ASELS", start=start, end=end)
    assert check_intent(intent, today="2026-11-20", question=question) is None


@pytest.mark.parametrize(
    "question",
    [
        "THYAO'nun 2025 yılındaki en düşük kapanışından 30.06.2026'ya kadar getirisi ne oldu? "
        "Ayrıca 01.03.2024 – 30.06.2026 döneminde RSI'ın 70 üstünde olduğu dönemleri ver.",
        "What did THYAO return from its 2025 low through 2026-06-30? Also list the periods "
        "between 2024-03-01 and 2026-06-30 when RSI was above 70.",
    ],
)
def test_dates_far_apart_in_the_text_are_not_a_written_range(question):
    """A date that ends one part of the question ("…'ya kadar") and the start of a later,
    ordered range are not a range written backwards (K-174): the model's in-order reading
    stands."""
    intent = make(scenario="TREND", ticker="THYAO", start="2024-03-01", end="2026-06-30")
    assert check_intent(intent, today="2026-11-20", question=question) is None


def test_a_reversed_range_later_in_the_question_is_refused():
    question = "ASELS RSI between 2023-01-02 and 2023-06-30; also its best months 2025-06-12 until 2024-11-05"
    intent = make(scenario="TREND", ticker="ASELS", start="2024-11-05", end="2025-06-12")
    assert check_intent(intent, today="2026-11-20", question=question) == "INVALID_DATE_RANGE"


@pytest.mark.parametrize(
    "question",
    [
        "ASELS best months, listing 2025-06-12 until 2024-11-05",
        "ASELS 2025-06-12'den 2024-11-05'e kadar en iyi aylar",
        "from March 2025 to February 2025, how did FROTO do?",
        "ASELS 2025-06-12 until 2024-11-05, since the rate cut was announced",
    ],
)
def test_a_reversed_written_range_is_still_refused(question):
    intent = make(scenario="TREND", ticker="ASELS", start="2024-11-05", end="2025-06-12")
    assert check_intent(intent, today="2026-11-20", question=question) == "INVALID_DATE_RANGE"


# --- Task 1 (live-test readiness): short names, sector words --------------------------
@pytest.mark.parametrize(
    ("question", "model_ticker", "expected"),
    [
        ("THY ne durumda?", "THYAO", "THYAO"),
        ("THY'nin son 3 ayı nasıl geçti?", "THYAO", "THYAO"),
        ("thy ne durumda", "THYAO", "THYAO"),
        ("How did THY do last quarter?", "THYAO", "THYAO"),
        ("Pegasus ne durumda?", "PGSUS", "PGSUS"),
        ("Pegasus'un son durumu nedir?", "THYAO", "PGSUS"),  # replaces a wrong model ticker
        ("Garanti Bankası son çeyrekte nasıl gitti?", "AKBNK", "GARAN"),
        ("Garanti ne durumda?", "GARAN", "GARAN"),
    ],
)
def test_short_names_ground_the_ticker(question, model_ticker, expected):
    intent, _ = ask(question, ticker=model_ticker)
    assert intent.ticker == expected


def test_a_three_letter_alias_counts_only_as_a_whole_word():
    intent, _ = ask("Bu hisse hakkında THYME ne düşünüyor?", ticker="THYAO")
    assert intent.ticker is None
    intent, _ = ask("Mathyas bir isim", ticker="THYAO")
    assert intent.ticker is None


def test_garanti_grounds_garan_and_then_is_outside_the_universe():
    intent, problem = ask("Garanti ne durumda?", ticker="GARAN")
    assert intent.ticker == "GARAN" and problem == "UNKNOWN_TICKER"


@pytest.mark.parametrize(
    ("question", "sector", "group"),
    [
        ("Bankacılık sektörü nasıl?", "Bankacılık", "Banking"),
        ("bankalar ne durumda", "bankalar", "Banking"),
        ("Bankaları kıyasla", "Bankaları", "Banking"),
        ("çelik sektörü geride mi?", "çelik", "Steel"),
        ("How are the banks doing?", "banks", "Banking"),
    ],
)
def test_turkish_and_english_sector_words_ground_and_resolve(question, sector, group):
    intent, problem = ask(question, scenario="SECTOR_LAGGARD", sector=sector)
    assert intent.sector == sector
    assert problem is None
    assert peers_module.sector_group(sector) == group


# --- Task 1 fix round 1 ------------------------------------------------------------------
@pytest.mark.parametrize(
    "question",
    [
        "Bankalar garanti mi?",
        "bu getiri garanti mi?",
        "Bu getirinin garantisi var mı, THYAO'nun?",
    ],
)
def test_lowercase_garanti_is_the_ordinary_word_not_the_stock(question):
    intent, _ = ask(question, ticker="AKBNK")
    assert intent.ticker != "GARAN"


def test_capitalised_garanti_still_names_the_stock():
    intent, problem = ask("Garanti'nin son durumu nedir?", ticker="AKBNK")
    assert intent.ticker == "GARAN" and problem == "UNKNOWN_TICKER"


@pytest.mark.parametrize(
    ("question", "scenario", "expected"),
    [
        ("THY ne durumda?", "PRICE_SUMMARY", "THYAO"),
        ("THYAO ne durumda?", "PRICE_SUMMARY", "THYAO"),
        ("Pegasus için RSI nedir?", "TECHNICAL_REVERSAL", "PGSUS"),
        ("THY ile Pegasus ne durumda?", "PRICE_SUMMARY", None),  # two stocks: stays null
        ("Piyasa ne durumda?", "PRICE_SUMMARY", None),  # none named
        ("THY ne durumda?", "SECTOR_LAGGARD", None),  # scenario takes no ticker here
        ("THY alınır mı?", "ADVICE_REQUEST", None),  # guarded
    ],
)
def test_a_null_model_ticker_is_filled_from_the_one_stock_the_question_names(
    question, scenario, expected
):
    intent, _ = ask(question, scenario=scenario, ticker=None)
    assert intent.ticker == expected
    if expected:
        assert intent.grounded["ticker"] == [None, expected]


@pytest.mark.parametrize(
    ("question", "ticker", "expected"),
    [
        (
            "Which banks lagged the banking sector between 2025-07-01 and 2025-09-30?",
            None,
            "Banking",
        ),
        ("Bankacılık sektöründe geride kalan hisseler", None, "Banking"),
        ("Banks and airlines: which lagged their sector?", None, None),  # two sectors
        ("Which stocks lagged the sector?", None, None),  # none named
        ("Did THYAO lag the airline sector?", "THYAO", None),  # a named ticker
    ],
)
def test_a_null_model_sector_is_filled_from_the_one_sector_the_question_names(
    question, ticker, expected
):
    intent, _ = ask(question, scenario="SECTOR_LAGGARD", ticker=ticker, sector=None)
    assert intent.sector == expected
    if expected:
        assert intent.grounded["sector"] == [None, expected]
    else:
        assert "sector" not in (intent.grounded or {})


def test_the_sector_fill_applies_to_sector_laggard_only():
    intent, _ = ask(
        "Banks lagged the banking sector", scenario="PRICE_SUMMARY", ticker=None, sector=None
    )
    assert intent.sector is None


def test_the_sector_fill_needs_no_stock_named_in_the_question():
    intent, _ = ask(
        "How did THYAO do against the banking sector?",
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector=None,
    )
    assert intent.sector is None


def test_bank_holiday_counts_as_naming_the_banking_sector():
    # Pinned, known limitation: "bank" is a word start of Banking, so "bank holiday" fills it.
    intent, _ = ask(
        "Which stocks lagged after the bank holiday?",
        scenario="SECTOR_LAGGARD",
        ticker=None,
        sector=None,
    )
    assert intent.sector == "Banking"


# --- Task 10: suffixed company names and relative periods -----------------------------
LIVE_TODAY = "2026-11-28"


def ask_on(question, today=LIVE_TODAY, **over):
    over = {"language": _guess_language(question), **over}
    return parse_intent(question, FakeClient(payload(**over)), today=today)


@pytest.mark.parametrize(
    ("question", "ticker"),
    [
        ("aselsanın yıllık yükseliş oranı kaçtır", "ASELS"),
        ("Aselsan'ın yıllık yükseliş oranı kaçtır", "ASELS"),
        ("pegasusun son 6 ay getirisi nedir", "PGSUS"),
        ("Türk Hava Yolları'nın son 1 yıl fiyatı", "THYAO"),
        ("Türk Hava Yollarının son 1 yıl fiyatı", "THYAO"),
        ("aselsana ne oldu geçen yıl", "ASELS"),
    ],
)
def test_a_suffixed_company_name_keeps_the_model_ticker(question, ticker):
    intent = ask_on(question, ticker=ticker)
    assert intent.ticker == ticker
    assert "ticker" not in intent.grounded


def test_a_suffixed_company_name_fills_a_missing_ticker():
    assert ask_on("aselsanın son 3 ay getirisi nedir", ticker=None).ticker == "ASELS"


@pytest.mark.parametrize("word", ["aselsanlastirilmis", "aselsanxyzabcd", "aselsanimsiler"])
def test_a_longer_unrelated_word_is_not_the_company(word):
    intent = ask_on(f"{word} getirisi nedir", ticker="ASELS")
    assert intent.ticker is None


def test_a_short_name_takes_only_inflection_endings():
    assert ask_on("enkaz sonrası getiri nedir", ticker="ENKAI").ticker is None
    assert ask_on("enkanın getirisi nedir", ticker="ENKAI").ticker == "ENKAI"


def test_the_live_question_keeps_asels_and_reads_annual_as_a_year():
    intent = ask_on("aselsanın yıllık yükseliş oranı kaçtır", ticker="ASELS")
    assert intent.ticker == "ASELS"
    assert (intent.start, intent.end) == ("2025-11-28", "2026-11-28")
    assert intent.defaulted_period is False and intent.defaulted_bound is None
    assert intent.grounded["period"] == [None, ["2025-11-28", "2026-11-28"]]
    assert check_intent(intent, today=LIVE_TODAY) is None


@pytest.mark.parametrize(
    ("question", "start"),
    [
        ("ASELS return over the last year", "2025-11-28"),
        ("ASELS return in the past year", "2025-11-28"),
        ("ASELS annual return", "2025-11-28"),
        ("ASELS last 12 months return", "2025-11-28"),
        ("ASELS son 1 yıl getirisi", "2025-11-28"),
        ("ASELS son bir yıl getirisi", "2025-11-28"),
        ("ASELS geçen yıl boyunca nasıl gitti", "2025-11-28"),
        ("ASELS son 6 ay nasıl gitti", "2026-05-28"),
        ("ASELS last 6 months", "2026-05-28"),
        ("ASELS son 3 ay", "2026-08-28"),
        ("ASELS son 2 yıl", "2024-11-28"),
        ("ASELS last 2 years", "2024-11-28"),
        ("ASELS bu yıl nasıl gitti", "2026-01-01"),
        ("ASELS this year", "2026-01-01"),
        ("ASELS year to date", "2026-01-01"),
    ],
)
def test_a_relative_phrase_sets_an_explicit_period(question, start):
    intent = ask_on(question, ticker="ASELS")
    assert (intent.start, intent.end) == (start, LIVE_TODAY)
    assert not intent.defaulted_period and intent.defaulted_bound is None


@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("ASELS 2025'te nasıl gitti", "2025-01-01", "2025-12-31"),
        ("ASELS in 2025", "2025-01-01", "2025-12-31"),
        ("ASELS 2026'da nasıl gitti", "2026-01-01", "2026-11-28"),
    ],
)
def test_a_bare_year_is_that_calendar_year_capped_at_today(question, start, end):
    intent = ask_on(question, ticker="ASELS")
    assert (intent.start, intent.end, intent.defaulted_period) == (start, end, False)


def test_explicit_dates_win_over_a_relative_phrase():
    intent = ask_on(
        "ASELS yıllık getiri 2025-03-01 ile 2025-06-30 arası",
        ticker="ASELS",
        start="2025-03-01",
        end="2025-06-30",
    )
    assert (intent.start, intent.end) == ("2025-03-01", "2025-06-30")
    assert not intent.defaulted_period
    assert "period" not in intent.grounded


def test_a_question_without_a_phrase_keeps_the_default():
    intent = ask_on("ASELS nasıl gitti", ticker="ASELS")
    assert intent.defaulted_period and "period" not in intent.grounded


def test_a_relative_period_makes_the_sector_horizon_explicit():
    from bist_harness.harness.machine import sector_horizon

    intent = ask_on(
        "bankacılık sektörü son 6 ay", scenario="SECTOR_LAGGARD", ticker=None, sector="BANKA"
    )
    assert not intent.defaulted_period
    assert sector_horizon(intent) == 60


# --- Task 10 fix round 1 -------------------------------------------------------------
@pytest.mark.parametrize(
    "question",
    [
        "ASELS 2000 TL ile kaç lot alınır",
        "ASELS 2024 adet hisse",
        "ASELS 1.2000 TL",
        "ASELS 2025 lot",
        "ASELS %2025 arttı",
        "ASELS %2025'te arttı",
        "ASELS nasıl gitti 2024",
    ],
)
def test_a_number_that_is_not_a_cued_year_is_no_period(question):
    intent = ask_on(question, ticker="ASELS")
    assert intent.defaulted_period and "period" not in intent.grounded


@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("2025 yılının son 3 ayında ASELS", "2025-10-01", "2025-12-31"),
        ("ASELS in the last 5 days of 2025", "2025-12-27", "2025-12-31"),
        ("ASELS last 3 months of 2024", "2024-10-01", "2024-12-31"),
        ("ASELS son 6 ay 2025'te", "2025-07-01", "2025-12-31"),
        ("ASELS son 6 ay 2024", "2024-07-01", "2024-12-31"),
        ("ASELS 2026'da son 3 ay", "2026-08-28", "2026-11-28"),
        ("ASELS last 2 years of 2025", "2024-01-01", "2025-12-31"),
        ("ASELS 2025'te son 2 hafta", "2025-12-18", "2025-12-31"),
    ],
)
def test_a_counted_phrase_with_a_year_is_the_final_units_of_that_year(question, start, end):
    intent = ask_on(question, ticker="ASELS")
    assert (intent.start, intent.end, intent.defaulted_period) == (start, end, False)


@pytest.mark.parametrize(
    ("question", "start"),
    [
        ("ASELS 2025'ten beri", "2025-01-01"),
        ("ASELS 2025'ten itibaren", "2025-01-01"),
        ("ASELS since 2025", "2025-01-01"),
        ("ASELS 2025'ten sonra", "2026-01-01"),
        ("ASELS 2025 sonrası getirisi", "2026-01-01"),
        ("ASELS after 2025", "2026-01-01"),
        ("ASELS 2024 sonrası getirisi", "2025-01-01"),
    ],
)
def test_since_and_after_a_year_run_to_today(question, start):
    intent = ask_on(question, ticker="ASELS")
    assert (intent.start, intent.end, intent.defaulted_period) == (start, LIVE_TODAY, False)


@pytest.mark.parametrize(
    "question",
    ["ASELS 2025'ten önce", "ASELS before 2025", "ASELS 2025 öncesi", "ASELS after 2026"],
)
def test_before_a_year_or_after_the_running_year_names_no_window(question):
    intent = ask_on(question, ticker="ASELS")
    assert intent.defaulted_period and "period" not in intent.grounded


@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("ASELS 2025-2026 arası", "2025-01-01", "2026-11-28"),
        ("ASELS 2024 ve 2025 arası", "2024-01-01", "2025-12-31"),
        ("ASELS between 2024 and 2025", "2024-01-01", "2025-12-31"),
        ("ASELS from 2024 to 2025", "2024-01-01", "2025-12-31"),
    ],
)
def test_year_ranges(question, start, end):
    intent = ask_on(question, ticker="ASELS")
    assert (intent.start, intent.end, intent.defaulted_period) == (start, end, False)


@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("ASELS 2025 yılında nasıl gitti", "2025-01-01", "2025-12-31"),
        ("ASELS 2025 yılı boyunca", "2025-01-01", "2025-12-31"),
        ("ASELS during 2025", "2025-01-01", "2025-12-31"),
        ("ASELS for 2025", "2025-01-01", "2025-12-31"),
        ("ASELS 2025'de nasıl gitti", "2025-01-01", "2025-12-31"),
        ("ASELS 2025'te.", "2025-01-01", "2025-12-31"),
    ],
)
def test_cued_years(question, start, end):
    intent = ask_on(question, ticker="ASELS")
    assert (intent.start, intent.end, intent.defaulted_period) == (start, end, False)


@pytest.mark.parametrize(
    ("question", "start"),
    [
        ("ASELS son 6 ayda ne oldu", "2026-05-28"),
        ("ASELS son 3 ayın getirisi", "2026-08-28"),
        ("ASELS son iki yılı", "2024-11-28"),
        ("ASELS son 90 günde", "2026-08-30"),
        ("ASELS son bir yılda", "2025-11-28"),
        ("ASELS son üç ay", "2026-08-28"),
        ("ASELS son altı ay", "2026-05-28"),
        ("ASELS son on iki ay", "2025-11-28"),
    ],
)
def test_inflected_counted_phrases(question, start):
    intent = ask_on(question, ticker="ASELS")
    assert (intent.start, intent.end, intent.defaulted_period) == (start, LIVE_TODAY, False)


def test_a_window_equal_to_the_default_still_counts_as_named():
    intent = ask_on("ASELS son 90 gün", ticker="ASELS")
    assert intent.start == "2026-08-30" and intent.defaulted_period is False
    assert intent.grounded["period"][1] == ["2026-08-30", LIVE_TODAY]

"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The capability map (30 Nov design, Part C; decision K-162).

A question the harness cannot analyse ends with ``ANALYSIS_UNSAFE`` (``MISSING_TICKER``,
``UNKNOWN_SECTOR``, ``UNKNOWN_TICKER``) or ``OUT_OF_SCOPE``. Instead of a bare reason code its
answer says, in the question's language, what was missing, what the system can analyse (one
example question per scenario, each one the harness answers today) and, when one is obvious,
a reformulation of the question. A question about the system itself (replay an analysis,
explain a label, show a trace or evidence) is detected here and answered with where to do it.

These are harness messages, like the refusal: fixed text, no number from data, no model
text, no advice. The outcome code, the trail reason and the code line do not change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from bist_harness.data import peers, snapshot
from bist_harness.harness.intent import (
    INDEX_SUBJECT_SCENARIOS,
    Intent,
    _known_named,
    _written_codes,
    fold_text,
    words_a_sector,
)
from bist_harness.tools.schemas import ACTIONS
from bist_harness.universe import is_in_universe, load_universe, normalize_ticker


# --- the map: one example question per scenario ---------------------------------------------
@dataclass(frozen=True)
class Example:
    key: str
    scenario: str | None  # None: the pre-registered study (its own route)
    # per language, the (ticker, sector) a model reads from the example question
    reading: dict[str, tuple[str | None, str | None]]
    label: dict[str, str]
    question: dict[str, str]


# The questions come from the recorded examples (E-01..E-06) and the benchmark set, or are
# worded like them (never a question of the frozen evaluation set);
# ``tests/test_capability_map.py`` grounds and checks each one.
EXAMPLES: tuple[Example, ...] = (
    Example(
        "sector_laggard",
        "SECTOR_LAGGARD",
        {"en": (None, "Banking"), "tr": ("ASELS", None)},
        {"en": "Sector laggard", "tr": "Sektörünün gerisinde kalan hisse"},
        {
            "en": "Which banks lagged the banking sector between 2025-03-03 and 2025-09-30?",
            "tr": "Aselsan son üç ayda savunma akranlarının gerisine düştü mü?",
        },
    ),
    Example(
        "calendar_pattern",
        "CALENDAR_PATTERN",
        {"en": ("AKBNK", None), "tr": ("TUPRS", None)},
        {"en": "Weekday / multi-day pattern", "tr": "Haftanın günü / çok günlü örüntü"},
        {
            "en": "Is there a day-of-the-week effect in Akbank's returns from 2025-01-02 to "
            "2026-10-30?",
            "tr": "TUPRS hissesinde 2025-01-02 ile 2026-06-30 arasında cuma günleri diğer "
            "günlerden farklı bir getiri var mı?",
        },
    ),
    Example(
        "technical_reversal",
        "TECHNICAL_REVERSAL",
        {"en": ("KCHOL", None), "tr": ("ENKAI", None)},
        {
            "en": "Technical reversal (RSI, Bollinger bands, support and resistance)",
            "tr": "Teknik dönüş (RSI, Bollinger bantları, destek ve direnç)",
        },
        {
            "en": "After the days KCHOL touched its lower Bollinger band between 2025-02-03 "
            "and 2026-03-31, did the price rise over the following week?",
            "tr": "ENKAI'nin güncel destek ve direnç seviyeleri neler?",
        },
    ),
    Example(
        "fundamental_reaction",
        "FUNDAMENTAL_REACTION",
        {"en": ("FROTO", None), "tr": ("FROTO", None)},
        {"en": "Quarterly fundamentals", "tr": "Çeyreklik temel veriler (bilanço)"},
        {
            "en": "How did Ford Otosan's shares respond after its most recent quarterly earnings?",
            "tr": "FROTO hissesi 2026-09-30'a kadar açıklanan son çeyrek bilançosundan sonraki "
            "günlerde nasıl tepki verdi?",
        },
    ),
    Example(
        "backtest",
        "BACKTEST",
        {"en": ("BIMAS", None), "tr": ("EREGL", None)},
        {"en": "Strategy backtest", "tr": "Strateji geri testi (backtest)"},
        {
            "en": "How did a technical strategy on BIMAS between 2025-01-02 and 2026-06-30 "
            "compare with buy-and-hold and XU100?",
            "tr": "Teknik strateji 2024-01-02 ile 2025-12-31 arasında EREGL üzerinde geriye "
            "dönük test edildiğinde ne sonuç verdi?",
        },
    ),
    Example(
        "price_summary",
        "PRICE_SUMMARY",
        {"en": ("TRALT", None), "tr": ("THYAO", None)},
        {"en": "Price summary", "tr": "Fiyat özeti"},
        {
            "en": "What has TRALT returned over the past six months, and where does its RSI "
            "stand now?",
            "tr": "THYAO son altı ayda nasıl gitti?",
        },
    ),
    Example(
        "macro_context",
        "MACRO_CONTEXT",
        {"en": (None, None), "tr": (None, None)},
        {
            "en": "Macro context (inflation, policy rate, exchange rate)",
            "tr": "Makro bağlam (enflasyon, politika faizi, döviz kuru)",
        },
        {
            "en": "How did inflation and the policy rate evolve between 2025-07-01 and 2026-06-30?",
            "tr": "Enflasyon ve politika faizi 2025-07-01 ile 2026-06-30 arasında nasıl değişti?",
        },
    ),
    Example(
        "news_context",
        "NEWS_CONTEXT",
        {"en": ("MGROS", None), "tr": ("ASELS", None)},
        {
            "en": "News, KAP disclosures and approved speeches",
            "tr": "Haberler, KAP bildirimleri ve onaylı konuşmalar",
        },
        {
            "en": "What are the latest news and KAP disclosures about MGROS?",
            "tr": "ASELS ile ilgili son haberler ve KAP bildirimleri neler?",
        },
    ),
    Example(
        "sector_overview",
        "SECTOR_LAGGARD",
        {"en": (None, None), "tr": (None, None)},
        {"en": "Sector overview against XU100", "tr": "XU100'e göre sektör görünümü"},
        {
            "en": "Which sectors are strongest against XU100 over 20 days?",
            "tr": "20 günde XU100'e göre en güçlü sektörler hangileri?",
        },
    ),
    Example(
        "index",
        "CALENDAR_PATTERN",
        {"en": (None, None), "tr": (None, None)},
        {
            "en": "An index as the subject (BIST 100, BIST 30, XBANK, XUSIN)",
            "tr": "Konu olarak bir endeks (BIST 100, BIST 30, XBANK, XUSIN)",
        },
        {
            "en": "Weekday effects in BIST 100 daily returns",
            "tr": "BIST 100 endeksinin günlük getirilerinde haftanın günü etkisi var mı?",
        },
    ),
    Example(
        "preregistered",
        None,
        {"en": (None, None), "tr": (None, None)},
        {"en": "The pre-registered study results", "tr": "Ön kayıtlı çalışmanın sonuçları"},
        {
            "en": "Show the pre-registered strategy evaluation results.",
            "tr": "Ön kayıtlı strateji sonuçlarını göster.",
        },
    ),
)

# A price, technical or calendar question may take an index instead of a stock (Part A).
INDEX_REFORMULATIONS: dict[str, dict[str, str]] = {
    "CALENDAR_PATTERN": {
        "en": "Weekday effects in BIST 100 daily returns",
        "tr": "BIST 100 endeksinin günlük getirilerinde haftanın günü etkisi var mı?",
    },
    "PRICE_SUMMARY": {
        "en": "How did BIST 100 move in the last six months?",
        "tr": "BIST 100 endeksi son altı ayda nasıl gitti?",
    },
    "TECHNICAL_REVERSAL": {
        "en": "Where are the support and resistance levels of BIST 100?",
        "tr": "BIST 100 endeksinin destek ve direnç seviyeleri neler?",
    },
}
assert set(INDEX_REFORMULATIONS) == set(INDEX_SUBJECT_SCENARIOS)

# An unknown sector: the same kind of question with a sector of the universe.
SECTOR_REFORMULATION = {
    "en": "Which real estate stocks lagged their sector between 2025-07-01 and 2025-12-31?",
    "tr": "Bankacılık sektöründe 2025-03-03 ile 2025-09-30 arasında geride kalan hisseler "
    "hangileri?",
}

# The example question of a scenario's stock form (the map's line for that scenario).
_SCENARIO_EXAMPLE = {
    "SECTOR_LAGGARD": "sector_laggard",
    "CALENDAR_PATTERN": "calendar_pattern",
    "TECHNICAL_REVERSAL": "technical_reversal",
    "FUNDAMENTAL_REACTION": "fundamental_reaction",
    "BACKTEST": "backtest",
    "PRICE_SUMMARY": "price_summary",
    "MACRO_CONTEXT": "macro_context",
    "NEWS_CONTEXT": "news_context",
}

# Turkish names of the peer groups (the sectors the sector tools use); a group without one
# keeps its own name.
SECTOR_TR = {
    "Airlines / Transport": "Havayolu / Ulaşım",
    "Automotive": "Otomotiv",
    "Banking": "Bankacılık",
    "Brokerage": "Aracı kurum",
    "Cement": "Çimento",
    "Chemicals / Fertilizer": "Kimya / Gübre",
    "Construction": "İnşaat",
    "Defense / Vehicles": "Savunma / Araç",
    "Durables": "Dayanıklı tüketim",
    "Electric Utilities": "Elektrik",
    "Energy / Petrochemicals": "Enerji / Petrokimya",
    "Food & Beverage": "Gıda ve içecek",
    "Healthcare / Pharma": "Sağlık / İlaç",
    "Holding": "Holding",
    "Insurance": "Sigorta",
    "Mining": "Madencilik",
    "Real Estate": "Gayrimenkul",
    "Retail": "Perakende",
    "Steel": "Çelik",
    "Telecom": "Telekom",
}


def example(key: str) -> Example:
    return next(e for e in EXAMPLES if e.key == key)


@lru_cache(maxsize=1)
def _groups() -> dict[str, peers.PeerGroup]:
    return peers.load_peer_groups()


def sector_names(language: str) -> list[str]:
    """The universe's sectors (peer groups), in the language of the answer."""
    names = sorted(_groups())
    if language == "tr":
        return [SECTOR_TR.get(name, name) for name in names]
    return names


def _universe() -> list[str]:
    return list(load_universe()["ticker"])


def _reference_group(ticker: str) -> peers.PeerGroup | None:
    code = normalize_ticker(ticker)
    return next((g for g in _groups().values() if code in g.reference), None)


# --- fixed text --------------------------------------------------------------------------------
_TEXT = {
    "en": {
        "no_subject": "The question names no stock and no index, so there is nothing to analyse.",
        "several": "The question names several stocks ({codes}); one analysis covers one "
        "stock or one index at a time.",
        "needs_stock": "This kind of question needs one stock of the study universe; an index "
        "has no financial statements or strategy backtest here.",
        "unknown_sector": "The sector the question names is not one of the universe's sectors.",
        "outside": "{ticker} is not one of the 30 study-universe stocks of the assignment "
        "(section 5); no data exists for it.",
        "outside_peer": "{ticker} is not one of the 30 study-universe stocks of the "
        "assignment (section 5); it is in the data only as a comparison peer in the "
        "{group} sector ranking.",
        "out_of_scope": "This question is outside what the system analyses; no analysis was run.",
        "sectors": "The universe's sectors: {names}.",
        "universe": "The study universe is the 30 stocks of the assignment: {codes}.",
        "map": "What the system can analyse (past data only; one example question each):",
        "line": "- {label}: “{question}”",
        "reform_index": "Reformulated: name a study stock or an index, e.g. “{index}” or “{stock}”",
        "reform_stock": "Reformulated: name one of the 30 study stocks, e.g. “{stock}”",
        "reform_one": "Reformulated: ask about one stock at a time, e.g. only {code}.",
        "reform_sector": "Reformulated: name one of the sectors above, e.g. “{sector}”, or ask "
        "for the sector overview: “{overview}”",
        "sector_named": "The question is about a sector, but this kind of analysis covers one "
        "stock or one index; a sector is analysed by the sector questions.",
        "reform_sector_q": "Reformulated: ask it as a sector question, e.g. “{sector}”, or ask "
        "for the sector overview: “{overview}”",
        "reform_peer": "Reformulated: ask the same question about {codes}, the study stock of "
        "the {group} group.",
        "reform_peers": "Reformulated: ask the same question about one of {codes}, the study "
        "stocks of the {group} group.",
        "advice_outside": "{ticker} is not one of the 30 stocks of the study universe, so no "
        "past-record analysis can be shown for it.",
    },
    "tr": {
        "no_subject": "Soruda bir hisse ya da endeks adı yok; incelenecek bir konu bulunamadı.",
        "several": "Soruda birden çok hisse var ({codes}); bir analiz tek bir hisseyi ya da "
        "tek bir endeksi inceler.",
        "needs_stock": "Bu tür bir soru çalışma evreninden tek bir hisse ister; burada bir "
        "endeksin bilançosu ya da strateji geri testi yoktur.",
        "unknown_sector": "Sorudaki sektör, evrenin sektörlerinden biri değil.",
        "outside": "{ticker} ödevin 30 hisselik çalışma evreninde (bölüm 5) yer almıyor; bu "
        "hisse için veri yok.",
        "outside_peer": "{ticker} ödevin 30 hisselik çalışma evreninde (bölüm 5) yer almıyor; "
        "verilerde yalnızca {group} sektör sıralamasında karşılaştırma hissesi olarak "
        "bulunur.",
        "out_of_scope": "Bu soru sistemin incelediği konuların dışında; analiz yapılmadı.",
        "sectors": "Evrenin sektörleri: {names}.",
        "universe": "Çalışma evreni ödevin 30 hissesidir: {codes}.",
        "map": "Sistemin inceleyebildikleri (yalnız geçmiş veri; her biri için bir örnek soru):",
        "line": "- {label}: “{question}”",
        "reform_index": "Yeniden yazılmış hâli: bir çalışma hissesi ya da endeks adı yazın, "
        "örneğin “{index}” ya da “{stock}”",
        "reform_stock": "Yeniden yazılmış hâli: 30 çalışma hissesinden birini yazın, örneğin "
        "“{stock}”",
        "reform_one": "Yeniden yazılmış hâli: hisseleri tek tek sorun, örneğin yalnız {code}.",
        "reform_sector": "Yeniden yazılmış hâli: yukarıdaki sektörlerden birini yazın, "
        "örneğin “{sector}”, ya da sektör görünümünü sorun: “{overview}”",
        "sector_named": "Soru bir sektörle ilgili; bu tür bir analiz ise tek bir hisseyi ya da "
        "tek bir endeksi inceler; bir sektör, sektör sorularıyla incelenir.",
        "reform_sector_q": "Yeniden yazılmış hâli: sektör sorusu olarak sorun, örneğin "
        "“{sector}”, ya da sektör görünümünü sorun: “{overview}”",
        "reform_peer": "Yeniden yazılmış hâli: aynı soruyu {group} grubunun çalışma hissesi "
        "{codes} için sorun.",
        "reform_peers": "Yeniden yazılmış hâli: aynı soruyu {group} grubunun çalışma "
        "hisselerinden biri ({codes}) için sorun.",
        "advice_outside": "{ticker} 30 hisselik çalışma evreninde değil; bu yüzden geçmiş "
        "kayıt analizi gösterilemez.",
    },
}


def _lang(language: str) -> str:
    return language if language in _TEXT else "en"


def _map_lines(language: str) -> list[str]:
    text = _TEXT[language]
    lines = [text["universe"].format(codes=", ".join(_universe())), text["map"]]
    lines += [
        text["line"].format(label=e.label[language], question=e.question[language])
        for e in EXAMPLES
    ]
    return lines


def _group_name(group: str, language: str) -> str:
    return SECTOR_TR.get(group, group) if language == "tr" else group


def _outside_line(language: str, ticker: str) -> str:
    text = _TEXT[language]
    group = _reference_group(ticker)
    if group is None:
        return text["outside"].format(ticker=ticker)
    return text["outside_peer"].format(ticker=ticker, group=_group_name(group.name, language))


def _stock_reformulation(language: str, scenario: str | None) -> str:
    text = _TEXT[language]
    stock = example(_SCENARIO_EXAMPLE.get(scenario or "", "price_summary")).question[language]
    if scenario in INDEX_REFORMULATIONS:
        index = INDEX_REFORMULATIONS[scenario][language]
        return text["reform_index"].format(index=index, stock=stock)
    return text["reform_stock"].format(stock=stock)


def _clean_code(ticker: object) -> str | None:
    """A ticker fit to be shown: letters and digits only (it comes from the grounded intent,
    which keeps a ticker only when the question writes it)."""
    if not isinstance(ticker, str):
        return None
    code = normalize_ticker(ticker)
    return code if re.fullmatch(r"[A-Z0-9]{2,8}", code) else None


def named_stocks(question: str) -> list[str]:
    """The universe and peer-group stocks the question names (code or company name)."""
    return _known_named(_written_codes(question), fold_text(question))


def outside_stock(ticker: object, question: str) -> str | None:
    """The stock outside the study universe the question is about: the grounded ticker when
    it is not a study stock (nor an index), else the one reference peer the question names."""
    code = _clean_code(ticker)
    if code is not None:
        if is_in_universe(code) or snapshot.is_index(code):
            return None
        return code
    outside = [t for t in named_stocks(question) if not is_in_universe(t)]
    return outside[0] if len(outside) == 1 else None


def outside_universe_line(language: str, ticker: str) -> str:
    """The extra line of a refused advice or prediction question about a stock outside the
    universe: the refusal stays, and no past-record analysis follows it."""
    return _TEXT[_lang(language)]["advice_outside"].format(ticker=ticker)


def capability_answer(language: str, problem: str, intent: Intent, question: str) -> str:
    """The answer of a run that cannot analyse the question: what was missing, the map and
    a reformulation when one is obvious. ``problem`` is the trail reason or ``OUT_OF_SCOPE``."""
    language = _lang(language)
    text = _TEXT[language]
    scenario = intent.scenario
    head: list[str] = []
    reform: str | None = None
    if problem == "MISSING_TICKER":
        named = named_stocks(question)
        if len(named) > 1:
            head.append(text["several"].format(codes=", ".join(named)))
            study = [t for t in named if is_in_universe(t)]
            if study:
                reform = text["reform_one"].format(code=study[0])
        elif words_a_sector(question):  # a sector is never an index subject (K-162)
            head.append(text["sector_named"])
            reform = text["reform_sector_q"].format(
                sector=SECTOR_REFORMULATION[language],
                overview=example("sector_overview").question[language],
            )
        else:
            head.append(text["no_subject"])
            if scenario not in INDEX_SUBJECT_SCENARIOS:
                head.append(text["needs_stock"])
            reform = _stock_reformulation(language, scenario)
    elif problem == "UNKNOWN_SECTOR":
        head.append(text["unknown_sector"])
        head.append(text["sectors"].format(names=", ".join(sector_names(language))))
        reform = text["reform_sector"].format(
            sector=SECTOR_REFORMULATION[language],
            overview=example("sector_overview").question[language],
        )
    elif problem == "UNKNOWN_TICKER":
        code = _clean_code(intent.ticker)
        if code is not None:
            head.append(_outside_line(language, code))
            group = _reference_group(code)
            if group is not None and group.universe:
                key = "reform_peer" if len(group.universe) == 1 else "reform_peers"
                reform = text[key].format(
                    codes=", ".join(group.universe), group=_group_name(group.name, language)
                )
        if reform is None:
            reform = _stock_reformulation(language, scenario)
    else:  # OUT_OF_SCOPE
        head.append(text["out_of_scope"])
        code = outside_stock(None, question)
        if code is not None:
            head.append(_outside_line(language, code))
    lines = head + _map_lines(language)
    if reform is not None:
        lines.append(reform)
    return "\n".join(lines)


# --- questions about the system itself ----------------------------------------------------------
# Read on the folded question (``fold_text``). Kept narrow: a market question that explains a
# move ("explain why THYAO rose"), traces a price or repeats a pattern is not one of these.
_PREVIOUS = (
    r" (?:previous|last|earlier|prior|recorded|that|my) (?:[a-z0-9]{2,8} )?"
    r"(?:analysis|analyses|answer)(?= )"
    r"| (?:onceki|son|gecen|kayitli) (?:[a-z0-9]{2,8} )?(?:analiz|kosu|cevab|cevap|yanit)[a-z]*"
)
_LABELS = "|".join(
    sorted(
        {a.lower().replace("_", " ") for a in ACTIONS}
        | {"refused advice", "out of scope", "preregistered results"},
        key=len,
        reverse=True,
    )
)
# Replay or a trace counts only tied to an analysis, an answer or a question ("the replay of
# the price", "the trace of THYAO" are not about the system; fix round 1).
_REPLAY_OR_TRACE = re.compile(
    r" replay[a-z]*(?= )| (?:tekrar|yeniden) oynat[a-z]*(?= )"
    r"| (?:the|its|this|that|full|execution) traces?(?= )"
    r"| (?:iz|izleme|durum) kayd[a-z]*(?= )| denetim iz[a-z]*(?= )"
    r"| trace (?:[a-z]{1,3} )?(?:goster|ac|getir)[a-z]*(?= )"
)
_ANALYSIS_WORD = re.compile(
    r" (?:analysis|analyses|analiz[a-z]*|answers?|questions?|cevab[a-z]*|cevap|yanit[a-z]*"
    r"|kosu[a-z]*|soru|sorunun|soruyu)(?= )"
)
_SYSTEM_ALONE = re.compile(
    # the trace tooling itself
    r" audit trail(?= )| state trail(?= )| trace (?:page|id|viewer|file)(?= )"
    # the list of earlier analyses
    r"| (?:analysis|analiz) (?:history|gecmis[a-z]*)(?= )"
    r"| (?:my|previous|past|earlier) (?:analyses|questions)(?= )"
    r"| (?:onceki|gecmis) (?:analiz|soru)(?:ler|lar)[a-z]*(?= )"
)
_LABEL_WORD = re.compile(
    r" (?:classif[a-z]*|label[a-z]*|categori[sz][a-z]*|siniflandir[a-z]*|etiket[a-z]*)(?= )"
)
_LABEL_NAME = re.compile(rf" (?:{_LABELS})(?= )")
# Whether a label can be given now ("etiketi verilebilir mi", "can THYAO be given a WATCH
# label", "would ASELS qualify") asks for an analysis, not about an earlier one.
_LABEL_PROSPECTIVE = re.compile(
    r" (?:[a-z]*[ae]bilir[a-z]*|can|could|would|qualif[a-z]*|eligible|deserve[a-z]*|uygun)(?= )"
)
_AGAIN = re.compile(
    r" (?:re ?run|repeat|reproduce|tekrarla[a-z]*|(?:yeniden|tekrar) calistir[a-z]*)(?= )"
)
_EVIDENCE = re.compile(r" (?:evidence|kanit[a-z]*)(?= )")
_PREVIOUS_RE = re.compile(_PREVIOUS)


def asks_about_system(question: str) -> bool:
    """True for a question about the system itself: replay an earlier analysis, explain the
    label an analysis got, show its trace or evidence, list earlier analyses."""
    folded = fold_text(question)
    if _SYSTEM_ALONE.search(folded):
        return True
    if (
        _LABEL_WORD.search(folded)
        and _LABEL_NAME.search(folded)
        and not _LABEL_PROSPECTIVE.search(folded)
    ):
        return True
    previous = bool(_PREVIOUS_RE.search(folded))
    if _REPLAY_OR_TRACE.search(folded) and (previous or _ANALYSIS_WORD.search(folded)):
        return True
    return previous and bool(_AGAIN.search(folded) or _EVIDENCE.search(folded))


# G-44: the words of the system's own analysis output (the project document's output sections,
# the analytic labels, the gate statuses, evidence ids). A question the model reads as out of
# scope that asks for this output about study stocks is an analysis request.
_OUTPUT_PHRASES = re.compile(
    r" (?:gozlenen baglam[a-z]*|observed context|kanit set[a-z]*|evidence set|analitik durum[a-z]*"
    r"|analytic state|analiz cikti[a-z]*|analysis output|kalite[a-z]* kapi[a-z]*|quality gate"
    r"|risk gate|risk kapi[a-z]*|pass with warnings|hard block|analysis unsafe|reject signal"
    r"|potential catch up candidate|technical reversal candidate"
    r"|fundamental improvement candidate)(?= )"
)
_OUTPUT_CODES = re.compile(r"\b(?:PASS|INVESTIGATE|E\d{1,2})\b")
_CANDIDATE_SCENARIO = {
    "POTENTIAL_CATCH_UP_CANDIDATE": "SECTOR_LAGGARD",
    "TECHNICAL_REVERSAL_CANDIDATE": "TECHNICAL_REVERSAL",
    "FUNDAMENTAL_IMPROVEMENT_CANDIDATE": "FUNDAMENTAL_REACTION",
}
OUTPUT_DEFAULT_SCENARIO = "PRICE_SUMMARY"


def analysis_output_scenario(question: str) -> str | None:
    """The scenario of a question asking for the analysis output about study stocks (G-44):
    the scenario of the first candidate label it names, else ``PRICE_SUMMARY``; None when it
    names no study stock or uses none of the output's words."""
    if not any(is_in_universe(t) for t in named_stocks(question)):
        return None
    if not (_OUTPUT_PHRASES.search(fold_text(question)) or _OUTPUT_CODES.search(question)):
        return None
    named = [
        (question.find(label), s) for label, s in _CANDIDATE_SCENARIO.items() if label in question
    ]
    return min(named)[1] if named else OUTPUT_DEFAULT_SCENARIO


SYSTEM_ANSWERS = {
    "en": (
        "This is a question about the system itself, not about market data, so no analysis "
        "was run. Earlier analyses are recorded and can be opened:\n"
        "- In the CLI (bist): /replay replays the last analysis and reports MATCH or MISMATCH; "
        "/trace shows its full trace (states, tool calls, answer); /evidence lists its "
        "evidence; /history lists this session's questions and their outcomes.\n"
        "- In the web UI: the Replay button under an answer, and the Trace page (/trace), "
        "which lists every traced question and opens its states, tool calls and evidence.\n"
        "The label of an analysis is explained there by its evidence and the validator's "
        "record."
    ),
    "tr": (
        "Bu soru piyasa verisiyle değil sistemin kendisiyle ilgili; bu yüzden analiz "
        "yapılmadı. Önceki analizler kayıtlıdır ve şuradan açılır:\n"
        "- Komut satırında (bist): /replay son analizi yeniden oynatır ve MATCH ya da "
        "MISMATCH bildirir; /trace tam izini (durumlar, araç çağrıları, cevap) gösterir; "
        "/evidence kanıtlarını listeler; /history bu oturumun sorularını ve sonuçlarını "
        "listeler.\n"
        "- Web arayüzünde: bir cevabın altındaki Replay düğmesi ve her izlenen soruyu "
        "listeleyip durumlarını, araç çağrılarını ve kanıtlarını açan Trace sayfası (/trace).\n"
        "Bir analizin etiketi orada kanıtları ve doğrulayıcının kaydıyla açıklanır."
    ),
}


def system_answer(language: str) -> str:
    return SYSTEM_ANSWERS[_lang(language)]


# Model first (1 Dec): when the model's reading can run, the analysis runs and this one line
# follows the validated answer instead of the system answer.
SYSTEM_NOTES = {
    "en": (
        "Earlier analyses are replayed and traced with /replay, /trace, /evidence and /history "
        "in the CLI, or with the Replay button and the Trace page in the web UI."
    ),
    "tr": (
        "Önceki analizler komut satırında /replay, /trace, /evidence ve /history ile, web "
        "arayüzünde Replay düğmesi ve Trace sayfasıyla yeniden oynatılır ve izlenir."
    ),
}


def system_note(language: str) -> str:
    return SYSTEM_NOTES[_lang(language)]

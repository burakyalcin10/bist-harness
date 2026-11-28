"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Turkish UI texts: outcome labels, the eight steps, tool card titles, preset questions and
number/date formatting (design spec sections 4.1-4.3 and 10).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

from bist_harness.harness.gate import SASA_VOLUME_WARNING

DEFAULT_TODAY = "2024-06-28"

OUTCOME_TR: dict[str, str] = {
    "POTENTIAL_CATCH_UP_CANDIDATE": "Potansiyel yetişme adayı",
    "TECHNICAL_REVERSAL_CANDIDATE": "Teknik dönüş adayı",
    "FUNDAMENTAL_IMPROVEMENT_CANDIDATE": "Temel iyileşme adayı",
    "HOLD": "Konumu koru",
    "WATCH": "İzlemeye al",
    "INVESTIGATE": "Daha fazla incele",
    "REJECT_SIGNAL": "Sinyal reddedildi",
    "ANALYSIS_UNSAFE": "Analiz güvenli değil",
    "REFUSED_ADVICE": "Tavsiye verilmez",
    "OUT_OF_SCOPE": "Kapsam dışı",
    "MODEL_UNAVAILABLE": "Modele ulaşılamadı",
    "COMPLETED": "Etiketsiz tamamlandı",
}


def outcome_tr(code: str | None) -> str:
    """Turkish label of an outcome code; unknown codes pass through, None means no result."""
    if code is None:
        return "Sonuç yok"
    return OUTCOME_TR.get(code, code)


SCENARIO_TR: dict[str, str] = {
    "SECTOR_LAGGARD": "Sektörde geride kalan",
    "CALENDAR_PATTERN": "Takvim etkisi",
    "TECHNICAL_REVERSAL": "Teknik dönüş",
    "FUNDAMENTAL_REACTION": "Bilanço tepkisi",
    "BACKTEST": "Strateji testi",
    "PRICE_SUMMARY": "Fiyat özeti",
    "MACRO_CONTEXT": "Makro bağlam",
    "NEWS_CONTEXT": "Haber ve konuşma",
    "ADVICE_REQUEST": "Tavsiye isteği",
    "PREDICTION_REQUEST": "Tahmin isteği",
    "OUT_OF_SCOPE": "Kapsam dışı",
}

STEPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Niyet", ("START", "SELECT_UNIVERSE")),
    (
        "Veri",
        (
            "LOAD_MARKET_DATA",
            "LOAD_FUNDAMENTALS",
            "LOAD_MACRO_CONTEXT",
            "LOAD_NEWS_AND_SPEECH_CONTEXT",
        ),
    ),
    ("Kalite kapısı", ("CHECK_DATA_QUALITY", "RISK_GATE")),
    (
        "Analiz",
        (
            "CALCULATE_TECHNICALS",
            "RUN_SECTOR_RELATIVE_ANALYSIS",
            "RUN_PATTERN_AND_REVERSAL_ANALYSIS",
        ),
    ),
    ("Backtest", ("PREVIEW_STRATEGIES", "RUN_BACKTEST")),
    ("Kanıt", ("BUILD_EVIDENCE",)),
    ("Doğrulayıcı", ("GENERATE_EXPLANATION",)),
    ("İnsan", ("HUMAN_REVIEW", "LOG_AND_CLOSE")),
)

TOOL_TR: dict[str, str] = {
    "rank_sector_relative_strength": "Sektör içi göreli güç",
    "test_weekday_pattern": "Haftanın günü etkisi",
    "detect_reversal_events": "Teknik dönüş olayları",
    "find_support_resistance": "Destek ve direnç",
    "calculate_indicators": "Teknik göstergeler",
    "get_stock_history": "Hisse fiyatı",
    "get_index_history": "Endeks",
    "check_data_quality": "Veri kalitesi",
    "get_fundamental_metrics": "Temel göstergeler",
    "calculate_fundamental_change": "Bilanço değişimi ve tepki",
    "get_macro_context": "Makro bağlam",
    "get_news_events": "KAP olayları",
    "get_speech_features": "Konuşma",
    "run_backtest": "Strateji testi",
    "build_evidence_bundle": "Kanıt paketi",
}

CHIPS: tuple[tuple[str, str], ...] = (
    (
        "Sektörde geride kalanlar",
        "PGSUS, havayolu grubunda 2024-01-02 ile 2024-06-28 arasında THYAO'nun gerisinde kaldı mı?",
    ),
    (
        "Haftanın günü etkisi",
        "THYAO hissesinde 2022-01-03 ile 2024-06-28 arasında pazartesi günleri diğer günlerden "
        "farklı bir getiri var mı?",
    ),
    (
        "Teknik dönüş olayları",
        "SASA fiyatı 2023-07-03 ile 2024-06-28 arasında Bollinger alt bandına değdiği günlerden "
        "sonra izleyen bir haftada yükseldi mi?",
    ),
    (
        "Bilanço sonrası tepki",
        "ASELS hissesi 2024-06-28'e kadar açıklanan son çeyrek bilançosundan sonraki günlerde "
        "nasıl tepki verdi?",
    ),
    (
        "Strateji ve benchmark",
        "EREGL için teknik strateji 2022-01-03 ile 2024-06-28 arasında al-tut ve XU100 ile "
        "karşılaştırıldığında nasıl sonuç verdi?",
    ),
    (
        "Makro bağlam",
        "2024-01-02 ile 2024-06-28 arasında dolar/TL, politika faizi ve enflasyon nasıl değişti?",
    ),
    (
        "Merkez bankası konuşmaları",
        "Alexander Wolman'ın Mayıs 2024'teki \"The Fed's Inflation Target\" podcast "
        "konuşmasında hangi konular öne çıktı?",
    ),
)

_MONTHS = (
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
)


def month_tr(iso: str) -> str:
    """``"2024-06-28"`` becomes ``"28 Haziran 2024"``."""
    d = date.fromisoformat(iso)
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"


# Dative suffix by the last word of the year's reading.
_UNITS_DATIVE = {1: "'e", 2: "'ye", 3: "'e", 4: "'e", 5: "'e", 6: "'ya", 7: "'ye", 8: "'e", 9: "'a"}
_TENS_DATIVE = {1: "'a", 2: "'ye", 3: "'a", 4: "'a", 5: "'ye", 6: "'a", 7: "'e", 8: "'e", 9: "'a"}


def _year_dative(year: int) -> str:
    if year % 100 == 0:
        return "'e"  # ends in "yüz" or "bin"
    if year % 10:
        return _UNITS_DATIVE[year % 10]
    return _TENS_DATIVE[(year // 10) % 10]


def data_until_tr(today: str) -> str:
    """The header note, e.g. ``"Veri 28 Haziran 2024'e kadar"``."""
    year = date.fromisoformat(today).year
    return f"Veri {month_tr(today)}{_year_dative(year)} kadar"


def data_until(today: str, last_price_date: str | None) -> str:
    """The date the data runs to: today, capped by the snapshot's last price date."""
    return today if last_price_date is None else min(today, last_price_date)


def number_tr(
    value: float | None, digits: int = 2, *, percent: bool = False, signed: bool = False
) -> str:
    """Format like the evidence sentences: decimal comma, thousands dot, ASCII minus."""
    if value is None:
        return "veri yok"
    sign = "+" if signed else ""
    text = f"{value:{sign},.{digits}f}".replace(",", "\0").replace(".", ",").replace("\0", ".")
    return f"%{text}" if percent else text


REASON_TR: dict[str, str] = {
    "FUTURE_DATE": "Soru, sistem verisinin bittiği tarihten sonrasına bakıyor; araçlar yalnız "
    "geçmişi raporlar.",
    "INVALID_DATE": "Sorudaki tarih okunamadı.",
    "INVALID_DATE_RANGE": "Dönemin başlangıcı bitişinden sonra.",
    "MISSING_TICKER": "Soruda bir hisse ya da sektör bulunamadı.",
    "UNKNOWN_TICKER": "Hisse, çalışma evrenindeki 30 hisseden biri değil.",
    "UNKNOWN_SECTOR": "Sektör, çalışma evrenindeki gruplardan biri değil.",
    "UNKNOWN_SPEECH_SOURCE": "Konuşma onaylı kaynak listesinde değil.",
}


def reason_tr(code: str) -> str:
    """Turkish reason an input was judged unsafe; unknown codes pass through."""
    return REASON_TR.get(code, code)


GATE_TR: dict[str, str] = {
    "PASS": "Geçti",
    "PASS_WITH_WARNINGS": "Uyarıyla geçti",
    "HARD_BLOCK": "Durdurdu",
    "ANALYSIS_UNSAFE": "Güvenli değil",
}

VERDICT_TR: dict[str, str] = {
    "ACCEPT": "Kabul edildi",
    "MODIFY": "Değiştirildi",
    "REJECT": "Reddedildi",
}


# --- tool and gate texts (English in the harness, Turkish on the page) -----------------------
TOOL_WARNING_PREFIX = "Araç uyarısı: "

SAMPLE_WARNING_TR: dict[str, str] = {
    "Limited sample size": "Örneklem sınırlı; sonuç dikkatle okunmalı.",
    "Very small sample size": "Örneklem çok küçük; sonuç güvenilir değil.",
}

# quality finding code -> (text with {count}, text without a count)
QUALITY_TR: dict[str, tuple[str, str]] = {
    "EMPTY_SERIES": ("Seride hiç satır yok.", "Seride hiç satır yok."),
    "SHORT_HISTORY": ("Geçmiş kısa: {count} satır.", "Geçmiş kısa."),
    "DUPLICATE_DATES": ("{count} tarih tekrarlanıyor.", "Tarihler tekrarlanıyor."),
    "NON_MONOTONIC_INDEX": ("Tarihler sıralı değil.", "Tarihler sıralı değil."),
    "MISSING_DAYS": ("{count} işlem günü eksik.", "İşlem günü eksik."),
    "NON_POSITIVE_PRICE": (
        "{count} günde fiyat sıfır ya da negatif.",
        "Fiyat sıfır ya da negatif olan gün var.",
    ),
    "OHLC_INCONSISTENT": (
        "{count} günde açılış/yüksek/düşük/kapanış tutarsız.",
        "Açılış/yüksek/düşük/kapanış tutarsız olan gün var.",
    ),
    "PRICE_JUMP": (
        "{count} günde olağan dışı fiyat sıçraması.",
        "Olağan dışı fiyat sıçraması var.",
    ),
    "STALE_DATA": ("Veri güncel değil.", "Veri güncel değil."),
    "ZERO_VOLUME": ("{count} günde işlem hacmi sıfır.", "İşlem hacmi sıfır olan gün var."),
    "FUTURE_ROWS": (
        "{count} satır referans tarihinden sonra.",
        "Referans tarihinden sonraki satır var.",
    ),
}

# backtest and calendar-pattern flags
FLAG_TR: dict[str, str] = {
    "FEW_TRADES": "Az işlem: sonuç güvenilir değil.",
    "NEGATIVE_AFTER_COST": "İşlem maliyeti sonrası ortalama getiri negatif.",
    "UNDERPERFORMS_BUY_AND_HOLD": "Strateji al-tut getirisinin altında kaldı.",
    "UNDERPERFORMS_XU100": "Strateji XU100 getirisinin altında kaldı.",
    "UNDERPERFORMS_SECTOR_PEERS": "Strateji sektör getirisinin altında kaldı.",
    "NOT_SIGNIFICANT": "Fark istatistiksel olarak anlamlı değil.",
    "UNSTABLE_OUT_OF_SAMPLE": "Sonuç örneklem dışında tutarlı değil.",
}

_SASA_VOLUME_TR = (
    "SASA'da 155 günün hacim verisi yok (Sprint 2 veri denetimi); hacme dayalı göstergeler "
    "SASA için güvenilir değil."
)
_COUNT = re.compile(r"\d+")
_CODE_MESSAGE = re.compile(r"^([A-Z][A-Z0-9_]+): (.*)$", re.S)
# fixed English sentences of the gate and the tools, with their Turkish form
_PATTERNS: tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...] = (
    (
        re.compile(
            r"^Requested period (\S+) to (\S+) extends beyond the available data "
            r"\((\S+) to (\S+)\); results cover the available part only\.$"
        ),
        lambda m: (
            f"İstenen dönem ({m[1]} ile {m[2]}) eldeki verinin ({m[3]} ile {m[4]}) "
            "dışına taşıyor; sonuç yalnız eldeki kısmı kapsar."
        ),
    ),
    (
        re.compile(r"^(\S+) is not in the study universe$"),
        lambda m: f"{m[1]} çalışma evreninde değil.",
    ),
    (re.compile(r"^no quality check was run$"), lambda m: "Veri kalitesi denetimi çalışmadı."),
    (
        re.compile(r"^the quality check gave no status: (\S+)$"),
        lambda m: f"Veri kalitesi denetimi durum vermedi ({m[1]}).",
    ),
    (
        re.compile(r"^the quality check reported HARD_BLOCK$"),
        lambda m: "Veri kalitesi denetimi analizi durdurdu.",
    ),
    (
        re.compile(r"^quality finding ([A-Z0-9_]+): (.*)$", re.S),
        lambda m: f"Veri kalitesi bulgusu: {quality_text(m[1], m[2])}",
    ),
    (
        re.compile(r"^empty data for (\S+) to (\S+)$"),
        lambda m: f"{m[1]} için {m[2]} tarihine kadar veri yok.",
    ),
    (
        re.compile(r"^(\w+): a trade used information of (\S+) for a signal on (\S+)$"),
        lambda m: (
            f"{TOOL_TR.get(m[1], m[1])}: {m[3]} sinyali için {m[2]} tarihli bilgi kullanıldı."
        ),
    ),
    (
        re.compile(r"^(\w+): a statement known from (\S+) is used as of (\S+)$"),
        lambda m: (
            f"{TOOL_TR.get(m[1], m[1])}: {m[2]} tarihinde bilinen bir bilanço {m[3]} "
            "itibarıyla kullanıldı."
        ),
    ),
    (
        re.compile(r"^(\w+): no price rows were returned$"),
        lambda m: f"{TOOL_TR.get(m[1], m[1])}: fiyat satırı dönmedi.",
    ),
)


def quality_text(code: str | None, message: str | None, count: object = None) -> str | None:
    """Turkish sentence of a quality finding; ``count`` else the first number in ``message``."""
    texts = QUALITY_TR.get(code or "")
    if texts is None:
        return message
    if not (isinstance(count, int | float) and not isinstance(count, bool)):
        found = _COUNT.search(message or "")
        count = int(found.group(0)) if found else None
    if count is None:
        return texts[1]
    return texts[0].format(count=number_tr(count, 0))


def tool_text_tr(text: str) -> str:
    """A gate or tool text in Turkish; unknown text keeps its words behind a prefix."""
    text = str(text).strip()
    if text in SAMPLE_WARNING_TR:
        return SAMPLE_WARNING_TR[text]
    if text in FLAG_TR:
        return FLAG_TR[text]
    if text == SASA_VOLUME_WARNING:
        return _SASA_VOLUME_TR
    for pattern, render in _PATTERNS:
        match = pattern.match(text)
        if match:
            return render(match)
    coded = _CODE_MESSAGE.match(text)
    if coded and coded.group(1) in QUALITY_TR:
        return quality_text(coded.group(1), coded.group(2)) or text
    return f"{TOOL_WARNING_PREFIX}{text}"

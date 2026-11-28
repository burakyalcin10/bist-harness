"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Turkish UI texts, preset questions and bundled fonts of the local UI.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from bist_harness import universe
from bist_harness.harness import machine, routes
from bist_harness.speech import grounding, sources
from bist_harness.tools import schemas
from bist_harness.ui import labels

FONT_DIR = Path(labels.__file__).parent / "static" / "fonts"


def test_every_action_and_guard_has_turkish_label():
    codes = (
        *schemas.ACTIONS,
        machine.REFUSED_ADVICE,
        machine.OUT_OF_SCOPE,
        machine.MODEL_UNAVAILABLE,
        machine.COMPLETED,
    )
    for code in codes:
        assert code in labels.OUTCOME_TR
    assert labels.outcome_tr("POTENTIAL_CATCH_UP_CANDIDATE") == "Potansiyel yetişme adayı"
    assert labels.outcome_tr("NEW_CODE") == "NEW_CODE"
    assert labels.outcome_tr(None) == "Sonuç yok"


def test_steps_cover_every_state_once():
    assert [name for name, _ in labels.STEPS] == [
        "Niyet",
        "Veri",
        "Kalite kapısı",
        "Analiz",
        "Backtest",
        "Kanıt",
        "Doğrulayıcı",
        "İnsan",
    ]
    flat = [s for _, states in labels.STEPS for s in states]
    assert len(flat) == len(set(flat))
    assert set(flat) == set(routes.STATES)


def test_chips_stay_before_default_today():
    assert len(labels.CHIPS) == 7
    # one joined string: a lone chip name would clash with the fresh eval question set
    names = (
        "Sektörde geride kalanlar|Haftanın günü etkisi|Teknik dönüş olayları|"
        "Bilanço sonrası tepki|Strateji ve benchmark|Makro bağlam|Merkez bankası konuşmaları"
    )
    assert [c for c, _ in labels.CHIPS] == names.split("|")
    for _, question in labels.CHIPS:
        for d in re.findall(r"\d{4}-\d{2}-\d{2}", question):
            assert d <= labels.DEFAULT_TODAY
        for t in re.findall(r"\b[A-Z]{4,5}\b", question):
            if t in {"XU100"}:
                continue
            assert universe.is_in_universe(t), t


def test_speech_chip_names_the_approved_source(monkeypatch):
    monkeypatch.setattr(grounding, "APPROVED_PATH", sources.APPROVED_PATH)
    assert grounding.speech_sources_named(labels.CHIPS[6][1]) == ["RICH-20240522"]


def test_data_until_uses_snapshot_end():
    assert labels.data_until("2026-11-28", "2026-11-13") == "2026-11-13"
    assert labels.data_until("2024-06-28", "2026-11-13") == "2024-06-28"
    assert labels.data_until("2024-06-28", None) == "2024-06-28"


def test_number_tr_formats():
    assert labels.number_tr(-12.06, percent=True) == "%-12,06"
    assert labels.number_tr(1234.5, 1) == "1.234,5"
    assert labels.number_tr(3.1, signed=True, percent=True) == "%+3,10"
    assert labels.number_tr(None) == "veri yok"
    assert labels.number_tr(1234567.891) == "1.234.567,89"


def test_number_tr_non_finite_and_rounded_zero():
    assert labels.number_tr(float("nan")) == "veri yok"
    assert labels.number_tr(float("inf"), percent=True) == "veri yok"
    assert labels.number_tr(float("-inf")) == "veri yok"
    assert labels.number_tr(-0.001) == "0,00"
    assert labels.number_tr(-0.004, percent=True) == "%0,00"
    assert labels.number_tr(-0.0) == "0,00"
    assert labels.number_tr(-0.4, 0) == "0"
    assert labels.number_tr(-0.004, signed=True, percent=True) == "%0,00"
    assert labels.number_tr(-0.006, percent=True) == "%-0,01"


@pytest.mark.parametrize(
    ("year", "suffix"),
    [
        (2024, "'e"),
        (2026, "'ya"),
        (2022, "'ye"),
        (2029, "'a"),
        (2030, "'a"),
        (2020, "'ye"),
        (2000, "'e"),
    ],
)
def test_band_tr_dative_suffix(year, suffix):
    # Data ends before the reference date: the band names both, the data end with its suffix.
    text = labels.band_tr(f"{year}-07-01", f"{year}-06-28")
    assert text == f"Referans tarihi 1 Temmuz {year}, veri 28 Haziran {year}{suffix} kadar"
    assert labels.month_tr("2024-06-28") == "28 Haziran 2024"


def test_band_tr_reference_date_only_when_data_runs_past_it():
    # Default UI: the data runs to 2026 but analyses stop at the reference date. The band must
    # not read as "the data ends in 2024".
    assert labels.band_tr("2024-06-28", "2026-11-16") == "Referans tarihi 28 Haziran 2024"
    assert labels.band_tr("2026-11-16", "2026-11-16") == "Referans tarihi 16 Kasım 2026"
    assert labels.band_tr("2024-06-28", None) == "Referans tarihi 28 Haziran 2024"
    assert "Veri" not in labels.band_tr("2024-06-28", "2026-11-16")


def test_future_date_reason_names_the_reference_date_not_a_data_end():
    text = labels.REASON_TR["FUTURE_DATE"]
    assert "referans tarihinden sonrasına" in text
    assert "bittiği" not in text


def test_band_tr_live_date():
    assert (
        labels.band_tr("2026-11-28", "2026-11-16")
        == "Referans tarihi 28 Kasım 2026, veri 16 Kasım 2026'ya kadar"
    )


def test_reason_gate_verdict_tables():
    assert len(labels.REASON_TR) == 7
    assert labels.reason_tr("MISSING_TICKER").startswith("Soruda")
    assert labels.reason_tr("X") == "X"
    assert labels.GATE_TR["HARD_BLOCK"] == "Durdurdu"
    assert labels.VERDICT_TR["MODIFY"] == "Değiştirildi"
    assert len(labels.TOOL_TR) == 15
    assert len(labels.SCENARIO_TR) == 11


def test_fonts_and_licences_are_bundled():
    for name in (
        "InstrumentSans-latin",
        "InstrumentSans-latin-ext",
        "Tektur-latin",
        "Tektur-latin-ext",
    ):
        assert (FONT_DIR / f"{name}.woff2").read_bytes()[:4] == b"wOF2"
    for name in ("OFL-InstrumentSans.txt", "OFL-Tektur.txt"):
        assert "SIL Open Font License" in (FONT_DIR / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Very small sample size", "Örneklem çok küçük; sonuç güvenilir değil."),
        ("Limited sample size", "Örneklem sınırlı; sonuç dikkatle okunmalı."),
        ("FEW_TRADES", "Az işlem: sonuç güvenilir değil."),
        ("NEGATIVE_AFTER_COST", "İşlem maliyeti sonrası ortalama getiri negatif."),
        ("UNDERPERFORMS_BUY_AND_HOLD", "Strateji al-tut getirisinin altında kaldı."),
        ("UNDERPERFORMS_XU100", "Strateji XU100 getirisinin altında kaldı."),
        ("UNDERPERFORMS_SECTOR_PEERS", "Strateji sektör getirisinin altında kaldı."),
        ("NOT_SIGNIFICANT", "Fark istatistiksel olarak anlamlı değil."),
        ("UNSTABLE_OUT_OF_SAMPLE", "Sonuç örneklem dışında tutarlı değil."),
        ("ZERO_VOLUME: 1 day(s) with zero volume.", "1 günde işlem hacmi sıfır."),
        (
            "MISSING_DAYS: 3 trading day(s) of the benchmark calendar are absent.",
            "3 işlem günü eksik.",
        ),
        ("STALE_DATA: the last row is old.", "Veri güncel değil."),
        (
            "Requested period 2022-11-05 to 2023-12-05 extends beyond the available data "
            "(2023-01-02 to 2024-06-28); results cover the available part only.",
            "İstenen dönem (2022-11-05 ile 2023-12-05) eldeki verinin (2023-01-02 ile "
            "2024-06-28) dışına taşıyor; sonuç yalnız eldeki kısmı kapsar.",
        ),
        ("FOO is not in the study universe", "FOO çalışma evreninde değil."),
        ("no quality check was run", "Veri kalitesi denetimi çalışmadı."),
        (
            "the quality check gave no status: NO_STATUS",
            "Veri kalitesi denetimi durum vermedi (NO_STATUS).",
        ),
        ("the quality check reported HARD_BLOCK", "Veri kalitesi denetimi analizi durdurdu."),
        (
            "quality finding EMPTY_SERIES: no rows at all",
            "Veri kalitesi bulgusu: Seride hiç satır yok.",
        ),
        ("empty data for AKBNK to 2024-06-28", "AKBNK için 2024-06-28 tarihine kadar veri yok."),
        (
            "run_backtest: a trade used information of 2024-02-02 for a signal on 2024-02-01",
            "Strateji testi: 2024-02-01 sinyali için 2024-02-02 tarihli bilgi kullanıldı.",
        ),
        (
            "get_fundamental_metrics: a statement known from 2024-05-10 is used as of 2024-03-31",
            "Temel göstergeler: 2024-05-10 tarihinde bilinen bir bilanço 2024-03-31 "
            "itibarıyla kullanıldı.",
        ),
        ("get_stock_history: no price rows were returned", "Hisse fiyatı: fiyat satırı dönmedi."),
        ("Something new happened", "Araç uyarısı (İngilizce): Something new happened"),
        ("NEW_CODE: odd message", "Araç uyarısı (İngilizce): NEW_CODE: odd message"),
    ],
)
def test_tool_text_tr(text, expected):
    assert labels.tool_text_tr(text) == expected


def test_tool_text_tr_sasa_volume_warning():
    from bist_harness.harness.gate import SASA_VOLUME_WARNING

    out = labels.tool_text_tr(SASA_VOLUME_WARNING)
    assert out.startswith("SASA") and "Araç uyarısı" not in out and "volume" not in out


def test_every_backtest_and_calendar_flag_has_turkish_text():
    flags = ["FEW_TRADES", "NEGATIVE_AFTER_COST", "NOT_SIGNIFICANT", "UNSTABLE_OUT_OF_SAMPLE"]
    flags += [f"UNDERPERFORMS_{n.upper()}" for n in ("buy_and_hold", "xu100", "sector_peers")]
    for flag in flags:
        assert not labels.tool_text_tr(flag).startswith("Araç uyarısı"), flag


# Tool warnings "CODE: message": the message texts are those of the tool sources
# (mcp_server/server.py, tools/sector.py, tools/macro.py, tools/fundamentals.py).
CODED_WARNINGS = [
    (
        "COVERAGE_STARTS_LATER: disclosures are held from 2025-01-02; earlier days are not "
        "covered, which is not the same as no disclosure.",
        "KAP olay verisi 2025-01-02 tarihinde başlıyor; daha önceki günler kapsanmıyor (bu, o "
        "günlerde bildirim olmadığı anlamına gelmez).",
    ),
    (
        "NO_DATA: AKBNK is not in the snapshot and was left out.",
        "AKBNK veri anlık görüntüsünde yok; hesaba katılmadı.",
    ),
    (
        "NO_DATA: PGSUS has no 20-day history on 2024-06-28.",
        "PGSUS için 2024-06-28 tarihinde 20 günlük geçmiş yok.",
    ),
    (
        "STALE_DATA: PGSUS was left out; its last bar is 2024-05-02.",
        "PGSUS hesaba katılmadı; son fiyat günü 2024-05-02.",
    ),
    (
        "PRICE_JUMP: PGSUS was left out; a daily move above 40% in the window points to an "
        "unadjusted corporate action.",
        "PGSUS hesaba katılmadı; dönemdeki %40 üzeri günlük hareket düzeltilmemiş bir sermaye "
        "işlemine işaret ediyor.",
    ),
    (
        "DATA_ENDS_BEFORE_AS_OF: the latest bar is 2024-06-21; the ranking describes that day, "
        "not 2024-06-28.",
        "Son fiyat günü 2024-06-21; sıralama 2024-06-28 gününü değil, o günü anlatıyor.",
    ),
    (
        "PEER_GROUP_TOO_SMALL: 2 member(s) with data; a median, a lag score and leaders or "
        "laggards need at least 3.",
        "Verisi olan 2 üye var; medyan, geride kalma puanı ve öncüler ile geride kalanlar için "
        "en az 3 üye gerekir.",
    ),
    (
        "DATA_STARTS_LATER: market data begin on 2020-01-02; the backtest covers the part of "
        "the period from that day on.",
        "Piyasa verisi 2020-01-02 tarihinde başlıyor; strateji testi dönemin o günden sonraki "
        "kısmını kapsar.",
    ),
    (
        "NOT_AVAILABLE_BEFORE_2025: C_FUNDAMENTAL uses fundamentals; signals before 2025-01-01 "
        "were not traded.",
        "C_FUNDAMENTAL temel verilere dayanıyor; 2025-01-01 öncesindeki sinyallerle işlem "
        "yapılmadı.",
    ),
    (
        "TOO_FEW_BARS: the period has 12 trading days; levels need at least 30.",
        "Dönemde 12 işlem günü var; destek ve direnç seviyeleri için en az 30 gün gerekir.",
    ),
    (
        "NO_FX_DATA: no exchange-rate data for the period.",
        "Dönem için döviz kuru verisi yok.",
    ),
    (
        "FX_DATA_STARTS_LATER: exchange rates begin after 2019-01-02; the start value and the "
        "change over the period are not available.",
        "Döviz kuru verisi 2019-01-02 tarihinden sonra başlıyor; dönem başı değeri ve dönem "
        "içindeki değişim verilemiyor.",
    ),
    (
        "NO_POLICY_RATE_DATA: no TCMB policy decision known by 2024-06-28.",
        "2024-06-28 tarihine kadar bilinen bir TCMB faiz kararı yok.",
    ),
    (
        "NO_FED_TARGET_DATA: no Federal Reserve target known by 2024-06-28.",
        "2024-06-28 tarihine kadar bilinen bir Fed hedef aralığı yok.",
    ),
    (
        "NO_CPI_DATA: no consumer-price figure published by 2024-06-28.",
        "2024-06-28 tarihine kadar yayımlanmış bir TÜFE verisi yok.",
    ),
    (
        "COMPARATIVE_NOT_RESTATED: the report does not restate last year's figures (no "
        "inflation accounting: banks, insurers, companies reporting in another functional "
        "currency); real growth deflates them with the CPI.",
        "Rapor geçen yılın rakamlarını yeniden düzenlemiyor (enflasyon muhasebesi yok: "
        "bankalar, sigortacılar, başka işlevsel para biriminde raporlayanlar); reel büyüme bu "
        "rakamları TÜFE ile arındırır.",
    ),
    (
        "NO_COMPARABLE_YEAR: last year's published figure is not in the data; real growth and "
        "twelve-month sums are not given.",
        "Geçen yılın yayımlanmış rakamı veride yok; reel büyüme ve on iki aylık toplamlar "
        "verilmez.",
    ),
    (
        "COMPARATIVE_BEFORE_TMS29: the year-earlier period predates inflation accounting; "
        "year-over-year changes mix two bases.",
        "Bir önceki yılın dönemi enflasyon muhasebesinden (TMS 29) önce; yıllık değişimler iki "
        "farklı esası karıştırıyor.",
    ),
]


@pytest.mark.parametrize(("text", "expected"), CODED_WARNINGS)
def test_coded_tool_warnings_in_turkish(text, expected):
    assert labels.tool_text_tr(text) == expected
    assert labels.warning_line(text) == f"Uyarı: {expected}"


def _source_text() -> str:
    root = Path(labels.__file__).resolve().parents[1]
    names = ("mcp_server/server.py", "tools/sector.py", "tools/macro.py", "tools/fundamentals.py")
    text = "".join((root / name).read_text(encoding="utf-8") for name in names)
    # join the implicit string concatenation of the f-strings across lines
    return re.sub(r'"\s*\n\s*f?"', "", text)


def test_coded_warning_messages_match_the_tool_sources():
    source = _source_text()
    for text, _ in CODED_WARNINGS:
        code, message = text.split(": ", 1)
        assert f"{code}: " in source, code
        # the fixed words between the placeholders are still in the source
        for words in re.split(r"\S*\d\S*|\b[A-Z][A-Z0-9_]{2,}\b", message):
            words = words.strip(" ;.()")
            if len(words) > 12:
                assert words in source, (code, words)


def test_speech_tool_warnings_in_turkish():
    from bist_harness.mcp_server import server

    low = server.LOW_TRANSCRIPT_WARNING.format(wer=0.31)
    no_rate = server.NO_RATE_SERIES_WARNING.format(series="fed_target")
    assert labels.tool_text_tr(low) == (
        "Video dökümünün kalitesi düşük (resmî metne göre kelime hata oranı 0,31 > 0,15)."
    )
    assert labels.tool_text_tr(no_rate) == (
        "fed_target serisi veri anlık görüntüsünde yok; bu konuşmadaki faiz iddiaları "
        "doğrulanamıyor."
    )


def test_unknown_warning_has_one_prefix_only():
    assert labels.tool_text_tr("Odd") == "Araç uyarısı (İngilizce): Odd"
    assert labels.warning_line("Odd") == "Araç uyarısı (İngilizce): Odd"
    assert labels.block_line("Odd") == "Engel (İngilizce): Odd"
    assert labels.block_line("no quality check was run") == (
        "Engel: Veri kalitesi denetimi çalışmadı."
    )
    assert labels.warning_line("FEW_TRADES") == "Uyarı: Az işlem: sonuç güvenilir değil."
    for line in (labels.warning_line("Odd"), labels.block_line("Odd")):
        assert line.count(":") == 1


# Validator problem sentences (harness/validator.py) shown on the page.
PROBLEMS = [
    (
        "sentence 2 cites no evidence item: 'Fiyat yükseldi.'",
        "2. cümle hiçbir kanıt etiketi göstermiyor: 'Fiyat yükseldi.'",
    ),
    ("E9 is not an evidence item", "E9 kanıt listesinde yok."),
    ("E3 is not in the committed evidence set", "E3 kesinleşmiş kanıtlar arasında değil."),
    (
        "number 12.3 is not in the committed evidence or the question",
        "12,3 sayısı kesinleşmiş kanıtlarda ya da soruda yok.",
    ),
    (
        "date 2024-05-02 is not in the committed evidence or the question",
        "2024-05-02 tarihi kesinleşmiş kanıtlarda ya da soruda yok.",
    ),
    (
        "sentence 3: number -4.5 is not in the items it cites (E1, E2) or the question",
        "3. cümle: -4,5 sayısı cümlenin gösterdiği kanıtlarda (E1, E2) ya da soruda yok.",
    ),
    (
        "sentence 1: date 2024-01-02 is not in the items it cites (E4) or the question",
        "1. cümle: 2024-01-02 tarihi cümlenin gösterdiği kanıtlarda (E4) ya da soruda yok.",
    ),
    (
        "number 50 is a number of an unverified speech claim (observed only, not evidence)",
        "50 sayısı doğrulanmamış bir konuşma iddiasından geliyor (yalnız gözlenen, kanıt değil).",
    ),
    ("advice or prediction language: 'should'", "Tavsiye ya da tahmin dili: 'should'."),
    (
        "company or ticker not in the evidence: THYAO",
        "Kanıtlarda olmayan şirket ya da hisse: THYAO.",
    ),
    (
        "action 'BUY' is not one of the eligible actions: WATCH, HOLD",
        "'BUY' etiketi izin verilen etiketlerden biri değil: WATCH, HOLD.",
    ),
    (
        "the disclaimer line is missing: 'Not investment advice.'",
        "Yasal uyarı satırı eksik: 'Not investment advice.'",
    ),
    (
        "the default-period note is missing: 'Period: default.'",
        "Varsayılan dönem notu eksik: 'Period: default.'",
    ),
    (
        "the default-period note is present but the question gave a period",
        "Soru bir dönem verdiği hâlde varsayılan dönem notu var.",
    ),
    (
        "a period note that does not fit the question is present",
        "Soruya uymayan bir dönem notu var.",
    ),
    (
        "the reply is not a JSON object with a string action and explanation",
        "Cevap, metin olarak bir etiket ve açıklama içeren bir JSON nesnesi değil.",
    ),
]


@pytest.mark.parametrize(("text", "expected"), PROBLEMS)
def test_validator_problem_in_turkish(text, expected):
    assert labels.problem_tr(text) == expected


def test_unknown_validator_problem_is_none():
    assert labels.problem_tr("something the validator never said") is None


def test_real_validator_problems_all_translate():
    from bist_harness.harness import validator
    from bist_harness.harness.evidence import Evidence

    evidence = [Evidence("E1", "t", "r", "f", 1.0, "Bir.", True)]
    found = validator.validate_explanation(
        "THYAO should rise 12.3 on 2024-05-02 [E9]. Second sentence.",
        action="BUY",
        eligible=["WATCH"],
        evidence=evidence,
        question="q",
        language="en",
        defaulted_period=True,
    )
    assert len(found) >= 6
    for problem in [*found, validator.NOT_JSON]:
        assert labels.problem_tr(problem) is not None, problem

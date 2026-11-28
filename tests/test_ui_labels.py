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
def test_data_until_tr(year, suffix):
    assert labels.data_until_tr(f"{year}-06-28") == f"Veri 28 Haziran {year}{suffix} kadar"
    assert labels.month_tr("2024-06-28") == "28 Haziran 2024"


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
        ("Something new happened", "Araç uyarısı: Something new happened"),
        ("NEW_CODE: odd message", "Araç uyarısı: NEW_CODE: odd message"),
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

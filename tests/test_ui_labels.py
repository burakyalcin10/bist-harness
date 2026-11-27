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

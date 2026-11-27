"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Smoke test of ``scripts/ui_preview.py``: the chip-to-family mapping and the gold dates.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from bist_harness.finetune import questions as fq
from bist_harness.ui import labels

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ui_preview.py"


@pytest.fixture(scope="module")
def preview():
    spec = importlib.util.spec_from_file_location("ui_preview", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_chip_maps_to_an_existing_family(preview):
    assert len(preview.CHIP_FAMILIES) == len(labels.CHIPS) == 7
    for (_, text), family in zip(labels.CHIPS, preview.CHIP_FAMILIES, strict=True):
        assert preview.family_for(text) == family
        assert family in fq.FAMILIES


def test_other_text_is_a_price_summary(preview):
    assert preview.family_for("herhangi bir soru") == "price_summary"
    assert preview.family_for("hardblock") == "price_summary"


def test_gold_questions_stay_on_or_before_the_cutoff(preview):
    for family in (*preview.CHIP_FAMILIES, preview.FALLBACK_FAMILY):
        q = preview.gold_question(family)
        assert q.family == family
        assert q.today <= "2024-06-28"
        assert all(d <= "2024-06-28" for d in re.findall(r"\d{4}-\d{2}-\d{2}", q.text))

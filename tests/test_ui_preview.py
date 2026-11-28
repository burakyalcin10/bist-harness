"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Smoke test of ``scripts/ui_preview.py``: the chip-to-family mapping and the gold dates.
"""

from __future__ import annotations

import importlib.util
import re
import time
from pathlib import Path

import pytest

from bist_harness.finetune import questions as fq
from bist_harness.ui import labels

from .test_finetune_build import synthetic
from .test_offline import no_network  # noqa: F401  (fixture)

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


def _finish(runner, question):
    job_id = runner.start(question)
    seen = 0
    while True:
        events = runner.events(job_id, seen, timeout=30)
        seen += len(events)
        if events and events[-1]["type"] in ("done", "error"):
            return events[-1]


def test_down_run_reports_model_unavailable(preview, tmp_path, no_network):  # noqa: F811
    with synthetic(tmp_path):
        done = _finish(preview.make_runner(down=True), "THYAO son bir ayda nasıl gitti?")
    assert done["type"] == "done"
    assert done["view"]["outcome"] == "MODEL_UNAVAILABLE"


def test_hardblock_view_keeps_its_gate_reasons(preview, tmp_path, no_network):  # noqa: F811
    from bist_harness.ui import view

    original = view.quality_gate
    with synthetic(tmp_path):
        done = _finish(preview.make_runner(down=False), preview.HARDBLOCK)
    assert done["type"] == "done"
    v = done["view"]
    assert v["gate"]["status"] == "HARD_BLOCK"
    notice = next(n for n in v["notices"] if n["kind"] == "hard_block")
    assert "Block: " in notice["text"]
    # the worker restores the gate after it emits `done`; wait for that
    deadline = time.monotonic() + 2.0
    while view.quality_gate is not original and time.monotonic() < deadline:
        time.sleep(0.01)
    assert view.quality_gate is original  # the preview-only patch is undone


def test_preview_store_defaults_to_temp_never_the_real_store(preview, monkeypatch):
    import tempfile

    from bist_harness.harness import session

    args = preview.build_parser().parse_args([])
    assert Path(args.store) == Path(tempfile.gettempdir()) / "bist-ui-preview.sqlite"
    real = session._store_path
    monkeypatch.setattr(session, "_store_path", real)  # restored after the test
    target = Path(tempfile.gettempdir()) / "x-preview.sqlite"
    preview.use_store(target)
    assert session._store_path() == target
    assert session._store_path() != real()
    custom = preview.build_parser().parse_args(["--store", str(target)])
    assert Path(custom.store) == target

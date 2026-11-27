"""Static UI assets: no external URLs, every chart kind drawn, no inline style attributes."""

from __future__ import annotations

import re
from pathlib import Path

from bist_harness.ui import charts

STATIC = Path(__file__).resolve().parents[1] / "src" / "bist_harness" / "ui" / "static"
FORBIDDEN = ("http://", "https://", "//cdn", "@import url(")


def _text_files() -> list[Path]:
    return [p for p in STATIC.rglob("*") if p.suffix in {".html", ".css", ".js"}]


def test_static_files_have_no_external_urls():
    files = _text_files()
    assert any(p.name == "charts.js" for p in files)
    for path in files:
        text = path.read_text(encoding="utf-8")
        for needle in FORBIDDEN:
            assert needle not in text, f"{path.name} contains {needle!r}"


def test_charts_js_covers_every_kind():
    source = (STATIC / "charts.js").read_text(encoding="utf-8")
    drawn = source[source.index("function draw(") :]  # the draw switch, not tableData's
    for kind in charts.KINDS:
        assert f'case "{kind}"' in drawn, kind


def test_charts_js_exports_api_and_no_inline_style_attribute():
    source = (STATIC / "charts.js").read_text(encoding="utf-8")
    assert "window.BistCharts" in source
    assert not re.search(r"""setAttribute\(\s*["']style["']""", source)
    assert not re.search(r"""\bstyle\s*=\s*["']""", source)
    assert "innerHTML" not in source
    # spec 10.6: ASCII hyphen-minus, like the evidence sentences
    assert "−" not in source and "\u2212" not in source
    assert "fixMinus" not in source

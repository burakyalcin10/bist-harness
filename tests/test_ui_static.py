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


def test_index_loads_only_local_assets():
    source = (STATIC / "index.html").read_text(encoding="utf-8")
    refs = re.findall(r"""\b(?:src|href)\s*=\s*["']([^"']*)["']""", source)
    for ref in refs:
        # "data:," is the empty favicon (CSP img-src allows data:), so no /favicon.ico 404
        assert ref.startswith("/static/") or ref.startswith("#") or ref == "data:,", ref
        if ref.startswith("/static/"):
            assert (STATIC / ref[len("/static/") :]).is_file(), ref
    for needed in ("app.css", "charts.css", "charts.js", "app.js"):
        assert f"/static/{needed}" in refs, needed
    assert not re.search(r"""\bstyle\s*=""", source)  # CSP style-src 'self'
    assert "<script>" not in source and "onsubmit" not in source  # no inline script
    assert '<link rel="icon" href="data:,">' in source


def test_font_faces_point_to_bundled_files():
    source = (STATIC / "app.css").read_text(encoding="utf-8")
    urls = re.findall(r"""url\(\s*["']?([^"')]+)["']?\s*\)""", source)
    assert len(urls) >= 4
    for url in urls:
        assert url.startswith("/static/fonts/"), url
        assert (STATIC / url[len("/static/") :]).is_file(), url
    assert source.count("@font-face") == 4
    assert source.count("unicode-range") == 4
    assert source.count("font-display: swap") == 4


def test_text_is_never_inserted_as_html():
    source = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "textContent" in source
    assert "innerHTML" not in source and "insertAdjacentHTML" not in source
    assert "outerHTML" not in source and "document.write" not in source
    assert "tool_tr" in source  # live step tools use the Turkish name (call event)
    for line in source.splitlines():
        if "innerHTML" in line or "insertAdjacentHTML" in line or "outerHTML" in line:
            for name in ("question", "answer", "sentence", "message", "reason"):
                assert name not in line, line
    assert not re.search(r"""setAttribute\(\s*["']style["']""", source)
    assert not re.search(r"""\bstyle\s*=\s*["']""", source)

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
        assert (
            ref.startswith("/static/")
            or ref.startswith("#")
            or ref in {"data:,", "/benchmark", "/trace"}
        ), ref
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


def _function(source: str, name: str) -> str:
    """The text of ``function name(`` up to the next function of the module."""
    start = source.index(f"function {name}(")
    end = source.find("\n  function ", start + 1)
    end = min(e for e in (end, source.find("\n  async function ", start + 1)) if e > 0)
    return source[start:end]


def test_a_drawing_error_cannot_lock_the_page():
    charts_js = (STATIC / "charts.js").read_text(encoding="utf-8")
    draw = _function(charts_js, "draw")
    assert "try {" in draw and "catch" in draw  # a failing kind falls back to the table
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    done = _function(app, "onDone")
    assert "try {" in done and "catch" in done and "finally" in done
    assert "store(null)" in done  # a done view that cannot be drawn is not resumed again
    assert "lock(false)" in done
    assert "try {" in _function(app, "drawChart")  # every BistCharts.draw call is guarded
    assert app.count("BistCharts.draw(") == 1


def test_page_keeps_tool_errors_and_starts_with_step_one_active():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "error: t.error || null" in _function(app, "renderView")
    assert "st.active = 1" in _function(app, "startJob")
    assert 's.detail.replace(" ("' not in app  # the gate tag reads v.gate.status, not text


def test_down_model_note_does_not_block_asking():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    note = (
        "The local model is unreachable right now; if you send a question, "
        "'Model unavailable' may appear after about 5 minutes."
    )
    assert note in app
    ask = _function(app, "ask")
    assert "downNote()" in ask and "model_state" not in ask  # a note only, never a block


def test_demo_doc_states_what_is_true_about_offline_use():
    doc = (Path(__file__).resolve().parents[1] / "docs" / "demo.md").read_text(encoding="utf-8")
    assert "çevrimdışı çalışır" not in doc
    assert "internete istek göndermez" in doc
    assert "K-090" in doc


def test_series_chart_is_drawn_and_fetched_by_analysis_id_only():
    charts_js = (STATIC / "charts.js").read_text(encoding="utf-8")
    drawn = charts_js[charts_js.index("function draw(") :]
    assert 'case "price_series"' in drawn
    assert 'case "price_series"' in charts_js[: charts_js.index("function draw(")]  # table twin
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert '"/api/series?analysis=" + encodeURIComponent(id)' in app_js
    assert "ticker=" not in app_js and "&end=" not in app_js  # no free parameters


def test_iso_dates_are_shown_readably_without_changing_the_text():
    app_js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "ISO_DATE" in app_js and 'el("time"' in app_js
    assert 'setAttribute("datetime"' in app_js  # the ISO value stays on the element


def test_page_shows_the_wrong_model_warning_the_lock_and_the_demo_label():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    for node in ("modelwarn", "demolabel", "modelpicklabel"):
        assert f'id="{node}"' in html
    assert "Not the delivered model: " in script
    for field in ("s.delivered", "s.model_locked", "s.demo_label"):
        assert field in script


def test_index_has_benchmark_link_outside_the_guarded_picker():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<a class="navlink" href="/benchmark">Benchmark</a>' in html
    assert ".navlink" in (STATIC / "app.css").read_text(encoding="utf-8")
    assert "navlink:focus-visible" in (STATIC / "app.css").read_text(encoding="utf-8")
    link = html.index('class="navlink"')
    assert html.index('id="modelpicklabel"') < link  # next to the picker, not inside its label
    assert html.index("</label>", html.index('id="modelpicklabel"')) < link


def test_charts_js_names_a_nearest_level_without_strength():
    source = (STATIC / "charts.js").read_text(encoding="utf-8")
    assert "(not among the strongest levels)" in source
    assert 'isNum(l.strength) ? "Strength "' in source
    assert '"nearest", "\u2014"' in source

"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The interactive chart page of ``bist``: one self-contained HTML file that draws a chart with the
web UI's own ``charts.js`` and ``charts.css`` (hover crosshair, tooltips, table view), opened
from the terminal link. No server, no network: everything is inside the file.
"""

from __future__ import annotations

import json
import re

from bist_harness.cli import page
from bist_harness.ui import series as ui_series

STATIC = ui_series.__file__.rsplit("series.py", 1)[0] + "static/"
CHART = {
    "kind": "price_series",
    "title": "Close with 20 and 50-day averages",
    "ticker": "THYAO",
    "caption": "28 November 2025 to 13 November 2026",
    "language": "en",
    "dates": ["2026-11-12", "2026-11-13"],
    "lines": [{"name": "Close", "role": "close", "values": [318.5, 320.25]}],
}


def _page(chart=CHART, **kw) -> str:
    base = dict(title="THYAO · Close", subtitle="THYAO, 2025 to 2026", source="Display data")
    base.update(kw)
    return page.chart_page(chart, **base)


def test_page_carries_the_web_uis_own_chart_code_and_styles():
    html = _page()
    charts_js = open(STATIC + "charts.js", encoding="utf-8").read()
    charts_css = open(STATIC + "charts.css", encoding="utf-8").read()
    assert charts_js in html and charts_css in html
    assert "BistCharts.draw(" in html and "compact: false" in html
    assert "Show the data as a table" not in html  # charts.js draws its own table toggle


def test_page_embeds_the_chart_data_exactly():
    html = _page()
    blob = re.search(r'<script type="application/json" id="chart-data">(.*?)</script>', html, re.S)
    assert blob is not None
    assert json.loads(blob.group(1)) == CHART


def test_page_needs_no_network():
    html = _page()
    assert not re.search(r"""(?:src|href)\s*=\s*["']?(?:https?:)?//""", html)
    assert "url(/static" not in html and 'url("/static' not in html
    assert "data:font/woff2;base64," in html  # the UI's font, inside the file
    assert "Content-Security-Policy" in html and "connect-src 'none'" in html


def test_text_is_escaped_and_data_cannot_close_its_script():
    nasty = dict(CHART, title="</script><script>alert(1)</script>")
    html = _page(nasty, title="<b>T</b>", subtitle="a & b", source="<i>s</i>")
    assert "<b>T</b>" not in html and "&lt;b&gt;T&lt;/b&gt;" in html
    assert "a &amp; b" in html and "&lt;i&gt;s&lt;/i&gt;" in html
    data = html.split('id="chart-data">', 1)[1].split("</script>", 1)[0]
    assert "</script" not in data.lower() and "<script" not in data.lower()
    assert json.loads(data)["title"] == nasty["title"]


def test_page_keeps_turkish_letters_and_the_disclaimer():
    html = _page(subtitle="Getiri %5 · Şubat–Ağustos")
    assert '<meta charset="utf-8">' in html and "Şubat–Ağustos" in html
    assert "Educational use only. Not investment advice." in html


def test_write_page_writes_utf8(tmp_path):
    path = page.write_page(CHART, tmp_path / "x.html", title="T", subtitle="S", source="src")
    assert path.read_text(encoding="utf-8") == _page(title="T", subtitle="S", source="src")

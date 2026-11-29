"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The interactive chart page behind the terminal's "Click to inspect" link: one self-contained HTML
file that draws the chart with the web UI's own ``charts.js`` and ``charts.css`` (hover
crosshair, every value of the nearest date in the tooltip, marker dates, its "Show as table"),
so the terminal's chart can be inspected exactly like the page's. The chart object is the one
the web UI draws (``ui.series.build_series`` / a card's ``chart``); nothing is computed here.

No server and no network: the scripts, styles and the UI's font (``data:`` URIs) are inside the
file, and its Content-Security-Policy refuses every connection. ``ui/static`` is only read.
"""

from __future__ import annotations

import base64
import html
import json
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "ui" / "static"
DISCLAIMER = "CSE-481 Engineering Economics · Educational use only. Not investment advice."
CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "font-src data:; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'"
)
_FONT_FACE = re.compile(r"@font-face\s*\{[^}]*\}", re.S)
_FONT_URL = re.compile(r'url\("/static/fonts/([A-Za-z0-9._-]+\.woff2)"\)')

PAGE_CSS = """
body {
  margin: 0;
  background: var(--chart-ivory);
  color: var(--chart-navy);
  font-family: var(--chart-font);
}
main { max-width: 1120px; margin: 0 auto; padding: 28px 24px 40px; }
h1 { font-size: 22px; font-weight: 650; margin: 0 0 4px; }
.sub { color: var(--chart-ink-soft); margin: 0 0 18px; font-size: 15px; }
.card {
  background: var(--chart-surface);
  border: 1px solid var(--chart-grid);
  border-radius: 10px;
  padding: 18px 20px 12px;
}
.hint { color: var(--chart-ink-soft); font-size: 13px; margin: 0 0 10px; }
.source { color: var(--chart-ink-soft); font-size: 13px; margin: 14px 0 0; }
footer { color: var(--chart-ink-soft); font-size: 12px; margin-top: 26px; }
"""

DRAW_JS = """
(function () {
  "use strict";
  var chart = JSON.parse(document.getElementById("chart-data").textContent);
  var box = document.getElementById("chart");
  try {
    window.BistCharts.draw(box, chart, { compact: false });  // with its own "Show as table"
  } catch (e) {
    box.textContent = "no data";
  }
})();
"""


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def _inline_fonts(css: str) -> str:
    """``css`` with every ``url("/static/fonts/….woff2")`` replaced by its ``data:`` URI."""

    def inline(match: re.Match) -> str:
        data = base64.b64encode((STATIC / "fonts" / match.group(1)).read_bytes()).decode("ascii")
        return f'url("data:font/woff2;base64,{data}")'

    return _FONT_URL.sub(inline, css)


def _fonts() -> str:
    """The UI's Instrument Sans faces from ``app.css``, their files inlined as ``data:`` URIs."""
    faces = [f for f in _FONT_FACE.findall(_read("app.css")) if "Instrument Sans" in f]
    return "\n".join(_inline_fonts(face) for face in faces)


def _json(chart: dict) -> str:
    """The chart as JSON that cannot end its ``<script>`` element (``<``, ``>``, ``&`` escaped)."""
    text = json.dumps(chart, ensure_ascii=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def chart_page(chart: dict, *, title: str, subtitle: str, source: str) -> str:
    """The whole page for one chart; ``title``, ``subtitle`` and ``source`` are plain text."""
    esc = html.escape
    sub = f'<p class="sub">{esc(subtitle)}</p>' if subtitle else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<title>{esc(title)}</title>
<style>
{_fonts()}
{_read("charts.css")}
{PAGE_CSS}
</style>
</head>
<body>
<main>
<h1>{esc(title)}</h1>
{sub}
<div class="card">
<p class="hint">Move the pointer over the chart to read every value of a date.</p>
<div id="chart"></div>
<p class="source">{esc(source)}</p>
</div>
<footer>{esc(DISCLAIMER)}</footer>
</main>
<script type="application/json" id="chart-data">{_json(chart)}</script>
<script>
{_read("charts.js")}
</script>
<script>
{DRAW_JS}
</script>
</body>
</html>
"""


def write_page(chart: dict, path: Path, *, title: str, subtitle: str, source: str) -> Path:
    """Write ``chart_page`` to ``path`` (UTF-8) and return the path."""
    path.write_text(
        chart_page(chart, title=title, subtitle=subtitle, source=source), encoding="utf-8"
    )
    return path

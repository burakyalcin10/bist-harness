"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The answer page behind the terminal's "Open the full answer" link: one self-contained HTML file
per analysis (``runs/cli-pages/<analysis_id>.html``) that mirrors the web UI's result stage for
the same view (``ui.view.build_view``, kept on ``session.last_view``): the question and outcome,
the answer whose ``[E#]`` badges link to their evidence cards, the main chart, every evidence
card with its chart and sentences, the evidence that has no card, the steps and the notices.
Nothing is computed here; the view is shown as it was built, and its text is never rewritten.

The fragment problem (Windows may drop ``#card-…`` from a ``file://`` link): next to the page,
every card gets a tiny redirect file ``<analysis_id>.<card_id>.html`` whose only content is a
meta refresh to ``<analysis_id>.html#<card_id>``; terminal badges link to those files.

Like ``cli.page``: no server and no network. ``app.css`` (its fonts inlined as ``data:`` URIs),
``charts.css`` and ``charts.js`` from ``ui/static`` (only read) are inside the file, the view
is embedded as JSON that cannot end its ``<script>``, and the page script
(``assets/answer_page.js``) builds the DOM with ``createElement`` / ``textContent`` only, since
the answer and the evidence are model and data text.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import quote

from bist_harness.cli.page import CSP, DISCLAIMER, _inline_fonts, _json, _read

ASSETS = Path(__file__).resolve().parent / "assets"
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]")


def _render_js() -> str:
    """The page script, read when a page is built (a missing file fails inside ``write``)."""
    return (ASSETS / "answer_page.js").read_text(encoding="utf-8")


def _page_css() -> str:
    """The page's own rules on top of ``app.css``, read when a page is built."""
    return (ASSETS / "answer_page.css").read_text(encoding="utf-8")


def _safe(name: str, fallback: str) -> str:
    """A file-name part: ``[^A-Za-z0-9_-]`` → ``_`` (``commands._chart_path``'s rule)."""
    return _UNSAFE.sub("_", name) or fallback


def page_html(view: dict, series: dict | None, *, source: str, appendix: str = "") -> str:
    """The whole answer page for one view; ``series`` is the main price series or None,
    ``source`` the plain-text source line at the foot of the page. ``appendix`` is ready,
    escaped HTML placed below the answer (``/report`` puts the trace summary there)."""
    esc = html.escape
    question = str(view.get("question") or "")
    short = question[:80] + ("…" if len(question) > 80 else "")
    title = f"Answer · {short}" if short else "Answer · BIST Harness"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<title>{esc(title)}</title>
<style>
{_inline_fonts(_read("app.css"))}
{_read("charts.css")}
{_page_css()}
</style>
</head>
<body>
<div class="band">
<header><span class="brand">BIST Harness</span>
<span class="nav">Answer page · saved by bist, works offline</span></header>
</div>
<main id="app"></main>
{appendix}
<noscript><p class="foot">This page needs JavaScript to show the answer.</p></noscript>
<p class="foot"><span class="srcline">{esc(source)}</span>{esc(DISCLAIMER)}</p>
<script type="application/json" id="view-data">{_json(view)}</script>
<script type="application/json" id="series-data">{_json(series)}</script>
<script>
{_read("charts.js")}
</script>
<script id="render">
{_render_js()}
</script>
</body>
</html>
"""


def card_link(out_dir: Path, analysis_id: str, card_id: str) -> Path:
    """The redirect file of one card: ``<out_dir>/<analysis_id>.<card_id>.html`` (both names
    reduced to safe file-name characters, so it never lands outside ``out_dir``)."""
    return out_dir / f"{_safe(analysis_id, 'analysis')}.{_safe(card_id, 'card')}.html"


def _redirect_html(page_name: str, card_id: str) -> str:
    """A redirect to ``<page_name>#<card_id>``: charset, title, the disclaimer and the refresh."""
    target = html.escape(f"{page_name}#{quote(card_id, safe='-_.~')}")
    return f"""<!doctype html>
<!-- {DISCLAIMER} -->
<html lang="en">
<head>
<meta charset="utf-8">
<title>Evidence card {html.escape(card_id)}</title>
<meta http-equiv="refresh" content="0; url={target}">
</head>
</html>
"""


def _card_ids(view: dict) -> list[str]:
    ids: list[str] = []
    for card in view.get("cards") or []:
        card_id = card.get("card_id") if isinstance(card, dict) else None
        if isinstance(card_id, str) and card_id and card_id not in ids:
            ids.append(card_id)
    return ids


def write(view: dict, series: dict | None, out_dir: Path, *, source: str) -> Path | None:
    """Write the answer page and its card redirects under ``out_dir``; return the page's path,
    or None (nothing written) when the view has no analysis id. The analysis's old redirects go
    first; when anything fails, every file of this attempt is removed and the error re-raised
    (the caller prints its one muted line)."""
    analysis_id = view.get("analysis_id")
    if not isinstance(analysis_id, str) or not analysis_id:
        return None
    name = _safe(analysis_id, "analysis")
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob(f"{name}.*.html"):  # safe ids hold no dot: only this analysis's
        old.unlink(missing_ok=True)
    target = out_dir / f"{name}.html"
    written = [target]
    try:
        target.write_text(page_html(view, series, source=source), encoding="utf-8")
        for card_id in _card_ids(view):
            link = card_link(out_dir, analysis_id, card_id)
            written.append(link)
            link.write_text(_redirect_html(target.name, card_id), encoding="utf-8")
    except BaseException:
        for path in written:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return target

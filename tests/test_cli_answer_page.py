"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The answer page of ``bist`` (``cli.answer_page``): one self-contained HTML file per analysis that
mirrors the web UI's result stage (answer with clickable evidence badges, main chart, evidence
cards with their charts, evidence without a card, steps, notices), plus one tiny redirect file
per card so a terminal link can open the page at that card (the fragment problem on Windows).
The rendered DOM is checked by running the page's own script in Node against a stub DOM.
"""

from __future__ import annotations

import json
import re
import subprocess

import pytest

from bist_harness.cli import answer_page, page

from .test_ui_english import NODE as _NODE

NASTY = "</script><script>alert(1)</script> & <b>x</b>"
PRICE = {
    "kind": "price_series",
    "title": "Close with 20 and 50-day averages",
    "ticker": "THYAO",
    "caption": "28 November 2025 to 13 November 2026",
    "language": "en",
    "dates": ["2026-11-12", "2026-11-13"],
    "lines": [{"name": "Close", "role": "close", "values": [318.5, 320.25]}],
}
TILES = {"kind": "stat_tiles", "title": "Return and risk", "caption": "One year", "tiles": []}
VIEW = {
    "analysis_id": "an/1:x",
    "question": "THYAO last year? " + NASTY,
    "today": "2026-11-30",
    "model": "bist-local",
    "outcome": "ANSWERED",
    "outcome_tr": "Answered with evidence",
    "code_line": "Outcome label ANSWERED for THYAO.",
    "intent": {"language": "en"},
    "answer": [
        [
            {"t": "The stock rose 12.5% "},
            {"e": "E1", "committed": True, "card_id": "card-r1"},
            {"t": " while volume fell "},
            {"e": "E2", "committed": False, "card_id": "card-r2"},
            {"t": "."},
        ],
        [
            {"t": "Sector note " + NASTY + " "},
            {"e": "E3", "committed": True, "card_id": None},
            {"t": " and a stray "},
            {"e": "E9", "committed": None, "card_id": None},
        ],
    ],
    "answer_headings": [],
    "evidence": [
        {
            "label": "E1",
            "committed": True,
            "sentence": "Close rose 12.5%.",
            "tool": "get_stock_history",
            "result_id": "r1",
            "card_id": "card-r1",
        },
        {
            "label": "E2",
            "committed": False,
            "sentence": "Volume " + NASTY,
            "tool": "get_volume",
            "result_id": "r2",
            "card_id": "card-r2",
        },
        {
            "label": "E3",
            "committed": True,
            "sentence": "Sector peers were flat.",
            "tool": "get_sector",
            "result_id": "r3",
            "card_id": None,
        },
        {
            "label": "E4",
            "committed": True,
            "sentence": "The 50-day average rose.",
            "tool": "get_stock_history",
            "result_id": "r1",
            "card_id": "card-r1",
        },
    ],  # fmt: skip
    "cards": [
        {
            "card_id": "card-r2",
            "tool": "get_volume",
            "title": "Volume",
            "kind_tr": "Observed",
            "labels": ["E2"],
            "chart": TILES,
        },
        {
            "card_id": "card-r1",
            "tool": "get_stock_history",
            "title": "Price history",
            "kind_tr": "Committed",
            "labels": ["E1", "E4"],
            "chart": PRICE,
        },
    ],  # fmt: skip
    "main_chart": TILES,
    "steps": [
        {"n": 1, "name": "Intent", "status": "done", "detail": "Return, THYAO"},
        {"n": 2, "name": "Data", "status": "done", "detail": ""},
        {"n": 3, "name": "Quality gate", "status": "blocked", "detail": "Stopped"},
    ],
    "notices": [{"kind": "hard_block", "text": "Notice head\nNotice line " + NASTY}],
    "data_until": "2026-11-27",
    "gate": {"status": "PASS", "warnings": [], "blocks": []},
    "validator": {"eligible": ["E1"], "problems": [], "fallback": False},
}
SOURCE = "Display data · snapshot snap-1"


def _html(view=VIEW, series=PRICE) -> str:
    return answer_page.page_html(view, series, source=SOURCE)


def _script(html: str, script_id: str) -> str:
    match = re.search(rf'<script[^>]*\bid="{script_id}"[^>]*>(.*?)</script>', html, re.S)
    assert match is not None, script_id
    return match.group(1)


# ---- the HTML file ---------------------------------------------------------------------------


def test_page_embeds_the_view_and_series_as_json_that_cannot_close_its_script():
    html = _html()
    for script_id, value in (("view-data", VIEW), ("series-data", PRICE)):
        blob = _script(html, script_id)
        assert "</script" not in blob.lower() and "<script" not in blob.lower()
        assert "<" not in blob and ">" not in blob and "&" not in blob
        assert json.loads(blob) == value
    assert 'type="application/json" id="view-data"' in html
    # the untrusted text is never written into the markup itself
    assert "<b>x</b>" not in html and "alert(1)</script>" not in html


def test_page_without_series_embeds_null():
    assert json.loads(_script(_html(series=None), "series-data")) is None


def test_page_is_self_contained_with_the_spec_csp():
    html = _html()
    assert f'<meta http-equiv="Content-Security-Policy" content="{page.CSP}">' in html
    assert "connect-src 'none'" in page.CSP and "default-src 'none'" in page.CSP
    assert not re.search(r"""(?:src|href|action)\s*=\s*["']?(?:https?:)?//""", html)
    assert not re.search(r"https?://", html)
    assert "url(/static" not in html and 'url("/static' not in html
    assert "@import" not in html
    assert html.count("data:font/woff2;base64,") == 4  # Instrument Sans and Tektur, 2 each
    assert '<meta charset="utf-8">' in html and '<html lang="en">' in html


def test_page_carries_the_web_uis_chart_code_and_card_styles():
    html = _html()
    static = page.STATIC
    assert (static / "charts.js").read_text(encoding="utf-8") in html
    assert (static / "charts.css").read_text(encoding="utf-8") in html
    for rule in (".ref.obs", ".ref.none", ".fig.hl, .fig:focus", ".sents", ".ids"):
        assert rule in html, rule
    assert ".fig:target" in html  # a link that arrives with #card-… shows the card


def test_page_has_the_disclaimer_and_the_source_line_escaped():
    html = answer_page.page_html(VIEW, PRICE, source="Display <data> & more")
    assert page.DISCLAIMER in html
    assert "Display &lt;data&gt; &amp; more" in html


def test_render_script_builds_the_dom_with_text_only():
    js = answer_page._render_js()
    assert js in _html()
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                   "new Function", "setTimeout(\"", "srcdoc"):  # fmt: skip
        assert banned not in js, banned
    assert "textContent" in js and "createElement" in js
    assert "fetch(" not in js and "XMLHttpRequest" not in js
    assert "</script" not in js.lower() and "<!--" not in js  # cannot end its own element
    css = answer_page._page_css()
    assert css in _html() and "url(" not in css and "@import" not in css


@pytest.mark.parametrize("name", ["PCT", "ISO_DATE"])
def test_copied_regexes_match_the_web_uis_verbatim(name):
    # drift guard: the page formats numbers and dates exactly as app.js does
    pattern = re.compile(rf"^\s*const {name} = (/.*/[a-z]*);\s*$", re.M)
    ours = pattern.findall(answer_page._render_js())
    web = pattern.findall((page.STATIC / "app.js").read_text(encoding="utf-8"))
    assert len(ours) == 1 and len(web) == 1
    assert ours == web


def test_assets_are_read_when_the_page_is_built_not_at_import(tmp_path, monkeypatch):
    import importlib
    import pathlib

    real_read = pathlib.Path.read_text

    def no_assets(self, *args, **kwargs):
        if self.name.startswith("answer_page."):
            raise FileNotFoundError(self)
        return real_read(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(pathlib.Path, "read_text", no_assets)
        importlib.reload(answer_page)  # importing never touches the asset files …
    monkeypatch.setattr(answer_page, "ASSETS", tmp_path / "missing")
    out = tmp_path / "pages"
    with pytest.raises(OSError):  # … a missing one fails inside write(), which cleans up
        answer_page.write(VIEW, PRICE, out, source=SOURCE)
    assert list(out.iterdir()) == []


# ---- files and redirects ---------------------------------------------------------------------


def test_write_writes_the_page_and_one_redirect_per_card(tmp_path):
    out = tmp_path / "cli-pages"
    path = answer_page.write(VIEW, PRICE, out, source=SOURCE)
    assert path == out / "an_1_x.html"
    assert path.read_text(encoding="utf-8") == _html()
    names = sorted(p.name for p in out.iterdir())
    assert names == ["an_1_x.card-r1.html", "an_1_x.card-r2.html", "an_1_x.html"]
    for card in ("card-r1", "card-r2"):
        link = answer_page.card_link(out, "an/1:x", card)
        assert link == out / f"an_1_x.{card}.html"
        text = link.read_text(encoding="utf-8")
        refresh = re.findall(r'<meta http-equiv="refresh" content="0; url=([^"]*)">', text)
        assert refresh == [f"an_1_x.html#{card}"]
        assert "<script" not in text.lower() and not re.search(r"https?:|//", text)
        assert '<meta charset="utf-8">' in text and "<title>" in text
        assert "Educational use only. Not investment advice." in text
        # nothing but the head bits: no body content, no other link
        assert "<a " not in text and "<body" not in text.lower()


def test_card_link_sanitises_both_names(tmp_path):
    link = answer_page.card_link(tmp_path, "a b/../c", "card-x/y?z")
    assert link == tmp_path / "a_b____c.card-x_y_z.html"
    assert link.parent == tmp_path


def test_redirect_keeps_the_real_card_id_in_the_fragment(tmp_path):
    view = json.loads(json.dumps(VIEW))
    view["cards"] = [dict(view["cards"][0], card_id="card-r 2")]
    view["evidence"] = [dict(view["evidence"][1], card_id="card-r 2")]
    answer_page.write(view, None, tmp_path, source=SOURCE)
    text = (tmp_path / "an_1_x.card-r_2.html").read_text(encoding="utf-8")
    assert 'content="0; url=an_1_x.html#card-r%202"' in text


def test_rewrite_deletes_the_old_redirects_of_that_analysis_only(tmp_path):
    (tmp_path / "an_1_x.card-old.html").write_text("old", encoding="utf-8")
    (tmp_path / "an_1_x.html").write_text("old page", encoding="utf-8")
    (tmp_path / "other.card-r1.html").write_text("keep", encoding="utf-8")
    (tmp_path / "an_1_x2.card-r1.html").write_text("keep too", encoding="utf-8")
    answer_page.write(VIEW, PRICE, tmp_path, source=SOURCE)
    names = sorted(p.name for p in tmp_path.iterdir())
    assert "an_1_x.card-old.html" not in names
    assert "other.card-r1.html" in names and "an_1_x2.card-r1.html" in names
    assert (tmp_path / "an_1_x.html").read_text(encoding="utf-8") == _html()


@pytest.mark.parametrize("analysis_id", [None, ""])
def test_no_analysis_id_writes_nothing(tmp_path, analysis_id):
    out = tmp_path / "cli-pages"
    view = dict(VIEW, analysis_id=analysis_id)
    assert answer_page.write(view, PRICE, out, source=SOURCE) is None
    assert not out.exists()


def test_failure_removes_everything_written_in_that_attempt(tmp_path, monkeypatch):
    real = answer_page._redirect_html
    calls = []

    def flaky(*args, **kwargs):
        calls.append(args)
        if len(calls) == 2:
            raise OSError("disk full")
        return real(*args, **kwargs)

    monkeypatch.setattr(answer_page, "_redirect_html", flaky)
    (tmp_path / "other.html").write_text("keep", encoding="utf-8")
    with pytest.raises(OSError, match="disk full"):
        answer_page.write(VIEW, PRICE, tmp_path, source=SOURCE)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["other.html"]


# ---- the rendered page (Node, stub DOM) ------------------------------------------------------

_STUB = r"""
class TextNode {
  constructor(t) { this.nodeType = 3; this.data = String(t); this.parentNode = null; }
  get textContent() { return this.data; }
}
class Elem {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase(); this.nodeType = 1; this.childNodes = [];
    this.attrs = {}; this.className = ""; this.id = ""; this.listeners = {}; this.calls = [];
    this.hidden = false; this.parentNode = null; this.title = ""; this.tabIndex = 0;
    const props = {};
    this.style = { setProperty(k, v) { props[k] = v; }, props: props };
  }
  get classList() {
    const self = this;
    const list = () => self.className.split(/\s+/).filter(Boolean);
    const api = {
      add(...c) { const l = list(); c.forEach(x => { if (!l.includes(x)) l.push(x); }); self.className = l.join(" "); },
      remove(...c) { self.className = list().filter(x => !c.includes(x)).join(" "); },
      contains(c) { return list().includes(c); },
      toggle(c, on) { if (on === undefined) on = !list().includes(c); if (on) api.add(c); else api.remove(c); return on; },
    };
    return api;
  }
  append(...nodes) {
    nodes.forEach(n => {
      if (n === null || typeof n !== "object") n = new TextNode(n);
      n.parentNode = this; this.childNodes.push(n);
    });
  }
  appendChild(n) { this.append(n); return n; }
  insertBefore(n, ref) {
    const i = this.childNodes.indexOf(ref);
    n.parentNode = this;
    if (i < 0) this.childNodes.push(n); else this.childNodes.splice(i, 0, n);
    return n;
  }
  replaceChildren(...n) { this.childNodes = []; this.append(...n); }
  get children() { return this.childNodes.filter(n => n.nodeType === 1); }
  get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
  get firstChild() { return this.childNodes[0] || null; }
  set textContent(t) { this.childNodes = []; if (t !== "" && t !== null && t !== undefined) this.append(String(t)); }
  get textContent() { return this.childNodes.map(n => n.textContent).join(""); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "id") this.id = String(v); }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  fire(t) {
    const e = { type: t, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } };
    (this.listeners[t] || []).forEach(f => f(e));
    return e;
  }
  scrollIntoView(o) { this.calls.push(["scrollIntoView", o || null]); }
  focus(o) { this.calls.push(["focus", o || null]); }
}
function walk(n, f) { f(n); (n.childNodes || []).forEach(c => { if (c.nodeType === 1) walk(c, f); }); }
function findAll(root, f) { const out = []; walk(root, n => { if (f(n)) out.push(n); }); return out; }
const body = new Elem("body");
const app = new Elem("main"); app.id = "app"; body.append(app);
const preset = {};
function dataNode(id, text) { const n = new Elem("script"); n.id = id; n.textContent = text; preset[id] = n; }
const drawn = [];
globalThis.document = {
  body: body,
  createElement: t => new Elem(t),
  getElementById(id) {
    if (preset[id]) return preset[id];
    let hit = null;
    walk(body, n => { if (!hit && n.id === id) hit = n; });
    return hit;
  },
};
globalThis.window = {
  BistCharts: { draw(box, chart, opts) { drawn.push({ chart: chart, compact: !!(opts && opts.compact) }); box.setAttribute("data-drawn", String(drawn.length - 1)); } },
  matchMedia() { return { matches: false }; },
  location: { hash: HASH },
};
function dump(n) {
  if (n.nodeType === 3) return { text: n.data };
  return { tag: n.tagName.toLowerCase(), cls: n.className, id: n.id, attrs: n.attrs, title: n.title,
           tabIndex: n.tabIndex, hidden: n.hidden, calls: n.calls, kids: n.childNodes.map(dump) };
}
"""


def _render(tmp_path, html: str, *, hash_: str = "", actions: str = "") -> dict:
    """Run the page's render script on a stub DOM; returns the tree, charts drawn and a log."""
    script = tmp_path / "render.js"
    script.write_text(
        _STUB.replace("HASH", json.dumps(hash_))
        + f"\ndataNode('view-data', {json.dumps(_script(html, 'view-data'))});"
        + f"\ndataNode('series-data', {json.dumps(_script(html, 'series-data'))});"
        + "\nconst log = {};\n"
        + _script(html, "render")
        + "\n"
        + actions
        + "\nconsole.log(JSON.stringify({tree: dump(app), drawn: drawn, log: log}));\n",
        encoding="utf-8",
    )
    out = subprocess.run(
        [_NODE, str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    ).stdout
    return json.loads(out)


def _nodes(tree: dict):
    yield tree
    for kid in tree.get("kids", []):
        if "tag" in kid:
            yield from _nodes(kid)


def _text(node: dict) -> str:
    if "text" in node:
        return node["text"]
    return "".join(_text(k) for k in node.get("kids", []))


def _cls(node: dict) -> set[str]:
    return set((node.get("cls") or "").split())


def _section(tree: dict, cls: str) -> dict:
    hits = [n for n in _nodes(tree) if cls in _cls(n)]
    assert hits, cls
    return hits[0]


node_only = pytest.mark.skipif(_NODE is None, reason="node is not installed")


@node_only
def test_rendered_header_answer_steps_and_notices(tmp_path):
    out = _render(tmp_path, _html())
    tree = out["tree"]
    text = _text(tree)
    assert VIEW["question"] in text  # as text: the "</script>" never reaches the parser
    assert "Answered with evidence" in text
    for bit in ("bist-local", "30 November 2026", "27 November 2026", "an/1:x"):
        assert bit in text, bit
    answer = _section(tree, "answer")
    assert [n["tag"] for n in answer["kids"] if "tag" in n] == ["p", "p"]
    assert "rose 12.5%" in _text(answer)
    steps = _section(tree, "steps")
    assert [_text(n) for n in _nodes(steps) if "t" in _cls(n)] == ["Intent", "Data", "Quality gate"]
    assert "blocked" in _text(steps) and "Return, THYAO" in _text(steps)
    notices = _section(tree, "notices")
    assert "Notice head" in _text(notices) and "Notice line " + NASTY in _text(notices)
    assert "bad" in _cls([n for n in _nodes(notices) if "notice" in _cls(n)][0])


@node_only
def test_answer_badges_link_to_existing_cards_like_the_web_ui(tmp_path):
    tree = _render(tmp_path, _html())["tree"]
    card_ids = [n["id"] for n in _nodes(tree) if "fig" in _cls(n) and n["tag"] == "article"]
    answer = _section(tree, "answer")
    refs = [n for n in _nodes(answer) if "ref" in _cls(n)]
    assert [_text(n) for n in refs] == ["E1", "E2", "E3", "E9"]
    e1, e2, e3, e9 = refs
    for ref, card in ((e1, "card-r1"), (e2, "card-r2")):
        assert ref["tag"] == "a" and ref["attrs"]["href"] == "#" + card and card in card_ids
    assert "obs" not in _cls(e1) and "obs" in _cls(e2)
    assert "committed" in e1["attrs"]["aria-label"] and "observed" in e2["attrs"]["aria-label"]
    assert e3["tag"] == "span" and {"ref", "none"} <= _cls(e3)
    assert e3["title"] == "This evidence has no card"
    assert e9["tag"] == "span" and e9["title"] == "This label is not in the evidence list"
    # a badge never starts a line alone: it shares a no-wrap span with the word before it
    keeps = [n for n in _nodes(answer) if "keep" in _cls(n)]
    assert any(_text(k) == "12.5% E1" for k in keeps)


@node_only
def test_cards_follow_view_order_with_their_charts_and_sentences(tmp_path):
    out = _render(tmp_path, _html())
    tree = out["tree"]
    figs = [n for n in _nodes(tree) if n["tag"] == "article" and "fig" in _cls(n)]
    assert [f["id"] for f in figs] == ["card-r2", "card-r1"]
    assert all(f["tabIndex"] == -1 for f in figs)
    r2, r1 = figs
    assert "Return and risk" in _text(r2) and "Observed" in _text(r2) and "get_volume" in _text(r2)
    assert [_text(n) for n in _nodes(r1) if n["cls"] == "id" or n["cls"] == "id obs"] == [
        "E1",
        "E4",
    ]
    sentences = [n for n in _nodes(r1) if n["tag"] == "li"]
    assert [_text(s) for s in sentences] == ["Close rose 12.5%. E1", "The 50-day average rose. E4"]
    assert "Volume " + NASTY in _text(r2)
    # every card chart goes through charts.js, compact as on the web; the main chart first
    charts = {
        n["id"]: out["drawn"][int(c["attrs"]["data-drawn"])]
        for n in figs
        for c in _nodes(n)
        if "data-drawn" in c["attrs"]
    }
    assert charts == {"card-r2": {"chart": TILES, "compact": True},
                      "card-r1": {"chart": PRICE, "compact": True}}  # fmt: skip
    assert out["drawn"][0] == {"chart": PRICE, "compact": False}  # the series, above


@node_only
def test_every_evidence_label_appears_and_cardless_ones_are_listed(tmp_path):
    tree = _render(tmp_path, _html())["tree"]
    labels = [_text(n) for n in _nodes(tree) if {"ref"} <= _cls(n) or n["cls"] in ("id", "id obs")]
    for item in VIEW["evidence"]:
        assert item["label"] in labels, item["label"]
    loose = _section(tree, "loose")
    assert "Evidence without a card" in _text(loose)
    items = [n for n in _nodes(loose) if n["tag"] == "li"]
    assert len(items) == 1
    assert "Sector peers were flat." in _text(items[0]) and "E3" in _text(items[0])
    assert "get_sector" in _text(items[0])


@node_only
def test_no_cardless_section_when_every_label_has_a_card(tmp_path):
    view = json.loads(json.dumps(VIEW))
    view["evidence"] = [e for e in view["evidence"] if e["card_id"]]
    tree = _render(tmp_path, _html(view))["tree"]
    assert not [n for n in _nodes(tree) if "loose" in _cls(n)]


@node_only
def test_main_chart_falls_back_to_the_views_main_chart(tmp_path):
    out = _render(tmp_path, _html(series=None))
    assert out["drawn"][0] == {"chart": TILES, "compact": False}
    horizon = _section(out["tree"], "horizon")
    assert "Return and risk" in _text(horizon) and "E2" in _text(horizon)


@node_only
def test_no_chart_at_all_says_so(tmp_path):
    view = dict(VIEW, main_chart=None, cards=[])
    out = _render(tmp_path, _html(view, series=None))
    assert out["drawn"] == []
    assert "No chart for this question" in _text(out["tree"])


@node_only
def test_badge_hover_highlights_and_click_scrolls_and_focuses_its_card(tmp_path):
    actions = r"""
const a = findAll(app, n => n.tagName === "A" && n.classList.contains("ref"))[0];
const card = document.getElementById("card-r1");
a.fire("mouseenter"); log.hover = card.classList.contains("hl");
a.fire("mouseleave"); log.left = card.classList.contains("hl");
a.fire("focus"); log.focus = card.classList.contains("hl");
a.fire("blur"); log.blur = card.classList.contains("hl");
const e = a.fire("click");
log.prevented = e.defaultPrevented;
log.calls = card.calls;
"""
    log = _render(tmp_path, _html(), actions=actions)["log"]
    assert (log["hover"], log["left"], log["focus"], log["blur"]) == (True, False, True, False)
    assert log["prevented"] is True
    assert [c[0] for c in log["calls"]] == ["scrollIntoView", "focus"]
    # a card taller than the window must show its top (label row), not its middle
    assert log["calls"][0][1] == {"behavior": "smooth", "block": "start"}
    assert log["calls"][1][1] == {"preventScroll": True}


@node_only
def test_reduced_motion_scrolls_without_animation(tmp_path):
    actions = r"""
const a = findAll(app, n => n.tagName === "A" && n.classList.contains("ref"))[0];
a.fire("click");
log.calls = document.getElementById("card-r1").calls;
"""
    html = _html()
    script = _script(html, "render")
    reduced = html.replace(script, "window.matchMedia = () => ({ matches: true });\n" + script, 1)
    log = _render(tmp_path, reduced, actions=actions)["log"]
    assert log["calls"][0][1] == {"behavior": "auto", "block": "start"}


def test_cards_scroll_to_their_top_with_the_label_row_visible():
    css = answer_page._page_css()
    assert re.search(r"\.fig\s*\{[^}]*scroll-margin-top:\s*\d+px", css)
    assert '"center"' not in answer_page._render_js()


@node_only
def test_arriving_with_a_card_fragment_scrolls_to_that_card(tmp_path):
    tree = _render(tmp_path, _html(), hash_="#card-r2")["tree"]
    card = [n for n in _nodes(tree) if n["id"] == "card-r2"][0]
    assert [c[0] for c in card["calls"]] == ["scrollIntoView", "focus"]
    other = [n for n in _nodes(tree) if n["id"] == "card-r1"][0]
    assert other["calls"] == []
    # an unknown fragment is ignored
    tree = _render(tmp_path, _html(), hash_="#nope")["tree"]
    assert all(not n["calls"] for n in _nodes(tree))


@node_only
def test_research_answer_headings_are_headings(tmp_path):
    view = dict(VIEW, answer_headings=[0])
    answer = _section(_render(tmp_path, _html(view))["tree"], "answer")
    paragraphs = [n for n in answer["kids"] if "tag" in n]
    assert "heading" in _cls(paragraphs[0]) and "heading" not in _cls(paragraphs[1])


def test_in_print_the_main_chart_the_steps_and_each_card_stay_on_one_page():
    css = (answer_page.ASSETS / "answer_page.css").read_text(encoding="utf-8")
    assert "@media print" in css
    block = css.split("@media print", 1)[1]
    for selector in (".horizon", ".trace", ".fig"):
        assert selector in block
    assert "break-inside: avoid" in block


def test_an_appendix_goes_below_the_answer_and_above_the_foot():
    section = '<section id="x">T</section>'
    page_ = answer_page.page_html({"analysis_id": "AN-1"}, None, source="s", appendix=section)
    assert (
        page_.index('<main id="app"></main>')
        < page_.index(section)
        < page_.index('<p class="foot">')
    )

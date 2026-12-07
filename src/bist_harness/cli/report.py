"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The answer of one stored analysis as something to send: plain text to paste into a message and
a short print page (A4) that Edge or Chrome turns into a PDF. Both are built from the view of
the stored analysis (``ui.view.build_view``) and carry the answer's words unchanged; only the
terminal frame, the colours and the layout go. Badges next to each other read as one citation
(``[E5, E1]``), as the view already reads ``[E5][E1]``, ``[E5, E1]`` and ``(E5)`` as one group.
"""

from __future__ import annotations

import base64
import html
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

FONTS = Path(__file__).resolve().parent.parent / "ui" / "static" / "fonts"
PRINT_TIMEOUT_S = 90
_SUBQUESTION = re.compile(r"^(S\d+:)(.*)$", re.DOTALL)
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_-]")
_LABEL = re.compile(r"^E(\d+)$")

WORDS = {
    "tr": {
        "title": "Model cevabı",
        "question": "Soru",
        "outcome": "Sonuç",
        "gate": "Kapı",
        "model": "Model",
        "analysis": "Analiz",
        "today": "Referans tarihi",
        "data_until": "Veri sonu",
        "answer": "Modelin cevabı",
        "fallback": "Not: bu cevabı model değil harness yazdı (yalnız taahhüt edilmiş kanıt).",
        "warnings": "Kapı uyarıları",
        "blocks": "Kapı engelleri",
        "evidence": "Cevapta atıf yapılan kanıt (araca göre)",
        "labels": "Etiketler",
        "unquoted": "Cevapta aynen geçmeyen atıflı kanıt",
        "sentence": "Kanıt cümlesi",
        "tool": "Araç",
        "missing": "kanıt kaydında yok",
        "uncited": "{n} kanıt satırı daha kayıtta (cevapta atıf yok).",
        "verify": (
            "Cevap metni kayıtlı analizden değiştirilmeden alındı; araç çağrıları kayıttan "
            "yeniden koşulup karşılaştırılabilir (replay)."
        ),
        "disclaimer": "Eğitsel kullanım; yatırım tavsiyesi değildir.",
        "page": "Sayfa",
    },
    "en": {
        "title": "Model answer",
        "question": "Question",
        "outcome": "Outcome",
        "gate": "Gate",
        "model": "Model",
        "analysis": "Analysis",
        "today": "Reference date",
        "data_until": "Data until",
        "answer": "The model's answer",
        "fallback": (
            "Note: the harness, not the model, wrote this answer (committed evidence only)."
        ),
        "warnings": "Gate warnings",
        "blocks": "Gate blocks",
        "evidence": "Evidence cited in the answer (by tool)",
        "labels": "Labels",
        "unquoted": "Cited evidence the answer does not quote",
        "sentence": "Evidence sentence",
        "tool": "Tool",
        "missing": "not in the evidence record",
        "uncited": "{n} more evidence lines are in the record (not cited in the answer).",
        "verify": (
            "The answer text is taken unchanged from the stored analysis; its tool calls can be "
            "run again from the record and compared (replay)."
        ),
        "disclaimer": "Educational use; not investment advice.",
        "page": "Page",
    },
}


# --- reading the view ------------------------------------------------------------------------
def _dict(view: dict, key: str) -> dict:
    value = view.get(key)
    return value if isinstance(value, dict) else {}


def _words(view: dict) -> dict[str, str]:
    intent = _dict(view, "intent")
    return WORDS["en"] if intent.get("language") == "en" else WORDS["tr"]


def _pieces(segments: list) -> list[tuple[str, object]]:
    """``("t", text)`` and ``("e", [labels])`` in order; badges next to each other are one."""
    out: list[tuple[str, object]] = []
    for seg in segments or []:
        if not isinstance(seg, dict):
            continue
        if isinstance(seg.get("t"), str):
            out.append(("t", seg["t"]))
        elif seg.get("e"):
            if out and out[-1][0] == "e":
                out[-1][1].append(str(seg["e"]))  # type: ignore[union-attr]
            else:
                out.append(("e", [str(seg["e"])]))
    return out


def _cite(labels: list[str]) -> str:
    return "[" + ", ".join(labels) + "]"


def _paragraph_text(segments: list) -> str:
    return "".join(v if k == "t" else _cite(v) for k, v in _pieces(segments))  # type: ignore[arg-type]


def _cited_labels(view: dict) -> list[str]:
    seen: list[str] = []
    for paragraph in view.get("answer") or []:
        for kind, value in _pieces(paragraph):
            if kind == "e":
                seen += [label for label in value if label not in seen]  # type: ignore[union-attr]
    return seen


@dataclass(frozen=True)
class Cited:
    """What the answer cites: the labels each tool gave, the cited rows whose sentence the
    answer does not already quote (or that the record lacks), and how many rows are uncited."""

    by_tool: list[tuple[str, list[str]]]
    unquoted: list[tuple[str, dict | None]]
    uncited: int


def _flat(text: object) -> str:
    return " ".join(str(text).split())


def _number(label: str) -> int | None:
    found = _LABEL.match(label)
    return int(found.group(1)) if found else None


def _cited(view: dict) -> Cited:
    rows = {e.get("label"): e for e in view.get("evidence") or [] if isinstance(e, dict)}
    answer = _flat(" ".join(_paragraph_text(p) for p in view.get("answer") or []))
    by_tool: dict[str, list[str]] = {}
    unquoted: list[tuple[str, dict | None]] = []
    for label in _cited_labels(view):
        row = rows.get(label)
        if row is not None:
            by_tool.setdefault(str(row.get("tool") or "?"), []).append(label)
        sentence = _flat(row.get("sentence") or "") if row is not None else ""
        if row is None or not sentence or sentence not in answer:
            unquoted.append((label, row))
    found = sum(len(labels) for labels in by_tool.values())
    return Cited(list(by_tool.items()), unquoted, max(len(rows) - found, 0))


def _labels_text(labels: list[str]) -> str:
    """``E20–E22, E24``: labels in number order, three or more in a row as one range."""
    ordered = sorted(labels, key=lambda label: (_number(label) is None, _number(label) or 0))
    out, i = [], 0
    while i < len(ordered):
        j = i
        while (
            j + 1 < len(ordered)
            and (n := _number(ordered[j])) is not None
            and (_number(ordered[j + 1]) == n + 1)
        ):
            j += 1
        if j - i >= 2:
            out.append(f"{ordered[i]}–{ordered[j]}")
            i = j + 1
        else:
            out.append(ordered[i])
            i += 1
    return ", ".join(out)


def _gate(view: dict) -> tuple[str | None, list[str], list[str]]:
    gate = _dict(view, "gate")
    status = gate.get("status")
    if not isinstance(status, str) or not status or status.lower() == "not applicable":
        status = None
    warnings = [str(w) for w in gate.get("warnings") or [] if str(w).strip()]
    blocks = [str(b) for b in gate.get("blocks") or [] if str(b).strip()]
    return status, warnings, blocks


def _subject(view: dict) -> str | None:
    intent = _dict(view, "intent")
    ticker = intent.get("ticker") or intent.get("sector")
    return str(ticker) if ticker else None


def _fallback(view: dict) -> bool:
    validator = _dict(view, "validator")
    return bool(validator.get("fallback"))


def _starts_block(index: int, paragraph_text: str, headings: set[int]) -> bool:
    """A blank line before a sub-question (``S2: ...``) or a section heading of the answer."""
    return index > 0 and (index in headings or bool(_SUBQUESTION.match(paragraph_text)))


# --- plain text ------------------------------------------------------------------------------
def report_text(view: dict) -> str:
    """The answer and what it rests on, as plain lines to paste (no frame, no colour)."""
    w = _words(view)
    lines = [f"{w['question']}:", str(view.get("question") or ""), ""]
    status, warnings, blocks = _gate(view)
    head = []
    if view.get("outcome"):
        subject = _subject(view)
        head.append(f"{w['outcome']}: {view['outcome']}" + (f" ({subject})" if subject else ""))
    if status:
        head.append(f"{w['gate']}: {status}")
    if head:
        lines.append(" · ".join(head))
    lines.append(" · ".join(_ids(view, w)))
    lines += ["", f"{w['answer']}:"]
    if _fallback(view):
        lines.append(w["fallback"])
    headings = set(view.get("answer_headings") or [])
    for i, paragraph in enumerate(view.get("answer") or []):
        text = _paragraph_text(paragraph)
        if _starts_block(i, text, headings):
            lines.append("")
        lines.append(text)
    for title, items in ((w["warnings"], warnings), (w["blocks"], blocks)):
        if items:
            lines += ["", f"{title}:"] + [f"- {item}" for item in items]
    cited = _cited(view)
    if cited.by_tool or cited.unquoted:
        lines += ["", f"{w['evidence']}:"]
        lines += [f"- {tool}: {_labels_text(labels)}" for tool, labels in cited.by_tool]
    if cited.unquoted:
        lines += ["", f"{w['unquoted']}:"]
        for label, row in cited.unquoted:
            if row is None:
                lines.append(f"{label} · ({w['missing']})")
            else:
                lines.append(f"{label} · {row.get('sentence') or ''} · {row.get('tool') or ''}")
    if (cited.by_tool or cited.unquoted) and cited.uncited:
        lines.append(w["uncited"].format(n=cited.uncited))
    lines += ["", w["verify"], w["disclaimer"]]
    return "\n".join(lines) + "\n"


def _ids(view: dict, w: dict[str, str]) -> list[str]:
    parts = []
    for key in ("model", "analysis", "today", "data_until"):
        value = view.get("analysis_id" if key == "analysis" else key)
        if value:
            parts.append(f"{w[key]}: {value}")
    return parts


# --- the print page --------------------------------------------------------------------------
def _font_faces() -> str:
    """The bundled UI fonts as data URLs, so the page and its PDF need no other file."""
    faces = []
    for family, stem, weights in (
        ("Instrument Sans", "InstrumentSans", "400 700"),
        ("Tektur", "Tektur", "400 900"),
    ):
        for part in ("latin", "latin-ext"):
            path = FONTS / f"{stem}-{part}.woff2"
            try:
                data = base64.b64encode(path.read_bytes()).decode("ascii")
            except OSError:
                continue
            faces.append(
                f'@font-face{{font-family:"{family}";font-weight:{weights};'
                f'src:url(data:font/woff2;base64,{data}) format("woff2");}}'
            )
    return "\n".join(faces)


STYLE = """
@page { size: A4; margin: 16mm 15mm 18mm;
  @bottom-left { content: var(--foot); }
  @bottom-right { content: var(--page) " " counter(page) " / " counter(pages); }
}
@page { @bottom-left { font: 7.5pt "Instrument Sans", system-ui, sans-serif; color: #6C7A89; }
        @bottom-right { font: 7.5pt "Instrument Sans", system-ui, sans-serif; color: #6C7A89; } }
* { box-sizing: border-box; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { margin: 0; color: #14213D; background: #FFFFFF;
  font: 9.6pt/1.45 "Instrument Sans", system-ui, sans-serif; }
.top { display: flex; justify-content: space-between; align-items: baseline;
  border-bottom: 2.2pt solid #14213D; padding-bottom: 5pt; margin-bottom: 10pt; }
.brand { font: 600 8pt "Tektur", system-ui, sans-serif; letter-spacing: .14em;
  text-transform: uppercase; }
.brand b { color: #2B6F77; font-weight: 600; }
.id { font: 8pt "Tektur", system-ui, sans-serif; color: #56636F; }
.label { font: 600 7.4pt "Tektur", system-ui, sans-serif; letter-spacing: .12em;
  text-transform: uppercase; color: #2B6F77; margin: 0 0 3pt; }
.q { font-size: 12.4pt; line-height: 1.35; font-weight: 600; margin: 0 0 8pt; }
.chips { display: flex; flex-wrap: wrap; gap: 5pt; margin: 0 0 6pt; }
.chip { font: 600 8.4pt "Tektur", system-ui, sans-serif; padding: 2.5pt 7pt;
  border: .8pt solid #E3E0DA; background: #F7F5F2; }
.chip.ok { background: #E3F1E8; border-color: #2E8B57; color: #22704A; }
.chip.warn { background: #F4ECD9; border-color: #C89B3C; color: #7A5A17; }
.chip.stop { background: #F6E5E3; border-color: #C24E4E; color: #A63B3B; }
.meta { color: #56636F; font-size: 8.4pt; margin: 0 0 12pt; }
.meta span + span::before { content: " · "; color: #6C7A89; }
section { margin: 0 0 12pt; }
h2 { font: 600 7.4pt "Tektur", system-ui, sans-serif; letter-spacing: .12em;
  text-transform: uppercase; color: #2B6F77; border-top: .8pt solid #E3E0DA;
  padding-top: 6pt; margin: 0 0 6pt; break-after: avoid; }
.answer p { margin: 0 0 2.4pt; overflow-wrap: anywhere; }
.answer p.sq { margin-top: 8pt; }
.answer p.sq:first-child { margin-top: 0; }
.answer p.h { margin-top: 8pt; font-weight: 700; }
.answer p.note { color: #7A5A17; font-style: italic; }
.answer .s { font-weight: 700; color: #14213D; }
.e { color: #2B6F77; font-weight: 600; white-space: nowrap; }
.box { border-left: 2.4pt solid #C89B3C; background: #F4ECD9; padding: 5pt 8pt;
  break-inside: avoid; }
.box.stop { border-color: #C24E4E; background: #F6E5E3; }
.box ul { margin: 0; padding-left: 12pt; }
table { width: 100%; border-collapse: collapse; font-size: 8.3pt; line-height: 1.35; }
thead { display: table-header-group; }
th { text-align: left; font: 600 7pt "Tektur", system-ui, sans-serif; letter-spacing: .1em;
  text-transform: uppercase; color: #56636F; border-bottom: 1pt solid #14213D; padding: 3pt 5pt; }
td { vertical-align: top; border-bottom: .6pt solid #E3E0DA; padding: 3pt 5pt;
  overflow-wrap: anywhere; }
tr { break-inside: avoid; }
td.l { font-weight: 700; color: #2B6F77; white-space: nowrap; width: 1%; }
td.t { color: #56636F; white-space: nowrap; width: 1%; }
td.miss { color: #A63B3B; font-style: italic; }
.more { color: #56636F; font-size: 8pt; margin: 4pt 0 0; }
.sub { font: 600 7pt "Tektur", system-ui, sans-serif; letter-spacing: .1em;
  text-transform: uppercase; color: #56636F; margin: 9pt 0 3pt; break-after: avoid; }
table.src td.t { color: #14213D; font-weight: 600; }
.foot { margin-top: 14pt; border-top: 1.4pt solid #14213D; padding-top: 5pt;
  color: #56636F; font-size: 8pt; }
.foot b { color: #14213D; }
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _gate_class(status: str) -> str:
    if status == "PASS":
        return "ok"
    if status == "PASS_WITH_WARNINGS":
        return "warn"
    return "stop"


def _paragraph_html(segments: list, *, heading: bool) -> str:
    pieces = _pieces(segments)
    body = []
    for n, (kind, value) in enumerate(pieces):
        if kind == "e":
            body.append(f'<span class="e">{_esc(_cite(value))}</span>')  # type: ignore[arg-type]
            continue
        text = str(value)
        mark = _SUBQUESTION.match(text) if n == 0 else None
        if mark:
            body.append(f'<span class="s">{_esc(mark.group(1))}</span>{_esc(mark.group(2))}')
        else:
            body.append(_esc(text))
    first = pieces[0][1] if pieces and pieces[0][0] == "t" else ""
    css = "h" if heading else ("sq" if _SUBQUESTION.match(str(first)) else "")
    return f'<p class="{css}">' + "".join(body) + "</p>" if css else "<p>" + "".join(body) + "</p>"


def report_html(view: dict) -> str:
    """The same report as a print page: A4, no script, every model text escaped."""
    w = _words(view)
    lang = "en" if w is WORDS["en"] else "tr"
    status, warnings, blocks = _gate(view)
    analysis_id = str(view.get("analysis_id") or "")
    chips = []
    if view.get("outcome"):
        subject = _subject(view)
        chips.append(
            f'<span class="chip">{_esc(view["outcome"])}'
            + (f" · {_esc(subject)}" if subject else "")
            + "</span>"
        )
    if status:
        chips.append(
            f'<span class="chip {_gate_class(status)}">{_esc(w["gate"])}: {_esc(status)}</span>'
        )
    meta = "".join(
        f"<span>{_esc(part)}</span>" for part in _ids(view, w) if not part.startswith(w["analysis"])
    )
    headings = set(view.get("answer_headings") or [])
    answer = []
    if _fallback(view):
        answer.append(f'<p class="note">{_esc(w["fallback"])}</p>')
    for i, paragraph in enumerate(view.get("answer") or []):
        answer.append(_paragraph_html(paragraph, heading=i in headings))
    parts = [
        "<!DOCTYPE html>",
        f'<html lang="{lang}"><head><meta charset="utf-8">',
        f"<title>{_esc(w['title'])} · {_esc(analysis_id)}</title>",
        "<style>",
        _font_faces(),
        f':root {{ --foot: "{_css_string(analysis_id + " · " + w["disclaimer"])}"; '
        f'--page: "{_css_string(w["page"])}"; }}',
        STYLE,
        "</style></head><body>",
        '<div class="top"><span class="brand">BIST Harness <b>·</b> CSE-481</span>'
        f'<span class="id">{_esc(analysis_id)}</span></div>',
        f'<p class="label">{_esc(w["question"])}</p>',
        f'<p class="q">{_esc(view.get("question") or "")}</p>',
        f'<div class="chips">{"".join(chips)}</div>' if chips else "",
        f'<p class="meta">{meta}</p>' if meta else "",
        f'<section class="answer"><h2>{_esc(w["answer"])}</h2>{"".join(answer)}</section>',
    ]
    for title, items, css in ((w["warnings"], warnings, ""), (w["blocks"], blocks, " stop")):
        if items:
            listed = "".join(f"<li>{_esc(item)}</li>" for item in items)
            box = f'<div class="box{css}"><ul>{listed}</ul></div>'
            parts.append(f"<section><h2>{_esc(title)}</h2>{box}</section>")
    cited = _cited(view)
    if cited.by_tool or cited.unquoted:
        parts.append(_evidence_html(cited, w))
    parts.append(f'<div class="foot">{_esc(w["verify"])}<br><b>{_esc(w["disclaimer"])}</b></div>')
    parts.append("</body></html>")
    return "\n".join(p for p in parts if p) + "\n"


def _evidence_html(cited: Cited, w: dict[str, str]) -> str:
    out = [f"<section><h2>{_esc(w['evidence'])}</h2>"]
    if cited.by_tool:
        tools = "".join(
            f'<tr><td class="t">{_esc(tool)}</td><td>{_esc(_labels_text(labels))}</td></tr>'
            for tool, labels in cited.by_tool
        )
        out.append(
            f'<table class="src"><thead><tr><th>{_esc(w["tool"])}</th>'
            f"<th>{_esc(w['labels'])}</th></tr></thead><tbody>{tools}</tbody></table>"
        )
    if cited.unquoted:
        rows = "".join(_evidence_row(label, row, w) for label, row in cited.unquoted)
        out.append(
            f'<p class="sub">{_esc(w["unquoted"])}</p><table><thead><tr><th>E#</th>'
            f"<th>{_esc(w['sentence'])}</th><th>{_esc(w['tool'])}</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>"
        )
    if cited.uncited:
        out.append(f'<p class="more">{_esc(w["uncited"].format(n=cited.uncited))}</p>')
    out.append("</section>")
    return "".join(out)


def _evidence_row(label: str, row: dict | None, w: dict[str, str]) -> str:
    head = f'<td class="l">{_esc(label)}</td>'
    if row is None:
        return f'<tr>{head}<td class="miss" colspan="2">{_esc(w["missing"])}</td></tr>'
    sentence = _esc(row.get("sentence") or "")
    tool = _esc(row.get("tool") or "")
    return f'<tr>{head}<td>{sentence}</td><td class="t">{tool}</td></tr>'


def _css_string(text: str) -> str:
    """``text`` inside a CSS string: no quote, backslash or line break can end it early."""
    return re.sub(r'["\\\n\r]', " ", text)


# --- the PDF ---------------------------------------------------------------------------------
BROWSERS = (
    Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
    Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
    Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
)


def find_browser() -> Path | None:
    """Edge, else Chrome: a browser that prints a page to PDF without a window."""
    for path in BROWSERS:
        if path.is_file():
            return path
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def print_pdf(page: Path, pdf: Path, *, browser: Path, run: Callable = subprocess.run) -> bool:
    """Print ``page`` to ``pdf`` with a headless browser; True when the PDF was written.

    The browser gets a throwaway profile for this one print, so it never shares the user's
    profile with an Edge that is already open (or kept alive by startup boost). On 7 Dec the
    plain call also printed beside a background Edge; the own profile is insurance."""
    pdf.unlink(missing_ok=True)  # an old PDF must not pass for a new one
    profile = Path(tempfile.mkdtemp(prefix="bist-report-"))
    args = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        f"--user-data-dir={profile}",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf}",
        page.resolve().as_uri(),
    ]
    try:
        run(args, capture_output=True, timeout=PRINT_TIMEOUT_S, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return pdf.is_file() and pdf.stat().st_size > 0


@dataclass(frozen=True)
class ReportFiles:
    text: Path
    html: Path
    pdf: Path | None


_AUTO = object()


def write(
    view: dict,
    folder: Path,
    *,
    page_html: str | None = None,
    browser: object = _AUTO,
    run: Callable = subprocess.run,
) -> ReportFiles:
    """``<analysis_id>.txt``, ``.html`` and (when a browser prints it) ``.pdf`` in ``folder``.

    ``page_html`` is the page to keep and print (``/report`` gives the full answer page, so the
    HTML and the PDF are one document, charts included); without it, the short print page."""
    name = _SAFE_NAME.sub("_", str(view.get("analysis_id") or "")) or "report"
    folder.mkdir(parents=True, exist_ok=True)
    text = folder / f"{name}.txt"
    page = folder / f"{name}.html"
    text.write_text(report_text(view), encoding="utf-8")
    page.write_text(report_html(view) if page_html is None else page_html, encoding="utf-8")
    chosen = find_browser() if browser is _AUTO else browser
    pdf = folder / f"{name}.pdf"
    if isinstance(chosen, Path) and print_pdf(page, pdf, browser=chosen, run=run):
        return ReportFiles(text, page, pdf)
    return ReportFiles(text, page, None)

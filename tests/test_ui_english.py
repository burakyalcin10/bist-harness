"""The UI chrome is English (decision of 28 Nov 2026); content and numbers follow the question.

Scans the static files and the Python chrome tables for Turkish-specific letters. Exempt:
the answer text, the evidence sentences and the asked question (content that follows the
question's language, never part of these files), the Turkish number format (digits and
punctuation only, no letters) and ``scripts/ui_preview.py`` (its teacher questions).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from bist_harness.ui import charts, labels, view

UI = Path(labels.__file__).parent
STATIC = UI / "static"
TURKISH_LETTERS = re.compile("[çğıöşüÇĞİÖŞÜ]")
# common Turkish chrome words that carry no special letter
TURKISH_WORDS = re.compile(
    r"\b(Kaydet|Soru|Referans|Kanıt|Karar|Uyarı|Engel|veri yok|Tamam|Analiz|Adım)\b"
)


FOLD = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
# Turkish words (letters folded to ASCII); whole words, case-insensitive. "ile" and "ara"
# style words are real English-free Turkish; none is an English word.
TURKISH_FOLDED = (
    "bekleyen ortalama medyan ileri getiri tarih veri uyari kanit sektor strateji analiz soru "
    "bekleniyor yok ile arasi puan gun hafta kapanis fiyat donem sonuc karar degisti hazir "
    "ulasilamiyor kaydet referans engel tamam adim"
).split()
FOLDED_WORDS = re.compile(r"\b(" + "|".join(TURKISH_FOLDED) + r")\b", re.IGNORECASE)


def _chrome_sources() -> list[Path]:
    python = [p for p in UI.glob("*.py")]
    static = [p for p in STATIC.rglob("*") if p.suffix in {".html", ".css", ".js"}]
    return python + static


def test_no_turkish_letters_in_the_chrome_sources():
    sources = _chrome_sources()
    assert len(sources) >= 10
    for path in sources:
        text = path.read_text(encoding="utf-8")
        hits = [m.group(0) for m in TURKISH_LETTERS.finditer(text)]
        assert not hits, f"{path.name} still has Turkish letters: {sorted(set(hits))}"
        words = TURKISH_WORDS.findall(text)
        assert not words, f"{path.name} still has Turkish words: {sorted(set(words))}"


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def test_no_turkish_letters_in_the_chrome_tables():
    tables = [
        labels.OUTCOME_TR,
        labels.SCENARIO_TR,
        labels.STEPS,
        labels.TOOL_TR,
        labels.CHIPS,
        labels._MONTHS,
        labels.REASON_TR,
        labels.GATE_TR,
        labels.VERDICT_TR,
        labels.SAMPLE_WARNING_TR,
        labels.QUALITY_TR,
        labels.FLAG_TR,
        charts._WEEKDAY_TR,
        charts._RSI_STATE_TR,
        charts._MACD_STATE_TR,
        charts._SMA_STATE_TR,
        charts._TREND_TR,
        charts._STANCE_TR,
        charts._VERIFICATION_TR,
        charts._TOPIC_TR,
        charts._NEWS_TOPIC_TR,
        charts._EVENT_TYPE_TR,
        view.HARD_BLOCK_TEXT,
        view.FALLBACK_TEXT,
        view.VALIDATOR_ORIGINAL,
    ]
    for text in _strings(tables):
        assert not TURKISH_LETTERS.search(text), text


def test_html_language_is_english():
    assert '<html lang="en">' in (STATIC / "index.html").read_text(encoding="utf-8")


NODE = shutil.which("node") or next(
    (str(p) for p in (Path("C:/Program Files/nodejs/node.exe"),) if p.is_file()), None
)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_charts_js_formats_numbers_by_analysis_language(tmp_path):
    script = tmp_path / "check.js"
    script.write_text(
        """
const fs = require('fs');
function node() { return { children: [], classList: { add() {}, toggle() {} },
  appendChild(c) { this.children.push(c); return c }, setAttribute() {},
  set className(v) {}, set textContent(v) { this._t = v }, get textContent() { return this._t },
  get lastChild() { return this.children[this.children.length - 1] } }; }
global.document = { createElement: node, createElementNS: node };
global.window = {};
eval(fs.readFileSync(process.argv[2], 'utf8'));
function cells(t) { const out = []; (function w(n) { if (n._t !== undefined) out.push(n._t);
  (n.children || []).forEach(w) })(t); return out }
const chart = { kind: 'sector_bars', members: [{ ticker: 'A', return_pct: -12.06,
  lag_score_pct: 1234.5 }], median_pct: 0, benchmark_pct: null };
for (const language of ['en', 'tr']) {
  console.log(language + ': ' + cells(window.BistCharts.table({ ...chart, language })).join('|'));
}
""",
        encoding="utf-8",
    )
    out = subprocess.run(
        [NODE, str(script), str(STATIC / "charts.js")],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    ).stdout
    en, tr = out.strip().splitlines()
    assert "-12.06%" in en and "+1,234.50%" in en and "no data" in en
    assert "%-12,06" in tr and "%+1.234,50" in tr and "no data" in tr


def test_no_turkish_words_after_folding_letters():
    # Exemptions: none. (No regex in these files has to match Turkish answer text by word.)
    for path in _chrome_sources():
        text = path.read_text(encoding="utf-8").translate(FOLD)
        hits = sorted({m.group(0).lower() for m in FOLDED_WORDS.finditer(text)})
        assert not hits, f"{path.name} has Turkish words: {hits}"

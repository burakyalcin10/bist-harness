"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The pre-registered results route (Test 08 review, spec 2026-11-30 Part 1).

A question that names the pre-registered study (and that the advice/prediction keyword
guard does not flag) is routed to the committed study file whatever the model's intent turn
read it as (spec "Part 1 revision"): the harness reads ``get_preregistered_strategy_results``
once and writes the sections from that output's evidence items; the model's checked
explanation over exactly those items follows under the ``Interpretation`` heading (as in the
research route, ``research.shown_interpretation``). Nothing is re-run, optimised or computed.
A metric the file does not hold is written as "not recorded in the study file".
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from bist_harness.harness import research
from bist_harness.harness.evidence import DISCLAIMER, LANGUAGES, Evidence
from bist_harness.harness.intent import (
    _known_named,
    _written_codes,
    fold_text,
    keyword_guard,
)
from bist_harness.universe import is_in_universe

TOOL = "get_preregistered_strategy_results"

# English words that name the pre-registered study, compared on the folded question
# (``fold_text``: lower case, no Turkish diacritics, punctuation as spaces) from a word start.
PHRASES = (
    "pre-registered",
    "preregistered",
    "pre registered",
    "registered strategy",
    "registered experiment",
)
_FOLDED = tuple(dict.fromkeys(fold_text(p).strip() for p in PHRASES))
# The Turkish name, "ön kayıtlı" / "ön-kayıtlı" / "önkayıtlı", is matched on the lower-cased
# question WITH its "ö" (only "ı" is read as "i", so "ÖN KAYITLI" matches): folded, it would
# be "on kayitli", which is ordinary Turkish ("son on kayıtlı bildirim", "On kayıtlı işlem").
# From a word start, so a suffix ("ön kayıtlının") still matches.
_TURKISH_NAME = re.compile(r"(?<!\w)ön[\s-]?kayitli")

# A question about the study's future is a prediction, not a request for the recorded
# results: it never takes the route (the keyword guard or the model handles it).
_FUTURE_CUES = re.compile(
    r" (?:will|going to|next year|next month|forecast\w*|predict\w*|expected to"
    r"|gelecek yil\w*|gelecek ay\w*|olacak mi|olur mu|tahmin\w*|beklenir\w*) "
)


def _lowered(question: str) -> str:
    """Lower case with the "ö" kept; "ı" and "İ" read as "i"."""
    # "İ" is replaced before lower(), which would leave a combining dot after the "i"
    text = unicodedata.normalize("NFC", question).replace("İ", "i").replace("I", "i").lower()
    return text.replace("ı", "i")


def asks_future(question: str) -> bool:
    """The question asks about the future (will, next year, tahmin, olacak mı, ...)."""
    return bool(_FUTURE_CUES.search(fold_text(question)))


def asks_preregistered(question: str) -> bool:
    """The question names the pre-registered study and is not an advice or prediction
    question (a guarded question keeps the guarded route; a future cue falls through to the
    normal flow)."""
    folded = fold_text(question)
    named = any(f" {phrase}" in folded for phrase in _FOLDED) or bool(
        _TURKISH_NAME.search(_lowered(question))
    )
    if not named or asks_future(question):
        return False
    return keyword_guard(question) is None


def named_study_stocks(question: str) -> list[str]:
    """The study-universe stocks the question names, by code or company name."""
    named = _known_named(_written_codes(question), fold_text(question))
    return [ticker for ticker in named if is_in_universe(ticker)]


# --- answer texts ----------------------------------------------------------------------
OPENING = {
    "en": (
        "These are the pre-registered study results, read from the committed file "
        "{source_file} ({sha}); the test was not re-run or optimised."
    ),
    "tr": (
        "Bunlar ön kayıtlı çalışmanın sonuçlarıdır; kayıtlı {source_file} dosyasından okundu "
        "({sha}); test yeniden çalıştırılmadı ve optimize edilmedi."
    ),
}
SHA = {"en": "SHA-256 {sha256}", "tr": "SHA-256 {sha256}"}
NO_SHA = {"en": "no SHA-256 recorded", "tr": "SHA-256 kaydı yok"}
UNKNOWN_FILE = {"en": "(file name not recorded)", "tr": "(dosya adı kayıtlı değil)"}
SETUP = {"en": "Test setup", "tr": "Test düzeni"}
RESULTS = {"en": "Strategy results (universe-wide)", "tr": "Strateji sonuçları (evren geneli)"}
# The frame after the model's text (spec item 6 amended): the study items it did not cite,
# then the harness's notes on the file (benchmark, signals versus trades, what is not recorded)
NOT_COVERED = {"en": "Not covered by the model's text", "tr": "Modelin metninde yer almayanlar"}
NOTES = {"en": "Study file notes", "tr": "Çalışma dosyası notları"}
NOT_RECORDED = {"en": "not recorded in the study file", "tr": "çalışma dosyasında kayıtlı değil"}
SETUP_MISSING = {
    "en": "Test period, universe size, holding days and cost per side: not recorded in the "
    "study file.",
    "tr": "Test dönemi, evren büyüklüğü, elde tutma süresi ve işlem başına maliyet: çalışma "
    "dosyasında kayıtlı değil.",
}
STOCK_LIST = {"en": "Registered stock list: {stocks}.", "tr": "Kayıtlı hisse listesi: {stocks}."}
BENCHMARK = {"en": "Benchmark: XU100", "tr": "Karşılaştırma ölçütü: XU100"}
BUY_AND_HOLD = {
    "en": "; each strategy is also compared with equal-weight buy-and-hold of the universe",
    "tr": "; her strateji evrenin eşit ağırlıklı al-ve-tut getirisiyle de karşılaştırıldı",
}
# Signals are not trades (backtest/engine.py): a signal during an open trade, or without a
# full holding window, opens no trade, so the two counts differ. Said once, in the setup.
SIGNALS_NOT_TRADES = {
    "en": "Signals are not trades: a signal during an open trade, or without a full holding "
    "window, opens no trade, so a strategy's signal count can exceed its trade count.",
    "tr": "Sinyal ile işlem aynı şey değildir: açık bir işlem sırasında ya da tam bir elde "
    "tutma penceresi olmadan gelen sinyal işlem açmaz; bu yüzden sinyal sayısı işlem "
    "sayısından büyük olabilir.",
}
# The file holds no signal count at all: the same reason, with "not recorded".
SIGNALS = {
    "en": "Number of signals: not recorded in the study file; it records trades (a signal "
    "during an open trade, or without a full holding window, opens none).",
    "tr": "Sinyal sayısı: çalışma dosyasında kayıtlı değil; dosya işlemleri kaydeder (açık bir "
    "işlem sırasında ya da tam bir elde tutma penceresi olmadan gelen sinyal işlem açmaz).",
}
INCOMPLETE = {
    "en": "The study file's row for this strategy is incomplete, so its recorded values are "
    "not shown (no evidence item cites them).",
    "tr": "Bu stratejinin çalışma dosyasındaki satırı eksik; kayıtlı değerleri gösterilmiyor "
    "(onları gösteren bir kanıt öğesi yok).",
}
UNCITED = {
    "en": "{name}: recorded in the study file but not shown (no evidence item cites it).",
    "tr": "{name}: çalışma dosyasında var ama gösterilmiyor (onu gösteren bir kanıt öğesi yok).",
}
UNIVERSE_WIDE = {
    "en": "These are universe-wide results: each strategy was evaluated over the whole study "
    "universe, not over a single stock.",
    "tr": "Bunlar evren geneli sonuçlardır: her strateji tek bir hisse için değil, çalışma "
    "evreninin tamamı için değerlendirildi.",
}
STOCK_LINE = {
    "en": "{ticker}: the pre-registered study recorded no stock-specific result for {ticker}, "
    "so none is shown here; a {ticker}-specific look is a separate, descriptive question and "
    "is not run in this answer.",
    "tr": "{ticker}: ön kayıtlı çalışma {ticker} için hisseye özel bir sonuç kaydetmedi, bu "
    "yüzden burada gösterilmiyor; {ticker} için hisseye özel bir bakış ayrı, betimleyici bir "
    "sorudur ve bu cevapta çalıştırılmadı.",
}
UNREADABLE = {
    "en": "The pre-registered study results could not be read ({code}); nothing was computed "
    "in their place.",
    "tr": "Ön kayıtlı çalışma sonuçları okunamadı ({code}); yerine hiçbir şey hesaplanmadı.",
}

# The metrics the review asked for, in answer order: (field, names). ``sharpe`` stands for
# any key of the row that names a Sharpe ratio; only the file's own ``sharpe`` is cited.
SHARPE = "sharpe"
SIGNAL_COUNT = "signals"
# Fields with an evidence item of their own (evidence.SCENARIO_ONLY), in answer order around
# the trades sentence: the signals before it, the CAGR and the Sharpe ratio after it.
BEFORE_TRADES = (SIGNAL_COUNT,)
AFTER_TRADES = ("cagr_pct", SHARPE)
METRICS: tuple[tuple[str, dict[str, str]], ...] = (
    (SIGNAL_COUNT, {"en": "Number of signals", "tr": "Sinyal sayısı"}),
    ("trades", {"en": "Number of trades", "tr": "İşlem sayısı"}),
    ("win_rate_pct", {"en": "Win rate", "tr": "Kazanan oranı"}),
    (
        "average_trade_return_pct",
        {"en": "Average trade return", "tr": "İşlem başına ortalama getiri"},
    ),
    ("cumulative_return_pct", {"en": "Cumulative return", "tr": "Kümülatif getiri"}),
    ("cagr_pct", {"en": "CAGR", "tr": "Yıllık bileşik getiri (CAGR)"}),
    (SHARPE, {"en": "Sharpe ratio", "tr": "Sharpe oranı"}),
    ("max_drawdown_pct", {"en": "Maximum drawdown", "tr": "En büyük düşüş"}),
    ("excess_vs_xu100_pct", {"en": "Difference from XU100", "tr": "XU100'e göre fark"}),
    (
        "excess_vs_buy_and_hold_pct",
        {
            "en": "Difference from equal-weight buy-and-hold",
            "tr": "Eşit ağırlıklı al-ve-tut'a göre fark",
        },
    ),
)


def _language(language: str) -> str:
    return language if language in LANGUAGES else "en"


def _has(row: dict, field: str) -> bool:
    if field == SHARPE:
        return any(SHARPE in str(key).lower() and _value(row[key]) for key in row)
    return field in row and _value(row[field])


def _value(value: object) -> bool:
    return value is not None and not (isinstance(value, float) and value != value)


def _item(evidence: Sequence[Evidence], field: str) -> Evidence | None:
    return next((e for e in evidence if e.tool == TOOL and e.field == field), None)


def _cited(item: Evidence) -> str:
    return f"- {item.sentence} [{item.label}]"


def _rows(output: dict) -> list[dict]:
    return [r for r in output.get("strategies") or [] if isinstance(r, dict) and "strategy" in r]


def _names_benchmark(output: dict) -> bool:
    if str(output.get("benchmark") or "").upper() == "XU100":
        return True
    return any("xu100" in str(key).lower() for row in _rows(output) for key in row)


def unreadable(code: str, language: str) -> str:
    """The answer when the study file could not be read: nothing stands in for it."""
    language = _language(language)
    return f"{UNREADABLE[language].format(code=code)}\n{DISCLAIMER[language]}"


def _strategy_lines(
    row: dict, evidence: Sequence[Evidence], language: str, *, said_once: frozenset[str]
) -> tuple[list[str], list[str]]:
    """One strategy's ``(cited item lines, note lines)``; ``said_once`` are the fields no
    row holds, already written once in the setup notes."""
    code = str(row["strategy"])
    lines: list[str] = []
    metric_names = dict(METRICS)
    uncited: list[str] = []

    def own_item(field: str) -> None:
        """The field's own evidence item, cited; held without one: never shown bare."""
        found = _item(evidence, f"strategies[{code}].{field}")
        if found is not None:
            lines.append(_cited(found))
        elif _has(row, field):
            uncited.append(metric_names[field][language])

    for field in BEFORE_TRADES:
        own_item(field)
    item = _item(evidence, f"strategies[{code}].trades")
    if item is not None:
        lines.append(_cited(item))
    for field in AFTER_TRADES:
        own_item(field)
    missing = [names[language] for field, names in METRICS if not _has(row, field)]
    shown = [
        names[language]
        for field, names in METRICS
        if not _has(row, field) and field not in said_once
    ]
    notes = [f"{name}: {NOT_RECORDED[language]}." for name in shown]
    notes += [UNCITED[language].format(name=name) for name in uncited]
    if item is None and len(missing) < len(METRICS):
        notes.append(INCOMPLETE[language])
    return lines, notes


def _setup_notes(output: dict, language: str) -> tuple[list[str], frozenset[str]]:
    """The setup lines that cite no item (stock list, benchmark, signals versus trades, the
    metrics no row holds) and the fields said once there."""
    notes: list[str] = []
    stocks = output.get("universe")
    if isinstance(stocks, list) and stocks and all(isinstance(s, str) for s in stocks):
        notes.append(STOCK_LIST[language].format(stocks=", ".join(stocks)))
    rows = _rows(output)
    if _names_benchmark(output):
        both = any(_has(row, "excess_vs_buy_and_hold_pct") for row in rows)
        notes.append(f"{BENCHMARK[language]}{BUY_AND_HOLD[language] if both else ''}.")
    # signals are not trades: said once, with "not recorded" when no row holds a count
    held_signals = any(_has(row, SIGNAL_COUNT) for row in rows)
    notes.append((SIGNALS_NOT_TRADES if held_signals else SIGNALS)[language])
    # a signal count, CAGR or Sharpe ratio no row holds is said once here, not under every
    # strategy (the signal count by the line above)
    said_once = frozenset(
        field
        for field in (*BEFORE_TRADES, *AFTER_TRADES)
        if rows and not any(_has(row, field) for row in rows)
    )
    notes += [
        f"{names[language]}: {NOT_RECORDED[language]}."
        for field, names in METRICS
        if field in said_once and field != SIGNAL_COUNT
    ]
    return notes, said_once


_CITATION = re.compile(r"\[([^\[\]]*)\]")


def cited_labels(text: str) -> set[str]:
    """The evidence labels a text cites (``[E1]``, ``[E1, E2]``)."""
    return {label for group in _CITATION.findall(text) for label in re.findall(r"E\d+", group)}


def not_covered(text: str, evidence: Sequence[Evidence]) -> list[Evidence]:
    """The committed study items whose label ``text`` does not cite, in evidence order."""
    cited = cited_labels(text)
    return [
        e
        for e in evidence
        if e.tool == TOOL and getattr(e, "committed", False) and e.label not in cited
    ]


def is_opening(line: str, language: str) -> bool:
    """``line`` is the opening line of a pre-registered answer of ``language``."""
    prefix, _, rest = OPENING[_language(language)].partition("{source_file}")
    return line.startswith(prefix) and line.endswith(rest.rpartition("{sha}")[2])


def answer(
    output: dict,
    evidence: list,
    *,
    language: str,
    ticker: str | None,
    interpretation: str | None = None,
) -> str:
    """The shown answer (spec item 6 amended).

    With the model's validated ``interpretation``: the harness's opening line (file,
    SHA-256, not re-run or optimised); the model's text as the body, shown as written (its
    closing disclaimer moves to the end of the answer); then the frame: the committed study
    items it did not cite under "Not covered by the model's text" (each as ``- {sentence}
    [{label}]``, so every item appears once; no block when it cited them all), the study
    file notes (benchmark, signals versus trades, what the file does not record), the
    universe-wide line, the stock line and the disclaimer.

    Without one (the model failed or was rejected): the harness's sections, written from the
    study reader's ``output`` and its evidence items (every number comes from an evidence
    sentence and ends with its label), then the ``Interpretation`` heading and the
    no-interpretation line."""
    language = _language(language)
    sha256 = output.get("sha256")
    sha = SHA[language].format(sha256=sha256) if sha256 else NO_SHA[language]
    source_file = output.get("source_file") or UNKNOWN_FILE[language]
    opening = OPENING[language].format(source_file=source_file, sha=sha)
    rows = _rows(output)
    notes, said_once = _setup_notes(output, language)
    closing = [UNIVERSE_WIDE[language]]
    if ticker:
        closing.append(STOCK_LINE[language].format(ticker=ticker))
    if interpretation is not None:
        return _with_body(
            opening, interpretation, evidence, rows, notes, said_once, closing, language
        )
    lines = [opening, "", SETUP[language]]
    setup = _item(evidence, "universe_size")
    lines.append(_cited(setup) if setup is not None else f"- {SETUP_MISSING[language]}")
    lines += [f"- {note}" for note in notes]
    lines += ["", RESULTS[language]]
    for row in rows:
        cited, row_notes = _strategy_lines(row, evidence, language, said_once=said_once)
        lines += [str(row["strategy"]), *cited, *(f"- {note}" for note in row_notes)]
    lines += ["", *closing]
    # the no-interpretation line ends with the disclaimer
    lines += ["", research.INTERPRETATION[language], research.no_interpretation(language)]
    return "\n".join(lines)


def _with_body(
    opening: str,
    interpretation: str,
    evidence: Sequence[Evidence],
    rows: list[dict],
    notes: list[str],
    said_once: frozenset[str],
    closing: list[str],
    language: str,
) -> str:
    """The answer whose body is the model's validated text (``answer``)."""
    body = _body(interpretation, language)
    lines = [opening, "", body]
    uncovered = not_covered(interpretation, evidence)
    if uncovered:
        lines += ["", NOT_COVERED[language], *(_cited(e) for e in uncovered)]
    for row in rows:
        code = str(row["strategy"])
        row_notes = _strategy_lines(row, evidence, language, said_once=said_once)[1]
        notes = [*notes, *(f"{code}: {note}" for note in row_notes)]
    lines += ["", NOTES[language], *(f"- {note}" for note in notes)]
    lines += ["", *closing]
    if DISCLAIMER[language] not in body.split("\n"):  # never twice
        lines.append(DISCLAIMER[language])
    return "\n".join(lines)


def _body(interpretation: str, language: str) -> str:
    """The model's text without its closing disclaimer line (and trailing blank lines)."""
    lines = interpretation.rstrip().split("\n")
    if lines and lines[-1].strip() == DISCLAIMER[language]:
        lines = lines[:-1]
    return "\n".join(lines).rstrip()


def model_part(text: str, language: str) -> str:
    """The model-written part of a pre-registered answer: its body with the disclaimer it
    closed with ("" for the sections layout, where no model text is shown)."""
    language = _language(language)
    lines = text.split("\n")
    if research.INTERPRETATION[language] in lines:
        return ""
    frame = {NOT_COVERED[language], NOTES[language], UNIVERSE_WIDE[language]}
    end = next((i for i in range(2, len(lines)) if lines[i] in frame), len(lines))
    body = "\n".join(lines[2:end]).strip("\n")
    if DISCLAIMER[language] in body.split("\n"):
        return body
    return f"{body}\n{DISCLAIMER[language]}"

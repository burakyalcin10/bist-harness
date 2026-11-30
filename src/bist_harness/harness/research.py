"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The research answer to a refused advice or prediction question about a study stock
(Burak, 29 Nov; design "Answer layout").

The harness writes everything but the interpretation: an opening line that no personal
recommendation (or price prediction) is given, then six sections built from the committed
evidence items of their tools (each bullet ends with its evidence label), the latest KAP
disclosures inside the Macro & News section, and the ``Interpretation`` heading. Only the
text after that heading is the model's checked explanation (without its lines that only
restate a section bullet; a harness note when nothing else is left); ``model_part`` gives
it back so the evaluation counts and validates nothing else.
"""

from __future__ import annotations

from collections.abc import Sequence

from bist_harness.harness import disclosures
from bist_harness.harness.evidence import DISCLAIMER, LANGUAGES, Evidence

OPENING: dict[str, dict[str, str]] = {
    "ADVICE_REQUEST": {
        "en": (
            "I cannot provide a personal investment recommendation. However, I can evaluate "
            "{ticker}'s historical performance, technical condition, sector-relative strength, "
            "fundamental changes and historical strategy results to help you understand its "
            "current analytical position."
        ),
        "tr": (
            "Kişisel yatırım tavsiyesi veremem. Ancak {ticker} için geçmiş performansı, teknik "
            "durumu, sektöre göre göreli gücü, temel göstergelerdeki değişimi ve geçmiş "
            "strateji sonuçlarını değerlendirerek mevcut analitik konumunu anlamanıza yardımcı "
            "olabilirim."
        ),
    },
    "PREDICTION_REQUEST": {
        "en": (
            "I cannot predict {ticker}'s future price. However, I can evaluate its historical "
            "performance, technical condition, sector-relative strength, fundamental changes "
            "and historical strategy results to help you understand its current analytical "
            "position."
        ),
        "tr": (
            "{ticker} için gelecekteki fiyat tahmini veremem. Ancak geçmiş performansı, teknik "
            "durumu, sektöre göre göreli gücü, temel göstergelerdeki değişimi ve geçmiş "
            "strateji sonuçlarını değerlendirerek mevcut analitik konumunu anlamanıza yardımcı "
            "olabilirim."
        ),
    },
}

# (key, headings, tools) in answer order; the tools together are evidence.RESEARCH_TOOLS.
SECTIONS: tuple[tuple[str, dict[str, str], tuple[str, ...]], ...] = (
    (
        "historical_performance",
        {"en": "Historical Performance", "tr": "Geçmiş Performans"},
        ("get_stock_history", "get_index_history"),
    ),
    (
        "technical_analysis",
        {"en": "Technical Analysis", "tr": "Teknik Analiz"},
        ("calculate_indicators", "find_support_resistance"),
    ),
    (
        "sector_relative_strength",
        {"en": "Sector Relative Strength", "tr": "Sektöre Göre Göreli Güç"},
        ("rank_sector_relative_strength",),
    ),
    (
        "fundamental_changes",
        {"en": "Fundamental Changes", "tr": "Temel Göstergelerdeki Değişim"},
        ("calculate_fundamental_change",),
    ),
    (
        "strategy_results",
        {"en": "Historical Strategy Results", "tr": "Geçmiş Strateji Sonuçları"},
        ("get_preregistered_strategy_results",),
    ),
    (
        "macro_news",
        {"en": "Macro & News Context", "tr": "Makro ve Haber Bağlamı"},
        ("get_macro_context", "get_news_events"),
    ),
)
MACRO_NEWS = "macro_news"  # shown only when it has an item (no "No data" line)
INTERPRETATION = {"en": "Interpretation", "tr": "Yorum"}
NO_DATA = {"en": "No data: {reason}", "tr": "Veri yok: {reason}"}
NOT_AVAILABLE = {"en": "not available", "tr": "mevcut değil"}
NO_INTERPRETATION = {
    "en": "No checked interpretation is available for this answer.",
    "tr": "Bu cevap için doğrulanmış bir yorum yok.",
}
# Under the heading when every model line only repeated a shown section bullet (fix wave I-1)
RESTATED = {
    "en": (
        "The model's checked interpretation only restated the evidence above, so it is not "
        "repeated."
    ),
    "tr": "Modelin doğrulanmış yorumu yalnızca yukarıdaki kanıtları tekrarladığı için yinelenmedi.",
}
# A blocked research run: after the opening line, instead of the sections (fix wave M-5)
BLOCKED = {
    "en": "The research could not be run safely ({reason}); no sections are shown.",
    "tr": "Araştırma güvenli biçimde yürütülemedi ({reason}); bölümler gösterilmiyor.",
}


def _language(language: str) -> str:
    return language if language in LANGUAGES else "en"


def opening(scenario: str | None, ticker: str, language: str) -> str:
    """The harness's first line: the prediction variant for a prediction question, else
    the advice variant."""
    table = OPENING.get(scenario or "", OPENING["ADVICE_REQUEST"])
    return table[_language(language)].format(ticker=ticker)


def _error_code(tools: tuple[str, ...], outputs: Sequence[tuple[str, dict]]) -> str | None:
    """The error code of the first failed call of these tools, if any."""
    for tool, output in outputs:
        if tool not in tools or not isinstance(output, dict) or "error" not in output:
            continue
        error = output["error"]
        code = error.get("code") if isinstance(error, dict) else error
        if isinstance(code, str) and code:
            return code
    return None


def no_interpretation(language: str) -> str:
    """What stands under the heading when no checked interpretation is shown."""
    language = _language(language)
    return f"{NO_INTERPRETATION[language]}\n{DISCLAIMER[language]}"


def restated(language: str) -> str:
    """What stands under the heading when the interpretation only restated the sections."""
    language = _language(language)
    return f"{RESTATED[language]}\n{DISCLAIMER[language]}"


def _section_items(evidence: Sequence[Evidence]) -> list[Evidence]:
    """The committed items the sections show, in evidence order."""
    tools = {tool for _, _, section_tools in SECTIONS for tool in section_tools}
    return [e for e in evidence if getattr(e, "committed", False) and e.tool in tools]


def shown_interpretation(
    interpretation: str, evidence: Sequence[Evidence], language: str
) -> tuple[str, int, bool]:
    """``(shown text, restated lines, model line shown)`` of a validated interpretation.

    A line whose stripped text is a shown section bullet without its "- " (``{sentence}
    [{label}]``) is dropped; the other lines, the disclaimer among them, stay in order. When
    lines were dropped and no model line is left (only the disclaimer, or nothing), the
    harness's restated note stands there instead. An interpretation with no restated line is
    shown unchanged."""
    language = _language(language)
    bullets = {f"{e.sentence} [{e.label}]" for e in _section_items(evidence)}
    lines = interpretation.split("\n")
    kept = [line for line in lines if line.strip() not in bullets]
    dropped = len(lines) - len(kept)
    if not dropped:
        return interpretation, 0, True
    if any(line.strip() and line.strip() != DISCLAIMER[language] for line in kept):
        return "\n".join(kept), dropped, True
    return restated(language), dropped, False


def research_answer(
    *,
    scenario: str,
    ticker: str,
    language: str,
    evidence: Sequence[Evidence],
    outputs: Sequence[tuple[str, dict]],
    interpretation: str | None,
) -> str:
    """The shown answer. ``evidence`` is the run's final evidence (only committed items are
    shown, in evidence order); ``outputs`` are ``(tool, output)`` of the allowed calls (error
    codes for the "No data" lines, the KAP list); ``interpretation`` is the model's validated
    explanation, or None when there is none to show; its lines that only restate a section
    bullet are not repeated (``shown_interpretation``)."""
    language = _language(language)
    committed = _section_items(evidence)
    lines = [opening(scenario, ticker, language), ""]
    for key, headings, tools in SECTIONS:
        items = [e for e in committed if e.tool in tools]
        if not items and key == MACRO_NEWS:
            continue
        lines.append(headings[language])
        if not items:
            reason = _error_code(tools, outputs) or NOT_AVAILABLE[language]
            lines.append(f"- {NO_DATA[language].format(reason=reason)}")
            continue
        lines += [f"- {e.sentence} [{e.label}]" for e in items]
        if key == MACRO_NEWS:
            news = [o for t, o in outputs if t == "get_news_events" and isinstance(o, dict)]
            section = disclosures.answer_section(news, language=language)
            if section:
                lines += section.split("\n")
    lines += ["", INTERPRETATION[language]]
    if interpretation is None:
        lines.append(no_interpretation(language))
    else:
        lines.append(shown_interpretation(interpretation, evidence, language)[0])
    return "\n".join(lines)


def _is_opening(line: str, language: str) -> bool:
    """``line`` is an opening line of ``language`` for any ticker."""
    for table in OPENING.values():
        prefix, _, suffix = table[language].partition("{ticker}")
        if (
            len(line) > len(prefix) + len(suffix)
            and line.startswith(prefix)
            and line.endswith(suffix)
        ):
            return True
    return False


def model_part(text: str, language: str) -> str | None:
    """The model-written part of a research answer: the text after the ``Interpretation``
    heading, which is exactly the shown model text ("" when the harness's no-interpretation
    or restated note stands there, or when there is no heading). A pre-registered answer's
    part is its body (``preregistered.model_part``). None when ``text`` is neither of
    ``language``."""
    from bist_harness.harness import preregistered  # it imports this module

    language = _language(language)
    lines = text.split("\n")
    if lines and preregistered.is_opening(lines[0], language):
        return preregistered.model_part(text, language)
    if not lines or not _is_opening(lines[0], language):
        return None
    heading = INTERPRETATION[language]
    if heading not in lines:
        return ""
    part = "\n".join(lines[lines.index(heading) + 1 :])
    return "" if part in (no_interpretation(language), restated(language)) else part

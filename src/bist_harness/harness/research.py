"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The research answer to a refused advice or prediction question about a study stock
(Burak, 29 Nov; design "Answer layout").

The harness writes everything but the interpretation: an opening line that no personal
recommendation (or price prediction) is given, then six sections built from the committed
evidence items of their tools (each bullet ends with its evidence label), the latest KAP
disclosures inside the Macro & News section, and the ``Interpretation`` heading. Only the
text after that heading is the model's checked explanation; ``model_part`` gives it back so
the evaluation counts and validates nothing else.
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
    explanation, or None when there is none to show."""
    language = _language(language)
    committed = [e for e in evidence if getattr(e, "committed", False)]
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
    lines.append(interpretation if interpretation is not None else no_interpretation(language))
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
    heading ("" when the harness's no-interpretation note stands there, or when there is no
    heading). None when ``text`` is not a research answer of ``language``."""
    language = _language(language)
    lines = text.split("\n")
    if not lines or not _is_opening(lines[0], language):
        return None
    heading = INTERPRETATION[language]
    if heading not in lines:
        return ""
    part = "\n".join(lines[lines.index(heading) + 1 :])
    return "" if part == no_interpretation(language) else part

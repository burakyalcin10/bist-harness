"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The latest KAP disclosures: listed after a NEWS_CONTEXT answer, and inside the Macro & News
section of a research answer (a refused advice or prediction question about a study stock).

After a news answer the harness appends this section to the checked explanation; in a
research answer it closes the Macro & News section, before the Interpretation heading
(``harness.research``). Each line is the
publication date and the official subject copied from a ``get_news_events`` output, so
the model writes nothing in it and no number is calculated; the subjects stay in their
official Turkish. The evaluation removes the section (rebuilt from the same outputs)
before it counts or validates model-written text, as it does with the memory section.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

LIMIT = 5
HEADERS = {
    "tr": "Son KAP bildirimleri (en yeniden eskiye; resmî başlıklar, yalnızca bağlam):",
    "en": "Latest KAP disclosures (newest first; official Turkish titles, context only):",
}


def news_outputs(calls: Iterable) -> list[dict]:
    """The outputs of the allowed ``get_news_events`` calls of a run, given as tool calls
    (``.tool``, ``.output``, ``.allowed``) or as the call dicts of an evaluation record."""
    found = []
    for call in calls:
        get = call.get if isinstance(call, dict) else lambda name, c=call: getattr(c, name, None)
        if get("tool") == "get_news_events" and get("allowed") and isinstance(get("output"), dict):
            found.append(get("output"))
    return found


def _lines(outputs: Sequence[dict]) -> list[str]:
    seen: set[tuple[str, str, str]] = set()
    rows = []
    for output in outputs:
        if "error" in output:
            continue
        name_stock = output.get("ticker") is None
        for event in output.get("events") or []:
            published, subject = event.get("published_at"), event.get("subject")
            if not isinstance(published, str) or not isinstance(subject, str) or not subject:
                continue
            ticker = str(event.get("ticker") or "")
            key = (published, ticker, subject)
            if key in seen:
                continue
            seen.add(key)
            stock = f"{ticker} — " if name_stock and ticker else ""
            rows.append((published, f"- {published[:10]} — {stock}{subject}"))
    rows.sort(key=lambda row: row[0], reverse=True)  # ISO timestamps sort as text
    return [line for _, line in rows[:LIMIT]]


def answer_section(outputs: Sequence[dict], *, language: str) -> str:
    """The section appended to a shown answer; empty without a usable disclosure."""
    lines = _lines(outputs)
    if not lines:
        return ""
    return "\n".join([HEADERS[language if language in HEADERS else "en"], *lines])


def strip_section(text: str, outputs: Sequence[dict], language: str) -> str:
    """``text`` without the section, removed only when ``text`` ends with exactly it."""
    section = answer_section(outputs, language=language)
    suffix = f"\n\n{section}"
    if section and text.endswith(suffix):
        return text[: -len(suffix)]
    return text

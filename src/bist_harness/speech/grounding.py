"""Harness speech grounding (EC-017, K-109).

The delivered model files a speech question under MACRO_CONTEXT and never calls
``get_speech_features``. Deterministic code therefore reads the question itself: a question
that names an approved source is routed to the speech tool, and a speech question that names
no approved source and no stock or sector is answered with the approved list instead of an
unrelated macro summary. Prompts, training data and tool schemas are not involved.
"""

from __future__ import annotations

import re

from bist_harness.harness.intent import fold_text, named_dates_in_order
from bist_harness.speech import sources

APPROVED_PATH = sources.APPROVED_PATH  # patched in tests

# Folded (``fold_text``) marker nouns; a noun matches at the start of a word, so the
# Turkish suffixes ("konusmasinda", "podcast'te") and the English plural still count.
SPEECH_NOUNS = (
    "podcast",
    "speech",
    "press conference",
    "interview",
    "episode",
    "konusma",
    "basin toplantisi",
    "roportaj",
    "soylesi",
)
# Only nouns count: "said"/"dedi" alone are everyday words in macro questions, and "bolum"
# ("section", "part") is too generic. A speaker's name already routes by itself.
SPEECH_MARKERS = SPEECH_NOUNS

UNKNOWN_SPEECH_SOURCE = "UNKNOWN_SPEECH_SOURCE"
_INTRO = {
    "tr": "Bu konuşma onaylı listede yok; yalnız onaylı kaynaklar hakkında yanıt verebilirim. "
    "Onaylı kaynaklar:",
    "en": "This speech is not in the approved list; I can only answer about approved sources. "
    "Approved sources:",
}


def _approved() -> dict[str, sources.Source]:
    try:
        return sources.load_sources(APPROVED_PATH)
    except (OSError, ValueError):
        return {}  # no readable list: nothing is grounded and the harness behaves as before


def _whole(folded: str, phrase: str) -> bool:
    return f" {phrase} " in folded


def speech_sources_named(
    question: str, approved: dict[str, sources.Source] | None = None
) -> list[str]:
    """The approved ``source_id`` the question names, in list order.

    A source is named by its speaker's surname (whole word), or by its whole title. When
    a date the question names (month-year counts by its month) must fit the month a source
    was published, else the speaker names none; with no date, all of the speaker's sources
    are returned. A whole title skips the date check.
    """
    folded = fold_text(question)
    approved = _approved() if approved is None else approved
    by_surname: dict[str, list[sources.Source]] = {}
    for source in approved.values():
        parts = fold_text(source.speaker).split()
        if parts:
            by_surname.setdefault(parts[-1], []).append(source)
    months = {date[:7] for date in named_dates_in_order(question)}
    chosen: set[str] = set()
    for surname, group in by_surname.items():
        if not _whole(folded, surname):
            continue
        for source in group:
            if not months or source.published_at[:7] in months:  # a named date must fit
                chosen.add(source.source_id)
    for source in approved.values():
        title = fold_text(source.title).strip()
        if title and _whole(folded, title):
            chosen.add(source.source_id)
    return [source_id for source_id in approved if source_id in chosen]


def is_speech_question(question: str) -> bool:
    """Does the question talk about a speech, podcast, press conference or interview?"""
    folded = fold_text(question)
    return any(f" {noun}" in folded for noun in SPEECH_NOUNS)


def unknown_source_answer(language: str, approved: dict[str, sources.Source] | None = None) -> str:
    """The fixed answer for a speech question that names no approved source."""
    approved = _approved() if approved is None else approved
    lines = [
        f'- {s.speaker}, "{s.title}" ({re.sub(r"T.*", "", s.published_at)})'
        for s in approved.values()
    ]
    return "\n".join([_INTRO.get(language, _INTRO["en"]), *lines])

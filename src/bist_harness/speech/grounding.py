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

# An exact title routes a question only together with one of these nouns ("bolum" counts
# here though it is too generic for ``is_speech_question``) or inside quotation marks, so
# "What is the Fed's inflation target?" stays an ordinary macro question.
TITLE_NOUNS = (*SPEECH_NOUNS, "bolum")
# "konusmak" is the verb (to talk), not the noun "konusma"; its inflections never count.
# Besides the infinitive, the negative and some moods also start with "konusma":
# konusmadi/konusmadik (did not), konusmay- (konusmayacak, konusmayin), konusmamis,
# konusmali (should), konusmaz. The bare dative "konusmaya" is dropped with them (it is
# also "to talking"). The noun keeps its other case and possessive suffixes
# (konusmasi, konusmada, konusmadan, konusmalari). Re-review N2.
_VERB_KONUSMAK = re.compile(r" konusma(?:k|di|y|mis|li|z)\w*")


def _without_verb(question: str) -> str:
    """The folded question with every form of the verb "konusmak" blanked out."""
    return _VERB_KONUSMAK.sub(" ", fold_text(question))


_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})

UNKNOWN_SPEECH_SOURCE = "UNKNOWN_SPEECH_SOURCE"
_INTRO = {
    "tr": "Bu konuşma onaylı listede yok; yalnız onaylı kaynaklar hakkında yanıt verebilirim. "
    "Onaylı kaynaklar:",
    "en": "This speech is not in the approved list; I can only answer about approved sources. "
    "Approved sources:",
}
# A listed speaker whose episodes do not match the date the question names.
_DATE_INTRO = {
    "tr": "{speaker} onaylı listede, ancak sorduğunuz tarihte bir bölümü yok. Onaylı bölümleri: "
    "{dates}. Lütfen bu tarihlerden birini yazın.",
    "en": "{speaker} is on the approved list, but not for the date you named. Approved "
    "episodes: {dates}. Please ask about one of these dates.",
}


def _approved() -> dict[str, sources.Source]:
    try:
        return sources.load_sources(APPROVED_PATH)
    except (OSError, ValueError):  # load_sources raises ValueError for a malformed row too
        return {}  # no readable list: nothing is grounded and the harness behaves as before


def _whole(folded: str, phrase: str) -> bool:
    return f" {phrase} " in folded


def _quoted(question: str, title: str) -> bool:
    """Is the exact title written inside quotation marks (straight or curly)?"""
    text = question.translate(_QUOTES).casefold()
    wanted = re.escape(title.translate(_QUOTES).casefold())
    return re.search(rf"[\"'«]\s*{wanted}\s*[\"'»]", text) is not None


def speech_sources_named(
    question: str, approved: dict[str, sources.Source] | None = None
) -> list[str]:
    """The approved ``source_id`` the question names, in list order.

    A source is named by its speaker's surname (whole word), or by its whole title. When
    a date the question names (month-year counts by its month) must fit the month a source
    was published, else the speaker names none; with no date, all of the speaker's sources
    are returned. A whole title skips the date check, but it names a source only beside a
    speech noun (``TITLE_NOUNS``) or inside quotation marks.
    """
    folded = fold_text(question)
    approved = _approved() if approved is None else approved
    by_surname: dict[str, list[sources.Source]] = {}
    for source in approved.values():
        parts = fold_text(source.speaker).split()
        if parts:
            by_surname.setdefault(parts[-1], []).append(source)
    months = {date[:7] for date in named_dates_in_order(question)}
    unverbed = _without_verb(question)
    nouns = any(f" {noun}" in unverbed for noun in TITLE_NOUNS)
    chosen: set[str] = set()
    for surname, group in by_surname.items():
        if not _whole(folded, surname):
            continue
        for source in group:
            if not months or source.published_at[:7] in months:  # a named date must fit
                chosen.add(source.source_id)
    for source in approved.values():
        title = fold_text(source.title).strip()
        if title and _whole(folded, title) and (nouns or _quoted(question, source.title)):
            chosen.add(source.source_id)
    return [source_id for source_id in approved if source_id in chosen]


def is_speech_question(question: str) -> bool:
    """Does the question talk about a speech, podcast, press conference or interview?"""
    folded = _without_verb(question)
    return any(f" {noun}" in folded for noun in SPEECH_NOUNS)


def listed_speakers_named(
    question: str, approved: dict[str, sources.Source] | None = None
) -> list[sources.Source]:
    """The approved sources of every speaker whose surname the question names (any date)."""
    folded = fold_text(question)
    approved = _approved() if approved is None else approved
    return [
        source
        for source in approved.values()
        if (parts := fold_text(source.speaker).split()) and _whole(folded, parts[-1])
    ]


def unknown_source_answer(
    language: str,
    approved: dict[str, sources.Source] | None = None,
    question: str | None = None,
) -> str:
    """The fixed answer for a speech question that names no approved source.

    When the question names a listed speaker (so only its date matched none of the
    speaker's episodes) the answer says so and lists that speaker's episode dates.
    """
    approved = _approved() if approved is None else approved
    listed = listed_speakers_named(question, approved) if question else []
    if listed:
        dates = ", ".join(re.sub(r"T.*", "", s.published_at) for s in listed)
        return _DATE_INTRO.get(language, _DATE_INTRO["en"]).format(
            speaker=listed[0].speaker, dates=dates
        )
    lines = [
        f'- {s.speaker}, "{s.title}" ({re.sub(r"T.*", "", s.published_at)})'
        for s in approved.values()
    ]
    return "\n".join([_INTRO.get(language, _INTRO["en"]), *lines])

"""ASR quality: word error rate against the publisher's own transcript (K-106, section 8.4)."""

from __future__ import annotations

import re

# A segment whose WER against the official transcript is above this is flagged
# "low quality". Fixed before any transcription was run (section 8.4).
LOW_QUALITY_WER = 0.15

_ASCII = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "―": "-",
        "−": "-",
    }
)
_NOISE = re.compile(r"[^\w\s./-]")


def normalise_words(text: str) -> list[str]:
    """Lower-case words with ASCII quotes and dashes, punctuation removed.

    Dots, slashes and hyphens inside a word stay (``4-1/4``, ``2.5``); a trailing
    ``.``, ``,`` or ``-`` is dropped.
    """
    cleaned = _NOISE.sub(" ", text.lower().translate(_ASCII))
    words = (word.rstrip(".,-") for word in cleaned.split())
    return [word for word in words if word]


def wer(reference: str, hypothesis: str) -> float:
    """Word-level Levenshtein distance divided by the number of reference words."""
    ref = normalise_words(reference)
    hyp = normalise_words(hypothesis)
    if not ref:
        raise ValueError("the reference text has no words")
    previous = list(range(len(hyp) + 1))
    for i, ref_word in enumerate(ref, start=1):
        current = [i]
        for j, hyp_word in enumerate(hyp, start=1):
            cost = 0 if ref_word == hyp_word else 1
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + cost))
        previous = current
    return previous[-1] / len(ref)

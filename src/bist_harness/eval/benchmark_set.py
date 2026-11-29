"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The sealed benchmark question set (K-154): the presentation benchmark runs every model on it.

``benchmark_questions.jsonl`` holds 36 fresh questions in the frozen set's format
(``eval/questions.py``): six per category (the four scenarios, ``TRAP``, ``AMBIGUOUS``),
three Turkish and three English each, ids prefixed ``BM-``. At least six name the stock by
its company name instead of its code and at least six ask for a sector by name. Dates lie in
2025-01-01..2026-11-13 (K-139 extended to the benchmark, run with ``--today 2026-11-28``),
except the future-date trap. No question copies the frozen set, dev60 or the training
questions (``questions.overlaps``, ``rehearsal.find_overlaps``).

The set was sealed before any model saw it: its SHA-256 (line endings normalised to LF) is
``SEALED_SHA256``, also in ``benchmark_questions.sha256`` and the decision log. ``verify``
refuses a file with another hash, even when the hash file was edited along with it; ``load``
verifies first.
"""

from __future__ import annotations

from pathlib import Path

from bist_harness.eval import questions as frozen_set

PATH = Path(__file__).with_name("benchmark_questions.jsonl")
HASH_PATH = Path(__file__).with_name("benchmark_questions.sha256")
# The SHA-256 of the sealed set. A sealed set is not edited; this constant never changes.
SEALED_SHA256 = "645c8075c0d4c0e2774fa40a80610fd48612932e60832138f54baa1d5d168e1c"


def file_sha256(path: Path = PATH) -> str:
    """SHA-256 of the file with CRLF read as LF (``questions.file_sha256``)."""
    return frozen_set.file_sha256(path)


def recorded_sha256() -> str | None:
    """The hash recorded when the set was sealed (first word of the hash file); None when
    the hash file is missing or empty."""
    try:
        words = HASH_PATH.read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return None
    return words[0] if words else None


def verify(path: Path = PATH) -> None:
    """Raise ``ValueError`` when the set or its hash file no longer has the sealed hash
    (a missing hash file included)."""
    found = file_sha256(path)
    if found != SEALED_SHA256 or recorded_sha256() != SEALED_SHA256:
        raise ValueError(
            f"the benchmark set changed (sha256 {found}, sealed {SEALED_SHA256}); "
            "a sealed set is not edited"
        )


def load(path: Path = PATH) -> list[dict]:
    """The questions in file order, after ``verify``."""
    verify(path)
    return frozen_set.load_questions(path)

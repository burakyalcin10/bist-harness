"""Deterministic speech features: topics, numeric claims, stance and uncertainty (EC-017b).

No model is involved. Everything is a keyword or pattern pass over the transcript text, and
every lexicon below is listed in the Sprint 7 report. The stance is a heuristic and is
labelled so; a claim is only a claim, whether it is true is decided in ``verify``.
"""

from __future__ import annotations

import bisect
import re
from collections import Counter
from collections.abc import Iterable

SENTENCE_MAX_CHARS = 200
STANCE_METHOD = "heuristic lexicon"

TOPICS: dict[str, tuple[str, ...]] = {
    "inflation": (
        "inflation",
        "inflationary",
        "disinflation",
        "price stability",
        "price pressures",
        "prices",
        "cpi",
        "pce",
    ),
    "employment": (
        "employment",
        "unemployment",
        "labor market",
        "job market",
        "jobs",
        "payrolls",
        "wages",
        "hiring",
    ),
    "interest_rates": (
        "interest rate",
        "interest rates",
        "federal funds rate",
        "funds rate",
        "policy rate",
        "overnight rate",
        "repo rate",
        "target range",
        "rate cut",
        "rate cuts",
        "rate reductions",
        "rate hike",
        "rate hikes",
        "rate increases",
        "basis points",
        "borrowing costs",
        "mortgage rates",
    ),
    "balance_sheet": (
        "balance sheet",
        "quantitative tightening",
        "quantitative easing",
        "asset purchases",
        "runoff",
        "securities holdings",
        "treasury securities",
        "mortgage-backed securities",
    ),
    "growth": (
        "economic growth",
        "gdp",
        "growth",
        "recession",
        "expansion",
        "consumer spending",
        "economic activity",
    ),
    "financial_stability": (
        "financial stability",
        "financial conditions",
        "financial system",
        "banking system",
        "bank failures",
        "liquidity",
        "systemic",
        "stress",
    ),
}
HAWKISH: tuple[str, ...] = (
    "tighten",
    "tightening",
    "tightened",
    "restrictive",
    "rate hike",
    "rate hikes",
    "raise rates",
    "raising rates",
    "higher for longer",
    "persistent inflation",
    "elevated inflation",
    "inflation pressures",
    "overheating",
    "vigilant",
    "hawkish",
)
DOVISH: tuple[str, ...] = (
    "ease",
    "eased",
    "easing",
    "lower rates",
    "cut rates",
    "cutting rates",
    "rate cut",
    "rate cuts",
    "rate reductions",
    "reduce rates",
    "accommodative",
    "accommodation",
    "softening",
    "slowdown",
    "weakening",
    "downside risks",
    "dovish",
)
UNCERTAINTY: tuple[str, ...] = (
    "uncertain",
    "uncertainty",
    "uncertainties",
    "risk",
    "risks",
    "depend",
    "depends",
    "depending",
    "unclear",
    "unknown",
    "volatile",
    "volatility",
    "unpredictable",
    "hard to know",
    "difficult to say",
)
# A sentence that names a policy rate; only these are ever compared with the rate series.
RATE_PHRASES: tuple[str, ...] = (
    "federal funds rate",
    "funds rate",
    "target range",
    "policy rate",
    "overnight rate",
    "repo rate",
)
# A sentence with one of these looks forward (or reports a median of forecasts): its numbers
# are projections, never checked against history.
PROJECTION_WORDS: tuple[str, ...] = (
    "projection",
    "projections",
    "projected",
    "forecast",
    "forecasts",
    "forecasted",
    "expect",
    "expects",
    "expected",
    "expectation",
    "expectations",
    "anticipate",
    "anticipates",
    "anticipated",
    "outlook",
    "will be",
    "will reach",
    "would",
    "likely",
    "median",
    "dot plot",
    "next year",
    "by the end of",
    "going forward",
)

_ABBREVIATIONS = {"u.s.", "mr.", "mrs.", "ms.", "dr.", "st.", "no.", "vs.", "e.g.", "i.e."}
_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_MIXED = r"\d+(?:-|\s+and\s+)\d+/\d+"
NUMBER = rf"(?:{_MIXED}|\d+/\d+|\d+(?:\.\d+)?)"
_UNIT_WORDS = r"percentage\s+points?|basis\s+points?|bps|percent(?!age)|%"
_RANGE = re.compile(
    rf"(?P<lo>{NUMBER})\s*(?:to|-|–|through|and)\s*(?P<hi>{NUMBER})\s*(?P<unit>{_UNIT_WORDS})",
    re.IGNORECASE,
)
_SINGLE = re.compile(rf"(?P<val>{NUMBER})\s*(?P<unit>{_UNIT_WORDS})", re.IGNORECASE)
_BY = re.compile(r"\bby\s*$", re.IGNORECASE)


def _unit(text: str) -> str:
    lowered = text.lower()
    if lowered.startswith("percentage"):
        return "percentage_point"
    if lowered.startswith(("basis", "bps")):
        return "basis_points"
    return "percent"


def parse_number(text: str) -> float:
    """``"4-3/4"`` -> 4.75, ``"1/2"`` -> 0.5, ``"5"`` -> 5.0, ``"4.25"`` -> 4.25."""
    text = text.strip()
    mixed = re.fullmatch(r"(\d+)(?:-|\s+and\s+)(\d+)/(\d+)", text)
    if mixed:
        return int(mixed[1]) + int(mixed[2]) / int(mixed[3])
    fraction = re.fullmatch(r"(\d+)/(\d+)", text)
    if fraction:
        return int(fraction[1]) / int(fraction[2])
    return float(text)


def sentences(segments: list[dict]) -> list[tuple[float, str]]:
    """The sentences of the transcript, each with the ``start_s`` of the segment it begins in."""
    parts, starts, offset = [], [], 0
    for segment in segments:
        text = str(segment.get("text", "")).strip()
        if not text:
            continue
        starts.append((offset, float(segment["start_s"])))
        parts.append(text)
        offset += len(text) + 1
    full = " ".join(parts)
    offsets = [o for o, _ in starts]
    found: list[tuple[float, str]] = []
    begin = 0
    cuts = [m.start() for m in _BOUNDARY.finditer(full)] + [len(full)]
    for cut in cuts:
        piece = full[begin:cut].strip()
        last_word = piece.rsplit(None, 1)[-1].lower() if piece else ""
        if cut < len(full) and last_word in _ABBREVIATIONS:
            continue  # "U.S. economy": not the end of a sentence
        if piece:
            index = bisect.bisect_right(offsets, begin) - 1
            found.append((starts[max(index, 0)][1], piece))
        begin = cut + 1
    return found


def _compile(terms: Iterable[str]) -> re.Pattern[str]:
    ordered = sorted(set(terms), key=lambda t: (-len(t), t))
    return re.compile(r"\b(?:" + "|".join(re.escape(t) for t in ordered) + r")\b", re.IGNORECASE)


_TOPIC_PATTERNS = {name: _compile(words) for name, words in TOPICS.items()}
_HAWKISH = _compile(HAWKISH)
_DOVISH = _compile(DOVISH)
_UNCERTAINTY = _compile(UNCERTAINTY)
_PROJECTION = _compile(PROJECTION_WORDS)
_RATE = _compile(RATE_PHRASES)


def has_rate_phrase(sentence: str) -> bool:
    return bool(_RATE.search(sentence))


def topics(sents: list[tuple[float, str]]) -> list[dict]:
    """Topics that occur: ``{"topic", "mentions", "first_at_s"}`` in ``TOPICS`` order."""
    found = []
    for name, pattern in _TOPIC_PATTERNS.items():
        mentions, first = 0, None
        for at_s, sentence in sents:
            count = len(pattern.findall(sentence))
            if count:
                mentions += count
                first = at_s if first is None else first
        if mentions:
            found.append({"topic": name, "mentions": mentions, "first_at_s": first})
    return found


def _topic_near(sentence: str, start: int, end: int) -> str:
    """The topic whose keyword stands closest to the number; ``other`` if none occurs."""
    best, best_distance = "other", None
    for name, pattern in _TOPIC_PATTERNS.items():
        for match in pattern.finditer(sentence):
            if match.end() <= start:
                distance = start - match.end()
            else:
                distance = max(match.start() - end, 0)
            if best_distance is None or distance < best_distance:
                best, best_distance = name, distance
    return best


def _claim(sentence: str, at_s: float, span: tuple[int, int], values: tuple) -> dict:
    kind, unit, lower, upper = values
    return {
        "at_s": at_s,
        "sentence": sentence[:SENTENCE_MAX_CHARS],
        "topic": _topic_near(sentence, *span),
        "kind": "projection" if _PROJECTION.search(sentence) else kind,
        "unit": unit,
        "lower": round(lower, 4),
        "upper": round(upper, 4),
    }


def numeric_claims(sents: list[tuple[float, str]]) -> list[dict]:
    """Number + unit + topic claims: ``at_s, sentence, topic, kind, unit, lower, upper``."""
    claims = []
    for at_s, sentence in sents:
        taken: list[tuple[int, int]] = []
        for match in _RANGE.finditer(sentence):
            low, high = parse_number(match["lo"]), parse_number(match["hi"])
            if low < high:
                taken.append(match.span())
                values = ("range", _unit(match["unit"]), low, high)
                claims.append(_claim(sentence, at_s, match.span(), values))
        for match in _SINGLE.finditer(sentence):
            if any(match.start() < b and a < match.end() for a, b in taken):
                continue
            value, unit = parse_number(match["val"]), _unit(match["unit"])
            by = bool(_BY.search(sentence[: match.start()]))
            kind = "change" if unit != "percent" or by else "level"
            taken.append(match.span())
            claims.append(_claim(sentence, at_s, match.span(), (kind, unit, value, value)))
    return claims


def _counts(pattern: re.Pattern[str], sents: list[tuple[float, str]]) -> Counter:
    counter: Counter = Counter()
    for _, sentence in sents:
        counter.update(m.lower() for m in pattern.findall(sentence))
    return counter


def _terms(counter: Counter) -> list[dict]:
    return [
        {"term": t, "count": c} for t, c in sorted(counter.items(), key=lambda i: (-i[1], i[0]))
    ]


def stance(sents: list[tuple[float, str]]) -> dict:
    """Hawkish, dovish or neutral by term counts; always labelled as a heuristic."""
    hawkish, dovish = _counts(_HAWKISH, sents), _counts(_DOVISH, sents)
    more_hawkish = sum(hawkish.values()) > sum(dovish.values())
    more_dovish = sum(dovish.values()) > sum(hawkish.values())
    label = "hawkish" if more_hawkish else "dovish" if more_dovish else "neutral"
    return {
        "stance": label,
        "stance_method": STANCE_METHOD,
        "hawkish_terms": _terms(hawkish),
        "dovish_terms": _terms(dovish),
    }


def uncertainty(sents: list[tuple[float, str]], words: int) -> dict:
    """Uncertainty term count and the count per 100 words of the segment."""
    count = sum(_counts(_UNCERTAINTY, sents).values())
    per_100 = round(count / words * 100, 2) if words else 0.0
    return {"uncertainty_terms": count, "uncertainty_per_100_words": per_100}

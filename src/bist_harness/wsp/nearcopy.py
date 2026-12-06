"""Near copies between practice and sealed questions (WSP-3).

A practice question that shares a ticker and the same condition pattern (the same set of
indicators and rule words) with a sealed question would teach the editor that question:
it is dropped before the editor sees the practice set. The check is deliberately coarse;
the dropped list is read by hand and logged (``eval/wsp3/near_copies.md``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from bist_harness.data import snapshot
from bist_harness.universe import is_in_universe

__all__ = ["INDICATORS", "Pattern", "near_copies", "question_pattern"]

INDICATORS = {
    "RSI": re.compile(r"\bRSI", re.IGNORECASE),
    "BOLLINGER": re.compile(r"bollinger|\bband|\bbant", re.IGNORECASE),
    "MACD": re.compile(r"\bMACD", re.IGNORECASE),
    "MA": re.compile(r"\bSMA|\bEMA|hareketli ortalama", re.IGNORECASE),
    "VOLUME": re.compile(r"hacim", re.IGNORECASE),
    "SQUEEZE": re.compile(r"daralma|squeeze|sıkışma", re.IGNORECASE),
    "DIVERGENCE": re.compile(r"uyumsuzluk|divergence", re.IGNORECASE),
    "RULE": re.compile(r"kural|\bal\b.*\bsat\b", re.IGNORECASE),
}
_TICKER = re.compile(r"\b[A-Z][A-Z0-9]{3,5}\b")


@dataclass(frozen=True)
class Pattern:
    tickers: frozenset[str]
    indicators: frozenset[str]


def question_pattern(text: str) -> Pattern:
    tickers = {t for t in _TICKER.findall(text) if is_in_universe(t) or snapshot.is_index(t)}
    indicators = {name for name, rx in INDICATORS.items() if rx.search(text)}
    return Pattern(frozenset(tickers), frozenset(indicators))


def near_copies(
    practice: list[tuple[str, str]], sealed: list[tuple[str, str]]
) -> list[tuple[str, str]]:
    """``(practice id, sealed id)`` pairs with a common ticker and the same, non-empty
    indicator set."""
    sealed_patterns = [(sid, question_pattern(text)) for sid, text in sealed]
    found = []
    for pid, text in practice:
        mine = question_pattern(text)
        if not mine.indicators:
            continue
        for sid, theirs in sealed_patterns:
            if mine.tickers & theirs.tickers and mine.indicators == theirs.indicators:
                found.append((pid, sid))
    return found

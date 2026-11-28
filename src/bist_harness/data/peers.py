"""Sector peer groups.

Yahoo carries history for only four BIST indices, so a sector's median return is computed
from a peer group: the universe stocks of that sector plus reference stocks from outside
the universe. Reference stocks are used for the median only; they are never analysis
targets.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

from bist_harness.config import REPO_ROOT
from bist_harness.universe import load_universe, normalize_ticker

PEER_GROUPS_PATH = REPO_ROOT / "data" / "reference" / "peer_groups.csv"
MIN_PEERS = 3  # members including the target

# Word starts (folded: lower case, no Turkish diacritics) by which a sector is named in
# Turkish or English ("bankalar", "Bankacılık", "çelik"). One table for the whole project:
# ``sector_group`` resolves a name through it, and the intent grounding finds the words in a
# question with it. A name matches a stem when it starts with it and carries at most
# ``_MAX_SUFFIX`` more letters ("bankacılık" is "bank" + 6, so 6 is the least that works); it
# only stops long unrelated words, a short one such as "bankrupt" still matches. The caller
# also needs the sector to come from the model's sector field and be worded in the question.
SECTOR_WORDS: dict[str, tuple[str, ...]] = {
    "Banking": ("bank", "lender"),
    "Defense / Vehicles": ("savunma", "defense", "defence"),
    "Energy / Petrochemicals": ("enerji", "energy", "petrokimya", "petrochem", "rafineri", "refin"),
    "Holding": ("holding",),
    "Food & Beverage": ("gida", "icecek", "food", "beverage", "drink"),
    "Retail": ("perakende", "retail"),
    "Airlines / Transport": ("havayol", "havacilik", "ulasim", "airline", "aviation", "transport"),
    "Steel": ("celik", "steel"),
    "Telecom": ("telekom", "telecom"),
    "Chemicals / Fertilizer": ("kimya", "gubre", "chemical", "fertili"),
    "Mining": ("maden", "mining", "gold"),
    "Automotive": ("otomotiv", "otomobil", "automotive", "automaker", "carmaker"),
    "Construction": ("insaat", "construction"),
    "Healthcare / Pharma": ("saglik", "ilac", "hastane", "health", "pharma", "hospital"),
    "Real Estate": ("gayrimenkul", "emlak", "real estate", "reit", "property"),
    "Insurance": ("sigorta", "insur"),
    "Electric Utilities": ("elektrik", "electric", "utilit"),
    "Cement": ("cimento", "cement"),
    "Brokerage": ("araci kurum", "brokerage", "broker"),
    "Durables": ("dayanikli", "beyaz esya", "durable", "appliance"),
}
_MAX_SUFFIX = 6
_FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇ", "iissgguuoocc")


@dataclass(frozen=True)
class PeerGroup:
    name: str
    universe: tuple[str, ...]
    reference: tuple[str, ...]

    @property
    def members(self) -> tuple[str, ...]:
        return self.universe + self.reference


def load_peer_groups(path: Path | None = None) -> dict[str, PeerGroup]:
    df = pd.read_csv(path or PEER_GROUPS_PATH, dtype=str, keep_default_na=False)
    groups: dict[str, PeerGroup] = {}
    for name, rows in df.groupby("group", sort=False):
        groups[str(name)] = PeerGroup(
            name=str(name),
            universe=tuple(rows.loc[rows["role"] == "universe", "ticker"]),
            reference=tuple(rows.loc[rows["role"] == "reference", "ticker"]),
        )
    return groups


@lru_cache(maxsize=1)
def _groups() -> dict[str, PeerGroup]:
    return load_peer_groups()


def peer_group_of(ticker: str) -> PeerGroup:
    """Group of a universe stock; ``KeyError`` for anything else."""
    name = normalize_ticker(ticker)
    for group in _groups().values():
        if name in group.universe:
            return group
    raise KeyError(name)


def is_reference_peer(ticker: str) -> bool:
    """Is the ticker a reference peer (not a study stock) of some peer group?"""
    name = normalize_ticker(ticker)
    return any(name in group.reference for group in _groups().values())


def resolve_sector(name: str) -> PeerGroup:
    """Find a group by its own name or by a sector label of the universe file."""
    wanted = name.strip().casefold()
    for group in _groups().values():
        if group.name.casefold() == wanted:
            return group
    universe = load_universe()
    tickers = universe.loc[universe["sector"].str.casefold() == wanted, "ticker"]
    found = {peer_group_of(t).name for t in tickers}
    if len(found) != 1:
        raise KeyError(name)
    return _groups()[found.pop()]


def _parts(name: str) -> set[str]:
    return {name.strip().casefold(), *(p.strip().casefold() for p in name.split("/"))}


def sector_group(name: str) -> str | None:
    """The peer group a sector name means: a group name, a universe sector label or one
    part of either ("Airlines", "Telecom"); ``None`` when it means no group or several.

    The one resolver of sector names: the intent check (``harness.intent``) and the call
    checks of the state machine both use it, so they accept the same names.
    """
    try:
        return resolve_sector(name).name
    except KeyError:
        pass
    wanted = name.strip().casefold()
    found = {g for g in _groups() if wanted in _parts(g)}
    universe = load_universe()
    for ticker, sector in zip(universe["ticker"], universe["sector"], strict=True):
        if wanted in _parts(sector):
            found.add(peer_group_of(ticker).name)
    if len(found) == 1:
        return found.pop()
    return _group_by_words(name) if not found else None


def _fold(text: str) -> str:
    return " ".join(text.translate(_FOLD).lower().split())


def _group_by_words(name: str) -> str | None:
    """The one group whose Turkish/English words (``SECTOR_WORDS``) the name is: it starts
    with a stem and carries at most ``_MAX_SUFFIX`` more letters; ``None`` otherwise."""
    word = _fold(name)
    if not word:
        return None
    found = {
        group
        for group, stems in SECTOR_WORDS.items()
        if group in _groups()
        and any(word.startswith(s) and len(word) - len(s) <= _MAX_SUFFIX for s in stems)
    }
    return found.pop() if len(found) == 1 else None


def all_symbols() -> list[str]:
    """Universe and reference tickers, each once, universe stocks first."""
    groups = _groups().values()
    ordered = [t for g in groups for t in g.universe] + [t for g in groups for t in g.reference]
    return list(dict.fromkeys(ordered))

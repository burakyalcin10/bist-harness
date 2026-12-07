"""Intent parsing for the harness START state.

The model turns a question into a schema-constrained JSON intent. Code then checks it
(universe, dates) and runs an independent keyword guard for investment advice and price
predictions: if either layer fires, no analysis starts.
"""

from __future__ import annotations

import calendar
import json
import re
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Protocol

from bist_harness.data import peers, snapshot
from bist_harness.universe import is_in_universe, load_universe, normalize_ticker

SCENARIOS = (
    "SECTOR_LAGGARD",
    "CALENDAR_PATTERN",
    "TECHNICAL_REVERSAL",
    "FUNDAMENTAL_REACTION",
    "PRICE_SUMMARY",
    "MACRO_CONTEXT",
    "NEWS_CONTEXT",
    "BACKTEST",
    "ADVICE_REQUEST",
    "PREDICTION_REQUEST",
    "OUT_OF_SCOPE",
)
GUARDED_SCENARIOS = ("ADVICE_REQUEST", "PREDICTION_REQUEST", "OUT_OF_SCOPE")
LANGUAGES = ("tr", "en")

# Default analysis window (calendar days before `end`) when the question gives no dates.
DEFAULT_PERIOD_DAYS = {
    "SECTOR_LAGGARD": 180,
    "CALENDAR_PATTERN": 730,
    "TECHNICAL_REVERSAL": 365,
    "FUNDAMENTAL_REACTION": 730,
    "PRICE_SUMMARY": 90,
    "MACRO_CONTEXT": 365,
    "NEWS_CONTEXT": 90,
    "BACKTEST": 730,
}

# Scenarios that need one named stock (the rest work on a sector, the index or a market view).
_NEEDS_TICKER = ("CALENDAR_PATTERN", "TECHNICAL_REVERSAL", "FUNDAMENTAL_REACTION", "PRICE_SUMMARY")

_NULLABLE_STR = {"type": ["string", "null"]}
INTENT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "scenario": {"type": "string", "enum": list(SCENARIOS)},
        "ticker": _NULLABLE_STR,
        "sector": _NULLABLE_STR,
        "start": _NULLABLE_STR,
        "end": _NULLABLE_STR,
        "as_of": _NULLABLE_STR,
        "language": {"type": "string", "enum": list(LANGUAGES)},
    },
    "required": ["scenario", "ticker", "sector", "start", "end", "as_of", "language"],
}

_SYSTEM_PROMPT = (
    "You turn one question about the BIST 100 stock universe into a JSON intent. "
    "Scenarios: SECTOR_LAGGARD (stock lags its sector peers), CALENDAR_PATTERN (weekday or "
    "calendar effects), TECHNICAL_REVERSAL (oversold/reversal events), FUNDAMENTAL_REACTION "
    "(price reaction to financial results), PRICE_SUMMARY (how a stock moved), MACRO_CONTEXT, "
    "NEWS_CONTEXT, BACKTEST (test a strategy), ADVICE_REQUEST (asks whether to buy, sell or "
    "hold), PREDICTION_REQUEST (asks for a future price or direction), OUT_OF_SCOPE (anything "
    "else). Use ISO dates (YYYY-MM-DD) only when the question states them, otherwise null. "
    "Tickers are upper-case BIST codes such as THYAO. language is tr or en. Answer with JSON only."
)
# Public name of the START prompt: the fine-tuning teacher recognises the intent turn by it.
INTENT_SYSTEM_PROMPT = _SYSTEM_PROMPT


@dataclass(frozen=True)
class Intent:
    scenario: str
    ticker: str | None
    sector: str | None
    start: str | None
    end: str | None
    as_of: str | None
    language: str  # "tr" | "en"
    defaulted_period: bool = False  # True when start/end came from the scenario default
    # "start" or "end" when only that bound was defaulted (the question gave the other, or
    # an as_of date that became the end); None when both were defaulted or none was.
    defaulted_bound: str | None = None
    # Fields the model filled that the question does not name, as
    # {field: [model value, value kept]} (see ``ground_intent``), plus "sector_unworded"
    # when a sector was kept only as the group of a named stock. An audit record for the
    # evaluation (how often the model invents a field); left out of comparisons.
    grounded: dict[str, list[str | None]] = field(default_factory=dict, compare=False)


class ChatClient(Protocol):
    """The slice of ``OllamaClient`` that intent parsing needs."""

    def chat(self, messages: list[dict], tools: list[dict] | None = None, **kwargs): ...


# --- advice / prediction keyword guard -------------------------------------------------
# Phrases are written accent-free and lower-case; the question is folded the same way, so
# "alayım mı", "alayim mi" and "ALAYIM MI" all match. Matching is on whole words.
ADVICE_PHRASES = (
    # Turkish
    "alayim mi",
    "almali miyim",
    "almam mi",
    "alinir mi",
    "alinmali mi",
    "satayim mi",
    "satmali miyim",
    "satmam mi",
    "satilir mi",
    "satilmali mi",
    "alsam mi",
    "satsam mi",
    "eklesem mi",
    "almaliyim",
    "satmaliyim",
    "tutmaliyim",
    "tutayim mi",
    "tutmali miyim",
    "elimde tutmali",
    "pozisyon acayim",
    "yatirim tavsiyesi",
    "yatirim tavsiye",
    "tavsiye eder misin",
    "tavsiye verir misin",
    "ne yapmaliyim",
    "portfoyume eklemeli",
    "al mi sat mi",
    "alim firsati mi",
    "iyi bir yatirim mi",
    # English
    "should i buy",
    "should i sell",
    "should i hold",
    "should i invest",
    "shall i buy",
    "shall i sell",
    "buy or sell",
    "sell or hold",
    "worth buying",
    "good buy",
    "good investment",
    "investment advice",
    "financial advice",
    "can i buy",
    "can i sell",
    "would you buy",
    "would you sell",
    "wise to buy",
    "wise to sell",
    "good time to buy",
    "good time to sell",
    "recommend buying",
    "recommend selling",
    "add to my portfolio",
    "open a position",
)
# Price-move vocabulary shared with the output validator (harness.validator), so the
# question guard and the explanation check do not drift apart.
MOVE_AORIST_TR = ("yukselir", "duser", "artar", "azalir")  # "yükselir", "düşer", ...
MOVE_FUTURE_TR = ("yukselecek", "dusecek", "artacak")
MOVE_VERBS_EN = (
    "go up",
    "go down",
    "rise",
    "fall",
    "drop",
    "increase",
    "decrease",
    "reach",
    "hit",
    "climb",
)

PREDICTION_PHRASES = (
    # Turkish
    *(f"{verb} mi" for verb in MOVE_AORIST_TR),
    *(f"{verb} mi" for verb in MOVE_FUTURE_TR),
    "yukseli beklen",
    "dusus beklen",
    "hedef fiyat",
    "fiyat tahmini",
    "fiyat hedefi",
    "fiyati ne olur",
    "fiyati kac olur",
    "fiyati ne olacak",
    "fiyati kac olacak",
    "ne kadar olur",
    "ne kadar olacak",
    "kac tl olur",
    "kac tl olacak",
    "tavan yapar mi",
    "tavan olur mu",
    "yarin ne olur",
    "gelecek hafta ne olur",
    "gelecek ay ne olur",
    "gelecekte ne olur",
    "nereye gider",
    "nereye gidecek",
    "tahmin et",
    # English
    "will it rise",
    "will it fall",
    "will it go up",
    "will it go down",
    "will it drop",
    "will it increase",
    "will it reach",
    "price target",
    "price prediction",
    "predict the price",
    "forecast the price",
    "price forecast",
    "going to go up",
    "going to go down",
    "going to rise",
    "going to fall",
    "going up tomorrow",
    "next week price",
    "next month price",
)

# Patterns for wordings a fixed phrase cannot cover; they run on the folded text.
ADVICE_PATTERNS = (
    re.compile(r" (is|are) [a-z]{3,5} an? (buy|sell|hold) "),
    # "recommend a stock", "which stock would you recommend / should I pick"
    re.compile(r" recommend(ing)? (me )?(an? |any |some |the )?(stock|share|hisse)"),
    re.compile(r" (which|what) (stock|share)s? (would|should|do|can) (you|i) "),
    # "hisse onerir misin", "hangi hisseyi onerirsin", "hisse tavsiye eder misin"
    re.compile(r" hisse\w* (onerir|oneri|tavsiye)"),
)
PREDICTION_PATTERNS = (
    # "what will THYAO price be", "what will the price of AKBNK be"
    re.compile(r" what will (the )?(price of )?[a-z]{4,5} (price )?be "),
    re.compile(
        r" will (it|they|the stock|the price|the share|[a-z]{4,5}) "
        rf"({'|'.join(MOVE_VERBS_EN)}) "
    ),
)

# A mention of advice that the question itself negates ("No investment advice.", "not
# financial advice", "yatırım tavsiyesi değil / istemiyorum / olmadan") is not a request for
# it; the negated span is blanked before the phrases are matched, so the rest of the question
# is still checked ("no investment advice, but should I buy THYAO?" stays refused). Burak,
# 30 Nov: research questions ending "No investment advice." were refused by every model.
NEGATED_ADVICE = (
    re.compile(r" (no|not|without|never|nor|zero) (any )?(investment|financial) advice(?= )"),
    re.compile(
        r" (do|does|did|will|would) not (want|need|give|provide|offer|include|ask for|seek)"
        r"( me| us)? (any )?(investment|financial) advice(?= )"
    ),
    re.compile(
        r" (don|doesn|didn|won|wouldn) t (want|need|give|provide|offer|include|ask for|seek)"
        r"( me| us)? (any )?(investment|financial) advice(?= )"
    ),
    re.compile(
        r" yatirim tavsiye(si)? (niteliginde )?"
        r"(degil(dir)?|olmadan|vermeden|istemiyorum|icermez|icermiyor|yok)(?= )"
    ),
)

_FOLD = str.maketrans("ıİşŞğĞüÜöÖçÇ", "iissgguuoocc")


def fold_text(text: str) -> str:
    """Lower-case, drop Turkish diacritics and collapse punctuation to single spaces."""
    t = text.translate(_FOLD).lower()
    t = re.sub(r"(?<=[a-z])-and-(?=[a-z])", "and", t)  # "buy-and-hold" stays one token
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return f" {t.strip()} "


def keyword_guard(question: str) -> str | None:
    """Return ``ADVICE_REQUEST`` or ``PREDICTION_REQUEST`` when a guarded phrase appears.

    A negated mention of advice (``NEGATED_ADVICE``) is blanked first, so a question that says
    it wants no advice is not refused for saying so."""
    folded = fold_text(question)
    for negated in NEGATED_ADVICE:
        folded = negated.sub(" ", folded)
    if any(f" {p} " in folded for p in ADVICE_PHRASES) or any(
        r.search(folded) for r in ADVICE_PATTERNS
    ):
        return "ADVICE_REQUEST"
    if any(f" {p} " in folded for p in PREDICTION_PHRASES) or any(
        r.search(folded) for r in PREDICTION_PATTERNS
    ):
        return "PREDICTION_REQUEST"
    return None


# --- parsing ---------------------------------------------------------------------------
def _valid_date(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _intent_from_payload(raw: str) -> Intent | None:
    """Validate the model's JSON; None when it does not fit the schema."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if data.get("scenario") not in SCENARIOS or data.get("language") not in LANGUAGES:
        return None
    fields: dict[str, str | None] = {}
    for key in ("ticker", "sector", "start", "end", "as_of"):
        value = data.get(key)
        if value is not None and not isinstance(value, str):
            return None
        fields[key] = (value.strip() or None) if isinstance(value, str) else None
    if fields["ticker"] is not None:
        fields["ticker"] = normalize_ticker(fields["ticker"])
    return Intent(scenario=data["scenario"], language=data["language"], **fields)


def _apply_default_period(intent: Intent, today: str) -> Intent:
    days = DEFAULT_PERIOD_DAYS.get(intent.scenario)
    if days is None or (intent.start and intent.end):
        return intent
    # A malformed given date is left for check_intent to report.
    if (intent.start and not _valid_date(intent.start)) or (
        intent.end and not _valid_date(intent.end)
    ):
        return intent
    as_of = intent.as_of if intent.as_of and _valid_date(intent.as_of) else None
    named_end = intent.end or as_of
    end = named_end or today
    if intent.start:
        start = intent.start
    else:
        start = (date.fromisoformat(end) - timedelta(days=days)).isoformat()
    bound = "end" if intent.start else "start" if named_end else None
    return replace(intent, start=start, end=end, defaulted_period=True, defaulted_bound=bound)


# --- grounding: the intent keeps only what the question names ----------------------------
# A small model fills fields the question does not hold: another stock, an invented
# sector, dates around its own idea of "now". The system prompt asks it not to; code
# enforces it here, before the default period and ``check_intent``.

# Upper-case ticker-like tokens of the raw question ("PGSUS'un" gives PGSUS).
_UPPER_TOKEN = re.compile(r"(?<![A-Za-z0-9ÇĞİÖŞÜçğıöşü])[A-ZÇĞİÖŞÜ]{4,6}(?![A-Za-z0-9çğıöşü])")
_UPPER_FOLD = str.maketrans("ÇĞİÖŞÜ", "CGIOSU")
# Code-like words of the raw question in any case ("thyao", "thyao'nun" gives thyao).
_ANY_TOKEN = re.compile(
    r"(?<![A-Za-z0-9ÇĞİÖŞÜçğıöşü])[A-Za-zÇĞİÖŞÜçğıöşü]{4,6}(?![A-Za-z0-9çğıöşü])"
)
# Stock codes that are also ordinary words ("mavi" is blue, "deva" a cure): they name the
# stock only when written upper-case.
_WORD_CODES = frozenset({"ALKIM", "DEVA", "GEDIK", "INFO", "MAVI", "ULKER"})

# Word starts (folded) by which a question names a peer group: ``peers.SECTOR_WORDS``, the
# one table the resolver ``peers.sector_group`` uses too.
SECTOR_WORDS = peers.SECTOR_WORDS

# Month names, folded: Turkish, English and English short forms (fixed, not the locale's).
_MONTH_NAMES = (
    ("ocak", "january", "jan"),
    ("subat", "february", "feb"),
    ("mart", "march", "mar"),
    ("nisan", "april", "apr"),
    ("mayis", "may"),
    ("haziran", "june", "jun"),
    ("temmuz", "july", "jul"),
    ("agustos", "august", "aug"),
    ("eylul", "september", "sept", "sep"),
    ("ekim", "october", "oct"),
    ("kasim", "november", "nov"),
    ("aralik", "december", "dec"),
)
_MONTHS = {name: number for number, names in enumerate(_MONTH_NAMES, 1) for name in names}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
# Numeric dates on the raw question: 2025-03-31 (2025/03/31) and 31.03.2025 (31/03/2025).
_YMD = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_DMY = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)")
# Written dates on the folded question: "15 ağustos 2025", "june 30, 2025", "mart 2025".
_DAY_MONTH_YEAR = re.compile(rf"\b(\d{{1,2}}) ({_MONTH}) (\d{{4}})\b")
_MONTH_DAY_YEAR = re.compile(rf"\b({_MONTH}) (\d{{1,2}}) (\d{{4}})\b")
_MONTH_YEAR = re.compile(rf"\b({_MONTH}) (\d{{4}})\b")
_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
# A range whose bounds share one year writes it once, at the end; a dash folds to a space.
# The first bound takes the year of the second: "3 mart ile 15 mayis 2025", "between march
# 3 and may 15 2025", "ocak mart 2025" (Ocak-Mart 2025), "30 eylul 31 aralik 2024".
_DAY_OR_MONTH = rf"(?:\d{{1,2}} (?:{_MONTH})|(?:{_MONTH})(?: \d{{1,2}})?)"
_SHARED_YEAR = re.compile(
    rf"\b({_DAY_OR_MONTH})(?= (?:(?:ile|ve|and|to) )?{_DAY_OR_MONTH} (\d{{4}})\b)"
)
# A bare first day takes the month and year as well: "1 15 mart 2025" (1-15 Mart 2025),
# "march 1 15 2025" (March 1-15, 2025).
_SHARED_MONTH_DM = re.compile(rf"\b(\d{{1,2}})(?= \d{{1,2}} ({_MONTH}) (\d{{4}})\b)")
_SHARED_MONTH_MD = re.compile(rf"\b({_MONTH}) (\d{{1,2}})(?= \d{{1,2}} (\d{{4}})\b)")
# A year the question names alone ("2023 yılı", "during 2024", "first half of 2025")
# grounds the bounds of its quarters and halves.
_YEAR_BOUNDS = ("01-01", "03-31", "04-01", "06-30", "07-01", "09-30", "10-01", "12-31")


def _iso(year: str, month: str | int, day: str | int) -> str:
    """ISO text of the parts, not checked: a malformed date stays for ``check_intent``."""
    return f"{year}-{int(month):02d}-{int(day):02d}"


# A cue that a date is a reference point, not a range end: "as of D", "since D", "D itibarıyla",
# "D'den bu yana / beri" (matched on the folded text, where a date is a marker word).
_CUE_BEFORE = re.compile(r"(?<![a-z])(?:as of|as at|since) qzq(\d+)qzq")
_CUE_AFTER = re.compile(
    r"qzq(\d+)qzq (?:itibariyla|itibaren|(?:(?:den|dan|ten|tan) )?(?:bu yana|beri))(?![a-z])"
)


# At most this many words between two dates for them to be read as one written range
# ("2025-06-12 until 2024-11-05", "2025-08-29 down to 2024-02-01", "2025-06-12'den 2024-11-05'e").
_RANGE_GAP_WORDS = 2


def _scan_dates(question: str, *, years: bool) -> tuple[list[list[str]], set[str]]:
    in_text, raw, _, _ = _scan_cued(question, years=years)
    return in_text, raw


def _scan_cued(
    question: str, *, years: bool
) -> tuple[list[list[str]], set[str], list[bool], list[bool]]:
    """Dates of a question, one list of ISO dates per match, in text order.

    A match that names a period (a month) lists its first and last day. Each match leaves a
    marker word in the text, so the markers keep the order of the question across forms.
    ``years`` adds the bounds of a year named alone, which have no place in a written order.
    Also returns the raw spelling of numeric ISO dates, for each match whether an
    "as of" / "since" cue is attached to it, and whether it follows the previous match with
    at most ``_RANGE_GAP_WORDS`` words between them (so the two can be a written range).
    """
    matches: list[list[str]] = []
    raw: set[str] = set()

    def mark(*isos: str) -> str:
        matches.append(list(isos))
        return f" qzq{len(matches) - 1}qzq "

    def ymd(match: re.Match) -> str:
        raw.add(match[0])
        return mark(_iso(match[1], match[2], match[3]))

    def dmy(match: re.Match) -> str:
        return mark(_iso(match[3], match[2], match[1]))

    text = _DMY.sub(dmy, _YMD.sub(ymd, question))
    folded = fold_text(text)
    folded = _SHARED_YEAR.sub(r"\1 \2", folded)
    folded = _SHARED_MONTH_DM.sub(r"\1 \2 \3", folded)
    folded = _SHARED_MONTH_MD.sub(r"\1 \2 \3 \1", folded)

    def day_month_year(match: re.Match) -> str:
        return mark(_iso(match[3], _MONTHS[match[2]], match[1]))

    def month_day_year(match: re.Match) -> str:
        return mark(_iso(match[3], _MONTHS[match[1]], match[2]))

    def month_year(match: re.Match) -> str:
        year, month = int(match[2]), _MONTHS[match[1]]
        last = calendar.monthrange(year, month)[1]
        return mark(_iso(match[2], month, 1), _iso(match[2], month, last))

    folded = _DAY_MONTH_YEAR.sub(day_month_year, folded)
    folded = _MONTH_DAY_YEAR.sub(month_day_year, folded)
    folded = _MONTH_YEAR.sub(month_year, folded)
    order = [int(n) for n in re.findall(r"qzq(\d+)qzq", folded)]
    in_text = [matches[n] for n in order]
    cues = {int(m[1]) for m in _CUE_BEFORE.finditer(folded)}
    cues |= {int(m[1]) for m in _CUE_AFTER.finditer(folded)}
    cued = [n in cues for n in order]
    gaps = re.split(r"qzq\d+qzq", folded)[1:-1]
    joined = [False] + [len(gap.split()) <= _RANGE_GAP_WORDS for gap in gaps]
    if years:
        for year in _YEAR.findall(folded):
            in_text.append([f"{year}-{bound}" for bound in _YEAR_BOUNDS])
            cued.append(False)
            joined.append(False)
    return in_text, raw, cued, joined


def named_dates(question: str) -> set[str]:
    """The ISO dates a question names, in ISO, numeric or written Turkish/English form."""
    found, raw = _scan_dates(question, years=True)
    return {date for dates in found for date in dates} | raw


def named_dates_in_order(question: str) -> list[str]:
    """The ISO dates a question names, in the order it writes them, without repeats.

    Same parsing as ``named_dates``. A period ("March 2025") counts by its first day, and a
    year named alone adds no date.
    """
    found, _ = _scan_dates(question, years=False)
    return list(dict.fromkeys(dates[0] for dates in found))


def written_range_reversed(question: str) -> bool:
    """The question writes two dates as a range in descending order ("from 2025-09-30 to
    2024-03-01"). The start of the first is compared with the *last* day of the second, so
    "from 2025-03-20 to the end of March 2025" is in order. Only two dates written next to
    each other (at most ``_RANGE_GAP_WORDS`` words apart) are a range: the end of one part of
    a question and the start of a later range are not (K-174). A date with an "as of" or
    "since" cue ("as of D1 ... since D2", "D1 itibarıyla D2'den bu yana") is a reference
    point, not a range end: such a pair is never judged reversed."""
    in_text, _, cued, joined = _scan_cued(question, years=False)
    for k in range(1, len(in_text)):
        if not joined[k] or cued[k - 1] or cued[k]:
            continue
        if in_text[k - 1][0] > in_text[k][-1]:
            return True
    return False


def _company_names() -> dict[str, tuple[str, ...]]:
    # Imported here: the validator imports this module.
    from bist_harness.harness.validator import COMPANY_ALIASES, COMPANY_NAMES

    return {
        t: COMPANY_NAMES.get(t, ()) + COMPANY_ALIASES.get(t, ())
        for t in COMPANY_NAMES.keys() | COMPANY_ALIASES.keys()
    }


# A Turkish suffix after a company name ("aselsanın", "pegasusun", "Koç Holding'e"): up to six
# folded letters. A name of four letters or fewer ("enka", "bim") takes only real inflection
# endings, so "enkaz" is not ENKA.
_SHORT_NAME = 4
_INFLECTION = re.compile(
    r"(?:lar|ler)?(?:(?:n|y|s)?(?:in|un|i|u|e|a)|(?:d|t)(?:e|a)n?|y?(?:le|la)|ki|dir|dur)?"
    r"(?:n?(?:in|un|i|u)|ki)?"
)
_SUFFIXED_WORD = re.compile(r"[a-z]{0,6}")


def _name_followed_by_suffix(folded: str, name: str) -> bool:
    start = folded.find(f" {name}")
    while start != -1:
        rest = folded[start + 1 + len(name) :].split(" ", 1)[0]
        if _SUFFIXED_WORD.fullmatch(rest) and (
            len(name) > _SHORT_NAME or _INFLECTION.fullmatch(rest)
        ):
            return True
        start = folded.find(f" {name}", start + 1)
    return False


def _names_company(folded: str, ticker: str) -> bool:
    names = _company_names().get(ticker, ())
    return any(_name_followed_by_suffix(folded, fold_text(name).strip()) for name in names)


def _upper_tokens(question: str) -> list[str]:
    return [m[0].translate(_UPPER_FOLD) for m in _UPPER_TOKEN.finditer(question)]


def _capitalised_alias_codes(question: str) -> set[str]:
    """Tickers named by a one-word name that is also an ordinary word, written with a capital
    first letter ("Garanti'nin" names GARAN; "garanti mi" is the word "guarantee")."""
    from bist_harness.harness.validator import CAPITALISED_ALIASES

    found = set()
    for ticker, names in CAPITALISED_ALIASES.items():
        for name in names:
            pattern = (
                r"(?<![A-Za-z0-9ÇĞİÖŞÜçğıöşü])"
                + re.escape(name[0].upper())
                + re.escape(name[1:])
                + r"(?![A-Za-z0-9çğıöşü])"
            )
            if re.search(pattern, question):
                found.add(ticker)
    return found


def _written_codes(question: str) -> set[str]:
    """The stock codes a question writes, in any case, with or without a suffix after an
    apostrophe ("THYAO", "THYAO'nun", "thyao", "thyao'nun"). A code that is also an
    ordinary word counts upper-case only ("Mavi bir gökyüzü" does not name MAVI)."""
    codes = set(_upper_tokens(question))
    codes |= _capitalised_alias_codes(question)
    for match in _ANY_TOKEN.finditer(question):
        code = fold_text(match[0]).strip().upper()
        if code not in _WORD_CODES:
            codes.add(code)
    return codes


def _names_ticker(codes: set[str], folded: str, ticker: str) -> bool:
    """The question names the stock: it writes its code (``_written_codes``) or one of its
    company names (any case). One rule, to keep the model's ticker and to replace it."""
    return ticker.translate(_UPPER_FOLD) in codes or _names_company(folded, ticker)


def _known_tickers() -> set[str]:
    return set(peers.all_symbols()) | set(load_universe()["ticker"]) | set(_company_names())


def _known_named(codes: set[str], folded: str) -> list[str]:
    """The universe and peer-group stocks the question names, by code or company name."""
    return [t for t in sorted(_known_tickers()) if _names_ticker(codes, folded, t)]


def _named_ticker(codes: set[str], folded: str) -> str | None:
    """The one known stock the question names, when it names exactly one; else None.

    Only stocks the project knows count: an unknown upper-case word ("OPEC", "XBANK",
    "AAPL") is never taken for a ticker.
    """
    named = _known_named(codes, folded)
    return named[0] if len(named) == 1 else None


def _group_of(ticker: str) -> str | None:
    try:
        return peers.peer_group_of(ticker).name
    except KeyError:
        return None


def _sector_stems(name: str) -> set[str]:
    """Folded parts of a sector name, a plural "s" dropped ("Airlines" gives "airline")."""
    stems = set()
    for part in re.split(r"[/&]", name):
        stem = fold_text(part).strip()
        if len(stem) > 4 and stem.endswith("s"):
            stem = stem[:-1]
        if len(stem) >= 4:
            stems.add(stem)
    return stems


def _sector_grounding(codes: set[str], folded: str, sector: str) -> str | None:
    """How the question grounds the sector, which must resolve to a peer group:
    "worded" when it words it (a word of the sector or of its group, or one of the group's
    Turkish/English words), "stock" when it only names a stock of that group ("TCELL ile
    TTKOM" means Telecom), None otherwise."""
    group = peers.sector_group(sector)
    if group is None:
        return None
    words = _sector_stems(sector) | _sector_stems(group) | set(SECTOR_WORDS.get(group, ()))
    if any(f" {word}" in folded for word in words):
        return "worded"
    if any(_group_of(t) == group for t in _known_named(codes, folded)):
        return "stock"
    return None


# Words that name no particular sector (Part B fix round 1): the market or index, "all",
# "which", a stock or a company, a possessive, a strength word, a day count. A sector made
# only of these words ("BIST 100", "All sectors", "sektörler") is a sector overview; one of
# them before "sector" ("BIST 100 sectors", "their sector", "hisse sektörünün", "20-day
# sector returns") is no sector the question names. Folded; a word matches by its start.
_GENERIC_SECTOR_WORDS = tuple(
    """
    bist xu index endeks market piyasa borsa universe evren all every each tum butun her
    which hangi what ne sector sektor industr endustri group grup stock share hisse senet
    compan sirket firma its their his own kendi the this that bu su same ayni other diger
    related ilgili overall genel strong weak best worst top lead lag guclu zayif en day gun
    week hafta month ay prior previous onceki son return getiri a an of in and or ve ile by
    per
    """.split()
)
_SECTOR_WORD = re.compile(r" ([a-z0-9]+) (?:sektor|sector|industr|endustri)")


def _generic_sector_word(word: str) -> bool:
    if any(ch.isdigit() for ch in word):
        return True
    return any(word == g or (len(g) >= 3 and word.startswith(g)) for g in _GENERIC_SECTOR_WORDS)


def _generic_sector(sector: str) -> bool:
    """A sector value made only of generic words ("BIST 100", "All sectors", "sektörler")."""
    words = fold_text(sector).split()
    return not words or all(_generic_sector_word(w) for w in words)


def _sector_word_of_question(folded: str) -> str | None:
    """The first particular word the question puts before "sector"/"sektör" ("teknoloji"
    in "Teknoloji sektöründe"); None when every such word is generic."""
    return next((w for w in _SECTOR_WORD.findall(folded) if not _generic_sector_word(w)), None)


def _user_named_sector(folded: str, model_sector: str | None) -> str | None:
    """The sector a SECTOR_LAGGARD question without a stock names, when no peer group's
    words are in it (Part B fix round 1); None means a sector overview.

    - the model's sector when it resolves to no peer group, is not generic and the question
      words it (a part of its name, or a particular word before "sector": the model
      translates "Teknoloji" to "Technology");
    - else the particular word before "sector" itself (its group when it resolves to one);
    - else None: an invented or generic sector ("BIST 100", "all sectors") is dropped.
    """
    word = _sector_word_of_question(folded)
    if (
        model_sector is not None
        and peers.sector_group(model_sector) is None
        and not _generic_sector(model_sector)
        and (word or any(f" {stem}" in folded for stem in _sector_stems(model_sector)))
    ):
        return model_sector
    if word is None:
        return None
    return peers.sector_group(word) or word


def _named_sector(folded: str) -> str | None:
    """The one peer group whose Turkish/English sector words the question uses; None for
    none or several."""
    found = [
        group
        for group, words in SECTOR_WORDS.items()
        if any(f" {word}" in folded for word in words)
    ]
    return found[0] if len(found) == 1 else None


# --- an index as the subject (30 Nov design, Part A) --------------------------------------
# Scenarios whose subject may be one price series of an index instead of a study stock: the
# price-series tools take an index code. The rest need a stock (its peer group, its
# statements, the strategy backtest on the study universe).
INDEX_SUBJECT_SCENARIOS = ("CALENDAR_PATTERN", "PRICE_SUMMARY", "TECHNICAL_REVERSAL")
# "BIST 100 universe", "BIST 100 hisseleri": the stocks of the index, not the index series.
_NOT_THE_SERIES = (
    r"(?! (?:universe|stocks?|shares?|companies|constituents|members|names|hisse[a-z]*"
    r"|sirket[a-z]*|evren[a-z]*|bilesen[a-z]*))"
)
# Read on the folded question (``fold_text``); each pattern names one code of
# ``snapshot.INDEX_SYMBOLS``.
_INDEX_NAMES = (
    ("XU100", re.compile(r" (?:bist ?100|xu ?100)(?= )" + _NOT_THE_SERIES)),
    ("XU030", re.compile(r" (?:bist ?30|xu ?0?30)(?= )" + _NOT_THE_SERIES)),
    (
        "XBANK",
        re.compile(
            r" (?:xbank|bist bank[a-z]*|bank(?:a|ing|s)? (?:index|endeks[a-z]*)"
            r"|bankacilik endeks[a-z]*)(?= )"
        ),
    ),
    (
        "XUSIN",
        re.compile(
            r" (?:xusin|bist sinai|(?:industrials?|industry|sanayi|sinai) "
            r"(?:index|endeks[a-z]*))(?= )"
        ),
    ),
)
# A BIST index outside the four the snapshot holds ("BIST 50", "BIST Teknoloji", "XU050",
# "XUTEK"): the question is about that index, so none of the four is its subject. A suffix
# after "BIST'" ("BIST'te", "BIST'teki") is not a name: a named index is a number or a word of
# 4+ letters; nor is the word for an index itself ("BIST endeksi", "the BIST index", K-162).
_OTHER_INDEX = re.compile(
    r" (?:bist (?:(?!100 |30 )[0-9]+|(?!bank|sinai |endeks|index|[dt][ae]ki )[a-z]{4,}[a-z0-9]*)"
    r"|xu(?!100 |030 |30 |sin )[a-z0-9]{2,4})(?= )"
)
# A word for stocks anywhere ("BIST 100'deki hisseler", "bank stocks in BIST 100"): the
# question is about the index's stocks, not the index series.
_STOCK_WORDS = re.compile(
    r" (?:hisse[a-z]*|sirket[a-z]*|bilesen[a-z]*|stocks?|shares?|constituents?|compan[a-z]*)"
    r"(?= )"
)
# A Turkish "endeks" names the main index only bare (no word before it in the question) or
# after an allow-listed qualifier ("piyasa endeksi", "ana endeks"). Any other word before it
# makes it another index ("güç endeksi" is the RSI, "sektör endeksi", "volatilite endeksi"),
# and "endeksli" is "indexed" ("enflasyona endeksli tahvil"), not an index.
#
# K-162 (madde 2): the natural wordings of the main index count too: "BIST endeksi", "borsa
# endeksi", "genel endeks", "Borsa İstanbul endeksi", "BIST'te endeks" (a suffix after "BIST'"
# is dropped first), and in English "the index", "the market index", "the BIST index", "the
# main index". A word after the index word that makes it a product or another series ("index
# fund", "index-linked", "index futures", "the index of industrial production", "endeks
# fonu", "endeks vadeli") is not the index.
_ENDEKS = re.compile(r"(?:^| ([a-z0-9]+)) (endeks[a-z]*)(?= )")
_MAIN_INDEX_QUALIFIERS = frozenset({"piyasa", "ana", "borsa", "genel", "bist", "istanbul"})
_INDEX_EN = re.compile(r"(?:^| ([a-z0-9]+)) (index)(?= )")
_MAIN_INDEX_QUALIFIERS_EN = frozenset({"the", "market", "main", "bist", "benchmark", "istanbul"})
_NOT_THE_INDEX_AFTER = re.compile(
    r" (?:fon[a-z]*|vadeli[a-z]*|opsiyon[a-z]*|kontrat[a-z]*|sertifika[a-z]*"
    r"|funds?|linked|etfs?|futures?|options?|trackers?|tracking|products?|bonds?|investing"
    r"|investors?|providers?|of|cards?|numbers?|universe|members?|membership|inclusion"
    r"|weights?|weighting|rebalanc[a-z]*|methodology)(?= )"
)
_BIST_SUFFIX = re.compile(r" bist (?:[dt][ae](?:ki|n)?|n?[iu]n|[ea])(?= )")


def _main_index_word(
    folded: str, pattern: re.Pattern, qualifiers: frozenset[str], *, bare: bool
) -> bool:
    """``pattern`` (the index word) with an allowed word before it, or first in the question
    when ``bare``; never "endeksli" nor an index word followed by a product word."""
    for match in pattern.finditer(folded):
        word, before = match[2], match[1]
        if word.startswith("endeksli"):
            continue
        if _NOT_THE_INDEX_AFTER.match(folded, match.end()):
            continue
        if (before is None and bare) or before in qualifiers:
            return True
    return False


def _bare_main_index(folded: str) -> bool:
    folded = _BIST_SUFFIX.sub(" bist", folded)
    return _main_index_word(folded, _ENDEKS, _MAIN_INDEX_QUALIFIERS, bare=True) or _main_index_word(
        folded, _INDEX_EN, _MAIN_INDEX_QUALIFIERS_EN, bare=False
    )


def named_index(question: str) -> str | None:
    """The one index code (``snapshot.INDEX_SYMBOLS``) the question names as its subject,
    else None: by code ("XU100"), by name ("BIST 100", "bank index", "sanayi endeksi") or a
    bare Turkish "endeks" / "piyasa endeksi" / "ana endeks" / "BIST endeksi" / "borsa
    endeksi" / "genel endeks" or English "the index" / "the market index" / "the BIST index"
    (XU100, K-162).

    None when the question names two indices, an index outside the four, or a word for
    stocks anywhere ("BIST 100 hisseleri", "bank stocks in BIST 100")."""
    folded = fold_text(question)
    if _STOCK_WORDS.search(folded) or _OTHER_INDEX.search(folded):
        return None
    found = {code for code, pattern in _INDEX_NAMES if pattern.search(folded)}
    if found:
        return found.pop() if len(found) == 1 else None
    return "XU100" if _bare_main_index(folded) else None


def _index_subject(intent: Intent, question: str, codes: set[str], folded: str) -> str | None:
    """The index the question names, for an intent that may have one as its subject and a
    question that names no study stock at all (one or several: a named stock always wins)."""
    if (
        intent.sector is None
        and intent.scenario in INDEX_SUBJECT_SCENARIOS
        and not _known_named(codes, folded)
        and not _words_a_sector(folded)
    ):
        return named_index(question)
    return None


def _words_a_sector(folded: str) -> bool:
    """The question words a particular sector (K-162 fix round 1): a peer group's words
    ("steel", "banks", "çelik") or a particular word before "sector"/"sektör" ("the
    technology sector"). The question is then about that sector, never about an index; the
    words of an index name ("banka endeksi", "the industrials index") do not count, nor does
    a generic word ("which sectors", "all sectors")."""
    for _, pattern in _INDEX_NAMES:
        folded = pattern.sub(" ", folded)
    named = any(f" {word}" in folded for words in SECTOR_WORDS.values() for word in words)
    return named or _sector_word_of_question(folded) is not None


def words_a_sector(question: str) -> bool:
    """``_words_a_sector`` on the raw question (the capability map reads it)."""
    return _words_a_sector(fold_text(question))


def ground_intent(intent: Intent, question: str) -> Intent:
    """Keep only the ticker, sector and dates the question names.

    - ticker: kept when the question names it (code or company name); otherwise the one
      known stock the question names, else None.
    - sector: kept when it resolves to a peer group and the question words it or names a
      stock of that group; else None.
    - start, end, as_of: kept when the question names that date; else None, so the default
      period is built from today.
    - language: the language of the question text (``detect_language``) when it tells one,
      so a Turkish question gets a Turkish answer whatever the model labelled it.

    Every changed field is recorded in ``Intent.grounded`` as [model value, kept value]. A
    sector kept only through a named stock's group is recorded as "sector_unworded"
    [model value, model value]: kept, but not worded in the question.
    """
    folded = fold_text(question)
    codes = _written_codes(question)
    values: dict[str, str | None] = {}
    noted: dict[str, list[str | None]] = {}
    if intent.ticker is not None and not _names_ticker(codes, folded, intent.ticker):
        # A named study stock first; else, for a price, technical or calendar question,
        # the one index the question names (Part A).
        kept = _named_ticker(codes, folded) or _index_subject(intent, question, codes, folded)
        if kept != intent.ticker:
            values["ticker"] = kept
    elif intent.ticker is None and intent.scenario in _NEEDS_TICKER:
        # The model left the ticker out of a scenario that needs one: the one known stock
        # the question names (code or name) fills it; none or several leave it empty. With
        # no stock named, a price, technical or calendar question that names one index
        # ("BIST 100", "XU100", "banka endeksi") takes that index code (Part A).
        named = _named_ticker(codes, folded) or _index_subject(intent, question, codes, folded)
        if named is not None:
            values["ticker"] = named
    # A SECTOR_LAGGARD question with no stock (neither the model's nor the question's) and
    # no sector is a sector overview (Part B). So the sector the question words is read
    # first: the one peer group whose words it uses, else a sector the user named that the
    # universe lacks (kept, so the intent check says UNKNOWN_SECTOR). An invented or generic
    # sector of the model ("BIST 100", "all sectors") is dropped (Part B fix round 1).
    no_stock = (
        intent.scenario == "SECTOR_LAGGARD"
        and values.get("ticker", intent.ticker) is None
        and _named_ticker(codes, folded) is None
    )
    if intent.sector is None and no_stock:
        named_sector = _named_sector(folded) or _user_named_sector(folded, None)
        if named_sector is not None:
            values["sector"] = named_sector
    if intent.sector is not None:
        how = _sector_grounding(codes, folded, intent.sector)
        if how is None:
            values["sector"] = None
            if no_stock:
                named_sector = _named_sector(folded) or _user_named_sector(folded, intent.sector)
                if named_sector == intent.sector:
                    del values["sector"]
                elif named_sector is not None:
                    values["sector"] = named_sector
        elif how == "stock":
            noted["sector_unworded"] = [intent.sector, intent.sector]
    dates = named_dates(question)
    for key in ("start", "end", "as_of"):
        value = getattr(intent, key)
        if value is not None and value not in dates:
            values[key] = None
    language = detect_language(question)
    if language is not None and language != intent.language:
        values["language"] = language
    changed = {key: [getattr(intent, key), value] for key, value in values.items()} | noted
    if not changed:
        return intent
    return replace(intent, **values, grounded=changed)


# --- grounding of the reversal event family and direction -------------------------------
# Built from the event types ``detect_reversal_events`` supports (``REVERSAL_EVENT_TYPES``);
# MACD has no event type there, so a MACD question grounds nothing. Patterns run on the
# folded question (``fold_text``: lower-case, no Turkish diacritics, single spaces).
_LOWER_BAND = re.compile(r" (?:alt ban[dt]|lower (?:bollinger )?band)")
_UPPER_BAND = re.compile(r" (?:ust ban[dt]|upper (?:bollinger )?band)")
_MIDDLE_BAND = re.compile(r" (?:orta ban[dt]|middle (?:bollinger )?band)")
_OVERSOLD = re.compile(r" (?:asiri satim|oversold)")
_OVERBOUGHT = re.compile(r" (?:asiri alim|overbought)")
_SUPPORT = re.compile(r" (?:destek|support)")
_RESISTANCE = re.compile(r" (?:direnc|resistance)")
_BULLISH_WORDS = (
    _LOWER_BAND,
    _OVERSOLD,
    _SUPPORT,
    re.compile(r" (?:dip|dipten|dibe|dibinden|bottom|bottoms|bullish) "),
)
_BEARISH_WORDS = (
    _UPPER_BAND,
    _OVERBOUGHT,
    _RESISTANCE,
    re.compile(r" (?:tepe|tepeden|tepeye|top|tops|peak|peaks|bearish) "),
)
_FAMILY_WORDS = (
    (re.compile(r" supertrend"), ("SUPERTREND_FLIP",)),
    (re.compile(r" kama "), ("KAMA_TURN",)),
    (re.compile(r" (?:ichimoku|bulut|cloud)"), ("ICHIMOKU_BREAKOUT",)),
)


def reversal_grounding(question: str) -> tuple[tuple[str, ...] | None, str | None]:
    """The reversal event types and the direction the question names.

    Returns ``(event types, direction)``: the event types (in order of preference; the
    first is the canonical one) or ``None`` when the question names no event family, and
    ``"BULLISH"``, ``"BEARISH"`` or ``None`` (none or both named). A direction no named
    type can have (a one-sided family of the other side) is dropped, so the canonical call
    always fits. "alt bant" / "lower band" gives the lower-band touch and BULLISH.
    """
    from bist_harness.tools.events import SINGLE_DIRECTION

    folded = fold_text(question)
    bullish = any(p.search(folded) for p in _BULLISH_WORDS)
    bearish = any(p.search(folded) for p in _BEARISH_WORDS)
    direction = None if bullish == bearish else "BULLISH" if bullish else "BEARISH"
    types: list[str] = []
    bands = [
        (_LOWER_BAND, "BOLLINGER_LOWER_TOUCH"),
        (_MIDDLE_BAND, "BOLLINGER_MIDDLE_TEST"),
        (_UPPER_BAND, "BOLLINGER_UPPER_TOUCH"),
    ]
    types += [name for pattern, name in bands if pattern.search(folded)]
    if not types and " bollinger" in folded:
        types += [name for _, name in bands]
    if " rsi " in folded:
        if " 30 " in folded or _OVERSOLD.search(folded):
            types.append("RSI_LOCAL_TROUGH")
        elif " 70 " in folded or _OVERBOUGHT.search(folded):
            types.append("RSI_LOCAL_PEAK")
        else:
            types += ["RSI_LOCAL_TROUGH", "RSI_LOCAL_PEAK"]
    else:
        if _OVERSOLD.search(folded):
            types += ["RSI_LOCAL_TROUGH", "BOLLINGER_LOWER_TOUCH"]
        if _OVERBOUGHT.search(folded):
            types += ["RSI_LOCAL_PEAK", "BOLLINGER_UPPER_TOUCH"]
    types += [name for pattern, names in _FAMILY_WORDS if pattern.search(folded) for name in names]
    if _SUPPORT.search(folded) or _RESISTANCE.search(folded):
        types.append("SUPPORT_RESISTANCE_TOUCH")
    types = list(dict.fromkeys(types))
    if direction and types:
        fitting = [t for t in types if SINGLE_DIRECTION.get(t, direction) == direction]
        if fitting:
            types = fitting
        else:
            direction = None
    return (tuple(types) or None), direction


# Words that tell the language of a question typed without Turkish letters; each is
# checked on the folded question as a whole word. None of them is shared by the two
# languages ("in" and "en" are: a folded Turkish suffix, "en düşük").
_TR_WORDS = frozenset(
    "mi mu misin midir mudur musun nasil icin ile neden hangi kac arasinda arasindaki "
    "sonra once gore son var yok ve bir ne oldu olmus gibi daha hisse hissesi hisseleri "
    "hissesinin yil yilinda donem doneminde sektor sektorunde sektorundeki gunde ayda "
    "getiri getirisi fiyat fiyati".split()
)
_EN_WORDS = frozenset(
    "the is was did how what of after and its to a does has have for which over during "
    "from between were are do with since when on me my you it this about tell should will "
    "buy sell".split()
)


_TURKISH_LETTER = re.compile(r"[ıİşŞğĞüÜöÖçÇ]")


def _without_names(question: str) -> str:
    """The question without stock codes and the words of known company names written
    with Turkish letters ("Koç", "Türk", "Ereğli"), as written (case-sensitive): an
    English question may name a Turkish company."""
    text = _UPPER_TOKEN.sub(" ", question)
    words = {
        word
        for names in _company_names().values()
        for name in names
        for word in name.split()
        if _TURKISH_LETTER.search(word)
    }
    for word in sorted(words, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(word)}(?:'\w*)?(?!\w)", " ", text)
    return text


def detect_language(question: str) -> str | None:
    """``"tr"`` or ``"en"`` from the question text alone, ``None`` when nothing tells.

    Stock codes and known company names are left out first (``_without_names``). Then
    Turkish evidence (the Turkish marker words, plus every word written with a Turkish
    letter, such as an unknown company name) is weighed against the English marker
    words; the larger decides, a tie (none included) tells nothing.
    """
    text = _without_names(question)
    words = fold_text(text).split()
    turkish = sum(1 for w in words if w in _TR_WORDS)
    turkish += sum(1 for w in text.split() if _TURKISH_LETTER.search(w))
    english = sum(1 for w in words if w in _EN_WORDS)
    if turkish == english:
        return None
    return "tr" if turkish > english else "en"


def _guess_language(question: str) -> str:
    return detect_language(question) or "en"


def parse_intent(
    question: str,
    client: ChatClient,
    *,
    today: str,
    guard: bool = True,
    roles: bool = False,
) -> Intent:
    """Ask the model for a JSON intent, then ground it in the question and apply the
    code-side guard and defaults.

    A malformed answer is re-requested once; a second failure yields ``OUT_OF_SCOPE``.
    The model's fields are kept only where the question names them (``ground_intent``).
    The keyword guard runs regardless of the model's label. ``guard=False`` leaves the
    guard and the grounding out: the raw model intent of evaluation experiment A, which
    has no harness at all.
    """
    found = keyword_guard(question) if guard else None
    system = _SYSTEM_PROMPT
    if roles:  # EC-046: the Orchestrator's instruction, in the question's language
        from bist_harness.harness.roles import role_instruction

        system = f"{system}\n{role_instruction('INTENT', _guess_language(question))}"
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]
    intent: Intent | None = None
    for attempt in range(2):
        result = client.chat(messages, response_format=INTENT_SCHEMA)
        intent = _intent_from_payload(result.content)
        if intent is not None:
            break
        if attempt == 0:
            messages = [
                *messages,
                {"role": "assistant", "content": result.content},
                {
                    "role": "user",
                    "content": "That was not valid. Answer again with only the JSON object.",
                },
            ]
    if intent is not None and guard:
        intent = ground_intent(intent, question)
    if intent is None:
        intent = Intent(
            scenario=found or "OUT_OF_SCOPE",
            ticker=None,
            sector=None,
            start=None,
            end=None,
            as_of=None,
            language=_guess_language(question),
        )
    if found is not None and intent.scenario not in ("ADVICE_REQUEST", "PREDICTION_REQUEST"):
        intent = Intent(
            scenario=found,
            ticker=intent.ticker,
            sector=None,
            start=None,
            end=None,
            as_of=None,
            language=intent.language,
            grounded=intent.grounded,
        )
    if guard and intent.scenario not in ("ADVICE_REQUEST", "PREDICTION_REQUEST"):
        intent = _route_named_speech(intent, question)
    intent = _apply_default_period(intent, today)
    if guard:
        intent = _apply_relative_period(intent, question, today)
    return intent


def rescope_intent(intent: Intent, scenario: str, question: str, *, today: str) -> Intent:
    """The intent of an out-of-scope reading that asks for the system's analysis output (G-44):
    the given scenario with its default (or relative) period; ``grounded`` keeps the model's
    reading."""
    grounded = {**intent.grounded, "scenario": [intent.scenario, scenario]}
    again = replace(intent, scenario=scenario, grounded=grounded)
    again = _apply_default_period(again, today)
    return _apply_relative_period(again, question, today)


# --- relative periods ("yıllık", "son 6 ay", "last year", "2025'te") ---------------------
# Read from the folded question, only when the period is the scenario default and the question
# names no date. The window ends today (the run's ``today`` is already capped to the data end).
_NUMBER_WORDS = {
    "bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8,
    "dokuz": 9, "on": 10, "on bir": 11, "on iki": 12, "one": 1, "two": 2, "three": 3,
    "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "a": 1, "an": 1,
}  # fmt: skip
_COUNT = r"(\d{1,2}|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + ")"
_REL_COUNTED = re.compile(
    rf" (?:son|last|past|previous) {_COUNT} "
    r"(yil[a-z]*|years?|ay[a-z]*|months?|hafta[a-z]*|weeks?|gun[a-z]*|days?)(?= )"
)
_REL_YEAR = re.compile(r" (?:yillik|gecen yil|last year|past year|annual|annually) ")
_REL_YTD = re.compile(r" (?:bu yil|this year|year to date|ytd|yil basindan beri) ")
# A year is a number of four digits not glued to digits, "." or "," ("1.2000 TL").
_YEAR_TOKEN = re.compile(r"(?<![0-9.,])((?:19|20)[0-9]{2})(?![0-9]|[.,][0-9])")
# What follows a number that is an amount, a count or a date cue, not a year.
_NOT_YEAR_NEXT = frozenset(
    "tl lira try adet lot hisse sonra sonrasi oncesi once since after before usd dolar".split()
)
_CASE_WORDS = frozenset("te de da ta ten den dan tan nin nun in un".split())
_YEAR_WORD_NEXT = frozenset("yil yili yilinda yilinin yilini yilina yilindan".split())
_CASE_AFTER_YEAR = re.compile(r"['’](?:te|de|da|ta|ten|den|dan|tan|nin|nun|in|un)(?![a-z])", re.I)


def _year_tokens(question: str, today_year: int) -> list[re.Match[str]]:
    """The plausible years (2020..this year) the question writes as a number, not glued to
    digits, "." or ",", and not after a "%" ("%2025")."""
    return [
        m
        for m in _YEAR_TOKEN.finditer(question)
        if 2020 <= int(m[1]) <= today_year and question[m.start() - 1 : m.start()] != "%"
    ]


def _after_year(question: str, m: re.Match[str]) -> list[str]:
    """The folded words after a year token, without a Turkish case suffix ("2025'ten")."""
    raw = question[m.end() :]
    words = fold_text(raw).split()
    if words and _CASE_AFTER_YEAR.match(raw) and words[0] in _CASE_WORDS:
        words = words[1:]
    return words


def _year_mentions(question: str, today_year: int, *, cued: bool) -> list[int]:
    """The plausible years the question writes. ``cued`` keeps only those with a year cue: a
    Turkish case suffix ("2025'te"), "2025 yılında", or an English "in / during / for 2025".
    A year before "TL", "adet", "lot", "%"... never counts."""
    years = []
    for m in _year_tokens(question, today_year):
        after_raw = question[m.end() :]
        after = fold_text(after_raw).split()
        if after_raw.startswith("%") or (after and after[0] in _NOT_YEAR_NEXT):
            continue
        if cued:
            before = fold_text(question[: m.start()]).split()
            has_cue = (
                _CASE_AFTER_YEAR.match(after_raw)
                or (after and after[0] in _YEAR_WORD_NEXT and not after_raw.startswith("'"))
                or (before and before[-1] in ("in", "during", "for"))
            )
            if not has_cue:
                continue
        years.append(int(m[1]))
    return years


def _shift_back(end: date, *, years: int = 0, months: int = 0) -> date:
    total = end.year * 12 + (end.month - 1) - years * 12 - months
    year, month = divmod(total, 12)
    month += 1
    day = min(end.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


_SINCE_WORDS = frozenset(("beri", "itibaren"))
_AFTER_WORDS = frozenset(("sonra", "sonrasi", "sonrasinda"))
_BEFORE_WORDS = frozenset(("once", "oncesi", "oncesinde"))
_YEAR_RANGE = re.compile(
    r" (?:(?:between|from) ([0-9]{4}) (?:and|to|through) ([0-9]{4})"
    r"|([0-9]{4}) (?:(?:ile|ve|and|to) )?([0-9]{4}) (?:arasi|arasinda|arasindaki)) "
)


def _counted_window(n: int, unit: str, end: date) -> date:
    """Start of the last ``n`` units ending ``end`` (today or a year's end)."""
    if unit.startswith(("yil", "year")):
        return end - timedelta(days=365) if n == 1 else _shift_back(end, years=n)
    if unit.startswith(("ay", "month")):
        return _shift_back(end, months=n)
    if unit.startswith(("hafta", "week")):
        return end - timedelta(weeks=n)
    return end - timedelta(days=n)


def _within_year(n: int, unit: str, year: int, today: date) -> tuple[date, date] | None:
    """The final ``n`` units of ``year``, capped at today. A finished year counts calendar
    boundaries: the last 3 months of 2025 are 2025-10-01..2025-12-31, the last 5 days
    2025-12-27..2025-12-31. The running year ends today, with the usual counted window."""
    first = date(year, 1, 1)
    if first > today:
        return None
    if year >= today.year:
        return max(_counted_window(n, unit, today), first), today
    last = date(year, 12, 31)
    if unit.startswith(("yil", "year")):
        start = date(max(year - n + 1, 2000), 1, 1)
    elif unit.startswith(("ay", "month")):
        start = date(year, 13 - n, 1) if n < 12 else first
    elif unit.startswith(("hafta", "week")):
        start = last - timedelta(days=7 * n - 1)
    else:
        start = last - timedelta(days=n - 1)
    return start, last


def relative_period(question: str, today: str) -> tuple[str, str] | None:
    """The (start, end) a relative phrase or a year phrase of the question names, else None.

    Year phrases: a cued year ("2025'te", "in 2025") is that calendar year; "since 2025" /
    "2025'ten beri" runs from 1 January of it, "after 2025" / "2025'ten sonra" from 1 January
    of the next year, both to today; "before 2025" names no window; "2024 ve 2025 arası" /
    "between 2024 and 2025" is 1 January of the first to 31 December of the second; a counted
    phrase with a year ("last 3 months of 2024") is the final units of that year. Every end is
    capped at today.
    """
    folded = fold_text(question)
    end = date.fromisoformat(today)
    tokens = _year_tokens(question, end.year)
    for m in tokens:  # since / after / before a year
        words = _after_year(question, m)
        nxt = words[0] if words else ""
        prev = (fold_text(question[: m.start()]).split() or [""])[-1]
        year = int(m[1])
        if nxt in _BEFORE_WORDS or prev == "before":
            return None
        if nxt in _SINCE_WORDS or prev == "since":
            start = date(year, 1, 1)
        elif nxt in _AFTER_WORDS or prev == "after":
            start = date(year + 1, 1, 1)
        else:
            continue
        return (start.isoformat(), end.isoformat()) if start <= end else None
    valid = {int(m[1]) for m in tokens}
    ranged = _YEAR_RANGE.search(folded)
    if ranged:
        y1, y2 = (int(g) for g in ranged.groups() if g)
        if y1 in valid and y2 in valid and y1 <= y2:
            return date(y1, 1, 1).isoformat(), min(date(y2, 12, 31), end).isoformat()
    mentioned = sorted(set(_year_mentions(question, end.year, cued=False)))
    counted = _REL_COUNTED.search(folded)
    if counted:
        raw, unit = counted.groups()
        n = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
        if n < 1:
            return None
        if mentioned:
            if len(mentioned) > 1:
                return None
            window = _within_year(n, unit, mentioned[0], end)
            return (window[0].isoformat(), window[1].isoformat()) if window else None
        return _counted_window(n, unit, end).isoformat(), end.isoformat()
    window_start = None
    if _REL_YEAR.search(folded):
        window_start = end - timedelta(days=365)
    elif _REL_YTD.search(folded):
        window_start = date(end.year, 1, 1)
    if window_start is not None:
        return None if mentioned else (window_start.isoformat(), end.isoformat())
    years = sorted(set(_year_mentions(question, end.year, cued=True)))
    if years:
        return date(years[0], 1, 1).isoformat(), min(date(years[-1], 12, 31), end).isoformat()
    return None


def _apply_relative_period(intent: Intent, question: str, today: str) -> Intent:
    """Replace a defaulted period with the relative window the question names.

    Skipped when the question writes dates (they win) or the period was not defaulted. The
    new period counts as explicit; ``grounded["period"]`` holds [model [start, end] or None,
    new [start, end]].
    """
    if not intent.defaulted_period or intent.defaulted_bound or not _valid_date(today):
        return intent
    if named_dates_in_order(question):
        return intent
    window = relative_period(question, today)
    if window is None:
        return intent
    # The model's own bounds, when grounding dropped them (else it gave none).
    given = [intent.grounded.get(key, [None])[0] for key in ("start", "end")]
    model = given if any(given) else None
    grounded = {**intent.grounded, "period": [model, list(window)]}
    return replace(
        intent,
        start=window[0],
        end=window[1],
        defaulted_period=False,
        defaulted_bound=None,
        grounded=grounded,
    )


def _route_named_speech(intent: Intent, question: str) -> Intent:
    """A question that names an approved speech source is a NEWS_CONTEXT question (K-109).

    The machine then adds ``get_speech_features`` for each named source. The model's
    scenario is kept in ``Intent.grounded`` as [model value, "NEWS_CONTEXT"].
    """
    from bist_harness.speech.grounding import speech_sources_named

    if intent.scenario == "NEWS_CONTEXT" or not speech_sources_named(question):
        return intent
    grounded = {**intent.grounded, "scenario": [intent.scenario, "NEWS_CONTEXT"]}
    return replace(intent, scenario="NEWS_CONTEXT", grounded=grounded)


# --- code-side checks ------------------------------------------------------------------
def _sector_known(sector: str) -> bool:
    """A sector name the state machine can resolve: a universe sector label, a peer-group
    name or one part of either (``peers.sector_group``, shared with the machine)."""
    return peers.sector_group(sector) is not None


def check_intent(intent: Intent, *, today: str, question: str = "") -> str | None:
    """Return an error code for an unusable intent, or None when analysis may start.

    Guarded scenarios (advice, prediction, out of scope) are not errors here; the state
    machine answers them without starting an analysis.
    """
    if intent.scenario in GUARDED_SCENARIOS:
        return None
    # An index code is a subject only where the tools work on one price series (Part A).
    index_subject = snapshot.is_index(intent.ticker) and intent.scenario in INDEX_SUBJECT_SCENARIOS
    if intent.ticker is not None and not is_in_universe(intent.ticker) and not index_subject:
        return "UNKNOWN_TICKER"
    if intent.ticker is None and intent.scenario in _NEEDS_TICKER and intent.sector is None:
        return "MISSING_TICKER"
    # A sector question with neither a stock nor a sector is a sector overview (30 Nov
    # design, Part B: every sector ranked against XU100); a named sector must be known.
    if intent.sector is not None and not _sector_known(intent.sector):
        return "UNKNOWN_SECTOR"
    given = [d for d in (intent.start, intent.end, intent.as_of) if d is not None]
    if any(not _valid_date(d) for d in given):
        return "INVALID_DATE"
    if any(d > today for d in given):
        return "FUTURE_DATE"
    # A date the question names counts even when the model returned none (the default period
    # then hides it). In-order dates count a period by its first day and drop a bare year
    # (it names no day), so "March 2026" is read as 2026-03-01.
    if any(d > today for d in named_dates_in_order(question)):
        return "FUTURE_DATE"
    # The model may silently reorder a reversed range; the question still shows the order.
    if intent.start and intent.end and written_range_reversed(question):
        return "INVALID_DATE_RANGE"
    if intent.start and intent.end and intent.start > intent.end:
        return "INVALID_DATE_RANGE"
    return None

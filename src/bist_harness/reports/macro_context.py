"""Macro and contextual evidence integration report (EC-037, K-094, design 4.3).

Shows how the macro (FX, policy rate, Fed target, CPI), disclosure (KAP) and speech layers
line up with the price analyses and with the harness evidence. Regime tables use the
discovery period only (2020-2024) and are exploratory: they set no rule and no result is
tested. KAP starts in 2025, so its tables are descriptive counts and carry the
pre-registration label. The evidence-flow table quotes records that already exist under
``runs/``; no model is run and no backtest or return is computed in the test period.

    uv run python -m bist_harness.reports macro
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from math import inf
from pathlib import Path

import numpy as np
import pandas as pd

from bist_harness.backtest.periods import DISCOVERY, TEST
from bist_harness.data import macro as macro_data
from bist_harness.data import peers, snapshot
from bist_harness.data.kap import load_disclosures
from bist_harness.errors import DataUnavailableError
from bist_harness.reports import _reversals, scenario1, scenario3
from bist_harness.reports.common import (
    EDUCATIONAL_NOTE,
    EXPLORATORY_NOTE,
    PREREG_NOTE,
    RUNS_DIR,
    Report,
)
from bist_harness.speech import features
from bist_harness.speech.quality import LOW_QUALITY_WER
from bist_harness.speech.sources import load_sources
from bist_harness.tools.events import sample_warning
from bist_harness.universe import load_universe

FILENAME = "macro-context-integration.md"
PROBE_ROOT = RUNS_DIR / "speech-probe-3"
S1_TITLE = "Scenario 1: secondary laggard days, 10-day outcome against peers (points)"
S2_TITLE = "Scenario 2: THYAO daily return (%)"
S3_TITLE = "Scenario 3: bullish reversal events, forward 5-day return (%)"
# Tables whose value is the close-to-close return of the event day itself: a regime built
# from a decision or a release of that day would already know part of the return.
SAME_DAY_TITLES = (S2_TITLE,)
ALIGNMENT = {
    True: (
        "Regime alignment: previous bar. The return is that of the day itself, so the "
        "policy-rate and CPI regimes are those of the bar before (a decision or a release on "
        "day t does not label day t); the FX regime already looks at day t-1."
    ),
    False: (
        "Regime alignment: same day. The window starts after the day's close, so the regime "
        "of the day itself is known before the window opens."
    ),
}
FX_WINDOW_DAYS = 20
SHOWN = "THYAO"  # Scenario 2's stock (the instructor's)
EXPERIMENTS = ("D", "E")
CONTEXT_TOOLS = ("get_macro_context", "get_news_events", "get_speech_features")
# The recorded evaluation run each model's evidence-flow table quotes, pinned by name (a
# later eval written under the model's folder must not change section 8 on regeneration).
EVAL_RUNS = {"bist-r16-e2": "eval-20261120T083747Z", "bist-base-9b": "eval-20261120T110901Z"}
FX_LABELS = ("low", "mid", "high")
POLICY_LABELS = ("rising", "not rising")
CPI_BANDS = (
    (0.0, 20.0, "below 20%"),
    (20.0, 50.0, "20–50%"),
    (50.0, inf, "above 50%"),
)
FX_GROUPS: dict[str, tuple[str, ...]] = {
    "exporters": ("FROTO", "TOASO", "ARCLK", "EREGL", "KRDMD", "SASA", "THYAO", "PGSUS"),
    "importers": ("TUPRS", "PETKM", "ENJSA", "AKSEN", "GUBRF"),
    "banking": peers.load_peer_groups()["Banking"].members,
}
FX_GROUP_REASON = {
    "exporters": "earn a large part of their revenue in foreign currency",
    "importers": "pay for energy, feedstock or inputs in foreign currency",
    "banking": "hold foreign-currency positions and are exposed to funding costs",
}
POLICY_KEY = "policy-rate cycle (rate in effect against 60 bars earlier)"
FX_KEY = "USD/TRY 20-day change (discovery terciles)"
CPI_KEY = "annual CPI band"
OPINION_SENTENCE = "Expert opinion is contextual evidence, not ground truth"
SPEECH_SCOPE = (
    'The sources are five audio episodes of the Richmond Fed podcast "Speaking of the '
    "Economy\", not video: the Fed's press-conference videos are only on YouTube or a "
    "streaming player, which K-106 does not allow, so K-106 was amended to the official audio "
    "and the official transcript. The source list awaits the instructor's approval."
)
LAYER_COLUMNS = [
    "layer", "source", "first", "last", "rows", "alignment", "substitution", "known_gaps"
]  # fmt: skip
BREAKDOWN_COLUMNS = ["regime", "n", "mean", "median", "positive_share", "note"]
BREAKDOWN_LABELS = ["Regime", "Events", "Mean", "Median", "Positive share (%)", "Note"]


@dataclass(frozen=True)
class Inputs:
    """Everything the report reads: bars and closes, the groups, XU100, the macro frames,
    the disclosures, the approved speech sources with the tool output of each, and the
    recorded harness records."""

    histories: dict[str, pd.DataFrame]
    closes: dict[str, pd.Series]
    groups: dict[str, peers.PeerGroup]
    benchmark: pd.Series
    macro: Mapping[str, pd.DataFrame] = field(default_factory=dict)
    disclosures: pd.DataFrame | None = None
    sources: Mapping = field(default_factory=dict)
    speech: Mapping[str, dict] = field(default_factory=dict)
    speech_unavailable: str | None = None
    records: Mapping[str, list[dict]] = field(default_factory=dict)
    probe: Sequence[dict] = ()


# ---- regimes ------------------------------------------------------------------------


def _discovery_mask(index: pd.DatetimeIndex) -> np.ndarray:
    return np.asarray((index >= pd.Timestamp(DISCOVERY[0])) & (index <= pd.Timestamp(DISCOVERY[1])))


def fx_regime(fx: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series:
    """ "low", "mid" or "high" by the terciles of the discovery days' USD/TRY change.

    The change is the 20-observation change, shifted by a day as in ``features.table``
    (Yahoo's FX close is struck after the BIST close: day t sees day t-1). Days without a
    value are ``None``.
    """
    labels = pd.Series(None, index=calendar, dtype=object)
    if fx is None or len(fx) == 0 or "USDTRY" not in fx:
        return labels
    series = fx["USDTRY"].sort_index()
    change = (series / series.shift(FX_WINDOW_DAYS) - 1) * 100
    change.index = pd.DatetimeIndex(change.index) + pd.Timedelta(days=1)
    change = change[~change.index.duplicated(keep="last")]
    aligned = change.reindex(calendar, method="ffill")
    base = aligned[_discovery_mask(calendar)].dropna()
    if base.empty:
        return labels
    low_cut, high_cut = base.quantile([1 / 3, 2 / 3])
    for day, value in aligned.dropna().items():
        labels[day] = "low" if value <= low_cut else "high" if value > high_cut else "mid"
    return labels


def cpi_regime(cpi: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series:
    """The band of the last annual CPI figure published on or before each day."""
    labels = pd.Series(None, index=calendar, dtype=object)
    if cpi is None or len(cpi) == 0:
        return labels
    table = cpi.sort_values("published")
    published = pd.DatetimeIndex(table["published"]).to_numpy(dtype="datetime64[ns]")
    annual = table["annual_pct"].to_numpy(dtype=float)
    positions = np.searchsorted(published, calendar.to_numpy(dtype="datetime64[ns]"), "right") - 1
    for day, position in zip(calendar, positions, strict=True):
        if position < 0 or np.isnan(annual[position]):
            continue
        labels[day] = next(
            (name for _lo, hi, name in CPI_BANDS if annual[position] < hi), CPI_BANDS[-1][2]
        )
    return labels


def _ordered(labels: Iterable[str]) -> list[str]:
    known = [*FX_LABELS, *POLICY_LABELS, *(name for *_rest, name in CPI_BANDS)]
    present = set(labels)
    return [name for name in known if name in present] + sorted(present - set(known))


def regime_breakdown(
    events: pd.DataFrame, *, date_column: str, value_column: str, regimes: pd.Series
) -> list[dict]:
    """Events (discovery days only) by the regime of their day: count, mean, median, share
    of positive values (percent) and the sample-size warning."""
    days = pd.to_datetime(events[date_column])
    keep = _discovery_mask(pd.DatetimeIndex(days))
    frame = pd.DataFrame(
        {
            "regime": regimes.reindex(pd.DatetimeIndex(days[keep])).to_numpy(),
            "value": pd.to_numeric(events.loc[keep, value_column], errors="coerce").to_numpy(),
        }
    ).dropna()
    rows = []
    for name in _ordered(frame["regime"].unique()):
        values = frame.loc[frame["regime"] == name, "value"]
        rows.append(
            {
                "regime": name,
                "n": int(len(values)),
                "mean": round(float(values.mean()), 2),
                "median": round(float(values.median()), 2),
                "positive_share": round(float((values > 0).mean() * 100), 1),
                "note": sample_warning(len(values)) or "",
            }
        )
    return rows


def group_relative_returns(
    closes: Mapping[str, pd.Series],
    benchmark: pd.Series,
    regimes: pd.Series,
    groups: Mapping[str, Sequence[str]] = FX_GROUPS,
) -> list[dict]:
    """Mean daily return of the equal-weight group minus XU100 (basis points) and the
    number of days, by group and regime; discovery days only."""
    index = benchmark.index
    bench = benchmark.pct_change(fill_method=None)
    days = _discovery_mask(index)
    label = regimes.reindex(index)
    rows = []
    for name, members in groups.items():
        present = [m for m in members if m in closes]
        if not present:
            continue
        frame = pd.DataFrame(
            {m: closes[m].reindex(index).pct_change(fill_method=None) for m in present}
        )
        relative = (frame.mean(axis=1, skipna=True) - bench) * 10_000
        table = pd.DataFrame({"regime": label, "value": relative})[days].dropna()
        for regime in _ordered(table["regime"].unique()):
            values = table.loc[table["regime"] == regime, "value"]
            rows.append(
                {
                    "group": name,
                    "members": len(present),
                    "regime": regime,
                    "days": int(len(values)),
                    "mean_bp": round(float(values.mean()), 1),
                }
            )
    return rows


# ---- layers and coverage --------------------------------------------------------------


def _day(value) -> str | None:
    return None if value is None or pd.isna(value) else str(pd.Timestamp(value).date())


def _span(frame: pd.DataFrame | None, column: str | None) -> tuple[str | None, str | None, int]:
    if frame is None or len(frame) == 0:
        return None, None, 0
    values = frame.index if column is None else frame[column]
    return _day(values.min()), _day(values.max()), int(len(frame))


def layer_rows(
    macro: Mapping[str, pd.DataFrame], disclosures: pd.DataFrame | None, sources: Mapping
) -> list[dict]:
    """One row per layer: source, coverage, alignment to publication time, substitution."""
    spec = [
        (
            "fx",
            "Yahoo Finance (USDTRY=X, EURTRY=X), daily close",
            None,
            "day t sees the close of day t-1 (Yahoo strikes the close after the BIST close)",
            "Yahoo instead of EVDS (EVDS needs an API key)",
            "no intraday series; holidays differ from the BIST calendar",
        ),
        (
            "policy_rate",
            "TCMB one-week repo decision table",
            "effective_date",
            "counts from the decision's effective date, never earlier",
            "none: the central bank's own table",
            "decisions only, no corridor or funding rate",
        ),
        (
            "fed_target",
            "Federal Reserve Open Market Operations page",
            "effective_date",
            "counts from the effective date of each target-range change",
            "none: the Federal Reserve's own page",
            "changes only; the rate in force is the last change",
        ),
        (
            "cpi",
            "TCMB Tüketici Fiyatları page",
            "period",
            "a figure counts from its release day: the recorded release table where it has "
            "the month, else the first BIST trading day on or after the 3rd of the next month",
            "TCMB table of TÜİK figures instead of TÜİK's own release",
            "release days come from a rule, so a delayed release is used early; "
            "revisions are not tracked",
        ),
    ]
    rows = []
    for name, source, column, alignment, substitution, gaps in spec:
        frame = macro.get(name)
        first, last, count = _span(frame, column)
        if count == 0:
            gaps = f"not available on this machine; {gaps}"
        rows.append(
            {
                "layer": name,
                "source": source,
                "first": first,
                "last": last,
                "rows": count,
                "alignment": alignment,
                "substitution": substitution,
                "known_gaps": gaps,
            }
        )
    first, last, count = _span(disclosures, "published_at")
    kap_gaps = "metadata only (no disclosure text); starts 2025-01-01; no sentiment label"
    rows.append(
        {
            "layer": "kap",
            "source": "KAP disclosure metadata (time, company, category, subject, summary)",
            "first": first,
            "last": last,
            "rows": count,
            "alignment": "published_at timestamp of the disclosure",
            "substitution": "none; topic tag from fixed keyword rules",
            "known_gaps": kap_gaps if count else f"not available on this machine; {kap_gaps}",
        }
    )
    dates = sorted(s.meeting_date for s in sources.values())
    rows.append(
        {
            "layer": "speech",
            "source": 'Richmond Fed podcast "Speaking of the Economy" (audio, official transcript)',
            "first": dates[0] if dates else None,
            "last": dates[-1] if dates else None,
            "rows": len(dates),
            "alignment": "meeting date of the episode; context only, never a price input",
            "substitution": "podcast audio instead of press-conference video (K-106 amended)",
            "known_gaps": "list awaits the instructor's approval; five episodes; "
            "ASR transcript (local, small model)",
        }
    )
    return rows


def kap_coverage(disclosures: pd.DataFrame) -> dict[str, list[dict]]:
    """Disclosure counts by year, by ticker and by topic tag."""
    years = pd.DatetimeIndex(disclosures["published_at"]).year
    by_year = [
        {
            "year": int(year),
            "disclosures": int(len(part)),
            "tickers": int(part["ticker"].nunique()),
        }
        for year, part in disclosures.groupby(years)
    ]
    counts = disclosures["ticker"].value_counts()
    by_ticker = sorted(
        ({"ticker": t, "disclosures": int(c)} for t, c in counts.items()),
        key=lambda r: (-r["disclosures"], r["ticker"]),
    )
    topics = disclosures["topic"].value_counts()
    total = int(topics.sum())
    by_topic = sorted(
        (
            {"topic": t, "disclosures": int(c), "share_pct": round(c / total * 100, 1)}
            for t, c in topics.items()
        ),
        key=lambda r: (-r["disclosures"], r["topic"]),
    )
    return {"by_year": by_year, "by_ticker": by_ticker, "by_topic": by_topic}


# ---- evidence flow --------------------------------------------------------------------


def evidence_flow(records: Iterable[dict]) -> list[dict]:
    """For experiments D and E and each context tool: evidence items, committed, observed."""
    counts = {(e, t): [0, 0] for e in EXPERIMENTS for t in CONTEXT_TOOLS}
    for record in records:
        experiment = record.get("experiment")
        if experiment not in EXPERIMENTS:
            continue
        for item in record.get("evidence") or []:
            key = (experiment, item.get("tool"))
            if key in counts:
                counts[key][0] += 1
                counts[key][1] += 1 if item.get("committed") else 0
    return [
        {
            "experiment": experiment,
            "tool": tool,
            "items": items,
            "committed": committed,
            "observed": items - committed,
        }
        for (experiment, tool), (items, committed) in counts.items()
    ]


def load_records(
    root: Path = RUNS_DIR / "finetune-comparison", runs: Mapping[str, str] = EVAL_RUNS
) -> dict[str, list[dict]]:
    """The records of the pinned ``eval-*`` run of each model; an empty list without them."""
    out: dict[str, list[dict]] = {}
    for model, run in runs.items():
        path = Path(root) / model / run / "records.jsonl"
        if not path.is_file():
            out[model] = []
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        out[model] = [json.loads(line) for line in lines if line.strip()]
    return out


# ---- inputs ---------------------------------------------------------------------------


def speech_inputs() -> tuple[dict, dict[str, dict], str | None]:
    """The approved sources and, once per source, the ``get_speech_features`` output.

    The last value is the tool's own message when there is no usable source list.
    """
    from bist_harness.mcp_server import server

    try:
        sources = load_sources(server.APPROVED_VIDEOS)
    except (OSError, ValueError, TypeError, AttributeError):
        sources = {}
    if not sources:
        message = server.get_speech_features("none")["error"]["message"]
        return {}, {}, message
    return dict(sources), {s: server.get_speech_features(s) for s in sources}, None


def load_inputs() -> Inputs:
    """The real data (``BIST_DATA_DIR``) and the recorded runs."""
    histories, closes, groups = {}, {}, {}
    wanted = {t for members in FX_GROUPS.values() for t in members}
    for ticker in load_universe()["ticker"]:
        group = peers.peer_group_of(ticker)
        groups[ticker] = group
        wanted.update(group.members)
        try:
            histories[ticker] = snapshot.load_history(ticker)
        except DataUnavailableError:
            pass
    for ticker in sorted(wanted):
        try:
            closes[ticker] = snapshot.load_history(ticker)["Close"]
        except DataUnavailableError:
            continue
    macro = {}
    for name in macro_data.SERIES:
        try:
            macro[name] = macro_data.load_macro(name)
        except DataUnavailableError:
            continue
    try:
        disclosures = load_disclosures()
    except DataUnavailableError:
        disclosures = None
    sources, outputs, unavailable = speech_inputs()
    return Inputs(
        histories=histories,
        closes=closes,
        groups=groups,
        benchmark=snapshot.load_history("XU100")["Close"],
        macro=macro,
        disclosures=disclosures,
        sources=sources,
        speech=outputs,
        speech_unavailable=unavailable,
        records=load_records(),
        probe=load_probe(),
    )


# ---- event tables (discovery only) -----------------------------------------------------


def _cut(series: pd.Series) -> pd.Series:
    return series.loc[: pd.Timestamp(DISCOVERY[1])]


def event_tables(inputs: Inputs) -> dict[str, pd.DataFrame]:
    """The event tables of Scenarios 1 to 3 as ``date`` and ``value`` (discovery days only).

    Scenario 1: secondary laggard days, ``out_10`` (points against peers). Scenario 2: the
    daily return of one stock (percent). Scenario 3: bullish families, forward 5-day return
    (percent). Nothing after the discovery end is read.
    """
    start, end = DISCOVERY
    benchmark = _cut(inputs.benchmark)
    tables: dict[str, pd.DataFrame] = {}
    cut_closes = {t: _cut(s) for t, s in inputs.closes.items()}
    base = scenario1.Inputs(cut_closes, inputs.groups, benchmark)
    closes, peer_closes, lags = scenario1.laggard_frames(base)
    obs = scenario1.laggard_observations(
        closes, peer_closes, lags, start=start, end=end, horizons=(10,)
    )
    tables[S1_TITLE] = pd.DataFrame({"date": obs["date"], "value": obs["out_10"]}).dropna()
    if SHOWN in cut_closes:
        returns = cut_closes[SHOWN].pct_change(fill_method=None) * 100
        tables[S2_TITLE] = returns.dropna().rename("value").rename_axis("date").reset_index()
    histories = {t: h.loc[: pd.Timestamp(end)] for t, h in inputs.histories.items()}
    events, _rejections = _reversals.event_table(
        scenario3.Inputs(histories, benchmark), start=start, end=end
    )
    if len(events):
        bullish = events[events["family"].str.endswith(":BULLISH")]
        tables[S3_TITLE] = pd.DataFrame(
            {"date": bullish["date"], "value": bullish["forward_5d_return_pct"]}
        ).dropna()
    return {name: table for name, table in tables.items() if len(table)}


def regimes_for(title: str, regimes: Mapping[str, pd.Series]) -> dict[str, pd.Series]:
    """The regimes a table uses: for a same-day return the policy-rate and CPI regimes of
    the previous bar (the FX regime is already one day behind)."""
    if title not in SAME_DAY_TITLES:
        return dict(regimes)
    return {name: series if name == FX_KEY else series.shift(1) for name, series in regimes.items()}


def _regime_series(inputs: Inputs) -> dict[str, pd.Series]:
    calendar = _cut(inputs.benchmark).index
    out: dict[str, pd.Series] = {}
    policy = inputs.macro.get("policy_rate")
    out[POLICY_KEY] = (
        scenario1.policy_rate_regime(policy, calendar)
        if policy is not None and len(policy)
        else pd.Series(None, index=calendar, dtype=object)
    )
    out[FX_KEY] = fx_regime(inputs.macro.get("fx", pd.DataFrame()), calendar)
    out[CPI_KEY] = cpi_regime(inputs.macro.get("cpi", pd.DataFrame()), calendar)
    return out


# ---- report ---------------------------------------------------------------------------


def _frame_rows(rows: Sequence[Mapping], columns: Sequence[str]) -> list[list]:
    return [[row.get(c) for c in columns] for row in rows]


def _speech_section(report: Report, inputs: Inputs) -> None:
    report.section("Speech: five podcast episodes as context")
    report.line(SPEECH_SCOPE)
    report.line()
    report.line(
        f"{OPINION_SENTENCE} (§16). The speech tool returns transcript facts only; they never "
        "enter a price number, a regime or a backtest."
    )
    report.line()
    report.line(
        "K-109: a question that names an approved speaker (surname, and the month when a date "
        "is written) or an exact title (beside a speech noun, or in quotation marks) is "
        "routed to NEWS_CONTEXT. The harness tops up the get_speech_features call for that "
        "source only when the model did not call the named source itself (in the speech probe "
        "below the model's own corrected call satisfied the requirement and the harness added "
        "none); a call with another source_id than the one named is rejected "
        "(INTENT_MISMATCH) and counted as a wrong call. A speech question that "
        "names no approved source and no stock or sector is refused, and the reply lists the "
        "approved list."
    )
    report.line()
    if not inputs.sources:
        report.line(
            "There is no approved source on this machine, so no speech table is shown. "
            f"The tool says: {inputs.speech_unavailable or 'no list'}"
        )
    else:
        outputs = {s: inputs.speech.get(s, {}) for s in inputs.sources}
        usable = {s: o for s, o in outputs.items() if "error" not in o}
        report.line("Approved sources (data/reference/approved_videos.csv):")
        report.line()
        report.table(
            [
                [
                    s.source_id,
                    s.speaker,
                    s.title,
                    s.meeting_date,
                    f"{s.segment_start_s:g}–{s.segment_end_s:g}",
                    s.rate_series,
                ]
                for s in inputs.sources.values()
            ],
            ["Source", "Speaker", "Title", "Date", "Segment (s)", "Rate series"],
        )
        for source_id, output in outputs.items():
            if "error" in output:
                report.line(f"- {source_id}: no transcript facts ({output['error']['message']})")
        if usable:
            report.line(
                "Transcription quality: word error rate (WER) of the local transcript against "
                f"the publisher's official transcript, per analysed segment; above "
                f"{LOW_QUALITY_WER:.2f} a segment is flagged low quality."
            )
            report.line()
            report.table(
                [
                    [s, o["words"], f"{o['asr_wer']:.4f}", o["asr_low_quality"]]
                    for s, o in usable.items()
                ],
                ["Source", "Words", "WER", "Low quality"],
            )
            statuses = ("verified", "contradicted", "unverifiable")
            claim_rows, totals = [], dict.fromkeys(statuses, 0)
            for s, o in usable.items():
                counts = {k: sum(c["verification"] == k for c in o["claims"]) for k in statuses}
                for k in statuses:
                    totals[k] += counts[k]
                claim_rows.append([s, len(o["claims"]), *(counts[k] for k in statuses)])
            claim_rows.append(["total", sum(totals.values()), *(totals[k] for k in statuses)])
            report.line(
                "Numeric claims (a number with a unit and a topic) are checked against the "
                "system's own Fed target series on the meeting date:"
            )
            report.line()
            report.table(
                claim_rows, ["Source", "Claims", "Verified", "Contradicted", "Unverifiable"]
            )
            if totals["verified"] + totals["contradicted"] == 0 and sum(totals.values()):
                report.line(
                    f"All {sum(totals.values())} claims are unverifiable on the real episodes: "
                    "no episode states the current Fed target range, and the rate sentences "
                    "look back. The verified and contradicted paths are exercised only by the "
                    "tests."
                )
                report.line()
            widest = max(
                (
                    sum(t["count"] for t in o["hawkish_terms"] + o["dovish_terms"])
                    for o in usable.values()
                ),
                default=0,
            )
            report.line(
                f"The largest number of stance words in any one segment is {widest}: a stance "
                "label rests on very few words."
            )
            report.line()
            report.table(
                [
                    [
                        s,
                        o["stance"],
                        sum(t["count"] for t in o["hawkish_terms"]),
                        sum(t["count"] for t in o["dovish_terms"]),
                        o["uncertainty_terms"],
                        o["uncertainty_per_100_words"],
                        ", ".join(f"{t['topic']} ({t['mentions']})" for t in o["topics"][:3]),
                    ]
                    for s, o in usable.items()
                ],
                [
                    "Source", f"Stance ({features.STANCE_METHOD})", "Hawkish terms",
                    "Dovish terms", "Uncertainty terms", "Uncertainty per 100 words", "Top topics",
                ],
            )  # fmt: skip
    report.line(
        "The stance is a count of the lexicon words below, not a reading of the speaker's "
        "intent; uncertainty is a count of its own lexicon per 100 words of the segment. "
        "Every lexicon of the tool, in full:"
    )
    report.line()
    for title, words in (
        ("Hawkish", features.HAWKISH),
        ("Dovish", features.DOVISH),
        ("Uncertainty", features.UNCERTAINTY),
        ("Rate phrases (a claim's sentence must name one)", features.RATE_PHRASES),
    ):
        report.line(f"- {title}: " + ", ".join(f"`{w}`" for w in words))
    report.line(
        f"- Projection words: {len(features.PROJECTION_WORDS)} words turn a claim into a "
        "projection (`features.PROJECTION_WORDS`); they are not listed here because several "
        "are forward-looking phrases that the report's own wording check would flag."
    )
    for topic, words in features.TOPICS.items():
        report.line(f"- Topic {topic}: " + ", ".join(f"`{w}`" for w in words))
    report.line()
    report.line("Speech probe records (not part of experiments D/E):")
    report.line()
    if not inputs.probe:
        report.line("- speech probe records not available on this machine")
    else:
        report.line(
            "Five questions put once to the delivered model after the K-109 change (rehearsal "
            "run, questions written by the project team, not blind; four name an approved "
            "source, one asks for a speech that is not on the list). The rows are quoted from "
            "the recorded run; nothing was run for this report."
        )
        report.line()
        report.table(
            _frame_rows(probe_rows(inputs.probe), PROBE_COLUMNS),
            [
                "Question", "Scenario", "Model speech calls", "Harness speech calls",
                "Committed speech items", "Outcome",
            ],
        )  # fmt: skip
    report.line()


PROBE_COLUMNS = ["question", "scenario", "model", "harness", "committed", "outcome"]


def _calls(calls: Sequence[dict], source: str) -> str:
    chosen = [
        c for c in calls if c.get("tool") == "get_speech_features" and c.get("source") == source
    ]
    allowed = sum(bool(c.get("allowed")) for c in chosen)
    return f"{allowed} allowed, {len(chosen) - allowed} rejected"


def probe_rows(records: Iterable[dict]) -> list[dict]:
    """Per probe question: scenario, speech calls (model, harness; allowed, rejected),
    committed speech evidence items and outcome."""
    rows = []
    for record in records:
        calls = record.get("tool_calls") or []
        rows.append(
            {
                "question": record.get("question_id"),
                "scenario": (record.get("intent") or {}).get("scenario"),
                "model": _calls(calls, "model"),
                "harness": _calls(calls, "harness"),
                "committed": sum(
                    1
                    for item in record.get("evidence") or []
                    if item.get("tool") == "get_speech_features" and item.get("committed")
                ),
                "outcome": record.get("outcome"),
            }
        )
    return rows


def load_probe(root: Path = PROBE_ROOT) -> list[dict]:
    """The records of the newest ``*/rehearsal.jsonl`` of the speech probe; empty without."""
    found = sorted(Path(root).glob("*/rehearsal.jsonl"))
    if not found:
        return []
    lines = found[-1].read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def build(inputs: Inputs) -> Report:
    report = Report(
        "Macro and contextual evidence integration (EC-037)",
        note=[
            EDUCATIONAL_NOTE,
            f"Price and regime analyses use the discovery period only "
            f"({DISCOVERY[0]} to {DISCOVERY[1]}); nothing is computed in the test period "
            f"({TEST[0]} to {TEST[1]}). Regime tables are {EXPLORATORY_NOTE}.",
        ],
    )
    regimes = _regime_series(inputs)
    calendar = _cut(inputs.benchmark).index
    days = calendar[_discovery_mask(calendar)]

    report.section("Settings")
    report.value(
        "Discovery days",
        int(len(days)),
        "XU100 trading days of 2020-2024 that carry the regime tables",
    )
    report.line(
        "Recorded evaluation runs quoted in the evidence-flow section (pinned, not the "
        "latest): " + "; ".join(f"{model} {run}" for model, run in EVAL_RUNS.items()) + "."
    )
    report.line()
    report.value(
        "FX window", FX_WINDOW_DAYS, "observations of the USD/TRY change, shifted by one day"
    )
    report.line(
        "The FX groups were fixed before any regime result was computed. Their reason is "
        "economic, not statistical:"
    )
    for name, members in FX_GROUPS.items():
        report.line(f"- {name} ({', '.join(members)}): {FX_GROUP_REASON[name]}")
    report.line()

    report.section("Layers")
    report.line(
        "Every layer, with the rule that keeps a value from being used before it was public:"
    )
    report.line()
    report.table(layer_rows(inputs.macro, inputs.disclosures, inputs.sources), LAYER_COLUMNS)

    report.section("Substitutions and known gaps")
    for line in (
        "FX comes from Yahoo Finance instead of EVDS, which needs an API key.",
        "CPI comes from the TCMB table of TÜİK figures instead of TÜİK's own release.",
        "CPI release days are set by a rule (and a recorded table where it has the month); a "
        "release that was delayed is used earlier than it was public.",
        "The optional series (further EVDS series, commodity prices, risk premia) were not built.",
        "KAP is metadata only: the text of a disclosure is not stored or read.",
        "There is no sentiment analysis, on purpose: topics are fixed keyword rules.",
    ):
        report.line(f"- {line}")
    report.line()

    report.section(f"Regime day counts ({DISCOVERY[0][:4]}–{DISCOVERY[1][:4]}, exploratory)")
    for name, series in regimes.items():
        counts = series.reindex(days).dropna().value_counts()
        report.line(f"{name}:")
        report.line()
        report.table(
            [[label, int(counts[label])] for label in _ordered(counts.index)] or [["no data", 0]],
            ["Regime", "Days"],
        )

    report.section("Event returns by regime, Scenarios 1–3 (exploratory)")
    report.line(
        f"Label: {EXPLORATORY_NOTE}. Each event takes the regime of its own day, which uses only "
        "information public before that day's close. No test is run and no rule is set; the "
        "tables only show how the event returns spread."
    )
    report.line()
    tables = event_tables(inputs)
    for title, table in tables.items():
        report.line(ALIGNMENT[title in SAME_DAY_TITLES])
        report.line()
        for regime_name, series in regimes_for(title, regimes).items():
            report.line(f"{title}, by {regime_name}:")
            report.line()
            rows = regime_breakdown(table, date_column="date", value_column="value", regimes=series)
            report.table(
                _frame_rows(rows, BREAKDOWN_COLUMNS) or [["no data", 0, "", "", "", ""]],
                BREAKDOWN_LABELS,
            )

    report.section("Sector sensitivity to the FX regime (§15, exploratory, descriptive)")
    report.line(
        "Mean daily return of the equal-weight group minus XU100, in basis points, by USD/TRY "
        "regime. The days of each regime are shared by the groups; there is no significance test. "
        "Regime alignment: previous bar. The return is that of the day itself, and the FX "
        "regime of day t uses the change up to day t-1."
    )
    report.line()
    rows = group_relative_returns(inputs.closes, _cut(inputs.benchmark), regimes[FX_KEY])
    report.table(
        _frame_rows(rows, ["group", "members", "regime", "days", "mean_bp"])
        or [["no data", 0, "", 0, ""]],
        ["Group", "Members with data", "Regime", "Days", "Mean (bp)"],
    )

    report.section(f"KAP coverage — {PREREG_NOTE}")
    if inputs.disclosures is None or len(inputs.disclosures) == 0:
        report.line("KAP disclosures are not available on this machine.")
    else:
        coverage = kap_coverage(inputs.disclosures)
        report.line(
            "Counts only. KAP starts in 2025, inside the pre-registered test period, so the "
            f'tables carry the label "{PREREG_NOTE}"; no return is computed from them.'
        )
        report.line()
        report.table(
            [[str(r["year"]), r["disclosures"], r["tickers"]] for r in coverage["by_year"]],
            ["Year", "Disclosures", "Tickers"],
        )
        report.table(
            _frame_rows(coverage["by_topic"], ["topic", "disclosures", "share_pct"]),
            ["Topic tag", "Disclosures", "Share (%)"],
        )
        report.line(f"By ticker ({len(coverage['by_ticker'])} tickers with disclosures):")
        report.line()
        report.table(
            _frame_rows(coverage["by_ticker"], ["ticker", "disclosures"]), ["Ticker", "Disclosures"]
        )

    report.section("Evidence flow in the recorded runs")
    report.line(
        "Evidence items of the pinned recorded evaluation run of each model (see Settings), "
        "experiments D and "
        "E (the structured and the contextual variants). Committed items may appear in an "
        "answer; observed items are recorded but not committed to the answer. Nothing was "
        "run for this report."
    )
    report.line()
    shown = False
    for model, records in inputs.records.items():
        if not records:
            report.line(f"- {model}: records not available on this machine")
            continue
        shown = True
        flow = evidence_flow(records)
        report.line(f"{model} ({len(records)} records):")
        report.line()
        report.table(
            _frame_rows(flow, ["experiment", "tool", "items", "committed", "observed"]),
            ["Experiment", "Tool", "Items", "Committed", "Observed"],
        )
        if all(r["items"] == 0 for r in flow if r["tool"] == "get_speech_features"):
            report.line(
                "No evidence item comes from the speech tool: those runs predate the speech layer."
            )
            report.line()
    if not shown and not inputs.records:
        report.line("- records not available on this machine")

    _speech_section(report, inputs)

    report.section("Interpretation and limits")
    for line in (
        "The regime tables describe 2020-2024 only; they are exploratory, set no rule and "
        "were not tested. With three regimes, three scenarios and three regime kinds many "
        "cells are small, and the note column flags them (n below 20 is a limited sample).",
        "Regimes overlap in time (a high-inflation band and a rising policy rate often "
        "coincide), so a difference between regimes cannot be assigned to one of them.",
        "Alignment: where the return is that of the day itself (Scenario 2, section 6) the "
        "policy-rate and CPI regimes are those of the previous bar, so a decision or a release "
        "on day t does not label day t; for Scenarios 1 and 3 the window starts after the "
        "close and the regime of the day itself is used (the policy-rate regime then includes "
        "a decision taken on that day, known before the window opens).",
        "KAP tables are 2025 onward counts, not a pre-registered test, and carry no return.",
        "Events overlap in time (many stocks share a day, and forward windows overlap), so "
        "the event counts overstate the independent information in each cell.",
        "Speech: five podcast episodes are a very small sample and are not press conferences.",
        "Speech limit: there is no tense guard on range claims, so a range quoted in the past "
        "tense can be read as a current claim.",
        "Speech limit: the topic of a claim is the nearest keyword in its sentence.",
        "Speech limit: the Turkish topic map used for questions is partial.",
        "The stance and uncertainty figures are lexicon counts, labelled heuristic; they are "
        "context for a reader and are never used as a number in an answer.",
        "The recorded evidence flow is that of the earlier evaluation runs, made before the "
        "speech layer existed; it says nothing yet about how often the speech facts reach "
        "an answer.",
    ):
        report.line(f"- {line}")
    report.line()
    return report


def generate(out_dir: Path) -> Path:
    """Write the report from the real data and the recorded runs."""
    report = build(load_inputs())
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / FILENAME
    path.write_text(report.render(), encoding="utf-8", newline="\n")
    return path

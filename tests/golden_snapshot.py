"""A small seeded market-data snapshot for the contract tests.

Prices, macro series, fundamentals, KAP disclosures and unadjusted closes of a few
stocks, written in the layout of a real snapshot under ``root`` (a temporary folder).
Everything is a function of fixed seeds, so the tool outputs built on it can be pinned
in ``tests/golden``.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pandas as pd

from bist_harness.data import kap as kap_data
from bist_harness.data.fundamentals import KAP_CALENDAR_COLUMNS, STATEMENT_COLUMNS
from bist_harness.speech.sources import APPROVED_COLUMNS

from .synth import ohlcv

SNAPSHOT_ID = "golden"
STOCKS = {"ASELS": 11, "TUPRS": 12, "AKBNK": 13, "GARAN": 14, "ISCTR": 15, "THYAO": 16}
INDEX_SEEDS = {"XU100": 21, "XU030": 22}
FIRST_DAY = "2023-01-02"
DAYS = 800  # business days, to the beginning of 2026
M = 1e6

# period -> known-from day of each report
REPORT_DAYS = {
    (2024, 3): "2024-11-05",
    (2024, 4): "2025-02-20",
    (2025, 1): "2025-05-12",
    (2025, 2): "2025-08-01",
    (2025, 3): "2025-11-03",
}
FLOW_CODES = [
    "revenue",
    "operating_profit",
    "depreciation",
    "net_profit",
    "parent_net_profit",
    "operating_cash_flow",
]
FLOWS = {
    (2024, 3): (600, 60, 15, 30, 30, 45),
    (2024, 4): (1000, 100, 20, 50, 50, 80),
    (2025, 1): (260, 26, 5, 14, 14, 10),
    (2025, 2): (500, 55, 11, 28, 28, 20),
    (2025, 3): (900, 108, 18, 54, 54, 90),
}
BALANCE_CODES = [
    "current_assets",
    "cash",
    "short_term_investments",
    "inventories",
    "total_assets",
    "short_term_liabilities",
    "short_term_debt",
    "long_term_debt",
    "equity",
    "parent_equity",
    "paid_in_capital",
]
BALANCES = {
    (2024, 3): (250, 40, 0, 50, 900, 210, 100, 130, 500, 480, 100),
    (2024, 4): (270, 45, 5, 55, 950, 205, 90, 125, 560, 540, 100),
    (2025, 1): (280, 47, 5, 57, 970, 202, 85, 122, 600, 580, 100),
    (2025, 2): (290, 48, 8, 58, 985, 201, 82, 121, 620, 590, 100),
    (2025, 3): (300, 50, 10, 60, 1000, 200, 80, 120, 650, 600, 100),
}
PRIOR_CODES = ["revenue", "net_profit", "parent_net_profit", "operating_cash_flow"]


def _stock_prices(seed: int) -> pd.DataFrame:
    frame = ohlcv(DAYS, seed, start=FIRST_DAY)
    return frame.round(2)


def _statements(ticker: str, scale: float) -> pd.DataFrame:
    rows = []
    for (year, quarter), flows in FLOWS.items():
        items = dict(zip(FLOW_CODES, flows, strict=True))
        items.update(zip(BALANCE_CODES, BALANCES[(year, quarter)], strict=True))
        if (year, quarter) == (2025, 3):  # the comparative column of the same report
            for code in PRIOR_CODES:
                items[f"{code}@prior"] = FLOWS[(2024, 3)][FLOW_CODES.index(code)] * 1.3
        rows += [(ticker, year, quarter, code, code, v * M * scale) for code, v in items.items()]
    return pd.DataFrame(rows, columns=STATEMENT_COLUMNS)


def _calendar(ticker: str) -> pd.DataFrame:
    rows = []
    for index, ((year, quarter), day) in enumerate(REPORT_DAYS.items()):
        end = pd.Period(f"{year}-{quarter * 3:02d}", "M").to_timestamp(how="end").normalize()
        start = pd.Timestamp(year=year, month=1, day=1)
        rows.append(
            (
                ticker,
                year,
                quarter,
                pd.Timestamp(day) - pd.Timedelta(hours=6),
                pd.Timestamp(day),
                0,
                start,
                end,
                1000 + index,
                True,
                1.0,
            )
        )
    return pd.DataFrame(rows, columns=KAP_CALENDAR_COLUMNS)


def _macro() -> dict[str, pd.DataFrame]:
    days = pd.bdate_range(FIRST_DAY, periods=DAYS)
    fx = pd.DataFrame(
        {
            "USDTRY": (28.0 + 0.012 * pd.RangeIndex(DAYS)).round(4),
            "EURTRY": (30.0 + 0.013 * pd.RangeIndex(DAYS)).round(4),
        },
        index=days,
    )
    policy = pd.DataFrame(
        {
            "effective_date": pd.to_datetime(["2023-06-22", "2024-03-21", "2025-03-06"]),
            "rate": [15.0, 50.0, 42.5],
        }
    )
    fed = pd.DataFrame(
        {
            "effective_date": pd.to_datetime(["2023-07-26", "2024-09-18", "2025-09-17"]),
            "lower": [5.25, 4.75, 4.0],
            "upper": [5.5, 5.0, 4.25],
        }
    )
    periods = pd.date_range("2023-01-31", periods=36, freq="ME")
    cpi = pd.DataFrame(
        {
            "period": periods,
            "annual_pct": [60.0 - 0.8 * i for i in range(36)],
            "monthly_pct": [3.0 - 0.03 * i for i in range(36)],
            "published": [p + pd.Timedelta(days=3) for p in periods],
        }
    )
    return {"fx": fx, "policy_rate": policy, "fed_target": fed, "cpi": cpi}


def _disclosures() -> pd.DataFrame:
    rows = [
        ("ASELS", "2025-03-04 10:05:00", "Sözleşme", "Yeni iş ilişkisi", "contract"),
        ("ASELS", "2025-06-18 19:30:00", "Kar Payı", "Temettü kararı", "dividend"),
        ("ASELS", "2025-09-02 09:00:00", "Dava", "Dava bilgilendirmesi", "regulation_legal"),
        ("TUPRS", "2025-04-10 12:00:00", "Sözleşme", "Tedarik anlaşması", "contract"),
        ("TUPRS", "2025-08-21 18:45:00", "Kar Payı", "Temettü ödemesi", "dividend"),
    ]
    return pd.DataFrame(
        [
            {
                "ticker": ticker,
                "published_at": pd.Timestamp(at),
                "category": "ODA",
                "subject": subject,
                "summary": summary,
                "disclosure_index": 5000 + i,
                "url": f"{kap_data.DISCLOSURE_URL}{5000 + i}",
                "topic": topic,
            }
            for i, (ticker, at, subject, summary, topic) in enumerate(rows)
        ],
        columns=kap_data.COLUMNS,
    )


def build_golden_snapshot(root: Path) -> Path:
    """Write the snapshot under ``root`` (the ``snapshots`` folder); return its folder."""
    folder = root / SNAPSHOT_ID
    (folder / "macro").mkdir(parents=True)
    (folder / "fundamentals").mkdir()
    (folder / "kap").mkdir()
    (folder / "prices_raw").mkdir()
    (root / "ACTIVE").write_text(SNAPSHOT_ID, encoding="utf-8")

    for symbol, seed in {**STOCKS, **INDEX_SEEDS}.items():
        frame = _stock_prices(seed)
        frame.to_parquet(folder / f"{symbol}.parquet")
        if symbol in STOCKS:
            raw = pd.DataFrame(
                {"close": frame["Close"], "splits": 0.0, "raw_close": frame["Close"] * 1.4}
            ).round(2)
            raw.to_parquet(folder / "prices_raw" / f"{symbol}.parquet")
    for name, table in _macro().items():
        table.to_parquet(folder / "macro" / f"{name}.parquet")
    statements = pd.concat(
        [_statements("ASELS", 1.0), _statements("TUPRS", 2.0)], ignore_index=True
    )
    statements.to_parquet(folder / "fundamentals" / "statements.parquet")
    calendar = pd.concat([_calendar("ASELS"), _calendar("TUPRS")], ignore_index=True)
    calendar.to_parquet(folder / "fundamentals" / "calendar.parquet")
    _disclosures().to_parquet(folder / "kap" / "disclosures.parquet")
    return folder


SPEECH_SOURCE_ID = "VID-001"
SPEECH_WER = 0.08
SPEECH_SEGMENTS = [
    {
        "start_s": 12.0,
        "end_s": 20.0,
        "text": "Today the Committee decided to lower the target range for the federal "
        "funds rate to 4-3/4 to 5 percent.",
    },
    {
        "start_s": 20.0,
        "end_s": 31.0,
        "text": "Some participants wanted to maintain the federal funds rate at 5-1/4 to "
        "5-1/2 percent, and the risks are balanced.",
    },
    {
        "start_s": 31.0,
        "end_s": 40.0,
        "text": "Inflation has eased and is running at 2.5 percent over the past year.",
    },
]


def speech_row(source_id: str = SPEECH_SOURCE_ID, **changes: str) -> dict:
    """One row of the approved source list (publisher URLs; the meeting is the golden Fed cut)."""
    page = "https://www.richmondfed.org/podcasts/speaking_of_the_economy/golden"
    row = {
        "source_id": source_id,
        "title": "Golden press conference",
        "speaker": "Jane Speaker",
        "channel": "Federal Reserve Bank of Richmond, Speaking of the Economy (podcast)",
        "page_url": page,
        "media_url": "https://traffic.libsyn.com/clean/secure/speakingoftheeconomy/golden.mp3",
        "transcript_url": page,
        "published_at": "2024-09-18T14:30:00-04:00",
        "meeting_date": "2024-09-18",
        "language": "en",
        "rate_series": "fed_target",
        "segment_start_s": "12",
        "segment_end_s": "40",
        "ref_start_words": "today the committee",
        "ref_end_words": "past year",
    }
    return {**row, **changes}


def write_speech(
    root: Path,
    *,
    rows: list[dict] | None = None,
    transcripts: dict[str, dict | str] | None = None,
) -> tuple[Path, Path]:
    """Write a source list and transcript files under ``root``; return (CSV, speech folder).

    ``transcripts`` maps a source id to a transcript dict (or raw text); by default the
    golden transcript is written for every listed row.
    """
    rows = [speech_row()] if rows is None else rows
    csv_path, speech_dir = root / "approved_videos.csv", root / "speech"
    (speech_dir / "transcripts").mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(APPROVED_COLUMNS))
        writer.writeheader()
        writer.writerows(rows)
    if transcripts is None:
        transcripts = {
            row["source_id"]: {
                "source_id": row["source_id"],
                "language": "en",
                "wer": SPEECH_WER,
                "low_quality": False,
                "segment_start_s": 12.0,
                "segment_end_s": 40.0,
                "segments": SPEECH_SEGMENTS,
            }
            for row in rows
        }
    for source_id, content in transcripts.items():
        text = content if isinstance(content, str) else json.dumps(content, sort_keys=True)
        (speech_dir / "transcripts" / f"{source_id}.json").write_text(text, encoding="utf-8")
    return csv_path, speech_dir


def build_golden_speech(root: Path) -> tuple[Path, Path]:
    """The golden source ``VID-001`` (meeting 2024-09-18, Fed series, WER 0.08).

    Its sentences: a range the Fed series confirms, a range it contradicts (the range in
    force on 18 September 2024 was 4.75 to 5.00) and an inflation percentage.
    """
    return write_speech(root)

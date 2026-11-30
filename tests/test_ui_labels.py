"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

English UI texts, preset questions and bundled fonts of the local UI.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from bist_harness import universe
from bist_harness.harness import machine, routes
from bist_harness.speech import grounding, sources
from bist_harness.tools import schemas
from bist_harness.ui import labels

FONT_DIR = Path(labels.__file__).parent / "static" / "fonts"


def test_every_action_and_guard_has_english_label():
    codes = (
        *schemas.ACTIONS,
        machine.REFUSED_ADVICE,
        machine.OUT_OF_SCOPE,
        machine.MODEL_UNAVAILABLE,
        machine.COMPLETED,
    )
    for code in codes:
        assert code in labels.OUTCOME_TR
    assert labels.outcome_tr("POTENTIAL_CATCH_UP_CANDIDATE") == "Potential catch-up candidate"
    assert labels.outcome_tr("NEW_CODE") == "NEW_CODE"
    assert labels.outcome_tr(None) == "No result"


def test_steps_cover_every_state_once():
    assert [name for name, _ in labels.STEPS] == [
        "Intent",
        "Data",
        "Quality gate",
        "Analysis",
        "Backtest",
        "Evidence",
        "Validator",
        "Human",
    ]
    flat = [s for _, states in labels.STEPS for s in states]
    assert len(flat) == len(set(flat))
    assert set(flat) == set(routes.STATES)


def test_chips_are_english_and_inside_the_data_window():
    assert len(labels.CHIPS) == 7
    # one joined string: a lone chip name would clash with the fresh eval question set
    names = (
        "Sector laggards|Weekday effect|Technical reversals|Post-earnings reaction|"
        "Strategy vs benchmark|Macro context|Central-bank speeches"
    )
    assert [c for c, _ in labels.CHIPS] == names.split("|")
    for _, question in labels.CHIPS:
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", question)
        assert dates or "January 2026" in question, question  # the speech chip names a month
        for d in dates:
            assert "2025-01-02" <= d <= "2026-11-13", (question, d)
        for t in re.findall(r"\b[A-Z]{4,5}\b", question):
            if t in {"XU100"}:
                continue
            assert universe.is_in_universe(t), t


def test_speech_chip_names_the_approved_source(monkeypatch):
    monkeypatch.setattr(grounding, "APPROVED_PATH", sources.APPROVED_PATH)
    assert grounding.speech_sources_named(labels.CHIPS[6][1]) == ["RICH-20260114"]


def test_data_until_uses_snapshot_end():
    assert labels.data_until("2026-11-28", "2026-11-13") == "2026-11-13"
    assert labels.data_until("2024-06-28", "2026-11-13") == "2024-06-28"
    assert labels.data_until("2024-06-28", None) == "2024-06-28"


def test_number_text_english_format():
    assert labels.number_text(-12.06, percent=True) == "-12.06%"
    assert labels.number_text(1234.5, 1) == "1,234.5"
    assert labels.number_text(1234.5) == "1,234.50"
    assert labels.number_text(3.1, signed=True, percent=True) == "+3.10%"
    assert labels.number_text(None) == "no data"
    assert labels.number_text(1234567.891) == "1,234,567.89"


def test_number_text_turkish_format_follows_the_analysis_language():
    tr = {"language": "tr"}
    assert labels.number_text(-12.06, percent=True, **tr) == "%-12,06"
    assert labels.number_text(1234.5, 1, **tr) == "1.234,5"
    assert labels.number_text(1234.5, **tr) == "1.234,50"
    assert labels.number_text(3.1, signed=True, percent=True, **tr) == "%+3,10"
    assert labels.number_text(1234567.891, **tr) == "1.234.567,89"
    assert labels.number_text(None, **tr) == "no data"  # the chrome word stays English


def test_number_text_non_finite_and_rounded_zero():
    for lang in ("en", "tr"):
        assert labels.number_text(float("nan"), language=lang) == "no data"
        assert labels.number_text(float("inf"), percent=True, language=lang) == "no data"
        assert labels.number_text(float("-inf"), language=lang) == "no data"
    assert labels.number_text(-0.001) == "0.00"
    assert labels.number_text(-0.004, percent=True) == "0.00%"
    assert labels.number_text(-0.0) == "0.00"
    assert labels.number_text(-0.4, 0) == "0"
    assert labels.number_text(-0.004, signed=True, percent=True) == "0.00%"
    assert labels.number_text(-0.006, percent=True) == "-0.01%"
    assert labels.number_text(-0.004, percent=True, language="tr") == "%0,00"
    assert labels.number_text(-0.006, percent=True, language="tr") == "%-0,01"


def test_long_date_is_english():
    assert labels.long_date("2024-06-28") == "28 June 2024"
    assert labels.long_date("2026-11-28") == "28 November 2026"
    assert labels.long_date("2025-03-01") == "1 March 2025"


def test_band_text_names_both_dates_when_data_ends_first():
    text = labels.band_text("2024-07-01", "2024-06-28")
    assert text == "Reference date 1 July 2024, data to 28 June 2024"


def test_band_text_reference_date_only_when_data_runs_past_it():
    # Default UI: the data runs to 2026 but analyses stop at the reference date. The band must
    # not read as "the data ends in 2024".
    assert labels.band_text("2024-06-28", "2026-11-16") == "Reference date 28 June 2024"
    assert labels.band_text("2026-11-16", "2026-11-16") == "Reference date 16 November 2026"
    assert labels.band_text("2024-06-28", None) == "Reference date 28 June 2024"
    assert "data" not in labels.band_text("2024-06-28", "2026-11-16")


def test_future_date_reason_names_the_reference_date_not_a_data_end():
    text = labels.REASON_TR["FUTURE_DATE"]
    assert "past the reference date" in text
    assert "ends" not in text


def test_band_text_live_date():
    assert (
        labels.band_text("2026-11-28", "2026-11-13")
        == "Reference date 28 November 2026, data to 13 November 2026"
    )


def test_reason_gate_verdict_tables():
    assert len(labels.REASON_TR) == 7
    assert labels.reason_tr("MISSING_TICKER").startswith("No stock or sector")
    assert labels.reason_tr("X") == "X"
    assert labels.GATE_TR["HARD_BLOCK"] == "Blocked"
    assert labels.VERDICT_TR["MODIFY"] == "Modified"
    assert len(labels.TOOL_TR) == 17  # + rank_sectors_vs_index (30 Nov design, Part B)
    assert len(labels.SCENARIO_TR) == 12  # the 11 intent scenarios + PREREGISTERED_RESULTS


def test_fonts_and_licences_are_bundled():
    for name in (
        "InstrumentSans-latin",
        "InstrumentSans-latin-ext",
        "Tektur-latin",
        "Tektur-latin-ext",
    ):
        assert (FONT_DIR / f"{name}.woff2").read_bytes()[:4] == b"wOF2"
    for name in ("OFL-InstrumentSans.txt", "OFL-Tektur.txt"):
        assert "SIL Open Font License" in (FONT_DIR / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Very small sample size", "The sample is very small; the result is not reliable."),
        ("Limited sample size", "The sample is limited; read the result with care."),
        ("FEW_TRADES", "Few trades: the result is not reliable."),
        ("NEGATIVE_AFTER_COST", "The average return is negative after trading costs."),
        ("UNDERPERFORMS_BUY_AND_HOLD", "The strategy fell short of the buy-and-hold return."),
        ("UNDERPERFORMS_XU100", "The strategy fell short of the XU100 return."),
        ("UNDERPERFORMS_SECTOR_PEERS", "The strategy fell short of the sector return."),
        ("NOT_SIGNIFICANT", "The difference is not statistically significant."),
        ("UNSTABLE_OUT_OF_SAMPLE", "The result is not consistent out of sample."),
        ("ZERO_VOLUME: 1 day(s) with zero volume.", "Trading volume is zero on 1 day(s)."),
        (
            "MISSING_DAYS: 3 trading day(s) of the benchmark calendar are absent.",
            "3 trading day(s) missing.",
        ),
        ("STALE_DATA: the last row is old.", "The data is not up to date."),
        (
            "Requested period 2022-11-05 to 2023-12-05 extends beyond the available data "
            "(2023-01-02 to 2024-06-28); results cover the available part only.",
            "The requested period (2022-11-05 to 2023-12-05) extends beyond the available "
            "data (2023-01-02 to 2024-06-28); the result covers the available part only.",
        ),
        ("FOO is not in the study universe", "FOO is not in the study universe."),
        ("no quality check was run", "The data quality check did not run."),
        (
            "the quality check gave no status: NO_STATUS",
            "The data quality check gave no status (NO_STATUS).",
        ),
        ("the quality check reported HARD_BLOCK", "The data quality check blocked the analysis."),
        (
            "quality finding EMPTY_SERIES: no rows at all",
            "Data quality finding: The series has no rows.",
        ),
        ("empty data for AKBNK to 2024-06-28", "No data for AKBNK up to 2024-06-28."),
        (
            "run_backtest: a trade used information of 2024-02-02 for a signal on 2024-02-01",
            "Strategy test: information of 2024-02-02 was used for a signal on 2024-02-01.",
        ),
        (
            "get_fundamental_metrics: a statement known from 2024-05-10 is used as of 2024-03-31",
            "Fundamental metrics: a statement known from 2024-05-10 was used as of 2024-03-31.",
        ),
        (
            "get_stock_history: no price rows were returned",
            "Stock price: no price rows were returned.",
        ),
        ("Something new happened", "Tool warning: Something new happened"),
        ("NEW_CODE: odd message", "Tool warning: NEW_CODE: odd message"),
    ],
)
def test_tool_text_tr(text, expected):
    assert labels.tool_text_tr(text) == expected


def test_tool_text_tr_sasa_volume_warning():
    from bist_harness.harness.gate import SASA_VOLUME_WARNING

    out = labels.tool_text_tr(SASA_VOLUME_WARNING)
    assert out.startswith("SASA") and "Tool warning" not in out  # known text, no prefix


def test_every_backtest_and_calendar_flag_has_english_text():
    flags = ["FEW_TRADES", "NEGATIVE_AFTER_COST", "NOT_SIGNIFICANT", "UNSTABLE_OUT_OF_SAMPLE"]
    flags += [f"UNDERPERFORMS_{n.upper()}" for n in ("buy_and_hold", "xu100", "sector_peers")]
    for flag in flags:
        assert not labels.tool_text_tr(flag).startswith("Tool warning"), flag


# Tool warnings "CODE: message": the message texts are those of the tool sources
# (mcp_server/server.py, tools/sector.py, tools/macro.py, tools/fundamentals.py).
CODED_WARNINGS = [
    (
        "COVERAGE_STARTS_LATER: disclosures are held from 2025-01-02; earlier days are not "
        "covered, which is not the same as no disclosure.",
        "KAP disclosure data starts on 2025-01-02; earlier days are not covered (this does "
        "not mean there were no disclosures on those days).",
    ),
    (
        "NO_DATA: AKBNK is not in the snapshot and was left out.",
        "AKBNK is not in the data snapshot and was left out.",
    ),
    (
        "NO_DATA: PGSUS has no 20-day history on 2024-06-28.",
        "PGSUS has no 20-day history on 2024-06-28.",
    ),
    (
        "STALE_DATA: PGSUS was left out; its last bar is 2024-05-02.",
        "PGSUS was left out; its last price day is 2024-05-02.",
    ),
    (
        "PRICE_JUMP: PGSUS was left out; a daily move above 40% in the window points to an "
        "unadjusted corporate action.",
        "PGSUS was left out; a daily move above 40% in the period points to an unadjusted "
        "corporate action.",
    ),
    (
        "DATA_ENDS_BEFORE_AS_OF: the latest bar is 2024-06-21; the ranking describes that day, "
        "not 2024-06-28.",
        "The last price day is 2024-06-21; the ranking describes that day, not 2024-06-28.",
    ),
    (
        "PEER_GROUP_TOO_SMALL: 2 member(s) with data; a median, a lag score and leaders or "
        "laggards need at least 3.",
        "2 members have data; the median, the lag score and the leaders and laggards need "
        "at least 3 members.",
    ),
    (
        "DATA_STARTS_LATER: market data begin on 2020-01-02; the backtest covers the part of "
        "the period from that day on.",
        "Market data starts on 2020-01-02; the strategy test covers the part of the period "
        "after that day.",
    ),
    (
        "NOT_AVAILABLE_BEFORE_2025: C_FUNDAMENTAL uses fundamentals; signals before 2025-01-01 "
        "were not traded.",
        "C_FUNDAMENTAL relies on fundamentals; signals before 2025-01-01 were not traded.",
    ),
    (
        "TOO_FEW_BARS: the period has 12 trading days; levels need at least 30.",
        "The period has 12 trading days; support and resistance levels need at least 30 days.",
    ),
    (
        "NO_FX_DATA: no exchange-rate data for the period.",
        "There is no exchange-rate data for the period.",
    ),
    (
        "FX_DATA_STARTS_LATER: exchange rates begin after 2019-01-02; the start value and the "
        "change over the period are not available.",
        "Exchange-rate data starts after 2019-01-02; the start value and the change over the "
        "period cannot be given.",
    ),
    (
        "NO_POLICY_RATE_DATA: no TCMB policy decision known by 2024-06-28.",
        "No TCMB policy-rate decision is known by 2024-06-28.",
    ),
    (
        "NO_FED_TARGET_DATA: no Federal Reserve target known by 2024-06-28.",
        "No Federal Reserve target range is known by 2024-06-28.",
    ),
    (
        "NO_CPI_DATA: no consumer-price figure published by 2024-06-28.",
        "No consumer-price figure had been published by 2024-06-28.",
    ),
    (
        "COMPARATIVE_NOT_RESTATED: the report does not restate last year's figures (no "
        "inflation accounting: banks, insurers, companies reporting in another functional "
        "currency); real growth deflates them with the CPI.",
        "The report does not restate last year's figures (no inflation accounting: banks, "
        "insurers, reporters in another functional currency); real growth deflates these "
        "figures with CPI.",
    ),
    (
        "NO_COMPARABLE_YEAR: last year's published figure is not in the data; real growth and "
        "twelve-month sums are not given.",
        "Last year's published figure is not in the data; real growth and twelve-month "
        "totals are not given.",
    ),
    (
        "COMPARATIVE_BEFORE_TMS29: the year-earlier period predates inflation accounting; "
        "year-over-year changes mix two bases.",
        "The year-earlier period predates inflation accounting (TMS 29); the annual changes "
        "mix two different bases.",
    ),
]


@pytest.mark.parametrize(("text", "expected"), CODED_WARNINGS)
def test_coded_tool_warnings_in_english(text, expected):
    assert labels.tool_text_tr(text) == expected
    assert labels.warning_line(text) == f"Warning: {expected}"


def _source_text() -> str:
    root = Path(labels.__file__).resolve().parents[1]
    names = ("mcp_server/server.py", "tools/sector.py", "tools/macro.py", "tools/fundamentals.py")
    text = "".join((root / name).read_text(encoding="utf-8") for name in names)
    # join the implicit string concatenation of the f-strings across lines
    return re.sub(r'"\s*\n\s*f?"', "", text)


def test_coded_warning_messages_match_the_tool_sources():
    source = _source_text()
    for text, _ in CODED_WARNINGS:
        code, message = text.split(": ", 1)
        assert f"{code}: " in source, code
        # the fixed words between the placeholders are still in the source
        for words in re.split(r"\S*\d\S*|\b[A-Z][A-Z0-9_]{2,}\b", message):
            words = words.strip(" ;.()")
            if len(words) > 12:
                assert words in source, (code, words)


def test_speech_tool_warnings_in_english():
    from bist_harness.mcp_server import server

    low = server.LOW_TRANSCRIPT_WARNING.format(wer=0.31)
    no_rate = server.NO_RATE_SERIES_WARNING.format(series="fed_target")
    assert labels.tool_text_tr(low) == (
        "The video transcript quality is low (word error rate against the official text "
        "0.31 > 0.15)."
    )
    assert labels.tool_text_tr(no_rate) == (
        "The fed_target series is not in the data snapshot; interest-rate claims in this "
        "speech cannot be verified."
    )


def test_unknown_warning_has_one_prefix_only():
    assert labels.tool_text_tr("Odd") == "Tool warning: Odd"
    assert labels.warning_line("Odd") == "Tool warning: Odd"
    assert labels.block_line("Odd") == "Block (tool text): Odd"
    assert labels.block_line("no quality check was run") == (
        "Block: The data quality check did not run."
    )
    assert labels.warning_line("FEW_TRADES") == "Warning: Few trades: the result is not reliable."
    for line in (labels.warning_line("Odd"), labels.block_line("Odd")):
        assert line.count(":") == 1


# Validator problem sentences (harness/validator.py) shown on the page.
PROBLEMS = [
    (
        "sentence 2 cites no evidence item: 'Fiyat yükseldi.'",
        "Sentence 2 cites no evidence label: 'Fiyat yükseldi.'",
    ),
    ("E9 is not an evidence item", "E9 is not in the evidence list."),
    ("E3 is not in the committed evidence set", "E3 is not among the committed evidence."),
    (
        "number 12.3 is not in the committed evidence or the question",
        "The number 12.3 is not in the committed evidence or the question.",
    ),
    (
        "date 2024-05-02 is not in the committed evidence or the question",
        "The date 2024-05-02 is not in the committed evidence or the question.",
    ),
    (
        "sentence 3: number -4.5 is not in the items it cites (E1, E2) or the question",
        "Sentence 3: the number -4.5 is not in the items the sentence cites (E1, E2) or in "
        "the question.",
    ),
    (
        "sentence 1: date 2024-01-02 is not in the items it cites (E4) or the question",
        "Sentence 1: the date 2024-01-02 is not in the items the sentence cites (E4) or in "
        "the question.",
    ),
    (
        "number 50 is a number of an unverified speech claim (observed only, not evidence)",
        "The number 50 comes from an unverified speech claim (observed only, not evidence).",
    ),
    ("advice or prediction language: 'should'", "Advice or prediction language: 'should'."),
    (
        "company or ticker not in the evidence: THYAO",
        "Company or stock not in the evidence: THYAO.",
    ),
    (
        "action 'BUY' is not one of the eligible actions: WATCH, HOLD",
        "The label 'BUY' is not one of the eligible labels: WATCH, HOLD.",
    ),
    (
        "the disclaimer line is missing: 'Not investment advice.'",
        "The disclaimer line is missing: 'Not investment advice.'",
    ),
    (
        "the default-period note is missing: 'Period: default.'",
        "The default-period note is missing: 'Period: default.'",
    ),
    (
        "the default-period note is present but the question gave a period",
        "The default-period note is present although the question gave a period.",
    ),
    (
        "a period note that does not fit the question is present",
        "A period note that does not fit the question is present.",
    ),
    (
        "the reply is not a JSON object with a string action and explanation",
        "The reply is not a JSON object with a text label and explanation.",
    ),
]


@pytest.mark.parametrize(("text", "expected"), PROBLEMS)
def test_validator_problem_in_english(text, expected):
    assert labels.problem_tr(text) == expected


def test_unknown_validator_problem_is_none():
    assert labels.problem_tr("something the validator never said") is None


def test_real_validator_problems_all_translate():
    from bist_harness.harness import validator
    from bist_harness.harness.evidence import Evidence

    evidence = [Evidence("E1", "t", "r", "f", 1.0, "Bir.", True)]
    found = validator.validate_explanation(
        "THYAO should rise 12.3 on 2024-05-02 [E9]. Second sentence.",
        action="BUY",
        eligible=["WATCH"],
        evidence=evidence,
        question="q",
        language="en",
        defaulted_period=True,
    )
    assert len(found) >= 6
    for problem in [*found, validator.NOT_JSON]:
        assert labels.problem_tr(problem) is not None, problem

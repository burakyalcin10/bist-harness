"""The plan-first scorer reads Turkish and English numbers and dates (design §9)."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "plan_first_score", Path(__file__).parents[1] / "scripts" / "plan_first_score.py"
)
score = importlib.util.module_from_spec(spec)
spec.loader.exec_module(score)


def test_numbers_in_reads_both_decimal_marks_and_skips_dates():
    found = score.numbers_in("getiri %76,36 (232,14 → 409,41), 2026-09-10; return 2.94%, 1.234,5")
    for value in (76.36, 232.14, 409.41, 2.94, 1234.5):
        assert any(abs(n - value) < 1e-9 for n in found), value
    assert 2026 not in found


def test_score_group_counts_scalars_dates_and_lists():
    group = {
        "events": 15,
        "h5": {"mean": 2.94, "up_rate": 66.67},
        "peak": "2025-03-14",
        "dates": ["2024-01-02", "2024-02-03"],
    }
    out = score.score_group(
        "15 olay, ortalama %2,96, oran %66,67, zirve 2025-03-14; 2024-01-02", group
    )
    assert (out["hit"], out["scalars"]) == (4, 4)  # 2.96 is within 0.05 of 2.94
    assert (out["dates_hit"], out["dates"]) == (1, 2)
    out = score.score_group("16 olay", {"events": 15})
    assert out["hit"] == 0 and out["missed"] == ["events=15"]


def test_evidence_citations_are_not_numbers():
    found = score.numbers_in("AKBNK getirisi %132,00. [E16] [E101]")
    assert 132.0 in found
    assert 16 not in found and 101 not in found
    assert score.score_group("bkz. [E16]", {"excess": 16.01})["hit"] == 0


def test_lists_of_records_are_scored_leaf_by_leaf():
    # set 4 U05 and U11 held lists of records and showed 0/0 (K-171); every number and
    # date of a record counts like a scalar of the group
    group = [
        {"date": "2024-05-02", "width": 0.06, "breakout": {"days": 7}},
        {"date": "2025-01-10", "width": 0.25, "breakout": None},
    ]
    answer = "Sıkışma 2024-05-02 (genişlik 0,06), 7 gün sonra kırılım; 2025-01-10."
    result = score.score_group(answer, group)
    assert (result["hit"], result["scalars"]) == (4, 5)
    assert result["missed"] == ["[1].width=0.25"]
    nested = score.score_group("1,5", {"rows": [{"x": 1.5}], "dates": ["2024-01-02"]})
    assert (nested["hit"], nested["scalars"], nested["dates"]) == (1, 1, 1)

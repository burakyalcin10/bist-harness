"""Near copies between practice and sealed questions (WSP-3, plan Task 4). Synthetic text."""

from bist_harness.wsp.nearcopy import Pattern, near_copies, question_pattern

A = "ASELS'te RSI 30 altına indiğinde ve alt Bollinger bandına dokunduğunda ne oldu?"
B = "ASELS için RSI(14) < 25 ve fiyat Bollinger bandının altındayken 10 gün sonraki getiri?"
C = "ASELS'te MACD sinyal kesişimlerinden sonra hacim ne yaptı?"
D = "THYAO'da RSI 30 altı ve alt Bollinger bandı dokunuşlarını listele."


def test_same_ticker_same_indicators_is_a_near_copy():
    assert near_copies([("Z01", A)], [("Y01", B)]) == [("Z01", "Y01")]


def test_same_ticker_other_indicators_is_kept():
    assert near_copies([("Z01", C)], [("Y01", B)]) == []


def test_other_ticker_same_indicators_is_kept():
    assert near_copies([("Z01", D)], [("Y01", B)]) == []


def test_question_pattern_ignores_words_that_are_not_tickers():
    pattern = question_pattern("BIST MACD ve RSI ile ASELS, XU100'e göre nasıl? KURAL yok.")
    assert pattern == Pattern(frozenset({"ASELS", "XU100"}), frozenset({"MACD", "RSI", "RULE"}))


def test_question_without_indicators_is_never_a_near_copy():
    plain = "ASELS'in 2023 getirisi nedir?"
    assert near_copies([("Z01", plain)], [("Y01", "ASELS'in 2024 getirisi?")]) == []

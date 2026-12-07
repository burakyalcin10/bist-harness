# ruff: noqa: E501
"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Evidence of the planned path (design 2026-12-02 §6).

* ``planned_items``: templated sentences (TR/EN) for the six composable tools. Like every
  evidence sentence, a sentence holds only numbers and dates copied from the tool output;
  the tool's ``definition`` is an item of its own, so a definition difference can be cited.
* ``planned_evidence``: the run's evidence with the committed set = the scenario's minimum
  (the label's evidence, PDF §25) plus every item of a call linked to a sub-question; and the
  groups the explanation sees: one per sub-question (items of the tools that serve its
  ``kind`` first), then the label evidence. Lines beyond ``MAX_LINES`` are dropped, the
  secondary rows first; one summary line per call always stays.
* ``label_evidence``: what the action label and the gate judge — the legacy committed rule
  over the calls on the intent's subject (a peer's or another period's sub-question call
  never moves the label).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from datetime import date

from bist_harness.harness.evidence import Evidence, _Formatter, build_evidence
from bist_harness.harness.plan import Plan

MAX_LINES = 80
LABEL_GROUP = "LABEL"

# The tools that serve a sub-question's kind: their items lead its group (§6).
KIND_TOOLS: dict[str, tuple[str, ...]] = {
    "RETURN": (
        "window_stats",
        "laggard_catchup",
        "seasonality",
        "return_distribution",
        "correlation",
    ),
    "EXTREMES": ("window_stats", "return_distribution"),
    "LEVEL": ("indicator_values", "find_support_resistance"),
    "EVENTS": (
        "find_divergences",
        "find_squeezes",
        "scan_events",
        "laggard_catchup",
        "detect_reversal_events",
        "test_weekday_pattern",
        "indicator_values",
        "indicator_agreement",
    ),
    "BACKTEST": ("backtest_rule",),
    "PATTERN": ("find_squeezes", "find_divergences", "scan_events", "indicator_agreement"),
    "LABEL": ("detect_reversal_events", "scan_events", "indicator_values", "run_backtest"),
    "JUDGEMENT": (),
}

_WORDS = {
    "tr": {
        "UP": "yukarı",
        "DOWN": "aşağı",
        "BEARISH": "negatif (düşüş yönlü)",
        "BULLISH": "pozitif (yükseliş yönlü)",
        "yes": "evet",
        "no": "hayır",
        "NO_EARLIER_PIVOT": "karşılaştırılacak önceki pivot yok",
        "PIVOTS_TOO_FAR_APART": "önceki pivot çok uzakta",
        "PRICE_NOT_HIGHER": "fiyat önceki tepeden düşük",
        "PRICE_NOT_LOWER": "fiyat önceki dipten yüksek",
        "RSI_NOT_LOWER": "RSI önceki tepedekinden düşük değil",
        "RSI_NOT_HIGHER": "RSI önceki dipteki değerden yüksek değil",
        "EXIT_CONDITION": "çıkış koşulu",
        "HOLD_DAYS": "en uzun tutma süresi doldu",
        "PERIOD_END": "dönem sonu",
        "NEXT_OPEN_EXIT": "ertesi gün açılışında",
        "NO_NEXT_DAY": "veride ertesi gün yok, kapanışta",
    },
    "en": {
        "UP": "up",
        "DOWN": "down",
        "BEARISH": "bearish",
        "BULLISH": "bullish",
        "yes": "yes",
        "no": "no",
        "NO_EARLIER_PIVOT": "no earlier pivot to compare",
        "PIVOTS_TOO_FAR_APART": "the earlier pivot is too far away",
        "PRICE_NOT_HIGHER": "the price is below the earlier peak",
        "PRICE_NOT_LOWER": "the price is above the earlier trough",
        "RSI_NOT_LOWER": "RSI is not lower than at the earlier peak",
        "RSI_NOT_HIGHER": "RSI is not higher than at the earlier trough",
        "EXIT_CONDITION": "exit condition",
        "HOLD_DAYS": "longest hold reached",
        "PERIOD_END": "period end",
        "NEXT_OPEN_EXIT": "at the next day's open",
        "NO_NEXT_DAY": "no next day in the data, at the close",
    },
}


def _num(value, language: str) -> str:
    return _Formatter(language).format_field(value, "") if value is not None else "-"


def _pct(value, language: str) -> str:
    text = _num(value, language)
    return f"%{text}" if language == "tr" else f"{text}%"


def _w(key: str, language: str) -> str:
    return _WORDS[language].get(key, key)


def _has(*values) -> bool:
    return all(v is not None for v in values)


Item = tuple[str, object, str]


# --- window_stats ---------------------------------------------------------------------------
def _window_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    for row in out.get("results") or []:
        t, label = row.get("ticker"), row.get("label")
        key = f"results[{t}|{label}]"
        if _has(row.get("return_pct"), row.get("first_date")):
            text = (
                f"{t}, {label} döneminde ({row['first_date']} – {row['last_date']}) kapanıştan "
                f"kapanışa {_pct(row['return_pct'], lang)} getiri sağladı "
                f"({_num(row['first_close'], lang)} → {_num(row['last_close'], lang)})."
                if tr
                else f"{t} returned {_pct(row['return_pct'], lang)} close to close in period "
                f"{label} ({row['first_date']} – {row['last_date']}; "
                f"{_num(row['first_close'], lang)} → {_num(row['last_close'], lang)})."
            )
            items.append((f"{key}.return_pct", row["return_pct"], text))
        elif row.get("rows") == 0:
            text = (
                f"{t} için {label} döneminde ({row['start']} – {row['end']}) fiyat verisi yok."
                if tr
                else f"{t} has no price data in period {label} ({row['start']} – {row['end']})."
            )
            items.append((f"{key}.rows", 0, text))
        for name, tr_word, en_word in (
            ("peak", "en yüksek", "highest"),
            ("trough", "en düşük", "lowest"),
        ):
            point = row.get(name)
            if point:
                text = (
                    f"{t}, {label} döneminin {tr_word} kapanışı {point['date']} tarihinde "
                    f"{_num(point['close'], lang)}."
                    if tr
                    else f"{t}'s {en_word} close of period {label} was "
                    f"{_num(point['close'], lang)} on {point['date']}."
                )
                items.append((f"{key}.{name}", point["close"], text))
        dd = row.get("max_drawdown")
        if dd:
            back = dd.get("recovery_date")
            if tr:
                after = (
                    f"; zirve kapanışına {back} tarihinde döndü"
                    if back
                    else "; dönem sonuna kadar zirve kapanışına dönmedi"
                )
            else:
                after = (
                    f"; it closed back at the peak on {back}"
                    if back
                    else "; it did not close back at the peak by the period's end"
                )
            if "recovery_date" not in dd:  # an output from before G-36
                after = ""
            text = (
                f"{t}, {label} döneminde en büyük düşüş (maksimum düşüş) {_pct(dd['pct'], lang)}: "
                f"{dd['peak_date']} zirvesinden ({_num(dd['peak_close'], lang)}) "
                f"{dd['trough_date']} dibine ({_num(dd['trough_close'], lang)}){after}."
                if tr
                else f"{t}'s maximum drawdown in period {label} was {_pct(dd['pct'], lang)}, "
                f"from the {dd['peak_date']} peak ({_num(dd['peak_close'], lang)}) to the "
                f"{dd['trough_date']} trough ({_num(dd['trough_close'], lang)}){after}."
            )
            items.append((f"{key}.max_drawdown", dd["pct"], text))
        if row.get("volatility_pct") is not None:
            vol = _pct(row["volatility_pct"], lang)
            text = (
                f"{t}, {label} döneminde yıllıklandırılmış volatilite {vol} (günlük kapanış "
                "getirilerinin standart sapmasından)."
                if tr
                else f"{t}'s annualised volatility in period {label} was {vol} (from the "
                "standard deviation of the daily close-to-close returns)."
            )
            items.append((f"{key}.volatility_pct", row["volatility_pct"], text))
        for name in ("rise_from_low", "fall_from_high"):
            move = row.get(name)
            if not move:
                continue
            rise = name == "rise_from_low"
            a_date, a_close = (
                (move["low_date"], move["low_close"])
                if rise
                else (move["high_date"], move["high_close"])
            )
            b_date, b_close = (
                (move["high_date"], move["high_close"])
                if rise
                else (move["low_date"], move["low_close"])
            )
            if tr:
                what = (
                    "dibinden sonraki en yüksek kapanışa yükseliş"
                    if rise
                    else ("zirvesinden sonraki en düşük kapanışa düşüş")
                )
                text = (
                    f"{t}, {label} döneminin {what}: {a_date} ({_num(a_close, lang)}) → {b_date} "
                    f"({_num(b_close, lang)}), {_pct(move['pct'], lang)}, "
                    f"{move['trading_days']} işlem günü."
                )
            else:
                what = (
                    "rise from the period low to the highest close after it"
                    if rise
                    else ("fall from the period high to the lowest close after it")
                )
                text = (
                    f"{t}'s {what} in period {label}: {a_date} ({_num(a_close, lang)}) → "
                    f"{b_date} ({_num(b_close, lang)}), {_pct(move['pct'], lang)}, "
                    f"{move['trading_days']} trading days."
                )
            items.append((f"{key}.{name}", move["pct"], text))
            state = _move_state_item(move, rise, f"{key}.{name}", t, label, lang)
            if state:
                items.append(state)
        for name, tr_word, en_word in (
            ("best_window", "en yüksek", "highest"),
            ("worst_window", "en düşük", "lowest"),
        ):
            span = row.get(name)
            if not span:
                continue
            text = (
                f"{t}, {label} döneminde {span['trading_days']} işlem günlük {tr_word} getirili "
                f"aralık: {span['start_date']} ({_num(span['start_close'], lang)}) → "
                f"{span['end_date']} ({_num(span['end_close'], lang)}), "
                f"{_pct(span['pct'], lang)}."
                if tr
                else f"{t}'s {span['trading_days']}-trading-day span with the {en_word} return "
                f"in period {label}: {span['start_date']} ({_num(span['start_close'], lang)}) → "
                f"{span['end_date']} ({_num(span['end_close'], lang)}), {_pct(span['pct'], lang)}."
            )
            items.append((f"{key}.{name}", span["pct"], text))
    for rank in out.get("ranking") or []:
        order = rank.get("order") or []
        listed = " > ".join(f"{r['ticker']} {_pct(r['return_pct'], lang)}" for r in order)
        text = (
            f"{rank['period']} döneminde getiri sıralaması (en iyiden en kötüye): {listed}."
            if tr
            else f"Return ranking in period {rank['period']} (best to worst): {listed}."
        )
        items.append(
            (f"ranking[{rank['period']}]", order[0]["return_pct"] if order else None, text)
        )
    for row in out.get("excess") or []:
        text = (
            f"{row['period']} döneminde {row['ticker']} getirisi eksi {row['versus']} getirisi "
            f"= {_num(row['excess_pp'], lang)} puan (fazla getiri)."
            if tr
            else f"In period {row['period']}, {row['ticker']}'s return minus {row['versus']}'s "
            f"= {_num(row['excess_pp'], lang)} percentage points (excess return)."
        )
        key = f"excess[{row['period']}|{row['ticker']}|{row['versus']}]"
        items.append((key, row["excess_pp"], text))
    return items


def _move_state_item(move: dict, rise: bool, key: str, t, label, lang: str) -> Item | None:
    """RSI, %B and the volume ratio at both ends of a rise or fall, the mean volume ratio
    over it (decision G-33); the move's start comes first."""
    if "at_low" not in move or "at_high" not in move:
        return None
    tr = lang == "tr"
    ends = [("low", "dipte", "at the low"), ("high", "zirvede", "at the high")]
    if not rise:
        ends.reverse()
    parts = []
    for end, tr_word, en_word in ends:
        values = move[f"at_{end}"]
        rsi = _num(values.get("RSI_14"), lang)
        pb = _num(values.get("BB_PERCENT_B"), lang)
        vol = _num(values.get("VOLUME_RATIO_20"), lang)
        parts.append(
            f"{tr_word} ({move[f'{end}_date']}) RSI(14) {rsi}, %B {pb}, hacim / 20 günlük "
            f"ortalama {vol}"
            if tr
            else f"{en_word} ({move[f'{end}_date']}) RSI(14) {rsi}, %B {pb}, volume / 20-day "
            f"average {vol}"
        )
    mean = _num(move.get("mean_volume_ratio"), lang)
    if tr:
        what = "dipten zirveye yükselişinde" if rise else "zirveden dibe düşüşünde"
        text = (
            f"{t}, {label} döneminin {what} göstergeler: {'; '.join(parts)}; hareket boyunca "
            f"ortalama hacim oranı {mean}."
        )
    else:
        what = "rise from the low to the high" if rise else "fall from the high to the low"
        text = (
            f"{t}'s indicators over the {what} in period {label}: {'; '.join(parts)}; mean "
            f"volume ratio over the move {mean}."
        )
    end_state = move["at_high" if rise else "at_low"]
    return (f"{key}.state", end_state.get("RSI_14"), text)


# --- indicator_values -----------------------------------------------------------------------
def _indicator_items(out: dict, lang: str, fields: Sequence[str] | None = None) -> list[Item]:
    """Values at the asked point, then the period summary. The RSI and band lines (day
    counts and date lists) follow the asked fields (decision G-31: the explanation copies
    every line, so RSI date lists under a band-only call lengthen the answer and answer
    nothing); no fields, all of them. The SMA200 regime line and the volume peak always stay:
    two short lines that carry the context of a "why" or regime part (dev D08)."""
    items: list[Item] = []
    tr = lang == "tr"
    t = out.get("ticker")
    asked = set(fields or ())
    rsi = not asked or "RSI_14" in asked
    band = not asked or any(f.startswith("BB_") for f in asked)
    for period in out.get("periods") or []:
        label = period.get("label")
        key = f"periods[{label}]"
        if period.get("rows") == 0:
            text = (
                f"{t} için {label} döneminde fiyat verisi yok."
                if tr
                else f"{t} has no price data in period {label}."
            )
            items.append((f"{key}.rows", 0, text))
            continue
        for row in period.get("values") or []:
            shown = ", ".join(
                f"{name} {_num(value, lang)}"
                for name, value in row.items()
                if name != "date" and value is not None
            )
            if not shown:
                continue
            text = (
                f"{t}, {row['date']} tarihinde: {shown}."
                if tr
                else f"{t} on {row['date']}: {shown}."
            )
            first = next((v for k, v in row.items() if k != "date" and v is not None), None)
            items.append((f"{key}.values[{row['date']}]", first, text))
        s = period.get("summary") or {}
        if rsi and s.get("rsi_max"):
            mx, mn = s["rsi_max"], s["rsi_min"]
            text = (
                f"{t}, {label} döneminde ({period['first_date']} – {period['last_date']}) RSI(14) "
                f"en yüksek {_num(mx['value'], lang)} ({mx['date']}), en düşük "
                f"{_num(mn['value'], lang)} ({mn['date']})."
                if tr
                else f"{t}'s RSI(14) in period {label} ({period['first_date']} – "
                f"{period['last_date']}) peaked at {_num(mx['value'], lang)} ({mx['date']}) "
                f"and bottomed at {_num(mn['value'], lang)} ({mn['date']})."
            )
            items.append((f"{key}.rsi_max", mx["value"], text))
        rsi_text = (
            f"RSI(14) 70'in üzerinde {s.get('days_rsi_above_70', 0)} gün, 80'in üzerinde "
            f"{s.get('days_rsi_above_80', 0)} gün, 30'un altında {s.get('days_rsi_below_30', 0)} "
            f"gün, 20'nin altında {s.get('days_rsi_below_20', 0)} gün"
            if tr
            else f"{t}'s RSI(14) was above 70 on {s.get('days_rsi_above_70', 0)} days, above 80 "
            f"on {s.get('days_rsi_above_80', 0)}, below 30 on {s.get('days_rsi_below_30', 0)} "
            f"and below 20 on {s.get('days_rsi_below_20', 0)}"
        )
        owner = "the" if rsi else f"{t}'s"  # a band-only sentence names the stock here
        band_text = (
            f"kapanış üst bandın üzerinde {s.get('days_close_above_upper_band', 0)} gün, alt "
            f"bandın altında {s.get('days_close_below_lower_band', 0)} gün"
            if tr
            else f"{owner} close was above the upper band on "
            f"{s.get('days_close_above_upper_band', 0)} days and below the lower band on "
            f"{s.get('days_close_below_lower_band', 0)}"
        )
        parts = [p for p, on in ((rsi_text, rsi), (band_text, band)) if on]
        if parts:
            text = (
                f"{t}, {label} döneminde {'; '.join(parts)}."
                if tr
                else f"In period {label}, {'; '.join(parts)}."
            )
            first = (
                s.get("days_rsi_above_70", 0) if rsi else s.get("days_close_above_upper_band", 0)
            )
            items.append((f"{key}.day_counts", first, text))
        for name, tr_text, en_text in (
            ("rsi_above_80", "RSI(14) 80'in üzerinde olduğu günler", "Days with RSI(14) above 80"),
            ("rsi_above_70", "RSI(14) 70'in üzerinde olduğu günler", "Days with RSI(14) above 70"),
            ("rsi_below_30", "RSI(14) 30'un altında olduğu günler", "Days with RSI(14) below 30"),
            (
                "close_above_upper_band",
                "Kapanışın üst bandın üzerinde olduğu günler",
                "Days closing above the upper band",
            ),
            (
                "close_below_lower_band",
                "Kapanışın alt bandın altında olduğu günler",
                "Days closing below the lower band",
            ),
        ):
            dates = s.get(f"dates_{name}") or []
            if not dates or not (rsi if name.startswith("rsi") else band):
                continue
            count = s.get(f"days_{name}", len(dates))
            more = (
                (f" (ilk {len(dates)} / {count})" if tr else f" (first {len(dates)} of {count})")
                if count > len(dates)
                else ""
            )
            text = (
                f"{t}, {label}: {tr_text}{more}: {', '.join(dates)}."
                if tr
                else f"{t}, {label}: {en_text}{more}: {', '.join(dates)}."
            )
            items.append((f"{key}.dates_{name}", count, text))
        if s.get("share_close_above_sma200_pct") is not None:
            a, b = s["share_close_above_sma200_pct"], s["share_sma50_above_sma200_pct"]
            text = (
                f"{t}, {label} döneminde kapanış günlerin {_pct(a, lang)}'inde SMA200'ün "
                f"üzerinde; SMA50 günlerin {_pct(b, lang)}'inde SMA200'ün üzerinde (rejim tanımı)."
                if tr
                else f"In period {label}, {t} closed above its SMA200 on {_pct(a, lang)} of the "
                f"days and its SMA50 was above the SMA200 on {_pct(b, lang)} (a regime measure)."
            )
            items.append((f"{key}.share_close_above_sma200_pct", a, text))
        if s.get("volume_ratio_max"):
            v = s["volume_ratio_max"]
            text = (
                f"{t}, {label} döneminde hacmin 20 günlük ortalamasına oranı en yüksek "
                f"{_num(v['value'], lang)} ({v['date']})."
                if tr
                else f"{t}'s highest volume / 20-day average volume in period {label} was "
                f"{_num(v['value'], lang)} ({v['date']})."
            )
            items.append((f"{key}.volume_ratio_max", v["value"], text))
    return items


# --- scan_events ----------------------------------------------------------------------------
def _scan_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    t, rule = out.get("ticker"), out.get("conditions")
    for period in out.get("periods") or []:
        label = period.get("label")
        key = f"periods[{label}]"
        text = (
            f"{t}, {label} döneminde ({period['start']} – {period['end']}) koşul ({rule}) "
            f"{period.get('event_days', 0)} işlem gününde sağlandı; bu günler "
            f"{period.get('episode_count', 0)} olay oluşturdu."
            if tr
            else f"In period {label} ({period['start']} – {period['end']}), {t} met the "
            f"condition ({rule}) on {period.get('event_days', 0)} trading days, forming "
            f"{period.get('episode_count', 0)} events."
        )
        items.append((f"{key}.event_days", period.get("event_days", 0), text))
        for h in period.get("horizons") or []:
            if not h.get("count"):
                continue
            text = (
                f"{t}, {label} döneminde olaylardan {h['days']} işlem günü sonraki getiri "
                f"({h['count']} olay): ortalama {_pct(h['mean_pct'], lang)}, medyan "
                f"{_pct(h['median_pct'], lang)}, başarı oranı {_pct(h['success_rate_pct'], lang)}, "
                f"negatif getiri oranı {_pct(h.get('negative_rate_pct'), lang)}."
                if tr
                else f"{t}, period {label}: return {h['days']} trading days after the events "
                f"({h['count']} events): mean {_pct(h['mean_pct'], lang)}, median "
                f"{_pct(h['median_pct'], lang)}, success rate {_pct(h['success_rate_pct'], lang)}, "
                f"negative-return rate {_pct(h.get('negative_rate_pct'), lang)}."
            )
            items.append((f"{key}.horizon[{h['days']}].mean_pct", h["mean_pct"], text))
        for group in period.get("groups") or []:
            items += _split_items(t, label, out.get("split"), group, key, lang)
        for ep in period.get("episodes") or []:
            forward = ", ".join(
                f"{d} {'gün' if tr else 'days'} {_pct(v, lang)}"
                for d, v in (ep.get("forward") or {}).items()
                if v is not None
            )
            span = ep["start"] if ep["start"] == ep["end"] else f"{ep['start']} – {ep['end']}"
            text = (
                f"{t} olay {span} ({ep['days']} gün): ilk gün kapanış {_num(ep['close'], lang)}, "
                f"RSI {_num(ep['rsi'], lang)}, %B {_num(ep['percent_b'], lang)}; sonraki getiri: "
                f"{forward or 'veri yok'}."
                if tr
                else f"{t} event {span} ({ep['days']} days): first-day close "
                f"{_num(ep['close'], lang)}, RSI {_num(ep['rsi'], lang)}, %B "
                f"{_num(ep['percent_b'], lang)}; forward return: {forward or 'no data'}."
            )
            items.append((f"{key}.episodes[{ep['start']}]", ep["close"], text))
    return items


_SPLIT_WORDS = {
    True: ("sağlanırken", "held"),
    False: ("sağlanmazken", "did not hold"),
    None: ("tanımsızken", "was undefined"),
}


def _split_items(t, label, rule, group: dict, key: str, lang: str) -> list[Item]:
    """One group of a split scan (G-18): its event count and its forward statistics."""
    tr = lang == "tr"
    holds = group.get("holds")
    tr_word, en_word = _SPLIT_WORDS[holds]
    gkey = f"{key}.groups[{holds}]"
    days = ", ".join(group.get("first_days") or [])
    count = group.get("episode_count", 0)
    if tr:
        listed = f" (ilk günler: {days})" if days else ""
        text = f"{t}, {label} döneminde olayın ilk günü {rule} koşulu {tr_word} {count} olay oluştu{listed}."
    else:
        listed = f" (first days: {days})" if days else ""
        text = f"{t}, period {label}: {count} events began on a day when {rule} {en_word}{listed}."
    items: list[Item] = [(f"{gkey}.episode_count", count, text)]
    for h in group.get("horizons") or []:
        if not h.get("count"):
            continue
        text = (
            f"{t}, {label} döneminde {rule} koşulu {tr_word} başlayan olaylardan {h['days']} "
            f"işlem günü sonraki getiri ({h['count']} olay): ortalama "
            f"{_pct(h['mean_pct'], lang)}, medyan {_pct(h['median_pct'], lang)}, başarı oranı "
            f"{_pct(h['success_rate_pct'], lang)}, negatif getiri oranı "
            f"{_pct(h.get('negative_rate_pct'), lang)}."
            if tr
            else f"{t}, period {label}, events that began when {rule} {en_word}: return "
            f"{h['days']} trading days later ({h['count']} events): mean "
            f"{_pct(h['mean_pct'], lang)}, median {_pct(h['median_pct'], lang)}, success rate "
            f"{_pct(h['success_rate_pct'], lang)}, negative-return rate "
            f"{_pct(h.get('negative_rate_pct'), lang)}."
        )
        items.append((f"{gkey}.horizon[{h['days']}].mean_pct", h["mean_pct"], text))
    return items


# --- laggard_catchup ------------------------------------------------------------------------
_GROUP_WORDS = {
    "LAGGARD": ("Geride kalanların", "Laggards' "),
    "LEADER": ("Öndekilerin (kontrol grubu)", "Leaders' (control group)"),
}


def _pp(value, lang: str) -> str:
    return f"{_num(value, lang)} {'puan' if lang == 'tr' else 'pp'}"


def _laggard_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    sector, bench, market = out.get("sector"), out.get("benchmark"), out.get("market")
    lookback = out.get("lookback_days")
    members = ", ".join(out.get("members") or [])
    checked, used = out.get("dates_checked", 0), out.get("dates_used", 0)
    if market:
        text = (
            f"{sector} sektöründe ({members}) {out['start']} – {out['end']} arasındaki "
            f"{checked} ay sonunun {used} tanesinde {bench} son {lookback} işlem günü "
            f"getirisinde {market} endeksini geçti; çalışma bu ay sonlarını kullanır."
            if tr
            else f"In the {sector} sector ({members}), {bench} beat {market} over the last "
            f"{lookback} trading days on {used} of {checked} month ends from {out['start']} "
            f"to {out['end']}; the study uses those month ends."
        )
    else:
        text = (
            f"{sector} sektöründe ({members}) {out['start']} – {out['end']} arasındaki "
            f"{checked} ay sonu {bench} ile karşılaştırıldı (son {lookback} işlem günü)."
            if tr
            else f"In the {sector} sector ({members}), {checked} month ends from "
            f"{out['start']} to {out['end']} were compared with {bench} (last {lookback} "
            "trading days)."
        )
    items.append(("dates_used", used, text))
    reference = out.get("reference_members") or []
    if reference:
        names = ", ".join(reference)
        text = (
            f"{names} sektörün referans hisseleridir (30 hisselik çalışma evreninin dışında); "
            "yalnız sektör karşılaştırmasında kullanılır."
            if tr
            else f"{names} are the sector's reference stocks (outside the 30-stock study "
            "universe), used only for the sector comparison."
        )
        items.append(("reference_members", names, text))
    for group in out.get("groups") or []:
        tr_word, en_word = _GROUP_WORDS[group["group"]]
        en_word = en_word.strip()
        for h in group.get("horizons") or []:
            gkey = f"groups[{group['group']}].horizon[{h['days']}]"
            if not h.get("count"):
                text = (
                    f"{tr_word} {h['days']} işlem günü sonraki fazla getirisi için gözlem yok."
                    if tr
                    else f"{en_word} excess return {h['days']} trading days later: no observations."
                )
                items.append((f"{gkey}.count", 0, text))
                continue
            text = (
                f"{tr_word} {h['days']} işlem günü sonraki {bench} getirisine göre fazla "
                f"getirisi ({h['count']} gözlem, {h['dates']} ay sonu): ortalama "
                f"{_pp(h['mean_excess_pp'], lang)}, medyan {_pp(h['median_excess_pp'], lang)}, "
                f"başarı oranı (fazla getiri sıfırın üzerinde) {_pct(h['success_rate_pct'], lang)}."
                if tr
                else f"{en_word} excess return over {bench} {h['days']} trading days later "
                f"({h['count']} observations, {h['dates']} month ends): mean "
                f"{_pp(h['mean_excess_pp'], lang)}, median {_pp(h['median_excess_pp'], lang)}, "
                f"success rate (excess above zero) {_pct(h['success_rate_pct'], lang)}."
            )
            items.append((f"{gkey}.mean_excess_pp", h["mean_excess_pp"], text))
    missed = [d["date"] for d in out.get("dates") or [] if not d.get("gate")]
    if missed and market:
        text = (
            f"{bench} şu ay sonlarında {market} endeksini geçemediği için kullanılmadı: "
            f"{', '.join(missed)}."
            if tr
            else f"Month ends not used because {bench} did not beat {market}: {', '.join(missed)}."
        )
        items.append(("dates[gate=false]", len(missed), text))
    for row in out.get("dates") or []:
        if not row.get("gate"):
            continue
        lags = []
        for lag in row.get("laggards") or []:
            excess = ", ".join(
                f"{d} {'gün' if tr else 'days'} {_pp(v, lang)}"
                for d, v in (lag.get("excess") or {}).items()
                if v is not None
            )
            lags.append(f"{lag['ticker']} {_pct(lag['lookback_pct'], lang)} ({excess or '-'})")
        market_part = f", {market} {_pct(row.get('market_lookback_pct'), lang)}" if market else ""
        listed = "; ".join(lags)
        if tr:
            text = (
                f"{row['date']} ay sonu: {bench} son {lookback} gün "
                f"{_pct(row['benchmark_lookback_pct'], lang)}{market_part}; geride kalanlar ve "
                f"sonraki fazla getirileri: {listed or 'yok'}."
            )
        else:
            text = (
                f"Month end {row['date']}: {bench} last {lookback} days "
                f"{_pct(row['benchmark_lookback_pct'], lang)}{market_part}; laggards and their "
                f"later excess returns: {listed or 'none'}."
            )
        items.append((f"dates[{row['date']}]", row["benchmark_lookback_pct"], text))
    return items


# --- backtest_rule --------------------------------------------------------------------------
def _rule_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    t, rule = out.get("ticker"), out.get("conditions")
    exit_rule = out.get("exit_conditions")
    hold = out.get("hold_days")
    if exit_rule:
        hold_tr = f"çıkış {exit_rule}, en çok {hold} gün"
        hold_en = f"exit {exit_rule}, at most {hold} days"
    else:
        hold_tr, hold_en = f"{hold} gün tut", f"hold {hold} days"
    for period in out.get("periods") or []:
        label = period.get("label")
        key = f"periods[{label}]"
        bh = _pct(period.get("buy_and_hold_pct"), lang)
        if period.get("trade_count"):
            text = (
                f"{t} kuralı ({rule}; giriş {out.get('entry')}, {hold_tr}), "
                f"{label} döneminde ({period['start']} – {period['end']}): "
                f"{period['trade_count']} işlem, kazanma oranı {_pct(period['win_rate_pct'], lang)}, "
                f"maliyet sonrası toplam getiri {_pct(period['total_net_return_pct'], lang)}, "
                f"işlem başı ortalama {_pct(period['average_trade_pct'], lang)}; aynı dönemde al-tut "
                f"getirisi {bh}; fark {_num(period['excess_vs_buy_and_hold_pp'], lang)} puan."
                if tr
                else f"{t} rule ({rule}; entry {out.get('entry')}, {hold_en}), "
                f"period {label} ({period['start']} – {period['end']}): "
                f"{period['trade_count']} trades, win rate {_pct(period['win_rate_pct'], lang)}, "
                f"total return after costs {_pct(period['total_net_return_pct'], lang)}, average "
                f"trade {_pct(period['average_trade_pct'], lang)}; buy-and-hold {bh}; difference "
                f"{_num(period['excess_vs_buy_and_hold_pp'], lang)} percentage points."
            )
            items.append((f"{key}.total_net_return_pct", period["total_net_return_pct"], text))
        else:
            text = (
                f"{t} kuralı ({rule}) {label} döneminde ({period['start']} – {period['end']}) "
                f"hiç işlem üretmedi (0 işlem); aynı dönemde al-tut getirisi {bh}."
                if tr
                else f"{t} rule ({rule}) made no trade (0 trades) in period {label} "
                f"({period['start']} – {period['end']}); buy-and-hold {bh}."
            )
            items.append((f"{key}.trade_count", 0, text))
        for trade in period.get("trades") or []:
            why = _w(trade.get("exit_reason", ""), lang) if trade.get("exit_reason") else ""
            if trade.get("exit_note"):
                why = f"{why}, {_w(trade['exit_note'], lang)}"
            elif (
                trade.get("exit_reason") == "EXIT_CONDITION"
                and out.get("exit_timing") == "NEXT_OPEN"
            ):
                why = f"{why}, {_w('NEXT_OPEN_EXIT', lang)}"
            why_text = f" ({why})" if why else ""
            text = (
                f"{t} işlem: sinyal {trade['signal_date']}, giriş {trade['entry_date']} "
                f"({_num(trade['entry_price'], lang)}), çıkış {trade['exit_date']} "
                f"({_num(trade['exit_price'], lang)}){why_text}, net "
                f"{_pct(trade['net_return_pct'], lang)}."
                if tr
                else f"{t} trade: signal {trade['signal_date']}, entry {trade['entry_date']} "
                f"({_num(trade['entry_price'], lang)}), exit {trade['exit_date']} "
                f"({_num(trade['exit_price'], lang)}){why_text}, net "
                f"{_pct(trade['net_return_pct'], lang)}."
            )
            items.append((f"{key}.trades[{trade['signal_date']}]", trade["net_return_pct"], text))
        if period.get("signals_not_traded"):
            n = period["signals_not_traded"]
            text = (
                f"{label} döneminde çıkışı dönem sonundan sonraya düşen {n} sinyal işleme "
                "dönüştürülmedi."
                if tr
                else f"In period {label}, {n} signals whose exit fell after the period end "
                "were not traded."
            )
            items.append((f"{key}.signals_not_traded", n, text))
    return items


# --- seasonality, return_distribution, correlation (G-19) ------------------------------------
_MONTHS = {
    "tr": (
        "Ocak",
        "Şubat",
        "Mart",
        "Nisan",
        "Mayıs",
        "Haziran",
        "Temmuz",
        "Ağustos",
        "Eylül",
        "Ekim",
        "Kasım",
        "Aralık",
    ),
    "en": (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ),
}


def _month_name(number, lang: str) -> str:
    return _MONTHS[lang][int(number) - 1] if number else "-"


def _season_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    t = out.get("ticker")
    best, worst = out.get("best_month_of_year"), out.get("worst_month_of_year")
    if best:
        text = (
            f"{t}, {out['start']} – {out['end']} arasında ({out['month_count']} ay) ortalama "
            f"getirisi en yüksek takvim ayı {_month_name(best, lang)}, en düşük "
            f"{_month_name(worst, lang)}."
            if tr
            else f"{t}, {out['start']} – {out['end']} ({out['month_count']} months): the "
            f"calendar month with the highest mean return is {_month_name(best, lang)}, the "
            f"lowest {_month_name(worst, lang)}."
        )
        items.append(("best_month_of_year", best, text))
    for row in out.get("calendar_months") or []:
        name = _month_name(row["month_of_year"], lang)
        b, w = row["best"], row["worst"]
        text = (
            f"{t} {name} ayları ({row['count']} yıl): ortalama {_pct(row['mean_pct'], lang)}, "
            f"medyan {_pct(row['median_pct'], lang)}, pozitif oran "
            f"{_pct(row['positive_rate_pct'], lang)}; en iyi {b['month']} "
            f"{_pct(b['return_pct'], lang)}, en kötü {w['month']} {_pct(w['return_pct'], lang)}."
            if tr
            else f"{t} in {name} ({row['count']} years): mean {_pct(row['mean_pct'], lang)}, "
            f"median {_pct(row['median_pct'], lang)}, positive share "
            f"{_pct(row['positive_rate_pct'], lang)}; best {b['month']} "
            f"{_pct(b['return_pct'], lang)}, worst {w['month']} {_pct(w['return_pct'], lang)}."
        )
        items.append((f"calendar_months[{row['month_of_year']}].mean_pct", row["mean_pct"], text))
    years = out.get("years") or []
    if years:
        listed = ", ".join(f"{y['year']} {_pct(y['return_pct'], lang)}" for y in years)
        text = f"{t} yıllık getiriler: {listed}." if tr else f"{t} yearly returns: {listed}."
        items.append(("years", len(years), text))
    months = out.get("months") or []
    if months:
        listed = ", ".join(f"{m['month']} {_pct(m['return_pct'], lang)}" for m in months)
        text = f"{t} aylık getiriler: {listed}." if tr else f"{t} monthly returns: {listed}."
        items.append(("months", len(months), text))
    return items


def _distribution_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    t = out.get("ticker")
    if not out.get("days"):
        text = (
            f"{t} için {out['start']} – {out['end']} arasında günlük getiri yok."
            if tr
            else f"{t} has no daily returns from {out['start']} to {out['end']}."
        )
        return [("days", 0, text)]
    text = (
        f"{t}, {out['first_date']} – {out['last_date']} arasında {out['days']} günlük getiri: "
        f"toplam {_pct(out['total_return_pct'], lang)}, günlük ortalama "
        f"{_pct(out['mean_daily_pct'], lang)}, günlük oynaklık "
        f"{_pct(out['volatility_daily_pct'], lang)}, yıllık oynaklık "
        f"{_pct(out['volatility_annual_pct'], lang)}; {out['positive_days']} gün artı, "
        f"{out['negative_days']} gün eksi."
        if tr
        else f"{t}, {out['days']} daily returns from {out['first_date']} to "
        f"{out['last_date']}: total {_pct(out['total_return_pct'], lang)}, mean daily "
        f"{_pct(out['mean_daily_pct'], lang)}, daily volatility "
        f"{_pct(out['volatility_daily_pct'], lang)}, annual volatility "
        f"{_pct(out['volatility_annual_pct'], lang)}; {out['positive_days']} up days, "
        f"{out['negative_days']} down days."
    )
    items.append(("total_return_pct", out["total_return_pct"], text))
    for row in out.get("var") or []:
        text = (
            f"{t} için %{_num(row['confidence'], lang)} güvenle tarihsel günlük VaR "
            f"{_pct(row['var_pct'], lang)}, CVaR (beklenen kayıp) {_pct(row['cvar_pct'], lang)} "
            f"({row['tail_days']} kuyruk günü)."
            if tr
            else f"{t}: historical daily VaR at {_num(row['confidence'], lang)}% confidence "
            f"{_pct(row['var_pct'], lang)}, CVaR (expected shortfall) "
            f"{_pct(row['cvar_pct'], lang)} ({row['tail_days']} tail days)."
        )
        items.append((f"var[{row['confidence']}].var_pct", row["var_pct"], text))
    for name, tr_word, en_word in (
        ("best_days", "en iyi günler", "best days"),
        ("worst_days", "en kötü günler", "worst days"),
    ):
        rows = out.get(name) or []
        if rows:
            listed = ", ".join(f"{r['date']} {_pct(r['return_pct'], lang)}" for r in rows)
            text = f"{t} {tr_word}: {listed}." if tr else f"{t} {en_word}: {listed}."
            items.append((name, len(rows), text))
    for row in out.get("excluding") or []:
        both = row.get("without_both_pct")
        both_tr = f", ikisi birden çıkarılınca {_pct(both, lang)}" if both is not None else ""
        both_en = f", without both {_pct(both, lang)}" if both is not None else ""
        text = (
            f"{t} dönem getirisi en iyi {row['n']} gün çıkarılınca "
            f"{_pct(row['without_best_pct'], lang)}, en kötü {row['n']} gün çıkarılınca "
            f"{_pct(row['without_worst_pct'], lang)}{both_tr}."
            if tr
            else f"{t} period return without the best {row['n']} days "
            f"{_pct(row['without_best_pct'], lang)}, without the worst {row['n']} days "
            f"{_pct(row['without_worst_pct'], lang)}{both_en}."
        )
        items.append((f"excluding[{row['n']}].without_best_pct", row["without_best_pct"], text))
    return items


def _correlation_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    unit_tr = "haftalık" if out.get("frequency") == "WEEKLY" else "günlük"
    unit_en = "weekly" if out.get("frequency") == "WEEKLY" else "daily"
    for pair in out.get("pairs") or []:
        text = (
            f"{pair['a']} ile {pair['b']} arasında {out['start']} – {out['end']} {unit_tr} "
            f"getiri korelasyonu {_num(pair['correlation'], lang)} ({pair['observations']} gözlem)."
            if tr
            else f"Correlation of {unit_en} returns between {pair['a']} and {pair['b']} from "
            f"{out['start']} to {out['end']}: {_num(pair['correlation'], lang)} "
            f"({pair['observations']} observations)."
        )
        items.append((f"pairs[{pair['a']}|{pair['b']}].correlation", pair["correlation"], text))
    for row in out.get("betas") or []:
        text = (
            f"{row['ticker']} hissesinin {row['versus']} karşısındaki betası "
            f"{_num(row['beta'], lang)}."
            if tr
            else f"{row['ticker']}'s beta against {row['versus']}: {_num(row['beta'], lang)}."
        )
        items.append((f"betas[{row['ticker']}]", row["beta"], text))
    return items


# --- find_squeezes --------------------------------------------------------------------------
def _squeeze_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    t = out.get("ticker")
    if out.get("narrowest_date"):
        text = (
            f"{t}, {out['start']} – {out['end']} döneminde en dar Bollinger bant genişliği "
            f"{out['narrowest_date']} tarihinde {_pct(out['narrowest_width_pct'], lang)}; "
            f"daralma eşiği (dönemin yüzdelik {_num(out['width_percentile'], lang)} değeri) "
            f"{_pct(out['width_threshold_pct'], lang)}; {out['squeeze_count']} daralma bulundu."
            if tr
            else f"{t}'s narrowest Bollinger band width in {out['start']} – {out['end']} was "
            f"{_pct(out['narrowest_width_pct'], lang)} on {out['narrowest_date']}; the squeeze "
            f"threshold (the period's {_num(out['width_percentile'], lang)}th percentile) was "
            f"{_pct(out['width_threshold_pct'], lang)}; {out['squeeze_count']} squeezes found."
        )
        items.append(("narrowest_width_pct", out["narrowest_width_pct"], text))
    fd = out.get("forward_days")
    for sq in out.get("squeezes") or []:
        head = (
            f"{t} daralma {sq['start']} – {sq['end']} (en dar {sq['narrowest_date']}, "
            f"{_pct(sq['narrowest_width'], lang)})"
            if tr
            else f"{t} squeeze {sq['start']} – {sq['end']} (narrowest {sq['narrowest_date']}, "
            f"{_pct(sq['narrowest_width'], lang)})"
        )
        b = sq.get("breakout")
        if b:
            fake = _w("yes" if b["fake"] else "no", lang)
            fwd = _pct(b["forward_pct"], lang) if b.get("forward_pct") is not None else "-"
            text = (
                f"{head}: ilk kırılım {b['date']} tarihinde {_w(b['direction'], lang)} yönlü "
                f"(kapanış {_num(b['close'], lang)}); sahte kırılım (5 gün içinde orta banda "
                f"dönüş): {fake}; kırılımdan sonraki {fd} işlem günü getirisi {fwd}."
                if tr
                else f"{head}: first breakout {_w(b['direction'], lang)} on {b['date']} (close "
                f"{_num(b['close'], lang)}); fake (back through the middle band within 5 days): "
                f"{fake}; return {fd} trading days after the breakout {fwd}."
            )
            value = b.get("forward_pct")
        else:
            text = (
                f"{head}: sonraki 40 işlem gününde bant dışına kapanış yok."
                if tr
                else f"{head}: no close outside the bands in the next 40 trading days."
            )
            value = sq["narrowest_width"]
        items.append((f"squeezes[{sq['start']}]", value, text))
    if not out.get("squeezes") and not out.get("narrowest_date"):
        text = (
            f"{t} için {out.get('start')} – {out.get('end')} döneminde bant genişliği hesaplanamadı."
            if tr
            else f"No band width could be computed for {t} in {out.get('start')} – {out.get('end')}."
        )
        items.append(("squeeze_count", 0, text))
    return items


# --- find_divergences -----------------------------------------------------------------------
def _divergence_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    t, side, fd = out.get("ticker"), out.get("side"), out.get("forward_days")
    stats = ""
    if out.get("forward_mean_pct") is not None:
        stats = (
            f"; adaylardan {fd} işlem günü sonra ortalama {_pct(out['forward_mean_pct'], lang)}, "
            f"medyan {_pct(out['forward_median_pct'], lang)}"
            if tr
            else f"; {fd} trading days after the candidates: mean "
            f"{_pct(out['forward_mean_pct'], lang)}, median {_pct(out['forward_median_pct'], lang)}"
        )
    text = (
        f"{t}, {out['start']} – {out['end']} döneminde {_w(str(side), lang)} RSI uyumsuzluğu aday "
        f"sayısı {out['candidate_count']} ({out['checked_count']} pivot incelendi){stats}."
        if tr
        else f"{t} had {out['candidate_count']} {_w(str(side), lang)} RSI divergence candidates in "
        f"{out['start']} – {out['end']} ({out['checked_count']} pivots checked){stats}."
    )
    items.append(("candidate_count", out["candidate_count"], text))

    def previous(row: dict) -> str:
        prev = row.get("previous")
        if not prev:
            return ""
        return (
            f"önceki pivot {prev['date']} (fiyat {_num(prev['price'], lang)}, RSI "
            f"{_num(prev['rsi'], lang)})"
            if tr
            else f"earlier pivot {prev['date']} (price {_num(prev['price'], lang)}, RSI "
            f"{_num(prev['rsi'], lang)})"
        )

    def candidate(row: dict, fwd) -> str:
        fwd_text = (
            (
                f"; sonraki {fd} gün getirisi {_pct(fwd, lang)}"
                if tr
                else f"; {fd}-day return {_pct(fwd, lang)}"
            )
            if fwd is not None
            else ""
        )
        return (
            f"{t} aday {row['date']}: fiyat {_num(row['price'], lang)}, RSI "
            f"{_num(row['rsi'], lang)}; {previous(row)}{fwd_text}."
            if tr
            else f"{t} candidate {row['date']}: price {_num(row['price'], lang)}, RSI "
            f"{_num(row['rsi'], lang)}; {previous(row)}{fwd_text}."
        )

    forward = {c["date"]: c.get("forward_pct") for c in out.get("candidates") or []}
    for row in out.get("checked") or []:
        if row["reason"] == "CANDIDATE":
            text = candidate(row, forward.get(row["date"]))
        else:
            reason = _w(row["reason"], lang)
            tail = f"; {previous(row)}" if previous(row) else ""
            text = (
                f"{t} pivot {row['date']} (fiyat {_num(row['price'], lang)}, RSI "
                f"{_num(row['rsi'], lang)}) aday değil: {reason}{tail}."
                if tr
                else f"{t} pivot {row['date']} (price {_num(row['price'], lang)}, RSI "
                f"{_num(row['rsi'], lang)}) is not a candidate: {reason}{tail}."
            )
        items.append((f"checked[{row['date']}]", row["price"], text))
    # The tool lists at most 40 pivots; a candidate after them still gets its line (G-42).
    listed = {row["date"] for row in out.get("checked") or []}
    for cand in out.get("candidates") or []:
        if cand["date"] not in listed:
            items.append(
                (
                    f"checked[{cand['date']}]",
                    cand["price"],
                    candidate(cand, cand.get("forward_pct")),
                )
            )
    return items


# --- indicator_agreement ---------------------------------------------------------------------
_SIDE = {"tr": {1: "yukarı", -1: "aşağı", 0: "nötr"}, "en": {1: "up", -1: "down", 0: "neutral"}}


def _rate(value, days: int, lang: str) -> str:
    unit = "gün" if lang == "tr" else "days"
    if value is None:
        return f"yok (0 {unit})" if lang == "tr" else f"none (0 {unit})"
    return f"{_pct(value, lang)} ({days} {unit})"


def _agreement_items(out: dict, lang: str) -> list[Item]:
    items: list[Item] = []
    tr = lang == "tr"
    t, c = out.get("ticker"), out.get("counts") or {}
    if not out.get("days"):
        text = (
            f"{t} için {out['start']} – {out['end']} döneminde göstergelerin tanımlı olduğu gün yok."
            if tr
            else f"{t} has no day with the indicators defined from {out['start']} to {out['end']}."
        )
        return [("days", 0, text)]
    names = ", ".join(out.get("indicators") or [])
    text = (
        f"{t}, {out['start']} – {out['end']} döneminde {names} yönlerine göre {out['days']} "
        f"günün {c['disagreement']} gününde göstergeler çelişti (en az biri yukarı, biri "
        f"aşağı), {c['agreement']} gününde aynı yöndeydi ({c['agreement_up']} gün yukarı, "
        f"{c['agreement_down']} gün aşağı), {c['unclear']} gün belirsizdi."
        if tr
        else f"{t}, {out['start']} to {out['end']}, directions of {names}: the indicators "
        f"disagreed (at least one up and one down) on {c['disagreement']} of {out['days']} "
        f"days, agreed on {c['agreement']} days ({c['agreement_up']} up, "
        f"{c['agreement_down']} down) and were unclear on {c['unclear']} days."
    )
    items.append(("counts.disagreement", c["disagreement"], text))
    n = out.get("disagreement_episodes")
    if c["disagreement"]:
        text = (
            f"{t} çelişki günleri {n} ayrı dönem oluşturdu."
            if tr
            else f"{t}'s disagreement days form {n} separate episodes."
        )
        items.append(("disagreement_episodes", n, text))
    patterns = out.get("patterns") or []
    if patterns:
        side = _SIDE[lang]
        parts = [
            ", ".join(f"{k} {side[v]}" for k, v in row["pattern"].items())
            + (f" ({row['days']} gün)" if tr else f" ({row['days']} days)")
            for row in patterns
        ]
        text = (
            f"{t} için en sık çelişki desenleri: {'; '.join(parts)}."
            if tr
            else f"{t}'s most frequent disagreement patterns: {'; '.join(parts)}."
        )
        items.append(("patterns", patterns[0]["days"], text))
    for h in out.get("horizons") or []:
        d, key = h["days"], f"horizons[{h['days']}]"
        rows = h.get("indicators") or []
        dis = ", ".join(
            f"{r['indicator']} {_rate(r['hit_pct_disagreement'], r['days_disagreement'], lang)}"
            for r in rows
        )
        majority = _rate(h["majority_hit_pct"], h["majority_days"], lang)
        if c["disagreement"]:
            text = (
                f"{t} çelişki günlerinde göstergenin yönü ile sonraki {d} işlem günü getirisinin "
                f"işaretinin aynı olma oranı: {dis}; çoğunluk oyu {majority}."
                if tr
                else f"{t} on disagreement days, share of days whose direction had the sign of "
                f"the next {d} trading days' return: {dis}; majority vote {majority}."
            )
            items.append((f"{key}.disagreement", h["majority_hit_pct"], text))
        every = ", ".join(f"{r['indicator']} {_rate(r['hit_pct'], r['days'], lang)}" for r in rows)
        agreement = _rate(h["agreement_hit_pct"], h["agreement_days"], lang)
        base = _rate(h["base_rate_pct"], h["observed"], lang)
        text = (
            f"{t} tüm günlerde {d} günlük isabet: {every}; uyum günlerinde {agreement}; taban "
            f"oran (sonraki {d} işlem günü getirisi pozitif olan günlerin payı) {base}."
            if tr
            else f"{t} on all days, {d}-day hit rate: {every}; on agreement days {agreement}; "
            f"base rate (share of days with a positive {d}-day return) {base}."
        )
        items.append((f"{key}.all", h["base_rate_pct"], text))
        if h["agreement_up_days"] or h["agreement_down_days"]:
            up = _num(h["agreement_up_mean_pct"], lang)
            down = _num(h["agreement_down_mean_pct"], lang)
            text = (
                f"{t} yukarı uyumlu {h['agreement_up_days']} günde sonraki {d} işlem günü "
                f"ortalama getirisi %{up}, aşağı uyumlu {h['agreement_down_days']} günde %{down}."
                if tr
                else f"{t}'s mean next {d}-trading-day return: {up}% after "
                f"{h['agreement_up_days']} up-agreement days, {down}% after "
                f"{h['agreement_down_days']} down-agreement days."
            )
            items.append((f"{key}.agreement_means", h["agreement_up_mean_pct"], text))
    return items


BUILDERS = {
    "window_stats": _window_items,
    "indicator_values": _indicator_items,
    "scan_events": _scan_items,
    "laggard_catchup": _laggard_items,
    "seasonality": _season_items,
    "return_distribution": _distribution_items,
    "correlation": _correlation_items,
    "backtest_rule": _rule_items,
    "find_squeezes": _squeeze_items,
    "find_divergences": _divergence_items,
    "indicator_agreement": _agreement_items,
}


def _one_sentence(text: str) -> str:
    """A definition as one sentence (the validator reads ". " as a sentence end, and every
    sentence of an answer must cite an item)."""
    return text.strip().rstrip(".").replace(". ", "; ") + "."


def planned_items(call, language: str) -> list[Item]:
    """(field path, value, sentence) of a planned tool's output, the definition last."""
    out = call.output
    if call.tool == "indicator_values" and isinstance(call.arguments, dict):
        items = _indicator_items(out, language, call.arguments.get("fields"))
    else:
        items = BUILDERS[call.tool](out, language)
    definition = out.get("definition")
    if definition:
        lead = "Aracın tanımı" if language == "tr" else "Tool definition"
        sentence = _one_sentence(f"{lead} ({call.tool}): {definition}")
        items.append(("definition", call.tool, sentence))
    return items


# --- grouping -------------------------------------------------------------------------------
def subquestion_links(analysis) -> dict[str, list[int]]:
    """``{sub_id: [call seq, ...]}`` from the planned states' trail records."""
    links: dict[str, list[int]] = {}
    for record in analysis.trail:
        for sub_id, seqs in (record.detail.get("subquestion_calls") or {}).items():
            for seq in seqs:
                links.setdefault(sub_id, [])
                if seq not in links[sub_id]:
                    links[sub_id].append(seq)
    return links


def _result_ids(analysis, seqs: Sequence[int]) -> list[str]:
    by_seq = {c.seq: c for c in analysis.tool_calls}
    found = []
    for seq in seqs:
        call = by_seq.get(seq)
        output = call.output if call is not None else None
        if isinstance(output, dict) and isinstance(output.get("result_id"), str):
            found.append(output["result_id"])
    return found


# An EVENTS group with a divergence or squeeze list leaves the indicator summary out (G-42):
# those lists carry each event's forward return, and the summary a per-state turn linked to the
# sub-question adds nothing to "each candidate's return" (7 Dec live test, PGSUS S4).
EVENT_LISTS = ("find_divergences", "find_squeezes")


def _ordered(items: list[Evidence], kind: str) -> list[Evidence]:
    """The group of a sub-question: the items of the tools that serve its kind, in that
    tool order; the other calls' items only when none of those tools ran (decision G-12:
    the per-state turns add calls a sub-question does not need, and the explanation turn
    copies every line it is given)."""
    primary = KIND_TOOLS.get(kind, ())
    own = [e for e in items if e.tool in primary]
    if kind == "EVENTS" and any(e.tool in EVENT_LISTS for e in own):
        own = [e for e in own if e.tool != "indicator_values"]
    return sorted(own or items, key=lambda e: primary.index(e.tool) if e.tool in primary else 99)


def _whole_period(periods: Sequence[dict], start, end) -> bool:
    """No period, or one that spans at least 90 % of the call's ``start``..``end`` (a trading
    day off at either end still reads as the whole period)."""
    if not periods:
        return True
    try:
        lo, hi = date.fromisoformat(str(start)), date.fromisoformat(str(end))
    except ValueError:
        return True
    span = max((hi - lo).days, 1)
    for period in periods:
        try:
            a = max(lo, date.fromisoformat(str(period.get("start") or start)))
            b = min(hi, date.fromisoformat(str(period.get("end") or end)))
        except ValueError:
            return True
        if (b - a).days >= 0.9 * span:
            return True
    return False


def _period_rows(items: list[Evidence], sub, outputs: dict[str, dict]) -> list[Evidence]:
    """The divergence pivot lines a sub-question sees (7 Dec live test): over the call's whole
    period, the candidates only (the other pivots made the answer a copy of the pivot table);
    over a narrower period, every pivot of that period ("was the March top a divergence?" is
    answered by a non-candidate line)."""
    kept: list[Evidence] = []
    for e in items:
        out = outputs.get(e.result_id)
        if e.tool != "find_divergences" or not e.field.startswith("checked[") or not out:
            kept.append(e)
            continue
        day = e.field[len("checked[") : -1]
        if _whole_period(sub.periods, out.get("start"), out.get("end")):
            if day in {c.get("date") for c in out.get("candidates") or []}:
                kept.append(e)
        elif any(
            str(p.get("start") or "") <= day <= str(p.get("end") or "9999") for p in sub.periods
        ):
            kept.append(e)
    return kept


def _capped(groups: dict[str, list[Evidence]], plan: Plan) -> dict[str, list[Evidence]]:
    """Drop lines beyond ``MAX_LINES``: secondary lines first, then primary ones; the first
    item of every call (its summary or definition) always stays. A line in several groups (one
    call linked to several sub-questions) is one line of the answer (G-21): it counts once and
    is dropped from every group at once, in the secondary pass only when it is secondary in
    every group that holds it."""
    total = len({e.label for v in groups.values() for e in v})
    if total <= MAX_LINES:
        return groups
    kinds = {s.id: s.kind for s in plan.subquestions}
    keep = {k: list(v) for k, v in groups.items()}
    first_of_call: set[str] = set()
    seen: set[str] = set()
    for items in groups.values():
        for e in items:
            if e.result_id not in seen:
                seen.add(e.result_id)
                first_of_call.add(e.label)
            elif e.field == "definition":
                first_of_call.add(e.label)

    def primary_in(sub_id: str, e: Evidence) -> bool:
        return e.tool in KIND_TOOLS.get(kinds.get(sub_id, ""), ())

    for primary_pass in (False, True):
        for items in keep.values():
            for e in reversed(list(items)):
                if total <= MAX_LINES:
                    return keep
                if e.label in first_of_call:
                    continue
                holders = [g for g, its in keep.items() if any(x.label == e.label for x in its)]
                if not holders:  # already dropped with another group
                    continue
                if not primary_pass and any(primary_in(g, e) for g in holders):
                    continue
                for g in holders:
                    keep[g][:] = [x for x in keep[g] if x.label != e.label]
                total -= 1
    return keep


def planned_evidence(
    analysis, plan: Plan, *, language: str
) -> tuple[list[Evidence], dict[str, list[str]]]:
    """The run's evidence (committed = label minimum + sub-question calls) and the groups
    ``{sub_id: [labels]}`` plus ``LABEL`` for the label evidence not in a group."""
    evidence = build_evidence(analysis, language=language)
    links = subquestion_links(analysis)
    outputs = {
        c.output["result_id"]: c.output
        for c in analysis.tool_calls
        if isinstance(c.output, dict) and isinstance(c.output.get("result_id"), str)
    }
    groups: dict[str, list[Evidence]] = {}
    grouped: set[str] = set()
    for sub in plan.subquestions:
        ids = set(_result_ids(analysis, links.get(sub.id, [])))
        items = [e for e in evidence if e.result_id in ids]
        groups[sub.id] = _ordered(_period_rows(items, sub, outputs), sub.kind)
        grouped |= {e.label for e in items}  # a pivot line left out goes to no other group
    groups[LABEL_GROUP] = [e for e in evidence if e.committed and e.label not in grouped]
    groups = _capped(groups, plan)
    shown = {e.label for items in groups.values() for e in items}
    committed = [dataclasses.replace(e, committed=e.label in shown) for e in evidence]
    return committed, {k: [e.label for e in v] for k, v in groups.items()}


def label_evidence(analysis, *, language: str) -> list[Evidence]:
    """The legacy committed rule, over the calls on the intent's subject only."""
    evidence = build_evidence(analysis, language=language)
    subject = (analysis.intent or {}).get("ticker")
    if subject is None:
        return evidence
    other = set()
    for call in analysis.tool_calls:
        output = call.output if isinstance(call.output, dict) else {}
        ticker = call.arguments.get("ticker") if isinstance(call.arguments, dict) else None
        if isinstance(ticker, str) and ticker.upper() != subject and output.get("result_id"):
            other.add(output["result_id"])
    return [
        dataclasses.replace(e, committed=False) if e.result_id in other else e for e in evidence
    ]

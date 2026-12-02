"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

The evidence builder: tool outputs become numbered, templated sentences E1..En.

Rules (design spec section 7):

* One template per (tool, field), in Turkish and English. A sentence states what the field
  means and contains only the number(s) of the fields the template names. The numbers are
  copied from the tool output and formatted; the model never writes one, it only cites the
  label (E3).
* A field without a value gives no sentence; an error output or a call that was not
  allowed gives no evidence.
* Warnings (``sample_warning``, ``coverage_warning``, ``warnings``, flags) are not evidence;
  they travel in a separate warnings list.
* The committed evidence set is chosen by a minimum-evidence rule per scenario. When the
  minimum is not met the missing kinds are reported (``missing_requirements``); nothing is
  invented, and the gate (Task 6) turns the gap into INVESTIGATE.

Number formatting: values are written at two decimals (the precision of the tools and the
comparison of rule K-008); a p-value below one keeps its four. A Turkish decimal comma is read back
correctly by ``eval.number_check`` as long as there are not exactly three decimals after
it, which would look like an English thousands group; two or four decimals never do,
except four decimals after a leading 1 to 9 ("1.0000"), so a p-value of one is written "1.00".
"""

# ruff: noqa: E501  (the sentence templates are one line each)

from __future__ import annotations

import dataclasses
import re
import string
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

LANGUAGES = ("tr", "en")
DISCLAIMER = {
    "tr": "Yalnızca geçmiş veriye dayalı kanıt; gelecekteki getiri için garanti yoktur.",
    "en": "Historical evidence only; no guarantee of future return.",
}


@dataclass(frozen=True)
class Evidence:
    label: str
    tool: str
    result_id: str
    field: str  # "rsi", or a row path such as "members[AKBNK].lag_score_pct"
    value: object
    sentence: str
    committed: bool


# --- templates ---------------------------------------------------------------------------
# Key: (tool, field). A field with a dot ("members.lag_score_pct") is read from a row of a
# list or dict inside the output; see ROWS. Placeholders name fields of the output (or of
# that row); ``{p_value:p}`` writes four decimals.
def _t(tr: str, en: str) -> dict[str, str]:
    return {"tr": tr, "en": en}


TEMPLATES: dict[tuple[str, str], dict[str, str]] = {
    # --- prices ---
    ("get_stock_history", "period_return_pct"): _t(
        "{ticker} kapanış fiyatı {first_date} ile {last_date} arasında %{period_return_pct} değişti.",
        "The closing price of {ticker} changed {period_return_pct}% between {first_date} and {last_date}.",
    ),
    ("get_stock_history", "last_close"): _t(
        "{ticker} için dönem sonu kapanışı {last_close} ({last_date}).",
        "The last close of {ticker} in the period was {last_close} ({last_date}).",
    ),
    ("get_index_history", "period_return_pct"): _t(
        "{index} endeksi {first_date} ile {last_date} arasında %{period_return_pct} değişti.",
        "The {index} index changed {period_return_pct}% between {first_date} and {last_date}.",
    ),
    # --- technical state ---
    ("calculate_indicators", "rsi"): _t(
        "{ticker} için {as_of} tarihinde RSI değeri {rsi}.",
        "The RSI of {ticker} on {as_of} was {rsi}.",
    ),
    ("calculate_indicators", "rsi_state"): _t(
        "{ticker} için {as_of} tarihinde RSI durumu: {rsi_state}.",
        "The RSI state of {ticker} on {as_of}: {rsi_state}.",
    ),
    ("calculate_indicators", "macd"): _t(
        "{ticker} için {as_of} tarihinde MACD değeri {macd}, sinyal çizgisi {macd_signal}.",
        "The MACD of {ticker} on {as_of} was {macd} against a signal line of {macd_signal}.",
    ),
    ("calculate_indicators", "macd_state"): _t(
        "{ticker} için {as_of} tarihinde MACD durumu: {macd_state}.",
        "The MACD state of {ticker} on {as_of}: {macd_state}.",
    ),
    ("calculate_indicators", "close_vs_sma_20"): _t(
        "{ticker} kapanışı {as_of} tarihinde kısa dönemli hareketli ortalamanın {close_vs_sma_20}.",
        "The close of {ticker} on {as_of} was {close_vs_sma_20} its short-term moving average.",
    ),
    ("calculate_indicators", "sma_20"): _t(
        "{ticker} için {as_of} tarihinde kısa dönemli hareketli ortalama {sma_20}.",
        "The short-term moving average of {ticker} on {as_of} was {sma_20}.",
    ),
    ("calculate_indicators", "sma_50"): _t(
        "{ticker} için {as_of} tarihinde orta dönemli hareketli ortalama {sma_50}.",
        "The medium-term moving average of {ticker} on {as_of} was {sma_50}.",
    ),
    ("find_support_resistance", "nearest_support"): _t(
        "{ticker} için en yakın destek seviyesi {nearest_support} (son kapanış {last_close}).",
        "The nearest support level of {ticker} was {nearest_support} (last close {last_close}).",
    ),
    ("find_support_resistance", "nearest_resistance"): _t(
        "{ticker} için en yakın direnç seviyesi {nearest_resistance} (son kapanış {last_close}).",
        "The nearest resistance level of {ticker} was {nearest_resistance} (last close {last_close}).",
    ),
    # --- sector ---
    ("rank_sector_relative_strength", "sector_median_return_pct"): _t(
        "{sector} sektörünün {as_of} tarihine kadarki {horizon_days} işlem günlük medyan getirisi %{sector_median_return_pct}.",
        "The median return of the {sector} sector over the {horizon_days} trading days to {as_of} was {sector_median_return_pct}%.",
    ),
    ("rank_sector_relative_strength", "benchmark_return_pct"): _t(
        "{benchmark} endeksinin {as_of} tarihine kadarki {horizon_days} işlem günlük getirisi %{benchmark_return_pct}.",
        "The {benchmark} index return over the {horizon_days} trading days to {as_of} was {benchmark_return_pct}%.",
    ),
    ("rank_sector_relative_strength", "sector_strong"): _t(
        "{sector} sektörünün {as_of} tarihine kadarki {horizon_days} işlem günlük medyan getirisi {benchmark} endeksinin getirisinden yüksek mi: {sector_strong}.",
        "Whether the {sector} sector median return over the {horizon_days} trading days to {as_of} was above the {benchmark} index return: {sector_strong}.",
    ),
    ("rank_sector_relative_strength", "members.return_pct"): _t(
        "{ticker} hissesinin {as_of} tarihine kadarki {horizon_days} işlem günlük getirisi %{return_pct}.",
        "The return of {ticker} over the {horizon_days} trading days to {as_of} was {return_pct}%.",
    ),
    ("rank_sector_relative_strength", "members.lag_score_pct"): _t(
        "{ticker} için {sector} sektörüne göre {as_of} tarihine kadarki {horizon_days} işlem günlük gecikme skoru {lag_score_pct} puan (getiri eksi sektör medyanı; negatif geride kalmayı gösterir).",
        "The lag score of {ticker} against the {sector} sector over the {horizon_days} trading days to {as_of} was {lag_score_pct} points (return minus sector median; negative means lagging).",
    ),
    # every sector against the index (30 Nov design, Part B): the totals (the listing holds at
    # most 12 sectors; fix round 1), then one sentence per listed sector
    ("rank_sectors_vs_index", "sector_count"): _t(
        "{window_start_date} ile {effective_date} arasındaki {horizon_days} işlem gününde {sector_count} sektör {benchmark} endeksiyle karşılaştırıldı; {strong_sector_count} sektörün eşit ağırlıklı ortalama getirisi endeksin üzerindeydi.",
        "Over the {horizon_days} trading days from {window_start_date} to {effective_date}, {sector_count} sectors were ranked against {benchmark}; the equal-weight mean return of {strong_sector_count} of them was above the index.",
    ),
    ("rank_sectors_vs_index", "sectors.excess_return_pct"): _t(
        "{sector} sektörünün {window_start_date} ile {effective_date} arasındaki {horizon_days} işlem günlük eşit ağırlıklı ortalama getirisi %{mean_return_pct}, {benchmark} endeksinin getirisi %{benchmark_return_pct}; fark {excess_return_pct} puan ({member_count} hisse: {tickers_text}).",
        "Over the {horizon_days} trading days from {window_start_date} to {effective_date}, the equal-weight mean return of the {sector} sector ({member_count} stocks: {tickers_text}) was {mean_return_pct}% against {benchmark_return_pct}% for {benchmark}, an excess of {excess_return_pct} points.",
    ),
    # --- technical reversal and calendar pattern ---
    ("detect_reversal_events", "successful_events"): _t(
        "{ticker} için {event_count} {event_type} olayının {successful_events} tanesi başarılıydı.",
        "{successful_events} of the {event_count} {event_type} events for {ticker} were successful.",
    ),
    ("detect_reversal_events", "success_rate_pct"): _t(
        "Teknik dönüş olaylarında başarı oranı %{success_rate_pct} ({event_type}, {ticker}).",
        "Success rate of the technical reversal events was {success_rate_pct}% ({event_type}, {ticker}).",
    ),
    ("detect_reversal_events", "average_forward_return_pct"): _t(
        "{event_type} olaylarından sonraki {forward_days} işlem günlük ortalama getiri %{average_forward_return_pct} ({ticker}).",
        "The average return {forward_days} trading days after {event_type} events was {average_forward_return_pct}% ({ticker}).",
    ),
    ("detect_reversal_events", "median_forward_return_pct"): _t(
        "{event_type} olaylarından sonraki {forward_days} işlem günlük medyan getiri %{median_forward_return_pct} ({ticker}).",
        "The median return {forward_days} trading days after {event_type} events was {median_forward_return_pct}% ({ticker}).",
    ),
    ("detect_reversal_events", "last_event_date"): _t(
        "{ticker} için son {event_type} olayı {last_event_date} tarihinde.",
        "The last {event_type} event for {ticker} was on {last_event_date}.",
    ),
    ("test_weekday_pattern", "best_day"): _t(
        "{ticker} için ortalama getirisi en yüksek haftanın günü {best_day}.",
        "The weekday with the highest average return for {ticker} was {best_day}.",
    ),
    ("test_weekday_pattern", "spread_pct"): _t(
        "{ticker} için en iyi ve en kötü haftanın günü arasındaki ortalama getiri farkı %{spread_pct}.",
        "The gap in average return between the best and the worst weekday for {ticker} was {spread_pct}%.",
    ),
    ("test_weekday_pattern", "mean_after_cost_pct"): _t(
        "{ticker} için en iyi günün işlem maliyeti sonrası ortalama getirisi %{mean_after_cost_pct}.",
        "The average return of the best weekday for {ticker} after transaction cost was {mean_after_cost_pct}%.",
    ),
    ("test_weekday_pattern", "p_value"): _t(
        "Haftanın günü farkının tesadüf olma olasılığı (p değeri) {p_value:p}.",
        "The probability that the weekday gap is chance (p-value) was {p_value:p}.",
    ),
    ("test_weekday_pattern", "p_value_bonferroni"): _t(
        "Birden fazla deneme için düzeltilmiş p değeri {p_value_bonferroni:p}.",
        "The p-value corrected for several tested patterns was {p_value_bonferroni:p}.",
    ),
    # --- fundamentals ---
    ("get_fundamental_metrics", "revenue_yoy_pct"): _t(
        "{ticker} için {period} döneminde hasılatın yıllık değişimi %{revenue_yoy_pct}.",
        "The year-over-year change in revenue of {ticker} in {period} was {revenue_yoy_pct}%.",
    ),
    ("get_fundamental_metrics", "revenue_real_yoy_pct"): _t(
        "{ticker} için {period} döneminde hasılatın enflasyondan arındırılmış yıllık değişimi %{revenue_real_yoy_pct}.",
        "The inflation-adjusted year-over-year change in revenue of {ticker} in {period} was {revenue_real_yoy_pct}%.",
    ),
    ("get_fundamental_metrics", "net_profit_yoy_pct"): _t(
        "{ticker} için {period} döneminde net kârın yıllık değişimi %{net_profit_yoy_pct}.",
        "The year-over-year change in net profit of {ticker} in {period} was {net_profit_yoy_pct}%.",
    ),
    ("get_fundamental_metrics", "net_profit_real_yoy_pct"): _t(
        "{ticker} için {period} döneminde net kârın enflasyondan arındırılmış yıllık değişimi %{net_profit_real_yoy_pct}.",
        "The inflation-adjusted year-over-year change in net profit of {ticker} in {period} was {net_profit_real_yoy_pct}%.",
    ),
    ("get_fundamental_metrics", "ebitda_margin_pct"): _t(
        "{ticker} için {period} döneminde FAVÖK marjı %{ebitda_margin_pct}.",
        "The EBITDA margin of {ticker} in {period} was {ebitda_margin_pct}%.",
    ),
    ("get_fundamental_metrics", "net_margin_pct"): _t(
        "{ticker} için {period} döneminde net kâr marjı %{net_margin_pct}.",
        "The net profit margin of {ticker} in {period} was {net_margin_pct}%.",
    ),
    ("get_fundamental_metrics", "roe_pct"): _t(
        "{ticker} için {period} döneminde özkaynak kârlılığı %{roe_pct}.",
        "The return on equity of {ticker} in {period} was {roe_pct}%.",
    ),
    ("get_fundamental_metrics", "net_debt_to_ebitda"): _t(
        "{ticker} için {period} döneminde net borcun FAVÖK'e oranı {net_debt_to_ebitda}.",
        "The ratio of net debt to EBITDA of {ticker} in {period} was {net_debt_to_ebitda}.",
    ),
    ("get_fundamental_metrics", "current_ratio"): _t(
        "{ticker} için {period} döneminde cari oran {current_ratio}.",
        "The current ratio of {ticker} in {period} was {current_ratio}.",
    ),
    ("get_fundamental_metrics", "pe"): _t(
        "{ticker} için {period} verisiyle fiyat/kazanç oranı {pe}.",
        "The price-to-earnings ratio of {ticker} on {period} data was {pe}.",
    ),
    ("get_fundamental_metrics", "pb"): _t(
        "{ticker} için {period} verisiyle piyasa değeri/defter değeri oranı {pb}.",
        "The price-to-book ratio of {ticker} on {period} data was {pb}.",
    ),
    ("calculate_fundamental_change", "fundamental_trend"): _t(
        "{ticker} için {period} dönemi temel görünümü {compared_with} dönemine göre: {fundamental_trend}.",
        "The fundamental trend of {ticker} in {period} against {compared_with}: {fundamental_trend}.",
    ),
    ("calculate_fundamental_change", "net_profit_real_yoy_pct"): _t(
        "{ticker} için {period} döneminde net kârın enflasyondan arındırılmış yıllık değişimi %{net_profit_real_yoy_pct}.",
        "The inflation-adjusted year-over-year change in net profit of {ticker} in {period} was {net_profit_real_yoy_pct}%.",
    ),
    ("calculate_fundamental_change", "net_margin_change_pp"): _t(
        "{ticker} için net kâr marjı {compared_with} dönemine göre {net_margin_change_pp} puan değişti.",
        "The net profit margin of {ticker} changed {net_margin_change_pp} points against {compared_with}.",
    ),
    ("calculate_fundamental_change", "ebitda_margin_change_pp"): _t(
        "{ticker} için FAVÖK marjı {compared_with} dönemine göre {ebitda_margin_change_pp} puan değişti.",
        "The EBITDA margin of {ticker} changed {ebitda_margin_change_pp} points against {compared_with}.",
    ),
    ("calculate_fundamental_change", "quarters.reaction_5d_pct"): _t(
        "{ticker} hissesinin {period} finansallarının açıklanmasından sonraki beş işlem günlük getirisi %{reaction_5d_pct}.",
        "The return of {ticker} over the five trading days after the {period} financials were published was {reaction_5d_pct}%.",
    ),
    ("calculate_fundamental_change", "quarters.abnormal_vs_index_5d_pct"): _t(
        "{ticker} hissesinin {period} finansallarının açıklanmasından sonraki beş işlem gününde endeksten farkı {abnormal_vs_index_5d_pct} puan.",
        "The return of {ticker} against the index over the five trading days after the {period} financials were published was {abnormal_vs_index_5d_pct} points.",
    ),
    # --- macro and news ---
    ("get_macro_context", "policy_rate_end"): _t(
        "Dönem sonunda politika faizi %{policy_rate_end} ({end}).",
        "The policy rate at the end of the period was {policy_rate_end}% ({end}).",
    ),
    ("get_macro_context", "policy_rate_change_pp"): _t(
        "Politika faizi dönem içinde {policy_rate_change_pp} puan değişti.",
        "The policy rate changed {policy_rate_change_pp} points over the period.",
    ),
    ("get_macro_context", "cpi_annual_pct"): _t(
        "{cpi_period} dönemi yıllık enflasyon %{cpi_annual_pct}.",
        "Annual inflation for {cpi_period} was {cpi_annual_pct}%.",
    ),
    ("get_macro_context", "usdtry_change_pct"): _t(
        "Dolar/TL kuru dönem içinde %{usdtry_change_pct} değişti.",
        "The USD/TRY rate changed {usdtry_change_pct}% over the period.",
    ),
    ("get_macro_context", "eurtry_change_pct"): _t(
        "Euro/TL kuru dönem içinde %{eurtry_change_pct} değişti.",
        "The EUR/TRY rate changed {eurtry_change_pct}% over the period.",
    ),
    ("get_news_events", "total"): _t(
        "{start} ile {end} arasında {total} KAP bildirimi bulundu (yalnızca bağlam).",
        "{total} KAP disclosures were found between {start} and {end} (context only).",
    ),
    # --- pre-registered strategy results (universe-wide, recorded; context only) ---
    ("get_preregistered_strategy_results", "universe_size"): _t(
        "Önceden kayıtlı test sonucu {universe_size} hisselik evrenin tamamı içindir ({start} – {end}, {holding_days} günlük elde tutma, işlem başına her yönde %{cost_per_side_pct} maliyet); tek bir hissenin backtest'i değildir (yalnızca bağlam).",
        "The pre-registered test result covers the whole universe of {universe_size} stocks ({start} to {end}, {holding_days}-day holding, {cost_per_side_pct}% cost per side); it is not a backtest of a single stock (context only).",
    ),
    # what the strategy is: the file's rule verbatim (en), a fixed description (tr); see
    # _strategy_rows
    ("get_preregistered_strategy_results", "strategies.trades"): _t(
        "Evren genelinde {strategy} stratejisi{about_tr}: {trades} işlem, kazanan oranı %{win_rate_pct}, işlem başına ortalama getiri %{average_trade_return_pct}, kümülatif getiri %{cumulative_return_pct}, en büyük düşüş %{max_drawdown_pct}; XU100'e göre {excess_vs_xu100_pct} puan, eşit ağırlıklı al-ve-tut'a göre {excess_vs_buy_and_hold_pct} puan fark.",
        "Across the universe the {strategy} strategy{rule_en} made {trades} trades with a win rate of {win_rate_pct}%, an average trade return of {average_trade_return_pct}%, a cumulative return of {cumulative_return_pct}% and a maximum drawdown of {max_drawdown_pct}%; it differed by {excess_vs_xu100_pct} points from XU100 and by {excess_vs_buy_and_hold_pct} points from equal-weight buy-and-hold.",
    ),
    # Only in the PREREGISTERED_RESULTS scenario (SCENARIO_ONLY): the signal count, CAGR and
    # Sharpe ratio the study file records per strategy (backtest/engine.py: CAGR annualises
    # the cumulative return over 252 trading days; Sharpe is the mean daily portfolio return
    # over its standard deviation times the square root of 252, risk-free rate 0; the
    # sentences say "no interest rate subtracted", as the validator reads "risk-free" as advice).
    ("get_preregistered_strategy_results", "strategies.signals"): _t(
        "Evren genelinde {strategy} stratejisi {signals} sinyal günü kaydetti (tüm hisselerde).",
        "Across the universe the {strategy} strategy recorded {signals} signals (signal days over all stocks).",
    ),
    ("get_preregistered_strategy_results", "strategies.cagr_pct"): _t(
        "{strategy} stratejisinin yıllık bileşik getirisi (CAGR, kümülatif getirinin işlem günleriyle yıllıklaştırılmışı) yılda %{cagr_pct} oldu.",
        "The {strategy} strategy's compound annual growth rate (CAGR, the cumulative return annualised over trading days) was {cagr_pct}% a year.",
    ),
    ("get_preregistered_strategy_results", "strategies.sharpe"): _t(
        "{strategy} stratejisinin Sharpe oranı, günlük portföy getirilerinden yıllıklaştırılmış (faiz getirisi düşülmeden), {sharpe} oldu.",
        "The {strategy} strategy had a Sharpe ratio of {sharpe}, annualised from daily portfolio returns with no interest rate subtracted.",
    ),
    # --- speech (context only; the numbers of an unverified claim are never evidence) ---
    ("get_speech_features", "verified_claims.upper"): _t(
        "{speaker} ({meeting_date}) politika faizini %{lower} – %{upper} aralığında belirtti; {checked_against} serisi bunu doğruluyor (yalnızca bağlam).",
        "{speaker} ({meeting_date}) stated a policy rate range of {lower} to {upper} percent; the {checked_against} series confirms it (context only).",
    ),
    ("get_speech_features", "other_claims.sentence"): _t(
        '{speaker} ({meeting_date}) şunu söyledi: "{sentence}" ({verification}; yalnızca bağlam, doğrulanmış sayı değil).',
        '{speaker} ({meeting_date}) said: "{sentence}" ({verification}; context only, not a verified number).',
    ),
    # Facts about the transcript itself (deterministic tool output, committed in a news
    # context); the speaker's own numbers stay in the claim items above.
    ("get_speech_features", "transcript.source"): _t(
        'Kaynak: {speaker}, "{title}" ({channel}), yayın tarihi {published}; incelenen bölüm {segment_from}–{segment_to} (yalnızca bağlam).',
        'Source: {speaker}, "{title}" ({channel}), published {published}; analysed segment {segment_from}–{segment_to} (context only).',
    ),
    ("get_speech_features", "transcript.topics"): _t(
        "Konuşma bölümünde geçen konular (anma sayısı): {topics_text} (yalnızca bağlam).",
        "Topics found in the transcript segment (mentions): {topics_text} (context only).",
    ),
    ("get_speech_features", "transcript.stance_note"): _t(
        "Sözcük sayımına dayalı sezgisel (heuristic) bir yöntemle (güvercin sözcük: {dovish_words}, şahin sözcük: {hawkish_words}) konuşmanın dili {stance} sınıfında; bu, ekonomi hakkında bir bulgu değildir (yalnızca bağlam).",
        "By a heuristic word count (dovish words: {dovish_words}, hawkish words: {hawkish_words}) the wording of the transcript is {stance}; this is not a finding about the economy (context only).",
    ),
    ("get_speech_features", "transcript.uncertainty_note"): _t(
        "Belirsizlik ifadesi sayısı {uncertainty_terms}, her yüz sözcükte {uncertainty_per_100_words} (yalnızca bağlam).",
        "Uncertainty words: {uncertainty_terms}, {uncertainty_per_100_words} per hundred words (context only).",
    ),
    ("get_speech_features", "transcript.claims_summary"): _t(
        "Konuşmada {claims_total} sayısal ifade var: {verified} doğrulandı, {contradicted} veriyle çelişiyor, {unverifiable} sistemde karşılığı yok; doğrulanmamış ifadeler kanıt olarak kullanılmaz (yalnızca bağlam).",
        "The transcript contains {claims_total} numeric statements: {verified} verified, {contradicted} contradicted, {unverifiable} unverifiable; unverified statements are not used as evidence (context only).",
    ),
    # --- backtest ---
    ("run_backtest", "trades"): _t(
        "{strategy} stratejisi {start} ile {end} arasında {trades} işlem yaptı.",
        "The {strategy} strategy made {trades} trades between {start} and {end}.",
    ),
    ("run_backtest", "win_rate_pct"): _t(
        "{strategy} stratejisinde kazanan işlem oranı %{win_rate_pct}.",
        "The share of winning trades of the {strategy} strategy was {win_rate_pct}%.",
    ),
    ("run_backtest", "average_trade_return_pct"): _t(
        "{strategy} stratejisinde işlem başına ortalama getiri %{average_trade_return_pct}.",
        "The average return per trade of the {strategy} strategy was {average_trade_return_pct}%.",
    ),
    ("run_backtest", "cumulative_return_pct"): _t(
        "{strategy} stratejisinin dönem boyunca kümülatif getirisi %{cumulative_return_pct}.",
        "The cumulative return of the {strategy} strategy over the period was {cumulative_return_pct}%.",
    ),
    ("run_backtest", "max_drawdown_pct"): _t(
        "{strategy} stratejisinin en büyük değer kaybı (maksimum düşüş) %{max_drawdown_pct}.",
        "The maximum drawdown of the {strategy} strategy was {max_drawdown_pct}%.",
    ),
    ("run_backtest", "excess_vs_buy_and_hold_pct"): _t(
        "{strategy} stratejisi al-ve-tut getirisinin {excess_vs_buy_and_hold_pct} puan üzerinde (negatifse altında).",
        "The {strategy} strategy return minus the buy-and-hold return was {excess_vs_buy_and_hold_pct} points (negative means below).",
    ),
    ("run_backtest", "excess_vs_xu100_pct"): _t(
        "{strategy} stratejisi getirisi eksi endeks getirisi {excess_vs_xu100_pct} puan (negatifse endeksin altında).",
        "The {strategy} strategy return minus the index return was {excess_vs_xu100_pct} points (negative means below the index).",
    ),
    ("run_backtest", "by_period.win_rate_pct"): _t(
        "Dönemin örneklem dışı kısmında {strategy} stratejisinin {trades} işlemlik kazanan oranı %{win_rate_pct}.",
        "In the out-of-sample part of the period the share of winning trades of the {strategy} strategy over {trades} trades was {win_rate_pct}%.",
    ),
    ("run_backtest", "by_period.average_trade_return_pct"): _t(
        "Dönemin örneklem dışı kısmında {strategy} stratejisinin işlem başına ortalama getirisi %{average_trade_return_pct}.",
        "In the out-of-sample part of the period the average return per trade of the {strategy} strategy was {average_trade_return_pct}%.",
    ),
}

# Row fields: (tool, "container.field") -> how the rows are found. ``select`` returns the
# (key, row) pairs that give sentences; the field path is ``container[key].field``.
_TR_WORDS = {
    "Above": "üstünde",
    "Below": "altında",
    "Neutral": "nötr",
    "Local Low": "yerel dipte",
    "Local High": "yerel tepede",
    "Bullish": "yükseliş yönlü",
    "Bearish": "düşüş yönlü",
    "Improving": "iyileşiyor",
    "Deteriorating": "kötüleşiyor",
    "Mixed": "karışık",
    "Mon": "Pazartesi",
    "Tue": "Salı",
    "Wed": "Çarşamba",
    "Thu": "Perşembe",
    "Fri": "Cuma",
    "fed_target": "Fed hedef aralığı",
    "policy_rate": "TCMB politika faizi",
    "contradicted": "veriyle çelişiyor",
    "unverifiable": "sistemde karşılığı yok",
    "hawkish": "şahin (sıkılaştırıcı)",
    "dovish": "güvercin (gevşetici)",
    "neutral": "nötr",
}
_EN_WORDS = {
    "Above": "above",
    "Below": "below",
    "Neutral": "neutral",
    "Local Low": "at a local low",
    "Local High": "at a local high",
    "Bullish": "bullish (MACD above its signal)",
    "Bearish": "bearish (MACD below its signal)",
    "Improving": "improving",
    "Deteriorating": "deteriorating",
    "Mixed": "mixed",
    "Mon": "Monday",
    "Tue": "Tuesday",
    "Wed": "Wednesday",
    "Thu": "Thursday",
    "Fri": "Friday",
    "fed_target": "Federal Reserve target-range",
    "policy_rate": "TCMB policy-rate",
    "contradicted": "contradicted by the data",
    "unverifiable": "no matching data in the system",
    "hawkish": "hawkish (tightening-leaning)",
    "dovish": "dovish (easing-leaning)",
    "neutral": "neutral",
}
WORDS = {"tr": _TR_WORDS, "en": _EN_WORDS}
_YES_NO = {"tr": ("evet", "hayır"), "en": ("yes", "no")}


def _rank_rows(output: dict) -> list[tuple[str, dict]]:
    """Every member of the ranking: the study stocks and the reference peers (``role``)."""
    return [(m["ticker"], m) for m in output.get("members") or []]


def _sector_rows(output: dict) -> list[tuple[str, dict]]:
    """Every ranked sector, with its members written out for the sentence."""
    return [
        (row["sector"], {**row, "tickers_text": ", ".join(row.get("tickers") or [])})
        for row in output.get("sectors") or []
    ]


def _latest_quarter(output: dict) -> list[tuple[str, dict]]:
    quarters = output.get("quarters") or []
    return [(quarters[0]["period"], quarters[0])] if quarters else []


def _test_period(output: dict) -> list[tuple[str, dict]]:
    row = (output.get("by_period") or {}).get("test")
    return [("test", row)] if isinstance(row, dict) else []


def _speech_claims(output: dict, *, verified: bool) -> list[tuple[str, dict]]:
    """Claims keyed by their time in the video; a sentence is listed once among the others."""
    rows, seen = [], set()
    for claim in output.get("claims") or []:
        if (claim.get("verification") == "verified") is not verified:
            continue
        if not verified:
            if claim["sentence"] in seen:
                continue
            seen.add(claim["sentence"])
        rows.append((str(claim["at_s"]), claim))
    return rows


def _verified_claims(output: dict) -> list[tuple[str, dict]]:
    return _speech_claims(output, verified=True)


def _other_claims(output: dict) -> list[tuple[str, dict]]:
    return _speech_claims(output, verified=False)


_TOPIC_NAMES = {
    "tr": {
        "inflation": "enflasyon",
        "employment": "istihdam",
        "interest_rates": "faiz",
        "balance_sheet": "bilanço",
        "growth": "büyüme",
        "financial_stability": "finansal istikrar",
    },
    "en": {},
}


def _mm_ss(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 60:02d}:{whole % 60:02d}"


def _topics_text(topics: list[dict], language: str) -> str:
    names = _TOPIC_NAMES[language]
    return ", ".join(
        f"{names.get(t['topic'], t['topic'].replace('_', ' '))} ({t['mentions']})" for t in topics
    )


def _word_count(terms: object) -> int:
    return (
        sum(t.get("count", 0) for t in terms if isinstance(t, dict))
        if isinstance(terms, list)
        else 0
    )


def _transcript_facts(output: dict) -> list[tuple[str, dict]]:
    """One row of derived facts about the transcript, language-free; the topic list is
    written as text in the item's language by ``_topics_text`` (see ``_items_of_call``)."""
    claims = output.get("claims")
    if not isinstance(claims, list):
        return []
    count = {"verified": 0, "contradicted": 0, "unverifiable": 0}
    for claim in claims:
        if claim.get("verification") in count:
            count[claim["verification"]] += 1
    found = [t for t in output.get("topics") or [] if t.get("mentions")]
    found.sort(key=lambda t: (-t["mentions"], t["topic"]))
    start, end = output.get("segment_start_s"), output.get("segment_end_s")
    row = {
        "source": True,
        "stance_note": True,
        "uncertainty_note": True,
        "claims_summary": True,
        "topics": len(found) or None,  # the item's value; the rows below make its text
        "topic_rows": found,
        "claims_total": len(claims),
        # the stance label rests on these word counts (a one-word label stays visible)
        "dovish_words": _word_count(output.get("dovish_terms")),
        "hawkish_words": _word_count(output.get("hawkish_terms")),
        **count,
        "published": str(output.get("published_at") or "")[:10] or None,
        "segment_from": _mm_ss(start) if isinstance(start, int | float) else None,
        "segment_to": _mm_ss(end) if isinstance(end, int | float) else None,
    }
    return [("facts", row)]


# What each pre-registered strategy is, in Turkish and without numbers (the English sentence
# quotes the file's rule text instead); a code not listed here is named by its code only.
STRATEGY_DESCRIPTIONS_TR: dict[str, str] = {
    "A_TECHNICAL": "boğa yönlü dönüş olayı — RSI yerel dibi ya da alt Bollinger dönüşü",
    "B_TECH_SECTOR": (
        "A kuralı ve hisse sektör medyanının gerisinde, sektör medyanı XU100'ün önünde"
    ),
    "C_TECH_SECTOR_FUND": "B kuralı ve son açıklanan çeyrekte iyileşen temel görünüm",
    "D_FULL_STRUCTURED": "C kuralı ve yakın dönemde politika faizi artırılmamış",
    "E_FULL_CONTEXTUAL": ("D kuralı ve yakın dönemde düzenleme/hukuk etiketli KAP bildirimi yok"),
}


def _strategy_rows(output: dict) -> list[tuple[str, dict]]:
    """Each strategy row, with ``rule_en`` (" (rule: <the file's rule>)") and ``about_tr``
    (" (<the Turkish description>)"); each is empty when there is nothing to say."""
    rows = []
    for row in output.get("strategies") or []:
        if "strategy" not in row:
            continue
        code = row["strategy"]
        rule = row.get("rule")
        description = STRATEGY_DESCRIPTIONS_TR.get(code)
        rows.append(
            (
                code,
                {
                    **row,
                    "rule_en": f" (rule: {rule})" if isinstance(rule, str) and rule else "",
                    "about_tr": f" ({description})" if description else "",
                },
            )
        )
    return rows


ROWS = {
    ("get_preregistered_strategy_results", "strategies"): _strategy_rows,
    ("get_speech_features", "transcript"): _transcript_facts,
    ("get_speech_features", "verified_claims"): _verified_claims,
    ("get_speech_features", "other_claims"): _other_claims,
    ("rank_sector_relative_strength", "members"): _rank_rows,
    ("rank_sectors_vs_index", "sectors"): _sector_rows,
    ("calculate_fundamental_change", "quarters"): _latest_quarter,
    ("run_backtest", "by_period"): _test_period,
}


class _Formatter(string.Formatter):
    """Writes numbers and words for one language; the spec ``p`` writes four decimals."""

    def __init__(self, language: str):
        self.language = language

    def format_field(self, value: Any, format_spec: str) -> str:
        if isinstance(value, bool):
            return _YES_NO[self.language][0 if value else 1]
        if isinstance(value, int):
            return str(value)
        if isinstance(value, float):
            # A p-value below one keeps four decimals; "1.0000" would read as a thousands
            # group followed by a zero, so one is written "1.00".
            four = format_spec == "p" and abs(value) < 1
            text = f"{value:.4f}" if four else f"{value:.2f}"
            if float(text) == 0:
                text = text.lstrip("-")  # never "-0.00"
            return text.replace(".", ",") if self.language == "tr" else text
        return WORDS[self.language].get(str(value), str(value))


def _fields_of(template: str) -> list[str]:
    return [name for _, name, _, _ in string.Formatter().parse(template) if name]


def _usable(value: object) -> bool:
    return value is not None and not (isinstance(value, float) and value != value)


def _sentence(key: tuple[str, str], scope: dict, language: str) -> str | None:
    template = TEMPLATES[key][language]
    if not all(_usable(scope.get(name)) for name in _fields_of(template)):
        return None  # a placeholder without a value: no sentence
    return _Formatter(language).format(template, **scope)


def _usable_calls(analysis) -> list:
    """Allowed calls with a result id and no error; the same result counts once."""
    seen: set[str] = set()
    calls = []
    for call in analysis.tool_calls:
        output = call.output
        if not call.allowed or not isinstance(output, dict) or "error" in output:
            continue
        result_id = output.get("result_id")
        if not isinstance(result_id, str) or result_id in seen:
            continue
        seen.add(result_id)
        calls.append(call)
    return calls


def _study_stocks_only(call, question: str = ""):
    """The call with only the study stocks (role ``universe``) among the ranking members,
    plus any reference peer the question names ("Did AKBNK lag Garanti?" keeps GARAN)."""
    from bist_harness.harness import intent as intent_module  # lazy: it imports the validator

    named = set(
        intent_module._known_named(
            intent_module._written_codes(question), intent_module.fold_text(question)
        )
    )
    members = [
        m
        for m in call.output.get("members") or []
        if m.get("role") == "universe" or m.get("ticker") in named
    ]
    return dataclasses.replace(call, output={**call.output, "members": members})


# Templates that give items only in one scenario. The pre-registered answer cites the study
# file's signals, CAGR and Sharpe; every other scenario that reads the same file (a refused
# advice or prediction question's past record) keeps exactly its earlier evidence, so its
# labels, its committed set and its evidence bundle are unchanged and recorded runs replay
# MATCH.
SCENARIO_ONLY: dict[tuple[str, str], str] = {
    ("get_preregistered_strategy_results", "strategies.signals"): "PREREGISTERED_RESULTS",
    ("get_preregistered_strategy_results", "strategies.cagr_pct"): "PREREGISTERED_RESULTS",
    ("get_preregistered_strategy_results", "strategies.sharpe"): "PREREGISTERED_RESULTS",
}


def _items_of_call(
    call, language: str, scenario: str | None = None
) -> list[tuple[str, object, str]]:
    """(field path, value, sentence) for each template of the call's tool, in template order;
    a SCENARIO_ONLY template only in its own scenario."""
    # The planned path's composable tools have their own sentences (design 2026-12-02 §6);
    # imported here because that module builds on this one.
    from bist_harness.harness import planned_evidence

    if call.tool in planned_evidence.BUILDERS:
        return planned_evidence.planned_items(call, language)
    output = call.output
    top = {k: v for k, v in output.items() if not isinstance(v, dict | list)}
    found = []
    for key in TEMPLATES:
        if key[0] != call.tool:
            continue
        if key in SCENARIO_ONLY and SCENARIO_ONLY[key] != scenario:
            continue
        name = key[1]
        if "." not in name:
            if _usable(output.get(name)):
                sentence = _sentence(key, top, language)
                if sentence:
                    found.append((name, output[name], sentence))
            continue
        container, leaf = name.split(".", 1)
        for row_key, row in ROWS[(call.tool, container)](output):
            if not _usable(row.get(leaf)):
                continue
            scope = {**top, **row}
            if row.get("topic_rows"):
                scope["topics_text"] = _topics_text(row["topic_rows"], language)
            sentence = _sentence(key, scope, language)
            if sentence:
                found.append((f"{container}[{row_key}].{leaf}", row[leaf], sentence))
    return found


# --- committed evidence set --------------------------------------------------------------
# Minimum evidence per scenario: requirement name -> the (tool, field) kinds that satisfy it.
# A requirement is met when at least one of its kinds is present; every present kind is
# committed. The order of requirements is the order they are reported in.
_Key = tuple[str, str]
_TECH: tuple[str, tuple[_Key, ...]] = (
    "technical_state",
    (
        ("calculate_indicators", "rsi"),
        ("calculate_indicators", "rsi_state"),
        ("calculate_indicators", "macd_state"),
        ("calculate_indicators", "close_vs_sma_20"),
    ),
)
_BACKTEST: tuple[str, tuple[_Key, ...]] = (
    "backtest_summary",
    tuple(
        ("run_backtest", f)
        for f in (
            "trades",
            "win_rate_pct",
            "average_trade_return_pct",
            "max_drawdown_pct",
            "by_period.win_rate_pct",
            "by_period.average_trade_return_pct",
        )
    ),
)
MINIMUM: dict[str, tuple[tuple[str, tuple[_Key, ...]], ...]] = {
    "SECTOR_LAGGARD": (
        (
            "sector_median",
            (("rank_sector_relative_strength", "sector_median_return_pct"),),
        ),
        (
            "lag_score",
            (
                ("rank_sector_relative_strength", "members.lag_score_pct"),
                ("rank_sector_relative_strength", "members.return_pct"),
            ),
        ),
        (
            "sector_vs_index",
            (
                ("rank_sector_relative_strength", "sector_strong"),
                ("rank_sector_relative_strength", "benchmark_return_pct"),
            ),
        ),
        _TECH,
        _BACKTEST,
    ),
    "CALENDAR_PATTERN": (
        (
            "pattern_result",
            (
                ("test_weekday_pattern", "best_day"),
                ("test_weekday_pattern", "spread_pct"),
                ("test_weekday_pattern", "mean_after_cost_pct"),
            ),
        ),
        (
            "significance",
            (
                ("test_weekday_pattern", "p_value"),
                ("test_weekday_pattern", "p_value_bonferroni"),
            ),
        ),
        _BACKTEST,
    ),
    "TECHNICAL_REVERSAL": (
        (
            "reversal_stats",
            tuple(
                ("detect_reversal_events", f)
                for f in (
                    "successful_events",
                    "success_rate_pct",
                    "average_forward_return_pct",
                    "median_forward_return_pct",
                )
            ),
        ),
        _TECH,
        _BACKTEST,
    ),
    "FUNDAMENTAL_REACTION": (
        (
            "fundamental_change",
            tuple(
                ("calculate_fundamental_change", f)
                for f in (
                    "fundamental_trend",
                    "net_profit_real_yoy_pct",
                    "net_margin_change_pp",
                    "ebitda_margin_change_pp",
                )
            ),
        ),
        (
            "price_reaction",
            (
                ("calculate_fundamental_change", "quarters.reaction_5d_pct"),
                ("calculate_fundamental_change", "quarters.abnormal_vs_index_5d_pct"),
            ),
        ),
        _TECH,
        _BACKTEST,
    ),
    "BACKTEST": (
        _BACKTEST,
        (
            "benchmark_comparison",
            (
                ("run_backtest", "excess_vs_xu100_pct"),
                ("run_backtest", "excess_vs_buy_and_hold_pct"),
            ),
        ),
    ),
    "PRICE_SUMMARY": (
        (
            "price_change",
            (
                ("get_stock_history", "period_return_pct"),
                ("get_stock_history", "last_close"),
            ),
        ),
        _TECH,
    ),
    "MACRO_CONTEXT": (
        (
            "macro_context",
            tuple(
                ("get_macro_context", f)
                for f in (
                    "policy_rate_end",
                    "policy_rate_change_pp",
                    "cpi_annual_pct",
                    "usdtry_change_pct",
                    "eurtry_change_pct",
                )
            ),
        ),
    ),
    "NEWS_CONTEXT": (("news_count", (("get_news_events", "total"),)),),
    # ADVICE_REQUEST, PREDICTION_REQUEST and OUT_OF_SCOPE end early: no evidence is needed.
}

# Kinds that become committed in a scenario when present, without being required: the
# analysis does not need them (missing_requirements ignores them), but a verified speech
# claim may be cited. Only a verified claim has a template of the first kind.
OPTIONAL_COMMITTED: dict[str, tuple[_Key, ...]] = {
    # a sector overview's ranking of every sector against XU100 (30 Nov design, Part B); a
    # stock or sector run is never offered the tool, so its committed set is unchanged
    "SECTOR_LAGGARD": (
        ("rank_sectors_vs_index", "sector_count"),
        ("rank_sectors_vs_index", "sectors.excess_return_pct"),
    ),
    # the disclosure count of a refused advice question's past record (informational run);
    # a plain price summary never calls the news tool
    "PRICE_SUMMARY": (("get_news_events", "total"),),
    # a question about the pre-registered study: the study file's items, cited by the
    # harness's own answer (machine.PREREGISTERED_RESULTS)
    "PREREGISTERED_RESULTS": (
        ("get_preregistered_strategy_results", "universe_size"),
        ("get_preregistered_strategy_results", "strategies.trades"),
        ("get_preregistered_strategy_results", "strategies.signals"),
        ("get_preregistered_strategy_results", "strategies.cagr_pct"),
        ("get_preregistered_strategy_results", "strategies.sharpe"),
    ),
    "NEWS_CONTEXT": (
        ("get_speech_features", "verified_claims.upper"),
        # facts about the transcript itself, not the speaker's claims about the economy
        ("get_speech_features", "transcript.source"),
        ("get_speech_features", "transcript.topics"),
        ("get_speech_features", "transcript.stance_note"),
        ("get_speech_features", "transcript.uncertainty_note"),
        ("get_speech_features", "transcript.claims_summary"),
    ),
}

_ROW_PATH = re.compile(r"^(\w+)\[.+?\]\.(\w+)$")


def _key_of(item: Evidence) -> _Key:
    return item.tool, _ROW_PATH.sub(r"\1.\2", item.field)


def missing_requirements(evidence: Sequence[Evidence], scenario: str) -> list[str]:
    """Names of the minimum-evidence requirements of the scenario that no item meets."""
    present = {_key_of(item) for item in evidence}
    return [name for name, kinds in MINIMUM.get(scenario, ()) if not present & set(kinds)]


def committed_set(evidence: Sequence[Evidence], scenario: str) -> list[Evidence]:
    """The items of the scenario's minimum evidence, in evidence order, flagged committed.

    Only existing items are chosen; a requirement nothing meets is reported by
    ``missing_requirements`` and adds nothing here.
    """
    wanted = {kind for _, kinds in MINIMUM.get(scenario, ()) for kind in kinds}
    wanted |= set(OPTIONAL_COMMITTED.get(scenario, ()))
    return [
        item if item.committed else dataclasses.replace(item, committed=True)
        for item in evidence
        if _key_of(item) in wanted
    ]


# --- building ----------------------------------------------------------------------------
# Tools whose items come first, per scenario (the scenario-specific evidence, then the price
# and technical context). Tools not listed keep their call order after the listed ones.
_PRICE = ("get_stock_history", "get_index_history")
_TECHNICAL = ("calculate_indicators", "find_support_resistance")
SCENARIO_ORDER: dict[str, tuple[str, ...]] = {
    "SECTOR_LAGGARD": (
        "rank_sectors_vs_index",
        "rank_sector_relative_strength",
        *_PRICE,
        *_TECHNICAL,
    ),
    "CALENDAR_PATTERN": ("test_weekday_pattern", *_PRICE),
    "TECHNICAL_REVERSAL": ("detect_reversal_events", *_TECHNICAL),
    "FUNDAMENTAL_REACTION": ("calculate_fundamental_change", *_PRICE),
    "BACKTEST": ("run_backtest",),
}


# Fields that open a call's items, per (scenario, tool): the comparison or the edge and its
# significance come before the count or the best day. The rest keep template order.
ITEM_LEAD: dict[tuple[str, str], tuple[str, ...]] = {
    ("BACKTEST", "run_backtest"): ("excess_vs_buy_and_hold_pct", "excess_vs_xu100_pct"),
    ("CALENDAR_PATTERN", "test_weekday_pattern"): ("spread_pct", "p_value", "p_value_bonferroni"),
}


def _lead_items(items: list, scenario: str | None, tool: str) -> list:
    lead = ITEM_LEAD.get((scenario or "", tool), ())
    rank = {name: n for n, name in enumerate(lead)}
    return sorted(items, key=lambda item: rank.get(item[0], len(lead)))


def _call_rank(scenario: str | None):
    order = SCENARIO_ORDER.get(scenario or "", ())

    def rank(call) -> tuple[int, int]:
        speech = call.tool != "get_speech_features"
        return (speech, order.index(call.tool) if call.tool in order else len(order))

    return rank


# A refused advice or prediction question about a study stock is answered as financial
# research: the sections of these tools, in this order, and every item of them is committed.
RESEARCH_TOOLS: tuple[str, ...] = (
    "get_stock_history",
    "get_index_history",
    "calculate_indicators",
    "find_support_resistance",
    "rank_sector_relative_strength",
    "calculate_fundamental_change",
    "get_preregistered_strategy_results",
    "get_macro_context",
    "get_news_events",
)


def is_research_run(analysis) -> bool:
    """True when the START trail record says the run is informational (same rule as
    ``machine.is_informational``, which this module must not import)."""
    return any(r.state == "START" and r.detail.get("informational") is True for r in analysis.trail)


def build_evidence(analysis, *, language: str) -> list[Evidence]:
    """Every templated sentence of the analysis, labelled E1..En: the scenario's own evidence first, then the rest in tool-call order.

    ``committed`` marks the items of the scenario's committed evidence set; the explanation
    may cite only those.
    """
    language = language if language in LANGUAGES else "en"
    items = []
    # The speech facts come before the rest (a stable order), so the shown answer and the
    # explanation turn read them ahead of the KAP line.
    scenario = (analysis.intent or {}).get("scenario")
    research = is_research_run(analysis)
    if research:
        calls = sorted(
            _usable_calls(analysis),
            key=lambda call: (
                RESEARCH_TOOLS.index(call.tool)
                if call.tool in RESEARCH_TOOLS
                else len(RESEARCH_TOOLS)
            ),
        )
    else:
        calls = sorted(_usable_calls(analysis), key=_call_rank(scenario))
    named_stock = (analysis.intent or {}).get("ticker") is not None
    for call in calls:
        if named_stock and call.tool == "rank_sector_relative_strength":
            call = _study_stocks_only(
                call, analysis.question
            )  # a stock question: its peers' rows add nothing
        for field, value, sentence in _lead_items(
            _items_of_call(call, language, scenario), scenario, call.tool
        ):
            items.append(
                Evidence(
                    label=f"E{len(items) + 1}",
                    tool=call.tool,
                    result_id=call.output["result_id"],
                    field=field,
                    value=value,
                    sentence=sentence,
                    committed=False,
                )
            )
    chosen = {item.label for item in committed_set(items, scenario)} if scenario else set()
    if research:
        chosen |= {item.label for item in items if item.tool in RESEARCH_TOOLS}
    return [dataclasses.replace(item, committed=item.label in chosen) for item in items]


def collect_warnings(analysis, *, language: str = "en") -> list[dict]:
    """The disclaimer, then the warnings and flags of every usable call, once each.

    A warning is ``{"tool", "result_id", "text"}``; the disclaimer has no tool.
    """
    language = language if language in LANGUAGES else "en"
    found = [{"tool": None, "result_id": None, "text": DISCLAIMER[language]}]
    seen: set[tuple[str, str]] = set()
    for call in _usable_calls(analysis):
        output = call.output
        texts: list[Any] = [output.get("sample_warning"), output.get("coverage_warning")]
        for name in ("warnings", "flags", "interpretation_flags"):
            value = output.get(name)
            texts.extend(value if isinstance(value, list) else [])
        for text in texts:
            if isinstance(text, str) and text and (output["result_id"], text) not in seen:
                seen.add((output["result_id"], text))
                found.append({"tool": call.tool, "result_id": output["result_id"], "text": text})
    return found

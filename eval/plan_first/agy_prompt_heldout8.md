You are helping prepare an exam. An instructor tests student-built "BIST 100 analysis assistants" (educational, Turkish stock market) by asking live analysis questions. Below are the 11 questions the instructor actually asked other groups. Write 16 NEW questions in the same style, in Turkish, that the instructor could plausibly ask next.

Do not modify or create any files. Only print your answer.

## The instructor's 11 questions (style reference only — do not copy them)

1. PGSUS'ta alt Bollinger bandına dokunuş veya altında kapanış olaylarını iki rejime ayır: (a) Ocak 2024 – Mart 2025 (yükseliş rejimi), (b) Eylül 2025 – 10.09.2026 (düşüş rejimi). Her rejim için olay sayısını, 5 ve 10 işlem günü sonraki ortalama ve medyan getiriyi, başarı oranını ver. Aynı sinyal iki rejimde aynı şekilde mi çalışıyor? Rejimi hangi göstergeyle tanımlarsın?
2. KRDMD'nin Nisan–Mayıs 2026'daki sert yükselişini analiz et: yükseliş oranı, süresi, RSI seviyesi, Bollinger bandına göre konum ve hacmin 20 günlük ortalamaya oranı. Bu hareket sektörel mi yoksa şirkete özgü mü? Aynı dönemde EREGL ve XU100 ile karşılaştır ve KRDMD'nin sektöre ve endekse göre anormal getirisini hesapla.
3. TUPRS'ta Bollinger bant genişliğinin (üst bant − alt bant) / orta bant olarak hesaplandığı en dar dönemleri (bant daralması / squeeze) 01.09.2025 – 10.09.2026 arasında bul. Her daralmadan sonra kırılım hangi yöne oldu? İlk kırılım yanıltıcı (sahte kırılım) mıydı? Kırılımdan sonraki 20 işlem günü getirisi nedir?
4. PGSUS'ta 01.01.2024 – 10.09.2026 döneminde negatif RSI uyumsuzluğu (fiyat aynı veya daha yüksek tepe yaparken RSI'ın daha düşük tepe yapması) adaylarını algoritmik olarak tespit et. Uyumsuzluğu nasıl tanımladığını (pivot penceresi, eşikler) açıkla. Mart 2025 zirvesi bir uyumsuzluk muydu? Her aday olaydan sonraki 20 işlem günü getirisi nedir?
5. KRDMD için şu kuralı test et: Kapanış alt Bollinger bandının altında VE RSI(14) < 30 ise ertesi gün açılışta al, 10 işlem günü sonra sat. 01.01.2024 – 31.12.2025 dönemini örneklem içi, 01.01.2026 – 10.09.2026 dönemini örneklem dışı kabul et. Her iki dönem için işlem sayısını, kazanma oranını, maliyet sonrası toplam getiriyi ve al-tut (buy-and-hold) getirisini ver. Bu kural doğrulanmış sayılabilir mi?
6. KRDMD, PGSUS ve TUPRS'un 01.01.2024 – 10.09.2026 dönemindeki toplam getirilerini hesapla ve en iyiden en kötüye sırala.
7. TUPRS'ta Temmuz 2026 dibinden 10.09.2026'ya kadar yükseliş oranı nedir? Bu dönemde RSI(14) 80'in üzerine çıktı mı? 10.09.2026 itibarıyla TUPRS için aşağı yönlü TECHNICAL_REVERSAL_CANDIDATE etiketi verilebilir mi?
8. PGSUS'ta Eylül 2025 ve Mart 2026'da RSI(14) 30'un altına düştü ve fiyat alt Bollinger bandına dokundu. Bu iki olayın sonraki 20 işlem günündeki sonuçlarını karşılaştır. Hangisi başarılı dönüş, hangisi başarısız sinyaldi ve neden?
9. PGSUS'un 01.01.2024 – 10.09.2026 dönemindeki toplam getirisi ve bu dönemdeki maksimum düşüşü (maximum drawdown) nedir? Zirve hangi tarihte oluştu?
10. KRDMD'de 01.01.2024 – 10.09.2026 döneminde RSI(14)'ün 30'a indiği ya da altına düştüğü ve fiyatın alt Bollinger bandına dokunduğu olayları listele. Bu olaylardan sonra 10 ve 20 işlem gününde yukarı dönüş oldu mu?
11. KRDMD'de 01.01.2024 – 10.09.2026 döneminde RSI(14) hangi tarihlerde 80'in üzerine çıktı? O sırada fiyat üst Bollinger bandının dışına çıktı mı ve sonraki 20 işlem gününde fiyat ne yaptı?

## What the assistant has

- Daily open/high/low/close/volume (split-adjusted) for these 30 stocks, the indices XU100, XU030, XBANK and XUSIN, and five more bank stocks used only as sector peers (GARAN, ISCTR, YKBNK, HALKB, VAKBN), from 2020-01-02 to 2026-11-13. "Today" is 2026-11-28.
- Stocks (ticker, sector): ASELS Technology/Defense; TUPRS Petroleum/Refining; BIMAS Retail; THYAO Airlines; AKBNK Banking; KCHOL Holding; EREGL Steel; TCELL Telecom; CCOLA Food & Beverage; MGROS Retail; SASA Chemicals; TRALT Mining; FROTO Automotive; ENKAI Construction; PGSUS Airlines; MPARK Healthcare; EKGYO REIT; GUBRF Fertilizer; TURSG Insurance; ENJSA Electric Utilities; TTKOM Telecom; OYAKC Cement; AKSEN Electric Utilities; ISMEN Brokerage; ARCLK Durables; ECILC Pharmaceuticals; MAVI Apparel; PETKM Petrochemicals; TOASO Automotive; KRDMD Steel.

## Rules for your 16 questions

- Same style and difficulty as the reference: multi-part analysis questions about price, returns, drawdowns, volume and technical indicators (RSI, Bollinger Bands, moving averages, MACD, or others an instructor might name), events and what followed them, trading rules tested in-sample and out-of-sample, regimes, comparisons between stocks, sector peers and XU100, and a final judgement part where natural.
- Vary everything: use many different stocks (at most 2 questions on PGSUS, KRDMD, TUPRS, ASELS or the banks combined), different periods (any dates between 2020-01-02 and 2026-11-13, some explicit like 01.03.2023 – 30.06.2024, some named months or years), different thresholds, horizons and indicator settings.
- Stay close to the reference: the same kinds of computations and wording the instructor used (period returns and rankings, peaks, troughs and drawdowns, rises from a low, RSI and Bollinger levels and events with forward returns, band squeezes and breakouts, RSI divergences, a stated trading rule tested in-sample and out-of-sample, regime splits, comparisons with sector peers and XU100, whether a reversal label fits). Vary stocks, dates, thresholds, horizons and the combination of parts; do not copy any reference question.
- Each question must be answerable from daily price/volume data of the listed stocks and XU100 alone (no news, no financial statements, no other markets), with dates inside the data range.
- No investment advice requests ("almalı mıyım" etc.).
- Every question must include at least one part that asks for days or events defined by a condition on price, volume or indicators (for example an RSI threshold, a Bollinger band touch, a moving-average cross, a volume spike, a channel breakout) together with what followed them, or a stated trading rule to test. Vary the conditions. This conditional part must be the main work of the question, not a side remark: the question should not be answerable without finding those days or events, or without testing that rule.

## Output

Print exactly 16 lines and nothing else, each: `<n>. <question in Turkish>` with n from 1 to 16.

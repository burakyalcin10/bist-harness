# Planlı yolun araç açıkları (Yol A) — tasarım

2 Aralık 2026. Burak: "önce harness tarafını düzeltelim, araç olmayan kısımlara ne gibi araçlar
ekleyebiliriz"; Yol A'yı seçti, "hocanın istemi dışına çıkmayacaksak başlayalım".

## Amaç ve neden

Canlı sorularda ve tutulmuş set 2'de bazı alt sorular hiçbir araçla hesaplanamıyor; model bu
durumda en yakın aracı zorluyor ve ilgisiz ya da anlamsız kanıt üretiyor (`CLOSE >= 1.05`,
`BB_LOWER < 0`). Amaç, bu açıkları belirlenimci Python araçlarıyla kapatmak; sayıları yine araç
üretir, model yalnız çağırır.

| Açık | Görüldüğü yer |
|---|---|
| Günlük getiri koşulu (pozitif/negatif kapanış, "%5'ten fazla yükselen gün") | Burak'ın hacim sorusu (THYAO, PGSUS), set 2 N11 |
| Gösterge yönlerinin çelişmesi ve hangisinin sonraki getiriyle örtüştüğü | Burak'ın ASELS sorusu |
| En iyi / en kötü N günlük pencere | set 2 N04 |
| 1/3/5/10/20/60 dışındaki ufuklar | set 2 N03 |
| Kural testinde çıkışın ertesi açılışta olması | set 2 N08 |

## Ödev istemine uygunluk

İstem (`Engineering Economics Project_2026_CSE-481.pdf`): "LLM reasons and explains. Python tools
calculate. The harness controls." (§1); "Each state should expose only a defined subset of MCP
tools. The LLM must not invent new actions" (§23); Senaryo 3 (§13): "The harness therefore compares
single-indicator events against combined-event conditions" ve "Results by market regime". §22
araç tablosu ve §32 işlev listesi öneri niteliğinde; ek belirlenimci araç istemle çelişmez.

Bu tasarım istemin içinde kalır, çünkü: hesap Python araçlarında; her araç yalnız belirli
durumlarda sunulur; açıklama yalnız araç çıktısındaki sayıları kullanır; bulut yok; model ve
adaptör değişmez (teslim edilen adaptör bayt aynı); test dönemi ön kayıtlı çalışması yeniden
koşulmaz (araçlar betimleyici). Değişiklikler teslim sonrası değişiklikler belgesine ve yapay
zekâ kullanım günlüğüne yazılır.

## Hedefler

1. **`RETURN_1D` serisi:** günlük kapanış değişimi yüzde olarak (kapanış / önceki kapanış − 1,
   × 100); ilk gün tanımsız. `scan_events`, `backtest_rule` (giriş ve çıkış koşulları) ve
   `split` dışındaki her koşulda kullanılabilir.
2. **Yeni araç `indicator_agreement`** (aşağıda).
3. **`window_stats` ölçüleri `BEST_WINDOW` / `WORST_WINDOW`**, `window_days` (2–250, varsayılan
   20): dönem içinde kapanıştan kapanışa `window_days` işlem günü süren en yüksek / en düşük
   getirili aralık; başlangıç ve bitiş tarihleri, kapanışlar ve yüzde. Pencerenin içindeki
   gösterge değerleri için model `indicator_values`'u o tarihlerle çağırır.
4. **Serbest ufuk:** `forward_days` öğeleri listeden değil 1–120 arası tam sayı (en çok 6 öğe):
   `scan_events`, `laggard_catchup`; `find_squeezes` ve `find_divergences`'ın tek ufku 1–120.
5. **`backtest_rule.exit_timing`:** `SAME_CLOSE` (bugünkü davranış, varsayılan) ya da
   `NEXT_OPEN`: çıkış koşulu bir günün kapanışında sağlanınca işlem ertesi günün açılışında
   kapanır. `HOLD_DAYS` ve `PERIOD_END` çıkışları değişmez. Argüman yalnız verildiğinde sonuç
   kimliğine girer (eski kimlikler aynı kalır).

### `indicator_agreement`

Girdi: `ticker`, `start`, `end`, `indicators` (`RSI`, `MACD`, `BB`; varsayılan üçü),
`rsi_mode` (`TREND` varsayılan, `EXTREMES`), `forward_days` (varsayılan 10 ve 20).

Her gün her göstergenin yönü (+1 yukarı, −1 aşağı, 0 nötr):

- RSI, `TREND`: RSI 14 > 50 → +1, < 50 → −1. `EXTREMES`: < 30 → +1 (dönüş beklentisi),
  > 70 → −1, arası 0.
- MACD: MACD çizgisi sinyal çizgisinin üstünde +1, altında −1.
- BB: kapanış Bollinger orta bandının (SMA 20) üstünde +1, altında −1.

Gün sınıfı: en az bir gösterge yukarı ve en az biri aşağı → **çelişki**; nötr olmayan en az iki
gösterge var ve hepsi aynı yönde → **uyum**; geri kalanı **belirsiz**.

Çıktı (her ufuk için):

- gün sayıları (çelişki, uyum, belirsiz) ve çelişki günlerinin dönem sayısı (en çok 3 gün arayla);
- en sık çelişki desenleri (ör. RSI +, MACD −, BB +) ve sayıları;
- her gösterge için isabet oranı: göstergenin nötr olmadığı günlerde yönü ile sonraki N günlük
  getirinin işaretinin aynı olma oranı; çelişki günlerinde ve tüm günlerde ayrı;
- çoğunluk oyunun (yönlerin toplamının işareti) çelişki günlerindeki isabeti;
- uyum günlerinin isabeti, yukarı ve aşağı uyum için ayrı gün sayısı ve sonraki ortalama getiri;
- taban oran: dönemde sonraki N günlük getirisi pozitif olan günlerin oranı;
- tanım satırı: yön kuralları, gün sınıfları ve günlük gözlemlerin üst üste bindiği (bağımsız
  olmadığı) notu.

Sunulduğu yer: `CALCULATE_TECHNICALS` ve `RUN_PATTERN_AND_REVERSAL_ANALYSIS` durumları; plan türleri
`EVENTS` ve `PATTERN`. Plan istemine bir satır: göstergelerin uyumu, çelişkisi ya da hangisinin
sonraki getiriyle örtüştüğü bir `EVENTS` alt sorusudur.

Doğrulama: ASELS için 2 Aralık'ta elle yapılan bağımsız pandas hesabı (TREND, 2024-11-28 –
2026-11-16; 492 gün, 166 çelişki, 326 uyum; 20 gün: RSI %65,2, MACD %34,2, BB %57,4, çoğunluk
%56,8, uyum %55,5, taban %65,5) araçla birebir tutmalı; tutmazsa fark açıklanır.

## Yapılmayacaklar

- Evren dışı referans bankaları planlı karşılaştırmalarda kabul etmek (set 2 N09): kapı bugün
  evren dışı her sembolü engelliyor (`gate.py`); bu bir güvenlik kuralı değişikliği, ayrı karar.
- "Hesaplanamıyor" plan işareti ve ret mesajlarına düzeltme ipucu: ayrı adım (bundan sonra).
- Modelin formül yazdığı serbest hesap aracı; yeniden eğitim; WSP.
- Eski yol (`planned=False`) ve eski araç tablosu değişmez.

## Kısıtlar

- Motor `tools/analytics.py`, şemalar `tools/planned_schemas.py` (+ `semantic_problem`), sunucu
  sarmalayıcısı `mcp_server/server.py` (`@_tool`), kanıt cümleleri `harness/planned_evidence.py`
  (yalnız araç çıktısındaki sayılar ve `CONSTANTS`; her öğe tek cümle), sunum
  `harness/planned.py` `PLANNED_STATE_TOOLS` ve `KIND_TOOLS`, plan istemi `harness/plan.py`.
- Model önce (K-163): harness modelin çağrısını yeniden yazmaz; yanlış çağrı geri bildirimle
  reddedilir.
- TDD; tam test takımı yeşil; ruff; kaynak dosyalarda dev ya da tutulmuş soru metni yok.
- Sonuçlar yalnız betimleyici; tavsiye dili yok.

## Ölçüm

- Birim testleri sentetik serilerle bilinen cevaplara karşı; ASELS ve hacim sorusu bağımsız
  pandas hesabına karşı.
- Dev seti ve Burak'ın iki canlı sorusu yeniden koşulur; gerileme aranır (model koşudan koşuya
  değiştiği için plan ve çağrıları aynı kalan sorular ayrıca karşılaştırılır).
- Hedef 1, 3, 4, 5 set 2'nin kaçırdıklarından seçildi: set 2 artık temiz değil. Adil ölçüm için
  Antigravity ile yeni bir set 3 (aynı istem, araçlar yazıldıktan sonra), referans cevapları sistem
  koşmadan önce commit edilir; düzeltilmiş puanlayıcıyla planlı ve eski yol.

## Kararlar

G-23 (`RETURN_1D`), G-24 (`indicator_agreement` ve tanımları), G-25 (en iyi/en kötü pencere),
G-26 (serbest ufuk), G-27 (`exit_timing`); karar satırı K-170. Hepsi Bekliyor.

## Uygulayıcıya kalanlar

Kanıt cümlelerinin ifadesi, iç işlev adları, çıktı sözlüğünün alan adları, çelişki desenlerinin
kaç tanesinin listeleneceği (öneri: en sık 5).

# 2 Aralık — planlı yolun araç kapsamı (K-168; G-18 – G-20)

Burak (2 Aralık): "onay veriyorum başlayalım" — gece günlüğündeki karar maddesi 2'ye: araç
kapsamını genişletmek ve ölçüm için yeni bir tutulmuş set yazdırmak. Madde 3 (hesaplanamayan alt
soruyu planda işaretletmek) ve madde 4 (cevap uzunluğu) onaylanmadı; yapılmadı.

Yeniden eğitim yok, adaptör aynı (`bist-r16-e2`), eğitim verisi, niyet istemi ve eski durum
istemleri değişmedi. Eski yol (`planned=False`) aynı model isteklerini göndermeye devam ediyor.

## Uygulama kararları (Bekliyor)

| No | Karar | Gerekçe |
|---|---|---|
| G-18 | `scan_events` isteğe bağlı `split` alır: bir hisse ya da endeksin kapanışı bir seviyenin (SMA_20/50/200, BB_MIDDLE) üstünde mi; olaylar o güne göre gruplanır ve her grup için ufuk istatistikleri verilir. Yeni araç `laggard_catchup`: her ay sonunda sektörün (ya da XBANK gibi sektör endeksinin) geride kalanları ve öndekileri, sonraki N gündeki sektör medyanına göre fazla getiri. Sektör grubu çalışma evreni dışındaki referans hisseleri de içerir (bankacılıkta GARAN, ISCTR, YKBNK, HALKB, VAKBN; `data/reference/peer_groups.csv`); referans hisselere etiket verilmez. | Dev ve tutulmuş set 1'de "piyasa rejimine göre olay sonrası getiri" ve "sektör içi geride kalanın telafisi" soruları yakın kanıtla cevaplanıyordu. Bankacılıkta evrende tek banka (AKBNK) olduğu için medyan referans hisselerle hesaplanır. |
| G-19 | Yeni araçlar `seasonality` (ay ve takvim ayı getirileri), `return_distribution` (volatilite, tarihsel VaR ve CVaR, en iyi/en kötü günler, en iyi/en kötü N gün hariç getiri), `correlation` (çift korelasyonları ve ilk sembole göre beta); `SERIES`'e `CHANNEL_HIGH/LOW_10/20/55` (bugün hariç önceki N günün en yüksek/en düşüğü); `backtest_rule` isteğe bağlı `exit_conditions` alır (koşulun sağlandığı ilk kapanışta çıkış, en geç `hold_days`; çıkışlı kuralda `hold_days` en fazla 250). | Tutulmuş set 1'in kaçırdığı alt soruların ortak nedeni araç yokluğuydu (mevsimsellik, VaR/CVaR, kanal kırılımı, korelasyon). |
| G-20 | `split` şeması `{ticker, close_above}` biçimine indirildi; olay taramasında "negatif getiri oranı" her zaman verilir; plan isteminde EVENTS satırı "olayları bulma, gruplama ve istatistikleri tek alt sorudur" der. | Canlı ASELS sorusunda model koşul nesnesini (`series/op/ticker`) dört kez yanlış kurdu: harness çağrıyı yeniden yazmaz (K-163), şema sadeleşir. Model `success: DOWN`'ı bırakınca cevapta yalnız yükseliş oranı kalıyordu. |

## Ölçüm

Model `bist-r16-e2` (sıcaklık 0, tohum 42), bugün 2026-11-28 verisiyle; koşular `runs/plan-first-20261203/` (git dışı).

**Tutulmuş set 2 (12 soru, yalnız ölçüm):** `scripts/plan_first_score.py` ile referans sayılarının cevapta bulunma oranı.

| Yol | Sayı eşleşmesi | Yedek paragraf | Ortalama süre | Ortalama uzunluk |
|---|---|---|---|---|
| Planlı | 83/150 (%55,3) | 0 | 62 sn | 6,7k karakter |
| Eski | 23/150 (%15,3) | 0 | 10 sn | 1,1k karakter |

Set 1'de aynı ölçü planlı yol için %35,1, eski yol için %11,9 idi; setler farklı olduğu için iki
oran doğrudan karşılaştırılamaz. Tasarımın kabul eşiği (≥ %60) bu sette de karşılanmadı.
Uydurma sayı yok: her paragraf doğrulayıcıdan geçti (4 cevapta bir paragrafın sorumluluk
reddi satırı eksik diye işaretlendi, sayılar etkilenmedi).

Eksiklerin elle okunması (tanım farkı mı, yanlış mı):

| Soru | Eksik | Neden | Tür |
|---|---|---|---|
| N01 | yıllık volatilite (4) | Model `return_distribution` yerine yalnız `window_stats` çağırdı. | Model araç seçimi |
| N03 | olay istatistikleri | `scan_events` 5 kez `forward_days: 15` ile reddedildi; izinli ufuklar 1/3/5/10/20/60. | Şema kısıtı |
| N04 | en iyi 20 günlük pencere ve ona bağlı her şey | "Bir yıl içinde en yüksek getirili N günlük pencere" aracı yok. | Araç boşluğu |
| N05 | ilk kırılım | Araç kırılımı daralma dönemi bittikten sonra arıyor (2026-01-14); referans en dar günden sonraki ilk kapanış (2025-12-12, hâlâ daralma içinde). | Tanım farkı (açıklanmış) |
| N08 | ortalama süre, kazanma oranı, net getiri | Model çıkış koşulunu doğru kurdu (hold_days önce 250'yi aştığı için bir kez reddedildi). Araç koşulun sağlandığı kapanışta çıkar, soru ertesi açılışta satış istiyor; 26 işlem, referans 23. | Tanım farkı (araç ertesi açılışta çıkışı desteklemiyor) |
| N09 | GARAN, ISCTR, YKBNK sayıları, en kötü ay | Plan bu üç bankayı evren dışı diye çıkardı; referans hisseler gate'i bozmasın diye yalnız `laggard_catchup` içinde kullanılıyor (çağrılar PLAN_MISMATCH ile reddedildi). En kötü ay için `seasonality` çağrılmadı. | Tasarım sınırı + model araç seçimi |
| N10 | altın/ölüm kesişimi ayrı ortalamalar | Model iki koşulu tek `scan_events` çağrısında ANY ile birleştirdi; olay tarihleri ve tek tek getiriler cevapta, grup ortalamaları karışık. | Model çağrı tasarımı |
| N11 | pozitif grup ortalamaları | Günlük getiri serisi yok; model `CLOSE >= 1.05` yazdı (fiyat seviyesi, anlamsız koşul). Sonuçta yanlış olay kümesi. | Araç boşluğu (yanlış koşul cevapta açıkça görünüyor) |
| N12 | ikinci dönem korelasyonu, getiri farkı | 16 alt soru, 6'sı plan sınırı (PLAN_TOO_LONG) nedeniyle hesaplanmadı; ikinci dönem için ayrı korelasyon çağrılmadı; iki getirinin farkı hiçbir araçta yok (model hesap yapmaz). | Plan sınırı + model |

**Dev seti (11 soru) G-19 ile (v5) ve öncesi (v4):** 11 sorunun hiçbirinde yedek paragraf
yok. D03, D05, D06, D09, D11 aynı. D04'te plan değişti; "olaydan 20 gün sonraki getiri"
artık uyumsuzluk aracından geliyor, Mart 2025 tepesinin "aday değil" kararı korunuyor. D10
kısaldı (9,1k → 4,4k), kanıt aynı. D02'ye bir getiri alt sorusu eklendi. Gerileme görülmedi.

**Tam test takımı:** 4124 geçti, 102 atlandı.

**Önerilen sonraki adımlar (Burak'ın kararı; set 2'ye bakılarak seçildikleri için uygulanırsa set 2 de artık temiz ölçüm olmaz):**
1. `scan_events` ufuk listesini serbest bir aralığa açmak (ör. 1–60), (N03).
2. Günlük getiri serisi (`RETURN_1D`) ve "en yüksek getirili N günlük pencere" ölçüsü (N11, N04).
3. Kural testinde "ertesi açılışta çıkış" seçeneği (N08).
4. Referans banka hisselerini karşılaştırma için planda kabul etmek; gate yalnız niyetteki hisseye bakar (N09).

## Açıklama (dürüstlük notları)

- G-19 araç türleri tutulmuş set 1'in kaçırdığı alt sorulardan seçildi; bu yüzden set 1 artık
  temiz bir ölçüm değildir. Ölçüm için yeni set 2 kullanıldı.
- Set 2 araçlar yazıldıktan sonra Antigravity (`agy`, Gemini) ile yazıldı: 16 soru, sabit
  tohumla (42) 12'si seçildi (`eval/plan_first/heldout2.md`, commit `b29b7de`). İstem set 1'inkiyle
  aynı, yalnız evren listesine XU030/XBANK/XUSIN ve 5 banka referans hissesi eklendi
  (`eval/plan_first/agy_prompt_heldout2.md`).
- agy istemini seçerken eski, kullanılmamış agy partilerinin ilk birkaç sorusu kısa süre
  görüldü; set 2 yeni bir koşudur ve o partilerden soru içermez.
- Referans cevaplar (`scripts/heldout2_reference.py`, yalnız pandas, motor kodu içe aktarılmaz)
  sistem set 2'de koşmadan önce commit edildi (`598aad2`). Set 2 yalnız ölçüm içindir; sonucuna
  göre ayar yapılmadı.

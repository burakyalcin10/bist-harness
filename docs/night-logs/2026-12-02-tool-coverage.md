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
| Planlı | 83/150 (%55,3); düzeltilmiş 76/150 (%50,7) | 0 | 62 sn | 6,7k karakter |
| Eski | 23/150 (%15,3); düzeltilmiş 7/150 (%4,7) | 0 | 10 sn | 1,1k karakter |

Düzeltme (2 Aralık, `8bb7df5`): puanlayıcı cevaptaki `[E16]` gibi kanıt etiketlerini de sayı olarak okuyordu (16,01 referansı `[E16]` ile "eşleşmişti"). Düzeltilmiş oranlar yukarıda; set 1 için planlı %29,2, eski yol %2,2 (önce %35,1 ve %11,9).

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

## Cevap uzunluğu ve tekrar (K-169; G-21, G-22)

Burak'ın canlı sorusu (THYAO ve PGSUS hacim patlamaları, 2 Aralık) 18.875 karakterlik bir cevap
üretti: 113 satırın 45'i aynen tekrar, 20 satır araç tanımı. Burak (2 Aralık): "Ölçüm planı
yapalım A ve D okey gözüküyor onunla başlayalım". B (olay listesine sınır) ve C (yargıya yalnız
özet satırları) onaylanmadı, yapılmadı.

| No | Karar | Gerekçe |
|---|---|---|
| G-21 | Alt soru turuna yalnız daha önce gösterilmemiş kanıt cümleleri verilir; cümleler metne göre eşlenir (aynı çağrı tekrarlanınca aynı cümle yeni etiketle gelir). Tamamı gösterilmişse "kanıtı Sx ile aynı" göndermesi, bir kısmı gösterilmişse "(Kanıtın bir kısmı Sx paragrafında.)" notu. Yargı turu diğer grupları okumaya devam eder; cevabından yalnız gösterilmiş bir cümleyi tekrar eden satırlar çıkarılır; kendi cümlesi kalmazsa "Model bu soru için kanıtı tekrarladı, yeni bir okuma yazmadı" yazılır. | `bist-r16-e2` verilen her satırı kopyalıyor (yeniden eğitim yok). Sayılar ve modelin çağrıları değişmez; yalnız hangi satırın hangi paragrafta gösterildiği. Yargı çıktısından satır çıkarmak modelin okumasını değiştirmez: çıkan satırlar zaten gösterilmiş kanıt cümleleridir. |
| G-22 | Etiket ve kontrol bölümü (niyetin asgari kanıtı) ilk 3 atıflı satırı gösterir, kalanını etiketleriyle anar; harness notları (veri sonu, ön kayıtlı dönem) ve sorumluluk reddi aynen kalır. Kapı ve etiket aynı kanıtı kullanmaya devam eder. | Bu bölüm çoğu soruda ilgisiz (haftanın günü testi, standart backtest) ve cevabın sonunu dolduruyordu. |

Ölçüm (`b11a718` öncesi ve sonrası; canlı soru, dev seti, set 2 planlı yol):

| Koşu | Karakter | Aynen tekrar eden satır | Araç tanımı satırı | Yedek paragraf |
|---|---|---|---|---|
| Canlı soru | 18.875 → 8.763 | 45 → 0 | 20 → 3 | 0 |
| Dev (11) | 67.430 → 48.932 | 117 → 4 | 29 → 22 | 0 |
| Set 2 (12) | 80.157 → 47.695 | 165 → 1 | 41 → 20 | 0 |

Set 2 puanı önce ve sonra aynı: 76/150 (%50,7). Kaybolan sayıların hepsi ya etiket bölümünden
(beklenen, kayıtta) ya da modelin bu koşuda farklı plan veya çağrı yaptığı sorulardan geliyor:
plan ve çağrıları iki koşuda aynı kalan 11 soruda etiket bölümü dışında kaybolan sayı yok.

**Bulgu: model koşudan koşuya aynı değil.** Sıcaklık 0 ve tohum 42 ile, kod değişmeden, 23
sorunun 12'sinde plan ya da araç çağrıları iki koşu arasında farklı çıktı (ör. D08'de
`BB_LOWER <= CLOSE` yerine `LOW <= BB_LOWER`). Açıklama kodu çağrılardan sonra çalıştığı için bu
fark G-21/G-22'den gelemez; uzaktaki Ollama sunucusunun deterministik olmamasından geliyor
(olası neden: GPU üzerinde toplu işleme ya da önbellek). Önceki "deterministik" ifadeleri bu
açıdan zayıf: tek koşuluk puanlar birkaç puan oynayabilir. Sunumda tekrar sorulan bir soru
farklı bir plan çıkarabilir.

Açık kalanlar: canlı soruda S4 hâlâ uzun (modelin çağırdığı gösterge araçlarının soruyla ilgisiz
satırları); yargı soruları çoğunlukla okuma yazmıyor (artık açıkça görünüyor); pozitif/negatif
kapanış ayrımı için günlük getiri serisi yok (öneri, onay bekliyor).

## Araç boşlukları, yol A (K-170; G-23 – G-27)

Tasarım `docs/superpowers/specs/2026-12-02-tool-gaps-design.md`, plan
`docs/superpowers/plans/2026-12-02-tool-gaps.md`. Burak (2 Aralık): "Yol A yı tercih edersek,
hocanın istemi dışına çıkar mıyız, çıkmayacaksak başlayalım"; yürütme yöntemi bana bırakıldı
(tek oturum). Hepsi Python araçlarıyla hesap (PDF: "Python tools calculate"); model, adaptör,
eğitim verisi, niyet istemi ve eski durum istemleri değişmedi.

| No | Karar | Gerekçe |
|---|---|---|
| G-23 | `RETURN_1D` serisi: kapanış / önceki kapanış − 1, yüzde; `scan_events` ve `backtest_rule` koşullarında. | Hacim sorusu yüksek hacimli günleri pozitif ve negatif kapanış diye ayırmayı istiyor; hiçbir koşul bunu ifade edemiyordu. |
| G-24 | Yeni araç `indicator_agreement`: RSI (TREND: 50'nin üstü/altı; EXTREMES: 30/70), MACD (sinyal çizgisine göre), kapanış (Bollinger orta bandına göre) yönleri; çelişki, uyum ve belirsiz günler; çelişki desenleri (en sık 5); her ufuk için gösterge başına isabet (tüm günler ve çelişki günleri), çoğunluk oyu, uyum günleri, taban oran. Günlük gözlemler örtüşür; araç tanımında yazılı. | ASELS sorusu (göstergeler çeliştiğinde hangisi sonraki getiriyle örtüşüyor) hiçbir araçla hesaplanamıyordu. |
| G-25 | `window_stats` ölçüleri `BEST_WINDOW` / `WORST_WINDOW`, `window_days` 2–250 (varsayılan 20). | "En sert yükseliş/düşüş dalgası" soruları için. |
| G-26 | `forward_days` 1–120 arası serbest tam sayı (en çok 6). | 15, 25, 30 günlük ufuklar listede yoktu. |
| G-27 | `backtest_rule.exit_timing`: `SAME_CLOSE` (varsayılan, eski davranış) ya da `NEXT_OPEN`; argüman yalnız verildiğinde sonuç kimliğine girer. | "Ertesi gün açılışta sat" kuralları test edilemiyordu. |

Yapılmadı (ayrı karar): evren dışı referans bankalarını kapıdan geçirmek, "hesaplanamıyor" plan
işareti, ret mesajına düzeltme ipucu.

**Uzak makine kullanılmadan yapılan doğrulama (2 Aralık akşam):**

- Tam test takımı: 4175 geçti, 102 atlandı; değişen dosyalarda ruff temiz.
- Canlı ASELS sorusu (`live_v7`, araçlar yazıldıktan sonra tek koşu): model `indicator_agreement`
  çağırdı; cevaptaki sayılar tasarımdaki bağımsız pandas hesabıyla birebir: 492 gün, 166 çelişki,
  326 uyum; 20 gün RSI %65,16, MACD %34,19, BB %57,42, çoğunluk %56,77, uyum %55,52, taban
  %65,47.
- Canlı hacim sorusu (`live_v7`): olay sayıları ve getiriler bağımsız pandas hesabıyla aynı
  (THYAO 9 gün, 9 olay, 5 gün ortalama %2,23, medyan %1,41, başarı %66,67; 20 gün medyan %3,96,
  pandas %3,95, yuvarlama; PGSUS 9 gün, 7 olay). **Model `RETURN_1D`'yi kullanmadı:** pozitif ve
  negatif kapanış ayrımı yerine aynı olay kümesini `success: DOWN` ile bir kez daha taradı; S2
  "S1 ile aynı" kaldı. K-163 gereği harness bunu düzeltmez. Bağımsız hesap ayrıca şunu gösteriyor:
  bu dönemde THYAO'nun 9 yüksek hacimli gününün hepsi pozitif kapanış, PGSUS'un 9 gününün 8'i
  (tek negatif gün 2025-08-26; sonraki 5 gün %−8,68, 20 gün %−11,86). Yani sorunun düşüş tarafı
  bu veride neredeyse boş; doğru cevap bunu söylemeli.

**Ölçüm (3 Aralık, `bist-r16-e2`, sıcaklık 0, tohum 42).** İlk deneme Tailscale kapalıyken
yapıldı: 35 sorunun hepsi `MODEL_UNAVAILABLE`, modele hiç istek ulaşmadı (dosyalar
`*_unavailable` adıyla ayrıldı). Bağlantı açılınca yeniden koşuldu.

Set 3 (`eval/plan_first/heldout3.md`, referans `dda17fe`'de sistem koşmadan önce commit edildi),
düzeltilmiş puanlayıcı:

| Yol | Sayı eşleşmesi |
|---|---|
| Planlı | 75/143 (%52,4) |
| Eski | 4/143 (%2,8) |

Karşılaştırma için set 2 (aynı istem, araçlardan önce): planlı %50,7, eski %4,7. Eşik (%60)
karşılanmadı. Yeni araçlar 12 sorunun 8'inde kullanıldı (`RETURN_1D` T01, T03;
`BEST_WINDOW`/`WORST_WINDOW` T02, T04, T10; `indicator_agreement` T05, T08; `exit_timing:
NEXT_OPEN` T09). Soru başına: T01 2/18, T02 10/15, T03 2/7, T04 6/18, T05 2/6, T06 6/7, T07 9/9,
T08 10/11, T09 3/12, T10 4/12, T11 14/18, T12 7/10.

Düşük puanların nedenleri (cevaplar elle okundu):

- **Model çağrı hatası:** T01'de rejim olarak hissenin kendi SMA50'si yerine XU100'ün SMA50'si
  seçildi ve koşul `BB_LOWER <= 0` yazıldı (doğrusu `LOW <= BB_LOWER`). T09'da örneklem içi
  çağrının koşulu `MACD_SIGNAL` ile `MACD_SIGNAL`'in kesişimi diye yazıldı, reddedildi; örneklem
  dışı çağrı doğru.
- **Araç boşluğu:** T11 XU100'ün 100 günlük ortalamasına göre rejim istiyor; `split.close_above`
  yalnız SMA_20, SMA_50, SMA_200 ve BB_MIDDLE kabul ediyor. Model aynı hatayla 10 kez reddedildi.
- **Kapı (bilinen, ayrı karar):** T04'te GARAN, ISCTR ve YKBNK çalışma evreninin dışında kalan
  referans bankalar; planlı çağrılar reddedildi. Ret mesajı "veya bir sektör emsali" diyor ama
  AKBNK'nin evren içinde emsali yok; mesaj yanıltıcı.

Dev seti v8 ile v6 karşılaştırması (11 soru): gerileme yok. Sonuçlar aynı (10 WATCH, 1
REJECT_SIGNAL). Plan ve çağrıları aynı kalan 3 soruda (D05, D06, D09) cevap karakterine kadar
aynı, kaybolan sayı 0. Reddedilen çağrılar 2 → 1, harness sorunları 5 → 3. Yeni araçlar 6 soruda
kullanıldı. Diğer 8 soruda model farklı çağrılar yaptı (bkz. deterministik olmama bulgusu).

Set 2 artık temiz değil: kaçırdıkları G-23, G-25, G-26, G-27'yi seçtirdi. Set 3 yalnız ölçüm
için; yukarıdaki nedenlerden hiçbiri bu oturumda düzeltilmedi.

**Onay ve iki küçük düzeltme (3 Aralık).** Burak: "onaylıyorum" (G-23 – G-27, K-170 ve iki
öneri). Referans bankalar için kapı kararı ayrıca soruldu; Burak: "gerek yok hocanın soruları
evren içi oluyor zaten". Kapı değişmez: evren dışı semboller planlı çağrılarda reddedilmeye devam
eder (G-29 mesajı bunu açıkça söyler).

| No | Karar | Gerekçe |
|---|---|---|
| G-28 | `SMA_100` serisi; `scan_events.split.close_above` artık SMA_20, SMA_50, SMA_100, SMA_200, BB_MIDDLE kabul eder. Endeks rejimi zaten vardı (`split.ticker`, G-20). | Set 3 T11 (XU100'ün 100 günlük ortalaması) 10 kez reddedildi. |
| G-29 | Plan dışı sembol reddi izinli hisseleri tek tek sayar; evren dışı sembol için "outside the study universe" der. "Veya bir sektör emsali" ifadesi kalktı. | Set 3 T04'te mesaj, evren içinde emsali olmayan AKBNK için emsal öneriyordu. |

Doğrulama: TDD; tam test takımı 4178 geçti, 102 atlandı. Eski yolun şemaları değişmedi. **Set 3
artık temiz değil** (G-28 ve G-29'u o setin kaçırdıkları seçtirdi). Bir sonraki ölçüm yeni bir
setle yapılmalı.

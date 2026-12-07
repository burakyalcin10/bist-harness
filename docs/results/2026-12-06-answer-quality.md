# Cevap kalitesi ölçümleri (sprint 10, K-179)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

- Spec: `docs/superpowers/specs/2026-12-06-answer-quality-design.md`
- Plan: `docs/superpowers/plans/2026-12-06-answer-quality.md`
- Dal: `sprint-10-dev`

Kayıtlar `runs/sprint10/<adım>/` altında; `runs/` git dışında. Model `bist-r16-e2`, 5070'li makinede.

Her adım şu sırayla ölçülür:
1. etkilenen sorular `scripts/plan_first_select.py` ile seçilir;
2. seçilenler, o adımın commit'ine sabitlenmiş bir worktree'de yeniden koşulur;
3. sonuç `scripts/plan_first_merge.py` ile önceki adımın kayıtlarına birleştirilir;
4. `scripts/plan_first_score.py` ve `scripts/plan_first_judgements.py` ile sayılır.

## Taban

Kod main `11aa6e0` ile aynı (K-174 + K-175). Kayıtlar sprint-9 worktree'sinden kopyalandı:
- set 1–4: `runs/night-20261206/heldout{,2,3,4}_k175.jsonl`;
- set 7: `runs/wsp3/heldout7_k175.jsonl`.

| Set | Sayı eşleşmesi | Yargı alt sorusu | Hüküm (sayaç) | Hüküm (elle) | Ret | Yedek metin (kayıt / paragraf) |
|---|---|---|---|---|---|---|
| 1 | 168/203 | 8 | 2 | 0 | 4 | 0 / 1 |
| 2 | 96/150 | 8 | 0 | 0 | 6 | 0 / 0 |
| 3 | 72/143 | 7 | 2 | 0 | 6 | 0 / 0 |
| 4 | 107/173 | 6 | 2 | 0 | 2 | 1 / 0 |
| **1–4** | **443/669** | **29** | **6** | **0** | **18** | **1 / 1** |
| 7 | 98/178 | 10 | 2 | 0 | 2 | 0 / 0 |

Sayacın "hüküm" saydığı 8 paragrafın hepsi elle okundu: H02 S2 ve S3, T02 S2, T05 S2, U04 S2, U07 S4,
X04 S2 ve S3. Hepsi kanıt satırlarının aynen tekrarı. Daha önceki bir paragrafta gösterilmemiş
kanıtı tekrar ettikleri için `_drop_restated` onları silmemiş. Yani tabanda 39 yargı alt sorusunun
hiçbirinde hüküm yok. Bu, spec'teki "en az 21/29" sayısından daha kötü.

Bu yüzden sprint 10'dan sonraki koşularda kayıt, açıklamaya verilen kanıt cümlelerini de taşıyor
(`plan_first_eval.py`, `evidence` alanı). Sayaç bir paragrafın her satırı bir kanıt cümlesiyse onu
tekrar sayıyor. Taban kayıtlarında bu alan yok; tabanın değeri yukarıdaki elle okumadır.

### Set 7 için bağımsız cevaplar (Görev 10'da karşılaştırılacak)

Modelden bağımsız, pandas ile hesaplandı (6 Aralık teşhisi). Araçların tanımları kullanıldı:
bölünme düzeltmesi açık, Bollinger std ddof=1, `EPISODE_GAP=3`.

| Soru | Değerler |
|---|---|
| X05 | En iyi 20 günlük aralık 2024-03-18 → 2024-04-19, %62,48; aralık sonunda RSI 82,77. Aynı aralıkta GARAN %34,13, ISCTR %27,73, YKBNK %51,68, XU100 %11,19. Fazla getiri sektöre göre +24,63, XU100'e göre +51,29 puan. |
| X07 | 4 olay. En iyisi 2023-05-03 (+%30,92), en kötüsü 2025-03-21 (−%2,55). |
| X08 | Altın kesişim: 4 olay, 20 günlük ortalama getiri %0,70. Ölüm kesişimi: 2023-05-08, 2024-05-28, 2024-10-23, 2025-12-17; 20 günlük ortalama +%3,68; başarı %25. |
| X09 | ENJSA: getiri %324,72, volatilite 38,63, en büyük düşüş −%25,86, zirveye dönüş 2025-08-13. AKSEN: getiri %134,42, volatilite 43,24, en büyük düşüş −%35,40, zirveye dönüş 2025-10-16. XU100: %169,30. Getiri farkının en açıldığı gün 2026-04-17 (253,43 puan). |
| X12 | Düşüş 2024-07-22 → 2024-11-05, −%22,86. Dipten 30 işlem günü sonrası 2024-12-17. En dirençli MPARK (−%11,94); en güçlü toparlanma ISMEN (+%42,85). |

X05'teki banka emsalleri evren dışında (Burak'ın 3 Aralık kararı). Sistem onları hesaplamayacak;
yalnız karşılaştırma için buradalar.

## G-35: yargı turu — denendi, kalmadı

Set 1–4'ün yargı alt soruları (`select judgement`, 27 tur) bir kez kaydedildi
(`runs/sprint10/probe/inputs_heldout*.pkl`, `scripts/judgement_probe.py capture`). Bütün turlar bu
aynı girdilerle koştu, yani farklar yalnız istemden ve harness kuralından geliyor.

### Tur 1: A ve B (`0914f77`)

| Varyant | Hüküm (sayaç) | Hüküm (elle) | Doğru | Yanlış | Ret | Yedek metin |
|---|---|---|---|---|---|---|
| taban | 0 | 0 | 0 | 0 | 0 | 0 |
| A (yalnız istem) | 5 | 0 | 0 | 0 | 2 | 1 |
| B (istem + `verdict` alanı) | 14 | 4 | 1 | 3 | 0 | 0 |

- A'nın 5 "hükmü" sorunun kopyası.
- B'nin sayaçtaki 14 hükmünden:
  - 10'u soruyu soru olarak tekrar ediyor;
  - 1'i kanıt parçası (U03 S2);
  - 4'ü gerçek hüküm:
    - H06 S3 "Hayır": doğru, ama gerekçesi yok;
    - N03 S4: yanlış. Yalnız a dönemini görüp "aynı şekilde çalışıyor" dedi;
    - N03 S5: yanlış. Bollinger'i trend göstergesi saydı;
    - T11 S10: yanlış. İki koşul varyantını iki rejim sandı.
- Kök neden: yargı penceresi gruplardan sırayla 10 satır alıyor. Bir tarafın olay olay satırları
  öbür tarafın özetini dışarıda bırakıyor. 9B de "eksik tarafı söyle" kuralına uymuyor.

Planın kuralı B'yi seçer (1 doğruya 0). Ama B'nin gerçek hükümlerinden üçü, kanıtın kapsamadığı
bir tarafa verilmiş. Spec bunu başarısızlık sayıyor. Bu yüzden B'yi iki harness kuralıyla
denedim. İkisi de hükmü yazmıyor:
- katmanlı pencere: önce her grubun özet satırları, sonra tanımlar, en son olay satırları;
- soru biçiminde verilen hüküm bir kez yeniden sorulur, soru satırları paragraftan atılır.

### Tur 2: B + pencere + soru kuralı (`a16546c`)

| Varyant | Hüküm (sayaç) | Hüküm (elle) | Doğru | Yanlış | Ret | Yedek metin |
|---|---|---|---|---|---|---|
| B2 | 9 | 5 | 2 | 3 | 11 | 4 |

- Doğru:
  - H06 S3 "Hayır" (gerekçesiz);
  - N08 S2: strateji iki dönemde de al-tut'un çok gerisinde, gerekçe etiketli.
- Yanlış ya da desteksiz:
  - H09 S2: pencerede yalnız THYAO'nun ayları vardı, ama model "havacılık hisselerinde tutarlı bir
    mevsimsellik gözleniyor" dedi. Ağustos ortalamasını tek bir yıl taşıyor (2022-08 %45,04).
  - U07 S4: "sektörüne göre güçlü" diyor. Kanıtta emsal yok; model XU100 ile kıyasladı (%103,78'e
    karşı %47,71). Referansta AKBNK emsal ortalamasının 26,93 puan gerisinde.
  - T11 S10: aynı yanlış hüküm ("iki rejimde aynı etkinlikle"). Pencere bu kez rejim ayrımının
    yalnız "sağlanırken" tarafını gösterdi. İki koşul varyantı 10 satırı paylaştı.
- Cevap değil:
  - U03 S3 "neden" sorusuna öncülü tekrarlıyor;
  - N11 S3 iki koşullu varsayım yazıyor;
  - N03 S4 ve U03 S2 yalnız etiket listesi.
- Yeni yedek metin: H01 S3, H10 S3, T02 S2, U04 S2.
  - İlk cevap soru olduğu için reddedildi.
  - İkinci cevap H10, T02 ve U04'te gerçek bir hüküm, ama etiketsiz; doğrulayıcı reddetti.
    H01'de ikinci cevap şemaya uymadı.
  - Tek tekrar hakkı soru kuralına gitti.
- Yanlış Bollinger hükmü (N03 S5) bu turda yok; tekrar notuna döndü.

### Karar

Kabul kuralı yeni ret ve yedek metin istemiyor. Bu tur ise 11 ret ve 4 yedek metin getirdi.
Gerçek hükümlerin 3'ü 5'te kanıtın kapsamadığı tarafa verilmiş. Bu yüzden G-35 kalmadı:
`a16546c` geri alındı, planlı yolun yargı turu tabandaki gibi. Hükmü harness yazamaz, yani istemle
gidilecek yol burada bitiyor. 9B'ye "eksik tarafı söyle" davranışını öğretmek ince ayar ya da WSP
işi; spec bunu bu sprintin dışında bıraktı, karar Burak'ın.

Tabanda ayrıca eski bir kusur var. Tek parantezde birden çok etiket olan tekrar satırları
(`[E1, E6]`) silinmiyor, çünkü etiket ifadesi tek etiket okuyor (T02 S2, U04 S2). Düzeltmesi
`a16546c`'deydi ve onunla birlikte geri alındı.

## G-36: `window_stats` çıktıları — kaldı

- Commit: `1ab3895`.
- Değişiklik: her hisse için fazla getiri, zirveye dönüş tarihi, yıllıklandırılmış volatilite.
- Önceki adım: taban (G-35 geri alındığı için).
- Seçici: `window`, 20 soru:
  - set 1: H05 H08 H11;
  - set 2: N01 N02 N04 N09 N12;
  - set 3: T02 T04 T08 T10 T12;
  - set 4: U01 U02 U04 U05 U06 U07 U10.
- Kayıtlar: `runs/sprint10/g36/`.

| Set | Taban | G-36 | Ret | Yedek metin (kayıt / paragraf) | Yargı hükmü (sayaç) |
|---|---|---|---|---|---|
| 1 | 168/203 | 170/203 | 4 → 4 | 0 / 1 → 0 / 1 | 2 → 2 |
| 2 | 96/150 | 102/150 | 6 → 10 | 0 / 0 → 0 / 0 | 0 → 0 |
| 3 | 72/143 | 75/143 | 6 → 6 | 0 / 0 → 0 / 0 | 2 → 1 |
| 4 | 107/173 | 112/173 | 2 → 1 | 1 / 0 → 1 / 1 | 2 → 0 |
| **1–4** | **443/669** | **459/669** | **18 → 21** | **1 / 1 → 1 / 2** | **6 → 3** |

- Puanı değişen 8 sorunun hepsi yükseldi, düşen soru yok:
  - H08 12 → 14;
  - N01 6 → 9, N04 5 → 6, N12 12 → 14;
  - T04 5 → 7, T10 5 → 6;
  - U07 5 → 7, U10 16 → 19.
- Sayacın yargı hükmü 6 → 3. Bunların hepsi tabanda da elle okunup tekrar sayılmıştı. G-36 kayıtları
  kanıt cümlelerini taşıdığı için sayaç artık onları tekrar sayıyor; yargı turunda bir değişiklik yok.
- Yeni retler:
  - Tümü N09'da (4 → 8) ve aynı türden: `window_stats`'ta evren dışı banka emsali (GARAN, ISCTR,
    YKBNK) için `PLAN_MISMATCH`. Tabandaki 4 ret de bu. Model yeni çıktıyı gördükten sonra emsali
    daha çok denedi. N09'un puanı değişmedi.
  - Emsaller spec'te hedef dışı.
- Yeni yedek paragraf: U07 S1'in son parçası.
  - Model bu kez `laggard_catchup` ve `return_distribution`'ı da çağırdı (tabanda üç
    `window_stats` ve `rank_sector_relative_strength` vardı).
  - `laggard_catchup` satırlarını açıklarken etiketsiz bir cümle yazdı ve doğrulayıcı onu reddetti.
  - Aynı soruda ret 2 → 1, puan 5 → 7.

**Karar: kaldı. Bu, kabul kuralının harfinden bir sapma.** Kural yeni ret ve yedek metin
istemiyor. Ama yeni retler tabanda zaten olan emsal retinin tekrarı, yeni yedek parça da tabanın hiç
yapmadığı bir çağrının açıklaması. Puan 16 artıyor ve hiçbir soru düşmüyor. Burak geri almak isterse
`1ab3895`'i geri almak yeter, ama sonraki adımların "önceki" kayıtları G-36'yı içeriyor.

## G-37: dönem bağlama ve işlem günü takvimi — kalmadı

- Commit: `6d50c3c`.
- Değişiklik:
  - bulunan bir aralık sonraki alt sorunun dönemi olabilir;
  - aralık satırlarına, bitişten +5/+10/+20/+30/+60 işlem günü sonraki tarihler eklendi.
- Önceki adım: G-36.
- Seçici: `ranges`, 17 soru:
  - set 1: H05 H08 H11;
  - set 2: N02 N04 N09 N12;
  - set 3: T02 T04 T08 T10 T12;
  - set 4: U02 U04 U06 U07 U10.
- Kayıtlar: `runs/sprint10/g37/`.

| Set | G-36 | G-37 |
|---|---|---|
| 1 | 170/203 | 170/203 |
| 2 | 102/150 | 96/150 |
| 3 | 75/143 | 75/143 |
| 4 | 112/173 | 111/173 |
| **1–4** | **459/669** | **452/669** |

- Hedef ölçü: bulunan bir aralığı dönem olarak kullanan sonraki çağrılar. Önce 0, sonra 0.
  - Sayım: dönemi plan dönemi olmayan, ama başlangıcı ya da bitişi kanıtta görünen bir tarih olan
    çağrılar.
- Çağrısız tur 0 → 14. Hepsi aralık satırlarını gören `LOAD_MARKET_DATA` turlarında:
  - N12: 8 alt sorunun 7'si;
  - U10: 4;
  - H08, N04, T10: birer.
- Puan değişimi: N12 14 → 8, U10 19 → 18.
- Ret 21 → 19, yedek paragraf 2 → 1.

**Karar: kalmadı.** `d548247` ile geri alındı.
- Hedef ölçü hiç hareket etmedi, puan düştü.
- Dönem cümlesinin değişmesi modeli çağrıdan vazgeçirdi. Bu, K-176'daki şema ekinin X02'de yaptığının
  aynısı: 9B, araç çağıran istemin metnine çok hassas.
- T02 ve U04'ün "aynı tarih aralığında" sorusu G-34'ün aralık satırıyla kalıyor.

## G-38: EXTREMES için tarama turu — kalmadı

- Commit: `e70da62`.
- Değişiklik:
  - EXTREMES alt sorusu `RUN_PATTERN_AND_REVERSAL_ANALYSIS` turunu da alıyor;
  - `scan_events` satırları grubun başına geçiyor.
- Önceki adım: G-36.
- Seçici: `extremes`, 12 soru:
  - set 1: H05;
  - set 2: N02 N04 N09 N12;
  - set 3: T02 T10 T12;
  - set 4: U02 U04 U06 U10.
- Kayıtlar: `runs/sprint10/g38/`.
- Puan: dört sette de G-36 ile aynı, **459/669**.
- Yeni tarama turunda `scan_events` hiç çağrılmadı. Yapılan çağrılar:
  - `seasonality` (H05, N02, U02);
  - `detect_reversal_events` (N04, N09, T02, U10'da dört kez);
  - `indicator_agreement` (N12'de iki kez).
- T10, U04 ve U06'da tarama turu çağrısız geçti (çağrısız tur 0 → 3).
- Ret 21 → 29: N12 +5, U10 +4, U04 +1, U06 +1, N09 −3.

**Karar: kalmadı.** `82acd99` ile geri alındı.
- Spec'in adını koyduğu risk (G-11'in gürültü çağrıları) çıktı; hedeflenen `scan_events` çağrısı
  çıkmadı.
- X07'deki tür hatası planda kalıyor. Bu yolla düzelmiyor.

## G-40: yinelenen çağrıda bir kez sorma — kaldı

- Commit'ler: `411c876` (ilk sürüm), `7a37c7b` (düzeltme).
- Değişiklik: koşul turunda (`RUN_PATTERN_AND_REVERSAL_ANALYSIS`, `RUN_BACKTEST`) bir alt sorunun
  bütün çağrıları başka bir alt sorunun çağrısıyla aynıysa, model bir kez yeniden sorulur.
- Önceki adım: G-36. Kontrol: `62376a5` (G-36 kodu), aynı sorular, aynı sırada.
- Seçici: `shared`, 13 soru:
  - set 1: H02 H04 H06;
  - set 2: N03 N05 N07 N11;
  - set 3: T03 T05 T06;
  - set 4: U05 U08 U11.
- Kayıtlar: `runs/sprint10/ctl40/`, `runs/sprint10/g40/` (ilk sürüm), `runs/sprint10/g40b/`
  (düzeltme).

| 13 sorunun toplamı | Kontrol (`62376a5`) | İlk sürüm (`411c876`) | Düzeltme (`7a37c7b`) |
|---|---|---|---|
| Sayı eşleşmesi | 103/155 | 109/155 | 109/155 |
| Çağrısız tur | 0 | 4 | 0 |
| Ret | 1 | 1 | 1 |
| Yeniden sorulan tur | — | kayıtta yok | 18 |

- **İlk sürüm:** spec'e göre ikinci cevapta çağrı yoksa tur çağrısız sayılıyordu. 9B, meşru
  paylaşımlarda (H06 S2, N03 S3, N07 S2, N11 S2) notu çağrısız cevapladı; bu dört alt soru
  çağrısını kaybetti.
- **Düzeltme:** yeniden sorulan tur başka geçerli çağrı önermezse ilk cevabın çağrısı kalır. Bu çağrı
  modelin kendi çağrısı; harness okumayı yeniden yazmıyor.
- **Yeniden sorulan 18 tur:**
  - 3'ünde model kendi çağrısını yaptı: T03 S2, U05 S2, U11 S2.
  - 15'inde aynı çağrıyı tekrarladı ve bugünkü gibi bağlandı.
- **Soru soru (kontrole göre):**
  - U11 +6: S2 kendi çağrısını yaptı. Kazanç iki ayrı koşuda (ilk sürüm ve düzeltme) aynı çıktı.
  - N07 +1.
  - T06 −1: planlar farklı (kontrolde 4 alt soru, düzeltmede 5); yeniden sorulan iki tur da aynı
    çağrıyı tekrarladı. Fark planlayıcı gürültüsü ("Belirlenimcilik").
- Set 1–4 (G-36 kayıtlarına birleştirilmiş): 459 → **464/669**.
- İlk G-40b koşusu yarıda kaldı: 5070'li makinede ekran kartı düştü, Ollama işlemciye geçti (H02 ve
  H04 `MODEL_UNAVAILABLE`). Kart geri gelince 13 soru baştan koşuldu; `UNAVAILABLE` kaydı yok.

**Karar: kaldı (`7a37c7b`).** Hedef tuttu: yeniden sorulan turların bir kısmı farklı çağrı yaptı.
Puan kontrolün altına düşmedi, ret aynı kaldı.

## G-39: `split` örneği — kaldı (Burak'ın kararı)

- Commit: `dc3fb95`.
- Değişiklik: `scan_events` şemasındaki `split` açıklaması artık iki seçenek sunuyor: taranan
  hissenin kendisi ya da XU100. Eski açıklamadaki tek örnek XU100'dü; set 7 X02'de model hissenin
  kendi rejimini sormak yerine bu örneği kopyalamıştı.
- Önceki adım: G-40. Kontrol: `7a37c7b`, aynı sorular, aynı sırada.
- Bu ölçümden itibaren koşular korumalı (`run_guarded.sh`): her soru tek başına koşuyor, kart her
  sorudan önce kontrol ediliyor.
- Seçici: `pattern`, 34 soru:
  - set 1: H01 H02 H04 H05 H06 H10;
  - set 2: N02 N03 N04 N05 N06 N07 N09 N10 N11 N12;
  - set 3: T01 T02 T03 T05 T06 T07 T10 T11 T12;
  - set 4: U02 U03 U04 U05 U06 U08 U10 U11 U12.
- Kayıtlar: `runs/sprint10/g39/`, `runs/sprint10/ctl39/`.

| 34 sorunun toplamı | Eski kayıtlar | Kontrol (`7a37c7b`) | G-39 (`dc3fb95`) |
|---|---|---|---|
| Sayı eşleşmesi | 310/446 | 307/446 | 306/446 |
| Ret | 10 | 6 | 8 |
| Çağrısız tur | 0 | 0 | 2 |

- **`split` bağımsız değişkenleri, önce → sonra:**
  - H01: XU100 / SMA_200 → THYAO / SMA_200. Hisse artık kendi 200 günlük ortalamasına göre
    ayrılıyor; H01 +4.
  - H10: XU100 / SMA_200 → MPARK / SMA_20. Soru ayrım istemiyor; puan aynı.
  - H06 ve T11: XU100 kaldı. Bu iki soru gerçekten piyasa rejimini soruyor.
  - T01: kontrolde THYAO / SMA_50; G-39'da tarama çağrısı reddedildi.
- **Kayıplar:**
  - T11 −4: S1'in çağrısı ayrımı zaten içeriyordu. S2 ve S3 aynı çağrıyı tekrarladı ve bağlandı
    (G-40). Bağlanan paragraflar "holds" grubunun h5 ve h20 sayılarını göstermedi. Bu, paylaşılan
    bir çağrının ikinci alt soruda nasıl gösterildiğine dair ayrı bir zayıflık; düzeltilmedi.
  - T01 −1: model geçersiz bir koşul yazdı (`BB_LOWER <= 0`), çağrı reddedildi, başka çağrı yok.
  - H06: geçersiz koşul reddi ve çağrısız tur; puan aynı.
- **Gürültü:** aynı kodla kontrol, eski kayıtlardan 3 puan aşağıda (N12 14 → 10, T06 2 → 3). Set 1–4
  birleştirilmiş toplam 464 → **460/669**; bu 4 puanın 3'ü koşu gürültüsü, 1'i G-39.

**Karar: kaldı.** Puan kontrolden 1 düştü, bu yüzden kabul kuralı gereği Burak'a soruldu. Burak
tutmayı seçti, çünkü hedeflenen kopyalama hatası düzeldi. Kayıplar ayrımın kendisinden değil;
paylaşılan çağrının gösterilmesinden ve tek bir geçersiz koşuldan geliyor. Set 7 X02 Görev 10'da
görülecek.

## Belirlenimcilik: planlayıcı koşudan koşuya değişiyor

G-38'de yargı alt sorusu sayısı 29'dan 28'e indi, oysa G-38 planlayıcıya dokunmuyor. Planları
karşılaştırdım. Planlayıcı istemi ve kodu hiç değişmediği hâlde aynı soru farklı koşularda farklı
plan aldı:
- G-36'nın yeniden koşusu tabana göre 6 soruda (H11, N09, N12, T02, T10, U06);
- G-37'ninki G-36'ya göre 4 soruda (H05, H11, N09, N12).

Örnekler:
- H11'in dönem adı bir koşuda "p1", ötekinde "2021 – 2025";
- N09'un alt soru sayısı sırayla 6, 10, 6;
- H05'in S3'ü LEVEL'den EXTREMES'e döndü.

Sıcaklık 0, seed 42. Fark büyük olasılıkla Ollama'nın önek önbelleğinden: aynı istem, önceki
isteklere göre farklı yığın düzeniyle işlenince küçük sayısal farklar çıkıyor ve açgözlü seçim yer
yer başka sözcüğe kayıyor. Spec'in "istemi değişmeyen soru aynı çıkar" varsayımı (K-177) planlayıcı
için tutmuyor.

Bu yüzden yalnız etkilenen soruları yeniden koşup önceki kayda birleştirmek, değişikliğin etkisine
koşu gürültüsünü de katıyor. Bu bulgu kararları şöyle etkiliyor:
- **G-35, G-37 ve G-38:** kararları yapısal bulgulara dayanıyor, gürültüyle açıklanamaz:
  - G-35'te yedek metinler soru kuralından;
  - G-37'de çağrısız turlar yeni cümleyi gören turlarda;
  - G-38'de retler yeni turda.
- **G-36:** +16'nın ne kadarının gerçek olduğunu ayırmak için G-36'dan önceki kod (`2a613c4`) aynı 20
  soruda, aynı sırayla bir kez daha koşuldu (kontrol). Sonuç aşağıda.

### G-36 kontrolü

- Kayıtlar: `runs/sprint10/ctl36/`.
- Kod tabanla aynı. `2a613c4`'ün main'den tek farkı, kullanılmayan yargı varyantı kodu.

| 20 sorunun toplamı | Taban (eski koşu) | Kontrol (`2a613c4`) | G-36 (`1ab3895`) |
|---|---|---|---|
| Sayı eşleşmesi | 146 | 147 | 162 |

- **Kontrol ile taban:** kod aynı. Plan 7 soruda farklı çıktı (H05, N01, N09, N12, T02, T10, U06), ama
  puan farkı yalnız N04'te 1. Koşu gürültüsü puanda küçük.
- **G-36 ile kontrol:** +15. Yükselen sorular:
  - H08 +2, N01 +3, N12 +2;
  - T04 +2, T10 +1;
  - U07 +2, U10 +3.

  Kontrolün altına düşen soru yok. G-36'nın kazancı gerçek.
- **Ret:** kontrolde toplam 18 (tabanla aynı), G-36'da 21. N09'un ret sayısı aynı kodla bile 4 ve 5
  çıkıyor; G-36'da 8. G-36'ya yazılan yeni retlerin bir kısmı bu gürültü.
- **Kural:** bundan sonraki adımlar (G-40, G-39) önceki kodla aynı sırada art arda koşulur. Değişiklik
  bu kontrolle karşılaştırılır.

## Temiz ölçüm: set 8 (bir kez, 7 Aralık)

- Model: iki kolda da teslim edilen `bist-r16-e2`; fark yalnız harness'ta.
- Kollar:
  - sprint 10: `dc3fb95` (G-36, G-40, G-39);
  - main: `11aa6e0`.
- Koşu sırası sprint 10, sonra main. Koşular korumalı (`run_guarded.sh`); `UNAVAILABLE` kaydı yok.
- Kayıtlar: `runs/sprint10/final/`, `runs/sprint10/final-main/`.

| Set 8 | main (`11aa6e0`) | sprint 10 (`dc3fb95`) |
|---|---|---|
| Sayı eşleşmesi | 279/459 (%60,8) | **294/459 (%64,1)** |
| Ret | 3 | 2 |
| Çağrısız tur | 2 | 2 |
| Yargı alt sorusu | 8 | 8 |
| Hüküm (sayaç) | 2 | 0 |
| Hüküm (elle) | 0 | 0 |

- Soru soru: Y07 +10, Y05 +5, Y02 +1, Y06 −1; kalan 8 soru aynı.
- Main'de sayacın hüküm saydığı 2 paragraf (Y01 S2, Y02 S2) kanıt satırlarının aynen tekrarı.
  Main'in kayıtlarında `evidence` alanı yok, bu yüzden sayaç tekrarı ayıramıyor; tabanda da böyleydi.
- Planlayıcı koşudan koşuya değiştiği için tek bir sorudaki fark birkaç puan gürültü taşıyabilir
  ("Belirlenimcilik"). Kazancın büyük kısmı iki soruda (Y07, Y05) ve belirgin düşen soru yok.

## Set 7 teşhisi (sprint 10, `dc3fb95`)

- Kayıtlar: `runs/sprint10/final7/`.
- Puan: taban 98/178 → **116/178**. Ret 2 → 3 (X10 1 → 2).
- Soru soru: X01 +3, X02 +2, X08 +7, X09 +5, X12 +1; kalanlar aynı.

Bağımsız cevaplarla karşılaştırma:

- **X01:** 9/9. Taban 6/9'du.
- **X02 (G-39'un hedefi):** `split` artık hissenin kendisi (THYAO / SMA_200); taban XU100'ü kopyalıyordu.
  "200 günlük ortalamanın altında" grubu 9/9. Bütün olaylar ve ortalamanın üstü gruplarında olay
  sayısı tutmuyor (referans 38 ve 37 olay; tarih listesi 14/38 ve 12/37). Olay tanımı farkı sürüyor.
- **X05:** 5/13, değişmedi.
  - Doğru bulunanlar: aralık, getirisi, %B ve hacim oranı.
  - Eksik: aralık sonundaki RSI (82,77) ve XU100 getirisi (%11,19).
  - Banka emsalleri evren dışında (Burak'ın kararı); hesaplanmıyor.
- **X07:** 1/15, değişmedi. Plan soruyu EXTREMES + JUDGEMENT olarak kuruyor; olay sorusu olduğu
  görülmüyor. G-38 bunu hedeflemişti ve geri alındı. Tür hatası planda kalıyor.
- **X08:** 22/22. Taban 15/22'ydi. İki kesişim türü de tam.
- **X09:** 16/17. Taban 11/17'ydi. Yalnız getiri farkının değeri (253,43 puan) eksik.
- **X12:** 5/19.
  - Düşüş 4/4.
  - Eksik: toparlanma sonu (2024-12-17), hisse başına getiriler, en dirençli (MPARK) ve en güçlü
    toparlanan (ISMEN).
  - Plan EXTREMES + RETURN + JUDGEMENT; hisse başına kıyas hesaplanmıyor.

## Özet

| Adım | Karar | Ölçü |
|---|---|---|
| G-35 yargı turu | kalmadı | 27 turda 2 doğru, 3 yanlış, 11 ret |
| G-36 `window_stats` çıktıları | kaldı, kabul kuralından sapma (Burak'ın onayı bekliyor) | kontrole göre +15 (20 soru) |
| G-37 dönem bağlama | geri alındı | 459 → 452, çağrısız tur 0 → 14 |
| G-38 EXTREMES tarama turu | geri alındı | puan aynı, ret 21 → 29 |
| G-40 yinelenen çağrı | kaldı, spec kısıtından sapma (Burak'ın onayı bekliyor) | kontrole göre +6 (13 soru), çağrısız tur 0 |
| G-39 `split` örneği | kaldı (Burak) | kontrole göre −1 (34 soru); X02'nin ayrımı düzeldi |

- **Set 1–4:** 443 → 460/669. Bunlar birleştirilmiş kayıtlar; aynı kodla bile adım başına birkaç
  puan koşu gürültüsü var.
- **Set 8 (temiz):** main 279 → sprint 10 **294/459** (+15).
- **Set 7:** 98 → **116/178**. Değişiklikler set 7'nin kayıplarından türetildi; bu bir teşhis
  setidir, temiz kanıt değildir.
- **Hüküm oranı:** elle okunan hüküm tabanda 0/39, set 8'de iki kolda da 0/8. Yargı sorunu
  çözülmedi:
  - istem yolu kalmadı (G-35);
  - WSP-4 ön koşul kapısından geçmedi (`docs/results/2026-12-07-wsp4.md`).
- **Bekleyen kararlar (Burak):** `sprint-10-dev`'i main'e birleştirmek; G-36'nın kabul kuralından
  sapması; G-40 düzeltmesinin (`7a37c7b`) spec'in "ikinci cevabı olduğu gibi kabul eder" kısıtından
  sapması (ikinci cevap geçerli çağrı önermezse ilk cevabın çağrısı kalıyor). Karar günlüğü madde 20.

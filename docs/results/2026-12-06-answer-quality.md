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

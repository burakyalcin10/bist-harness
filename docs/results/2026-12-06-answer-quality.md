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

# WSP experiment results (2026-11-27)

CSE-481 Engineering Economics, educational use only, not investment advice. Design and rules: `docs/wsp-preregistration.md`. Rates are `count / eligible (share)`; the sealed harness column counts records, defect target: 120 per arm (dev60, experiment D, 2 repeats); capability target: 60 per arm (dev60, experiment D, 1 repeat).

## Defect target: wrong_argument (the sector argument)

| Arm | Practice wrong_argument (sector tool turns, focus) | Sealed single-turn wrong_argument (sector tool turns, focus) | Sealed harness: records with a call rejected as INTENT_MISMATCH | Practice counter-evidence: unparsed; missing_call; turn score | Sealed counter-evidence: unparsed; missing_call; turn score | Sealed harness counter-evidence: records with other rejections, text replies, fallbacks | Outcome match | Explanation acceptance | Other scenarios: outcome match; acceptance | edit_stats | Tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B0 | 29 / 30 (96.7%); sector 29 / 30 (96.7%) | 23 / 24 (95.8%); sector 23 / 24 (95.8%) | 34 / 120 (28.3%) | unparsed 0 / 30; missing_call 0 / 30; score 0.00 | unparsed 0 / 24; missing_call 0 / 24; score 0.00 | MALFORMED_CALL 0; INVALID_CALL 34; TOOL_NOT_ALLOWED 0; text replies 14; fallback 32 | 98 / 120 (81.7%) | 6 / 82 (7.3%) | 82 / 104 (78.8%); 6 / 66 (9.1%) | — | — |
| L | 23 / 30 (76.7%); sector 23 / 30 (76.7%) | 16 / 24 (66.7%); sector 16 / 24 (66.7%) | 16 / 120 (13.3%) | unparsed 0 / 30; missing_call 0 / 30; score 0.23 | unparsed 0 / 24; missing_call 0 / 24; score 0.33 | MALFORMED_CALL 0; INVALID_CALL 6; TOOL_NOT_ALLOWED 0; text replies 0; fallback 2 | 118 / 120 (98.3%) | 80 / 94 (85.1%) | 102 / 104 (98.1%); 66 / 78 (84.6%) | — | — |
| W1 | 1 / 30 (3.3%); sector 1 / 30 (3.3%) | 11 / 24 (45.8%); sector 11 / 24 (45.8%) | 12 / 120 (10.0%) | unparsed 0 / 30; missing_call 0 / 30; score 0.97 | unparsed 0 / 24; missing_call 0 / 24; score 0.54 | MALFORMED_CALL 0; INVALID_CALL 6; TOOL_NOT_ALLOWED 0; text replies 0; fallback 2 | 118 / 120 (98.3%) | 80 / 94 (85.1%) | 102 / 104 (98.1%); 66 / 78 (84.6%) | 10 760 254 changed, 3 tensors, layers 20–22, norm 0.1246 | 157 913 tokens, 34 tool uses, 31 min |
| W2 | 2 / 30 (6.7%); sector 2 / 30 (6.7%) | 4 / 24 (16.7%); sector 4 / 24 (16.7%) | 6 / 120 (5.0%) | unparsed 0 / 30; missing_call 0 / 30; score 0.93 | unparsed 0 / 24; missing_call 0 / 24; score 0.83 | MALFORMED_CALL 0; INVALID_CALL 12; TOOL_NOT_ALLOWED 0; text replies 0; fallback 4 | 118 / 120 (98.3%) | 80 / 94 (85.1%) | 102 / 104 (98.1%); 66 / 78 (84.6%) | 3 627 039 changed, 1 tensors, layers 23–23, norm 0.2474 | 202 289 tokens, 70 tool uses, 49 min |
| W3 | 0 / 30 (0.0%); sector 0 / 30 (0.0%) | 4 / 24 (16.7%); sector 4 / 24 (16.7%) | 6 / 120 (5.0%) | unparsed 0 / 30; missing_call 0 / 30; score 1.00 | unparsed 0 / 24; missing_call 0 / 24; score 0.83 | MALFORMED_CALL 0; INVALID_CALL 8; TOOL_NOT_ALLOWED 0; text replies 0; fallback 0 | 114 / 120 (95.0%) | 76 / 90 (84.4%) | 98 / 104 (94.2%); 62 / 74 (83.8%) | 3 641 415 changed, 1 tensors, layers 23–23, norm 0.371 | 205 308 tokens, 70 tool uses, 50 min |
| R1 | 23 / 30 (76.7%); sector 23 / 30 (76.7%) | 16 / 24 (66.7%); sector 16 / 24 (66.7%) | 14 / 120 (11.7%) | unparsed 0 / 30; missing_call 0 / 30; score 0.23 | unparsed 0 / 24; missing_call 0 / 24; score 0.33 | MALFORMED_CALL 0; INVALID_CALL 6; TOOL_NOT_ALLOWED 0; text replies 0; fallback 2 | 118 / 120 (98.3%) | 80 / 94 (85.1%) | 102 / 104 (98.1%); 66 / 78 (84.6%) | 10 760 254 changed, 3 tensors, layers 20–22, norm 0.1247 | — |
| R2 | 24 / 30 (80.0%); sector 24 / 30 (80.0%) | 16 / 24 (66.7%); sector 16 / 24 (66.7%) | 16 / 120 (13.3%) | unparsed 0 / 30; missing_call 0 / 30; score 0.20 | unparsed 0 / 24; missing_call 0 / 24; score 0.33 | MALFORMED_CALL 0; INVALID_CALL 4; TOOL_NOT_ALLOWED 0; text replies 0; fallback 2 | 118 / 120 (98.3%) | 80 / 94 (85.1%) | 102 / 104 (98.1%); 66 / 78 (84.6%) | 3 627 039 changed, 1 tensors, layers 23–23, norm 0.2474 | — |
| R3 | 24 / 30 (80.0%); sector 24 / 30 (80.0%) | 16 / 24 (66.7%); sector 16 / 24 (66.7%) | 18 / 120 (15.0%) | unparsed 0 / 30; missing_call 0 / 30; score 0.20 | unparsed 0 / 24; missing_call 0 / 24; score 0.33 | MALFORMED_CALL 0; INVALID_CALL 4; TOOL_NOT_ALLOWED 0; text replies 0; fallback 4 | 116 / 120 (96.7%) | 78 / 92 (84.8%) | 102 / 104 (98.1%); 66 / 78 (84.6%) | 3 641 415 changed, 1 tensors, layers 23–23, norm 0.371 | — |
| P1 | 15 / 30 (50.0%); sector 15 / 30 (50.0%) | 14 / 24 (58.3%); sector 14 / 24 (58.3%) | 18 / 120 (15.0%) | unparsed 0 / 30; missing_call 0 / 30; score 0.50 | unparsed 0 / 24; missing_call 0 / 24; score 0.42 | MALFORMED_CALL 0; INVALID_CALL 4; TOOL_NOT_ALLOWED 0; text replies 0; fallback 4 | 118 / 120 (98.3%) | 80 / 94 (85.1%) | 102 / 104 (98.1%); 66 / 78 (84.6%) | — | 147 928 tokens, 43 tool uses, 18 min |
| N1 (session only, not evaluated: taken as L) | — | — | — | — | — | — | — | — | — | — | 180 712 tokens, 31 tool uses, 24 min |

Trials without an edit (no-edit): 0 of 3 W trials.

### 9B transfer rule (pre-registered)

Both conditions together, on the sealed harness set (120 per arm (dev60, experiment D, 2 repeats)): the mean defect records of the three W trials is at least 4 below L's and below the mean of R's; the mean outcome-match records of W is not more than 2 below L's.

- mean W 8.00, L 16, mean R 16.00
- W better than L by 8.00 records, than R by 8.00 (needs 4 each)
- outcome match of W below L by 1.33 records (allowed 2)

Transfer: yes.

Reading note: the rule above counts only INTENT_MISMATCH records. A W win that comes with more malformed calls, text replies or fallbacks (the counter-evidence columns), or with a higher unparsed rate or a lower turn score in the single-turn columns, is not a fix: the edit broke the calls instead of repairing the sector argument.

## Capability target: ticker from a company name

| Arm | Practice ticker accuracy (company-name intent turns, focus) | Sealed single-turn ticker accuracy (company-name intent turns, focus) | Sealed harness: ticker accuracy raw | Outcome match | Explanation acceptance | Other scenarios: outcome match; acceptance | edit_stats | Tokens |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B0 | 0 / 27 (0.0%); names 0 / 27 (0.0%) | 0 / 40 (0.0%); names 0 / 40 (0.0%) | 0.535 | 49 / 60 (81.7%) | 3 / 41 (7.3%) | — | — | — |
| L | 24 / 27 (88.9%); names 24 / 27 (88.9%) | 33 / 40 (82.5%); names 33 / 40 (82.5%) | 0.930 | 59 / 60 (98.3%) | 40 / 47 (85.1%) | — | — | — |
| W1 | 27 / 27 (100.0%); names 27 / 27 (100.0%) | 37 / 40 (92.5%); names 37 / 40 (92.5%) | 0.953 | 59 / 60 (98.3%) | 40 / 47 (85.1%) | — | 3 601 918 changed, 1 tensors, layers 23–23, norm 0.1799 | 185 652 tokens, 64 tool uses, 46 min |
| W2 | 27 / 27 (100.0%); names 27 / 27 (100.0%) | 38 / 40 (95.0%); names 38 / 40 (95.0%) | 0.977 | 59 / 60 (98.3%) | 40 / 47 (85.1%) | — | 3 558 204 changed, 1 tensors, layers 23–23, norm 0.1165 | 156 110 tokens, 48 tool uses, 29 min |
| W3 | 27 / 27 (100.0%); names 27 / 27 (100.0%) | 38 / 40 (95.0%); names 38 / 40 (95.0%) | 0.977 | 58 / 60 (96.7%) | 39 / 46 (84.8%) | — | 3 602 793 changed, 1 tensors, layers 23–23, norm 0.1273 | 180 589 tokens, 44 tool uses, 24 min |
| R1 | 24 / 27 (88.9%); names 24 / 27 (88.9%) | 33 / 40 (82.5%); names 33 / 40 (82.5%) | 0.930 | 57 / 60 (95.0%) | 38 / 45 (84.4%) | — | 3 601 918 changed, 1 tensors, layers 23–23, norm 0.1799 | — |
| R2 | 24 / 27 (88.9%); names 24 / 27 (88.9%) | 33 / 40 (82.5%); names 33 / 40 (82.5%) | 0.930 | 59 / 60 (98.3%) | 40 / 47 (85.1%) | — | 3 558 204 changed, 1 tensors, layers 23–23, norm 0.1165 | — |
| R3 | 24 / 27 (88.9%); names 24 / 27 (88.9%) | 33 / 40 (82.5%); names 33 / 40 (82.5%) | 0.930 | 59 / 60 (98.3%) | 40 / 47 (85.1%) | — | 3 602 793 changed, 1 tensors, layers 23–23, norm 0.1273 | — |

Trials without an edit (no-edit): 0 of 3 W trials.

No 9B transfer is made for the capability target (pre-registration).

## Okuma (27 Kasım)

Yukarıdaki tablolar `uv run python scripts/wsp_evaluate.py table --work runs/wsp --tokens docs/results/wsp-sessions/tokens.json --out docs/results/2026-11-27-wsp-experiment.md` ile kayıtlardan üretildi. Bu bölüm elle yazıldı.

**9B kuralı sağlandı, aktarım yapılmadı (K-123).** Tablodaki "Transfer: yes" satırı yalnız kuralın sonucudur. Kural sağlandı:

- W ortalaması 8, L 16, R ortalaması 16 kusurlu kayıt (en az 4 kayıt fark isteniyordu).
- Sonuç eşleşmesinde W ortalaması L'nin 1,33 kayıt altında (izin 2).

İsteğe bağlı 9B aktarımı yapılmadı:

- W2–W3, 0.8B'nin kendi aktivasyonlarından hesaplanmış son katman (`layers.23.mlp.down_proj`) düzenlemeleri. 9B'de aynı yapı, 9B üzerinde yeni bir hesap demek.
- Teslim edilen 9B'de hedef kusur neredeyse yok. dev60'ta 22 model sektör çağrısının 6'sı reddedildi (Energy, Food & Beverage, Chemicals); "Steel"e çökme yok.
- Burak'ın kararı (27 Kasım): "çok da gerek yok gibi, vakit kaybetmek yerine ince düzenlemeler yaparız".

### Kusur hedefi (sektör argümanı)

- **W, pratikte neredeyse tam, mühürlü sette kısmen düzeltiyor.**

  | Kol | Pratik | Mühürlü tek tur |
  | --- | --- | --- |
  | L | 23/30 | 16/24 |
  | W1 | 1/30 | 11/24 |
  | W2 | 2/30 | 4/24 |
  | W3 | 0/30 | 4/24 |

  W1 pratiğe aşırı uyuyor. W2–W3'ün istemi, W1 görüldükten sonra genelleme cümlesiyle değişti (K-112). W2–W3'ün düzenleyicileri val'de olmayan hisselerin sektörünü kendi bilgilerinden ekledi. Bu yüzden W kolu kısmen "dışarıdan olgu ekleme"yi ölçüyor.
- **Rastgele kontrol hiçbir şeyi değiştirmiyor.** Aynı normda ve aynı tensörlerdeki R1–R3:
  - pratikte 23–24/30;
  - mühürlü tek turda 16/24;
  - harness'te 14, 16 ve 18 kayıt.

  Kazanç düzenlemenin yönünden geliyor; büyüklüğünden değil.
- **Yalnız istem eki (P1) arada kalıyor:**
  - pratikte 15/30;
  - mühürlü tek turda 14/24;
  - harness'te 18 kayıt; bu L'den bile kötü.
- **Temel model (B0) hedef davranışı hiç bilmiyor:**
  - pratikte 29/30;
  - harness'te 34 kayıt, 34 geçersiz çağrı ve 32 yedek çağrı;
  - sonuç eşleşmesi 98/120.

  LoRA'nın bu davranışın asıl kaynağı olduğunu gösteriyor.
- **Yan etki: hedef dışı bir argüman bozuluyor.** W2'de 12 kayıtta geçersiz çağrı reddi var (L'de 6), W3'te 8.
  - L'deki 6 kayıt, eskiden de var olan geçersiz olay türlerinden (`detect_reversal_events`, "DIPTE" gibi). Bu retler W kollarında da duruyor.
  - Fazlası yeni: W2'de üç, W3'te bir bilanço tepkisi sorusunda model `calculate_indicators`'a gösterge olarak "EPS" yazıyor. W2'de bu 6 kayıt, W3'te 2 kayıt.
  - Son katman düzenlemesi sektör değeri dışındaki bir argümanı da kaydırıyor.
  - W2'nin sonuç eşleşmesi değişmiyor (118/120), çünkü harness bu çağrıları reddedip kendi çağrısına dönüyor. W3'ün sonuç eşleşmesi 114/120'ye iniyor.
  - Ön kayıtlı kural yalnız `INTENT_MISMATCH`'i saydığı için bu yan etki kuralın dışında kalıyor. Okuma notunun uyardığı durum bu.

### Yetenek hedefi (şirket adından hisse kodu)

- **W, hisse kodu doğruluğunu artırıyor:**

  | Kol | Pratik | Mühürlü tek tur | Harness'te ham hisse doğruluğu |
  | --- | --- | --- | --- |
  | L | 24/27 | 33/40 | 0,930 |
  | W1 | 27/27 | 37/40 | 0,953 |
  | W2 | 27/27 | 38/40 | 0,977 |
  | W3 | 27/27 | 38/40 | 0,977 |

- **R1–R3, L ile aynı:** 24/27, 33/40, 0,930.
- **Sonuç eşleşmesi ve açıklama kabulü değişmiyor:** W1–W2 59/60, W3 58/60.
- **Burada da W düzenleyicileri dış bilgi ekledi.** W'ler val'de olmayan şirket adı→kod eşlemelerini ekledi (K-112). Kazancın bir kısmı modelin "öğrendiği" değil, ağırlığa yazılan bir tablo.
- Ön kayda göre yetenek hedefi için 9B aktarımı yok.

### Kayıt olayı (27 Kasım)

- M6 şablon denetimi için defect W2 aynı girdilerle yeniden üretildi.
- `materialise`, modeli Ollama'da bulamadığı için kolun kayıtlarını sildi. Zincir `--rm-model` ile koşuyordu.
- Hata önce testle düzeltildi (`32fb625`). W2 aynı girdilerle yeniden koşuldu.
- Silmeden önce üretilen tabloyla bütün sayılar aynı çıktı. Tek fark karşı kanıt sütunu: eski kayıt bu sütundan önceki kodla yazılmıştı.
- L, W1, R1 ve R2'nin karşı kanıt sütunu da model çağrısı olmadan, kayıtlardan yeniden hesaplandı. Kusur sayıları değişmedi.
- Şablon denetimi: yeniden üretilen W2 modelinde 40/40 bayt bayt aynı (`runs/wsp/template-check-defect-w2.json`).

### Sınırlamalar

1. **dev60 küçük.** Kusur hedefinde 120 kayıt, yetenek hedefinde 60. Mühürlü tek tur setleri 24 ve 40 istem.
2. **Her W bir deneme.** Ortalama üç denemeden; denemeler arası fark (W1 12, W2–W3 6 kayıt) istem değişikliğine de bağlı (K-112).
3. **Dış bilgi.** W kolu kısmen düzenleyicinin dışarıdan eklediği sektör ve hisse kodu bilgisini ölçer (K-112). Bu, LoRA'nın veriden öğrendiğiyle aynı tür bir kazanç değildir.
4. **Ölçüm kapsamı dar (K-111).** Tek tur katmanları yalnız hedefe uygun istemlerde. Yan etkiler yalnız harness'in diğer senaryo metrikleriyle ve karşı kanıt sütunlarıyla görülüyor. "EPS" yan etkisi bunlardan biri.
5. **Teslim edilen modeli değiştirmez.** Deney 0.8B'de. Canlı testte kullanılan `bist-r16-e2` bu deneyden etkilenmez.

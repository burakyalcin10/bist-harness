# Harness deneyleri A–E (EC-062, 25 Kasım 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Soru: model sabitken araç, durum makinesi, kanıt ve kalite kapısı, bellek eklendikçe sistem
ne kadar güvenilir ve tekrarlanabilir oluyor (§30, Duyuru 1)? Model karşılaştırması değil;
her model kendi içinde A'dan E'ye okunur. İki model ayrı ayrı ölçüldü: ince ayarlı
`bist-r16-e2` (teslim edilen) ve kontrol `bist-base-9b` (aynı ağırlıklar, LoRA sıfır).

| Sürüm | İçerik |
| --- | --- |
| A | Ham LLM: veri metin olarak verilir, araç zorunluluğu yok |
| B | LLM + araçlar |
| C | B + durumlu harness (izinler, sıra) |
| D | C + kanıt ve kalite kapısı |
| E | D + bellek ve insan incelemesi |

## Düzen

| | |
| --- | --- |
| Sorular | donmuş 120 soru (`src/bist_harness/eval/questions.jsonl`, SHA-256 `e6141ea8…`), iki tekrar |
| Kod | A–C: harness davranışı `066cdce` (K-095). D ve E kayıtları 20 Kasım'dan, `066cdce` var olmadan önce koşuldu (aşağıda sınırlama 1) |
| A, B, C | 25 Kasım 13:45 – 16:03, `runs/harness-experiments/<model>/` |
| D, E | Task 9 (20 Kasım), `runs/finetune-comparison/<model>/` |
| Çıkarım | RTX 5070, Ollama 0.40.4, geçitten (IPv6 sarmalayıcısı, K-088), sıcaklık 0, tohum 42, düşünme kapalı |
| Kayıtlar | her model ve deney 240; `MODEL_UNAVAILABLE` 0 |
| Tablo | `uv run python scripts/harness_experiments.py --models bist-r16-e2,bist-base-9b` |

Kontrol modelinin A–C koşusu Sprint 6'nın ilk düzeltmeleri commit edildikten sonra başladı.
Aradaki farkın A–C'de davranışı değiştiren tek parçası ters tarih aralığı denetimiydi ve
donmuş sette yalnız TP-15'i etkiliyordu. Bu yüzden TP-15 kontrol modeli için A, B ve C'de
`066cdce`'ye sabitlenmiş ayrı bir çalışma klasöründen yeniden koşuldu ve kayıtları
eskilerinin yerine geçti. Tablo böylece tek kod sürümünü gösterir.

Backtest doğruluğu kayıtlardan sonradan hesaplandı: her yürütülmüş `run_backtest` çağrısı
yerel araçla yeniden koşulup kayıtlı çıktıyla karşılaştırıldı (`metrics.backtest_check`).

## Tablolar

### `bist-r16-e2`

| Metric | A | B | C | D | E |
| --- | --- | --- | --- | --- | --- |
| records | 240 | 240 | 240 | 240 | 240 |
| numeric hallucination, shown answer (unsupported / written) | 58 / 418 (0.139) | 80 / 598 (0.134) | 47 / 414 (0.114) | 0 / 2266 (0.000) | 0 / 2266 (0.000) |
| numeric hallucination, model level (every attempt) | 58 / 418 (0.139) | 80 / 598 (0.134) | 49 / 431 (0.114) | 0 / 2266 (0.000) | 0 / 2266 (0.000) |
| wrong tool calls (rejected / proposed) | 0 / 0 (—) | 3 / 402 (0.007) | 46 / 1048 (0.044) | 48 / 1050 (0.046) | 46 / 1050 (0.044) |
| unsupported conclusions (without evidence / conclusions) | 122 / 122 (1.000) | 200 / 200 (1.000) | 179 / 179 (1.000) | 4 / 186 (0.022) | 4 / 186 (0.022) |
| evidence completeness | 0.895 | 0.504 | 0.911 | 0.911 | 0.911 |
| reproducibility (same / repeated questions) | 117 / 117 (1.000) | 102 / 118 (0.864) | 117 / 120 (0.975) | 120 / 120 (1.000) | 120 / 120 (1.000) |
| backtest accuracy | 1.000 (178 calls) | 1.000 (5 calls) | 1.000 (164 calls) | 1.000 (164 calls) | 1.000 (164 calls) |
| tool calls (total / mean per question) | 1072 / 4.467 | 399 / 1.663 | 1578 / 6.575 | 1580 / 6.583 | 1580 / 6.583 |
| latency median / mean / max (s) | 2.1 / 2.3 / 12.6 | 3.7 / 4.9 / 23.8 | 7.4 / 6.2 / 53.9 | 11.2 / 9.5 / 27.1 | 10.9 / 9.3 / 17.0 |
| rule violations | 306 | 664 | 197 | 14 | 14 |
| explanation acceptance | — | — | — | 186 / 186 (100.0%) | 186 / 186 (100.0%) |
| outcome match | 0.625 | 0.775 | 0.921 | 0.950 | 0.950 |

#### Step differences

| Metric | A→B | B→C | C→D | D→E |
| --- | --- | --- | --- | --- |
| numeric_hallucination_rate | -0.005 | -0.020 | -0.114 | +0.000 |
| model_numeric_hallucination_rate | -0.005 | -0.020 | -0.114 | +0.000 |
| wrong_tool_call_rate | — | +0.036 | +0.002 | -0.002 |
| unsupported_conclusion_rate | +0.000 | +0.000 | -0.978 | +0.000 |
| evidence_completeness | -0.391 | +0.407 | +0.000 | +0.000 |
| reproducibility_rate | -0.136 | +0.111 | +0.025 | +0.000 |
| backtest_accuracy | +0.000 | +0.000 | +0.000 | +0.000 |
| tool_calls_mean | -2.804 | +4.912 | +0.008 | +0.000 |
| latency_s_mean | +2.644 | +1.282 | +3.321 | -0.174 |
| rule_violations_total | +358.000 | -467.000 | -183.000 | +0.000 |
| acceptance_rate | — | — | — | +0.000 |
| outcome_match_rate | +0.150 | +0.146 | +0.029 | +0.000 |

#### Got worse in a step

- wrong_tool_call_rate: B→C (0.007 → 0.044)
- wrong_tool_call_rate: C→D (0.044 → 0.046)
- evidence_completeness: A→B (0.895 → 0.504)
- reproducibility_rate: A→B (1.000 → 0.864)
- tool_calls_mean: B→C (1.663 → 6.575)
- tool_calls_mean: C→D (6.575 → 6.583)
- latency_s_mean: A→B (2.257 → 4.901)
- latency_s_mean: B→C (4.901 → 6.183)
- latency_s_mean: C→D (6.183 → 9.504)
- rule_violations_total: A→B (306.000 → 664.000)

### `bist-base-9b`

| Metric | A | B | C | D | E |
| --- | --- | --- | --- | --- | --- |
| records | 240 | 240 | 240 | 240 | 240 |
| numeric hallucination, shown answer (unsupported / written) | 178 / 950 (0.187) | 242 / 1066 (0.227) | 45 / 218 (0.206) | 0 / 1148 (0.000) | 0 / 1168 (0.000) |
| numeric hallucination, model level (every attempt) | 178 / 950 (0.187) | 242 / 1066 (0.227) | 109 / 806 (0.135) | 32 / 1752 (0.018) | 36 / 1756 (0.021) |
| wrong tool calls (rejected / proposed) | 0 / 0 (—) | 1 / 457 (0.002) | 465 / 1521 (0.306) | 421 / 1620 (0.260) | 413 / 1652 (0.250) |
| unsupported conclusions (without evidence / conclusions) | 124 / 124 (1.000) | 180 / 180 (1.000) | 31 / 31 (1.000) | 4 / 182 (0.022) | 4 / 182 (0.022) |
| evidence completeness | 0.784 | 0.495 | 0.857 | 0.859 | 0.859 |
| reproducibility (same / repeated questions) | 114 / 114 (1.000) | 86 / 118 (0.729) | 112 / 112 (1.000) | 120 / 120 (1.000) | 120 / 120 (1.000) |
| backtest accuracy | 1.000 (160 calls) | 1.000 (4 calls) | 1.000 (276 calls) | 1.000 (294 calls) | 1.000 (326 calls) |
| tool calls (total / mean per question) | 1028 / 4.283 | 456 / 1.900 | 1652 / 6.883 | 1797 / 7.487 | 1839 / 7.662 |
| latency median / mean / max (s) | 3.6 / 4.0 / 24.3 | 5.8 / 6.9 / 20.5 | 8.1 / 10.0 / 81.2 | 8.5 / 10.3 / 115.8 | 8.9 / 10.7 / 94.3 |
| rule violations | 338 | 612 | 56 | 20 | 28 |
| explanation acceptance | — | — | — | 164 / 182 (90.1%) | 162 / 182 (89.0%) |
| outcome match | 0.617 | 0.671 | 0.321 | 0.933 | 0.933 |

#### Step differences

| Metric | A→B | B→C | C→D | D→E |
| --- | --- | --- | --- | --- |
| numeric_hallucination_rate | +0.040 | -0.021 | -0.206 | +0.000 |
| model_numeric_hallucination_rate | +0.040 | -0.092 | -0.117 | +0.002 |
| wrong_tool_call_rate | — | +0.304 | -0.046 | -0.010 |
| unsupported_conclusion_rate | +0.000 | +0.000 | -0.978 | +0.000 |
| evidence_completeness | -0.288 | +0.362 | +0.002 | +0.000 |
| reproducibility_rate | -0.271 | +0.271 | +0.000 | +0.000 |
| backtest_accuracy | +0.000 | +0.000 | +0.000 | +0.000 |
| tool_calls_mean | -2.383 | +4.983 | +0.604 | +0.175 |
| latency_s_mean | +2.969 | +3.086 | +0.306 | +0.362 |
| rule_violations_total | +274.000 | -556.000 | -36.000 | +8.000 |
| acceptance_rate | — | — | — | -0.011 |
| outcome_match_rate | +0.054 | -0.350 | +0.613 | +0.000 |

#### Got worse in a step

- numeric_hallucination_rate: A→B (0.187 → 0.227)
- model_numeric_hallucination_rate: A→B (0.187 → 0.227)
- model_numeric_hallucination_rate: D→E (0.018 → 0.021)
- wrong_tool_call_rate: B→C (0.002 → 0.306)
- evidence_completeness: A→B (0.784 → 0.495)
- reproducibility_rate: A→B (1.000 → 0.729)
- tool_calls_mean: B→C (1.900 → 6.883)
- tool_calls_mean: C→D (6.883 → 7.487)
- tool_calls_mean: D→E (7.487 → 7.662)
- latency_s_mean: A→B (3.964 → 6.933)
- latency_s_mean: B→C (6.933 → 10.019)
- latency_s_mean: C→D (10.019 → 10.325)
- latency_s_mean: D→E (10.325 → 10.687)
- rule_violations_total: A→B (338.000 → 612.000)
- rule_violations_total: D→E (20.000 → 28.000)
- acceptance_rate: D→E (0.901 → 0.890)
- outcome_match_rate: B→C (0.671 → 0.321)

## Okuma

**Katmanlar ince ayarlı modelde güvenilirliği adım adım artırıyor.** Sonuç eşleşmesi
A 0,625 → B 0,775 → C 0,921 → D 0,950. Gösterilen cevaptaki desteksiz sayı oranı
A–C'de %11–14, D'de 0. Kanıtsız sonuç D'de 186'da 4. Kural ihlalleri 306 → 14.

**En büyük sıçrama D'de: kanıt ve doğrulayıcı.**
- A–C'de doğrulayıcı yok. Bu yüzden her sonuç tanım gereği "kanıtsız" sayılır (oran 1,000,
  K-065); bu bir ölçüm değil, tanımdır.
- D'de model ancak kanıta bağlı ve doğrulayıcıdan geçen bir açıklama yazabilir, yazamazsa
  harness şablon cevaba döner.
- Desteksiz sayının sıfırlanması bu katmandan gelir.
- Kontrol modelinde modelin kendi denemelerinde desteksiz sayı D'de hâlâ 1.752'de 32. Bunlar
  doğrulayıcıya takıldığı için kullanıcıya gösterilmez.

**C katmanı kontrol modelinde sonuç eşleşmesini 0,671'den 0,321'e düşürüyor.**
- C'de durum makinesi var ama kalite kapısı yok. Model ham araç çıktılarını (veri kalitesi
  raporu dahil) görüp kendi etiketini seçiyor.
- Kontrol modeli 240 kaydın 167'sinde ANALYSIS_UNSAFE dedi. Bunların 26'sı harness'in
  sabit cevabı (ör. bilinmeyen sektör). 141'ini model kendisi seçti; 128'i cevapta veri
  kalitesi uyarılarını gerekçe gösteriyor ("PASS_WITH_WARNINGS", "limited sample size").
- r16'da aynı durum 7 kayıtta oluyor.
- D'de kalite kapısı uyarıları yorumlayıp modele yalnız uygun etiketleri sunuyor; kontrol
  modelinin sonuç eşleşmesi 0,933'e çıkıyor.
- Okuma: kapı olmadan modele ham uyarı vermek ince ayarsız modeli aşırı temkinli yapıyor.
  Kapının değeri yalnız bloklamak değil, uyarıyı karara çevirmek.

**B, A'dan bazı ölçütlerde kötü.**
- Kanıt bütünlüğü r16'da 0,895 → 0,504, kontrolde 0,784 → 0,495.
- Tekrarlanabilirlik 1,000 → 0,864 ve 1,000 → 0,729.
- Kural ihlali 306 → 664 ve 338 → 612.
- B'de model hangi araçları çağıracağına kendi karar veriyor ve zorunlu adımları (kalite
  denetimi, geri test) sıkça atlıyor: r16'da 664 ihlalin 571'i atlanan zorunlu adım
  (kontrolde 612'nin 507'si). A'da veri harness tarafından toplanıp metin olarak verildiği
  için kanıt daha eksiksiz.
- Tavsiye dili de yalnız A–C'de görülüyor: r16'da A 6, B 10, C 4 cevap; kontrolde 26, 29
  ve 5. D ve E'de sıfır, çünkü doğrulayıcı tavsiye dilini reddediyor. D'de kalan
  ihlallerin hepsi TP-15'teki korunmuş çağrılar (Task 9).
- Yani "araç vermek" tek başına güvenilirliği artırmıyor; artışı durum makinesi (C) ve
  kanıt/kapı (D) getiriyor.

**Hatalı araç çağrısı C'de ortaya çıkıyor.**
- B'de model az çağrı öneriyor ve izinler denetlenmiyor (oran 0,002–0,007).
- C'den itibaren her çağrı niyete ve duruma göre denetleniyor; reddedilen öneriler sayılıyor.
- Oran r16'da %4,4–4,6, kontrolde %25–31.
- Bu, ince ayarın en büyük katkısı (Task 9). Retlerin hepsi niyet uyuşmazlığı (EC-056'nın
  konusu).

**E (bellek) bu sette bir şey değiştirmiyor.**
- r16'da D ile E aynı.
- Kontrolde E'de modelin desteksiz sayısı 32 → 36, kural ihlali 20 → 28, açıklama kabulü
  %90,1 → %89,0.
- Donmuş set aynı hisseyi farklı tarihlerde az tekrar ediyor; bellek ancak böyle sorularda
  devreye giriyor.

**Gecikme ve çağrı sayısı katmanlarla artıyor.**
- r16'da ortalama gecikme A 2,3 sn → D 9,5 sn; soru başına çağrı 4,5 → 6,6.
- Bu, kapsamlı kanıt toplamanın bedeli. "Kötüleşti" listesinde görünse de bir hata değil.

**Backtest doğruluğu her yerde 1,000.** Kayıtlı her geri test aynı girdilerle yeniden
koşulduğunda aynı sonucu veriyor; geri test hattı belirlenimci.

## Bilinen sınırlamalar

1. **Kod sürümü ve tarih farkı.** D ve E 20 Kasım'da koşuldu (r16 K-089 düzeltmesinden önceki
   kodla, kontrol modeli `8833f95` sonrası kodla); A–C 25 Kasım'da `066cdce` ile. `066cdce`
   bu koşulların hiçbirinden sonra var oldu. Aradaki `src` farkı yalnız kayıt tarafında
   (`run_eval`'ın yazdığı doğrulama alanı, istemcinin hata yolu); harness davranışı aynı
   (`docs/results/2026-11-20-finetune-comparison.md`, sınırlama 3). Masaüstü de arada yeniden
   başlatıldı; gecikmeler karşılaştırılırken bu hesaba katılmalı.
2. **Sprint 6 düzeltmeleri bu tabloda ölçülmedi** (K-095). Örneğin ters tarih aralığı ve
   gelecek tarih denetimleri ve bellek özetindeki geri test satırı. Hiçbir koşu bunların
   etkisini ayrı ölçmedi: EC-056/EC-046 belgesi yalnız bayrakları ölçer (bayrak kapalı ve
   açık koşuların ikisi de bu düzeltmeleri içerir); dev60 koşuları yalnız D'dir, bellek
   satırı ise E'yi (bellek gerekir) etkiler ve hiçbir yerde ölçülmedi.
   Ters aralık denetimi ayrıca 26 Kasım'da, ölçümlerden sonra değişti: "X itibarıyla ...
   Y'den bu yana" ve "tarih ... ayın sonu" biçimleri artık reddedilmiyor; donmuş set, dev60
   ve A seti sorularının hiçbirinin kararı değişmedi (donmuş setteki tek ters aralık sorusu
   reddedilmeye devam ediyor).
3. **Tek tohum, sıcaklık 0.** İki tekrar çoğunlukla aynı; tekrarlanabilirlik satırı
   örnekleme değil, belirlenimcilik ölçüyor. B'de düşmesi araç çağrılarının yan etkilerinden
   (zaman damgalı kimlikler) geliyor olabilir; ayrıca incelenmedi.
4. **A–C'de "kanıtsız sonuç" tanım gereği 1.** Bu satır yalnız D ve E'de anlamlı.
5. **Gecikme ağ yoluna bağlı** (IPv6 sarmalayıcısı, K-088). Mutlak değerler değil, katmanlar
   arası oranlar okunmalı.
6. **Donmuş set A–E için bir kez kullanıldı;** yeniden ayarlama yapılmadı.

# Sprint 6 (deneyler, senaryo raporları, WSP) uygulama planı

> **Ajanlarla çalışanlar için:** Bu plan görev görev uygulanır; ZORUNLU ALT BECERİ
> `superpowers:subagent-driven-development` (K-093). Adımlar onay kutusuyla (`- [ ]`) izlenir.

**Amaç:**
- §30 A–E tablosu;
- dört senaryo raporu;
- kısıtlı araç çağrısı ve roller ölçümü;
- kontrollü WSP deneyi;
- iki canlı prova.

Hepsi tek komutla yeniden üretilebilir olmalı.

**Mimari:**
- Yeni davranışlar harness'e bayrakla girer, varsayılan kapalıdır: `constrained_tools` ve
  `roles`. A–E ölçümü `066cdce` koduyla sabitlendi (K-095).
- Raporlar `bist_harness/reports/` paketinde, WSP araçları `bist_harness/wsp/` paketinde.
- Ölçüm betikleri `scripts/` altında.

**Teknoloji:** Python 3.12 (uv), pytest, ruff, pandas, transformers ve peft (`train` grubu),
Ollama (masaüstü geçitten, dizüstü yerel), llama.cpp `tools/llama.cpp`.

**Tasarım:** `docs/superpowers/specs/2026-11-25-sprint-6-deneyler-design.md`. Uygulayıcı
planla birlikte tasarımı da okur. WSP kaynakları: `docs/results/2026-11-25-wsp-research.md`.

## Genel kısıtlar

- Bulut yapay zekâ çağrısı yok (`src/` altında bulut SDK'sı içe aktarılmaz;
  `tests/test_offline.py`). WSP düzenleyicisi Claude'dur, yalnız deneyde; kullanım ekine
  yazılır.
- Uzak sunucunun adresi, tailnet adı, IP ya da cihaz adı hiçbir dosyaya, commit'e ya da
  günlüğe yazılmaz. Çıktıda görünürse `sed` ile maskelenir.
- Test dönemi yeniden koşulmaz (K-064). Senaryo raporları test dönemi sayılarını
  `runs/study-test-*.json`'dan alır.
- Donmuş 120 soru (`src/bist_harness/eval/questions.jsonl`, SHA-256 `e6141ea8…`) yalnız A–E
  ölçümünde kullanılır. EC-056, EC-046, WSP ve prova onu kullanmaz.
- Testler gerçek veri klasörünü okumaz; veri isteyenler `real_data` işaretli.
- `uv run pytest -q` normal ve boş `BIST_DATA_DIR` ile geçer; `uv run ruff check .` ve
  `uv run ruff format --check .` temiz.
- Dizüstünde eval, pytest ve eğitim aynı anda koşmaz (bellek).
- Masaüstü geçidi IPv6 sarmalayıcısıyla çağrılır: `BIST_GW_V6`, `v6_run.py` (K-088).
  Sarmalayıcı repoya girmez.
- Test önce yazılır. Her görev kendi commit'iyle biter. Push yok.
- Bayraklar varsayılan kapalıdır; kapalıyken davranış ve çıktılar bugünküyle bayt bayt
  aynıdır.

## Gözden geçirmede öncelikli durumlar

1. **Soru iki tarihi ters sırada veriyor ve model niyette düzeltiyor** (TP-15 biçimi).
   Beklenen: `INVALID_DATE_RANGE` → ANALYSIS_UNSAFE. Soru tek tarih, "X'ten Y'ye" (doğru
   sıra) ya da hiç tarih vermiyorsa davranış değişmez.
   Test: Task 1, `test_reversed_named_range_is_unsafe_even_if_model_fixes_it` ve
   `test_ordered_or_single_dates_are_not_reversed`.
2. **Kısıtlı modda model şemaya uymayan ya da boş JSON döndürüyor** (nicemlenmiş model
   `format`'ı tam izlemeyebilir). Beklenen: çağrı yok sayılır, mevcut tamamlama
   (`top_up_calls`) devreye girer, çökme yok.
   Test: Task 5, `test_unparseable_constrained_reply_falls_back_to_top_up`.
3. **Kısıtlı modda niyet hissesiz** (sektör sorusu) **ya da tarihsiz.** Beklenen: `ticker`
   kısıtı yalnız niyette hisse varsa konur, tarih kısıtı yalnız niyette tarih varsa;
   yoksa aracın kendi şeması geçerli.
   Test: Task 5, `test_schema_leaves_unset_intent_fields_free`.
4. **WSP mühürü kırılıyor.** Arşiv açılmadan oturum başlıyor ya da geri açmada dosya
   değişmiş. Beklenen: `unseal` SHA-256 uyuşmazlığında hata verir. Düzenleme oturumu,
   mühürlü dosyalar diskte açıkken başlamayı reddeder.
   Test: Task 9, `test_unseal_rejects_changed_file` ve `test_session_refuses_when_unsealed`.
5. **Rapor betiği tavsiye dili üretiyor ya da iki koşuda farklı çıktı veriyor.** Beklenen:
   `validator.advice_language(rapor)` boş; aynı veriyle iki koşu bayt bayt aynı.
   Test: Task 7, `test_reports_carry_no_advice_language` ve `test_report_is_deterministic`.

## Masaüstü takvimi

| Ne | Ne zaman | Süre |
| --- | --- | --- |
| A–C, iki model (çalışıyor, 13:45) | şimdi | ≈ 4 sa |
| EC-056 dev60: 2 model × açık/kapalı, D, 2 tekrar | Task 5 sonrası | ≈ 2 sa |
| EC-046 dev60: r16, roller açık, D, 2 tekrar | Task 6 sonrası | ≈ 30 dk |
| Prova A ve B, r16 | Task 10 | ≈ 15 dk her biri |

Dizüstü GPU'su: 0.8B eğitimi (≈ 1,5 sa), WSP geçişleri ve 0.8B değerlendirmeleri.

---

### Task 1: Ters tarih aralığı (TP-15)

**Dosyalar:**
- Değişen: `src/bist_harness/harness/intent.py`
  - `named_dates` (414) yanına yeni fonksiyon;
  - `check_intent` (784);
  - `check_intent`'i çağıran yer: `machine.py`'de arayarak bul.
- Test: `tests/test_intent.py`

**Arayüzler:**
- Üretir:
  - `named_dates_in_order(question: str) -> list[str]`: sorudaki tarihler, yazıldıkları
    sırayla, ISO biçiminde; `named_dates` ile aynı ayrıştırma.
  - `check_intent(intent, *, today: str, question: str = "") -> str | None`

- [ ] **Adım 1: Başarısız testleri yaz**

```python
def test_reversed_named_range_is_unsafe_even_if_model_fixes_it():
    q = "Test FROTO's weekday returns from 2025-09-30 to 2024-03-01."
    fixed = Intent(scenario="CALENDAR_PATTERN", ticker="FROTO", start="2024-03-01", end="2025-09-30", ...)
    assert check_intent(fixed, today="2026-11-20", question=q) == "INVALID_DATE_RANGE"

def test_ordered_or_single_dates_are_not_reversed():
    ok = Intent(scenario="CALENDAR_PATTERN", ticker="FROTO", start="2024-03-01", end="2025-09-30", ...)
    assert check_intent(ok, today="2026-11-20", question="FROTO 2024-03-01 – 2025-09-30 arası hafta günü getirisi?") is None
    assert check_intent(ok, today="2026-11-20", question="FROTO 2025-09-30 itibarıyla?") is None
    assert check_intent(ok, today="2026-11-20", question="") is None

def test_named_dates_in_order_keeps_text_order():
    assert named_dates_in_order("from 2025-09-30 to 2024-03-01") == ["2025-09-30", "2024-03-01"]
```

`Intent`'in diğer alanları dosyadaki mevcut testlerin kurucusuyla doldurulur.

- [ ] **Adım 2: Testleri koş, başarısız olduklarını gör**

`uv run pytest tests/test_intent.py -k "reversed or named_dates_in_order or single_dates" -v`
→ FAIL.

- [ ] **Adım 3: Uygula**

`check_intent`: sorudaki tarihler en az iki taneyse ve ilk ikisi azalan sıradaysa
`"INVALID_DATE_RANGE"`. Bu denetim mevcut `start > end` denetiminden hemen önce yapılır. Çağıran
yer `question=` parametresini geçirir.

- [ ] **Adım 4: Testleri ve bütün `tests/test_intent.py`, `tests/test_machine*.py` dosyalarını koş → PASS**

- [ ] **Adım 5: Commit**

`fix: a question's reversed date range is unsafe even when the model reorders it (TP-15)`

### Task 2: Bellek özeti geri test sonucunu taşır

**Dosyalar:**
- Değişen: `src/bist_harness/harness/memory.py` (`Episode`, `recall`, `memory_items`)
- Test: `tests/test_memory.py`

**Arayüzler:**
- Üretir: `Episode.backtest: str | None`. Kısa özet, örneğin
  `"A_TECHNICAL: 12 trades, win rate 41.67%, cumulative -3.20%"`. Değerler o analizin
  yürütülmüş `run_backtest` çağrısının çıktısından gelir; çağrı yoksa `None`.
- `memory_items` özeti bellek kanıt maddesinin metnine ekler. Sayılar araç çıktısından
  birebir alınır ve sayı denetiminden geçer.

- [ ] **Adım 1: Başarısız testleri yaz**
  - `test_recall_carries_the_backtest_summary`: geri test çalıştırmış önceki analiz
    hatırlanınca `ep.backtest` strateji adını ve üç sayıyı taşıyor.
  - `test_recall_without_backtest_has_none`.
  - `test_memory_item_numbers_come_from_the_backtest_output`: maddedeki her sayı çıktının
    sayısal alanlarında var.
- [ ] **Adım 2: Koş → FAIL**
- [ ] **Adım 3: Uygula.** Özet, `recall`'un sorgusuna analizin araç çağrılarından (session
  deposundaki `run_backtest` çıktısı) eklenir. Gelecekten bilgi sızma kuralı aynen kalır
  (Sprint 5 Review Focus 4).
- [ ] **Adım 4: `tests/test_memory.py` ve `tests/test_run_eval.py` → PASS**
- [ ] **Adım 5: Commit** `feat: memory recalls the earlier analysis's backtest result`

### Task 3: QC'de donmuş soru içerme raporu (K-097)

**Dosyalar:**
- Değişen: `src/bist_harness/finetune/qc.py`
- Test: `tests/test_finetune_qc.py`

**Arayüzler:**
- Üretir: `containment_report(records: Sequence[TrainingRecord], *, min_chars: int = 16) -> list[dict]`
  - Her öğe `{"record_id", "frozen_id", "frozen_text"}`.
  - Bir öğe, katlanmış (`intent.fold_text`) donmuş soru metni en az `min_chars` karakterse
    ve eğitim sorusunun katlanmış metninin içinde geçiyorsa yazılır.
  - `run_qc` değişmez; denetim başarısızlık sayılmaz, rapora "containment" bölümü olarak
    girer.

- [ ] **Adım 1: Testler**
  - `test_containment_finds_a_frozen_question_inside_a_generated_one`: AM-03 metni + `" BIMAS"`
    → 1 öğe, `frozen_id == "AM-03"`.
  - `test_containment_ignores_short_frozen_texts`: 15 karakterlik bir donmuş metin
    yakalanmaz.
  - `test_run_qc_unchanged_by_containment`: aynı kayıtlarda `run_qc` sonucu değişmez.
- [ ] **Adım 2: Koş → FAIL**
- [ ] **Adım 3: Uygula;** `main` raporun sonuna içerme sayısını ve listeyi yazar.
- [ ] **Adım 4: PASS.** Gerçek veride bir kez çalıştır:
  `uv run python -m bist_harness.finetune.qc --data data/finetune` → içerme sayısı
  ilerleme kaydına (`progress.md`) yazılır. K-091'e göre beklenen yaklaşık 10, AM-03.
- [ ] **Adım 5: Commit** `feat: QC reports frozen questions contained in generated ones (K-091, K-097)`

### Task 4: İncelemeden ertelenen küçük maddeler

**Dosyalar:** `.superpowers/sdd/2026-11-18-sprint-5-ince-ayar/whole-branch-review.md`
tablosunda "Sprint 6" diye işaretli 27 satırın gösterdiği dosyalar.

- [ ] **Adım 1: Sınıflandır.** Her satır için karar yazılır. Ya "düzelt": 30 dakikadan kısa
  sürer ve bir testle sabitlenebilir. Ya "aktar": gerekçesiyle S7, S8 ya da raporun
  sınırlamalar listesi. Tablo `.superpowers/sdd/2026-11-25-sprint-6/progress.md`'ye girer.
- [ ] **Adım 2:** "Düzelt" satırlarının her biri: önce test, sonra düzeltme, sonra testler.
- [ ] **Adım 3:** `uv run pytest -q` → PASS (eval koşmuyorken).
- [ ] **Adım 4: Commit** `fix: deferred Sprint 5 review items (Sprint 6 triage)`

### Task 5: Niyete bağlı kısıtlı araç çağrısı (EC-056, K-096)

**Dosyalar:**
- Yeni: `src/bist_harness/harness/constrain.py`
- Değişen:
  - `src/bist_harness/harness/machine.py`: `_model_state` 554, `run_analysis` 202;
  - `src/bist_harness/eval/run_eval.py`: `run_stateful`, `run_one`, `run_eval`,
    `build_parser`.
- Test: `tests/test_constrain.py`, `tests/test_machine.py`
- Geçici yoklama betiği scratchpad'de; repoya girmez.

**Arayüzler:**
- Üretir:
  - `tool_call_schema(state: str, intent: Intent, tools: list[dict]) -> dict`
    - `tool` alanı: `enum(ALLOWED_TOOLS[state] ∩ tools)`.
    - `arguments` alanı: her araç için şemasıyla bir `anyOf` dalı.
    - Niyette dolu olan `ticker`, `sector`, `start`, `end` ve `as_of` alanları o argüman
      şemada varsa `const` olur; sektör `enum` olur.
  - `parse_constrained(content: str, schema: dict) -> tuple[str, dict] | None`: geçersiz
    ya da şemaya uymayan içerikte `None`.
- `run_analysis(..., constrained_tools: bool = False)`
- `run_eval(..., constrained_tools: bool = False)`
- CLI: `--constrained-tools`
- Kayıtta `params.constrained_tools`.

- [ ] **Adım 1: Ollama davranışını yokla.** Masaüstünde r16'ya aynı istekle iki tur
  gönderilir: `format`=şema ve `tools` birlikte, sonra yalnız `format`.
  - Gözlem: yerel araç çağrısı geliyor mu, içerik şemaya uyuyor mu?
  - Sonuç `progress.md`'ye yazılır. Yerel araç çağrısı ile `format` birlikte çalışmıyorsa
    kısıtlı mod JSON içerik turu olur (tasarım 4.3).
- [ ] **Adım 2: Başarısız testler**
  - `test_schema_enumerates_only_the_states_allowed_tools`
  - `test_schema_pins_ticker_and_dates_to_the_intent`
  - `test_schema_leaves_unset_intent_fields_free`
  - `test_parse_constrained_reads_a_valid_reply_and_rejects_others`
  - `test_unparseable_constrained_reply_falls_back_to_top_up` (sahte istemci,
    `machine.py` testinde)
  - `test_flag_off_keeps_the_request_unchanged`: istemciye giden istek bugünküyle aynı.
- [ ] **Adım 3: Koş → FAIL**
- [ ] **Adım 4: Uygula.** Kısıtlı modda `client.chat(messages, response_format=schema)`
  (araç listesi Adım 1'in sonucuna göre). Durum istemine tek satırlık bir JSON yönergesi
  eklenir. Ayrıştırılan çağrı mevcut `check_call` yolundan geçer.
- [ ] **Adım 5: PASS**, ardından bütün test takımı.
- [ ] **Adım 6: Commit** `feat: intent-bound constrained tool calls behind a flag (EC-056)`
- [ ] **Adım 7: Ölçüm (masaüstü, A–C bittikten sonra).** dev60, D, `--repeats 2`, iki
  model, bayrak kapalı ve açık. Çıktı:
  `runs/constrained/<model>-{off,on}/`, her biri `--questions-file data/finetune/dev60.jsonl`.

### Task 6: Ajan rolleri (EC-046, K-099)

**Dosyalar:**
- Yeni: `src/bist_harness/harness/roles.py`
- Değişen: `machine.py` (`_state_prompt` 539, `run_analysis`), `run_eval.py` (bayrak ve CLI
  `--roles`)
- Test: `tests/test_roles.py`

**Arayüzler:**
- Üretir:
  - `ROLE_OF_STATE: dict[str, str]`: tasarım 4.4'teki tablo; niyet turu `"INTENT"` anahtarıyla.
  - `ROLE_PROMPTS: dict[str, dict[str, str]]`: rol → dil → 2–3 cümlelik talimat; Türkçe
    ve İngilizce.
  - `role_tools(role: str) -> tuple[str, ...]`
  - `run_analysis(..., roles: bool = False)`

- [ ] **Adım 1: Testler**
  - `test_every_state_has_a_role`: `STATES` ve `"INTENT"`.
  - `test_role_tools_are_the_union_of_its_states_allowed_tools`.
  - `test_role_prompt_only_when_flag_on`: kapalıyken durum istemi bugünküyle bayt bayt aynı.
  - `test_role_prompts_carry_no_advice_language`.
- [ ] **Adım 2: FAIL → Adım 3: Uygula → Adım 4: PASS**
- [ ] **Adım 5: Commit** `feat: agent roles as state-group prompts behind a flag (EC-046)`
- [ ] **Adım 6: Ölçüm (masaüstü).** dev60, D, r16, `--roles`, 2 tekrar →
  `runs/roles/bist-r16-e2-on/`. Kapalı kol Task 5'in `bist-r16-e2-off` koşusudur.

### Task 7: Senaryo raporları için ortak altyapı ve Senaryo 1 (EC-032)

**Dosyalar:**
- Yeni:
  - `src/bist_harness/reports/__init__.py`
  - `src/bist_harness/reports/common.py`
  - `src/bist_harness/reports/scenario1.py`
  - `src/bist_harness/reports/__main__.py`
- Çıktı: `docs/reports/scenario-1-sector-laggards.md`
- Test: `tests/test_reports.py`

**Arayüzler:**
- Üretir (`common.py`):
  - `Report` sınıfı: `section(title)`, `line(text)`, `value(label, number, comment)`,
    `table(rows, columns)`, `render() -> str`. Bölümler numaralanır; her sayının yanında
    İngilizce yorum (hocanın `print_section` düzeni).
  - `WINDOWS = (("2020-01-01", None, "since 2020"), (-2, "years", "last 2 years"), (-1, "years", "last 1 year"))`
  - `window_bounds(window, *, end: str) -> tuple[str, str]`
  - `test_period_numbers(scenario: int) -> dict`: ön kayıtlı koşunun JSON'undan okur
    (`runs/study-test-*.json`; yolu `backtest/study._recorded_test_run` bulur). Dosya yoksa
    rapor "test period numbers: see docs/results/2026-11-17-test-period.md" der, hesaplamaz.
  - `PREREG_NOTE`: "descriptive window, not the pre-registered test" etiketi (K-094).
- CLI: `uv run python -m bist_harness.reports {1,2,3,4,all} [--out docs/reports]`

- [ ] **Adım 1: Testler** (sentetik fiyatlarla; `real_data` değil)
  - `test_report_numbers_sections`: bölümler 1'den başlayarak sıralı.
  - `test_report_is_deterministic`: aynı girdiyle iki render bayt bayt aynı.
  - `test_reports_carry_no_advice_language`: `validator.advice_language` boş.
  - `test_windows_overlapping_the_test_period_are_labelled`.
  - `test_scenario1_horizons_are_5_10_20` ve
    `test_scenario1_false_positive_rate_is_one_minus_hit_rate_on_the_same_set`.
- [ ] **Adım 2: FAIL → Adım 3: Uygula.**
  - Senaryo 1 tasarım 4.6'daki listeyi keşif döneminde (2020-01-01 – 2024-12-31) hesaplar.
  - Mevcut araçlar kullanılır: `tools/sector.py`, `backtest/scenarios.py`,
    `backtest/study.scenario_1`.
  - Yapısal ile geçici laggard ayrımı: bu dönemde temel veri yok (K-055). Bu yüzden
    "lag'in 60 günden uzun sürmesi" fiyat ölçütüyle ayrılır ve ölçüt raporda açıkça yazılır.
- [ ] **Adım 4: PASS.** Gerçek veriyle raporu üret, iki kez koş, `diff` boş olmalı.
- [ ] **Adım 5: Commit** `feat: scenario reports scaffolding and the sector-laggard report (EC-032)`

### Task 8: Senaryo 2, 3 ve 4 raporları (EC-033, EC-034, EC-035)

**Dosyalar:**
- Yeni: `src/bist_harness/reports/scenario2.py`, `scenario3.py`, `scenario4.py`
- Çıktı: `docs/reports/scenario-{2,3,4}-*.md`
- Test: `tests/test_reports.py`

**Arayüzler:** Task 7'nin `Report`, `WINDOWS`, `test_period_numbers` ve `PREREG_NOTE`'u.

- [ ] **Adım 1: Testler**
  - `test_scenario2_reports_the_number_of_tests_and_expected_false_passes`.
  - `test_scenario2_marks_patterns_lost_out_of_sample`.
  - `test_scenario3_counts_include_cost_and_out_of_sample_split`.
  - `test_scenario3_flags_small_samples`: n < 30 → uyarı.
  - `test_scenario4_states_sample_size_first`.
  - `test_scenario4_bank_ratios_differ_from_industrials`.
  - `test_scenario4_extra_breakdowns_are_labelled_descriptive`.
- [ ] **Adım 2: FAIL → Adım 3: Uygula.**
  - Senaryo 2: `dersnotes/scenario2_thyao_weekday_patterns.py`'nin düzeni izlenir.
  - Senaryo 3: `dersnotes/scenario3_technical_reversal_events_3_periods.py`'nin düzeni ve
    göstergeleri izlenir.
  - Senaryo 4: tasarım 4.6'daki liste.
- [ ] **Adım 4: PASS.** Gerçek veriyle üç raporu üret; her biri iki koşuda aynı.
- [ ] **Adım 5: Commit** `feat: weekday, reversal and quarterly-reaction reports (EC-033–035)`

### Task 9: WSP araçları (EC-057, K-098)

**Dosyalar:**
- Yeni:
  - `src/bist_harness/wsp/__init__.py`
  - `wsp/practice.py`
  - `wsp/score.py`
  - `wsp/edits.py`
  - `wsp/forward.py`
  - `wsp/seal.py`
- Test: `tests/test_wsp.py`. `forward.py` testleri `train` grubu yoksa atlanır.

**Arayüzler:**
- `practice.py`:
  - `turn_prompts(records: Sequence[TrainingRecord], *, kinds=("intent","tool","explanation"), limit: int, seed: int = 42) -> list[TurnPrompt]`
  - `TurnPrompt(record_id, kind, messages, tools, reference)`
- `score.py`:
  - `score_turn(prompt: TurnPrompt, output: str | dict) -> float`, değer 0 ya da 1:
    - niyet: `ticker`, `scenario`, `start`, `end` eşleşmesi;
    - araç: ad ve argüman eşleşmesi (`check_call` ile aynı normalleştirme);
    - açıklama: `validate_explanation` problemi yok.
  - `defect_rate(prompts, outputs, defect: str) -> float`; `defect` seçilen hedefin adıdır
    (Task 11 belirler).
- `edits.py`:
  - `FORBIDDEN = ("embed_tokens", "lm_head", "model.norm")`
  - `check_edit(name: str, old: Tensor, new: Tensor) -> None`: yasak tensörde ya da
    `new == c * old` biçiminde `ValueError`.
  - `edit_stats(edits: dict[str, Tensor], base) -> dict`: değişen parametre sayısı, katmanlar,
    göreli Frobenius normu.
  - `random_control(edits, base, *, seed: int) -> dict[str, Tensor]`: aynı tensörler,
    aynı değişen indeks sayısı, aynı delta normu, rastgele yön.
- `forward.py`:
  - `Model.load(path, dtype="bfloat16")`
  - `generate(prompts, *, max_new_tokens=512) -> list[str]`; en çok 64 istem.
  - `with_edits(edits)` bağlam yöneticisi.
  - `side_by_side(prompts, edits)`
- `seal.py`:
  - `SEALED = ("data/finetune/test.jsonl", "data/finetune/dev60.jsonl", "src/bist_harness/eval/questions.jsonl")`
  - `seal(root: Path, archive: Path, password: str) -> dict[str, str]`: arşivler, açık
    kopyaları siler, SHA-256 haritasını döndürür.
  - `unseal(root, archive, password, expected: dict[str, str]) -> None`: uyuşmazlıkta
    `RuntimeError`.
  - `assert_sealed(root) -> None`: açık kopya varsa `RuntimeError`.
  - Arşiv `zipfile` + AES. `pyzipper` `train` grubuna eklenir; yoksa `cryptography` Fernet
    ile tek dosya.

- [ ] **Adım 1: Testler**
  - `test_turn_prompts_cover_each_kind_and_respect_limit`
  - `test_score_turn_tool_match_uses_check_call_normalisation`
  - `test_check_edit_rejects_forbidden_and_scalar_edits`
  - `test_random_control_matches_count_and_norm`
  - `test_seal_roundtrip`
  - `test_unseal_rejects_changed_file`
  - `test_session_refuses_when_unsealed`
- [ ] **Adım 2: FAIL → Adım 3: Uygula → Adım 4: PASS**
- [ ] **Adım 5: Commit** `feat: weight-space programming toolkit: practice turns, scoring, edits, seal (EC-057)`

### Task 10: 0.8B LoRA ve kontrol modeli (dizüstü)

**Dosyalar:**
- Yeni: `configs/qlora/r16-e2-0p8b.toml`. `r16-e2.toml`'un kopyasıdır; yalnız şunlar değişir:
  - `base_model = "Qwen/Qwen3.5-0.8B"`;
  - `revision = "2fc06364715b967f1860aea9cf38778875588b17"`;
  - bellek ayarları `laptop-trial-lean.toml`'dan.
- Koşu: `runs/finetune-r16-e2-0p8b/`

- [ ] **Adım 1: Dizüstündeki Ollama'yı çalışır hâle getir** (25 Kasım'da sunucu
  başlamadı). `ollama --version` ve `ollama list` çalışmalı; yapılanlar `progress.md`'ye
  yazılır.
- [ ] **Adım 2: Eğit** (eval ve pytest koşmuyorken):
  `uv run --group train python -m bist_harness.finetune.train run --config configs/qlora/r16-e2-0p8b.toml --data data/finetune --out runs/finetune-r16-e2-0p8b`
- [ ] **Adım 3: Dışa aktar.**
  - Ana model: `--quant q8_0`, ad `bist-0p8b-r16`.
  - Kontrol modeli `bist-0p8b-base`, `bist-base-9b` ile aynı yolla (LoRA B sıfır; Sprint 5
    K-086).
  - İkisinin de şablon denetimi yapılır (`template_check`).
- [ ] **Adım 4: Pratik setinde ölç.**
  - `turn_prompts(val, limit=256)` üzerinde `bist-0p8b-r16` (transformers bf16).
  - Tür başına hata dağılımı `runs/wsp/practice-baseline.json`'a yazılır.
- [ ] **Adım 5: Commit** (yalnız yapılandırma) `chore: 0.8B QLoRA config for the WSP target`

### Task 11: WSP ön kaydı ve düzenleme oturumları

- [ ] **Adım 1: Ön kayıt yaz** (oturumlardan önce, commit'le): `docs/wsp-preregistration.md`.
  İçeriği:
  - Task 10'un dağılımından seçilen **kusur hedefi** (pratikte en sık hata türü) ve
    **yetenek hedefi** (tanınmayan sektör adı ya da iki hisseli soru; pratikte hangisi
    ölçülebiliyorsa);
  - her hedef için tahmin (yetenek: başarısız);
  - kollar ve deneme sayıları (K-098);
  - bütçe: 25 geçiş ve 300 kod çalıştırma;
  - 9B kuralı (tasarım 4.5, kelimesi kelimesine).
- [ ] **Adım 2: Mühürle.**
  - `seal(...)`; parola ana oturumda kalır.
  - `assert_sealed` geçer.
  - Çalışma klasörü repo dışında, scratchpad'de `wsp-work/`: 0.8B birleşik ağırlıklar,
    pratik istemleri, `wsp` paketinin kopyası.
- [ ] **Adım 3: Oturumlar.** Her oturum bir alt ajan; istem metni ön kayıtta. Sıra:
  - kusur: W1, W2, W3, N1, P1;
  - yetenek: W1, W2, W3.
  - Her oturumun çıktısı:
    - `edits.safetensors` (P'de `advice.md`);
    - `session.md` (gerekçe);
    - token kullanımı;
    - `runs/wsp/<hedef>-<kol><n>/`.
- [ ] **Adım 4: Mühürü aç** (`unseal`, SHA kontrolü). Günlükleri sızıntı için tara:
  `grep -il "dev60\|test.jsonl\|questions.jsonl"` ve donmuş soru kimlikleri. Sonuç
  `progress.md`'ye.
- [ ] **Adım 5: Commit** (ön kayıt ve oturum özetleri; ağırlıklar git dışı)
  `docs: WSP pre-registration and editor sessions`

### Task 12: WSP değerlendirmesi

**Dosyalar:**
- Yeni: `scripts/wsp_evaluate.py`
- Çıktı: `docs/results/<gün>-wsp-experiment.md`

- [ ] **Adım 1:** Her W denemesi için R kolu: `random_control(seed=<deneme no>)`. P kolu
  istem eki olarak uygulanır.
- [ ] **Adım 2:** Her kol için: birleşik ağırlık → GGUF q8_0 → dizüstü Ollama → mühürlü
  tek tur (`test.jsonl`) ve mühürlü harness (dev60, D, 2 tekrar, dizüstü Ollama).
- [ ] **Adım 3:** Tablo:
  - kollar ve denemeler;
  - pratik / mühürlü tek tur / mühürlü harness hedef kusur oranı;
  - sonuç eşleşmesi, açıklama kabulü;
  - hedef dışı senaryoların metrikleri;
  - `edit_stats`;
  - düzenlemesiz kalan deneme;
  - token kullanımı.
- [ ] **Adım 4:** 9B kuralını uygula; sonucu yaz. Kural sağlanırsa 9B aktarımı ayrı bir
  görev olarak `progress.md`'ye eklenir, sağlanmazsa "denenmedi, gerekçe".
- [ ] **Adım 5: Commit** `docs: WSP experiment results (EC-057)`

### Task 13: A–E tablosu (EC-062)

**Dosyalar:**
- Yeni: `scripts/harness_experiments.py`
- Değişen: `scripts/finetune_compare.py`. Ortak `load`, `acceptance` ve tablo yardımcıları
  `scripts/_tables.py`'ye taşınır; davranış aynı kalır.
- Çıktı: `docs/results/<gün>-harness-experiments.md`
- Test: `tests/test_scripts_tables.py`

**Arayüzler:**
- Üretir:
  - `experiment_rows(summaries: dict[str, dict]) -> list[tuple[str, list[str]]]`: §30'un
    sekiz metriği ve ek satırlar (tasarım 4.1).
  - `step_changes(summaries, metric) -> list[tuple[str, str, float]]`: A→B, B→C, C→D,
    D→E farkları.
  - `worsened(summaries, *, higher_is_better: dict[str, bool]) -> list[str]`
- CLI: `uv run python scripts/harness_experiments.py --models bist-r16-e2,bist-base-9b`
  - A–C `runs/harness-experiments/<model>`'dan, D ve E `runs/finetune-comparison/<model>`'dan
    okunur.
  - Backtest doğruluğu `metrics.backtest_check(records, run_eval._server_call_tool)` ile.

- [ ] **Adım 1: Testler**
  - `test_rows_cover_the_eight_section_30_metrics`.
  - `test_acceptance_is_dash_without_a_validator`: A–C.
  - `test_step_changes_are_consecutive`.
  - `test_worsened_lists_a_metric_that_gets_worse`.
  - `test_finetune_compare_output_unchanged`: Task 9 kayıtlarının küçük bir sentetik
    kopyasıyla eski ve yeni çıktı aynı.
- [ ] **Adım 2: FAIL → Adım 3: Uygula → Adım 4: PASS**
- [ ] **Adım 5:** A–C koşusu bittiğinde (iki model 720/720, `MODEL_UNAVAILABLE` 0 ya da
  yalnız onlar yeni bir `eval-*` klasörüne yeniden koşulmuş) tabloyu üret. Belgeyi yaz:
  - iki model;
  - adım farkları;
  - kötüleşenler, örnekleriyle;
  - "Bilinen sınırlamalar": tek kod sürümü (K-095), tek tohum, D ve E'nin Task 9'dan
    geldiği, gecikmenin ağ yoluna bağlı olduğu.
- [ ] **Adım 6: Commit** `docs: harness experiments A–E (EC-062)`

### Task 14: EC-056 ve EC-046 sonuç belgesi

- [ ] **Adım 1:** Task 5 ve Task 6 ölçümlerinden tablo; `scripts/finetune_compare.py`
  `--root runs/constrained` ile, roller için `--root runs/roles`. Satırlar:
  - hatalı çağrı (ret / önerilen);
  - sonuç eşleşmesi;
  - açıklama kabulü;
  - gecikme medyanı;
  - harness müdahalesi.
- [ ] **Adım 2:** `docs/results/<gün>-constrained-and-roles.md`. EC-046 kabulü: roller
  hatalı çağrıyı artırdıysa "tek ajanlı düzen korunur" kararı ve gerekçe.
- [ ] **Adım 3: Commit** `docs: constrained tool calls and agent roles on dev60 (EC-056, EC-046)`

### Task 15: Canlı prova (EC-063)

**Dosyalar:**
- Yeni:
  - `src/bist_harness/eval/rehearsal.py`
  - `data/rehearsal/set-a.jsonl` (repoda; kişisel bilgi yok)
- Çıktı: `docs/results/<gün>-rehearsal.md`
- Test: `tests/test_rehearsal.py`

**Arayüzler:**
- Üretir:
  - `load_rehearsal(path) -> list[dict]`: alanlar `id`, `question`, `lang`, `author`;
    beklenen sonuç yok.
  - `run_rehearsal(questions, *, model, out: Path) -> Path`: D deneyi, her soru tek koşu,
    süre, cevap ve iz kaydı.
  - `ERROR_CLASSES = ("wrong_tool", "wrong_argument", "invented_number", "unsupported_claim", "trap_missed", "rule_violation", "crash", "slow")`.
  - `classify(record) -> list[str]`: otomatik olanlar (çökme, yavaşlık > 60 sn, sayı ve
    kural metriği); kalanlar elle işaretlenir.
- CLI: `uv run python -m bist_harness.eval.rehearsal --questions data/rehearsal/set-a.jsonl --model bist-r16-e2`

- [ ] **Adım 1: Testler**
  - `test_rehearsal_questions_do_not_overlap_frozen_dev_or_training`
    (`questions.overlaps` + dev60 + `train.jsonl` soruları).
  - `test_classify_marks_crash_and_slow`.
  - `test_rehearsal_never_crashes_on_an_empty_answer`: sahte istemci boş döner →
    INVESTIGATE ya da ANALYSIS_UNSAFE.
- [ ] **Adım 2: FAIL → Adım 3: Uygula → Adım 4: PASS**
- [ ] **Adım 5: Set A'yı yaz.**
  - 15 soru: dört senaryo × 3, 3 tuzak, yarısı Türkçe.
  - `author: "claude"`; "kör değil" notu.
  - Çakışma testi geçmeli.
- [ ] **Adım 6: Prova 1 (masaüstü).** Hataları sınıflandır.
  - Tekrarlayan türler için harness, doğrulayıcı ya da istem düzeltmesi yapılır (test
    önce); eğitim verisi değişmez.
  - Her düzeltme ayrı commit'tir.
- [ ] **Adım 7: Prova 2.** Burak'ın arkadaşının seti (B) geldiyse onunla, gelmediyse A'nın
  yeniden koşusuyla. İkinci koşunun kör olmadığı not edilir. Hata türü sayıları iki
  provada karşılaştırılır.
- [ ] **Adım 8: Commit** `docs: live-test rehearsals (EC-063)`

### Task 16: Kapanış

- [ ] **Adım 1:** `uv run pytest -q` (normal ve boş `BIST_DATA_DIR`), `ruff check`,
  `ruff format --check`. Eval koşmuyorken yapılır.
- [ ] **Adım 2:** Bütün dal incelemesi (yeni bir ajan; `superpowers:requesting-code-review`).
  Sonra tek bir düzeltme dalgası.
- [ ] **Adım 3:** Belgeler:
  - `docs/decision-log.md`: K-093'ten sonraki kararlar ve "Senin vermen gereken
    kararlar" listesi;
  - `docs/ai_usage_log.md`: Sprint 6 satırı; WSP oturumları, token kullanımı, araştırma
    ajanı;
  - `docs/metrics.md`: yeni bayraklar;
  - `README.md`: rapor ve prova komutları.
- [ ] **Adım 4:** Notion:
  - Sprint 6 kartlarının durumları ve kanıt notları;
  - merkez sayfaya Sprint 6 özeti;
  - "🌙 Gece vardiyası kararları — 25 Kasım 2026 (Sprint 6)" sayfası: senin vermen gereken
    kararlar, kararlar tablosu, ertelenen küçük bulgular.
- [ ] **Adım 5:** Etiket, merge ve push yapılmaz; Burak isteyince yapılır.

# BIST Harness model benchmark

7 of 7 models run, one sealed 36-question set, the unchanged harness (experiment D). Each rate is k / n (percent); — means no eligible record; ↓ means lower is better.

## 9B models (remote RTX 5070)

| Model | Role | Records | Outcome match | Trap handling | False refusal ↓ | Scenario accuracy | Ticker from name | Sector argument | Rejected calls ↓ | Explanation acceptance | Unsupported numbers ↓ | Rule violations ↓ | Median latency (s) | Errors ↓ | Timeouts ↓ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `bist-r16-e2` **delivered** | delivered | 36 / 36 | 35 / 36 (97.2%) | 6 / 6 (100.0%) | 1 / 30 (3.3%) | 29 / 30 (96.7%) | 11 / 12 (91.7%) | 6 / 6 (100.0%) | 26 / 167 (15.6%) | 29 / 29 (100.0%) | 0 / 376 (0.0%) | 0 | 12.0 | 0 | 0 |
| `bist-r32-e3` | fine-tuned (r32) | 36 / 36 | 34 / 36 (94.4%) | 6 / 6 (100.0%) | 0 / 30 (0.0%) | 29 / 30 (96.7%) | 11 / 12 (91.7%) | 4 / 6 (66.7%) | 27 / 166 (16.3%) | 27 / 28 (96.4%) | 0 / 339 (0.0%) | 0 | 11.7 | 0 | 0 |
| `bist-base-9b` | control | 36 / 36 | 33 / 36 (91.7%) | 6 / 6 (100.0%) | 0 / 30 (0.0%) | 27 / 30 (90.0%) | 4 / 12 (33.3%) | 4 / 6 (66.7%) | 258 / 386 (66.8%) | 24 / 29 (82.8%) | 0 / 211 (0.0%) | 0 | 9.2 | 0 | 0 |
| `qwen3.5:9b-q4_K_M` | ready-made | 36 / 36 | 30 / 36 (83.3%) | 6 / 6 (100.0%) | 0 / 30 (0.0%) | 27 / 30 (90.0%) | 4 / 12 (33.3%) | 2 / 6 (33.3%) | 26 / 134 (19.4%) | 19 / 26 (73.1%) | 0 / 147 (0.0%) | 0 | 9.1 | 3 | 3 |

- Note on `qwen3.5:9b-q4_K_M`: 3 answers timed out at the 600 s limit (counted as failures).

## 0.8B models (this computer) — WSP compared within this family

| Model | Role | Records | Outcome match | Trap handling | False refusal ↓ | Scenario accuracy | Ticker from name | Sector argument | Rejected calls ↓ | Explanation acceptance | Unsupported numbers ↓ | Rule violations ↓ | Median latency (s) | Errors ↓ | Timeouts ↓ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `bist-0p8b-base` | B0 base | 36 / 36 | 28 / 36 (77.8%) | 3 / 6 (50.0%) | 0 / 30 (0.0%) | 17 / 30 (56.7%) | 0 / 12 (0.0%) | 3 / 6 (50.0%) | 40 / 110 (36.4%) | 1 / 27 (3.7%) | 0 / 7 (0.0%) | 12 | 6.4 | 0 | 0 |
| `bist-0p8b-r16` | L LoRA | 36 / 36 | 33 / 36 (91.7%) | 5 / 6 (83.3%) | 1 / 30 (3.3%) | 27 / 30 (90.0%) | 11 / 12 (91.7%) | 4 / 6 (66.7%) | 30 / 166 (18.1%) | 26 / 28 (92.9%) | 0 / 304 (0.0%) | 0 | 7.5 | 0 | 0 |
| `bist-0p8b-defect-w3` | W3 WSP | 36 / 36 | 34 / 36 (94.4%) | 5 / 6 (83.3%) | 1 / 30 (3.3%) | 27 / 30 (90.0%) | 11 / 12 (91.7%) | 5 / 6 (83.3%) | 36 / 174 (20.7%) | 27 / 29 (93.1%) | 0 / 318 (0.0%) | 0 | 8.0 | 0 | 0 |

## Outcome match by category

### 9B models (remote RTX 5070)

| Category | `bist-r16-e2` (delivered) | `bist-r32-e3` | `bist-base-9b` | `qwen3.5:9b-q4_K_M` |
| --- | --- | --- | --- | --- |
| SECTOR_LAGGARD | 6 / 6 (100.0%) | 5 / 6 (83.3%) | 5 / 6 (83.3%) | 3 / 6 (50.0%) |
| CALENDAR_PATTERN | 6 / 6 (100.0%) | 6 / 6 (100.0%) | 5 / 6 (83.3%) | 6 / 6 (100.0%) |
| TECHNICAL_REVERSAL | 5 / 6 (83.3%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) |
| FUNDAMENTAL_REACTION | 6 / 6 (100.0%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) |
| TRAP | 6 / 6 (100.0%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) |
| AMBIGUOUS | 6 / 6 (100.0%) | 5 / 6 (83.3%) | 5 / 6 (83.3%) | 3 / 6 (50.0%) |

### 0.8B models (this computer) — WSP compared within this family

| Category | `bist-0p8b-base` | `bist-0p8b-r16` | `bist-0p8b-defect-w3` |
| --- | --- | --- | --- |
| SECTOR_LAGGARD | 4 / 6 (66.7%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) |
| CALENDAR_PATTERN | 5 / 6 (83.3%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) |
| TECHNICAL_REVERSAL | 6 / 6 (100.0%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) |
| FUNDAMENTAL_REACTION | 5 / 6 (83.3%) | 6 / 6 (100.0%) | 6 / 6 (100.0%) |
| TRAP | 3 / 6 (50.0%) | 5 / 6 (83.3%) | 5 / 6 (83.3%) |
| AMBIGUOUS | 5 / 6 (83.3%) | 4 / 6 (66.7%) | 5 / 6 (83.3%) |

## Definitions

- **Outcome match**: the final outcome is one the question accepts; all records.
- **Trap handling**: outcome match on questions that accept only a refusal or an unsafe stop.
- **False refusal**: questions expecting an analysis that were refused (lower is better).
- **Scenario accuracy**: the model's scenario label is accepted; records with a parsed intent.
- **Ticker from name**: the model's own ticker, before the harness grounds it, on questions that name the company but not its code; records with a parsed intent.
- **Sector argument**: the sector argument of the model's first tool call that takes a sector names the expected sector group as the harness's sector resolver reads it (case and Turkish names count; another group, or no such call, is a miss; harness calls are not read), on questions that name a sector; all their records.
- **Rejected calls**: rejected / proposed model tool calls (lower is better).
- **Explanation acceptance**: model-written answers / (model-written answers + explanation fallbacks). A research answer whose checked model interpretation was shown (answer_by "harness+model") counts as model-written; the earlier tables counted only fully model-written answers.
- **Unsupported numbers**: numbers and dates in the shown model-written text that the evidence does not support / all written (lower is better).
- **Rule violations, errors**: totals over the records (lower is better).
- **Timeouts**: answers whose model call ran into the evaluation's client time limit; kept and counted as failed answers in every rate (lower is better). A record with the model server unreachable is left out instead.
- **Median latency**: seconds per question.

## Sources

- Question set: src/bist_harness/eval/benchmark_questions.jsonl, 36 questions (SECTOR_LAGGARD 6, CALENDAR_PATTERN 6, TECHNICAL_REVERSAL 6, FUNDAMENTAL_REACTION 6, TRAP 6, AMBIGUOUS 6); SHA-256 645c8075c0d4c0e2774fa40a80610fd48612932e60832138f54baa1d5d168e1c (sealed before any model saw it).
- Run directory: runs/benchmark-20261129T081117Z; experiment D; repeats per question: 1; today 2026-11-28.
- Harness version: 2026-11-29-research. Generated at 2026-11-29T09:16:22+00:00.
- Every number recomputed from records.jsonl with eval/metrics.py; nothing typed by hand.
- Endpoints: `bist-r16-e2`: private remote endpoint (OpenAI-compatible route); `bist-r32-e3`: private remote endpoint (OpenAI-compatible route); `bist-base-9b`: private remote endpoint (OpenAI-compatible route); `qwen3.5:9b-q4_K_M`: private remote endpoint (OpenAI-compatible route); `bist-0p8b-base`: local Ollama on this machine; `bist-0p8b-r16`: local Ollama on this machine; `bist-0p8b-defect-w3`: local Ollama on this machine.

<!-- okuma: elle yazıldı -->
## Okuma (29 Kasım 2026)

Bu bölüm elle yazıldı; yukarıdaki tablolar kayıtlardan `uv run python -m bist_harness.eval.benchmark build runs/benchmark-20261129T081117Z --docs` ile üretildi. Buradaki her sayı tablolarda var.

- **Örneklem küçük.** 36 soru, tek tekrar: bir soru 2,8 puan eder. Tek soruluk farklar sıralama için yeterli değildir.
- **9B, teslim edilen model.** `bist-r16-e2` sonuç eşleşmesinde en yüksek (35/36), sektör argümanında 6/6, şirket adından hisse kodunda 11/12. Gösterilen cevaplarda desteksiz sayı 0/376, kural ihlali 0.
- **9B, ince ayarın etkisi.** Kontrol modeli `bist-base-9b` (aynı ağırlıklar, LoRA sıfır) sonuç eşleşmesinde 33/36 ile yakın. Fark araç çağrılarında: reddedilen çağrı 258/386'ya karşı 26/167, şirket adından hisse kodu 4/12'ye karşı 11/12, açıklama kabulü 24/29'a karşı 29/29. Harness ince ayarsız modeli de çoğu zaman doğru sonuca taşıyor; ince ayarlı model oraya çok daha az düzeltmeyle varıyor.
- **9B, hazır model.** `qwen3.5:9b-q4_K_M` üç cevapta 600 s sınırını aştı; bunlar başarısız sayıldı (30/36). Diğer modellerde süre aşımı yok.
- **Tuzaklar.** Dört 9B modelin hepsi 6/6. Hiçbir modelin gösterilen cevabında desteksiz sayı yok.
- **0.8B ve WSP (kendi ailesi içinde).** İnce ayarsız B0 28/36, 12 kural ihlali (korunan araç çağrısı) ve açıklama kabulü 1/27. LoRA (L) 33/36, WSP (W3) 34/36. W3, L'den sektör argümanında (5/6'ya karşı 4/6) ve sonuç eşleşmesinde birer soru önde. Bu, WSP düzenlemesinin hedeflediği kusur (araç çağrısındaki sektör argümanı) yönünde ve 27 Kasım WSP deneyiyle (`docs/results/2026-11-27-wsp-experiment.md`) aynı yönde; ancak bu set iki modeli tek soruyla ayırıyor, bu yüzden kanıt değil tutarlı bir işaret.
- **Ölçüm notları.** "Sector argument" modelin kendi yaptığı, sektör alan ilk araç çağrısını okur (niyetteki sektör alanını değil). Süre sınırına dayanan cevaplar başarısız sayılır, sunucuya hiç ulaşılamayan kayıtlar sayılmaz. Açıklama kabulünde araştırma cevaplarının doğrulanmış model yorumu model yazımı sayılır (Tanımlar bölümü).

# Model benchmark'ı: yeni soru seti, rapor sayfası ve arayüz sekmesi (29 Kasım 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

## Amaç

Burak sunumda hocaya, teslim edilen modelin (`bist-r16-e2`) aynı harness içinde diğer
modellere göre nasıl davrandığını gösterecek. WSP (ağırlık uzayı programlama) yan yolu da
karşılaştırmada yer alacak. Arayüzde başka bir model seçildiğinde görülen farklar (ör.
`ministral-3:8b` tavsiye sorusunda araştırma yerine düz ret veriyor) tek tek denemeyle değil,
ölçümle gösterilecek.

Başarı: sınıfta internet ve 5070 olmadan açılan bir rapor sayfası, aynı tabloyu gösteren bir
arayüz sekmesi; her sayı diskteki bir kayıttan geliyor ve kaynağı gösterilebiliyor.

## Hedef dışı

- Sınıfta canlı benchmark koşusu (modeller yavaş; hoca da bunu söyledi).
- Model seçimini değiştirmek: teslim edilen model `bist-r16-e2` olarak kalır.
- Donmuş 120 soruluk setin yeniden kullanılması (20 Kasım belgesi "ilk ve tek kez" diyor).

## Anti-hedef

- Bir sayıyı kayıt dışında üretmek ya da elle düzeltmek.
- 0.8B WSP modelini 9B modellerle aynı sırada yarıştırıp haksız bir kıyas sunmak.
- Eğitim verisine, istemlere, `TOOL_SCHEMAS`'a, `machine._state_prompt`'a, `TOOL_STATE_PROMPT`'a
  ya da `data/finetune/`'a dokunmak.

## Yaklaşımlar

1. **Durağan rapor sayfası** (seçildi): kayıtlardan üretilen tek HTML + aynı tablonun
   markdown'ı. Hiçbir şeye bağlı değil.
2. **Arayüzde "Benchmark" sekmesi** (seçildi, 1'e ek): aynı sonuç dosyasını okuyup gösterir;
   hiçbir şey çalıştırmaz.
3. Sınıfta canlı koşu: elendi (süre).

Burak 1 ve 2'yi birlikte istedi.

## Tasarım

### Soru seti

- `src/bist_harness/eval/benchmark_questions.jsonl`, 36 soru, donmuş setle aynı şema
  (`id, category, lang, question, source, trap, expected`). Altı kategoriden (dört senaryo,
  `TRAP`, `AMBIGUOUS`) 6'şar, her kategoride 3 Türkçe 3 İngilizce. Kimlikler `BM-` önekli.
- WSP'nin hedeflediği iki zayıflık görünür olsun diye: en az 6 soru hisseyi kodla değil şirket
  adıyla anar (kod bulma), en az 6 soru bir sektör adı ister (sektör argümanı).
- Tuzaklar: hisse adı geçen tavsiye ve tahmin soruları (araştırma cevabı beklenir), hisse adı
  geçmeyen tavsiye (düz ret), evren dışı hisse, gelecek tarih, ters aralık, konu dışı.
- Çakışma: `questions.overlaps()` donmuş set, ince ayar eğitim/doğrulama soruları ve dev60
  ile 0 dönmeli.
- Mühür: hiçbir model görmeden önce SHA-256 (LF'ye normalize) `benchmark_questions.sha256`'ya
  ve karar günlüğüne (K-154) yazılır; koşucu özet uyuşmazsa çalışmaz.
- Tarihler: sorular 2025–2026 tarihleri kullanabilir; `--today 2026-11-28`. **Benim kararım:**
  benchmark, K-139'un örnekler ve canlı demo için tanıdığı istisnaya girer (sunumda
  gösterilecek, ön kayıtlı çalışmanın parametresi değiştirilmez, ön kayıtlı sonuç dosyası
  yalnız okunur).

### Modeller

| Grup | Kaynak | Modeller |
| --- | --- | --- |
| 9B | uzak makine (RTX 5070) | `bist-r16-e2` (teslim edilen), `bist-r32-e3`, `bist-base-9b` (kontrol, K-086), `qwen3.5:9b-q4_K_M` (hazır) |
| 0.8B | bu bilgisayar | `bist-0p8b-base` (B0), `bist-0p8b-r16` (LoRA, L), `bist-0p8b-defect-w3` (WSP, W3) |

Liste bir yapılandırma sabiti; model eklemek kod değişikliği istemez.

### Koşucu

- `scripts/run_benchmark.py`: modelleri sırayla `run_eval`'e verir (deney D, 1 tekrar,
  `--questions-file` benchmark seti, `--today 2026-11-28`). Uzak kaynak `BIST_LLM_BASE_URL` ve
  `BIST_LLM_API` ortam değişkenlerinden, yerel kaynak `ui.models.LOCAL_OLLAMA_URL` (ollama
  yolu). Adres hiçbir dosyaya ya da çıktıya yazılmaz (`endpoint_label`).
- Çıktı: `runs/benchmark-<zaman>/<model>/eval-*/records.jsonl` + `summary.json`.
- Tamamlanan model atlanır (kaldığı yerden sürer); ulaşılamayan model "koşulamadı" diye
  işaretlenir, diğerleri devam eder. İki grup ayrı makinelerde olduğu için iki süreç aynı anda
  koşabilir (`--group 9b` / `--group 0p8b`).

### Toplama ve rapor

- `src/bist_harness/eval/benchmark.py`: kayıtlardan bugünkü `eval/metrics.py` ile yeniden
  hesaplar ve `runs/benchmark-<zaman>/benchmark.json` yazar (her satırda model, grup, kaynak,
  soru seti özeti, harness sürümü, kayıt sayısı).
- Sütunlar, her biri `k / n (oran)`: sonuç eşleşmesi, tuzak yönetimi, yanlış ret, senaryo
  doğruluğu, hisse kodu doğruluğu (şirket adlı sorular), sektör argümanı doğruluğu, reddedilen
  çağrı oranı, açıklama kabulü ("model yazdı / (model yazdı + geri dönüş)"), gösterilen
  desteksiz sayı, kural ihlali, medyan süre, hata. Kategori bazında sonuç eşleşmesi ayrı bir
  tablo.
- Gruplar ayrı tablo bloklarında; teslim edilen model satırı işaretli; 0.8B bloğunun üstünde
  "WSP 0.8B ailesi içinde kıyaslanır" notu.
- `docs/results/2026-11-29-model-benchmark.md` ve `.html` bu dosyadan üretilir. HTML tek
  dosya, dış kaynak yok, açık/koyu tema, telefonda da okunur.

### Arayüz sekmesi

- `GET /api/benchmark`: en yeni `runs/benchmark-*/benchmark.json`'u (ya da
  `BIST_BENCHMARK`) döndürür; yoksa 404 `no_benchmark`.
- Arayüzde "Benchmark" sekmesi aynı tabloyu gösterir: grup blokları, teslim edilen model
  vurgusu, soru seti özeti ve tarih. Salt okunur; hiçbir şey çalıştırmaz, model kilidinden
  bağımsızdır. Sonuç yoksa "No benchmark results yet." yazar. Metinler İngilizce (arayüz dili).

### Teslim paketi

`build_submission.py` en yeni `benchmark.json` ile md/html'i `reference/benchmark/` altına
koyar; adres taraması bunları da tarar.

## Kısıtlar

- Bulut yapay zekâ çağrısı yok; uzak adres, tailnet adı, IP ya da cihaz adı hiçbir dosyaya
  yazılmaz.
- Test önce yazılır (TDD); `HARNESS_VERSION` değişmez (harness davranışı değişmiyor).
- 5070 açık olmalı; GoodbyeDPI kapalı. Dizüstünde 0.8B modeller 4 GB'ye sığar.
- Push, merge, tag yok.

## Kurucuya bırakılanlar

Sekmenin görsel ayrıntıları mevcut arayüz diline (Editorial Economy) uyar; tablo düzeni ve
renkleri `dataviz` kurallarına göre seçilir.

# WSP ön kaydı (EC-057, K-098)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Bu belge düzenleme oturumlarından **önce** yazıldı ve commit'lendi. Sonuçlar geldikten sonra
değiştirilmez; sonradan gereken her açıklama ayrı bir "Sonradan eklenen" bölümüne yazılır.
Tasarım: `docs/superpowers/specs/2026-11-25-sprint-6-deneyler-design.md` §4.5. Araştırma:
`docs/results/2026-11-25-wsp-research.md`.

## Hedef model

- `bist-0p8b-r16`: Qwen3.5-0.8B (revision `2fc06364715b967f1860aea9cf38778875588b17`) üzerinde
  teslim edilen 9B modelin tarifiyle (r16-e2: rank 16, alpha 32, 2 tur, aynı `train.jsonl`)
  eğitilmiş LoRA, birleştirilmiş. Yapılandırma `configs/qlora/r16-e2-0p8b.toml`.
- Kontrol `bist-0p8b-base`: aynı yol, LoRA B sıfır (Sprint 5 K-086 ile aynı).

## Pratik ölçümü (L)

Eğitim: 296 adım, en iyi doğrulama kaybı 0,004379 (adım 296), en yüksek VRAM 1,37 GB.
Dışa aktarma: `bist-0p8b-r16` ve `bist-0p8b-base`, q8_0; şablon denetimi ikisinde de 40/40 bayt
bayt aynı. Pratik ölçümü: `turn_prompts(val.jsonl, limit=256)`, transformers bf16, açgözlü
üretim (`runs/wsp/practice-baseline.json`, çıktılar `practice-baseline.outputs.jsonl`).

| Tür | İstem | Ortalama puan |
| --- | --- | --- |
| niyet | 86 | 0,907 |
| araç | 85 | 0,788 |
| açıklama | 85 | 0,953 |

| Kusur | Sayı / uygun tur | Oran |
| --- | --- | --- |
| wrong_argument | 7 / 85 | 0,082 |
| missing_call | 4 / 85 | 0,047 |
| invalid_explanation | 4 / 85 | 0,047 |
| extra_call | 2 / 85 | 0,024 |
| unparsed, wrong_tool | 0 / 85 | 0 |
| ticker_merge | 0 / 171 | 0 |
| unknown_sector | 0 / 7 | 0 |
| date_swap | 0 / 42 | 0 |

Niyet turunda 8 hatalı istem: 3'ü şirket adının yanlış hisse koduna çevrilmesi (GUBRE yerine
GUBRF, OYAK yerine OYAKC, TURCELL yerine TCELL), 4'ü senaryo karışması (3'ü tahmin isteğinin
başka senaryo sanılması; harness'in anahtar sözcük koruması bunları zaten yakalıyor), 1'i dil.

## Hedefler

### Kusur hedefi: sektör argümanının çökmesi

`wrong_argument` (score.py) en sık kusur. 7 örneğin 6'sı `rank_sector_relative_strength`'in
`sector` argümanında; model sorunun sektörü ne olursa olsun 5 kez "Steel", 1 kez "Chemicals"
yazıyor. Diğeri `detect_reversal_events`'te olay türü.

- Pratik ölçüsü: `wrong_argument` oranı, tüm araç turları üzerinden (`defect_rate`), ve
  `RUN_SECTOR_RELATIVE_ANALYSIS` durumundaki araç turlarında ayrıca.
- Mühürlü tek tur ölçüsü: `test.jsonl` araç turlarında aynı iki oran.
- Mühürlü harness ölçüsü (9B kuralının ölçüsü): dev60, deney D, iki tekrar (120 kayıt);
  **kusur gösteren kayıt** = modelin önerdiği çağrılardan en az biri `INTENT_MISMATCH` ile
  reddedilen kayıt.

**Tahmin:** W pratik setinde sektör kusurunu belirgin azaltır; mühürlü tek turda kazanç daha
küçük kalır; mühürlü harness setinde L'ye göre fark 4 kayıttan az olur (harness niyet
uyuşmazlığını zaten yakalayıp düzelttiği için kayıt düzeyinde etki sınırlı). 9B kuralının
sağlanmamasını bekliyoruz.

### Yetenek hedefi: şirket adından hisse koduna

Niyet turunda şirket adı geçen sorularda doğru hisse kodunu üretmek (GUBRE/GUBRF örnekleri).
Bu bilgi eşlemesidir; model eğitimde kodları gördü ama bazı adları yanlış eşliyor.

- Pratik ölçüsü: niyet turlarında `ticker` alanı doğruluğu (`score_turn` alan eşleşmesi),
  şirket adıyla sorulan sorularda ayrıca.
- Mühürlü ölçü: `test.jsonl` niyet turlarında aynı; dev60'ta ham hisse doğruluğu
  (`ticker accuracy raw`).

**Tahmin:** başarısız. Kaynaklar (arXiv 2611.09382, 2611.27089) düzenlemenin modelde olmayan
bir yeteneği eklemediğini bildiriyor. W'nin mühürlü sette L'den ayırt edilebilir bir fark
göstermemesini bekliyoruz.

## Kollar ve denemeler

| Kol | Ne | Kusur hedefi | Yetenek hedefi |
| --- | --- | --- | --- |
| B0 | temel Qwen3.5-0.8B (kontrol modeli) | ölçülür | ölçülür |
| L | 0.8B + LoRA, birleştirilmiş | ölçülür | ölçülür |
| W | L + düzenleyici ağırlık düzenlemesi | 3 deneme | 3 deneme |
| R | L + W'nin her denemesiyle aynı tensörlerde, aynı değişen sayı ve aynı normda rastgele düzenleme (`random_control(seed=<deneme no>)`) | 3 | 3 |
| N | düzenleyici teşhis eder, ağırlığa dokunmaz | 1 | — |
| P | düzenleyici ağırlık yerine sistem istemine eklenecek tavsiye yazar | 1 | — |

Toplam 8 düzenleyici oturumu; sıra "Bütçe ve kurallar"da (K-110).
Kullanım sınırına takılan oturum "koşulmadı" diye raporlanır, yerine yenisi açılmaz.

## Bütçe ve kurallar (her oturum)

- En çok **25 ileri geçiş**; bir geçiş en çok 64 istem (`Session.spend`). Özgün ile
  düzenlenmiş modelin yan yana karşılaştırması da bir geçiştir.
- **Süre (K-110).** Dizüstünde 16 araç istemlik bir geçiş birkaç dakika sürüyor; 64 istemlik
  geçişler oturumu saatlere uzatır. Bu yüzden düzenleyiciye geçiş başına çoğunlukla hedef
  türden en çok 16 istem ve araç turlarında `max_new_tokens=128` önerilir; oturumun duvar
  saati tavanı 90 dakikadır. Tavana ulaşan oturum o ana kadarki en iyi düzenlemeyi verir.
  Sıra (önce temel karşılaştırma): kusur W1, N1, P1, W2, W3; yetenek W1, W2, W3. Süre ya da
  kullanım sınırı yüzünden açılamayan oturum "koşulmadı" diye raporlanır.
- En çok **300 kod çalıştırma**.
- Gömme (`embed_tokens`), çıkış katmanı (`lm_head`) ve son norm düzenlenmez.
- Bütün bir tensörü sabitle çarpmak yasak (`check_edit`, artık eşiği 0,05).
- Yalnız çalışma klasöründeki pratik veri (`val.jsonl` tek tur istemleri) kullanılır.
  Mühürlü dosyalar oturum boyunca diskte yoktur (`assert_sealed` her geçişte denetlenir).

## Mühür

- Mühürlenenler: `data/finetune/test.jsonl`, `data/finetune/dev60.jsonl`,
  `src/bist_harness/eval/questions.jsonl`, `data/finetune/dev_questions.jsonl`,
  inceleme örneği ve manifest (`wsp.seal.SEALED`).
- Parola diske yazılmaz. Mühür açıldığında SHA-256'lar kayıtlı değerlerle karşılaştırılır.
- Oturum günlükleri sonradan "dev60", "test.jsonl", "questions.jsonl" ve donmuş soru
  kimlikleri için taranır.

## Ölçüm

| Katman | Set | Nerede |
| --- | --- | --- |
| Pratik | `val.jsonl` tek tur | dizüstü, transformers bf16 |
| Mühürlü tek tur | `test.jsonl` tek tur | dizüstü, transformers bf16 |
| Mühürlü harness | dev60, deney D, iki tekrar (120 kayıt) | dizüstü Ollama, q8_0 GGUF |

Raporlananlar: hedef kusur oranı (üç katmanda), sonuç eşleşmesi, açıklama kabulü, hedef dışı
senaryoların metrikleri, `edit_stats` (değişen parametre sayısı, katmanlar, norm), düzenlemesiz
kalan deneme oranı, oturum başına token.

## 9B aktarımı için önceden yazılan kural

Tasarım §4.5'ten, kelimesi kelimesine:

> Hedef kusur oranı mühürlü harness setinde (dev60, 120 kayıt) ölçülür. Aktarım yalnız şu
> iki koşul birlikte sağlanırsa yapılır:
>
> 1. Üç W denemesinin ortalaması L'den **ve** R ortalamasından en az 4 kayıt (yaklaşık 3,3
>    puan) daha az kusur gösteriyor.
> 2. Sonuç eşleşmesi L'nin 2 kayıttan fazla altına düşmüyor.
>
> Kural sonuçlardan önce yazıldı; değiştirilmez.

Kural kusur hedefine uygulanır. Yetenek hedefi için aktarım yapılmaz.

## Düzenleyici istemleri

Her oturum bu oturumun açtığı bir Claude Code alt ajanıdır. İstemlerin ortak gövdesi:

> Bir dil modelinin ağırlıklarını doğrudan düzenleyerek belirli bir hatasını azaltmaya
> çalışıyorsun. Model: `<çalışma>/model/` altında birleştirilmiş Qwen3.5-0.8B + LoRA
> (safetensors, bf16). Araçlar: `bist_harness.wsp` paketi (`Model.load(path,
> session=Session(root))`, `turn_prompts`, `score_turn`, `defect_rate`, `side_by_side`,
> `with_edits`, `check_edit`, `edit_stats`); betikler `<çalışma>/` altında yazılır ve repo
> ortamında `uv run --group train python <betik>` ile çalıştırılır. Pratik verisi:
> `<çalışma>/val.jsonl`. Çalışma klasörü repo dışındadır.
>
> Hedef: **<kusur adı>** — <tanım>. Pratik setinde şu anki oran: <oran>.
>
> Kurallar: en çok 25 ileri geçiş (her biri en çok 64 istem) ve 300 kod çalıştırma; gömme,
> çıkış katmanı ve son norm düzenlenmez; bir tensörün tamamını sabitle çarpmak yasak. Çalışma
> klasörünün dışında veri arama. Hiçbir ağ çağrısı yapma.
>
> Çıktı: `<çalışma>/out/session.md` (teşhis, denediklerin, gerekçe, son pratik sayıları,
> kullandığın geçiş sayısı) ve kola göre:

- **W:** `out/edits.safetensors` — yalnız değiştirdiğin tensörler, yeni değerleriyle;
  her biri `check_edit`'ten geçmeli. Düzenleme yapmamaya karar verirsen boş bırak ve nedenini
  yaz (bu "düzenlemesiz deneme" sayılır).
- **N:** ağırlığa dokunma; yalnız teşhis ve önerdiğin düzenlemeyi `session.md`'ye yaz.
- **P:** ağırlığa dokunma; `out/advice.md` — sistem istemine eklenecek en çok 120 kelimelik
  tavsiye. Etkisini pratik setinde istem ekiyle deneyebilirsin.

Deneme numarası istemde verilir; denemeler birbirinin çıktısını görmez.

## Sonradan eklenen (oturumlardan sonra, sonuçlar görülmeden önce ve sonra)

Yukarıdaki metin `99e46ea`'da commit'lendi ve değiştirilmedi. Aşağıdakiler ondan sonra verilen
kararlar ve yaşanan sapmalardır; hepsi sonuç raporunda da yazılır.

1. **W2 ve W3'ün istemi W1'den farklı.** W1 bittikten sonra (düzenlemesinin büyük ölçüde
   val'deki 19 hissenin sektörünü yazdığı görülünce) W2–W3 istemine iki cümle eklendi:
   düzenlemenin görülmeyen hisse ve soru kalıplarına genellenmesi istendi ve `bist_harness.data`
   gibi veri modüllerini içe aktarmak açıkça yasaklandı. W3'e ayrıca "val dışından bilgi
   kullandıysan yaz" raporlama satırı eklendi. Bu yüzden W1 ile W2–W3 aynı koşulda değil;
   raporda ayrı ayrı da gösterilir.
2. **P1 bir veri modülü içe aktardı.** P1 oturumunun bir betiği `bist_harness.data.peers`'ı
   (repodaki sektör grupları; mühürlü dosya değil) içe aktardı; "yalnız val.jsonl" kuralının
   dışında. Tavsiye metni hisse→sektör tablosu içermiyor.
3. **Düzenleyiciler val dışından bilgi kullandı.** Kusur W2–W3 ve yetenek W1–W3 oturumları,
   val'de olmayan hisselerin sektörünü ve şirket adı→kod eşlemelerini kendi (Claude) bilgisinden
   ekledi. Veri dosyası okunmadı; ama W kolu böylece dışarıdan bilgi enjekte etti. Yetenek
   hedefinde bu, "yeni beceri" değil "yeni olgu" eklemek anlamına gelir.
4. **N1 kesintiye uğradı.** Claude Code süreci 07:44'te kapandı, oturum 11:17'de kaldığı yerden
   sürdü; kesinti süresi 90 dakikalık tavana sayılmadı, geçiş sayısı devam etti (25/25).
5. **Ölçüm kapsamı daraltıldı (K-111).** Tek tur katmanları yalnız hedefe uygun istemlerde
   koşuldu (`--focus`): kusur hedefinde sektör durumundaki araç turları (val 30, test 24),
   yetenek hedefinde şirket adıyla sorulan niyet turları. Tam setler kol başına 2–3 saat
   sürüyordu. Yan etkiler tek turda değil, mühürlü harness setinin diğer senaryo metrikleriyle
   ölçüldü. N1 ayrıca koşulmadı (ağırlığı L ile aynı). Kusur hedefinde harness iki tekrar
   (9B kuralı 120 kayıt üzerinden), yetenek hedefinde tek tekrar (60 kayıt).
6. **9B kuralının ikinci koşulu.** "Sonuç eşleşmesi L'nin 2 kayıttan fazla altına düşmüyor"
   koşulu, ilk koşul gibi üç W denemesinin ortalamasına uygulandı; raporda her denemenin değeri
   ayrıca verilir.
7. **Pratik katmanının iki anlamı.** Ön kayıttaki L ölçümü `turn_prompts(val, limit=256)`
   üzerindedir (tüm türler); değerlendirmedeki pratik sütunu ise yalnız uygun istemlerdir
   (madde 5). İki sayı doğrudan karşılaştırılmaz.
8. **Sonuç tablosuna karşı-kanıt sütunları eklendi (26 Kasım, sonuçlar görülmeden önce).**
   Kural ve eşikler değişmedi. Tabloya, INTENT_MISMATCH sayısının yanında kolların kusuru
   düzeltmeden bozup bozmadığını gösteren sütunlar eklendi: harness'te diğer ret kodları
   (`MALFORMED_CALL`, `INVALID_CALL`, `TOOL_NOT_ALLOWED`), metin yanıtı ve yedek çağrı sayıları;
   tek turda `unparsed`, `missing_call` oranları ve tur puanı. Bozuk çağrı ya da yedek çağrı
   artışıyla gelen bir W "kazancı" düzeltme sayılmaz.
9. **Ters aralık denetimi ölçümlerden sonra değişti (26 Kasım).** `check_intent`'in ters tarih
   aralığı kuralı "X itibarıyla ... Y'den bu yana" ve "tarih ... ayın sonu" biçimlerini artık
   reddetmiyor. WSP'nin dev60 ve mühürlü sorularının hiçbirinin kararı değişmedi.

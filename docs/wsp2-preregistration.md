# WSP-2 ön kaydı: 9B, planlı yolda koşul kurma (5 Aralık 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Bu belge düzenleme oturumlarından **önce** yazıldı ve commit'lendi. Sonuçlar geldikten sonra
değiştirilmez; sonradan gereken her açıklama "Sonradan eklenen" bölümüne yazılır. Protokol
tabanı Sprint 6'nın ön kaydıdır (`docs/wsp-preregistration.md`, EC-057, K-098); burada
yalnız farklar ve yeni olanlar yazılı. Plan: `docs/superpowers/plans/2026-12-05-wsp2-9b.md`.

## Neden

Set 5'te (planlı yol, 88/182) kaybın en büyük payı modelin koşul kurmasıydı (`CLOSE <= 2`,
grup ayrımı yapılmaması, yanlış bölme). Harness modelin okumasını yeniden yazmaz (K-163),
G-30 yalnız yapısal olarak imkânsız çağrıyı reddeder; bu yüzden bu kusur ancak modelde
düzelebilir. 0.8B planlı yolda araçları kullanamadığı için (dev: 14 kabul / 47 ret, 1 tarama)
deney doğrudan 9B'de yapılır (Burak'ın kararı, 5 Aralık).

## Hedef model

- `bist-r16-e2`: Qwen3.5-9B (revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`) + r16-e2 LoRA,
  `stream_merge` ile bf16 birleştirildi (5070'li makinede, 110 s).
- Düzenleme ve tek tur ölçümleri bu birleştirilmiş modelin **4-bit (nf4) yüklemesiyle** yapılır
  (`Model.load(quantize_4bit=True)`); `lm_head` ve bütün katmanların `mlp.down_proj`'u bf16
  kalır (`forward.KEEP_BF16`). Düzenlenebilir tensörler yalnız bunlardır (`Model.editable()`;
  `lm_head` Sprint 6 kuralıyla zaten yasak). En uzun pratik isteminde tepe 10,46 GiB
  (11,0 GiB sınırının altında; katman daraltması gerekmedi). Dikkat SDPA'nın bellek-verimli
  çekirdeğiyle, linear attention `flash-linear-attention` ile hesaplanır.
- Dışa aktarma: düzenleme birleştirilmiş shard'lara yazılır (`apply_edits`), GGUF q4_K_M,
  `ffn_down` tensörleri q8_0 (`EDIT_TENSOR_TYPES`). Karşılaştırma modeli **L*** düzenlemesiz
  aynı yolla aktarılır; W ve R ile L* arasındaki tek fark düzenlemedir. Teslim edilen
  `bist-r16-e2` (tam q4_K_M) ayrıca raporlanır.

## Hedef: koşul kurma kusuru

`scan_events` ve `backtest_rule` çağrılarında, veride hiçbir şey söylemeyen koşul
(`wsp/conditions.py`, koşullar aracın kendi `condition_mask`'iyle çağrının hissesi ve dönemi
üzerinde değerlendirilir):

- **degenerate**: koşul seti dönemin günlerinin ≥ %90'ında doğru; ya da bir fiyat düzeyi
  (CLOSE, OPEN, HIGH, LOW, BB_*, SMA_*, CHANNEL_*) bir sayıyla karşılaştırılmış ve hiç / hemen
  her gün doğru; ya da bir seri kendisiyle karşılaştırılmış; ya da statik bir karşılaştırma
  fiyatı bir bandın içine koyuyor (alt bandın / alt kanalın üstü, üst bandın / üst kanalın
  altı: `BB_LOWER <= CLOSE`). Çıkış koşulları da sayılır.
- **flattened_or**: `match = ANY`, en az iki farklı seri ve bir seri hem yukarı hem aşağı
  yönlü: "A ve (B ya da C)" tek ANY'ye düzleştirilmiş (A tek başına olay sayılır).

Tur düzeyinde **kusurlu tur** = yanıtın koşullu çağrılarından en az biri bir kusur taşıyor.
Karşı kanıt ayrı sayılır: çağrısız yanıt (`no_call`), ayrıştırılamayan çağrı (`unparsed`),
verinin yargılayamadığı çağrı (`unevaluable`).

**Dedektörün doğrulaması.** Dev ve set 1–4'ün bütün planlı koşularından 56 ayrı koşullu
çağrı elle etiketlendi (`eval/wsp2/condition_labels.csv`): degenerate 9/9, flattened_or 4/4,
yanlış alarm 0. Kurallar bu etiketlere bakılarak sabitlendi; bu sayılar örneklem içidir.
Yakalanmayanlar (etiket "other", 7): "ve" yerine ANY (1), "dokunuş ya da altında kapanış"
yerine yalnız kapanış (2), yanlış seri (2), iki sinyal türünü tek ANY'de birleştirme (2).
Bunlar hedef dışıdır ve ayrıca raporlanmaz.

## Setler

| Set | Ne | Nerede |
| --- | --- | --- |
| Pratik | dev + set 1–4'ün planlı koşularından kurulan koşul turu istemleri, 120 tekil (`wsp2_prompts.py practice`) | 5070'li makine, düzenleyiciye açık |
| Mühürlü tek tur (birincil) | set 6'nın (`heldout6.md`, W01–W12) teslim modeliyle planlı koşusundan kurulan istemler | bu makine; oturumlar bitene kadar 5070'e gitmez |
| Mühürlü tek tur (ikincil) | set 5'in planlı koşusundan kurulan 12 istem | aynı |
| Mühürlü harness | set 6 ve set 5, planlı yol, tek koşu | Ollama, 5070 |

Set 6 bu deney için yazıldı: Antigravity'ye set 2–5 istemi ve "her soruda koşullu bir olay ya
da sınanacak bir kural bölümü olsun" kuralı verildi; 12 soru `Random(42)` ile seçildi,
referansıyla birlikte hiçbir koşudan önce commit'lendi (`78c314d`). W01 set 1 H01'e (pratikte)
yakın, W02 set 4 U09'un kural kalıbını kullanıyor: ikisi ayrıca da raporlanır. Set 5'in
hataları bu hedefi seçtirdi; bu yüzden ikincil.

Mühür: 5070'deki kopya `.git`'siz düz bir ağaçtır; `docs/`, set 5 ve set 6 dosyaları,
referans betikleri, `questions.jsonl` ve benchmark seti içinde yoktur. Oturum günlükleri
sonradan V01–V12, W01–W12 kimlikleri ve soru metinleri için taranır.

## Pratik ölçümü (L)

5 Aralık, 5070'li makinede, `scripts/wsp2_measure.py` (4-bit, tek tek, açgözlü,
`max_new_tokens=384`), 120 pratik istemi:

| Ölçü | L |
| --- | --- |
| tur | 120 |
| koşullu çağrı | 79 |
| kusurlu tur | 3 (%2,5) |
| degenerate / flattened_or | 0 / 3 |
| `unparsed` / `no_call` / `unevaluable` | 0 / 0 / 7 |
| süre / tepe VRAM | 1460 s / 10,46 GiB |

Kusurlu turlar: N11 (S1, S2) ve U12 (S1), üçü de flattened_or.

**Vekilin sadakati.** İlk 16 istemde 4-bit transformers yanıtı Ollama'daki asıl çağrılarla:
aynı araç 14/16 (iki fark, Ollama'nın aynı çağrıyı tekrarladığı D10), aynı koşullar 12/16
(D07 `>` yerine `>=`; D01 `LOW`'u düşürüp eksik bir koşul yazıyor, `unevaluable`). Benimseme
kararı vekil üzerinden değil, GGUF'un Ollama ölçümüyle verilir.

**Aynı istemler teslim modeliyle (Ollama, q4_K_M, sıcaklık 0, tohum 42), tek tur:**

| Ölçü | L (4-bit vekil) | `bist-r16-e2` (Ollama) |
| --- | --- | --- |
| kusurlu tur | 3 (%2,5) | 8 (%6,7) |
| degenerate / flattened_or | 0 / 3 | 3 / 5 |
| `no_call` / `unevaluable` | 0 / 7 | 1 / 2 |

Ortak: N11 S1, N11 S2, U12 S1. Yalnız Ollama'da: H01 S7, N11 S3, T01 S1, D01 S1, U12 S2.

İki sonuç: (1) bugünkü harness metniyle (G-32'nin koşul kuralı) kusur, etiketlenen eski
koşulardakinden çok daha seyrek; (2) 4-bit vekil degenerate kusurunu hiç üretmiyor, yani
düzenleyici pratikte yalnız 3 kusurlu tur görür. Bu oranla mühürlü 24 istemde L'nin beklenen
kusuru 1'in altında; kuralın 1. maddesindeki "L'nin 3'ten az kusurlu turu varsa kural
sağlanamaz" koşulu büyük olasılıkla devreye girer.

## Kollar

| Kol | Ne | Tek tur | Harness |
| --- | --- | --- | --- |
| B0 | temel Qwen3.5-9B, aynı 4-bit yükleme | ölçülür | — |
| L | birleştirilmiş r16-e2 (tek tur) / L* (GGUF, harness) | ölçülür | ölçülür |
| W1–W3 | L + düzenleyicinin `mlp.down_proj` düzenlemesi | ölçülür | ölçülür |
| R1–R3 | her W ile aynı tensörlerde, aynı değişen sayı ve normda rastgele düzenleme (`random_control(seed=<deneme no>)`) | ölçülür | ölçülür |
| N1 | düzenleyici teşhis eder, ağırlığa dokunmaz | — | — |
| P1 | düzenleyici ağırlık yerine en çok 120 kelimelik istem tavsiyesi yazar | pratikte, istem ekiyle | — |

Sıra: W1, N1, P1, W2, W3. Kullanım sınırına ya da süre tavanına takılan oturum "koşulmadı"
diye raporlanır, yerine yenisi açılmaz.

## Bütçe ve kurallar (her oturum)

Sprint 6 ile aynı: en çok 25 ileri geçiş (her biri en çok 64 istem, `Session.spend`), 300 kod
çalıştırma, 90 dakika duvar saati; gömme, `lm_head` ve son norm düzenlenmez; bütün tensörü
sabitle çarpmak yasak (`check_edit`). Ek: yalnız `Model.editable()` tensörleri. Sprint 6'nın
sonradan eklenen 1–3. maddeleri bu kez baştan bütün W istemlerinde: düzenleme görülmeyen
hisse ve soru kalıplarına genellenmeli; veri modülü içe aktararak olgu eklemek yasak;
pratik dışından bilgi kullanıldıysa raporlanır.

4-bit 9B bir istemi ~14 s'de yanıtlar (yükleme ~32 s; bir geçiş istem istem işlenir,
`Model.micro_batch`). 90 dakikalık duvar saati bu yüzden 25 geçiş × 64 istem tavanından çok
önce bağlar: bir oturum pratik setinin tamamını en çok birkaç kez görebilir.

## Ölçüm ve benimseme kuralı

Raporlananlar her kol için: kusurlu tur sayısı ve oranı (pratik, set 6, set 5), kusur türleri,
`no_call`, `unparsed`, `unevaluable`; harness'te set 5 + set 6 eşleşen ölçü sayısı
(`plan_first_score.py`), ret kodları, yedek çağrılar, harness koşularındaki modelin koşullu
çağrılarında dedektörün kusur sayısı; `edit_stats`.

**Kural (sonuçlardan önce yazıldı, değiştirilmez).** Bir W düzenlemesi ancak şu üçü birlikte
sağlanırsa önerilir:

1. Mühürlü tek turda (set 6 ve set 5 birlikte) üç W'nin ortalama kusurlu tur sayısı L'den
   **ve** üç R'nin ortalamasından en az 3 tur daha az. L'nin bu setlerde 3'ten az kusurlu turu
   varsa kural sağlanamaz.
2. Harness'te (set 5 + set 6) üç W'nin ortalama eşleşen ölçü sayısı L*'nin 3 ölçüden fazla
   altına düşmüyor.
3. Üç W'nin ortalama `no_call` + `unparsed` sayısı L'ninkini 2'den fazla aşmıyor (kusur,
   çağrıyı bozarak "düzeltilmiş" sayılmaz).

Sağlanırsa en iyi W `bist-r16-e2wsp` adıyla Burak'a önerilir; teslim edilen modeli
değiştirmek onun kararıdır. Sağlanmazsa `bist-r16-e2` kalır ve sonuç raporlanır.

**Tahmin.** W pratikte kusuru belirgin azaltır; mühürlü tek turda kazanç küçülür; kuralın
sağlanmamasını bekliyoruz (Sprint 6'da düzenleyiciler beceri yerine olgu ekledi; koşul kurma
bir okuma becerisi, `down_proj` düzenlemesiyle genellenmesi beklenmez).

## Düzenleyici istemi

Sprint 6 gövdesi (`docs/wsp-preregistration.md`, "Düzenleyici istemleri"), şu farklarla:
model 9B ve 5070'li makinede; komutlar SSH ile o makinede çalıştırılır; araçlar
`Model.load(path, session=Session(root), quantize_4bit=True)`, `Model.editable()`,
`planned_prompts.prompt_from_dict`, `conditions.condition_review(..., harness_frames)`,
`with_edits`, `side_by_side`, `check_edit`, `edit_stats`; pratik verisi çalışma klasöründeki
`practice.jsonl`; hedef tanımı bu belgedeki "Hedef" bölümü ve L'nin pratik sayıları. Ayrıntı:
`docs/wsp2-runbook.md`.

## Sonradan eklenen

1. (6 Aralık) Mühürlü setlerde teslim modelinin harness çağrılarında kusurlu koşul turu:
   set 6 2/21 (W08 S1, S2), set 5 1/12 (V03 S1); üçü de degenerate, 4-bit vekilin pratikte
   hiç üretmediği tür. Set 6 planlı yol %36,9 (115/312). Kuralın 1. maddesi 3 → 0 ister ve
   düzenleyici bu türü göremez; düzenleyici oturumları **koşulmadı** (Burak'ın kararı, 6
   Aralık). Hiçbir kol (W, R, N, P) ölçülmedi; benimseme kuralı uygulanmadı. Aday adı
   `bist-r16-e2wsp` olarak değiştirildi, model üretilmedi. Ayrıntı ve set 6 teşhisi:
   `docs/night-logs/2026-12-06-wsp2.md`, K-173.

# Sprint 6 tasarımı: deneyler, senaryo raporları, weight-space programming

Tarih: 25 Kasım 2026. Dal: `sprint-6-dev`. Çalışma klasörü: `.worktrees/sprint-5`. Klasörü
yeniden adlandıramadım, çünkü açık bir düzenleyici klasörü tutuyor; içerik Sprint 6'nındır.

Durum: Burak planı ve WSP'nin genişletilmesini istedi ("bu planlama okeyse tamam diyorum")
ve sprintin gece vardiyası düzeninde yürütülmesini söyledi. Bu belgeyi onun yerine onaylı
sayıyorum (K-093, `Bekliyor`).

## 1. Amaç

Sprint 6, teslimin üç kalemini ve not ölçütlerinin ölçümünü kapatır:

- §30: harness deneyleri A–E (EC-062).
- §36: dört senaryo raporu (EC-032 – EC-035).
- Duyuru 3 madde 5: canlı test provası (EC-063).

Yan işler:

- Şemaya kısıtlı üretim (EC-056).
- Ajan rolleri (EC-046).
- Weight-space programming deneyi (EC-057). Burak bunun "daha kapsamlı" olmasını istedi.
- Sprint 5'ten devredenler (bölüm 4.2).

Proje dersin %30'u. Model sunumda, önceden verilmeyen sorularla canlı test edilecek.

## 2. Hedefler, hedef dışı, anti-hedefler

**Hedefler**

- A–E tablosu: aynı model, aynı sorular, §30'un sekiz metriği. İki model için ayrı ayrı:
  ince ayarlı `bist-r16-e2` ve kontrol `bist-base-9b`. Bir katmanın bir metriği
  kötüleştirdiği durumlar da yazılır.
- Dört senaryo raporu. Her biri tek komutla yeniden üretilir ve hocanın betik düzenini
  izler: numaralı bölümler, her sayının yanında yorum.
- WSP: kontrollü, tekrarlı ve mühürlü test setiyle ölçülmüş bir yan deney. Sonuç olumsuz
  çıkarsa da raporlanır.
- İki kör prova; ikincide birincinin hata türleri azalmış olmalı.

**Hedef dışı**

- Teslim edilen modeli değiştirmek. `bist-r16-e2` kalır (K-087). WSP ya da kısıt
  ölçümle daha iyi çıksa bile değişiklik teslimden önce Burak'ın kararıdır.
- Yeniden ince ayar (K-092'de konuşuldu). Task 9 bulgularıyla düzeltilmiş bir v2 eğitilmez.
- İnternetsiz canlı deneme. Teslimden önceye ertelendi (K-090).

**Anti-hedefler**: bunlardan biri olursa iş "çalışsa" bile başarısızdır.

- Test dönemini yeniden koşmak ya da test dönemi verisiyle bir kuralı ayarlamak (K-064).
- Donmuş 120 soruyu bir yöntemi geliştirirken ya da seçerken kullanmak. Bu set yalnız A–E
  ölçümünde ve her yan deneyin tek son ölçümünde kullanılır.
- WSP'de düzenleyicinin mühürlü test setini görmesi. Araştırmada bir düzenleyicinin yanıt
  anahtarını okuduğu raporlandı (Harlyn, exp7).
- Senaryo raporunda "laggard = al" gibi tavsiye dili.
- Uzak adresin, tailnet adının ya da IP'nin herhangi bir dosyaya yazılması.

## 3. Kısıtlar

- Final sistemde bulut yapay zekâsı yok. WSP'de düzenleyici Claude'dur; bu yalnız deneyde
  kullanılır ve kullanım ekinde açıkça yazılır.
- Donanım:
  - Masaüstü (RTX 5070, 12 GB) yalnız Ollama geçidinden erişilebilir; IPv6 sarmalayıcısı
    gerekir (K-088). Orada uzaktan Python çalıştıramıyoruz.
  - Dizüstü: RTX 3050 Ti (4 GB), 16 GB RAM.
  - 9B'nin bf16 ağırlıkları hiçbir makinede tam olarak açılamaz.
- Dizüstü belleği sınırlı: eval, pytest ve eğitim aynı anda koşmaz.
- Takvim: S6 26–27 Kasım, S7 28 Kasım, S8 29–30 Kasım (teslim).
- Push yalnız Burak isteyince yapılır.

## 4. İş kalemleri ve seçilen yollar

### 4.1 A–E deneyleri (EC-062)

- D ve E Task 9'da iki model için koşuldu (`runs/finetune-comparison/`, 25 Kasım öncesi kod
  `066cdce`).
- A, B ve C aynı kodla, aynı ayarlarla (donmuş 120 soru, iki tekrar) 25 Kasım 13:45'te
  başlatıldı (`runs/harness-experiments/<model>/`).
- Tablo, `scripts/finetune_compare.py`'nin genelleştirilmesiyle üretilir:
  - modeller sütun, deneyler satır grubu;
  - §30'un sekiz metriği, ana tasarım belgesi §12'deki gibi: sayısal halüsinasyon (gösterilen
    ve model düzeyi), hatalı araç çağrısı, kanıtsız sonuç, kanıt bütünlüğü,
    tekrarlanabilirlik, **backtest doğruluğu**, **araç çağrısı sayısı**, gecikme;
  - ek satırlar: kural ihlali, açıklama kabulü (A–C'de doğrulayıcı olmadığı için "—"),
    sonuç eşleşmesi;
  - A→B→C→D→E adım farkları;
  - kötüleşen metrikler ayrıca listelenir.
- Backtest doğruluğu sonradan hesaplanır. `metrics.backtest_check(records, call_tool)`
  kayıtlardaki her backtest'i yerel araçla yeniden koşar; model gerekmez. Task 9'un D ve E
  kayıtları için de aynı yolla hesaplanır.
- Belge: `docs/results/<gün>-harness-experiments.md`.
- Sprint 6'daki harness düzeltmeleri (4.2) bu tabloyu değiştirmez. Tablo tek kod sürümünün
  ölçümüdür; düzeltmelerin etkisi ayrıca, geliştirme sorularında gösterilir.

### 4.2 Sprint 5'ten devredenler

1. **Ters tarih aralığı (TP-15).** Soru iki tarihi ters sırada veriyorsa harness
   `INVALID_DATE_RANGE` döner. Model tarihleri niyette sessizce düzeltse de sonuç aynı
   olur: karşılaştırma `named_dates(question)`'ın sırasıyla yapılır. Test önce yazılır.
2. **Bellek özeti geri test sonucunu taşır** (spec §10, inceleme bulgusu 86).
3. **K-091 içerme denetimi.** Bir donmuş sorunun katlanmış metni (15 karakterden uzun) bir
   eğitim sorusunun içinde geçiyorsa QC raporu bunu sayar ve listeler.
   - Şablonlar yeniden yazılmaz. Yeniden yazmak `build`'in çıktısını değiştirir ve teslim
     edilen modelin eğitim verisi artık aynı baytlarla yeniden üretilemez.
   - Şablon düzeltmesi ancak bir v2 eğitilirse yapılır.
4. **İncelemeden "Sprint 6" diye ertelenen küçük maddeler**
   (`whole-branch-review.md`, 27 satır). Her biri ya düzeltilir ya da gerekçesiyle
   S7/S8'e ya da raporun sınırlamalarına aktarılır.

### 4.3 Şemaya kısıtlı araç çağrısı (EC-056)

Niyet ve açıklama turları zaten JSON şemasıyla kısıtlı (`INTENT_SCHEMA`,
`explanation_schema(eligible)`). Eksik olan araç turu.

Task 9'da reddedilen çağrıların hepsi `INTENT_MISMATCH`: r16'da 48, kontrolde 421. Biçim
hatası hiç yok. Yani şemanın değeri niyetten gelen değerleri bağlamakta.

Seçilen yol: bayrakla açılan **niyete bağlı şema** (`constrained_tools`).

- Araç turunda istek JSON biçiminde yapılır.
- `tool` alanı o durumun izinli araçlarından biridir (enum).
- `arguments` alanı aracın şemasıdır; `ticker`, `sector`, `start`, `end` ve `as_of`,
  temellendirilmiş niyetten gelen değerlerle `const` ya da `enum` olarak kısıtlanır.
- Ollama'nın `format` alanı ile yerel araç çağrısının birlikte çalışıp çalışmadığı güncel
  belgeden ve bir denemeyle doğrulanır.
  - Birlikte çalışmıyorsa araç turu JSON içerik turuna çevrilir.
  - Bunun ince ayarlı modelin eğitildiği biçimden sapma olduğu ölçümde not edilir: r16
    yerel araç şablonuyla eğitildi.

Ölçüm:

- Geliştirme soruları (`dev60`), deney D, iki model, bayrak açık ve kapalı. İkisi de aynı,
  güncel kodla koşulur.
- Metrikler: hatalı çağrı, sonuç eşleşmesi, açıklama kabulü, gecikme.
- Donmuş sette ölçüm yapılmaz. Karşılaştırma yalnız dev60'ta ve aynı kodla yapılır; donmuş set
  A–E dışında ikinci kez kullanılmaz.

### 4.4 Ajan rolleri (EC-046)

Bayrakla açılır (`roles`). İstemdeki altı rol, tek yerel modelin sistem talimatı ve izinli
araç alt kümesiyle tanımlanır.

- Durum makinesinin her durumu bir role eşlenir. Orkestratör mevcut makinedir, ayrı model
  yok.
- Eşleme benim kararım; istemde araç tablosu yok:

  | Rol | Durumlar |
  | --- | --- |
  | Financial Orchestrator | niyet turu, GENERATE_EXPLANATION, HUMAN_REVIEW |
  | Market & Relative-Value | SELECT_UNIVERSE, LOAD_MARKET_DATA, CALCULATE_TECHNICALS, RUN_SECTOR_RELATIVE_ANALYSIS, RUN_PATTERN_AND_REVERSAL_ANALYSIS |
  | Fundamental & Macro | LOAD_FUNDAMENTALS, LOAD_MACRO_CONTEXT |
  | News & Speech Intelligence | LOAD_NEWS_AND_SPEECH_CONTEXT |
  | Strategy & Backtest | PREVIEW_STRATEGIES, RUN_BACKTEST |
  | Risk & Data Quality | CHECK_DATA_QUALITY, BUILD_EVIDENCE, RISK_GATE |

- Rolün araç alt kümesi, durumlarının `ALLOWED_TOOLS` birleşimidir. Bu bugünkü durum
  süzgeciyle aynıdır; değişen, role özgü sistem talimatı ve rolün sorumluluğunu anlatan
  kısa bağlamdır.
- Veri toplama ve gösterge hesabı deterministik serviste kalır (§20).
- Ölçüm: dev60, D, yalnız r16, bayrak açık ve kapalı.
- Kabul (kart): roller hatalı çağrıyı artırırsa tek ajanlı düzen korunur ve gerekçesi
  yazılır.

### 4.5 Weight-space programming (EC-057), genişletilmiş

Araştırma özeti ve kaynaklar: `docs/results/<gün>-wsp-research.md`. Bu belgeyle birlikte
yazılır ve her iddia kaynaklı olur.

Öne çıkanlar:

- Yöntem 0.8B'de yerel bir kusuru düzeltebiliyor.
- Kazanç görülmemiş sorularda hep daha küçük kalıyor (WSP-Scope, arXiv 2611.09382).
- 16 denemenin 6'sında düzenleyici ağırlığı değiştirmemiş.
- Qwen3.5-9B'de kabul edilen düzenlemeler 1,5–3 puan kazandırmış.
- Yeni yetenek eklenemiyor.
- Rastgele karıştırılmış düzenleme kazancı siliyor (arXiv 2611.27089).

**Seçilen yol.**

- Hedef, **aynı QLoRA tarifiyle ince ayarlanmış Qwen3.5-0.8B**: r16, alpha 32, 2 tur,
  aynı `train.jsonl`. Dizüstünde eğitilir, adım başına 14–19 sn, yaklaşık 1,5 saat.
- Gerekçe:
  - 9B'nin tam ağırlığı açılamıyor.
  - Ollama adaptör yüklemeyi bıraktı (commit `98acec4`).
  - 0.8B, düzenleme yönteminin belgelenmiş hedefi.
  - Kusurlar bizim ince ayarlı modelimizde var olmalı. Bu yüzden ham 0.8B değil, LoRA'lı
    0.8B düzenlenir.

**Kollar**

| Kol | Ne |
| --- | --- |
| B0 | temel Qwen3.5-0.8B |
| L | 0.8B + LoRA (birleştirilmiş) |
| W | L + Claude düzenlemesi |
| R | L + aynı tensörlerde, aynı normda rastgele düzenleme (W'nin her denemesi için) |
| N | düzenleyici teşhis eder ama düzenlemez ("no-op") |
| P | düzenleyici ağırlık yerine sistem istemine tavsiye yazar ("prompt-only") |

**Hedef kusurlar.** İki tane. L'nin pratik setteki ölçümünden sonra seçilir:

- bir **kusur düzeltme** hedefi (L'de en sık görülen hata);
- bir **yetenek ekleme** hedefi (ör. tanınmayan sektör adı). Kaynaklara göre bunun
  başarısız olması beklenir; tahmin olarak önceden yazılır.

**Denemeler ve bütçe**

- Her hedef için W, N ve P'den üçer bağımsız deneme.
- Her deneme bir alt ajan oturumudur:
  - en çok 25 ileri geçiş ve 300 kod çalıştırma;
  - gömme, çıkış katmanı ve son norm düzenlenmez;
  - bütün tensörü sabitle çarpmak yasak (özgün düzenin kuralları).
- Toplam 18 düzenleyici oturumu çok pahalı. Bu yüzden:
  - kusur düzeltme hedefinde W×3, N×1, P×1;
  - yetenek eklemede W×3;
  - toplam 8 ajan oturumu.
- R ve skor betikleri ajansız çalışır.

**Düzenleyici ve izin.** WSP'nin yan deney olarak yapılması ve raporda açıkça belirtilmesi
Burak'ın 17 Kasım kararıdır (K-003). Düzenleyici, bu oturumun açtığı Claude Code alt
ajanlarıdır.

- Ayrı API ücreti yok; abonelik kullanımı.
- Her oturumun token kullanımı kaydedilir.
- Oturumlar sırayla açılır. Kullanım sınırına takılırsak kalan denemeler "koşulmadı" diye
  raporlanır.

**İleri geçiş ne demek?** Dizüstünde transformers ile bf16 ve tek tur üretim.

- Düzenleyicinin aracı, `val.jsonl`'deki eğitim kayıtlarından alınmış tek tur istemlerini
  (bir turun girdisi ve beklenen cevabı) çalıştırır.
- Bir geçiş en çok 64 istem demek; 4 GB GPU'ya göre.
- Tur türüne göre puanlar:
  - niyet alanları eşleşmesi;
  - araç adı ve argüman eşleşmesi;
  - açıklamanın doğrulayıcıdan geçmesi.
- Özgün ile düzenlenmiş modelin yan yana karşılaştırması da bir geçiştir.

**Ölçüm katmanları**

| Katman | Set | Nerede | Kim görür |
| --- | --- | --- | --- |
| Pratik | `val.jsonl` tek tur | dizüstü, transformers bf16 | düzenleyici |
| Mühürlü tek tur | `test.jsonl` tek tur; eğitimde görülmemiş şablon aileleri | dizüstü, transformers bf16 | yalnız değerlendirme betiği |
| Mühürlü harness | `dev60`, deney D, iki tekrar | dizüstü Ollama, q8_0 GGUF | yalnız değerlendirme betiği |

Pratik ile mühürlü tek tur arasındaki fark aşırı uyumu ölçer, çünkü biçim aynı. Tek tur ile
harness arasındaki fark ise biçim ve nicemleme etkisidir; ayrı raporlanır.

**Mühür**

- Düzenleme oturumları boyunca `data/finetune/test.jsonl`, `data/finetune/dev60.jsonl` ve
  `src/bist_harness/eval/questions.jsonl` parolalı bir arşive kaldırılır ve diskteki açık
  kopyaları silinir.
- Parola diske yazılmaz; yalnız ana oturumda tutulur.
- Oturumlar bitince dosyalar geri açılır ve SHA-256'ları kayıtlı değerlerle karşılaştırılır.
- Düzenleyicinin çalışma klasörü repo dışındadır ve yalnız pratik veriyi ve 0.8B ağırlıklarını
  içerir.
- Oturum günlükleri sonradan "dev60", "test.jsonl", "questions.jsonl" ve soru kimlikleri için
  taranır.

**9B aktarımı için önceden yazılan kural.** Hedef kusur oranı mühürlü harness setinde (dev60,
120 kayıt) ölçülür. Aktarım yalnız şu iki koşul birlikte sağlanırsa yapılır:

1. Üç W denemesinin ortalaması L'den **ve** R ortalamasından en az 4 kayıt (yaklaşık 3,3
   puan) daha az kusur gösteriyor.
2. Sonuç eşleşmesi L'nin 2 kayıttan fazla altına düşmüyor.

Kural sonuçlardan önce yazıldı; değiştirilmez.

**Ölçüm**

- Mühürlü sette kusur oranları, sonuç eşleşmesi ve açıklama kabulü.
- Pratik ile test arasındaki fark.
- Hedef dışı yan etkiler: diğer senaryoların metrikleri.
- Değişen parametre sayısı, katmanlar, değişimin normu.
- Düzenlemesiz kalan deneme oranı.
- Oturum maliyeti (token).
- Çıkarım dizüstündeki Ollama'da yapılır: GGUF'a çevrilir, q8_0, kendi ağırlık hassasiyetine
  yakın tutmak için.

**İsteğe bağlı 9B aktarımı.** Yalnız yukarıdaki kural sağlanırsa yapılır.

- Düzenlemenin yapısı (hangi tensörde, kaçıncı rank) 9B'nin karşılık gelen tensörlerine
  tek tek uygulanır.
- 9B safetensors (yaklaşık 18 GB) indirilir, birleştirilir ve q4_K_M'e çevrilir.
- Model geçidin `/api/blobs` + `/api/create` yoluyla yüklenir ve dev60'ta ölçülür.
- 0.8B sonucu negatifse bu adım atlanır ve "denenmedi, gerekçe" diye yazılır.

### 4.6 Senaryo raporları (EC-032 – EC-035)

Her senaryo için tek komutla Markdown rapor üreten bir modül: `bist_harness/reports/`.
Raporlar `docs/reports/`'a yazılır.

- Düzen hocanın betiklerini izler: başlık notu, numaralı bölümler, her sayının yanında
  İngilizce yorum, üç pencere.
- İstenen analizler, Notion kartlarından (istem §11 – §14 ve §31) buraya taşındı. Fiyat
  tabanlı ek analizler **keşif döneminde (2020–2024)** yapılır.
  - **Senaryo 1 (EC-032).** Peer grupları; birkaç pencerede hisse getirisi eksi sektör
    medyanı; sektör içi laggard ve lider sıralaması; laggard'ların sonraki 5, 10 ve 20
    işlem gününde peer'lerini geçip geçmediği; temel ve makro kanıtla yapısal ve geçici
    laggard ayrımı; kuralın sektör ve dönem kırılımında backtest'i; yanlış pozitifler.
    Metrikler: sonraki göreli getiri, isabet oranı, medyan catch-up, yanlış pozitif oranı.
  - **Senaryo 2 (EC-033).** 30 hisse ve sektör düzeyinde örüntü testi (THYAO ayrıca
    gösterilir); oluşum sayısı, koşullu ortalama ve medyan getiri, koşulsuz ve rastgele kıyas,
    maliyet sonrası sonuç, örneklem dışı kararlılık; yükselen ve düşen XU100 rejimi; çoklu
    test riski (kaç örüntü denendi, kaçı şans eseri anlamlı çıkabilir); keşifte görünüp testte
    kaybolan örüntüler.
  - **Senaryo 3 (EC-034).** Alt, orta ve üst bant dokunuşları, sekme ve başarısızlık sayıları;
    olay sonrası ortalama ve medyan dönüş gücü; RSI dip ve tepe; Supertrend dönüşü sonrası
    devam; KAMA kesişimi ve eğimi; Ichimoku kırılım ve ret; rejimler (yükselen ve düşen XU100,
    yüksek ve düşük oynaklık); tek göstergeli ve birleşik olayların karşılaştırması (ASELS
    örneği); işlem maliyeti ve örneklem dışı ayrım; küçük örneklem uyarısı. Metrikler: sekme
    oranı, dönüş gücü, ileri getiri dağılımı, rejim kararlılığı.
  - **Senaryo 4 (EC-035).** Gelir, FAVÖK ve net kârda çeyreklik ve yıllık değişim; ROE,
    marj, likidite ve kaldıraç değişimi; açıklama öncesi ve sonrası değerleme; açıklama
    tarihine hizalama; XU100'e ve sektöre göre anormal getiri; olumlu temel sürpriz ile zayıf
    teknik durumun (ve tersinin) karşılaştırması; sektöre özgü metrikler (banka analizi sanayi
    oranlarıyla yapılmaz). Açıklama sayısı ve örneklem sınırı raporun başında yazılır.
    - Temel veri katmanı esas olarak test dönemini kapsıyor (TMS 29, K-055). Bu yüzden
      senaryo 4'ün ek kırılımları test döneminde yapılır.
    - Protokol bu senaryoyu zaten "betimsel" sayıyor. Kırılımlar "betimsel, ön kayıt dışı"
      diye etiketlenir ve hiçbir kural ayarlamaz.
- Hocanın şablonu yalnız senaryo 2 ve 3 için var (`dersnotes/`). Senaryo 1 ve 4 de aynı
  düzeni izler.
- Test dönemi sayıları yalnız ön kayıtlı tek koşudan alınır (K-064), yeniden hesaplanmaz.
- Hocanın "2020'den bugüne / son 2 yıl / son 1 yıl" pencereleri test dönemiyle örtüşür.
  Bu pencereler yalnız betimsel istatistik verir, strateji değerlendirmesi yapmaz ve "ön
  kayıtlı test değildir" diye etiketlenir (K-094).
- Rapor dili İngilizce (K-003).

### 4.7 Canlı test provası (EC-063)

- İki soru seti:
  - A: Claude yazar, 15 soru. Sistemi bildiği için kör değildir; bu not edilir.
  - B: Burak'ın arkadaşı yazar.
- Sorular donmuş set, `dev60` ve eğitim sorularıyla çakışma denetiminden geçer.
- Koşu:
  - model r16;
  - masaüstü üzerinden;
  - süre tutulur;
  - internet açık (K-090 ertelemesi).
- Her hata sınıflandırılır: yanlış araç, yanlış parametre, uydurma sayı, kanıtsız iddia,
  kural ihlali, çökme, yavaşlık.
- Tekrarlayan hata türleri harness'e, doğrulayıcıya ya da istemlere geri beslenir. Eğitim
  verisine geri beslenmez (yeniden eğitim yok).
- İkinci prova B setiyle (ya da B gelmezse A'nın ikinci yarısıyla) yapılır.

## 5. Yaklaşımlar ve seçimin gerekçesi

| Konu | Seçenekler | Seçilen | Neden |
| --- | --- | --- | --- |
| WSP hedefi | (a) 9B LoRA adaptörünü düzenle, yeniden birleştir ve yükle; (b) 0.8B + LoRA; (c) 9B tensörlerini tek tek düzenle | (b), (c) isteğe bağlı | (a): Ollama adaptör yüklemeyi bıraktı, her ileri geçiş için yaklaşık 6 GB yükleme gerekir, düzenleyici aktivasyon göremez. (c): 18 GB indirme; ancak (b) olumluysa değer. |
| WSP kontrolleri | yalnız W ile L karşılaştırması / W + R + N + P | W + R + N + P | Kaynaklar W'nin pratik veride parlayıp testte silindiğini gösteriyor. Kontrolsüz sonuç savunulamaz. |
| EC-056 | (i) yerel araç çağrısı + sonradan süzme (bugünkü durum); (ii) yalnız biçim şeması; (iii) niyete bağlı şema | (iii) | (ii) hiçbir şeyi değiştirmez, çünkü biçim hatası yok. Bütün retler niyet uyuşmazlığı. |
| Senaryo raporlarında test verisi | yeni analizleri test döneminde de koş / keşifte koş, testten yalnız ön kayıtlı sayıyı al | ikincisi | K-064: test dönemi tek kez. |
| K-091 şablonları | yeniden yaz / yalnız raporla | yalnız raporla | Teslim edilen modelin verisinin aynı baytlarla yeniden üretilebilirliği. |

## 6. Sıra ve masaüstü takvimi

1. Masaüstünde A–C koşusu, yaklaşık 4 saat; o sürede dizüstü belleği eval'e ayrılır.
   Bu sırada:
   - tasarım ve plan;
   - 4.2 (birim testleri, kısa pytest);
   - senaryo raporu kodu (yalnız yerel veri).
2. A–C bitince:
   - A–E belgesi;
   - 0.8B LoRA eğitimi (dizüstü GPU'su);
   - masaüstünde EC-056 ve EC-046 dev60 ölçümleri.
3. WSP oturumları; eğitilmiş 0.8B gerekiyor.
4. Prova A; B soruları gelince prova B.
5. Kapanış: testler (normal ve boş veri), bütün dal incelemesi, tek düzeltme dalgası, karar
   günlüğü, kullanım günlüğü, Notion gece sayfası.

## 7. Uygulayıcıya bırakılanlar

- Senaryo raporlarının şekil ve tabloları; hocanın betiklerindeki göstergeler aynen.
- `constrained_tools` şemasının araç bazında ayrıntısı.
- Hangi tarih ifadelerinin "ters aralık" sayılacağı (`named_dates` sırası).
- WSP düzenleyici oturumunun istem metni. Özgün düzenin kuralları ve araçları temel alınır:
  ağırlık okuma, ileri geçiş, `save_edit`.

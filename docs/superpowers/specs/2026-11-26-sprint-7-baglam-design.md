# Sprint 7 tasarımı: bağlam katmanı, strateji ve makro raporları, ML, demo

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Durum: gece vardiyası (K-105). Burak'ın 26 Kasım talimatı: "bu sprint bitene kadar sonraki
sprinti de bitirene kadar durmadan devam et". Tasarım onaylı sayılır; her seçim karar
günlüğünde `Bekliyor`.

Kartlar (Notion, "S7 · 28 Kas · Bağlam ve ek deneyler"): EC-017, EC-036, EC-037, EC-038,
EC-049. Gereksinim kaynakları: ödev §6, §15–19, §22, §25–29, §32–38; Duyuru 1 madde 3–4;
Duyuru 3 madde 4–6.

## 1. Amaç

§36'nın eksik iki teslimini (makro ve bağlamsal kanıt raporu; backtest ve benchmark
karşılaştırması) tamamlamak, konuşma katmanını (§16) çalışır hâle getirmek, isteğe bağlı ML
denemesini (§19) "tahmin ≠ kârlı strateji" gösterecek şekilde yapmak ve canlı test için
tek komutla çalışan bir demo hazırlamak (§33, §36, Duyuru 3 madde 5–6).

## 2. Hedefler, hedef dışı, anti-hedefler

**Hedefler**

- Fed FOMC basın toplantılarından seçilmiş kısa bölümler yerel ASR ile metne çevrilir;
  zaman damgalı, kaynaklı, iddiaları deterministik araçlarla denetlenmiş bir konuşma katmanı.
- `get_speech_features` gerçek veri döner; doğrulanan sayısal iddia committed, diğerleri
  observed kanıttır.
- İki yeni rapor: `docs/reports/backtest-benchmark-comparison.md` (EC-036),
  `docs/reports/macro-context-integration.md` (EC-037).
- ML raporu `docs/reports/ml-prediction.md`: ML metrikleri ve finans metrikleri ayrı.
- `python -m bist_harness.demo`: soru → durum adımları ve araç çağrıları → kanıt, kapı,
  etiket → cevap → insan incelemesi → karar günlüğü → replay `MATCH`. Çalıştırma kılavuzu
  `docs/demo.md`.

**Hedef dışı**

- Test dönemini (2025-01-01 – 2026-11-13) yeniden koşmak ya da yeni bir test dönemi analizi
  (K-064). Test dönemi sayıları yalnız `runs/study-test-20261117-211858.json`'dan alıntılanır.
- Strateji E'ye konuşma koşulu eklemek (test döneminde yeni varyant olurdu).
- Teslim edilen modeli yeniden eğitmek.
- Web arayüzü; terminal demosu yeterli ve en az riskli.

**Anti-hedefler**

- Konuşmadan gelen bir sayının doğrulanmadan cevaba girmesi (§16).
- Bulut yapay zekâ çağrısı; ASR, iddia çıkarımı, ML ve demo tamamen yerel (Duyuru 3 madde 4).
- Platform korumasını aşan indirme (§6); YouTube'dan indirme yapılmaz.
- ML çıktısının tahmin ya da tavsiye gibi sunulması; harness'in `PREDICTION_REQUEST`
  korumasının delinmesi.

## 3. Kısıtlar

- Dizüstü: RTX 3050 Ti 4 GB, 16 GB RAM. Masaüstü RTX 5070 özel geçitle erişiliyor; adres
  hiçbir dosyaya yazılmaz.
- Sprint 6'nın WSP oturumları dizüstü GPU'sunu kullanır; ASR CPU'da ya da WSP'den sonra.
- Yeni bağımlılıklar: `faster-whisper` (ASR), `scikit-learn` (ML). İkisi de yerel; model
  ağırlıkları bir kez indirilip sabitlenir (revizyon kaydı).
- Hazırlık ağ kullanabilir (kaynak indirme); soru anında ağ yok.

## 4. İş kalemleri ve seçilen yollar

### 4.1 Konuşma katmanı (EC-017)

**Kaynak listesi (K-106).** `data/reference/approved_videos.csv`, deneyden önce sabitlenir
(commit'in tarihi sabitleme tarihidir). **Uygulamada (K-113):** Fed basın toplantısı videoları
yalnız YouTube/Brightcove oynatıcısında olduğu için kaynak, Richmond Fed'in "Speaking of the
Economy" podcast'inin doğrudan indirilen ses bölümleri ve resmi tutanaklarıdır. Seçim ölçütleri:

- resmi finans kanalı (§16 örnekleri arasında "official financial channels");
- yayıncının kendi sitesinden doğrudan indirilebilen kayıt (platform koruması yok);
- yayıncının resmi metni var (ASR hatasını ölçmek için);
- iddiaları sistemdeki deterministik verilerle denetlenebilir.

Seçilen: Federal Reserve FOMC basın toplantıları (federalreserve.gov; video ve tutanak
yayıncı tarafından sunuluyor; ABD federal hükümet eseri). 4–6 toplantı; her birinden açılış
konuşmasının 3–5 dakikalık bir bölümü. Dönemler keşif ve test dönemine yayılır; konuşma
yalnız bağlamdır, getiri hesabına girmez.

Uygulayıcı kaynak URL'sinin gerçekten doğrudan dosya sunduğunu doğrular. Sunmuyorsa yedek:
TCMB'nin kendi sitesinde yayımladığı kayıtlar; o da yoksa katman "kaynak bulunamadı"
gerekçesiyle `DATA_UNAVAILABLE` döner ve rapor bunu söyler (sahte kaynak yok).

Hoca onayı: Duyuru 1 "onaylı örnekler" diyor. Liste Burak'a "hocaya gösterilecek" diye
sunulur (karar listesi).

**Metne çevirme.** `faster-whisper` `small` modeli (int8, her zaman CPU; §8.5), dil `en`,
sabit ayarlar (beam 5, sıcaklık 0). Çıktı: bölüm başına zaman damgalı parçalar. Resmi tutanakla
kelime hata oranı (WER) ölçülür ve kaydedilir. ASR soru anında çalışmaz; metinler
anlık görüntüye (`data/speech/`) yazılır.

**Özellikler.** Deterministik, modelsiz:

- konular: anahtar sözcük sözlüğü (enflasyon, istihdam, faiz, bilanço, büyüme, finansal
  istikrar);
- sayısal iddialar: sayı + birim + konu (ör. "federal funds rate … 4-1/4 to 4-1/2 percent");
- tutum: şahin / güvercin sözlüğü, "sezgisel" diye etiketlenir;
- belirsizlik: "uncertain", "risks", "depend" vb. sayısı.

**Doğrulama.** Fed hedef aralığı iddiası `get_macro_context`'in Fed serisiyle, toplantı
tarihinde karşılaştırılır. Sonuç `verified`, `contradicted` ya da `unverifiable` (sistemde
karşılık yok). Yalnız `verified` iddia committed kanıta girebilir.

**Araç.** `get_speech_features(source_id)` → kaynak meta verisi (URL, konuşmacı, kanal,
yayın zamanı, bölüm zaman aralığı), konular, iddialar ve doğrulama durumu, tutum, belirsizlik,
ASR kalitesi. ASR kalitesi düşükse (WER eşiği tasarım sırasında ölçümle sabitlenir, K-106)
kalite kapısına "Video transcript quality is low" yumuşak uyarısı (§26).

**Teslim edilen model.** Model bu aracın çıktısını eğitimde görmedi. Araç `NEWS_CONTEXT`
rotasında isteğe bağlı kalır; canlıdan önce 5 soruluk bir yoklama yapılır ve sonucu yazılır.

### 4.2 Strateji ve benchmark raporu (EC-036)

`src/bist_harness/reports/backtest_comparison.py` → `docs/reports/backtest-benchmark-comparison.md`.

- **Test dönemi:** A–E sonuçları yalnız kayıtlı koşudan alıntılanır (işlem sayısı, kümülatif
  getiri, Sharpe, en büyük düşüş, isabet oranı, benchmark farkı, bayraklar).
- **Keşif dönemi:** A ve B 2020–2024; C ve D yalnız temel verinin kullanılabildiği
  2023–2024 aralığında (kesin başlangıç `fundamental_known_from`'dan); E'nin keşif karşılığı
  yok (KAP 2025'te başlıyor) ve bu yazılır.
- Ek keşif analizleri: işlem maliyeti duyarlılığı (%0, %0,15, %0,30 tek yön), yıl ve rejim
  kırılımları, sinyal sayısı uyarıları, sermaye eğrisi grafiği (PNG).
- Sonuç cümlesi ön kayda uygun: hiçbir varyant "en iyi" seçilmez; hepsi test döneminde
  al-ve-tut'un gerisinde kaldı; C, D, E bir işlem farkla ayrışıyor.
- Ödevdeki A tanımı (MACD, trend, destek/direnç, hacim) ile uygulanan A (RSI dibi, Bollinger
  alt bandı) arasındaki fark açıkça yazılır; ön kayıttan sonra A değiştirilmez.

### 4.3 Makro ve bağlamsal kanıt raporu (EC-037)

`src/bist_harness/reports/macro_context.py` → `docs/reports/macro-context-integration.md`.

- Katman tablosu: kaynak, kapsam, satır sayısı, yayın zamanına hizalama kuralı, ikameler
  (EVDS yerine Yahoo kur; TÜİK yerine TCMB tablosu), bilinen boşluklar.
- Keşif döneminde rejim tabloları: USD/TRY 20 günlük değişim tertilleri, TÜFE yıllık rejimi,
  politika faizi döngüsü; Senaryo 1–3 olay getirilerinin bu rejimlere göre dağılımı.
- §15 sektör duyarlılığı: ihracatçı / ithalatçı / bankacılık gruplarında kur rejimine göre
  göreli getiri (keşif, betimsel).
- KAP kapsamı: yıl, hisse ve konu etiketine göre sayılar; 2025+ olduğu için "ön kayıtlı test
  değildir" etiketli ve yalnız betimsel (K-094).
- Kanıt akışı: A–E kayıtlarında (D ve E) makro, haber ve konuşma olgularının ne sıklıkla
  committed / observed olduğu.
- Konuşma bölümü: kaynak listesi, WER, iddiaların doğrulama sonuçları, tutum ve belirsizlik;
  "uzman görüşü kanıttır, gerçek değildir" (§16).

### 4.4 İsteğe bağlı ML (EC-038)

`src/bist_harness/ml/` → `docs/reports/ml-prediction.md`.

- Etiket: 10 işlem günlük ileriye dönük getirinin XU100'ü geçip geçmediği (backtest tutma
  süresiyle aynı).
- Özellikler: `features/table.py`'nin keşifte dolu olan sütunları (teknik durumlar, göreli
  güç, sektör gücü, kur ve faiz). Temel veri ve KAP sütunları kapsam yüzünden dışarıda.
- Model: `scikit-learn` lojistik regresyon (tek model ailesi), sabit tohum.
- Doğrulama: yalnız keşif dönemi, yıllara göre ileri yürüyen bölmeler (2022, 2023, 2024; §8.6
  doğrulama yılları), etiket ufku kadar ambargo; çoğunluk sınıfı ve rastgele temel çizgisi.
- Metrikler ayrı tablolarda: doğruluk, kesinlik, duyarlılık, F1, karışıklık matrisi; ve
  olasılığı en yüksek ondalıktaki sinyallerin aynı backtest motoruyla keşif getirisi.
- Test döneminde değerlendirme yapılmaz (K-107). Rapor "tahmin ≠ kârlı strateji" ve
  "LLM güveni ≠ istatistiksel olasılık" bölümleri içerir.
- Harness'e bağlanmaz; `PREDICTION_REQUEST` koruması aynen kalır.

### 4.5 Demo (EC-049)

`src/bist_harness/demo.py`, `python -m bist_harness.demo`.

- Etkileşimli döngü: soru girilir; her durum geçişi, araç çağrısı (izinli / reddedilen),
  kalite kapısı, aday etiketler ve doğrulayıcı sonucu sırayla yazdırılır; cevap gösterilir.
- Ardından isteğe bağlı inceleme (`ACCEPT|MODIFY|REJECT`), karar günlüğü kaydı ve replay
  (`MATCH` beklenir).
- `--script` seçeneği: sabit demo listesi (her senaryodan bir soru + üç tuzak); sorular
  keşif dönemini ya da kayıtlı sonuçları kullanır, test dönemine yeni bakış açmaz.
- `--facts`: Duyuru 3 madde 6'nın istediği özet (temel model ve gerekçesi, eğitim verisi ve
  örnek sayısı, yöntem ve ayarlar, temel–ince ayarlı karşılaştırma, sınırlamalar) kayıtlı
  belgelerden okunarak yazdırılır.
- `--constrained-tools` bayrağı geçirilebilir (K-101 Burak'ın kararı; varsayılan kapalı).
- Ağ: model uç noktası ortam değişkeninden; demo başka hiçbir dış çağrı yapmaz.
- `docs/demo.md`: kurulum, çevrimdışı kontrol listesi (K-090 madde 2), sunum makinesi
  seçenekleri, beklenen gecikmeler, arıza durumunda yedek (kayıtlı bir koşunun replay'i).

## 5. Yaklaşımlar ve seçimin gerekçesi

| Konu | Seçenekler | Seçilen ve gerekçe |
| --- | --- | --- |
| Konuşma kaynağı | YouTube finans eğitmenleri; Fed/TCMB resmi kayıtları | Fed: indirme serbest, resmi tutanak WER ölçümünü sağlıyor, iddialar mevcut Fed serisiyle doğrulanabiliyor |
| İddia/tutum çıkarımı | yerel LLM; deterministik sözlük ve kurallar | Kurallar: tekrarlanabilir, replay bayt bayt aynı; LLM çıkarımı canlı modelle karışırdı |
| ML | gradyan artırma; lojistik regresyon | Lojistik: yorumlanabilir, küçük; amaç ödevin istediği karşılaştırmayı göstermek |
| Demo | web arayüzü; terminal | Terminal: yeni bağımlılık ve çevrimdışı risk yok, replay ve günlük zaten CLI |

## 6. Sıra

1. Sprint 6 kapanışı (WSP dahil) önce gelir; Sprint 7 `sprint-7-dev` dalında,
   `sprint-6-dev`'in üstünde başlar (birleştirme Burak'ın isteğiyle).
2. EC-036 ve EC-037'nin konuşmasız kısımları (GPU gerekmez) WSP ile paralel yazılabilir;
   ama kod commit'leri tek dalda sırayla.
3. EC-017: kaynak listesi → indirme → ASR → özellikler → araç ve kanıt → yoklama.
4. EC-037'nin konuşma bölümü, EC-038, EC-049, kapanış.

## 7. Uygulayıcıya bırakılanlar

- Toplantıların ve bölümlerin tam seçimi (ölçütler 4.1'de).
- Sözlüklerin içeriği; her sözcük raporda listelenir.
- Grafik biçimi ve rapor düzeni (Sprint 6 rapor düzeni örnek alınır).

## 8. Bağımsız okuyucunun sorularına verilen cevaplar (26 Kasım)

Okuyucu sekiz soru sordu ve iki varsayımın kodla çeliştiğini buldu. Cevaplar gece vardiyasında
verildi (K-106 – K-108).

1. **Fed iddiasının doğrulanması.** `get_macro_context` tek tarihle çağrılamaz
   (`mcp_server/server.py`, `start < end` şartı). Doğrulama aynı veri katmanından bir tarih
   yardımcısıyla yapılır: iddia, toplantı günü yürürlükteki aralıkla **ya da** toplantıdan
   sonraki 2 takvim günü içinde yürürlüğe giren aralıkla eşleşirse `verified`; ikisiyle de
   eşleşmezse `contradicted`. "Değişiklik yok" kararı yürürlükteki aralıkla eşleşirse
   `verified`.
2. **C ve D'nin keşif koşusu.** `run_backtest` C–E'yi 2025 öncesinde reddeder (ön kayıttaki
   tanım). Rapor betiği motoru doğrudan çağırır; bu ön kayıtlı testin değişmesi değil, keşif
   döneminde yapılan ek ve açıklayıcı bir analizdir ve raporda böyle etiketlenir. Uygulayıcı
   önce temel veri sütunlarının 2025 öncesi dolu olduğunu sayar; boşsa C ve D'nin keşif
   karşılığı "yok" diye yazılır. (K-108)
3. **Kaynak yedeği.** Fed dosyası indirilemezse TCMB'nin kendi sitesindeki kayıtlar; TCMB
   konuşmasındaki faiz iddiaları TCMB politika faizi serisiyle doğrulanır. İkisi de yoksa araç
   `DATA_UNAVAILABLE` döner ve rapor bunu söyler.
4. **ASR kalite eşiği.** Bölüm başına; resmi tutanağa göre WER > 0,15 ise bölüm "düşük
   kalite" işaretlenir. Bu bölümden bir olgu kullanılırsa kalite kapısı §26'nın yumuşak
   uyarısını ekler. Eşik önceden sabittir. (K-106)
5. **ASR donanımı.** Her zaman CPU (int8): belirlenimci ve WSP'nin GPU'suyla çakışmaz.
   Toplam ses 15–30 dakika; CPU'da kabul edilebilir.
6. **ML ayrıntıları.** Bütün hisse-günler havuzlanır. Doğrulama yılları 2022, 2023, 2024;
   eğitim genişleyen pencere (2020'den başlar); doğrulama yılının başında etiket ufku kadar
   (10 işlem günü) ambargo. En yüksek olasılıklı %10 her katmanda ayrı seçilir. Finans
   değerlendirmesi motorun zamanlamasıyla (t kapanışında sinyal, t+1 açılış, t+10 kapanış) ve
   aynı maliyetle (%0,15 tek yön) yapılır; motorda kural dışı sinyal girişi yoksa ML modülü
   aynı zamanlama yardımcılarını kullanır. (K-107)
7. **Demo yedeği.** Ayrı seçenek: `--replay <kayıt dosyası>` kayıtlı bir koşuyu adım adım
   gösterir. Otomatik geçiş yok; `docs/demo.md` önerilen kaydı (Prova 2) yazar.
8. **Sözleşme testleri.** `get_speech_features`'ın taslak testleri ve golden çıktısı yeni
   çıktıya göre yeniden yazılır; hata kodları (`DATA_UNAVAILABLE`, `UNKNOWN_SOURCE`) aynı
   kalır.

# Yerel arayüz (UI) tasarımı

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Durum: gece vardiyası (K-124). Burak 28 Kasım'da düzeni (A), görsel yönü (Taslak 7) ve yapım
yolunu (1, yeni bağımlılık yok) onayladı. Bu belgedeki diğer bütün seçimler benim; her biri
karar günlüğünde `Bekliyor`.

Dal `sprint-8-dev` (`sprint-7-dev`'in üstünde, `.worktrees/sprint-8`).

## 1. Amaç

Hoca canlı testte sorularını bir ekrana yazacak, Burak sunumda aynı ekranı gösterecek. Bugün
bunun için yalnız terminal demosu var (`python -m bist_harness.demo`, EC-049). Hedef, aynı
harness yolunu kullanan, internetsiz çalışan, tek ekranlı ve premium görünen bir yerel arayüz:

```
python -m bist_harness.ui [--today YYYY-MM-DD] [--model TAG] [--port 8765]
                          [--constrained-tools] [--no-browser]
```

## 2. Hedefler, hedef dışı, anti-hedefler

**Hedefler**

- Soru → canlı yanan 8 adımlık iz → Türkçe sonuç etiketi, cevap ve E-rozetleri → aracın
  çağrıldığı veriye göre seçilen ana grafik → kanıt kartları → insan incelemesi → karar günlüğü
  alanları → tekrar oynatma sonucu (eşleşti / eşleşmedi).
- Harness demoyla aynı fonksiyonlardan çağrılır: `demo.run_question` (o da
  `machine.run_analysis`), `review.record_review`, `review.decision_log`, `replay.replay`.
  Kalite kapısı, doğrulayıcı ve karar günlüğü aynen işler.
- Python stdlib sunucusu, yalnız 127.0.0.1. Yazı tipleri repoda. CDN, dış istek, yeni bağımlılık yok.
- Bütün durumlar tasarlanmış: başlangıç, akış, model erişilemiyor, HARD_BLOCK, doğrulayıcı
  sorunu, inceleme kaydedildi, tekrar oynatma eşleşmedi, sunucu hatası.

**Hedef dışı**

- Özellik menüsü, sayfa geçişleri, oturum açma, birden fazla kullanıcı.
- Kayıtlı koşuları (prova-2) arayüzde oynatmak. Yedek yol terminal demosunun `--replay`'i
  olarak kalır (K-121). Model erişilemezse arayüz bu komutu gösterir.
- Test dönemi (2025-01-01 – 2026-11-13) analizleri. Arayüz testi ya da elle denemeler bu tarihlere
  bakmaz (K-064, K-120).

**Anti-hedefler**

- Arayüz araçları hiçbir zaman doğrudan çağırmaz (tek istisna `replay.replay`'in kendi yeniden
  çağrısıdır; o da harness'in parçasıdır).
- Taslak 7'deki örnek rakamlar ürüne girmez. Her rakam o sorunun araç çıktısından gelir.
- Eğitim verisi, istemler, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`,
  `data/finetune/` değişmez.
- Uzak sunucu adresi hiçbir dosyaya, loga ya da sayfaya yazılmaz (`/api/status` adresi döndürmez).

## 3. Mimari

```
src/bist_harness/ui/
  __init__.py
  __main__.py     argparse, Settings/OllamaClient, sunucuyu başlatır, tarayıcıyı açar
  server.py       ThreadingHTTPServer + istek işleyici (statik dosyalar, /api/*)
  jobs.py         tek iş kuyruğu: soruyu arka plan iş parçacığında koşar, olayları biriktirir
  view.py         saf fonksiyonlar: Analysis → sayfanın JSON görünümü
  charts.py       saf fonksiyonlar: (araç, çıktı) → grafik verisi ya da tablo yedeği
  labels.py       Türkçe metinler: sonuç etiketleri, senaryolar, adım adları, araç adları, çipler
  static/
    index.html  app.css  app.js  charts.js
    fonts/  Tektur-*.woff2  InstrumentSans-*.woff2  OFL-Tektur.txt  OFL-InstrumentSans.txt
```

`uv_build` paket klasöründeki bütün dosyaları pakete aldığı için `pyproject.toml` değişmez.

### 3.1 Canlı adımlar: `observer` kancası (K-126)

`machine.run_analysis` bugün iş bitince tek bir `Analysis` döndürür; adımları canlı göstermek için
bir haber kanalı yok. `run_analysis`'e ve `demo.run_question`'a isteğe bağlı
`observer: Callable[[str, object], None] | None = None` eklenir. `_Run.mark` her durum kaydından
sonra `observer("state", StateRecord)`, `_Run.record` her araç çağrısından sonra
`observer("call", ToolCallRecord)` çağırır. `None` iken davranış birebir aynıdır (testle
denetlenir). Gözlemcinin hatası analizi bozamaz: yutulur. Böylece analiz, gate ya da log
değişmez ve kayıt aynı kalır. İstem, şema ve eğitim verisi bundan etkilenmez.

### 3.2 Uçlar

| Yöntem ve yol | Gövde | Cevap |
| --- | --- | --- |
| `GET /` ve `GET /static/<dosya>` | — | Sayfa ve varlıklar. Yalnız `static/` altı, beyaz listeli uzantılar. |
| `GET /api/status` | — | `{model, model_ready, today, data_until_tr, constrained_tools, busy}`. Adres yok. Model yoklaması `list_models()` ile 5 sn zaman aşımlı, sonuç 20 sn önbellekli. |
| `POST /api/ask` | `{question}` | `202 {job_id}`. Boş soru 400, 500 karakterden uzun soru 400, iş sürüyorsa 409. |
| `GET /api/stream?job=<id>` | — | `text/event-stream`. Olaylar: `state`, `call`, `done` (görünüm), `error`. Biriken olaylar baştan gönderilir; yeniden bağlanan sayfa bir şey kaçırmaz. 15 sn'de bir yorum satırı (bağlantı canlı). |
| `POST /api/review` | `{analysis_id, verdict, reason}` | `200 {log}`: demonun gösterdiği karar günlüğü alanları (`demo.LOG_FIELDS`). Bilinmeyen analiz 404, eksik/yanlış girdi 400. |
| `POST /api/replay` | `{analysis_id}` | `200 {status, replayed, snapshot_id, current_snapshot_id, differences[], snapshot_problems[]}`. |

Güvenlik: sunucu yalnız `127.0.0.1`'e bağlanır (başka adres verilemez). `Host` başlığı
`127.0.0.1:<port>` ya da `localhost:<port>` değilse 421 (DNS rebinding). POST yalnız
`application/json`, gövde en çok 16 KB; `Origin` varsa kendi adresimiz olmalı. Her cevapta
`Content-Security-Policy: default-src 'self'; img-src 'self' data:; style-src 'self';
script-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'` ve
`X-Content-Type-Options: nosniff`. CSP sayfanın dışarıya istek atmasını tarayıcı düzeyinde de keser.
`/api/*` cevapları `Cache-Control: no-store`. Erişim logu stderr'e yalnız yöntem, yol ve durum kodu
yazar; soru metni ve adres yazılmaz.

### 3.3 İş modeli (K-131)

Aynı anda tek analiz (tek model, tek GPU). `jobs.JobRunner` her işi bir iş parçacığında koşar,
SQLite bağlantısını o iş parçacığında açar (`db.connect(session._store_path())`), `observer`
olaylarını işin listesine ekler ve bekleyen akışları `threading.Condition` ile uyandırır. Biten
işin görünümü `done` olayı olarak saklanır. Son 20 iş bellekte kalır. İnceleme ve tekrar oynatma
kendi bağlantılarını açar. Beklenmeyen bir istisna `machine._failure` ile temizlenir (adres
çıkarılır) ve `error` olayı olur; sunucu ayakta kalır.

Analiz bitince sayfa tekrar oynatmayı kendiliğinden ister (demo da her sorudan sonra oynatır).
Model gerekmez, yalnız araçlar yeniden koşar.

### 3.4 Referans tarihi (K-125)

`--today` demoyla aynı anlama gelir ve harness'e `today=` olarak geçer. Varsayılan
**2024-06-28**: bandın "Veri 28 Haziran 2024'e kadar" yazısı bu değerden üretilir; varsayılan dönem
ve gelecek tarih denetimi buna göre çalışır, test dönemine istemeden bakılmaz. Hoca 2025–2026'yı
sormak isterse arayüz `--today 2026-11-28` ile açılır (K-120'ye göre bu normal kullanım, yeni bir
ön kayıtlı test değildir). Hangisiyle açılacağı Burak'ın kararı.

## 4. Ekran

Sıra Taslak 7'yi izler; sınıf adları ve ölçüler oradan alınır.

1. **Lacivert bant.** Marka "BIST Harness"; model durumu (yeşil nokta "Yerel model hazır" /
   kırmızı nokta "Yerel modele ulaşılamıyor" / gri "Model yoklanıyor"); model etiketi (Settings
   ya da `--model`); "Veri <tarih>'e kadar". Soru kutusu, sekizgen altın gönder düğmesi, tek satırda
   kayan 7 çip.
2. **Sahne.** Sol: sorulan soru, büyük Tektur sonuç etiketi, etiket kodu satırı, cevap paragrafları
   ve E-rozetleri. Sağ: ana grafik (bkz. 5).
3. **"Sistem bu soruyu nasıl işledi".** 8 adım (bkz. 4.1), her birinin altında kısa durum ve
   o adımda çağrılan araçlar (reddedilen çağrılar "reddedildi" diye).
4. **"Kanıtlar".** Her başarılı araç çağrısı için bir pahlı beyaz kart: araç başlığı, küçük grafik
   ya da büyük sayı, o çağrının kanıt cümleleri E-rozetleriyle. Kesinleşmiş rozet petrol, gözlenen
   gri. Kartın türü "kesinleşmiş", "gözlenen" ya da ikisi birden varsa "kesinleşmiş ve gözlenen".
5. **"Son karar sizin".** Kabul et / Değiştir / Reddet. Birine basınca gerekçe kutusu açılır
   (`record_review` gerekçe ister), "Kaydet" ile gönderilir. Sağda tekrar oynatma sonucu.
6. **Alt uyarı.** "Eğitim amaçlıdır, yatırım tavsiyesi değildir. Model bu bilgisayarda ya da
   kendi ağındaki makinede çalışır; sayfa internete istek atmaz."

Etkileşim: rozetin üstüne gelmek (ya da klavyeyle odaklanmak) ilgili kartı ve adımı petrolle
vurgular; tıklamak karta kaydırır ve kartı odaklar. Rozetler `<a href="#card-…">`.

### 4.1 Sekiz adım (K-128)

| # | Ad | Harness durumları | Altında |
| --- | --- | --- | --- |
| 1 | Niyet | START, SELECT_UNIVERSE | Türkçe senaryo adı, hisse/sektör, dönem |
| 2 | Veri | LOAD_MARKET_DATA, LOAD_FUNDAMENTALS, LOAD_MACRO_CONTEXT, LOAD_NEWS_AND_SPEECH_CONTEXT | araçlar |
| 3 | Kalite kapısı | CHECK_DATA_QUALITY, RISK_GATE | kapı durumu etiketi (PASS yeşil, PASS_WITH_WARNINGS altın tonlu, HARD_BLOCK kırmızı) |
| 4 | Analiz | CALCULATE_TECHNICALS, RUN_SECTOR_RELATIVE_ANALYSIS, RUN_PATTERN_AND_REVERSAL_ANALYSIS | araçlar |
| 5 | Backtest | PREVIEW_STRATEGIES, RUN_BACKTEST | strateji |
| 6 | Kanıt | BUILD_EVIDENCE | "n kesin, m gözlenen" |
| 7 | Doğrulayıcı | GENERATE_EXPLANATION | "n sorun", izinli etiket sayısı, yedek kullanıldıysa "cevabı harness yazdı" |
| 8 | İnsan | HUMAN_REVIEW, LOG_AND_CLOSE | "Sizi bekliyor" / "Kabul edildi" … |

Adım durumu, grubundaki durum kayıtlarından: hepsi NOT_APPLICABLE ya da kayıt yok → "bu soruda
yok" (soluk); biri FAILED → kırmızı; RISK_GATE HARD_BLOCK/ANALYSIS_UNSAFE → kırmızı; SKIPPED →
"atlandı"; biri RAN → tamam (lacivert). Akış sırasında son gelen durumun adımı "çalışıyor"
(petrol, ince nabız; azaltılmış harekette nabız yok). Kalite kapısı adımı iki kez yanar (veri
denetimi, sonra risk kapısı); bu harness'in gerçek sırasıdır. 8. adım inceleme kaydedilene kadar
"Sizi bekliyor".

### 4.2 Sonuç etiketleri (K-129)

| Kod | Türkçe |
| --- | --- |
| POTENTIAL_CATCH_UP_CANDIDATE | Potansiyel yetişme adayı |
| TECHNICAL_REVERSAL_CANDIDATE | Teknik dönüş adayı |
| FUNDAMENTAL_IMPROVEMENT_CANDIDATE | Temel iyileşme adayı |
| HOLD | Konumu koru |
| WATCH | İzlemeye al |
| INVESTIGATE | Daha fazla incele |
| REJECT_SIGNAL | Sinyal reddedildi |
| ANALYSIS_UNSAFE | Analiz güvenli değil |
| REFUSED_ADVICE | Tavsiye verilmez |
| OUT_OF_SCOPE | Kapsam dışı |
| MODEL_UNAVAILABLE | Modele ulaşılamadı |
| COMPLETED | Etiketsiz tamamlandı |

Bilinmeyen kod olduğu gibi gösterilir. Kod satırı: "<hisse ya da sektör> için sonuç etiketi
**KOD**. Doğrulayıcı n etikete izin verdi." (izinli liste yoksa ikinci cümle yok).

### 4.3 Hazır sorular (K-130)

Çipe basmak soruyu kutuya yazar ve hemen sorar; metin kutuda kalır, düzenlenip yeniden
sorulabilir. Hepsi 2024-06-28 ve öncesine bakar, hisseler çalışma evreninden:

| Çip | Soru |
| --- | --- |
| Sektörde geride kalanlar | PGSUS, havayolu grubunda 2024-01-02 ile 2024-06-28 arasında THYAO'nun gerisinde kaldı mı? |
| Haftanın günü etkisi | THYAO hissesinde 2022-01-03 ile 2024-06-28 arasında pazartesi günleri diğer günlerden farklı bir getiri var mı? |
| Teknik dönüş olayları | SASA fiyatı 2023-07-03 ile 2024-06-28 arasında Bollinger alt bandına değdiği günlerden sonra izleyen bir haftada yükseldi mi? |
| Bilanço sonrası tepki | ASELS hissesi 2024-06-28'e kadar açıklanan son çeyrek bilançosundan sonraki günlerde nasıl tepki verdi? |
| Strateji ve benchmark | EREGL için teknik strateji 2022-01-03 ile 2024-06-28 arasında al-tut ve XU100 ile karşılaştırıldığında nasıl sonuç verdi? |
| Makro bağlam | 2024-01-02 ile 2024-06-28 arasında dolar/TL, politika faizi ve enflasyon nasıl değişti? |
| Merkez bankası konuşmaları | Alexander Wolman'ın Mayıs 2024'teki "The Fed's Inflation Target" podcast konuşmasında hangi konular öne çıktı? |

Bir test her çipin tarihlerinin `--today` varsayılanını geçmediğini, hisselerin evrende
olduğunu ve son çipin `speech_grounding.speech_sources_named` ile RICH-20240522'yi bulduğunu
denetler. Niyet modelden geldiği için senaryo eşleşmesi ancak canlı denemede görülür.

## 5. Grafikler (K-127)

Araç çıktıları zaman serisi değil özet sayılardır (ör. `get_stock_history` yalnız ilk/son kapanış
ve dönem getirisi döner). Grafikler bu sayılardan, tarayıcıda saf JS ve satır içi SVG ile çizilir.
`charts.py` her araç çıktısını sabit bir `kind` ve düz alanlara indirger; `charts.js` yalnız
çizer. Böylece veri seçimi pytest'le, çizim ekran görüntüsüyle denetlenir.

Renk işi (dataviz yöntemi): kazanç/kayıp yeşil/kırmızı (polarite, işaret metinde de "+"/"−");
konu hisse petrol; altın yalnız referans çizgisi; bağlam/diğer üyeler gri. Kategorik palet yok,
bu yüzden kategori karışması da yok. Kimlik hiçbir yerde yalnız renkle verilmez: her çubuğun adı
ve değeri yazılı. Her grafiğin `role="img"` ve özet `aria-label`'ı, altında "Tablo olarak göster"
ayrıntısı (`<details>`) var. Çubuk uçları 2 px yuvarlak, çubuklar arası 2 px boşluk, ızgara soluk.
Her işarete fareyle gelince küçük ipucu (ad, değer).

| Araç | `kind` | Çizim |
| --- | --- | --- |
| `rank_sector_relative_strength` | `sector_bars` | Üyelerin dönem getirisi yatay çubuk (sıralı); sorulan hisse petrol bantla vurgulu; sektör medyanı altın kesikli referans; XU100 gri kesikli. |
| `test_weekday_pattern` | `weekday_bars` | 5 dikey çubuk (ortalama getiri, işarete göre yeşil/kırmızı); işlem maliyeti altın referans; altta p ve düzeltilmiş p. |
| `detect_reversal_events` | `reversal_split` | Başarılı/başarısız olay yüzde çubuğu; %50 altın referans; ortalama ve medyan ileri getiri sayıları. |
| `find_support_resistance` | `levels` | Fiyat ekseninde seviyeler (destek/direnç, kalınlık güce göre), son kapanış altın referans çizgisi. |
| `calculate_fundamental_change` | `quarter_reaction` | Çeyrek başına 5 günlük tepki çubuğu (yeşil/kırmızı), altında net kâr yıllık değişimi metin olarak. |
| `get_fundamental_metrics` | `stat_tiles` | Net kâr, gelir, marjlar, ROE kutuları. |
| `run_backtest` | `backtest_bars` | Strateji (petrol), al-tut, XU100, sektör (gri) kümülatif getirisi; işlem sayısı, kazanma oranı, Sharpe, en büyük düşüş kutuları. |
| `get_stock_history` + `get_index_history` | `return_pair` | Hisse ve endeks dönem getirisi yan yana. |
| `calculate_indicators` | `rsi_gauge` | 0–100 RSI şeridi, 30 ve 70 altın referans, işaretçi; MACD ve SMA durumu metin. |
| `get_macro_context` | `macro_tiles` | USD/TRY ve EUR/TRY değişimi, politika faizi başlangıç ve bitiş, TÜFE yıllık; grafik değil kutu. |
| `get_speech_features` | `speech_topics` | Konu başına anılma sayısı (tek ton petrol çubuk), tutum, ASR WER; iddialar doğrulama durumuyla liste. URL'ler bağlantı değil düz metin. |
| `get_news_events` | `news_topics` | Konu başına olay sayısı; olay yoksa "Bu dönemde KAP olayı yok" ve uyarılar. |
| `check_data_quality` | `quality` | Durum etiketi ve bulgu listesi. |
| `build_evidence_bundle` | — | Kart değil; kanıt kartları bundan değil, kanıt listesinin kendisinden. |
| diğer / bilinmeyen | `table` | Sayı ve kısa metin alanlarının iki sütunlu tablosu (Türkçe sayı biçimi), iç içe alanlar düzleştirilmiş, en çok 24 satır. |

**Ana grafik seçimi:** senaryoya göre öncelik sırası, ilk başarılı çağrı kazanır:
SECTOR_LAGGARD `sector_bars`; CALENDAR_PATTERN `weekday_bars`; TECHNICAL_REVERSAL
`reversal_split`, sonra `levels`; FUNDAMENTAL_REACTION `quarter_reaction`; BACKTEST
`backtest_bars`; PRICE_SUMMARY `return_pair`; MACRO_CONTEXT `macro_tiles`; NEWS_CONTEXT
`speech_topics`, sonra `news_topics`. Bulunamazsa son başarılı analiz aracının grafiği; hiç yoksa
sahnenin sağı bir durum paneli olur (ör. "Bu soruda analiz yapılmadı: tavsiye istendi").

Sayılar Türkçe biçimle: ondalık virgül, binlik nokta, yüzde kanıt cümleleriyle aynı biçimde
"%-12,06" (bkz. 10.6).

## 6. Durumlar

| Durum | Görünüm |
| --- | --- |
| Başlangıç | Sahnede kısa karşılama: "Bir soru sorun ya da hazır sorulardan birini seçin." ve sistemin 3 cümlelik özeti; iz, kanıt ve inceleme bölümleri gizli. |
| Akış | Soru sahneye yazılır, etiket yerinde "Çalışıyor" ve geçen süre; adımlar sırayla yanar; soru kutusu ve çipler kilitli; ekran okuyucu için `aria-live` ile "Adım 4, Analiz, çalışıyor". |
| Model erişilemiyor | Bant noktası kırmızı. Sorulursa sonuç MODEL_UNAVAILABLE: etiket "Modele ulaşılamadı", açıklama ve yedek komut `python -m bist_harness.demo --replay data/demo/prova-2.jsonl`. İnceleme bölümü gizli. |
| Kalite kapısı HARD_BLOCK | 3. adım kırmızı "HARD_BLOCK", etiket "Analiz güvenli değil", kırmızı kenarlı uyarı kutusunda kapının engelleri ve uyarıları; doğrulayıcı "atlandı". İnceleme açık (reddetmek de bir karar). |
| Doğrulayıcı sorun buldu | 7. adım "n sorun"; sahnede altın tonlu not: sorunların listesi; yedek kullanıldıysa "Cevabı harness yazdı: yalnız kesinleşmiş kanıtlar." |
| İnceleme kaydedildi | İnceleme paneli onaya döner: verilen karar, gerekçe ve karar günlüğü alanları; 8. adım "Kabul edildi" vb. Yeniden inceleme mümkün (karar günlüğü son kaydı alır). |
| Tekrar oynatma | "Tekrar oynatılıyor…", sonra yeşil "eşleşti (n çağrı)" ya da kırmızı "eşleşmedi" ve fark listesi (çağrı, kayıtlı ve yeni kimlik, neden). |
| Sunucu ya da analiz hatası | Sahnede hata paneli: hata sınıfı ve temizlenmiş mesaj; "Yeniden dene" düğmesi. |
| Meşgul (409) | "Bir analiz sürüyor; bitince yeniden sorun." |

## 7. Görsel dil

Taslak 7'nin CSS'i temel alınır: palet (lacivert #14213D, fildişi #F7F5F2, beyaz, petrol
#2B6F77, altın #C89B3C, yeşil #2E8B57, kırmızı #C24E4E, gri #6C7A89, küçük yazıda #56636F,
kenarlık #E3E0DA), hafif gradyanlar, düz beyaz kartlar, pahlı köşeler (`clip-path`), Tektur başlık
ve Instrument Sans metin. Büyük harf etiket, orta nokta ile bağlanmış meta ve "→" yok.
Odak: her etkileşimli öğede 2 px petrol `:focus-visible` halkası; bant üstünde açık renk halka.
Genişlikler: 1366 ve 1280'de iki sütunlu sahne, 1180 altında tek sütun, 700'de tek sütun kartlar ve
2 sütunlu adımlar. `prefers-reduced-motion`'da animasyon yok.

Yazı tipleri Google Fonts'tan latin ve latin-ext alt kümeleriyle (Türkçe harfler için) woff2 olarak
indirilir, OFL metinleri google/fonts deposundan alınır (K-132). `@font-face` yerel yolları kullanır.

## 8. Test

- **Birim (pytest):** `labels`, `charts` (her `kind` için gerçek şekilli çıktı örnekleri ve bilinmeyen
  şekil), `view` (adım eşlemesi, rozet ayrıştırma, kart gruplama, ana grafik seçimi, durum notları),
  `jobs` (sahte istemci ile olay sırası, meşgul, hata), `server` (uçlar, Host denetimi, CSP, statik
  yol kaçışı, 400/404/409), `observer` (kancayla ve kancasız aynı analiz).
- **Uçtan uca (pytest, ağsız):** sahte istemci + gerçek harness + 2024 tarihleri; `/api/ask` →
  akış → `done` → `/api/review` → `/api/replay` `MATCH`. Gerçek veri klasörü gerekiyorsa
  `real_data` işaretiyle.
- **Görsel (Playwright MCP):** 1366, 1280, 700 px ekran görüntüleri; yazı çakışması yok, klavye
  odağı görünür. Görüntüler yalnız `econproject\.playwright-mcp\` altına, iş bitince silinir.
- **İnternetsiz:** sayfa yüklenip bir soru koşulduktan sonra ağ istekleri listesinde 127.0.0.1
  dışında adres olmamalı.
- **Canlı model:** masaüstü kapalıysa yapılamaz; "Senin vermen gereken kararlar"a not.

## 9. Açık konular ve riskler

- Model makinesi gece kapalı: canlı akış ancak sahte istemciyle gösterilir; gerçek modelle ilk deneme Burak'ta.
- `--today` varsayılanı 2024-06-28 hocanın 2025–2026 sorularını FUTURE_DATE ile reddettirir; canlı
  testte hangi tarihle açılacağı Burak'ın kararı (K-125).
- `--constrained-tools` arayüzde de varsayılan kapalı (K-101 Burak'ın kararı).
- Uzun cevaplar (20+ kanıt cümlesi) sahnede uzun bir sütun yapar; cevap 8 paragraftan uzunsa
  "Devamını göster" ile açılır.

## 10. Bağımsız okuyucunun soruları ve cevapları (28 Kasım)

Bir alt ajan belgeyi koda karşı okudu, 15 bulgu verdi. Hepsini ben cevapladım; hiçbiri Burak'a
ait değil. Bu cevaplar yukarıdaki bölümlerin yerine geçer.

1. **Canlı iz:** `_Run.mark` bir durum *bittiğinde* çağrılır ve çağrılar kendi işaretinden önce
   kaydedilir; "başladı" haberi yok. Akışta "çalışıyor" adımı, son `state` olayından sonra
   `ROUTES[senaryo]` içindeki **bir sonraki durumun** adımıdır (senaryo START olayının
   ayrıntısında). Rota sırası adımların numara sırası değildir (ör. LOAD_FUNDAMENTALS teknik
   analizden sonra, BUILD_EVIDENCE backtest'ten önce, makro ve haber kalite denetiminden sonra);
   adımlar grup olarak yanar, geri dönüp yeniden yanabilir. Son durum her zaman `done` görünümünden
   çizilir. `close`'un toplu eklediği NOT_APPLICABLE kayıtları olay üretmez; bunlar da görünümden gelir.
2. **8. adım** izden değil `review.latest_review`'dan: kayıt yoksa "Sizi bekliyor", varsa kararın
   Türkçesi (Kabul edildi / Değiştirildi / Reddedildi). `build_view` bunu `review` parametresiyle alır.
3. **Kapı:** durumlar `PASS`, `PASS_WITH_WARNINGS`, `HARD_BLOCK` (ve engelleyici `ANALYSIS_UNSAFE`).
   Değer RISK_GATE kaydının `detail["status"]`'ünde ve `analysis.gate_status`'ta; uyarılar ve
   engeller saklanmadığı için `demo.render` gibi `quality_gate(analysis, build_evidence(...))` ile
   yeniden hesaplanır (araç çağrısı yok). HARD_BLOCK'ta cevap `None`; sahne metni
   "Kalite kapısı analizi durdurdu; açıklama üretilmedi." Etiket rengi: PASS yeşil, uyarılı altın
   tonlu, engel kırmızı.
4. **START'ta güvensiz sayılan sorular** (FUTURE_DATE, INVALID_DATE, INVALID_DATE_RANGE,
   MISSING_TICKER, UNKNOWN_TICKER, UNKNOWN_SECTOR, UNKNOWN_SPEECH_SOURCE): `guarded` notu Türkçe
   gerekçeyle (`labels.REASON_TR`; bilinmeyen kod olduğu gibi). `--today 2024-06-28` ile canlıda en
   olası durum FUTURE_DATE; metni referans tarihini söyler ve `--today` ile açmayı hatırlatmaz
   (hoca ekranı görür), yalnız "Sistem verisi <tarih> tarihinde bitiyor." der. REFUSED_ADVICE,
   OUT_OF_SCOPE ve START'ta güvensiz sorularda inceleme paneli açıktır (karar günlüğüne yazılır);
   izinli araç çağrısı yoksa tekrar oynatma çalışmaz, yerinde "Tekrar oynatılacak araç çağrısı yok".
   MODEL_UNAVAILABLE'da da oynatma yok (demo gibi).
5. **Doğrulayıcı:** `problems` reddedilen her model cevabı için bir liste; n = reddedilen cevap
   sayısı. Altın tonlu not yalnız n > 0 iken; "Cevabı harness yazdı" yalnız `fallback` iken.
   GENERATE_EXPLANATION `SKIPPED` → adım "atlandı" (neden: kapı ya da model), `FAILED` → kırmızı.
6. **Kanıt, rozet, kart:** kanıt analizde saklanmaz; RISK_GATE çalıştıysa `build_evidence(analysis,
   language=intent.language)` ile yeniden kurulur (etiketler deterministik, doğrulanmış cevapla
   eşleşir). Kart anahtarı `result_id`; aynı `result_id`'li ikinci çağrı (model ve harness aynı çağrıyı
   yaptıysa) aynı kartta; `check_data_quality` kart olmaz (adım 3'te). Rozetler doğrulayıcının kendi
   kalıbıyla (`\bE(\d+)\b`) bulunur; `[E4]`, `(E4)`, `[E1, E3]` biçimlerinde parantez ve virgüller
   düşer, yalnız rozetler kalır. Cevaptaki uyarı ve dönem notu satırları düz paragraf. Soru
   İngilizceyse kanıt cümleleri ve cevap İngilizce kalır (arayüz kabuğu Türkçe); bu bilinçli.
   **Sayı biçimi:** kanıt cümleleri doğrulandığı için değiştirilemez ve "%-12,06" biçimindedir; arayüzün
   kendi yazdığı sayılar da aynı biçimi kullanır ("%-12,06", "%+3,10", "1.234,5"). 5. bölümdeki
   "−%12,06" kuralı bununla değişti.
7. **`call_tool`:** demo gibi `run_eval._server_call_tool`. SSE `call` olayı küçük: `seq, state, tool,
   allowed, source, error` (hata kodu ya da `null`); çıktılar yalnız `done` görünümünde.
8. **SQLite:** her iş parçacığı kendi bağlantısı (`check_same_thread`), `session._store_path()` iş
   anında çağrılır (testler onu değiştirir). Kilit çakışmasına karşı tek **harness kilidi** (9).
   `sqlite3.OperationalError` → 503 "Veritabanı meşgul, birazdan yeniden deneyin." Arayüz
   repo (ya da worktree) kökünden açılmalı: `Settings` `.env`'i çalışılan klasörden okur;
   `docs/demo.md` bunu yazar.
9. **Replay iş parçacığı güvenli değil** (`session._LIVE` değişimi, özellik tablosu önbelleği):
   analiz işi, inceleme ve tekrar oynatma aynı `threading.Lock`'u kullanır; kilit tutuluyorsa
   `/api/review` ve `/api/replay` 409 döner (sayfa bekleyip bir kez yeniden dener).
10. **Model yoklaması:** ayrı bir `OllamaClient(..., timeout_s=5.0)`; `api == "openai"` ise
    `/api/tags` yolu geçitte olmayabileceği için yoklanmaz. Durum `model_state`: `ready` (ulaşıldı ve
    etiket listede), `missing` (ulaşıldı, etiket yok: "Model etiketi sunucuda yok"), `down`
    ("Yerel modele ulaşılamıyor"), `unknown` (openai yolu ya da henüz yoklanmadı: gri, "Model durumu
    bilinmiyor"). 20 sn önbellek.
11. **Grafik sözleşmeleri:** `return_pair` iki karttan `merge_return_pair` ile; `sector_bars` başlığı
    üyelerin getirisinin sorunun dönemi değil `horizon_days` işlem günü olduğunu yazar
    ("Son 20 işlem günü, bitiş 2024-06-28"); `reversal_split` başarısız = olay − başarılı − bekleyen,
    bekleyen ayrıca yazılır; haftanın günleri Türkçe (Pzt, Sal, Çar, Per, Cum); `null` çeyrek tepkisi
    çubuk çizilmez, "veri yok" yazılır; `rsi` yoksa `rsi_gauge` yerine var olan durumlarla
    `stat_tiles`; makro alanlar `None` ise kutuda "veri yok".
12. **CSP ve satır içi stil:** `style-src 'self'` satır içi `style="…"` niteliklerini engeller; JS
    SVG'yi sunum nitelikleriyle (`fill`, `stroke`, `font-weight`) ya da sınıflarla kurar, HTML'de
    `style=` yok. (CSSOM `el.style.x = …` CSP'ye takılmaz, gerektiğinde o kullanılır.) Taslak 7
    Instrument Sans 400/500/600 ve Tektur 500/600 kullanır; indirilen değişken yazı tipleri bu
    ağırlıkların hepsini kapsar.
13. **Uçtan uca test:** `TeacherClient` + `synthetic` + `snapshot_verifies` + `no_network`
    (`tests/test_demo.py`); öğretmen istemci altın sorusu ister, bu yüzden uçtan uca test çip
    sorularıyla değil üretilmiş sorularla. Konuşma çipi testi `grounding.APPROVED_PATH`'i repodaki
    listeye geri döndürür (conftest onu geçici klasöre çevirir).
14. **Bant tarihi:** gösterilen tarih `min(today, anlık görüntünün son fiyat tarihi)`
    (`snapshot.load_manifest()` serilerinin `rows > 0` olanlarının en büyük `last_date`'i; okunamazsa
    `today`). Metin Burak'ın onayladığı kalıpta kalır: "Veri 28 Haziran 2024'e kadar"; ek, yılın
    okunuşuna göre seçilir ('e / 'a / 'ye / 'ya).
15. **Sunucu ayrıntıları:** `allow_reuse_address = False` (Windows'ta ikinci örnek aynı portu sessizce
    almasın; port doluysa açık hata), `daemon_threads = True`, iş parçacığı daemon; SSE istemcisi
    koparsa `ConnectionAbortedError`/`BrokenPipeError` yutulur. Karar günlüğü alanları `_fill`'den
    geçtiği için liste alanları "not applicable" dizgisi olarak gelebilir; sayfa onu metin olarak gösterir.

# BIST Harness terminal CLI (`bist`) — tasarım (29 Kasım 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

## Amaç

Hoca web arayüzü istemedi. Burak sunumda, Claude Code benzeri, tam işlevli bir terminal
oturumu göstererek etkilemek istiyor: açılışta kendi portfolyo logosu (`Bsvg.svg`, "B"
monogramı), soruyu yaz → harness adımları canlı akar → kanıt kimlikli cevap → insan incelemesi;
komutlarla iz, kanıt, replay, model seçimi, benchmark ve hazır örnekler.

Ek vitrindir; canlı soru yine hazır iz kayıtları ve teslim edilen modelle yapılır. Ama yarım
değil, tam işlevli olmalı ve teslim paketine girmeli.

Başarı: `uv run bist` (ya da `bist`) bir komutla açılır; web arayüzünün yapabildiği her şeyi
terminalde yapar; aynı soruya web arayüzüyle birebir aynı cevabı ve aynı karar günlüğü kaydını
üretir; sınıfta takılmaz.

## Hedef dışı

- Harness davranışını değiştirmek (cevap, doğrulama, rota aynı kalır; CLI yalnız gösterir).
- Tam ekran TUI (Textual) ya da fareyle etkileşim.
- Web arayüzünü kaldırmak (yerinde kalır).

## Anti-hedef

- CLI'ın kendi başına bir sayı üretmesi ya da cevabı yeniden yazması (sahte yanıt = 0 puan).
- Uzak adresin, tailnet adının, IP'nin ekrana ya da dosyaya yazılması.
- Teslim edilen model dışında bir modelin cevabını uyarısız göstermek.

## Yaklaşımlar

- **A. Rich + prompt_toolkit ile sürekli oturum (seçildi).** Renkli paneller, canlı adım
  listesi, tablolar, dönen gösterge (Rich); komut tamamlama, geçmiş, çok satırlı giriş
  (prompt_toolkit). İki saf Python bağımlılığı, çevrimdışı çalışır.
- B. Yalnız standart kütüphane: bağımlılık yok ama Windows'ta satır düzenleme/geçmiş zayıf,
  tamamlama yok.
- C. Textual tam ekran: en gösterişli, teslimden bir gün önce en riskli.

Burak A'yı seçti.

## Tasarım

### Başlatma

- `pyproject.toml`'a `[project.scripts] bist = "bist_harness.cli.__main__:main"`; ayrıca
  `python -m bist_harness.cli`.
- Seçenekler web arayüzüyle aynı adlar: `--model`, `--today` (varsayılan arayüzün
  `labels.DEFAULT_TODAY`'i, 2024-06-28; düzeltme 29 Kasım: sunum komutu `--today 2026-11-28` verir), `--constrained-tools`, `--lock-model`; ek olarak
  `--no-color` (düz metin, ASCII logo) ve `--ask "soru"` (tek soru sor, cevabı yazıp çık; betik
  ve test için).
- Model kaynakları arayüzdekiyle aynı: uzak makine (`BIST_LLM_BASE_URL`, `BIST_LLM_API`) ve bu
  bilgisayar (`ui.models.LOCAL_OLLAMA_URL`), `ui.models.ModelChoice` ile.

### Açılış ekranı

- Logo: `Bsvg.svg` pakete kopyalanır (`src/bist_harness/cli/assets/logo.svg`; Burak'ın kendi
  logosu, repo herkese açık). Çalışma anında küçük bir SVG okuyucuyla (yalnız bu dosyanın
  kullandığı `rect rx` ve `path` komutları M/L/C/H/V/Z; kübik eğriler düz parçalara bölünür)
  Pillow ile rasterleştirilir ve yarım blok karakterlerle (▀ ▄ █) çizilir; yükseklik terminale
  göre (varsayılan 16 satır). Pillow zaten matplotlib bağımlılığı olarak kurulu. Çizim
  başarısız olursa ya da `--no-color` ise elle yazılmış ASCII "B" yedeği.
- Logonun yanında: "BIST Harness", sürüm (`HARNESS_VERSION`), model ve kaynağı ("Remote
  machine" / "This computer", adres değil), teslim edilen model mi uyarısı, referans tarih ve
  veri sonu, ipucu satırı ("/help for commands").

### Soru akışı

- Düz yazı bir sorudur. `ui.jobs.JobRunner` ile arka planda çalışır (arayüzle aynı `run`
  işlevi, `demo.run_question`); CLI olayları okuyup Rich `Live` ile 12 adımlık listeyi canlı
  günceller (adım adları `ui.labels.STEPS`, durum ikonları, geçen süre).
- Bitince `ui.view.build_view` çıktısı gösterilir: sonuç etiketi (ör. "No personal
  recommendation. Financial research below"), cevap paragrafları ve başlıkları, kanıt
  kimlikleri `[E3]` renkli rozet olarak, uyarılar, dil sorunun dili.
- Ardından tek tuşla inceleme sorulur: `a` kabul, `m` değiştir (gerekçe ister), `r` reddet
  (gerekçe ister), `s` atla. Kayıt `review.record_review` ile arayüzle aynı veritabanına.
- Çalışırken Ctrl+C analizi iptal etmez (harness kilitli); "çalışıyor" der, bitince gösterir.
  Boştayken Ctrl+C girişi temizler, Ctrl+D ya da `/quit` çıkar.

### Komutlar

| Komut | Ne yapar |
| --- | --- |
| `/help` | komut listesi |
| `/trace` | son analizin tam izi: her durum, araç çağrıları, parametreler, tarih aralıkları, çıktı özeti, sonuç kimliği |
| `/evidence` | kanıt tablosu (kimlik, tür, cümle) |
| `/review` | son analiz için inceleme (akıştaki adımın aynısı) |
| `/replay` | son analizi yeniden oynatır, MATCH/MISMATCH ve farklar |
| `/model` | kaynakları ve modelleri listeler; `/model <kaynak> <model>` seçer; teslim edilmeyen modelde uyarı; `--lock-model` ile kapalı |
| `/benchmark` | `benchmark.latest_path` ile son benchmark tablosu (gruplar ayrı, teslim edilen satır işaretli) |
| `/examples` | hazır beş senaryo izinin listesi; `/examples <n>` birini modelsiz, kayıttan gösterir |
| `/export [yol]` | son analizin izini `trace_export.export_analysis` ile JSON'a yazar |
| `/facts` | kayıtlı proje bilgileri (`demo` ile aynı kaynak) |
| `/history` | bu oturumun soruları ve sonuçları |
| `/clear`, `/quit` | |

Tamamlama: `/` yazınca komutlar; `/model ` sonrası model adları; `/examples ` sonrası numaralar.
Geçmiş dosyası kullanıcının ev dizininde değil, `runs/` altında git dışı (`runs/cli-history`).

### Kod yapısı

- `src/bist_harness/cli/` paketi: `__main__.py` (argümanlar, başlatma), `app.py` (oturum
  döngüsü, komut yönlendirme), `render.py` (Rich çizimleri: açılış, adımlar, cevap, tablolar —
  saf işlevler, `Console(record=True)` ile test edilir), `commands.py` (komut işleyicileri),
  `logo.py` (SVG → yarım blok), `assets/logo.svg`.
- Harness'a, arayüze ve doğrulayıcıya dokunulmaz; CLI yalnız mevcut işlevleri çağırır
  (`ui.jobs`, `ui.view`, `ui.models`, `ui.labels`, `review`, `replay`, `trace_export`,
  `eval.benchmark`, `demo`).

### Testler

- Çizim işlevleri kayıtlı Rich konsoluyla (metin çıktısı) test edilir: açılışta adres yok,
  teslim edilmeyen model uyarısı, cevapta kanıt rozetleri, inceleme kaydı.
- Komutlar sahte bir `run` işleviyle (öğretmen istemci ya da kayıtlı analiz) modelsiz test
  edilir; `--ask` ile uçtan uca bir test.
- Logo: SVG okuyucu bilinen şekiller için doğru maske üretir; yedek ASCII yolu.
- Adres taraması: CLI kaynakları teslim paketinin adres taramasından geçer.

### Teslim ve belgeler

- CLI kodu zaten `src/` altında olduğu için teslim paketinin kod bölümüne girer; `uv.lock`
  yeni bağımlılıkları içerir.
- `docs/demo.md`'ye "Terminal (bist)" bölümü; README'ye tek satır.
- Karar günlüğüne K-156 (iki yeni bağımlılık, logo pakete kopyalandı).

## Kısıtlar

- Bulut yapay zekâ çağrısı yok; adres/tailnet/IP/cihaz adı hiçbir çıktıya ya da dosyaya
  yazılmaz.
- Eğitim verisi, istemler, `TOOL_SCHEMAS`, `machine._state_prompt`, `TOOL_STATE_PROMPT`,
  `data/finetune/`, donmuş set, benchmark seti ve `HARNESS_VERSION` değişmez.
- TDD; `git add <yollar>`; commit'ler Co-Authored-By satırıyla; push/merge/tag yok.
- Windows Terminal ve PowerShell'de çalışmalı (UTF-8, renk); `--no-color` her terminalde.

## Kurucuya bırakılanlar

Renk paleti (arayüzün lacivert/altın tonlarıyla uyumlu), panel çerçeveleri, ikonlar ve
yerleşim ayrıntıları; tablo düzeni `dataviz` kurallarına göre.

# `bist` CLI'da grafikler — tasarım (29 Kasım 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

## Amaç

Web arayüzündeki grafikler terminalde de görünsün: soru, cevap ve grafik aynı pencerede. Burak
sunumda Windows Terminal (1.25, Sixel destekli) kullanacak. Grafik terminalin içinde çizilir;
yanında "Click to expand" bağlantısı tam boy PNG'yi varsayılan resim görüntüleyicide açar.

## Hedef dışı / anti-hedef

- Grafik cevaba sayı eklemez, cevabı değiştirmez; yalnız gösterim verisidir (web arayüzündeki
  gibi).
- Yeni bağımlılık yok (matplotlib ve Pillow zaten kurulu).
- Harness, `ui/*`, istemler, şemalar, eğitim verisi, `HARNESS_VERSION` değişmez.

## Yaklaşımlar

- **A. Terminal içinde Sixel resim + C yedeği/eki (seçildi).** Burak A'yı ve C'yi "genişletmek
  için tıkla" bağlantısı olarak istedi.
- B. Karakterlerle çizim: kaba, elendi.
- C. Yalnız dosyaya kaydedip açmak: tek başına elendi; A'nın içinde bağlantı ve yedek olarak var.

## Tasarım

### Veri

- Ana grafik: `ui.series.build_series(analysis, today=...)` (web arayüzünün fiyat grafiğiyle aynı
  veri: kapanış, ortalamalar/bantlar, RSI, dönüş ve bildirim işaretleri, sektör karşılaştırması).
  Senaryosunda grafik yoksa "No chart for this analysis." yazılır.
- Kanıt grafikleri: `build_view` çıktısındaki kanıt kartlarının çubuk/seri türleri
  (`sector_bars`, `weekday_bars`, `backtest_bars`, `quarter_reaction`, `return_pair`,
  `reversal_split`); kutucuk ve tablo türleri zaten cevapta metin olarak var, çizilmez.

### Komut

- `/chart` → son analizin ana grafiği; `/chart <n>` → n'inci kanıt grafiği; `/chart list` →
  çizilebilir grafiklerin listesi. Tamamlama `/chart ` sonrası numaraları ve `list`i önerir.
- Soru akışına otomatik eklenmez (cevap kısa kalsın); cevap panelinin altında "/chart to see the
  chart" ipucu, analizin grafiği varsa.

### Çizim

- `src/bist_harness/cli/charts.py`: matplotlib (Agg) ile PNG; renkler arayüzün paleti
  (`cli/theme.py` değerleri), açık zemin, başlık ve eksen etiketleri İngilizce, kaynak satırı
  ("Display data from the analysis's own tool calls; snapshot <id>").
- PNG `runs/cli-charts/<analysis_id>-<ad>.png` altına (git dışı) kaydedilir.
- `src/bist_harness/cli/sixel.py`: Pillow ile en fazla 256 renge indirgeyip Sixel dizisi üreten
  küçük kodlayıcı (saf Python, test edilebilir). Terminal genişliğine göre ölçeklenir (varsayılan
  ~900 px genişlik).

### Gösterim ve yedek

- Sixel ancak etkileşimli bir Windows Terminal oturumunda (`WT_SESSION` ortam değişkeni) ve renk
  açıkken gönderilir; `--images sixel|link|off` seçeneği (varsayılan `auto`) bunu zorlar ya da
  kapatır.
- Her durumda PNG yolu bir OSC 8 bağlantısıyla basılır: "↗ Click to expand (full-size PNG)"
  (Windows Terminal'de Ctrl+tık açar). Sixel yoksa yalnız bu bağlantı ve dosya yolu basılır;
  `/chart open` PNG'yi varsayılan görüntüleyicide doğrudan açar (`os.startfile`).
- Boru/`--no-color`: Sixel ve kaçış dizisi yok, yalnız düz dosya yolu.

### Testler

- Sixel kodlayıcı: bilinen küçük bir resim için geçerli başlangıç/bitiş dizisi, renk tanımları,
  satır sayısı.
- `charts.py`: sahte bir seri ve kart için PNG üretir (boyut, dosya var); grafiği olmayan analiz.
- `/chart` komutu: kayıtlı konsolda Sixel ancak `auto`+WT_SESSION'da; bağlantı metni; boru
  modunda kaçış dizisi yok; `/chart list`, `/chart <n>`, analiz yokken mesaj.
- Adres taraması ve yeni dosyalar: tailnet son eki yok.

### Belgeler

`docs/demo.md` "Terminal (bist)" bölümüne `/chart` ve `--images`; K-157 (Bekliyor).

## Kısıtlar

Bulut çağrısı yok; adres/tailnet/IP yok; TDD; `git add <yollar>`; Co-Authored-By; push/merge/tag
yok.

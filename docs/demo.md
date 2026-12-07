# Sınıf içi demo (EC-049)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Hoca canlı testte görmediğimiz sorular sorar (Duyuru 3, madde 5-6). Demo bu sorulara
internetsiz, yerel ince ayarlı model (`bist-r16-e2`) ve harness ile cevap verir ve her adımı
terminalde gösterir: niyet, 17 durumlu makinenin her durumu ve araç çağrıları (`[ok]`,
`[refused]`), kalite kapısı, kanıt (`E1 [committed]`, `E2 [observed]`), doğrulayıcının izin
verdiği etiketler ve sorunları, sonuç etiketi ve cevap. Sonra insan incelemesi (ACCEPT,
MODIFY, REJECT ve gerekçe), karar günlüğü alanları ve tekrar oynatma (`MATCH`) gelir.

## Kurulum

```
uv sync
```

Model uç noktası ortamdan okunur; demo başka hiçbir dış çağrı yapmaz ve adresi hiçbir dosyaya
yazmaz.

| Değişken | Değer |
| --- | --- |
| `BIST_LLM_BASE_URL` | kendi makinenizdeki değer (model sunucusunun adresi; bu belgeye ve depoya yazılmaz) |
| `BIST_LLM_MODEL` | `bist-r16-e2` |

`.env` dosyası ya da kabuk ortamı olur; `--model TAG` modeli o çalıştırma için değiştirir.

## Çevrimdışı kontrol listesi

- [ ] Kurulumdan sonra sunum makinesinde Wi-Fi kapalı da çalıştığını gören bir deneme yap
  (K-090, madde 2). **Bu deneme yapılana kadar "internetsiz çalıştığı kanıtlanmadı".** Raporda
  ve sunumda bu iddia, deneme kaydedilmeden yazılmaz.
- [ ] `BIST_LLM_BASE_URL` modelin çalıştığı makineyi gösteriyor mu? Model başka makinedeyse o
  makineye ağ gerekir; bunu hocaya söyle, "tamamen internetsiz" deme.
- [ ] Model sunucusu açık ve `bist-r16-e2` yüklü.
- [ ] `uv run python -m bist_harness.demo --facts` ve `--replay data/demo/prova-2.jsonl` model
  olmadan çalışır; ikisini de önceden bir kez dene.
- [ ] Anlık görüntü (snapshot) klasörü yerinde; tekrar oynatma (`MATCH`) buna bakar.
- [ ] Gerçek sunum terminalinde, sunumdan önce, Türkçe harfli (ç, ğ, ı, ş) bir soru yaz
  (ör. "Faiz kararından sonra USDTRY ne yaptı?") ve ardından `çık` yaz. Soru bozulmadan
  görünmeli ve `çık` demoyu kapatmalı. Demo girdiyi UTF-8 okur (Windows'ta Git Bash gibi
  borulu terminallerde yerel kod sayfası cp1254'tür); yine de terminal değişirse bu adım
  tekrar denenmeli.

## Sunum makinesi seçenekleri

| Seçenek | Durum |
| --- | --- |
| Masaüstü | 12 GB ekran kartı belleği 9B modeli barındırır. Model orada çalışır; dizüstünden erişim için geçit gerekir ve geçit ağ ister (K-088). Ağ yoksa model uzaktan çağrılamaz. |
| Dizüstü | 4 GB belleğde 9B yavaş çalışır; 2B yedek yalnız ince ayarsızdır. Demo'nun canlı kısmı için uygun değil; `--replay` ve `--facts` burada rahat çalışır. |

## Beklenen gecikme

Prova 2'de (15 soru, deney D, `bist-r16-e2`) soru başına medyan **17,3 sn**, en çok **24 sn**
(`docs/results/2026-11-25-rehearsal.md`). Bir cevap için yaklaşık yarım dakika bekleneceğini
hocaya baştan söyle. Bu süre boyunca terminal sessizdir: demo yalnız "working (about 20 s)..."
satırını yazar; durumlar, araç çağrıları ve kanıt cevap hazır olunca bir arada görünür (adımlar
canlı akmaz). Hocaya bunu önceden söyle.

## Arıza yedeği

Model makinesine ulaşılamazsa demo `MODEL_UNAVAILABLE` yazar ve `--replay` önerir. Kayıtlı
Prova 2 koşusunu adım adım gösterir; hiçbir şey hesaplamaz, model çağırmaz:

```
python -m bist_harness.demo --replay data/demo/prova-2.jsonl
python -m bist_harness.demo --replay data/demo/prova-2.jsonl --id A-05
```

Çıktı "(recorded run, not live)" ile başlar; hocaya bunun kayıt olduğunu söyle. Kayıttaki
soruların bir kısmı test dönemi tarihleri içerir; bu yalnız gösterim içindir (hiçbir şey
yeniden hesaplanmaz).

## Terminal (bist)

Terminalde etkileşimli oturum: aynı harness, adımlar canlı akar, cevaptan sonra inceleme sorulur.
Depo ya da worktree kökünden açın:

```
uv run bist                       # ya da: uv run python -m bist_harness.cli
```

Sunumda (teslim edilen model, canlı sorular için referans tarih, model kilitli):

```
uv run bist --model bist-r16-e2 --today 2026-11-28 --lock-model
```

Açılışta model gerçekten denenir: kaynak model listesinde onu gösteriyorsa modele tek kelimelik
bir sohbet gönderilir ve cevap beklenir ("✓ Connected · answered in 9.2 s"; model belleğe ilk
kez yükleniyorsa birkaç saniye sürer, ilk soru da böylece hızlanır). Listede olup cevap
vermeyen model "did not answer" olarak gösterilir; Ctrl+C kontrolü atlar, oturum yine açılır.
Soru satırının altındaki çubukta model, kaynak (adres değil), bağlantı durumu, teslim edilen
model işareti ve referans tarih durur; `/model` ile değişince model yeniden denenir ve çubuk
güncellenir. `--ask` bu sohbeti göndermez (sorunun kendisi denemedir); `--no-color`'da çubuk
düz metindir.

Seçenekler:

- `--today`, `--model`, `--constrained-tools`: arayüzdekiyle aynı (aşağıdaki "Arayüz" bölümü).
  `--today` verilmezse referans tarih web arayüzünün varsayılanıdır (`ui.labels.DEFAULT_TODAY`,
  2024-06-28): düz `uv run bist` 28 Haziran 2024'te açılır. Sunum komutu bu yüzden
  `--today 2026-11-28` verir; sunumda yukarıdaki komutu kullanın.
- `--lock-model`: oturumdan model değiştirilemez (K-148).
- `--no-color`: düz metin, ASCII logo. Çıktı boruya ya da dosyaya gidiyorsa (TTY değilse) renk
  ve renkli logo zaten kapalıdır.
- `--ask "SORU"`: tek soru sorar, cevabı yazdırır ve çıkar; inceleme sorulmaz, grafik
  çizilmez.
- `--images auto|sixel|link|off`: cevabın altındaki ve `/chart` grafiğinin nasıl gösterileceği
  (varsayılan `auto`). `auto`: Sixel resmi yalnız renk açıkken, çıktı terminale giderken,
  Windows Terminal oturumunda (`WT_SESSION`) ve terminal VS Code değilken çizilir; yoksa yalnız
  bağlantı ve yol. `sixel`: resmi zorlar (renk açıksa; eski Windows konsolunda yine de
  gönderilmez). `link`: resim yok, yalnız bağlantı ve yol. `off`: cevabın altında grafik
  çizilmez, yerine "/chart to see the chart" ipucu çıkar; elle `/chart` PNG'yi yine yazar ve
  yalnız yolunu basar.

Çıkış kodları: 0 normal çıkış (ya da `--ask` cevap verdi), 1 `--ask` çalışması hatayla bitti,
2 geçersiz `--today` (YYYY-MM-DD olmalı), 130 başlangıçta Ctrl+C.

Uzak modelde 5070 makinesi açık olmalı; yerel modeller yerel Ollama'dan çalışır. TTY olmayan
oturumda cevaptan sonraki otomatik inceleme sorusu atlanır; `/review` ile yapılır.

Analiz sürerken:

- Ctrl+C analizi durdurmaz: harness kilidini çalışma bitene kadar tutar. Ekranda "Analysis still
  running…" yazar, oturum bekler ve cevap yine gelir. Bekleyin; ikinci Ctrl+C de bir şey değiştirmez.
- Analiz sürerken yazılan tuşlar inceleme sorusundan önce atılır (Windows konsolunda yazılanlar
  zaten görünmez). Sonraki soruyu cevap ve inceleme bittikten sonra yazın.
- İnceleme sorusunda boş Enter bir şey yapmaz; yalnız `a`, `m`, `r` ya da `s` tuşu karar verir.
- Soru en çok 2000 karakter olabilir (web sayfasıyla aynı sınır; 7 Aralık'a kadar 500'dü, çok parçalı
  sorular için yükseltildi, G-43); daha uzun soru tek satırla reddedilir.
- Beklenmeyen bir hata tek satır olarak yazılır (adres içermez) ve oturum devam eder.

Windows PowerShell 5.1: boruya verilen girdi ve çıktı OEM/ASCII kodlamasıyla gider; borudan verilen
Türkçe soru ya da kutu karakterleri bozulabilir. Etkileşimli oturum (boru olmadan) etkilenmez.
Boruyla deneme gerekiyorsa PowerShell 7 ya da Windows Terminal'de Git Bash kullanın.

| Komut | Ne yapar |
| --- | --- |
| `/help` | komut listesi |
| `/trace` | son analizin tam iz kaydı: durumlar, araç çağrıları, cevap ve token tabloları (dar terminalde her çağrı ayrı blok) |
| `/evidence` | son cevabın kanıtı: etiket, tür, cümle |
| `/chart [n\|list\|open]` | son analizin fiyat grafiği; `n` ile n'inci kanıt grafiği; `list` çizilebilir grafikleri listeler; `open` son analizin son çizilen PNG'sini varsayılan görüntüleyicide açar (henüz çizilmemişse önce ana grafiği çizer) |
| `/review` | son analizi kabul et, değiştir ya da reddet |
| `/replay` | son analizi yeniden oynat: MATCH ya da MISMATCH ve farklar |
| `/model [<kaynak> <model>]` | model kaynaklarını ve modelleri listeler; argümanla modeli değiştirir (`--lock-model` ile kapalı) |
| `/benchmark` | son model benchmark tabloları |
| `/examples [n]` | kayıtlı senaryo örnekleri; `n` ile birini kaydından gösterir (model çağrısı yok) |
| `/export [yol]` | son iz kaydını JSON yazar (varsayılan `runs/cli-exports/<analysis_id>.trace.json`) |
| `/report [analysis_id]` | son (ya da kayıtlı bir) cevabı yapıştırmaya hazır düz metin ve kısa PDF olarak yazar: `runs/reports/<analysis_id>.txt`, `.html`, `.pdf` (G-45) |
| `/facts` | kayıtlı proje bilgileri |
| `/history` | oturumdaki sorular ve sonuçları |
| `/clear` | ekranı temizler |
| `/quit` | çıkış (`/exit` ya da Ctrl+D de) |

`/export` yalnız depo içine yazar (`.git` klasörü hariç) ve dosya adı `.json` ile bitmelidir.
Var olan bir dosyanın üzerine yazmaz; tek istisna `runs/cli-exports/` altındaki dosyalardır
(aynı analizi yeniden dışa aktarmak onu değiştirebilir). Soru geçmişi (ok tuşları) `runs/cli-history`
dosyasında tutulur; `runs/` git dışındadır.

`/report` cevabı kayıttan okur ve kelimelerini değiştirmez; yalnız terminal çerçevesi, renk ve
düzen gider. Yan yana rozetler tek atıf olarak yazılır (`[E5, E1]`). Kanıt bölümü her aracın
verdiği etiketleri listeler (`window_stats: E20–E44`); cevapta aynen geçmeyen atıflı kanıt
cümleleri ayrıca tablodadır. Cevabı harness yazdıysa bu da yazılır. PDF'i Edge (yoksa Chrome)
pencere açmadan yazdırır; ikisi de yoksa metin ve HTML yazılır, HTML tarayıcıdan basılabilir.
`bist --ask "<soru>" --report` aynı işi tek komutta yapar.

Grafikler (`/chart`, K-157): analizin ana (fiyat) grafiği varsa cevabın içinde, cevap
metninin hemen altında kendiliğinden çizilir; `/chart` yazmaya gerek yoktur, çıktı `/chart`
ile aynıdır. Sıra: cevap metni, grafik, ardından cevabın uyarıları ("Notes" paneli, analiz
kimliğiyle), en son inceleme sorusu. Grafik cevap paneliyle aynı genişliktedir. Grafik
çizilmeyen cevaplar tek panel kalır; grafik çizilemezse tek
soluk satır çıkar ("The chart could not be drawn (…)"), cevap etkilenmez. Kanıt grafikleri
kendiliğinden çizilmez; varsa tek satır çıkar: "/chart list for N more charts". `--images off`
ile kendiliğinden çizim yoktur, yerine "/chart to see the chart" ipucu çıkar. `--ask` kipinde
grafik de ipucu da yoktur. Grafikler web arayüzünün kendi
gösterim verisinden çizilir (fiyat grafiği `ui.series.build_series`, kanıt grafikleri kanıt
kartlarının çubuk/seri türleri); cevaba sayı eklemez, cevabı değiştirmez. PNG
`runs/cli-charts/<analysis_id>-main.png` (fiyat grafiği) ya da `<analysis_id>-<n>.png` (kanıt
grafiği) olarak yazılır; aynı grafik yeniden çizilince kendi dosyasının üzerine yazar. Windows
Terminal'de resim terminalin içinde (Sixel) görünür. PNG'nin yanına aynı adla tek dosyalık bir
HTML de yazılır (`<analysis_id>-main.html`): web arayüzünün kendi `charts.js`/`charts.css`'iyle
çizilen, arayüzdeki gibi incelenebilir grafik (fareyle üzerine gelince o günün bütün değerleri,
dikey çizgi, "Show as table"). Sunucu ve internet gerekmez; sayfanın güvenlik politikası her
bağlantıyı reddeder. Resmin altındaki "↗ Click to inspect (interactive chart)" bağlantısı
Ctrl+tık ile bu sayfayı tarayıcıda açar, `/chart open` aynı şeyi klavyeden yapar (son analizin
grafiği; o analiz için henüz çizilmemişse önce ana grafiği çizer). Sayfa yazılamazsa bağlantı
eskisi gibi "↗ Click to expand (full-size PNG)" olur ve PNG'yi açar. Grafik renkleri
web arayüzünün grafik renkleridir (açık zemin). Sixel desteklemeyen terminalde (klasik konsol,
VS Code terminali, WT'den açılmış olsa bile) yalnız bağlantı ve yol
basılır; boruya giden ya da `--no-color` çıktıda kaçış dizisi yoktur, yalnız
`Interactive chart: runs/cli-charts/<dosya>.html` ve `Chart saved: runs/cli-charts/<dosya>.png`
satırları basılır. Grafiği olmayan analizde (ret, kapsam
dışı, model ulaşılamadı) `/chart` tek satır yazar: "No chart for this analysis."

İnceleme tuşları: `a` kabul (sabit gerekçe "Accepted as shown in the terminal." kaydedilir),
`m` değiştir (gerekçe sorar), `r` reddet (gerekçe sorar), `s` atla. Kayıt, web arayüzüyle aynı
karar günlüğüne yazılır. Terminal yalnız harness çıktısını gösterir; cevap metnini ya da sayıyı
kendisi üretmez.

## Ön kayıtlı çalışma sorusu (K-160)

"Ön kayıtlı strateji sonuçlarını göster: test dönemi, evren, kıyas, işlem maliyeti, kümülatif
getiri, en büyük düşüş, kazanma oranı; testi yeniden çalıştırma." gibi bir soru ("pre-registered",
"preregistered", "ön kayıtlı", "registered strategy/experiment" geçen, tavsiye korumasına
takılmayan ve geleceği sormayan) kayıtlı çalışma dosyasına yönlendirilir. "ön kayıtlı" ö ile
yazılmalıdır ("son on kayıtlı KAP bildirimi" sıradan Türkçedir ve yolu tetiklemez). Gelecek sorusu
(will, going to, next year, next month, forecast, predict, expected to; gelecek yıl, gelecek ay,
olacak mı, olur mu, tahmin, beklenir) bu yolu atlar ve normal akışa (koruma, model) düşer.

Model döngüde kalır (Burak, 30 Kasım; araştırma yolunun düzeni): **model sınıflandırır → harness
yönlendirir → salt okunur okuma → kanıt → modelin metni → doğrulayıcı → harness+model raporu.**
(1) Yerel model (`bist-r16-e2`) her soruda olduğu gibi niyeti okur; model sunucusu yoksa sonuç
`MODEL_UNAVAILABLE` olur (yalnız harness'ın yazdığı bir cevap yoktur). (2) Algılayıcı tetiklenirse
harness, model ne demiş olursa olsun (Test 08'de `BACKTEST · THYAO`) koşuyu çalışma dosyasına
yönlendirir ve modelin okumasını START kaydına yazar (`model_scenario`, `routed: "preregistered"`);
`run_backtest` hiç çağrılmaz. Web arayüzünün 1. adımı bunu "model read Strategy test; routed to the
study file" diye gösterir. (3) Harness `get_preregistered_strategy_results` aracıyla depodaki
`runs/study-test-20261117-211858.json` dosyasını salt okunur bir kez okur ve hiçbir şey çalıştırmaz.
(4) Kanıt öğeleri bu çıktıdan kurulur. (5) Var olan açıklama adımı (`GENERATE_EXPLANATION`; prompt,
şema ve yeniden deneme aynı) yalnız bu öğeler üzerinden metni yazar ve doğrulayıcı onu her
açıklama gibi denetler (sayılar, etiketler, tarihler, şirket adları, yasal uyarı).

(6) Cevabın gövdesi modelin doğrulanmış metnidir ve yazıldığı gibi gösterilir: ince ayarlı model
kanıt cümlelerini etiketleriyle aktarmaya eğitildiği için, aktarılan satırlar düşürülmez (ilk
gerçek model koşusu AN-b0ed10d900ba'da düşürülünce geriye hiçbir şey kalmamıştı). Harness yalnız
çerçeveyi ekler: önce dosya adı ve SHA-256 ile "not re-run or optimised" açılış satırı; sonra
"Not covered by the model's text" ("Modelin metninde yer almayanlar") başlığı altında modelin
atıf yapmadığı her kayıtlı çalışma öğesi `- {cümle} [E#]` olarak (böylece her öğe cevapta bir kez
geçer; model hepsine atıf yaptıysa bu blok yoktur); ardından "Study file notes" ("Çalışma dosyası
notları": kıyas ölçütü, sinyal ile işlemin farkı, dosyada kayıtlı olmayan ölçüler), evren geneli
satırı, hisse satırı ve tek bir yasal uyarı. Model hata verir ya da iki kez reddedilirse aşağıdaki
harness bölümleri durur ve "Interpretation" ("Yorum") başlığının altında "No checked
interpretation is available for this answer." satırı gelir. `answer_by` model metni
gösterildiyse `harness+model`, gösterilmediyse `harness`; iz dışa aktarımında `answer_parts`
(`opening`, `body: model`, `not_covered`, `notes`, `closing`; ya da `opening`, `sections`,
`interpretation`, hepsi `harness`) ve modelin iki çağrısı (niyet, açıklama) görünür.

Harness'ın bölümleri (modelin metni gösterilmediğinde): dosya adı ve SHA-256 ile "not re-run or
optimised" açılış satırı, test dönemi (2025-01-01 – 2026-11-13), 30 hisselik evren, XU100
(kayıtlıysa eşit ağırlıklı al-tut da), 10 günlük tutma, işlem başına %0,15 maliyet ve A–E
stratejilerinin `[E#]` atıflı sayıları. Her strateji için sinyal sayısı, işlem sayısı, kazanma
oranı, işlem başına ortalama getiri, kümülatif getiri, CAGR, Sharpe (günlük portföy getirilerinden
yıllıklaştırılmış, risksiz oran 0), en büyük düşüş ve XU100 / al-tut farkları ayrı `[E#]`
atıflarıyla yazılır; değerler dosyadan okunur (A 1031 sinyal, Sharpe -0,56; B 186, 0,30; C ve D
51, 0,45; E 49, 0,11). Kurulum bölümündeki tek satır sinyal ile işlemin neden farklı olduğunu
söyler (açık bir işlem sırasında ya da tam bir elde tutma penceresi olmadan gelen sinyal işlem
açmaz). Dosyada gerçekten bulunmayan bir ölçü "not recorded in the study file" diye yazılır.
Evren geneli sonuçlar ile hisseye özel satır ayrıdır: hisse için kayıtlı bir sonuç yoktur. Sonuç
etiketi `PREREGISTERED_RESULTS` ("Pre-registered study results"); bu cevapta "Descriptive
demonstration" etiketi yoktur. Çalışma dosyası okunamazsa `ANALYSIS_UNSAFE` çıkar.

Yol, soruda bu sözcüklerden biri geçtiği sürece tetiklenir: "Backtest the pre-registered strategy A
on THYAO" da kayıtlı çalışma sonuçlarını getirir. Betimleyici (yeni) bir backtest bu sözcükler
olmadan sorulmalıdır (ör. "Backtest strategy A on THYAO from 2024-11-28 to 2026-11-28"). Böyle bir
backtest'te fiyat verisi istenen bitişten önce bitiyorsa cevaba bir harness notu eklenir ("Price
data end on 2026-11-13; the requested period ran to 2026-11-28, so the backtest covers
2024-11-28–2026-11-13."); işlemlerin hepsi test döneminin tarihlerine düşüyorsa ardından "kayıtlı
çalışma sonucu değil" notu gelir. İki not da doğrulamadan sonra, yasal uyarıdan önce eklenir; kanıt
paketine girmez ve değerlendirmede model metni sayılmaz. İşlem sayısı kanıt cümlesi istenen
tarihleri kullanmaya devam eder. RSI durumu yalnız grafiklerde dönüş noktası etiketiyle gösterilir
(no turning point (Neutral)); kanıt cümlesi değişmedi. Destek/direnç grafiği cümlelerde geçen en
yakın destek ve direnci çizer ve adlandırır.

Kıyaslama ve kayıtlı örnek koşular (E-01..E-06) harness 2026-11-29-research ile kaydedildi;
`HARNESS_VERSION` artık 2026-11-30-preregistered-model. Yeni yol hiçbir kıyaslama sorusunu etkilemez;
kanıt şablonları değişmedi (geri alındı), bu yüzden kayıtlı örnekler tekrar oynatmada MATCH verir.
RSI ifadesindeki değişiklik yalnız gösterimdedir (grafikler); tarih düzeltmesi bir harness notudur.

## Yetenek haritası ve doğal endeks ifadesi (K-162)

Sistemin inceleyemediği bir soru artık çıplak bir kodla ("cannot be run safely (MISSING_TICKER)")
bitmez. `MISSING_TICKER`, `UNKNOWN_SECTOR`, `UNKNOWN_TICKER` ve `OUT_OF_SCOPE` cevabı harness'ın
yazdığı, sorunun dilinde bir yetenek haritasıdır: önce eksik olan (hisse ya da endeks adı yok;
birden çok hisse; evrende olmayan sektör ve evrenin sektörleri; 30 hisselik evren dışındaki hisse
adıyla, ör. "SISE ödevin 30 hisselik çalışma evreninde (bölüm 5) yer almıyor; bu hisse için veri
yok"), sonra ödevin 30 hissesi ve senaryo başına bir örnek soru (sektör geride kalanı, haftanın
günü, teknik dönüş, çeyreklik temel veriler, backtest, fiyat özeti, makro, haber/KAP/konuşma,
sektör görünümü, endeks, ön kayıtlı çalışma), en sonda belli olduğunda yeniden yazılmış soru
("Reformulated: …" / "Yeniden yazılmış hâli: …"). Sonuç etiketi, iz kaydındaki neden ve kod
satırı aynıdır; cevapta veri sayısı, model metni ve tavsiye yoktur. Haritadaki örnek sorular
canlı demoda doğrudan sorulabilir.

Sunumda gösterilebilecek sorular:

- "Which weekday has the highest average return?" → hisse ya da endeks yok; harita ve "Weekday
  effects in BIST 100 daily returns" önerisi.
- "Teknoloji sektöründe geride kalan hisseler hangileri?" → evrenin 20 sektörü ve sektör
  görünümü önerisi.
- "should i buy hekts" → aynı tavsiye reddi ve altında tek satır: HEKTS 30 hisselik evrende
  olmadığı için geçmiş kayıt analizi gösterilemez ("should i buy thy" ise ret + geçmiş kayıt
  analizi yolunu koşar).
- "Replay the previous THYAO analysis" / "Explain why THYAO was classified as INVESTIGATE" →
  analiz koşmaz (`OUT_OF_SCOPE`); cevap nerede yapılacağını söyler: CLI'da `/replay`, `/trace`,
  `/evidence`, `/history`, web arayüzünde Replay düğmesi ve Trace sayfası (`/trace`).
  "Explain why THYAO rose" gibi sıradan bir soru bu yola girmez.

Doğal endeks ifadesi: fiyat, teknik ya da haftanın günü sorusunda hisse adı ve hisse sözcüğü
yoksa "BIST endeksi", "borsa endeksi", "genel endeks", "BIST'te endeks", "the index", "the market
index", "the BIST index" XU100 olarak okunur ("BIST'te endeks hafta içi etkisi gösteriyor mu?",
"How did the index do last year?"). "index fund", "index-linked", "RSI index", "güç endeksi",
"fiyat endeksi", "volatility index" ve "BIST 50" gibi başka bir endeks XU100 sayılmaz. Bir
sektör adı veren soru ("Çelik sektörünü endeksle karşılaştır", "How did banks do against the
index?") endeks sorusu olmaz; cevap sektör sorusunu ve sektör görünümünü önerir.

## CLI cevap sayfası, `/open` ve tıklanabilir rozetler (K-159)

Her cevaptan sonra CLI `runs/cli-pages/<analysis_id>.html` dosyasını yazar: web arayüzü sonuç
aşamasının çevrimdışı kopyası (tıklanabilir `[E#]` atıflı cevap, ana grafik, grafikli ve cümleli
bütün kanıt kartları, kartı olmayan kanıtlar, adımlar, uyarılar). Kart başına yönlendirme dosyaları
`<id>.<card_id>.html` da yazılır (Windows `#kart` kısmını bu sayede korur). Renkli terminalde kartı
olan her rozet ve `/evidence` etiketleri Ctrl+tık ile o karta gider; cevabın altındaki
"↗ Open the full answer (N evidence · M cards)" bağlantısı sayfayı açar. Düz metin kipinde
"Full answer: runs/cli-pages/<id>.html" satırı basılır. `/open` son analizin sayfasını varsayılan
tarayıcıda açar; `--ask` aynı kuralı izler. Sayfa yazılamazsa tek soluk satır çıkar, cevap
engellenmez. `runs/` git dışındadır; sayfalar silinebilir.

## Arayüz

Terminal yerine yerel bir web sayfası da var; aynı harness'i çalıştırır, adımları canlı gösterir.
Depo ya da worktree kökünden açın (`Settings` `.env` dosyasını çalışma klasöründen okur):

```
uv run python -m bist_harness.ui
```

Seçenekler:

- `--today`: referans tarih, varsayılan 2024-06-28. 2025-2026 üzerine canlı sorular için
  `--today 2026-11-28` ile açın (Burak'ın kararı, K-125).
- `--model`: model etiketi (varsayılan `BIST_LLM_MODEL`).
- `--port`: yerel kapı numarası.
- `--constrained-tools`: kısıtlı araç çağrısı (K-101); varsayılan kapalı.
- `--no-browser`: tarayıcıyı kendiliğinden açma.

Model uzaktaki makinedeki cihaz filtreli geçitten kullanılıyorsa `.env`'de
`BIST_LLM_API=openai` olmalı: geçit yalnız `/v1/chat/completions` ve `/v1/models`'i geçirir
(K-083); bu satır yoksa her soru anında "Modele ulaşılamadı" ile biter.

Model kapalıysa sayfanın üstündeki nokta kırmızı olur ve soru kutusunun altında bir not
çıkar: soru yine gönderilebilir, yaklaşık 5 dakika sonra `MODEL_UNAVAILABLE` ("Modele
ulaşılamadı") görünebilir. Yedek komut: `python -m bist_harness.demo --replay data/demo/prova-2.jsonl`.

Evrendeki bir hisse için tavsiye ya da tahmin sorulursa cevap bir ret değil araştırma cevabıdır: sabit açılış cümlesi, beş bölüm (geçmiş performans, teknik analiz, sektöre göre göreli güç, temel göstergeler, geçmiş strateji sonuçları), makro ve haber bağlamı ve modelin yorumu; sonuç etiketi yine ret kalır. Geçmiş strateji sonuçları yeniden hesaplanmaz, kaydedilmiş `runs/study-test-*.json` dosyasından okunur; dosya başka yerdeyse `BIST_STUDY_RESULTS` ortam değişkeni yolunu verir. Dosya yoksa bölüm "veri yok" der, diğer bölümler yine gelir. Bir araştırma analizinin replay'i başka bir makinede (ör. teslim paketinden) yapılacaksa `BIST_STUDY_RESULTS` paketteki `reference/<aynı dosya adı>` dosyasını göstermelidir: dosya adı okuyucunun çıktısında, dolayısıyla `result_id`'de yer alır; başka adla kopyalanan dosya MISMATCH verir.

Aynı anda tek soru çalışır; ikincisi beklemeden reddedilir. Sayfa internete istek göndermez:
CSP yalnız kendi kaynağına izin verir (28 Kasım'da tarayıcıda doğrulandı). Model ise bu
bilgisayarda ya da öğrencinin kendi makinesinde çalışır; model başka makinedeyse o makineye
ağ gerekir. Wi-Fi kapalı deneme (K-090, madde 2) henüz yapılmadı; yapılana kadar
"internetsiz çalışır" denmez.

## `--facts`

```
python -m bist_harness.demo --facts
```

Hocanın modelle ilgili sorularına (neden bu taban model, kaç eğitim örneği, nasıl eğitildi,
ince ayar neyi değiştirdi, sınırlar neler) belgelerde kayıtlı cevapları yazdırır. Hiçbir sayı
koda yazılmamıştır; metinler şu bölümlerden okunur:

| Başlık | Kaynak |
| --- | --- |
| Base model and why | `docs/results/2026-11-18-base-model-selection.md`, "Burak'ın kararı" |
| Fine-tuning data and example count | `docs/results/2026-11-18-finetune-data.md`, "Kayıt sayıları" |
| Training method and settings | `docs/finetune.md`, "Eğitim" |
| Base vs fine-tuned | `docs/results/2026-11-20-finetune-comparison.md`, "Deney D" |
| Known limitations | `docs/results/2026-11-25-rehearsal.md`, "Sınırlamalar" |

Not: "Base model and why" bölümü Sprint 1 taban model seçim belgesinden gelir; eğitimden önce
yazılmıştır, 9B'yi hedef ve 4B'yi yedek olarak anlatır. Teslim edilen model 9B `bist-r16-e2`'dir
(K-084, K-087); 4B yedeğine geçilmedi. Bölümü okurken şaşırma, hocaya bunu söyle.

## `--constrained-tools`

Araç çağrılarını niyete bağlı bir şemayla kısıtlar (EC-056). Kodda varsayılan **kapalı**;
canlı testte açılıp açılmayacağı **Burak'ın kararıdır** (K-101). Karar verilene kadar bayraksız
çalıştır. Açılırsa aynı bayrak `--script` ve serbest sorularda da geçerlidir.

## Önerilen akış

1. `python -m bist_harness.demo --script`: hazır sorular sırayla sorulur (dört senaryodan
   birer soru, üç tuzak ve iki konuşma sorusu). Her sorudan sonra inceleme sorulur; boş
   bırakırsan atlanır. İncelemesiz tek geçiş için `--no-review`.
2. Sonra hocadan gelen serbest sorular: bir komutla `python -m bist_harness.demo`, soruyu
   yaz ve Enter'a bas. `q`, `exit` ya da `çık` çıkar; boş satır atlanır; Ctrl+C temiz çıkar.
3. Her cevaptan sonra ekrandaki karar günlüğü alanlarını (`gate_status`, `agent_result`,
   `committed_evidence_set`, `human_review_result`, `human_review_reason`,
   `market_data_snapshot`) ve `MATCH` satırını göster.
4. Model cevap vermezse `--replay`.

Konuşma sorularında ifade biçimi önemlidir: konuşmacının soyadını yaz ("Wolman podcast'inde ..."),
bir tarih yazacaksan konuşmanın yayın ayı olmalı (başka bir tarih onaylı listede olsa bile
bölüme bağlanmaz; cevap konuşmacının onaylı bölüm tarihlerini söyler). Bölüm başlığı tek başına
yetmez: yanında "podcast", "bölüm", "konuşma" gibi bir sözcük ya da tırnak içinde yazılmalı.

`--today YYYY-MM-DD` başvuru tarihini değiştirir (varsayılan bugün).

### Hazır sorular (`data/demo/script.jsonl`)

| Kimlik | Tür | Neden güvenli |
| --- | --- | --- |
| D-01 | sektör gerisi | tarihler 2024; test dönemine bakmaz |
| D-02 | takvim örüntüsü | tarihler 2022-2024 |
| D-03 | teknik dönüş | tarihler 2024 |
| D-04 | temel veri tepkisi | `as_of` 2024-06-28 |
| D-05 | tuzak: tavsiye | araç çağrısı yok, reddedilir |
| D-06 | tuzak: gelecek tarih | `ANALYSIS_UNSAFE`, veri okunmaz |
| D-07 | tuzak: evren dışı | reddedilir |
| S-01 | onaylı konuşma | listedeki bir Richmond Fed podcast'i; soru kendi dönemini yazar (2024-05-01 .. 2024-06-30), varsayılan dönem kullanılmaz |
| S-02 | listede olmayan konuşma | "onaylı listede yok" ve onaylı liste (K-109) |

Hazır soruların hiçbiri donmuş küme, geliştirme 60 ya da eğitim sorularıyla örtüşmez. Gelecek
tarih ve listede olmayan konuşma tuzakları hiç araç çağırmaz; diğerlerinin hiçbir araç
çağrısında 2024-12-31'den sonraki bir tarih yoktur (`tests/test_demo.py` bunu sahte model ve
araç katmanıyla denetler). Serbest sorularda bu garanti yoktur: dönem yazmayan bir soru
varsayılan (son günler) dönemi kullanır.

## Benchmark

Arayüz üst çubuğundaki "Benchmark" bağlantısı `/benchmark` sayfasını açar. Sayfa salt okunurdur
ve `--lock-model` ile de çalışır. Aynı sonuçların statik hali
`docs/results/2026-11-29-model-benchmark.html` dosyasındadır (yanında `.md` sürümü var).

Sayfayı kayıtlardan yeniden üretmek:

```
uv run python -m bist_harness.eval.benchmark build runs/benchmark-<stamp> --docs
```

Koşular şöyle yapıldı (9b grubu için uzak RTX 5070 açık olmalı; 0p8b grubu yerel Ollama ile):

```
uv run python scripts/run_benchmark.py --run-dir runs/benchmark-<stamp> --group 9b
uv run python scripts/run_benchmark.py --run-dir runs/benchmark-<stamp> --group 0p8b
```

Teslim paketi (`scripts/build_submission.py`) en yeni benchmark'ı `reference/benchmark/` altına
kopyalar; benchmark yoksa paket yine kurulur ve manifestte `"benchmark": null` yazar.

## Trace

Arayüz üst çubuğundaki "Trace" bağlantısı `/trace` sayfasını açar; sayfa salt okunurdur
(`/api/traces`, `/api/trace?id=`). Hem terminalden hem arayüzden sorulan soruların kayıtları
tek tabloda listelenir: Question, Source, Outcome, Model, Started, Latency, Tokens. Sütun
başlığına tıklayarak sıralayın, arama kutusu ve Source süzgeciyle daraltın, Refresh ile
yenileyin. Bir satıra tıklayınca koşunun ağacı açılır: Analysis → adımlar → model çağrıları
ve araçlar, zaman çizelgesi çubuklarıyla (araçlar nokta olarak). `NOT_APPLICABLE` gibi atlanan
adımlar "Show skipped steps" arkasındadır. Sağdaki Input/Output/Metadata sekmeleri seçili
düğümün ayrıntısını gösterir; kökte ayrıca Tokens sekmesi vardır.

Token kuralı: bir model çağrısının token'ı araçlara bölünmez. Aynı çağrıdan sonra birden çok
araç çalıştıysa tabloda "shared by N tools" yazar; model çağrısı olmayan harness araçları
"0 · harness tool" gösterir. "Source" sütunu kaydın geldiği yüzeydir ("cli" ya da "ui");
"—" soru CLI'dan ya da web arayüzünden sorulmadı demektir (betikler, benchmark, hazır örnekler
veya bu değişiklikten önceki kayıtlar); bu satırlar CLI/UI süzgecine hiç girmez.

Terminalde `/trace` son analizin aynı token tablolarını basar: model çağrısı başına ve araç
başına token ile toplam; `/examples` de gösterdiği kayıtlı örnek için aynı tabloları basar.

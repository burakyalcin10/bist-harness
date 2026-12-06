# Cevap kalitesi tasarımı: yargıda hüküm, araç çıktıları, planlı yol turları (6 Aralık 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Durum: Burak yönü onayladı ve seçimleri bana bıraktı ("en iyisi hangisiyse … onu seçip başlayalım",
6 Aralık). Karar günlüğünde K-179; planlı yol kararları G-35 – G-40. Dal `sprint-10-dev`
(`.worktrees/sprint-10`, main `11aa6e0`'dan). Main ve sunumda çalışan sistem, Burak birleştirmeyi
isteyene kadar değişmez.

## Neden

Set 7'nin güncel koddaki koşusu (`runs/wsp3/heldout7_k175.jsonl`, 98/178) soru soru teşhis edildi.
12 soru ayrıca modelden bağımsız olarak pandas ile cevaplandı; referans 9/12 soruda birebir tuttu.
Kalan farklar tanımdan geliyor: X02'de olay birleştirme, X07'de Bollinger std ddof, X10'da hacim
ortalamasına günün dahil olması.

80 kayıp puanın dağılımı:

| Katman | Puan |
|---|---|
| Harness akışı | 41 |
| Şemadaki örnek | 17 |
| Araç çıktısında eksik ölçü | 15 |
| Tanım farkı / puanlayıcı | 5 |
| Açıklama | 2 |

Koşul kurma kusuru (WSP-2/3'ün hedefi) bu kayıpların küçük bir parçası.

Puanlayıcının görmediği en büyük kusur yargı alt sorularında. Set 7'de 10/10 yargı alt sorusu
hükümsüz kaldı; setler 1–4'te 29 yargı alt sorusunun en az 21'i. Son cevap şu satırı taşıyor:
"Model bu soru için kanıtı tekrarladı, yeni bir okuma yazmadı".

Nedeni şu: yargı turu eski açıklama istemini kullanıyor ("yalnız kanıtı açıkla"). İstemde hüküm
isteyen bir satır yok. İnce ayarlı model her kanıt satırını tekrarlıyor (K-153), harness de
tekrarları siliyor. Hoca canlı soruda tam bu kısmı ("hangisi daha güvenilir", "anlamlı mı")
okuyacak.

## Hedefler

1. **Yargı (G-35):** her JUDGEMENT alt sorusu, kanıtı yeterliyse modelin yazdığı bir hükümle
   başlar. Hüküm, sorunun sorduğuna doğrudan cevaptır (evet/hayır, hangisi, aynı mı). Gerekçe
   kanıt etiketli cümlelerle gelir.
2. **Araç çıktıları (G-36):** `window_stats` çıktısına üç ölçü eklenir:
   - her hissenin karşılaştırılan hisseye göre fazla getirisi (bugün yalnız ilk hisse için);
   - en büyük düşüşün zirveye dönüş tarihi;
   - yıllıklandırılmış volatilite.
3. **Dönem bağlama (G-37):** bir alt soru, önceki çağrının bulduğu bir aralığı ("bu düşüş", "aynı
   tarih aralığı") ve o aralıktan sonraki N işlem gününü dönem olarak kullanabilir.
4. **Tür kilidi (G-38):** EXTREMES alt sorusu olay taramasına da ulaşabilir ("olaylar arasından
   en iyi ve en kötü" X07'de EXTREMES okundu ve `scan_events` hiç sunulmadı).
5. **`split` örneği (G-39):** şema, hissenin kendi hareketli ortalamasına göre ayırmayı da
   örnekler (X02 XU100'ü kopyaladı).
6. **Yinelenen çağrı (G-40):** bir alt sorunun tek çağrısı başka bir alt sorunun çağrısıyla
   aynıysa model bir kez uyarılır (X08'de ölüm kesişimi altın kesişimin çağrısıyla "cevaplandı").

## Hedef dışı

- **Referans emsaller (GARAN, ISCTR, YKBNK).** Burak'ın 3 Aralık kararı: hocanın soruları evren
  içi. Plan ve gate onları dışarıda tutmaya devam eder.
- **İnce ayar ya da WSP ile yargı öğretmek.** Önce istemin ne kadar götürdüğü görülür (K-178).
- **`find_divergences` için birden çok ufuk ve iki hisse arasındaki fark serisi.** Değerleri küçük,
  ikisi de araç çağıran istemin metnini değiştiriyor.
- **Planlayıcı isteminin değişmesi.** Her sorunun planını kaydırır, en geniş risk.
- **Puanlayıcının yeniden yazılması.** Yargı ölçüsü ayrı bir sayaçla gelir.

## Başarısızlık sayılanlar (teknik olarak çalışsa bile)

- **Hükmü harness'in yazması.** Bu modelsiz cevap yolu olur; Burak reddetti. Hüküm her zaman
  modelin cümlesidir. Harness yalnız düzenler, doğrular ve tekrarları siler.
- **Hükümde araç çıktısında olmayan bir sayı.** Sahte yanıt, 0 puan. Doğrulayıcı aynen kalır.
- **Kanıtın kapsamadığı bir tarafa hüküm.** X08'de ölüm kesişimi hiç hesaplanmadı. Hüküm o zaman
  karşılaştırmanın yapılamadığını ve neyin eksik olduğunu söylemeli.
- **Tavsiye ya da tahmin dili.** Hükümler geçmiş zamanla yazılır. Doğrulayıcı "yükselir" gibi geniş
  zamanı ve "önerilir" kalıbını yakalıyor.
- **Sayı eşleşmesinin düşmesi.** Pratik setlerinde (set 1–4, şimdiki koddaki taban 443/669) sayı
  eşleşmesi düşüren bir değişiklik geri alınır (Burak'ın kuralı).

## Kısıtlar

- K-163 "model önce": harness modelin çalıştırılabilir okumasını yeniden yazmaz, veto etmez.
  G-40 çağrıyı değiştirmez; yalnız bir kez sorar, ikinci cevabı olduğu gibi kabul eder.
- 9B istem metnine çok hassas. K-176 tek bir şema eki ile X02'yi `no_call`'a çevirmişti. Bu yüzden:
  - araç çağıran turların istemine ve şemalarına dokunan her değişiklik (G-37 – G-40) ayrı
    commit'te, kendi başına ölçülür;
  - G-35 ve G-36 araç çağıran istemlere dokunmaz.
- Set 8 (`cb54438`) temiz ölçüm setidir: en sonda bir kez koşulur, ayarlamada kullanılmaz.
  Set 5 – 7 görüldü; set 7 yalnız teşhis amaçlı yeniden koşulabilir. Ayarlama setleri: set 1–4.
- Soru metni kaynak koda ya da testlere girmez; testler yapay cümleler kullanır.
- TDD; `git add` açık yollarla; push ve birleştirme yalnız Burak isteyince.

## Yaklaşımlar

### Yargı turu (G-35)

| Yaklaşım | Ne değişir | Artı / eksi |
|---|---|---|
| A. Yalnız istem | Yargı turuna ayrı sistem istemi (hüküm ilk cümlede, geçmiş zaman, etiketli gerekçe, eksik tarafı söyleme). JSON şeması aynı | En küçük değişiklik. İnce ayarlı model tekrar alışkanlığını sürdürebilir |
| **B. İstem + hüküm alanı (seçilen)** | A'ya ek olarak bu turun şeması `{"action", "verdict", "reasons"}` olur. Ollama şemaya uymayan çıktıya izin vermez, model hüküm alanını boş geçemez | Hükmü yapısal olarak zorlar. Biraz daha kod |
| C. Harness hükmü hesaplar | — | Elendi: modelsiz cevap yolu |
| D. İnce ayar / WSP | — | Elendi: sunumdan önce yetişmez, istemin etkisi görülmeden ağırlığa dokunmak K-178'e ters |

B seçildi, ama koda geçmeden önce A ile B aynı girdiler üzerinde yarıştırılır. Pratik setlerindeki
yargı turlarının girdileri bir kez kaydedilir, iki istem bu kayıt üzerinde koşar. Daha çok geçerli
hüküm ve daha az ret getiren kodlanır. B kazanmazsa A kodlanır; bu bir ölçüm sonucudur, yeniden
karar değil.

### Araç çıktıları (G-36)

Seçilen yol: üç ölçü de yalnız çıktıya ve kanıt cümlelerine eklenir; araç şeması ve açıklaması
değişmez. Böylece araç çağıran istem bayt bayt aynı kalır. Bunun yerine şemaya bir `VOLATILITY`
ölçüsü eklemek düşünüldü ama elendi; K-176 tipi kayma riski taşıyor.

- **Fazla getiri:** `compare_with` verildiyse her hisse için, karşılaştırılan her hisseye göre
  hesaplanır (karşılaştırılan hissenin kendisi hariç). `compare_with` yoksa bugünkü davranış
  sürer: ilk hisse diğerlerine göre.
- **Zirveye dönüş tarihi:** `MAX_DRAWDOWN` istendiğinde `recovery_date` eklenir. Bu, dibin
  ardından dönem içinde kapanışın zirve kapanışına eşit ya da üstünde olduğu ilk gündür; dönem
  içinde dönmediyse `null`.
- **Volatilite:** `MAX_DRAWDOWN` istendiğinde dönemin yıllıklandırılmış volatilitesi
  `volatility_pct` olarak eklenir. Tanım: dönem içi günlük kapanış getirilerinin örneklem std'si
  (ddof=1) × √252 × 100. Volatilite risk ölçüsü olduğu için yalnız en büyük düşüşle birlikte
  verilir (benim kararım), her getiri cümlesine eklenmez.
- **Kanıt cümleleri:** dönüş tarihi en büyük düşüş cümlesine eklenir ("… dibine (X); zirve
  kapanışına D'de döndü" ya da "dönem sonuna kadar zirve kapanışına dönmedi"). Volatilite kendi
  cümlesini alır. Fazla getiri cümleleri her hisse için yazılır; anahtar `ticker`'ı içerir, çünkü
  bugünkü `excess[period|versus]` anahtarı birden çok hissede çakışırdı.
- Çıktının `definition` metni yeni tanımları anlatır. Bu metin kanıttır, araç çağıran istem değil.

### Dönem bağlama (G-37)

Bugünkü durum:
- Sistem istemi "Use the sub-question's tickers and periods" diyor.
- G-34'ün aralık listesi kullanıcı mesajında, daha zayıf bir öneri olarak duruyor.
- "Dipten sonraki 30 işlem günü" hiçbir araçla ifade edilemiyor.

| Seçenek | Değerlendirme |
|---|---|
| Ortak dönem şemasına (`_PERIODS`) "start + N işlem günü" eklemek | Elendi: bütün planlı araçların şemasını, yani bütün turları değiştirir |
| **Yalnız önceki çağrının aralık bulduğu turlarda değişiklik (seçilen)** | Aşağıda |

Seçilen yolda iki şey değişir. İkisi de yalnız aralık listesi olan turlarda devreye girer, öbür
turların istemi aynı kalır.

- Sistem istemindeki dönem cümlesi şuna döner: "Use the sub-question's tickers; for its period use
  the sub-question's periods, or a date range listed in the user message when the sub-question
  asks about that move or range."
- Listede her aralığın bitişinden sonraki 5, 10, 20, 30 ve 60. işlem günlerinin tarihleri yazılır.
  Bu bir takvim yardımıdır; seçimi model yapar. 30 listede çünkü hocanın soru kalıplarında geçiyor
  (Q16). Bunun set 7'ye ayar riski var; temiz kontrol set 8'de yapılır.

### Tür kilidi (G-38)

| Seçenek | Değerlendirme |
|---|---|
| Planlayıcı istemi EXTREMES/EVENTS ayrımını daha iyi yapsın | Elendi: her planı kaydırır |
| **`KIND_STATES["EXTREMES"]`'e `RUN_PATTERN_AND_REVERSAL_ANALYSIS` eklemek (seçilen)** | Aşağıda |

Seçilen yolda EXTREMES alt sorusu tarama turunu da alır. Model gerekirse `scan_events`'i çağırır,
gerekmezse çağrısız geçer. `KIND_TOOLS["EXTREMES"]`'e `scan_events` eklenir ki öğeleri grubun
başında gelsin. Risk: G-11'in gördüğü gürültü çağrıları. Yalnız EXTREMES alt sorusu olan sorular
etkilenir ve ölçülür.

### `split` örneği (G-39)

`scan_events` şemasındaki `split` açıklaması, hissenin kendisini ve piyasayı birlikte örnekler.
"Another ticker" ifadesi yerine şöyle bir şey yazar: "the scanned stock itself (its own 200-day
average) or another ticker such as XU100 (the market)". Somut bir hisse kodu örneklenmez, model onu
kopyalayabilir. Bu metin her tarama turunu değiştirir; bu yüzden en son ve tek başına ölçülür.

### Yinelenen çağrı (G-40)

| Seçenek | Değerlendirme |
|---|---|
| Önceki alt soruların çağrılarını her turda listelemek | Elendi: çok alt sorulu her sorunun turunu değiştirir |
| **Yalnız tekrar anında bir kez sormak (seçilen)** | Aşağıda |

Bir turda modelin bütün geçerli çağrıları, aynı durumda başka bir alt soruya bağlanmış çağrılarla
aynıysa, model bir kez şu mesajla yeniden sorulur:

> "This is the same call S1 used. If {sub} asks for something S1 does not (another condition,
> direction, ticker or period), make that call; if the same call answers {sub}, repeat it."

Model aynı çağrıyı tekrarlarsa bugünkü gibi bağlanır. Meşru paylaşımlar (S1 olayları listeler, S2
aynı olayların getirisini sorar) bir model çağrısına mal olur ama sonuç değişmez. Etkilenen
sorular taban kayıtlarındaki paylaşımlı bağlardan bilinir.

## Ölçüm

**Taban:**
- Set 1–4: `runs/night-20261206/heldout{,2,3,4}_k175.jsonl` (K-174 + K-175, main ile aynı kod),
  443/669.
- Set 7: `runs/wsp3/heldout7_k175.jsonl`, 98/178.

**Belirlenimcilik:** Model Ollama'da belirlenimci; istemi değişmeyen bir soru aynı çıkar (K-177'de
doğrulandı). G-37 – G-40'ta yalnız istemi değişen sorular yeniden koşulur. Bu sorular taban
kayıtlarından seçilir: aralık listesi olan turlar, EXTREMES alt soruları, paylaşımlı bağlar,
tarama turları. Seçim betikle yapılır ve listesi kayda geçer.

**Ölçüler:**

| Ölçü | Tanım |
|---|---|
| Hüküm oranı | Yargı paragraflarından "okuma yok", "hesaplanamıyor" ya da yedek metin olmayanların payı |
| Hüküm doğruluğu | Elle: hüküm, referansın sayılarıyla tutarlı mı? |
| Sayı eşleşmesi | Mevcut puanlayıcı |
| Retler ve yedek metne düşen paragraflar | Kayıttan sayılır |

**Kabul kuralı:** bir değişiklik şu üç koşul birlikte sağlanırsa kalır:
- hedef ölçüsü pratik setlerinde iyileşir;
- sayı eşleşmesi düşmez; düşüş varsa nedeni soru soru açıklanır ve Burak'a sorulur;
- yeni ret ya da yedek metin gelmez.

Kalmayan değişiklik geri alınır, kayda geçer.

**Bitiş:** kalan değişikliklerle set 8 bir kez koşulur (temiz ölçüm). Set 7 teşhis amacıyla yeniden
koşulup bağımsız cevaplarla karşılaştırılır.

## Benim kararlarım (yazım sırasında kapatılan açıklar)

- **G-35 metni:**
  - Harness, `verdict` ve `reasons`'ı alt alta birleştirir.
  - Sabit uyarı satırını (`DISCLAIMER`) doğrulamadan önce kendisi ekler. Set 7'deki retlerin çoğu
    bu satırın unutulmasıydı; satır model içeriği değildir.
  - Doğrulayıcı geri kalan her şeyi bugünkü gibi denetler: her cümlede etiket, sayılar, tavsiye
    dili, şirket adları.
  - `action` alanı şemada kalır (seçilebilir etiketler), yargı paragrafında kullanılmaz; bugünkü
    alt soru turları da kullanmıyor.
- **G-37 takvimi:** XU100'ün işlem günlerinden okunur. Veri sonundan sonraya düşen tarih yazılmaz.
- **G-40'ın kapsamı:** yalnız koşul durumlarında, `RUN_PATTERN_AND_REVERSAL_ANALYSIS` ve
  `RUN_BACKTEST`. `CALCULATE_TECHNICALS`'ta aynı `indicator_values` çağrısının paylaşılması
  çoğunlukla meşru; `LOAD_MARKET_DATA` bu turda kapsam dışı.
- **Ölçüm sırası:** G-35 → G-36 → G-37 → G-38 → G-40 → G-39. Değişiklikler üst üste eklenir;
  her biri bir öncekinin kayıtlarına göre karşılaştırılır. Etkilenmeyen sorular bir önceki kayıttan
  taşınır. G-39 en geniş etkili olduğu için en sonda.

## Kurucuya kalanlar

- Yargı isteminin cümle cümle metni. Deneme bunu belirler; Burak isterse kendisi düzenler.
- Kanıt cümlelerinin Türkçe/İngilizce kelimeleri; mevcut cümlelerin üslubu izlenir.
- Etkilenen soruları seçen betiğin ayrıntıları.

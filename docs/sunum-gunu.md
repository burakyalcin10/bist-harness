# Sunum günü (8 Aralık 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Sunumda çalışan sistem: `main` (sprint 10 birleştirildi, K-179). Model `bist-r16-e2`
(teslim edilen LoRA adaptörü, değişmedi). Ayrıntılar: `docs/demo.md`.

## Sabah, sunumdan önce

1. 5070'li makine açık olmalı. Arayüzün üstündeki nokta yeşilse model ulaşılabilir.
2. Dizüstünde GoodbyeDPI kapalı olmalı; açıkken geçide bağlantı kurulamıyor.
3. Açık kalmış eski `bist` terminallerini ve arayüz sunucusunu (port 8765) kapat, yeniden aç.
4. Sunum terminalinde bir kez dene:
   - Türkçe harfli bir soru yaz (ç, ğ, ı, ş) ve harfler bozulmadan görünsün.
   - `çık` yazınca kapansın.

## Komutlar (PowerShell, her klasörden)

| Komut | Ne açar |
|---|---|
| `bist` | Terminal arayüzü: ana checkout, `bist-r16-e2`, referans tarih 2026-11-28; `/model` ile başka modele geçilebilir |
| `bist-ui` | Web arayüzü, aynı ayarlarla; tarayıcı kendiliğinden açılır |

Burak'ın kararı (7 Aralık gece): `--lock-model` kullanılmıyor; denenen diğer modeller (WSP
denemesi dahil) `/model` ile canlı gösterilecek. Teslim modeli dışındaki modele geçince "Not the
delivered model" uyarısı çıkar; o modelin cevabı teslim sisteminin cevabı değildir. Hoca
sorularından önce `/model` ile `bist-r16-e2`'ye dön. `/report` her cevabın modelini kayıttan
yazar.

Arayüz `--today` olmadan açılırsa varsayılan tarih 2024-06-28 olur. O zaman 2025–2026
soruları "gelecek tarih" diye reddedilir. `bist-ui` bunu kendisi ayarlıyor.

## Hocanın göndereceği sorular: cevabı iletme

1. `bist` aç (model `bist-r16-e2` olmalı; `/model` ile kontrol et), soruyu yapıştır, cevabı bekle.
2. `/report` yaz. Üç dosya çıkar: `runs/reports/<AN-…>.txt`, `.html` ve `.pdf`.
3. Teams mesajına `.txt` dosyasının içeriğini yapıştır; `.pdf`'i ek olarak koy.

Metin ve PDF cevabı kayıttan alır ve kelimelerini değiştirmez. Analiz kimliği (AN-…)
ikisinde de yazar; hoca sorarsa `/replay` aynı araç çağrılarını yeniden koşar. Daha önceki
bir cevap için `/report AN-…`. Kısa bir soruda tek komut da olur:
`bist --ask "<soru>" --report`. Uzun ve tırnak içeren sorularda etkileşimli yol
daha güvenli.

## İki yol: hazır örnekler ve canlı soru

Harness'ın iki cevap yolu var:

- **Senaryo yolu:** ödevdeki dört senaryo için kuruldu (sektör gerisi, takvim örüntüsü,
  teknik dönüş, temel veri tepkisi), artı backtest ve makro.
- **Planlı yol:** model önce soruyu alt sorulara böler; her alt soru kendi araçlarını ve
  paragrafını alır. Hocanın diğer gruplara sorduğu çok parçalı serbest sorular için kuruldu.
  CLI ve arayüzün varsayılanı bu.

Aynı 6 örnek senaryoda (7 Aralık, aynı model):

- Senaryo yolu 6 sorunun 6'sında soruyu doğrudan cevapladı.
- Planlı yol 2'sinde doğrudan cevapladı:
  - E-01 ve E-05'te ilk alt soru "hesaplanamıyor".
  - E-02 ve E-04 hedef dışı.

Buna karşılık tutulmuş setlerde (çok parçalı sorular) planlı yol açıkça daha iyi. Set 8'de
son kod 294/459 aldı.

Burak'ın kararı (7 Aralık):

- **Hazır örnekler senaryo yolundan kaydedildi** (`BIST_PLANNED_PATH=0`). Bu
  `runs/examples-20261207/summary.md`'de ve teslim paketinin README'sinde yazıyor.
- **Canlı soru varsayılan planlı yoldan gider.**

Hocaya bunu açıkça söyle. İki yol da aynı modeli, aynı araçları ve aynı doğrulayıcıyı
kullanır; fark yalnız soruyu bölme biçimi.

## Beklenen süre

- Senaryo yolunda bir cevap 8–45 sn sürer.
- Planlı yolda tek parçalı bir soru 30–70 sn sürer.
- Planlı yolda çok parçalı bir soru set 8'de ortalama 1 dk 40 sn sürdü, en uzunu 2,5 dk.

Hocaya baştan "bir cevap 1–2 dakika sürebilir" de.

## Söylenecek doğru iddia (internet)

Şöyle söyle:

- Araçlar soru anında ağa çıkmaz; bütün veriler yerel anlık görüntüden okunur.
- Model bulutta değil, kendi 5070'imizde çalışır. Dizüstü ona özel bir geçitle bağlanır.

"İnternetsiz çalışır" deme. Wi-Fi kapalı deneme yapılmadı (karar günlüğü madde 14).

## Dürüst sınırlar (sorulursa)

- **Yargı alt soruları** ("aynı şekilde mi çalıştı?") hükümle cevaplanmıyor; model kanıt
  satırlarını tekrar ediyor.
  - İstem yolu denendi ve kalmadı (G-35).
  - Ağırlık düzenlemesi denendi; ön koşul kapısından geçmedi (WSP-4, K-180,
    `docs/results/2026-12-07-wsp4.md`).
- **Evren** ödevdeki 30 hisse. Başka bir hisse sorulursa standart ret mesajı gelir.
- **Uzunluk:** model, verilen her kanıt satırını kopyaladığı için cevaplar uzun. 7 Aralık
  gece tekrarlanan satırlar azaltıldı (G-41, G-42; PGSUS uyumsuzluk sorusu 8.917 → 2.976
  karakter).
- **Kullanıcı kuralı testi** (`backtest_rule`) işlem sayısını, kazanma oranını, maliyet
  sonrası getiriyi ve al-tut farkını verir. **Sharpe ve maksimum düşüş** yalnız ön kayıtlı
  stratejilerde (`run_backtest`) var; kullanıcı kuralı için hesaplanmıyor.
- **Model argümanları:** model kurala soruda olmayan bir en uzun tutma süresi koyabiliyor
  (TUPRS denemesinde 20 gün) ya da çıkış koşulunu girişe ekleyebiliyor. Araç sayıları
  modelin verdiği argümanlarla doğrudur; argümanlar iz kaydında görünür.
- **Kapsam dışı:** model "rapor/çıktı üret" biçimli bir soruyu kapsam dışı sayabiliyor.
  Soru evrenden hisse anıp sistemin çıktı dilini kullanıyorsa (etiket kodu, PASS/HARD_BLOCK,
  E1/E2, kanıt seti, gözlenen bağlam) harness analizi planlı yoldan koşar (G-44); START
  kaydında modelin ilk okuması (`model_scenario`) durur. Bu sözler olmadan sorulan bir soru
  yine kapsam dışı dönerse, soruyu "X için … analizi yap" diye yeniden sor.
- **Soru sınırı** 2000 karakter (G-43; önceden 500'dü).
- **Plan turu her koşuda aynı çıkmıyor:** sıcaklık 0 ve sabit tohuma rağmen aynı soru iki
  koşuda farklı alt sorular ve dönemler alabiliyor (KRDMD/PGSUS sorusu: `AN-69bf9461ca6a` ve
  `AN-71d6ee621087`). Bir koşuda tek günlük dönem çıktığında bütün araçlar reddediyordu ve
  alt sorular "hesaplanamıyor" diyordu; artık o gün itibarıyla senaryonun varsayılan
  dönemiyle koşuyor (G-46). Bir alt soru yine "hesaplanamıyor" derse soruyu bir kez daha
  sormak farklı bir plan verebilir; ikisi de kayıtta kalır.
- **Tutulmuş sette ölçülmedi:** 7 Aralık gece yapılan G-41–G-46 değişiklikleri canlı
  koşular ve test takımıyla denendi, set 8 ölçümünden sonra geldi.

## Arıza yedeği

- **Kart düşerse:** ekran kararır, fanlar tam hıza çıkar ve arayüzün noktası kırmızı olur.
  - Önce SSH ile yeniden başlatma denenir.
  - Kart gelmezse makinenin elektriği kesilip açılmalı; bunu yalnız abin yapabilir.
- **Bu sırada hazır örnekleri göster:** her örneğin tam iz kaydı JSON olarak duruyor
  (`runs/examples-20261207/` ve teslim paketinde `traces/`).
- **Modelsiz gösterim:** `python -m bist_harness.demo --replay data/demo/prova-2.jsonl`.
  Çıktı "(recorded run, not live)" ile başlar; hocaya bunun bir kayıt olduğunu söyle.

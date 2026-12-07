# WSP-4 tasarımı: 9B, yargı turunda hüküm — hesaplanmış sıra-1 düzenleme (6 Aralık 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Durum: denendi, ön koşul kapısından geçmedi (7 Aralık, K-180; sonuç
`docs/results/2026-12-07-wsp4.md`). Burak 6 Aralık'ta onaylamıştı; plan
`docs/superpowers/plans/2026-12-06-wsp4.md`. Kollar dışa aktarılmadığı için ön kayıt yazılmadı ve
teslim modeli değişmedi.

## Neden

Planlı yolda bir `JUDGEMENT` alt sorusu ("strateji iki dönemde de çalıştı mı?", "sektörüne
göre güçlü mü?") kendi açıklama turunu alır. Model bu turda kanıt satırlarını tekrar ediyor,
hüküm yazmıyor:
- tabanda set 1–4 ve set 7'nin 39 yargı alt sorusunun hiçbirinde hüküm yok (elle okuma,
  `docs/results/2026-12-06-answer-quality.md`);
- istem yolu denendi ve kalmadı (G-35): en iyi turda 27 yargı turunda 2 doğru, 3 kanıtın
  göstermediği tarafa verilmiş hüküm, ayrıca 11 ret ve 4 yedek metin.

Hükmü harness yazamaz (K-163; modelsiz cevap yolu yok). Burak'ın kararları (6 Aralık):
- "fine tune etmek yok, wsp ile halledebilirsek halledelim";
- yöntem olarak 2. yol, yani betikle hesaplanan hedefli düzenleme;
- set 8 temiz ölçümü sprint 10 harness'ı ve WSP için ortak kullanılır, set 9 yazılmaz;
- son tarih salı, 8 Aralık.

## Hedef davranış

Taban biçimindeki yargı turunda (harness değişmez: `_sub_prompt`, `{"action",
"explanation"}` şeması, 10 satırlık parçalar) açıklamanın ilk cümlesi soruyu kanıttan
cevaplar. Kanıt bir kıyasın yalnız bir tarafını kapsıyorsa model kıyasın yapılamadığını ve
hangi kanıtın eksik olduğunu söyler. Her kelimeyi model yazar.

## Sayım

Birim, yargı alt sorusunun paragrafıdır: harness'ın tekrar satırlarını attığı hâli, her kolda
harness'ın ürettiği şekliyle.

- **Hüküm (sayaç):** `scripts/plan_first_judgements.py`. Boş değil, kopya notu değil,
  yalnız kanıt cümlesi değil, soru değil.
- **Hüküm (elle):** sayacın hüküm saydığı her paragraf okunur ve üç sınıftan birine girer:
  - doğru: kanıta ve referansa uyuyor;
  - yanlış ya da desteksiz: kanıtın göstermediği tarafa hüküm, kanıtla ya da referansla
    çelişen hüküm;
  - cevap değil: sorunun kopyası, öncülün tekrarı, etiket listesi, koşullu varsayım.
- **Ret ve yedek metin:** yargı turlarında ve bütün turlarda ayrı ayrı.

Elle okuma kör yapılır. Bir betik paragrafları kol adı olmadan, karışık sırada ve rastgele
kimliklerle yazar. Eşleme ayrı bir dosyada durur ve okuma bitince açılır. Okuyan Claude'dur;
Burak istediği paragrafı yeniden okuyabilir.

## Hedefler, hedef dışı, başarısızlık sayılanlar

- **Hedef:** düzenlenmiş modelin (W) temiz setlerde doğru hükmü, düzenlemesiz modele (L*) ve
  aynı büyüklükteki rastgele düzenlemeye (R) göre ön kayıtlı kuralla artırıp artırmadığını
  dürüstçe ölçmek. Kural sağlanırsa `bist-r16-e2wsp4` sunum modeli olarak Burak'a önerilir.
- **Hedef dışı:**
  - harness'ı WSP-4 için değiştirmek;
  - plan turu ve araç turları;
  - teslim edilen modeli kendiliğinden değiştirmek.
- **Başarısızlık sayılır, teknik olarak çalışsa bile:**
  - hüküm sayısı artarken yanlış ya da desteksiz hükmün de artması;
  - araç turlarının ya da sayı eşleşmesinin bozulması;
  - set 7 ya da set 8 turlarının yön, anahtar veya ayar hesabına girmesi;
  - kuralın sonuç görüldükten sonra değiştirilmesi.

## Kısıtlar

- Gradyan yok, eğitim yok; yalnız ileri geçiş ve kapalı biçimli bir hesap.
- Yalnız `Model.editable()` tensörleri değişir (`mlp.down_proj`). Gömme, çıkış katmanı ve son
  norm yasak. Her düzenleme `check_edit`'ten geçer.
- Sistemde bulut yapay zekâsı yok. Hesap 5070'li makinede, Claude'un yazdığı betikle,
  geliştirme zamanında yapılır.
- 5070'li makinenin adresi, adı ve SSH takma adı hiçbir dosyaya yazılmaz.
- Soru metni kaynak koda ve testlere girmez; testler sentetik cümle ve küçük rastgele modelle
  çalışır. TDD.
- Önceden kaydedilmiş çalışma (K-064) yeniden koşulmaz. Push, merge, tag push yok.
- Transformers ile Ollama GPU'yu paylaşamaz (12 GB): Ollama işleri ile vekil işleri sırayla
  koşar.

## Yaklaşımlar

1. **Düzenleyici oturum (WSP-1/2 yöntemi).** Bir alt ajan pratik turlarını görür ve geçiş
   bütçesi içinde ağırlığı kendisi değiştirir.
   - Artı: projenin WSP tanımına birebir uyar.
   - Eksi: sonuç oturuma bağlı; WSP-1'de düzenleyiciler beceri yerine olgu eklemişti.
     Oturum başına yaklaşık 1,5 saat; salıya bir W ve bir R ancak sığar.
2. **Hesaplanmış sıra-1 düzenleme (seçilen, Burak 6 Aralık).** Modelin kendi
   aktivasyonlarından bir yön ve bir anahtar hesaplanır, tek bir `down_proj`'a sıra-1 ekleme
   olarak yazılır.
   - Artı: hızlı ve tekrarlanabilir; rastgele kontrolü kurmak kolay; anahtar seçiciliği
     ölçülebilir.
   - Eksi: biçimi düzeltir, ama eksik tarafı fark etmeyi öğretip öğretmeyeceği belirsiz.
3. İnce ayar (LoRA). Burak dışarıda bıraktı.

Yönün kaynağı için 2. yolun içinde üç seçenek vardı:

- **a. Talimat farkı (seçilen).** Aynı yargı turu iki kez çalıştırılır: taban sistem
  istemiyle ve G-35'in A kurallarıyla (`judgement_prompt(..., "A")`). İki çalıştırmada aynı
  cevap belirteçleri verilir. İki durum arasındaki kalıntı akışı farkı yöndür. Kurallar zaten
  kodda; "eksik tarafı söyle" (d) dahil. Hiçbir metin Claude'dan gelmez.
- **b. Claude'un yazdığı örnek hükümler.** Reddedildi. Claude'un içeriği ağırlığa girer;
  WSP-1'deki olgu ekleme riskini taşır ve model-önce ilkesine ters düşer.
- **c. Modelin B varyantında kendi yazdığı hükümler.** Reddedildi: yalnız 4 gerçek hüküm var,
  2'si doğru.

## Düzenlemenin biçimi

Bir katmanda, ℓ:

```
W'_ℓ = W_ℓ + α · u kᵀ̂        k̂ = C⁻¹k / (kᵀC⁻¹k)
```

- **Konumlar (P):** modelin taban cevabındaki `explanation` değerinin açılış tırnağı ve onu
  izleyen ilk 8 belirteç. Hüküm ile tekrar arasındaki seçim burada yapılıyor. Her iki durum da
  modelin kendi taban cevabıyla zorlanır, böylece konumlar hizalı kalır.
- **Yön (u):** set 1–2'nin yargı turlarında, P'deki ℓ katmanı çıkışının (kalıntı akışının)
  ortalama farkı: A kuralları eksi taban. Normlanmaz: α = 1, talimatın ortalama etkisini
  yeniden üretir.
- **Anahtar (k):** aynı turlarda, taban durumunda, P'deki `down_proj` girdisinin ortalaması.
- **Kovaryans (C):** bir referans örneğin bütün konumlarındaki `down_proj` girdilerinin
  ikinci momenti, artı λI. Örnek: set 1–2'nin yargı dışı açıklama turları ve WSP-2 pratik
  setinin set 1–2'den gelen araç turları.
  - Etkisi (ROME'daki gibi): düzenleme, k üzerindeki etkisi sabitken referans dağılımdaki
    ortalama etkisi en küçük olan sıra-1 düzenlemedir. Yani yargı bağlamında devreye girer,
    araç turlarında olabildiğince sessiz kalır.
- **Ölçek (α) ve katman (ℓ):** set 3–4'te seçilir (aşağıda).

Gerçekleşen düzenleme bf16'ya yuvarlanmış hâlidir. Küçük girdiler yuvarlamada kaybolabilir.
Bu yüzden şu kontrol yapılır:
- gerçekleşen ΔW·k, istenen α·u ile karşılaştırılır;
- kosinüs ≥ 0,95 ve norm oranı 0,8–1,2 değilse delta tohumlu stokastik yuvarlamayla yazılır
  ve kontrol yeniden yapılır.

R, gerçekleşen düzenlemeyle eşleşir.

## Setler ve kullanımları

| Set | Kullanım | Yargı alt sorusu (taban) |
| --- | --- | --- |
| 1–2 | u, k ve C hesabı (G-35'in yakalanmış girdileri, `runs/sprint10/probe/inputs_heldout{,2}.pkl`) | 16 |
| 3–4 | α ve ℓ seçimi, ön koşul kapısı, sadakat kontrolü | 13 |
| 1–4 | koruma: harness sayı eşleşmesi, ret, yedek metin (W ile L*) | 29 |
| 7 | değerlendirme (hesaba ve ayara girmez; görülmüş ama dokunulmamış) | 10 |
| 8 | değerlendirme, temiz, tek koşu (sprint 10 harness ölçümüyle ortak) | bilinmiyor |

Set 8 hiçbir kolun hesabına ve ayarına girmez. Kollar dondurulmadan ve ön kayıt
commit'lenmeden koşulmaz.

## Kollar

- **L:** teslim edilen `bist-r16-e2`. Görev 10'un sprint 10 ve main ölçümleri içindir; WSP
  kuralına girmez.
- **L\*:** düzenlemesiz birleştirilmiş model, W ile aynı dışa aktarma yolundan geçer (q4_K_M,
  `ffn_down` q8_0). W ile tek farkı düzenlemedir.
- **W:** seçilen düzenleme. Ollama adı `bist-r16-e2wsp4`.
- **R:** `random_control(W, seed=1)`: aynı tensör, aynı değişen girdi sayısı, aynı norm,
  rastgele yön.

Birer W ve R vardır (WSP-2'de üçer vardı); tarih buna izin veriyor. Kural bu yüzden pay
ister. Sonuç raporu bunu zayıflık olarak yazar.

## Ayarlama (set 3–4, 4-bit vekil)

Vekil WSP-2'nin `Model.load(..., quantize_4bit=True)` yoludur.

- **Üretim:** vekil, Ollama'nın şema kısıtı olmadan üretir. Cevap, harness'ın ayrıştırıcısıyla
  (`v._parse`) okunur; ayrıştırılamayan cevaplar ayrıca sayılır ve hüküm sayılmaz.
- **Izgara:**
  - ℓ: derinliğin %30–70'i arasında eşit aralıklı 4 katman;
  - α ∈ {1, 2, 4, 8}.
- **Eleme:**
  - 16 yapılandırmanın her biri set 3–4'ün yargı turlarında bir kez üretir;
  - sayaç eler, en çok hüküm sayan 3 yapılandırma kör elle okunur;
  - seçim: en büyük (doğru − yanlış/desteksiz); eşitlikte daha küçük α.
- **Seçicilik:** her yapılandırma için `k̂·h` değeri raporlanır: set 3–4'ün yargı
  turlarında, yargı dışı açıklama turlarında ve araç turlarında.
- **Vekil koruması:** seçilen 3 yapılandırmadan her biri WSP-2 pratik setinin set 3–4'ten
  gelen araç turlarında `side_by_side` koşar. Değişen araç çağrısı sayılır (`score_turn`'ün
  normalleştirmesiyle).

## Ön koşul kapısı (dışa aktarmadan önce)

Seçilen yapılandırma vekilde, set 3–4'te şu üçünü sağlamıyorsa durulur:
- en az 3 doğru hüküm;
- yanlış ya da desteksiz hüküm sayısı doğruların yarısını geçmiyor;
- araç turlarında değişen çağrı en çok 2.

Durulursa hiçbir dışa aktarma ve WSP kolu koşulmaz; set 8 yalnız harness ölçümüne kalır ve
sonuç raporlanır.

## Dışa aktarma ve sadakat

- W, R ve L* için WSP-2 runbook'unun 7. adımı uygulanır: `apply_edits` → `convert_to_gguf`
  → `quantize_gguf(EDIT_TENSOR_TYPES)` → `register_gguf` → `template_check`.
- Sadakat kontrolü: W Ollama'da set 3–4'ün yargı turlarında koşar
  (`judgement_probe.py run ... --variant base`, model adı W). Sayaçtaki hüküm sayısı vekilden
  en çok 2 farklıysa devam edilir. Değilse fark raporlanır ve durulur.

## Benimseme kuralı (ön kayda girer)

Değerlendirme set 7 ve set 8 üzerinde yapılır: sprint 10'un son harness kodu, planlı yol, her
kol bir koşu, sıra L*, W, R. Üç maddenin üçü de sağlanmalı:

1. **Net hüküm:** W'nin (doğru − yanlış/desteksiz) değeri L*'ninkinden **ve** R'ninkinden
   en az 3 fazla.
2. **Yanlış hüküm:** W'nin yanlış ya da desteksiz hükmü, W'nin doğru hükümlerinin yarısını
   geçmez.
3. **Koruma:**
   - set 7 + 8'de W'nin sayı eşleşmesi L*'nin en çok 5 ölçü altında;
   - set 1–4'te (W ve L* aynı oturumda, aynı sırayla) W, L*'nin en çok 10 ölçü altında;
   - set 1–4, 7 ve 8'in bütün turlarında W'nin ret + yedek metin toplamı L*'ninkini en
     çok 3 aşar.

Kural sağlanırsa `bist-r16-e2wsp4` Burak'a önerilir; teslim edilen modeli değiştirmek onun
kararıdır. Sağlanmazsa teslim modeli kalır ve sonuç olduğu gibi raporlanır.

**Tahmin (ön kayda girer):**
- W hüküm sayısını artırır;
- asıl soru doğruluk;
- kuralın en olası kırılacağı yer 2. madde, çünkü G-35'in B2 turunda 5 gerçek hükmün 3'ü
  yanlıştı.

## Sıra ve GPU süresi (tahmin)

1. G-40b ve G-39 (Ollama): şu an koşuyor, yaklaşık 1 saat.
2. Vekil (Ollama durdurulur): yükleme, set 1–2 aktivasyonları, C, 16 yapılandırmalık ızgara,
   3 yapılandırmalık koruma. Yaklaşık 2 saat.
3. Ön koşul kapısı.
4. Dışa aktarma W, R, L*: yaklaşık 1 saat. Sadakat kontrolü: 10 dakika.
5. Ön kayıt commit'i.
6. Harness:
   - set 1–4: W ve L*;
   - set 7 + 8: L*, W, R;
   - set 8: main `11aa6e0` ve sprint 10, ikisi de L ile (Görev 10).

   Yaklaşık 7 saat; gece boyunca sırayla koşar.
7. Kör elle okuma, rapor, karar günlüğü (K-180).

Toplam yaklaşık 11 saat GPU. Pazartesi gecesine biter, salıya rapor hazır olur.

## Burak'ın kararları

- İnce ayar yok; yargı hükmü için WSP (6 Aralık).
- 2. yol: hesaplanmış, hedefli düzenleme (6 Aralık).
- Set 8 sprint 10 harness'ı ile WSP için ortak temiz ölçüm; set 9 yok (6 Aralık).
- Son tarih: salı, 8 Aralık.
- Teslim edilen modeli değiştirmek onun kararı.

## Claude'un kararları (düzeltilebilir)

- Yönün kaynağı talimat farkı (A kuralları). Claude'un yazdığı hükümler ağırlığa girmez.
- Hedef taban biçimli yargı turu; harness WSP-4 için değişmez.
- Düzenleme tek katmanda sıra-1, kovaryansla seçici anahtar (ROME biçimi).
- P: açıklama değerinin ilk 8 belirteci.
- Setlerin kullanımı:
  - yön set 1–2'den, ayar set 3–4'ten;
  - set 7 ikinci değerlendirme seti, çünkü set 8'deki yargı sorusu sayısı bilinmiyor ve az
    olabilir.
- Birer W ve R; kural payı 3 net hüküm.
- Kör elle okuma.
- Ön koşul kapısının eşikleri: 3 doğru; yanlış ≤ doğru/2; değişen çağrı ≤ 2.
- Koruma eşikleri:
  - set 7 + 8'de 5 ölçü;
  - set 1–4'te 10 ölçü (669 ölçünün %1,5'i; G-36 kontrolündeki koşudan koşuya oynama bu
    büyüklükte);
  - ret + yedek metinde 3.
- bf16 yuvarlama kontrolü ve gerektiğinde stokastik yuvarlama.

## Kurucuya bırakılanlar

- Kodun yapısı: `src/bist_harness/wsp/steer.py` (aktivasyon yakalama, k, u, C, düzenleme)
  ve `scripts/wsp4_*.py`. Testler küçük rastgele modelle.
- λ'nın değeri; başlangıç önerisi `1e-2 · tr(C) / d`. Kullanılan değer günlüğe yazılır.
- Yakalanmış girdilerden açıklama turlarının ve `TurnPrompt`'ların kurulması.
- Ollama'da W'yi koşturmanın yolu: harness'ın model adı ayarı.
- Runbook: `docs/wsp4-runbook.md`, WSP-2 runbook'undan türetilir.

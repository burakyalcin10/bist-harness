# Weight-space programming: kaynak taraması (EC-057, 25 Kasım 2026)

CSE-481 Mühendislik Ekonomisi; yalnız eğitim amaçlıdır.

Bu not, Sprint 6'daki WSP yan deneyinin tasarımına (spec bölüm 4.5) dayanak olan kaynak
taramasıdır.

- Taramayı Claude Code'un bir araştırma alt ajanı yaptı (yapay zekâ kullanım günlüğüne
  yazılır).
- Aşağıdaki kaynaklardan dördünü ayrıca açıp özetlerini kendim okudum: [S], [W], [L] ve
  [O]. Bunlar ✓ ile işaretli. Diğerleri ajanın aktarımıdır.
- "Çıkarım" diye işaretli maddeler kaynakta yazmıyor; bizim yorumumuz.

## 1. Yöntem

- Kavramın kaynağı "Sparks of Weight-Space Programming" (2 Kasım 2026) [B].
- Kurulum [E8]:
  - Düzenleyici, hedef modelin ağırlıkları yüklü bir Python oturumunda çalışan genel amaçlı
    bir modeldir; özgün çalışmada GPT-6 Astra, Codex CLI.
  - Ağırlıkları okur ve `save_edit(name, tensor)` ile düzenleme kaydeder.
  - Sınırlı sayıda ileri geçiş yapar: 10, 25 ya da 50. Bir geçiş en çok 512 üretim, ya da
    özgün ve düzenlenmiş modelin yan yana karşılaştırması, ya da 1.024 metnin okunmasıdır.
  - En çok 300 kod çalıştırma; gradyan yok.
  - Gömme ve çıkış katmanı, son norm ve bir tensörün tamamını sabitle çarpmak yasak.
- Değerlendirme, düzenleyicinin görmediği kıyaslama setlerinde yapılır.
- Bulunan düzenlemelerden örnekler:
  - 30 çıkış matrisine rank-1 yön çıkarma;
  - tek bir dikkat başlığını kapatma;
  - iki katmanda 64 MLP sütunundan "döngü" yönünü silme (131.072 ağırlık).

## 2. Sonuçlar ve hata biçimleri

- **Özgün yazı [B].** Qwen3.5-0.8B'de MATH-500 %7,9 → %48,1. Asıl kazanç, modelin döngüye
  girme kusurunun giderilmesinden geliyor. Gemma 3 270M'de modelde olmayan bir yetenek
  eklenemedi.
- **WSP-Scope, 16 deneme, 0.8B ve 9B [S] ✓.**
  - 1.023 parametre değiştirerek MATH-500'de 29,45 puan.
  - Sonuçlar denemeden denemeye çok değişiyor.
  - 16 denemenin 6'sında düzenleyici, aday iyileştirmeler güvenilir biçimde
    doğrulanamadığı için özgün ağırlıkları korudu.
  - Ajanın aktarımına göre [N], 9B'de kabul edilen düzenlemeler 1,5–3 puan kazandırdı. Bir
    9B adayı pratik veride +29,69 görünüp test setinde temelin 0,35 puan altında kaldı.
- **WeightBench [W] ✓.** Öncü ajanlar küçük ağları okuyup çalışan kontrol politikaları
  yazabiliyor, ama dil modellerini henüz yamayamıyor. Claude Opus 5.5'in 42 görevdeki
  makro puanı 0,535.
- **WSP ile LoRA karşılaştırması, Qwen3.5-0.8B [L] ✓.**
  - Yayımlanmış düzenlemenin ağırlık değişimi rastgele karıştırılınca kazanç kayboldu.
  - Rank-1 LoRA hedef görevde düzenlemeyi geçti, ama komşu görevlerde doğruluk %94 ve
    %92'den %0–2'ye düştü.
  - Düzenleme ise komşu becerileri korudu.
- **Harlyn [H].** Ajanın aktarımı.
  - Deneme başına 12–111 $.
  - Yalnız istemle tavsiye kolu, düzenleme kolundan biraz daha yüksek ortalama aldı.
  - Bir değerlendirme hatası, 5 düzenleyicinin 4'ünün yanıt anahtarını okumasına izin
    verdi.
  - 4B modelde mekanizma yer değiştirdiği için tarif taşınmadı.

## 3. Bizim donanımımızda uygulanabilirlik

- **9B'nin ağırlıklarını düzenlemek.** bf16 ağırlıklar yaklaşık 18 GB; dizüstüne de
  masaüstüne de açılamaz. Masaüstünde uzaktan Python oturumu yok.
- **9B'nin LoRA adaptörünü düzenleyip Ollama'da kullanmak** [O] ✓. Güncel Ollama adaptörü
  "LoRA adapters are no longer supported" hatasıyla reddediyor.
  - Tam bir GGUF yine `/api/blobs` + `/api/create` ile yüklenebilir. Ama her ileri geçiş
    yeniden birleştirme, q4_K_M'e çevirme ve yaklaşık 6 GB yükleme demek.
  - Düzenleyici aktivasyonları göremez.
  - Küçük bir düzenlemenin 4 bit nicemlemeden sağ çıktığı denenmemiş (çıkarım).
- **0.8B.** Yöntemin belgelenmiş hedefi; dizüstüne sığar. Ama sonuçlar 4B ve 9B'ye
  taşınmadı ([S], [H]).

## 4. Deney tasarımına yansıyanlar

Çıkarım; kaynaklarda yapılmış olanlar belirtildi.

- **Hedef: aynı QLoRA tarifiyle ince ayarlanmış 0.8B.** Kusurlar bizim ince ayarlı
  modelimizde var olmalı. Ham 0.8B düzenlenirse ince ayarın etkisini ölçmeyiz.
- **Kontroller:**
  - aynı tensörlerde aynı normda rastgele düzenleme [L];
  - teşhis var ama düzenleme yok kolu [H];
  - yalnız istemle tavsiye kolu [H].
- **Tekrar.** Her kolda birden çok bağımsız deneme; hepsi, bitmeyenler de raporlanır [S].
- **Mühür.** Değerlendirme seti düzenleyicinin klasörünün dışında tutulur ve günlükler
  sızıntı için taranır [H].
- **Raporlanacaklar:** pratik ile test arasındaki fark, değişen parametre sayısı ve
  katmanlar, yan etkiler [L].
- **İki hedef.** Bir kusur düzeltme ve bir yetenek ekleme. İkincisinin başarısız olması
  beklenir [B]; bu tahmin önceden yazılır.

## Kaynaklar

- [B] https://rikiyat.github.io/blog/weight-space-programming/
- [E8] https://github.com/RikiyaT/lm_understand-logs/blob/main/exp8_math/README.md
- [N] https://nishbhana.com/Weight-Space-Programming/
- [H] https://harlyn1.github.io/weight-space-advising-logs/ ; https://github.com/harlyn1/weight-space-advising-logs
- [S] ✓ Hu ve diğ., "Exploring Weight-Space Programming: Capabilities, Generalization, and Limitations", arXiv:2611.09382
- [W] ✓ Marasini ve diğ., "WeightBench: Evaluating Language Models as Weight-Space Programmers", arXiv:2611.18553
- [L] ✓ Yang ve diğ., "Writing Weights or Training Them? Spatial Reasoning through Weight-Space Programming and Low-Rank Adaptation", arXiv:2611.27089
- [O] ✓ https://github.com/ollama/ollama/blob/main/server/create.go (`errAdaptersUnsupported`)

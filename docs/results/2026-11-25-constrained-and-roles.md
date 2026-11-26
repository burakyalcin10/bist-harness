# Kısıtlı araç çağrısı ve ajan rolleri (EC-056, EC-046, 25 Kasım 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

İki Sprint 6 bayrağının geliştirme sorularındaki etkisi:

- `--constrained-tools` (EC-056, K-096): araç turunda model serbest araç çağrısı yerine,
  niyete bağlı bir JSON şemasına uyan cevap verir. Araç adı durumda izinli olanlardan,
  `ticker`/`sector`/tarihler temellendirilmiş niyetten sabitlenir.
- `--roles` (EC-046, K-099): her durumun istemine o durumu üstlenen rolün satırı eklenir
  (tasarım 4.4). Araç kümesi değişmez.

Donmuş 120 soru kullanılmadı (K-096); A–E tablosu (`2026-11-25-harness-experiments.md`) bu
bayraklardan bağımsızdır.

## Düzen

| | |
| --- | --- |
| Sorular | `data/finetune/dev60.jsonl` (60 soru), deney D, iki tekrar: her koşu 120 kayıt |
| Kod | `03812da`, sabitlenmiş ayrı çalışma klasöründen |
| Modeller | `bist-r16-e2` (teslim edilen), `bist-base-9b` (kontrol, LoRA sıfır); roller yalnız r16 |
| Çıkarım | RTX 5070, Ollama 0.40.4, geçitten (K-088), sıcaklık 0, tohum 42, düşünme kapalı |
| Koşular | `runs/constrained/<model>-{off,on}/`, `runs/roles/bist-r16-e2-on/` |
| Tablo | `uv run python scripts/finetune_compare.py --root runs/constrained --tuned <model>-on --control <model>-off --questions data/finetune/dev60.jsonl --experiments D` |

Rollerin "kapalı" karşılığı `runs/constrained/bist-r16-e2-off` koşusudur (aynı kod, aynı
model, iki bayrak da kapalı). Kontrol modelinin "açık" koşusu bellek azlığı yüzünden 4/120'de
kesildi ve baştan koşuldu; kesik koşu `runs/_partial/` altında, tabloya girmedi.

## EC-056: kısıtlı araç çağrısı

| Ölçüt | r16 kapalı | r16 açık | kontrol kapalı | kontrol açık |
| --- | --- | --- | --- | --- |
| hatalı çağrı (ret / önerilen) | 12 / 498 (0,024) | **0 / 544 (0,000)** | 18 / 610 (0,030) | **4 / 446 (0,009)** |
| ret türü | 12 niyet uyuşmazlığı | — | 18 niyet uyuşmazlığı | 4 şemaya uymayan yanıt |
| sonuç eşleşmesi | 1,000 | 1,000 | 0,950 | 0,950 |
| açıklama kabulü | 82 / 96 (%85,4) | 82 / 96 (%85,4) | 62 / 90 (%68,9) | 70 / 90 (%77,8) |
| gecikme medyan / ort. / en çok (sn) | 7,1 / 6,7 / 21,8 | 6,5 / 6,3 / 11,7 | 8,5 / 8,1 / 23,5 | 6,6 / 7,8 / 63,6 |
| harness müdahalesi | 48 | 52 | 50 | 60 |
| desteksiz sayı, modelin her denemesi | 0 / 726 | 0 / 744 | 18 / 708 | 20 / 678 |
| kanıt bütünlüğü | 0,802 | 0,802 | 0,750 | 0,750 |
| tekrarlanabilir soru | 60 / 60 | 60 / 60 | 60 / 60 | 60 / 60 |

**Okuma.**

- **Niyet uyuşmazlığı ortadan kalkıyor.** Sprint 5'te ve A–E'nin C–E deneylerinde reddedilen önerilerin
  hepsi niyet uyuşmazlığıydı (K-096; B'de ayrıca `INVALID_CALL` retleri var: r16'da 3, kontrolde 1). Şema hisse, sektör ve tarihleri sabitlediği için bu tür ret
  iki modelde de sıfıra iniyor.
- **Kontrol modelinde kalan 4 ret biçim hatası.** Model şemaya uymayan bir yanıt verdi; bunlar
  hatalı çağrı sayıldı (Task 5 kararı). Ollama'nın şema zorlaması yanıtı her zaman
  geçerli kılmıyor.
- **Sonuç eşleşmesi değişmiyor.** Reddedilen çağrılar zaten harness tarafından düzeltiliyordu;
  kısıtlama sonucu değil, bu düzeltmeye duyulan ihtiyacı kaldırıyor.
- **Kontrol modelinde açıklama kabulü 8 kayıt artıyor** (%68,9 → %77,8). Artış takvim
  örüntüsü (6 → 12) ve teknik dönüş (12 → 14) sorularından geliyor. Bu, açıklama turunun
  değil, ona giden kanıtın değişmesinin sonucu; tek tohumla ölçüldüğü için büyüklüğü dikkatle
  okunmalı.
- **Harness müdahalesi artıyor** (r16 48 → 52, kontrol 50 → 60). Şemada en çok 4 çağrı var;
  modelin atladığı zorunlu adımları harness tamamlıyor. Bu bir hata değil, ama kısıtlı modda
  model daha az şey kendisi seçiyor demek.
- **Gecikme medyanı düşüyor** (r16 7,1 → 6,5 sn, kontrol 8,5 → 6,6 sn). Kontrol modelinde bir
  kayıt 63,6 sn sürdü; tek bir uç değer.

## EC-046: ajan rolleri (yalnız r16)

| Ölçüt | roller kapalı | roller açık |
| --- | --- | --- |
| hatalı çağrı (ret / önerilen) | 12 / 498 (0,024) | **18 / 504 (0,036)** |
| senaryo doğruluğu | 1,000 | **0,917** |
| kanıtsız sonuç | 0 / 96 | **8 / 96** |
| kanıt bütünlüğü | 0,802 | 0,719 |
| sonuç eşleşmesi | 1,000 | 1,000 |
| açıklama kabulü | 82 / 96 (%85,4) | 82 / 96 (%85,4) |
| gecikme medyan / ort. / en çok (sn) | 7,1 / 6,7 / 21,8 | 8,1 / 8,4 / 22,4 |
| harness müdahalesi | 48 | 48 |

**Okuma.**

- **Roller r16'yı kötüleştiriyor.** Hatalı çağrı 12'den 18'e çıkıyor (hepsi niyet
  uyuşmazlığı), senaryo doğruluğu düşüyor, 8 kanıtsız sonuç ortaya çıkıyor.
- **Kaynak niyet turu.** Kanıtsız sonuçların sekizi de dört sorudan geliyor (iki tekrar):
  "… için en iyi getiri hangi gün?" türü sorular. Rol satırı eklenince model bunları takvim
  örüntüsü yerine fiyat özeti olarak sınıflıyor. Fiyat özetinin kanıtı takvim sorusunun
  gerektirdiği kanıtı içermediği için sonuçlar kanıtsız sayılıyor.
- **Neden.** İnce ayarlı model eğitimde sistem istemini hep rol satırı olmadan gördü
  (`train.jsonl`). İsteme eklenen tek bir cümle bile sınırdaki sorularda sınıflandırmayı
  kaydırıyor. Kod hatası değil: `RoleClient` tasarıma uygun olarak satırı ekliyor.
- **Sonuç eşleşmesi 1,000 kalıyor**, çünkü bu dört sorunun kabul edilen sonuçları
  (WATCH dahil) geniş; ama sonuca giden yol yanlış senaryodan geçiyor.

## Karar

- **EC-046 (K-102):** roller hatalı çağrıyı artırdı (12 → 18). Tasarımın kabul ölçütüne göre
  **tek ajanlı düzen korunur**; `--roles` bayrağı kodda kalır, varsayılan kapalı. Rollerin
  sorumluluk tablosu belgede (tasarım 4.4) mimari açıklama olarak durur. Rollerin modele
  yarar sağlaması için rol satırlarıyla yeniden ince ayar gerekir; bu sprintin kapsamında değil.
- **EC-056:** bayrak hatalı çağrıyı iki modelde de azaltıyor, sonucu ve kabulü düşürmüyor.
  Bayrak kodda varsayılan kapalı kalır (K-096). Canlı testte açılıp açılmayacağı Burak'ın
  kararı (K-101).

## Sınırlamalar

1. **Tek tohum, sıcaklık 0, iki tekrar.** Tekrarlar aynı; farklar örnekleme değil, istem
   ve şema değişikliğinin etkisi.
2. **dev60 küçük.** 60 soru; kategori başına 2–8 soru. Kategori farkları tek tek soruya
   bağlı.
3. **Roller yalnız r16'da ölçüldü** (K-099). Kontrol modeli için ayrı bir sonuç yok.
4. **Kontrol modelinin "açık" koşusu ikinci denemede tamamlandı;** ilk deneme bellek
   azlığıyla kesildi ve kullanılmadı.
5. **Kısıtlı mod eğitimdeki araç çağrısı biçimini değiştirir.** r16 modelin eğitildiği yerel
   araç çağrısı şablonu yerine, şemaya bağlı bir JSON içerik turu kullanılır (tasarım 4.3).
   Modelin bu biçime uyumu ölçüldü (yukarıdaki tablo) ama eğitim bu biçimle yapılmadı.
6. **Ayrıştırıcı yanıtı bütün olarak reddeder.** `parse_constrained`, bir yanıttaki çağrılardan
   biri şemaya uymazsa yanıtın hepsini düşürür; kontrol modelinin 4 `MALFORMED_CALL` retinin
   bir kısmı geçerli çağrılar da taşımış olabilir. Ayrı sayılmadı.
7. **Bayrakla birlikte roller.** İkisi birlikte açıldığında rol satırı JSON yönergesinden sonra
   gelir (son satır rol satırıdır); bu birleşim ölçülmedi ve testte yoktur.
8. **Düzeltme sonrası kod.** Ters aralık denetimi ölçümlerden sonra değişti (bkz. A–E belgesi,
   sınırlama 2); dev60 sorularının hiçbirinin kararı değişmedi.

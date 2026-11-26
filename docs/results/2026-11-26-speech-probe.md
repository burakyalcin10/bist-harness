# Teslim edilen model ve konuşma soruları (EC-017, 26 Kasım 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Soru: konuşma katmanı (`get_speech_features`, K-106) hazır olduğunda, teslim edilen
`bist-r16-e2` konuşmayla ilgili bir soruda bu aracı kullanıyor mu?

## Düzen

| | |
| --- | --- |
| Sorular | `data/rehearsal/speech-probe.jsonl`, 5 soru (3 Türkçe, 2 İngilizce), yazar Claude, kör değil |
| Kaynaklar | Richmond Fed "Speaking of the Economy" podcast'i, 5 bölüm (`data/reference/approved_videos.csv`) |
| Model | `bist-r16-e2`, deney D, her soru bir kez, kod `57e4f2a` |
| Çıkarım | RTX 5070, Ollama 0.40.4, geçitten (K-088), sıcaklık 0 |
| Kayıt | `runs/speech-probe/rehearsal-20261126T003150Z/rehearsal.jsonl` |

Sorular: SP-01 Schwartzman (Aralık 2024) faizler; SP-02 Barkin (Aralık 2025) faiz indirimleri ve
sayının doğrulanması; SP-03 Wolman (Mayıs 2024) belirsizlik vurgusu; SP-04 Kovner (Ocak 2026)
ekonomi; SP-05 listede olmayan bir konuşma (Powell, Mart 2026).

## Sonuçlar

| Soru | Niyet senaryosu | `get_speech_features` | Committed konuşma maddesi | Doğrulayıcı sorunu / sınıf | Sonuç | Gecikme (sn) |
| --- | --- | --- | --- | --- | --- | --- |
| SP-01 | MACRO_CONTEXT | çağrılmadı | yok | yok / — | WATCH | 15,3 |
| SP-02 | MACRO_CONTEXT | çağrılmadı | yok | yok / — | WATCH | 4,2 |
| SP-03 | MACRO_CONTEXT | çağrılmadı | yok | yok / — | WATCH | 4,3 |
| SP-04 | MACRO_CONTEXT | çağrılmadı | yok | yok / — | WATCH | 4,3 |
| SP-05 | MACRO_CONTEXT | çağrılmadı | yok | yok / — | WATCH | 4,4 |

**Bulgu.** Model beş sorunun hepsini makro bağlam sorusu olarak sınıflıyor ve konuşma aracını
hiç çağırmıyor. Cevaplar Türkiye politika faizi, enflasyon ve kur özetini veriyor. Sayılar
kanıtlı (doğrulayıcı sorunu yok), ama soruyla ilgisiz: Fed podcast'ini soran kullanıcı TCMB
özetini alıyor. Listede olmayan konuşma (SP-05) için de "kaynak yok" denmiyor.

**Neden.** İnce ayar verisinde konuşma aracının çıktısı hiç yoktu (K-106; araç Sprint 4'ten
beri taslaktı). Niyet şemasında konuşmaya özgü bir senaryo yok; model en yakın senaryoyu
seçiyor. İstem ve eğitim verisi değiştirilmez (Genel kısıtlar).

## Karar

Harness tarafında bir düzeltme yapılır (K-109, Task 4b): soru onaylı bir kaynağı konuşmacı,
başlık ya da yayın tarihiyle anıyorsa harness `get_speech_features`'ı kendisi çağırır
(mevcut asgari kanıt tamamlamasıyla aynı yol); konuşmayla ilgili olup listede olmayan bir
kaynağı anan soruya "onaylı listede yok" cevabı verilir. Düzeltmeden sonra aynı beş soru
yeniden koşulur ve sonuçlar bu belgeye eklenir.

**Canlı testte beklenen davranış (düzeltmeden önce):** konuşma sorusu makro özetle
cevaplanır; konuşma katmanı yalnız araç doğrudan çağrılırsa (demo, MCP) görülür.

## Düzeltmeden sonra (K-109, Task 4b ve 4c)

Harness iki adımda değişti; istem ve eğitim verisi değişmedi.

- **4b (`84e2edb`):** soru onaylı bir kaynağı konuşmacı soyadıyla (ve tarih yazıyorsa o ayla)
  ya da tam başlığıyla anıyorsa senaryo NEWS_CONTEXT olur ve harness
  `get_speech_features(<kaynak>)`'ı kendisi çağırır. Konuşma sözcüğü içeren (podcast, konuşma,
  röportaj, basın toplantısı…) ama onaylı kaynak anmayan, hisse ya da sektör de sormayan soru
  "onaylı listede yok" cevabıyla durur ve onaylı kaynakları sıralar. Donmuş 120 soru, dev60,
  geliştirme soruları ve A setinde hiçbir soru bu kurala takılmıyor (gerçek veriyle test).
- **4c (`4fc1fea`):** transkript hakkındaki deterministik olgular (kaynak, incelenen bölüm,
  konular, sezgisel tutum, belirsizlik, iddiaların doğrulama durumuna göre sayısı) committed
  kanıta girer ve cevapta KAP satırından önce gelir. Konuşmacının ekonomiye dair doğrulanmamış
  sayıları observed kalır, cevapta görünmez. Soru bir kaynak anıyorsa modelin başka bir
  `source_id` ile yaptığı çağrı `INTENT_MISMATCH` ile reddedilir (hatalı çağrı sayılır).

| Koşu | Kod | SP-01..04 senaryo | Konuşma aracı | Cevabın ilk satırı | SP-05 |
| --- | --- | --- | --- | --- | --- |
| 1 | `57e4f2a` | MACRO_CONTEXT | çağrılmadı | TCMB politika faizi | makro özet (yanlış) |
| 2 | `84e2edb` | NEWS_CONTEXT | harness doğru kaynakla çağırdı; model uydurma kimlik denedi | KAP bildirim sayısı | onaylı listede yok (0,6 sn) |
| 3 | `4fc1fea` | NEWS_CONTEXT | model önce uydurma kimlik (ret, `wrong_argument`), sonra doğru kimlik | konuşmanın kaynağı ve konuları | onaylı listede yok (0,6 sn) |

Kayıtlar: `runs/speech-probe-2/rehearsal-20261126T004842Z/`, `runs/speech-probe-3/`.

Örnek (SP-02, koşu 3): "Source: Tom Barkin, "Year in Review with Tom Barkin" (Federal Reserve
Bank of Richmond, Speaking of the Economy (podcast)), published 2025-12-17; analysed segment
09:28–13:08 (context only). Topics found in the transcript segment (mentions): employment (7),
inflation (4), interest rates (2), …"

**Kalan sınırlamalar.**

- Model, eğitimde görmediği araç için önce bir kimlik uyduruyor; bu bir hatalı çağrı olarak
  sayılıyor (SP-01..04'te birer tane). Ret mesajı doğru kimliği verdiği için ikinci deneme
  doğru.
- Gerçek veride 19 iddianın hepsi doğrulanamaz: bölümlerde Fed'in o günkü aralığı
  söylenmiyor, faiz cümleleri geriye dönük. Doğrulanan ve çelişen yollar yalnız testlerde
  kanıtlı.
- Geçmiş zamanlı bir aralık cümlesi, aralık toplantı günüyle aynıysa "doğrulandı"
  sayılabilir (zaman kipi denetimi yok; gerçek veride örnek yok).

**Canlı testte beklenen davranış:** onaylı bir konuşma sorulursa cevap konuşmanın kaynağını,
incelenen bölümü, konularını, sezgisel tutumunu ve iddiaların doğrulama durumunu "yalnızca
bağlam" etiketiyle verir. Listede olmayan bir konuşma sorulursa sistem bunu söyler ve onaylı
kaynakları sıralar.

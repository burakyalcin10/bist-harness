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

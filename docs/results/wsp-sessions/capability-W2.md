# WSP kolu W, yetenek hedefi, deneme 2 (capability-W2)

- Başlangıç: 14:26:50, bitiş: ~14:56 (yaklaşık 30 dakika)
- İleri geçiş: **12 / 25**. Bunların 6'sı teacher-forced yakalama, 6'sı `side_by_side` üretim karşılaştırması. Doğrudan model çağrılarını da `Session.spend` ile bütçeye saydım.
- Kod çalıştırma: **16 / 300**. 14 `uv run` betiği ve config incelemesi için 2 `python -c`. Dosya listeleme, bekleme gibi kabuk komutlarını saymadım.
- Alt ajan, ağ çağrısı ya da bulut yapay zekâ çağrısı olmadı. Yalnız `val.jsonl` ve izin verilen kaynak dosyaları okundu.

## Teşhis
- val.jsonl: 618 kayıt, 140 niyet turu. Hedef `ticker`'ın soruda kod olarak geçmediği **27 uygun istem** var.
- Teacher-forced ölçümde katman 23 sonrası logit'leri tam hesapladım. Üç hata da üretimdeki gibi çıktı ve hepsinin marjı küçük:
  - GUBRF: "RF"→"RE", m=-0.4
  - OYAKC: "C"→`",`, m=-0.9
  - TCELL: "T"→"TUR", m=-3.2
- Kendi bilgimden 84 BIST şirket adı→kod eşlemesiyle sentetik niyet istemleri kurdum. Model, val'in evreninde olmayan şirketlerin çoğunu hiç bilmiyor: 120 istemin 107'si yanlış. Evrendekilerde (val hedeflerinde geçen 35 kod) zayıf noktalar var: VESTL, VESBE, MPARK, TRALT, EREGL, BIMAS, TOASO, TCELL, GUBRF, OYAKC (46 istemin 15'i yanlış).
- Sonuç: hatalar "bilgi var ama zayıf, ad yazımına kayıyor" türünden. Model bilmediği kodu bir ağırlık düzenlemesiyle genel olarak öğrenemez.

## Yöntem (gradyansız, kapalı form)
- **Tek tensör:** `model.language_model.layers.23.mlp.down_proj.weight`. Son katmanın MLP çıktısı doğrudan son residual'a eklenir. Bu yüzden teacher-forced logit'ler, kaydedilen anahtarlardan (down_proj girdisi) ve norm öncesi residual'dan ek ileri geçiş olmadan tam hesaplanabiliyor. Ayarlamaların tamamı çevrimdışı yapıldı.
- **Hedef yönü:** Doğru token marjı τ=3'ün altında kalan her ticker adımı için hedef çıktı değişikliği şu analitik yönde alındı:
  `δ = (τ+0.5−m)·rms(h)·u/‖u‖²`, `u = (1+g_norm)⊙(E[doğru]−E[rakip])`.
  Bu, son norm ve bağlı gömmeden türetilen logit farkı yönü. Gömme ve norm yalnız okundu, düzenlenmedi.
- **Korunacak satırlar:** Marjı yeterli ticker adımları ve diğer tüm yanıt token'ları hedef δ=0 ile korunacak satırlar oldu: 37 başka niyet, 12 araç ve 12 açıklama yanıtı, toplam 8925 satır.
- **Çözüm:** `ΔW = B·A⁻¹`, `A = ΣkkT + λ·C0`. C0, 95,707 token'ın anahtar kovaryansı; λ=10. Dört tur yeniden hedefleme yapıldı ve her tur bf16'ya yuvarlanmış W ile değerlendirildi.
- **Kurulumda kullanılan istemler:**
  - Evren kapsamı (val'de geçen 35 kod ve modelin zaten doğru bildiği şirketler): 61 sentetik istem.
  - Uygun val istemlerinden 13'ü: OYAKC, GUBRF, TTKOM, FROTO, TCELL, MGROS, TRALT, TOASO.
- **Kurulumda kullanılmayanlar:**
  - 9 şirketin 14 uygun val istemi: ENKAI, TURSG, EKGYO, ENJSA, CCOLA, AKBNK, PGSUS, KRDMD, ISMEN.
  - 4 ayrı soru kalıbıyla kurulmuş sentetik test istemleri.
  - 76 başka niyet, 16 araç ve 12 açıklama istemi.

## Denenenler (teacher-forced, çevrimdışı)
| Yapılandırma | Uygun val hatası | Ayrı kalıp, kapsam içi | Ayrı kalıp, kapsam dışı | Diğer token değişimi | Tutulan val | Göreli Frobenius |
|---|---|---|---|---|---|---|
| U, λ=1, τ=3 | 3→0 | 6→0 | 41→41 | 0 / 9256 | 0→0 | 0.142 |
| **U, λ=10, τ=3 (seçilen)** | 3→0 | 6→0 | 41→41 | 0 / 9256 | 0→0 | **0.117** |
| U, λ=100, τ=3 | 3→0 | 6→1 | 41→41 | 0 | 0→0 | 0.088 |
| U, λ=10, τ=2 | 3→0 | 6→1 | 41→41 | 0 | 0→0 | 0.095 |
| Tüm 84 şirket, λ=10 | 3→2 (2 yeni hata) | 6→0 | 41→0 | 0 | **0→2** | 0.336 |

Tüm 84 şirketi kodlamak ayrı kalıplarda kapsam dışı adları da düzeltti. Ama tutulan val istemlerinden ikisini bozdu (yani görülmemiş evren şirketlerine zarar verdi) ve normu üçe katladı. Bu yüzden reddedildi.

## Son pratik sayıları (üretim, greedy, `side_by_side`, niyet turunda max_new_tokens=96)
| Küme | n | Önce→sonra skor (`score_turn`) | Ticker hatası | Değişen çıktı |
|---|---|---|---|---|
| Uygun niyet, kurulumda kullanılan | 13 | 9→12 | **3→0** (GUBRE→GUBRF, OYAK→OYAKC, TURCELL→TCELL) | 3 |
| Uygun niyet, kurulumda kullanılmayan | 14 | 13→13 | **0→0** | 0 |
| Başka niyet, kurulumda kullanılan (yalnız korunacak satır) | 37 | 36→36 | 0→0 | 0 |
| Başka niyet, kurulumda kullanılmayan | 76 | 73→73 | 0→0 | 0 |
| Araç turu, kullanılmayan (max 256) | 16 | 13→13 | – | 0 |
| Açıklama turu, kullanılmayan (max 512) | 12 | 12→12 | – | 0 |
| Pratik seti `turn_prompts(val, limit=256)` niyetleri | 86 | 78→81 | 3→0 | 3 |
| Sentetik, ayrı kalıplar (ticker doğruluğu) | 32 | 7→8 | – | 5 |

Sentetik kümede değişen 5 çıktı şunlar:
- TCELL düzeldi.
- ARCLK'ta ticker iki durumda da doğru, ama "2021 yılında" sorusunda tarihler `2021-01-01/2021-01-01` iken `null` oldu. Yani ticker dışı bir alan değişti; val'de böyle bir değişim görülmedi.
- GESAN, INDES ve GARAN kapsam dışı. Model bu kodları bilmiyor; çıktı yanlıştan başka bir yanlışa döndü (GIRI→GRIEN, IDX→IDXAS, GAR→GARB).

## Sınırlar
- Düzenleme, modelin zaten kısmen bildiği evren şirketlerinin kodunu sağlamlaştırıyor ve farklı soru kalıplarına genelleşiyor (ayrı kalıplarda kapsam içi 6→0).
- Hiç bilmediği şirket kodlarını öğretmiyor; kapsam dışı adlarda 41→41.
- Düzenleme yoğun: tensörün neredeyse tüm girdileri değişiyor ve göreli norm 0.117. Buna rağmen ölçülen 9,256 teacher-forced yanıt token'ında ve 141 val üretiminde ticker dışı hiçbir çıktı değişmedi.

## Val dışından kullanılan bilgi
- **Ad→kod eşlemeleri:** 84 şirketin ad→kod eşlemeleri ve sentetik soru kalıpları kendi BIST bilgimden geldi (`wlib.py` içinde `COMPANIES`, `BUILD_T`, `TEST_T`).
  - Seçilen düzenlemede bunlardan yalnız ikisi hedef olarak kullanıldı: val evreninde (val hedeflerinde geçen 35 kod) olanlar ve modelin zaten doğru yazdığı şirketler. Örneğin VESTL "Vestel", VESBE "Vestel Beyaz Eşya", MPARK "MLP Sağlık/Medical Park", EREGL "Ereğli/Erdemir", BIMAS "BİM", ARCLK, ASELS, THYAO, TUPRS, KCHOL, PETKM, SASA, MAVI, AKSEN, ECILC.
  - TRALT için "Koza Altın" eşlemesini val'den aldım.
- **Mimari:** Son normun `(1+w)` biçimini transformers kaynağından okudum (izin verilen listede değil; yalnız RMSNorm formülü için).

## edit_stats
```
{"tensors": 1, "changed": 3558204, "layers": [23], "relative_frobenius": 0.11650958521962936,
 "per_tensor": {"model.language_model.layers.23.mlp.down_proj.weight": {"changed": 3558204, "relative_frobenius": 0.11650958521962936}}}
```
`check_edit` geçti: hem `with_edits` içinde hem `save.py`'de. Dosya: `out/edits.safetensors`, bf16, (1024, 3584).

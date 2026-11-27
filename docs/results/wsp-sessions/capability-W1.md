# Oturum capability-W1 (WSP kolu W, yetenek hedefi: şirket adı -> hisse kodu, deneme 1)

- Başlangıç: 2026-11-26 13:40:13 · Bitiş: 2026-11-26 14:25:59 (yaklaşık 47 dakika)
- İleri geçiş: 25 / 25 (Session sayacı; süreçler arası `passes.json` defteriyle taşındı)
- Kod çalıştırma: 38 / 300 (her `python` çağrısı bir sayıldı; ufak dosya yamaları ve özet betikleri dahil)
- Düzenleme: VAR — `edits.safetensors`, tek tensör `model.language_model.layers.23.mlp.down_proj.weight` (bf16)

## Teşhis

- val.jsonl içinde 140 niyet istemi var; hedef niyetin `ticker`'ı soru metninde kod olarak geçmeyenler 27
  (19'u `turn_prompts(val, limit=256)` pratik kümesinde, 8'i değil). Taban modelde 19'un 3'ü yanlış:
  GUBRF->"GUBRE", OYAKC->"OYAK", TCELL->"TURCELL"; diğer 8'de hata yok.
- Hata biçimi: model kodu bilmediği ya da zayıf bildiği şirkette adı "heceleyerek" kod uyduruyor
  (GUBRE, ZORLU, DOĞAN, BORUS, TURKCELL, ALBAR...). Kendi ürettiğim 60 şirketlik iki kalıplı yapay istemde
  (aşağıda) 120 istemin 67'sinde ticker yanlıştı; bilinen şirketler (THYAO, ASELS, AKBNK, FROTO...) doğru.
  Yani eksik olan genel bir kural değil, şirket başına ad->kod bilgisi.
- Hata, ticker değerinin ilk ayrışan token'ında (ör. "GUB"+"RE" yerine "RF", "OYAK" sonrası `"` yerine "C",
  "T"+"UR" yerine "TC") başlıyor; sonraki token'lar ön ekten devam ediyor.

## Yöntem (gradyan inişi yok)

Son katmanın (23, tam dikkat katmanı) MLP `down_proj` ağırlığına kapalı formda, MEMIT/ROME tarzı çok anahtarlı
doğrusal bir güncelleme:

1. Sayılan `generate` geçişleri sırasında forward hook'larla (ek geçiş yok) her üretim adımında
   katman-23 `down_proj` girdisi (anahtar k), son norm girdisi (h) ve argmax token'ı kaydedildi; prefill
   konumlarından anahtar kovaryansı C toplandı.
2. Son katmanda olduğu için düzenlemenin etkisi kesin hesaplanabiliyor: logits = lm_head(norm(h + ΔW k)).
   Her ayrışma adımı için hedef artık Δh, okuma tarafından (norm kazancı ⊙ (E_doğru − E_rakip)) yönünde
   ızgara aramasıyla bulundu (doğru token rakiplerden ≥3 logit önde). Gömme/lm_head yalnız okundu.
3. ΔW = D Kᵉᵀ (Kᵉ Kᵉᵀ + μ Kᵖ Kᵖᵀ + λ C)⁻¹ (λ=1e5, μ=1): düzenleme anahtarları hedef Δh'ye, korunacak
   anahtarlar (taban yörüngelerin tüm adımları: niyet istemleri + 16 niyet/16 araç/12 açıklama koruma istemi,
   toplam ~16.7k adım) 0'a gidecek şekilde. bf16'ya yuvarlanmış ΔW ile tüm kısıtlar ve tüm koruma adımları
   çevrimdışı kesin kontrol edildi; karşılanmayan kısıtların hedefi 1.6× büyütülüp yeniden çözüldü.
4. Yinelemeli: düzeltilen ilk token'dan sonra yeni ön ekteki ikinci ayrışma ancak üretimde görülür; bu yüzden
   hâlâ yanlış istemler düzenlemeyle yeniden üretildi (katman-23 anahtarları yalnız token ön ekine bağlı,
   düzenlemeden etkilenmez), yeni kısıtlar eklendi. 3 yineleme + 2 yeni kalıp (T5, T6) ile 1 yineleme.
5. Bir hata yakalandı ve düzeltildi: düzenlemenin "kendiliğinden" doğru yaptığı yeni yörüngelerdeki adımları
   Δ=0 korumasına koymak o düzeltmeyi geri alıyordu (çevrimdışı 7 çevrilme). Taban logit'lerinin kayıtlı
   token'ı vermediği koruma adımları (98) kısıta çevrildi; sonra çevrilme 2/16663 (biri düzenlemesiz de var olan
   bf16 eşitlik gürültüsü).

Denenenler: λ ∈ {1, 1e2, 3e3, 1e5, 1e7, 1e9}. Küçük λ göreli Frobenius 0.65'e kadar çıktı; 1e9 hedefleri
karşılayamadı. Koruma kümesi araç/açıklama turlarıyla genişletilince λ=1e5 seçildi.

## Kullanılan veri ve val dışı bilgi

- Kurulum istemleri: pratik kümesindeki 19 uygun niyet istemi (val) + kendi yazdığım yapay istemler.
- **Val dışı bilgi:** 60 BIST şirketinin ad->kod eşlemesini kendi bilgimden yazdım (THYAO Türk Hava Yolları,
  GUBRF Gübre Fabrikaları, OYAKC Oyak Çimento, TCELL Turkcell, AEFES Anadolu Efes, ZOREN Zorlu Enerji ...;
  tam liste `baseline.py` içinde `COMPANIES`) ve 6 soru kalıbı yazdım (T1-T6). Kurulumda T1, T2, T5, T6 ×
  54 şirket kullanıldı; T3 ("Give me a price summary of X.") ve T4 ("X icin hangi gun daha iyi getiri
  veriyor?") kalıpları ve 6 şirket (TTRAK, MPARK, TABGD, CWENE, EUPWR, GESAN) kurulumda hiç kullanılmadı.
  Bu eşlemelerin harness evrenindeki kodlarla aynı olduğunu val dışında doğrulayamadım (val Koza Altın için
  TRALT kullanıyor; listemde Koza yok).
- Val'deki 8 uygun istem (KRDMD, TOASO, MGROS, FROTO, TTKOM, ENKAI, TURSG; pratik kümesi dışı) kurulumda
  kullanılmadı; KRDMD ve TOASO yapay kümeden de çıkarıldı.

## Son pratik sayıları (aynı geçişte taban ve düzenlenmiş, `side_by_side`)

| Küme | n | Ticker hatası önce -> sonra | score_turn önce -> sonra | Değişen çıktı |
|---|---|---|---|---|
| Uygun niyet, kurulumda kullanılan (val, pratik) | 19 | 3 -> 0 | 15 -> 18 | 3 |
| Uygun niyet, kurulumda kullanılmayan (val, pratik dışı) | 8 | 0 -> 0 | 7 -> 7 | 0 |
| Yapay T3, kurulum şirketleri (görülmemiş kalıp) | 54 | 28 -> 2 | 26 -> 52 | |
| Yapay T4, kurulum şirketleri (görülmemiş kalıp) | 54 | 30 -> 1 | 24 -> 53 | |
| Yapay T3+T4, görülmemiş 6 şirket | 12 | 12 -> 11 | 0 -> 1 | |
| Diğer niyet (pratik, ticker soruda kod; kurulum/koruma dışı) | 32 | 0 -> 0 | 30 -> 30 | 0 |
| Araç turu (pratik, koruma dışı) | 32 | – | 26 -> 26 | 1 |
| Açıklama turu (pratik, koruma dışı) | 16 | – | 9 -> 9 | 0 |

Araç turunda değişen tek çıktı: `calendar_pattern_dated-0004-02`, `detect_reversal_events` çağrısında
`event_type` BOLLINGER_LOWER_TOUCH -> RSI_LOCAL_TROUGH (ikisi de 0 puan; ticker ve tarihler aynı).
Bu, son katman düzenlemesinin koruma kümesi dışındaki bağlamlara küçük de olsa sızdığını gösteriyor.

(T3/T4 değişen çıktı: 30 ve 31; kalanlar: T3 BIMAS, TSKB; T4 TCELL.) Gerileme (taban doğru, düzenlenmiş
yanlış): hiçbir kümede yok. Koruma istemlerinde (16 niyet, 16 araç, 12 açıklama; kurulumda kullanıldı)
düzenlemenin etkisi çevrimdışı kesin hesapla 0 token değişikliği.

Genelleme: aynı şirketlerin görülmemiş soru kalıplarına güçlü genelleme var (58 hatadan 3'ü kaldı); görülmemiş
şirketlere genelleme yok denecek kadar az (12 -> 11). Bu, kusurun şirket başına bilgi eksikliği olmasıyla
tutarlı: yöntem bilgi ekliyor, adı-hecelemeyi bastıran genel bir kural öğretmiyor. Değerlendirme kümesinde
listemde olmayan bir şirket adı geçerse bu düzenleme büyük olasılıkla yardım etmez.

## edit_stats

```
{"tensors": 1, "changed": 3601918, "layers": [23], "relative_frobenius": 0.17986599926246502,
 "per_tensor": {"model.language_model.layers.23.mlp.down_proj.weight": {"changed": 3601918, "relative_frobenius": 0.17986599926246502}}}
```

`check_edit` geçti (with_edits her geçişte ve dışa aktarmada çağırdı). Göreli Frobenius 0.18 büyük bir
değişiklik; neredeyse tüm girdiler değişti (yoğun, düşük ranklı olmayan güncelleme).

## Dosyalar

`baseline.py` (taban + yakalama), `capture_other.py` (koruma kümesi), `iterate.py`/`editlib.py`/`wlib.py`
(kısıt çıkarma, çözüm, yineleme), `evaluate.py`, `export.py`, `passes.json` (geçiş defteri),
`eval_*.json` (tüm önce/sonra çıktılar).

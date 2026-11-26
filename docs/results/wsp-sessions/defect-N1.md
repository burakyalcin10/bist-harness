# WSP N kolu: kusur hedefi `wrong_argument` (sektör argümanının çökmesi), deneme 1

- Model: `wsp-work\model` (Qwen3.5-0.8B + LoRA, birleştirilmiş, bf16). Ağırlık dosyalarına dokunulmadı, `edits.safetensors` üretilmedi. Bütün düzenleme denemeleri `Model.with_edits` / `side_by_side` ile bellekte yapıldı.
- Başlangıç: 07:37:33. Kesinti: yaklaşık 07:44 ile 11:17 arası (Claude Code süreci kapandı, tavana sayılmadı). Bitiş: yaklaşık 11:42. Kullanılan süre: yaklaşık 7 + 25 = **32 dakika**.
- Bütçe: **25/25 ileri geçiş**. Sayım kendi `budget.json` sayacımla yapıldı; süreç yeniden başlayınca da kaldığı yerden devam etti. Teacher-forced `model(...)` çağrıları da `_spend` ile sayıldı. Ayrıca **37 kod çalıştırması** yapıldı (betik koşuları ve küçük yama betikleri; ikisi hatayla bitti).
- Veri: yalnız `val.jsonl`. Hedef istemler `turn_prompts(val, limit=256)` içinden durumu `RUN_SECTOR_RELATIVE_ANALYSIS` olan 7 araç turu. Ek olarak val'deki 30 sektör turunun tamamı ve bunlardan türettiğim yeni soru kalıpları (aşağıda) kullanıldı.

## 1. Teşhis (tek cümle)
Sektör, istemde hiç yazmıyor (sistem mesajında `sector=None`). Model sektörü yalnız ticker'dan hatırlamak zorunda. Ticker kodları (ENKAI, EKGYO, TURSG…) şirket/sektör bilgisiyle zenginleşmiyor. L15 tam dikkat katmanı ticker kimliğini karar konumuna taşıyor, ama yanında sektör özelliği gelmiyor. Bu yüzden sektör değerinin ilk token'ında geç MLP'lerdeki ticker'dan bağımsız "varsayılan sektör" bileşenleri kazanıyor: L21 MLP nöron 2618 → "Steel", L18/L21 MLP → "Chem(icals)". Hata bir bilgi eksikliği. Yanlış bir yönlendirme değil.

## 2. Nasıl buldum, kanıtlar

**(a) Davranış (geçiş 1).** Val'deki ilk 16 sektör turunda baz model hedef 7 istemin 6'sında hatalı: 5 kez Steel, 1 kez Chemicals. 16 istemin 10'unda hatalı. Doğru çıkanlar neredeyse yalnız *company* senaryoları; bunlarda soruda şirket adı geçiyor ("Türk Telekom", "Coca-Cola", "Pegasus", "Türkiye Sigorta").

**(b) Aynı ticker, adla ve kodla (geçiş 3).** TURSG soruda yalnız kodla geçince P(Insurance) = 0.030 ve P(Steel) = 0.415. "Türkiye Sigorta" adıyla geçince P(Insurance) = 0.958. Sistem mesajı iki durumda da aynı (`ticker=TURSG`). Hatalı 9 istemde yalnız sorudaki kodu şirket adıyla değiştirdim (Enka İnşaat, Emlak Konut, Türk Hava Yolları…). Sonuç: 5/9 doğruya döndü (ENKAI 0.79, EKGYO 0.91/0.91, TURSG 0.96, THYAO 0.66). AKSEN "Aksa Enerji" adıyla Energy'ye kaydı; anlamca yakın, yine de yanlış. Yani cevap devresi çalışıyor. Eksik olan şey, ticker kodunun özne zenginleşmesi.

**(c) Kalıp değişince çöküş tamamlanıyor (geçiş 5).** 30 sektör istemini daha önce görülmemiş bir soru kalıbıyla, dili de çevirerek ve soruda yalnız ticker koduyla yeniden kurdum. İlk token doğruluğu 2/30 çıktı; doğru çıkanlar yalnız SASA→Chem ve EREGL→Steel (varsayılanla çakışan iki istem). Orijinal 30 istemde doğruluk 7/30 (geçiş 4).

**(d) Logit lens, karar konumunda (geçiş 2).** Karar konumu `<parameter=sector>\n` sonrası, sektör değerinin ilk token'ı. Hatalı istemlerde "Steel" yalnız **son katmanların** çıktısında argmax oluyor (L22/L23 sonrası). L14–L21 arasında aday sıralaması ticker'dan bağımsız aynı şablonu izliyor (Elect… → Retai/Dur → Autom/Chem). Doğru çıkan adlı istemlerde ise doğru sektör L15–L18'den itibaren argmax: TURSG-adlı için "Insur" L15'ten, TTKOM için "Tele" L18'den sonra.

**(e) Ticker kimliği nerede (offline, cap30).** Karar konumundaki MLP anahtarları ve artık akış üzerinde, tekrar eden ticker'larla LOO en yakın merkez sınıflaması yaptım. Sonuç L12–L14'te 2/19 (şans düzeyi), **L15'te birden 10–12/19**, L19–L22'de 12–14/19. L15 bir `full_attention` katmanı. Ticker kimliği karar konumuna L15 dikkatiyle geliyor ve sonraki katmanlarda okunabilir kalıyor; ama sektör mantığına çevrilmiyor.

**(f) Doğrudan logit katkısı (DLA).** Metrik: Steel logiti eksi 16 sektörün ilk token ortalaması, hatalı 23 istemin ortalaması. En büyük katkı **mlp21 +1.15**; aynı değer adlı/doğru istemlerde +0.26. Sonra mlp23 +0.75, mlp22 +0.69. "Chem" için en büyük katkı mlp18 +1.29 ve mlp21 +1.03. mlp21 içinde Steel'e yazan katkının neredeyse tamamı **tek nöron 2618** (hatalılarda +1.65, adlılarda +0.63).

**(g) Nedensel kontrol, nöron ablasyonu (geçiş 10).** L21 `down_proj[:, 2618]` sıfırlandı. Hedef 7'deki 5 Steel'in hepsi kayboldu, yerine Energy/Chemicals geldi. Hata sayısı **6/7 → 6/7**, değişmedi. Nöron Steel varsayılanının kaynağı, ama onu silmek bilgiyi getirmiyor. Bu da teşhisi doğruluyor: kusur eksik bilgi, varsayılan ise yalnız boşluğu dolduruyor. Bu nedenle "Steel'i bastır" türü bir düzenleme önerilmiyor.

**(h) Rastgele kontrol (geçiş 11).** `edits.random_control` ile aynı tensör, aynı değişen giriş sayısı ve aynı norm (relF 0.152) kullanıldı. Hata 6/7 → 6/7, sonuç değişmedi.

## 3. Önerilen düzenleme

**Tensör:** yalnız `model.language_model.layers.21.mlp.down_proj.weight` (1024×3584). Gömme, lm_head ve son norm'a dokunulmuyor. Değişiklik bütün tensörün bir sabitle çarpımı değil; `check_edit`'ten geçiyor.

**Neden L21 down_proj:** (e)'ye göre ticker kimliği karar konumunda L15'ten sonra okunabilir. (f) ve (g)'ye göre varsayılan sektör de tam bu katmanın MLP'sinden yazılıyor. Bu katman, anahtarın (ticker kimliği) hazır olduğu ve değerin (sektör logiti) doğrudan yazılabildiği en uygun yer. Offline taramada L17–L22 benzer doğruluk verdi; L21 aynı başarıyı en küçük yan etki ve en küçük normla sağladı (s09: L21 için generic RMS 0.044, relF 0.15; L19 için 0.069 ve 0.19).

**Hesap (kapalı form, MEMIT tarzı anahtar→değer, gradyan yok):**
1. *Anahtarlar K.* Karar konumunda (istem + `<tool_call>\n<function=rank_sector_relative_strength>\n<parameter=sector>\n`), L21 `down_proj` girdisi (3584 boyut). Bir teacher-forced ileri geçişle alınıyor. Önerilen sürüm 60 anahtar kullanıyor: val'deki 30 sektör turu ve aynı 30 turun bir soru kalıbı çevirisi ("How did {T} perform against the other stocks in its sector?" / "{T} sektöründeki diğer hisselere göre nasıl bir performans gösterdi?").
2. *Hedef değerler R.* Her istem b için artık akışta istenen değişim r_b = s_b · ŵ_b, burada w_b = ρ_b ⊙ (U[g] − ortalama_{c≠g} U[c]). ρ_b son RMSNorm'un o istemdeki eleman bazında doğrusallaştırması (normed/pre); U bağlı gömme; g altın sektörün ilk token'ı; c öteki 15 sektörün ilk token'ları. s_b en küçük adım: doğrudan etkiyle altın token her rakibi **4 logit farkla** geçecek kadar. Ortalama |r| yaklaşık 0.8–0.96.
3. *Koruma kovaryansı C.* L21 `down_proj` girdisinin ikinci momenti: (i) 30 sektör isteminin bütün konumları (16 393 konum) ve (ii) sektör dışı 16 araç isteminin, altın yanıtlarıyla birlikte bütün konumları (12 540 konum; yan etki test kümesiyle örtüşmüyor). C = C_sektör + C_diğer.
4. *Çözüm.* ΔW = Rᵀ K (λC + KᵀK + μ·ort(diag C)·I)⁻¹, λ = 1, μ = 1 (float64). W' = W + ΔW, bf16'ya yuvarlanıyor.
5. İstatistik (`edit_stats`): tek tensör, rank ≤ 60 yoğun güncelleme, 3.61 M giriş değişiyor, **göreli Frobenius 0.200**. Yalnız orijinal 30 anahtarla ve yalnız C_sektör ile kurulan sade sürüm: relF 0.152.

**Beklenen etki ve ölçülenler (hepsi `side_by_side`, greedy, max_new_tokens = 128; hata = `defect_rate(..., "wrong_argument")`):**

| Küme | Baz | Sade sürüm (30 anahtar, C_sektör) | Önerilen sürüm (60 anahtar, C_sektör + C_diğer) |
|---|---|---|---|
| **Hedef 7 istem (orijinal)** | **6/7** | **0/7** | **0/7** |
| İlk 16 sektör istemi (orijinal) | 10/16 | 1/16 | 1/16 |
| Kalıp-2 (çeviri) 0–15, sade sürüm için görülmemiş | 15/16 | 5/16 | (eğitimde kullanıldı) |
| Kalıp-2, 16–29 | 13/14 | 3/14 | (eğitimde kullanıldı) |
| **Kalıp-3 (iki sürüm için de görülmemiş)** 0–15 | 15/16 | 4/16 | **1/16** |
| Kalıp-3, 16–29 | 13/14 | 3/14 | 1/14 (60 anahtar + yalnız C_sektör ile ölçüldü) |
| Sektör dışı 16 araç turu, aynı çıktı | – | 16/16 aynı | **16/16 aynı** (C_diğer olmadan 15/16: bir RUN_BACKTEST'te `A_TECHNICAL` → `B_TECH_SECTOR` kaydı) |
| 8 intent + 8 explanation, aynı çıktı | – | 16/16 aynı | 16/16 aynı (60 anahtar + yalnız C_sektör ile ölçüldü) |

Hedef istemlerde L'nin hata sayısı: **baz 6/7 → önerilen düzenleme ile 0/7**. Bu sayı örneklem içidir: hedef istemlerin anahtarları fit'te kullanıldı. Görülmemiş kalıp-3'te hedef 7 ticker'ın sorularında da 0/7 ölçüldü.

## 4. Kalan hatalar ve riskler
- **Yalnız bilinen ticker'lar.** Düzenleme bir anahtar→değer tablosu. Val'de sektörü bilinen 19 ticker'ı düzeltiyor. Değerlendirme setinde başka ticker'lar (ör. FROTO, BIMAS, KRDMD, TCELL, ASELS; val'de bunların sektör turu yok) Steel/Chem varsayılanına düşmeye devam eder. Düzenlemenin onları düzeltmesi beklenmemeli. Gerçek düzenlemede bütün evrenin ticker→sektör tablosu (`peers.sector_group`; bu oturumda okumam yasaktı) aynı formülle eklenmeli. Her ticker için en az iki soru kalıbı ve iki dil kullanılmalı.
- **Tek harfli ilk token'lar.** "Cement" → `C`+…, "Airlines / Transport" → `A`+…. OYAKC her sürümde "Chemicals"e gidiyor: düzenleme `C`'yi seçtiriyor, ama ikinci token'da model "hemicals"e devam ediyor. Çözüm: ikinci karar konumu için de (`…\nC` sonrası) bir anahtar/değer çifti eklemek. ARCLK'te benzer biçimde "Durability" çıkıyor; `Dur` sonrası devam yanlış.
- **Anahtar dağılımı.** Yalnız şirket adıyla görülmüş ticker'lar (TTKOM, CCOLA) sade sürümde koda genellenmedi. 60 anahtarlı sürüm bunu düzeltti. Anahtar çeşitliliği (kalıp ve dil) genellemenin ana belirleyicisi.
- **Büyüklük.** relF 0.20, yoğun ve rank ≤ 60 bir güncelleme. Kontrol kollarına göre büyük. C pratik veriden kestirildiği için genel metinde dar. Yan etki 48 istemde (16 araç + 16 intent/explanation + sektör dışı) görülmedi, ama C_diğer olmadan bir backtest strateji seçimi kaydı. Bu, sektöre benzer karar konumlarının risk taşıdığını gösteriyor. Değerlendirmeden önce bütün durumlarda daha geniş bir regresyon taraması gerekli. μ artırılırsa norm düşer, ama doğruluk da düşer: sade sürümde μ = 100 ile relF 0.077 oluyor ve kalıp-2'de 9/16 hata kalıyor.
- **Ölçüm notu.** İlk 60 anahtarlı denemede (geçiş 14–15) `ratio_of` bir sıfır artık girişte NaN üretti ve model "!!!!" çıkardı. `defect_rate` bu çıktıları `wrong_argument` saymadığı için (çağrı yok) 0 hata gösterdi. Hata düzeltilip geçişler 18–19'da yeniden ölçüldü. Tablodaki sayılar düzeltilmiş koşulardan. Bu, "0 hata"nın `unparsed` ile birlikte okunması gerektiğini de gösteriyor.

## 5. Geçiş günlüğü (25/25)
1 baz üretim (16) · 2 lens/DLA (16) · 3 şirket adı karşı-olgusu (9) · 4 cap30 + kovaryans (30) · 5 kalıp-2 yakalama (30) · 6–9 sade sürüm: sektör, kalıp-2a, araç, intent/expl · 10 nöron 2618 ablasyonu · 11 rastgele kontrol · 12 sade sürüm kalıp-2b · 13 μ = 100 · 14–15 60 anahtar (NaN hatası, geçersiz) · 16–17 sade sürüm kalıp-3a/3b · 18–19 60 anahtar kalıp-3a/3b · 20–21 60 anahtar araç / intent-expl · 22 C_diğer yakalama · 23–25 önerilen sürüm: araç, sektör, kalıp-3a.

Betikler ve ara dosyalar: `wsp-work\sessions\defect-N1\` (s01–s13, common.py, tf.py, capture.py, fit.py, para.py, cap30.pt, cap_para.pt, cap_named.pt, cov30.pt, cov_tool21.pt, test_*.json). Yalnız bellek içi deneme yapıldı; düzenleme dosyası yok.

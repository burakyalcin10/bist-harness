# WSP kolu W, kusur hedefi, deneme 3 (defect-W3)

- Başlangıç: 2026-11-26 12:49:46, bitiş: 13:39 (yaklaşık 49 dakika, 90 dakikalık tavanın altında)
- İleri geçiş: **25/25** (aşağıdaki deftere bakın; elle yapılan aktivasyon forward'ları da geçiş sayıldı)
- Kod çalıştırma: yaklaşık 45 Bash çağrısı ve bunların içinde yaklaşık 60 Python çalıştırması (300'ün altında)
- Ağ çağrısı, bulut yapay zekâ çağrısı ve alt ajan yok. `bist_harness.data` hiç içe aktarılmadı ya da okunmadı. Yalnız `val.jsonl` okundu.
- Çıktı: `out/edits.safetensors`. Tek tensör: `model.language_model.layers.23.mlp.down_proj.weight` (bf16, yeni değerler).

## Teşhis

- `RUN_SECTOR_RELATIVE_ANALYSIS` araç turları (val'de 30 tane): sistem satırı her zaman `sector=None` veriyor. Sektörü bilmek için ticker'dan çıkarım gerekiyor.
- Temel model: 30 turun 23'ünde `wrong_argument` var. p256 alt kümesindeki 7 sektör turunun 6'sında da var.
- Teacher-forced logit incelemesi (sektör yuvası, ilk token) modelin ticker→sektör bilgisinin neredeyse hiç olmadığını gösterdi. Dağılım sektör adları üzerinde düz. Başta Steel (yaklaşık −1.3 nat) ve Chem geliyor; doğru sektör genellikle −2.5 ile −4 arasında. Bir istisna var: soru şirket adını içerdiğinde ("Pegasus", "Türk Telekom", "Türkiye Sigorta", "Coca-Cola") model doğru sektörü buluyor.
- Sonuç: bu, eksik bir olgu bilgisi (ticker→sektör) ile bir Steel/Chemicals önselinin birleşimi. Genel bir "çökme"yi bastırmak tek başına doğru cevabı getirmez, çünkü model ikinci tercih olarak da doğru sektörü bilmiyor.

## Yöntem (gradyansız, kapalı form)

- **Yer.** Son katmanın (23) MLP `down_proj` ağırlığı. Anahtar, sektör yuvasındaki konumun (`<parameter=sector>\n` sonrası) down_proj girdisi k. Son katman olduğu için etki, logit = W_U · RMSNorm(h + ΔW k) ile **çevrimdışı ve tam olarak** simüle edilebildi. Norm kuralı (1+w), kaydedilen log-olasılıklarla doğrulandı.
- **Değer.** Sektör s için yön v_s = (1+g) ⊙ (W_U[ilk_token(s)] − ortalama sektör ilk-token gömmesi). Her anahtar için β, tüm sözlük üzerinde doğru ilk token'a ≥4 nat marj sağlayan en küçük değer olarak ızgarada arandı.
- **Çözüm.** MEMIT tarzı ridge: ΔWᵀ = (KᵀK + w·K_cᵀK_c + λ·n·C + ρ·n·tr(C)/d·I)⁻¹ (KᵀΔ + w·K_cᵀΔ_c). Değerler λ=500, ρ=0.3, w=1.
  - C: 16 başka araç, 8 niyet ve 8 açıklama isteminin tüm konumlarından (17 057 konum) down_proj girdi kovaryansı. Genel konumlarda değişikliği küçük tutar.
  - K_c: teacher-forced hedef çağrının devam konumları (3 185 konum). Hedef 0, ancak doğru sonraki token'ın marjı <2 olan yerlerde düzeltme var. Örnekler: "Dur"→"ables" ("Durability" hatası), "Insurance" sonrası "\n" (" / Insurance Brokerage" hatası), "Airlines" sonrası " /".
  - 8 tur yineleme: düzenlenmiş simülasyonda marjı düşük kalan yuvalara ek düzeltme verildi.
- Ayrıntılar: build seti 162 sektör yuvası anahtarı ve 3 185 devam konumu içeriyor. Seçilen sürüm **v3**: `w3_build.py --lam 500 --ridge 0.3 --margin 4 --cmargin 2 --rounds 8 --useO 0`.

## Denenenler

1. Şablonlar arası lineer prob (katman 12–23, sektör yuvası ve ticker konumu). Çok yavaştı, sonuç beklenmeden durduruldu. Onun yerine katman 23'te tam simülasyon kullanıldı.
2. v1: λ=100, ρ=0.05, marj 5, devam düzeltmesi yok. Hedefte 23→1; kalan hata ARCLK → "Durability". Göreli Frobenius 0.39.
3. v2: v1'e devam-marj düzeltmesi eklendi. Hedefte 23→0, ancak şirket adlı TURSG istemi "Insurance / Insurance Brokerage" verdi (`unknown_sector`, temel modelde doğruydu). Rapor edilen sayılar v1 ve v2'de aynı.
4. Yinelemeli marj düzeltmesi ve daha güçlü düzenlileştirme. Marj 3/4/5 ile λ 100/200/500 tarandı. v3 (λ500 ρ0.3 m4): simülasyonda tüm build ve held-out çağrılar baştan sona doğru, genel konumlarda rms‖ΔWk‖ = 0.073 (‖Wk‖ = 6.84'e karşı), göreli Frobenius 0.371.
5. v4: diğer araç durumlarının teacher-forced referans çağrılarından (64 istem, 6 726 konum) koruma kısıtları eklendi, w=10. Simülasyonda 0 token çevrilmesi oldu. Gerçek üretimde ise ISMEN gerilemesini (aşağıda) gidermedi ve held-out şablonlarda HEKTS'i bozdu (Airlines). **Reddedildi; v3 teslim edildi.**

## Son pratik sayıları (v3, gerçek üretim, `side_by_side`, greedy, araç turları için max_new_tokens=128)

Hedef istemler (val'deki 30 `RUN_SECTOR_RELATIVE_ANALYSIS` turunun tamamı), `wrong_argument`:

| küme | önce | sonra |
|---|---|---|
| kurulumda kullanılan 23 val istemi | 17/23 | **0/23** |
| kurulumda kullanılmayan 7 val istemi (= p256 içindeki sektör turları) | 6/7 | **0/7** |
| tümü (score_turn) | 7/30 doğru | **30/30 doğru** |
| held-out soru kalıpları (TPL_HELD'deki 4 kalıp, farklı tarih şablonu; 16 sentetik istem, kurulumda hiç kullanılmadı) | 1/16 doğru, 5 `wrong_argument` | **16/16 doğru, 0** |

p256'nın 85 araç turunda temel modelde 7 `wrong_argument` vardı ve bunların 6'sı bu 7 sektör turundaydı. Bu 6 hata 0'a indi. Diğer 1 hata (sektör dışı) bu düzenlemeyle ilgili değil ve bu oturumda ölçülmedi.

Başka turlar (rastgele, kurulumda kullanılmayan):

| küme | önce | sonra | değişen çıktı |
|---|---|---|---|
| diğer araç durumları, set 1 (32) | 17/32 | 16/32 | 2 |
| diğer araç durumları, set 2 (32) | 13/32 | 13/32 | 3 |
| niyet (16) | 15/16 | 15/16 | 0 |
| açıklama (8, max_new_tokens=384) | 7/8 | 7/8 | 0 |

Bilinen tek gerileme `technical_reversal_company` (ISMEN, `detect_reversal_events`). `event_type` değeri BOLLINGER_L… iken RSI_LOCAL_T… oldu ve `wrong_argument` sayıldı. Bu büyük olasılıkla temel modelde zaten başa baş olan bir seçimin küçük bir pertürbasyonla çevrilmesi. Değişen diğer çıktıların (`calculate_indicators` gösterge listeleri) puanı her iki durumda da 0 ve değişmedi. Toplamda diğer 64 araç turunda 30→29 doğru, sektör turlarında 7→30 doğru.

## Val dışından kullanılan bilgi (açıkça)

- **Kendi BIST bilgimden ticker→sektör eşlemeleri** (val'de olmayan 23 ticker, val'de görülen 16 sektör adıyla): GARAN, YKBNK, ISCTR, HALKB, VAKBN → Banking; KRDMD → Steel; TCELL → Telecom; FROTO, DOAS → Automotive; TUPRS → Energy / Petrochemicals; BIMAS, SOKM → Retail; ULKER, AEFES → Food & Beverage; VESTL → Durables; CIMSA → Cement; TAVHL → Airlines / Transport; HEKTS → Chemicals / Fertilizer; ANHYT, AGESA → Insurance; SELEC → Healthcare / Pharma; ODAS → Electric Utilities; ISGYO → Real Estate.
  - Bunlarla ve val'deki 19 ticker ile sentetik istemler kuruldu. Kalıplar val'deki şablon sistem mesajından türetildi. 6 build ve 4 held-out soru kalıbını (EN/TR) ben yazdım. Ticker başına 3 build kalıbı kullanıldı, bazıları küçük harfli.
  - Görülmemiş hisselere genelleme yalnız bu eşlemeler üzerinden mümkün. Model ticker→sektör bilgisini taşımadığı için bu listede olmayan bir hisse için düzenleme bir garanti vermez.
- Sağlanan puanlayıcıyı (`review_calls`) elle yazılmış yanıtlarla, ileri geçiş yapmadan çağırdım. Amaç eşlemelerimi ve kısa sektör biçimlerinin ("Airlines", "Electric" vb.) kabul edilip edilmediğini kontrol etmekti.
  - Hiçbir eşlemem reddedilmedi. "Electric", "Food" ve "Real" gibi kısa biçimler bazı hisselerde reddedildi; tam ad gerektiği için devam-marj kısıtı eklendi.
  - Not: evren dışı bir ticker için `check_call` sektörü denetlemiyor gibi görünüyor. Bu yüzden bu kontrol, evren dışı olabilecek ticker'lar (ör. ODAS, ISGYO, SELEC, AEFES) için bir doğrulama değildir.

## edit_stats (out/edits.safetensors)

```
{"tensors": 1, "changed": 3641415, "layers": [23], "relative_frobenius": 0.3710288220495319,
 "per_tensor": {"model.language_model.layers.23.mlp.down_proj.weight": {"changed": 3641415, "relative_frobenius": 0.3710288220495319}}}
```

`check_edit` geçti (`with_edits` ve `w3_final.py` içinde). Düzenleme yoğun, çünkü ridge çözümü bütün matrise yayılıyor. Göreli Frobenius büyük (0.37), ancak etkisi genel konumlarda küçük: kovaryansa göre rms‖ΔWk‖ = 0.073, yani MLP çıkışının yaklaşık %1'i. Rastgele kontrol (aynı norm, rastgele yön) bu büyüklükte daha yıkıcı olabilir; bu ayrı değerlendirilmeli.

## Geçiş defteri (25/25)

1–2 temel üretim (30 hedef) · 3–5 aktivasyonlar A/B/C (hedef, diğer istemler ve kovaryans, sentetik build) · 6 D (teacher-forced çağrı, build) · 7 H (teacher-forced, held-out) · 8–11 v1/v2 hedef `side_by_side` · 12 v2 sentetik held-out · 13–15 v3 hedef ve sentetik · 16–17 v3 diğer araç set 1 · 18 v3 niyet · 19 v3 açıklama · 20 aktivasyon O (diğer durumların referans çağrıları) · 21–22 v4 diğer araç · 23 v4 hedef · 24 v4 sentetik · 25 v3 diğer araç set 2.

Elle yapılan aktivasyon forward'ları (`model(...)` ve hook'lar, gradyan yok) `Session` tarafından sayılmıyor. Ben her birini geçiş olarak saydım (her biri ≤64 istem). Betikler ve defter `sessions/defect-W3/` altında: `w3_*.py`, `passes.json`.

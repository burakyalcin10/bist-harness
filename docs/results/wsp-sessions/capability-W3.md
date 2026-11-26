# WSP kolu W, yetenek hedefi, deneme 3: şirket adından hisse koduna

- Başlangıç: 2026-11-26 14:56:10. Bitiş: 15:20:00 (yaklaşık 24 dakika).
- İleri geçiş: 25 / 25. Geçişleri `ledger.json` dosyasında tek tek saydım. `Session` sayacı her süreçte sıfırlandığı için sayımı süreçler arasında ben tuttum.
- Kod çalıştırma: 24 kabuk çağrısı (300 sınırı). 1 tanesi durduruldu (CPU'da çok yavaş kalan ilk çözücü). Bunlardan 15'i Python betiği çalıştırmasıydı.
- Sonuç: düzenleme var. `edits.safetensors` dosyasında tek tensör var: `model.language_model.layers.23.mlp.down_proj.weight`.

## Teşhis

- Niyet isteminin sistem mesajında şirket ve kod listesi yok. Ad→kod eşlemesi tamamen modelin kendi bilgisinden geliyor. Bu yüzden hata bir "kopyalama/geri çağırma becerisi" eksiği değil, eksik ya da yanlış olgu bilgisi.
- Val'de uygun istem sayısı 27: hedef `ticker` soru metninde kod olarak geçmiyor. Temel modelde 3 hata var: GUBRF→GUBRE, OYAKC→OYAK (`technical_reversal_company-0006-00`), TCELL→TURCELL. Diğer OYAKC istemi doğru.
- Kendi yazdığım başka kalıplardaki sorularda (16 sentetik soru) aynı üç şirket 16 sorunun 15'inde yanlış çıktı (GUBRE, OYAK, TURCELL/TURKCELL). Hata kalıba bağlı değil, şirkete bağlı.
- Val'de geçmeyen 48 BIST şirketini kendi bilgimle denedim: 32'si yanlış (ör. BBVA, SBANC, ZORLU, CELEBI, ISMEN). Model ancak eğitim evreninde gördüğü şirketlerde güvenilir. Hata biçimi her zaman aynı: kod yerine adı büyük harfe çeviriyor ya da kısaltıyor.
- Sonuç: genel bir "ad→kod" becerisini ağırlıkla öğretmek mümkün görünmüyor, çünkü bilinmeyen kodu hiçbir yön üretemez. Yapılabilecek olan olgu eklemek ve bunu kalıplar arasında genelleştirmek.

## Yöntem

1. **Son katman.** Yalnız katman 23'ün MLP `down_proj` ağırlığını düzenledim. Bu katmanın çıktısını sonraki hiçbir katman okumaz. Bu yüzden her adımın anahtarı (down_proj girdisi) yalnız token dizisine bağlıdır ve düzenlemeden etkilenmez. Düzenlenmiş modelin, bilinen bir yörüngedeki her adımda vereceği karar çevrimdışı ve kesin olarak hesaplanabilir (bf16 yuvarlaması dahil): `logits(h + ΔW·k)`. Son norm `(1+g)` biçiminde. Bunu yakalanan argmax'larla doğruladım (0.999 uyum).
2. **Yakalama.** Geçişler sırasında kanca (hook) kullandım: geçiş 1–9 temel çıktılar, geçiş 16–18 aynı çıktıların yeniden yakalanması (çıktılar birebir aynı çıktı). Kancalar her adımda katman 17–23'ün down_proj girdisini, son norm öncesi artığı ve argmax'ı kaydetti. Ayrıca istem token'ları üzerinden ikinci moment matrisi `C` biriktirdi.
3. **Öğretmen zorlaması (geçiş 10–15).** Yine kancayla, lm_head çıktısında doğru kod token'larını zorladım. Böylece doğru yörüngedeki her kod adımının anahtarını tek turda topladım; tur tur yinelemeye gerek kalmadı. Not: kapanış tırnağı ayrı token sanıldığı için (model `",` tek token üretiyor) kurulum seti, doğru olan istemleri de içerdi. Bu yüzden 6 geçiş harcandı, planladığım 3 değil. Bu istemler yalnızca "doğru token kalsın, marj ≥3" kısıtı olarak kullanıldı.
4. **Hedef artık değişimi δ.** Her kod adımında doğru token'ın en yakın rakibini en az 3 logit geçmesi için `δ` hesapladım (logit farkının gradyanı üzerinde adımlar). Kapanış adımında tırnakla başlayan bir token seçilmeli. Zaten doğru olan adımlarda δ = 0.
5. **Çözüm (MEMIT/ROME tarzı, en küçük C-normu).** Formül: `ΔW = D (Kᵀ C'⁻¹ K)⁻¹ Kᵀ C'⁻¹`. Burada `C' = C + E[kkᵀ]_(temel yörüngelerin yarısındaki çözme adımları) + 0.01·ort(diag)·I`. Kısıt sayısı 290 (kod adımları, kapanış adımları, yol üstündeki doğru adımlar). Önce tek-rank seçicilik analizi yaptım (analyze2). Artırılmış C ile aynı şirketin başka kalıplarına aktarım ortalama 0.75, başka bağlamlara sızıntı p99 0.07–0.10 çıktı.
6. **Çevrimdışı kontrol.** 290 kısıtın hepsi sağlandı. Kurulumda kullanılmayan 9 yanlış para-holdout isteminin ilk sapma adımı 9/9 düzeldi. Temel yörüngelerde (val niyet, sentetik, 16 başka niyet, 16 araç, 12 açıklama) EOS'a kadar değişen argmax yok. Tek istisna ULKER: aynı kodu farklı token'layan bir yörünge (UL+KER yerine ULK+ER).
7. `check_edit` geçti (`with_edits` içinde ve ayrıca açıkça). Embed, lm_head ve son norm düzenlenmedi.

Denenen ama seçilmeyen ayarlar: marj 2/3/5, C artırma ağırlığı w 0.3/1/3, ridge 0.003/0.01/0.1, yol üstü kısıtları açık/kapalı. Seçilen ayar marj 3, w 1, ridge 0.01. Daha küçük ridge (0.1) normu düşürdü ama val yörüngelerinde fazladan değişim getirdi. Kısıtsız sürüm 7 yol üstü adımı bozdu. Katman 17–22 de çevrimdışı seçicilikte benzerdi. Katman 23'ü kesin çevrimdışı doğrulama olanağı için seçtim.

## Son pratik sayıları (gerçek geçişler, düzenlemeli)

| Küme | n | Önce yanlış ticker | Sonra yanlış ticker | Değişen çıktı |
|---|---|---|---|---|
| Val uygun niyet istemleri (hepsi) | 27 | 3 | 0 | 3 (yalnız düzelen üçü) |
| ...bunların 3 yanlışı (kurulumda düzeltme hedefi) | 3 | 3 | 0 | 3 |
| ...24 doğru istem (kurulumda yalnız "doğru kalsın" kısıtı) | 24 | 0 | 0 | 0 |
| Sentetik kalıplar, 3 şirket, kurulumda **kullanılmadı** (para-holdout) | 10 | 9 | 0 | 9 |
| Eklenen şirketlerin yeni kalıpları, kurulumda **kullanılmadı** (SISE, GARAN, HALKB, AEFES, ISCTR, DOHOL) | 6 | temel bu kalıpta ölçülmedi (aynı şirketler başka kalıpta yanlıştı) | 2 (AEFES→" Anadolu Efes", ISCTR→ISBNK) | – |
| Hiç olgu eklenmemiş yeni şirketler, kurulumda **kullanılmadı** (side_by_side) | 16 | 15 | 15 | 4 (SARKU→SARK, REEDER→READER, GRIEN→GIRI, VSTEL→VESTL; hepsi önce de yanlıştı) |
| Kurulum sentetikleri (32 yanlış + 16 doğru şirket) | 48 | 32 | 0 (çevrimdışı kesin hesap; gerçek geçişle ayrıca ölçülmedi) | – |
| Diğer niyet istemleri (uygun olmayan, pratik örneklem) | 16 | puan 16/16 | puan 16/16 | 0 |
| Araç istemleri | 16 | puan 15/16 | puan 15/16 | 0 (defect sayıları aynı: missing_call 1→1, diğerleri 0) |
| Açıklama istemleri | 12 | puan 12/12 | puan 12/12 | 0 |

Diğer niyet, araç ve açıklama istemleri kurulumda doğrudan kısıt olarak kullanılmadı. Ancak temel yörünge anahtarlarının yarısı `C'` artırmasına girdi, yani "korunacak dağılım" olarak kullanıldı.

## Gerekçe ve sınırlar

- Düzenleme bir olgu tablosu ekliyor: val'deki 3 şirket ile kendi bilgimden 45 BIST şirketi. Bunların 32'si temelde yanlıştı, 13'ü doğruydu ve yalnızca marj kısıtı aldı. Eklenen şirketlerde öğrenilen eşleme yeni soru kalıplarına büyük ölçüde aktarılıyor: para-holdout 9/9, yeni kalıp 4/6.
- **Olgu eklenmemiş şirket adlarına genelleme yok** (15→15 yanlış). Modelin bilmediği bir kodu ağırlık düzenlemesi tahmin ettiremez. Değerlendirme setinde bu listede olmayan şirketler varsa iyileşme beklenmez.
- Düzenleme yoğun: tensördeki 3.6 milyon girdinin neredeyse tamamı değişti ve relative Frobenius 0.127. Ölçülen diğer turlarda 44 istemin hiçbirinde çıktı değişmedi. Yine de tensör normu büyük oranda kaydı.
- Val'in 24 doğru uygun istemi kurulumda yalnız marj kısıtı olarak kullanıldı. Bu yüzden val içinde "kurulumda hiç görülmemiş uygun istem" kalmadı. Kullanılmayan kanıt sentetik para-holdout, yeni kalıp ve yeni şirket kümelerinden geliyor.

## Val dışından kullanılan bilgi

- Şirket adı→BIST kodu eşlemeleri kendi bilgimden geldi: `synth.py` içindeki UNSEEN (48), NEWPHR (6) ve NEWCO (16). Bunlardan 45'i düzenlemeye kısıt olarak girdi (32 düzeltme, 13 koruma). Doğruluklarını harness evren listesiyle kontrol etmedim (o modülü okumak yasaktı).
- Soru kalıpları da kendi yazdığım şablonlar (`synth.TEMPLATES`). Val'deki kalıplara benzetildi.

## edit_stats

```json
{"tensors": 1, "changed": 3602793, "layers": [23], "relative_frobenius": 0.12730226445279577,
 "per_tensor": {"model.language_model.layers.23.mlp.down_proj.weight": {"changed": 3602793, "relative_frobenius": 0.12730226445279577}}}
```

## Dosyalar

Hepsi `...\sessions\capability-W3\` altında:

- Betikler: `common.py`, `synth.py`, `base_elig.py`, `base_other.py`, `analyze1.py`, `analyze2.py`, `forced.py`, `solve.py`, `eval1.py`, `eval2.py`.
- Geçiş kaydı: `ledger.json`.
- Sonuçlar: `base_elig.json`, `base_other.json`, `eval1.json`, `eval2.json`.

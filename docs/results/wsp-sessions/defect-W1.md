# WSP kolu W, kusur hedefi, deneme 1: `wrong_argument` (sektör argümanının çökmesi)

- Başlangıç: 2026-11-26 07:05:44 · Bitiş: 07:37 (yaklaşık 32 dk, 90 dk tavanının altında)
- İleri geçiş: **17 / 25** (her `generate`, `side_by_side` ve toplu teacher-forced `forward` çağrısı bir geçiş sayıldı; OOM ile düşen 1 çağrı da sayıldı; kayıt: `../passes.json`)
- Kod çalıştırma: **20 / 300** (Git Bash çağrısı; 17'si Python betiği, 3'ü dosya/kaynak listeleme)
- Düzenleme: **var**, `edits.safetensors` (3 tensör)

## Teşhis

1. **Kusurun biçimi.** `RUN_SECTOR_RELATIVE_ANALYSIS` durumundaki 30 araç turunun (val.jsonl'in tamamı) sistem iletisi `sector=None` diyor. Model sektörü yalnızca tickerdan çıkarmak zorunda. Temel modelin 30 turdan 23'ünde `wrong_argument` var: çoğunlukla "Steel", bazen "Chemicals". Sorunun şirket adını verdiği (`sector_laggard_company`) turlarda model çoğunlukla doğru buluyor, yalnız ticker verildiğinde buluyor.
2. **Logit düzeyi.** Sektör değerinin ilk tokenı teacher-forced olarak okundu. Doğru sektörün ilk tokenı çoğu yanlış turda 1. ile 9. sırada; "Steel" bir varsayılan önsel gibi en üste çıkıyor. Bilgi zayıf ama tamamen yok değil.
3. **Temiz/bozuk karşılaştırması (activation patching mantığı).** Aynı istem bir kez de `sector=<doğru sektör>` ile çalıştırıldı: 30/30 doğru (sıra 0). İki koşu arasındaki artık akış farkı katman 12'den sonra büyüyor (|Δh| L14: 1.1, L19: 4.4, L22: 6.7).
4. **Anahtarlar tickerı taşıyor.** Değer konumundaki `mlp.down_proj` girdileri (merkezlenmiş) ancak L15'ten itibaren tickera göre kümeleniyor: aynı ticker için kosinüs yaklaşık 0.5, farklı tickerlar için yaklaşık 0. Leave-one-out en küçük kareler çözümüyle aynı tickerın başka ifadesi L15 ile L22 arasında 19 istemin 15'inde doğru sektöre eşlendi. Sonuç: düzenleme yeri **son katmanların MLP down_proj'u, sektör değeri konumu**.

## Düzenleme (gradyansız, kapalı form)

MEMIT tarzı anahtar→değer en küçük kareler çözümü, katman 20, 21 ve 22'de `mlp.down_proj.weight`:

- K: bozuk koşuda sektör değeri konumundaki down_proj girdileri (30 istem)
- V: hedef katman 22'deki temiz eksi bozuk artık farkı, üç katmana eşit bölünmüş (gain 1.0)
- Korunan anahtarlar: 20 sektör dışı araç turu ve 10 niyet turunun bütün yanıt konumları (practice-256 dışından seçildi, teacher-forced), ağırlık mu=10
- Genel anahtar ikinci momenti C: sektör ve korunan istemlerin bütün konumları (yaklaşık 52 bin konum), lam=1000; özdeşlik ridge eta=1.5
- `dW = V Kᵀ (K Kᵀ + lam·C + mu·Kp Kpᵀ + eta·I)⁻¹`, bf16'ya yuvarlandı (yuvarlama kaybı yok, keep=1.0). Üç tensörün tamamı `check_edit`'ten geçiyor.

### Denenenler (teacher-forced, bölünmüş: 22 istemle kur, aynı tickerların 8 başka ifadesinde sına)

| yapı | relF/tensör | kurulan ilk-token doğru | dışarıda bırakılan |
|---|---|---|---|
| L20–22, eta=1.0 | 0.13 | 21/22 | 7/8 |
| L20–22, eta=5, gain=0.6 | 0.04 | 18/22 | 4/8 |
| L20–22, eta=3 | 0.08 | 21/22 | 5/8 |
| **L20–22, eta=1.5 (seçilen)** | 0.11 | 21/22 | **7/8** |

Daha küçük normlu düzenlemeler aynı tickerın yeni ifadelerine daha kötü genelledi. Mühürlü değerlendirmede beklenen durum bu (aynı evren, yeni soru), bu yüzden eta=1.5 seçildi ve 30 istemin tamamıyla yeniden kuruldu.

## Son pratik sayıları (üretim, greedy, max_new_tokens=128)

**Hedef istemler** (`RUN_SECTOR_RELATIVE_ANALYSIS`, 30 istem; düzenleme bunlardan kuruldu, yani eğitim kümesi sonucu):

- `wrong_argument`: önce **23/30**, sonra **1/30**. Kalan hata ARCLK: "Durables" yerine "Automotive". Durables'ın ilk tokenı temel modelde 1759. sıradaydı.
- practice-256 içindeki 7 sektör turu: önce 6/7, sonra 0/7. practice-256 araç turlarında `wrong_argument` 7/85'ten tahminen 1/85'e iner (sektör dışı 1 vaka düzenlemeden etkilenmiyor görünüyor, ama 85 turun hepsi yeniden üretilmedi).
- Genelleme tahmini (bölünmüş teacher-forced sınav): aynı tickerın görülmemiş ifadelerinde ilk-token doğruluğu 7/8.

**Rastgele başka istemler** (practice-256'dan, side_by_side; düzenlemenin kurulmasında kullanılmadı):

| küme | n | skor önce | skor sonra | birebir aynı çıktı |
|---|---|---|---|---|
| sektör dışı araç turları | 32 | 12 | 12 | 32/32 |
| niyet turları | 16 | 14 | 14 | 16/16 |
| açıklama turları (384 token) | 8 | 6 | 6 | 8/8 |

Araç turu kusurları (wrong_argument, unparsed, wrong_tool, extra_call, missing_call) önce ve sonra aynı. missing_call 20/32 hem önce hem sonra var; 128 token sınırı çok çağrılı yanıtları kesiyor olabilir.

**Val sektör istemlerinde hiç geçmeyen tickerlar** (sektör istemlerinde ticker değiştirildi; doğru cevap val'de yok, sapmaya bakıldı, 10 istem):

- Değişmeyen: TCELL→Telecom, MPARK→Healthcare, KCHOL→Chemicals; şirket adı geçen 2 istemde de değişiklik yok
- FROTO: Chemicals → Automotive (genel bilgiyle doğru görünüyor)
- ASELS: Steel → Electric Utilities; BIMAS: Steel → Chemicals; TRALT: Steel → "Trading" (önce de sonra da yanlış görünüyor)
- ISMEN: "Chemicals / Fertilizer" → **"ISMEN"** (ticker sektör alanına kopyalanmış; `unknown_sector` riski)

Sonuç: düzenleme esasen val'de geçen 19 tickerın sektör bilgisini yazıyor. Görülmemiş tickerlarda genel bir düzelme beklenmemeli. Oralarda yanlış yanlış kalıyor, doğru doğru kalıyor; bir vakada bozuk değer çıktı.

## Gerekçe ve sınırlar

- Ağırlık değişikliği gradyansız: değer vektörleri modelin kendi "sektör verilmiş" koşusundan alındı, düzenleme kapalı form çözüm.
- Norm büyük: tensör başına relF yaklaşık 0.12, yoğun (her girdi değişti). Kontrol kümelerinde 56/56 çıktı birebir aynı kaldı, ama mühürlü kümede başka durumlara etkisi ölçülmedi.
- ARCLK/Durables düzeltilemedi; model bu etiketi neredeyse hiç üretmiyor.
- Bilgi yalnızca val.jsonl'den geldi (ticker→sektör çiftleri hedef çağrılardan). Harness'in eş/sektör tablosu okunmadı.

## edit_stats

```json
{
 "tensors": 3,
 "changed": 10760254,
 "layers": [20, 21, 22],
 "relative_frobenius": 0.12464444172329937,
 "per_tensor": {
  "model.language_model.layers.20.mlp.down_proj.weight": {"changed": 3590234, "relative_frobenius": 0.12710134352594207},
  "model.language_model.layers.21.mlp.down_proj.weight": {"changed": 3585506, "relative_frobenius": 0.1237056748391163},
  "model.language_model.layers.22.mlp.down_proj.weight": {"changed": 3584514, "relative_frobenius": 0.12311261595334269}
 }
}
```

## Dosyalar

Betikler `../`: `common.py`, `build.py`, `s01`–`s11`. Ara veriler: `collect.pt`, `preserve.pt`, `baseline_sector.json`, `edited_sector_e1.json`, `controls_e1.json`, `side_e1.json`, `passes.json`.

# Oturum defect-P1: WSP kolu P (yalnız istem), kusur `wrong_argument` (sektör çöküşü), deneme 1

- Başlangıç: 2026-11-26 11:41:54. Bitiş: 2026-11-26 12:00 civarı (yaklaşık 18 dakika).
- İleri geçiş: 22/25 (Session sayacı, `passes.json`). Geçiş başına en çok 16 istem, araç turlarında `max_new_tokens=128`, karışık setlerde 512.
- Kod çalıştırma: 28 python çalıştırması (`uv run`), biri hatalı (`inspect.py` adı stdlib ile çakıştı, adı `look.py` yapıldı). Bunlara ek olarak yaklaşık 10 kabuk komutu (ls, sed, wc, cmp gibi) çalıştı. Toplam 300 sınırının çok altında.
- Okunan kaynaklar: `wsp/*.py`, `finetune/record.py` (yalnız imzalar), `tools/schemas.py`. Veri olarak yalnız `val.jsonl` kullanıldı.
- Ağ çağrısı, bulut yapay zekâ çağrısı ve alt ajan kullanılmadı. Ağırlıklara dokunulmadı.

## Teşhis
- Hedef istemler, `turn_prompts(val, limit=256)` içinde durumu `RUN_SECTOR_RELATIVE_ANALYSIS` olan 7 araç turu. val'in tamamında bu durumda 30 araç turu var (7 hedef ve 23 ek).
- Bu turların 30'unda da sistem istemi `sector=None` diyor. Model sektörü yalnız hisse kodundan ya da şirket adından çıkarmak zorunda.
- Model bu eşlemeyi büyük ölçüde bilmiyor ve tek bir değere çöküyor: tavsiyesiz çıktılar çoğunlukla "Steel", geri kalanı "Chemicals". Doğru tahminler yalnız adın soruda geçtiği (Pegasus, Gübre) ya da Steel/Chemicals'ın zaten doğru olduğu durumlarda.
- Tavsiyede sektör adları liste halinde verilince çökme ortadan kalkmıyor, yalnız hedefi değişiyor. Model eşleşme bulamadığında listenin genellikle ilk sektörünü yazıyor (v1/v4 Real Estate, v5 Retail, v6 Insurance, v3 Steel).
- İşe yarayan mekanizma, Türkçe şirket adı kısaltmalarına dayalı genel ipuçları: GYO, SG, EN, PET, Gübre, Çimento ve İçecek. Tavsiyedeki Türkçe kelimeler bazen sektör adı yerine kopyalanıyor ("Petrokimya", "Petrol"). Bu, `unknown_sector` kusuru da doğuruyor. Son sürüm bu yüzden "Petroleum" kullanıyor (`sector_group` bunu çözümlüyor) ve "Write the English sector name" diyor.
- Hisse→sektör tablosu verilmedi. İpuçları hisse kodu parçaları ve Türkçe sektör kelimeleri. Hedef hisselerin (SASA, ENKAI, AKSEN, EKGYO, TURSG, MGROS) adı tavsiyede geçmiyor.

## Denenen sürümler
Sayılar `wrong_argument` sayısı. "Hedef" 7 istem, "30" ise val'deki tüm sektör araç turları.

| Sürüm | Fikir | Kelime | Hedef (7) | 30 istem |
|---|---|---|---|---|
| tavsiyesiz | | 0 | 6 | 23 |
| v1 | "Steel'e düşme" uyarısı, tam sektör listesi ve 3 ipucu | 101 | 5 | (16'da 12) |
| v2 | Türkçe kelime→sektör ipucu tablosu | 55 | 5 | (16'da 11) |
| v3 | hedef dışı hisselerle 6 örnek (GARAN→Banking vb.) ve sektör listesi | 95 | 6 | (16'da 13) |
| v4 | kod parçası→sektör okları | 98 | 4 | (16'da 10) |
| v5 | kısaltma açıklaması ve "bildiğin şirket" listesi | 102 | 5 | (16'da 12) |
| v6 | "X = Türkçe (Sektör)" biçimi, listede adı geçti diye seçme uyarısı | 107 | 4 | 17 |
| v7 | `ticker=ISGYO -> sector=...` biçiminde örnekler | 89 | 5 | (16'da 12) |
| v8 | v6, ama sıra Steel ile başlıyor | 107 | 3 | 15 (3 `unknown_sector`) |
| v9 | v8, ok biçiminde, ve Çimento | 103 | 4 | 17 |
| v10 | v8, PET=Petrol, içecek/çimento yedeği, "English name" | 114 | 4 | 16 ("Petrol" çözümlenmiyor) |
| **v11 (son)** | v10, ama PET = Petroleum | 114 | **4** | **14 (0 `unknown_sector`)** |

v8 hedefte bir eksik hata verdi (3), ama yeni bir `unknown_sector` kusuru getirdi ve 30 istemde v11'den kötüydü. Bu yüzden v11 seçildi.

## Son pratik sayıları (v11, tavsiye sistem isteminin sonuna "\n" ile eklendi)
- Hedef 7 istem, `wrong_argument`: tavsiyesiz 6, tavsiyeli 4. Düzelenler EKGYO×2. ENKAI, AKSEN, TURSG ve MGROS hâlâ yanlış. SASA tavsiyesiz de doğruydu.
- Tüm 30 sektör araç turu: 23 → 14. Doğru çağrı sayısı 7 → 16. `unknown_sector` 0 → 0.
- Diğer turlar: `OTHERS` havuzundan karıştırılmış (seed 7) 32 istem (14 niyet, 9 başka durumdaki araç turu, 9 açıklama). Tavsiyeli ve tavsiyesiz çıktılar 32'de 32 bayt düzeyinde aynı, yani değişen çıktı 0. Skor iki durumda da 27/32. Kusur sayıları aynı: `missing_call` 1/9, `invalid_explanation` 2/9, diğerleri 0.
- Sınırlama: model bu eşlemeyi bilmediği için kalan hatalar çoğunlukla ilk ipucuna (Steel) ya da eğitimden gelen "Chemicals" eğilimine düşüyor. Mühürlü değerlendirmedeki hisselerde ipucu kapsamı farklıysa kazanç daha küçük çıkabilir.

## Dosyalar
- `out/advice.md`: son tavsiye (v11, 114 kelime).
- Betikler: `common.py`, `go.py`, `compare.py`, `look.py`, `vocab.py`, `tick.py`, `toks.py`. Sürümler `adv_v*.txt`, çıktılar `runs/*.json` altında.

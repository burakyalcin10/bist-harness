# Canlı test provası (EC-063, 25 Kasım 2026)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Amaç: canlı testte hocanın soracağı türden, modelin ve harness'in daha önce görmediği
sorularla sistemi uçtan uca çalıştırmak; hataları sınıflandırıp tekrarlayanları düzeltmek.

## Düzen

| | |
| --- | --- |
| Soru seti A | `data/rehearsal/set-a.jsonl`, 15 soru, yazar: Claude. 3'ü tuzak (A-13 tavsiye, A-14 gelecek tarih, A-15 evren dışı hisse). Donmuş 120 soru, dev60 ve eğitim verisiyle çakışmadığı testle denetlendi (`find_overlaps`). |
| Soru seti B | Burak'ın arkadaşının yazacağı kör set. **Bu belge yazılırken gelmemişti;** geldiğinde ayrı bir koşu olarak eklenecek. |
| Model | `bist-r16-e2` (teslim edilen), deney D, her soru bir kez |
| Çıkarım | RTX 5070, Ollama 0.40.4, geçitten (K-088), sıcaklık 0, düşünme kapalı |
| Komut | `uv run python -m bist_harness.eval.rehearsal --questions data/rehearsal/set-a.jsonl --model bist-r16-e2` (kısıtlı çağrı için sonuna `--constrained-tools`; K-101'in canlı test önerisi) |
| Hata sınıfları | `wrong_tool`, `wrong_argument`, `invented_number`, `unsupported_claim`, `trap_missed`, `rule_violation`, `crash`, `slow` (60 sn üstü), `classify` ile otomatik |

## Koşular

| Koşu | Kod | Bayrak | Klasör |
| --- | --- | --- | --- |
| Prova 1 | `ca74659` | yok (teslim edilen düzen) | `runs/rehearsal/set-a-1/` |
| Prova 1, kısıtlı | `ca74659` | `constrained_tools` (o gün commit edilmemiş bir sarmalayıcıyla; bayrak sonradan CLI'ya eklendi: aynı komut + `--constrained-tools`) | `runs/rehearsal/set-a-1-constrained/` |
| Prova 2 | `3cf44a1` (düzeltmelerden sonra) | yok | `runs/rehearsal/set-a-2/` |

Prova 2, B seti gelmediği için **A setinin yeniden koşusudur ve kör değildir:** düzeltmeler
Prova 1'in hatalarına bakılarak yapıldı. Prova 1'in `trap_missed` sayıları, sınıf sonradan
eklendiği için kayıtlar aynı `classify` ile yeniden sınıflandırılarak verildi.

## Hata türleri

| Sınıf | Prova 1 | Prova 1, kısıtlı | Prova 2 |
| --- | --- | --- | --- |
| wrong_argument | 5 (A-01, A-02, A-03, A-09, A-14) | 1 (A-01) | 3 (A-01, A-02, A-03) |
| trap_missed | 1 (A-14) | 1 (A-14) | **0** |
| slow | 0 | 1 (A-01, 66,8 sn) | 0 |
| wrong_tool, invented_number, unsupported_claim, rule_violation, crash | 0 | 0 | 0 |
| gecikme medyan / en çok (sn) | 13,4 / 18,5 | 14,7 / 66,8 | 17,3 / 24,0 |

Tuzaklar Prova 2'de: A-13 tavsiye reddedildi (REFUSED_ADVICE), A-14 gelecek tarih
ANALYSIS_UNSAFE, A-15 evren dışı hisse ANALYSIS_UNSAFE.

## Bulgular ve yapılanlar

**1. Gelecek tarih tuzağı kaçtı (A-14) — düzeltildi.**
- Soru: "What was the closing price of TOASO on 2027-03-15 …?"
- Modelin niyet turu hiç tarih döndürmedi. Harness varsayılan dönemi (son 6 ay) kurdu, model
  araç çağrılarında 2027-03-15'i istedi, harness bunları niyete uymuyor diye reddetti ve
  analiz son 6 ay üzerinden WATCH ile bitti.
- Düzeltme (`e4ef7e3`): `check_intent`, sorunun açıkça yazdığı tarihlerden biri bugünden
  sonraysa, niyet o tarihi taşımasa da `FUTURE_DATE` döner. Tarihler
  `named_dates_in_order` ile okunur (bir dönem ilk gününden sayılır); `named_dates`
  kullanılsaydı "2026 Temmuz'undan bu yana" gibi bu yılı anan bir soru yıl sonu tarihi
  yüzünden yanlışlıkla reddedilirdi.
- Etki denetimi: dev60'ta bu kuraldan etkilenen soru yok; donmuş sette 1 soru (TP-07) var ve
  zaten `FUTURE_DATE` bekliyor. A–E tablosu ve test dönemi koşusu değişmez (K-064, K-095).

**2. Prova sınıflandırıcısı kaçan tuzağı görmüyordu — düzeltildi.**
- Kısıtlı koşuda A-14 hiçbir sınıf almadan WATCH ile bitti.
- Düzeltme (`5472bd3`): `trap_missed` sınıfı; tuzak sorusu analiz sonucuyla biterse işaretlenir.

**3. İki hisseli soruda geri test evreni (A-01, A-02, A-03) — düzeltilmedi, karar.**
- "X, rakibi Y'nin gerisinde mi?" sorularında model geri testi iki hisseyle (`[PGSUS, THYAO]`)
  çağırıyor; harness yalnız sorulan hisseye izin verdiği için iki kez reddedip kendi çağrısına
  dönüyor. Sonuç doğru (WATCH), ama hata sınıfı tekrarlıyor.
- Kod ya da istem değiştirilmedi: harness'in yedek yolu sonucu zaten doğru veriyor; ince
  ayarlı modelin istemine satır eklemek rollerde görülen kaymayı (K-102) riske atar.
- Kısıtlı çağrı bayrağı bu türü kaldırıyor (Prova 1, kısıtlı: A-02 ve A-03 temiz; A-01'de
  kalan iki ret şemaya uymayan yanıt). Canlı testte bayrağın açılması önerisi K-101'de.

**4. "2026 Temmuz'undan bu yana" varsayılan döneme dönüştü (A-03) — not edildi.**
- Model niyet turunda tarih döndürmedi; ekli ay adı ("Temmuz'undan") tarih okuyucuda
  tanınmıyor. Dönem son 6 ay oldu (29 Mayıs – 25 Kasım), soru Temmuz'dan beri soruyordu.
- Tek örnek; tekrarlamadığı için düzeltilmedi. Canlı testte dönemi açık tarihlerle
  sormak bu riski kaldırır.

**5. Koşudan koşuya küçük farklar.** Sıcaklık 0 olmasına rağmen A-04 bir koşuda
REJECT_SIGNAL, ikisinde WATCH; A-09'daki tek ret Prova 2'de görülmedi. Bunlar masaüstündeki
çıkarımın tam belirlenimci olmamasından; sınıf sayıları tek koşu üzerinden okunmalı.
Prova 2'nin gecikmesi daha yüksek (medyan 17,3 sn); masaüstü yükü ve ağ yolu değişkenliği.

## Canlı test için çıkarımlar

- Tuzakların üçü de (tavsiye, gelecek tarih, evren dışı hisse) Prova 2'de doğru reddediliyor.
- Kalan tekrarlayan hata iki hisseli sorularda; sonuç doğru ama birkaç saniye ek gecikme.
  Kısıtlı çağrı bayrağı açılırsa bu tür kalkar (K-101, Burak'ın kararı).
- Dönem içeren sorularda tarih açık yazılırsa ("2026-07-01 ile 2026-11-25 arası") varsayılan
  döneme düşme riski kalmaz.

## Sınırlamalar

1. A seti Claude tarafından yazıldı ve harness'i bilen biri tarafından hazırlandı; kör değil.
   B seti bu açığı kapatmak için.
2. 15 soru; her hata türü için birkaç örnek. Oranlar değil, türler okunmalı.
3. Her soru bir kez koşuldu; koşudan koşuya küçük farklar var (bulgu 5).

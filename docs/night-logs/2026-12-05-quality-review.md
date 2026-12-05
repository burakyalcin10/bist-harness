# Kalite incelemesi ve gece vardiyası (5 Aralık 2026)

Burak (5 Aralık): "şu an harness yapımızın kalitesini modelimizin ve sistemimizin kalitesini inceler
misin"; ardından "okey yapalım, gece vardiyası şeklinde ilerleyelim … tüm adımları yap ama en
gerekliden en gereksize doğru ilerle, en gereklileri bitirdikten sonra eğer gereksiz adımlarda
modelin kalitesini düşürebileceğini tespit ettiğin durumlarda geri dön".

## İnceleme (değişiklikten önce)

Model çağrısı yapılmadı; ölçümler 3 Aralık koşularından (`runs/plan-first-20261203/`, git dışı).

| Ölçü | Set 2 | Set 3 |
|---|---|---|
| Planlı yol, sayı eşleşmesi | 76/150 (%51) | 75/143 (%52) |
| Planlı yol, tarih listesi | 22/39 | 31/60 |
| Eski yol, sayı eşleşmesi | 7/150 (%5) | 4/143 (%3) |

- Yedek yola düşen soru 0; ortanca süre ~50 sn, en uzun 115 sn (eski yol 12 sn).
- Set 3'te 12 sorunun 11'i WATCH: etiket ihtiyatlı, sorular arasında ayırt edici değil.
- **Sessiz yanlış cevap:** "alt Bollinger bandına dokunma" için model iki soruda `BB_LOWER <= 0`
  yazdı (set 3 T01, dev D01; D01 hocanın canlı sorusu). Koşul hiçbir gün sağlanamaz; cevap "0 olay"
  dedi. Sayı denetimi geçti (sayılar kanıttan), puanlayıcı da bunu yakalayamaz. Aynı T01'de model
  rejim ayrımını hissenin kendi SMA50'si yerine XU100'e bağladı (model okuması, dokunulmadı).
- Cevaplar uzun (çoğunlukla 3–7 bin karakter); kaynakları: soruyla ilgisiz `indicator_values`
  özet satırları (set 3'te 30 satır) ve uyumsuzluk aracının aday olmayan pivot satırları (34 satır).
- Lint: `scripts/plan_first_eval.py` E501 ve iki dosya biçimsiz. Önceki "Ruff ve format temiz"
  ifadeleri yalnız `src` ve `tests` içindi; tüm repo için yanlıştı.
- Tam test takımı (ana repo): 4242 geçti, 38 atlandı (10 dk 11 sn). Worktree'de hocanın git dışı
  betikleri (`reference/instructor/`) olmadığı için onlarla karşılaştıran 64 test atlanır (4178 / 102).

## Kararlar (K-171; Burak'ın onayı, 5 Aralık)

| No | Karar | Gerekçe |
|---|---|---|
| G-30 | Fiyat seviyesi serileri (CLOSE, OPEN, HIGH, LOW, BB_UPPER/MIDDLE/LOWER, SMA_*, CHANNEL_*) 0 veya negatif bir sabitle kıyaslanırsa çağrı reddedilir; ret mesajı `value_series` ile `LOW <= BB_LOWER` / `CLOSE < BB_LOWER` biçimini önerir. İşaretli seriler (MACD, RETURN_1D) ve %B etkilenmez. Giriş ve çıkış koşulları ikisi de. | Yapısal olarak imkânsız koşul: veriden bağımsız olarak her gün ya da hiçbir gün sağlanır, doğru bir planı reddedemez. Modelin okuması yeniden yazılmaz, yalnız geçersiz çağrı geri döner (K-163 ile uyumlu). Kural: yalnız yapısal imkânsızlık reddedilir; sonucu 0 olan veriye bağlı koşullar asla. |
| G-31 | `indicator_values` dönem özetinde RSI satırları (gün sayıları, tarih listeleri) yalnız `RSI_14` istenince, bant satırları yalnız bir `BB_` alanı istenince yer alır; alan verilmezse hepsi kalır. SMA200 rejim satırı ve hacim zirvesi her zaman kalır. | Açıklama turu her kanıt satırını kopyalar (G-12); bant sorusunda RSI gün listeleri cevabı uzatıp hiçbir şeye cevap vermiyordu. İlk sürüm rejim ve hacim satırlarını da alana bağlamıştı; dev D08'de ("hangisi başarılı, neden") rejim satırı kayboldu, bu yüzden daraltıldı (aşağıda). |
| — | Aday olmayan pivot satırları kısaltılmadı. | Araç bunları bilerek listeler (`MAX_CHECKED`, "a question may ask about any peak of the period"); "Mart zirvesi bir uyumsuzluk muydu" türü soruların cevabı bu satırlardadır. Hocanın dev sorusu D04 bu türden; kısaltma kaliteyi düşürebilirdi. |
| — | Ruff check ve format tüm repoda temiz (`scripts/`, `tests/` dahil). | Davranış değişmez. |

## Ölçümler (5 Aralık; `bist-r16-e2`, sıcaklık 0, tohum 42; `runs/plan-first-20261205/`, git dışı)

**Dev seti (hocanın 11 sorusu), v8 → v9 (G-30 ve G-31'in ilk sürümü):**

- D01 (hocanın alt band sorusu): model yine `BB_LOWER <= 0` yazdı; çağrı G-30 mesajıyla reddedildi,
  model `LOW <= BB_LOWER` ile düzeltti. Cevap "0 olay" yerine yükseliş rejiminde 13 gün / 8 olay,
  düşüş rejiminde 32 gün / 12 olay verdi.
- Plan ve çağrıları aynı kalan sorular: D03, D05, D06, D09 karakterine kadar aynı. D04'te 7, D08'de 6
  sayı kayboldu; hepsi G-31'in çıkardığı özet satırlarındandı. D04'te (RSI uyumsuzluğu) kaybolanlar
  bant gün sayıları, rejim ve hacim: soruyla ilgisiz. **D08'de kaybolanlar rejim ve hacim satırlarıydı**
  ve sorunun "neden" kısmını taşıyordu (Eylül 2025'te SMA50 günlerin %100'ünde SMA200'ün üzerinde,
  Mart 2026'da %0). Burak'ın kuralı gereği ("modelin kalitesini düşürebileceğini tespit ettiğin
  durumlarda geri dön") G-31 daraltıldı: rejim ve hacim satırları her zaman kalır.
- Daraltmadan sonra D04 ve D08 yeniden: çağrılar v8 ile aynı; D08'de kaybolan sayı 0 (cevap v8 ile aynı
  uzunlukta), D04'te yalnız bant gün sayısı (23) kayboldu, cevap 650 karakter kısaldı.

**Held-out set 4** (`70ec49f`, Antigravity'nin 16 sorusundan tohum 42 ile 12'si; referans sistem
koşmadan önce commit edildi):

| Yol | Sayı eşleşmesi | Tarih listesi | Yedek yol | Ret |
|---|---|---|---|---|
| Planlı, G-31 ilk sürüm | 94/140 (%67,1) | 30/41 | 1 (U10) | 1 |
| **Planlı, G-31 daraltılmış (son kod)** | **95/140 (%67,9)** | 30/41 | 1 (U10) | 3 |
| Eski yol | 6/140 (%4,3) | 0/41 | 0 | 26 |

- Soru başına (son kod): U01 5/5, U02 4/4, U03 32/39, U04 5/12, U06 11/14, U07 5/25, U08 23/28,
  U09 8/8, U10 16/21, U12 16/25.
- **Puanlayıcı sınırı:** U05 (üç sıkışma) ve U11 (golden/death cross listesi) referansta sözlük
  listesi olarak yazıldı; puanlayıcı yalnız sayı ve tarih listelerini sayar, bu ikisi 0/0 göründü.
  Aynı eşleştirme kuralıyla elle düzleştirilip sayıldı (ana puana katılmadı): U11 12/12 (dört
  kesişim ve 20/60 günlük getiriler), U05 8/21 (sıkışma tarihleri ve genişlikleri bulundu; kırılım
  ayrıntıları eksik). Eski yol: U05 2/21, U11 0/12.
- Set 3'te planlı yol %52'ydi. Sorular farklı olduğu için fark yalnız G-28 – G-31'e bağlanamaz; set 3
  döneminde konan %60 eşiği bu sette aşıldı.
- Zayıf kalanlar: U07 (AKBNK ve beş banka; evren dışı bankalar kapıdan geçmiyor, Burak'ın 3 Aralık
  kararı: "gerek yok hocanın soruları evren içi oluyor zaten"), U04 (FROTO yükselişinde TOASO/XU100
  kıyası ve bant konumu), U12 (ISMEN yüksek hacimli günler; günlük getiri eşiği ile hacim birlikte).
- Altı alt bölümde "uyarı satırı eksik" sorunu kaydedildi; harness uyarıyı cevabın sonuna her
  durumda ekliyor (12 cevabın hepsinde bir kez var).

**Set 4 artık ölçüm için kullanıldı.** Bu setin kaçırdıklarından bir düzeltme seçilirse set 4 de
temiz sayılmaz; bir sonraki ölçüm yeni bir set ister.

## Doğrulama

- Tam test takımı `8e4273e`'de (G-30, G-31 ilk sürüm): 4192 geçti, 102 atlandı; ruff check ve format
  tüm repoda temiz.
- Daraltmadan (`fffcb1e`) sonra: planlı kanıt, durum ve uçtan uca testleri 97 geçti; ruff temiz.
  Tam takımın yeniden koşusu makinede bellek azaldığı için durduruldu ve kendiliğinden yeniden
  başlatılmadı; değişiklik yalnız `planned_evidence.py` ve testindeydi.

## Ertelenen küçük bulgular

- Puanlayıcı sözlük listelerini saymıyor (U05, U11). Puanlayıcıyı ölçümden sonra değiştirmedim;
  bir sonraki setin referansı düz anahtarlarla yazılmalı ya da puanlayıcı genişletilmeli.
- Planlı cevaplar hâlâ uzun (set 4'te 1,4–9,9 bin karakter). Uyumsuzluk aracının aday olmayan
  pivot satırları bilerek kaldı (yukarıda).
- Kod tabanında 43 `except Exception` var; hata yutup yutmadıkları incelenmedi.
- Karar günlüğünde 170 kararın 138'i "Bekliyor"; "Senin vermen gereken kararlar (güncel)" listesi
  bunları sprint gruplarıyla topluyor.

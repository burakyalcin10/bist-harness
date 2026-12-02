# Gece kaydı — 2 Aralık 2026, plan-önce harness (Sprint 9)

Burak'ın talimatı (2 Aralık gece): "agy ile başla, yaptıklarının tamamını logla, ben uyuyorum, gerisi
sende; bu gece sistemimizi düzeltmeye bakalım." Gece vardiyası kuralları geçerli: soru sorulmadan
yürütülür, kararlar burada ve karar günlüğünde `Bekliyor` olarak yazılır; push, merge, etiket gönderme yok.

## Zaman çizelgesi

| Saat sırası | Ne yapıldı | Sonuç / iz |
|---|---|---|
| 1 | Antigravity (`agy`, Gemini 4 Neon High, salt okunur, sandbox) test seti sorusu yazdı. İlk deneme model adı hatasıyla düştü (`Gemini 3.5 Flash` bu sürümde yok), ikinci deneme başarılı. Ajan yalnız hocanın 11 sorusunu, 30 hisselik evreni ve veri aralığını gördü; tasarımı ve araçları görmedi. | 24 soru ("genişletilmiş" set): çoğu araçlarımızın dışında (ATR, ADX, OBV, haftalık mum, boşluk, VaR, kesitsel momentum). |
| 2 | `sprint-9-dev` dalı ve `.worktrees/sprint-9` açıldı (`sprint-8-dev` üstünden). Tasarım belgesi buraya taşındı, §9 test seti yöntemi güncellendi ve commit edildi. | `01806a4` |
| 3 | Uygulama planı yazıldı: `docs/superpowers/plans/2026-12-02-plan-first-harness.md` (10 görev). Yürütme: tek oturum (alt agent yok; kota). | — |
| 4 | İkinci `agy` turu: hocanın tarzına sadık 24 soru ("sadık" set). Gerekçe: ilk set hocanın sorduğundan belirgin biçimde daha geniş; kabul ölçütü "aynı tarz" sorular için yazıldı. Test seti = sadık setten 8 + genişletilmiş setten 4 (seed 42). Sistemin cevapları test setinde yalnız ölçüm için kullanılır. | çalışıyor |
| 5 | Test seti commit edildi (H01–H12), sistem üstünde çalıştırılmadan önce. | `9da4ac8` |
| 6 | Görev 1: ortak analiz motoru `tools/analytics.py` (dönem istatistikleri, gösterge değerleri, olay taraması, kural backtest'i, sıkışma, uyumsuzluk). Gerçek veride bağımsız betikle çapraz kontrol: Q3, Q4, Q6, Q9, Q10, Q11 aynı; Q5 toplamı 25,54 (referans 27,67): fark çıkış günü tanımından (giriş+N vs. sinyal+N), araç tanımını `definition` alanında yazar. | `ab10ed6` |
| 7 | Görev 2: planlı yol şemaları `PLANNED_SCHEMAS` (eski 16 + 6 yeni; `detect_reversal_events` ufkuna 20 eklendi) ve anlamsal çağrı kontrolleri. | `9443d33` |
| 8 | Görev 3: altı yeni araç MCP sunucusunda; kalite kontrolü `tickers`/`periods` okur. | `b316504` |
| 9 | Görev 4: plan turu `harness/plan.py` (alt sorular, yalnız biçim normalleştirmesi, evren dışı sembol/gelecek tarih → cevaplanamaz + gerekçe, en fazla 8 alt soru). | `9e4c7c1` |
| 10 | Sözleşme testi: kayıtlı araçlar = 16 + 6 planlı; şemalar imzalarla eşleşir. Tam test takımı bir hata verdi (eski "16 araç" testi), test güncellendi. | `04050de` |
| 11 | Görev 6: planlı kanıt `harness/planned_evidence.py` — yeni araçlar için TR/EN cümleler (yalnız çıktının sayıları; test bunu her araç ve iki dil için denetler), alt soru grupları (alt sorunun türüne hizmet eden araç önce), 80 satır sınırı (her çağrının ilk satırı kalır), etiket kanıtı yalnız niyetin hissesindeki çağrılardan. | `6f87d4a` |
| 12 | Görev 7: planlı açıklama `harness/planned_explain.py` — her alt soru kendi `S<n>:` paragrafında, kapsam denetimi (eksik/sırasız/kendi kanıtını anmayan paragraf reddedilir), cevaplanamayan alt sorunun paragrafını harness yazar (sabit cümle + gerekçe), eski doğrulayıcı (sayı, tarih, atıf, tavsiye) aynen uygulanır, bir yeniden deneme, sonra gruplu yedek cevap. | `0cb4249` |
| 13 | Görev 5: planlı araç durumları `harness/planned.py` (alt soru başına model turu, plana göre çağrı kontrolü, aynı çağrı ikinci kez çalışmaz bağlanır, modelden sonra harness'in kendi çağrıları). | `b266517` |
| 14 | Görev 8: `run_analysis(planned=True)` bağlandı; sürüm `2026-12-02-plan-first`. Eski yol (`planned=False`, varsayılan) aynı istekleri gönderir; test bunu denetler. | `4e8d9ad` |
| 15 | Canlı yüzeyler (CLI, UI, demo istemi) planlı yolu çalıştırır; `BIST_PLANNED_PATH=0` eski yolu seçer (test takımı bunu kullanır). İz dışa aktarımı `plan` anahtarını taşır. Sprint 1 dilimi eski araç listesinde kalır (yeni araçlar onu bozuyordu: 14 test). Değerlendirme betiği `scripts/plan_first_eval.py`, dev seti `eval/plan_first/dev.md`. Tam takım: 4037 geçti, 102 atlandı, 0 hata. | `b99eb9a` |
| 16 | İlk canlı deneme (gerçek `bist-r16-e2`, D09): plan doğru, sayılar doğru, ama tek turlu açıklamada model `S1:` paragraf biçimine uymadı (eski biçimde yazdı, sonra S4–S6 uydurdu) → yedek cevap. Ayrıca durum başına turlar gürültü çağrıları ve 4 boş `scan_events` reddi üretti. | kök neden: model eski açıklama biçimiyle eğitildi |
| 17 | Düzeltme: kademeli açıklama (her alt soru için eski biçimde ayrı bir tur, paragrafları harness birleştirir; etiket alt sorusunu etiket turu cevaplar), tür→durum eşlemesi, grup = alt sorunun türüne hizmet eden aracın kalemleri, tanım cümleleri tek cümle ve sonda, sıralama cümlesi "1." numarası olmadan (doğrulayıcı "1. TUPRS"u cümle sonu sayıyordu), çağrı anahtarında liste sırası önemsiz, plan isteminde "ayın dibinden bir tarihe kadar = tek dönem" kuralı. D06/D07/D09'da ölçüldü. | `2b5f577` |

## Kararlar (Burak onayı bekliyor)

| No | Karar | Neden |
|---|---|---|
| G-1 | Yürütme tek oturumda (alt agent yok). | Kota; görevler birbirinin arayüzüne sıkı bağlı. |
| G-2 | Test seti iki katmanlı: 8 "sadık" + 4 "genişletilmiş" soru, seed 42. | İlk ajan seti hocanın tarzından geniş; ikisi birlikte hem tarzı hem dürüstlüğü ölçer. |
| G-3 | `run_analysis(planned=False)` varsayılan; canlı CLI/UI (`demo.py`) `planned=True` geçirir. | Eski deneyler, öğretmen ve tüm mevcut testler değişmeden kalır. |
| G-4 | Yeni araç şemaları `PLANNED_SCHEMAS` tablosunda; `TOOL_SCHEMAS` dokunulmaz. | Eski yolun model istekleri bayt bayt aynı kalır. |
| G-5 | Etiket ve risk kapısı eskisi gibi: senaryonun asgari kanıtı, yalnız niyetteki hissenin çağrıları üzerinden. | Bir akran hissenin ya da başka dönemin alt soru çağrısı etiketi oynatmamalı (tasarım §6). |
| G-6 | Alt soru–çağrı bağı `Evidence`'a alan eklenmeden, iz kaydının `subquestion_calls` ayrıntısında tutulur. | Dışa aktarılan kanıt biçimi ve eski tekrar oynatmalar değişmez. |
| G-7 | Cevaplanamayan alt sorunun paragrafını model değil harness yazar (sabit cümle + plan gerekçesi). | Gerekçe metni sayı/sembol taşıyabilir (ör. HEKTS); doğrulayıcıya takılmadan ve uydurulmadan gösterilir. |
| G-8 | Planlı yol için yeni modüller (`plan.py`, `planned_evidence.py`, `planned_explain.py`) ayrı; `evidence.py`'ye yalnız yeni araçlara yönlendiren 4 satır eklendi. | Eski yolun kodu ve çıktıları değişmez; tekrar oynatmalar `MATCH` kalır. |
| G-9 | Planlı çağrının tarihleri "bugünden sonra olamaz" ile denetlenir, veri sonu ile değil. | Araçlar veri sonuna kırpar ve gerçek ilk/son tarihi yazar; veri sonu reddi yalnız yeniden deneme gürültüsü üretirdi. |
| G-10 | Açıklama kademeli: alt soru başına eski biçimli bir tur (yalnız kendi kanıt grubu), paragrafları harness birleştirir; tasarım §7'deki tek tur yerine. | Canlı D09: ince ayarlı model tek turda `S<n>:` biçimine uymadı. Kademeli yapıda hiçbir alt soru atlanamaz/uydurulamaz; her tur modelin eğitildiği biçimde. |
| G-11 | Alt sorunun türü hangi durumlarda model turu alacağını belirler (RETURN/EXTREMES → piyasa verisi; LEVEL → teknik; EVENTS → teknik + örüntü; PATTERN → örüntü; BACKTEST → backtest; LABEL → teknik + örüntü). | Tasarımın açık bıraktığı ayar seçeneği; dev setinde ölçüldü (gürültü çağrıları ve yanlış çağrılar). Harness'in kendi çağrıları her durumda sürer. |
| G-12 | Alt soru grubu, türüne hizmet eden araçların kalemleriyle sınırlı (hiçbiri yoksa hepsi). | Açıklama turu verilen her satırı kopyalıyor; ilgisiz satırlar cevabı şişiriyordu. |
| G-13 | Canlı yüzeyler `planned=True`; ortam değişkeni `BIST_PLANNED_PATH=0` eski yolu seçer; test takımı bu değişkeni 0 yapar. | CLI/UI testleri eski yolun model turlarını betikliyor; planlı yolun testleri `planned=True`'yu kendileri geçirir. |

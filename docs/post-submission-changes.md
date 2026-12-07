# Teslimden sonraki değişiklikler

Teslim edilen sürüm `teslim-2026-11-30` etiketindeki `65d11ba` commit'idir; etiket yerel olarak
duruyor ve o sürüm çalışır halde (zip, Teams teslimi). Aşağıdaki her şey teslimden **sonra**
yapıldı ve ayrı tutulur. Sunumda iki sürüm de gösterilebilir.

**Değişmeyenler:** model (`bist-r16-e2`, Qwen3.5-9B QLoRA adaptörü bayt bayt aynı; yeniden
eğitim yok), eğitim verisi (`data/finetune/`), niyet istemi, eski durum istemleri, eski araç
tablosu (`TOOL_SCHEMAS`), ön kayıtlı test dönemi çalışması (K-064; hiç yeniden koşulmadı),
yalnız yerel model kuralı (bulut yapay zekâ yok). Değişen yalnız harness ve araçlardır.

## 1 Aralık — yetenek haritası ve "model önce" (K-162, K-163)

| Commit | Değişiklik |
|---|---|
| `ac5ff15` | Yetenek haritası: çıplak hata kodları yerine eksik olanı ve örnek soruyu söyleyen harness cevabı. |
| `64e025c` | Doğal endeks ifadesi ("BIST endeksi", "the index") XU100'e bağlanır. |
| `b8fb48e` | K-162 belgeleri. |
| `7193bbd` | Sektör adı veren soru hiçbir zaman endeks sorusu olmaz. |
| `fe11e6b` | İnceleme düzeltmeleri; `HARNESS_VERSION` 2026-12-01-capabilities. |
| `fc59176` | Model önce (K-163): sözcük algılayıcısı modelin çalıştırılabilir okumasını iptal edemez; varsayılan model `bist-r16-e2`. |

## 2 Aralık — planlı yol (K-164 – K-167; tasarım `docs/superpowers/specs/2026-12-02-plan-first-harness-design.md`)

Hocanın çok parçalı canlı sorularına (bir soruda birkaç dönem, birkaç hisse, olay sayımı,
kural testi ve yorum) eski yol tek senaryo ve tek dönemle cevap veriyordu. Planlı yolda model
önce soruyu alt sorulara böler (plan turu), her alt soru için kendisi araç çağırır, kanıt alt
soruya göre gruplanır ve cevap alt soru başına bir paragraftır. Model hesap yapmaz; sayıları
Python araçları üretir, harness denetler ve doğrular.

| Commit | Değişiklik |
|---|---|
| `01806a4` | Tasarım belgesi. |
| `9da4ac8` | Tutulmuş (held-out) soru seti: başka bir model ailesinin (Antigravity, Gemini) yazdığı 24 sorudan sabit tohumla seçilen 12; uygulama planı; gece günlüğü. |
| `ab10ed6` | Ortak analitik motoru (dönem istatistikleri, gösterge değerleri, olay taraması, kural backtest'i, sıkışmalar, uyumsuzluklar). |
| `9443d33` | Planlı yol araç şemaları (`PLANNED_SCHEMAS`); eski tablo dokunulmadı. |
| `b316504` | Yeni araçlar MCP sunucusunda. |
| `9e4c7c1` | Plan turu (`harness/plan.py`). |
| `04050de` | Sözleşme testi. |
| `6f87d4a` | Planlı kanıt cümleleri ve alt soru grupları. |
| `0cb4249` | Planlı açıklama (ilk sürüm). |
| `b266517` | Planlı araç durumları. |
| `4e8d9ad` | `run_analysis(planned=True)`; `HARNESS_VERSION` 2026-12-02-plan-first. |
| `b99eb9a` | Canlı yüzeyler (CLI, arayüz, demo) planlı yolu kullanır; `BIST_PLANNED_PATH=0` eski yolu seçer. |
| `2b5f577` | Kademeli açıklama (alt soru başına eski biçimli tur). |
| `1a191ec` | Tutulmuş setin bağımsız referans cevapları (yalnız pandas), sistem koşmadan önce commit edildi. |
| `f077d3a` | Parçalı açıklama turları, aynı kanıtlı alt soru için gönderme, plana tek geri bildirim turu, alt soru yönü (aşağı/yukarı). |
| `814d1de` | Olay taramasında rejime göre gruplama (`split`) ve sektör içi geride kalan/telafi aracı `laggard_catchup` (G-18, K-168). |
| `1d7a320` | `split` şeması `{ticker, close_above}` (G-20). |
| `249f7a0` | Olay taramasında negatif getiri oranı her zaman (G-20). |
| `a22a951` | `seasonality`, `return_distribution` (VaR/CVaR, en iyi/kötü günler), `correlation`, kanal serileri, kural testinde çıkış koşulu (G-19). |
| `b29b7de` | Tutulmuş set 2 (Antigravity'nin 16 sorusundan tohum 42 ile 12'si), sistem koşmadan önce. |
| `598aad2` | Set 2'nin bağımsız referans cevapları (yalnız pandas), sistem koşmadan önce. |
| `b11a718` | Cevapta her kanıt cümlesi bir kez; kısa etiket bölümü (G-21, G-22, K-169). |
| `b171df4` | Göndermeler plan sırasıyla. |
| `8bb7df5` | Puanlayıcı: `[E16]` gibi kanıt atıfları sayı sayılmaz; önceki oranlar düzeltildi. |
| `839b9df` | `RETURN_1D` günlük kapanış değişimi serisi (G-23, K-170). |
| `b470ef7` | `indicator_agreement`: gösterge yönlerinin uyumu/çelişkisi ve sonraki getiriyle isabeti (G-24). |
| `c9075f3` | `window_stats` en iyi ve en kötü N günlük pencere (G-25). |
| `197c65c` | Planlı araçlarda 1–120 arası serbest ileri ufuk (G-26). |
| `64403b6` | `backtest_rule.exit_timing`: ertesi gün açılışta çıkış (G-27). |
| `dda17fe` | Tutulmuş set 3 (Antigravity'nin 16 sorusundan tohum 42 ile 12'si) ve bağımsız referansı, sistem koşmadan önce. |
| `93141a7` | `split` için 100 günlük ortalama (`SMA_100`, G-28); plan dışı sembol reddi izinli hisseleri sayar, evren dışını açıkça söyler (G-29). |
| `718313e` | Fiyat seviyesi serisini 0 veya negatif sabitle kıyaslayan koşul reddedilir, `LOW <= BB_LOWER` biçimi önerilir (G-30, K-171). |
| `f1de2d9` | Ruff check ve format tüm repoda temiz (`scripts/`, `tests/` dahil); davranış değişmez. |
| `8e4273e` | `indicator_values` özeti istenen göstergelere göre (G-31). |
| `70ec49f` | Tutulmuş set 4 ve bağımsız referansı, sistem koşmadan önce. |
| `fffcb1e` | G-31 daraltıldı: SMA200 rejim satırı ve hacim zirvesi her zaman kalır (dev D08). |

Eski yol (`planned=False`) aynı model isteklerini gönderir; test bunu denetler. Kayıtlı örnek
koşular E-01..E-06 güncel kodda tekrar oynatıldığında hepsi `MATCH` (2 Aralık).

Ölçüm sonuçları ve açık kalanlar: `docs/night-logs/2026-12-02-plan-first.md`; araç kapsamı
genişletmesi (K-168), set 2 ölçümü ve araç boşlukları (K-170): `docs/night-logs/2026-12-02-tool-coverage.md`.
Kalite incelemesi, G-30/G-31 ve set 4 ölçümü (K-171): `docs/night-logs/2026-12-05-quality-review.md`.

## 6–7 Aralık — cevap kalitesi, sprint 10 (K-179, K-180; dal `sprint-10-dev`, main'e birleştirilmedi)

| Commit | Değişiklik |
|---|---|
| `cdc1c7c` | Ölçüm araçları: etkilenen soruları seçme, kayıt birleştirme, yargı paragrafı sayacı; değerlendirme kaydı kanıt cümlelerini taşıyor. |
| `1ab3895` | `window_stats`: her hisse için fazla getiri, zirveye dönüş tarihi ve oynaklık (G-36). |
| `411c876`, `7a37c7b` | Koşul turunda başka bir alt sorunun çağrısını aynen tekrarlayan alt soru bir kez yeniden sorulur; başka geçerli çağrı gelmezse ilk çağrı kalır (G-40). |
| `dc3fb95` | `scan_events` şemasında `split` örneği: taranan hissenin kendisi ya da XU100 (G-39). |

Denenip geri alınanlar: yargı turu (G-35, `641cd10`), dönem bağlama (G-37, `d548247`), EXTREMES için
tarama turu (G-38, `82acd99`). WSP-4 (hesaplanmış sıra-1 ağırlık düzenlemesi) ön koşul kapısından
geçmedi; teslim modeli `bist-r16-e2` değişmedi. Ölçümler: `docs/results/2026-12-06-answer-quality.md`,
`docs/results/2026-12-07-wsp4.md`.

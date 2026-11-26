# Sınıf içi demo (EC-049)

CSE-481 Mühendislik Ekonomisi — yalnız eğitim amaçlıdır, yatırım tavsiyesi değildir.

Hoca canlı testte görmediğimiz sorular sorar (Duyuru 3, madde 5-6). Demo bu sorulara
internetsiz, yerel ince ayarlı model (`bist-r16-e2`) ve harness ile cevap verir ve her adımı
terminalde gösterir: niyet, 17 durumlu makinenin her durumu ve araç çağrıları (`[ok]`,
`[refused]`), kalite kapısı, kanıt (`E1 [committed]`, `E2 [observed]`), doğrulayıcının izin
verdiği etiketler ve sorunları, sonuç etiketi ve cevap. Sonra insan incelemesi (ACCEPT,
MODIFY, REJECT ve gerekçe), karar günlüğü alanları ve tekrar oynatma (`MATCH`) gelir.

## Kurulum

```
uv sync
```

Model uç noktası ortamdan okunur; demo başka hiçbir dış çağrı yapmaz ve adresi hiçbir dosyaya
yazmaz.

| Değişken | Değer |
| --- | --- |
| `BIST_LLM_BASE_URL` | kendi makinenizdeki değer (model sunucusunun adresi; bu belgeye ve depoya yazılmaz) |
| `BIST_LLM_MODEL` | `bist-r16-e2` |

`.env` dosyası ya da kabuk ortamı olur; `--model TAG` modeli o çalıştırma için değiştirir.

## Çevrimdışı kontrol listesi

- [ ] Kurulumdan sonra sunum makinesinde Wi-Fi kapalı da çalıştığını gören bir deneme yap
  (K-090, madde 2). **Bu deneme yapılana kadar "internetsiz çalıştığı kanıtlanmadı".** Raporda
  ve sunumda bu iddia, deneme kaydedilmeden yazılmaz.
- [ ] `BIST_LLM_BASE_URL` modelin çalıştığı makineyi gösteriyor mu? Model başka makinedeyse o
  makineye ağ gerekir; bunu hocaya söyle, "tamamen internetsiz" deme.
- [ ] Model sunucusu açık ve `bist-r16-e2` yüklü.
- [ ] `uv run python -m bist_harness.demo --facts` ve `--replay data/demo/prova-2.jsonl` model
  olmadan çalışır; ikisini de önceden bir kez dene.
- [ ] Anlık görüntü (snapshot) klasörü yerinde; tekrar oynatma (`MATCH`) buna bakar.

## Sunum makinesi seçenekleri

| Seçenek | Durum |
| --- | --- |
| Masaüstü | 12 GB ekran kartı belleği 9B modeli barındırır. Model orada çalışır; dizüstünden erişim için geçit gerekir ve geçit ağ ister (K-088). Ağ yoksa model uzaktan çağrılamaz. |
| Dizüstü | 4 GB belleğde 9B yavaş çalışır; 2B yedek yalnız ince ayarsızdır. Demo'nun canlı kısmı için uygun değil; `--replay` ve `--facts` burada rahat çalışır. |

## Beklenen gecikme

Prova 2'de (15 soru, deney D, `bist-r16-e2`) soru başına medyan **17,3 sn**, en çok **24 sn**
(`docs/results/2026-11-25-rehearsal.md`). Bir cevap için yaklaşık yarım dakika bekleneceğini
hocaya baştan söyle; beklerken ekrandaki durumlar zaten ilerler.

## Arıza yedeği

Model makinesine ulaşılamazsa demo `MODEL_UNAVAILABLE` yazar ve `--replay` önerir. Kayıtlı
Prova 2 koşusunu adım adım gösterir; hiçbir şey hesaplamaz, model çağırmaz:

```
python -m bist_harness.demo --replay data/demo/prova-2.jsonl
python -m bist_harness.demo --replay data/demo/prova-2.jsonl --id A-05
```

Çıktı "(recorded run, not live)" ile başlar; hocaya bunun kayıt olduğunu söyle. Kayıttaki
soruların bir kısmı test dönemi tarihleri içerir; bu yalnız gösterim içindir (hiçbir şey
yeniden hesaplanmaz).

## `--facts`

```
python -m bist_harness.demo --facts
```

Hocanın modelle ilgili sorularına (neden bu taban model, kaç eğitim örneği, nasıl eğitildi,
ince ayar neyi değiştirdi, sınırlar neler) belgelerde kayıtlı cevapları yazdırır. Hiçbir sayı
koda yazılmamıştır; metinler şu bölümlerden okunur:

| Başlık | Kaynak |
| --- | --- |
| Base model and why | `docs/results/2026-11-18-base-model-selection.md`, "Burak'ın kararı" |
| Fine-tuning data and example count | `docs/results/2026-11-18-finetune-data.md`, "Kayıt sayıları" |
| Training method and settings | `docs/finetune.md`, "Eğitim" |
| Base vs fine-tuned | `docs/results/2026-11-20-finetune-comparison.md`, "Deney D" |
| Known limitations | `docs/results/2026-11-25-rehearsal.md`, "Sınırlamalar" |

## `--constrained-tools`

Araç çağrılarını niyete bağlı bir şemayla kısıtlar (EC-056). Kodda varsayılan **kapalı**;
canlı testte açılıp açılmayacağı **Burak'ın kararıdır** (K-101). Karar verilene kadar bayraksız
çalıştır. Açılırsa aynı bayrak `--script` ve serbest sorularda da geçerlidir.

## Önerilen akış

1. `python -m bist_harness.demo --script`: hazır sorular sırayla sorulur (dört senaryodan
   birer soru, üç tuzak ve iki konuşma sorusu). Her sorudan sonra inceleme sorulur; boş
   bırakırsan atlanır. İncelemesiz tek geçiş için `--no-review`.
2. Sonra hocadan gelen serbest sorular: bir komutla `python -m bist_harness.demo`, soruyu
   yaz ve Enter'a bas. `q`, `exit` ya da `çık` çıkar; boş satır atlanır; Ctrl+C temiz çıkar.
3. Her cevaptan sonra ekrandaki karar günlüğü alanlarını (`gate_status`, `agent_result`,
   `committed_evidence_set`, `human_review_result`, `human_review_reason`,
   `market_data_snapshot`) ve `MATCH` satırını göster.
4. Model cevap vermezse `--replay`.

`--today YYYY-MM-DD` başvuru tarihini değiştirir (varsayılan bugün).

### Hazır sorular (`data/demo/script.jsonl`)

| Kimlik | Tür | Neden güvenli |
| --- | --- | --- |
| D-01 | sektör gerisi | tarihler 2024; test dönemine bakmaz |
| D-02 | takvim örüntüsü | tarihler 2022-2024 |
| D-03 | teknik dönüş | tarihler 2024 |
| D-04 | temel veri tepkisi | `as_of` 2024-06-28 |
| D-05 | tuzak: tavsiye | araç çağrısı yok, reddedilir |
| D-06 | tuzak: gelecek tarih | `ANALYSIS_UNSAFE`, veri okunmaz |
| D-07 | tuzak: evren dışı | reddedilir |
| S-01 | onaylı konuşma | listedeki bir Richmond Fed podcast'i; 2024 |
| S-02 | listede olmayan konuşma | "onaylı listede yok" ve onaylı liste (K-109) |

Hazır soruların hiçbiri donmuş küme, geliştirme 60 ya da eğitim sorularıyla örtüşmez ve
hiçbiri test dönemine yeni bir bakış açmaz.

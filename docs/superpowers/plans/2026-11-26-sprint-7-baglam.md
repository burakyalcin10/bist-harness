# Sprint 7 (bağlam katmanı, strateji ve makro raporları, ML, demo) uygulama planı

> **Ajanlarla çalışanlar için:** Bu plan görev görev uygulanır; ZORUNLU ALT BECERİ
> `superpowers:subagent-driven-development` (önerilen) ya da `superpowers:executing-plans`.
> Adımlar onay kutusuyla (`- [ ]`) izlenir.

**Amaç:**
- §36'nın eksik iki raporu: strateji/benchmark karşılaştırması (EC-036) ve makro/bağlam
  entegrasyonu (EC-037);
- çalışan konuşma katmanı (EC-017): onaylı Fed listesi, yerel ASR, deterministik özellikler,
  doğrulanmış iddia → committed kanıt;
- isteğe bağlı ML denemesi, yalnız keşif döneminde (EC-038);
- canlı test için tek komutluk terminal demosu (EC-049).

Her rapor `uv run python -m bist_harness.reports <ad>` ile yeniden üretilebilir.

**Mimari:**
- Raporlar mevcut `bist_harness/reports/` paketine girer (`Report`, `test_period_numbers`,
  `PREREG_NOTE`); CLI anahtarları sayıdan dizgeye geçer: `1 2 3 4 backtest macro ml all`.
- Konuşma katmanı yeni `bist_harness/speech/` paketidir: hazırlık (indirme, ASR, WER) ağ ve
  `speech` grubu ister; özellik çıkarımı ve doğrulama saf Python'dur ve soru anında çalışır.
  Doğrulama `tools/macro.py`'deki yeni tarih yardımcısıyla aynı makro katmanından yapılır.
- ML yeni `bist_harness/ml/` paketidir; harness onu hiç içe aktarmaz. Demo tek modüldür
  (`bist_harness/demo.py`) ve `machine.run_analysis`, `review`, `replay`'i yeniden kullanır.

**Teknoloji:** Python 3.12 (uv), pytest, ruff, pandas, matplotlib, `faster-whisper` ve
`pypdf` (yeni `speech` grubu), `scikit-learn` (yeni `ml` grubu), sistemdeki ffmpeg, Ollama.

**Tasarım:** `docs/superpowers/specs/2026-11-26-sprint-7-baglam-design.md` (bağlayıcı; özellikle
§4 ve §8). Uygulayıcı planla birlikte tasarımı da okur. Gereksinim özeti: ödev §15–19, §22,
§25–29, §32–38; Duyuru 1 madde 3–4; Duyuru 3 madde 4–6.

**Ön koşul:** Sprint 6 kapanışı bitmiş olmalı. Task 1'den önce `sprint-6-dev`'in üstünde
`git switch -c sprint-7-dev` (K-105). Merge ve push yok.

## Genel kısıtlar

- Sistemin hiçbir yerinde bulut yapay zekâ çağrısı yok (`src/` altında bulut SDK'sı içe
  aktarılmaz; `tests/test_offline.py`). ASR, iddia çıkarımı, ML ve demo tamamen yerel.
- Uzak sunucunun adresi, tailnet adı, IP ya da cihaz adı hiçbir dosyaya, commit'e ya da
  günlüğe yazılmaz. Çıktıda görünürse `sed` ile maskelenir.
- Test dönemi (2025-01-01 – 2026-11-13) yeniden koşulmaz; yeni bir test dönemi analizi yapılmaz
  (K-064, K-072). Test dönemi sayıları yalnız `runs/study-test-20261117-211858.json`'dan
  alıntılanır (`common.test_period_numbers`). `--i-know-this-reruns-the-test-period` asla
  verilmez. MCP `run_backtest`, `get_macro_context`, `get_news_events` 2025+ tarihlerle
  çağrılmaz.
- Yeni analizler yalnız keşif döneminde (2020-01-01 – 2024-12-31); keşif girdileri
  2024-12-31'de kesilir. 2025+ betimsel tablolar `PREREG_NOTE` etiketini taşır (K-094).
- Eğitim verisi ve model istem metni değişmez: `TOOL_SCHEMAS` (açıklamalar dahil),
  `machine._state_prompt`, `TOOL_STATE_PROMPT`, `data/finetune/` dokunulmaz.
- Her görev önce testle başlar; her görev kendi commit'iyle biter. Push yok.
- Windows + Git Bash. Python parçacıkları scratchpad'e dosya olarak yazılıp
  `uv run python <dosya>` ile koşulur; heredoc `python`'a `</dev/null` ile asla borulanmaz.
- Satır sonları LF; dosyalar `write_text(..., encoding="utf-8", newline="\n")` ile yazılır.
- Testler gerçek veri klasörünü ve repodaki konuşma dosyalarını okumaz; veri isteyenler
  `real_data` işaretli. `uv run pytest -q` normal ve boş `BIST_DATA_DIR` ile geçer;
  `uv run ruff check .` ve `uv run ruff format --check .` temiz.
- Ağ yalnız Task 2'nin indirme adımlarında kullanılır (federalreserve.gov, yedek tcmb.gov.tr,
  Hugging Face'ten model ağırlığı). YouTube'dan ve oturum/ödeme duvarı arkasından indirme yok.
- Raporlar İngilizcedir (mevcut senaryo raporları gibi); her sayının yanında İngilizce yorum.
- Dizüstünde eval, pytest ve ASR aynı anda koşmaz (bellek).

## Gözden geçirmede öncelikli durumlar

1. **Doğrulanmamış bir konuşma sayısı cevaba giriyor** (§16 anti-hedefi). Beklenen: çelişen ya
   da doğrulanamayan iddia yalnız observed kanıttır; açıklama onu yazarsa doğrulayıcı sorun
   bildirir.
   Test: Task 3, `test_unverified_speech_number_in_answer_is_a_problem` ve
   `test_only_verified_speech_claims_are_committed`.
2. **Fed kararı toplantının ertesi günü yürürlüğe giriyor** (Fed tablosundaki tarih karar günü
   değil, yürürlük günü olabilir). Beklenen: toplantıdan sonraki 2 takvim günü içinde yürürlüğe
   giren aralıkla eşleşen iddia `verified`; 3. gün `contradicted`; toplantı gününde yürürlükteki
   aralık ("değişiklik yok") `verified`; projeksiyon cümlesi hiç denetlenmez.
   Test: Task 3, `test_claim_matching_a_range_effective_within_two_days_is_verified`,
   `test_claim_three_days_late_is_contradicted`, `test_a_projection_is_never_checked`.
3. **Keşif analizi test dönemi fiyatı görüyor:** 2024 sonundaki bir işlemin tutma penceresi ya
   da bir ML etiketinin ufku 2025'e taşıyor. Beklenen: girdiler 2024-12-31'de kesilir; ufku
   taşan işlem `skipped_incomplete`, etiketi taşan satır veri setine girmez.
   Test: Task 1, `test_discovery_inputs_end_at_discovery_end`; Task 6,
   `test_labels_never_use_prices_after_discovery`.
4. **Demo sırasında model sunucusu yok, kullanıcı boş satır ya da yanlış inceleme sonucu
   giriyor, Ctrl-C'ye basıyor.** Beklenen: çökme yok; `MODEL_UNAVAILABLE` görünür ve
   `--replay` önerilir; boş soru atlanır; geçersiz sonuç yeniden sorulur; Ctrl-C temiz çıkar
   (kod 0).
   Test: Task 7, `test_demo_survives_model_unavailable`, `test_empty_question_is_skipped`,
   `test_review_prompt_rejects_bad_verdict_and_reasks`, `test_ctrl_c_exits_cleanly`.
5. **Onaylı listede olup metni üretilmemiş ya da bozuk metin dosyalı kaynak.** Beklenen:
   `DATA_UNAVAILABLE` (hata kodları değişmez, §8.8); araç çökmez.
   Test: Task 3, `test_listed_source_without_transcript_is_data_unavailable`.

---

### Task 1: Strateji ve benchmark raporu (EC-036, K-108)

**Dosyalar:**
- Değişen: `src/bist_harness/backtest/runner.py` (`run_variant` 56)
- Değişen: `src/bist_harness/reports/common.py` (yeni sabit), `reports/__main__.py`
- Yeni: `src/bist_harness/reports/backtest_comparison.py`
- Çıktı: `docs/reports/backtest-benchmark-comparison.md`,
  `docs/reports/img/backtest-discovery-equity.png`
- Test: `tests/test_backtest_comparison.py`, `tests/test_reports.py`
  (`test_cli_knows_every_scenario` → `test_cli_knows_every_report`)

**Arayüzler:**
- Tüketir: `engine.run_trades(..., cost=)`, `engine.portfolio_returns(..., cost=)`,
  `engine.summarize_backtest`, `engine._grouped`, `engine.Trade`, `engine.COST`,
  `runner._buy_and_hold_returns`, `strategies.StrategyContext`, `strategies.RULES`,
  `server._feature_layers(strategy)`, `features.table.build_feature_table`,
  `common.Report`, `common.test_period_numbers(0, key="backtests")`,
  `periods.DISCOVERY`, `periods.market_regime`.
- Üretir (`runner.py`):
  - `@dataclass(frozen=True) class VariantRun: summary: dict; daily: pd.DataFrame`
    (sütunlar `return`, `open_trades`)`; benchmarks: dict[str, pd.Series]; trades: tuple[Trade, ...]`
  - `run_variant_detail(variant: str, context: StrategyContext, *, start: str, end: str, cost: float = COST) -> VariantRun`;
    `summary["cost_per_side_pct"]` geçirilen maliyeti yazar.
  - `run_variant(...)` = `run_variant_detail(...).summary`; imza ve çıktı aynen kalır
    (`tests/golden/run_backtest.ok.json` değişmez).
- Üretir (`common.py`): `EXPLORATORY_NOTE = "exploratory discovery analysis, not pre-registered"`.
  Task 5 ve 6 da kullanır.
- Üretir (`backtest_comparison.py`):
  - `FILENAME = "backtest-benchmark-comparison.md"`, `IMAGE = "img/backtest-discovery-equity.png"`
  - `COSTS = (0.0, 0.0015, 0.0030)` (tek yön)
  - `@dataclass(frozen=True) class Inputs: histories: dict[str, pd.DataFrame]; peer_closes: dict[str, pd.Series]; benchmark: pd.Series; layers: dict | None`
  - `discovery_inputs(histories, peer_closes, benchmark, layers=None) -> Inputs`: her seriyi
    `DISCOVERY[1]`'de keser.
  - `load_inputs() -> Inputs`: gerçek veri, `server.run_backtest`'in yükleme yoluyla; `layers`
    `server._feature_layers("D_FULL_STRUCTURED")`'dan, hata nesnesi gelirse `None`.
  - `fundamental_coverage(features: Mapping[str, pd.DataFrame]) -> dict`:
    `{"rows_with_trend": int, "first_day": str | None, "tickers": int}`; yalnız
    `index <= DISCOVERY[1]` ve `fundamental_trend` dolu satırlar sayılır.
  - `discovery_window(variant: str, coverage: Mapping) -> tuple[str, str] | None`:
    A, B → `DISCOVERY`; C, D → `(max(first_day, "2023-01-01"), DISCOVERY[1])`, kapsama yoksa
    `None`; E → her zaman `None`.
  - `discovery_runs(inputs: Inputs, *, costs=COSTS) -> dict[str, dict[float, VariantRun] | None]`:
    motoru doğrudan çağırır (`run_backtest`'in 2025 öncesi reddi atlanır; §8.2).
  - `equity_figure(runs: Mapping[str, VariantRun], path: Path) -> Path`: Agg arka ucu,
    `savefig(..., metadata={"Software": None})`; iki koşuda bayt bayt aynı.
  - `build(test_numbers: Mapping, discovery: Mapping, coverage: Mapping, *, image: str = IMAGE) -> Report`
  - `generate(out_dir: Path) -> Path`
- `reports/__main__.py`: `REPORTS: dict[str, Callable[[Path], Path]]`, anahtarlar
  `"1","2","3","4","backtest"`; `all` hepsini sırayla koşar; bilinmeyen ad → kullanım, kod 2.

- [ ] **Adım 1: Başarısız testleri yaz** (sentetik veri; `tests/synth.ohlcv`, `real_data` değil).
  `context` fikstürü: iki sentetik hisse, eş grupları ve XU100 ile bir `StrategyContext`;
  `S, E` keşif içinde iki tarih.

```python
def test_run_variant_is_the_summary_of_the_detail(context):
    detail = runner.run_variant_detail("A_TECHNICAL", context, start="2021-01-04", end="2022-12-30")
    assert runner.run_variant("A_TECHNICAL", context, start="2021-01-04", end="2022-12-30") == detail.summary
    assert list(detail.daily.columns) == ["return", "open_trades"]

def test_cost_changes_each_trade_by_the_cost_factor(context):
    free = runner.run_variant_detail("A_TECHNICAL", context, start=S, end=E, cost=0.0)
    dear = runner.run_variant_detail("A_TECHNICAL", context, start=S, end=E, cost=0.0030)
    assert len(free.trades) == len(dear.trades) > 0
    for a, b in zip(free.trades, dear.trades):
        assert abs((1 + a.return_pct / 100) * (1 - 0.0030) ** 2 - (1 + b.return_pct / 100)) < 1e-5
    assert dear.summary["cost_per_side_pct"] == 0.3

def test_discovery_inputs_end_at_discovery_end():
    inputs = bc.discovery_inputs(histories_to_2026, peers_to_2026, bench_to_2026)
    assert max(h.index.max() for h in inputs.histories.values()) <= pd.Timestamp("2024-12-31")
    assert inputs.benchmark.index.max() <= pd.Timestamp("2024-12-31")
```

  Ayrıca:
  - `test_fundamental_coverage_counts_rows_before_2025`: 2023-03-10'dan dolu, 2025'te de
    dolu bir tablo → `first_day == "2023-03-10"`, 2025 satırları sayılmaz.
  - `test_c_and_d_have_no_discovery_counterpart_without_coverage`: `rows_with_trend == 0` →
    `discovery_window("C_TECH_SECTOR_FUND", cov) is None` ve rapor C, D için
    "no discovery counterpart" yazar.
  - `test_e_never_runs_on_discovery`: `discovery_window("E_FULL_CONTEXTUAL", cov) is None`;
    rapor "KAP disclosures start in 2025" der.
  - `test_test_period_rows_are_quoted_from_the_recorded_run`: `test_numbers` içindeki işaret
    değerler (ör. A için `trades: 485`, `cumulative_return_pct: -30.51`) raporda görünür;
    `monkeypatch.setattr(server, "run_backtest", boom)` ile `build` hiç çağırmaz.
  - `test_discovery_c_d_rows_are_labelled_exploratory`: C ve D keşif bölümünün başlığı
    `EXPLORATORY_NOTE` taşır.
  - `test_conclusion_selects_no_best_variant`: metin
    `"No variant is selected as the best"` içerir ve `text.lower().count("best") == 1`.
  - `test_report_states_the_a_definition_difference`: "MACD", "support/resistance",
    "RSI local trough" ve "not changed after pre-registration" geçer.
  - `test_cost_sensitivity_has_three_costs`: tablo başlığında `0.00%`, `0.15%`, `0.30%`.
  - `test_report_is_deterministic_and_png_byte_identical`: iki `build().render()` aynı; iki
    `equity_figure` dosyasının SHA-256'sı aynı.
  - `test_report_carries_no_advice_language`: `validator.advice_language(text) == []`.
  - `tests/test_reports.py`: `test_cli_knows_every_report` →
    `list(REPORTS) == ["1", "2", "3", "4", "backtest"]`; `main(["9"]) == 2` testi kalır.

- [ ] **Adım 2: Koş → FAIL**

`uv run pytest tests/test_backtest_comparison.py tests/test_reports.py -v` → yeni testler
`AttributeError`/`ModuleNotFoundError` ile FAIL.

- [ ] **Adım 3: Uygula**
  - `runner.py`: gövde `run_variant_detail`'e taşınır; `cost` hem `run_trades`'e hem
    `portfolio_returns`'e geçer.
  - Rapor bölümleri, sırayla:
    1. ayarlar ve kurallar (`RULES`, `EXECUTION`);
    2. §29'daki A tanımı (MACD, trend, destek/direnç, hacim) ile uygulanan A (RSI yerel dibi,
       Bollinger alt bandı) farkı; "A is not changed after pre-registration";
    3. test dönemi tablosu, A–E: işlem, kümülatif getiri, Sharpe, en büyük düşüş, isabet,
       al-ve-tut / XU100 / sektör farkı, bayraklar; kaynak `runs/study-test-…json`;
    4. keşif A ve B, 2020–2024;
    5. keşif C ve D, `EXPLORATORY_NOTE` ile. Önce K-108 sayımı yazılır (`fundamental_coverage`);
       TMS 29 notu: 2024 öncesi tablolar enflasyon düzeltmeli değil (ön kayıt §1);
    6. E'nin keşif karşılığı yok;
    7. maliyet duyarlılığı (3 maliyet × keşif varyantları: kümülatif, Sharpe, isabet);
    8. yıla göre (`engine._grouped(trades, lambda t: t.signal_date[:4])`);
    9. rejime göre (`summary["by_regime"]`);
    10. sinyal sayısı uyarıları (`sample_warning`, `flags`; C–E'nin 33–34 işlemi);
    11. sermaye eğrisi (PNG bağlantısı; %0,15 maliyetli keşif koşuları ve al-ve-tut, XU100);
    12. yorum ve sınırlar.
  - Sonuç cümlesi sayılardan kurulur. Test dönemindeki her varyantın
    `excess_vs_buy_and_hold_pct < 0` olduğu doğrulanınca "every variant trailed buy-and-hold in
    the test period" yazılır; doğrulanmazsa bu cümle yazılmaz. C, D, E işlem sayıları
    `test_numbers`'tan okunur, fark cümlesi oradan kurulur.
  - Eşit ağırlık, 10 günlük tutma ve sıfır getirili nakit ön kayıt seçimidir;
    optimize edilmedi. Bu raporda yazılır.

- [ ] **Adım 4: Koş → PASS.** `uv run pytest tests/test_backtest_comparison.py tests/test_reports.py tests/test_contracts.py -q`

- [ ] **Adım 5: Gerçek veriyle üret ve denetle**
  - `uv run python -m bist_harness.reports backtest` → `written …backtest-benchmark-comparison.md`.
  - İkinci koşudan sonra `git diff --exit-code docs/reports` boş; PNG'nin `sha256sum`'ı iki
    koşuda aynı.
  - Keşif A ve B kümülatif getirisi `docs/results/2026-11-17-backtest-discovery.md` ile aynı
    olmalı (244.98 / 225.02). Değilse fark ve nedeni rapora ve ilerleme kaydına yazılır.
  - K-108 sayımının sonucu (`rows_with_trend`, `first_day`) ilerleme kaydına
    (`.superpowers/sdd/2026-11-26-sprint-7/progress.md`) yazılır.

- [ ] **Adım 6: Commit** `feat: strategy and benchmark comparison report (EC-036, K-108)`

### Task 2: Kaynak listesi, indirme ve ASR (EC-017a, K-106)

**Dosyalar:**
- Yeni: `src/bist_harness/speech/__init__.py`, `speech/sources.py`, `speech/quality.py`,
  `speech/prepare.py`
- Yeni veri (commit'lenir): `data/reference/approved_videos.csv`,
  `data/speech/manifest.json`, `data/speech/reference/<source_id>.txt`,
  `data/speech/transcripts/<source_id>.json`
- Git dışı: `data/speech/audio/`, `data/speech/pdf/` (`.gitignore`'a eklenir); model
  ağırlığı `models/faster-whisper/` (zaten git dışı)
- Değişen: `pyproject.toml` (`speech` grubu), `.gitignore`, `docs/data_sources.md`
  (konuşma bölümü)
- Test: `tests/test_speech_prepare.py`

**Arayüzler:**
- Üretir (`sources.py`):
  - `APPROVED_COLUMNS = ("source_id", "title", "speaker", "channel", "page_url", "media_url", "transcript_url", "published_at", "meeting_date", "language", "rate_series", "segment_start_s", "segment_end_s", "ref_start_words", "ref_end_words")`
  - `ALLOWED_HOSTS = ("www.federalreserve.gov", "www.tcmb.gov.tr")`
  - `RATE_SERIES = ("fed_target", "policy_rate")`
  - `SPEECH_DIR = REPO_ROOT / "data" / "speech"`
  - `@dataclass(frozen=True) class Source`: alan başına bir öznitelik; `segment_*_s: float`.
  - `load_sources(path: Path) -> dict[str, Source]`: `ValueError` şu durumlarda: eksik sütun,
    yinelenen `source_id`, `ALLOWED_HOSTS` dışında bir URL, `youtube`/`youtu.be` içeren URL,
    `segment_end_s <= segment_start_s`, `rate_series` dışında bir değer.
- Üretir (`quality.py`):
  - `LOW_QUALITY_WER = 0.15` (§8.4, önceden sabit)
  - `normalise_words(text: str) -> list[str]`: küçük harf; tırnak ve tire Unicode'dan ASCII'ye;
    `[^\w\s./-]` boşluk olur; kelime sonundaki `.,-` atılır.
  - `wer(reference: str, hypothesis: str) -> float`: kelime düzeyinde Levenshtein / referans
    kelime sayısı; boş referans `ValueError`.
- Üretir (`prepare.py`):
  - `ASR_SETTINGS = {"model": "small", "device": "cpu", "compute_type": "int8", "beam_size": 5, "temperature": 0.0, "vad_filter": False, "cpu_threads": 4}` (§4.1, §8.5)
  - `fetch(url: str, dest: Path, *, get=httpx.get) -> dict`: `{"url", "bytes", "sha256"}`;
    `ALLOWED_HOSTS` dışında `ValueError`; `User-Agent` `data.macro.USER_AGENT`.
  - `cut_audio(src: Path, dest: Path, start_s: float, end_s: float) -> Path`: ffmpeg, 16 kHz
    mono WAV.
  - `reference_span(text: str, start_words: str, end_words: str) -> str`: sayfa başlıkları
    (`Page \d+ of \d+` ve tutanak üst bilgisi) silinir, boşluklar tekleşir; başlangıç ve bitiş
    ifadeleri dahil aralık döner. Bulunamazsa `ValueError`.
  - `transcribe(audio: Path, *, language: str, model=None) -> list[dict]`: `faster_whisper`
    yalnız fonksiyon içinde içe aktarılır. `model` verilmezse
    `WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=4, download_root=str(REPO_ROOT / "models" / "faster-whisper"))`.
    Öğeler `{"start_s", "end_s", "text"}`, bölüm içi saniye, 2 ondalık.
  - `transcript_record(source: Source, segments: list[dict], *, reference: str, asr: dict) -> dict`:
    - zamanlar videonun mutlak saniyesine çevrilir (`segment_start_s +`);
    - `wer`, `reference_words`, `low_quality = wer > LOW_QUALITY_WER`;
    - `asr` sözlüğü ayarları, `faster_whisper` sürümünü ve model revizyonunu
      (`snapshots/<hash>` klasör adı) taşır.
  - `main(argv) -> int`: `download | reference | transcribe [source_id …]`. Manifest ve metin
    dosyalarını `json.dumps(..., indent=1, sort_keys=True, ensure_ascii=False) + "\n"` ile
    LF yazar.

- [ ] **Adım 1: Kaynağı doğrula (ağ).** Bu adım kod yazmadan yapılır.
  - Fed FOMC basın toplantısı sayfalarında (`federalreserve.gov/monetarypolicy/fomcpresconfYYYYMMDD.htm`)
    yayıncının kendi alanından doğrudan bir video ya da ses dosyası var mı? `curl -sI <url>`
    ile `Content-Type` ve `Content-Length` bakılır. Tutanak PDF'i de kontrol edilir.
  - YouTube gömmesi ya da akış parçası (HLS) yalnızsa bu doğrudan dosya **değildir**.
  - Sonuç `progress.md`'ye yazılır. Üç dal (§8.3):
    - (a) Fed dosyası var → devam.
    - (b) Yok → TCMB'nin kendi sitesindeki kayıtlar aynı ölçütlerle denenir; dil `tr`,
      `rate_series=policy_rate`.
    - (c) İkisi de yok → `approved_videos.csv` yalnız başlık satırıyla commit'lenir; Adım 6–8
      atlanır; araç `DATA_UNAVAILABLE` döner (Task 3'te mesaj "no approved source could be
      downloaded directly from the publisher"); raporlar bunu söyler. Sahte kaynak yok.
- [ ] **Adım 2: Başarısız testleri yaz** (ağ yok, gerçek ASR yok)

```python
def test_wer_counts_word_edits():
    assert quality.wer("The rate is 5 percent.", "the rate is 5 percent") == 0.0
    assert quality.wer("a b c d e", "a b x d e") == 0.2
    with pytest.raises(ValueError):
        quality.wer("", "anything")

def test_load_sources_rejects_youtube_and_foreign_hosts(tmp_path):
    ...  # media_url "https://www.youtube.com/watch?v=x" → ValueError; "https://example.com/a.mp4" → ValueError

def test_transcribe_uses_the_fixed_settings():
    fake = FakeWhisper(segments=[(0.0, 2.5, " Good afternoon.")])
    out = prepare.transcribe(Path("a.wav"), language="en", model=fake)
    assert fake.kwargs == {"language": "en", "beam_size": 5, "temperature": 0.0, "vad_filter": False}
    assert out == [{"start_s": 0.0, "end_s": 2.5, "text": "Good afternoon."}]
```

  Ayrıca:
  - `test_fetch_refuses_unknown_hosts_and_records_size_and_hash`: sahte `get` 3 bayt döner →
    `bytes == 3`, `sha256 == hashlib.sha256(b"abc").hexdigest()`; youtube URL'si `ValueError`.
  - `test_reference_span_is_inclusive_and_drops_page_headers`.
  - `test_reference_span_missing_phrase_raises`.
  - `test_transcript_record_uses_absolute_times_and_flags_low_quality`:
    `segment_start_s=600`, parça `0–2.5` → `start_s == 600.0`; WER 0,2 → `low_quality is True`;
    WER 0,15 → `False` (eşik dahil değil).
  - `test_importing_speech_loads_no_asr_library`: alt süreçte
    `import bist_harness.speech.prepare, bist_harness.speech.sources` →
    `faster_whisper`, `ctranslate2`, `pypdf` `sys.modules`'ta yok.
- [ ] **Adım 3: Koş → FAIL** `uv run pytest tests/test_speech_prepare.py -v`
- [ ] **Adım 4: Uygula; `uv add --group speech faster-whisper pypdf`.**
  - `pyproject.toml`'da grubun üstüne yorum: "Speech preparation (EC-017): local ASR and PDF
    text. Never imported at question time."
  - Çözümleme numpy/pandas sürümünü düşürmeye zorlarsa dur ve `progress.md`'ye yaz.
- [ ] **Adım 5: Koş → PASS**, ardından `uv run pytest -q`.
- [ ] **Adım 6: Listeyi yaz ve sabitle (deneyden önce, K-106).**
  - 4–6 toplantı; keşif ve test dönemine yayılır.
  - En az bir "değişiklik yok" ve en az bir faiz değişikliği toplantısı olmalı; böylece §8.1'in
    iki yolu da sınanır.
  - Her toplantıdan açılış konuşmasının, faiz kararını söyleyen cümleyi içeren 3–5 dakikalık
    bölümü alınır.
  - Kesit sınırları şöyle bulunur: ilk 8 dakikanın kaba bir ASR geçişinden ya da kaydı
    dinleyerek. Bu geçişin çıktısı saklanmaz, analiz edilmez.
  - Sınırlar `segment_start_s`, `segment_end_s`, `ref_start_words`, `ref_end_words` olarak
    yazılır.
  - `source_id` biçimi `FED-YYYYMMDD` (TCMB: `TCMB-YYYYMMDD`). `published_at` yerel saat
    dilimli ISO.
  - Commit: `data: approved speech sources, frozen before any feature extraction (EC-017, K-106)`.
    Commit'in tarihi sabitleme tarihidir.
- [ ] **Adım 7: İndir (ağ).**
  - `uv run --group speech python -m bist_harness.speech.prepare download`;
  - ardından `… prepare reference`: PDF → `data/speech/reference/<id>.txt`.
  - `manifest.json`'a her dosyanın URL'si, bayt sayısı ve SHA-256'sı yazılır; ses ve PDF git
    dışında kalır.
  - Model ağırlığı ilk `transcribe`'da `models/faster-whisper/`'a iner; revizyon manifeste
    girer.
- [ ] **Adım 8: Metne çevir (CPU).**
  - `uv run --group speech python -m bist_harness.speech.prepare transcribe`.
  - WSP ya da eval koşuyorsa beklenir.
  - Bölüm başına WER, süre ve düşük kalite işareti `progress.md`'ye yazılır. Eşik aşıldığında
    model büyütülmez, bölüm "düşük kalite" kalır (§8.4).
  - Aynı komutun ikinci koşusu `data/speech/transcripts/` içinde bayt bayt aynı dosyalar
    üretmeli (`git diff --exit-code`). Farklıysa fark `progress.md`'ye yazılır ve ilk koşu
    tutulur.
- [ ] **Adım 9:** `docs/data_sources.md`'ye konuşma bölümü eklenir:
  - kaynak ve lisans (ABD federal hükümet eseri);
  - indirme yolu ve tarihleri;
  - §6'ya uyum: yalnız gereken bölüm saklanır; ses repoda yok;
  - ASR ayarları;
  - WER yöntemi ve eşik.
- [ ] **Adım 10: Commit** `feat: speech sources, download and local ASR with WER (EC-017)`
  (kod, manifest, referans ve metin dosyaları).

### Task 3: Konuşma özellikleri, doğrulama, araç ve kanıt (EC-017b)

**Dosyalar:**
- Yeni: `src/bist_harness/speech/features.py`, `speech/verify.py`
- Değişen:
  - `src/bist_harness/tools/macro.py`: yeni `ranges_around`;
  - `src/bist_harness/mcp_server/server.py` 738–757 (`get_speech_features`, yeni `SPEECH_DIR`);
  - `src/bist_harness/harness/evidence.py`: şablonlar, `ROWS`, `WORDS`, `OPTIONAL_COMMITTED`,
    `committed_set`;
  - `docs/data_dictionary.md` §15.
- Değişen testler:
  - `tests/conftest.py` (`isolated_data`);
  - `tests/golden_snapshot.py` (`build_golden_speech`);
  - `tests/test_contracts.py` (`STUBS` kalkar);
  - `tests/golden/get_speech_features.ok.json` (yeniden üretilir);
  - `tests/test_data_dictionary.py`.
- Test: `tests/test_speech_features.py`, `tests/test_evidence.py`, `tests/test_gate.py`

**Arayüzler:**
- Tüketir: Task 2'nin `Source`, `load_sources`, `SPEECH_DIR`, `LOW_QUALITY_WER` ve metin
  JSON'u (`segments`, `wer`, `low_quality`, `segment_start_s`, `segment_end_s`).
- Üretir (`tools/macro.py`):
  - `CLAIM_GRACE_DAYS = 2`
  - `ranges_around(table: pd.DataFrame, day: pd.Timestamp, *, grace_days: int = CLAIM_GRACE_DAYS) -> list[tuple[float, float]]`:
    - `day`'de yürürlükteki aralık (`_in_effect`) ile `day < effective_date <= day + grace_days`
      olan aralıklar;
    - tarih sırasıyla ve tekrarsız;
    - `lower/upper` sütunu yoksa `(rate, rate)` kullanılır;
    - değerler 2 ondalığa yuvarlanır.
- Üretir (`features.py`):
  - `TOPICS: dict[str, tuple[str, ...]]`; anahtarlar sabit: `inflation`, `employment`,
    `interest_rates`, `balance_sheet`, `growth`, `financial_stability`. Sözcükleri uygulayıcı
    seçer.
  - `HAWKISH`, `DOVISH`, `UNCERTAINTY`, `RATE_PHRASES`, `PROJECTION_WORDS: tuple[str, ...]`.
    Her sözcük Task 5 raporunda listelenir.
  - `parse_number(text: str) -> float`: `"4-3/4" → 4.75`, `"1/2" → 0.5`, `"5" → 5.0`,
    `"4.25" → 4.25`.
  - `sentences(segments: list[dict]) -> list[tuple[float, str]]`: cümlenin başladığı parçanın
    `start_s`'i ile.
  - `topics(sents) -> list[dict]`: `{"topic", "mentions", "first_at_s"}`, `TOPICS` sırasıyla;
    yalnız geçenler.
  - `numeric_claims(sents) -> list[dict]`: öğeler
    `{"at_s", "sentence", "topic", "kind", "unit", "lower", "upper"}`.
    - `kind ∈ {"range", "level", "change", "projection"}`;
    - `unit ∈ {"percent", "percentage_point", "basis_points"}`;
    - `sentence` en çok 200 karakter;
    - `level`'da `lower == upper`;
    - `PROJECTION_WORDS` içeren cümlenin iddiası `projection` olur.
  - `stance(sents) -> dict`: `{"stance": "hawkish"|"dovish"|"neutral", "stance_method": "heuristic lexicon", "hawkish_terms", "dovish_terms"}`
  - `uncertainty(sents, words: int) -> dict`: `{"uncertainty_terms", "uncertainty_per_100_words"}`
- Üretir (`verify.py`):
  - `VERIFIED, CONTRADICTED, UNVERIFIABLE = "verified", "contradicted", "unverifiable"`
  - `verify_claim(claim: dict, *, meeting_date: str, rate_series: str, table: pd.DataFrame | None) -> tuple[str, str | None]`:
    (durum, `checked_against`). Kurallar:
    - Denetlenen yalnız `topic == "interest_rates"`, `unit == "percent"`, cümlede
      `RATE_PHRASES` olan iddialardır: `fed_target` için `kind == "range"`, `policy_rate` için
      `kind == "level"`.
    - Diğer bütün iddialar (`projection` dahil) `(UNVERIFIABLE, None)`.
    - Tablo yoksa ya da `ranges_around` boşsa `(UNVERIFIABLE, None)`.
    - `(lower, upper)` dönen aralıklardan biriyse `(VERIFIED, rate_series)`, değilse
      `(CONTRADICTED, rate_series)`.
- Üretir (`server.py`):
  - `SPEECH_DIR = speech.sources.SPEECH_DIR` (testte yamalanır);
  - `SPEECH_SOURCE`: veri kaynağı metni.
  - `get_speech_features(source_id)` başarı çıktısı:
    - üst düzey alanlar: `source_id, title, speaker, channel, page_url, media_url,
      published_at, meeting_date, language, segment_start_s, segment_end_s, words, asr_wer,
      asr_wer_threshold, asr_low_quality, stance, stance_method, hawkish_terms, dovish_terms,
      uncertainty_terms, uncertainty_per_100_words, context_only (True), speech_id`;
    - listeler: `topics`, `claims` (her öğeye `verification` ve `checked_against` eklenir),
      `warnings`;
    - `_versions()` alanları ve `data_source = SPEECH_SOURCE`; `_with_result_id`.
    - `speech_id` = metin dosyası baytlarıyla CSV satırının SHA-256'sının ilk 8 hanesi.
  - Hatalar: kodlar aynı kalır (§8.8), `NOT_IMPLEMENTED` kalkar.
    - CSV yok ya da boş → `DATA_UNAVAILABLE`.
    - Bilinmeyen kimlik → `UNKNOWN_SOURCE`.
    - Listede ama metin dosyası yok, JSON bozuk ya da CSV satırında Task 2 sütunları eksik →
      `DATA_UNAVAILABLE`.
  - Uyarılar:
    - `asr_low_quality` → `"LOW_TRANSCRIPT_QUALITY: Video transcript quality is low (WER {wer:.2f} > 0.15 against the official transcript)."`;
    - Fed serisi yok → `"NO_RATE_SERIES: … claims are unverifiable."`.
    - Kapı bunu genel `warnings` yolundan yumuşak uyarı olarak alır (§26). `gate.py`
      değişmez.
- Üretir (`evidence.py`):
  - `ROWS[("get_speech_features", "verified_claims")]`: `verification == "verified"` olan
    iddialar.
  - `ROWS[("get_speech_features", "other_claims")]`: kalanlar. Satır anahtarı `at_s`.
  - Şablonlar (bir satır, iki dil):
    - `("get_speech_features", "verified_claims.upper")`:
      - en: `"{speaker} ({meeting_date}) stated a policy rate range of {lower} to {upper} percent; the {checked_against} series confirms it (context only)."`
      - tr: `"{speaker} ({meeting_date}) politika faizini %{lower} – %{upper} aralığında belirtti; {checked_against} serisi bunu doğruluyor (yalnızca bağlam)."`
    - `("get_speech_features", "other_claims.sentence")`:
      - en: `"{speaker} ({meeting_date}) said: \"{sentence}\" ({verification}; context only, not a verified number)."`
      - tr: `"{speaker} ({meeting_date}) şunu söyledi: \"{sentence}\" ({verification}; yalnızca bağlam, doğrulanmış sayı değil)."`
  - `WORDS` eklemeleri:
    - en: `fed_target` → "Federal Reserve target-range"; `policy_rate` → "TCMB policy-rate";
      `contradicted` → "contradicted by the data"; `unverifiable` → "no matching data in the
      system".
    - tr: "Fed hedef aralığı", "TCMB politika faizi", "veriyle çelişiyor", "sistemde karşılığı
      yok".
  - `OPTIONAL_COMMITTED: dict[str, tuple[_Key, ...]] = {"NEWS_CONTEXT": (("get_speech_features", "verified_claims.upper"),)}`:
    - `committed_set` bu türleri de committed yapar;
    - `MINIMUM` ve `missing_requirements` değişmez; konuşma zorunlu değildir.
- `machine.canonical_calls` değişmez. Araç `NEWS_CONTEXT`'te isteğe bağlı kalır (§4.1).

- [ ] **Adım 1: Başarısız testleri yaz**

```python
FED = pd.DataFrame({"effective_date": pd.to_datetime(["2024-07-27", "2024-09-19", "2024-11-08"]),
                    "lower": [5.25, 4.75, 4.50], "upper": [5.50, 5.00, 4.75]})
RANGE = {"topic": "interest_rates", "unit": "percent", "kind": "range",
         "sentence": "we decided to lower the target range for the federal funds rate to 4-3/4 to 5 percent"}

def test_claim_matching_a_range_effective_within_two_days_is_verified():
    assert verify.verify_claim({**RANGE, "lower": 4.75, "upper": 5.0}, meeting_date="2024-09-18",
                               rate_series="fed_target", table=FED) == ("verified", "fed_target")

def test_claim_matching_the_range_in_effect_is_verified():  # "no change"
    assert verify.verify_claim({**RANGE, "lower": 5.25, "upper": 5.5}, meeting_date="2024-09-18",
                               rate_series="fed_target", table=FED)[0] == "verified"

def test_claim_three_days_late_is_contradicted():
    late = FED.assign(effective_date=pd.to_datetime(["2024-07-27", "2024-09-21", "2024-11-08"]))
    assert verify.verify_claim({**RANGE, "lower": 4.75, "upper": 5.0}, meeting_date="2024-09-18",
                               rate_series="fed_target", table=late)[0] == "contradicted"

def test_a_projection_is_never_checked():
    claim = {**RANGE, "kind": "projection", "lower": 4.4, "upper": 4.4,
             "sentence": "the median projection for the federal funds rate is 4.4 percent"}
    assert verify.verify_claim(claim, meeting_date="2024-09-18", rate_series="fed_target", table=FED) == ("unverifiable", None)

def test_numeric_claims_find_the_target_range_and_the_change():
    sents = [(612.0, "Today we decided to lower the target range for the federal funds rate by 1/2 percentage point to 4-3/4 to 5 percent.")]
    kinds = {(c["kind"], c["lower"], c["upper"], c["unit"]) for c in features.numeric_claims(sents)}
    assert kinds == {("range", 4.75, 5.0, "percent"), ("change", 0.5, 0.5, "percentage_point")}
```

  Ayrıca:
  - `test_ranges_around_returns_in_effect_and_within_two_days`:
    `ranges_around(FED, Timestamp("2024-09-18")) == [(5.25, 5.5), (4.75, 5.0)]`;
    politika faizi tablosunda `(rate, rate)`.
  - `test_parse_number_reads_fractions_and_decimals`.
  - `test_claim_time_is_its_segment_start`.
  - `test_topics_count_mentions_and_first_time`.
  - `test_stance_is_labelled_heuristic`: `stance_method == "heuristic lexicon"`;
    şahin terimi daha çoksa `"hawkish"`, eşitse `"neutral"`.
  - `test_uncertainty_counts_terms_per_100_words`.
  - `test_non_rate_claim_is_unverifiable`: "inflation … 2.5 percent".
  - `test_without_the_rate_series_claims_are_unverifiable`.
  - `test_tcmb_claim_checks_the_policy_rate`: `level` 50 → `policy_rate` tablosunda 50,0
    yürürlükte → `verified`.
  - `test_speech_tool_returns_metadata_topics_claims_stance_quality`: sentetik kaynak.
    Beklenen anahtarlar mevcut; `context_only is True`; `claims[*].verification` dolu.
  - `test_listed_source_without_transcript_is_data_unavailable`: metin yok →
    `DATA_UNAVAILABLE`; bozuk JSON → `DATA_UNAVAILABLE`; bilinmeyen → `UNKNOWN_SOURCE`.
  - `test_low_quality_transcript_adds_the_soft_warning` (`tests/test_gate.py`): WER 0,2 olan
    kaynağın çağrısıyla analiz.
    - `quality_gate(...).status == "PASS_WITH_WARNINGS"`;
    - bir uyarı `"Video transcript quality is low"` içerir.
  - `test_speech_output_is_deterministic`: iki çağrının `result_id`'si aynı.
  - `test_tests_never_read_the_repo_speech_files`: `server.APPROVED_VIDEOS` ve
    `server.SPEECH_DIR` test sırasında `tmp` altında. `conftest.isolated_data` ikisini de
    yamalar.
  - `test_only_verified_speech_claims_are_committed` (`tests/test_evidence.py`):
    `NEWS_CONTEXT` analizinde verified / contradicted / unverifiable birer iddia.
    - Yalnız `verified_claims[...]` maddesi `committed=True`;
    - diğer ikisi `committed=False`.
  - `test_speech_claims_do_not_change_missing_requirements`.
  - `test_unverified_speech_number_in_answer_is_a_problem`: çelişen iddianın sayısını (ör.
    "5.25") yazan açıklama için `validate_explanation(...)` problem listesi boş değil;
    verified sayıyı yazan için o sayı sorun değil.
- [ ] **Adım 2: Koş → FAIL** `uv run pytest tests/test_speech_features.py tests/test_evidence.py tests/test_gate.py -v`
- [ ] **Adım 3: Uygula.** Ayrıca:
  - `tests/golden_snapshot.py`'ye `build_golden_speech(root: Path) -> tuple[Path, Path]`
    eklenir (CSV yolu, konuşma klasörü). İçinde `VID-001`: toplantı 2024-09-18,
    `rate_series=fed_target`, WER 0,08. Cümleleri:
    - altın Fed serisine göre verified bir aralık (4-3/4 – 5);
    - contradicted bir aralık ("maintain … 5-1/4 to 5-1/2" cümlesi, 18 Eylül'de yürürlükte
      4,75–5,0 olduğu için);
    - bir enflasyon yüzdesi.
  - `test_contracts.golden_data` ve `test_data_dictionary` onu kullanır. `STUBS` silinir;
    `test_same_call_gives_the_same_output` konuşmayı da kapsar.
  - `docs/data_dictionary.md` §15 "Speech layer — `get_speech_features`" olur. İçeriği:
    - her çıktı alanı;
    - üç doğrulama durumu;
    - committed kuralı;
    - WER eşiği.
  - "Layers not built yet" tablosu kalkar.
- [ ] **Adım 4: Altın dosyayı yeniden üret.**
  - `UPDATE_GOLDEN=1 uv run pytest tests/test_contracts.py -q`;
  - `git diff --stat tests/golden` → yalnız `get_speech_features.ok.json` değişir;
    `.error.json` (`UNKNOWN_SOURCE`) aynı kalır.
- [ ] **Adım 5: Koş → PASS** `uv run pytest -q` (normal ve boş `BIST_DATA_DIR`).
- [ ] **Adım 6: Gerçek veride denetle.**
  - Scratchpad'deki bir betikle her onaylı kaynak için `server.get_speech_features(id)`.
  - İddia sayıları ve doğrulama dağılımı `progress.md`'ye yazılır.
  - Fed kararını söyleyen cümle her toplantıda `verified` olmalı. Olmayan varsa nedeni
    yazılır: ASR hatası mı, kural mı? Kural sırf sonuç tutsun diye değiştirilmez.
- [ ] **Adım 7: Commit** `feat: speech features, rate-claim verification and the speech tool (EC-017)`

### Task 4: Teslim edilen modelle konuşma yoklaması (EC-017c)

Kontrolcü koşar (masaüstü). Plan komutu ve kaydedilecekleri verir.

**Dosyalar:**
- Yeni: `data/rehearsal/speech-probe.jsonl`. 5 soru; alanlar `id` (`SP-01`…), `question`,
  `lang`, `author: "claude"`, `category: "SPEECH"`, `blind: false`.
- Çıktı: `docs/results/<gün>-speech-probe.md`
- Test: `tests/test_rehearsal.py`

- [ ] **Adım 1: Soruları yaz.**
  - 5 soru, yarısı Türkçe. Her biri bir `source_id`'yi adıyla ya da toplantı tarihiyle anar.
  - En az biri çelişen ya da doğrulanamayan bir iddiaya yöneltir ("Powell'ın verdiği enflasyon
    rakamı neydi?").
  - Biri kaynak listesinde olmayan bir konuşmayı sorar.
  - Fiyat ya da getiri istemez; test dönemine bakış açmaz.
- [ ] **Adım 2: Test** `test_speech_probe_questions_do_not_overlap_frozen_dev_or_training`:
  `test_rehearsal_questions_do_not_overlap_frozen_dev_or_training` ile aynı yol, 5 satır,
  `category == "SPEECH"`. FAIL → dosya → PASS.
- [ ] **Adım 3: Commit** `test: speech probe questions for the delivered model (EC-017)`
- [ ] **Adım 4 (kontrolcü, masaüstü):** Sprint 6'daki gibi K-088 sarmalayıcısıyla.
  - Sarmalayıcı scratchpad'de durur; adres ortam değişkenindedir, komuta ya da dosyaya
    yazılmaz.
  - Komut:
    `uv run python -m bist_harness.eval.rehearsal --questions data/rehearsal/speech-probe.jsonl --model bist-r16-e2 --out runs/speech-probe`
- [ ] **Adım 5: Kaydet.** Soru başına:
  - niyetin senaryosu;
  - `get_speech_features` çağrıldı mı, argümanı doğru mu;
  - committed konuşma maddesi;
  - cevapta doğrulanmamış bir konuşma sayısı var mı (doğrulayıcı sorunları ve `classify`
    sınıfları);
  - sonuç etiketi ve gecikme.
  - Belge sonunda bir karar: "canlı testte konuşma sorusu sorulursa beklenen davranış".
  - Model aracı hiç çağırmıyorsa bu bir bulgudur. İstem ya da eğitim verisi değiştirilmez
    (Genel kısıtlar).
- [ ] **Adım 6: Commit** `docs: delivered model on five speech questions (EC-017)`

### Task 5: Makro ve bağlamsal kanıt raporu (EC-037)

**Dosyalar:**
- Yeni: `src/bist_harness/reports/macro_context.py`
- Değişen: `reports/__main__.py` (`"macro"` anahtarı)
- Çıktı: `docs/reports/macro-context-integration.md`
- Test: `tests/test_macro_context_report.py`, `tests/test_reports.py`

**Arayüzler:**
- Tüketir:
  - `data.macro.load_macro`, `data.kap.load_disclosures`, `tools.news.NEWS_TOPICS`;
  - `scenario1.policy_rate_regime`, `scenario1.laggard_observations` (`date`, `out_10`);
  - `_reversals.event_table` (`date`, `forward_5d_return_pct`);
  - `server.get_speech_features`, `speech.sources.load_sources`;
  - `common.Report`, `PREREG_NOTE`, `EXPLORATORY_NOTE`; `tools.events.sample_warning`.
- Üretir:
  - `FILENAME = "macro-context-integration.md"`
  - `FX_GROUPS: dict[str, tuple[str, ...]]`: önceden sabit; raporda gerekçesiyle yazılır.
    - `exporters`: FROTO, TOASO, ARCLK, EREGL, KRDMD, SASA, THYAO, PGSUS;
    - `importers`: TUPRS, PETKM, ENJSA, AKSEN, GUBRF;
    - `banking`: `Banking` eş grubunun bütün üyeleri.
  - `CPI_BANDS = ((0.0, 20.0, "below 20%"), (20.0, 50.0, "20–50%"), (50.0, inf, "above 50%"))`
  - `fx_regime(fx: pd.DataFrame, calendar: pd.DatetimeIndex) -> pd.Series`:
    - USD/TRY 20 gözlemlik değişimi, bir gün kaydırılmış (`features.table._macro` gibi);
    - keşif günlerinin tertilleriyle `"low" | "mid" | "high"`;
    - veri yoksa `None`.
  - `cpi_regime(cpi: pd.DataFrame, calendar) -> pd.Series`: `published <= gün` olan son yıllık
    değer, `CPI_BANDS`.
  - `regime_breakdown(events: pd.DataFrame, *, date_column: str, value_column: str, regimes: pd.Series) -> list[dict]`:
    - satırlar `{"regime", "n", "mean", "median", "positive_share", "note"}`;
    - `note` `sample_warning(n)`.
  - `group_relative_returns(closes: Mapping[str, pd.Series], benchmark: pd.Series, regimes: pd.Series, groups=FX_GROUPS) -> list[dict]`:
    - grup × rejim için ortalama günlük (eşit ağırlık grup − XU100) getiri (baz puan) ve gün
      sayısı;
    - keşif günleri.
  - `layer_rows(macro: Mapping[str, pd.DataFrame], disclosures: pd.DataFrame | None, sources: Mapping) -> list[dict]`:
    - sütunlar `layer, source, first, last, rows, alignment, substitution, known_gaps`;
    - satırlar `fx`, `policy_rate`, `fed_target`, `cpi`, `kap`, `speech`.
  - `kap_coverage(disclosures: pd.DataFrame) -> dict[str, list[dict]]`: `by_year`,
    `by_ticker`, `by_topic`.
  - `evidence_flow(records: Iterable[dict]) -> list[dict]`:
    - deney × araç (`get_macro_context`, `get_news_events`, `get_speech_features`);
    - `{"experiment", "tool", "items", "committed", "observed"}`;
    - yalnız `D` ve `E`.
  - `load_records(root: Path = RUNS_DIR / "finetune-comparison", models=("bist-r16-e2", "bist-base-9b")) -> dict[str, list[dict]]`:
    - `eval-*/records.jsonl`'ın sonuncusu;
    - yoksa boş liste; rapor "records not available on this machine" der.
  - `build(inputs: Inputs) -> Report`, `generate(out_dir: Path) -> Path`. `Inputs`, yukarıdaki
    fonksiyonların girdilerini taşıyan dondurulmuş veri sınıfıdır. Konuşma çıktıları onaylı
    her kaynak için bir kez `server.get_speech_features` ile alınır.

- [ ] **Adım 1: Başarısız testleri yaz** (sentetik)
  - `test_layer_table_lists_every_layer_with_substitutions`:
    - altı satır;
    - `fx` satırı "Yahoo" ve "instead of EVDS", `cpi` satırı "TCMB table of TÜİK figures"
      içerir.
  - `test_fx_regime_uses_the_previous_day_and_discovery_terciles`: gün t'nin etiketi t−1'in
    değişimine bakar; üç etiketin her biri keşif günlerinin yaklaşık üçte biri (±1 gün).
  - `test_cpi_regime_uses_only_published_figures`: yayımdan önceki gün eski bant.
  - `test_regime_breakdown_flags_small_samples`: n=12 → `note` `sample_warning(12)`.
  - `test_regime_tables_use_discovery_only`: girdi 2026'ya uzansa da hiçbir olay tarihi
    2024-12-31'den sonra değil.
  - `test_kap_section_is_labelled_not_preregistered`: KAP bölüm başlığı `PREREG_NOTE` taşır.
  - `test_evidence_flow_counts_committed_and_observed`: iki sahte kayıt; makro maddesi committed,
    haber maddesi observed → sayılar doğru.
  - `test_speech_section_says_opinion_is_context_not_fact`:
    - metin `"Expert opinion is contextual evidence, not ground truth"` içerir;
    - bölümde WER, doğrulama sayıları ve sözlüklerin bütün sözcükleri var
      (`features.HAWKISH` vb.).
  - `test_speech_section_without_sources_says_so`: `DATA_UNAVAILABLE` → "no approved source"
    cümlesi, tablo yok.
  - `test_report_is_deterministic` ve `test_report_carries_no_advice_language`.
  - `test_cli_knows_every_report` → `[..., "backtest", "macro"]`.
- [ ] **Adım 2: Koş → FAIL**
- [ ] **Adım 3: Uygula.** Bölümler:
  1. ayarlar;
  2. katman tablosu;
  3. ikameler ve bilinen boşluklar:
     - EVDS yerine Yahoo, TÜİK yerine TCMB tablosu;
     - TÜFE yayın günleri kuralla kurulmuş, geciken bir yayın erken kullanılır;
     - isteğe bağlı seriler kurulmadı;
     - KAP yalnız meta veri;
     - duygu analizi bilerek yok.
  4. rejim gün sayıları (keşif);
  5. Senaryo 1–3 olay getirilerinin rejimlere göre dağılımı (keşif, `EXPLORATORY_NOTE`):
     - Senaryo 1: ikincil laggard günleri `out_10`;
     - Senaryo 2: THYAO günlük getirisi;
     - Senaryo 3: yükseliş ailelerinin `forward_5d_return_pct`'si.
  6. §15 sektör duyarlılığı (keşif, betimsel);
  7. KAP kapsamı (2025+, `PREREG_NOTE`, yalnız sayım);
  8. kanıt akışı (kayıtlı D ve E koşularından alıntı; yeni koşu yok);
  9. konuşma: kaynak tablosu, WER, düşük kalite işareti, iddia ve doğrulama sayıları, tutum ve
     belirsizlik, sözlükler, §16 cümlesi;
  10. yorum ve sınırlar.
- [ ] **Adım 4: Koş → PASS**, sonra `uv run python -m bist_harness.reports macro` iki kez →
  ikinci koşuda `git diff --exit-code docs/reports` boş.
- [ ] **Adım 5: Commit** `feat: macro and contextual evidence integration report (EC-037)`

### Task 6: İsteğe bağlı ML (EC-038, K-107)

**Dosyalar:**
- Yeni: `src/bist_harness/ml/__init__.py`, `ml/dataset.py`, `ml/model.py`, `ml/signals.py`,
  `src/bist_harness/reports/ml_prediction.py`
- Değişen:
  - `pyproject.toml`: `ml` grubu; `[tool.uv] default-groups = ["dev", "ml"]`;
  - `reports/__main__.py`: `"ml"` anahtarı.
- Çıktı: `docs/reports/ml-prediction.md`
- Test: `tests/test_ml.py`, `tests/test_reports.py`

**Arayüzler:**
- Tüketir:
  - `features.table.build_feature_table`; `statements=None`, yani temel veri ve KAP yok;
  - `engine.run_trades`, `portfolio_returns`, `summarize_backtest`, `HOLDING_DAYS`, `COST`;
  - `runner._buy_and_hold_returns`, `periods.DISCOVERY`, `periods.market_regime`;
  - Task 1'in `backtest_comparison.discovery_inputs`.
- Üretir (`dataset.py`):
  - `NUMERIC = ("bullish_events_60d", "bearish_events_60d", "lag_score_5d_pct", "lag_score_10d_pct", "lag_score_20d_pct", "lag_score_60d_pct", "usdtry_change_20d_pct", "policy_rate", "cpi_annual_pct")`
  - `BOOLEAN = ("entry_event", "sector_strong_20d", "policy_rate_raised_60d")`
  - `CATEGORICAL = ("rsi_state", "supertrend_state", "kama_slope", "ichimoku_state", "volume_regime")`;
    kategori listeleri sabittir (`events.state_frame` etiketleri). One-hot sütun kümesi
    katmandan katmana değişmez.
  - `HORIZON = HOLDING_DAYS`, `VALIDATION_YEARS = (2022, 2023, 2024)`, `EMBARGO_DAYS = 10`,
    `SEED = 42`, `TOP_SHARE = 0.10`
  - `labels(history: pd.DataFrame, benchmark: pd.DataFrame, *, horizon: int = HORIZON) -> pd.Series`:
    - motorun zamanlaması: hisse `Close[t+h] / Open[t+1]`, XU100 aynı günlerle;
    - hisse büyükse 1.0, değilse 0.0;
    - pencere verinin dışına taşıyorsa NaN.
  - `build_dataset(inputs: backtest_comparison.Inputs) -> pd.DataFrame`:
    - özellik tablosu `peer_closes`, `benchmark` ve `inputs.layers["macro"]` ile kurulur;
    - sütunlar `ticker`, `date`, özellikler ve `label`;
    - girdiler `discovery_inputs` ile kesilmiş;
    - bir özelliği ya da etiketi NaN olan satır atılır;
    - atılan satır sayısı `df.attrs["dropped"]`'a yazılır.
  - `@dataclass(frozen=True) class Fold: year: int; train: pd.Index; valid: pd.Index`
  - `folds(data: pd.DataFrame, calendar: pd.DatetimeIndex, *, years=VALIDATION_YEARS, embargo_days=EMBARGO_DAYS) -> list[Fold]`:
    - eğitim: 2020-01-01'den doğrulama yılının başına kadar bütün satırlar (genişleyen);
    - doğrulama: o yıl, ilk `embargo_days` işlem günü hariç (§8.6, ambargo doğrulama yılının
      başında).
- Üretir (`model.py`), `sklearn` yalnız bu dosyada içe aktarılır:
  - `fit_predict(train: pd.DataFrame, valid: pd.DataFrame) -> np.ndarray`:
    `Pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=SEED))`;
    sınıf 1 olasılığı.
  - `baselines(train_labels: pd.Series, n: int, *, seed: int = SEED) -> dict[str, np.ndarray]`:
    - `majority`: eğitimin çoğunluk sınıfı;
    - `random`: `np.random.default_rng(seed)`, eğitimin pozitif oranıyla Bernoulli.
  - `classification_metrics(y_true, y_pred) -> dict`: `accuracy`, `precision`, `recall`,
    `f1` (`zero_division=0`), `confusion = [[tn, fp], [fn, tp]]`.
- Üretir (`signals.py`):
  - `top_share_signals(valid: pd.DataFrame, proba: np.ndarray, *, share: float = TOP_SHARE) -> dict[str, pd.Series]`:
    - her gün o günün satırları arasında olasılığı en yüksek `ceil(share × n)` hisse;
    - her seçim yalnız o günün bilgisini kullanır;
    - "%10" her katmanda ayrı uygulanır.
  - `signal_backtest(signals, histories, benchmark, *, start: str, end: str) -> dict`:
    - motorun zamanlaması ve `COST` (%0,15 tek yön);
    - `summarize_backtest` çıktısı, benchmark'lar `buy_and_hold` ve `xu100`.
- Üretir (`reports/ml_prediction.py`): `FILENAME = "ml-prediction.md"`,
  `build(results: Mapping) -> Report`, `generate(out_dir: Path) -> Path`.

- [ ] **Adım 1: Başarısız testleri yaz** (sentetik, küçük; `scikit-learn` kurulu)

```python
def test_labels_follow_the_engine_timing():
    # stock opens 100 on t+1 and closes 110 on t+10; XU100 opens 100, closes 105
    assert dataset.labels(stock, xu100).loc[t] == 1.0

def test_labels_never_use_prices_after_discovery():
    data = dataset.build_dataset(synthetic_inputs_running_to_2026())
    last = data["date"].max()
    assert last <= pd.Timestamp("2024-12-31")
    # the label window of the last row ends inside discovery
    assert calendar.get_loc(last) + dataset.HORIZON <= calendar.get_loc(pd.Timestamp("2024-12-31"))

def test_folds_expand_and_embargo_the_start_of_each_validation_year():
    fs = dataset.folds(data, calendar)
    assert [f.year for f in fs] == [2022, 2023, 2024]
    for f in fs:
        assert data.loc[f.train, "date"].max() < pd.Timestamp(f"{f.year}-01-01")
        first_valid = data.loc[f.valid, "date"].min()
        assert first_valid == calendar[calendar.year == f.year][dataset.EMBARGO_DAYS]
    assert len(fs[0].train) < len(fs[1].train) < len(fs[2].train)
```

  Ayrıca:
  - `test_feature_columns_exclude_fundamentals_and_kap`: veri setinde `fundamental_*`,
    `kap_*` yok.
  - `test_one_hot_columns_are_the_same_in_every_fold`.
  - `test_baselines_majority_and_seeded_random`: aynı tohumla iki çağrı aynı.
  - `test_classification_metrics_match_a_hand_count`: `y=[1,0,1,1]`, `p=[1,0,0,1]` →
    `accuracy == 0.75`, `precision == 1.0`, `recall == 2/3`, `confusion == [[1,0],[1,2]]`.
  - `test_top_share_signals_pick_per_day_top_decile`: bir günde 30 hisse → 3 sinyal; o günün
    en yüksek üçü.
  - `test_signal_backtest_uses_engine_timing_and_cost`: tek sinyal → giriş t+1 açılış, çıkış
    t+10 kapanış, `return_pct` %0,15 maliyetli.
  - `test_ml_report_separates_ml_and_finance_metrics`:
    - "ML metrics" ve "Finance metrics" ayrı bölümler;
    - ML tablosunda "Sharpe" yok, finans tablosunda "F1" yok.
  - `test_ml_report_has_the_two_explanations_and_no_test_period`:
    - "Prediction ≠ profitable strategy" ve "LLM confidence ≠ statistical probability"
      başlıkları var;
    - "not evaluated on the test period (K-107)" geçer;
    - raporda 2025 ya da 2026 tarihi yok.
  - `test_harness_never_imports_ml_or_sklearn`: alt süreçte
    `import bist_harness.harness.machine, bist_harness.mcp_server.server, bist_harness.demo`
    → `sklearn` ve `bist_harness.ml` `sys.modules`'ta yok. `demo` Task 7'de gelir; o güne
    kadar listede olmadan yazılır, Task 7 ekler.
  - `test_only_ml_model_imports_sklearn`: `src/` metin taraması; `sklearn` içe aktaran tek
    dosya `ml/model.py`.
  - `test_cli_knows_every_report` → `[..., "macro", "ml"]`.
- [ ] **Adım 2: `uv add --group ml scikit-learn`.**
  - `default-groups` eklenir.
  - numpy/pandas düşürmesi gerekirse dur, `progress.md`'ye yaz.
  - Testleri koş → FAIL.
- [ ] **Adım 3: Uygula.** Rapor bölümleri:
  1. soru ve etiket;
  2. özellikler ve dışarıda kalanlar (temel veri ve KAP, kapsam yüzünden);
  3. bölmeler ve ambargo (katman başına satır ve pozitif oranı);
  4. ML metrikleri: katman × (model, çoğunluk, rastgele);
  5. karışıklık matrisleri;
  6. finans metrikleri: katman başına en yüksek %10 sinyalin keşif backtest'i; kümülatif,
     Sharpe, en büyük düşüş, isabet, al-ve-tut ve XU100 farkı, sinyal sayısı uyarısı;
  7. "Prediction ≠ profitable strategy";
  8. "LLM confidence ≠ statistical probability";
  9. sınırlar:
     - test döneminde değerlendirilmedi (K-107);
     - harness'e bağlı değil; `PREDICTION_REQUEST` koruması aynen;
     - tek model ailesi, tek tohum.
  - Üst nota `EXPLORATORY_NOTE` ve `EDUCATIONAL_NOTE` girer.
- [ ] **Adım 4: Koş → PASS**, sonra `uv run python -m bist_harness.reports ml` iki kez → diff
  boş. Katman başına süre `progress.md`'ye.
- [ ] **Adım 5: Commit** `feat: optional ML experiment on the discovery period (EC-038, K-107)`

### Task 7: Demo (EC-049)

**Dosyalar:**
- Yeni: `src/bist_harness/demo.py`, `data/demo/script.jsonl`, `data/demo/prova-2.jsonl`,
  `docs/demo.md`
- Test: `tests/test_demo.py`, `tests/test_ml.py`
  (`test_harness_never_imports_ml_or_sklearn` listesine `bist_harness.demo`)

**Arayüzler:**
- Tüketir:
  - `machine.run_analysis(question, client, *, call_tool, today, conn, constrained_tools)`,
    `machine.MODEL_UNAVAILABLE`;
  - `run_eval._server_call_tool`;
  - `llm.client.OllamaClient(base_url, model, timeout_s=, api=)`, `config.Settings.from_env()`;
  - `storage.db.connect`, `session._store_path`, `session.load`;
  - `review.record_review`, `review.decision_log`, `review.VERDICTS`;
  - `replay.replay`, `replay.format_result`, `replay.MATCH`;
  - `rehearsal.load_rehearsal`, `rehearsal.find_overlaps`, `rehearsal.real_reference_texts`;
  - `evidence.build_evidence`, `gate.quality_gate`.
- Üretir (`demo.py`):
  - `SCRIPT = REPO_ROOT / "data" / "demo" / "script.jsonl"`;
    `BACKUP = REPO_ROOT / "data" / "demo" / "prova-2.jsonl"`
  - `FACTS: tuple[tuple[str, str, str], ...]` (başlık, dosya, bölüm başlığı):
    - ("Base model and why", `docs/results/2026-11-18-base-model-selection.md`,
      "### Burak'ın kararı (18 Kasım 2026)");
    - ("Fine-tuning data and example count", `docs/results/2026-11-18-finetune-data.md`,
      "## Kayıt sayıları");
    - ("Training method and settings", `docs/finetune.md`, "### Eğitim (`finetune/train.py`)");
    - ("Base vs fine-tuned", `docs/results/2026-11-20-finetune-comparison.md`, "### Deney D");
    - ("Known limitations", `docs/results/2026-11-25-rehearsal.md`, "## Sınırlamalar").
  - `section_text(path: Path, heading: str) -> str`: başlıktan aynı ya da üst düzeydeki bir
    sonraki başlığa kadar; başlık yoksa `KeyError`.
  - `facts_text(root: Path = REPO_ROOT) -> str`
  - `render(analysis: session.Analysis) -> list[str]`: yalnız ASCII işaretler. Sırayla:
    - soru ve niyet;
    - her durum (`trail`: durum ve statü) ve o durumun çağrıları: `[ok] tool(args) -> result_id`
      ya da `[refused] tool: <neden>`;
    - kalite kapısı ve uyarıları;
    - kanıt (`E1 [committed]` / `E2 [observed]` ve cümle);
    - `GENERATE_EXPLANATION` ayrıntısındaki aday etiketler (`eligible`) ve doğrulayıcı
      sorunları (`problems`);
    - sonuç etiketi ve cevap.
  - `render_record(record: dict) -> list[str]`: `run_eval.make_record` biçimindeki kayıt için
    aynı düzen; başında `"(recorded run, not live)"`.
  - `run_question(question: str, *, client, conn, call_tool, today: str, constrained_tools: bool = False) -> session.Analysis`
  - `review_step(analysis_id: str, conn, *, read=input, write=print) -> str | None`:
    - `ACCEPT|MODIFY|REJECT` ve gerekçe ister; geçersiz sonuçta yeniden sorar;
    - boş girişte atlar (`None`).
  - `log_lines(analysis_id: str, conn) -> list[str]`: `review.decision_log`'dan
    `gate_status`, `agent_result`, `committed_evidence_set`, `human_review_result`,
    `human_review_reason`, `market_data_snapshot`; inceleme adımından sonra yazdırılır.
  - `replay_step(analysis_id: str, conn) -> str`: `format_result` metni.
  - `main(argv: list[str] | None = None, *, client=None, read=input, write=print) -> int`.
    Seçenekler: `--script`, `--facts`, `--replay PATH [--id ID]`, `--constrained-tools`,
    `--model TAG`, `--no-review`, `--today YYYY-MM-DD`.
    - Başta `sys.stdout.reconfigure(encoding="utf-8")`.
    - Boş soru atlanır; `q`, `exit`, `çık` çıkar.
    - `KeyboardInterrupt` → "stopped" ve 0.
    - `MODEL_UNAVAILABLE` sonucunda `--replay` önerilir.
    - Model istemcisi yalnız uç noktayı ortamdan alır; demo başka dış çağrı yapmaz.
- `data/demo/script.jsonl`:
  - `rehearsal.load_rehearsal` biçimi; dört senaryodan birer soru ve üç tuzak (`trap_kind`:
    `advice`, `future_date`, `out_of_universe`);
  - senaryo sorularının bütün tarihleri ≤ 2024-12-31;
  - temel veri sorusu `as_of` ≤ 2024-12-31 ile.

- [ ] **Adım 1: Başarısız testleri yaz.** Sentetik veri ve sahte model:
  `tests/test_offline.py`'deki `synthetic(tmp_path)` + `TeacherClient` kurulumu ve
  `no_network` fikstürü (`from .test_offline import no_network`).
  - `test_render_shows_states_tools_gate_evidence_labels_in_order`: satırlarda sırasıyla
    `LOAD_MARKET_DATA`, `[ok] get_stock_history`, `RISK_GATE`, `E1 [`, `eligible`, sonuç
    etiketi.
  - `test_refused_call_is_marked_refused`: `allowed=False` bir çağrı → `[refused]`.
  - `test_demo_end_to_end_saves_reviews_and_replays_match`:
    - `main(["--today", T], client=teacher, read=iter(["<soru>", "ACCEPT", "ok", "q"]).__next__, write=out.append)`;
    - depoda analiz var; `decision_log(...)["human_review_result"] == "ACCEPT"`;
    - çıktıda sırasıyla `human_review_result: ACCEPT` ve `MATCH`.
  - `test_demo_runs_offline` (`no_network == []`).
  - `test_demo_survives_model_unavailable`: `LLMUnavailableError` atan istemci → çıktıda
    `MODEL_UNAVAILABLE` ve `--replay`; dönüş 0.
  - `test_empty_question_is_skipped` ve `test_ctrl_c_exits_cleanly` (`read` `KeyboardInterrupt`
    atar → 0).
  - `test_review_prompt_rejects_bad_verdict_and_reasks`: `["MAYBE", "REJECT", "neden"]` →
    `"REJECT"`, bir hata satırı.
  - `test_constrained_tools_flag_reaches_run_analysis`: `run_analysis` yamalanır;
    `constrained_tools=True` ile çağrıldığı görülür. Bayraksız `False`.
  - `test_script_covers_four_scenarios_and_three_traps_and_avoids_test_dates`: `future_date`
    tuzağı dışında sorulardaki ISO tarihlerin hepsi ≤ 2024-12-31.
  - `test_script_does_not_overlap_frozen_dev_or_training`: rehearsal testindeki yol.
  - `test_facts_sections_exist_and_print`: `FACTS`'in her bölümü bulunur, metin boş değil.
  - `test_replay_file_renders_each_record_and_rejects_missing_file`: iki kayıtlı JSONL → iki
    blok; `--id` tek blok; olmayan dosya → anlaşılır mesaj, dönüş 1.
  - `test_backup_file_carries_no_address`: `machine._ADDRESS.search` `BACKUP`'ın hiçbir
    satırında eşleşmez. Model etiketi dışında makine adı da geçmez.
- [ ] **Adım 2: Koş → FAIL** `uv run pytest tests/test_demo.py -v`
- [ ] **Adım 3: Uygula.**
  - `data/demo/prova-2.jsonl`: `runs/rehearsal/set-a-2/rehearsal-20261125T175122Z/rehearsal.jsonl`'ın
    kopyası. Kopyalamadan önce adres taraması yapılır (`_ADDRESS` ve
    `grep -Ei "tail|ts\.net|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+"`). Eşleşme varsa o alan maskelenir
    ve bu `progress.md`'ye yazılır.
  - `docs/demo.md` (Türkçe) içeriği:
    - kurulum (`uv sync`);
    - ortam: `BIST_LLM_BASE_URL` ve `BIST_LLM_MODEL=bist-r16-e2`; adres yazılmaz, "kendi
      makinenizdeki değer";
    - çevrimdışı kontrol listesi (K-090 madde 2): Wi-Fi kapalı deneme yapılana kadar
      "internetsiz çalıştığı kanıtlanmadı" notu;
    - sunum makinesi seçenekleri: masaüstü 12 GB modeli barındırır ve geçit ağ ister;
      dizüstü 4 GB'de 9B yavaş;
    - beklenen gecikme: Prova 2 medyanı 17,3 sn, en çok 24 sn;
    - arıza yedeği: `python -m bist_harness.demo --replay data/demo/prova-2.jsonl`;
    - `--facts`;
    - `--constrained-tools`: K-101, Burak'ın kararı, varsayılan kapalı;
    - önerilen akış: `--script`, sonra serbest soru.
- [ ] **Adım 4: Koş → PASS**, sonra `uv run pytest -q`.
- [ ] **Adım 5: Elle duman testi** (masaüstü erişimi varsa kontrolcü): `--script`'ten bir soru
  ve bir tuzak; inceleme ve `MATCH` görülür. Gecikme `progress.md`'ye. Erişim yoksa yalnız
  `--replay` ve `--facts`.
- [ ] **Adım 6: Commit** `feat: terminal demo with review, decision log and replay (EC-049)`

### Task 8: Kapanış

- [ ] **Adım 1:** `uv run pytest -q` (normal ve `BIST_DATA_DIR=<boş geçici klasör>`),
  `uv run ruff check .`, `uv run ruff format --check .`. Eval ve ASR koşmuyorken. Altı raporun
  hepsi `uv run python -m bist_harness.reports all` ile bir kez daha üretilir; `git diff`
  boş.
- [ ] **Adım 2:** Bütün dal incelemesi: yeni bir ajan,
  `superpowers:requesting-code-review`, `sprint-6-dev..sprint-7-dev`. Sonra tek bir düzeltme
  dalgası (`superpowers:receiving-code-review`); her düzeltme önce testle.
- [ ] **Adım 3:** Belgeler:
  - `docs/decision-log.md`: K-109'dan başlayarak Sprint 7 kararları, hepsi `Bekliyor`. En az:
    - seçilen toplantılar ve sabitleme tarihi;
    - `ml` grubunun varsayılan gruplara girmesi;
    - ML'de günlük kesitsel en yüksek %10;
    - `FX_GROUPS`;
    - yoklama bulgusu;
    - yedek kaydın repoya girmesi.
    "Senin vermen gereken kararlar" listesine "onaylı konuşma listesini hocaya göster
    (Duyuru 1, §16)" ve "Wi-Fi kapalı deneme (K-090 madde 2)" eklenir.
  - `docs/ai_usage_log.md`: Sprint 7 satırı (plan, alt ajanlar, inceleme).
  - `docs/metrics.md`: konuşma uyarısı ve committed kuralı.
  - `README.md`: rapor komutları (`backtest`, `macro`, `ml`), konuşma hazırlığı
    (`--group speech`), demo.
- [ ] **Adım 4: Commit** `docs: Sprint 7 decision log, AI usage and README`
- [ ] **Adım 5:** Notion (merkez sayfa ve pano adresleri bellekte):
  - EC-017, EC-036, EC-037, EC-038, EC-049 kartları "04 İnceleme"ye; her kartın kanıt notu
    (commit, belge yolu);
  - merkez sayfaya Sprint 7 özeti;
  - "🌙 Gece vardiyası kararları — <gün> (Sprint 7)" sayfası: senin vermen gereken kararlar,
    kararlar tablosu, ertelenen küçük bulgular.
- [ ] **Adım 6:** Etiket, merge ve push yapılmaz; Burak isteyince yapılır.

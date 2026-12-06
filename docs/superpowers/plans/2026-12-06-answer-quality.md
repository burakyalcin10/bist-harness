# Cevap kalitesi — uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Yargı alt sorularına model tarafından yazılmış hüküm, `window_stats`'a eksik ölçüler,
planlı yol turlarında dört düzeltme; her biri pratik setlerinde ölçülüp kalır ya da geri alınır.

**Architecture:**
- Yargı turu `planned_explain._turn`'ün bir varyantı olur: yargıya özel istem, ve "B" varyantında
  `verdict` / `reasons` alanlı JSON şeması.
- Araç çıktıları `analytics.window_stats` ile `planned_evidence`'ın cümlelerinde genişler; şema
  metni değişmez.
- Planlı turlardaki değişiklikler `planned.py`'de kalır.
- Ölçüm, değişen soruları sabitlenmiş (pinned) bir worktree'de yeniden koşar. Değişmeyen sorular
  önceki kayıttan taşınır.

**Tech Stack:** Python 3.12, uv, pytest, ruff; Ollama üzerinden `bist-r16-e2` (5070'li makine).

**Spec:** `docs/superpowers/specs/2026-12-06-answer-quality-design.md`

## Global Constraints

- Çalışma yeri `C:\Users\burak\Projects\bist-harness\.worktrees\sprint-10`, dal `sprint-10-dev`.
  Push, merge ve etiket yalnız Burak isteyince.
- Hüküm her zaman modelin cümlesidir; harness hüküm yazmaz (modelsiz cevap yolu yok).
- Doğrulayıcı (`validator.validate_explanation`) değişmez.
- G-35 ve G-36 araç çağıran turların istemine ve şemalarına dokunmaz: `planned_state_prompt`,
  `_turn_text`, `planned_schemas` metinleri bayt bayt aynı kalır.
- Set 8 (`eval/plan_first/heldout8.md`) yalnız Task 10'da bir kez koşulur. Ayarlama yalnız set 1–4
  ile yapılır. Set 7 yalnız teşhis içindir.
- Soru metni kaynak koda ya da testlere girmez; testler yapay cümleler kullanır.
- TDD; `git add` açık yollarla. Commit sonu:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Uzak adres, tailnet adı ve IP hiçbir dosyaya yazılmaz; `.env` commit'lenmez.
- Her görev sonunda: `uv run pytest -q` ve `uv run ruff check .` temiz; `uv run ruff format`
  yalnız değişen dosyalara.

## Ölçüm yordamı (M)

Görevler "M(adım, seçici)" diye çağırır. `adım` örneğin `g35`; `önceki` bir önceki kalan adımın
klasörü (ilk adımda `base`).

1. Commit'i sabitle:
   ```bash
   cd /c/Users/burak/Projects/bist-harness
   SHA=$(git -C .worktrees/sprint-10 rev-parse --short HEAD)
   git worktree add --detach .worktrees/pin-$SHA $SHA
   cp .worktrees/sprint-10/.env .worktrees/pin-$SHA/.env
   (cd .worktrees/pin-$SHA && uv sync -q)
   ```
2. Etkilenen soruları seç, set başına:
   ```bash
   uv run python scripts/plan_first_select.py <seçici> runs/sprint10/<önceki>/heldoutN.jsonl
   ```
   Çıktı boşluklu bir kimlik listesidir (`H01 H05 …`).
3. Seçilenleri pinned worktree'de koş (5070'li makine açık olmalı; arka planda):
   ```bash
   uv run python scripts/plan_first_eval.py eval/plan_first/heldoutN.md --path planned \
     --only <ids> --out <sprint-10>/runs/sprint10/<adım>/heldoutN_new.jsonl
   ```
4. Birleştir, puanla, yargıları say:
   ```bash
   uv run python scripts/plan_first_merge.py runs/sprint10/<önceki>/heldoutN.jsonl \
     runs/sprint10/<adım>/heldoutN_new.jsonl --out runs/sprint10/<adım>/heldoutN.jsonl
   uv run python scripts/plan_first_score.py runs/sprint10/<adım>/heldoutN.jsonl \
     eval/plan_first/heldoutN_reference.json --out runs/sprint10/<adım>/heldoutN_score.md
   uv run python scripts/plan_first_judgements.py runs/sprint10/<adım>/heldout*.jsonl
   ```
5. Kabul kuralı (spec "Ölçüm"):
   - hedef ölçüsü iyileşir;
   - set 1–4 toplam sayı eşleşmesi önceki adımdan düşük değil; düşüş varsa soru soru açıklanır
     ve Burak'a sorulur;
   - yeni ret ya da yedek metin yok.

   Sağlanmazsa `git revert`; adım "geri alındı" diye kaydedilir ve sonraki adımın `önceki`si
   değişmez.
6. Sonucu `docs/results/2026-12-06-answer-quality.md`'ye bir bölüm olarak yaz:
   - adım, commit, koşulan kimlikler, set başına puan, hüküm oranı, ret ve yedek sayısı;
   - karar (kaldı / geri alındı).

   Karar günlüğünün K-179 satırının altına ilgili G kararını ekle.
7. Pinned worktree'yi kaldır: `git worktree remove .worktrees/pin-$SHA`.

## Review Focus

- **Boş hüküm.** `verdict` alanı boş ya da yalnız boşlukla dönen bir cevap hüküm sayılmamalı,
  ikinci denemeye gitmeli. (Task 2: `test_an_empty_verdict_is_not_a_reply`)
- **Hüküm bir kanıt satırını aynen tekrarlıyorsa** paragraf "okuma yok" notuyla bitmeli, hüküm
  sayılmamalı. (Task 4: `test_a_verdict_that_restates_a_shown_line_counts_as_copied`)
- **Uyarı satırı iki kez çıkmamalı.** Model uyarı satırını `reasons`'ın içine kendisi yazmışsa
  satır yine bir kez çıkmalı. (Task 2: `test_the_disclaimer_appears_once`)
- **`window_stats` tek günlük dönem ya da hiç dönmeyen düşüş.** Volatilite ve dönüş tarihi
  `None` olmalı; JSON'da `NaN` olmamalı. (Task 5: `test_one_day_period_has_no_volatility`,
  `test_a_drawdown_that_never_recovers_has_no_recovery_date`)
- **Takvim veri sonunu aşıyorsa.** Veri sonundan sonraki işlem günü yazılmamalı.
  (Task 6: `test_calendar_offsets_stop_at_the_data_end`)

---

### Task 1: Ölçüm araçları (seçici, birleştirme, yargı sayacı) ve taban

**Files:**
- Create: `scripts/plan_first_select.py`, `scripts/plan_first_merge.py`,
  `scripts/plan_first_judgements.py`
- Test: `tests/test_plan_first_tools.py`

**Interfaces:**
- Produces:
  - `select_ids(records: list[dict], selector: str) -> list[str]`, seçiciler:
    - `judgement`: planında JUDGEMENT alt sorusu olan;
    - `window`: izin verilmiş bir model `window_stats` çağrısı olan;
    - `ranges`: iki koşulu birlikte sağlayan:
      - `model_calls`'ta `tool == "window_stats"` olan ve `arguments["measures"]`'ı
        `RISE_FROM_LOW`, `FALL_FROM_HIGH`, `MAX_DRAWDOWN`, `BEST_WINDOW` ya da `WORST_WINDOW`
        içeren bir çağrı var (izin verilmiş çağrılar `model_calls`'ta, reddedilenler
        `rejected`'ta);
      - planda JUDGEMENT olmayan en az iki alt soru var;
    - `extremes`: planında EXTREMES alt sorusu olan;
    - `shared`: `RUN_PATTERN_AND_REVERSAL_ANALYSIS` ya da `RUN_BACKTEST` iz kaydında bir çağrısı
      iki ya da daha çok alt soruya bağlı olan;
    - `pattern`: planında EVENTS, PATTERN, LABEL ya da EXTREMES alt sorusu olan.
  - `merge(base: list[dict], new: list[dict]) -> list[dict]`: aynı `id`'de `new` kazanır; sıra
    `base`'in sırası; `base`'de olmayan yeni kimlik sona eklenir.
  - `judgement_counts(records: list[dict]) -> dict`: anahtarlar `subs`, `verdicts`, `copied`,
    `not_computed`, `fallback`. Bir yargı paragrafı şu metinlerden birini taşıyorsa hüküm
    sayılmaz:
    - `JUDGEMENT_COPIED` (kalıbın `{sub}` öncesi kısmı);
    - `NOT_COMPUTED`;
    - `FALLBACK_HEAD`;
    - `SAME_AS`.

    Paragraflar `^S\d+: ` başlıklarıyla bölünür; son paragraf `LABEL_HEADING` öncesinde biter.
  - `run_counts(records: list[dict]) -> dict`: kabul kuralının "yeni ret ya da yedek metin yok"
    koşulu için. Anahtarlar:
    - `rejected`: `len(record["rejected"])` toplamı;
    - `fallback_records`: `record["fallback"]` doğru olanlar;
    - `fallback_paragraphs`: `FALLBACK_HEAD` ile başlayan paragraflar;
    - `no_call`: trail'deki `no_call` listelerinin uzunlukları toplamı.

    `plan_first_judgements.py` iki sözlüğü dosya başına bir satırda yazar.

- [ ] **Step 1: Write the failing tests** (yapay kayıtlarla; soru metni yok)

```python
def test_select_judgement_and_extremes():
    recs = [_rec("A01", kinds=["RETURN", "JUDGEMENT"]), _rec("A02", kinds=["EXTREMES"])]
    assert select_ids(recs, "judgement") == ["A01"]
    assert select_ids(recs, "extremes") == ["A02"]

def test_select_shared_only_in_condition_states():
    rec = _rec("A03", kinds=["EVENTS", "EVENTS"], trail=[
        {"state": "CALCULATE_TECHNICALS", "status": "RAN", "subquestion_calls": {"S1": [4], "S2": [4]}},
        {"state": "RUN_PATTERN_AND_REVERSAL_ANALYSIS", "status": "RAN", "subquestion_calls": {"S1": [5], "S2": [6]}}])
    assert select_ids([rec], "shared") == []

def test_merge_keeps_base_order_and_takes_new_records():
    assert [r["v"] for r in merge([{"id": "A", "v": 1}, {"id": "B", "v": 1}], [{"id": "B", "v": 2}])] == [1, 2]

def test_judgement_counts_tell_verdicts_from_copies():
    answer = ("S1: Kanıt [E1].\n\nS2: Hayır, aynı çalışmadı [E1].\n\nS3: "
              + px.JUDGEMENT_COPIED["tr"].format(sub="S1") + "\n\n" + px.LABEL_HEADING["tr"] + ":\nx")
    rec = _rec("A04", kinds=["RETURN", "JUDGEMENT", "JUDGEMENT"], answer=answer)
    assert judgement_counts([rec]) == {"subs": 2, "verdicts": 1, "copied": 1, "not_computed": 0, "fallback": 0}

def test_run_counts_sum_rejections_and_no_calls():
    rec = _rec("A05", kinds=["RETURN"], rejected=[{"tool": "x"}, {"tool": "y"}], trail=[
        {"state": "LOAD_MARKET_DATA", "status": "RAN", "no_call": ["S1"], "subquestion_calls": {}}])
    assert run_counts([rec])["rejected"] == 2 and run_counts([rec])["no_call"] == 1

def test_select_ranges_needs_a_range_measure_and_a_later_subquestion():
    call = {"tool": "window_stats", "state": "LOAD_MARKET_DATA", "arguments": {"measures": ["MAX_DRAWDOWN"]}}
    assert select_ids([_rec("A06", kinds=["EXTREMES", "RETURN"], model_calls=[call])], "ranges") == ["A06"]
    assert select_ids([_rec("A07", kinds=["EXTREMES", "JUDGEMENT"], model_calls=[call])], "ranges") == []
```

- [ ] **Step 2: Run** `uv run pytest tests/test_plan_first_tools.py -q`. Expected: FAIL (modül yok).
- [ ] **Step 3: Implement** the three scripts.
  - Each has a `main(argv)`. CLI forms:
    - `select <selector> <records.jsonl>` prints the ids space-separated;
    - `merge <base> <new> --out <path>`;
    - `judgements <records...>` prints one line per file plus a total.
  - Reading JSONL follows `plan_first_score.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Lay down the base.**
  - Copy `.worktrees/sprint-9/runs/night-20261206/heldout{,2,3,4}_k175.jsonl` to
    `runs/sprint10/base/heldout{,2,3,4}.jsonl`.
  - Copy `.worktrees/sprint-9/runs/wsp3/heldout7_k175.jsonl` to `runs/sprint10/base/heldout7.jsonl`.
  - Score them (M step 4). Expected: set 1–4 total 443/669; set 7 98/178.
  - Run `plan_first_judgements.py` on base. Expected: set 7 `subs 10, verdicts 0`; record set 1–4.
  - Write the base section of `docs/results/2026-12-06-answer-quality.md`.
- [ ] **Step 6: Commit** scripts, test, results doc: `eval(sprint-10): select, merge and judgement counts; base (K-179)`.

### Task 2: Yargı turu varyantları (henüz bağlanmadı)

**Files:**
- Modify: `src/bist_harness/harness/planned_explain.py` (`_turn`, new helpers)
- Test: `tests/test_planned_explain.py`

**Interfaces:**
- Produces:
  - `judgement_prompt(eligible: Sequence[str], language: str, variant: str) -> str`, variant
    `"A"` ya da `"B"`. İçerik: `_sub_prompt(eligible, language)` ve ardından spec'in yargı
    kuralları. A'da kurallar `explanation` alanını anar, B'de `verdict` / `reasons` alanlarını.
  - `verdict_schema(eligible: Sequence[str]) -> dict`: `action` (seçilebilir etiketler),
    `verdict` ve `reasons`'ı zorunlu tutar.
  - `verdict_reply(content: str, language: str) -> tuple[str, str] | None`: `(action, text)`
    döndürür. `text` şöyle kurulur:
    - `verdict.strip()` + `"\n"` + `reasons.strip()`;
    - içindeki uyarı satırı `v._strip_line` ile çıkarılır;
    - sonuna `"\n" + DISCLAIMER[language]` bir kez eklenir.

    Alanlardan biri eksikse, string değilse ya da `verdict` boşsa `None` döner.
  - `_turn(..., judgement: str | None = None)`:
    - `None`: bugünkü davranış, bayt bayt aynı.
    - `"A"`: `judgement_prompt(..., "A")` ve `v.explanation_schema`. `explanation` metni de
      aynı uyarı satırı işlemini görür: içindeki satır çıkarılır, sonuna bir kez eklenir. Böylece
      denemede A ile B yalnız hüküm alanıyla ayrılır; unutulan uyarı satırı A'yı haksız yere
      ret ettirmez.
    - `"B"`: `judgement_prompt(..., "B")`, `verdict_schema`, ayrıştırma `verdict_reply` ile.
    - `None` ayrıştırma `v.NOT_JSON` problemi sayılır.
- İstem kuralları (İngilizce, mevcut istemlerin dilinde; sıra ve anlam bu, kelime seçimi serbest):
  1. Bu soru bir yargı ister. İlk cümle soruyu doğrudan cevaplar (evet/hayır, hangisi, aynı mı)
     ve dayandığı kanıtı etiketler.
  2. Ardından en fazla üç gerekçe cümlesi gelir, her biri etiketli. Kanıt satırları tek tek
     tekrarlanmaz.
  3. Yalnız geçmişten söz edilir: yükseldi, çalıştı, çalışmadı. Tavsiye ve tahmin yok.
  4. Karşılaştırmanın bir tarafının kanıtı yoksa karşılaştırmanın yapılamadığı ve neyin eksik
     olduğu söylenir.
  5. Soru bir tanımı ya da yöntemi soruyorsa cevap "Tool definition" öğelerinden verilir ve
     etiketlenir.

- [ ] **Step 1: Write the failing tests**

```python
def test_judgement_prompt_keeps_the_rules_and_asks_for_the_answer_first():
    for variant in ("A", "B"):
        text = px.judgement_prompt(["INVESTIGATE"], "tr", variant)
        assert text.startswith(px._sub_prompt(["INVESTIGATE"], "tr"))
        assert "directly" in text and "past" in text
    assert "verdict" in px.judgement_prompt(["INVESTIGATE"], "tr", "B")

def test_verdict_schema_requires_a_verdict():
    assert px.verdict_schema(["WATCH"])["required"] == ["action", "verdict", "reasons"]

def test_the_disclaimer_appears_once():
    content = json.dumps({"action": "WATCH", "verdict": "Hayır [E1].",
                          "reasons": f"Gerekçe [E2].\n{DISCLAIMER['tr']}"})
    action, text = px.verdict_reply(content, "tr")
    assert text == f"Hayır [E1].\nGerekçe [E2].\n{DISCLAIMER['tr']}"

def test_an_empty_verdict_is_not_a_reply():
    assert px.verdict_reply(json.dumps({"action": "WATCH", "verdict": " ", "reasons": "x [E1]."}), "tr") is None

def test_turn_b_sends_the_verdict_schema_and_validates_the_joined_text():
    # Script replies a B-shaped JSON citing a committed label; the turn returns the joined body
    # (disclaimer stripped) and passes response_format=verdict_schema(eligible) to chat.
    ...

def test_turn_without_judgement_is_unchanged():
    # same messages and response_format as today for judgement=None
    ...
```

- [ ] **Step 2: Run** `uv run pytest tests/test_planned_explain.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the helpers and the `judgement` parameter.
  - `Script.chat` in the tests records `kwargs`, so the response format can be asserted; extend
    the test helper the same way `test_planned_states.Script` does.
- [ ] **Step 4: Run** the whole suite. Expected: PASS; the existing explanation tests are untouched.
- [ ] **Step 5: Commit** `feat(planned): judgement turn variants A and B, not yet used (G-35)`.

### Task 3: Yargı denemesi (A ve B, aynı girdiler)

**Files:**
- Create: `scripts/judgement_probe.py`
- Test: `tests/test_judgement_probe.py` (only the pure parts: input record shape, summary row)

**Interfaces:**
- Consumes:
  - Task 1 `select_ids(records, "judgement")`;
  - Task 2 `px._turn(..., judgement=...)`, `px._judgement_labels`, `px._drop_restated`,
    `px.JUDGEMENT_COPIED`, `px.NOT_COMPUTED`.
- Produces:
  - `capture <set.md> --only <ids> --out <inputs.pkl>`:
    - runs `machine.run_analysis` (today `2026-11-28`, planned) with the name `machine` calls for
      the planned explanation patched;
    - the patch pickles `{id, question, language, scenario, evidence, groups, plan, eligible}` and
      raises a private `_Captured` that the script catches;
    - `eligible` = `eligible_actions(analysis, list(label_ev), gate)`.
  - `run <inputs.pkl> --variant base|A|B --out <jsonl>`:
    - for every JUDGEMENT sub-question it calls `px._turn` with that sub's
      `_judgement_labels`; `base` means `judgement=None`;
    - it then applies `_drop_restated`. `shown` = the sentences of every non-JUDGEMENT group's
      labels;
    - it writes `{id, sub, ask, text, problems, verdict: bool}`; `verdict` is true when the final
      text is non-empty, not copied and not `NOT_COMPUTED`;
    - it prints `variant, turns, verdicts, rejected attempts, fallbacks`.

- [ ] **Step 1: Write the failing tests** for the summary row and the `verdict` flag (pure functions `summary(rows) -> dict`, `is_verdict(text) -> bool`).
- [ ] **Step 2: Run**; expected FAIL. **Step 3: Implement.** **Step 4: Run**; expected PASS.
- [ ] **Step 5: Capture.**
  - For each of set 1–4: `--only` = `select judgement` on `runs/sprint10/base/heldoutN.jsonl`.
  - Output: `runs/sprint10/probe/inputs_heldoutN.pkl`.
  - Runs in the pinned worktree of Task 2's commit (M step 1).
- [ ] **Step 6: Run** `base`, `A`, `B` over every inputs file.
  - Expected `base`: verdicts ≈ the base counts of Task 1 (a check that the probe reproduces the
    harness).
- [ ] **Step 7: Read** every A and B judgement text against the set's reference JSON.
  - Mark each: correct, wrong, or "says not computable".
  - Pick the variant with more correct verdicts; on a tie, the one with fewer rejected attempts;
    on a further tie, B.
  - Write the table and the choice into the results doc.
- [ ] **Step 8: Commit** script, test, results doc: `eval(sprint-10): judgement probe, A vs B on set 1-4 (G-35)`.

### Task 4: Yargı turunu bağla (G-35) ve ölç

**Files:**
- Modify: `src/bist_harness/harness/planned_explain.py` (`planned_explanation`, new constant
  `JUDGEMENT_VARIANT`)
- Modify: `docs/decision-log.md` (K-179 row, G-35)
- Test: `tests/test_planned_explain.py`

**Interfaces:**
- Consumes: Task 2 `_turn(..., judgement=...)`, Task 3's choice.
- Produces: `JUDGEMENT_VARIANT: str` (`"A"` or `"B"`). `planned_explanation` passes it for
  `sub.kind == "JUDGEMENT"` only.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_judgement_turn_uses_the_judgement_variant():
    # plan (S1 RETURN, S3 JUDGEMENT); the S3 call's system prompt equals
    # px.judgement_prompt(eligible, "tr", px.JUDGEMENT_VARIANT); S1's equals px._sub_prompt(...)

def test_a_verdict_that_restates_a_shown_line_counts_as_copied():
    # the verdict and the reasons are exactly S1's evidence sentence with its label;
    # S3's paragraph is JUDGEMENT_COPIED pointing to S1
```

  Update `test_a_judgement_that_only_restates_shown_sentences_says_so` and
  `test_a_judgement_keeps_its_own_sentences_and_drops_the_copies` to reply in the chosen
  variant's shape; their assertions stay.
- [ ] **Step 2: Run**; expected FAIL. **Step 3: Implement.** **Step 4: Run** the suite; expected PASS.
- [ ] **Step 5: Commit** `feat(planned): a judgement sub-question gets a verdict turn (G-35)`.
- [ ] **Step 6: Measure** M(`g35`, `judgement`) for set 1–4, `önceki` = `base`.
  - Target: verdicts up from base, and the hand check of Task 3 holds on the full runs.
  - Non-judgement paragraphs of the re-run questions must be identical to base. Check with a
    one-off diff of the paragraphs; this checks determinism.
- [ ] **Step 7: Record** G-35 under K-179 (status "Bekliyor") and the results section; commit
  `docs: G-35 measured on set 1-4`.

### Task 5: `window_stats` çıktıları (G-36) ve ölç

**Files:**
- Modify: `src/bist_harness/tools/analytics.py` (`_stats`, `window_stats`, the `definition` text)
- Modify: `src/bist_harness/harness/planned_evidence.py` (window_stats sentences, excess key)
- Test: `tests/test_analytics.py`, `tests/test_planned_evidence.py`

**Interfaces:**
- Produces:
  - `max_drawdown` gains `recovery_date: str | None`: the first day after the trough, inside the
    period, whose close is ≥ the peak close.
  - The row gains `volatility_pct: float | None` when `MAX_DRAWDOWN` is asked. Definition: the
    sample std (ddof=1) of the period's daily close-to-close returns × √252 × 100. `None` under
    two returns.
  - Excess rows:
    - with `compare_with`: one row per (ticker, versus) for every ticker not in `compare_with`;
    - without it: today's subject-vs-others rows.
    - Row keys stay `period, ticker, versus, excess_pp`.
  - Evidence:
    - the item key becomes `excess[{period}|{ticker}|{versus}]`;
    - the drawdown sentence appends the recovery clause:
      - tr: `; zirve kapanışına {date} tarihinde döndü` /
        `; dönem sonuna kadar zirve kapanışına dönmedi`;
      - en: `; it closed back at the peak on {date}` / `; it did not close back at the peak by the
        period's end`;
    - the volatility gets its own sentence and key `{key}.volatility_pct`:
      - tr: `{t}, {label} döneminde yıllıklandırılmış volatilite {pct} (günlük kapanış
        getirilerinin standart sapması × √252).`
- The planned schema text (`planned_schemas.py`) does not change. Assert it with a test that
  compares `to_ollama_tools(("window_stats",), planned=True)` to a copy saved before the change.

- [ ] **Step 1: Write the failing tests**

```python
def test_excess_for_every_ticker_against_the_benchmark():
    out = analytics.window_stats(_frames("AAA", "BBB", "XU100"), [P], ["RETURN"], compare_with=["XU100"])
    assert {(r["ticker"], r["versus"]) for r in out["excess"]} == {("AAA", "XU100"), ("BBB", "XU100")}

def test_recovery_date_and_volatility_with_max_drawdown():
    # synthetic closes 10, 12, 9, 11, 12.5: peak 12 (day 2), trough 9, recovery day 5
    row = analytics.window_stats({"AAA": frame}, [P], ["MAX_DRAWDOWN"])["results"][0]
    assert row["max_drawdown"]["recovery_date"] == day5
    assert row["volatility_pct"] == pytest.approx(expected_from_pandas)

def test_a_drawdown_that_never_recovers_has_no_recovery_date(): ...
def test_one_day_period_has_no_volatility(): ...  # json.dumps(out, allow_nan=False) does not raise
def test_two_excess_items_against_one_benchmark_get_distinct_labels(): ...
def test_window_stats_schema_text_is_unchanged(): ...
```

- [ ] **Step 2: Run**; expected FAIL. **Step 3: Implement.** **Step 4: Run** the suite; expected PASS.
- [ ] **Step 5: Commit** `feat(tools): window_stats excess for every ticker, recovery date and volatility (G-36)`.
- [ ] **Step 6: Measure** M(`g36`, `window`), `önceki` = the last kept step.
  - Target: the numbers the base missed for these measures. Set 1–4 has no reference for them,
    so the target is "no score drop and no new rejection".
  - Set 7 is checked separately in Task 10 (X01, X09).
- [ ] **Step 7: Record** G-36; commit `docs: G-36 measured on set 1-4`.

### Task 6: Dönem bağlama ve işlem günü takvimi (G-37) ve ölç

**Files:**
- Modify: `src/bist_harness/harness/planned.py` (`planned_state_prompt`, `_turn_text`,
  `run_planned_state`, new `trading_days_after`)
- Test: `tests/test_planned_states.py`

**Interfaces:**
- Produces:
  - `CALENDAR_OFFSETS = (5, 10, 20, 30, 60)`.
  - `trading_days_after(day: str, offsets: Sequence[int] = CALENDAR_OFFSETS) -> list[tuple[int, str]]`
    reads the XU100 index dates through `snapshot.load_history(BENCHMARK)` (the active snapshot,
    as the tools read it). It omits offsets past the last date. Tests monkeypatch
    `planned.snapshot.load_history` with a synthetic frame.
  - `planned_state_prompt(state, *, today, data_end, ranges: bool = False)`. With `ranges=True`
    the sentence "Use the sub-question's tickers and periods." becomes: "Use the sub-question's
    tickers; for its period use the sub-question's periods, or a date range listed in the user
    message when the sub-question asks about that move or range."
  - `_turn_text`: after each range line it adds a line
    `  trading days after {end}: +5 {d}, +10 {d}, …`.
  - `run_planned_state` builds the system prompt per sub-question turn, with
    `ranges=bool(found_ranges(analysis))`.
  - Without ranges, both texts are byte for byte today's; the existing test
    `test_without_found_ranges_the_turn_is_unchanged` keeps passing.

- [ ] **Step 1: Write the failing tests**

```python
def test_with_found_ranges_the_period_sentence_allows_them(monkeypatch): ...
def test_found_range_lines_carry_the_trading_days_after_their_end(monkeypatch): ...
def test_calendar_offsets_stop_at_the_data_end(monkeypatch): ...
def test_without_ranges_the_system_prompt_is_unchanged():
    assert pd.planned_state_prompt("LOAD_MARKET_DATA", today=TODAY, data_end=None) == OLD_TEXT
```

- [ ] **Step 2–4:** fail, implement, pass (the suite).
- [ ] **Step 5: Commit** `feat(planned): a found range may be the period, with the trading days after it (G-37)`.
- [ ] **Step 6: Measure** M(`g37`, `ranges`).
  - Target: in the re-run questions, more later sub-questions call with a found range as
    their period. Count with a one-off script over `model_calls`.
  - The score must not drop.
- [ ] **Step 7: Record** G-37; commit.

### Task 7: EXTREMES için tarama turu (G-38) ve ölç

**Files:**
- Modify: `src/bist_harness/harness/planned.py` (`KIND_STATES["EXTREMES"]`)
- Modify: `src/bist_harness/harness/planned_evidence.py` (`KIND_TOOLS["EXTREMES"]` gains
  `"scan_events"`)
- Test: `tests/test_planned_states.py`, `tests/test_planned_evidence.py`

- [ ] **Step 1: Write the failing tests:** `test_an_extremes_subquestion_gets_a_pattern_turn` (`turn_subquestions("RUN_PATTERN_AND_REVERSAL_ANALYSIS", plan)` includes it) and `test_scan_events_items_lead_an_extremes_group`.
- [ ] **Step 2–4:** fail, implement, pass.
- [ ] **Step 5: Commit** `feat(planned): an EXTREMES sub-question also gets the pattern turn (G-38)`.
- [ ] **Step 6: Measure** M(`g38`, `extremes`).
  - Target: no score drop, no new noise rejection.
  - Report the extra `scan_events` calls per question.
- [ ] **Step 7: Record** G-38; commit.

### Task 8: Yinelenen çağrıda bir kez sorma (G-40) ve ölç

**Files:**
- Modify: `src/bist_harness/harness/planned.py` (`run_planned_state`)
- Test: `tests/test_planned_states.py`

**Interfaces:**
- Produces:
  - `DUPLICATE_NOTE` (English text from the spec, with `{earlier}` and `{sub}`).
  - The check happens in `RUN_PATTERN_AND_REVERSAL_ANALYSIS` and `RUN_BACKTEST` only, on the
    first attempt only. It applies when every linked call of this reply is already in `links` of
    another sub-question in this state.
  - Then the turn is asked once more, with the reply as the assistant message and `DUPLICATE_NOTE`
    as the user message.
  - Whatever the second reply is, it is handled as usual: a repeat links, a new call runs, no
    call is `no_call`.
  - The trail detail gains `duplicates_asked: list[str]` (sub ids).

- [ ] **Step 1: Write the failing tests**

```python
def test_a_repeated_condition_call_is_asked_once_and_a_new_call_runs(): ...
def test_a_second_repeat_is_linked_as_before(): ...       # exactly one extra chat call
def test_no_duplicate_question_outside_the_condition_states(): ...
```

- [ ] **Step 2–4:** fail, implement, pass.
- [ ] **Step 5: Commit** `feat(planned): a sub-question whose call repeats another's is asked once (G-40)`.
- [ ] **Step 6: Measure** M(`g40`, `shared`).
  - Target: some re-asked turns make a different call; no score drop.
  - List each re-asked turn and its outcome.
- [ ] **Step 7: Record** G-40; commit.

### Task 9: `split` örneği (G-39) ve ölç

**Files:**
- Modify: `src/bist_harness/tools/planned_schemas.py` (`_SPLIT` description)
- Test: `tests/test_planned_schemas.py`

- [ ] **Step 1: Write the failing test:** `test_split_description_names_the_stock_itself_and_the_market`. The description contains "itself" and "XU100" and no other ticker code. Check that with `known_symbol` over the description's capitalised words.
- [ ] **Step 2–4:** fail, implement, pass.
- [ ] **Step 5: Commit** `feat(schemas): the split example names the scanned stock itself and the market (G-39)`.
- [ ] **Step 6: Measure** M(`g39`, `pattern`).
  - Target: no score drop.
  - Report the `split` arguments before and after.
- [ ] **Step 7: Record** G-39; commit.

### Task 10: Temiz ölçüm, teşhis ve kayıtlar

**Files:**
- Modify: `docs/results/2026-12-06-answer-quality.md`, `docs/decision-log.md` (K-179 summary;
  pending list item 20), `docs/post-submission-changes.md`, `docs/ai_usage_log.md`

- [ ] **Step 1: Set 8 once.**
  - Pin the last commit (M step 1).
  - Run `plan_first_eval.py eval/plan_first/heldout8.md --path planned --out runs/sprint10/final/heldout8.jsonl`.
  - Score it and count judgements. No changes after this run.
  - For before/after, run set 8 also on main `11aa6e0`, pinned. This is the same clean set, so
    it is a comparison, not tuning.
- [ ] **Step 2: Set 7 diagnosis.**
  - Run set 7 on the last commit.
  - Compare X01, X02, X05, X07, X08, X09 and X12 with the independent answers:
    `docs/results/2026-12-06-answer-quality.md`, base section; the values come from the K-179
    diagnosis.
- [ ] **Step 3: Write** the summary.
  - Results doc: per step kept/reverted; set 1–4 and set 8 before/after; verdict rate.
  - K-179 row; pending-decisions item 20 ("merge sprint-10-dev?").
  - Post-submission list; AI usage log entry.
- [ ] **Step 4: Commit** `docs: sprint-10 results, set 8 measured once (K-179)`. No push.

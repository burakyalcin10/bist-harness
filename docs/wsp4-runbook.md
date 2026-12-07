# WSP-4 runbook: 5070'li makinede komutlar ve sıra

Spec: `docs/superpowers/specs/2026-12-06-wsp4-judgement-design.md`; plan:
`docs/superpowers/plans/2026-12-06-wsp4.md`. Bu belge yalnız "hangi komut, hangi sırayla" der;
düzen ve kurulum WSP-2'den gelir (`docs/wsp2-runbook.md`, bölüm 1–3). Makinenin adresi ve SSH
takma adı burada da başka bir dosyada da yazılmaz; komutlar bu makineden SSH ile o makinede
çalıştırılır. Sunucu kabuğu Windows `cmd`.

## Klasörler (sunucu, `C:\AI-Server\wsp2\`)

| Klasör | Ne |
| --- | --- |
| `repo\` | WSP-2'nin kaynak ağacı ve `.venv`'i; WSP-4 dosyaları üstüne açılır |
| `merged-r16-e2\` | r16-e2 birleştirilmiş bf16 model (9 shard) |
| `runs\practice.jsonl` | WSP-2'nin araç turları (H/N/T/U) |
| `runs\wsp4\` | WSP-4 turları ve bütün çıktılar |

## 1. Kaynak ve turlar

Bu makinede, commit'lenmiş durumdan (soru dosyaları hariç):

```bash
git archive --format=tar -o wsp4-src.tar HEAD -- src scripts/wsp4_steer.py scripts/wsp4_export.py \
  ':!src/bist_harness/eval/questions.jsonl' ':!src/bist_harness/eval/benchmark_questions.jsonl'
tar --force-local -tf wsp4-src.tar | grep -cE "heldout|questions\.jsonl"   # 0 olmalı
uv run python scripts/wsp4_turns.py build runs/sprint10/probe/inputs_heldout{,2,3,4}.pkl \
  --out runs/wsp4/turns.jsonl
```

6 Aralık: 181 tur, 27'si yargı (set 1: 8, set 2: 6, set 3: 7, set 4: 6). `wsp4-src.tar`
`C:\AI-Server\wsp2\` altına, `turns.jsonl` `runs\wsp4\` altına kopyalanır; tar `repo\` içinde
açılır. Doğrulama:

```bat
cd /d C:\AI-Server\wsp2\repo
.venv\Scripts\python.exe -c "from bist_harness.wsp import steer; print(steer.candidate_layers(32))"
```

Beklenen: `[10, 14, 18, 22]`.

## 2. GPU paylaşımı

Transformers ile Ollama aynı anda GPU'da olmaz (12 GB). Cevap kalitesi ölçümleri bitince:

```bat
C:\AI-Server\ollama\ollama.exe ps
C:\AI-Server\ollama\ollama.exe stop bist-r16-e2
```

## 3. Vekil adımları (Görev 6)

Komutlar bir `.bat` dosyasına yazılıp SSH ile o dosya çalıştırılır (7 Aralık:
`runs\wsp4\proxy.bat`, `proxy2.bat`). `cmd` tek satırda `set` ile tanımlanan değişkeni satır
okunurken açar, bu yüzden `set M=... && ... %M%` boş bağımsız değişkenle koşar.

Ortak bağımsız değişkenler:

```bat
cd /d C:\AI-Server\wsp2\repo
set M=--model C:\AI-Server\wsp2\merged-r16-e2 --work ..\runs\wsp4
set T=--turns ..\runs\wsp4\turns.jsonl --tools ..\runs\practice.jsonl
```

Sıra:

1. `.venv\Scripts\python.exe scripts\wsp4_steer.py base %M% %T%`: `base.jsonl` (yapılandırma `L`),
   kaldığı yerden sürer.
2. `.venv\Scripts\python.exe scripts\wsp4_steer.py fit %M% %T% --layers auto`: dört katman
   için `fit-L<l>.pt` ve seçicilik raporu `fit-L<l>.json`.
3. `.venv\Scripts\python.exe scripts\wsp4_steer.py tune %M% --turns ..\runs\wsp4\turns.jsonl --alphas 1 2 4 8`:
   16 yapılandırmanın set 3–4 yargı turları `tune.jsonl`'a yazılır; kaldığı yerden sürer.

Her adım `<adım>.json`'a süresini ve tepe VRAM'i yazar. `tune.jsonl`'da yuvarlaması
`stochastic` olan yapılandırmalar günlüğe geçer.

## 4. Okuma, seçim ve ön koşul kapısı (bu makinede)

```bash
uv run python scripts/wsp4_turns.py read runs/wsp4/tune.jsonl runs/wsp4/base.jsonl \
  --pkl runs/sprint10/probe/inputs_heldout3.pkl runs/sprint10/probe/inputs_heldout4.pkl \
  --out runs/wsp4/tune_rows.jsonl
uv run python scripts/wsp4_blind.py sheet --arm L=runs/wsp4/tune_rows.jsonl@L \
  --arm A=runs/wsp4/tune_rows.jsonl@<yapılandırma> ... --seed 1 \
  --out runs/wsp4/sheet.md --key runs/wsp4/key.json
uv run python scripts/wsp4_blind.py tally runs/wsp4/key.json runs/wsp4/marks.json
```

- Sayaçta en çok hüküm sayan 3 yapılandırma ve L kör okunur; okuma kanıta ve
  `heldout{3,4}_reference.json`'a göre yapılır.
- Bu 3 yapılandırma için sunucuda:
  `wsp4_steer.py guard %M% --tools ..\runs\practice.jsonl --configs <üç yapılandırma>`.
- Seçim: değişen çağrısı 2 ya da daha az olanlar arasında en büyük net; eşitlikte küçük α.
- Ön koşul kapısı: seçilende doğru ≥ 3, yanlış ≤ doğru/2, değişen ≤ 2. Geçilmezse dışa aktarma
  ve WSP kolu yok.

## 5. Kollar ve dışa aktarma (Görev 7)

```bat
.venv\Scripts\python.exe scripts\wsp4_steer.py save %M% --config <seçilen> --checkpoint C:\AI-Server\wsp2\merged-r16-e2
set X=--merged C:\AI-Server\wsp2\merged-r16-e2 --llama-cpp C:\AI-Server\bist-harness\tools\llama.cpp --llama-quantize C:\AI-Server\ollama\lib\ollama\llama-quantize.exe
.venv\Scripts\python.exe scripts\wsp4_export.py %X% --edits ..\runs\wsp4\arms\W.safetensors --work ..\runs\wsp4\export-W --name bist-r16-e2wsp4
.venv\Scripts\python.exe scripts\wsp4_export.py %X% --edits ..\runs\wsp4\arms\R.safetensors --work ..\runs\wsp4\export-R --name bist-r16-e2wsp4r
.venv\Scripts\python.exe scripts\wsp4_export.py %X% --work ..\runs\wsp4\export-L --name bist-r16-e2l
```

Her kol Q4_K_M'dir, `ffn_down` q8_0'dır, şablon `bist-r16-e2`'den alınır, bağlam 4096'dır.
Ara dosyalar (düzenlenmiş checkpoint kopyası, f16 GGUF) kayıttan sonra silinir. Harness
ölçümleri bu makineden `plan_first_eval.py ... --path planned --model <kol adı>` ile koşulur
(varsayılan model `bist-r16-e2`, yani L).

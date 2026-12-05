# WSP-2 runbook: 5070'li makinede komutlar ve sıra

Ön kayıt: `docs/wsp2-preregistration.md`. Bu belge yalnız "hangi komut, hangi sırayla" der.
Makinenin adresi ve SSH takma adı burada da başka bir dosyada da yazılmaz; komutlar bu
makineden SSH ile o makinede çalıştırılır. Sunucu kabuğu Windows `cmd`.

## Klasör düzeni (sunucu, `C:\AI-Server\wsp2\`)

| Klasör | Ne |
| --- | --- |
| `repo\` | `.git`'siz, mühürlü dosyaları içermeyen kaynak ağacı, `.venv` ve `.env` (`BIST_DATA_DIR`) |
| `data\` | `cache`, `snapshots`, `reference` (market verisi; ~95 MB) |
| `merged-r16-e2\` | r16-e2 birleştirilmiş bf16 model (9 shard) |
| `runs\` | `practice.jsonl`, ölçüm çıktıları |
| `sessions\<kol>\` | her düzenleyici oturumunun ayrı çalışma klasörü (repo dışında) |

Sunucunun mevcut `C:\AI-Server\bist-harness` kopyasına dokunulmaz; yalnız oradaki adapter,
`llama.cpp` dönüştürücüsü ve HF önbelleği okunur.

## 1. Kaynak ağacı (mühürlü)

Bu makinede, commit'lenmiş durumdan:

```bash
git archive --format=tar -o wsp2-src.tar HEAD -- . ':!docs' \
  ':!eval/plan_first/heldout5*' ':!eval/plan_first/heldout6*' \
  ':!eval/plan_first/agy_heldout5_16.txt' ':!eval/plan_first/agy_heldout6_16.txt' \
  ':!eval/plan_first/agy_prompt_heldout6.md' \
  ':!scripts/heldout5_reference.py' ':!scripts/heldout6_reference.py' \
  ':!src/bist_harness/eval/questions.jsonl' ':!src/bist_harness/eval/benchmark_questions.jsonl'
tar --force-local -tf wsp2-src.tar | grep -cE "heldout[56]|questions\.jsonl|^docs/"   # 0 olmalı
```

Sunucuda `repo\` içine açılır. Sonra:

```bat
uv sync --group train
uv pip install --python .venv\Scripts\python.exe triton-windows flash-linear-attention
```

`flash-linear-attention` (Triton) olmadan Qwen3.5'in linear attention katmanları PyTorch
yedeğine düşer: yavaş ve belleğe aç. Yalnız bu venv'e kurulur, repo kilidine girmez.
Sonradan değişen tek tek dosyalar `scp` ile `repo\` altındaki yerine kopyalanır.

## 2. Veri ve model

- `data\`: bu makinedeki `data/snapshots`, `data/cache` ve `data/reference` kopyalanır.
  Mühürlü set dosyaları kopyalanmaz.
- `merged-r16-e2\`: `finetune.merge.stream_merge` ile r16-e2 adapter'ı temel modele
  (revision `c202236235762e1c871ad0ccb60c8ee5ba337b9a`) bf16 birleştirilir.

## 3. GPU paylaşımı

Transformers ile Ollama aynı anda GPU'da olmaz (12 GB). Transformers işinden önce:

```bat
C:\AI-Server\ollama\ollama.exe ps
C:\AI-Server\ollama\ollama.exe stop bist-r16-e2
```

## 4. Render doğrulaması (bir kez, Ollama açıkken)

`render_prompt` Ollama'nın şablonunu birebir vermeli (Go JSON kaçışları dahil): her pratik
istemi için `template_check.ollama_prompt` (`_debug_render_only`) ile karşılaştırılır.
5 Aralık: 120/120 aynı.

## 5. Pratik ölçümü (L)

```bat
cd /d C:\AI-Server\wsp2\repo
.venv\Scripts\python.exe scripts\wsp2_measure.py --model C:\AI-Server\wsp2\merged-r16-e2 ^
  --prompts ..\runs\practice.jsonl --out ..\runs\L-practice
```

Çıktı: `L-practice.json` (inceleme, tepe VRAM, süre) ve `L-practice.outputs.jsonl`. Bir
düzenlemeyle: `--edits <dosya.safetensors>`. 4-bit yükleme ~32 s; istem başına ~14 s (bir
istem bir `generate`; dolgulu batch kartı aşar).

## 6. Düzenleyici oturumları

Sıra W1, N1, P1, W2, W3. Her oturum `sessions\<kol>\` içinde, `practice.jsonl`'nin bir
kopyasıyla. Araçlar (`repo\.venv`):

```python
from bist_harness.wsp.forward import Model
from bist_harness.wsp.practice import Session
from bist_harness.wsp.planned_prompts import prompt_from_dict
from bist_harness.wsp.conditions import condition_review, harness_frames

model = Model.load(r"C:\AI-Server\wsp2\merged-r16-e2", session=Session(root), quantize_4bit=True)
```

Bütçe ve yasaklar ön kayıtta. Süre tavanı (90 dk) istem başına ~14 s ile ileri geçiş
tavanından önce bağlar. Oturumdan sonra günlükler V01–V12, W01–W12 kimlikleri ve soru
metinleri için taranır; R kolları `random_control(seed=<deneme no>)`.

## 7. Dışa aktarma ve mühürlü ölçüm

Her kol (L*, W1–3, R1–3):

1. `export.apply_edits(merged, edits, out)` (L* için boş düzenleme)
2. `export.convert_to_gguf` → `export.quantize_gguf(..., tensor_types=EDIT_TENSOR_TYPES)`
3. `export.register_gguf` (`num_ctx 4096`) → `template_check`
4. Mühürlü tek tur: set 6 + set 5 istemleri, `wsp2_measure.py` (mühür açıldıktan sonra)
5. Harness: bu makineden `plan_first_eval.py ... --path planned`, sonra `plan_first_score.py`

Mühürlü istem dosyaları oturumlar bitene kadar bu makinede kalır.

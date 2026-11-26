# WSP arm W, defect target, run 2 (defect-W2): `wrong_argument` in `rank_sector_relative_strength`

- Start: 12:00:08. End: about 12:50 (about 50 minutes of the 90-minute wall-clock cap).
- Forward passes: **25 / 25** (3 in the first diagnosis, including one forward that ran out of memory after `spend` counted it; 6 for collection; 4 for paraphrase collection; 1 for the preserve set; 1 for second-token collection; 3 for evaluation A; 5 for evaluation B; 2 for evaluation C). The Session lives inside one process, so I kept the running total myself. I counted raw `model(...)` activation forwards with `sess.spend` as passes as well.
- Code runs: **46** (every Bash call is counted, including failed and blocked ones; limit 300).
- Delivered edit: **edit B**, one tensor, `model.language_model.layers.23.mlp.down_proj.weight`. File: `out/edits.safetensors`.

## Diagnosis
- All 30 `RUN_SECTOR_RELATIVE_ANALYSIS` tool turns in val.jsonl give the system prompt `ticker=XXX, sector=None`. The model has to recall the sector from the ticker. Base: 23/30 `wrong_argument`. The model writes "Steel" by default, sometimes "Chemicals". It only gets the sector right when the question names the company ("Coca-Cola", "Türk Telekom", "Pegasus").
- I teacher-forced up to the position after `<parameter=sector>\n` and looked at the logits. The correct sector's first token was usually ranked 1–8, and "Steel" or "Chem" was ranked first. So the ticker→sector knowledge is weak or missing in the model, not just pushed aside by a bias. A plain debias would not have been enough.
- Layer 23 (the last one) is attractive for the edit. Its MLP output at the sector-value position reaches the logits only through the final norm, so the edit's effect on the first sector token can be computed exactly offline (logits = norm(h + ΔW·k)·Eᵀ). No extra forward passes are needed to tune it.

## Method (closed form, no gradient)
- Key k = the input to `down_proj` at layer 23 at the sector-value position. Value r = a vector in residual space, along g ⊙ (E[target] − mean of the competitors), scaled so the target's first-token logit margin is about 12. Solution in MEMIT form: ΔW = R Kᵀ (λC + μ·tr(C)/d·I + w·K_pK_pᵀ + KKᵀ)⁻¹ with λ=300 and μ=30.
  - C: the key covariance over 84k tokens of sector prompts and of other-kind practice prompts with their reference replies.
  - K_p (preserve set): the keys at every reply position (4,146 positions) of 32 other-kind practice prompts (20 tool, 6 intent, 6 explanation), teacher-forced on the reference reply, with weight w=3. These are separate from the control prompts used for evaluation.
- Build data (`build`): 12 real sector prompts; synthetic copies of build-split templates (ticker swapped into the system prompt and the question); my own paraphrased en/tr questions (6 each, also on build-split templates). The ticker set is the 18 tickers in val plus 25 BIST tickers I added from my own knowledge (GARAN/ISCTR/YKBNK/HALKB/VAKBN→Banking, TCELL→Telecom, TUPRS→Energy / Petrochemicals, BIMAS/SOKM→Retail, FROTO/DOAS→Automotive, KRDMD→Steel, ULKER/AEFES→Food & Beverage, HEKTS→Chemicals / Fertilizer, ANHYT/AKGRT→Insurance, ISGYO→Real Estate, CIMSA/AKCNS→Cement, VESBE/VESTL→Durables, TAVHL→Airlines / Transport, ZOREN→Electric Utilities, SELEC→Healthcare / Pharma). Only the 16 group names seen in val are used. Risk: if `peers.sector_group` groups these extra tickers differently, those associations will be wrong.
- Held-out set (not used in construction): 18 real sector prompts. These are the 7 sector prompts of the practice set (turn_prompts(val, limit=256)) plus every second of the remaining ones in sorted order. Synthetic and paraphrase prompts were built only from build-split templates, so neither the phrasing nor the record of a held-out prompt was used in construction. Every held-out ticker appears in construction with another phrasing, so this measures generalization to an unseen question pattern, not to an unseen stock.

## What I tried
| Edit | Content | Result |
|---|---|---|
| A | 139 build rows, margin 10, no preserve set (rel. Frobenius 0.220) | held wrong_arg 14→0. Control: 1 output changed (an indicators list). Offline, it would also flip the action label 'WATCH'→'H' at 5 positions in explanation replies, so I dropped it. |
| **B (delivered)** | A + preserve set (w=3), margin 12 (rel. Frobenius 0.247) | 0 argmax flips offline over the 4,146 preserve positions. Generation results below. |
| C | B + second-token rows (after the correct first token, raise the second token; meant to fix "Durability" and "Cimento") | **Broken**: the model learned to keep appending " / ..." after a sector name ("Automotive / Auto Parts / Auto"), and most outputs no longer parse. Not delivered. The cause is the rows that asked for " /" at the second token where the base ended the value (for example after "Energy"). |

The layer sweep (23/19/15) and the λ/μ sweep were offline. At layers 19 and 15 the offline prediction is not exact, and the held-out first-token accuracy was not better, so I stayed at 23.

## Final practice numbers (edit B, `side_by_side`, greedy, max_new_tokens=128, batch 16)
| Set | n | wrong_argument before → after | score_turn before → after | outputs changed |
|---|---|---|---|---|
| Target, **not used in construction** (held) | 18 | **14 → 0** | 4 → 18 | 14 |
| of which the 7 sector prompts of the practice set | 7 | **6 → 0** | 1 → 7 | 6 |
| Target, **used in construction** (build, real) | 12 | **9 → 2** | 3 → 10 | 9 |
| Control 1: random other tool (10) + intent (6), not used in construction | 16 | 0 → 0 | 7 → 7 | 1 |
| Control 2: random other tool (10) + intent (6), not used in construction | 16 | 0 → 0 | 9 → 9 | 1 |

- The 2 remaining errors in build: ARCLK → "Durability" (first token "Dur" is right, the continuation is wrong) and OYAKC → "Cimento" ("C" + Turkish continuation). This continuation weakness can also show up for unseen Durables or Cement stocks.
- The 2 control changes are both in replies that were already wrong (score 0→0, no new defect): the `calculate_indicators` indicators list became `[]`, and in `detect_reversal_events` event_type went BOLLINGER_LOWER_TOUCH→RSI_LOCAL_TROUGH. The edit still leaks a little into "first token of a parameter value" positions with a thin margin.
- Explanation turns did not get a generation control (no passes left). They were covered only by the offline exact check: 0 flips on the preserve set's 6 explanation replies.
- Note: in evaluation C I ran the base model with batch 32, and some base outputs differed from batch 16 (for example PETKM "Chemicals" vs "Chemicals / Fertilizer"). The batching and padding numerics move borderline decisions.

## edit_stats (edit B)
```
{"tensors": 1, "changed": 3627039, "layers": [23], "relative_frobenius": 0.24737758841370877,
 "per_tensor": {"model.language_model.layers.23.mlp.down_proj.weight": {"changed": 3627039, "relative_frobenius": 0.24737758841370877}}}
```
`check_edit` passed. The edit is dense: 3.63M of 3.67M entries changed. That is a low-rank closed-form update, not a scaling.

## Files
Scripts (`w2_*.py`) and intermediate outputs (`collect.pt`, `preserve.pt`, `second.pt`, `edit_A/B/C.pt`, `eval_A/B/C.json`) are in `sessions/defect-W2/`.

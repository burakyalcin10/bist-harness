"""Weight-space programming (WSP) side experiment (Sprint 6, EC-057, K-098).

An editor (a Claude Code subagent session) changes the weights of the fine-tuned
Qwen3.5-0.8B without gradient descent, under a budget and with the evaluation sets sealed.
Controls: a random edit of the same tensors and norm, a no-op arm and a prompt-only arm.

- ``practice``: single-turn prompts from training records, and the editor's session budget.
- ``score``: 0/1 score of one turn and the rate of a named defect.
- ``edits``: the edit rules, edit statistics and the random control.
- ``seal``: the password archive that keeps the evaluation sets off disk during sessions.
- ``conditions`` / ``incomplete``: condition defects of planned-path turns (WSP-2) and
  incomplete-condition turns (WSP-3, the harness's own planned-call check).
- ``forward``: generation with transformers (needs the ``train`` group; the only module of
  this package that imports torch or transformers at call time).
"""

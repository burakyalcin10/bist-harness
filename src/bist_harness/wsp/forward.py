"""Forward passes for the editor: transformers, bf16, one generated turn (EC-057).

Needs the ``train`` group (``uv sync --group train``); torch and transformers are imported
inside the functions, as in ``finetune.train``. A prompt is rendered exactly as
``finetune.train.render_example`` renders a training prompt: the harness's messages, the
tool schemas as Ollama hands them to the template, thinking off. Decoding is greedy.

One forward pass is one ``generate`` of at most ``MAX_PROMPTS`` prompts, or one
``side_by_side`` (the model with and without an edit). When the model has a
``practice.Session``, every pass is counted against its budget.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from bist_harness.finetune.train import ollama_tools
from bist_harness.wsp.edits import check_edit
from bist_harness.wsp.practice import MAX_PROMPTS, Session, TurnPrompt

if TYPE_CHECKING:
    from torch import Tensor

__all__ = ["Model", "render_prompt"]


def render_prompt(prompt: TurnPrompt, tokenizer) -> str:
    """The prompt text of one turn, as ``finetune.train.render_example`` renders it."""
    return tokenizer.apply_chat_template(
        prompt.messages,
        tools=ollama_tools(prompt.tools) or None,
        add_generation_prompt=True,
        tokenize=False,
        enable_thinking=False,
    )


class Model:
    """A causal LM and its tokenizer, for generation and temporary weight edits."""

    def __init__(self, model, tokenizer, *, session: Session | None = None):
        self.model = model
        self.tokenizer = tokenizer
        self.session = session

    @classmethod
    def load(cls, path: Path | str, dtype: str = "bfloat16", *, session: Session | None = None):
        """Load a merged checkpoint from a local folder (no download), on the GPU if any."""
        import torch
        from transformers import (
            AutoConfig,
            AutoModelForCausalLM,
            AutoModelForImageTextToText,
            AutoTokenizer,
        )

        path = str(path)
        config = AutoConfig.from_pretrained(path, local_files_only=True)
        multimodal = any(a.endswith("ForConditionalGeneration") for a in config.architectures or [])
        loader = AutoModelForImageTextToText if multimodal else AutoModelForCausalLM
        model = loader.from_pretrained(path, dtype=getattr(torch, dtype), local_files_only=True)
        model.to("cuda" if torch.cuda.is_available() else "cpu").eval()
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        return cls(model, tokenizer, session=session)

    def _spend(self, prompts: int) -> None:
        if prompts > MAX_PROMPTS:
            raise ValueError(f"a forward pass takes at most {MAX_PROMPTS} prompts, not {prompts}")
        if self.session is not None:
            self.session.spend(prompts)

    def _generate(self, prompts: Sequence[TurnPrompt], max_new_tokens: int) -> list[str]:
        import torch

        if not prompts:
            return []
        tok = self.tokenizer
        eos = tok.eos_token_id
        pad = tok.pad_token_id if tok.pad_token_id is not None else eos
        ids = [tok.encode(render_prompt(p, tok), add_special_tokens=False) for p in prompts]
        width = max(len(i) for i in ids)
        # left padding, so every prompt ends where generation starts
        input_ids = torch.tensor([[pad] * (width - len(i)) + i for i in ids])
        mask = torch.tensor([[0] * (width - len(i)) + [1] * len(i) for i in ids])
        device = next(self.model.parameters()).device
        with torch.no_grad():
            out = self.model.generate(
                input_ids=input_ids.to(device),
                attention_mask=mask.to(device),
                max_new_tokens=max_new_tokens,
                do_sample=False,
                eos_token_id=eos,
                pad_token_id=pad,
            )
        texts = []
        stop = {eos, pad} - {None}
        for row in out[:, width:].tolist():
            cut = next((k for k, t in enumerate(row) if t in stop), len(row))
            texts.append(tok.decode(row[:cut], skip_special_tokens=False))
        return texts

    def generate(self, prompts: Sequence[TurnPrompt], *, max_new_tokens: int = 512) -> list[str]:
        """One forward pass: the reply text of each prompt (greedy, at most 64 prompts)."""
        self._spend(len(prompts))
        return self._generate(prompts, max_new_tokens)

    @contextmanager
    def with_edits(self, edits: Mapping[str, Tensor]) -> Iterator[Model]:
        """The model with ``edits`` written into its weights; the originals come back after.

        Every edit is checked (``edits.check_edit``) before any weight changes.
        """
        import torch

        params = dict(self.model.named_parameters())
        unknown = [name for name in edits if name not in params]
        if unknown:
            raise KeyError(f"no such parameter: {', '.join(unknown)}")
        for name, new in edits.items():
            check_edit(name, params[name].detach(), new)
        saved = {name: params[name].detach().clone() for name in edits}
        try:
            with torch.no_grad():
                for name, new in edits.items():
                    params[name].copy_(new.to(params[name].device, params[name].dtype))
            yield self
        finally:
            with torch.no_grad():
                for name, old in saved.items():
                    params[name].copy_(old)

    def side_by_side(
        self,
        prompts: Sequence[TurnPrompt],
        edits: Mapping[str, Tensor],
        *,
        max_new_tokens: int = 512,
    ) -> list[dict]:
        """One forward pass: each prompt's reply from the model as it is and with ``edits``."""
        self._spend(len(prompts))
        base = self._generate(prompts, max_new_tokens)
        with self.with_edits(edits):
            edited = self._generate(prompts, max_new_tokens)
        return [
            {"record_id": p.record_id, "base": b, "edited": e}
            for p, b, e in zip(prompts, base, edited, strict=True)
        ]

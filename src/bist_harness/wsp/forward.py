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
from bist_harness.wsp.edits import check_edit, is_forbidden
from bist_harness.wsp.practice import MAX_PROMPTS, Session, TurnPrompt

if TYPE_CHECKING:
    from torch import Tensor

__all__ = ["KEEP_BF16", "Model", "go_escape_tools", "render_prompt"]

# Modules a 4-bit load keeps in bf16 (WSP-2): the output layer, which bitsandbytes leaves
# unquantized only when no skip list is given, and the MLP down projections, the tensors an
# editor may change (an nf4 weight cannot be edited in place).
KEEP_BF16 = ("lm_head", "mlp.down_proj")


# Go's encoding/json (Ollama marshals the tool schemas with it) writes these as \uXXXX.
_GO_ESCAPES = (
    ("&", "\\u0026"),
    ("<", "\\u003c"),
    (">", "\\u003e"),
    ("\u2028", "\\u2028"),
    ("\u2029", "\\u2029"),
)
_TOOLS_OPEN, _TOOLS_CLOSE = "<tools>\n", "\n</tools>"


def go_escape_tools(text: str) -> str:
    """Escape the tool JSON lines between ``<tools>`` and ``</tools>`` as Go's encoder does;
    the template's own tags and the messages are left alone."""
    start = text.find(_TOOLS_OPEN)
    if start < 0:
        return text
    body_start = start + len(_TOOLS_OPEN)
    end = text.find(_TOOLS_CLOSE, body_start)
    if end < 0:
        return text
    body = text[body_start:end]
    for char, code in _GO_ESCAPES:
        body = body.replace(char, code)
    return text[:body_start] + body + text[end:]


def render_prompt(prompt: TurnPrompt, tokenizer) -> str:
    """The prompt text of one turn as Ollama renders it: ``finetune.train.render_example``'s
    rendering, with the tool lines escaped as Go's JSON encoder writes them (the planned
    schemas hold ``<=``; training records never did, so their text is unchanged)."""
    text = tokenizer.apply_chat_template(
        prompt.messages,
        tools=ollama_tools(prompt.tools, go_escapes=True) or None,
        add_generation_prompt=True,
        tokenize=False,
        enable_thinking=False,
    )
    return go_escape_tools(text)


def _sdpa_without_gqa() -> None:
    """Make transformers repeat the K/V heads instead of calling SDPA with ``enable_gqa``.

    PyTorch's Windows wheels have no flash attention; with ``enable_gqa`` SDPA then runs its
    fp32 math kernel (a 3.7k-token prefill: 21 s), while repeated heads take the
    memory-efficient kernel (2 s). Process-wide: it only changes which kernel computes the
    same attention.
    """
    from transformers.integrations import sdpa_attention

    sdpa_attention.use_gqa_in_sdpa = lambda *args, **kwargs: False


class Model:
    """A causal LM and its tokenizer, for generation and temporary weight edits."""

    def __init__(
        self,
        model,
        tokenizer,
        *,
        session: Session | None = None,
        micro_batch: int | None = None,
    ):
        self.model = model
        self.tokenizer = tokenizer
        self.session = session
        # prompts per ``generate`` call inside a pass (None: the whole pass at once)
        self.micro_batch = micro_batch

    @classmethod
    def load(
        cls,
        path: Path | str,
        dtype: str = "bfloat16",
        *,
        session: Session | None = None,
        quantize_4bit: bool = False,
        keep_bf16: Sequence[str] = KEEP_BF16,
    ):
        """Load a merged checkpoint from a local folder (no download), on the GPU if any.

        ``quantize_4bit`` loads it as nf4 (bitsandbytes) except the modules named in
        ``keep_bf16``, so a 9B model fits a 12 GB card and its kept tensors stay editable;
        it then generates one prompt at a time (a padded batch of ~4k-token prompts
        overruns the card).
        """
        import torch
        from transformers import (
            AutoConfig,
            AutoModelForCausalLM,
            AutoModelForImageTextToText,
            AutoTokenizer,
        )

        _sdpa_without_gqa()
        path = str(path)
        config = AutoConfig.from_pretrained(path, local_files_only=True)
        multimodal = any(a.endswith("ForConditionalGeneration") for a in config.architectures or [])
        loader = AutoModelForImageTextToText if multimodal else AutoModelForCausalLM
        if quantize_4bit:
            from transformers import BitsAndBytesConfig

            quant = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=getattr(torch, dtype),
                llm_int8_skip_modules=list(keep_bf16),
            )
            model = loader.from_pretrained(
                path,
                dtype=getattr(torch, dtype),
                quantization_config=quant,
                device_map={"": 0},
                local_files_only=True,
            ).eval()
        else:
            model = loader.from_pretrained(path, dtype=getattr(torch, dtype), local_files_only=True)
            model.to("cuda" if torch.cuda.is_available() else "cpu").eval()
        tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
        return cls(model, tokenizer, session=session, micro_batch=1 if quantize_4bit else None)

    def editable(self) -> list[str]:
        """Parameters an edit may change: floating point (not 4-bit packed), not forbidden."""
        return [
            name
            for name, param in self.model.named_parameters()
            if param.dtype.is_floating_point and not is_forbidden(name)
        ]

    def _spend(self, prompts: int) -> None:
        if prompts > MAX_PROMPTS:
            raise ValueError(f"a forward pass takes at most {MAX_PROMPTS} prompts, not {prompts}")
        if self.session is not None:
            self.session.spend(prompts)

    def _generate(self, prompts: Sequence[TurnPrompt], max_new_tokens: int) -> list[str]:
        step = self.micro_batch or len(prompts)
        texts = []
        for first in range(0, len(prompts), max(step, 1)):
            texts.extend(self._generate_batch(prompts[first : first + step], max_new_tokens))
        return texts

    def _generate_batch(self, prompts: Sequence[TurnPrompt], max_new_tokens: int) -> list[str]:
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
        packed = [name for name in edits if not params[name].dtype.is_floating_point]
        if packed:
            raise TypeError(f"parameter is 4-bit quantized: {', '.join(packed)}")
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

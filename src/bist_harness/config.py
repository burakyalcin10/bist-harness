"""Runtime settings.

The LLM endpoint is always an Ollama-compatible server the student controls:
the laptop's own Ollama by default, or a private machine set through
``BIST_LLM_BASE_URL``. No cloud AI provider is ever contacted.

``BIST_LLM_API`` picks the route on that server: ``ollama`` (default, the native
``/api/chat``) or ``openai`` (Ollama's OpenAI-compatible ``/v1/chat/completions``, for a
gateway that passes only that route).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
# the delivered fine-tune (``harness.model_card.DEPLOYED_TAG``): a missing BIST_LLM_MODEL must
# not silently run the base model (K-163)
DEFAULT_MODEL = "bist-r16-e2"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _read_dotenv(path: Path) -> dict[str, str]:
    """Parse a minimal KEY=VALUE file; blank lines and # comments are ignored."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class Settings:
    llm_base_url: str = DEFAULT_BASE_URL
    llm_model: str = DEFAULT_MODEL
    llm_api: str = "ollama"
    temperature: float = 0.0
    seed: int = 42
    data_dir: Path = Path("data")
    adapter_dir: str | None = None  # BIST_ADAPTER_DIR: the deployed LoRA adapter folder

    @classmethod
    def from_env(cls) -> Settings:
        """Build settings from the environment, falling back to ./.env, then defaults."""
        dotenv = _read_dotenv(Path.cwd() / ".env")

        def get(key: str) -> str | None:
            return os.environ.get(key) or dotenv.get(key) or None

        base_url = (get("BIST_LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        data_dir = get("BIST_DATA_DIR")
        # checked where the client is built (``OllamaClient``), not here: these settings
        # also feed the data and MCP paths, which never talk to the model
        api = (get("BIST_LLM_API") or "ollama").strip().lower()
        return cls(
            llm_base_url=base_url,
            llm_model=get("BIST_LLM_MODEL") or DEFAULT_MODEL,
            llm_api=api,
            data_dir=Path(data_dir) if data_dir else REPO_ROOT / "data",
            adapter_dir=get("BIST_ADAPTER_DIR"),
        )

"""Minimal client for an Ollama-compatible chat endpoint.

The native ``/api/chat`` and ``/api/tags`` routes are used; with ``api="openai"`` the chat
goes to Ollama's OpenAI-compatible ``/v1/chat/completions`` instead (for a gateway that
passes only that route). That route gets the same model, tools, schema, temperature and
seed; ``think: false`` becomes ``reasoning_effort: "none"`` (``think=True`` is refused:
the route has no switch that turns thinking on, and the harness never asks for it); tool
history is translated to the OpenAI shape (``_openai_messages``). Sampling settings the
caller does not send (such as the model's ``presence_penalty``) are left to the model's
Modelfile on both routes; on Ollama 0.40.4 the OpenAI layer was checked to honour them
(``docs/results/2026-11-18-base-model-selection.md``). The route has no context-size field:
a ``num_ctx`` is dropped and the model's own context applies. Every call is
deterministic by default (temperature 0, fixed seed, no thinking output), so the same
question against the same data gives the same tool calls.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field

import httpx

from bist_harness.errors import LLMUnavailableError


class _NoRequestUrls(logging.Filter):
    """Drop httpx's per-request log lines: they contain the full endpoint URL.

    Other libraries (the MCP SDK among them) switch logging to INFO, at which point
    httpx would print the private server address on every call. A filter on the logger
    holds whatever level the host application picks.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        return not record.getMessage().startswith("HTTP Request:")


for _name in ("httpx", "httpcore"):
    _logger = logging.getLogger(_name)
    if not any(isinstance(f, _NoRequestUrls) for f in _logger.filters):
        _logger.addFilter(_NoRequestUrls())


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict


@dataclass(frozen=True)
class ChatResult:
    content: str
    tool_calls: tuple[ToolCall, ...]
    prompt_tokens: int
    completion_tokens: int
    total_duration_s: float
    eval_tokens_per_s: float | None
    raw: dict = field(repr=False, compare=False)
    # True when the text looks like a tool-call attempt that could not be parsed. Such a
    # message is neither an answer nor a call; callers count it as an invalid tool call.
    malformed_tool_call: bool = False


_WRAPPERS = ("<tool_call>", "[TOOL_CALLS]", "<|python_tag|>")
_CALL_KEYS = re.compile(r'"name"\s*:.*"(?:arguments|parameters)"\s*:', re.DOTALL)


def _as_tool_call(obj: object, *, allow_missing_args: bool = False) -> ToolCall | None:
    """Accept {"name": ..., "arguments"|"parameters": {...}}; reject anything else."""
    if not isinstance(obj, dict):
        return None
    obj = obj.get("function", obj) if isinstance(obj.get("function"), dict) else obj
    name = obj.get("name")
    args = obj.get("arguments", obj.get("parameters"))
    if args is None and allow_missing_args:
        args = {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return None
    if not isinstance(name, str) or not name or not isinstance(args, dict):
        return None
    return ToolCall(name, args)


def _json_values(text: str):
    """Yield every JSON object or array embedded anywhere in ``text``."""
    decoder = json.JSONDecoder()
    position = 0
    while True:
        starts = [i for i in (text.find("{", position), text.find("[", position)) if i != -1]
        if not starts:
            return
        start = min(starts)
        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            position = start + 1
            continue
        yield value
        position = end


def parse_tool_calls(message: dict) -> tuple[ToolCall, ...]:
    """Extract tool calls from a chat message.

    Native ``tool_calls`` win. Small models sometimes write the call into the text
    instead: inside ``<tool_call>`` tags, after ``[TOOL_CALLS]`` or ``<|python_tag|>``,
    in a fenced block, as a list, or as a bare object surrounded by prose. Every JSON
    value in the text is examined. Text that is not shaped like a call yields no calls.
    """
    native = message.get("tool_calls") or []
    parsed = [c for c in (_as_tool_call(c, allow_missing_args=True) for c in native) if c]
    if parsed:
        return tuple(parsed)

    content = message.get("content") or ""
    wrapped = any(marker in content for marker in _WRAPPERS)
    calls: list[ToolCall] = []
    for value in _json_values(content):
        for item in value if isinstance(value, list) else [value]:
            call = _as_tool_call(item, allow_missing_args=wrapped)
            if call:
                calls.append(call)
    return tuple(calls)


def looks_like_tool_call(message: dict) -> bool:
    """True when a message tries to call a tool but nothing could be parsed from it."""
    if parse_tool_calls(message):
        return False
    if message.get("tool_calls"):
        return True
    content = message.get("content") or ""
    return any(marker in content for marker in _WRAPPERS) or bool(_CALL_KEYS.search(content))


class OllamaClient:
    """Chat with one model on one endpoint. The endpoint address never appears in errors."""

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        timeout_s: float = 300.0,
        transport: httpx.BaseTransport | None = None,
        api: str = "ollama",
    ) -> None:
        if api not in ("ollama", "openai"):
            raise ValueError(f"unknown api {api!r}: BIST_LLM_API must be 'ollama' or 'openai'")
        self.model = model
        self.api = api
        try:
            self._http = httpx.Client(
                base_url=base_url.rstrip("/"), timeout=timeout_s, transport=transport
            )
        except (httpx.InvalidURL, ValueError):
            raise LLMUnavailableError("the LLM endpoint address is not a valid URL") from None

    def _request(self, method: str, path: str, **kwargs) -> dict:
        # Error messages name the failure, never the address or the server's own text:
        # a proxy error body can contain the private host name.
        try:
            response = self._http.request(method, path, **kwargs)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise LLMUnavailableError(
                f"cannot reach the LLM endpoint ({type(exc).__name__})"
            ) from None
        if response.status_code >= 400:
            raise LLMUnavailableError(f"LLM endpoint returned HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            raise LLMUnavailableError("LLM endpoint returned a non-JSON response") from None
        if not isinstance(body, dict):
            raise LLMUnavailableError("LLM endpoint returned an unexpected response")
        return body

    def list_models(self) -> list[str]:
        if self.api == "openai":
            return [m["id"] for m in self._request("GET", "/v1/models").get("data", [])]
        return [m["name"] for m in self._request("GET", "/api/tags").get("models", [])]

    def chat(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        *,
        temperature: float = 0.0,
        seed: int = 42,
        think: bool = False,
        response_format: dict | None = None,
        num_ctx: int | None = None,
    ) -> ChatResult:
        if self.api == "openai":
            return self._chat_compat(
                messages,
                tools,
                temperature=temperature,
                seed=seed,
                think=think,
                response_format=response_format,
                num_ctx=num_ctx,
            )
        options: dict = {"temperature": temperature, "seed": seed}
        if num_ctx is not None:
            options["num_ctx"] = num_ctx
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": think,
            "options": options,
        }
        if tools:
            payload["tools"] = tools
        if response_format is not None:
            payload["format"] = response_format

        raw = self._request("POST", "/api/chat", json=payload)
        message = raw.get("message") or {}
        if not isinstance(message, dict):
            raise LLMUnavailableError("LLM endpoint returned an unexpected response")
        eval_count = int(raw.get("eval_count") or 0)
        eval_ns = int(raw.get("eval_duration") or 0)
        return ChatResult(
            content=message.get("content") or "",
            tool_calls=parse_tool_calls(message),
            prompt_tokens=int(raw.get("prompt_eval_count") or 0),
            completion_tokens=eval_count,
            total_duration_s=int(raw.get("total_duration") or 0) / 1e9,
            eval_tokens_per_s=(eval_count / (eval_ns / 1e9)) if eval_ns else None,
            raw=raw,
            malformed_tool_call=looks_like_tool_call(message),
        )

    def _chat_compat(
        self,
        messages: list[dict],
        tools: list[dict] | None,
        *,
        temperature: float,
        seed: int,
        think: bool,
        response_format: dict | None,
        num_ctx: int | None,
    ) -> ChatResult:
        """The same request on the OpenAI-compatible route. The route reports no
        generation time, so the duration is the request's wall time and the speed is None."""
        del num_ctx  # no such field on this route: the model's own context applies
        if think:
            raise ValueError("think=True is not supported on the OpenAI-compatible route")
        payload: dict = {
            "model": self.model,
            "messages": _openai_messages(messages),
            "stream": False,
            "temperature": temperature,
            "seed": seed,
        }
        payload["reasoning_effort"] = "none"  # think=True was refused above
        if tools:
            payload["tools"] = tools
        if response_format is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "response", "schema": response_format},
            }
        started = time.perf_counter()
        raw = self._request("POST", "/v1/chat/completions", json=payload)
        elapsed = time.perf_counter() - started
        choices = raw.get("choices") or []
        if not choices:
            raise LLMUnavailableError("LLM endpoint returned no choices")
        message = (
            choices[0].get("message")
            if isinstance(choices, list) and isinstance(choices[0], dict)
            else None
        )
        if not isinstance(message, dict):
            raise LLMUnavailableError("LLM endpoint returned an unexpected response")
        usage = raw.get("usage") or {}
        return ChatResult(
            content=message.get("content") or "",
            tool_calls=parse_tool_calls(message),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            total_duration_s=elapsed,
            eval_tokens_per_s=None,
            raw=raw,
            malformed_tool_call=looks_like_tool_call(message),
        )


def _openai_messages(messages: list[dict]) -> list[dict]:
    """Native chat history in the OpenAI shape, without changing ``messages``.

    Assistant tool calls get an ``id`` (kept if present), ``type: "function"`` and their
    arguments as a JSON string; each tool result gets the ``tool_call_id`` of its call: the
    open call with the same name when the message carries ``tool_name`` (the slice), else
    the next open call in order (experiment B). ``tool_name`` itself is native-only and
    dropped. Other messages pass unchanged.
    """
    out: list[dict] = []
    open_calls: list[tuple[str, str | None]] = []  # (id, name) not yet answered
    counter = 0
    for message in messages:
        role = message.get("role")
        if role == "assistant" and message.get("tool_calls"):
            calls = []
            for call in message["tool_calls"]:
                function = call.get("function") or {}
                arguments = function.get("arguments", {})
                if not isinstance(arguments, str):
                    arguments = json.dumps(arguments, ensure_ascii=False)
                call_id = call.get("id") or f"call_{counter}"
                counter += 1
                calls.append(
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {"name": function.get("name"), "arguments": arguments},
                    }
                )
                open_calls.append((call_id, function.get("name")))
            out.append({**message, "content": message.get("content") or "", "tool_calls": calls})
        elif role == "tool":
            translated = {k: v for k, v in message.items() if k != "tool_name"}
            if "tool_call_id" not in translated and open_calls:
                name = message.get("tool_name")
                index = next(
                    (i for i, (_, n) in enumerate(open_calls) if name is None or n == name), 0
                )
                translated = {"role": "tool", "tool_call_id": open_calls.pop(index)[0]}
                translated["content"] = message.get("content", "")
            elif "tool_call_id" in translated:
                open_calls = [c for c in open_calls if c[0] != translated["tool_call_id"]]
            out.append(translated)
        else:
            out.append(message)
    return out

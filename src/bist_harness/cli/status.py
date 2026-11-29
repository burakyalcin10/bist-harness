"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Is the model really there? ``check`` first asks the source for its model list (the web UI's
probe), then sends the model one tiny chat and waits for the answer: a listed model that does not
answer (still loading, out of memory, a stalled gateway) is not "connected". The chat uses the
client's defaults (temperature 0, seed 42, the Modelfile's ``num_ctx``), the same as the harness,
so Ollama keeps the model loaded for the first question instead of reloading it.

``startup`` runs the same check under the logo, one step at a time (a spinner per step, the
seconds counting while the model loads), so the prompt arrives after "Ready" instead of all at
once.

``toolbar`` is the bottom line of the question prompt: model, source label (never the address),
connection state, delivered-model mark, reference date. It reads the current model on every
redraw, so a ``/model`` switch shows at once.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from prompt_toolkit.styles import Style
from rich.console import Console
from rich.text import Text

from bist_harness.cli import theme
from bist_harness.harness import model_card

# Not a harness prompt: one word back is enough to prove the model answers.
HELLO = [{"role": "user", "content": "Reply with OK."}]

STATE_WORDS = {
    "connected": "connected",
    "silent": "not answering",
    "down": "unreachable",
    "missing": "not on this source",
    "skipped": "not checked",
    "unknown": "not checked",
    "ready": "listed",  # the list answered but no chat was sent
}


@dataclass(frozen=True)
class ModelStatus:
    """``connected`` (answered, in ``seconds``), ``silent`` (listed, no answer), ``down``,
    ``missing``, ``skipped`` (Ctrl+C during the check) or ``unknown`` (not checked yet)."""

    state: str
    seconds: float | None = None


def handshake(client, *, now: Callable[[], float] = time.monotonic) -> ModelStatus:
    """One tiny chat. Any failure is ``silent`` (its message may hold the address and is not
    kept); Ctrl+C is ``skipped`` so the session still opens."""
    start = now()
    try:
        client.chat(HELLO)
    except KeyboardInterrupt:
        return ModelStatus("skipped")
    except Exception:  # noqa: BLE001 - timeout, HTTP error, model failed to load: no answer
        return ModelStatus("silent")
    return ModelStatus("connected", round(now() - start, 1))


def check(
    models,
    probe: Callable[[], str] | None = None,
    *,
    now: Callable[[], float] = time.monotonic,
) -> ModelStatus:
    """The list probe (``models.probe`` unless given), then the chat when the model is listed."""
    state = (probe or models.probe)()
    if state != "ready":
        return ModelStatus(state)
    return handshake(models.client(), now=now)


PACE_S = 0.3  # the shortest time a step's spinner stays up in colour mode (no flashing lines)
TICK_S = 0.1  # how often the waiting line's seconds are redrawn
OK, BAD, SKIP = "✓", "✗", "–"
NO_MODEL_HINT = "The session opens anyway: /examples shows the recorded scenarios without a model."


def startup(
    console: Console,
    *,
    model: str,
    source_label: str,
    probe: Callable[[], str],
    client_factory: Callable[[], object],
    chat: bool = True,
    color: bool = True,
    sleep: Callable[[float], None] = time.sleep,
    now: Callable[[], float] = time.monotonic,
    on_wait: Callable[[float], None] | None = None,
) -> ModelStatus:
    """The connection steps printed under the splash; the result for the session and toolbar.

    ``chat=False`` (``--ask``) stops after the list. Ctrl+C while waiting for the answer skips
    the check; Ctrl+C during the short list probe still quits (the caller's exit code 130)."""

    def line(mark: str, style: str, text: str) -> None:
        console.print(Text.assemble(("  ", ""), (f"{mark} ", style), (text, "")))

    def step(text: str, work: Callable[[object | None], ModelStatus]) -> ModelStatus:
        if not color:
            console.print(Text(f"  {text}…", style="muted"))
            return work(None)
        start = now()
        with console.status(Text(f"{text}…", style="muted"), spinner="dots") as live:
            result = work(live)
            rest = PACE_S - (now() - start)
            if rest > 0:
                sleep(rest)
        return result

    console.print()
    listed = step(f"Reaching {source_label}", lambda live: ModelStatus(probe()))
    if listed.state == "down":
        line(BAD, "bad", f"{source_label} is unreachable")
    elif listed.state == "missing":
        line(BAD, "bad", f"{model} is not on {source_label}")
    else:
        line(OK, "ok", f"{source_label} reachable  ·  {model} listed")
    if listed.state != "ready":
        console.print(Text(f"  {NO_MODEL_HINT}", style="muted"))
        console.print()
        return listed
    if not chat:
        console.print()
        return listed

    def answer(live) -> ModelStatus:
        box: dict[str, ModelStatus] = {}
        worker = threading.Thread(
            target=lambda: box.update(result=handshake(client_factory())), daemon=True
        )
        start = now()
        worker.start()
        try:
            while worker.is_alive():
                worker.join(TICK_S)
                elapsed = now() - start
                if on_wait is not None:
                    on_wait(elapsed)
                if live is not None:
                    live.update(
                        Text(
                            f"Waiting for {model} to answer  ·  {elapsed:.0f} s  ·  Ctrl+C to skip",
                            style="muted",
                        )
                    )
        except KeyboardInterrupt:  # the worker is a daemon: it ends with its request
            return ModelStatus("skipped")
        return box.get("result", ModelStatus("silent"))

    result = step(f"Waiting for {model} to answer", answer)
    if result.state == "connected":
        line(OK, "ok", f"{model} answered in {result.seconds:.1f} s")
        console.print(Text.assemble(("  Ready. ", "ok"), ("Ask a question, or /help.", "muted")))
    elif result.state == "skipped":
        line(SKIP, "muted", "Connection check skipped")
    else:
        line(BAD, "bad", f"{model} is listed but did not answer")
        console.print(Text(f"  {NO_MODEL_HINT}", style="muted"))
    console.print()
    return result


def describe(model_status: ModelStatus) -> str:
    """``connected (1.8 s)`` / ``unreachable`` / …: the toolbar and ``/model`` wording."""
    word = STATE_WORDS.get(model_status.state, "not checked")
    if model_status.state == "connected" and model_status.seconds is not None:
        return f"{word} ({model_status.seconds:.1f} s)"
    return word


_STATE_CLASS = {"connected": "ok", "silent": "bad", "down": "bad", "missing": "bad"}
SEP = "  │  "


def toolbar(models, model_status: ModelStatus, today: str, locked: bool) -> list[tuple[str, str]]:
    """prompt_toolkit fragments for ``bottom_toolbar``; styles are ``class:bt.*`` names."""
    source_id, model = models.current()
    led = _STATE_CLASS.get(model_status.state, "muted")
    fragments = [
        ("", " "),
        (f"class:bt.{led}", "● "),
        ("class:bt.model", model),
        ("class:bt.muted", f"  ·  {models.source_label(source_id)}  ·  "),
        (f"class:bt.{led}", describe(model_status)),
        ("class:bt.muted", SEP),
    ]
    if model.removesuffix(":latest") == model_card.DEPLOYED_TAG:
        fragments.append(("class:bt.muted", "delivered model"))
    else:
        fragments.append(("class:bt.warn", " not the delivered model "))
    if locked:
        fragments += [("class:bt.muted", SEP), ("class:bt.muted", "locked")]
    fragments += [
        ("class:bt.muted", SEP),
        ("class:bt.muted", today),
        ("class:bt.muted", SEP),
        ("class:bt.accent", "/help"),
        ("", " "),
    ]
    return fragments


def toolbar_style() -> Style:
    """The toolbar in the terminal palette: ivory on navy (prompt_toolkit's default is reverse
    video), the LED green/red, the gold accent, the yellow model warning."""
    return Style.from_dict(
        {
            "bottom-toolbar": f"noreverse bg:{theme.NAVY} {theme.IVORY}",
            "bt.model": "bold",
            "bt.ok": theme.GREEN,
            "bt.bad": theme.RED,
            "bt.muted": theme.SLATE,
            "bt.accent": theme.GOLD,
            "bt.warn": f"bold bg:{theme.WARN} {theme.NAVY}",
        }
    )

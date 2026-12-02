"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

``python -m bist_harness.ui``: the local web UI. The model address stays in the environment
and is never printed.
"""

from __future__ import annotations

import argparse
import re
import sys
import webbrowser
from collections.abc import Callable
from datetime import date

from .. import demo
from ..config import Settings
from ..data import snapshot
from ..eval import run_eval
from ..harness import session
from ..llm.client import OllamaClient
from ..storage import db
from . import labels
from .jobs import JobRunner
from .models import LOCAL_OLLAMA_URL, ModelChoice, Source
from .server import make_server

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_date(text: str) -> bool:
    if not _ISO.fullmatch(text):
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def make_probe(client, model: str, api: str) -> Callable[[], str]:
    """``ready`` / ``missing`` / ``down``; both routes are probed (openai via ``/v1/models``)."""

    def probe() -> str:
        try:
            names = client.list_models()
        except Exception:  # noqa: BLE001 - any failure means the model is unreachable
            return "down"
        return "ready" if model in names or f"{model}:latest" in names else "missing"

    return probe


def _last_price_date() -> str | None:
    try:
        # the last STOCK price date: the index series run a few days longer
        dates = [
            s.last_date
            for s in snapshot.load_manifest().series
            if s.rows > 0 and s.symbol not in snapshot.INDEX_SYMBOLS
        ]
    except Exception:  # noqa: BLE001 - the band then shows the reference date
        return None
    return max(dates) if dates else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bist_harness.ui", description=__doc__)
    parser.add_argument("--today", default=labels.DEFAULT_TODAY, help="reference date YYYY-MM-DD")
    parser.add_argument("--model", default=None, help="model tag (default: BIST_LLM_MODEL)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--constrained-tools", action="store_true")
    parser.add_argument(
        "--lock-model",
        action="store_true",
        help="presentation: the model cannot be switched from the page",
    )
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if not _valid_date(args.today):
        print("error: --today must be a date as YYYY-MM-DD", file=sys.stderr)
        return 2
    if not 0 <= args.port <= 65535:
        print("error: --port must be between 0 and 65535", file=sys.stderr)
        return 2

    settings = Settings.from_env()
    client = demo._make_client(args.model)
    probe_client = OllamaClient(
        settings.llm_base_url, client.model, timeout_s=5.0, api=settings.llm_api
    )
    choice = ModelChoice(
        [
            Source("remote", "Remote machine", settings.llm_base_url, settings.llm_api),
            Source("local", "This computer", LOCAL_OLLAMA_URL, "ollama"),
        ],
        "remote",
        client.model,
        client_factory=OllamaClient,
    )
    constrained = args.constrained_tools

    def run(question, observer):
        conn = db.connect(session._store_path())  # a connection per job thread
        try:
            return demo.run_question(
                question,
                client=choice.client(),  # the model chosen when the job starts
                conn=conn,
                call_tool=run_eval._server_call_tool,
                today=args.today,
                constrained_tools=constrained,
                observer=observer,
                surface="ui",
                **({"planned": True} if demo.live_planned() else {}),
            )
        finally:
            conn.close()

    runner = JobRunner(run, today=args.today, data_until=_last_price_date())
    try:
        srv = make_server(
            runner=runner,
            model_label=client.model,
            today=args.today,
            constrained_tools=constrained,
            model_probe=make_probe(probe_client, client.model, settings.llm_api),
            store=lambda: db.connect(session._store_path()),
            port=args.port,
            models=choice,
            lock_model=args.lock_model,
        )
    except OSError:
        print(f"error: port {args.port} is not available", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"BIST Harness UI: {url}  (Ctrl+C to stop)")
    print(f"Reference date: {args.today}")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

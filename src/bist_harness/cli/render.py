"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Rich renderables of the terminal CLI: the splash, the live step board, the answer panel and
the tables of the slash commands. Pure: every function takes plain data (the web UI's view
dict, runner events, stored traces, the benchmark json) and returns a renderable; nothing is
printed here and no model or tool is called.

Shown text is never rewritten: answer segments, evidence sentences, notices and stored answers
are printed as they come; only evidence labels are drawn as ``[E3]`` badges, the way the web
page draws them as pills. No address is ever rendered: models carry source labels only.
A badge whose card has a link target (``links``: card id → URI, given by the caller only on a
colour terminal) is drawn as an OSC 8 hyperlink; its text stays the same.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from rich import box
from rich.console import Console, ConsoleOptions, Group, RenderableType, RenderResult
from rich.constrain import Constrain
from rich.measure import Measurement
from rich.panel import Panel
from rich.spinner import Spinner
from rich.style import Style
from rich.table import Table
from rich.text import Text

from bist_harness.cli import logo
from bist_harness.harness import trace_tokens
from bist_harness.ui import labels

FOOTER = "Historical evidence only; educational use"
DISCLAIMER = "Educational use only. Not investment advice."
LOGO_ROWS = 22
READ_WIDTH = 104  # the answer and fact panels stop growing past this many columns
DASH = "—"
RED_NOTICES = frozenset({"model_unavailable", "hard_block"})  # as the web page (app.js)
VALIDATOR_ORIGINAL = "Validator's own message: "  # ui.view.VALIDATOR_ORIGINAL

OK, BAD, PENDING, RUNNING, SKIPPED, DOT = "✓", "✗", "·", "›", "–", "●"


# --- small helpers ---------------------------------------------------------------------------
def _elapsed(seconds: float) -> str:
    seconds = max(float(seconds), 0.0)
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, rest = divmod(int(round(seconds)), 60)
    return f"{minutes}m {rest:02d}s"


def _table(title: str | None = None, **kw) -> Table:
    """The house table: a rule under a muted bold header, no outer frame."""
    return Table(
        title=Text(title, style="brand") if title else None,
        title_justify="left",
        box=box.SIMPLE_HEAD,
        header_style="table.header",
        border_style="border",
        show_edge=False,
        pad_edge=False,
        **kw,
    )


def _row(table: Table, *cells: object) -> None:
    """``add_row`` with every plain string as literal ``Text``: Rich would otherwise parse it as
    markup, so a model-chosen value like ``[/x]`` would crash and ``[b]THY`` would lose text."""
    table.add_row(*(Text(c) if isinstance(c, str) else c for c in cells))


def _plain(value: object) -> str:
    """A value as text, in full: strings as they are, anything else as compact JSON."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def _scalars(data: object, *, skip: tuple[str, ...] = (), limit: int | None = None) -> str:
    """``k=v`` for the scalar fields of a dict, in full (lists and dicts are named with their
    size); ``limit`` keeps only the first fields, for a one-line summary."""
    if not isinstance(data, dict):
        return ""
    parts = []
    for k, v in data.items():
        if k in skip:
            continue
        if v is None or isinstance(v, (str, int, float, bool)):
            parts.append(f"{k}={_plain(v)}")
        elif isinstance(v, (list, tuple, dict)):
            parts.append(f"{k}=<{len(v)} items>")
    if limit is not None and len(parts) > limit:
        return " ".join(parts[:limit]) + " …"
    return " ".join(parts)


def _badge_style(committed: object) -> str:
    if committed is True:
        return "evidence"
    if committed is False:
        return "evidence.observed"
    return "evidence.unknown"


def _badge(label: str, committed: object, card_id: object, links: Mapping | None) -> Text:
    """``[E3]`` in its committed / observed style; an OSC 8 link when its card has a target."""
    badge = Text(f"[{label}]", style=_badge_style(committed))
    target = links.get(card_id) if links and isinstance(card_id, str) else None
    if target:
        badge.stylize(Style(link=str(target)))
    return badge


def _field(item: object, name: str, index: int) -> object:
    if isinstance(item, Mapping):
        return item.get(name)
    if isinstance(item, (tuple, list)):
        return item[index] if index < len(item) else None
    return getattr(item, name, None)


# --- splash ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class SplashInfo:
    model: str
    source_label: str | None
    delivered: bool
    # "connected" / "silent" / "skipped" (cli.status.check), "ready" / "missing" / "down"
    # (the list probe alone), or "unknown"
    model_state: str
    today: str
    data_until: str | None
    harness_version: str
    locked: bool
    color: bool
    connect_seconds: float | None = None  # the check's answer time when "connected"


class _Splash:
    """Logo left and facts right; on a narrow terminal the logo goes above the facts."""

    def __init__(self, art: Text, facts: RenderableType) -> None:
        self.art, self.facts = art, facts

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        art_width = max((len(line) for line in self.art.plain.splitlines()), default=0)
        if options.max_width >= art_width + 60:
            grid = Table.grid(padding=(0, 4))
            grid.add_column(no_wrap=True)
            grid.add_column(vertical="middle")
            _row(grid, self.art, self.facts)
            body: RenderableType = grid
        else:
            body = Group(self.art, Text(""), self.facts)
        yield Panel(
            body,
            box=box.ROUNDED,
            border_style="border",
            padding=(1, 3),
            expand=False,
            subtitle=Text(DISCLAIMER, style="muted"),
            subtitle_align="right",
        )


def splash(info: SplashInfo) -> RenderableType:
    """The opening screen: logo, name, harness version, model and source, dates, a hint."""
    lines = logo.render(LOGO_ROWS) if info.color else logo.ASCII_LOGO
    art = Text("\n".join(lines), style="logo", no_wrap=True, overflow="crop")

    facts = Table.grid(padding=(0, 2))
    facts.add_column(style="key", no_wrap=True)
    facts.add_column()
    led = {"connected": "ok", "ready": "ok", "down": "bad", "silent": "bad"}.get(
        info.model_state, "muted"
    )
    model = Text.assemble((f"{DOT} ", led), (info.model, "heading"))
    if info.source_label:
        model.append(f"  ·  {info.source_label}", style="muted")
    _row(facts, "Model", model)
    if info.model_state == "connected":
        took = info.connect_seconds
        answered = f"  ·  answered in {took:.1f} s" if took is not None else ""
        _row(facts, "", Text(f"{OK} Connected{answered}", style="ok"))
    elif info.model_state == "silent":
        _row(facts, "", Text(f"{BAD} Model is listed but did not answer", style="bad"))
    elif info.model_state == "skipped":
        _row(facts, "", Text("Connection check skipped", style="muted"))
    elif info.model_state == "down":
        _row(facts, "", Text(f"{BAD} Model unreachable", style="bad"))
    elif info.model_state == "missing":
        _row(facts, "", Text(f"{BAD} Model not found on this source", style="bad"))
    if not info.delivered:
        pad = " " if info.color else ""  # the padding only shows on the yellow background
        _row(facts, "", Text(f"{pad}Not the delivered model: {info.model}{pad}", style="warn"))
    if info.locked:
        _row(facts, "", Text("Model locked for the presentation", style="muted"))
    _row(facts, "Dates", Text(labels.band_text(info.today, info.data_until)))
    _row(facts, "Harness", Text(info.harness_version))

    head = Text("BIST Harness", style="brand")
    sub = Text("Historical research on BIST 100 stocks, checked against evidence", style="muted")
    hint = Text.assemble(
        ("/help", "accent"),
        (" for commands  ·  ", "muted"),
        ("Ctrl+D", "accent"),
        (" to quit", "muted"),
    )
    return _Splash(art, Group(head, sub, Text(""), facts, Text(""), hint))


# --- live steps ------------------------------------------------------------------------------
_VIEW_STATUS = {
    "done": "ok",
    "reviewed": "ok",
    "failed": "failed",
    "blocked": "blocked",
    "skipped": "skipped",
    "absent": "skipped",
    "waiting": "waiting",
}


class StepBoard:
    """The steps of one running analysis, fed with runner events (``ui.jobs``)."""

    def __init__(
        self, steps: tuple[tuple[str, tuple[str, ...]], ...] = labels.STEPS, *, spinner=True
    ) -> None:
        self.names = [name for name, _ in steps]
        numbers = range(1, len(self.names) + 1)
        self.status: dict[int, str] = {n: "pending" for n in numbers}
        self.detail: dict[int, str] = {n: "" for n in numbers}
        self.calls: dict[int, list[dict]] = {n: [] for n in numbers}
        self.active: int | None = None
        self.finished = False
        self.error: str | None = None
        self._spinner = Spinner("dots", style="accent") if spinner else None

    # events
    def apply(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "state":
            self._state(event)
        elif kind == "call":
            self._call(event)
        elif kind == "done":
            self._done(event.get("view") or {})
        elif kind == "error":
            self._error(event)

    def _state(self, event: dict) -> None:
        n, status = event.get("step"), event.get("status")
        if n in self.status:
            if status == "FAILED":
                self.status[n] = "failed"
            elif status == "RAN" and self.status[n] != "failed":
                self.status[n] = "ok"
            elif status == "SKIPPED" and self.status[n] == "pending":
                self.status[n] = "skipped"
        nxt = event.get("next_step")
        running = status != "FAILED" and nxt in self.status and self.status[nxt] != "failed"
        self.active = nxt if running else None

    def _call(self, event: dict) -> None:
        n = event.get("step") if event.get("step") in self.calls else self.active
        if n is None:
            return
        self.calls[n].append(
            {
                "name": event.get("tool_tr") or event.get("tool") or "",
                "allowed": event.get("allowed") is not False,
                "error": event.get("error"),
            }
        )

    def _done(self, view: dict) -> None:
        self.finished, self.active = True, None
        for step in view.get("steps") or []:
            n = step.get("n")
            if n not in self.status:
                continue
            self.status[n] = _VIEW_STATUS.get(step.get("status"), self.status[n])
            self.detail[n] = step.get("detail") or ""
            if "tools" in step:
                self.calls[n] = [
                    {
                        "name": t.get("name", ""),
                        "allowed": t.get("allowed", True),
                        "error": t.get("error"),
                    }
                    for t in step["tools"]
                ]

    def _error(self, event: dict) -> None:
        if self.active is not None:
            self.status[self.active] = "failed"
        self.finished, self.active = True, None
        self.error = str(event.get("message") or event.get("error") or "The analysis stopped.")

    # drawing
    def _icon(self, n: int) -> RenderableType:
        status = self.status[n]
        if n == self.active and not self.finished:
            return self._spinner if self._spinner is not None else Text(RUNNING, style="accent")
        if status == "ok":
            return Text(OK, style="ok")
        if status in ("failed", "blocked"):
            return Text(BAD, style="bad")
        if status == "skipped":
            return Text(SKIPPED, style="muted")
        if status == "waiting":
            return Text(PENDING, style="accent")
        return Text(PENDING, style="muted")

    def render(self, elapsed_s: float) -> RenderableType:
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=1, no_wrap=True)
        grid.add_column(justify="right", style="muted", no_wrap=True)
        grid.add_column(no_wrap=True)
        grid.add_column(style="muted")
        for n, name in enumerate(self.names, start=1):
            status = self.status[n]
            running = n == self.active and not self.finished
            style = "heading" if running else ("muted" if status in ("pending", "skipped") else "")
            _row(grid, self._icon(n), str(n), Text(name, style=style), self.detail[n])
            for call in self.calls[n]:
                good = call["allowed"] and not call["error"]
                mark = Text.assemble(("  ", ""), (OK if good else BAD, "ok" if good else "bad"))
                mark.append(f" {call['name']}")
                note = "" if good else ("rejected by the harness" if not call["allowed"] else "")
                if call["error"]:
                    note = str(call["error"])
                _row(grid, "", "", mark, note)
        parts: list[RenderableType] = [grid, Text("")]
        if self.error:
            parts.append(Text(f"{BAD} {self.error}", style="bad"))
        word = "Finished" if self.finished else "Working"
        parts.append(Text(f"{word} · {_elapsed(elapsed_s)}", style="muted"))
        return Group(*parts)


# --- the answer ------------------------------------------------------------------------------
def _paragraph(segments: list[dict], links: Mapping | None = None) -> Text:
    text = Text()
    for seg in segments or []:
        if isinstance(seg, dict) and isinstance(seg.get("t"), str):
            text.append(seg["t"])
        elif isinstance(seg, dict) and seg.get("e"):
            text.append(_badge(seg["e"], seg.get("committed"), seg.get("card_id"), links))
    return text


def _hang(mark: str, mark_style: str, text: Text) -> Table:
    """``mark text`` with wrapped lines indented under the text, not under the mark."""
    grid = Table.grid(padding=(0, 1))
    grid.add_column(no_wrap=True)
    grid.add_column()
    _row(grid, Text(mark, style=mark_style), text)
    return grid


def _notice(notice: dict) -> RenderableType | None:
    lines = [line for line in str(notice.get("text") or "").split("\n") if line.strip()]
    if not lines:
        return None
    bad = notice.get("kind") in RED_NOTICES
    head = _hang(BAD if bad else "!", "bad" if bad else "accent", Text(lines[0]))
    rows: list[RenderableType] = [head]
    for line in lines[1:]:
        style = "muted" if line.startswith(VALIDATOR_ORIGINAL) else ""
        rows.append(_hang("  ·", "muted", Text(line, style=style)))
    return Group(*rows)


def _footer(view: dict) -> Text:
    if view.get("analysis_id"):
        return Text(f"{view['analysis_id']}  ·  {FOOTER}", style="muted")
    return Text(FOOTER, style="muted")


def _notices(view: dict) -> list[RenderableType]:
    return [n for n in (_notice(x) for x in view.get("notices") or []) if n is not None]


def answer_panel(
    view: dict, *, notices: bool = True, links: Mapping | None = None
) -> RenderableType:
    """The finished analysis: outcome label, answer paragraphs, code line and notices.

    ``notices=False`` (a chart follows the answer): the notices and the footer are left for
    ``notes_panel``, printed under the chart; with no notices the footer stays here.
    ``links``: card id → URI; a badge with such a card is a terminal hyperlink."""
    body: list[RenderableType] = []
    question = view.get("question")
    if question:
        body += [_hang("›", "accent", Text(str(question), style="muted")), Text("")]
    headings = set(view.get("answer_headings") or [])
    paragraphs = view.get("answer") or []
    for i, segments in enumerate(paragraphs):
        if i:
            body.append(Text(""))
        text = _paragraph(segments, links)
        if i in headings:
            text.stylize("heading")
        body.append(text)
    code = str(view.get("code_line") or "")
    if view.get("model"):
        code = (code + " " if code else "") + f"Model: {view['model']}."
    if code:
        body += [Text(""), Text(code, style="muted")]
    shown = _notices(view)
    if notices:
        for notice in shown:
            body += [Text(""), notice]
    footer = _footer(view) if notices or not shown else None
    panel = Panel(
        Group(*body) if body else Text("No answer.", style="muted"),
        title=Text(str(view.get("outcome_tr") or labels.outcome_tr(None)), style="brand"),
        title_align="left",
        subtitle=footer,
        subtitle_align="right",
        box=box.ROUNDED,
        border_style="border",
        padding=(1, 2),
    )
    return Constrain(panel, READ_WIDTH)


def notes_panel(view: dict) -> RenderableType | None:
    """The answer's notices and footer, under its chart; None when there are no notices."""
    shown = _notices(view)
    if not shown:
        return None
    body: list[RenderableType] = []
    for i, notice in enumerate(shown):
        body += [Text("")] if i else []
        body.append(notice)
    panel = Panel(
        Group(*body),
        title=Text("Notes", style="muted.bold"),
        title_align="left",
        subtitle=_footer(view),
        subtitle_align="right",
        box=box.ROUNDED,
        border_style="border",
        padding=(1, 2),
    )
    return Constrain(panel, READ_WIDTH)


def evidence_table(view: dict, *, links: Mapping | None = None) -> RenderableType:
    """Label, kind, tool and the evidence sentence (as the harness wrote it); ``links`` as
    in ``answer_panel``."""
    items = view.get("evidence") or []
    if not items:
        return Text("No evidence for this analysis.", style="muted")
    table = _table("Evidence")
    table.add_column("Label", no_wrap=True)
    table.add_column("Kind", no_wrap=True, style="muted")
    table.add_column("Tool", no_wrap=True)
    table.add_column("Sentence", ratio=1, overflow="fold")
    for item in items:
        committed = item.get("committed")
        tool = item.get("tool") or ""
        _row(
            table,
            _badge(str(item.get("label")), committed, item.get("card_id"), links),
            "committed" if committed else "observed",
            labels.TOOL_TR.get(tool, tool),
            Text(str(item.get("sentence") or "")),
        )
    return table


# --- trace and replay ------------------------------------------------------------------------
def _model_tag(model: object) -> str:
    if isinstance(model, dict):
        return str(model.get("tag") or DASH)
    return str(model or DASH)


def _arguments(arguments: object) -> str:
    """One ``k=v`` per line, so the column is as wide as the longest argument, not all of them."""
    if not isinstance(arguments, dict):
        return _plain(arguments) if arguments else ""
    return "\n".join(f"{k}={_plain(v)}" for k, v in arguments.items())


def _call_result(call: dict) -> Text:
    output = call.get("output")
    error = output.get("error") if isinstance(output, dict) else None
    code = error.get("code") if isinstance(error, dict) else error
    if call.get("allowed") is False:
        return Text.assemble(("rejected", "bad"), (f" {code}" if code else "", "muted"))
    if code:
        return Text.assemble(("error", "bad"), (f" {code}", "muted"))
    result_id = output.get("result_id") if isinstance(output, dict) else None
    text = Text(str(result_id or DASH))
    summary = _scalars(output, skip=("result_id",), limit=2)
    if summary:
        text.append(f"\n{summary}", style="muted")
    return text


def _calls_layouts(tool_calls: list) -> tuple[RenderableType, RenderableType]:
    """The tool calls twice: one table (chosen when every cell fits on its line) and, for a
    narrow terminal, one block per call, so no column (arguments, result) is ever dropped."""
    wide = _table("Tool calls", collapse_padding=True)
    wide.add_column("Seq", justify="right", style="muted", no_wrap=True)
    wide.add_column("State", no_wrap=True)
    wide.add_column("Tool", no_wrap=True)
    wide.add_column("Arguments", overflow="fold")
    wide.add_column("Source", no_wrap=True, style="muted")
    # the result id sets the width; a result summary wraps under it instead of widening it
    results = [_call_result(call) for call in tool_calls]
    first = max((Text(r.plain.splitlines()[0]).cell_len for r in results if r.plain), default=0)
    wide.add_column("Result", overflow="fold", max_width=max(first, 14))
    blocks = Table.grid(padding=(0, 1))
    blocks.add_column(justify="right", style="muted", no_wrap=True)
    blocks.add_column(overflow="fold")
    for i, (call, result) in enumerate(zip(tool_calls, results, strict=True)):
        seq, state, tool = str(call.get("seq")), str(call.get("state")), str(call.get("tool"))
        source = str(call.get("source") or DASH)
        arguments = _arguments(call.get("arguments"))
        _row(wide, seq, state, tool, arguments, source, result)
        lines = [Text.assemble(state, (" · ", "muted"), tool, (f" · {source}", "muted"))]
        if arguments:
            lines.append(Text(arguments))
        lines.append(Text.assemble(("result ", "muted"), result.copy()))
        if i:
            blocks.add_row("", "")
        blocks.add_row(Text(seq), Text("\n").join(lines))
    if not tool_calls:
        _row(wide, "", Text("No tool calls.", style="muted"), "", "", "", "")
        blocks.add_row("", Text("No tool calls.", style="muted"))
    narrow = Group(Text("Tool calls", style="brand"), Text(""), blocks)
    return wide, narrow


def _count(n: object) -> str:
    return f"{n:,}" if isinstance(n, int) and not isinstance(n, bool) else DASH


def token_table(summary: dict) -> RenderableType:
    """Tokens per model call, then per tool call (``trace_tokens.token_summary``)."""
    totals = summary.get("totals") or {}
    calls = _table("Tokens")
    calls.add_column("#", justify="right", style="muted", no_wrap=True)
    calls.add_column("Step", overflow="fold")
    calls.add_column("Tools", style="muted", overflow="fold")
    for name in ("In", "Out", "Total"):
        calls.add_column(name, justify="right", no_wrap=True)
    for call in summary.get("calls") or []:
        _row(
            calls,
            str(call.get("n")),
            str(call.get("state") or DASH),
            ", ".join(call.get("tools") or []) or DASH,
            _count(call.get("prompt")),
            _count(call.get("completion")),
            _count(call.get("total")),
        )
    complete = totals.get("complete")
    _row(
        calls,
        "",
        Text("Total", style="bold"),
        "",
        Text(_count(totals.get("prompt")), style="bold"),
        Text(_count(totals.get("completion")), style="bold"),
        Text(("" if complete else "≥") + _count(totals.get("total")), style="bold"),
    )
    parts: list[RenderableType] = [calls]
    if not complete:
        parts.append(Text("some counts were not reported", style="muted"))

    rows = summary.get("tools") or []
    if rows:
        tools = _table()
        tools.add_column("Seq", justify="right", style="muted", no_wrap=True)
        tools.add_column("Tool", overflow="fold")
        tools.add_column("Step", style="muted", overflow="fold")
        tools.add_column("Tokens", justify="right", no_wrap=True)
        tools.add_column("Note", style="muted", overflow="fold")
        for row in rows:
            shared = row.get("shared_with") or 0
            if row.get("source") == "harness":
                note = "0 · harness tool"
            elif shared > 0:
                note = f"shared by {shared + 1} tools"
            else:
                note = ""
            _row(
                tools,
                str(row.get("seq")),
                str(row.get("tool")),
                str(row.get("state") or DASH),
                _count(row.get("tokens")),
                note,
            )
        parts += [Text(""), tools]
    return Group(*parts)


def trace_table(trace: dict) -> RenderableType:
    """The full trace of one analysis (``trace_export.export_analysis``): header, states,
    tool calls with arguments and results, and the final answer as stored."""
    head = Table.grid(padding=(0, 2))
    head.add_column(style="key", no_wrap=True)
    head.add_column()
    _row(head, "Question", Text(str(trace.get("question") or "")))
    _row(head, "Analysis", Text(str(trace.get("analysis_id") or DASH)))
    _row(head, "Model", Text(_model_tag(trace.get("model"))))
    outcome = trace.get("outcome")
    _row(head, "Outcome", Text(f"{labels.outcome_tr(outcome)}  ({outcome or DASH})"))
    _row(head, "Reference date", Text(str(trace.get("today") or DASH)))
    _row(head, "Snapshot", Text(str(trace.get("snapshot_id") or DASH)))
    _row(
        head,
        "Sampling",
        Text(f"temperature {trace.get('temperature')}  ·  seed {trace.get('seed')}"),
    )
    _row(head, "Harness", Text(str(trace.get("harness_version") or DASH)))
    if trace.get("answer_by"):
        _row(head, "Answer by", Text(str(trace["answer_by"])))

    states = _table("States")
    states.add_column("#", justify="right", style="muted", no_wrap=True)
    states.add_column("State", no_wrap=True)
    states.add_column("Status", no_wrap=True)
    states.add_column("Detail", style="muted", overflow="fold")
    for i, row in enumerate(trace.get("trail") or [], start=1):
        status = str(row.get("status") or "")
        style = {"RAN": "ok", "FAILED": "bad"}.get(status, "muted")
        _row(
            states,
            str(i),
            str(row.get("state")),
            Text(status, style=style),
            _scalars(row.get("detail")),
        )

    calls = _Fit(*_calls_layouts(trace.get("tool_calls") or []))

    answer = trace.get("final_answer")
    final = Panel(
        Text(str(answer)) if answer else Text("No answer was stored.", style="muted"),
        title=Text("Final answer", style="brand"),
        title_align="left",
        box=box.ROUNDED,
        border_style="border",
        padding=(1, 2),
    )
    summary = trace_tokens.token_summary(trace)
    tokens = [token_table(summary), Text("")] if summary is not None else []
    return Group(
        Text("Trace", style="brand"),
        head,
        Text(""),
        *tokens,
        states,
        Text(""),
        calls,
        Text(""),
        final,
    )


def replay_panel(payload: dict) -> RenderableType:
    """A replay result (``ui.server._replay_payload``): MATCH or MISMATCH and the differences."""
    match = payload.get("status") == "MATCH"
    status = Text(
        f"{OK} MATCH" if match else f"{BAD} {payload.get('status') or 'MISMATCH'}",
        style="ok" if match else "bad",
    )
    status.stylize("bold")
    lines: list[RenderableType] = [status, Text("")]
    facts = Table.grid(padding=(0, 2))
    facts.add_column(style="key", no_wrap=True)
    facts.add_column()
    _row(facts, "Replayed", Text(f"{payload.get('replayed', 0)} tool calls"))
    _row(facts, "Recorded snapshot", Text(str(payload.get("snapshot_id") or DASH)))
    _row(facts, "Current snapshot", Text(str(payload.get("current_snapshot_id") or DASH)))
    if payload.get("today"):
        _row(facts, "Reference date", Text(str(payload["today"])))
    lines.append(facts)
    problems = payload.get("snapshot_problems_tr") or payload.get("snapshot_problems") or []
    if problems:
        lines += [Text(""), Text("Snapshot check", style="heading")]
        lines += [Text.assemble((f"{BAD} ", "bad"), str(p)) for p in problems]
    differences = payload.get("differences") or []
    if differences:
        table = _table("Differences")
        table.add_column("Seq", justify="right", style="muted", no_wrap=True)
        table.add_column("Tool", no_wrap=True)
        table.add_column("Reason")
        table.add_column("Recorded", overflow="fold", style="muted")
        table.add_column("New", overflow="fold")
        for diff in differences:
            _row(
                table,
                str(diff.get("seq")),
                str(diff.get("tool_tr") or diff.get("tool")),
                str(diff.get("reason") or ""),
                str(diff.get("recorded") or DASH),
                str(diff.get("new") or DASH),
            )
        lines += [Text(""), table]
    return Panel(
        Group(*lines),
        title=Text(f"Replay · {payload.get('analysis_id') or ''}", style="brand"),
        title_align="left",
        box=box.ROUNDED,
        border_style="border",
        padding=(1, 2),
        expand=False,
    )


# --- benchmark -------------------------------------------------------------------------------
def benchmark_tables(bench: dict) -> RenderableType:
    """One table per model group (9B and 0.8B never side by side), metrics as rows and models
    as columns; the delivered model's column says "delivered". Cells are the report's own."""
    from bist_harness.eval import benchmark  # the report's cell texts, so the numbers agree

    questions = bench.get("question_set", {}).get("questions", 0)
    facts = [
        f"{questions} questions",
        f"harness {bench.get('harness_version') or DASH}",
        f"reference date {bench.get('today') or DASH}",
        f"repeats {bench.get('repeats') or DASH}",
    ]
    parts: list[RenderableType] = [
        Text(str(bench.get("title") or "Model benchmark"), style="brand"),
        Text("  ·  ".join(facts), style="muted"),
        Text(f"Built {bench.get('generated_at') or DASH}", style="muted"),
    ]

    def column(m: dict) -> list[object]:
        cells: list[object] = [Text(str(m.get("role") or ""), style="muted")]
        cells.append(benchmark._records_cell(m, questions))
        cells += [benchmark._cell(m, key) for key, _ in benchmark.COLUMNS]
        return cells

    names = ["Role", "Records", *(name for _, name in benchmark.COLUMNS)]
    for group in bench.get("groups") or []:
        models = group.get("models") or []
        wide = _table()
        wide.add_column("Metric", no_wrap=True)
        for m in models:
            head = Text(str(m["tag"]))
            if m.get("delivered"):
                head.append("\ndelivered", style="accent")
            style = "heading" if m.get("delivered") else ""
            wide.add_column(head, justify="right", no_wrap=True, style=style)
        columns = [column(m) for m in models]
        for i, name in enumerate(names):
            _row(wide, name, *(cells[i] for cells in columns))
        narrow: list[RenderableType] = []  # one small table per model when the wide one won't fit
        for m, cells in zip(models, columns, strict=True):
            title = str(m["tag"]) + ("  ·  delivered" if m.get("delivered") else "")
            small = _table(title)
            small.add_column("Metric", overflow="fold")
            small.add_column("Value", justify="right", overflow="fold")
            for name, cell in zip(names, cells, strict=True):
                _row(small, name, cell)
            narrow += [small, Text("")]
        label = Text(str(group.get("label") or ""), style="heading")
        parts += [Text(""), label, _Fit(wide, Group(*narrow))]
        for m in models:
            if m.get("note"):
                parts.append(Text(f"Note on {m['tag']}: {m['note']}.", style="muted"))
    parts += [Text(""), Text("↓ lower is better", style="muted")]
    return Group(*parts)


class _Fit:
    """``wide`` when it fits the terminal without cropping a cell, else ``narrow``."""

    def __init__(self, wide: RenderableType, narrow: RenderableType) -> None:
        self.wide, self.narrow = wide, narrow

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        need = Measurement.get(console, options.update(width=10_000), self.wide).maximum
        yield self.wide if need <= options.max_width else self.narrow


# --- models, examples, history, help, facts --------------------------------------------------
def models_table(listing: dict, current: object, locked: bool) -> RenderableType:
    """Sources (labels, never addresses), their state and models; current and delivered marked."""
    from bist_harness.harness.model_card import DEPLOYED_TAG

    if isinstance(current, Mapping):
        cur_source, cur_model = current.get("source"), current.get("model")
    elif isinstance(current, (tuple, list)) and len(current) == 2:
        cur_source, cur_model = current
    else:
        cur_source, cur_model = None, None

    def same(name: str, tag: object) -> bool:
        return bool(tag) and name in (tag, f"{tag}:latest")

    table = _table("Models")
    table.add_column("Source", no_wrap=True)
    table.add_column("Id", no_wrap=True, style="muted")
    table.add_column("State", no_wrap=True)
    table.add_column("Model", no_wrap=True)
    table.add_column("", no_wrap=True)
    for source in listing.get("sources") or []:
        sid = str(source.get("id") or "")
        label = Text(str(source.get("label") or sid))
        ready = source.get("state") == "ready"
        state = (
            Text(f"{DOT} ready", style="ok") if ready else Text(f"{BAD} unreachable", style="bad")
        )
        names = list(source.get("models") or [])
        if not names:
            _row(table, label, sid, state, Text("no models listed", style="muted"), "")
            continue
        for i, name in enumerate(names):
            marks = Text()
            if sid == cur_source and same(name, cur_model):
                marks.append("current", style="accent")
            if same(name, DEPLOYED_TAG):
                marks.append(("  " if marks else "") + "delivered", style="muted")
            first = i == 0
            _row(
                table,
                label if first else "",
                sid if first else "",
                state if first else "",
                name,
                marks,
            )
    note = (
        Text("Model is locked for the presentation.", style="muted")
        if locked
        else Text.assemble(("/model <source> <model>", "accent"), (" switches the model", "muted"))
    )
    return Group(table, Text(""), note)


def examples_table(rows: Iterable[Mapping]) -> RenderableType:
    """The recorded examples (``n``, ``question``, ``outcome``, ``model``): no model call."""
    table = _table("Recorded examples (no model call)")
    table.add_column("#", justify="right", no_wrap=True, style="accent")
    table.add_column("Question", ratio=1, overflow="fold")
    table.add_column("Outcome", no_wrap=True)
    table.add_column("Model", no_wrap=True, style="muted")
    count = 0
    for row in rows:
        count += 1
        _row(
            table,
            str(row.get("n", count)),
            Text(str(row.get("question") or "")),
            row.get("outcome_tr") or labels.outcome_tr(row.get("outcome")),
            str(row.get("model") or DASH),
        )
    if not count:
        return Text("No recorded examples found.", style="muted")
    hint = Text.assemble(("/examples <n>", "accent"), (" shows one from its record", "muted"))
    return Group(table, Text(""), hint)


def history_table(rows: Iterable[Mapping]) -> RenderableType:
    """This session's questions (``question``, ``outcome``, ``analysis_id``, ``seconds``)."""
    table = _table("This session")
    table.add_column("#", justify="right", no_wrap=True, style="muted")
    table.add_column("Question", ratio=1, overflow="fold")
    table.add_column("Outcome", no_wrap=True)
    table.add_column("Analysis", no_wrap=True, style="muted")
    table.add_column("Time", justify="right", no_wrap=True, style="muted")
    count = 0
    for row in rows:
        count += 1
        seconds = row.get("seconds")
        _row(
            table,
            str(count),
            Text(str(row.get("question") or "")),
            row.get("outcome_tr") or labels.outcome_tr(row.get("outcome")),
            str(row.get("analysis_id") or DASH),
            _elapsed(seconds) if isinstance(seconds, (int, float)) else DASH,
        )
    if not count:
        return Text("No questions yet in this session.", style="muted")
    return table


def help_table(commands: object) -> RenderableType:
    """The slash commands: a mapping or list of objects (or dicts) with ``name``,
    ``args_hint`` and ``help``."""
    items = list(commands.values()) if isinstance(commands, Mapping) else list(commands or [])
    table = _table("Commands")
    table.add_column("Command", no_wrap=True)
    table.add_column("What it does", ratio=1)
    for item in items:
        name = str(_field(item, "name", 0) or "")
        hint = _field(item, "args_hint", 1)
        cell = Text(name, style="accent")
        if hint:
            cell.append(f" {hint}", style="muted")
        _row(table, cell, Text(str(_field(item, "help", 2) or "")))
    footer = Text("Anything else you type is a question for the harness.", style="muted")
    return Group(table, Text(""), footer)


def facts_panel(text: str) -> RenderableType:
    """The recorded project facts (``demo.facts_text``), verbatim; section titles in bold."""
    body = Text(str(text))
    at = 0
    for line in body.plain.splitlines(keepends=True):
        if line.startswith("===") and line.rstrip().endswith("==="):
            body.stylize("heading", at, at + len(line.rstrip()))
        elif line.startswith("(source:"):
            body.stylize("muted", at, at + len(line.rstrip()))
        at += len(line)
    panel = Panel(
        body,
        title=Text("Project facts", style="brand"),
        title_align="left",
        box=box.ROUNDED,
        border_style="border",
        padding=(1, 2),
    )
    return Constrain(panel, READ_WIDTH)

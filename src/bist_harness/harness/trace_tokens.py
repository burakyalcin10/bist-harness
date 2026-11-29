"""CSE-481 Engineering Economics — Educational use only. Not investment advice.

Token breakdown of one analysis trace: tokens per model call, the state each call belongs to,
and the tokens of the model call that chose each tool. Pure function over the dict that
``trace_export.export_analysis`` returns; it never raises on missing keys.
"""

from __future__ import annotations


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _state_events(export: dict) -> list[dict]:
    ts = export.get("timestamps")
    events = ts.get("events") if isinstance(ts, dict) else None
    return [e for e in (events or []) if isinstance(e, dict) and e.get("kind") == "state"]


def _state_for(call: dict, states: list[dict]) -> str | None:
    if not states:
        return None
    t_end = call.get("t_end") or call.get("t_start")
    if isinstance(t_end, str):
        for event in states:
            t = event.get("t")
            if isinstance(t, str) and t >= t_end:
                return event.get("state")
    return states[-1].get("state")


def _chosen(call: dict) -> list[str]:
    response = call.get("response")
    raw = response.get("tool_calls") if isinstance(response, dict) else None
    names = []
    for item in raw if isinstance(raw, list) else []:
        name = item.get("name") if isinstance(item, dict) else None
        if isinstance(name, str):
            names.append(name)
    return names


def token_summary(export: dict) -> dict | None:
    """Per-call and per-tool token breakdown; ``None`` when ``calls`` is missing or not a list."""
    raw_calls = export.get("calls")
    if not isinstance(raw_calls, list):
        return None  # missing or corrupt ``calls``: no data, never a raise
    states = _state_events(export)

    calls: list[dict] = []
    chosen: list[list[str]] = []
    prompt_sum = completion_sum = 0
    complete = True
    for n, call in enumerate(raw_calls, start=1):
        call = call if isinstance(call, dict) else {}
        raw_tokens = call.get("tokens")
        tokens = raw_tokens if isinstance(raw_tokens, dict) else {}
        prompt = _int_or_none(tokens.get("prompt"))
        completion = _int_or_none(tokens.get("completion"))
        total = prompt + completion if prompt is not None and completion is not None else None
        if total is None or call.get("error"):
            complete = False
        prompt_sum += prompt or 0
        completion_sum += completion or 0
        names = _chosen(call)
        chosen.append(list(names))
        calls.append(
            {
                "n": n,
                "state": _state_for(call, states),
                "prompt": prompt,
                "completion": completion,
                "total": total,
                "tools": names,
                "error": call.get("error"),
            }
        )

    tools: list[dict] = []
    rows = [r for r in (export.get("tool_calls") or []) if isinstance(r, dict)]

    def _seq(r: dict) -> int:
        seq = r.get("seq")
        return seq if isinstance(seq, int) else 0

    rows.sort(key=_seq)
    unmatched = [list(names) for names in chosen]
    for row in rows:
        source = row.get("source")
        entry = {
            "seq": row.get("seq"),
            "state": row.get("state"),
            "tool": row.get("tool"),
            "source": source,
            "call": None,
            "tokens": 0 if source == "harness" else None,
            "shared_with": 0,
        }
        if source == "model":
            for index, pending in enumerate(unmatched):
                if entry["tool"] in pending:
                    pending.remove(entry["tool"])
                    entry["call"] = index + 1
                    entry["tokens"] = calls[index]["total"]
                    entry["shared_with"] = len(chosen[index]) - 1
                    break
        tools.append(entry)

    return {
        "calls": calls,
        "tools": tools,
        "totals": {
            "prompt": prompt_sum,
            "completion": completion_sum,
            "total": prompt_sum + completion_sum,
            "calls": len(calls),
            "complete": complete,
        },
    }

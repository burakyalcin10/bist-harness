/* CSE-481 Engineering Economics — Educational use only. Not investment advice.
 * The trace page. Two views on one page:
 *   /trace         runs view: a sortable, searchable table of the traced questions (/api/traces)
 *   /trace#AN-…    trace view: the run tree of one question with a waterfall on a shared time
 *                  axis, and the selected node in tabs (Input / Output / Metadata, root also
 *                  Tokens), from /api/trace?id=AN-….
 * Read-only. Questions, answers, model messages and tool output are user or model text, so every
 * string goes in through textContent; the only styles written from here are bar positions and the
 * tree indent through the CSSOM (allowed by style-src 'self'). */
(function () {
  "use strict";

  var ID = /^AN-[0-9a-f]{12}$/;
  var DASH = "—";
  var LONG_TEXT = 600; // characters of a system prompt shown before it is collapsed
  var PARTIAL = "At least this many: some counts were not reported";
  var COLUMNS = [
    { key: "question", label: "Question", text: true },
    { key: "source", label: "Source", text: true },
    { key: "outcome", label: "Outcome", text: true },
    { key: "model", label: "Model", text: true },
    { key: "started", label: "Started" },
    { key: "latency", label: "Latency", num: true },
    { key: "tokens", label: "Tokens", num: true },
  ];

  var runsView = document.getElementById("runs");
  var traceView = document.getElementById("trace");
  var countEl = document.getElementById("count");
  var refreshBtn = document.getElementById("refresh");
  var searchEl = document.getElementById("search");
  var headRow = document.getElementById("runhead");
  var rowsEl = document.getElementById("rows");
  var tableWrap = document.querySelector(".rwrap");
  var listState = document.getElementById("liststate");
  var backLink = document.getElementById("back");
  var titleEl = document.getElementById("trace-h");
  var chipsEl = document.getElementById("chips");
  var traceBody = document.getElementById("tracebody");
  var sourceBtns = document.querySelectorAll(".segbtn");

  var runs = null; // the rows of /api/traces once loaded
  var runsCount = 0;
  var sortKey = "started";
  var sortDir = "descending";
  var query = "";
  var sourceFilter = "all";
  var listTicket = 0; // a newer request makes an older answer stale
  var detailTicket = 0;
  var shownRoute = null; // "" for the runs view, the id for a trace view
  var lastOpened = null; // the run to put the focus back on when the runs view returns
  var view = null; // the open trace: data, tree, flat rows, selection, expansion, tab

  // ---- small helpers -------------------------------------------------------------------------
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function isCount(n) {
    return typeof n === "number" && isFinite(n) && Math.floor(n) === n;
  }

  function fmt(n) {
    return isCount(n) ? n.toLocaleString("en-US") : DASH;
  }

  function tokenText(n, complete) {
    if (!isCount(n)) return DASH;
    return (complete === false ? "≥" : "") + fmt(n);
  }

  function when(iso) {
    if (!iso) return DASH;
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return d.toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
  }

  // local time of day with milliseconds, for the timing of one call
  function clock(ms) {
    if (ms === null || ms === undefined) return DASH;
    var d = new Date(ms);
    var pad = function (n, w) {
      var s = String(n);
      while (s.length < w) s = "0" + s;
      return s;
    };
    return (
      d.toLocaleDateString(undefined, { dateStyle: "short" }) +
      " " +
      pad(d.getHours(), 2) +
      ":" +
      pad(d.getMinutes(), 2) +
      ":" +
      pad(d.getSeconds(), 2) +
      "." +
      pad(d.getMilliseconds(), 3)
    );
  }

  // runs table: seconds with one decimal
  function seconds(ms) {
    return typeof ms === "number" && isFinite(ms) ? (ms / 1000).toFixed(1) + " s" : DASH;
  }

  // tree: short spans in ms, the rest in seconds
  function dur(ms) {
    if (typeof ms !== "number" || !isFinite(ms)) return DASH;
    if (ms < 1000) return Math.round(ms) + " ms";
    return (ms / 1000).toFixed(ms < 10000 ? 2 : 1) + " s";
  }

  function surfaceLabel(surface) {
    if (surface === "cli") return "CLI";
    if (surface === "ui") return "UI";
    return DASH;
  }

  function surfaceText(surface) {
    if (surface === "cli") return "CLI (asked in the terminal)";
    if (surface === "ui") return "UI (asked on the web page)";
    return "Not recorded";
  }

  function modelTag(model) {
    if (model && typeof model === "object") return model.tag || model.name || DASH;
    return model || DASH;
  }

  function json(value) {
    try {
      var text = JSON.stringify(value);
      return text === undefined ? String(value) : text;
    } catch (e) {
      return String(value);
    }
  }

  // pretty JSON for objects, and for strings that hold JSON; any other string as it is
  function pretty(value) {
    if (value === undefined) return "";
    if (typeof value === "string") {
      var trimmed = value.trim();
      if (trimmed.charAt(0) === "{" || trimmed.charAt(0) === "[") {
        try {
          return JSON.stringify(JSON.parse(trimmed), null, 2);
        } catch (e) {
          return value;
        }
      }
      return value;
    }
    try {
      var text = JSON.stringify(value, null, 2);
      return text === undefined ? String(value) : text;
    } catch (e) {
      return String(value);
    }
  }

  // A state's detail as one line, like the CLI's render._scalars: "key: value" for scalar
  // fields joined with " · ", nested values as compact JSON; nothing for an empty detail.
  function detailText(detail) {
    if (detail === null || detail === undefined || detail === "") return "";
    if (typeof detail !== "object") return String(detail);
    if (Array.isArray(detail)) return detail.length ? json(detail) : "";
    var parts = [];
    Object.keys(detail).forEach(function (key) {
      var value = detail[key];
      var text = value !== null && typeof value === "object" ? json(value) : String(value);
      parts.push(key + ": " + text);
    });
    return parts.join(" · ");
  }

  function getJSON(url) {
    return fetch(url, { cache: "no-store", headers: { Accept: "application/json" } }).then(
      function (resp) {
        return resp
          .json()
          .catch(function () {
            return {};
          })
          .then(function (body) {
            return { status: resp.status, ok: resp.ok, body: body || {} };
          });
      }
    );
  }

  function hashId() {
    var raw = (location.hash || "").replace(/^#/, "");
    try {
      return decodeURIComponent(raw);
    } catch (e) {
      return raw; // a malformed escape is just an unknown id
    }
  }

  // ---- the run tree (pure: data in, nodes out) -----------------------------------------------
  // ISO stamp -> epoch milliseconds, or null
  function tms(iso) {
    if (typeof iso !== "string" || !iso) return null;
    var t = Date.parse(iso);
    return isNaN(t) ? null : t;
  }

  // the steps the tree always shows; every other status (NOT_APPLICABLE, SKIPPED, …) waits
  // behind "Show skipped steps"
  function isShownStatus(status) {
    return status === "RAN" || status === "FAILED";
  }

  // Root "Analysis" -> one node per state in trail order (RAN/FAILED; the rest only when asked)
  // -> under each state its model calls (tokens.calls with that state, in order), then its tool
  // calls (tool_calls with that state, by seq). A state runs from the previous state event (or
  // the trace start) to its own event; a model call from t_start to t_end; a tool call has only
  // its time, so it is a point (`at`) and never a duration. When a state runs more than once, a
  // call or tool joins the run whose time holds its t_start / t (else the first run). Anything
  // whose state is not in the tree hangs under the root. Node ids are stable, so a rebuild keeps
  // selection and expansion.
  function buildTree(data, showSkipped) {
    var counted = function (n) {
      return typeof n === "number" && isFinite(n);
    };
    var ts = (data && data.timestamps) || {};
    var tokens = data && data.tokens && typeof data.tokens === "object" ? data.tokens : null;
    var totals = (tokens && tokens.totals) || {};
    var make = function (id, type, kind, name) {
      return {
        id: id, type: type, kind: kind, name: name, start: null, end: null, duration: null,
        at: null, tokens: null, complete: true, children: [],
      };
    };
    var span = function (node, start, end) {
      node.start = start;
      node.end = end;
      node.duration = start !== null && end !== null ? Math.max(0, end - start) : null;
    };

    var root = make("root", "CHAIN", "root", "Analysis");
    root.ref = data;
    span(root, tms(ts.trace_start), tms(ts.analysis_end));
    root.tokens = counted(totals.total) ? totals.total : null;
    root.complete = totals.complete !== false;

    var stateEvents = (Array.isArray(ts.events) ? ts.events : []).filter(function (e) {
      return e && e.kind === "state";
    });
    var used = Object.create(null); // state name -> events of it already matched
    var byState = Object.create(null); // state name -> its nodes in the tree, in trail order
    var trail = Array.isArray(data && data.trail) ? data.trail : [];
    trail.forEach(function (rec, i) {
      rec = rec || {};
      var node = make("s" + i, "CHAIN", "state", rec.state || "—");
      node.status = rec.status;
      node.ref = rec;
      if (rec.status !== "NOT_APPLICABLE") {
        // the k-th event of this state belongs to this record (a hidden step still uses its event)
        var k = used[rec.state] || 0;
        used[rec.state] = k + 1;
        var seen = 0;
        for (var j = 0; j < stateEvents.length; j++) {
          if (stateEvents[j].state !== rec.state) continue;
          if (seen === k) {
            span(node, j > 0 ? tms(stateEvents[j - 1].t) : root.start, tms(stateEvents[j].t));
            break;
          }
          seen++;
        }
      }
      if (!isShownStatus(rec.status) && !showSkipped) return;
      root.children.push(node);
      if (rec.state) (byState[rec.state] = byState[rec.state] || []).push(node);
    });
    // the run of `state` whose time holds `t`; else its first run; else the root
    var home = function (state, t) {
      var runs = state ? byState[state] : null;
      if (!runs) return root;
      if (t !== null) {
        for (var r = 0; r < runs.length; r++) {
          if (runs[r].start !== null && runs[r].end !== null && runs[r].start <= t && t <= runs[r].end) {
            return runs[r];
          }
        }
      }
      return runs[0];
    };

    var calls = Array.isArray(data && data.calls) ? data.calls : [];
    var perCall = tokens && Array.isArray(tokens.calls) ? tokens.calls : null;
    var n = perCall ? perCall.length : calls.length;
    for (var i = 0; i < n; i++) {
      var tc = (perCall && perCall[i]) || {};
      var call = calls[i] || {};
      var llm = make("c" + i, "LLM", "llm", "Model call " + (i + 1));
      llm.ref = call;
      llm.count = tc;
      llm.state = tc.state || null;
      span(llm, tms(call.t_start), tms(call.t_end));
      llm.tokens = counted(tc.total) ? tc.total : null;
      llm.complete = llm.tokens !== null;
      llm.error = call.error || tc.error || null;
      home(tc.state, llm.start).children.push(llm);
    }

    var shares = Object.create(null); // seq -> its row in tokens.tools
    (tokens && Array.isArray(tokens.tools) ? tokens.tools : []).forEach(function (row) {
      if (row && counted(row.seq)) shares[row.seq] = row;
    });
    var tools = (Array.isArray(data && data.tool_calls) ? data.tool_calls : []).filter(Boolean);
    tools = tools.slice().sort(function (a, b) {
      var x = counted(a.seq) ? a.seq : Number.MAX_VALUE;
      var y = counted(b.seq) ? b.seq : Number.MAX_VALUE;
      return x - y;
    });
    tools.forEach(function (t, idx) {
      var node = make("t" + (counted(t.seq) ? t.seq : "x" + idx), "TOOL", "tool", t.tool || "tool");
      node.ref = t;
      node.source = t.source;
      node.at = tms(t.t);
      node.share = counted(t.seq) && t.seq in shares ? shares[t.seq] : null;
      home(t.state, node.at).children.push(node);
    });

    // a state's tokens are its model calls' (the tools it ran share those, so they are not added)
    root.children.forEach(function (s) {
      if (s.kind !== "state" || s.status === "NOT_APPLICABLE") return;
      var sum = 0;
      var any = false;
      var missing = false;
      s.children.forEach(function (c) {
        if (c.type !== "LLM") return;
        if (c.tokens === null) missing = true;
        else {
          sum += c.tokens;
          any = true;
        }
      });
      s.tokens = missing && !any ? null : sum;
      s.complete = !missing;
    });
    return root;
  }

  // depth-first rows with their depth, parent and place among siblings
  function flatten(root) {
    var rows = [];
    var walk = function (node, depth, parent, pos, size) {
      rows.push({ node: node, depth: depth, parent: parent, pos: pos, size: size });
      node.children.forEach(function (child, i) {
        walk(child, depth + 1, node, i + 1, node.children.length);
      });
    };
    walk(root, 0, null, 1, 1);
    return rows;
  }

  // ---- runs view -----------------------------------------------------------------------------
  function countLine(count, shown) {
    var word = count === 1 ? " run" : " runs";
    if (shown < count) return fmt(shown) + " of " + fmt(count) + word;
    return fmt(count) + word;
  }

  function listMessage(text, withRetry) {
    clear(listState);
    var p = el("p", "tempty", text);
    p.appendChild(document.createTextNode(" "));
    if (withRetry) {
      var retry = el("button", "linkbtn", "Retry");
      retry.type = "button";
      retry.addEventListener("click", loadList);
      p.appendChild(retry);
    } else {
      var link = el("a", "tlink", "Ask one on the main page.");
      link.href = "/";
      p.appendChild(link);
    }
    listState.appendChild(p);
    listState.hidden = false;
  }

  function sortValue(row, key) {
    switch (key) {
      case "question":
        return (row.question || "").toLowerCase();
      case "source":
        return row.surface ? surfaceLabel(row.surface) : null;
      case "outcome":
        return row.outcome ? String(row.outcome).toLowerCase() : null;
      case "model":
        return row.model ? String(row.model).toLowerCase() : null;
      case "started":
        return tms(row.started || row.created_at);
      case "latency":
        return isCount(row.latency_ms) ? row.latency_ms : null;
      case "tokens":
        return isCount(row.total) ? row.total : null;
    }
    return null;
  }

  function sortedRuns() {
    var q = query.trim().toLowerCase();
    var rows = (runs || []).filter(function (row) {
      if (sourceFilter !== "all" && row.surface !== sourceFilter) return false;
      return !q || String(row.question || "").toLowerCase().indexOf(q) >= 0;
    });
    var sign = sortDir === "ascending" ? 1 : -1;
    return rows
      .map(function (row, i) {
        return { row: row, i: i, v: sortValue(row, sortKey) };
      })
      .sort(function (a, b) {
        if (a.v === null && b.v === null) return a.i - b.i;
        if (a.v === null) return 1; // empty values always last
        if (b.v === null) return -1;
        if (a.v < b.v) return -sign;
        if (a.v > b.v) return sign;
        return a.i - b.i;
      })
      .map(function (x) {
        return x.row;
      });
  }

  function renderHead() {
    clear(headRow);
    COLUMNS.forEach(function (col) {
      var th = el("th", "c-" + col.key + (col.num ? " num" : ""));
      th.scope = "col";
      if (col.key === sortKey) th.setAttribute("aria-sort", sortDir);
      var btn = el("button", "sortbtn");
      btn.type = "button";
      btn.appendChild(el("span", null, col.label));
      var mark = el("span", "sorti");
      mark.setAttribute("aria-hidden", "true");
      btn.appendChild(mark);
      btn.addEventListener("click", function () {
        if (sortKey === col.key) {
          sortDir = sortDir === "ascending" ? "descending" : "ascending";
        } else {
          sortKey = col.key;
          sortDir = col.text ? "ascending" : "descending"; // words A→Z, numbers and times high first
        }
        renderHead();
        renderRuns();
        var again = headRow.querySelector(".c-" + col.key + " .sortbtn");
        if (again) again.focus();
      });
      th.appendChild(btn);
      headRow.appendChild(th);
    });
  }

  function open(id) {
    if (ID.test(id)) lastOpened = id; // it later goes into a selector: only well-formed ids
    if (hashId() === id) route(true);
    else location.hash = id;
  }

  function renderRuns() {
    clear(rowsEl);
    tableWrap.hidden = runs === null || !runs.length;
    if (runs === null) return;
    var rows = sortedRuns();
    var line = countLine(runsCount, runs.length);
    if (rows.length !== runs.length) line += " · " + fmt(rows.length) + " shown";
    countEl.textContent = line;
    if (!runs.length) return;
    if (!rows.length) {
      var none = el("tr", "rnone");
      var td = el("td", null, "No runs match the search and filter.");
      td.colSpan = COLUMNS.length;
      none.appendChild(td);
      rowsEl.appendChild(none);
      return;
    }
    var frag = document.createDocumentFragment();
    rows.forEach(function (row) {
      var tr = el("tr", "rrow");
      tr.dataset.id = row.analysis_id;

      var q = el("td", "c-question");
      var link = el("a", "rq", row.question || DASH);
      link.href = "#" + row.analysis_id;
      link.title = row.question || "";
      q.appendChild(link);
      tr.appendChild(q);

      var src = el("td", "c-source");
      var chip = el("span", "srcchip" + (row.surface ? "" : " none"), surfaceLabel(row.surface));
      chip.title = surfaceText(row.surface);
      src.appendChild(chip);
      tr.appendChild(src);

      tr.appendChild(el("td", "c-outcome", row.outcome || DASH));
      tr.appendChild(el("td", "c-model mono", row.model || DASH));

      var started = row.started || row.created_at;
      var tdTime = el("td", "c-started");
      var time = el("time", null, when(started));
      if (started) time.dateTime = started;
      tdTime.appendChild(time);
      tr.appendChild(tdTime);

      tr.appendChild(el("td", "c-latency num mono", seconds(row.latency_ms)));
      var tok = el("td", "c-tokens num mono", tokenText(row.total, row.complete));
      if (row.complete === false) tok.title = PARTIAL;
      tr.appendChild(tok);

      tr.addEventListener("click", function (e) {
        if (e.target.closest && e.target.closest("a")) return; // the link opens it itself
        open(row.analysis_id);
      });
      link.addEventListener("click", function (e) {
        if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        open(row.analysis_id);
      });
      frag.appendChild(tr);
    });
    rowsEl.appendChild(frag);
  }

  function loadList() {
    var ticket = ++listTicket;
    refreshBtn.disabled = true;
    refreshBtn.setAttribute("aria-busy", "true");
    if (runs === null) countEl.textContent = "Loading the runs…";
    return getJSON("/api/traces")
      .then(function (res) {
        if (ticket !== listTicket) return;
        if (!res.ok || !Array.isArray(res.body.traces)) throw new Error("bad answer");
        runs = res.body.traces;
        runsCount = isCount(res.body.count) ? res.body.count : runs.length;
        listState.hidden = true;
        renderRuns();
        if (!runs.length) listMessage("No runs yet.", false);
      })
      .catch(function () {
        if (ticket !== listTicket) return;
        runs = null;
        clear(rowsEl);
        countEl.textContent = "The traces are not available.";
        listMessage("Could not load the traces.", true);
      })
      .then(function () {
        if (ticket !== listTicket) return;
        refreshBtn.disabled = false;
        refreshBtn.removeAttribute("aria-busy");
      });
  }

  // ---- trace view: shared pieces -------------------------------------------------------------
  function scroller(table) {
    var wrap = el("div", "tscroll");
    wrap.tabIndex = 0; // a wide table can be scrolled with the keyboard
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", table.caption ? table.caption.textContent : "Table");
    wrap.appendChild(table);
    return wrap;
  }

  function table(caption, heads, numeric) {
    var t = el("table", "ttable");
    t.appendChild(el("caption", "sr", caption));
    var thead = el("thead");
    var tr = el("tr");
    heads.forEach(function (h, i) {
      var th = el("th", numeric.indexOf(i) >= 0 ? "num" : null, h);
      th.scope = "col";
      tr.appendChild(th);
    });
    thead.appendChild(tr);
    t.appendChild(thead);
    t.appendChild(el("tbody"));
    return t;
  }

  function cell(tr, text, cls) {
    var td = el("td", cls || null, text);
    tr.appendChild(td);
    return td;
  }

  // label/value pairs in a wrapping grid; [label, value, token] — tokens never break mid-word
  function facts(pairs) {
    var dl = el("dl", "dfacts");
    pairs.forEach(function (p) {
      var pair = el("div", "dfact");
      pair.appendChild(el("dt", null, p[0]));
      var empty = p[1] === undefined || p[1] === null || p[1] === "";
      pair.appendChild(el("dd", p[2] && !empty ? "token" : null, empty ? DASH : p[1]));
      dl.appendChild(pair);
    });
    return dl;
  }

  function block(label, text, cls) {
    var wrap = el("div", "blk");
    wrap.appendChild(el("p", "blabel", label));
    wrap.appendChild(el("pre", "tcode" + (cls ? " " + cls : ""), text));
    return wrap;
  }

  function note(text) {
    return el("p", "dnote", text);
  }

  function shareCell(tr, callTotal, questionTotal) {
    var td = el("td", "share");
    if (!isCount(callTotal) || !isCount(questionTotal) || questionTotal <= 0) {
      td.appendChild(el("span", "pct", DASH));
      tr.appendChild(td);
      return;
    }
    var share = Math.max(0, Math.min(1, callTotal / questionTotal));
    var pct = share > 0 && share < 0.005 ? "<1%" : Math.round(share * 100) + "%";
    td.title = fmt(callTotal) + " of " + fmt(questionTotal) + " tokens";
    var bar = el("span", "bar");
    bar.setAttribute("aria-hidden", "true");
    var fill = el("span", "fill");
    fill.style.width = (share * 100).toFixed(1) + "%";
    if (share === 0) fill.classList.add("zero");
    bar.appendChild(fill);
    td.appendChild(bar);
    td.appendChild(el("span", "pct", pct));
    tr.appendChild(td);
  }

  function toolNote(share) {
    if (!share) return "";
    var shared = isCount(share.shared_with) ? share.shared_with : 0;
    if (share.source === "harness") return "0 · harness tool";
    if (shared > 0) return "shared by " + (shared + 1) + " tools";
    return "";
  }

  // the root's Tokens tab: per model call with share bars, then per tool call
  function tokensTab(tokens) {
    var s = el("div", "tabbody");
    if (!tokens || typeof tokens !== "object") {
      s.appendChild(note("No token counts were stored for this analysis."));
      return s;
    }
    var totals = tokens.totals || {};
    var complete = totals.complete !== false;
    var calls = Array.isArray(tokens.calls) ? tokens.calls : [];

    var t = table("Tokens per model call", ["#", "Step", "Tools", "In", "Out", "Total", "Share"], [0, 3, 4, 5]);
    var body = t.tBodies[0];
    calls.forEach(function (call) {
      var tr = el("tr");
      cell(tr, call.n, "num muted");
      cell(tr, call.state || DASH, "tstep");
      var tools = cell(tr, (call.tools || []).join(", ") || DASH, "muted wrap");
      if (call.error) {
        tools.appendChild(document.createTextNode(" "));
        var err = typeof call.error === "string" ? call.error : json(call.error);
        tools.appendChild(el("span", "bad", "error: " + err));
      }
      cell(tr, fmt(call.prompt), "num");
      cell(tr, fmt(call.completion), "num");
      cell(tr, fmt(call.total), "num strong");
      shareCell(tr, call.total, totals.total);
      body.appendChild(tr);
    });
    if (!calls.length) {
      var none = el("tr");
      var td = cell(none, "No model calls.", "muted");
      td.colSpan = 7;
      body.appendChild(none);
    }
    var foot = el("tfoot");
    var tr = el("tr");
    var th = el("th", null, "Total");
    th.scope = "row";
    th.colSpan = 3;
    tr.appendChild(th);
    cell(tr, fmt(totals.prompt), "num");
    cell(tr, fmt(totals.completion), "num");
    var total = cell(tr, (complete ? "" : "≥") + fmt(totals.total), "num");
    if (!complete) total.title = PARTIAL;
    cell(tr, isCount(totals.calls) ? totals.calls + (totals.calls === 1 ? " call" : " calls") : "", "muted calls");
    foot.appendChild(tr);
    t.appendChild(foot);
    s.appendChild(scroller(t));
    if (!complete) s.appendChild(note("≥ — some counts were not reported, so the total is a lower bound."));

    var rows = Array.isArray(tokens.tools) ? tokens.tools : [];
    if (rows.length) {
      var tt = table("Tokens per tool call", ["Seq", "Tool", "Step", "Tokens", "Note"], [0, 3]);
      var tb = tt.tBodies[0];
      rows.forEach(function (row) {
        var r = el("tr");
        cell(r, row.seq, "num muted");
        cell(r, row.tool || DASH, "ttool");
        cell(r, row.state || DASH, "muted tstep");
        cell(r, fmt(row.tokens), "num");
        cell(r, toolNote(row), "muted");
        tb.appendChild(r);
      });
      s.appendChild(el("h3", "dsub", "Per tool call"));
      s.appendChild(scroller(tt));
      s.appendChild(
        note("A tool call is charged the tokens of the model call that chose it; tools chosen together share one call.")
      );
    }
    return s;
  }

  function paragraphs(text, cls) {
    var box = el("div", cls);
    String(text)
      .split(/\n\s*\n/)
      .forEach(function (para) {
        if (para.trim()) box.appendChild(el("p", null, para.trim()));
      });
    return box;
  }

  function messageText(content) {
    if (content === null || content === undefined) return "";
    if (typeof content === "string") return content;
    if (Array.isArray(content)) {
      return content
        .map(function (part) {
          return part && typeof part === "object" && typeof part.text === "string" ? part.text : pretty(part);
        })
        .join("\n");
    }
    return pretty(content);
  }

  function roleName(role) {
    var r = String(role || "message");
    return r.charAt(0).toUpperCase() + r.slice(1);
  }

  function chosenCalls(list) {
    var wrap = el("div", "chosen");
    list.forEach(function (tc) {
      tc = tc || {};
      var fn = tc["function"] && typeof tc["function"] === "object" ? tc["function"] : tc;
      var item = el("div", "blk");
      var head = el("p", "blabel");
      head.appendChild(el("span", "ntype t-tool", "TOOL"));
      head.appendChild(el("span", "mono strongname", fn.name || DASH));
      item.appendChild(head);
      item.appendChild(el("pre", "tcode", pretty(fn.arguments === undefined ? {} : fn.arguments)));
      wrap.appendChild(item);
    });
    return wrap;
  }

  // ---- node tabs -----------------------------------------------------------------------------
  function llmInput(node) {
    var s = el("div", "tabbody");
    var msgs = Array.isArray(node.ref.messages) ? node.ref.messages : [];
    if (!msgs.length) s.appendChild(note("No messages were stored for this call."));
    msgs.forEach(function (m) {
      m = m || {};
      var text = messageText(m.content);
      var role = roleName(m.role);
      var box;
      if (m.role === "system" && text.length > LONG_TEXT) {
        box = el("details", "msg long");
        var sum = el("summary", "mrole", role + " · " + fmt(text.length) + " characters");
        box.appendChild(sum);
      } else {
        box = el("div", "msg");
        box.appendChild(el("p", "mrole", role));
      }
      box.classList.add("r-" + String(m.role || "other").replace(/[^a-z]/gi, ""));
      box.appendChild(el("pre", "mtext", text || DASH));
      if (Array.isArray(m.tool_calls) && m.tool_calls.length) box.appendChild(chosenCalls(m.tool_calls));
      s.appendChild(box);
    });
    return s;
  }

  function llmOutput(node) {
    var s = el("div", "tabbody");
    var call = node.ref;
    if (node.error) {
      var err = el("div", "errbox");
      err.appendChild(el("p", "blabel", "Error"));
      err.appendChild(el("pre", "tcode", typeof node.error === "string" ? node.error : pretty(node.error)));
      s.appendChild(err);
    }
    var resp = call.response && typeof call.response === "object" ? call.response : null;
    if (!resp) {
      if (!node.error) s.appendChild(note("No response was stored for this call."));
      return s;
    }
    var content = messageText(resp.content);
    if (content) {
      var box = el("div", "msg r-assistant");
      box.appendChild(el("p", "mrole", "Assistant"));
      box.appendChild(el("pre", "mtext", pretty(content)));
      s.appendChild(box);
    }
    var chosen = Array.isArray(resp.tool_calls) ? resp.tool_calls : [];
    if (chosen.length) {
      s.appendChild(el("h3", "dsub", chosen.length === 1 ? "Chose 1 tool call" : "Chose " + chosen.length + " tool calls"));
      s.appendChild(chosenCalls(chosen));
    }
    if (!content && !chosen.length) s.appendChild(note("The response was empty."));
    return s;
  }

  function llmMeta(node) {
    var s = el("div", "tabbody");
    var call = node.ref;
    var params = call.params && typeof call.params === "object" ? call.params : {};
    var c = node.count || {};
    var show = function (v) {
      return v === undefined || v === null ? DASH : typeof v === "object" ? json(v) : String(v);
    };
    s.appendChild(
      facts([
        ["Model", call.model, true],
        ["API", call.api, true],
        ["Temperature", show(params.temperature), true],
        ["Seed", show(params.seed), true],
        ["num_ctx", show(params.num_ctx), true],
        ["Think", show(params.think), true],
        ["Started", clock(node.start), false],
        ["Latency", dur(node.duration), true],
        ["Tokens in", fmt(c.prompt), true],
        ["Tokens out", fmt(c.completion), true],
        ["Tokens total", fmt(c.total), true],
        ["Step", node.state, true],
      ])
    );
    var offered = Array.isArray(call.tools) ? call.tools : [];
    s.appendChild(block("Tools offered", offered.length ? offered.join(", ") : "none"));
    s.appendChild(
      block("Response format", params.response_format ? pretty(params.response_format) : "none (free text or tool calls)", "scroll")
    );
    return s;
  }

  function toolInput(node) {
    var s = el("div", "tabbody");
    var t = node.ref;
    if (t.allowed === false) s.appendChild(el("p", "flag bad", "Rejected: the harness did not allow this call."));
    s.appendChild(block("Arguments", pretty(t.arguments === undefined ? {} : t.arguments)));
    if (t.model_arguments !== undefined) {
      s.appendChild(block("The model's original arguments", pretty(t.model_arguments)));
      s.appendChild(note("The harness adjusted the arguments the model gave before it ran the tool."));
    }
    return s;
  }

  function toolOutput(node) {
    var s = el("div", "tabbody");
    var out = node.ref.output;
    if (out === undefined || out === null) {
      s.appendChild(note("No output was stored for this call."));
      return s;
    }
    var text = pretty(out);
    s.appendChild(block("Output · " + fmt(text.length) + " characters", text, "scroll"));
    return s;
  }

  function toolMeta(node) {
    var s = el("div", "tabbody");
    var t = node.ref;
    var share = node.share;
    var tok = DASH;
    if (share) {
      var extra = toolNote(share);
      tok = share.source === "harness" ? extra : fmt(share.tokens) + (extra ? " · " + extra : "");
    } else if (t.source === "harness") {
      tok = "0 · harness tool";
    }
    s.appendChild(
      facts([
        ["Source", t.source === "harness" ? "harness" : t.source || DASH, true],
        ["Allowed", t.allowed === false ? "no (rejected)" : t.allowed === true ? "yes" : DASH, true],
        ["State", t.state, true],
        ["Seq", t.seq, true],
        ["Time", clock(node.at), false],
        ["Tokens", tok, false],
      ])
    );
    if (share && isCount(share.call)) s.appendChild(note("Tokens are those of model call " + share.call + ", which chose this tool."));
    s.appendChild(note("A tool call is recorded with one time only, so the waterfall shows it as a point."));
    return s;
  }

  function stateOutput(node) {
    var s = el("div", "tabbody");
    var row = node.ref || {};
    var status = String(row.status || DASH);
    var p = el("p", "flag" + (/fail|block|reject|error/i.test(status) ? " bad" : ""), status);
    s.appendChild(p);
    var text = detailText(row.detail);
    s.appendChild(text ? block("Detail", text) : note("No detail was recorded for this step."));
    return s;
  }

  function stateMeta(node) {
    var s = el("div", "tabbody");
    var llm = 0;
    var tools = 0;
    node.children.forEach(function (c) {
      if (c.type === "LLM") llm++;
      else if (c.type === "TOOL") tools++;
    });
    s.appendChild(
      facts([
        ["Duration", dur(node.duration), true],
        ["Started", clock(node.start), false],
        ["Ended", clock(node.end), false],
        ["Model calls", llm, true],
        ["Tool calls", tools, true],
        ["Tokens", tokenText(node.tokens, node.complete), true],
      ])
    );
    if (node.status === "NOT_APPLICABLE") s.appendChild(note("This step did not apply to the question, so it has no time."));
    else s.appendChild(note("A step runs from the end of the step before it to its own end."));
    return s;
  }

  function rootInput(data) {
    var s = el("div", "tabbody");
    s.appendChild(el("p", "blabel", "Question"));
    s.appendChild(paragraphs(data.question || DASH, "prose"));
    return s;
  }

  function rootOutput(data) {
    var s = el("div", "tabbody");
    s.appendChild(el("p", "blabel", "Final answer" + (data.answer_by ? " · by the " + data.answer_by : "")));
    if (data.final_answer) s.appendChild(paragraphs(data.final_answer, "prose"));
    else s.appendChild(note("No answer was stored."));
    return s;
  }

  function rootMeta(data) {
    var s = el("div", "tabbody");
    s.appendChild(
      facts([
        ["Analysis", data.analysis_id, true],
        ["Model", modelTag(data.model), true],
        ["Outcome", data.outcome, true],
        ["Reference date", data.today, true],
        ["Snapshot", data.snapshot_id, true],
        ["Harness", data.harness_version, true],
        ["Source", surfaceText(data.surface), false],
        ["Answer by", data.answer_by, false],
        ["Started", clock(view.root.start), false],
        ["Latency", dur(view.root.duration), true],
      ])
    );
    return s;
  }

  function tabsFor(node) {
    return node.kind === "root" ? ["Input", "Output", "Metadata", "Tokens"] : ["Input", "Output", "Metadata"];
  }

  function tabContent(node, tab) {
    var data = view.data;
    if (node.kind === "root") {
      if (tab === "Input") return rootInput(data);
      if (tab === "Output") return rootOutput(data);
      if (tab === "Metadata") return rootMeta(data);
      return tokensTab(data.tokens);
    }
    if (node.type === "LLM") {
      if (tab === "Input") return llmInput(node);
      if (tab === "Output") return llmOutput(node);
      return llmMeta(node);
    }
    if (node.type === "TOOL") {
      if (tab === "Input") return toolInput(node);
      if (tab === "Output") return toolOutput(node);
      return toolMeta(node);
    }
    if (tab === "Input") {
      var s = el("div", "tabbody");
      s.appendChild(note("A step has no input of its own; its model calls and tool calls are listed under it in the tree."));
      return s;
    }
    if (tab === "Output") return stateOutput(node);
    return stateMeta(node);
  }

  function typeChip(node) {
    // .ntype, not .chip: app.css styles .chip as the main page's clickable navy chip
    var chip = el("span", "ntype t-" + node.type.toLowerCase(), node.type);
    if (node.type === "TOOL" && node.source === "harness") {
      chip.appendChild(el("span", "chipsub", " · harness"));
    }
    return chip;
  }

  // ---- trace view: the selected node ---------------------------------------------------------
  function renderNode() {
    var node = view.byId[view.selected];
    var pane = view.nodePane;
    clear(pane);
    var head = el("div", "nhead");
    head.appendChild(typeChip(node));
    head.appendChild(el("h2", "nh", node.name));
    var meta = el("p", "nmeta mono");
    if (node.type === "TOOL") meta.textContent = node.at !== null ? "at " + clock(node.at) : "no time recorded";
    else meta.textContent = dur(node.duration) + (node.tokens !== null ? " · " + tokenText(node.tokens, node.complete) + " tokens" : "");
    head.appendChild(meta);
    pane.appendChild(head);

    var names = tabsFor(node);
    var tab = names.indexOf(view.tab) >= 0 ? view.tab : names[0];
    var list = el("div", "tabs");
    list.setAttribute("role", "tablist");
    list.setAttribute("aria-label", "Details of " + node.name);
    var panel = el("div", "tabpanel");
    panel.setAttribute("role", "tabpanel");
    panel.id = "tabpanel";
    panel.tabIndex = 0;
    names.forEach(function (name) {
      var b = el("button", "tab", name);
      b.type = "button";
      b.id = "tab-" + name;
      b.setAttribute("role", "tab");
      b.setAttribute("aria-controls", "tabpanel");
      b.setAttribute("aria-selected", name === tab ? "true" : "false");
      b.tabIndex = name === tab ? 0 : -1;
      b.addEventListener("click", function () {
        view.tab = name;
        renderNode();
        var again = document.getElementById("tab-" + name);
        if (again) again.focus();
      });
      list.appendChild(b);
    });
    list.addEventListener("keydown", function (e) {
      var i = names.indexOf(tab);
      var next = null;
      if (e.key === "ArrowRight") next = names[(i + 1) % names.length];
      else if (e.key === "ArrowLeft") next = names[(i - 1 + names.length) % names.length];
      else if (e.key === "Home") next = names[0];
      else if (e.key === "End") next = names[names.length - 1];
      if (next === null) return;
      e.preventDefault();
      view.tab = next;
      renderNode();
      var again = document.getElementById("tab-" + next);
      if (again) again.focus();
    });
    panel.setAttribute("aria-labelledby", "tab-" + tab);
    panel.appendChild(tabContent(node, tab));
    pane.appendChild(list);
    pane.appendChild(panel);
  }

  // ---- trace view: the tree ------------------------------------------------------------------
  function isOpen(node) {
    return view.expanded[node.id] !== false;
  }

  function visibleRows() {
    var hiddenUnder = {};
    return view.rows.filter(function (r) {
      var p = r.parent;
      if (p && (hiddenUnder[p.id] || !isOpen(p))) {
        hiddenUnder[r.node.id] = true;
        return false;
      }
      return true;
    });
  }

  function placeBar(track, node) {
    var t0 = view.t0;
    var range = view.t1 - view.t0;
    if (t0 === null || !(range > 0)) return;
    var pct = function (t) {
      return Math.max(0, Math.min(100, ((t - t0) / range) * 100));
    };
    if (node.type === "TOOL") {
      if (node.at === null) return;
      var dot = el("span", "wdot");
      dot.style.left = pct(node.at).toFixed(2) + "%";
      track.appendChild(dot);
      return;
    }
    if (node.start === null || node.end === null) return;
    var bar = el("span", "wbar " + (node.type === "LLM" ? "llm" : "chain"));
    var left = pct(node.start);
    bar.style.left = left.toFixed(2) + "%";
    bar.style.width = Math.max(0, pct(node.end) - left).toFixed(2) + "%";
    track.appendChild(bar);
  }

  function rowTitle(node) {
    if (node.type === "TOOL") return node.name + " · a point in time" + (node.at !== null ? " · " + clock(node.at) : "");
    return node.name + " · " + dur(node.duration) + (node.start !== null ? " · from " + clock(node.start) + " to " + clock(node.end) : "");
  }

  function buildTreeRows() {
    clear(view.treeEl);
    view.buttons = {};
    view.rows.forEach(function (r) {
      var node = r.node;
      var btn = el("button", "tnode k-" + node.kind);
      btn.type = "button";
      btn.dataset.id = node.id;
      btn.setAttribute("role", "treeitem");
      btn.setAttribute("aria-level", String(r.depth + 1));
      btn.setAttribute("aria-setsize", String(r.size));
      btn.setAttribute("aria-posinset", String(r.pos));
      btn.title = rowTitle(node);
      btn.style.setProperty("--depth", String(r.depth));

      var main = el("span", "nmain");
      var caret = el("span", "caret" + (node.children.length ? "" : " leaf"));
      caret.setAttribute("aria-hidden", "true");
      main.appendChild(caret);
      main.appendChild(typeChip(node));
      main.appendChild(el("span", "nname", node.name));
      if (node.kind === "state" && node.status && node.status !== "RAN") {
        var bad = /fail|block|reject|error/i.test(node.status);
        main.appendChild(el("span", "nstat" + (bad ? " bad" : ""), node.status));
      }
      if (node.error) main.appendChild(el("span", "nstat bad", "error"));
      if (node.type === "TOOL" && node.ref.allowed === false) main.appendChild(el("span", "nstat bad", "rejected"));
      btn.appendChild(main);

      var lat;
      if (node.type === "TOOL") {
        lat = el("span", "nlat mono muted", node.at !== null && view.t0 !== null ? "at " + dur(node.at - view.t0) : DASH);
      } else {
        lat = el("span", "nlat mono", node.duration !== null ? dur(node.duration) : DASH);
      }
      btn.appendChild(lat);
      var tok = node.type === "TOOL" ? "" : tokenText(node.tokens, node.complete);
      btn.appendChild(el("span", "ntok mono" + (node.tokens === 0 ? " muted" : ""), tok));

      var track = el("span", "wf");
      track.setAttribute("aria-hidden", "true");
      placeBar(track, node);
      btn.appendChild(track);

      view.treeEl.appendChild(btn);
      view.buttons[node.id] = btn;
    });
    updateTree();
  }

  function updateTree() {
    var shown = {};
    visibleRows().forEach(function (r) {
      shown[r.node.id] = true;
    });
    if (!shown[view.focused]) view.focused = view.selected in shown ? view.selected : "root";
    view.rows.forEach(function (r) {
      var btn = view.buttons[r.node.id];
      btn.hidden = !shown[r.node.id];
      if (r.node.children.length) btn.setAttribute("aria-expanded", isOpen(r.node) ? "true" : "false");
      btn.setAttribute("aria-selected", r.node.id === view.selected ? "true" : "false");
      btn.tabIndex = r.node.id === view.focused ? 0 : -1;
    });
  }

  function focusRow(id) {
    view.focused = id;
    updateTree();
    var btn = view.buttons[id];
    if (btn) btn.focus();
  }

  function selectRow(id) {
    view.selected = id;
    view.focused = id;
    updateTree();
    renderNode();
  }

  function onTreeKey(e) {
    var btn = e.target.closest ? e.target.closest(".tnode") : null;
    if (!btn) return;
    var id = btn.dataset.id;
    var node = view.byId[id];
    var rows = visibleRows();
    var i = -1;
    for (var k = 0; k < rows.length; k++) if (rows[k].node.id === id) i = k;
    var row = rows[i];
    var handled = true;
    switch (e.key) {
      case "ArrowDown":
        if (i < rows.length - 1) focusRow(rows[i + 1].node.id);
        break;
      case "ArrowUp":
        if (i > 0) focusRow(rows[i - 1].node.id);
        break;
      case "Home":
        focusRow(rows[0].node.id);
        break;
      case "End":
        focusRow(rows[rows.length - 1].node.id);
        break;
      case "ArrowRight":
        if (node.children.length && !isOpen(node)) {
          view.expanded[id] = true;
          updateTree();
        } else if (node.children.length) {
          focusRow(node.children[0].id);
        }
        break;
      case "ArrowLeft":
        if (node.children.length && isOpen(node)) {
          view.expanded[id] = false;
          updateTree();
        } else if (row && row.parent) {
          focusRow(row.parent.id);
        }
        break;
      case "Enter":
        selectRow(id);
        break;
      default:
        handled = false;
    }
    if (handled) e.preventDefault();
  }

  function onTreeClick(e) {
    var btn = e.target.closest ? e.target.closest(".tnode") : null;
    if (!btn) return;
    var id = btn.dataset.id;
    var node = view.byId[id];
    if (e.target.closest(".caret") && node.children.length) {
      view.expanded[id] = !isOpen(node);
      view.focused = id;
      updateTree();
      return;
    }
    selectRow(id);
  }

  function rebuild() {
    view.root = buildTree(view.data, view.showSkipped);
    view.rows = flatten(view.root);
    view.byId = {};
    var lo = null;
    var hi = null;
    view.rows.forEach(function (r) {
      var n = r.node;
      view.byId[n.id] = n;
      [n.start, n.end, n.at].forEach(function (t) {
        if (t === null) return;
        if (lo === null || t < lo) lo = t;
        if (hi === null || t > hi) hi = t;
      });
    });
    // the shared axis runs from the trace start to its end; without those, over what was timed
    view.t0 = view.root.start !== null ? view.root.start : lo;
    view.t1 = view.root.end !== null ? view.root.end : hi;
    if (!(view.selected in view.byId)) view.selected = "root";
    buildTreeRows();
  }

  function axis(t0, t1) {
    var head = el("div", "thead-row");
    head.setAttribute("aria-hidden", "true");
    head.appendChild(el("span", "nmain", "Run"));
    head.appendChild(el("span", "nlat", "Latency"));
    head.appendChild(el("span", "ntok", "Tokens"));
    var scale = el("span", "wf axis");
    if (t0 !== null && t1 !== null && t1 > t0) {
      scale.appendChild(el("span", "tick t0", "0 s"));
      scale.appendChild(el("span", "tick tmid", dur((t1 - t0) / 2)));
      scale.appendChild(el("span", "tick t1", dur(t1 - t0)));
    }
    head.appendChild(scale);
    return head;
  }

  function renderTrace(data) {
    clear(traceBody);
    clear(chipsEl);
    titleEl.textContent = data.question || DASH;
    titleEl.title = data.question || "";
    document.title = "Trace · BIST Harness";

    view = {
      data: data,
      showSkipped: false,
      expanded: {},
      selected: "root",
      focused: "root",
      tab: "Input",
    };
    var probe = buildTree(data, false);
    var skipped = (Array.isArray(data.trail) ? data.trail : []).filter(function (r) {
      return r && !isShownStatus(r.status);
    }).length;

    var chip = function (label, value, cls) {
      var li = el("li", "rchip" + (cls ? " " + cls : ""));
      li.appendChild(el("span", "cl", label));
      li.appendChild(el("span", "cv", value));
      chipsEl.appendChild(li);
    };
    chip("Outcome", data.outcome || DASH);
    chip("Source", surfaceLabel(data.surface));
    chip("Model", modelTag(data.model), "mono");
    chip("Latency", seconds(probe.duration), "mono"); // as in the runs table
    var totals = (data.tokens && data.tokens.totals) || {};
    chip("Tokens", tokenText(totals.total, totals.complete), "mono");

    var panes = el("div", "panes");
    var left = el("section", "pane treepane");
    left.setAttribute("aria-label", "Run tree");
    var bar = el("div", "panebar");
    bar.appendChild(el("h2", "paneh", "Run tree"));
    if (skipped) {
      var label = el("label", "skiptoggle");
      var box = el("input");
      box.type = "checkbox";
      box.id = "showskipped";
      label.appendChild(box);
      label.appendChild(document.createTextNode(" Show skipped steps (" + skipped + ")"));
      box.addEventListener("change", function () {
        view.showSkipped = box.checked;
        rebuild();
      });
      bar.appendChild(label);
    }
    left.appendChild(bar);
    var treeWrap = el("div", "treewrap");
    view.axisSlot = el("div", "axisslot");
    treeWrap.appendChild(view.axisSlot);
    view.treeEl = el("div", "tree");
    view.treeEl.setAttribute("role", "tree");
    view.treeEl.setAttribute("aria-label", "Run tree: Up and Down move, Left and Right collapse and expand, Enter selects");
    view.treeEl.addEventListener("keydown", onTreeKey);
    view.treeEl.addEventListener("click", onTreeClick);
    treeWrap.appendChild(view.treeEl);
    left.appendChild(treeWrap);
    left.appendChild(
      el("p", "legend", "Bars share one time axis from the start of the trace to its end; a tool call is a point, since only its time is recorded.")
    );

    view.nodePane = el("section", "pane nodepane");
    view.nodePane.setAttribute("aria-label", "Selected node");

    panes.appendChild(left);
    panes.appendChild(view.nodePane);
    traceBody.appendChild(panes);

    rebuild();
    view.axisSlot.appendChild(axis(view.t0, view.t1));
    renderNode();
    traceView.removeAttribute("aria-busy");
  }

  function traceMessage(text, retryId) {
    clear(traceBody);
    clear(chipsEl);
    view = null;
    titleEl.textContent = retryId ? "Trace" : "No trace";
    titleEl.removeAttribute("title");
    var p = el("p", "tempty", text);
    if (retryId) {
      p.appendChild(document.createTextNode(" "));
      var retry = el("button", "linkbtn", "Retry");
      retry.type = "button";
      retry.addEventListener("click", function () {
        loadDetail(retryId);
      });
      p.appendChild(retry);
    }
    traceBody.appendChild(p);
    traceView.removeAttribute("aria-busy");
  }

  function loadDetail(id) {
    var ticket = ++detailTicket;
    if (!ID.test(id)) {
      traceMessage("No trace was stored for this analysis.");
      return;
    }
    traceView.setAttribute("aria-busy", "true");
    clear(chipsEl);
    clear(traceBody);
    titleEl.textContent = "Loading the trace…";
    getJSON("/api/trace?id=" + encodeURIComponent(id))
      .then(function (res) {
        if (ticket !== detailTicket) return;
        if (res.ok) {
          renderTrace(res.body);
          titleEl.focus({ preventScroll: true });
        } else if (res.status === 400 || res.status === 404) {
          traceMessage("No trace was stored for this analysis.");
        } else {
          traceMessage("Could not load this trace.", id);
        }
      })
      .catch(function () {
        if (ticket !== detailTicket) return;
        traceMessage("Could not load this trace.", id);
      });
  }

  // ---- routing: no hash = runs view, #AN-… = trace view --------------------------------------
  function route(force) {
    var id = hashId();
    if (id === shownRoute && force !== true) return;
    shownRoute = id;
    if (!id) {
      detailTicket++;
      traceView.hidden = true;
      runsView.hidden = false;
      document.title = "Runs · Trace · BIST Harness";
      if (lastOpened) {
        var link = rowsEl.querySelector('tr[data-id="' + lastOpened + '"] .rq');
        if (link) link.focus();
        lastOpened = null;
      }
      return;
    }
    if (ID.test(id)) lastOpened = id;
    runsView.hidden = true;
    traceView.hidden = false;
    window.scrollTo(0, 0);
    loadDetail(id);
  }

  backLink.addEventListener("click", function (e) {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    history.pushState(null, "", location.pathname + location.search);
    route();
  });

  searchEl.addEventListener("input", function () {
    query = searchEl.value;
    renderRuns();
  });

  Array.prototype.forEach.call(sourceBtns, function (btn) {
    btn.addEventListener("click", function () {
      sourceFilter = btn.dataset.source || "all";
      Array.prototype.forEach.call(sourceBtns, function (b) {
        b.setAttribute("aria-pressed", b === btn ? "true" : "false");
      });
      renderRuns();
    });
  });

  refreshBtn.addEventListener("click", loadList);
  window.addEventListener("hashchange", function () {
    route();
  });
  window.addEventListener("popstate", function () {
    route();
  });
  renderHead();
  loadList();
  route();
})();

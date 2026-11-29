/* CSE-481 Engineering Economics — Educational use only. Not investment advice.
 * The trace page: a list of traced questions (/api/traces) and the stored trace of one
 * (/api/trace?id=AN-…) with its token breakdown. Read-only. Questions, answers and tool
 * output are user or model text, so every string goes in through textContent; the only
 * style written from here is a bar width through the CSSOM (allowed by style-src 'self'). */
(function () {
  "use strict";

  var ID = /^AN-[0-9a-f]{12}$/;
  var DASH = "—";
  var LONG_RESULT = 240; // characters of a tool result shown before it is collapsed
  var NARROW = window.matchMedia("(max-width: 959px)");
  var HINT = "Pick a question to see how the model handled it and what each call cost in tokens.";

  var rowsEl = document.getElementById("rows");
  var listState = document.getElementById("liststate");
  var countEl = document.getElementById("count");
  var refreshBtn = document.getElementById("refresh");
  var detail = document.getElementById("detail");
  var detailBody = document.getElementById("detailbody");

  var selected = null; // the id in the hash when it is well formed, else null
  var detailTicket = 0; // a newer request makes an older answer stale
  var listTicket = 0;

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

  function when(iso) {
    if (!iso) return DASH;
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    return d.toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" });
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

  // ---- list ----------------------------------------------------------------------------------
  function countLine(count, shown) {
    var word = count === 1 ? " traced question" : " traced questions";
    if (shown < count) return fmt(shown) + " of " + fmt(count) + word;
    return fmt(count) + word;
  }

  function listMessage(text, withRetry) {
    clear(listState);
    var p = el("p", "tempty", text);
    if (withRetry) {
      p.appendChild(document.createTextNode(" "));
      var retry = el("button", "linkbtn", "Retry");
      retry.type = "button";
      retry.addEventListener("click", loadList);
      p.appendChild(retry);
    } else {
      p.appendChild(document.createTextNode(" "));
      var link = el("a", "tlink", "Ask one on the main page.");
      link.href = "/";
      p.appendChild(link);
    }
    listState.appendChild(p);
    listState.hidden = false;
  }

  function totalText(row) {
    var text = fmt(row.total);
    return row.complete === false && isCount(row.total) ? "≥" + text : text;
  }

  function renderRow(row) {
    var li = el("li");
    var btn = el("button", "trow");
    btn.type = "button";
    btn.dataset.id = row.analysis_id;
    btn.title = row.question || "";

    btn.appendChild(el("span", "tq", row.question || DASH));
    var meta = el("span", "tmeta");
    var time = el("time", "ttime", when(row.created_at));
    if (row.created_at) time.dateTime = row.created_at;
    meta.appendChild(time);
    var surface = el("span", "tsurf", surfaceLabel(row.surface));
    if (!row.surface) surface.classList.add("none");
    surface.title = surfaceText(row.surface);
    meta.appendChild(surface);
    var total = el("span", "ttot");
    var num = el("span", "tnum", totalText(row));
    if (row.complete === false) num.title = "At least this many: some counts were not reported";
    total.appendChild(num);
    total.appendChild(el("span", "tunit", " tokens"));
    meta.appendChild(total);
    btn.appendChild(meta);

    btn.addEventListener("click", function () {
      if (hashId() === row.analysis_id) {
        loadDetail(row.analysis_id);
      } else {
        location.hash = row.analysis_id;
      }
      if (NARROW.matches) detail.scrollIntoView({ block: "start" });
    });
    li.appendChild(btn);
    return li;
  }

  function markSelected() {
    var buttons = rowsEl.querySelectorAll(".trow");
    for (var i = 0; i < buttons.length; i++) {
      if (selected && buttons[i].dataset.id === selected) {
        buttons[i].setAttribute("aria-current", "true");
      } else {
        buttons[i].removeAttribute("aria-current");
      }
    }
  }

  function loadList() {
    var ticket = ++listTicket;
    refreshBtn.disabled = true;
    refreshBtn.setAttribute("aria-busy", "true");
    countEl.textContent = "Loading the traces…";
    return getJSON("/api/traces")
      .then(function (res) {
        if (ticket !== listTicket) return;
        if (!res.ok || !Array.isArray(res.body.traces)) throw new Error("bad answer");
        var traces = res.body.traces;
        var count = isCount(res.body.count) ? res.body.count : traces.length;
        clear(rowsEl);
        listState.hidden = true;
        countEl.textContent = countLine(count, traces.length);
        if (!traces.length) {
          listMessage("No traced questions yet.", false);
          return;
        }
        var frag = document.createDocumentFragment();
        traces.forEach(function (row) {
          frag.appendChild(renderRow(row));
        });
        rowsEl.appendChild(frag);
        markSelected();
      })
      .catch(function () {
        if (ticket !== listTicket) return;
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

  // ---- detail --------------------------------------------------------------------------------
  function detailMessage(text, retryId) {
    clear(detailBody);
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
    detailBody.appendChild(p);
    detail.removeAttribute("aria-busy");
  }

  function section(title) {
    var s = el("section", "dsec");
    s.appendChild(el("h3", "dh", title));
    return s;
  }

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

  function facts(data) {
    // label/value pairs in a wrapping grid; ids, dates and versions never break mid-token
    var dl = el("dl", "dfacts");
    function add(term, value, token) {
      var pair = el("div", "dfact");
      pair.appendChild(el("dt", null, term));
      var empty = value === undefined || value === null || value === "";
      pair.appendChild(el("dd", token && !empty ? "token" : null, empty ? DASH : value));
      dl.appendChild(pair);
    }
    add("Analysis", data.analysis_id, true);
    add("Model", modelTag(data.model), true);
    add("Outcome", data.outcome, true);
    add("Reference date", data.today, true);
    add("Surface", surfaceText(data.surface), false);
    add("Harness", data.harness_version, true);
    if (data.answer_by) add("Answer by", data.answer_by, false);
    return dl;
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

  function tokensSection(tokens) {
    var s = section("Tokens");
    if (!tokens || typeof tokens !== "object") {
      s.appendChild(el("p", "dnote", "No token counts were stored for this analysis."));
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
      cell(tr, call.state || DASH, "step");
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
    if (!complete) total.title = "At least this many: some counts were not reported";
    cell(tr, isCount(totals.calls) ? totals.calls + (totals.calls === 1 ? " call" : " calls") : "", "muted calls");
    foot.appendChild(tr);
    t.appendChild(foot);
    s.appendChild(scroller(t));
    if (!complete) s.appendChild(el("p", "dnote", "≥ — some counts were not reported, so the total is a lower bound."));

    var rows = Array.isArray(tokens.tools) ? tokens.tools : [];
    if (rows.length) {
      var tt = table("Tokens per tool call", ["Seq", "Tool", "Step", "Tokens", "Note"], [0, 3]);
      var tb = tt.tBodies[0];
      rows.forEach(function (row) {
        var r = el("tr");
        var shared = isCount(row.shared_with) ? row.shared_with : 0;
        var note = "";
        if (row.source === "harness") note = "0 · harness tool";
        else if (shared > 0) note = "shared by " + (shared + 1) + " tools";
        cell(r, row.seq, "num muted");
        cell(r, row.tool || DASH, "tool");
        cell(r, row.state || DASH, "muted step");
        cell(r, fmt(row.tokens), "num");
        cell(r, note, "muted");
        tb.appendChild(r);
      });
      s.appendChild(el("h4", "dsub", "Per tool call"));
      s.appendChild(scroller(tt));
      s.appendChild(
        el("p", "dnote", "A tool call is charged the tokens of the model call that chose it; tools chosen together share one call.")
      );
    }
    return s;
  }

  function statesSection(trail) {
    var s = section("States");
    var rows = Array.isArray(trail) ? trail : [];
    if (!rows.length) {
      s.appendChild(el("p", "dnote", "No states were recorded."));
      return s;
    }
    var t = table("States", ["#", "State", "Status", "Detail"], [0]);
    var body = t.tBodies[0];
    rows.forEach(function (row, i) {
      var tr = el("tr");
      cell(tr, i + 1, "num muted");
      cell(tr, row.state || DASH, "step");
      var status = String(row.status || DASH);
      cell(tr, status, /fail|block|reject|error/i.test(status) ? "bad" : null);
      cell(tr, detailText(row.detail), "muted wrap");
      body.appendChild(tr);
    });
    s.appendChild(scroller(t));
    return s;
  }

  function resultBlock(output) {
    var compact = json(output);
    if (compact.length <= LONG_RESULT) {
      var wrap = el("div", "kv");
      wrap.appendChild(el("span", "k", "Result"));
      wrap.appendChild(el("pre", "code", compact));
      return wrap;
    }
    var details = el("details", "kv long");
    details.appendChild(el("summary", "k", "Result · " + fmt(compact.length) + " characters"));
    var pretty;
    try {
      pretty = JSON.stringify(output, null, 2);
    } catch (e) {
      pretty = compact;
    }
    details.appendChild(el("pre", "code", pretty));
    return details;
  }

  function callsSection(toolCalls) {
    var s = section("Tool calls");
    var calls = Array.isArray(toolCalls) ? toolCalls : [];
    if (!calls.length) {
      s.appendChild(el("p", "dnote", "No tool calls."));
      return s;
    }
    var ol = el("ol", "dcalls");
    calls.forEach(function (call) {
      var li = el("li", "dcall");
      var head = el("p", "chead");
      head.appendChild(el("span", "cseq", "#" + (call.seq === undefined ? DASH : call.seq)));
      head.appendChild(el("span", "ctool", call.tool || DASH));
      head.appendChild(el("span", "cstate", call.state || DASH));
      head.appendChild(el("span", "tag" + (call.source === "harness" ? " src" : ""), call.source === "harness" ? "harness" : "model"));
      if (call.allowed === false) head.appendChild(el("span", "tag bad", "rejected"));
      li.appendChild(head);
      var args = el("div", "kv");
      args.appendChild(el("span", "k", "Arguments"));
      args.appendChild(el("pre", "code", json(call.arguments === undefined ? {} : call.arguments)));
      li.appendChild(args);
      li.appendChild(resultBlock(call.output));
      ol.appendChild(li);
    });
    s.appendChild(ol);
    return s;
  }

  function answerSection(text) {
    var s = section("Final answer");
    if (!text) {
      s.appendChild(el("p", "dnote", "No answer was stored."));
      return s;
    }
    var box = el("div", "danswer");
    String(text)
      .split(/\n\s*\n/)
      .forEach(function (para) {
        if (para.trim()) box.appendChild(el("p", null, para.trim()));
      });
    s.appendChild(box);
    return s;
  }

  function renderDetail(data) {
    clear(detailBody);
    var head = el("div", "dhead"); // not <header>: app.css lays every header out as the page band
    head.appendChild(el("p", "dkicker", "Question"));
    head.appendChild(el("p", "dq", data.question || DASH));
    head.appendChild(facts(data));
    detailBody.appendChild(head);
    detailBody.appendChild(tokensSection(data.tokens));
    detailBody.appendChild(statesSection(data.trail));
    detailBody.appendChild(callsSection(data.tool_calls));
    detailBody.appendChild(answerSection(data.final_answer));
    detail.removeAttribute("aria-busy");
  }

  function loadDetail(id) {
    var ticket = ++detailTicket;
    if (!ID.test(id)) {
      selected = null;
      markSelected();
      detailMessage("No trace was stored for this analysis.");
      return;
    }
    selected = id;
    markSelected();
    detail.setAttribute("aria-busy", "true");
    getJSON("/api/trace?id=" + encodeURIComponent(id))
      .then(function (res) {
        if (ticket !== detailTicket) return;
        if (res.ok) {
          renderDetail(res.body);
        } else if (res.status === 400 || res.status === 404) {
          selected = null;
          markSelected();
          detailMessage("No trace was stored for this analysis.");
        } else {
          detailMessage("Could not load this trace.", id);
        }
      })
      .catch(function () {
        if (ticket !== detailTicket) return;
        detailMessage("Could not load this trace.", id);
      });
  }

  function fromHash() {
    var id = hashId();
    if (id) {
      loadDetail(id);
    } else {
      detailTicket++;
      selected = null;
      markSelected();
      detailMessage(HINT);
    }
  }

  refreshBtn.addEventListener("click", loadList);
  window.addEventListener("hashchange", fromHash);
  loadList();
  fromHash();
})();

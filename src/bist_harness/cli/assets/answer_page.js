/* CSE-481 Engineering Economics — Educational use only. Not investment advice.
 * The answer page's script (cli/answer_page.py): the web UI's result-stage rendering (app.js
 * renderView, badge, attachBadge, idSpans, renderCards) for one embedded view, without the
 * server parts (no fetch, no review form, no replay). Text only via textContent/createElement:
 * the answer and the evidence are model and data text. */
(function () {
  "use strict";

  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const MONTHS_TR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
  // app.js: percentages of both number formats, and ISO dates shown readably
  const PCT = /%[+-]?\d[\d.]*(?:,\d+)?|(?<![\w.,])[+-]?\d[\d,]*(?:\.\d+)?%/g;
  const ISO_DATE = /(?<![\d-])(\d{4})-(\d{2})-(\d{2})(?![\d-])/g;
  const STEP_CLASS = {
    done: "done", reviewed: "done", skipped: "skipped", failed: "failed", blocked: "blocked",
    absent: "absent", waiting: "wait", wait: "wait",
  };
  const STEP_WORD = {
    done: "done", reviewed: "reviewed", skipped: "skipped", failed: "failed", blocked: "blocked",
    absent: "not in this question", waiting: "waiting", wait: "waiting", active: "running",
  };
  const FINISHED_STEP = new Set(["done", "reviewed", "skipped", "failed", "blocked"]);
  const RED_NOTICES = new Set(["model_unavailable", "hard_block"]);
  const BLOCKING = new Set(["HARD_BLOCK", "ANALYSIS_UNSAFE"]);
  const VALIDATOR_ORIGINAL = "Validator's own message: ";

  function readJson(id) {
    const node = document.getElementById(id);
    if (!node) return null;
    try { return JSON.parse(node.textContent); } catch (e) { return null; }
  }

  const view = readJson("view-data") || {};
  const series = readJson("series-data");
  const root = document.getElementById("app");
  const reducedMotion = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  const evidence = (Array.isArray(view.evidence) ? view.evidence : []).filter(function (e) {
    return e && typeof e === "object";
  });
  const cards = (Array.isArray(view.cards) ? view.cards : []).filter(function (c) {
    return c && typeof c.card_id === "string" && c.card_id;
  });
  const cardIds = new Set(cards.map(function (c) { return c.card_id; }));

  // ---- tiny DOM helpers (app.js) ----------------------------------------------------------

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function dateEn(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
    if (!m) return String(iso || "");
    return Number(m[3]) + " " + MONTHS[Number(m[2]) - 1] + " " + m[1];
  }

  function readableDate(y, m, d) {
    const month = Number(m);
    const day = Number(d);
    if (month < 1 || month > 12 || day < 1 || day > 31) return null;
    const turkish = view.intent && view.intent.language === "tr";
    return day + " " + (turkish ? MONTHS_TR : MONTHS)[month - 1] + " " + y;
  }

  // Plain text between the percentages: ISO dates become <time datetime="ISO">28 June 2024</time>.
  function appendPlain(parent, text) {
    let at = 0;
    for (const m of text.matchAll(ISO_DATE)) {
      const shown = readableDate(m[1], m[2], m[3]);
      if (shown === null) continue;
      if (m.index > at) parent.append(text.slice(at, m.index));
      const t = el("time", "date", shown);
      t.setAttribute("datetime", m[0]);
      parent.append(t);
      at = m.index + m[0].length;
    }
    if (at < text.length) parent.append(text.slice(at));
  }

  // Text with "-12.06%" or "%-12,06" style numbers set in bold, red or green by sign.
  function appendText(parent, text) {
    const s = String(text);
    let at = 0;
    for (const m of s.matchAll(PCT)) {
      if (m.index > at) appendPlain(parent, s.slice(at, m.index));
      const num = el("span", "n", m[0]);
      const sign = m[0][0] === "%" ? m[0][1] : m[0][0];
      if (sign === "-") num.classList.add("neg");
      else if (sign === "+") num.classList.add("pos");
      parent.append(num);
      at = m.index + m[0].length;
    }
    if (at < s.length) appendPlain(parent, s.slice(at));
  }

  // A badge never starts a line on its own: the word before it (or the previous badge) and the
  // badge share one no-wrap span.
  function attachBadge(parent, textBefore, node) {
    let keep;
    const last = parent.lastChild;
    if (textBefore) {
      const tail = /\S*\s*$/.exec(textBefore)[0];
      appendText(parent, textBefore.slice(0, textBefore.length - tail.length));
      keep = el("span", "keep");
      appendText(keep, tail);
      parent.append(keep);
    } else if (last && last.classList && last.classList.contains("keep")) {
      keep = last;
    } else {
      keep = el("span", "keep");
      parent.append(keep);
    }
    keep.append(node);
  }

  // ---- badges and cards -------------------------------------------------------------------

  function committedOf(label) {
    const item = evidence.find(function (e) { return e.label === label; });
    return item ? !!item.committed : null;
  }

  function goTo(cardId, instant) {
    const card = document.getElementById(cardId);
    if (!card || !cardIds.has(cardId)) return false;
    const smooth = !instant && !(reducedMotion && reducedMotion.matches);
    // the card's top (its label row), not its middle: a card can be taller than the window;
    // the CSS scroll-margin-top keeps a little room above it
    card.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
    card.focus({ preventScroll: true });
    return true;
  }

  function highlight(cardId, on) {
    const card = document.getElementById(cardId);
    if (card) card.classList.toggle("hl", on);
  }

  function bindBadge(node, cardId) {
    node.addEventListener("mouseenter", function () { highlight(cardId, true); });
    node.addEventListener("mouseleave", function () { highlight(cardId, false); });
    node.addEventListener("focus", function () { highlight(cardId, true); });
    node.addEventListener("blur", function () { highlight(cardId, false); });
    node.addEventListener("click", function (e) {
      if (goTo(cardId, false)) e.preventDefault();
    });
  }

  // app.js badge(): a link to its card (committed petrol, observed slate), else a plain grey
  // badge whose title says why it leads nowhere.
  function badge(seg) {
    let node;
    const label = String(seg.e);
    const kind = seg.committed === true ? "committed" : seg.committed === false ? "observed" : "not in the list";
    const cardId = typeof seg.card_id === "string" ? seg.card_id : "";
    if (cardId && cardIds.has(cardId)) {
      node = el("a", "ref", label);
      node.setAttribute("href", "#" + cardId);
      node.setAttribute("aria-label", "Evidence " + label + ", " + kind + ", go to card");
      bindBadge(node, cardId);
    } else {
      node = el("span", "ref none", label);
      const unknown = seg.committed === null || seg.committed === undefined;
      node.title = unknown ? "This label is not in the evidence list" : "This evidence has no card";
    }
    if (seg.committed === false) node.classList.add("obs");
    return node;
  }

  function sentenceBadge(e) {
    return el("span", "ref" + (e.committed ? "" : " obs"), e.label);
  }

  function idSpans(labels) {
    const box = el("span", "ids");
    (labels || []).forEach(function (label) {
      const span = el("span", "id", label);
      if (committedOf(label) === false) span.classList.add("obs");
      box.append(span);
    });
    return box;
  }

  // Every chart goes through here: a drawing error falls back to "no data".
  function drawChart(box, chart, compact) {
    try {
      window.BistCharts.draw(box, chart, { compact: compact });
    } catch (e) {
      box.replaceChildren(el("p", "bc-empty", "no data"));
    }
  }

  // ---- the stage: question, outcome, answer, notices | main chart ---------------------------

  function renderCode(parent) {
    const line = String(view.code_line || "");
    if (!line) return;
    const code = el("p", "code");
    const outcome = String(view.outcome || "");
    const at = outcome ? line.indexOf(outcome) : -1;
    if (at < 0) code.textContent = line;
    else code.append(line.slice(0, at), el("b", null, outcome), line.slice(at + outcome.length));
    parent.append(code);
  }

  function renderMeta(parent) {
    const rows = [
      ["Model", view.model],
      ["Reference date", view.today ? dateEn(view.today) : ""],
      ["Data until", view.data_until ? dateEn(view.data_until) : ""],
      ["Analysis id", view.analysis_id],
    ].filter(function (row) { return row[1]; });
    if (!rows.length) return;
    const dl = el("dl", "meta");
    rows.forEach(function (row) {
      const pair = el("div");
      pair.append(el("dt", null, row[0]), el("dd", null, row[1]));
      dl.append(pair);
    });
    parent.append(dl);
  }

  // Every paragraph is shown (the page has room; the web UI folds after eight).
  function renderAnswer(parent) {
    const paragraphs = Array.isArray(view.answer) ? view.answer : [];
    const headings = Array.isArray(view.answer_headings) ? view.answer_headings : [];
    const answer = el("div", "answer");
    paragraphs.forEach(function (segments, i) {
      const p = el("p", headings.indexOf(i) >= 0 ? "heading" : null);
      let pending = "";
      (Array.isArray(segments) ? segments : []).forEach(function (seg) {
        if (seg && typeof seg.t === "string") {
          pending += seg.t;
        } else if (seg && seg.e) {
          attachBadge(p, pending, badge(seg));
          pending = "";
        }
      });
      if (pending) appendText(p, pending);
      answer.append(p);
    });
    parent.append(answer);
    return paragraphs.length;
  }

  function renderNotices(parent) {
    const box = el("div", "notices");
    (Array.isArray(view.notices) ? view.notices : []).forEach(function (n) {
      if (!n || typeof n !== "object") return;
      const lines = String(n.text || "").split("\n").filter(function (line) {
        return line.trim();
      });
      if (!lines.length) return;
      const notice = el("div", "notice" + (RED_NOTICES.has(n.kind) ? " bad" : ""));
      notice.append(el("p", lines.length > 1 ? "head" : null, lines[0]));
      if (lines.length > 1) {
        const ul = el("ul");
        lines.slice(1).forEach(function (line) {
          if (line.indexOf(VALIDATOR_ORIGINAL) === 0) {
            // the validator's own English words: secondary, folded away
            const li = el("li", "orig");
            const more = el("details");
            more.append(el("summary", null, VALIDATOR_ORIGINAL.replace(/:\s*$/, "")));
            more.append(el("span", null, line.slice(VALIDATOR_ORIGINAL.length)));
            li.append(more);
            ul.append(li);
          } else {
            ul.append(el("li", null, line));
          }
        });
        notice.append(ul);
      }
      box.append(notice);
    });
    if (box.children.length) parent.append(box);
  }

  function noChartReason() {
    const gate = view.gate && view.gate.status;
    const none = "No analysis was run for this question: ";
    if (view.outcome === "MODEL_UNAVAILABLE") return none + "the model was unreachable.";
    if (view.outcome === "REFUSED_ADVICE") {
      return none + (view.scenario === "PREDICTION_REQUEST" ? "a prediction was requested." : "advice was requested.");
    }
    if (view.outcome === "OUT_OF_SCOPE") return none + "it is out of scope.";
    if (gate && BLOCKING.has(gate)) return none + "the quality gate stopped it.";
    if (view.outcome === "ANALYSIS_UNSAFE") return none + "it could not be answered safely.";
    return "No tool result of this question turns into a chart.";
  }

  // The main chart, drawn once above the cards: the price series the terminal chart uses,
  // else the view's main chart (with its card's labels and kind, as the web UI's caption).
  function renderHorizon() {
    const fig = el("figure", "horizon");
    const cap = el("figcaption", "hcap");
    const chartBox = el("div", "hchart");
    if (series && typeof series === "object") {
      cap.append(el("span", "t", series.title || "Price chart"));
      const sub = (series.ticker ? series.ticker + ", " : "") + (series.caption || "");
      fig.append(cap);
      if (sub) fig.append(el("p", "hsub", sub));
      fig.append(chartBox);
      drawChart(chartBox, series, false);
      return fig;
    }
    const main = view.main_chart;
    if (main && typeof main === "object") {
      const key = JSON.stringify(main);
      const card = cards.find(function (c) {
        return c.chart && JSON.stringify(c.chart) === key;
      }) || {};
      if (card.labels && card.labels.length) cap.append(idSpans(card.labels));
      cap.append(el("span", "t", main.title || card.title || ""));
      if (card.kind_tr) cap.append(el("span", "k", card.kind_tr));
      fig.append(cap);
      if (main.caption) fig.append(el("p", "hsub", main.caption));
      fig.append(chartBox);
      drawChart(chartBox, main, false);
      return fig;
    }
    const panel = el("aside", "panel");
    panel.append(el("p", "ptitle", "No chart for this question"), el("p", "ptext", noChartReason()));
    return panel;
  }

  function renderStage() {
    const stage = el("section", "stage");
    stage.setAttribute("aria-label", "Result");
    const lede = el("div", "lede");
    if (view.question) lede.append(el("p", "asked", view.question));
    lede.append(el("h1", "label", view.outcome_tr || "No result"));
    renderCode(lede);
    renderMeta(lede);
    const count = renderAnswer(lede);
    renderNotices(lede);
    // a long answer would push a centred chart out of view; the chart then sits at the top
    if (count > 4) stage.classList.add("tall");
    stage.append(lede, renderHorizon());
    root.append(stage);
  }

  // ---- steps (label and status), cards, evidence without a card ----------------------------

  function renderSteps() {
    const steps = (Array.isArray(view.steps) ? view.steps : []).filter(function (s) {
      return s && typeof s === "object";
    });
    if (!steps.length) return;
    const section = el("section", "trace");
    section.setAttribute("aria-labelledby", "trace-h");
    const h = el("h2", null, "How the system handled this question");
    h.id = "trace-h";
    const ol = el("ol", "steps");
    let progress = 0;
    steps.forEach(function (s, i) {
      const n = i + 1;
      const status = String(s.status || "");
      const li = el("li", "step " + (STEP_CLASS[status] || "wait"));
      const node = el("div", "node", n);
      node.setAttribute("aria-hidden", "true");
      li.append(node, el("div", "t", s.name || ""));
      li.append(el("div", "d", "Status: " + (STEP_WORD[status] || status)));
      if (s.detail) li.append(el("div", "d", s.detail));
      if (FINISHED_STEP.has(status)) progress = n;
      ol.append(li);
    });
    ol.style.setProperty("--progress", (progress / steps.length) * 100 + "%");
    section.append(h, ol);
    root.append(section);
  }

  function renderCards() {
    if (!cards.length) return;
    const section = el("section", "evidence");
    section.setAttribute("aria-labelledby", "evidence-h");
    const h = el("h2", null, "Evidence");
    h.id = "evidence-h";
    const figs = el("div", "figs");
    cards.forEach(function (c) {
      const fig = el("article", "fig");
      fig.id = c.card_id;
      fig.tabIndex = -1;
      const cap = el("div", "cap");
      if (c.labels && c.labels.length) cap.append(idSpans(c.labels));
      const title = el("span", "title", (c.chart && c.chart.title) || c.title || c.tool || "");
      title.id = c.card_id + "-t";
      cap.append(title, el("span", "kind", c.kind_tr || ""));
      fig.setAttribute("aria-labelledby", title.id);
      fig.append(cap);
      if (c.chart && c.chart.caption) fig.append(el("p", "fsub", c.chart.caption));
      if (c.chart && typeof c.chart === "object") {
        const box = el("div", "fchart");
        fig.append(box);
        drawChart(box, c.chart, true);
      }
      const mine = evidence.filter(function (e) { return e.card_id === c.card_id; });
      if (mine.length) {
        const ul = el("ul", "sents");
        mine.forEach(function (e) {
          const li = el("li");
          attachBadge(li, String(e.sentence || "") + " ", sentenceBadge(e));
          ul.append(li);
        });
        fig.append(ul);
      }
      fig.append(el("div", "src", c.tool || ""));
      figs.append(fig);
    });
    section.append(h, figs);
    root.append(section);
  }

  // Every label of the view appears on the page: evidence without a (shown) card is listed here.
  function renderLoose() {
    const loose = evidence.filter(function (e) {
      return !(typeof e.card_id === "string" && cardIds.has(e.card_id));
    });
    if (!loose.length) return;
    const section = el("section", "loose");
    section.setAttribute("aria-labelledby", "loose-h");
    const h = el("h2", null, "Evidence without a card");
    h.id = "loose-h";
    const lead = el("p", "lead", "These pieces of evidence have no tool result that turns into a card.");
    const box = el("div", "loosebox");
    const ul = el("ul", "sents");
    loose.forEach(function (e) {
      const li = el("li");
      attachBadge(li, String(e.sentence || "") + " ", sentenceBadge(e));
      if (e.tool) li.append(el("span", "ltool", e.tool));
      ul.append(li);
    });
    box.append(ul);
    section.append(h, lead, box);
    root.append(section);
  }

  // A link that arrives with #card-… (the terminal's redirect files) lands on that card.
  function arrive() {
    const hash = String((window.location && window.location.hash) || "");
    if (hash.length < 2) return;
    let id = hash.slice(1);
    try { id = decodeURIComponent(id); } catch (e) { /* keep it as written */ }
    if (cardIds.has(id)) goTo(id, true);
  }

  if (!root) return;
  renderStage();
  renderSteps();
  renderCards();
  renderLoose();
  arrive();
})();

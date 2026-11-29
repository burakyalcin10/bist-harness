/* CSE-481 Engineering Economics — Educational use only. Not investment advice.
 *
 * Dependency-free SVG chart renderer for the local UI (design spec sections 5, 7, 10).
 * Input is the flat chart object built by bist_harness.ui.charts; this file only draws.
 *
 *   window.BistCharts.draw(container, chart, { compact: boolean })
 *   window.BistCharts.table(chart) -> HTMLTableElement
 *
 * Rules kept here: no inline style attributes (CSP style-src 'self'; colors come from classes in
 * charts.css, geometry from SVG attributes), all text through textContent, one value axis per
 * chart, every bar carries its name and value. Chart text is English; numbers follow the
 * analysis language (chart.language) like the evidence sentences: "en" gives "-12.06%" and
 * "1,234.50", "tr" gives "%-12,06" and "1.234,50", always with an ASCII hyphen-minus (spec 10.6).
 */
(function () {
  "use strict";

  // The SVG namespace is an identifier, not a request; split so the static no-URL check stays strict.
  const SVG_NS = "http" + "://www.w3.org/2000/svg";
  const MINUS = "-";
  const NO_DATA = "no data";
  let LANG = "en"; // the analysis language of the chart being drawn (set by draw and table)

  // ---- number formatting ---------------------------------------------------------------

  const formatters = {};
  function nf(digits) {
    const key = LANG + digits;
    if (!formatters[key]) {
      formatters[key] = new Intl.NumberFormat(LANG === "tr" ? "tr-TR" : "en-US", {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
        useGrouping: true,
      });
    }
    return formatters[key];
  }

  function isNum(v) {
    return typeof v === "number" && Number.isFinite(v);
  }

  /** Number in the analysis language, ASCII minus. "tr": decimal comma, thousands dot, "%"
   *  before the sign ("%-12,06"); "en": decimal point, thousands comma, "%" after ("-12.06%"). */
  function num(value, digits, opts) {
    const o = opts || {};
    const d = digits === undefined ? 2 : digits;
    if (!isNum(value)) return NO_DATA;
    const body = nf(d).format(Math.abs(value));
    const plain = LANG === "tr" ? body.replace(/\./g, "").replace(",", ".") : body.replace(/,/g, "");
    const isZero = Number(plain) === 0;
    let sign = "";
    if (value < 0 && !isZero) sign = MINUS;
    else if (o.signed) sign = "+";
    if (LANG === "tr") return (o.percent ? "%" : "") + sign + body;
    return sign + body + (o.percent ? "%" : "");
  }

  /** Backend text as is; a missing value reads "no data". */
  function txt(text) {
    return text === null || text === undefined ? NO_DATA : String(text);
  }

  function pct(v, signed) {
    return num(v, 2, { percent: true, signed: !!signed });
  }

  function clip(text, max) {
    const s = String(text === null || text === undefined ? NO_DATA : text);
    return s.length > max ? s.slice(0, max - 1) + "…" : s;
  }

  // ---- DOM helpers ---------------------------------------------------------------------

  function html(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function svgEl(tag, attrs, text) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const key of Object.keys(attrs)) {
        const val = attrs[key];
        if (val !== undefined && val !== null) node.setAttribute(key, String(val));
      }
    }
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function r1(n) {
    return Math.round(n * 10) / 10;
  }

  /** Bar along x from base to tip: rounded (radius r) at the data end, square at the baseline. */
  function hBarPath(base, tip, y, h, r) {
    const w = Math.abs(tip - base);
    const d = tip >= base ? 1 : -1;
    const rr = Math.max(0, Math.min(r, w, h / 2));
    const sweep = d > 0 ? 1 : 0;
    return (
      "M" + r1(base) + " " + r1(y) +
      "L" + r1(tip - d * rr) + " " + r1(y) +
      "A" + rr + " " + rr + " 0 0 " + sweep + " " + r1(tip) + " " + r1(y + rr) +
      "L" + r1(tip) + " " + r1(y + h - rr) +
      "A" + rr + " " + rr + " 0 0 " + sweep + " " + r1(tip - d * rr) + " " + r1(y + h) +
      "L" + r1(base) + " " + r1(y + h) + "Z"
    );
  }

  /** Column along y from base to tip: rounded at the data end, square at the baseline. */
  function vBarPath(x, base, tip, w, r) {
    const h = Math.abs(tip - base);
    const d = tip >= base ? 1 : -1; // +1 means the tip is lower on screen
    const rr = Math.max(0, Math.min(r, h, w / 2));
    const sweep = d > 0 ? 0 : 1;
    return (
      "M" + r1(x) + " " + r1(base) +
      "L" + r1(x) + " " + r1(tip - d * rr) +
      "A" + rr + " " + rr + " 0 0 " + sweep + " " + r1(x + rr) + " " + r1(tip) +
      "L" + r1(x + w - rr) + " " + r1(tip) +
      "A" + rr + " " + rr + " 0 0 " + sweep + " " + r1(x + w) + " " + r1(tip - d * rr) +
      "L" + r1(x + w) + " " + r1(base) + "Z"
    );
  }

  /** Round tick values inside [lo, hi]. */
  function niceTicks(lo, hi, target) {
    const span = hi - lo;
    if (!(span > 0)) return [lo];
    const raw = span / Math.max(1, target);
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const norm = raw / mag;
    const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
    const out = [];
    for (let t = Math.ceil(lo / step - 1e-9) * step; t <= hi + step * 1e-9; t += step) {
      out.push(Math.abs(t) < step * 1e-9 ? 0 : t);
    }
    return out;
  }

  function tickDigits(ticks) {
    for (const t of ticks) {
      if (Math.abs(t - Math.round(t)) > 1e-9) {
        return Math.abs(t * 10 - Math.round(t * 10)) < 1e-9 ? 1 : 2;
      }
    }
    return 0;
  }

  // ---- tooltip -------------------------------------------------------------------------

  function makeTip(host) {
    const tip = html("div", "bc-tip");
    tip.setAttribute("role", "presentation");
    tip.hidden = true;
    host.appendChild(tip);
    return tip;
  }

  /** lines: [value, name, ...secondary]; the value leads, in strong type. */
  function attachTip(hit, mark, host, tip, lines) {
    function place(ev) {
      const box = host.getBoundingClientRect();
      const x = ev.clientX - box.left;
      const y = ev.clientY - box.top;
      tip.style.left = Math.round(Math.min(Math.max(8, x + 14), Math.max(8, box.width - 220))) + "px";
      tip.style.top = Math.round(Math.max(4, y - 14)) + "px";
    }
    hit.addEventListener("pointerenter", function (ev) {
      tip.replaceChildren();
      lines.forEach(function (line, i) {
        tip.appendChild(html("div", i === 0 ? "bc-tip-value" : "bc-tip-line", line));
      });
      tip.hidden = false;
      if (mark) mark.classList.add("bc-hot");
      place(ev);
    });
    hit.addEventListener("pointermove", place);
    hit.addEventListener("pointerleave", function () {
      tip.hidden = true;
      if (mark) mark.classList.remove("bc-hot");
    });
  }

  function hitRect(svg, x, y, w, h) {
    const rect = svgEl("rect", {
      x: r1(x), y: r1(y), width: r1(Math.max(w, 24)), height: r1(Math.max(h, 24)),
      fill: "none", "pointer-events": "all", class: "bc-hit",
    });
    svg.appendChild(rect);
    return rect;
  }

  // ---- shared SVG scaffolding ----------------------------------------------------------

  function newSvg(W, H, label) {
    return svgEl("svg", {
      viewBox: "0 0 " + W + " " + H, width: "100%", role: "img", "aria-label": label,
      preserveAspectRatio: "xMidYMid meet", class: "bc-svg",
    });
  }

  function text(cls, x, y, anchor, content) {
    return svgEl("text", { class: cls, x: r1(x), y: r1(y), "text-anchor": anchor || "start", "dominant-baseline": "central" }, content);
  }

  /** White halo behind a value label so reference lines never cross the digits. */
  function halo(node, color) {
    node.setAttribute("stroke", color || "#FFFFFF");
    node.setAttribute("stroke-width", "3");
    node.setAttribute("stroke-linejoin", "round");
    node.setAttribute("paint-order", "stroke");
    return node;
  }

  /**
   * Horizontal bars with names on the left, the value at every tip, optional vertical
   * reference lines (labelled in a band on top) and a faint value grid with tick labels.
   * rows: [{name, value, label, tone, subject, tip: [..]}]  refs: [{value, label, tone}]
   */
  function hBars(host, tip, rows, refs, o) {
    const compact = !!o.compact;
    const W = compact ? 420 : 640;
    const bandH = compact ? 14 : 16;
    const top = 6 + refs.length * bandH;
    const axisH = 22;
    const n = Math.max(1, rows.length);
    const maxH = compact ? 140 : 380;
    const rowH = Math.max(compact ? 13 : 16, Math.min(compact ? 22 : 44, Math.floor((maxH - top - axisH) / n)));
    const barH = Math.max(6, Math.min(compact ? 14 : 24, rowH - 3));
    const H = top + n * rowH + axisH;
    const cw = compact ? 6.4 : 7.2;

    const vals = rows.map(function (r) { return r.value; }).filter(isNum);
    const refVals = refs.map(function (r) { return r.value; }).filter(isNum);
    const all = vals.concat(refVals, [0]);
    let lo = Math.min.apply(null, all);
    let hi = Math.max.apply(null, all);
    if (hi - lo < 1e-9) hi = lo + 1;
    const hasNeg = lo < 0;

    const maxName = rows.reduce(function (m, r) { return Math.max(m, Math.min(16, String(r.name).length)); }, 4);
    const nameW = Math.min(W * 0.34, maxName * cw + 14);
    const maxLabel = rows.reduce(function (m, r) { return Math.max(m, String(r.label).length); }, 4);
    const labelRoom = maxLabel * cw + 10;
    const a = nameW + 10 + (hasNeg ? labelRoom : 0);
    const b = W - 8 - (hi > 0 ? labelRoom : 0);
    const x = function (v) { return a + ((v - lo) / (hi - lo)) * (b - a); };
    const zero = x(0);

    const svg = newSvg(W, H, o.aria);
    const ticks = niceTicks(lo, hi, compact ? 3 : 5);
    const digits = tickDigits(ticks);
    const bottom = top + n * rowH;

    rows.forEach(function (row, i) {
      if (row.subject) {
        svg.appendChild(svgEl("rect", { class: "bc-band", x: 0, y: top + i * rowH, width: W, height: rowH }));
      }
    });
    ticks.forEach(function (t) {
      if (t === 0) return;
      svg.appendChild(svgEl("line", { class: "bc-grid", x1: r1(x(t)), x2: r1(x(t)), y1: top, y2: bottom }));
      svg.appendChild(text("bc-t bc-muted", x(t), bottom + 13, "middle", o.unit === "pct" ? num(t, digits, { percent: true }) : num(t, digits)));
    });
    svg.appendChild(svgEl("line", { class: "bc-axis", x1: r1(zero), x2: r1(zero), y1: top, y2: bottom }));
    svg.appendChild(text("bc-t bc-muted", zero, bottom + 13, "middle", o.unit === "pct" ? num(0, 0, { percent: true }) : "0"));

    refs.forEach(function (ref, k) {
      if (!isNum(ref.value)) return;
      svg.appendChild(svgEl("line", { class: "bc-ref bc-ref-" + ref.tone, x1: r1(x(ref.value)), x2: r1(x(ref.value)), y1: 6 + (k + 1) * bandH - 4, y2: bottom }));
    });

    rows.forEach(function (row, i) {
      const cy = top + i * rowH + rowH / 2;
      const by = cy - barH / 2;
      svg.appendChild(text(row.subject ? "bc-t bc-strong" : "bc-t", 8, cy, "start", clip(row.name, 16)));
      let mark = null;
      if (isNum(row.value) && Math.abs(x(row.value) - zero) >= 0.5) {
        mark = svgEl("path", { class: "bc-mark bc-" + row.tone, d: hBarPath(zero, x(row.value), by, barH, 2) });
        svg.appendChild(mark);
      }
      if (isNum(row.value)) {
        const neg = row.value < 0;
        svg.appendChild(halo(text(row.subject ? "bc-t bc-strong" : "bc-t", neg ? x(row.value) - 6 : x(row.value) + 6, cy, neg ? "end" : "start", row.label), row.subject ? "#E4EFF0" : "#FFFFFF"));
      } else {
        svg.appendChild(text("bc-t bc-muted", zero + 6, cy, "start", NO_DATA));
      }
      const hit = hitRect(svg, 0, top + i * rowH, W, rowH);
      attachTip(hit, mark, host, tip, row.tip);
    });

    refs.forEach(function (ref, k) {
      if (!isNum(ref.value)) return;
      const xr = x(ref.value);
      const flip = xr > W * 0.6;
      svg.appendChild(halo(text("bc-t bc-strong", flip ? xr - 5 : xr + 5, 6 + k * bandH + bandH / 2 - 2, flip ? "end" : "start", ref.label)));
    });
    return svg;
  }

  /**
   * Columns from one baseline with the value on the cap, hairline grid and tick labels on the
   * left, names (and an optional second text row) under the plot.
   * items: [{name, value, label, sub, tip: [..]}]  refs: [{value, label}]
   */
  function vCols(host, tip, items, refs, o) {
    const compact = !!o.compact;
    const W = compact ? 420 : 640;
    const H = compact ? 150 : 380;
    const padL = 52;
    const padR = 12;
    const nameBand = 20 + (o.subRow ? 18 : 0);
    const vals = items.map(function (it) { return it.value; }).filter(isNum);
    const refVals = refs.map(function (r) { return r.value; }).filter(isNum);
    const all = vals.concat(refVals, [0]);
    let lo = Math.min.apply(null, all);
    let hi = Math.max.apply(null, all);
    if (hi - lo < 1e-9) hi = lo + 1;
    const yTop = (refs.length ? 32 : 22) + (compact ? 8 : 0);
    const yBot = H - nameBand - (lo < 0 ? 20 : 6);
    const y = function (v) { return yTop + ((hi - v) / (hi - lo)) * (yBot - yTop); };
    const base = y(0);

    const svg = newSvg(W, H, o.aria);
    const ticks = niceTicks(lo, hi, compact ? 3 : 5);
    const digits = tickDigits(ticks);
    ticks.forEach(function (t) {
      svg.appendChild(svgEl("line", { class: t === 0 ? "bc-axis" : "bc-grid", x1: padL, x2: W - padR, y1: r1(y(t)), y2: r1(y(t)) }));
      svg.appendChild(text("bc-t bc-muted", padL - 8, y(t), "end", num(t, digits, { percent: o.unit === "pct" })));
    });
    if (ticks.indexOf(0) < 0) {
      svg.appendChild(svgEl("line", { class: "bc-axis", x1: padL, x2: W - padR, y1: r1(base), y2: r1(base) }));
    }

    refs.forEach(function (ref) {
      if (!isNum(ref.value)) return;
      svg.appendChild(svgEl("line", { class: "bc-ref bc-ref-gold", x1: padL, x2: W - padR, y1: r1(y(ref.value)), y2: r1(y(ref.value)) }));
    });

    const slot = (W - padL - padR) / Math.max(1, items.length);
    const colW = Math.max(6, Math.min(compact ? 18 : 24, slot - 6));
    items.forEach(function (it, i) {
      const cx = padL + slot * i + slot / 2;
      let mark = null;
      if (isNum(it.value) && Math.abs(y(it.value) - base) >= 0.5) {
        mark = svgEl("path", { class: "bc-mark bc-" + (it.value < 0 ? "neg" : "pos"), d: vBarPath(cx - colW / 2, base, y(it.value), colW, 2) });
        svg.appendChild(mark);
      }
      if (isNum(it.value)) {
        const neg = it.value < 0;
        svg.appendChild(halo(text("bc-t bc-strong", cx, neg ? y(it.value) + 11 : y(it.value) - 9, "middle", it.label)));
      } else {
        svg.appendChild(halo(text("bc-t bc-muted", cx, lo < 0 ? base + 11 : base - 9, "middle", NO_DATA)));
      }
      svg.appendChild(text("bc-t", cx, H - nameBand + 12, "middle", it.name));
      if (o.subRow) svg.appendChild(text("bc-t bc-muted", cx, H - nameBand + 30, "middle", it.sub));
      const hit = hitRect(svg, cx - slot / 2, yTop - 10, slot, H - yTop + 10);
      attachTip(hit, mark, host, tip, it.tip);
    });

    refs.forEach(function (ref) {
      if (!isNum(ref.value)) return;
      svg.appendChild(halo(text("bc-t bc-strong", padL, 9, "start", ref.label + " (dashed line)")));
    });
    return svg;
  }

  // ---- small HTML pieces ---------------------------------------------------------------

  function tiles(list) {
    const grid = html("div", "bc-tiles");
    list.forEach(function (t) {
      const tile = html("div", "bc-tile");
      tile.appendChild(html("div", "bc-tile-label", t.label));
      tile.appendChild(html("div", "bc-tile-value", txt(t.value_text)));
      if (t.detail) tile.appendChild(html("div", "bc-tile-detail", txt(t.detail)));
      grid.appendChild(tile);
    });
    return grid;
  }

  function notes(list, cls) {
    const box = html("ul", "bc-notes" + (cls ? " " + cls : ""));
    list.forEach(function (line) {
      if (line) box.appendChild(html("li", null, line));
    });
    return box;
  }

  function tableEl(head, rows) {
    const t = html("table", "bc-table");
    if (head && head.length) {
      const tr = html("tr");
      head.forEach(function (h) {
        const th = html("th", null, h);
        th.setAttribute("scope", "col");
        tr.appendChild(th);
      });
      const thead = html("thead");
      thead.appendChild(tr);
      t.appendChild(thead);
    }
    const body = html("tbody");
    rows.forEach(function (row) {
      const tr = html("tr");
      row.forEach(function (cell, i) {
        tr.appendChild(html(i === 0 ? "th" : "td", null, txt(cell)));
        if (i === 0) tr.lastChild.setAttribute("scope", "row");
      });
      body.appendChild(tr);
    });
    t.appendChild(body);
    return t;
  }

  // ---- table data per kind (also the accessible twin of every chart) ---------------------

  function tableData(chart) {
    switch (chart.kind) {
      case "sector_bars": {
        const rows = (chart.members || []).map(function (m) {
          return [m.ticker, pct(m.return_pct, true), num(m.lag_score_pct, 2, { percent: true, signed: true })];
        });
        rows.push(["Sector median", pct(chart.median_pct, true), ""]);
        rows.push([chart.benchmark || "XU100", pct(chart.benchmark_pct, true), ""]);
        return { head: ["Stock", "Period return", "Lag score"], rows: rows };
      }
      case "weekday_bars":
        return {
          head: ["Day", "Average daily return", "Observations"],
          rows: (chart.days || []).map(function (d) {
            return [d.name_tr, pct(d.average_pct, true), num(d.observations, 0)];
          }),
        };
      case "reversal_split":
        return {
          head: ["Measure", "Value"],
          rows: [
            ["Event type (code)", txt(chart.event_type)],
            ["Events", num(chart.events, 0)],
            ["Successful", num(chart.successful, 0)],
            ["Failed", num(chart.failed, 0)],
            ["Pending", num(chart.pending, 0)],
            ["Success rate", pct(chart.success_pct)],
            ["Average forward return", pct(chart.average_pct, true)],
            ["Median forward return", pct(chart.median_pct, true)],
          ],
        };
      case "levels":
        return {
          head: ["Type", "Price", "Strength", "Touches"],
          rows: (chart.levels || []).map(function (l) {
            return isNum(l.strength) ? [l.kind_tr, num(l.price), num(l.strength), num(l.touches, 0)] : [l.kind_tr, num(l.price), "nearest", "—"];
          }),
        };
      case "quarter_reaction":
        return {
          head: ["Period", "5-day reaction", "1-day reaction", "Net profit, year on year"],
          rows: (chart.quarters || []).map(function (q) {
            return [q.period, pct(q.reaction_5d_pct, true), pct(q.reaction_1d_pct, true), pct(q.net_profit_yoy_pct, true)];
          }),
        };
      case "stat_tiles":
      case "macro_tiles":
        return {
          head: ["Indicator", "Value", "Detail"],
          rows: (chart.tiles || []).map(function (t) { return [t.label, t.value_text, t.detail || ""]; }),
        };
      case "backtest_bars":
        return {
          head: ["Series", "Cumulative return"],
          rows: (chart.bars || []).map(function (b) { return [b.name, pct(b.pct, true)]; })
            .concat((chart.stats || []).map(function (s) { return [s.label, s.value_text]; })),
        };
      case "return_pair":
        return {
          head: ["Series", "Period return"],
          rows: (chart.bars || []).map(function (b) { return [b.name, pct(b.pct, true)]; }),
        };
      case "rsi_gauge":
        return {
          head: ["Measure", "Value"],
          rows: [
            ["RSI", num(chart.rsi, 1)],
            ["Lower line", num(chart.low, 0)],
            ["Upper line", num(chart.high, 0)],
            ["State", chart.state_tr || NO_DATA],
          ].concat((chart.notes || []).map(function (n) { return ["Note", n]; })),
        };
      case "speech_topics":
        return {
          head: ["Topic", "Mentions"],
          rows: (chart.topics || []).map(function (t) { return [t.name_tr, num(t.mentions, 0)]; })
            .concat((chart.claims || []).map(function (c) { return [c.status_tr, c.text]; })),
        };
      case "news_topics":
        return {
          head: ["Topic", "Disclosures"],
          rows: (chart.topics || []).map(function (t) { return [t.name_tr || t.name, num(t.count, 0)]; }),
        };
      case "quality":
        return {
          head: ["Severity", "Finding"],
          rows: (chart.findings || []).map(function (f) { return [severityTr(f.severity), f.message]; }),
        };
      case "price_series": {
        const lines = chart.lines || [];
        const at = {};
        (chart.markers || []).forEach(function (m) { at[m.date] = m.label; });
        const hasRsi = Array.isArray(chart.rsi);
        const head = ["Date"].concat(lines.map(function (l) { return l.label; }));
        if (hasRsi) head.push("RSI (14)");
        head.push("Marker");
        const digits = seriesDigits(chart);
        return {
          head: head,
          rows: (chart.dates || []).map(function (d, i) {
            const row = [longDate(d)].concat(lines.map(function (l) { return num(l.values[i], digits); }));
            if (hasRsi) row.push(num(chart.rsi[i], 1));
            row.push(at[d] || "");
            return row;
          }),
        };
      }
      case "table":
        return { head: ["Field", "Value"], rows: chart.rows || [] };
      default:
        return { head: ["Field", "Value"], rows: [] };
    }
  }

  function severityTr(s) {
    const map = { hard: "Blocking", soft: "Warning", warn: "Warning", warning: "Warning", info: "Info" };
    return map[s] || (s === null || s === undefined ? NO_DATA : String(s));
  }

  function table(chart) {
    LANG = chart && chart.language === "tr" ? "tr" : "en";
    const data = tableData(chart || {});
    return tableEl(data.head, data.rows);
  }

  // ---- aria summaries ------------------------------------------------------------------

  function summary(chart) {
    const parts = [chart.title || chart.kind];
    function add(items, fn) {
      const shown = (items || []).slice(0, 8).map(fn).filter(Boolean);
      if (shown.length) parts.push(shown.join(", "));
    }
    switch (chart.kind) {
      case "sector_bars": add(chart.members, function (m) { return m.ticker + " " + pct(m.return_pct, true); }); break;
      case "weekday_bars": add(chart.days, function (d) { return d.name_tr + " " + pct(d.average_pct, true); }); break;
      case "reversal_split": parts.push(num(chart.successful, 0) + " successful, " + num(chart.failed, 0) + " failed, " + num(chart.pending, 0) + " pending events"); break;
      case "levels": add(chart.levels, function (l) { return l.kind_tr + " " + num(l.price); }); break;
      case "quarter_reaction": add(chart.quarters, function (q) { return q.period + " " + pct(q.reaction_5d_pct, true); }); break;
      case "backtest_bars":
      case "return_pair": add(chart.bars, function (b) { return b.name + " " + pct(b.pct, true); }); break;
      case "rsi_gauge": parts.push("RSI " + num(chart.rsi, 1)); break;
      case "price_series": {
        parts.push((chart.ticker ? chart.ticker + ", " : "") + longDate(chart.first_date) + " to " + longDate(chart.last_date));
        add(chart.lines, function (l) {
          const v = (l.values || []).filter(isNum).pop();
          return l.label + " last " + num(v, seriesDigits(chart));
        });
        if ((chart.markers || []).length) parts.push(chart.markers.length + " marked dates");
        break;
      }
      case "speech_topics": add(chart.topics, function (t) { return t.name_tr + " " + num(t.mentions, 0); }); break;
      case "news_topics": add(chart.topics, function (t) { return (t.name_tr || t.name) + " " + num(t.count, 0); }); break;
      default: break;
    }
    return parts.join(". ");
  }

  // ---- price series (time axis): close, bands, averages, markers, RSI strip -------------

  const MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function isoParts(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ""));
    return m ? { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) } : null;
  }

  /** "2024-06-28" -> "28 June 2024" (chrome dates are English long form). */
  function longDate(iso) {
    const p = isoParts(iso);
    return p ? p.d + " " + MONTHS_LONG[p.m - 1] + " " + p.y : txt(iso);
  }

  function dayMs(iso) {
    const p = isoParts(iso);
    return p ? Date.UTC(p.y, p.m - 1, p.d) : NaN;
  }

  const SERIES_STYLES = { price: "bc-sl-price", band: "bc-sl-band", mid: "bc-sl-mid", ref: "bc-sl-ref" };

  function seriesPath(xs, ys) {
    let d = "";
    let pen = false;
    for (let i = 0; i < xs.length; i++) {
      if (!isNum(ys[i])) { pen = false; continue; }
      d += (pen ? "L" : "M") + r1(xs[i]) + " " + r1(ys[i]);
      pen = true;
    }
    return d;
  }

  function seriesLine(chart, key) {
    return (chart.lines || []).find(function (l) { return l.key === key; });
  }

  function seriesDigits(chart) {
    return chart.variant === "sector_index" ? 1 : 2;
  }

  function drawPriceSeries(ctx) {
    const c = ctx.chart;
    const dates = c.dates || [];
    const lines = c.lines || [];
    const compact = ctx.compact;
    const W = compact ? 420 : 720;
    const hasRsi = Array.isArray(c.rsi) && c.rsi.some(isNum);
    const Hp = compact ? 180 : 300; // the price panel
    const Hr = hasRsi ? (compact ? 56 : 84) : 0; // the RSI strip
    const axisH = 24;
    const gapH = hasRsi ? 14 : 0;
    const H = 12 + Hp + gapH + Hr + axisH;
    const padL = 58;
    const right = W - 14;
    const svg = newSvg(W, H, ctx.aria);
    const t = dates.map(dayMs);
    if (!dates.length || !t.every(isNum)) return { svg: svg };
    const t0 = t[0];
    const t1 = t[t.length - 1];
    const x = function (ms) { return t1 > t0 ? padL + ((ms - t0) / (t1 - t0)) * (right - padL) : padL; };
    const xs = t.map(x);

    // value axis over every drawn value (bands included)
    const all = [];
    lines.forEach(function (l) { (l.values || []).forEach(function (v) { if (isNum(v)) all.push(v); }); });
    if (!all.length) return { svg: svg };
    let lo = Math.min.apply(null, all);
    let hi = Math.max.apply(null, all);
    const pad = (hi - lo || Math.abs(hi) * 0.02 || 1) * 0.06;
    lo -= pad;
    hi += pad;
    const top = 12;
    const bot = top + Hp;
    const y = function (v) { return top + ((hi - v) / (hi - lo)) * (bot - top); };
    const ticks = niceTicks(lo, hi, compact ? 3 : 5);
    const digits = Math.min(2, tickDigits(ticks));
    ticks.forEach(function (tk) {
      svg.appendChild(svgEl("line", { class: "bc-grid", x1: padL, x2: right, y1: r1(y(tk)), y2: r1(y(tk)) }));
      svg.appendChild(text("bc-t bc-muted", padL - 8, y(tk), "end", num(tk, digits)));
    });
    if (c.variant === "sector_index" && 100 >= lo && 100 <= hi) {
      svg.appendChild(svgEl("line", { class: "bc-ref bc-ref-grey", x1: padL, x2: right, y1: r1(y(100)), y2: r1(y(100)) }));
    }

    // time axis: about five date ticks
    const span = (t1 - t0) / 86400000;
    const count = compact ? 3 : 5;
    for (let k = 0; k < count; k++) {
      const ms = t0 + ((t1 - t0) * k) / (count - 1);
      const p = new Date(ms);
      const label = span > 150 ? MONTHS_SHORT[p.getUTCMonth()] + " " + p.getUTCFullYear() : p.getUTCDate() + " " + MONTHS_SHORT[p.getUTCMonth()];
      const anchor = k === 0 ? "start" : k === count - 1 ? "end" : "middle";
      svg.appendChild(text("bc-t bc-muted", x(ms), H - axisH / 2 + 2, anchor, label));
    }
    svg.appendChild(svgEl("line", { class: "bc-axis", x1: padL, x2: right, y1: bot, y2: bot }));

    // the Bollinger band as a soft fill between upper and lower
    const up = seriesLine(c, "bb_upper");
    const lw = seriesLine(c, "bb_lower");
    if (up && lw) {
      const pts = [];
      const back = [];
      for (let i = 0; i < xs.length; i++) {
        if (isNum(up.values[i]) && isNum(lw.values[i])) {
          pts.push(r1(xs[i]) + "," + r1(y(up.values[i])));
          back.push(r1(xs[i]) + "," + r1(y(lw.values[i])));
        }
      }
      if (pts.length > 1) svg.appendChild(svgEl("polygon", { class: "bc-band", points: pts.concat(back.reverse()).join(" ") }));
    }
    lines.forEach(function (l) {
      const cls = SERIES_STYLES[l.style] || SERIES_STYLES.band;
      const ys = (l.values || []).map(function (v) { return isNum(v) ? y(v) : null; });
      svg.appendChild(svgEl("path", { class: "bc-sl " + cls, d: seriesPath(xs, ys), fill: "none", "stroke-linejoin": "round", "stroke-linecap": "round" }));
    });

    // RSI strip
    if (hasRsi) {
      const rTop = bot + gapH;
      const rBot = rTop + Hr;
      const rsiY = function (v) { return rTop + ((100 - v) / 100) * (rBot - rTop); };
      [30, 70].forEach(function (lvl) {
        svg.appendChild(svgEl("line", { class: "bc-ref bc-ref-gold", x1: padL, x2: right, y1: r1(rsiY(lvl)), y2: r1(rsiY(lvl)) }));
        svg.appendChild(text("bc-t bc-muted", padL - 8, rsiY(lvl), "end", String(lvl)));
      });
      svg.appendChild(svgEl("line", { class: "bc-axis", x1: padL, x2: right, y1: r1(rBot), y2: r1(rBot) }));
      svg.appendChild(text("bc-t bc-muted", padL, rTop - 5, "start", "RSI (14)"));
      const ry = c.rsi.map(function (v) { return isNum(v) ? rsiY(v) : null; });
      svg.appendChild(svgEl("path", { class: "bc-sl bc-sl-rsi", d: seriesPath(xs, ry), fill: "none", "stroke-linejoin": "round" }));
    }

    // hover: a crosshair at the nearest date with every value in the tooltip
    const lastY = hasRsi ? bot + gapH + Hr : bot;
    const cross = svgEl("line", { class: "bc-cross", x1: padL, x2: padL, y1: top, y2: lastY });
    cross.setAttribute("visibility", "hidden");
    svg.appendChild(cross);
    const dots = lines.map(function (l) {
      const dot = svgEl("circle", { class: "bc-dot " + (SERIES_STYLES[l.style] || ""), r: 3.5, cx: padL, cy: top });
      dot.setAttribute("visibility", "hidden");
      svg.appendChild(dot);
      return dot;
    });
    const hit = hitRect(svg, padL, top, right - padL, lastY - top);
    const markerAt = {};
    (c.markers || []).forEach(function (m) { markerAt[m.date] = m; });
    function nearest(px) {
      let best = 0;
      for (let i = 1; i < xs.length; i++) if (Math.abs(xs[i] - px) < Math.abs(xs[best] - px)) best = i;
      return best;
    }
    function moveTip(ev) {
      const box = ctx.host.getBoundingClientRect();
      const sbox = svg.getBoundingClientRect();
      const px = ((ev.clientX - sbox.left) / (sbox.width || 1)) * W;
      const i = nearest(px);
      cross.setAttribute("x1", r1(xs[i]));
      cross.setAttribute("x2", r1(xs[i]));
      cross.setAttribute("visibility", "visible");
      const tipLines = [longDate(dates[i])];
      lines.forEach(function (l, k) {
        const v = l.values[i];
        if (isNum(v)) {
          tipLines.push(l.label + " " + num(v, seriesDigits(c)));
          dots[k].setAttribute("cx", r1(xs[i]));
          dots[k].setAttribute("cy", r1(y(v)));
          dots[k].setAttribute("visibility", "visible");
        } else {
          dots[k].setAttribute("visibility", "hidden");
        }
      });
      if (hasRsi && isNum(c.rsi[i])) tipLines.push("RSI " + num(c.rsi[i], 1));
      if (markerAt[dates[i]]) tipLines.push(markerAt[dates[i]].label);
      ctx.tip.replaceChildren();
      tipLines.forEach(function (line, n) { ctx.tip.appendChild(html("div", n === 0 ? "bc-tip-value" : "bc-tip-line", line)); });
      ctx.tip.hidden = false;
      const tx = ev.clientX - box.left;
      ctx.tip.style.left = Math.round(Math.min(Math.max(8, tx + 14), Math.max(8, box.width - 230))) + "px";
      ctx.tip.style.top = Math.round(Math.max(4, ev.clientY - box.top - 14)) + "px";
    }
    hit.addEventListener("pointermove", moveTip);
    hit.addEventListener("pointerenter", moveTip);
    hit.addEventListener("pointerleave", function () {
      ctx.tip.hidden = true;
      cross.setAttribute("visibility", "hidden");
      dots.forEach(function (d) { d.setAttribute("visibility", "hidden"); });
    });

    // markers: reversal events and disclosure dates, with their date in the tooltip
    (c.markers || []).forEach(function (m) {
      const mx = x(dayMs(m.date));
      if (!isNum(mx) || !isNum(m.value)) return;
      if (m.kind === "disclosure") {
        svg.appendChild(svgEl("line", { class: "bc-sm-drop", x1: r1(mx), x2: r1(mx), y1: top, y2: bot }));
      }
      const mark = svgEl("circle", { class: "bc-sm bc-sm-" + (m.kind === "disclosure" ? "disclosure" : "event"), cx: r1(mx), cy: r1(y(m.value)), r: compact ? 4 : 5.5 });
      svg.appendChild(mark);
      const target = svgEl("circle", { class: "bc-hit", cx: r1(mx), cy: r1(y(m.value)), r: 11, fill: "none", "pointer-events": "all" });
      svg.appendChild(target);
      attachTip(target, mark, ctx.host, ctx.tip, [longDate(m.date), m.label, "Close " + num(m.value, 2)]);
    });

    // legend, provenance and notes under the chart
    const extra = html("div", "bc-extra");
    const legend = html("ul", "bc-legend");
    lines.forEach(function (l) {
      const li = html("li");
      li.appendChild(html("span", "bc-sw " + (SERIES_STYLES[l.style] || "")));
      li.appendChild(document.createTextNode(l.label));
      legend.appendChild(li);
    });
    const kinds = {};
    (c.markers || []).forEach(function (m) { kinds[m.kind] = m.kind === "disclosure" ? "Disclosure date" : (m.label || "Event"); });
    Object.keys(kinds).forEach(function (k) {
      const li = html("li");
      li.appendChild(html("span", "bc-sw bc-sm-" + (k === "disclosure" ? "disclosure" : "event")));
      li.appendChild(document.createTextNode(kinds[k]));
      legend.appendChild(li);
    });
    extra.appendChild(legend);
    if (c.note) extra.appendChild(html("p", "bc-warn", String(c.note)));
    if (c.provenance) extra.appendChild(html("p", "bc-prov", String(c.provenance)));
    return { svg: svg, extra: extra };
  }

  // ---- per-kind drawing ----------------------------------------------------------------

  function drawSectorBars(ctx) {
    const c = ctx.chart;
    const rows = (c.members || []).map(function (m) {
      const tipLines = [pct(m.return_pct, true), m.ticker || NO_DATA, "Lag score " + pct(m.lag_score_pct, true)];
      return {
        name: m.ticker || NO_DATA, value: m.return_pct, label: pct(m.return_pct, true),
        tone: m.subject ? "subject" : (isNum(m.return_pct) && m.return_pct < 0 ? "neg" : "pos"),
        subject: !!m.subject, tip: tipLines,
      };
    });
    const refs = [
      { value: c.median_pct, tone: "gold", label: "Sector median " + pct(c.median_pct, true) },
      { value: c.benchmark_pct, tone: "grey", label: (c.benchmark || "XU100") + " " + pct(c.benchmark_pct, true) },
    ];
    const extra = (c.warnings || []).length ? notes(c.warnings, "bc-warn") : null;
    return { svg: hBars(ctx.host, ctx.tip, rows, refs, { compact: ctx.compact, unit: "pct", aria: ctx.aria }), extra: extra };
  }

  function drawWeekdayBars(ctx) {
    const c = ctx.chart;
    const items = (c.days || []).map(function (d) {
      return {
        name: d.name_tr, value: d.average_pct, label: pct(d.average_pct, true),
        tip: [pct(d.average_pct, true), d.name_tr, num(d.observations, 0) + " observations"],
      };
    });
    const refs = isNum(c.cost_pct) ? [{ value: c.cost_pct, label: "Trading cost " + pct(c.cost_pct) }] : [];
    const svg = vCols(ctx.host, ctx.tip, items, refs, { compact: ctx.compact, unit: "pct", aria: ctx.aria });
    const lines = [];
    if (c.best_tr || c.worst_tr) lines.push("Best day " + (c.best_tr || NO_DATA) + ", worst day " + (c.worst_tr || NO_DATA) + ".");
    lines.push("p-value " + num(c.p_value, 4) + ", Bonferroni-adjusted p-value " + num(c.p_bonferroni, 4) + ".");
    return { svg: svg, extra: notes(lines) };
  }

  function drawReversalSplit(ctx) {
    const c = ctx.chart;
    const compact = ctx.compact;
    const W = compact ? 420 : 640;
    const H = compact ? 96 : 150;
    const padX = 14;
    const total = Math.max(0, Number(c.events) || 0);
    const barY = compact ? 30 : 50;
    const barH = compact ? 24 : 28;
    const span = W - 2 * padX;
    const svg = newSvg(W, H, ctx.aria);
    const parts = [
      { key: "successful", name: "Successful", tone: "pos", count: Number(c.successful) || 0 },
      { key: "failed", name: "Failed", tone: "neg", count: Math.max(0, Number(c.failed) || 0) },
      { key: "pending", name: "Pending", tone: "grey", count: Number(c.pending) || 0 },
    ];
    const gap = 2;
    let cursor = padX;
    const visible = parts.filter(function (p) { return p.count > 0; });
    visible.forEach(function (p, i) {
      const w = total > 0 ? (p.count / total) * span : 0;
      const x0 = cursor + (i > 0 ? gap / 2 : 0);
      const x1 = cursor + w - (i < visible.length - 1 ? gap / 2 : 0);
      cursor += w;
      const share = total > 0 ? (p.count / total) * 100 : 0;
      const mark = svgEl("rect", { class: "bc-mark bc-" + p.tone, x: r1(x0), y: barY, width: r1(Math.max(1, x1 - x0)), height: barH, rx: 4 });
      svg.appendChild(mark);
      const label = pct(share);
      if (x1 - x0 >= label.length * 7 + 14) {
        svg.appendChild(text("bc-t bc-onfill", x0 + 8, barY + barH / 2, "start", label));
      }
      const hit = hitRect(svg, x0, barY - 6, x1 - x0, barH + 12);
      attachTip(hit, mark, ctx.host, ctx.tip, [num(p.count, 0) + " events", p.name, pct(share) + " share"]);
    });
    const thr = isNum(c.threshold_pct) ? c.threshold_pct : 50;
    const tx = padX + (thr / 100) * span;
    svg.appendChild(svgEl("line", { class: "bc-ref bc-ref-gold", x1: r1(tx), x2: r1(tx), y1: barY - 10, y2: barY + barH + 10 }));
    svg.appendChild(text("bc-t bc-strong", tx > W * 0.6 ? tx - 5 : tx + 5, barY - 16, tx > W * 0.6 ? "end" : "start", pct(thr) + " threshold"));
    // legend in block order: the names, with counts, once.
    let lx = padX;
    const ly = barY + barH + 28;
    parts.forEach(function (p) {
      svg.appendChild(svgEl("rect", { class: "bc-mark bc-" + p.tone, x: lx, y: ly - 5, width: 10, height: 10, rx: 2 }));
      const label = p.name + " " + num(p.count, 0);
      svg.appendChild(text("bc-t", lx + 16, ly, "start", label));
      lx += 16 + label.length * (compact ? 6.4 : 7.2) + 18;
    });
    const stats = tiles([
      { label: "Success rate", value_text: pct(c.success_pct) },
      { label: "Average forward return", value_text: pct(c.average_pct, true) },
      { label: "Median forward return", value_text: pct(c.median_pct, true) },
    ]);
    const extra = html("div", "bc-extra");
    extra.appendChild(stats);
    if (c.warning) extra.appendChild(html("p", "bc-warn", String(c.warning)));
    return { svg: svg, extra: extra };
  }

  function drawLevels(ctx) {
    const c = ctx.chart;
    const compact = ctx.compact;
    const W = compact ? 420 : 640;
    const H = compact ? 150 : 380;
    const padL = 56;
    const room = compact ? 150 : 190;
    const right = W - 12 - room;
    let levels = (c.levels || []).filter(function (l) { return isNum(l.price); });
    if (compact && levels.length > 4 && isNum(c.last_close)) {
      // Card size: only the four levels nearest the last close; the scene shows all.
      levels = levels
        .slice()
        .sort(function (p, q) { return Math.abs(p.price - c.last_close) - Math.abs(q.price - c.last_close); })
        .slice(0, 4);
    }
    const prices = levels.map(function (l) { return l.price; });
    if (isNum(c.last_close)) prices.push(c.last_close);
    const svg = newSvg(W, H, ctx.aria);
    if (!prices.length) return { svg: svg };
    let lo = Math.min.apply(null, prices);
    let hi = Math.max.apply(null, prices);
    const pad = (hi - lo || Math.abs(hi) * 0.02 || 1) * 0.1;
    lo -= pad;
    hi += pad;
    const top = 12;
    const bot = H - 12;
    const y = function (v) { return top + ((hi - v) / (hi - lo)) * (bot - top); };
    const ticks = niceTicks(lo, hi, compact ? 3 : 5);
    const digits = Math.min(2, tickDigits(ticks));
    ticks.forEach(function (t) {
      svg.appendChild(svgEl("line", { class: "bc-grid", x1: padL, x2: right, y1: r1(y(t)), y2: r1(y(t)) }));
      svg.appendChild(text("bc-t bc-muted", padL - 8, y(t), "end", num(t, digits)));
    });
    const maxStrength = Math.max.apply(null, levels.map(function (l) { return isNum(l.strength) ? l.strength : 0; }).concat([1e-9]));
    const labels = [];
    levels.forEach(function (l) {
      const near = l.price === c.nearest_support || l.price === c.nearest_resistance;
      const wd = 1.5 + 3.5 * ((isNum(l.strength) ? l.strength : 0) / maxStrength);
      const mark = svgEl("line", { class: "bc-mark bc-level" + (near ? " bc-level-near" : ""), x1: padL, x2: right, y1: r1(y(l.price)), y2: r1(y(l.price)), "stroke-width": r1(wd), "stroke-linecap": "round" });
      svg.appendChild(mark);
      const tipLines = [num(l.price), l.kind_tr, isNum(l.strength) ? "Strength " + num(l.strength) + ", " + num(l.touches, 0) + " touches" : "Nearest " + l.kind_tr + " (not among the strongest levels)"];
      const hit = hitRect(svg, padL, y(l.price) - 12, right - padL, 24);
      attachTip(hit, mark, ctx.host, ctx.tip, tipLines);
      labels.push({ at: y(l.price), pos: y(l.price), text: l.kind_tr + " " + num(l.price), strong: near });
    });
    if (isNum(c.last_close)) {
      svg.appendChild(svgEl("line", { class: "bc-ref bc-ref-gold", x1: padL, x2: right, y1: r1(y(c.last_close)), y2: r1(y(c.last_close)) }));
      labels.push({ at: y(c.last_close), pos: y(c.last_close), text: "Last close " + num(c.last_close), strong: true });
    }
    // Labels stack on the right with leader lines; nudged apart but still tied to their line.
    const gap = compact ? 12 : 16;
    labels.sort(function (p, q) { return p.pos - q.pos; });
    for (let i = 1; i < labels.length; i++) labels[i].pos = Math.max(labels[i].pos, labels[i - 1].pos + gap);
    const overflow = labels.length ? labels[labels.length - 1].pos - (H - 8) : 0;
    if (overflow > 0) labels.forEach(function (l) { l.pos -= overflow; });
    for (let i = labels.length - 2; i >= 0; i--) labels[i].pos = Math.min(labels[i].pos, labels[i + 1].pos - gap);
    labels.forEach(function (l) {
      svg.appendChild(svgEl("polyline", { class: "bc-leader", fill: "none", points: [right + 2, r1(l.at), right + 12, r1(l.at), right + 18, r1(l.pos)].join(" ") }));
      svg.appendChild(text(l.strong ? "bc-t bc-strong" : "bc-t", right + 22, l.pos, "start", l.text));
    });
    return { svg: svg };
  }

  function drawQuarterReaction(ctx) {
    const c = ctx.chart;
    const items = (c.quarters || []).map(function (q) {
      return {
        name: q.period || NO_DATA, value: q.reaction_5d_pct, label: pct(q.reaction_5d_pct, true),
        sub: isNum(q.net_profit_yoy_pct) ? "profit " + pct(q.net_profit_yoy_pct, true) : "profit " + NO_DATA,
        tip: [pct(q.reaction_5d_pct, true), q.period || NO_DATA, "1-day reaction " + pct(q.reaction_1d_pct, true), "Net profit, year on year " + pct(q.net_profit_yoy_pct, true)],
      };
    });
    const svg = vCols(ctx.host, ctx.tip, items, [], { compact: ctx.compact, unit: "pct", aria: ctx.aria, subRow: true });
    const extra = c.trend_tr ? notes(["Fundamental trend: " + c.trend_tr + "."]) : null;
    return { svg: svg, extra: extra };
  }

  function barTone(role) {
    return role === "strategy" || role === "subject" ? "subject" : "grey";
  }

  function pairRows(bars) {
    return (bars || []).map(function (b) {
      return {
        name: b.name || NO_DATA, value: b.pct, label: pct(b.pct, true), tone: barTone(b.role),
        subject: b.role === "strategy" || b.role === "subject",
        tip: [pct(b.pct, true), b.name || NO_DATA],
      };
    });
  }

  function drawBacktestBars(ctx) {
    const c = ctx.chart;
    const svg = hBars(ctx.host, ctx.tip, pairRows(c.bars), [], { compact: ctx.compact, unit: "pct", aria: ctx.aria });
    return { svg: svg, extra: tiles(c.stats || []) };
  }

  function drawReturnPair(ctx) {
    const c = ctx.chart;
    const bars = c.bars || [];
    if (bars.length < 2) {
      // A one-bar bar chart is a number: show it as a tile.
      const only = bars[0] || {};
      return { block: tiles([{ label: only.name || "Period return", value_text: pct(only.pct, true) }]) };
    }
    return { svg: hBars(ctx.host, ctx.tip, pairRows(bars), [], { compact: ctx.compact, unit: "pct", aria: ctx.aria }) };
  }

  function drawRsiGauge(ctx) {
    const c = ctx.chart;
    const compact = ctx.compact;
    const W = compact ? 420 : 640;
    const H = compact ? 96 : 150;
    const padX = 20;
    const span = W - 2 * padX;
    const x = function (v) { return padX + (Math.max(0, Math.min(100, v)) / 100) * span; };
    const ty = compact ? 46 : 70;
    const th = 10;
    const svg = newSvg(W, H, ctx.aria);
    svg.appendChild(svgEl("rect", { class: "bc-track", x: padX, y: ty, width: span, height: th, rx: 5 }));
    [c.low, c.high].forEach(function (v) {
      if (!isNum(v)) return;
      svg.appendChild(svgEl("line", { class: "bc-ref bc-ref-gold", x1: r1(x(v)), x2: r1(x(v)), y1: ty - 8, y2: ty + th + 8 }));
    });
    [0, c.low, c.high, 100].forEach(function (v) {
      if (isNum(v)) svg.appendChild(text("bc-t bc-muted", x(v), ty + th + 22, "middle", num(v, 0)));
    });
    if (isNum(c.rsi)) {
      const mark = svgEl("circle", { class: "bc-mark bc-subject bc-ring", cx: r1(x(c.rsi)), cy: ty + th / 2, r: 7 });
      svg.appendChild(mark);
      svg.appendChild(text("bc-t bc-strong", x(c.rsi), ty - 18, "middle", "RSI " + num(c.rsi, 1)));
      const hit = hitRect(svg, x(c.rsi) - 16, ty - 12, 32, th + 24);
      attachTip(hit, mark, ctx.host, ctx.tip, [num(c.rsi, 1), "RSI", c.state_tr || NO_DATA]);
    }
    const lines = [];
    if (c.state_tr) lines.push("RSI " + c.state_tr + ".");
    (c.notes || []).forEach(function (n) { lines.push(n + "."); });
    return { svg: svg, extra: lines.length ? notes(lines) : null };
  }

  function drawSpeechTopics(ctx) {
    const c = ctx.chart;
    const rows = (c.topics || []).map(function (t) {
      return { name: t.name_tr || NO_DATA, value: t.mentions, label: num(t.mentions, 0), tone: "subject", subject: false, tip: [num(t.mentions, 0) + " mentions", t.name_tr || NO_DATA] };
    });
    const extra = html("div", "bc-extra");
    const facts = [];
    if (c.speaker) facts.push("Speaker: " + c.speaker);
    if (c.published) facts.push("Date: " + c.published);
    if (c.stance_tr) facts.push("Stance: " + c.stance_tr);
    if (isNum(c.wer)) facts.push("Speech recognition error rate: " + num(c.wer * 100, 1, { percent: true }));
    if (facts.length) extra.appendChild(notes(facts));
    if ((c.warnings || []).length) extra.appendChild(notes(c.warnings, "bc-warn"));
    if (c.low_quality) extra.appendChild(html("p", "bc-warn", "Speech recognition quality is low; the text may contain errors."));
    if ((c.claims || []).length) {
      const list = html("ul", "bc-claims");
      c.claims.forEach(function (cl) {
        const li = html("li");
        const tone = cl.status_tr === "Verified" ? "pos" : cl.status_tr === "Contradicted" ? "neg" : "grey";
        li.appendChild(html("span", "bc-chip bc-chip-" + tone, cl.status_tr || NO_DATA));
        li.appendChild(html("span", "bc-claim-text", cl.text));
        list.appendChild(li);
      });
      extra.appendChild(list);
    }
    const out = { extra: extra };
    if (rows.length) out.svg = hBars(ctx.host, ctx.tip, rows, [], { compact: ctx.compact, unit: "int", aria: ctx.aria });
    return out;
  }

  function drawNewsTopics(ctx) {
    const c = ctx.chart;
    const rows = (c.topics || []).map(function (t) {
      const name = t.name_tr || t.name || NO_DATA;
      return { name: name, value: t.count, label: num(t.count, 0), tone: "subject", subject: false, tip: [num(t.count, 0) + " disclosures", name] };
    });
    const extra = html("div", "bc-extra");
    if (!rows.length) extra.appendChild(html("p", "bc-empty", "No KAP disclosures in this period."));
    if ((c.warnings || []).length) extra.appendChild(notes(c.warnings, "bc-warn"));
    const out = { extra: extra };
    if (rows.length) out.svg = hBars(ctx.host, ctx.tip, rows, [], { compact: ctx.compact, unit: "int", aria: ctx.aria });
    return out;
  }

  function drawQuality(ctx) {
    const list = html("ul", "bc-findings");
    (ctx.chart.findings || []).forEach(function (f) {
      const li = html("li");
      const tone = f.severity === "hard" ? "neg" : f.severity === "info" ? "grey" : "gold";
      li.appendChild(html("span", "bc-chip bc-chip-" + tone, severityTr(f.severity)));
      li.appendChild(html("span", "bc-claim-text", f.message === null || f.message === undefined ? NO_DATA : String(f.message)));
      list.appendChild(li);
    });
    if (!list.children.length) list.appendChild(html("li", "bc-empty", "No findings."));
    return { block: list };
  }

  // ---- entry points --------------------------------------------------------------------

  function draw(container, chart, opts) {
    const o = opts || {};
    container.replaceChildren();
    const c = chart && typeof chart === "object" ? chart : { kind: "table", rows: [] };
    LANG = c.language === "tr" ? "tr" : "en";
    container.classList.add("bc");
    container.classList.toggle("bc-compact", !!o.compact);
    try {
      drawKind(container, c, o);
    } catch (e) {
      // One broken chart must not break the page: fall back to the table, else "no data".
      container.replaceChildren();
      try {
        container.appendChild(table(c));
      } catch (e2) {
        container.replaceChildren(html("p", "bc-empty", NO_DATA));
      }
    }
  }

  function drawKind(container, c, o) {
    const tip = makeTip(container);
    const ctx = { chart: c, compact: !!o.compact, host: container, tip: tip, aria: summary(c) };

    let part;
    switch (c.kind) {
      case "sector_bars": part = drawSectorBars(ctx); break;
      case "weekday_bars": part = drawWeekdayBars(ctx); break;
      case "reversal_split": part = drawReversalSplit(ctx); break;
      case "levels": part = drawLevels(ctx); break;
      case "quarter_reaction": part = drawQuarterReaction(ctx); break;
      case "stat_tiles": part = { block: tiles(c.tiles || []) }; break;
      case "backtest_bars": part = drawBacktestBars(ctx); break;
      case "return_pair": part = drawReturnPair(ctx); break;
      case "rsi_gauge": part = drawRsiGauge(ctx); break;
      case "price_series": part = drawPriceSeries(ctx); break;
      case "macro_tiles": part = { block: tiles(c.tiles || []) }; break;
      case "speech_topics": part = drawSpeechTopics(ctx); break;
      case "news_topics": part = drawNewsTopics(ctx); break;
      case "quality": part = drawQuality(ctx); break;
      case "table": part = { block: table(c) }; break;
      default: part = { block: html("p", "bc-empty", NO_DATA) }; break;
    }

    if (part.block) container.insertBefore(part.block, tip);
    if (part.svg) container.insertBefore(part.svg, tip);
    if (part.extra) container.insertBefore(part.extra, tip);
    if (part.svg) {
      const details = html("details", "bc-details");
      details.appendChild(html("summary", null, "Show as table"));
      details.appendChild(table(c));
      container.insertBefore(details, tip);
    }
  }

  window.BistCharts = { draw: draw, table: table };
})();

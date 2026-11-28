/* CSE-481 Engineering Economics — Educational use only. Not investment advice.
 *
 * The single question-centred page (design spec sections 4, 4.1, 6 and 10): model state band,
 * question box and preset chips, the live eight-step trace over SSE, the result stage with
 * evidence badges, evidence cards, human review and replay.
 *
 * Rules kept here: every user, model or tool text goes in through textContent or text nodes
 * (never as HTML); no style attributes (CSP style-src 'self'), only classes and CSSOM.
 */
(function () {
  "use strict";

  // ---- constants -----------------------------------------------------------------------

  const STEP_NAMES = ["Niyet", "Veri", "Kalite kapısı", "Analiz", "Backtest", "Kanıt", "Doğrulayıcı", "İnsan"];
  const MODEL_TEXT = {
    ready: "Yerel model hazır",
    missing: "Model etiketi sunucuda yok",
    down: "Yerel modele ulaşılamıyor",
    unknown: "Model durumu bilinmiyor",
  };
  const STEP_CLASS = {
    done: "done", reviewed: "done", skipped: "skipped", failed: "failed", blocked: "blocked",
    absent: "absent", waiting: "wait", wait: "wait",
  };
  const STEP_WORD = {
    done: "tamam", reviewed: "incelendi", skipped: "atlandı", failed: "başarısız", blocked: "durduruldu",
    absent: "bu soruda yok", waiting: "bekliyor", wait: "bekliyor", active: "çalışıyor",
  };
  const STEP_DEFAULT_DETAIL = {
    skipped: "atlandı", failed: "başarısız", blocked: "durduruldu", absent: "bu soruda yok", active: "çalışıyor",
  };
  const FINISHED_STEP = new Set(["done", "reviewed", "skipped", "failed", "blocked"]);
  const RED_NOTICES = new Set(["model_unavailable", "hard_block"]);
  const BLOCKING = new Set(["HARD_BLOCK", "ANALYSIS_UNSAFE"]);
  const LOG_TR = {
    gate_status: "Kalite kapısı",
    agent_result: "Sistemin sonucu",
    committed_evidence_set: "Kesinleşmiş kanıtlar",
    human_review_result: "İnsan kararı",
    human_review_reason: "Gerekçe",
    market_data_snapshot: "Veri anlık görüntüsü",
  };
  const MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
  const BUSY_ASK = "Bir analiz sürüyor; bitince yeniden sorun.";
  const BUSY_LATER = "Bir analiz sürüyor; bitince yeniden deneyin.";
  const DB_BUSY = "Veritabanı meşgul, birazdan yeniden deneyin.";
  const NO_REPLAY = "Tekrar oynatılacak araç çağrısı yok";
  // spec 10: asking stays possible when the model is down (the backup path must stay reachable)
  const DOWN_NOTE = "Yerel modele şu an ulaşılamıyor; soru gönderilirse yaklaşık 5 dakika sonra 'Modele ulaşılamadı' görünebilir.";
  const VALIDATOR_ORIGINAL = "Doğrulayıcının özgün iletisi: "; // view.VALIDATOR_ORIGINAL
  const MAX_PARAGRAPHS = 8;
  const STATUS_EVERY_MS = 30000;
  const RETRY_AFTER_MS = 1500;
  const PCT = /%[+-]?\d[\d.]*(?:,\d+)?/g;
  const COMMAND = "python -m ";
  const STORE_KEY = "bist-harness-job";
  const REPLAY_KEY = "bist-harness-replay:"; // + analysis_id
  const REVIEW_KEY = "bist-harness-review:"; // + analysis_id
  const MAX_STREAM_ERRORS = 5; // consecutive reconnects without a new event, then give up
  // server error codes (raw code shown when unknown)
  const ERROR_TR = {
    empty_question: "Soru boş olamaz.",
    question_too_long: "Soru en çok 500 karakter olabilir.",
    bad_json: "İstek okunamadı.",
    json_only: "İstek biçimi desteklenmiyor.",
    bad_length: "İstek boyu okunamadı.",
    too_large: "İstek çok büyük.",
    bad_review: "Karar ve gerekçe gerekli.",
    bad_analysis_id: "Analiz kimliği eksik.",
    unknown_analysis: "Bu analiz kayıtlarda bulunamadı.",
    unknown_job: "Bu iş sunucuda bulunamadı.",
    not_found: "Adres bulunamadı.",
    internal: "Sunucuda beklenmeyen bir hata oldu.",
    bad_host: "İstek bu sunucuya ait değil.",
    bad_origin: "İstek başka bir sayfadan geldi.",
  };
  // replay Difference.reason values
  const DIFF_REASON_TR = {
    "snapshot verify failed": "Anlık görüntü doğrulanamadı",
    "different snapshot": "Etkin anlık görüntü değişti",
    "changed output": "Araç çıktısı değişti",
  };

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  // ---- tiny DOM helpers ------------------------------------------------------------------

  function $(id) { return document.getElementById(id); }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function show(node, on) { node.hidden = !on; }

  function sleep(ms) { return new Promise(function (resolve) { setTimeout(resolve, ms); }); }

  function dateTr(iso) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
    if (!m) return String(iso || "");
    return Number(m[3]) + " " + MONTHS[Number(m[2]) - 1] + " " + m[1];
  }

  function elapsedTr(seconds) {
    if (seconds < 60) return seconds + " sn";
    const s = seconds % 60;
    return Math.floor(seconds / 60) + " dk " + (s < 10 ? "0" : "") + s + " sn";
  }

  function store(value) {
    try {
      if (value) window.sessionStorage.setItem(STORE_KEY, JSON.stringify(value));
      else window.sessionStorage.removeItem(STORE_KEY);
    } catch (e) { /* storage may be unavailable; resuming is only a convenience */ }
  }

  function stored() {
    try {
      const raw = window.sessionStorage.getItem(STORE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  }

  // Small per-analysis memory (replay result, saved decision) for a page refresh.
  function remember(key, value) {
    try { window.sessionStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* optional */ }
  }

  function recall(key) {
    try {
      const raw = window.sessionStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  }

  function errorTr(code, status) {
    if (code && Object.prototype.hasOwnProperty.call(ERROR_TR, code)) return ERROR_TR[code];
    return String(code || status);
  }

  function diffReasonTr(reason) {
    const text = String(reason || "");
    if (Object.prototype.hasOwnProperty.call(DIFF_REASON_TR, text)) return DIFF_REASON_TR[text];
    if (text.indexOf("tool failed: ") === 0) return "Araç çalışmadı: " + text.slice("tool failed: ".length);
    return text;
  }

  // Text with "%-12,06"-style numbers set in bold, red or green by sign (Draft 7 .n).
  function appendText(parent, text) {
    const s = String(text);
    let at = 0;
    for (const m of s.matchAll(PCT)) {
      if (m.index > at) parent.append(s.slice(at, m.index));
      const num = el("span", "n", m[0]);
      if (m[0][1] === "-") num.classList.add("neg");
      else if (m[0][1] === "+") num.classList.add("pos");
      parent.append(num);
      at = m.index + m[0].length;
    }
    if (at < s.length) parent.append(s.slice(at));
  }

  // snake_case names may break after an underscore (Draft 7 puts <wbr> there).
  function breakable(parent, text) {
    String(text).split("_").forEach(function (part, i, all) {
      parent.append(part + (i < all.length - 1 ? "_" : ""));
      if (i < all.length - 1) parent.append(document.createElement("wbr"));
    });
  }

  // A badge never starts a line on its own: the word before it (or the previous badge) and the
  // badge share one no-wrap span.
  function attachBadge(parent, textBefore, node) {
    let keep;
    if (textBefore) {
      const tail = /\S*\s*$/.exec(textBefore)[0];
      appendText(parent, textBefore.slice(0, textBefore.length - tail.length));
      keep = el("span", "keep");
      appendText(keep, tail);
      parent.append(keep);
    } else if (parent.lastChild && parent.lastChild.classList && parent.lastChild.classList.contains("keep")) {
      keep = parent.lastChild;
    } else {
      keep = el("span", "keep");
      parent.append(keep);
    }
    keep.append(node);
  }

  // ---- page state ------------------------------------------------------------------------

  const ui = {
    form: $("askform"), input: $("q"), send: $("send"), chips: $("chips"), askNote: $("asknote"),
    led: $("led"), modelText: $("modeltext"), modelPick: $("modelpick"), dataUntil: $("datauntil"),
    live: $("live"), stage: $("stage"), asked: $("asked"), label: $("label"), code: $("code"),
    answer: $("answer"), more: $("more"), notices: $("notices"), retryWrap: $("retrywrap"), retry: $("retry"),
    horizon: $("horizon"), hcap: $("hcap"), hsub: $("hsub"), hchart: $("hchart"),
    panel: $("panel"), ptitle: $("ptitle"), facts: $("facts"), ptext: $("ptext"),
    trace: $("trace"), steps: $("steps"), evidence: $("evidence"), figs: $("figs"),
    review: $("review"), reviewTitle: $("review-h"), reviewSub: $("reviewsub"), replay: $("replay"),
    verdicts: $("verdicts"), change: $("change"), diffs: $("diffs"), reasonForm: $("reasonform"),
    reasonLabel: $("reasonlabel"), reason: $("reason"), reasonErr: $("reason-err"), save: $("save"),
    cancel: $("cancel"), reviewDone: $("reviewdone"), log: $("log"),
  };

  const st = {
    status: null,
    mode: "welcome", // welcome | running | result | error
    running: false,
    job: null,
    es: null,
    finished: true,
    resumed: false,
    gotEvent: false,
    seenCalls: new Set(),
    steps: [],
    active: null,
    gate: null,
    timer: null,
    started: 0,
    lastQuestion: "",
    view: null,
    verdict: null,
    saved: null,
  };

  function announce(text) {
    ui.live.textContent = text;
  }

  // ---- band: model state, chips -----------------------------------------------------------

  function setModel(state) {
    const known = Object.prototype.hasOwnProperty.call(MODEL_TEXT, state) ? state : "unknown";
    ui.led.className = "led" + (known === "ready" ? "" : known === "unknown" ? " unknown" : " bad");
    ui.modelText.textContent = MODEL_TEXT[known];
  }

  async function loadStatus() {
    try {
      const r = await fetch("/api/status", { cache: "no-store" });
      if (!r.ok) throw new Error("status " + r.status);
      const s = await r.json();
      st.status = s;
      setModel(s.model_state);
      refreshDownNote();
      if (!ui.modelPick.options.length && s.model) ensureCurrentOption(s.model);
      ui.dataUntil.textContent = s.band_tr || "";
      if (!ui.chips.childElementCount) renderChips(s.chips || []);
      if (st.mode === "welcome") renderFacts();
    } catch (e) {
      setModel("unknown");
    }
  }

  // ---- model picker ---------------------------------------------------------------------

  const MODEL_ERR = {
    busy: "Bir analiz sürerken model değiştirilemez.",
    source_down: "Bu kaynağa şu an ulaşılamıyor.",
    unknown_model: "Bu model kaynakta bulunamadı.",
    unknown_source: "Bu kaynak tanınmıyor.",
  };

  function ensureCurrentOption(model, source) {
    const o = el("option", null, model);
    o.value = JSON.stringify([source || "remote", model]);
    o.selected = true;
    ui.modelPick.prepend(o);
  }

  function renderModels(data) {
    const sel = ui.modelPick;
    const cur = data.current || {};
    sel.replaceChildren();
    let found = false;
    (data.sources || []).forEach(function (src) {
      const group = document.createElement("optgroup");
      group.label = src.state === "ready" ? src.label : src.label + " (ulaşılamıyor)";
      const names = src.models || [];
      names.forEach(function (name) {
        const o = el("option", null, name);
        o.value = JSON.stringify([src.id, name]);
        if (src.id === cur.source && (name === cur.model || name === cur.model + ":latest")) {
          o.selected = true;
          found = true;
        }
        group.append(o);
      });
      if (!names.length) {
        const o = el("option", null, "model yok");
        o.disabled = true;
        group.append(o);
      }
      sel.append(group);
    });
    if (!found && cur.model) ensureCurrentOption(cur.model, cur.source);
    st.modelValue = sel.value;
  }

  async function loadModels() {
    if (st.running || document.activeElement === ui.modelPick) return;
    try {
      const r = await fetch("/api/models", { cache: "no-store" });
      if (!r.ok) throw new Error("models " + r.status);
      renderModels(await r.json());
    } catch (e) {
      /* keep what is shown */
    }
  }

  async function pickModel() {
    let pick;
    try { pick = JSON.parse(ui.modelPick.value); } catch (e) { return; }
    ui.modelPick.disabled = true;
    try {
      const r = await fetch("/api/model", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: pick[0], model: pick[1] }),
      });
      if (r.ok) {
        st.modelValue = ui.modelPick.value;
        askNote("");
      } else {
        const d = await r.json().catch(function () { return {}; });
        askNote(MODEL_ERR[d.error] || "Model değiştirilemedi.");
        ui.modelPick.value = st.modelValue;
      }
    } catch (e) {
      askNote("Model değiştirilemedi.");
      ui.modelPick.value = st.modelValue;
    } finally {
      ui.modelPick.disabled = st.running;
      loadStatus();
    }
  }

  ui.modelPick.addEventListener("change", pickModel);
  window.addEventListener("focus", loadModels);

  function renderChips(chips) {
    ui.chips.replaceChildren();
    chips.forEach(function (pair) {
      if (!Array.isArray(pair) || pair.length < 2) return;
      const text = String(pair[1]);
      const chip = el("button", "chip cut", pair[0]);
      chip.type = "button";
      chip.title = text;
      chip.disabled = st.running;
      chip.addEventListener("click", function () {
        if (st.running) return;
        ui.input.value = text;
        markChip(text);
        ask(text);
      });
      ui.chips.append(chip);
    });
  }

  function markChip(question) {
    Array.prototype.forEach.call(ui.chips.children, function (chip) {
      chip.classList.toggle("on", chip.title === question);
    });
  }

  function lock(on) {
    st.running = on;
    ui.input.readOnly = on;
    ui.send.disabled = on;
    Array.prototype.forEach.call(ui.chips.children, function (chip) { chip.disabled = on; });
    ui.modelPick.disabled = on;
    ui.stage.setAttribute("aria-busy", on ? "true" : "false");
    if (!on) refreshDownNote();
  }

  function askNote(text) {
    ui.askNote.textContent = text || "";
    show(ui.askNote, !!text);
  }

  // The note under the question box while the model is unreachable; it never blocks asking.
  function downNote() {
    return st.status && st.status.model_state === "down" ? DOWN_NOTE : "";
  }

  // The down note comes and goes with the model state (status poll, end of a run); any other
  // note under the question box is left alone.
  function refreshDownNote() {
    const note = ui.askNote.hidden ? "" : ui.askNote.textContent;
    if (!st.running && (note === "" || note === DOWN_NOTE)) askNote(downNote());
  }

  // ---- welcome ----------------------------------------------------------------------------

  function renderFacts() {
    const s = st.status;
    ui.facts.replaceChildren();
    if (!s) return;
    const rows = [
      ["Referans tarihi", dateTr(s.today)],
      ["Araç çağrıları", s.constrained_tools ? "Şemaya bağlı üretim" : "Serbest üretim"],
      ["Karar günlüğü", "Bu bilgisayarda"],
    ];
    rows.forEach(function (row) {
      ui.facts.append(el("dt", null, row[0]), el("dd", null, row[1]));
    });
  }

  // ---- asking and streaming ---------------------------------------------------------------

  async function postJSON(url, body) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    let data = null;
    try { data = await r.json(); } catch (e) { data = null; }
    return { status: r.status, data: data || {} };
  }

  // spec 10.9: review and replay wait 1.5 s and try once more when the harness lock is held
  async function postRetrying(url, body) {
    let r = await postJSON(url, body);
    if (r.status === 409) {
      await sleep(RETRY_AFTER_MS);
      r = await postJSON(url, body);
    }
    return r;
  }

  async function ask(raw) {
    const question = String(raw || "").trim();
    if (st.running) return;
    if (!question) {
      askNote("Önce bir soru yazın.");
      ui.input.focus();
      return;
    }
    askNote(downNote()); // a down model is only noted; the question still goes out
    lock(true);
    let r;
    try {
      r = await postJSON("/api/ask", { question: question });
    } catch (e) {
      lock(false);
      st.lastQuestion = question;
      showError("Bağlantı hatası", "Arayüz sunucusuna ulaşılamadı. Sunucu penceresinin açık olduğunu denetleyip yeniden deneyin.", question);
      return;
    }
    if (r.status === 409) {
      lock(false);
      askNote(BUSY_ASK);
      announce(BUSY_ASK);
      return;
    }
    if (r.status !== 202 || !r.data.job_id) {
      lock(false);
      const code = r.data.error;
      const text = code === "empty_question" || code === "question_too_long" ? errorTr(code, r.status)
        : "Soru gönderilemedi: " + errorTr(code, r.status);
      askNote(text);
      announce(text);
      return;
    }
    st.lastQuestion = question;
    startJob(r.data.job_id, question, false, Date.now());
  }

  function startJob(jobId, question, resumed, started) {
    closeStream();
    st.job = jobId;
    st.finished = false;
    st.resumed = resumed;
    st.gotEvent = false;
    st.seenCalls = new Set();
    st.steps = STEP_NAMES.map(function (name) { return { name: name, status: "wait", detail: "", code: "", tools: [], labels: [] }; });
    // The first model call (intent) gives no event for a while: step 1 works from the start.
    st.active = 1;
    st.gate = null;
    st.view = null;
    st.mode = "running";
    st.streamErrors = 0;
    st.started = Number(started) > 0 ? Number(started) : Date.now();
    store({ job: jobId, question: question, started: st.started });
    lock(true);
    renderRunning(question);
    announce(resumed ? "Analiz yeniden bağlandı" : "Analiz başladı");

    const es = new EventSource("/api/stream?job=" + encodeURIComponent(jobId));
    st.es = es;
    es.addEventListener("state", function (e) { st.streamErrors = 0; onState(parse(e.data)); });
    es.addEventListener("call", function (e) { st.streamErrors = 0; onCall(parse(e.data)); });
    es.addEventListener("done", function (e) { onDone(parse(e.data)); });
    es.addEventListener("error", function (e) {
      if (typeof e.data === "string" && e.data) {
        onFailed(parse(e.data));
      } else if (es.readyState === EventSource.CLOSED) {
        onLost();
      } else if (++st.streamErrors >= MAX_STREAM_ERRORS) {
        onLost(); // the browser would retry forever; give up after a few silent reconnects
      }
      // otherwise (CONNECTING) the browser reconnects; the server replays every event from the
      // start, calls are de-duplicated by seq and state events are idempotent.
    });
  }

  function parse(text) {
    try { return JSON.parse(text) || {}; } catch (e) { return {}; }
  }

  function closeStream() {
    if (st.es) st.es.close();
    st.es = null;
  }

  function finish(keepLocked) {
    st.finished = true;
    closeStream();
    clearInterval(st.timer);
    st.timer = null;
    if (!keepLocked) lock(false);
  }

  function renderRunning(question) {
    ui.asked.textContent = question || "";
    show(ui.asked, !!question);
    ui.label.className = "label working";
    ui.label.textContent = "Çalışıyor";
    const tick = function () {
      ui.code.textContent = "Geçen süre " + elapsedTr(Math.max(0, Math.round((Date.now() - st.started) / 1000)));
    };
    tick();
    show(ui.code, true);
    clearInterval(st.timer);
    st.timer = setInterval(tick, 1000);
    ui.answer.replaceChildren();
    ui.answer.classList.remove("open");
    ui.stage.classList.remove("tall");
    show(ui.more, false);
    ui.notices.replaceChildren();
    show(ui.retryWrap, false);
    show(ui.horizon, false);
    ui.panel.className = "panel working";
    ui.ptitle.textContent = "Analiz sürüyor";
    ui.facts.replaceChildren();
    show(ui.facts, false);
    ui.ptext.textContent = "Adımlar aşağıda sırayla yanıyor. Grafik ve kanıt kartları analiz bitince burada ve aşağıda görünür.";
    show(ui.ptext, true);
    show(ui.panel, true);
    show(ui.trace, true);
    renderSteps();
    show(ui.evidence, false);
    ui.figs.replaceChildren();
    show(ui.review, false);
  }

  function onState(d) {
    st.gotEvent = true;
    const i = Number(d.step) - 1;
    if (i >= 0 && i < st.steps.length) {
      const step = st.steps[i];
      if (d.status === "FAILED") step.status = "failed";
      else if (d.status === "RAN") step.status = step.status === "failed" ? "failed" : "done";
      else if (d.status === "SKIPPED") step.status = step.status === "wait" ? "skipped" : step.status;
      else if (step.status === "wait") step.status = "absent";
    }
    const next = Number(d.next_step);
    st.active = next >= 1 && next <= 8 ? next : null;
    renderSteps();
    if (st.active) announce("Adım " + st.active + ", " + STEP_NAMES[st.active - 1] + ", çalışıyor");
  }

  function onCall(d) {
    st.gotEvent = true;
    const key = d.seq !== undefined && d.seq !== null ? String(d.seq) : null;
    if (key !== null) {
      if (st.seenCalls.has(key)) return;
      st.seenCalls.add(key);
    }
    const i = Number(d.step) - 1;
    if (i < 0 || i >= st.steps.length) return;
    st.steps[i].tools.push({ name: d.tool_tr || d.tool, allowed: d.allowed !== false, error: d.error || null });
    renderSteps();
  }

  function onDone(d) {
    const v = d.view;
    if (!v || typeof v !== "object") {
      finish();
      showError("Görünüm yok", "Analiz bitti ama sonuç görünümü gelmedi.", st.lastQuestion);
      return;
    }
    const earlier = v.replayable ? recall(REPLAY_KEY + v.analysis_id) : null;
    const replayNow = v.replayable && !earlier;
    // The automatic replay takes the harness lock: the ask controls stay locked until it ends,
    // so a chip click right after `done` does not meet a 409.
    finish(replayNow);
    let replaying = false;
    try {
      renderView(v);
      announce("Analiz bitti");
      if (replayNow) {
        replaying = true;
        runReplay(v.analysis_id)
          .catch(function () { replayText(["Tekrar oynatma sonucu gösterilemedi."], "err"); })
          .finally(function () { if (st.finished) lock(false); });
      } else if (earlier) {
        showReplay(earlier, false); // already replayed before a refresh: no second run
      } else if (v.reviewable) {
        ui.replay.textContent = NO_REPLAY;
      }
    } catch (e) {
      // A view that cannot be drawn: say so, and do not resume this job on a refresh (the
      // same view would fail again and keep the page locked).
      store(null);
      showError("Görünüm çizilemedi", "Analiz bitti ama sonuç bu sayfada gösterilemedi. Sayfayı yenileyip soruyu yeniden sorun.", st.lastQuestion);
    } finally {
      if (!replaying) lock(false);
    }
  }

  function onFailed(d) {
    finish();
    const cls = d.error || "Hata";
    showError(cls, d.message || "", st.lastQuestion);
  }

  function onLost() {
    if (st.finished) return;
    finish();
    if (st.resumed && !st.gotEvent) {
      // The stored job is gone (server restarted or job evicted): start clean.
      store(null);
      renderWelcome();
      return;
    }
    showError("Akış kesildi", "Canlı adım akışı kesildi. Analiz sunucuda sürüyor olabilir; birkaç saniye sonra yeniden sorun.", st.lastQuestion);
  }

  // ---- steps ------------------------------------------------------------------------------

  function renderSteps() {
    ui.steps.replaceChildren();
    let progress = 0;
    st.steps.forEach(function (s, i) {
      const n = i + 1;
      const isActive = st.active === n;
      const key = isActive ? "active" : s.status;
      const li = el("li", "step " + (isActive ? "active" : STEP_CLASS[s.status] || "wait"));
      li.id = "step-" + n;
      li.dataset.labels = (s.labels || []).join(" ");
      const node = el("div", "node", n);
      node.setAttribute("aria-hidden", "true");
      li.append(node, el("div", "t", s.name));
      const d = el("div", "d");
      if (n === 3 && st.gate) {
        // Draft 7's coloured tag, in Turkish ("Uyarıyla geçti"); the code (v.gate.status)
        // follows in small type and never breaks inside.
        const word = s.detail || st.gate;
        const tag = el("span", "tag", word);
        if (st.gate === "PASS_WITH_WARNINGS") tag.classList.add("warn");
        else if (st.gate !== "PASS") tag.classList.add("bad");
        d.append(tag);
        if (word !== st.gate) d.append(el("span", "tagcode", st.gate));
      } else {
        d.textContent = s.detail || STEP_DEFAULT_DETAIL[key] || "";
        if (s.detail && s.code) d.append(el("span", "tagcode", s.code)); // "Strateji A", A_TECHNICAL
      }
      li.append(d);
      li.append(el("span", "sr", "Durum: " + (STEP_WORD[key] || key)));
      if (s.tools && s.tools.length) {
        const ul = el("ul", "tools");
        s.tools.forEach(function (tool) {
          const item = el("li", "tool");
          breakable(item, String(tool.name || ""));
          if (!tool.allowed) {
            item.append(" ");
            item.append(el("span", "rej", "reddedildi"));
          } else if (tool.error) {
            item.append(" ");
            item.append(el("span", "rej", "hata"));
          }
          ul.append(item);
        });
        li.append(ul);
      }
      if (FINISHED_STEP.has(s.status)) progress = n;
      ui.steps.append(li);
    });
    ui.steps.style.setProperty("--progress", (progress / 8) * 100 + "%");
  }

  // ---- the finished view ------------------------------------------------------------------

  function renderView(v) {
    st.view = v;
    st.mode = "result";
    st.saved = null;
    ui.asked.textContent = v.question || "";
    show(ui.asked, !!v.question);
    ui.label.className = "label";
    ui.label.textContent = v.outcome_tr || "Sonuç yok";
    renderCode((v.code_line || "") + (v.model ? " Model: " + v.model + "." : ""), v.outcome || "");
    renderAnswer(v.answer || []);
    renderNotices(v.notices || []);
    show(ui.retryWrap, false);
    renderMain(v);

    st.gate = v.gate && v.gate.status ? v.gate.status : null;
    st.active = null;
    st.steps = (v.steps || []).map(function (s, i) {
      return {
        name: s.name || STEP_NAMES[i],
        status: s.status,
        detail: s.detail || "",
        code: s.code || "",
        tools: (s.tools || []).map(function (t) { return { name: t.name, allowed: t.allowed !== false, error: t.error || null }; }),
        labels: s.labels || [],
      };
    });
    show(ui.trace, true);
    renderSteps();
    renderCards(v);
    resetReview(v);
  }

  function renderCode(line, outcome) {
    ui.code.replaceChildren();
    show(ui.code, !!line);
    if (!line) return;
    const at = outcome ? line.indexOf(outcome) : -1;
    if (at < 0) {
      ui.code.textContent = line;
      return;
    }
    ui.code.append(line.slice(0, at), el("b", null, outcome), line.slice(at + outcome.length));
  }

  function committedOf(label) {
    const items = (st.view && st.view.evidence) || [];
    const item = items.find(function (e) { return e.label === label; });
    return item ? !!item.committed : null;
  }

  function badge(seg) {
    let node;
    const kind = seg.committed === true ? "kesinleşmiş" : seg.committed === false ? "gözlenen" : "listede yok";
    if (seg.card_id) {
      node = el("a", "ref", seg.e);
      node.href = "#" + seg.card_id;
      node.setAttribute("aria-label", "Kanıt " + seg.e + ", " + kind + ", karta git");
      bindBadge(node, String(seg.e), String(seg.card_id));
    } else {
      node = el("span", "ref none", seg.e);
      node.title = seg.committed === null || seg.committed === undefined ? "Bu etiket kanıt listesinde yok" : "Bu kanıtın kartı yok";
    }
    if (seg.committed === false) node.classList.add("obs");
    return node;
  }

  function highlight(label, cardId, on) {
    const card = document.getElementById(cardId);
    if (card) card.classList.toggle("hl", on);
    const sel = '.step[data-labels~="' + (window.CSS && CSS.escape ? CSS.escape(label) : label) + '"]';
    ui.steps.querySelectorAll(sel).forEach(function (step) { step.classList.toggle("hl", on); });
  }

  function bindBadge(node, label, cardId) {
    node.addEventListener("mouseenter", function () { highlight(label, cardId, true); });
    node.addEventListener("mouseleave", function () { highlight(label, cardId, false); });
    node.addEventListener("focus", function () { highlight(label, cardId, true); });
    node.addEventListener("blur", function () { highlight(label, cardId, false); });
    node.addEventListener("click", function (e) {
      const card = document.getElementById(cardId);
      if (!card) return;
      e.preventDefault();
      card.scrollIntoView({ behavior: reducedMotion.matches ? "auto" : "smooth", block: "center" });
      card.focus({ preventScroll: true });
    });
  }

  function renderAnswer(paragraphs) {
    ui.answer.replaceChildren();
    ui.answer.classList.remove("open");
    paragraphs.forEach(function (segments, i) {
      const p = el("p", i >= MAX_PARAGRAPHS ? "extra" : null);
      let pending = "";
      (segments || []).forEach(function (seg) {
        if (seg && typeof seg.t === "string") {
          pending += seg.t;
        } else if (seg && seg.e) {
          attachBadge(p, pending, badge(seg));
          pending = "";
        }
      });
      if (pending) appendText(p, pending);
      ui.answer.append(p);
    });
    // A long answer would push a centred chart out of view; the chart then sits at the top.
    ui.stage.classList.toggle("tall", paragraphs.length > 4);
    const long = paragraphs.length > MAX_PARAGRAPHS;
    show(ui.more, long);
    ui.more.setAttribute("aria-expanded", "false");
    ui.more.textContent = "Devamını göster";
  }

  function appendWithCommand(parent, text) {
    const at = text.indexOf(COMMAND);
    if (at < 0) {
      parent.textContent = text;
      return;
    }
    parent.append(text.slice(0, at), el("code", null, text.slice(at)));
  }

  function renderNotices(list) {
    ui.notices.replaceChildren();
    list.forEach(function (n) {
      const box = el("div", "notice" + (RED_NOTICES.has(n.kind) ? " bad" : ""));
      const lines = String(n.text || "").split("\n").filter(function (line) { return line.trim(); });
      if (!lines.length) return;
      const head = el("p", lines.length > 1 ? "head" : null);
      appendWithCommand(head, lines[0]);
      box.append(head);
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
        box.append(ul);
      }
      ui.notices.append(box);
    });
  }

  // Every chart goes through here: a drawing error falls back to "veri yok" (charts.js itself
  // falls back to the table first), never to a stuck page.
  function drawChart(box, chart, compact) {
    try {
      window.BistCharts.draw(box, chart, { compact: compact });
    } catch (e) {
      box.replaceChildren(el("p", "bc-empty", "veri yok"));
    }
  }

  function noChartReason(v) {
    const gate = v.gate && v.gate.status;
    if (v.outcome === "MODEL_UNAVAILABLE") return "Bu soruda analiz yapılmadı: modele ulaşılamadı.";
    if (v.outcome === "REFUSED_ADVICE") {
      return v.scenario === "PREDICTION_REQUEST" ? "Bu soruda analiz yapılmadı: tahmin istendi." : "Bu soruda analiz yapılmadı: tavsiye istendi.";
    }
    if (v.outcome === "OUT_OF_SCOPE") return "Bu soruda analiz yapılmadı: soru kapsam dışında.";
    if (gate && BLOCKING.has(gate)) return "Bu soruda analiz yapılmadı: kalite kapısı durdurdu.";
    if (v.outcome === "ANALYSIS_UNSAFE") return "Bu soruda analiz yapılmadı: soru güvenli biçimde yanıtlanamadı.";
    return "Bu soruda grafiğe dönüşen bir araç sonucu yok.";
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

  function renderMain(v) {
    const main = v.main_chart;
    if (main && typeof main === "object" && window.BistCharts) {
      const key = JSON.stringify(main);
      const card = (v.cards || []).find(function (c) { return c.chart && JSON.stringify(c.chart) === key; }) || {};
      ui.hcap.replaceChildren();
      if (card.labels && card.labels.length) ui.hcap.append(idSpans(card.labels));
      ui.hcap.append(el("span", "t", main.title || card.title || ""));
      if (card.kind_tr) ui.hcap.append(el("span", "k", card.kind_tr));
      ui.hsub.textContent = main.caption || "";
      show(ui.hsub, !!main.caption);
      drawChart(ui.hchart, main, false);
      show(ui.horizon, true);
      show(ui.panel, false);
      return;
    }
    show(ui.horizon, false);
    ui.hchart.replaceChildren();
    ui.panel.className = "panel";
    ui.ptitle.textContent = "Bu soruda grafik yok";
    show(ui.facts, false);
    ui.ptext.textContent = noChartReason(v);
    show(ui.ptext, true);
    show(ui.panel, true);
  }

  function renderCards(v) {
    ui.figs.replaceChildren();
    const cards = v.cards || [];
    const evidence = v.evidence || [];
    cards.forEach(function (c) {
      const fig = el("article", "fig");
      fig.id = c.card_id;
      fig.tabIndex = -1;
      const cap = el("div", "cap");
      if (c.labels && c.labels.length) cap.append(idSpans(c.labels));
      const title = el("span", "title", (c.chart && c.chart.title) || c.title || c.tool);
      title.id = c.card_id + "-t";
      cap.append(title, el("span", "kind", c.kind_tr || ""));
      fig.setAttribute("aria-labelledby", title.id);
      fig.append(cap);
      if (c.chart && c.chart.caption) fig.append(el("p", "fsub", c.chart.caption));
      if (c.chart && window.BistCharts) {
        const box = el("div", "fchart");
        fig.append(box);
        drawChart(box, c.chart, true);
      }
      const mine = evidence.filter(function (e) { return e.card_id === c.card_id; });
      if (mine.length) {
        const ul = el("ul", "sents");
        mine.forEach(function (e) {
          const li = el("li");
          attachBadge(li, String(e.sentence || "") + " ", el("span", "ref" + (e.committed ? "" : " obs"), e.label));
          ul.append(li);
        });
        fig.append(ul);
      }
      fig.append(el("div", "src", c.tool || ""));
      ui.figs.append(fig);
    });
    show(ui.evidence, cards.length > 0);
  }

  // ---- errors and welcome -------------------------------------------------------------------

  function showError(cls, message, question) {
    st.mode = "error";
    clearInterval(st.timer);
    st.timer = null;
    ui.asked.textContent = question || "";
    show(ui.asked, !!question);
    ui.label.className = "label bad";
    ui.label.textContent = "Analiz tamamlanamadı";
    ui.code.textContent = "Hata sınıfı: " + cls;
    show(ui.code, true);
    ui.answer.replaceChildren();
    ui.answer.classList.remove("open");
    ui.stage.classList.remove("tall");
    show(ui.more, false);
    const box = el("div", "notice bad");
    box.append(el("p", null, message || "Sunucu ayrıntı vermedi."));
    ui.notices.replaceChildren(box);
    show(ui.retryWrap, true);
    show(ui.horizon, false);
    show(ui.panel, false);
    st.active = null;
    const anyProgress = st.steps.some(function (s) { return s.status !== "wait"; });
    show(ui.trace, anyProgress);
    if (anyProgress) renderSteps();
    show(ui.evidence, false);
    show(ui.review, false);
    announce("Analiz tamamlanamadı: " + cls);
  }

  function renderWelcome() {
    st.mode = "welcome";
    show(ui.asked, false);
    ui.label.className = "label welcome";
    ui.label.textContent = "Bir soru sorun ya da hazır sorulardan birini seçin.";
    show(ui.code, false);
    ui.answer.replaceChildren(el("p", null,
      "Sorunuzu bu bilgisayardaki yerel model okur ve hangi analizin gerektiğine karar verir. " +
      "Harness veriyi yükler, kalite kapısından geçirir, araçları çalıştırır ve her sayıyı bir kanıta bağlar. " +
      "Doğrulayıcının onayladığı cevabı siz incelersiniz; son karar sizindir."));
    ui.stage.classList.remove("tall");
    show(ui.more, false);
    ui.notices.replaceChildren();
    show(ui.retryWrap, false);
    show(ui.horizon, false);
    ui.panel.className = "panel";
    ui.ptitle.textContent = "Bu oturum";
    show(ui.facts, true);
    renderFacts();
    show(ui.ptext, false);
    show(ui.panel, true);
    show(ui.trace, false);
    show(ui.evidence, false);
    show(ui.review, false);
    announce("Soru bekleniyor");
  }

  // ---- review -------------------------------------------------------------------------------

  function verdictButtons() {
    return Array.prototype.slice.call(ui.verdicts.querySelectorAll("button[data-verdict]"));
  }

  function pressVerdict(verdict) {
    st.verdict = verdict;
    verdictButtons().forEach(function (b) {
      b.setAttribute("aria-pressed", b.dataset.verdict === verdict ? "true" : "false");
    });
    ui.verdicts.classList.toggle("chosen", !!verdict);
  }

  function clearReasonError() {
    ui.reasonErr.textContent = "";
    show(ui.reasonErr, false);
    ui.reason.removeAttribute("aria-invalid");
  }

  function resetReview(v) {
    show(ui.review, !!v.reviewable);
    ui.review.classList.remove("saved");
    ui.reviewTitle.textContent = "Son karar sizin";
    ui.reviewSub.textContent = "Kabul, değişiklik ya da ret karar günlüğüne yazılır.";
    pressVerdict(null);
    show(ui.verdicts, true);
    show(ui.change, false);
    show(ui.reasonForm, false);
    show(ui.reviewDone, false);
    ui.reason.value = "";
    clearReasonError();
    ui.save.disabled = false;
    ui.save.textContent = "Kaydet";
    ui.replay.className = "replay";
    ui.replay.replaceChildren();
    ui.diffs.replaceChildren();
    show(ui.diffs, false);
    st.saved = null;
    if (!v.reviewable) return;
    // A refresh: the server puts the latest decision into step 8 (spec 10.2); this tab may also
    // remember the full confirmation (log fields) of a decision it saved itself.
    const step8 = (v.steps || [])[7] || {};
    if (step8.status !== "reviewed") return;
    const mine = recall(REVIEW_KEY + v.analysis_id);
    if (mine && mine.data && mine.data.verdict_tr === step8.detail) {
      st.saved = { verdict: mine.verdict, reason: mine.reason, data: mine.data };
    } else {
      st.saved = { verdict: null, reason: "", data: { verdict_tr: step8.detail || "", log: null } };
    }
    renderSaved(st.saved.data, true);
  }

  function openForm(verdict) {
    pressVerdict(verdict);
    ui.reasonLabel.textContent = "Gerekçe (zorunlu)";
    show(ui.reasonForm, true);
    clearReasonError();
    ui.reason.focus();
  }

  function reviewError(text) {
    ui.reasonErr.textContent = text;
    show(ui.reasonErr, true);
    announce(text);
  }

  async function saveReview(e) {
    e.preventDefault();
    if (!st.view || !st.verdict) return;
    const reason = ui.reason.value.trim();
    if (!reason) {
      ui.reason.setAttribute("aria-invalid", "true");
      reviewError("Gerekçe yazın; karar günlüğü gerekçesiz karar kaydetmez.");
      ui.reason.focus();
      return;
    }
    clearReasonError();
    ui.save.disabled = true;
    ui.save.textContent = "Kaydediliyor…";
    const id = st.view.analysis_id;
    const verdict = st.verdict; // the choice at the moment of saving
    savingReview(true);
    let r;
    try {
      r = await postRetrying("/api/review", { analysis_id: id, verdict: verdict, reason: reason });
    } catch (err) {
      r = null;
    }
    savingReview(false);
    if (r && r.status === 200) {
      remember(REVIEW_KEY + id, { verdict: verdict, reason: reason, data: r.data });
    }
    if (!st.view || st.view.analysis_id !== id) {
      // A new question started meanwhile; say what happened to the earlier decision.
      const note = r && r.status === 200 ? "Önceki analizin kararı kaydedildi." : "Önceki analizin kararı kaydedilemedi.";
      askNote(note);
      announce(note);
      return;
    }
    if (!r) return reviewError("Arayüz sunucusuna ulaşılamadı; karar kaydedilmedi.");
    if (r.status === 409) return reviewError(BUSY_LATER);
    if (r.status === 503) return reviewError(r.data.message || DB_BUSY);
    if (r.status === 404) return reviewError("Bu analiz kayıtlarda bulunamadı; karar kaydedilmedi.");
    if (r.status !== 200) return reviewError("Karar kaydedilemedi: " + errorTr(r.data.error, r.status));
    st.saved = { verdict: verdict, reason: reason, data: r.data };
    renderSaved(r.data, false);
  }

  function savingReview(on) {
    ui.save.disabled = on;
    ui.save.textContent = on ? "Kaydediliyor…" : "Kaydet";
    ui.cancel.disabled = on;
    verdictButtons().forEach(function (b) { b.disabled = on; });
  }

  function logValue(value) {
    if (Array.isArray(value)) return value.length ? value.map(String).join(", ") : "yok";
    if (value === null || value === undefined || value === "") return "yok";
    return String(value);
  }

  // quiet: a restored decision (page refresh) moves no focus and announces nothing
  function renderSaved(data, quiet) {
    const verdictTr = data.verdict_tr || "";
    ui.review.classList.add("saved");
    ui.reviewTitle.textContent = "Kararınız kaydedildi";
    ui.reviewSub.replaceChildren("Verilen karar: ", el("b", null, verdictTr), ". Karar günlüğü son kaydı esas alır.");
    show(ui.verdicts, false);
    show(ui.reasonForm, false);
    show(ui.change, true);
    ui.log.replaceChildren();
    const log = data.log || {};
    Object.keys(log).forEach(function (name) {
      ui.log.append(el("dt", null, LOG_TR[name] || name), el("dd", null, logValue(log[name])));
    });
    show(ui.reviewDone, ui.log.childElementCount > 0);
    const last = st.steps[7];
    if (last && (last.status !== "reviewed" || last.detail !== verdictTr)) {
      last.status = "reviewed";
      last.detail = verdictTr;
      renderSteps();
    }
    if (quiet) return;
    announce("Karar kaydedildi: " + verdictTr);
    ui.change.focus();
  }

  function changeDecision() {
    ui.review.classList.remove("saved");
    ui.reviewTitle.textContent = "Son karar sizin";
    ui.reviewSub.textContent = "Yeni karar karar günlüğüne eklenir; günlük son kaydı esas alır.";
    show(ui.reviewDone, false);
    show(ui.change, false);
    show(ui.verdicts, true);
    if (st.saved && st.saved.reason) ui.reason.value = st.saved.reason;
    if (st.saved && st.saved.verdict) {
      openForm(st.saved.verdict);
    } else {
      pressVerdict(null); // a decision restored from the server: choose again
      const first = verdictButtons()[0];
      if (first) first.focus();
    }
  }

  function cancelForm() {
    clearReasonError();
    show(ui.reasonForm, false);
    if (st.saved) {
      pressVerdict(null);
      renderSaved(st.saved.data, true);
      ui.change.focus();
    } else {
      pressVerdict(null);
      const first = verdictButtons()[0];
      if (first) first.focus();
    }
  }

  // ---- replay -------------------------------------------------------------------------------

  function replayText(parts, cls) {
    ui.replay.className = "replay" + (cls ? " " + cls : "");
    ui.replay.replaceChildren.apply(ui.replay, parts);
  }

  async function runReplay(id) {
    replayText(["Tekrar oynatılıyor…"]);
    let r;
    try {
      r = await postRetrying("/api/replay", { analysis_id: id });
    } catch (e) {
      r = null;
    }
    if (!st.view || st.view.analysis_id !== id) return;
    if (!r) return replayText(["Tekrar oynatma isteği gönderilemedi."], "err");
    if (r.status === 409) return replayText([BUSY_LATER], "err");
    if (r.status === 503) return replayText([r.data.message || DB_BUSY], "err");
    if (r.status !== 200) return replayText(["Tekrar oynatma yapılamadı: " + errorTr(r.data.error, r.status)], "err");
    // a refresh shows this result instead of replaying again (an ERROR may be retried)
    if (r.data.status !== "ERROR") remember(REPLAY_KEY + id, r.data);
    showReplay(r.data, true);
  }

  function showReplay(d, speak) {
    const n = Number(d.replayed) || 0;
    if (d.status === "MATCH") {
      replayText(["Tekrar oynatma ", el("b", null, "eşleşti"), " (" + n + " çağrı)"]);
      if (speak) announce("Tekrar oynatma eşleşti, " + n + " çağrı");
    } else if (d.status === "MISMATCH") {
      replayText(["Tekrar oynatma ", el("b", "bad", "eşleşmedi"), " (" + n + " çağrı)"]);
      renderDiffs(d.differences || [], d.snapshot_problems_tr || d.snapshot_problems || []);
      if (speak) announce("Tekrar oynatma eşleşmedi");
    } else if (d.status === "SKIPPED") {
      replayText([NO_REPLAY]);
    } else {
      // ERROR: the Turkish sentence, the cleaned technical text in small type after it
      const parts = [d.message || "Tekrar oynatma çalıştırılamadı."];
      if (d.detail) parts.push(el("span", "tech", d.detail));
      replayText(parts, "err");
    }
  }

  function renderDiffs(differences, problems) {
    ui.diffs.replaceChildren();
    differences.forEach(function (x) {
      ui.diffs.append(el("li", null,
        "Çağrı " + x.seq + ", " + (x.tool_tr || x.tool) + ": kayıtlı kimlik " + (x.recorded || "yok") +
        ", yeni kimlik " + (x.new || "yok") + ". Neden: " + diffReasonTr(x.reason)));
    });
    // the server sends each snapshot problem as a whole Turkish sentence (or one marked English)
    problems.forEach(function (p) { ui.diffs.append(el("li", null, String(p))); });
    show(ui.diffs, ui.diffs.childElementCount > 0);
  }

  // ---- wiring -------------------------------------------------------------------------------

  ui.form.addEventListener("submit", function (e) {
    e.preventDefault();
    markChip(ui.input.value.trim());
    ask(ui.input.value);
  });
  ui.retry.addEventListener("click", function () {
    ask(st.lastQuestion || ui.input.value);
  });
  ui.more.addEventListener("click", function () {
    const open = !ui.answer.classList.contains("open");
    ui.answer.classList.toggle("open", open);
    ui.more.setAttribute("aria-expanded", open ? "true" : "false");
    ui.more.textContent = open ? "Daha az göster" : "Devamını göster";
  });
  verdictButtons().forEach(function (b) {
    b.addEventListener("click", function () { openForm(b.dataset.verdict); });
  });
  ui.reasonForm.addEventListener("submit", saveReview);
  ui.reason.addEventListener("input", function () {
    if (ui.reason.getAttribute("aria-invalid") === "true" && ui.reason.value.trim()) clearReasonError();
  });
  ui.cancel.addEventListener("click", cancelForm);
  ui.change.addEventListener("click", changeDecision);

  loadStatus();
  loadModels();
  setInterval(loadStatus, STATUS_EVERY_MS);

  // A refresh during (or after) a run picks the same job up again: the server replays every
  // buffered event from the start, so the job never runs twice.
  const resume = stored();
  if (resume && typeof resume.job === "string" && resume.job) {
    st.lastQuestion = String(resume.question || "");
    if (st.lastQuestion) ui.input.value = st.lastQuestion;
    startJob(resume.job, st.lastQuestion, true, resume.started);
  }
})();

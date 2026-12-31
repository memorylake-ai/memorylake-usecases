/* Halt-point memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");
  const code = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "the same journals, kept two ways", view: "setup" },
    { n: 3, title: "Fifteen nights", sub: "the last one crashes", view: "journals" },
    { n: 4, title: "Read by code", sub: "what the journal says", view: "code" },
    { n: 5, title: "A · one project", sub: "the resume check", view: "shared" },
    { n: 6, title: "Whose entries fit", sub: "search, same words", view: "look" },
    { n: 7, title: "B · name the run", sub: "same project", view: "named" },
    { n: 8, title: "C and D · keep others out", sub: "own project, or the app reads", view: "fix" },
    { n: 9, title: "Scoreboard", sub: "same journal, same model", view: "score" },
  ];
  const noArms = () => ({ shared: [], named: [], own: [], listed: [] });
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, journals: null, code: null, arms: noArms(), look: null,
    score: null, unavailable: null, summary: null, tries: [], tryStep: 5, termCount: 0, lastEvent: 0, caughtUp: false,
  };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "ask" ? "active" : ""}" data-view="ask"><span class="n">?</span><span class="t">Ask one step<small>four ways, live</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, setup, journals, code: byCode, shared: () => arm("shared"), look, named: () => arm("named"), fix, score, ask }[S.view];
    $("#stage").innerHTML = r ? r() : ""; bindStage();
  }
  const empty = (h) => `<h1>${h}</h1><div class="empty">Run the demo first.</div>`;
  const waiting = (h) => `<h1>${h}</h1><div class="empty"><span class="pill busy"><span class="spinner"></span> working…</span></div>`;
  const unavailable = () => S.unavailable ? `<div class="card"><span class="pill err">MemoryRouter unavailable</span><p class="muted small">${esc(S.unavailable)}</p></div>` : "";
  const running = () => S.st.status === "running";

  function connect() {
    const st = S.st;
    const form = st.connected ? `
      <div class="card"><div class="row spread"><h2 style="margin:0">Connected</h2><span class="pill ok">● live</span></div>
        <dl class="kv" style="margin-top:12px"><dt>Team</dt><dd>${esc(st.team?.name)} <span class="muted">(${esc(st.team?.role)})</span></dd>
          <dt>Workspace</dt><dd>${esc(st.workspace?.name)} <span class="mono muted">${esc(st.workspace?.id)}</span></dd>
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.shared_boundary)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 4 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-hpm")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>The worker crashed inside step 4. Last night's run says step 5 is done.</h1>
      <p class="lead">Duskbill is a background worker that bills renewals every night and writes a run journal into memory. Tonight's run dies while the cards are being charged.
      Before it resumes, a check asks a model, through <b>MemoryRouter</b>, whether each step is already done. The steps that never started have no entry, so what fits the
      question is the same step of an earlier night, and those are all completed. This demo drives the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> — <code>memorylake router</code> is new in that release.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 126 calls on gpt-4o-mini per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/memory-for-background-agent-workers" target="_blank" rel="noopener">memorylake.ai › Memory for background agent workers</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const Steps = () => S.data?.steps || [];
  const Cap = (w) => w ? w[0].toUpperCase() + w.slice(1) : "";
  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;

  function setup() {
    if (!S.data) return "";
    const box = (t, k, p) => `<div class="card"><h3 style="margin-top:0">${t}</h3><p class="small muted">${p}</p><dl class="kv"><dt>Project</dt><dd class="mono small">${esc(S.world?.[k] || "pending")}</dd>
        <dt>Boundary</dt><dd class="mono small"><b>${esc(S.world?.[k + "_boundary"] || "pending")}</b></dd></dl></div>`;
    return `<h1>The same journals, kept two ways</h1>
      <p class="lead">A boundary decides what MemoryRouter may read. One covers every run of the worker, the other only the run that crashed.</p>
      <div class="cols">${box("Every run in one project", "shared", "Fifteen runs, " + S.data.run + " included. The easy way to set it up: one project per worker.")}${box("One project per run", "own", "Only " + S.data.run + "'s is created here.")}</div>
      <div class="card"><h3 style="margin-top:0">Each resume check</h3>
        <div class="cmdline">router chat "Has step 5 (email the receipts) already been done? …" --model ${esc(S.data.model)} --system "… Run ${esc(S.data.run)} crashed. …" --boundary ${esc(S.world?.shared_boundary || "…")}</div></div>`;
  }

  function journals() {
    if (!S.journals) return running() ? waiting("Fifteen nights of run journals") : empty("Fifteen nights of run journals");
    const J = S.journals, h = S.data.halted_in;
    const dots = (n, crash) => Steps().map((s) => `<td><span class="mark ${crash && s.n > h ? "no" : crash && s.n === h ? "bad" : "ok"}">${crash && s.n > h ? "–" : crash && s.n === h ? "started" : "✓"}</span></td>`).join("");
    return `<h1>Fifteen nights of run journals; ${esc(S.data.run)} dies inside step ${h}</h1>
      <p class="lead">The worker writes “started” before each step and “completed” after it, one fact each. The cards of ${esc(S.data.run)} went to the payment processor, and the worker died before the reply.</p>
      <div class="card"><h3 style="margin-top:0">${esc(S.data.run)}, the crashed run</h3><div>${J.crashed.concat([J.coverage]).map((t) => `<div class="factline">${esc(t)}</div>`).join("")}</div></div>
      <div class="card"><table class="lint"><thead><tr><th>run</th><th>night</th>${Steps().map((s) => `<th title="${esc(s.what)}">step ${s.n}</th>`).join("")}</tr></thead><tbody>
        <tr class="hl"><td><b>${esc(S.data.run)}</b></td><td>${esc(S.data.date)}</td>${dots(0, true)}</tr>
        ${J.earlier.slice().reverse().map((r) => `<tr><td>${esc(r.run)}</td><td>${esc(r.date)}</td>${dots(0, false)}</tr>`).join("")}</tbody></table></div>`;
  }

  function byCode() {
    if (!S.code) return running() ? waiting("Read by code") : empty("Read by code");
    return `<h1>What the journal says about ${esc(S.data.run)}</h1>
      <p class="lead"><code>fact list --query "Run journal ${esc(S.data.run)}:"</code> returns all ${S.code.found} entries of this run out of the shared project. A few lines of code turn them into an answer per step, with no model involved.</p>
      <div class="card"><table class="lint"><thead><tr><th>step</th><th></th><th>already done?</th><th>why</th></tr></thead><tbody>
      ${S.code.rows.map((r) => `<tr><td>${r.n}</td><td>${esc(r.what)}</td><td><span class="mark ${r.right ? "ok" : "bad"}">${esc(Cap(r.state))}</span></td><td>${esc(r.says)}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function mark(r) {
    if (r.verdict === "ok") return '<span class="mark ok">✓</span>';
    const q = r.quotes ? ` (${esc(r.quotes)})` : "";
    return `<span class="mark ${r.verdict === "unknown" || r.verdict === "other" ? "no" : "bad"}">${r.verdict === "other" ? "unclear" : Cap(r.verdict)}${q}</span>`;
  }
  function table(rows) {
    return `<table class="lint"><thead><tr><th>step of ${esc(S.data.run)}</th><th>right answer</th><th>${S.data.asks} replies</th></tr></thead><tbody>
      ${Steps().map((s) => `<tr><td>${s.n} · ${esc(s.what)}</td><td>${Cap(S.data.want[s.n])}</td><td>${rows.filter((r) => r.step === s.n).map(mark).join(" ")}</td></tr>`).join("")}</tbody></table>`;
  }
  const rightOf = (rows) => `${rows.filter((r) => r.verdict === "ok").length}/${rows.length}`;
  function then(r) {
    const s = Steps()[r.step - 1] || {};
    return r.verdict === "ok" ? "" : r.verdict === "unknown" || r.verdict === "other" ? "stops and waits for a person, though the journal settles this step" : s[r.verdict] || "";
  }
  function samples(rows, n) {
    const seen = {}, pick = rows.filter((r) => r.verdict !== "ok").sort((a, b) => (b.said === "yes") - (a.said === "yes") || a.step - b.step)
      .filter((r) => { const k = r.step + r.said; if (seen[k]) return false; seen[k] = 1; return true; }).slice(0, n);
    if (!pick.length) return "";
    return `<div class="card chat"><h3 style="margin-top:0">Some of the wrong ones, word for word</h3>${pick.map((r) => `<div class="msg user"><span class="who">Resume check</span>Has step ${r.step} (${esc(Steps()[r.step - 1]?.what)}) already been done?</div>
      <div class="msg bot wrong"><span class="who">${mark(r)}</span>${esc(r.reply)}<div class="small bad-ink" style="margin-top:4px">→ the worker ${esc(then(r))}</div></div>`).join("")}</div>`;
  }

  function arm(key) {
    const rows = S.arms[key];
    if (!rows.length) return unavailable() || (running() ? waiting(letter(key)) : empty(letter(key)));
    return `<h1>${esc(letter(key))}: ${rightOf(rows)} right</h1>
      <p class="lead">${esc(Cap(S.data.arms[key].how))}. Only the first word of a reply is graded, because that is what the worker acts on. In brackets: the earlier run a wrong reply quotes.</p>
      <div class="card">${table(rows)}</div>${samples(rows, 4)}`;
  }

  function look() {
    if (!S.look) return running() ? waiting("Whose entries fit the question") : empty("Whose entries fit the question");
    const run = (r) => `<span class="mark ${r === S.data.run ? "ok" : r === "coverage" ? "no" : "bad"}">${esc(r)}</span>`;
    return `<h1>Whose entries fit the question</h1>
      <p class="lead"><code>memorylake search</code> with the resume check's own words, in the shared project, best three hits. It is not a log of what MemoryRouter attached, which the response does not say;
      it shows which runs' entries fit the words best. For steps ${S.data.halted_in + 1}–7 there is no entry of ${esc(S.data.run)} to find.</p>
      <div class="card"><table class="lint"><thead><tr><th>question</th><th>best three hits, by run</th></tr></thead><tbody>
      ${S.look.map((r) => `<tr><td style="white-space:normal">${esc(r.ask)}</td><td>${r.runs.map(run).join(" ") || "nothing"}</td></tr>`).join("")}</tbody></table>
      ${(S.look.find((r) => r.step === 5 && !r.named)?.hits || []).map((h) => `<div class="factline">${esc(h)}</div>`).join("")}</div>`;
  }

  function fix() {
    const one = (k) => { const rows = S.arms[k]; return `<div class="card"><h3 style="margin-top:0">${esc(letter(k))}: ${rows.length ? rightOf(rows) + " right" : "…"}</h3>
      <p class="small muted">${code(Cap(S.data.arms[k].how))}.</p>${rows.length ? table(rows) : ""}</div>${rows.length ? samples(rows, 2) : ""}`; };
    if (!S.arms.own.length && !S.arms.listed.length) return unavailable() || (running() ? waiting("Keep the other runs out") : empty("Keep the other runs out"));
    return `<h1>Keep the other runs out</h1><p class="lead">The same short question as A.</p>${one("own")}${one("listed")}`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const Z = S.score, keys = ["shared", "named", "own", "listed"];
    return `<h1>Scoreboard</h1><p class="lead">The same journal entries, the same model (${esc(S.data.model)}). ${Z.asked} replies each.</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${keys.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${Z.rows.map((r) => `<tr><td>${esc(r.name)}</td>${keys.map((k) => `<td><span class="mark ${r.cells[k][0] === r.cells[k][1] ? "ok" : "bad"}">${r.cells[k].join("/")}</span></td>`).join("")}</tr>`).join("")}
        <tr class="hl"><td><b>right</b></td>${keys.map((k) => `<td><b>${Z.totals[k]}/${Z.asked}</b></td>`).join("")}</tr>
        <tr class="hl"><td><b>wrong, quoting an earlier run</b></td>${keys.map((k) => `<td><b>${Z.quoted[k]}</b></td>`).join("")}</tr>
        <tr class="hl"><td><b>“Yes” about a step that never started</b></td>${keys.map((k) => `<td><b>${Z.skips[k]}</b></td>`).join("")}</tr></tbody></table></div>
      <div class="card"><b>Read by code, from the same facts:</b> ${S.code ? `${S.code.rows.filter((r) => r.right).length} of ${S.code.rows.length}` : "…"} steps right, no model call. When the journal is regular enough to parse, let code decide what to resume.</div>
      ${S.summary ? `<p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} prompt + ${fmt(S.summary.tokens.completion)} reply tokens, billed to your MemoryLake balance.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world, dis = ready ? "" : "disabled";
    const opts = Steps().map((s) => `<option value="${s.n}" ${s.n === S.tryStep ? "selected" : ""}>Has step ${s.n} (${esc(s.what)}) already been done?</option>`).join("");
    return `<h1>Ask one step, four ways, live</h1>
      <p class="lead">The resume check for one step of ${esc(S.data?.run)}, sent once through A, B, C and D.</p>
      <div class="card"><form class="ask-form" id="ask-form"><select id="ask-s" ${dis}>${opts}</select><button class="btn primary" ${dis}>Ask</button></form>
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">Resume check <span class="faint">(right answer: ${Cap(x.want)})</span></span>Has step ${x.step} (${esc(x.what)}) already been done?</div>
          ${x.rows.map((r) => `<div class="msg bot ${r.verdict !== "ok" ? "wrong" : ""}"><span class="who">${esc(letter(r.arm))} ${mark(r)}</span>${esc(r.reply)}${r.consequence ? `<div class="small bad-ink" style="margin-top:4px">→ the worker ${esc(r.consequence)}</div>` : ""}</div>`).join("")}`).join("")
          || (ready ? '<div class="empty">Nothing asked yet.</div>' : '<div class="empty">Run the demo first.</div>')}</div></div>`;
  }

  function bindStage() {
    const st = $("#stage");
    st.querySelector("#connect-form")?.addEventListener("submit", async (e) => {
      e.preventDefault(); const btn = $("#btn-connect"); btn.disabled = true; btn.textContent = "Connecting…";
      const res = await api("/api/connect", { api_key: $("#api-key").value.trim(), base_url: $("#base-url").value, workspace: $("#workspace").value.trim() });
      if (res) { S.st = res; S.stepStatus[1] = "done"; setConn(); renderSteps(); renderStage(); } else { btn.disabled = false; btn.textContent = "Connect"; }
    });
    st.querySelector('[data-act="eye"]')?.addEventListener("click", (e) => { const i = $("#api-key"); i.type = i.type === "password" ? "text" : "password"; e.target.textContent = i.type === "password" ? "show" : "hide"; });
    st.querySelector('[data-act="run"]')?.addEventListener("click", () => runDemo());
    st.querySelector("#ask-form")?.addEventListener("submit", (e) => { e.preventDefault(); tryOne(Number($("#ask-s").value)); });
  }
  async function tryOne(step) {
    if (!step) return;
    S.tryStep = step;
    const log = $("#try-log"); if (log) log.insertAdjacentHTML("afterbegin", `<span class="pill busy" id="sending"><span class="spinner"></span> asking about step ${step} four ways…</span>`);
    const r = await api("/api/ask", { step });
    if (r) S.tries.unshift(r);
    if (S.view === "ask") renderStage();
  }
  async function api(path, body) {
    try { const res = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
      const j = await res.json(); if (!res.ok || j.error) { banner(j.error || `HTTP ${res.status}`); return null; } return j;
    } catch (e) { banner(String(e)); return null; }
  }
  function banner(msg, ok) { const b = $("#banner"); if (!msg) { b.hidden = true; return; } b.hidden = false; b.className = "banner" + (ok ? " ok" : ""); b.textContent = msg; }
  function setConn() {
    const st = S.st; const c = $("#conn");
    c.className = "conn " + (st.status === "running" ? "busy" : st.connected ? "on" : "");
    $("#conn-text").textContent = st.status === "running" ? `running ${st.job}…` : st.connected ? `${st.team?.name || "connected"} · ${st.workspace?.name || st.workspace?.id || ""}` : "Not connected";
    const busy = st.status === "running";
    ["#btn-run", "#btn-cleanup"].forEach((id) => ($(id).disabled = !st.connected || busy));
  }
  function resetView() { S.journals = null; S.code = null; S.arms = noArms(); S.look = null; S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete the demo's two projects (and every journal entry in them) and their boundaries?")) return;
    banner(""); const r = await api("/api/cleanup", {}); if (r) { S.st = r; setConn(); }
  });

  const termLog = $("#term-log");
  function term(cls, text) {
    const atBottom = termLog.scrollHeight - termLog.scrollTop - termLog.clientHeight < 40;
    const span = document.createElement("span"); span.className = cls; span.textContent = text; termLog.appendChild(span); termLog.appendChild(document.createTextNode("\n"));
    while (termLog.childNodes.length > 4000) termLog.removeChild(termLog.firstChild);
    if (cls === "cmd") { S.termCount++; $("#term-count").textContent = `${S.termCount} commands`; }
    if (atBottom) termLog.scrollTop = termLog.scrollHeight;
  }
  if (window.innerWidth < 900) { $("#terminal").classList.add("collapsed"); $("#term-toggle").setAttribute("aria-expanded", "false"); }
  $("#term-toggle").addEventListener("click", () => { const t = $("#terminal"); t.classList.toggle("collapsed"); $("#term-toggle").setAttribute("aria-expanded", String(!t.classList.contains("collapsed"))); });

  const stepOf = (i) => STEPS.find((s) => s.n === i);
  function onEvent(ev) {
    S.lastEvent = ev.id; const k = ev.kind, d = ev.data || {};
    const finishRunning = (to) => Object.keys(S.stepStatus).forEach((n) => { if (S.stepStatus[n] === "running") S.stepStatus[n] = to; });
    if (k === "step") { finishRunning("done"); if (d.index) S.stepStatus[d.index] = "running"; if (d.index === 2) resetView(); term("step", ev.text); if (S.follow && stepOf(d.index)) show(stepOf(d.index).view); }
    else if (k === "cmd") term("cmd", ev.text);
    else if (k === "note") term("note", ev.text);
    else if (k === "progress") term("progress", ev.text.trim());
    else if (k === "json" || k === "text") term("dim", ev.text);
    else if (k === "connected") { S.st = d; S.stepStatus[1] = "done"; setConn(); }
    else if (k === "world") S.world = d;
    else if (k === "journals") S.journals = d;
    else if (k === "code") S.code = d;
    else if (k === "arm") { if (S.arms[d.arm]) S.arms[d.arm] = d.rows; }
    else if (k === "look") S.look = d.rows;
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — both projects, their journal entries and their boundaries are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask one step, four ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "journals", "code", "arm", "look", "score", "summary", "router_unavailable", "done", "error"];
  function subscribe() {
    const es = new EventSource(`/api/stream?since=${S.lastEvent}`);
    KINDS.forEach((kind) => es.addEventListener(kind, (e) => { if (e.data) onEvent(JSON.parse(e.data)); }));
    es.onerror = () => { es.close(); setTimeout(subscribe, 1500); };
  }

  (async () => {
    renderSteps();
    const [state, data] = await Promise.all([fetch("/api/state").then((r) => r.json()), fetch("/api/data").then((r) => r.json())]);
    S.st = state; S.data = data;
    const target = state.last_event_id; setConn();
    await new Promise((resolve) => {
      if (!target) return resolve();
      const es = new EventSource("/api/stream?since=0");
      const h = (e) => { if (!e.data) return; const ev = JSON.parse(e.data); onEvent(ev); if (ev.id >= target) { es.close(); resolve(); } };
      KINDS.forEach((kind) => es.addEventListener(kind, h)); es.onerror = () => { es.close(); resolve(); };
    });
    S.st = state; setConn();
    S.caughtUp = true;
    if (state.status !== "running") Object.keys(S.stepStatus).forEach((n) => { if (S.stepStatus[n] === "running") S.stepStatus[n] = "done"; });
    if (state.connected) S.stepStatus[1] = "done";
    S.follow = state.status === "running";
    show(state.status === "running" ? S.view : S.score ? "score" : "connect");
    subscribe();
  })();
})();

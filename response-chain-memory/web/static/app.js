/* Response-chain memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");
  const code = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "one project, one boundary", view: "setup" },
    { n: 3, title: "What Packbot remembers", sub: "36 customer notes", view: "memory" },
    { n: 4, title: "Turn 1", sub: "the packer names the order", view: "first" },
    { n: 5, title: "v1 · whole conversation", sub: "before the upgrade", view: "history" },
    { n: 6, title: "v2 · previous_response_id", sub: "after the upgrade", view: "chain" },
    { n: 7, title: "Whose notes", sub: "what MemoryRouter attached", view: "attached" },
    { n: 8, title: "Control and fix", sub: "still on previous_response_id", view: "fix" },
    { n: 9, title: "Scoreboard", sub: "same chats, same model", view: "score" },
  ];
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, memory: null, firsts: [], turns: { history: [], chain: [], chain_bare: [], chain_named: [] }, inspect: [],
    score: null, unavailable: null, summary: null, tries: [], tryCustomer: "Lena Vos", tryKey: "phone", termCount: 0, lastEvent: 0, caughtUp: false,
  };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "ask" ? "active" : ""}" data-view="ask"><span class="n">?</span><span class="t">Try one order<small>v1 vs v2, live</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, setup, memory, first, history: () => arm("history"), chain: () => arm("chain"), attached, fix, score, ask }[S.view];
    $("#stage").innerHTML = r ? r() : ""; bindStage();
  }
  const empty = (h) => `<h1>${h}</h1><div class="empty">Run the demo first.</div>`;
  const waiting = (h) => `<h1>${h}</h1><div class="empty"><span class="pill busy"><span class="spinner"></span> working…</span></div>`;
  const unavailable = () => S.unavailable ? `<div class="card"><span class="pill err">MemoryRouter unavailable</span><p class="muted small">${esc(S.unavailable)}</p></div>` : "";
  const running = () => S.st.status === "running";
  const first1 = (n) => String(n || "").split(" ")[0];

  function connect() {
    const st = S.st;
    const form = st.connected ? `
      <div class="card"><div class="row spread"><h2 style="margin:0">Connected</h2><span class="pill ok">● live</span></div>
        <dl class="kv" style="margin-top:12px"><dt>Team</dt><dd>${esc(st.team?.name)} <span class="muted">(${esc(st.team?.role)})</span></dd>
          <dt>Workspace</dt><dd>${esc(st.workspace?.name)} <span class="mono muted">${esc(st.workspace?.id)}</span></dd>
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.boundary)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 1 minute · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-rcm")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>After the SDK upgrade, a short follow-up gets another customer's answer.</h1>
      <p class="lead">Packbot is a packing assistant that reads customer notes through <b>MemoryRouter</b>. v1 sent the whole conversation on every turn. v2 moved to the
      Responses API the way its docs suggest: <code>store: true</code>, then only the new message and <code>previous_response_id</code>. MemoryRouter can only search
      with what is in the request, and “Who do I call if nobody answers?” doesn't say whose order it is. This demo drives the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> — <code>memorylake router</code> is new in that release.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 126 calls on gpt-4o-mini and 10 on claude-haiku-4-5 per run.</li>
          <li>Turn-1 replies are stored with the model provider (<code>store: true</code>); MemoryLake cannot delete them.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/stable-memory-across-sdk-upgrades-for-agents" target="_blank" rel="noopener">memorylake.ai › Stable memory across SDK upgrades</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  function setup() {
    if (!S.data) return "";
    return `<h1>One project for the customer notes, one boundary for Packbot</h1>
      <p class="lead">Packbot never assembles memory itself: every model call goes through MemoryRouter with <code>--boundary</code>, and MemoryRouter picks the notes
      that match the request.</p>
      <div class="cols"><div class="card"><dl class="kv"><dt>Project</dt><dd class="mono small">${esc(S.world?.project || "pending")}</dd>
        <dt>Boundary</dt><dd class="mono small"><b>${esc(S.world?.boundary || "pending")}</b></dd></dl>
        <h3>Each Packbot turn</h3>
        <div class="cmdline">router responses "&lt;packer's message&gt;" --model ${esc(S.data.model)} --body &lt;request body&gt; --boundary ${esc(S.world?.boundary || "…")}</div></div>
        <div class="card"><h3 style="margin-top:0">${esc(S.data.company)}'s customers</h3><div class="factlist">${S.data.customers.map((c) => `<div class="memfact"><span><b>${esc(c.name)}</b> · order ${esc(c.order)}</span></div>`).join("")}</div></div></div>`;
  }

  function memory() {
    if (!S.memory) return running() ? waiting("What Packbot remembers") : empty("What Packbot remembers");
    return `<h1>What Packbot remembers — ${S.memory.facts.length} notes</h1>
      <p class="lead">Six for each of ${S.memory.customers.length} customers, stored with <code>fact add</code>: what must not go in the box, gate code, who to call, where the invoice goes, carrier, delivery slot.</p>
      <div class="card"><div class="factlist">${S.memory.facts.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}</div></div>`;
  }

  function first() {
    if (!S.firsts.length) return unavailable() || (running() ? waiting("Turn 1") : empty("Turn 1"));
    return `<h1>Turn 1 — the packer names the order</h1>
      <p class="lead">Sent once per order with <code>store: true</code>, so the provider keeps it. Every version below continues from these same replies; only turn 2 differs.</p>
      <div class="card chat">${S.firsts.map((f) => `<div class="msg user"><span class="who">Packer</span>${esc(f.say)}</div>
        <div class="msg bot"><span class="who">Packbot <span class="faint mono">${esc((f.id || "").slice(0, 18))}…</span></span>${esc(f.reply)}</div>`).join("")}</div>
      <div class="card"><b>Turn 2 is one of these, for every order:</b>${(S.data?.questions || []).map((q) => `<div class="factline">${esc(q.ask)}</div>`).join("")}</div>`;
  }

  const Q = () => S.data?.questions || [];
  function cell(g) {
    if (!g) return '<span class="mark">·</span>';
    if (g.ok) return '<span class="mark ok">✓</span>';
    if (g.wrong.length) return `<span class="mark bad">✗ ${g.wrong.slice(0, 2).map((w) => esc(first1(w))).join(" + ")}${g.wrong.length > 2 ? " + …" : ""}</span>`;
    return '<span class="mark no">no answer</span>';
  }
  function grid(list) {
    const at = {}; list.forEach((r) => { at[r.customer + "|" + r.key] = r; });
    return `<table class="lint"><thead><tr><th>order</th>${Q().map((q) => `<th>${esc(q.short)}</th>`).join("")}</tr></thead><tbody>
      ${(S.data?.customers || []).map((c) => `<tr><td>${esc(c.name)}</td>${Q().map((q) => `<td>${cell(at[c.name + "|" + q.key]?.grade)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  }
  const rightOf = (list) => { const got = list.filter((t) => t.grade); return `${got.filter((t) => t.grade.ok).length}/${got.length}`; };
  function samples(list, n) {
    const bad = list.filter((t) => t.grade && t.grade.wrong.length); if (!bad.length) return "";
    const step = Math.max(1, Math.floor(bad.length / n)); const pick = bad.filter((_, i) => i % step === 0).slice(0, n);
    return `<div class="card chat"><h3 style="margin-top:0">Some of the wrong ones, word for word (${pick.length} of ${bad.length})</h3>
      ${pick.map((t) => `<div class="msg user"><span class="who">Packer, packing ${esc(t.customer)}'s order</span>${esc(t.say)}</div>
        <div class="msg bot wrong"><span class="who"><span class="bad-ink">✗ ${t.grade.wrong.map(esc).join(", ")}'s</span></span>${esc(t.reply)}</div>`).join("")}</div>`;
  }

  function arm(key) {
    const a = S.data?.arms?.[key] || { label: key, how: "" };
    const ts = S.turns[key];
    if (!ts.length) return unavailable() || (running() ? waiting(a.label) : empty(a.label));
    return `<h1>${esc(a.label)}: ${rightOf(ts)} right</h1>
      <p class="lead">${code(a.how)}. Same model (${esc(S.data?.model)}), temperature 0. ✗ shows whose answer Packbot gave instead.</p>
      <div class="card">${grid(ts)}</div>${samples(ts, 4)}`;
  }

  function attached() {
    if (!S.inspect.length) return unavailable() || (running() ? waiting("Whose notes MemoryRouter attached") : empty("Whose notes MemoryRouter attached"));
    const who = (x) => x.notes.length ? `${x.whose.map((w) => esc(first1(w))).join(", ")} <span class="faint">(${x.notes.length} note${x.notes.length === 1 ? "" : "s"})</span>` : '<span class="muted">nobody\'s</span>';
    return `<h1>Whose notes MemoryRouter attached to turn 2</h1>
      <p class="lead"><b>${esc(S.data?.checker)}</b> gets the request body MemoryRouter saw, through the same boundary, told to copy out its memory before answering.
      v1's body holds the conversation about Lena Vos's order. v2's holds only the packer's new words, which are the same for every order.</p>
      <div class="card"><table class="lint"><thead><tr><th>turn 2</th><th>v1 · Lena Vos's order</th><th>v2 · any order</th></tr></thead><tbody>
        ${S.inspect.map((r) => `<tr><td>${esc(r.ask)}</td><td style="white-space:normal">${who(r.history)}</td><td class="${r.chain.whose.length > 1 ? "bad-ink" : ""}">${who(r.chain)}</td></tr>`).join("")}</tbody></table>
        <p class="muted small">Only quotes that match a stored note word for word are counted: with nothing attached, a model asked to copy its memory sometimes makes entries up.</p></div>`;
  }

  function fix() {
    const b = S.turns.chain_bare, n = S.turns.chain_named;
    if (!b.length && !n.length) return unavailable() || (running() ? waiting("Control and fix") : empty("Control and fix"));
    const A = S.data?.arms || {};
    const eg = (S.data?.named || "").replace("{name}", "Lena Vos").replace("{ask}", Q()[1]?.ask || "");
    return `<h1>Control and fix, still on previous_response_id</h1>
      <div class="card"><h3 style="margin-top:0">${esc(A.chain_bare?.label)}: ${b.length ? rightOf(b) : "…"}</h3><p class="small muted">${code(A.chain_bare?.how)}. Turn 1's memory is already in the stored chain.</p>${b.length ? grid(b) : ""}</div>
      <div class="card"><h3 style="margin-top:0">${esc(A.chain_named?.label)}: ${n.length ? rightOf(n) : "…"}</h3><p class="small muted">“${esc(eg)}”</p>${n.length ? grid(n) : ""}</div>`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const { totals: tot, wrong, n, each, split: p } = S.score, A = S.data?.arms || {}, keys = ["history", "chain", "chain_bare", "chain_named"];
    return `<h1>Scoreboard</h1><p class="lead">The same chats, the same model; only how turn 2 is sent differs.</p>
      <div class="card"><table class="lint"><thead><tr><th>turn 2</th>${keys.map((k) => `<th>${esc(A[k]?.short || k)}</th>`).join("")}</tr></thead><tbody>
        ${S.score.rows.map((r) => `<tr><td>${esc(r.ask)}</td>${keys.map((k) => `<td><span class="mark ${r[k] === each ? "ok" : "bad"}">${r[k]}/${each}</span></td>`).join("")}</tr>`).join("")}
        <tr class="hl"><td><b>right</b></td>${keys.map((k) => `<td><b>${tot[k]}/${n}</b></td>`).join("")}</tr>
        <tr class="hl"><td><b>another customer's answer</b></td>${keys.map((k) => `<td><b>${wrong[k]}</b></td>`).join("")}</tr></tbody></table></div>
      <div class="card"><h3 style="margin-top:0">With notes attached to turn 2, and without</h3>
        <p>MemoryRouter added notes to <b>${p.attached}</b> of the ${p.attached + p.nothing} v2 calls (${fmt(p.low)}–${fmt(p.high)} more input tokens than the same call without the boundary) and nothing to <b>${p.nothing}</b>.
        Another customer's answer: <b>${p.wrong_attached}</b> of the ${p.attached} with notes, <b>${p.wrong_nothing}</b> of the ${p.nothing} without.</p></div>
      ${S.summary ? `<p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} input + ${fmt(S.summary.tokens.completion)} output tokens, billed to your MemoryLake balance.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world, dis = ready ? "" : "disabled";
    const opts = (S.data?.customers || []).map((c) => `<option ${c.name === S.tryCustomer ? "selected" : ""}>${esc(c.name)}</option>`).join("");
    const qopts = Q().map((q) => `<option value="${esc(q.key)}" ${q.key === S.tryKey ? "selected" : ""}>${esc(q.ask)}</option>`).join("");
    return `<h1>Try one order: v1 and v2, live</h1>
      <p class="lead">Pick a customer and a question. Packbot gets turn 1 (stored), then turn 2 three ways: whole conversation, <code>previous_response_id</code>, and
      <code>previous_response_id</code> with the customer named.</p>
      <div class="card"><form class="ask-form" id="ask-form"><select id="ask-c" ${dis}>${opts}</select><select id="ask-q" ${dis}>${qopts}</select>
          <button class="btn primary" ${dis}>Send both turns</button></form>
        <div class="chat" id="try-log">${S.tries.map((x) => `<div class="msg user"><span class="who">Packer</span>${esc(x.first.say)}</div>
          <div class="msg bot"><span class="who">Packbot</span>${esc(x.first.reply)}</div>
          <div class="msg user"><span class="who">Packer <span class="faint">(on file: ${esc(x.want)})</span></span>${esc(x.ask)}</div>
          ${["history", "chain", "chain_named"].map((k) => `<div class="msg bot ${x[k].grade && x[k].grade.wrong.length ? "wrong" : ""}"><span class="who">${esc(S.data?.arms?.[k]?.short)} ${cell(x[k].grade)}</span>${esc(x[k].reply)}</div>`).join("")}`).join("")
          || (ready ? '<div class="empty">Nothing sent yet.</div>' : '<div class="empty">Run the demo first.</div>')}</div></div>`;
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
    st.querySelector("#ask-form")?.addEventListener("submit", (e) => { e.preventDefault(); tryOne($("#ask-c").value, $("#ask-q").value); });
  }
  async function tryOne(customer, key) {
    if (!customer) return;
    S.tryCustomer = customer; S.tryKey = key;
    const log = $("#try-log"); if (log) log.insertAdjacentHTML("afterbegin", `<span class="pill busy" id="sending"><span class="spinner"></span> sending ${esc(customer)}'s order three ways…</span>`);
    const r = await api("/api/ask", { customer, key });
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
  function resetView() { S.memory = null; S.firsts = []; S.turns = { history: [], chain: [], chain_bare: [], chain_named: [] }; S.inspect = []; S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete the demo's memory project (and every note in it) and its boundary?")) return;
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
    else if (k === "memory") S.memory = d;
    else if (k === "first") S.firsts.push(d);
    else if (k === "turns") { if (S.turns[d.arm]) S.turns[d.arm] = d.rows; }
    else if (k === "inspect") S.inspect.push(d);
    else if (k === "scoreboard") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the memory project, its notes and its boundary are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Try one order: v1 and v2, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "memory", "first", "turns", "inspect", "scoreboard", "summary", "router_unavailable", "done", "error"];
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

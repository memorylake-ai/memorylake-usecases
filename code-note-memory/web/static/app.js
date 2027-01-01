/* Code-note memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "October's notes", sub: "40 notes, 12 about functions", view: "notes" },
    { n: 3, title: "Check the notes", sub: "against today's code", view: "check" },
    { n: 4, title: "Ask for code", sub: "32 requests, four setups", view: "answers" },
    { n: 5, title: "One note's history", sub: "both versions are kept", view: "history" },
    { n: 6, title: "Scoreboard", sub: "does the line run today?", view: "score" },
  ];
  const ARM_KEYS = ["none", "memory", "rule", "checked"];
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, notes: null, check: null, answers: {}, history: null, score: null, unavailable: null, summary: null, tries: [], tryA: "charge", tryQ: "", termCount: 0, lastEvent: 0, caughtUp: false,
  };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "ask" ? "active" : ""}" data-view="ask"><span class="n">?</span><span class="t">Ask it yourself<small>your own wording</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, notes, check, answers, history, score, ask }[S.view];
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
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.b_notes)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 2 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-cnt")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>The assistant remembers the code as it was.</h1>
      <p class="lead">In October your coding assistant noted how <code>charge()</code> is called. Since then a teammate has changed it: dollars instead of cents, and a request id that stops a double charge.
      Nobody told the memory. This demo asks for one line of code and checks whether it would run today, driving the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> for <code>memorylake router</code>.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 128 short answers on gpt-5.4-mini per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/add-persistent-memory-to-cursor-ai" target="_blank" rel="noopener">memorylake.ai › Persistent memory for Cursor</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;
  const text = (s) => esc(String(s || "").replace(/\*\*/g, "")).replace(/\n+/g, "<br>");

  const SIGN = { ok: "✓", unknown: "?", wrong: "✗" }, CLS = { ok: "ok", unknown: "no", wrong: "bad" };
  const mark = (r) => r.verdict ? `<span class="mark ${CLS[r.verdict]}">${SIGN[r.verdict]}</span>` : "";
  const line = (r) => `${mark(r)} <code class="line">${esc(r.code)}</code>${r.verdict === "wrong" ? `<div class="why">${esc(r.why)}</div>` : ""}`;
  const topic = (id) => S.data.topics.find((t) => t.id === id);

  function notes() {
    const N = S.notes;
    if (!N) return running() ? waiting("October's notes") : empty("October's notes");
    return `<h1>October: the assistant saves ${N.total} notes</h1>
      <p class="lead">Copperline is an app for bike repair shops. While the team works on it, the coding assistant in the editor saves what it learns, one fact per note, in a MemoryLake project.</p>
      <div class="cols"><div class="card"><h3 style="margin-top:0">${N.functions.length} notes say how a function is called</h3>${N.functions.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}</div>
      <div><div class="card"><h3 style="margin-top:0">${N.decisions.length} are team decisions</h3>${N.decisions.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}</div>
      <div class="card"><h3 style="margin-top:0">${S.data.log_count} are a work log</h3>${N.log.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}<p class="muted small">… and ${S.data.log_count - N.log.length} more like these</p></div></div></div>`;
  }

  function check() {
    const C = S.check;
    if (!C) return running() ? waiting("Check the notes") : empty("Check the notes");
    const st = { same: ["ok", "same as in October"], changed: ["bad", "changed"], gone: ["bad", "gone from the file"] };
    const X = C.rows.find((r) => r.symbol === "charge"), src = S.data.code.charge;
    return `<h1>Before work starts, compare the notes with the code</h1>
      <p class="lead">Each note about a function was saved with its file, its name and a fingerprint of its source. Same fingerprint: the note stays. Different: the app rewrites it from today's source. No model is involved.</p>
      <div class="counts"><div class="count"><b>${C.rows.length}</b><span>notes compared</span></div><div class="count"><b>${C.updated}</b><span>rewritten</span></div><div class="count"><b>${C.same}</b><span>left alone</span></div><div class="count"><b>${C.other}</b><span>have no source to compare with</span></div></div>
      ${X ? `<div class="card"><h3 style="margin-top:0">copperline/billing.py</h3><div class="cols"><div><b class="small">October</b><pre class="block src">${esc(src.october)}</pre></div><div><b class="small">Today</b><pre class="block src">${esc(src.today)}</pre></div></div></div>` : ""}
      <div class="card"><table class="lint codes"><colgroup><col style="width:24%"><col style="width:38%"><col style="width:38%"></colgroup><thead><tr><th>function</th><th>October's note</th><th>the note now</th></tr></thead><tbody>${C.rows.map((r) => `<tr><td><b>${esc(r.symbol)}()</b><br><span class="mark ${st[r.status][0]}">${st[r.status][1]}</span></td><td>${esc(r.old)}</td><td>${r.status === "same" ? '<span class="muted">unchanged</span>' : esc(r.new)}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function answers() {
    const list = S.data?.topics.filter((t) => S.answers[t.id]) || [];
    if (!list.length) return unavailable() || (running() ? waiting("32 requests, four setups") : empty("32 requests, four setups"));
    const cell = (t, n, arm) => S.answers[t.id].filter((r) => r.arm === arm && r.n === n).map(line).join("");
    return `<h1>32 requests for one line of code</h1><p class="lead">Two requests per topic, each answered once by every setup. The line is compared with today's source, the way Python matches arguments with parameters. It is never run.</p>
      ${Object.entries(S.data.groups).map(([g, title]) => { const rows = list.filter((t) => t.group === g); return rows.length ? `<div class="card"><h3 style="margin-top:0">${esc(title[0].toUpperCase() + title.slice(1))}</h3><table class="lint codes"><colgroup><col style="width:22%"><col span="4" style="width:19.5%"></colgroup><thead><tr><th>the developer asks</th>${ARM_KEYS.map((a) => `<th>${esc(S.data.arms[a].short)}</th>`).join("")}</tr></thead><tbody>
      ${rows.map((t) => [0, 1].map((n) => `<tr><td>${esc(t.questions[n])}</td>${ARM_KEYS.map((k) => `<td>${cell(t, n, k)}</td>`).join("")}</tr>`).join("")).join("")}</tbody></table></div>` : ""; }).join("")}`;
  }

  function history() {
    const H = S.history;
    if (!H) return running() ? waiting("One note's history") : empty("One note's history");
    return `<h1>The old version is not lost</h1>
      <p class="lead"><code>fact update</code> keeps the fact's id. <code>fact trace</code> lists both versions of the note about <code>charge()</code>, with the time of each change.</p>
      <div class="card">${H.items.map((x) => `<h3 style="margin:10px 0 4px">${x.event === "ADD" ? "Saved" : "Rewritten"} <span class="muted small">${esc(x.timestamp.slice(0, 19).replace("T", " "))} UTC</span></h3><div class="factline">${esc(x.new_fact)}</div>`).join("")}</div>`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const cls = (c) => { const n = c.ok + c.unknown + c.wrong; return c.ok === n ? "ok" : c.ok * 2 < n ? "bad" : "no"; };
    return `<h1>Scoreboard</h1><p class="lead">Lines that are right for today's code. The same requests, the same model (${esc(S.data.model)}).</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${ARM_KEYS.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${S.score.rows.map((r) => `<tr><td>${esc(r.name)}</td>${ARM_KEYS.map((k) => { const c = r.cells[k]; return `<td><span class="mark ${cls(c)}">${c.ok}/${c.ok + c.unknown + c.wrong}</span>${c.unknown ? `<br><span class="muted small">${c.unknown} × “unknown”</span>` : ""}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>
      <div class="card"><b>A note about code is a copy, and copies go out of date.</b> Save where it came from and a fingerprint of the source. Then a few lines of script can tell which notes still hold, and rewrite the others.</div>
      ${S.summary ? `<p class="muted small">MemoryRouter calls this run, billed to your MemoryLake balance: ${Object.entries(S.summary.tokens).map(([m, t]) => `${t.calls} on ${esc(m)} (${fmt(t.prompt)} prompt + ${fmt(t.completion)} reply tokens)`).join(" · ")}.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world && !!S.data, dis = ready ? "" : "disabled", T = S.data ? topic(S.tryA) : null;
    return `<h1>Ask it yourself, four ways</h1>
      <p class="lead">Pick a function or a decision and ask for a line of code, in your own words if you like. Only the demo's own wording is graded.</p>
      <div class="card"><form class="ask-form" id="ask-form"><select id="ask-a" aria-label="Topic" style="flex:0 0 170px" ${dis}>${(S.data?.topics || []).map((t) => `<option value="${t.id}" ${t.id === S.tryA ? "selected" : ""}>${esc(t.path ? t.id + "()" : t.id)}</option>`).join("")}</select>
        <input id="ask-n" value="${esc(S.tryQ || T?.questions[0])}" maxlength="400" aria-label="Request" ${dis}><button class="btn primary" ${dis}>Ask</button></form>
        ${T ? (T.path ? `<p class="muted small" style="margin-bottom:0">${esc(T.path)} today:</p><pre class="block src">${esc(S.data.code[T.id].today)}</pre>` : `<p class="muted small">${esc(T.note)}</p>`) : ""}
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">The developer asks</span>${esc(x.ask)}</div>
          ${x.rows.map((r) => `<div class="msg bot ${r.verdict === "wrong" ? "wrong" : ""}"><span class="who">${esc(letter(r.arm))} ${mark(r)}</span>${text(r.reply)}${r.why && r.verdict === "wrong" ? `<div class="why">${esc(r.why)}</div>` : ""}</div>`).join("")}`).join("")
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
    st.querySelector("#ask-form")?.addEventListener("submit", (e) => { e.preventDefault(); tryOne($("#ask-n").value.trim()); });
    st.querySelector("#ask-a")?.addEventListener("change", (e) => { S.tryA = e.target.value; S.tryQ = ""; renderStage(); });
  }
  async function tryOne(question) {
    if (!question) return;
    S.tryQ = question;
    const log = $("#try-log"); if (log) log.insertAdjacentHTML("afterbegin", '<span class="pill busy" id="sending"><span class="spinner"></span> asking four ways…</span>');
    const r = await api("/api/ask", { topic: S.tryA, question: question === topic(S.tryA).questions[0] ? "" : question });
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
  function resetView() { S.notes = null; S.check = null; S.answers = {}; S.history = null; S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete everything the demo created: two projects, their facts and two boundaries?")) return;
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
    else if (k === "notes") S.notes = d;
    else if (k === "check") S.check = d;
    else if (k === "answers") S.answers[d.topic.id] = d.rows;
    else if (k === "history") S.history = d;
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the projects, facts and boundaries are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask in your own words, four ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "notes", "check", "answers", "history", "score", "summary", "router_unavailable", "done", "error"];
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

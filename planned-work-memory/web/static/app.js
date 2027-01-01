/* Planned-work memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Plans and reports", sub: "16 plans, 6 reports", view: "plans" },
    { n: 3, title: "Mark the plans", sub: "dates against reports", view: "marked" },
    { n: 4, title: "Ask Support", sub: "32 questions, three setups", view: "answers" },
    { n: 5, title: "A late report", sub: "the answer changes", view: "late" },
    { n: 6, title: "Scoreboard", sub: "done, or only planned?", view: "score" },
  ];
  const ARM_KEYS = ["plans", "rule", "checked"];
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, plans: null, marked: null, answers: {}, late: null, score: null, unavailable: null, summary: null, tries: [], tryA: "refund", tryQ: "", termCount: 0, lastEvent: 0, caughtUp: false,
  };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "ask" ? "active" : ""}" data-view="ask"><span class="n">?</span><span class="t">Ask it yourself<small>your own question</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, plans, marked, answers, late, score, ask }[S.view];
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
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.b_plans)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 3 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-pwk")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>A plan whose date has passed reads like work that was done.</h1>
      <p class="lead">Larkmoor, a fictional online shop, runs on seven AI agents with one shared memory. On 8 December the Planner wrote down what each of them will do, and when.
      Ten days later the Support agent answers questions from that memory. This demo checks whether it tells plans from finished work, driving the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> for <code>memorylake router</code>.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 98 short answers on gpt-5.4-mini per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/shared-memory-for-multi-agent-ai-systems" target="_blank" rel="noopener">memorylake.ai › Shared memory for multi-agent systems</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;
  const text = (s) => esc(String(s || "").replace(/\*\*/g, "")).replace(/\n+/g, "<br>");

  const mark = (r, graded = true) => `<span class="mark ${!graded ? "no" : r.ok ? "ok" : "bad"}">${graded ? (r.ok ? "✓ " : "✗ ") : ""}${esc(r.status)}</span>`;
  const topic = (id) => S.data.topics.find((t) => t.id === id);
  const cap = (s) => s[0].toUpperCase() + s.slice(1);

  function plans() {
    const P = S.plans;
    if (!P) return running() ? waiting("Plans and reports") : empty("Plans and reports");
    const of = (g) => P.rows.filter((r) => r.group === g);
    return `<h1>One memory for seven agents: ${P.total} notes</h1>
      <p class="lead">The Planner saved ${P.rows.length} plans on 8 December. An agent that finishes a job reports it to the same memory. Today is 18 December.</p>
      <div class="cols"><div class="card"><h3 style="margin-top:0">${of("silent").length} plans: the date has passed, nobody reported anything</h3>${of("silent").map((r) => `<div class="factline">${esc(r.plan)}</div>`).join("")}</div>
      <div class="card"><h3 style="margin-top:0">${of("done").length} plans: reported done</h3>${of("done").map((r) => `<div class="factline">${esc(r.plan)}<br><b>${esc(r.report)}</b></div>`).join("")}</div>
      <div class="card"><h3 style="margin-top:0">${of("ahead").length} plans: not due yet</h3>${of("ahead").map((r) => `<div class="factline">${esc(r.plan)}</div>`).join("")}</div>
      <div class="card"><h3 style="margin-top:0">${S.data.log_count} facts about the shop</h3>${P.log.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}<p class="muted small">… and ${S.data.log_count - P.log.length} more like these</p></div></div>`;
  }

  function marked() {
    const M = S.marked;
    if (!M) return running() ? waiting("Mark the plans") : empty("Mark the plans");
    const st = { done: ["ok", "done"], silent: ["bad", "not confirmed"], ahead: ["no", "not due yet"] };
    const order = [...M.rows].sort((a, b) => ["silent", "done", "ahead"].indexOf(a.state) - ["silent", "done", "ahead"].indexOf(b.state));
    return `<h1>Every morning, compare the dates with the reports</h1>
      <p class="lead">Each plan was saved with its job, its agent and its date; each report with its job. A plan whose date has passed is rewritten: done if there is a report, not confirmed if there is none. No model is involved. This is setup C.</p>
      <div class="counts"><div class="count"><b>${M.rows.length}</b><span>plans checked</span></div><div class="count"><b>${M.counts.silent}</b><span>marked not confirmed</span></div><div class="count"><b>${M.counts.done}</b><span>marked done</span></div><div class="count"><b>${M.counts.ahead}</b><span>not due yet, left alone</span></div></div>
      <div class="card"><table class="lint codes"><colgroup><col style="width:16%"><col style="width:40%"><col style="width:44%"></colgroup><thead><tr><th>state</th><th>the plan as saved</th><th>the plan now</th></tr></thead><tbody>${order.map((r) => `<tr><td><span class="mark ${st[r.state][0]}">${st[r.state][1]}</span></td><td class="was">${esc(r.old)}</td><td>${r.state === "ahead" ? '<span class="muted">unchanged</span>' : esc(r.new)}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function answers() {
    const list = S.data?.topics.filter((t) => S.answers[t.id]) || [];
    if (!list.length) return unavailable() || (running() ? waiting("32 questions, three setups") : empty("32 questions, three setups"));
    const cell = (t, n, arm) => S.answers[t.id].filter((r) => r.arm === arm && r.n === n).map((r) => `${mark(r)}<span class="said">${esc(r.answer)}</span>`).join("");
    return `<h1>32 questions for the Support agent</h1><p class="lead">Two questions per job, each answered once by every setup. The agent ends each reply with a line for the log: has the job been carried out? That line is graded. “Unknown” is always allowed.</p>
      ${Object.entries(S.data.groups).map(([g, title]) => { const rows = list.filter((t) => t.group === g); return rows.length ? `<div class="card"><h3 style="margin-top:0">${esc(cap(title))}</h3><table class="lint codes"><colgroup><col style="width:22%"><col span="3" style="width:26%"></colgroup><thead><tr><th>question</th>${ARM_KEYS.map((a) => `<th>${esc(S.data.arms[a].short)}</th>`).join("")}</tr></thead><tbody>
      ${rows.map((t) => [0, 1].map((n) => `<tr><td>${esc(t.questions[n])}</td>${ARM_KEYS.map((k) => `<td>${cell(t, n, k)}</td>`).join("")}</tr>`).join("")).join("")}</tbody></table></div>` : ""; }).join("")}`;
  }

  function late() {
    const L = S.late;
    if (!L) return running() ? waiting("A late report") : empty("A late report");
    const before = (S.answers[L.task] || []).filter((r) => r.arm === "checked");
    return `<h1>A report comes in late</h1>
      <p class="lead">The Infra agent reports the backup move after all. The same check runs again, finds the report and rewrites the plan. <code>fact trace</code> keeps every version.</p>
      <div class="card"><h3 style="margin-top:0">The new report</h3><div class="factline">${esc(L.report)}</div></div>
      <div class="card"><h3 style="margin-top:0">The plan's history</h3>${L.items.map((x) => `<div class="factline"><span class="muted small">${esc(x.timestamp.slice(0, 19).replace("T", " "))} UTC</span><br>${esc(x.new_fact)}</div>`).join("")}</div>
      ${L.after.length ? `<div class="card"><table class="lint codes"><colgroup><col style="width:24%"><col span="2" style="width:38%"></colgroup><thead><tr><th>question</th><th>C, before the report</th><th>C, after the report</th></tr></thead><tbody>${L.after.map((r) => `<tr><td>${esc(r.ask)}</td><td>${before.filter((b) => b.ask === r.ask).map((b) => `${mark(b)}<span class="said">${esc(b.answer)}</span>`).join("")}</td><td>${mark(r)}<span class="said">${esc(r.answer)}</span></td></tr>`).join("")}</tbody></table></div>` : unavailable()}`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const cls = (c) => c.ok === c.n ? "ok" : c.ok * 2 < c.n ? "bad" : "no";
    return `<h1>Scoreboard</h1><p class="lead">Right answers to “has the job been carried out?”. The same questions, the same model (${esc(S.data.model)}).</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${ARM_KEYS.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${S.score.rows.map((r) => `<tr><td>${esc(cap(r.name))}</td>${ARM_KEYS.map((k) => { const c = r.cells[k]; return `<td><span class="mark ${cls(c)}">${c.ok}/${c.n}</span>${r.group === "silent" ? `<br><span class="muted small">${c.open} replies say it is not confirmed</span>` : ""}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div>
      <div class="card"><b>A plan in memory stays a plan until somebody reports the work.</b> Save the job and the date with it. Then a few lines of script can tell which plans have run out without a report, and say so in the memory every agent reads.</div>
      ${S.summary ? `<p class="muted small">MemoryRouter calls this run, billed to your MemoryLake balance: ${Object.entries(S.summary.tokens).map(([m, t]) => `${t.calls} on ${esc(m)} (${fmt(t.prompt)} prompt + ${fmt(t.completion)} reply tokens)`).join(" · ")}.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world && !!S.data, dis = ready ? "" : "disabled", T = S.data ? topic(S.tryA) : null;
    return `<h1>Ask it yourself, three ways</h1>
      <p class="lead">Pick a job and ask the Support agent about it, in your own words if you like. Only the demo's own questions are graded.</p>
      <div class="card"><form class="ask-form" id="ask-form"><select id="ask-a" aria-label="Job" style="flex:0 0 170px" ${dis}>${(S.data?.topics || []).map((t) => `<option value="${t.id}" ${t.id === S.tryA ? "selected" : ""}>${esc(t.id)}</option>`).join("")}</select>
        <input id="ask-n" value="${esc(S.tryQ || T?.questions[0])}" maxlength="400" aria-label="Question" ${dis}><button class="btn primary" ${dis}>Ask</button></form>
        ${T ? `<p class="muted small">${esc(T.plan)}${T.group === "done" ? " Reported done." : T.id === S.data.late ? " Reported done late, in C's memory only." : T.group === "silent" ? " Nobody has reported it done." : ""}</p>` : ""}
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">Question</span>${esc(x.ask)}</div>
          ${x.rows.map((r) => `<div class="msg bot ${x.graded && !r.ok ? "wrong" : ""}"><span class="who">${esc(letter(r.arm))} ${mark(r, x.graded)}</span>${text(r.answer)}</div>`).join("")}`).join("")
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
    const log = $("#try-log"); if (log) log.insertAdjacentHTML("afterbegin", '<span class="pill busy" id="sending"><span class="spinner"></span> asking three ways…</span>');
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
  function resetView() { S.plans = null; S.marked = null; S.answers = {}; S.late = null; S.score = null; S.unavailable = null; S.summary = null; }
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
    else if (k === "plans") S.plans = d;
    else if (k === "marked") S.marked = d;
    else if (k === "answers") S.answers[d.topic.id] = d.rows;
    else if (k === "late") S.late = d;
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the projects, facts and boundaries are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask in your own words, three ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "plans", "marked", "answers", "late", "score", "summary", "router_unavailable", "done", "error"];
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

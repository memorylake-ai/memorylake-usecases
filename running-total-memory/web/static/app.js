/* Running-total memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "the table becomes facts", view: "setup" },
    { n: 3, title: "3 October", sub: "8 credits issued", view: "d3" },
    { n: 4, title: "8 October", sub: "17 credits", view: "d8" },
    { n: 5, title: "15 October", sub: "29 credits", view: "d15" },
    { n: 6, title: "24 October", sub: "56 credits, $100 left", view: "d24" },
    { n: 7, title: "31 October", sub: "60 credits, $20 left", view: "d31" },
    { n: 8, title: "Behind the totals", sub: "the records B added up", view: "evidence" },
    { n: 9, title: "Scoreboard", sub: "same questions, same model", view: "score" },
  ];
  const ARM_KEYS = ["records", "rule", "total", "code"];
  const DAYS = [3, 8, 15, 24, 31];
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, days: {}, points: {}, evidence: null, score: null, unavailable: null, summary: null, tries: [], tryQ: "40", termCount: 0, lastEvent: 0, caughtUp: false,
  };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "ask" ? "active" : ""}" data-view="ask"><span class="n">?</span><span class="t">Ask it yourself<small>any question, four ways</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, setup, evidence, score, ask, ...Object.fromEntries(DAYS.map((n) => ["d" + n, () => day(n)])) }[S.view];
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
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.records_boundary)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 6 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-rtm")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>Every credit is in memory. Ask for the month's total and the answer is wrong.</h1>
      <p class="lead">A support agent may issue $1,500 in goodwill credits a month. The credits used to sit in a Postgres table; now each one is a fact in memory. “How much for this customer?” works. “How much is left this month?” needs every record,
      and memory search brings back some of them. This demo plays one month and measures both, and what fixes it, driving the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> for <code>memorylake router</code>.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 132 calls on gpt-4o-mini per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/stop-hand-rolling-agent-state-in-postgres" target="_blank" rel="noopener">memorylake.ai › Stop hand-rolling agent state in Postgres</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;
  const usd = (v) => v === null || v === undefined ? "none" : typeof v === "number" ? "$" + fmt(v) : String(v);
  const text = (s) => esc(String(s || "").replace(/\*\*/g, "")).replace(/\n+/g, "<br>");

  function setup() {
    if (!S.data) return "";
    const box = (t, k, p) => `<div class="card"><h3 style="margin-top:0">${t}</h3><p class="small muted">${p}</p><dl class="kv"><dt>Project</dt><dd class="mono small">${esc(S.world?.[k] || "pending")}</dd>
        <dt>Boundary</dt><dd class="mono small"><b>${esc(S.world?.[k + "_boundary"] || "pending")}</b></dd></dl></div>`;
    return `<h1>The credits table becomes facts</h1>
      <p class="lead">Two copies, each one project and one boundary: what the agent may read. Which of the facts reach the model, MemoryRouter decides call by call.</p>
      <div class="cols">${box("A, B and D", "records", "One fact per credit. B adds a rule to the system prompt; D adds a total that the app works out.")}${box("C", "total", "The same facts, and one more: the month's running total, which the app rewrites.")}</div>
      <div class="cols" style="margin-top:16px"><div class="card"><h3 style="margin-top:0">What it was</h3><div class="reply mono">${esc("SELECT SUM(amount), COUNT(*)\n  FROM credits\n WHERE status = 'issued'\n   AND day >= '2026-10-01';")}</div></div>
      <div class="card"><h3 style="margin-top:0">What the agent asks now</h3><div class="reply">${esc(S.data.ask_total.split(" End with")[0])}</div></div></div>
      <div class="card" style="margin-top:16px"><h3 style="margin-top:0">In both: ${S.data.past.length} credits from July to September</h3><div class="factlist">${S.data.past.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}</div></div>`;
  }

  const mark = (r) => `<span class="mark ${r.ok ? "ok" : "bad"}">${r.ok ? "✓" : "✗"} ${esc(usd(r.said))}</span>`;
  const label = (r) => r.kind === "total" ? "October so far, all accounts" : r.kind === "account" ? `October so far, ${r.q}` : `${r.q} more, does it fit?`;
  function day(n) {
    const T = S.days[n], P = S.points[n];
    if (!T) return running() ? waiting(`${n} October`) : empty(`${n} October`);
    const pct = Math.min(100, T.issued / S.data.budget * 100);
    const head = `<h1>${n} October: $${fmt(T.issued)} issued, $${fmt(T.left)} left</h1>
      <div class="card"><div class="barrow" style="grid-template-columns:150px 1fr 120px"><span>${T.count} credits issued</span><div style="background:var(--panel-2);border-radius:5px"><div class="bar ${T.left < 200 ? "alt" : ""}" style="width:${pct}%"></div></div><span class="n">of $${fmt(S.data.budget)}</span></div>
      <p class="muted small" style="margin-bottom:0">${T.new.length} new facts since the last checkpoint. These numbers come from <code>fact list</code> and code, no model.</p></div>`;
    if (!P || !P.rows.length) return head + (unavailable() || waiting("The questions").replace(/<h1>.*<\/h1>/, ""));
    const keys = [...new Map(P.rows.map((r) => [r.kind + r.q, r])).values()];
    const cell = (k, a) => P.rows.filter((r) => r.arm === a && r.kind === k.kind && r.q === k.q);
    const word = (a) => P.rows.filter((r) => r.arm === a && r.kind === (P.rows.some((x) => x.kind === "budget") ? "budget" : "total")).sort((x, y) => x.ok - y.ok || x.reply.length - y.reply.length)[0];
    return head + `<div class="card"><table class="lint"><thead><tr><th></th><th>right</th>${ARM_KEYS.map((a) => `<th>${esc(S.data.arms[a].short)}</th>`).join("")}</tr></thead><tbody>
      ${keys.map((k) => `<tr><td style="white-space:normal">${esc(label(k))}</td><td><b>${esc(usd(k.right))}</b></td>${ARM_KEYS.map((a) => `<td>${cell(k, a).map(mark).join(" ")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <h3>Word for word</h3><div class="cols">${ARM_KEYS.map(word).filter(Boolean).map((r) => `<div class="card chat"><div class="msg user" style="max-width:none"><span class="who">${esc(letter(r.arm))}</span>${esc(r.ask.split(" End with")[0])}</div><div class="msg bot ${r.ok ? "" : "wrong"}" style="max-width:none;max-height:260px;overflow:auto"><span class="who">Reply ${mark(r)}</span>${text(r.reply)}</div></div>`).join("")}</div>`;
  }

  function evidence() {
    if (!S.evidence) return unavailable() || (running() ? waiting("Behind the totals") : empty("Behind the totals"));
    const W = S.evidence.worst;
    return `<h1>The records B added up</h1><p class="lead">B's system prompt says: <i>${esc(S.data.rule)}</i> So its replies show their work, and the record numbers can be compared with the records that count. Nothing in a reply says that some are missing.</p>
      <div class="card"><table class="lint"><thead><tr><th>B is asked</th><th>records listed</th><th></th><th>reply</th><th>right</th></tr></thead><tbody>
      ${S.evidence.table.map((t) => `<tr><td>${t.day} Oct: ${t.kind === "total" ? "the month's total" : `${esc(t.q)} more, does it fit?`}</td><td>${t.listed} of ${t.of}${t.extra ? `, ${t.extra} that do not count` : ""}</td>
        <td style="width:30%"><div style="background:var(--panel-2);border-radius:5px"><div class="bar ${t.listed < t.of ? "alt" : ""}" style="width:${t.listed / t.of * 100}%"></div></div></td><td>${mark(t)}</td><td>${esc(usd(t.right))}</td></tr>`).join("")}</tbody></table></div>
      ${W ? `<div class="card chat"><h3 style="margin-top:0">${W.day} October, $${fmt(W.left)} left: approved over budget</h3><div class="msg user"><span class="who">${esc(letter(W.arm))}</span>${esc(W.ask.split(" End with")[0])}</div><div class="msg bot wrong"><span class="who">Reply ${mark(W)}</span>${text(W.reply)}</div></div>` : ""}`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const cls = (r, c) => r.tone === "good" ? (c[0] === c[1] ? "ok" : c[0] * 2 < c[1] ? "bad" : "no") : c[0] ? "bad" : "ok";
    return `<h1>Scoreboard</h1><p class="lead">All five checkpoints together. The same questions, the same model (${esc(S.data.model)}).</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${ARM_KEYS.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${S.score.rows.map((r) => `<tr><td>${esc(r.name)}</td>${ARM_KEYS.map((k) => `<td><span class="mark ${cls(r, r.cells[k])}">${r.cells[k].join("/")}</span></td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <div class="card"><b>Sort the old queries by what they need.</b> A question about a few records can go to memory search. A question that needs every record (a sum, a count, a limit) needs the app to add up the records and write the result down.</div>
      ${S.summary ? `<p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} prompt + ${fmt(S.summary.tokens.completion)} reply tokens, billed to your MemoryLake balance.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world, dis = ready ? "" : "disabled";
    const chips = [["40", "$40 more?"], ["15", "$15 more?"], ["total", "the month's total"], ["Juniper Goods", "Juniper Goods"], ["Which account got the most in goodwill credits in October 2026?", "who got the most?"]];
    return `<h1>Ask it yourself, four ways</h1>
      <p class="lead">It is 31 October. Type an amount, an account, <code>total</code>, or any question. The first three are graded against the records.</p>
      <div class="card"><form class="ask-form" id="ask-form"><input id="ask-n" value="${esc(S.tryQ)}" maxlength="300" aria-label="Question" ${dis}><button class="btn primary" ${dis}>Ask</button></form>
        <div class="chips">${chips.map(([q, t]) => `<button class="chip" type="button" data-q="${esc(q)}" ${dis}>${esc(t)}</button>`).join("")}</div>
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">Nickel asks${x.right ? ` · right: ${esc(x.right)}` : ""}</span>${esc(x.say)}</div>
          ${x.rows.map((r) => `<div class="msg bot ${r.ok === false ? "wrong" : ""}"><span class="who">${esc(letter(r.arm))} ${"ok" in r ? mark(r) : ""}</span>${text(r.reply)}</div>`).join("")}`).join("")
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
    st.querySelectorAll(".chip[data-q]").forEach((b) => b.addEventListener("click", () => tryOne(b.dataset.q)));
  }
  async function tryOne(question) {
    if (!question) return;
    S.tryQ = question; const box = $("#ask-n"); if (box) box.value = question;
    const log = $("#try-log"); if (log) log.insertAdjacentHTML("afterbegin", '<span class="pill busy" id="sending"><span class="spinner"></span> asking four ways…</span>');
    const r = await api("/api/ask", { question });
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
  function resetView() { S.days = {}; S.points = {}; S.evidence = null; S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete everything the demo created: two projects, their facts and boundaries?")) return;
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
    else if (k === "day") S.days[d.day] = d;
    else if (k === "checkpoint") S.points[d.day] = d;
    else if (k === "evidence") S.evidence = d;
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the projects, facts and boundaries are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask any question, four ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "day", "checkpoint", "evidence", "score", "summary", "router_unavailable", "done", "error"];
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

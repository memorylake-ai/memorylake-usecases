/* Kept promise memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");
  const code = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "two copies, two record projects", view: "setup" },
    { n: 3, title: "Seven sessions", sub: "24 promises, 14 delivered", view: "sessions" },
    { n: 4, title: "What memory says", sub: "promise by promise", view: "census" },
    { n: 5, title: "Still owed, by code", sub: "from the app's records", view: "code" },
    { n: 6, title: "A · as spoken", sub: "what extraction kept", view: "spoken" },
    { n: 7, title: "B · + instruction", sub: "asked to note deliveries", view: "instructed" },
    { n: 8, title: "C · app logs the promise", sub: "and not the delivery", view: "logged" },
    { n: 9, title: "D · app logs both", sub: "MemoryRouter picks records", view: "tracked" },
    { n: 10, title: "E · app sorts the list", sub: "and puts it in the prompt", view: "listed" },
    { n: 11, title: "Scoreboard", sub: "same questions, same model", view: "score" },
  ];
  const ARM_KEYS = ["spoken", "instructed", "logged", "tracked", "listed"];
  const noArms = () => Object.fromEntries(ARM_KEYS.map((k) => [k, []]));
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, sessions: null, sessDone: {}, census: null, code: null, arms: noArms(),
    score: null, unavailable: null, summary: null, tries: [], tryQ: "Is anything I promised overdue?", termCount: 0, lastEvent: 0, caughtUp: false,
  };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "ask" ? "active" : ""}" data-view="ask"><span class="n">?</span><span class="t">Ask it yourself<small>any question, five ways</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, setup, sessions, census, code: byCode, score, ask, ...Object.fromEntries(ARM_KEYS.map((k) => [k, () => arm(k)])) }[S.view];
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
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.spoken_boundary)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 9 to 11 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-kpm")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>She sent it two weeks ago. Her assistant says she still owes it.</h1>
      <p class="lead">Noor tells her AI assistant what she promises people, and mentions in passing when something is done. Memory keeps the promises well. The deliveries it often misses, or turns round:
      “Joss has my comments” is stored as comments received <i>from</i> Joss. This demo measures that, and four ways to fix it, driving the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> — <code>memorylake router</code> is new in that release.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 160 calls on gpt-4o-mini per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/ai-second-brain-for-knowledge-workers" target="_blank" rel="noopener">memorylake.ai › AI second brain for knowledge workers</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const Cap = (w) => w ? w[0].toUpperCase() + w.slice(1) : "";
  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;
  const Q = (id) => (S.data?.questions || []).find((q) => q.id === id) || {};
  const P = (id) => (S.data?.promises || []).find((p) => p.id === id) || {};
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const dm = (iso) => `${+iso.slice(8, 10)} ${MON[+iso.slice(5, 7) - 1]}`;

  function setup() {
    if (!S.data) return "";
    const box = (t, k, b, p) => `<div class="card"><h3 style="margin-top:0">${t}</h3><p class="small muted">${p}</p><dl class="kv"><dt>Project</dt><dd class="mono small">${esc(S.world?.[k] || "pending")}</dd>
        <dt>Boundary</dt><dd class="mono small"><b>${esc(S.world?.[b + "_boundary"] || "pending")}</b></dd></dl></div>`;
    return `<h1>Two copies of her memory, two projects of records</h1>
      <p class="lead">Both copies get the same seven conversations. A boundary decides what the assistant may read; which of those facts reach the model, MemoryRouter decides call by call.</p>
      <div class="cols">${box("A · as spoken", "spoken", "spoken", "Whatever extraction keeps. C, D and E read it too.")}${box("B · + instruction", "instructed", "instructed", "The same sessions, extracted under the fact instruction below.")}
        ${box("C · promises written by the app", "logged", "logged", "One record per promise, written when it is made. The boundary covers A's memory and this project.")}${box("D · promises and deliveries", "tracked", "tracked", "The same records, updated on delivery and when a date moves. E reads this project with <code>fact list</code> and sorts it.")}</div>
      <div class="card"><h3 style="margin-top:0">B's fact instruction, on the project and on Noor</h3><div class="factline">${esc(S.data.instruction)}</div></div>`;
  }

  function sessions() {
    if (!S.sessions) return running() ? waiting("Seven sessions") : empty("Seven sessions");
    const left = (s, c) => S.sessDone[`${c}-${s.id}`] ? `<span class="pill ok">${c === "spoken" ? "A" : "B"} extracted</span>` : `<span class="pill">${c === "spoken" ? "A" : "B"} waiting</span>`;
    return `<h1>Seven sessions, 7 September to 16 October</h1>
      <p class="lead">What Noor says to her assistant. Each session is extracted before the next one starts, so a later one can find the earlier facts.</p>
      ${S.sessions.sessions.map((s) => { const ps = S.data.promises, m = ps.filter((p) => p.made === s.at.slice(0, 10)).length, c = ps.filter((p) => p.closed === s.id).length, v = ps.filter((p) => p.moved?.session === s.id).length;
        return `<div class="card"><div class="row spread"><h3 style="margin:0">${dm(s.at)} <span class="muted small">· ${m} promised${c ? ` · ${c} delivered` : ""}${v ? ` · ${v} moved` : ""}</span></h3><span class="row">${left(s, "spoken")}${left(s, "instructed")}</span></div>
        ${s.turns.filter((t) => t.who === "noor").map((t) => `<div class="factline">${esc(t.text)}</div>`).join("")}</div>`; }).join("")}`;
  }

  const saysMark = (r) => `<span class="mark ${r.ok ? "ok" : r.says === "nothing" ? "no" : "bad"}" title="${esc(r.fact)}">${esc(r.ok && r.says === "planned" ? "✓ promise" : S.data.says[r.says])}</span>`;
  function census() {
    if (!S.census) return running() ? waiting("What memory says") : empty("What memory says");
    const C = S.census, ps = S.data.promises, idx = ps.map((p, i) => i);
    const sum = (c) => { const n = (k) => idx.filter((i) => ps[i].closed && C.rows[c][i].says === k).length;
      return `<div class="card"><h3 style="margin-top:0">${esc(letter(c))}</h3><div class="counts" style="margin:0"><div class="count"><b>${n("delivered")}/14</b><span>deliveries recorded</span></div><div class="count"><b>${n("garbled")}</b><span>garbled</span></div><div class="count"><b>${n("planned") + n("nothing")}</b><span>no trace of delivery</span></div></div></div>`; };
    const block = (title, pick) => `<div class="card"><h3 style="margin-top:0">${title}</h3><table class="lint census"><thead><tr><th>to</th><th>what</th><th>A as spoken</th><th>B + instruction</th><th>the fact in A</th></tr></thead><tbody>
      ${idx.filter((i) => pick(ps[i])).map((i) => `<tr><td><b>${esc(ps[i].to.replace("the ", ""))}</b></td><td>${esc(ps[i].item)}</td><td>${saysMark(C.rows.spoken[i])}</td><td>${saysMark(C.rows.instructed[i])}</td><td class="small muted">${esc(C.rows.spoken[i].fact || "–")}</td></tr>`).join("")}</tbody></table></div>`;
    return `<h1>What memory says about each promise</h1><p class="lead">Every fact in each copy, read with <code>fact list</code> and matched to the 24 promises. No model.</p>
      <div class="cols" style="margin-bottom:12px">${sum("spoken")}${sum("instructed")}</div>
      ${block("Delivered by 19 October", (p) => p.closed)}${block("Date moved", (p) => p.moved)}${block("Still open", (p) => !p.closed && !p.moved)}`;
  }

  function byCode() {
    if (!S.code) return running() ? waiting("What is still owed?") : empty("What is still owed?");
    const list = (k, t) => `<div class="card"><h3 style="margin-top:0">${t} <span class="muted small">· ${S.code.lists[k].length}</span></h3><table class="lint"><tbody>${S.code.lists[k].map((i) => `<tr><td>${dm(P(i).now_due)}</td><td><b>${esc(P(i).to.replace("the ", ""))}</b></td><td>${esc(P(i).item)}</td></tr>`).join("")}</tbody></table></div>`;
    return `<h1>What is still owed? Read by code</h1>
      <p class="lead">The app's records, read back with <code>fact list</code> and filtered on their metadata (<code>status</code>, <code>due</code>). No model involved. Today is Monday 19 October 2026.</p>
      <div class="cols"><div>${list("overdue", "Overdue")}${list("week", "Due this week")}</div><div>${list("open", "Open, all of them")}</div></div>`;
  }

  const mark = (r) => r.want !== undefined
    ? `<span class="mark ${r.ok ? "ok" : "bad"}">${r.found.length} of ${r.want}${r.extra.length ? `, ${r.extra.length} wrong` : ""}</span>`
    : `<span class="mark ${r.ok ? "ok" : r.said === "unknown" ? "no" : "bad"}">${esc(S.data.marks[r.said])}</span>`;
  function table(rows) {
    return Object.entries(S.data.kinds).map(([k, spec]) => `<div class="card"><h3 style="margin-top:0">${esc(Cap(spec.label))} <span class="muted small">· right: ${esc(spec.right)}</span></h3>
      <table class="lint"><tbody>${S.data.questions.filter((q) => q.kind === k).map((q) => `<tr><td style="width:62%;white-space:normal">${esc(q.say)}</td><td>${rows.filter((r) => r.q === q.id).map(mark).join(" ")}</td></tr>`).join("")}</tbody></table></div>`).join("");
  }
  const text = (s) => esc(String(s || "").replace(/\*\*/g, "")).replace(/\n+/g, "<br>");
  function samples(rows) {
    const bad = rows.filter((r) => Q(r.q).kind === "delivered").sort((a, b) => a.ok - b.ok), seen = {};
    const pick = [...bad.filter((r) => !seen[r.q] && (seen[r.q] = 1)).slice(0, 3), rows.find((r) => r.q === "Q3")].filter(Boolean);
    return pick.map((r) => `<div class="msg user"><span class="who">Noor</span>${esc(Q(r.q).say)}</div><div class="msg bot ${r.ok ? "" : "wrong"}"><span class="who">Assistant ${mark(r)}</span>${text(r.reply)}</div>`).join("");
  }

  const LEAD = {
    spoken: "The promises are there, with their dates. When the delivery was missed or stored the wrong way round, the assistant can only repeat the promise.",
    instructed: "The instruction names the problem: when someone has something Noor promised, record that she delivered it. Same sessions, same questions.",
    logged: "The app writes a clean record for every promise. Nobody writes the delivery, so nothing in the records says one is done.",
    tracked: "On delivery the app updates the record with `fact update`: status, date, metadata. MemoryRouter still picks which records reach the model.",
    listed: "The app reads all 24 records with `fact list`, compares the dates itself, and sends the sorted list on every call. The boundary still supplies everything else she told it.",
  };
  function arm(key) {
    const rows = S.arms[key];
    if (!rows.length) return unavailable() || (running() ? waiting(letter(key)) : empty(letter(key)));
    const del = rows.filter((r) => Q(r.q).kind === "delivered");
    return `<h1>${esc(letter(key))}</h1><p class="lead">${code(LEAD[key])}</p>
      <div class="row" style="margin-bottom:12px;gap:8px"><span class="pill accent">${rows.filter((r) => r.ok).length}/${rows.length} fully right</span><span class="pill ${del.every((r) => r.ok) ? "ok" : "err"}">already delivered: ${del.filter((r) => r.ok).length}/${del.length} right, ${del.filter((r) => r.said === "owed").length} “still owed”</span></div>
      ${key === "listed" ? `<div class="card"><h3 style="margin-top:0">Added to the system prompt</h3><div class="reply">${esc(S.code?.prompt || "")}</div></div>` : ""}
      ${table(rows)}<div class="card chat"><h3 style="margin-top:0">Word for word</h3>${samples(rows)}</div>`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const Z = S.score, cls = (r, c) => r.tone === "good" ? (c[0] === c[1] ? "ok" : c[0] * 2 < c[1] ? "bad" : "no") : c[0] ? "bad" : "ok";
    return `<h1>Scoreboard</h1><p class="lead">The same 16 questions, the same model (${esc(S.data.model)}), ${Z.totals.spoken[1]} replies each.</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${ARM_KEYS.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${Z.rows.map((r) => `<tr><td>${r.tone === "good" ? esc(r.name) : `<span class="muted" style="padding-left:16px">${esc(r.name.trim())}</span>`}</td>${ARM_KEYS.map((k) => `<td><span class="mark ${cls(r, r.cells[k])}">${r.tone === "count" ? r.cells[k][0] : r.cells[k].join("/")}</span></td>`).join("")}</tr>`).join("")}
        <tr class="hl"><td><b>all questions, fully right</b></td>${ARM_KEYS.map((k) => `<td><b>${Z.totals[k].join("/")}</b></td>`).join("")}</tr></tbody></table></div>
      <div class="card"><b>By code, from D's records:</b> the open, this-week and overdue lists are ${S.code?.ok ? "all exactly right" : "not all right"}, with no model call. A list your user acts on can come straight from the records.</div>
      ${S.summary ? `<p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} prompt + ${fmt(S.summary.tokens.completion)} reply tokens, billed to your MemoryLake balance.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world, dis = ready ? "" : "disabled";
    return `<h1>Ask her assistant, five ways</h1>
      <p class="lead">Any question about Noor's work. The demo's own 16 questions are graded as well.</p>
      <div class="card"><form class="ask-form" id="ask-form"><input id="ask-n" value="${esc(S.tryQ)}" maxlength="300" aria-label="Question" ${dis}><button class="btn primary" ${dis}>Ask</button></form>
        <div class="chips">${["Q3", "Q4", "Q7", "Q11", "Q1"].map((i) => `<button class="chip" type="button" data-q="${esc(Q(i).say)}" ${dis}>${esc(Q(i).say)}</button>`).join("")}</div>
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">Noor${x.right ? ` · right: ${esc(x.right)}` : ""}</span>${esc(x.say)}</div>
          ${x.rows.map((r) => `<div class="msg bot ${r.ok === false ? "wrong" : ""}"><span class="who">${esc(letter(r.arm))} ${r.said ? mark(r) : ""}</span>${text(r.reply)}</div>`).join("")}`).join("")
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
    const log = $("#try-log"); if (log) log.insertAdjacentHTML("afterbegin", '<span class="pill busy" id="sending"><span class="spinner"></span> asking five ways…</span>');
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
  function resetView() { S.sessions = null; S.sessDone = {}; S.census = null; S.code = null; S.arms = noArms(); S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete everything the demo created: four projects, four actors, the conversations, their facts and boundaries?")) return;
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
    else if (k === "progress") { term("progress", ev.text.trim()); if (d.done) { S.sessDone[`${d.copy}-${d.session}`] = 1; if (S.caughtUp && S.view === "sessions") renderStage(); } }
    else if (k === "json" || k === "text") term("dim", ev.text);
    else if (k === "connected") { S.st = d; S.stepStatus[1] = "done"; setConn(); }
    else if (k === "world") S.world = d;
    else if (k === "sessions") S.sessions = d;
    else if (k === "census") S.census = d;
    else if (k === "code") S.code = d;
    else if (k === "arm") { if (S.arms[d.arm]) S.arms[d.arm] = d.rows; }
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the projects, actors, conversations, facts and boundaries are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask any question, five ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "sessions", "census", "code", "arm", "score", "summary", "router_unavailable", "done", "error"];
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

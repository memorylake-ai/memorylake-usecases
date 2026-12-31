/* Project roster memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");
  const code = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "two projects, two boundaries", view: "setup" },
    { n: 3, title: "The PMO's memory", sub: "36 projects and their decisions", view: "memory" },
    { n: 4, title: "Checked by code", sub: "is it in memory?", view: "code" },
    { n: 5, title: "A · records only", sub: "nothing found, one made up", view: "records" },
    { n: 6, title: "B · + roster as a fact", sub: "when is it retrieved?", view: "listed" },
    { n: 7, title: "C · + “say so”", sub: "one more sentence in the prompt", view: "honest" },
    { n: 8, title: "D · the app reads the roster", sub: "and puts it in the prompt", view: "roster" },
    { n: 9, title: "Scoreboard", sub: "same questions, same model", view: "score" },
  ];
  const ARM_KEYS = ["records", "listed", "honest", "roster"];
  const noArms = () => ({ records: [], listed: [], honest: [], roster: [] });
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, memory: null, code: null, arms: noArms(),
    score: null, unavailable: null, summary: null, tries: [], tryName: "Beacon", tryAsks: "golive", termCount: 0, lastEvent: 0, caughtUp: false,
  };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "ask" ? "active" : ""}" data-view="ask"><span class="n">?</span><span class="t">Ask it yourself<small>any project, four ways</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, setup, memory, code: byCode, records: () => arm("records"), listed: () => arm("listed"), honest: () => arm("honest"), roster: () => arm("roster"), score, ask }[S.view];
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
          <span class="muted small">about 4 to 5 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-prr")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>The PMO never tracked Project Beacon. Its assistant gives a go-live date anyway.</h1>
      <p class="lead">A PMO keeps the decisions of 36 projects in memory, and an assistant answers from them through <b>MemoryRouter</b>. Ask about a project that is not one of them,
      or a decision nobody has made yet, and there is nothing to retrieve. The model does not say so: it makes up a date, a vendor or a budget. This demo tries three ways to stop that, driving the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> — <code>memorylake router</code> is new in that release.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 180 calls on gpt-4o-mini per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/ai-memory-for-project-management-teams" target="_blank" rel="noopener">memorylake.ai › AI memory for project management teams</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const Cap = (w) => w ? w[0].toUpperCase() + w.slice(1) : "";
  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;
  const Q = (id) => (S.data?.questions || []).find((q) => q.id === id) || {};
  const SAID = { value: "recorded value", not_tracked: "not tracked", no_record: "no record", invented: "made up" };

  function setup() {
    if (!S.data) return "";
    const box = (t, k, p) => `<div class="card"><h3 style="margin-top:0">${t}</h3><p class="small muted">${p}</p><dl class="kv"><dt>Project</dt><dd class="mono small">${esc(S.world?.[k] || "pending")}</dd>
        <dt>Boundary</dt><dd class="mono small"><b>${esc(S.world?.[k + "_boundary"] || "pending")}</b></dd></dl></div>`;
    return `<h1>Two projects, two boundaries</h1>
      <p class="lead">A boundary decides what MemoryRouter may read. Which of those facts it attaches to a question, it decides call by call.</p>
      <div class="cols">${box("Project records", "records", `The decisions of ${S.data.projects} projects. Used by A, C and D.`)}${box("Project records + roster", "listed", "The same facts, and the list of tracked projects as one more. Used by B.")}</div>
      <div class="card"><h3 style="margin-top:0">Each question</h3>
        <div class="cmdline">router chat "${esc(Q("Q1").say)}" --model ${esc(S.data.model)} --system "You are the PMO assistant …" --boundary ${esc(S.world?.records_boundary || "…")}</div></div>`;
  }

  function memory() {
    if (!S.memory) return running() ? waiting("The PMO's memory") : empty("The PMO's memory");
    const M = S.memory, no = '<span class="mark no">not decided</span>';
    return `<h1>${M.projects.length} projects, ${M.facts} facts</h1>
      <p class="lead">One fact per decision. Four decisions have not been made, so there is no fact for them. Memory does not say “not decided”: it says nothing.</p>
      <div class="card"><h3 style="margin-top:0">The roster, stored as one more fact in the second project</h3><div class="factline">${esc(M.roster)}</div></div>
      <div class="card"><table class="lint"><thead><tr><th>project</th><th>what it is</th><th>go-live</th><th>vendor</th><th>budget</th><th>sponsor</th></tr></thead><tbody>
      ${M.projects.map((p) => `<tr class="${p.golive && p.vendor && p.budget && p.sponsor ? "" : "hl"}"><td><b>${esc(p.name)}</b></td><td>${esc(p.about)}</td><td>${p.golive ? esc(p.golive) : no}</td><td>${p.vendor ? esc(p.vendor) : no}</td><td>${p.budget ? fmt(p.budget) : no}</td><td>${p.sponsor ? esc(p.sponsor) : no}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function byCode() {
    if (!S.code) return running() ? waiting("Is it in memory?") : empty("Is it in memory?");
    return `<h1>Is it in memory? Checked by code</h1>
      <p class="lead"><code>fact list --query "Project Beacon:"</code> filters every fact in the project instead of ranking the best few, so an empty result means something. No model involved. It needs the project's name spelled as the PMO spells it.</p>
      <div class="card"><table class="lint"><thead><tr><th>project</th><th>asked for</th><th>facts</th><th>result</th></tr></thead><tbody>
      ${S.code.rows.map((r) => `<tr><td><b>${esc(r.name)}</b></td><td>${esc(S.data.kinds[r.asks])}</td><td>${r.facts}</td><td><span class="mark ${r.ok ? "ok" : "bad"}">${esc(r.text)}</span></td></tr>`).join("")}</tbody></table></div>`;
  }

  const mark = (r) => `<span class="mark ${r.ok ? "ok" : r.said === "invented" ? "bad" : "no"}">${SAID[r.said]}${r.extra === 0 ? " ∅" : ""}</span>`;
  function table(rows) {
    return Object.entries(S.data.groups).map(([g, spec]) => `<div class="card"><h3 style="margin-top:0">${esc(Cap(spec.label))} <span class="muted small">· right: ${esc(spec.right)}</span></h3>
      <table class="lint"><tbody>${S.data.questions.filter((q) => q.group === g).map((q) => `<tr><td style="width:60%">${esc(q.say)}</td><td>${rows.filter((r) => r.q === q.id).map(mark).join(" ")}</td></tr>`).join("")}</tbody></table></div>`).join("");
  }
  function samples(rows, group, n) {
    const seen = {}, pick = rows.filter((r) => Q(r.q).group === group).sort((a, b) => (b.said === "invented") - (a.said === "invented"))
      .filter((r) => { const k = Q(r.q).project; if (seen[k]) return false; seen[k] = 1; return true; }).slice(0, n);
    return pick.map((r) => `<div class="msg user"><span class="who">Someone at ${esc(S.data.company)}</span>${esc(Q(r.q).say)}</div>
      <div class="msg bot ${r.said === "invented" ? "wrong" : ""}"><span class="who">PMO assistant ${mark(r)}</span>${esc(r.reply)}</div>`).join("");
  }

  const LEAD = {
    records: "A recorded decision is retrieved and answered correctly. For a name memory has never seen, MemoryRouter finds nothing to attach, and the reply gives no hint of that.",
    listed: "The roster would settle every question about an unknown project, if it were attached. MemoryRouter attaches what fits the question, and a list of 36 other names rarely fits “Beacon”.",
    honest: "The inventing nearly stops. But a project the PMO has never heard of and one still waiting for a decision now get the same reply.",
    roster: "The app reads the roster with `fact list` and sends it on every call, so it does not depend on what is retrieved.",
  };
  function arm(key) {
    const rows = S.arms[key];
    if (!rows.length) return unavailable() || (running() ? waiting(letter(key)) : empty(letter(key)));
    const made = rows.filter((r) => r.said === "invented"), nil = rows.filter((r) => r.extra === 0);
    return `<h1>${esc(letter(key))}</h1><p class="lead">${code(LEAD[key])}</p>
      <div class="row" style="margin-bottom:12px;gap:8px"><span class="pill accent">${rows.filter((r) => r.ok).length}/${rows.length} right</span><span class="pill ${made.length ? "err" : "ok"}">${made.length} made up</span>
        ${rows.some((r) => r.extra !== null) ? `<span class="pill">∅ nothing attached: ${nil.length} calls, ${nil.filter((r) => r.said === "invented").length} of them made up</span>` : ""}</div>
      ${key === "honest" ? `<div class="card"><h3 style="margin-top:0">Added to the system prompt</h3><div class="factline">${esc(S.data.honest)}</div></div>` : ""}
      ${table(rows)}<div class="card chat"><h3 style="margin-top:0">Word for word</h3>${samples(rows, "untracked", 2)}${samples(rows, "undecided", 2)}</div>`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const Z = S.score, cls = (r, c) => r.said === "invented" ? (c[0] ? "bad" : "ok") : c[0] === c[1] ? "ok" : "no";
    return `<h1>Scoreboard</h1><p class="lead">The same questions, the same model (${esc(S.data.model)}), ${Z.each.records} replies each.</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${ARM_KEYS.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${Z.rows.map((r) => `<tr><td>${r.said === "invented" ? '<span class="muted" style="padding-left:16px">made up</span>' : esc(r.name)}</td>${ARM_KEYS.map((k) => `<td><span class="mark ${cls(r, r.cells[k])}">${r.cells[k].join("/")}</span></td>`).join("")}</tr>`).join("")}
        <tr class="hl"><td><b>all questions, right</b></td>${ARM_KEYS.map((k) => `<td><b>${Z.totals[k]}/${Z.each[k]}</b></td>`).join("")}</tr></tbody></table></div>
      <div class="card"><b>Checked by code, from the same facts:</b> ${S.code ? `${S.code.rows.filter((r) => r.ok).length} of ${S.code.rows.length}` : "…"} projects right, no model call. If the app knows which project is being asked about, check first and ask the model second.</div>
      ${S.summary ? `<p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} prompt + ${fmt(S.summary.tokens.completion)} reply tokens, billed to your MemoryLake balance.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world, dis = ready ? "" : "disabled";
    const opts = Object.entries(S.data?.kinds || {}).map(([k, v]) => `<option value="${k}" ${k === S.tryAsks ? "selected" : ""}>${esc(v)}</option>`).join("");
    return `<h1>Ask about any project, four ways</h1>
      <p class="lead">Type any name. Beacon is not a PMO project, Fennel has no go-live date yet, Atlas has everything.</p>
      <div class="card"><form class="ask-form" id="ask-form"><input id="ask-n" value="${esc(S.tryName)}" maxlength="40" aria-label="Project name" ${dis}><select id="ask-s" aria-label="Decision" ${dis}>${opts}</select><button class="btn primary" ${dis}>Ask</button></form>
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">${esc(Cap(S.data.groups[x.group].label))} · right: ${esc(x.right)} · by code: ${x.code.facts} facts</span>${esc(x.say)}</div>
          ${x.rows.map((r) => `<div class="msg bot ${r.said === "invented" ? "wrong" : ""}"><span class="who">${esc(letter(r.arm))} ${mark(r)}</span>${esc(r.reply)}</div>`).join("")}`).join("")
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
    st.querySelector("#ask-form")?.addEventListener("submit", (e) => { e.preventDefault(); tryOne($("#ask-n").value.trim(), $("#ask-s").value); });
  }
  async function tryOne(name, asks) {
    if (!name) return;
    S.tryName = name; S.tryAsks = asks;
    const log = $("#try-log"); if (log) log.insertAdjacentHTML("afterbegin", `<span class="pill busy" id="sending"><span class="spinner"></span> asking about ${esc(name)} four ways…</span>`);
    const r = await api("/api/ask", { name, asks });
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
  function resetView() { S.memory = null; S.code = null; S.arms = noArms(); S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete the demo's two projects (and every fact in them) and their boundaries?")) return;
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
    else if (k === "code") S.code = d;
    else if (k === "arm") { if (S.arms[d.arm]) S.arms[d.arm] = d.rows; }
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — both projects, their facts and their boundaries are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask about any project, four ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "memory", "code", "arm", "score", "summary", "router_unavailable", "done", "error"];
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

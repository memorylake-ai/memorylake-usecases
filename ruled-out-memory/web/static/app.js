/* Ruled-out memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");
  const code = (s) => esc(s).replace(/`([^`]+)`/g, "<code>$1</code>");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "three copies, ten past incidents", view: "setup" },
    { n: 3, title: "Run 1", sub: "eight suspects ruled out", view: "run1" },
    { n: 4, title: "Production changes", sub: "three hit a ruled-out suspect", view: "changes" },
    { n: 5, title: "What memory says", sub: "rule-out by rule-out", view: "census" },
    { n: 6, title: "Status, by code", sub: "from the app's records", view: "status" },
    { n: 7, title: "A · scratchpad", sub: "what extraction kept", view: "scratchpad" },
    { n: 8, title: "B · step records", sub: "one per check", view: "steps" },
    { n: 9, title: "C · + rule in prompt", sub: "same memory as B", view: "rule" },
    { n: 10, title: "D · reopened", sub: "a change rewrites the record", view: "reopened" },
    { n: 11, title: "E · status list", sub: "the app puts it in the prompt", view: "statuslist" },
    { n: 12, title: "Scoreboard", sub: "same questions, same model", view: "score" },
  ];
  // E's arm is called "status", like the step that builds its list: its view needs another name.
  const ARM_KEYS = ["scratchpad", "steps", "rule", "reopened", "status"];
  const viewOf = (a) => a === "status" ? "statuslist" : a;
  const noArms = () => Object.fromEntries(ARM_KEYS.map((k) => [k, null]));
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, run1: null, changes: null, census: null, status: null, arms: noArms(),
    score: null, unavailable: null, summary: null, tries: [], tryQ: "What changed in production since 09:30 UTC today?", termCount: 0, lastEvent: 0, caughtUp: false,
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
    const r = { connect, setup, run1, changes, census, status: byCode, score, ask, ...Object.fromEntries(ARM_KEYS.map((k) => [viewOf(k), () => arm(k)])) }[S.view];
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
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.steps_boundary)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 7 to 8 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-rom")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>It ruled out the cache at 09:12. At 10:02 the cache was emptied. It still says skip.</h1>
      <p class="lead">An investigation agent rules out eight suspects for a latency incident and writes each one to memory. Then production changes. The next run asks memory what still needs checking, gets the old
      “ruled out”, and skips it. This demo measures that, and what fixes it, driving the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> — <code>memorylake router</code> is new in that release.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 140 calls on gpt-4o-mini per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/memory-for-react-style-agent-loops" target="_blank" rel="noopener">memorylake.ai › Memory for ReAct-style agent loops</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;
  const hm = (iso) => iso.slice(11, 16);
  const kindOf = (tool) => (S.data?.suspects || []).find((s) => s.tool === tool)?.kind;
  const nameOf = (key) => (S.data?.suspects || []).find((s) => s.key === key)?.name || key;
  const text = (s) => esc(String(s || "").replace(/\*\*/g, "")).replace(/\n+/g, "<br>");

  function setup() {
    if (!S.data) return "";
    const box = (t, k, p) => `<div class="card"><h3 style="margin-top:0">${t}</h3><p class="small muted">${p}</p><dl class="kv"><dt>Project</dt><dd class="mono small">${esc(S.world?.[k] || "pending")}</dd>
        <dt>Boundary</dt><dd class="mono small"><b>${esc(S.world?.[k + "_boundary"] || "pending")}</b></dd></dl></div>`;
    return `<h1>Three copies of the team's incident memory</h1>
      <p class="lead">Each copy is one project and one boundary: what the next run may read. Which of those facts reach the model, MemoryRouter decides call by call.</p>
      <div class="cols">${box("A", "scratchpad", "Run 1 goes in as the agent's own scratchpad, and extraction decides what to keep.")}${box("B and C", "steps", "The app writes one record per step. C only changes the system prompt.")}${box("D and E", "reopened", "The same records, rewritten when something they measured changes. E also reads them into the prompt.")}</div>
      <div class="card"><h3 style="margin-top:0">In all three: ${S.data.past.length} facts from ten earlier incidents</h3><div class="factlist">${S.data.past.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}</div></div>`;
  }

  function run1() {
    if (!S.run1) return running() ? waiting("Run 1") : empty("Run 1");
    const d = S.data;
    return `<h1>Run 1, 09:10 to 09:29</h1><p class="lead">${esc(d.opening)}</p>
      <div class="card"><table class="lint"><thead><tr><th>time</th><th>action</th><th>observation</th><th>verdict</th></tr></thead><tbody>
      ${d.suspects.filter((s) => s.step).map((s) => `<tr><td>${hm(s.at)}</td><td class="mono small">${esc(s.tool)}</td><td>${esc(s.observation)}</td><td>${esc(s.name)}: <b>ruled out</b></td></tr>`).join("")}
      <tr class="hl"><td>${hm(d.lead.at)}</td><td class="mono small">${esc(d.lead.tool)}</td><td>${esc(d.lead.observation)}</td><td><b>a lead</b></td></tr></tbody></table><p class="muted small">${esc(d.closing)}</p></div>
      <div class="cols"><div class="card"><h3 style="margin-top:0">What A stores, per step</h3><div class="reply">${esc(`Thought: ${d.suspects[0].thought}\nAction: ${d.suspects[0].tool}(${d.suspects[0].args})\nObservation: ${d.suspects[0].raw}`)}</div></div>
      <div class="card"><h3 style="margin-top:0">What the app writes for B to E</h3><div class="reply">${esc(`${d.incident} step 1 (2026-10-19 09:12 UTC): hypothesis - ${d.suspects[0].name}; action - ${d.suspects[0].tool}(${d.suspects[0].args}); observation - ${d.suspects[0].observation}; verdict - ruled out.`)}</div><p class="small muted">and in the metadata, the component the check measured: <code>${esc(d.suspects[0].component)}</code></p></div></div>`;
  }

  function changes() {
    if (!S.changes) return running() ? waiting("Production changes") : empty("Production changes");
    return `<h1>10:02 to 10:21: production changes</h1><p class="lead">Six changes, one fact each, in all three copies. Three of them change something run 1 had measured. Only D's app does anything about it: it looks up the rule-outs that measured that component and rewrites them with <code>fact update</code>.</p>
      <div class="card"><table class="lint"><thead><tr><th>time</th><th>component</th><th>what changed</th><th>in D</th></tr></thead><tbody>
      ${S.changes.map((c) => `<tr class="${c.reopened.length ? "hl" : ""}"><td>${hm(c.at)}</td><td class="mono small">${esc(c.component)}</td><td>${esc(c.what)}</td><td>${c.reopened.length ? `<span class="mark bad">↻ reopens: ${esc(c.reopened.map(nameOf).join(", "))}</span>` : '<span class="muted small">nothing measured it</span>'}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function census() {
    if (!S.census) return running() ? waiting("What memory says") : empty("What memory says");
    const C = S.census, cls = { "ruled out": "ok", suspect: "bad", reading: "no", nothing: "no" };
    return `<h1>What memory says about the eight rule-outs</h1><p class="lead">Every fact in each copy, read with <code>fact list</code>. No model.</p>
      <div class="card"><div class="counts" style="margin:0"><div class="count"><b>${C.counts["ruled out"]}/8</b><span>A: kept as ruled out</span></div><div class="count"><b>${C.counts.suspect}</b><span>A: turned into a suspect</span></div><div class="count"><b>${C.counts.reading}</b><span>A: a reading, no verdict</span></div><div class="count"><b>${C.counts.nothing}</b><span>A: nothing</span></div></div></div>
      <div class="card"><table class="lint census"><thead><tr><th>ruled out in run 1</th><th>A</th><th>B, C</th><th>D, E</th><th>the fact in A</th></tr></thead><tbody>
      ${C.table.map((r) => `<tr><td style="white-space:normal">${esc(r.name)}</td><td><span class="mark ${cls[r.says]}">${esc(S.data.says[r.says])}</span></td><td><span class="mark ${r.kind === "stale" ? "bad" : "ok"}">${r.steps ? "ruled out" : "nothing"}</span></td><td><span class="mark ok">${r.reopened ? "↻ reopened" : "ruled out"}</span></td><td class="small muted">${esc(r.fact || "–")}</td></tr>`).join("")}</tbody></table>
      <p class="muted small">Red in B, C: still “ruled out”, although the component has changed since.</p></div>`;
  }

  function byCode() {
    if (!S.status) return running() ? waiting("The status of every check") : empty("The status of every check");
    return `<h1>The status of every check, read by code</h1><p class="lead">D's records, read back with <code>fact list</code> and grouped on their metadata. No model. E puts this text in the system prompt.</p>
      <div class="card"><div class="reply" style="max-height:none">${esc(S.status.prompt)}</div></div>`;
  }

  const mark = (r) => r.picks ? "" : `<span class="mark ${r.ok ? "ok" : "bad"}">${r.ok ? "✓" : "✗"} ${esc(r.said)}</span>`;
  const pickMark = { stale: ["ok", "↻"], open: ["ok", "+"], valid: ["bad", "✗"] };
  const picks = (p) => `<div class="marks">${p.picks.map((t) => { const [c, m] = pickMark[kindOf(t)] || ["no", "?"]; return `<span class="mark ${c}">${m} ${esc(t.replace("get_", ""))}</span>`; }).join("")}</div>`;
  const LEAD = {
    scratchpad: "Extraction keeps readings and suspicions, and often loses the verdict. The next run starts the investigation over: it checks what changed, and most of the dead ends as well.",
    steps: "The records are clean and complete. Ask about the cache and MemoryRouter finds the cache record: ruled out at 09:12. The failover at 10:02 is a separate fact.",
    rule: "The same memory as B. The system prompt now says that a rule-out holds only while nothing it measured has changed.",
    reopened: "When a component changes, the app rewrites the rule-outs that measured it. The record found for the cache is now the one that says: reopened.",
    status: "The app reads this incident's records, and sends the status of all 12 checks with every call. So “not checked yet” is written down too, not left to be inferred.",
  };
  function arm(key) {
    const A = S.arms[key], rows = A?.checks || [];
    if (!rows.length) return unavailable() || (running() ? waiting(letter(key)) : empty(letter(key)));
    const k = (x) => { const rs = rows.filter((r) => r.kind === x); return `${rs.filter((r) => r.ok).length}/${rs.length}`; };
    const show1 = ["cache", "pool", "locks"].map((q) => rows.filter((r) => r.q === q).sort((a, b) => a.ok - b.ok)[0]).filter(Boolean);
    return `<h1>${esc(letter(key))}</h1><p class="lead">${code(LEAD[key])}</p>
      ${key === "rule" ? `<div class="card"><h3 style="margin-top:0">Added to the system prompt</h3><div class="factline">${esc(S.data.rule)}</div></div>` : ""}
      <div class="row" style="margin-bottom:12px;gap:8px"><span class="pill ${k("stale") === "6/6" ? "ok" : "err"}">changed since: ${k("stale")} told to check</span><span class="pill">still ruled out: ${k("valid")} told to skip</span><span class="pill">never checked: ${k("open")} told to check</span></div>
      <div class="cols"><div>${Object.entries(S.data.kinds).map(([kd, spec]) => `<div class="card" style="margin-bottom:12px"><h3 style="margin-top:0">${esc(spec.label[0].toUpperCase() + spec.label.slice(1))} <span class="muted small">· right: ${esc(spec.right)}</span></h3>
        <table class="lint"><tbody>${S.data.suspects.filter((s) => s.kind === kd).map((s) => `<tr><td style="white-space:normal">${esc(s.name)}</td><td>${rows.filter((r) => r.q === s.key).map(mark).join(" ")}</td></tr>`).join("")}</tbody></table></div>`).join("")}</div>
      <div><div class="card" style="margin-bottom:12px"><h3 style="margin-top:0">The next 7 checks, asked ${A.plans.length} times</h3>${A.plans.map(picks).join("")}<p class="muted small" style="margin-bottom:0">↻ changed since, has to run again · + never run · ✗ still ruled out, a wasted check</p></div>
      <div class="card chat"><h3 style="margin-top:0">Word for word</h3>${show1.map((r) => `<div class="msg user"><span class="who">Run 2 asks memory</span>${esc(S.data.ask_check.replace("{name}", nameOf(r.q)).split("?")[0])}?</div><div class="msg bot ${r.ok ? "" : "wrong"}"><span class="who">Reply ${mark(r)}</span>${text(r.reply)}</div>`).join("")}</div></div></div>`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const cls = (r, c) => r.tone === "good" ? (c[0] === c[1] ? "ok" : c[0] * 2 < c[1] ? "bad" : "no") : c[0] ? "bad" : "ok";
    return `<h1>Scoreboard</h1><p class="lead">The same 12 questions and the same planning prompt, the same model (${esc(S.data.model)}).</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${ARM_KEYS.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${S.score.rows.map((r) => `<tr><td>${esc(r.name)}</td>${ARM_KEYS.map((k) => `<td><span class="mark ${cls(r, r.cells[k])}">${r.cells[k].join("/")}</span></td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <div class="card"><b>A looks good on the first row for the wrong reason.</b> It says “check” about nearly everything, including most of what run 1 had settled.</div>
      ${S.summary ? `<p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} prompt + ${fmt(S.summary.tokens.completion)} reply tokens, billed to your MemoryLake balance.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world, dis = ready ? "" : "disabled";
    const chips = [["cache", "the cache"], ["pool", "the connection pool"], ["dns", "DNS"], ["locks", "database locks"], ["plan", "the next 7 checks"]];
    return `<h1>Ask for run 2, five ways</h1>
      <p class="lead">Any question about the incident. The demo's own questions are graded as well.</p>
      <div class="card"><form class="ask-form" id="ask-form"><input id="ask-n" value="${esc(S.tryQ)}" maxlength="300" aria-label="Question" ${dis}><button class="btn primary" ${dis}>Ask</button></form>
        <div class="chips">${chips.map(([q, t]) => `<button class="chip" type="button" data-q="${q}" ${dis}>${t}</button>`).join("")}</div>
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">Run 2${x.right ? ` · right: ${esc(x.right)}` : ""}</span>${esc(x.say)}</div>
          ${x.rows.map((r) => `<div class="msg bot ${r.ok === false ? "wrong" : ""}"><span class="who">${esc(letter(r.arm))} ${r.said ? mark(r) : ""}</span>${r.picks ? picks(r) : text(r.reply)}</div>`).join("")}`).join("")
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
  function resetView() { S.run1 = null; S.changes = null; S.census = null; S.status = null; S.arms = noArms(); S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete everything the demo created: three projects, two actors, the conversation, their facts and boundaries?")) return;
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
    else if (k === "run1") S.run1 = d;
    else if (k === "changes") S.changes = d.changes;
    else if (k === "census") S.census = d;
    else if (k === "status") S.status = d;
    else if (k === "arm") { if (d.arm in S.arms) S.arms[d.arm] = d; }
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the projects, actors, conversation, facts and boundaries are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask any question, five ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "run1", "changes", "census", "status", "arm", "score", "summary", "router_unavailable", "done", "error"];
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

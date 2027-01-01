/* Filed-note memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Save the notes", sub: "120 notes, 10 that matter", view: "notes" },
    { n: 3, title: "File the notes", sub: "under the articles they affect", view: "filing" },
    { n: 4, title: "Ask", sub: "26 questions, four setups", view: "answers" },
    { n: 5, title: "What search found", sub: "the note next to the question", view: "evidence" },
    { n: 6, title: "Scoreboard", sub: "right command or not", view: "score" },
  ];
  const ARM_KEYS = ["rag", "memory", "all", "filed"];
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, notes: null, filing: null, answers: {}, evidence: null, score: null, unavailable: null, summary: null, tries: [], tryA: "scale", tryQ: "", termCount: 0, lastEvent: 0, caughtUp: false,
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
    const r = { connect, notes, filing, answers, evidence, score, ask }[S.view];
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
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.boundary)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 3 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-fnm")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>The customer told you. Your assistant did not look it up.</h1>
      <p class="lead">RAG finds the right help article for every question here. The article offers two commands, and a note about this customer decides which one is right: “Finance allows $900 a month for hosting” decides how to scale.
      The note shares hardly a word with the question, so a search for similar notes misses it. This demo measures that, and a fix that works when the note is saved, driving the <code>memorylake</code> CLI for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> for <code>memorylake router</code>.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 104 answers on gpt-5.4-mini and 120 filing calls on claude-haiku-4-5 per run.</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/why-rag-pipelines-arent-agent-memory" target="_blank" rel="noopener">memorylake.ai › Why RAG pipelines aren't agent memory</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  const letter = (k) => `${S.data?.arms?.[k]?.letter || ""} · ${S.data?.arms?.[k]?.label || k}`;
  const text = (s) => esc(String(s || "").replace(/\*\*/g, "")).replace(/\n+/g, "<br>");

  const code = (s) => text(s).replace(/`([^`]+)`/g, "<code>$1</code>");
  const mark = (r) => `<span class="mark ${r.ok ? "ok" : "bad"}">${r.ok ? "✓" : "✗"} ${(r.cmd || "no command").split(" ").map((w) => `<span style="white-space:nowrap">${esc(w)}</span>`).join(" ")}</span>`;
  const art = (id) => S.data.articles.find((a) => a.id === id);

  function notes() {
    if (!S.notes) return running() ? waiting("Save the notes") : empty("Save the notes");
    return `<h1>${S.notes.total} notes about one customer</h1>
      <p class="lead">Orrin Health runs an app for hospital wards on Quillstack. Over a year, its support assistant has saved one fact per note: in one MemoryLake project, with a boundary that lets MemoryRouter read it.</p>
      <div class="cols"><div class="card"><h3 style="margin-top:0">${S.notes.standing.length} notes still decide something</h3>${S.notes.standing.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}</div>
      <div class="card"><h3 style="margin-top:0">${S.data.log_count} record things that are over</h3>${S.notes.log.map((f) => `<div class="factline">${esc(f)}</div>`).join("")}<p class="muted small">… and ${S.data.log_count - S.notes.log.length} more like these</p></div></div>`;
  }

  function filing() {
    const F = S.filing;
    if (!F) return unavailable() || (running() ? waiting("File the notes") : empty("File the notes"));
    if (!F.notes) return `<h1>File the notes</h1>${unavailable()}`;
    return `<h1>Each note goes under the help articles it affects</h1>
      <p class="lead">This happens when a note is saved, before anybody asks anything. ${esc(S.data.file_model)} gets the note and the ${S.data.articles.length} help articles, and names the articles where the note rules out one of the two ways. Each pair becomes one fact.</p>
      <div class="counts"><div class="count"><b>${F.notes}</b><span>notes checked</span></div><div class="count"><b>${F.rows.length}</b><span>filed</span></div><div class="count"><b>${F.standing} of ${F.of}</b><span>under the article they decide</span></div><div class="count"><b>${F.log_filed}</b><span>finished events filed</span></div></div>
      <div class="card"><table class="lint census"><thead><tr><th>note</th><th>filed under</th></tr></thead><tbody>${F.rows.map((x) => `<tr><td style="white-space:normal">${esc(x.note)}</td><td>${x.titles.map((t) => `<span class="mark no">${esc(t)}</span>`).join(" ")}</td></tr>`).join("")}</tbody></table></div>`;
  }

  function answers() {
    const list = S.data?.articles.filter((a) => S.answers[a.id]) || [];
    if (!list.length) return unavailable() || (running() ? waiting("26 questions, four setups") : empty("26 questions, four setups"));
    const cell = (a, arm) => S.answers[a.id].filter((r) => r.arm === arm).map(mark).join("<br>");
    const ex = ["scale", "logs"].map(art).filter((a) => S.answers[a.id]);
    const say = (a, arm) => { const r = S.answers[a.id].find((x) => x.arm === arm); return r ? `<div class="msg bot ${r.ok ? "" : "wrong"}" style="max-width:none"><span class="who">${esc(letter(arm))} ${mark(r)}</span>${code(r.reply)}</div>` : ""; };
    return `<h1>26 questions, four setups</h1><p class="lead">Two wordings per help article. Every setup gets the right article. The command on the reply's last line is graded: the article's other way if a note calls for it, the usual way if none does.</p>
      <div class="card"><table class="lint answers"><thead><tr><th>help article, and the note that decides</th>${ARM_KEYS.map((a) => `<th>${esc(S.data.arms[a].short)}</th>`).join("")}</tr></thead><tbody>
      ${list.map((a) => `<tr><td style="white-space:normal;min-width:210px"><b>${esc(a.title)}</b><br><span class="muted small">${esc(a.note || "no note changes this answer")}</span></td>${ARM_KEYS.map((k) => `<td style="white-space:normal">${cell(a, k)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <h3>Word for word</h3><div class="cols">${ex.map((a) => `<div class="card chat"><div class="msg user" style="max-width:none"><span class="who">Rosa asks</span>${esc(a.questions[0])}</div>${say(a, "memory")}${say(a, "filed")}</div>`).join("")}</div>`;
  }

  function evidence() {
    const E = S.evidence;
    if (!E) return unavailable() || (running() ? waiting("What search found") : empty("What search found"));
    const X = E.example;
    return `<h1>The needed note was in the top ${S.data.top_k} for ${E.found} of ${E.of} questions</h1>
      <p class="lead">Left: how much MemoryRouter attached in setup B, from the token counts of B and A. Right: where the needed note comes when you run <code>memorylake search</code> with the question yourself.</p>
      <div class="card"><table class="lint census"><thead><tr><th>question</th><th>the note it needed</th><th>B: attached</th><th>search, top ${S.data.top_k}</th></tr></thead><tbody>${E.table.map((t) => `<tr><td style="white-space:normal">${esc(t.ask)}</td><td class="muted">${esc(t.note)}</td><td style="white-space:nowrap">${t.attached === null ? "—" : t.attached <= 0 ? "nothing" : fmt(t.attached) + " tokens"}</td><td><span class="mark ${t.rank ? "ok" : "bad"}">${t.rank ? "number " + t.rank : "not there"}</span></td></tr>`).join("")}</tbody></table></div>
      ${X ? `<div class="card"><h3 style="margin-top:0">“${esc(X.ask)}”</h3><div class="cols"><div><b class="small">The ${S.data.top_k} closest notes</b>${X.hits.map((h) => `<div class="factline">${esc(h)}</div>`).join("")}</div><div><b class="small">The one it needed</b><div class="factline" style="border-color:var(--ok)">${esc(X.note)}</div></div></div></div>` : ""}`;
  }

  function score() {
    if (!S.score) return unavailable() || (running() ? waiting("Scoreboard") : empty("Scoreboard"));
    const cls = (c) => c[0] === c[1] ? "ok" : c[0] * 2 < c[1] ? "bad" : "no";
    return `<h1>Scoreboard</h1><p class="lead">The same questions, the same help article, the same model (${esc(S.data.model)}).</p>
      <div class="card"><table class="lint"><thead><tr><th></th>${ARM_KEYS.map((k) => `<th>${esc(S.data.arms[k].short)}</th>`).join("")}</tr></thead><tbody>
        ${S.score.rows.map((r) => `<tr><td>${esc(r.name)}</td>${ARM_KEYS.map((k) => `<td><span class="mark ${cls(r.cells[k])}">${r.cells[k].join("/")}</span></td>`).join("")}</tr>`).join("")}
        <tr><td>prompt tokens per question, average</td>${ARM_KEYS.map((k) => `<td>${fmt(S.score.tokens[k])}</td>`).join("")}</tr></tbody></table></div>
      <div class="card"><b>Work out what a note is for when you save it.</b> At that moment the note and the help articles are all you need. When a question comes in, RAG has already found the article, and the notes filed under it are one exact lookup away.</div>
      ${S.summary ? `<p class="muted small">MemoryRouter calls this run, billed to your MemoryLake balance: ${Object.entries(S.summary.tokens).map(([m, t]) => `${t.calls} on ${esc(m)} (${fmt(t.prompt)} prompt + ${fmt(t.completion)} reply tokens)`).join(" · ")}.</p>` : ""}`;
  }

  function ask() {
    const ready = !!S.world && !!S.data, dis = ready ? "" : "disabled", A = S.data ? art(S.tryA) : null;
    return `<h1>Ask it yourself, four ways</h1>
      <p class="lead">Pick a help article, as your RAG pipeline would, and ask about it in your own words.</p>
      <div class="card"><form class="ask-form" id="ask-form"><select id="ask-a" aria-label="Help article" ${dis}>${(S.data?.articles || []).map((a) => `<option value="${a.id}" ${a.id === S.tryA ? "selected" : ""}>${esc(a.title)}</option>`).join("")}</select>
        <input id="ask-n" value="${esc(S.tryQ || A?.questions[0])}" maxlength="300" aria-label="Question" style="flex:2" ${dis}><button class="btn primary" ${dis}>Ask</button></form>
        ${A ? `<p class="muted small">${code(A.text)}</p>` : ""}
        <div class="chat" id="try-log" style="margin-top:14px">${S.tries.map((x) => `<div class="msg user"><span class="who">Rosa asks · ${esc(x.title)}</span>${esc(x.ask)}</div><div class="factline">${x.note ? `The note that decides it: ${esc(x.note)}` : "No note decides this one."}</div>
          ${x.rows.map((r) => `<div class="msg bot ${r.ok ? "" : "wrong"}"><span class="who">${esc(letter(r.arm))} ${mark(r)}</span>${code(r.reply)}</div>`).join("")}`).join("")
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
    const r = await api("/api/ask", { article: S.tryA, question });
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
  function resetView() { S.notes = null; S.filing = null; S.answers = {}; S.evidence = null; S.score = null; S.unavailable = null; S.summary = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete everything the demo created: two projects, their facts and the boundary?")) return;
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
    else if (k === "filing") S.filing = d;
    else if (k === "answers") S.answers[d.article.id] = d.rows;
    else if (k === "evidence") S.evidence = d;
    else if (k === "score") S.score = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the projects, facts and boundary are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Ask in your own words, four ways, live.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "notes", "filing", "answers", "evidence", "score", "summary", "router_unavailable", "done", "error"];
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

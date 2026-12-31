/* Research figure memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "four projects, four boundaries", view: "setup" },
    { n: 3, title: "What the team keeps", sub: "one bar missing in each figure", view: "memory" },
    { n: 4, title: "Figures in the index", sub: "what is kept from a picture", view: "index" },
    { n: 5, title: "As published", sub: "a hole where the bar would be", view: "published" },
    { n: 6, title: "Gap marked", sub: "“no data” printed in the hole", view: "marked" },
    { n: 7, title: "One row per bar", sub: "name, wave and value together", view: "rows" },
    { n: 8, title: "Figure + CSV", sub: "the data behind it too", view: "with-data" },
    { n: 9, title: "Scoreboard", sub: "all calls this run", view: "score" },
  ];
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, memory: null, index: null, asked: [], tallies: {}, summary: null, unavailable: null,
    lookups: [], pick: "A", termCount: 0, lastEvent: 0, caughtUp: false,
  };
  const ARMS = ["published", "marked", "rows", "with-data"];
  const armLabel = (a) => S.data?.arms?.[a]?.label || a;
  const armShort = (a) => S.data?.arms?.[a]?.short || a;
  const MARK = { wrong: ["✗", "bad"], partial: ["◐", "bad"], right: ["✓", "ok"], none: ["·", ""] };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "figure" ? "active" : ""}" data-view="figure"><span class="n">#</span><span class="t">Figure<small>either one, any time</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, setup, memory, index, published: () => arm("published"), marked: () => arm("marked"), rows: () => arm("rows"), "with-data": () => arm("with-data"), score, figure }[S.view];
    $("#stage").innerHTML = r ? r() : ""; bindStage();
  }
  const empty = (h) => `<h1>${h}</h1><div class="empty">Run the demo first.</div>`;
  const waiting = (h) => `<h1>${h}</h1><div class="empty"><span class="pill busy"><span class="spinner"></span> working…</span></div>`;
  const unavailable = () => S.unavailable ? `<div class="card"><span class="pill err">MemoryRouter unavailable</span><p class="muted small">${esc(S.unavailable)}</p></div>` : "";
  const running = () => S.st.status === "running";
  const mark = (v) => { const m = MARK[v] || ["–", ""]; return `<span class="mark ${m[1]}">${m[0]}</span>`; };
  const entry = (e) => `<span class="${e.file.endsWith(".png") ? (e.found.length ? "" : "bad") : ""}">${esc(e.short)} — ${e.found.length}/${e.total} values${e.found.length ? ` (${esc(e.found.join(", "))})` : ""}</span>`;
  const armLine = (t) => t ? `${t.right}/${t.answers} right · ${t.wrong} wrong · ${t.partial} incomplete · ${t.none} no figure` : "";
  const chkLine = (t) => t ? `checker: every value of the asked figure was attached ${t.checks.whole}/${t.checks.readable}${t.checks.declined ? ` (${t.checks.declined} declined to copy)` : ""}` : "";
  const figCard = (v) => `<div class="card ${v.layout === "together" ? "" : "warnc"}"><h3 style="margin-top:0">Figure ${esc(v.fig)} · ${esc(v.kind)} <span class="pill ${v.found.length === v.total ? "ok" : "err"}">${v.found.length} of ${v.total} values</span></h3>
      <img class="chartimg" src="/data/${esc(v.file)}" alt="figure ${esc(v.fig)}, ${esc(v.kind)}">
      ${(v.texts || []).map((t) => `<p class="small mono figtext">${esc(t)}</p>`).join("")}
      <p class="small ${v.layout === "together" ? "" : "bad"}"><b>kept as:</b> ${esc(S.data?.layouts?.[v.layout] || v.layout)}</p>
      <p class="small ${v.mark ? "" : "bad"}">${v.mark ? `the text says “${esc(v.mark)}”` : "the list shows no empty place"}</p></div>`;
  const gapOf = (f) => { for (const [n, vals] of Object.entries(f.values)) { const s = vals.indexOf(null); if (s >= 0) return f.series.length > 1 ? `${n}, ${f.series[s]}` : n; } return ""; };

  function connect() {
    const st = S.st;
    const form = st.connected ? `
      <div class="card"><div class="row spread"><h2 style="margin:0">Connected</h2><span class="pill ok">● live</span></div>
        <dl class="kv" style="margin-top:12px"><dt>Team</dt><dd>${esc(st.team?.name)} <span class="muted">(${esc(st.team?.role)})</span></dd>
          <dt>Workspace</dt><dd>${esc(st.workspace?.name)} <span class="mono muted">${esc(st.workspace?.id)}</span></dd>
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.project?.published)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 5 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-rfm")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>One bar is missing. The numbers after it move over.</h1>
      <p class="lead">The Fernhill Institute (fictional) keeps two heat-pump survey figures in MemoryLake, the value printed on every bar, and asks a research assistant that runs on
      MemoryRouter: every question is an ordinary model call with <code>--boundary</code> added. One bar is missing in each figure: a barrier not asked about in Wave 1, a region with too few answers.
      An image is indexed as a sentence or two plus the text printed on it, in one flat list, and a hole is not text. This demo asks six questions through four boundaries — the figures as published,
      with the empty place marked, as one row per bar, and with the data behind them — and grades every answer against the survey data. It drives the <code>memorylake</code> CLI and MemoryRouter for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> — <code>memorylake router</code> is new in that release.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 96 calls per run (gpt-4o-mini answers, claude-haiku-4-5 checker).</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/ai-memory-for-research-teams" target="_blank" rel="noopener">memorylake.ai › AI memory for research teams</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  function setup() {
    const w = S.world;
    return `<h1>Four projects, four boundaries</h1>
      <p class="lead">The same two figures, kept four ways, one project each, one boundary over each. The assistant never assembles memory itself; MemoryRouter picks what to
      attach, call by call.</p>
      <div class="grid2"><div class="card"><dl class="kv">${ARMS.map((a) => `<dt>${esc(armLabel(a))}</dt><dd class="mono small">${esc(w?.project?.[a] || "pending")}<br><b>${esc(w?.boundary?.[a] || "pending")}</b></dd>`).join("")}</dl></div>
        <div class="card"><h3 style="margin-top:0">The team's questions</h3>
          ${(S.data?.questions || []).map((q) => `<p class="small"><b>${esc(q.id)}</b> ${esc(q.say)}</p>`).join("")}</div></div>`;
  }

  function memory() {
    if (!S.memory) return running() ? waiting("What the team keeps") : empty("What the team keeps");
    const d = S.data || {}, figs = d.figures || [];
    return `<h1>Two survey figures, one bar missing in each</h1>
      <p class="lead">Project “${esc(armShort("published"))}” holds the figures the way they were published. “${esc(armShort("marked"))}” holds the same figures with a word printed in the empty place,
      “${esc(armShort("rows"))}” the same data redrawn with name, wave and value in one label, “${esc(armShort("with-data"))}” the published figures plus their CSV.
      All go through <code>lib upload</code> + <code>proj doc import --wait</code>.</p>
      <div class="grid2">${figs.map((f) => `<div class="card"><h3 style="margin-top:0">Figure ${esc(f.id)}</h3><img class="chartimg" src="/data/${esc(f.file)}.png" alt="figure ${esc(f.id)} as published">
        <p class="small bad">no bar for ${esc(gapOf(f))}: ${esc(f.gap.why)}</p>
        <p class="small muted">gap marked “${esc(f.gap.mark)}”:</p><img class="chartimg" src="/data/${esc(f.file)}-marked.png" alt="gap marked">
        <p class="small muted">one row per bar:</p><img class="chartimg" src="/data/${esc(f.file)}-rows.png" alt="one row per bar">
        <p class="small muted">the CSV:</p><pre class="mono small wrap">${esc((S.memory.csv?.[f.id] || []).join("\n"))}</pre></div>`).join("")}</div>`;
  }

  function index() {
    const h = "The figures in the index — what MemoryLake keeps from a picture";
    if (!S.index) return running() ? waiting(h) : empty(h);
    const c = S.index.figures || [], per = S.index.per || {};
    return `<h1>${h}</h1>
      <p class="lead"><code>search --types document</code> returns, for each figure, everything the index holds: a sentence or two about it, then the text printed on it as one flat list. This is
      what MemoryRouter attaches for a figure. Printed values in it, and how the list keeps them:
      ${Object.keys(per).map((a) => `<b>${esc(armShort(a))}</b> ${per[a].found} of ${per[a].total} (${esc(per[a].layouts.join("; "))})`).join(" · ")}.</p>
      <div class="grid2">${c.map(figCard).join("")}</div>`;
  }

  function arm(name) {
    const h = `Ask through MemoryRouter — ${armLabel(name)}`;
    const rows = S.asked.filter((r) => r.arm === name);
    if (!rows.length) return unavailable() || (running() ? waiting(h) : empty(h));
    const t = S.tallies[name];
    const order = { wrong: 0, partial: 1, none: 2, right: 3 };
    return `<h1>${h}${t ? ` — ${t.right}/${t.answers} right` : ""}</h1>
      <p class="lead">Each question is answered ${S.data?.runs || 3}× by ${esc(S.data?.model)}; a checker call (${esc(S.data?.check_model)}) copies out what it was given, so you can see
      which files MemoryRouter attached and how many of the figure's values their text held. ✓ right · ✗ wrong · ◐ incomplete · · no figure.</p>
      ${rows.map((r) => {
        const pick = [...r.answers].sort((a, b) => order[a.verdict] - order[b.verdict])[0];
        return `<div class="card"><h3 style="margin-top:0">${esc(r.q)} <span class="small muted">${esc(r.say)}</span></h3>
          <div class="small">survey data: <b>${esc(r.truth)}</b></div>
          <div class="small">checker: ${r.entries?.length ? r.entries.map(entry).join(" · ") : `<code>${esc(r.attached || "—")}</code>`}</div>
          <div class="row" style="margin-top:6px"><span>answers</span> ${r.answers.map((a) => mark(a.verdict)).join(" ")}</div>
          ${pick ? `<div class="chat"><div class="msg bot ${["wrong", "partial"].includes(pick.verdict) ? "wrong" : ""}"><span class="who">answer ${mark(pick.verdict)}</span>${esc(pick.reply)}</div></div>${pick.bad?.length ? `<p class="small bad">what is wrong: ${esc(pick.bad.join("; "))}${pick.why?.length ? ` (${esc(pick.why.join(", "))})` : ""}</p>` : ""}` : ""}</div>`;
      }).join("")}
      ${t ? `<div class="card hl small">${armLine(t)}${t.layouts ? `<br>${esc(t.layouts)}` : ""}<br>${chkLine(t)}</div>` : ""}`;
  }

  function score() {
    const h = "Scoreboard";
    if (!S.summary) return running() ? waiting(h) : empty(h);
    const t = S.summary.tallies || {};
    return `<h1>${h}</h1>
      <div class="card"><table class="lint plain"><thead><tr><th>boundary</th><th>right</th><th>wrong</th><th>incomplete</th><th>no figure</th><th>asked figure attached with every value</th></tr></thead><tbody>
        ${ARMS.filter((k) => t[k]).map((k) => `<tr><td><b>${esc(armLabel(k))}</b></td><td>${t[k].right}/${t[k].answers}</td><td>${t[k].wrong}${t[k].wrong ? `<br><span class="small muted">${Object.entries(S.summary.why || {}).filter(([w]) => t[k][w]).map(([w, x]) => `${t[k][w]} with ${esc(x)}`).join("<br>")}</span>` : ""}</td><td>${t[k].partial}</td><td>${t[k].none}</td><td>${t[k].checks.whole}/${t[k].checks.readable}</td></tr>`).join("")}
      </tbody></table></div>
      ${(S.summary.instead || []).length ? `<div class="card"><h3 style="margin-top:0">What the assistant said instead of the right answer</h3><pre class="mono small wrap">${esc(S.summary.instead.map((x) => x.trim()).join("\n"))}</pre></div>` : ""}
      <p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} prompt + ${fmt(S.summary.tokens.completion)} reply tokens, billed to your MemoryLake balance.
      What MemoryRouter attaches, and how the index lists a figure, vary from run to run; the README reports totals over all runs.</p>`;
  }

  function figure() {
    const ready = !!S.world, figs = S.data?.figures || [];
    const last = S.lookups[S.lookups.length - 1];
    return `<h1>Figure</h1>
      <p class="lead">Either figure as the index holds it — as published, gap marked, one row per bar — next to the survey data. Read-only: searches, no model call.</p>
      <div class="card"><div class="row">${figs.map((f) => `<button class="chip ${S.pick === f.id ? "on" : ""}" data-pick="${esc(f.id)}">Figure ${esc(f.id)}</button>`).join(" ")}</div>
        <div class="row" style="margin-top:10px"><button class="btn primary" data-act="figure" ${ready && !running() ? "" : "disabled"}>Look up</button>${ready ? "" : '<span class="muted small">Run the demo first.</span>'}</div></div>
        ${last ? `<div class="card"><h3 style="margin-top:0">Figure ${esc(last.fig)} — the survey data</h3><p class="small mono">${last.values.map(([n, v]) => `${esc(n)} ${esc(v)}`).join(" · ")}</p></div>
          <div class="grid2">${(last.figures || []).map(figCard).join("")}</div>` : ""}`;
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
    st.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("click", () => { S.pick = b.dataset.pick; renderStage(); }));
    st.querySelector('[data-act="figure"]')?.addEventListener("click", async (e) => {
      e.target.disabled = true; e.target.textContent = "Looking up…";
      const r = await api("/api/figure", { figure: S.pick });
      if (r) S.lookups.push(r);
      if (S.view === "figure") renderStage();
    });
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
  function resetView() { S.memory = null; S.index = null; S.asked = []; S.tallies = {}; S.summary = null; S.unavailable = null; }
  async function runDemo() {
    banner(""); resetView(); S.stepStatus = { 1: "done" };
    S.follow = true; const r = await api("/api/run", {}); if (r) { S.st = r; setConn(); }
  }
  $("#btn-run").addEventListener("click", () => runDemo());
  $("#btn-cleanup").addEventListener("click", async () => {
    if (!confirm("Delete the demo's boundaries, the four projects and the 8 files?")) return;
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
    else if (k === "index") S.index = d;
    else if (k === "asked") S.asked.push(d);
    else if (k === "tally") S.tallies[d.arm] = d;
    else if (k === "summary") S.summary = d;
    else if (k === "router_unavailable") S.unavailable = d.reason;
    else if (k === "done") {
      finishRunning("done"); term("dim", `── ${d.job} finished`); S.st.status = "done"; setConn();
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the boundaries, the four projects and the 8 files are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Try Figure: either figure as the index holds it.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "memory", "index", "asked", "tally", "summary", "router_unavailable", "run", "done", "error"];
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
    show(state.status === "running" ? S.view : S.summary ? "score" : "connect");
    subscribe();
  })();
})();

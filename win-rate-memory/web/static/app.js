/* Win rate memory — web companion. Vanilla JS, a view over the demo's event stream. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n || 0).toLocaleString("en-US");

  const STEPS = [
    { n: 1, title: "Connect", sub: "API key, team, workspace", view: "connect" },
    { n: 2, title: "Set up", sub: "three projects, three boundaries", view: "setup" },
    { n: 3, title: "The CI pack", sub: "six win-rate charts", view: "memory" },
    { n: 4, title: "Charts in the index", sub: "whose numbers are they?", view: "index" },
    { n: 5, title: "As exported", sub: "ci-pack-p1.pdf …", view: "exported" },
    { n: 6, title: "Named files", sub: "halvard-win-rate-2026.pdf …", view: "named" },
    { n: 7, title: "Titled charts", sub: "title drawn in the chart", view: "titled" },
    { n: 8, title: "Scoreboard", sub: "all calls this run", view: "score" },
  ];
  const S = {
    data: null, st: { connected: false, status: "idle" }, view: "connect", follow: true, stepStatus: {},
    world: null, memory: null, index: null, asked: [], tallies: {}, summary: null, unavailable: null,
    lookups: [], pick: "2", termCount: 0, lastEvent: 0, caughtUp: false,
  };
  const ARMS = ["exported", "named", "titled"];
  const armLabel = (a) => S.data?.arms?.[a]?.label || a;
  const armShort = (a) => S.data?.arms?.[a]?.short || a;
  const MARK = { wrong: ["✗", "bad"], partial: ["◐", "bad"], right: ["✓", "ok"], none: ["·", ""] };

  function renderSteps() {
    const el = $("#steps");
    el.innerHTML = STEPS.map((s) => `<button class="step ${S.view === s.view ? "active" : ""} ${S.stepStatus[s.n] || ""}" data-view="${s.view}">
        <span class="n">${S.stepStatus[s.n] === "done" ? "✓" : s.n}</span><span class="t">${s.title}<small>${s.sub}</small></span></button>`).join("")
      + `<button class="step tool ${S.view === "figure" ? "active" : ""}" data-view="figure"><span class="n">#</span><span class="t">Page<small>one chart, all three projects</small></span></button>`;
    el.querySelectorAll(".step").forEach((b) => b.addEventListener("click", () => { S.follow = false; show(b.dataset.view); }));
  }
  function show(view) { S.view = view; renderSteps(); renderStage(); }
  function renderStage() {
    const r = { connect, setup, memory, index, exported: () => arm("exported"), named: () => arm("named"), titled: () => arm("titled"), score, figure: figureTool }[S.view];
    $("#stage").innerHTML = r ? r() : ""; bindStage();
  }
  const empty = (h) => `<h1>${h}</h1><div class="empty">Run the demo first.</div>`;
  const waiting = (h) => `<h1>${h}</h1><div class="empty"><span class="pill busy"><span class="spinner"></span> working…</span></div>`;
  const unavailable = () => S.unavailable ? `<div class="card"><span class="pill err">MemoryRouter unavailable</span><p class="muted small">${esc(S.unavailable)}</p></div>` : "";
  const running = () => S.st.status === "running";
  const mark = (v) => { const m = MARK[v] || ["–", ""]; return `<span class="mark ${m[1]}">${m[0]}</span>`; };
  const says = (e) => e.misread?.length ? false : e.text_says || e.label_says;
  const entry = (e) => `<span class="${says(e) ? "" : "bad"}">${esc(e.line)}</span>`;
  const armLine = (t) => t ? `${t.right}/${t.answers} right · ${t.wrong} wrong · ${t.partial} incomplete · ${t.none} no figure` : "";
  const chkLine = (t) => t ? `checker: needed pages attached ${t.checks.attached}/${t.checks.need}, the entry says whose numbers they are ${t.checks.says}/${t.checks.attached} (${t.checks.text_says} in its text)${t.checks.declined ? ` · ${t.checks.declined} wrote NONE` : ""}` : "";
  const pageCard = (v) => `<div class="card ${v.kept ? "" : "warnc"}"><h3 style="margin-top:0">page ${esc(v.page)} · ${esc(v.rival)} ${esc(v.year)} <span class="pill ${v.kept ? "ok" : "err"}">${v.kept ? "says whose" : "says nothing about whose"}</span></h3>
      <div class="mono small muted">${esc(armShort(v.arm))}: ${esc(v.name.replace((S.data?.prefix || "mlu-wrm") + "-", ""))}</div>
      ${v.figure_items ? `<p class="small"><b>chart item, text read off it</b></p><pre class="mono small wrap figtext">${esc((v.figure_text || "(empty)").split(/\n+/).join(" ⏎ "))}</pre>` : `<p class="small bad">no chart item</p>`}
      ${v.figure_summary ? `<p class="small"><b>chart item, summary</b> ${esc(v.figure_summary)}</p>` : ""}
      ${v.title_in_paragraph && !v.kept ? `<p class="small"><b>paragraph</b> ${esc((v.paragraphs || []).join(" / "))}</p>` : ""}
      <p class="small ${v.kept ? "" : "bad"}">${v.kept ? "✓" : "✗"} ${esc(v.state)} · ${v.found} of ${v.total} values in the chart item</p></div>`;
  const series = (p) => (S.data?.months || []).map((m, k) => `${m} ${Number(p.values[k]).toFixed(1)}`).join("  ");

  function connect() {
    const st = S.st;
    const form = st.connected ? `
      <div class="card"><div class="row spread"><h2 style="margin:0">Connected</h2><span class="pill ok">● live</span></div>
        <dl class="kv" style="margin-top:12px"><dt>Team</dt><dd>${esc(st.team?.name)} <span class="muted">(${esc(st.team?.role)})</span></dd>
          <dt>Workspace</dt><dd>${esc(st.workspace?.name)} <span class="mono muted">${esc(st.workspace?.id)}</span></dd>
          <dt>Memory</dt><dd>${S.world ? `<span class="mono">${esc(S.world.project?.named)}</span>` : '<span class="muted">not created yet</span>'}</dd></dl>
        <div class="row" style="margin-top:16px"><button class="btn primary" data-act="run" ${running() ? "disabled" : ""}>${S.world ? "Run again" : "Run the demo"}</button>
          <span class="muted small">about 5 minutes · everything it creates is prefixed <code>${esc(S.data?.prefix || "mlu-wrm")}-</code></span></div></div>` : `
      <form class="card" id="connect-form">
        <label for="api-key">MemoryLake API key</label>
        <div class="field"><input id="api-key" type="password" placeholder="sk-…" autocomplete="off" required><button type="button" class="eye" data-act="eye">show</button></div>
        <label for="base-url">Endpoint</label>
        <select id="base-url"><option value="https://app.memorylake.ai/openapi/memorylake">Global · app.memorylake.ai</option><option value="https://app.memorylake.cn/openapi/memorylake">China · app.memorylake.cn</option></select>
        <label for="workspace">Workspace id <span class="faint">(optional)</span></label><input id="workspace" placeholder="ws-…">
        <div class="row" style="margin-top:16px"><button class="btn primary" type="submit" id="btn-connect">Connect</button>
          <span class="muted small">The key stays in this local process and in <code>.memorylake-demo/</code>.</span></div></form>`;
    return `<h1>Every number on the chart is in memory. Nothing says whose they are.</h1>
      <p class="lead">The sales team at Lumen Fieldworks (fictional) keeps its competitive-intelligence pack in shared memory, so a rep's assistant can answer from it. The pack is six
      charts exported from slides — one rival, one year, every point labelled. On the slide the title is a text box above the chart, and the export leaves it behind. The assistant
      runs on MemoryRouter: every question is an ordinary model call with <code>--boundary</code> added. This demo stores the charts three ways — as exported
      (<code>ci-pack-p2.pdf</code>), the same files named for rival, metric and year (<code>halvard-win-rate-2026.pdf</code>), and with the title drawn inside the chart — shows what
      the index read off each one, and asks six questions through each boundary. It drives the <code>memorylake</code> CLI and MemoryRouter for real.</p>
      <div class="connect">${form}
        <div class="card"><h2 style="margin-top:0">Before you start</h2><ol class="steps-list">
          <li><b>Get an API key.</b> Sign up at <a href="https://app.memorylake.ai" target="_blank" rel="noopener">app.memorylake.ai</a>, open <b>API Keys</b>, create one.</li>
          <li><b>CLI v20261015 or later</b> — <code>memorylake router</code> is new in that release.</li>
          <li><b>Router calls are billed</b> to your MemoryLake balance: 72 calls per run (gpt-4o-mini answers, claude-haiku-4-5 checker).</li></ol>
          <p class="muted small" style="margin-bottom:0">Use case page: <a href="https://www.memorylake.ai/en/usecase/ai-memory-for-competitive-intelligence" target="_blank" rel="noopener">memorylake.ai › AI memory for competitive intelligence</a>
          · Source: <a href="https://github.com/memorylake-ai/memorylake-usecases" target="_blank" rel="noopener">memorylake-usecases</a></p></div></div>`;
  }

  function setup() {
    const w = S.world;
    return `<h1>Three projects, three boundaries</h1>
      <p class="lead">The six charts as exported, the same six files under names that say whose they are, and the six charts with their titles drawn in: one project each, one boundary over each. The assistant never assembles memory itself;
      MemoryRouter picks what to attach, call by call.</p>
      <div class="grid2"><div class="card"><dl class="kv">${ARMS.map((a) => `<dt>${esc(armLabel(a))}</dt><dd class="mono small">${esc(w?.project?.[a] || "pending")}<br><b>${esc(w?.boundary?.[a] || "pending")}</b></dd>`).join("")}</dl></div>
        <div class="card"><h3 style="margin-top:0">The rep's questions</h3>
          ${(S.data?.questions || []).map((q) => `<p class="small"><b>${esc(q.id)}</b> ${esc(q.say)}</p>`).join("")}</div></div>`;
  }

  function memory() {
    if (!S.memory) return running() ? waiting("The CI pack") : empty("The CI pack");
    const d = S.data || {};
    return `<h1>${esc(d.pack)} — six charts</h1>
      <p class="lead">One chart per page: a rival's head-to-head win rate against Lumen Fieldworks, January to August of one year, every point labelled (vector PDF — every label is
      text on the page). On the slide the rival and the year are in a text box above the chart; the export (left) saves the chart without it. On the right, the same chart with its title
      drawn in. Every number is different, so a number in an answer points at exactly one page and month.</p>
      <div class="grid2 wide">${(d.pages || []).map((p) => `<div class="card"><h3 style="margin-top:0">page ${esc(p.id)} · ${esc(p.rival)} ${esc(p.year)}</h3>
        <div class="pair"><img class="chartimg" src="/data/${esc(p.file)}-untitled.png" alt="${esc(p.rival)} ${esc(p.year)}, as exported, no title"><img class="chartimg" src="/data/${esc(p.file)}.png" alt="${esc(p.rival)} ${esc(p.year)}, title drawn in"></div>
        <div class="mono small">${ARMS.map((a) => `${esc(armShort(a))}: ${esc(p.files?.[a])}`).join("<br>")}</div>
        <pre class="mono small wrap">${esc(series(p))}</pre></div>`).join("")}</div>`;
  }

  function index() {
    const h = "The charts in the index — does anything say whose numbers they are?";
    if (!S.index) return running() ? waiting(h) : empty(h);
    const v = S.index.pages || [];
    const per = S.index.per || {};
    return `<h1>${h}</h1>
      <p class="lead"><code>search --types document</code> returns, for each chart, the text read off it and a summary. A chart reaches the model as that plus its file name.
      ${ARMS.map((a) => `<b>${esc(armShort(a))}</b>: ${per[a]?.found ?? "–"} of ${per[a]?.values ?? "–"} values read, rival and year named on ${per[a]?.kept ?? "–"} of ${per[a]?.pages ?? "–"} charts`).join(" · ")}.
      Below: the charts as exported.</p>
      <div class="grid3">${v.filter((x) => x.arm === "exported").map(pageCard).join("")}</div>
      <h3>With the title drawn in</h3>
      <div class="grid3">${v.filter((x) => x.arm === "titled").map(pageCard).join("")}</div>
      <p class="small muted">The named files are the exported ones under other names, indexed separately: ${v.filter((x) => x.arm === "named").map((x) => `page ${esc(x.page)} ${x.kept ? "names its rival and year" : "still says nothing"}, ${x.found}/${x.total} values`).join(" · ")}</p>`;
  }

  function arm(name) {
    const h = `Ask through MemoryRouter — ${armShort(name)}`;
    const rows = S.asked.filter((r) => r.arm === name);
    if (!rows.length) return unavailable() || (running() ? waiting(h) : empty(h));
    const t = S.tallies[name];
    const order = { wrong: 0, partial: 1, none: 2, right: 3 };
    return `<h1>${h}${t ? ` — ${t.right}/${t.answers} right` : ""}</h1>
      <p class="lead">${esc(armLabel(name))}. Each question is answered ${S.data?.runs || 3}× by ${esc(S.data?.model)}; a checker call (${esc(S.data?.check_model)}) copies out what it
      was given: which charts MemoryRouter attached, under which label, and whether the entry says whose numbers they are. ✓ right · ✗ wrong · ◐ incomplete · · no figure.</p>
      ${rows.map((r) => {
        const pick = [...r.answers].sort((a, b) => order[a.verdict] - order[b.verdict])[0];
        return `<div class="card"><h3 style="margin-top:0">${esc(r.q)} <span class="small muted">${esc(r.say)}</span></h3>
          <div class="small">on the pages: <b>${esc(r.truth)}</b></div>
          <div class="small">checker: ${r.entries?.length ? r.entries.map(entry).join(" · ") : `<code>${esc(r.attached || "—")}</code>`}</div>
          <div class="row" style="margin-top:6px"><span>answers</span> ${r.answers.map((a) => mark(a.verdict)).join(" ")} <span class="small muted">prompt ${r.answers.map((a) => fmt(a.tokens)).join(" · ")} tokens</span></div>
          ${pick ? `<div class="chat"><div class="msg bot ${pick.verdict === "wrong" || pick.verdict === "partial" ? "wrong" : ""}"><span class="who">answer ${mark(pick.verdict)}</span>${esc(pick.reply)}</div></div>
          ${(pick.why || []).length ? `<div class="small bad">↳ ${esc(pick.why.join("; "))}</div>` : ""}` : ""}</div>`;
      }).join("")}
      ${t ? `<div class="card hl small">${armLine(t)}<br>${chkLine(t)}</div>` : ""}`;
  }

  function score() {
    const h = "Scoreboard";
    if (!S.summary) return running() ? waiting(h) : empty(h);
    const t = S.summary.tallies || {}, per = S.summary.index || {};
    return `<h1>${h}</h1>
      <div class="card"><table class="lint plain"><thead><tr><th>boundary</th><th>values in the index</th><th>chart item says whose</th><th>right</th><th>wrong</th><th>incomplete</th><th>no figure</th><th>entry says whose (checker)</th></tr></thead><tbody>
        ${ARMS.map((k) => `<tr><td><b>${esc(armShort(k))}</b><div class="small muted">${esc(armLabel(k))}</div></td><td>${per[k] ? `${per[k].found}/${per[k].values}` : "–"}</td><td>${per[k] ? `${per[k].kept}/${per[k].pages}` : "–"}</td>${t[k] ? `<td>${t[k].right}/${t[k].answers}</td><td>${t[k].wrong}</td><td>${t[k].partial}</td><td>${t[k].none}</td><td>${t[k].checks.says}/${t[k].checks.attached}</td>` : "<td>–</td><td></td><td></td><td></td><td></td>"}</tr>`).join("")}
      </tbody></table></div>
      ${(S.summary.instead || []).length ? `<div class="card"><h3 style="margin-top:0">What the assistant said instead of the right answer</h3><pre class="mono small wrap">${esc(S.summary.instead.map((x) => x.trim()).join("\n"))}</pre></div>` : ""}
      <p class="muted small">${S.summary.tokens.calls} MemoryRouter calls this run: ${fmt(S.summary.tokens.prompt)} prompt + ${fmt(S.summary.tokens.completion)} reply tokens, billed to your MemoryLake balance.
      What MemoryRouter attaches, can vary from run to run; the README reports totals over all runs.</p>`;
  }

  function figureTool() {
    const ready = !!S.world, pages = S.data?.pages || [];
    const last = S.lookups[S.lookups.length - 1];
    return `<h1>Page</h1>
      <p class="lead">One chart as the index holds it in all three projects, next to the numbers on the page. Read-only: searches, no model call.</p>
      <div class="card"><div class="row">${pages.map((p) => `<button class="chip ${S.pick === p.id ? "on" : ""}" data-pick="${esc(p.id)}">page ${esc(p.id)} · ${esc(p.rival)} ${esc(p.year)}</button>`).join(" ")}</div>
        <div class="row" style="margin-top:10px"><button class="btn primary" data-act="figure" ${ready && !running() ? "" : "disabled"}>Look up</button>${ready ? "" : '<span class="muted small">Run the demo first.</span>'}</div></div>
        ${last ? `<div class="card"><h3 style="margin-top:0">page ${esc(last.page)} — ${esc(last.rival)} ${esc(last.year)}</h3><pre class="mono small wrap">${esc(last.values.map((v, k) => `${S.data.months[k]} ${v.toFixed(1)}`).join("  "))}</pre>
          <div class="mono small">${ARMS.map((a) => `${esc(armShort(a))}: ${esc(last.files?.[a])}`).join(" · ")}</div></div>
          <div class="grid2">${(last.views || []).map(pageCard).join("")}</div>` : ""}`;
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
      const r = await api("/api/page", { page: S.pick });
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
    if (!confirm("Delete the demo's boundaries, the three projects and the 18 files?")) return;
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
      if (d.job === "cleanup") { S.world = null; resetView(); S.stepStatus = { 1: "done" }; if (S.caughtUp) banner("Cleanup finished — the boundaries, the three projects and the 18 files are gone from your account.", true); }
      else if (S.caughtUp) banner("Done. Try Page: one chart as the index holds it in all three projects.", true);
      if (S.caughtUp) refreshState();
    } else if (k === "error") { if (!d.job) return; finishRunning("error"); term("error", ev.text); if (S.caughtUp) banner(ev.text); S.st.status = "error"; setConn(); refreshState(); }
    if (S.caughtUp && !["cmd", "progress", "json", "text"].includes(k)) { renderSteps(); renderStage(); }
  }
  async function refreshState() { try { S.st = await (await fetch("/api/state")).json(); setConn(); } catch { /* ignore */ } }
  const KINDS = ["step", "cmd", "note", "progress", "json", "text", "connected", "world", "memory", "index", "asked", "tally", "summary", "router_unavailable", "figure", "done", "error"];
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

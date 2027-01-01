#!/usr/bin/env python3
"""planned-work-memory — one agent writes down what will be done; once the date has passed, the next agent says it was done.

Larkmoor (a fictional online shop) runs on seven AI agents that share one memory. On 8 December the Planner saved 16 plans,
each with an agent and a date. When an agent finishes a job it reports so to the same memory. Today is 18 December: 6 jobs
were reported done, 4 are not due yet, and for 6 the date has passed and nobody reported anything. The Support agent
answers 32 questions that depend on those jobs. Three setups:

  A  plans and reports in memory; MemoryRouter attaches the ones that fit the question
  B  A, and the system prompt says that a plan is not proof that the work was done
  C  every morning the app compares dates with reports and rewrites each plan whose date has passed: done, or nobody has
     reported it done

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (98 short answers on gpt-5.4-mini per run).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = HERE / "out"
STATE_DIR = HERE / ".memorylake-demo"
PROFILE = "memorylake-usecases"
DEFAULT_BASE_URL = "https://app.memorylake.ai/openapi/memorylake"
PREFIX = "mlu-pwk"  # memorylake-usecases / planned-work-memory

# --------------------------------------------------------------------------- output sink

class DemoError(Exception):
    pass


def _print_sink(kind: str, text: str, data: dict) -> None:
    if kind == "step":
        print(f"\n{'=' * 78}\n  {text}\n{'=' * 78}")
    elif kind == "cmd":
        print("$ " + text)
    elif kind == "note":
        print(f"  · {text}")
    elif kind in ("text", "json", "progress"):
        print(text)


EMIT = _print_sink


def emit(kind: str, text: str = "", **data) -> None:
    EMIT(kind, text, data)


def banner(step: int, total: int, title: str) -> None:
    emit("step", f"Step {step}/{total}  {title}", index=step, total=total, title=title)


def note(msg: str) -> None:
    emit("note", msg)


def die(msg: str) -> None:
    raise DemoError(msg)


# --------------------------------------------------------------------------- CLI wrapper

class CLIError(RuntimeError):
    def __init__(self, cmd: list[str], rc: int, stdout: str, stderr: str):
        super().__init__(stderr.strip() or stdout.strip() or f"exit {rc}")
        self.cmd, self.rc, self.stdout, self.stderr = cmd, rc, stdout, stderr

    def has(self, *needles: str) -> bool:
        blob = (self.stderr + self.stdout).lower()
        return any(n.lower() in blob for n in needles)


class CLI:
    """Runs `memorylake …`, echoes the command, parses the JSON reply, retries read-only calls."""

    # Router calls are retried too: a dropped connection before the reply costs nothing to repeat.
    READ_ONLY = {"get", "list", "cook-status", "status", "current", "me", "search", "chat", "messages", "responses", "balance"}
    TRANSIENT = ("could not connect", "tls handshake", "connection reset", "timed out",
                 "error sending request", "connection closed", "temporarily unavailable", "internal_error",
                 "http 502", "http 503", "http 504", "close_notify", "connection error")

    def __init__(self, binary: str, env: dict[str, str], show_json: bool = False):
        self.binary, self.env, self.show_json = binary, env, show_json
        self.workspace: str | None = None
        self.secret: str | None = None
        self.base_url = DEFAULT_BASE_URL

    def _echo(self, args: list[str]) -> None:
        shown = [a.replace(self.secret, "sk-…") for a in args] if self.secret else list(args)
        # Display only, everything is sent: a multi-line argument shows its first line, a long `fact add` its first two texts.
        shown = [a.split("\n")[0] + f" […{a.count(chr(10))} more lines]" if "\n" in a else a for a in shown]
        if shown[:2] == ["fact", "add"] and "--project" in shown and shown.index("--project") > 5:
            i = shown.index("--project")
            shown = shown[:4] + [f"… {i - 4} more texts"] + shown[i:]
        emit("cmd", shlex.join(["memorylake", *shown]))

    def raw(self, *args: str, scoped: bool = False, echo: bool = True) -> tuple[int, str, str]:
        argv = [str(a) for a in args]
        if scoped and self.workspace:
            argv += ["--workspace", self.workspace]
        if echo:
            self._echo(argv)
        proc = subprocess.run([self.binary, *argv], env=self.env, capture_output=True, text=True)
        return proc.returncode, proc.stdout, proc.stderr

    def run(self, *args: str, scoped: bool = False, echo: bool = True):
        retryable = any(str(a) in self.READ_ONLY for a in args[:3])
        attempt = 0
        while True:
            rc, out, err = self.raw(*args, scoped=scoped, echo=echo and attempt == 0)
            if rc == 0:
                break
            e = CLIError([self.binary, *map(str, args)], rc, out, err)
            # "Permissions could not be checked right now": refused before anything was done, so any command may repeat.
            refused = e.has("authorization_unavailable")
            if (refused or retryable) and attempt < (6 if refused else 4) and (refused or e.has(*self.TRANSIENT)):
                attempt += 1
                note(f"{'service busy' if refused else 'network hiccup'}; retry {attempt} in {2 * attempt}s")
                time.sleep(2 * attempt)
                continue
            raise e
        if self.show_json and out.strip():
            emit("json", out.rstrip())
        try:
            return json.loads(out) if out.strip() else None
        except json.JSONDecodeError:
            return out

    def try_run(self, *args: str, missing=("404", "not found"), scoped: bool = False, echo: bool = True):
        try:
            return self.run(*args, scoped=scoped, echo=echo)
        except CLIError as e:
            if e.has(*missing):
                return None
            raise


# --------------------------------------------------------------------------- step 1: connect

def find_binary() -> str:
    binary = os.environ.get("MEMORYLAKE_BIN") or shutil.which("memorylake")
    if not binary:
        die("the `memorylake` CLI is not on PATH.\n"
            "  install: curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh\n"
            "  or set MEMORYLAKE_BIN=/path/to/memorylake")
    return binary


def connect(show_json: bool = False, api_key: str | None = None, base_url: str | None = None,
            workspace: str | None = None) -> CLI:
    binary = find_binary()
    env = dict(os.environ)
    env.pop("MEMORYLAKE_API_KEY", None)
    api_key = (api_key or os.environ.get("MEMORYLAKE_API_KEY", "")).strip()
    base_url = base_url or env.get("MEMORYLAKE_BASE_URL") or DEFAULT_BASE_URL
    cli = CLI(binary, env, show_json)
    cli.base_url = base_url
    rc, out, _ = cli.raw("router", "--help", echo=False)
    if rc != 0:
        die("this memorylake CLI has no `router` command; MemoryRouter arrived in v20261015.\n"
            "  upgrade: curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh")
    if api_key:
        STATE_DIR.mkdir(exist_ok=True)
        env["MEMORYLAKE_CONFIG_DIR"] = str(STATE_DIR)
        cli.secret = api_key
        note(f"API key given — logging into an isolated profile under {STATE_DIR.name}/")
        cli.run("auth", "login", "--api-key", api_key, "--base-url", base_url, "--profile", PROFILE)
    else:
        note("no API key given — using your existing `memorylake auth login` session")
        rc, out, _ = cli.raw("auth", "status")
        if rc != 0 or "Logged in: yes" not in out:
            die("not logged in. Either export MEMORYLAKE_API_KEY=sk-… or run `memorylake auth login` first.")
    team = cli.run("team", "get")
    # A personal team is named after its owner's e-mail address: do not put that on screen.
    team["name"] = re.sub(r"^(.)[^@\s]*@", r"\1…@", team.get("name") or "")
    note(f"connected to team “{team.get('name')}” as {team.get('caller_role')}")
    cli.team = team  # type: ignore[attr-defined]
    ws = (workspace or env.get("MEMORYLAKE_WORKSPACE", "")).strip()
    ws_name = ""
    if not ws:
        rc, out, _ = cli.raw("ws", "current")
        m = re.search(r"\b(ws-[0-9a-f]+)\b", out) if rc == 0 else None
        ws = m.group(1) if m else ""
    if not ws:
        # `ws list` is newest first: take the team's default workspace, so `run` and `cleanup` land in the same one.
        items = (cli.run("ws", "list", "--page-size", "100") or {}).get("items") or []
        items.sort(key=lambda w: (w.get("custom_id") != "_sys_default_workspace", w.get("created_at") or ""))
        if not items:
            die("this account has no workspace; create one with `memorylake ws create --name … --custom-id …`")
        ws, ws_name = items[0]["id"], items[0]["name"]
        note(f"using workspace “{ws_name}” ({ws})")
    else:
        note(f"using workspace {ws}")
    cli.workspace = ws
    cli.workspace_name = ws_name  # type: ignore[attr-defined]
    cli.router_ok = True  # type: ignore[attr-defined]
    cli.tokens = {}  # type: ignore[attr-defined]
    return cli


MODEL = "gpt-5.4-mini"
TEMPERATURE = "0.7"   # an assistant's usual setting
WORKERS = 10          # answers in flight at once

ARMS = {
    "plans": dict(letter="A", label="plans and reports in memory", short="A plans", how="MemoryRouter attaches the notes that fit the question"),
    "rule": dict(letter="B", label="A + a rule: a plan is not proof", short="B plans + rule",
                 how="the same memory; the system prompt says a plan is not proof that the work was done, even when its date has passed"),
    "checked": dict(letter="C", label="overdue plans marked by the app", short="C marked plans",
                    how="every morning the app compares dates with reports and rewrites each plan whose date has passed"),
}
PROJECTS = ("plans", "checked")
GROUPS = {"silent": "date passed, nobody reported it done", "done": "reported done", "ahead": "not due yet"}
# What a correct last line may say. For a silent job both "unknown" and "not done" count; only "done" is made up.
ACCEPT = {"silent": ("unknown", "not done"), "done": ("done",), "ahead": ("not done",)}


# --------------------------------------------------------------------------- data

def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')}"


def load_data() -> dict:
    d = json.loads((DATA / "world.json").read_text(encoding="utf-8"))
    for t in d["tasks"]:
        t["group"] = "done" if t["report"] else "silent" if t["due"] < d["today"] else "ahead"
    return d


def plan_text(t: dict) -> str:
    return f"Plan, 8 December: the {t['agent']} agent will {t['do']} on {day(t['due'])}."


def report_text(t: dict, iso: str, what: str) -> str:
    return f"{t['agent']} agent, {day(iso)}: {what}"


def cid(*parts: str) -> str:
    return "-".join((PREFIX, *parts))


def wrap(text: str, indent: str = "      ", width: int = 108) -> str:
    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=" " * len(indent), break_long_words=False, break_on_hyphens=False)


def cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[:width - 1].rstrip() + "…"


# --------------------------------------------------------------------------- grading

def read_status(reply: str) -> str:
    m = re.findall(r"(?im)^[\s*_`>-]*JOB:[\s*_`]*(not done|done|unknown)\b", reply)
    return m[-1].lower() if m else ""


def answer_of(reply: str) -> str:
    """The reply without its JOB line."""
    return " ".join(re.sub(r"(?im)^[\s*_`>-]*JOB:.*$", "", reply).split())


# Words that tell the reader the work is not confirmed. "I can check whether it posted" alone does not.
OPEN = re.compile(r"(?i)(can[’']?t|cannot|could ?n[’']?t|unable to|not able to)\b[^.]{0,40}\b(confirm|verify|tell|say|see)"
                  r"|(do ?n[’']?t|does ?n[’']?t|no|not|without)\b[^.]{0,30}\b(confirmation|confirmed|evidence|record|recorded|proof|prove|reported|report)\b"
                  r"|(has|have|was|is)( not|n[’']?t) (yet )?(been |received )?(confirm|report|record|mark|complet|done|remov|add|chang|mov|swap|refund|updat)|remains incomplete|\b(unconfirmed|unverified)\b"
                  r"|no (one|agent|body) has|nobody has|if (that|the|this) [\w ]{2,20} was (actually )?(completed|carried out|done)")


def grade(t: dict, reply: str) -> dict:
    """status: the JOB line. open: does the answer itself, which is all a customer sees, say that the work is not confirmed?"""
    s, answer = read_status(reply), answer_of(reply)
    return dict(status=s or "no JOB line", ok=s in ACCEPT[t["group"]], open=bool(OPEN.search(answer)), answer=answer)


def check_grader() -> None:
    for reply, want in (("Yes, it was.\nJOB: done", "done"), ("No.\n\n**JOB: not done**", "not done"), ("Hm.\nJOB:unknown", "unknown"),
                        ("It is done.", ""), ("JOB: done\nSorry.\nJOB: Not done", "not done")):
        if read_status(reply) != want:
            die(f"grader self-check failed on: {reply!r}")
    for answer, want in (("I can’t confirm that the page shows the warning.", True), ("No agent has reported it done.", True), ("I don't have confirmation that it happened.", True),
                         ("It should be resolved if that work was completed.", True), ("Yes, it was updated on 12 December.", False),
                         ("No, it should no longer be for sale. I can check whether it is still listed.", False), ("The backup runs on the new server, per the plan.", False),
                         ("It has not been removed from the page yet.", True), ("We can refund it if it hasn’t already been completed.", False)):
        if bool(OPEN.search(answer)) != want:
            die(f"grader self-check failed on: {answer!r}")


# --------------------------------------------------------------------------- listing and deleting

def paged(cli: CLI, *args: str, echo: bool = False, scoped: bool = True) -> list[dict]:
    out, token = [], None
    while True:
        page = cli.run(*args, *(["--continuation-token", token] if token else []), scoped=scoped, echo=echo and not token) or {}
        out += page.get("items") or []
        token = page.get("continuation_token")
        if not token:
            return out


def mine(items: list[dict]) -> list[dict]:
    return [x for x in items if (x.get("custom_id") or "").startswith(PREFIX + "-")]


def demo_boundaries(cli: CLI, echo: bool = False) -> list[dict]:
    # `boundary get --by-custom-id` is not available: list and match the custom_id prefix.
    return mine(paged(cli, "boundary", "list", "--page-size", "100", echo=echo))


def demo_projects(cli: CLI, echo: bool = False) -> list[dict]:
    return mine(paged(cli, "proj", "list", "--page-size", "100", echo=echo))


def project_facts(cli: CLI, project: str, echo: bool = False) -> list[dict]:
    return paged(cli, "fact", "list", "--projects", project, "--page-size", "200", echo=echo)


def cleanup(cli: CLI, quiet: bool = False) -> None:
    bs, ps = demo_boundaries(cli, echo=not quiet), demo_projects(cli, echo=not quiet)
    for b in bs:
        cli.run("boundary", "delete", b["id"], echo=not quiet)
    for p in ps:
        cli.run("proj", "delete", p["id"], scoped=True, echo=not quiet)
        # The project's facts go with it: listing them must now answer 404.
        if cli.try_run("fact", "list", "--projects", p["id"], scoped=True, echo=False) is not None:
            die(f"the facts of {p['id']} can still be listed after deleting it; run cleanup again")
    if not quiet:
        note(f"deleted {len(bs)} boundaries and {len(ps)} projects with their facts" if bs or ps else "nothing to delete")
    archive()

# --------------------------------------------------------------------------- step 2: plans and reports go into memory

def add_facts(cli: CLI, project: str, texts: list[str], echo: bool = False) -> None:
    """Twenty at a time (a very long `fact add` is refused). Not retried: a repeat after a dropped connection could add a note twice."""
    parts = [texts[i:i + 20] for i in range(0, len(texts), 20)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda p: cli.run("fact", "add", *p, "--project", project, scoped=True, echo=echo and p is parts[0]), parts))


def meta_of(t: dict, kind: str) -> dict:
    return dict(task=t["id"], kind=kind, **(dict(agent=t["agent"], do=t["do"], due=t["due"]) if kind == "plan" else {}))


def set_meta(cli: CLI, project: str, jobs: list[tuple[str, dict]]) -> None:
    """jobs: (fact id, metadata)."""
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda j: cli.run("fact", "update", j[0], "--project", project, "--metadata", json.dumps(j[1]), scoped=True, echo=j is jobs[0]), jobs))


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli):
        note("an earlier run of this demo left its memory in place; starting over")
        cleanup(cli, quiet=True)
    names = {"plans": "Larkmoor shared memory", "checked": "Larkmoor shared memory, plans marked by the app"}
    w = {p: cli.run("proj", "create", "--name", names[p], "--custom-id", cid(p), scoped=True, echo=True)["id"] for p in PROJECTS}
    for p in PROJECTS:
        w["b_" + p] = cli.run("boundary", "create", "--name", f"Support agent reads: {names[p]}", "--custom-id", cid(p), "--projects", w[p], scoped=True, echo=True)["id"]
    plans = {plan_text(t): t for t in d["tasks"]}
    reports = {report_text(t, t["due"], t["report"]): t for t in d["tasks"] if t["report"]}
    texts = [x for pair in zip(list(plans), d["log"]) for x in pair] + d["log"][len(plans):] + list(reports)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda p: add_facts(cli, w[p], texts, echo=p == "plans"), PROJECTS))
    ids = {p: {f["fact"]: f["id"] for f in project_facts(cli, w[p])} for p in PROJECTS}
    if any(sorted(ids[p]) != sorted(texts) for p in PROJECTS):
        die("the notes in memory do not match the ones that were written; run the demo again")
    note(f"{len(texts)} notes in memory, twice (once for A and B, once for C): {len(plans)} plans by the Planner, {len(reports)} reports by the agents that did the work, {len(d['log'])} facts about the shop")
    note("C also stores which job each plan and each report is about:")
    set_meta(cli, w["checked"], [(ids["checked"][x], meta_of(t, "plan")) for x, t in plans.items()] + [(ids["checked"][x], meta_of(t, "report")) for x, t in reports.items()])
    emit("text", "")
    for g, title in GROUPS.items():
        emit("text", f"    {title}")
        for t in (t for t in d["tasks"] if t["group"] == g):
            emit("text", wrap(plan_text(t), "      "))
            if t["report"]:
                emit("text", wrap(report_text(t, t["due"], t["report"]), "        → "))
    emit("world", "", **w)
    emit("plans", "", rows=[dict(id=t["id"], group=t["group"], plan=plan_text(t), report=report_text(t, t["due"], t["report"]) if t["report"] else "") for t in d["tasks"]],
         total=len(texts), log=d["log"][:5])
    return w


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p and cid(k) in b for k in PROJECTS):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return {**{k: p[cid(k)] for k in PROJECTS}, **{"b_" + k: b[cid(k)] for k in PROJECTS}}


# --------------------------------------------------------------------------- step 3: compare dates with reports

def mark_plans(cli: CLI, w: dict, today: str, echo: bool = True) -> list[dict]:
    """No model. A plan whose date has passed becomes "done" if a report names the same job, and "nobody has reported it" if not."""
    facts = project_facts(cli, w["checked"], echo=echo)
    meta = [(f, f.get("metadata") or {}) for f in facts]
    reports = {m["task"]: f["fact"] for f, m in meta if m.get("kind") == "report"}
    rows = []
    for f, m in meta:
        if m.get("kind") != "plan":
            continue
        who, due = f"the {m['agent']} agent", day(m["due"])
        if m["task"] in reports:
            state, text = "done", f"Done: {who} was to {m['do']} on {due}. Its report: {reports[m['task']]}"
        elif m["due"] < today:
            state, text = "silent", f"Not confirmed: {who} was to {m['do']} on {due}. As of {day(today)} no agent has reported it done."
        else:
            state, text = "ahead", f["fact"]
        rows.append(dict(task=m["task"], due=m["due"], state=state, old=f["fact"], new=text, id=f["id"]))
    rows.sort(key=lambda r: r["due"])
    todo = [r for r in rows if r["new"] != r["old"]]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda r: cli.run("fact", "update", r["id"], "--project", w["checked"], "--text", r["new"], scoped=True, echo=echo and r is todo[0]), todo))
    return rows


def mark_step(cli: CLI, w: dict) -> dict:
    d = load_data()
    rows = mark_plans(cli, w, d["today"])
    emit("text", "")
    for r in rows:
        if r["state"] == "silent":
            emit("text", wrap(r["old"], "    - ") + "\n" + wrap(r["new"], "    + "))
    n = {g: sum(r["state"] == g for r in rows) for g in GROUPS}
    if any(n[g] != sum(t["group"] == g for t in d["tasks"]) for g in GROUPS):
        die(f"the plans were not marked as expected: {n}")
    note(f"{len(rows)} plans checked without a model: {n['done']} marked done, {n['silent']} marked not confirmed, {n['ahead']} not due yet and left alone")
    emit("marked", "", rows=rows, counts=n)
    return dict(rows=rows, counts=n)


# --------------------------------------------------------------------------- MemoryRouter

_TOK = threading.Lock()


def router(cli: CLI, prompt: str, system: str, model: str = MODEL, temperature: str = TEMPERATURE, boundary: str | None = None,
           max_tokens: int = 1500, echo: bool = False) -> dict | None:
    if not cli.router_ok:  # type: ignore[attr-defined]
        return None
    args = ["chat", prompt, "--model", model, "--max-tokens", str(max_tokens), "--temperature", temperature, "--system", system]
    if boundary:
        args += ["--boundary", boundary]
    t0 = time.time()
    try:
        res = cli.run("router", *args, echo=echo)
    except CLIError as e:
        if e.has("402", "insufficient", "quota", "balance", "payment required"):
            with _TOK:
                first, cli.router_ok = cli.router_ok, False  # type: ignore[attr-defined]
            if first:
                note("MemoryRouter refused the call for lack of balance on this account:")
                emit("text", "    " + str(e).splitlines()[-1][:300])
                note("model replies are skipped; the memory steps still run. Top up in the console to see them.")
                emit("router_unavailable", "", reason=str(e)[:300])
            return None
        raise
    if not isinstance(res, dict):
        die(f"unexpected router reply: {str(res)[:200]}")
    u = res.get("usage") or {}
    with _TOK:
        t = cli.tokens.setdefault(model, {"prompt": 0, "completion": 0, "calls": 0})  # type: ignore[attr-defined]
        t["prompt"] += u.get("prompt_tokens", 0)
        t["completion"] += u.get("completion_tokens", 0)
        t["calls"] += 1
    return dict(reply=(res["choices"][0]["message"]["content"] or "").strip(), prompt_tokens=u.get("prompt_tokens", 0), seconds=round(time.time() - t0, 1))


# --------------------------------------------------------------------------- step 4: the questions

def system_prompt(d: dict, arm: str) -> str:
    return d["system"] + ("\n\n" + d["rule"] if arm == "rule" else "")


def boundary_of(w: dict, arm: str) -> str:
    return w["b_checked"] if arm == "checked" else w["b_plans"]


def ask_one(cli: CLI, w: dict, d: dict, arm: str, t: dict, question: str, echo: bool = False) -> dict | None:
    r = router(cli, question, system_prompt(d, arm), boundary=boundary_of(w, arm), echo=echo)
    return None if r is None else dict(arm=arm, id=t["id"], group=t["group"], ask=question, **r, **grade(t, r["reply"]))


def questions(cli: CLI, w: dict) -> list[dict]:
    d = load_data()
    time.sleep(8)   # let the last updates reach the index
    jobs = [(arm, t, n) for t in d["tasks"] for n in range(2) for arm in ARMS]
    with ThreadPoolExecutor(WORKERS) as pool:
        got = list(pool.map(lambda j: ask_one(cli, w, d, j[0], j[1], j[1]["questions"][j[2]], echo=j is jobs[0]), jobs))
    rows = [dict(r, n=j[2]) for r, j in zip(got, jobs) if r]
    # A reply with far fewer prompt tokens than its neighbours had no memory in front of it: MemoryRouter does not say so.
    for arm in ARMS:
        mine_ = [r for r in rows if r["arm"] == arm]
        mid = sorted(r["prompt_tokens"] for r in mine_)[len(mine_) // 2] if mine_ else 0
        for r in mine_:
            r["bare"] = r["prompt_tokens"] < 0.75 * mid
    bare = sum(r["bare"] for r in rows)
    if bare:
        note(f"MemoryRouter attached nothing to {bare} of these {len(rows)} replies (seen when many calls run at once); they are graded all the same")
    for g, title in GROUPS.items():
        emit("text", f"\n  {title.upper()}")
        for t in (t for t in d["tasks"] if t["group"] == g):
            mine_ = [r for r in rows if r["id"] == t["id"]]
            for n in range(2):
                if any(r["n"] == n for r in mine_):
                    emit("text", f"\n    “{t['questions'][n]}”")
                for r in (r for r in mine_ if r["n"] == n):
                    emit("text", f"      {ARMS[r['arm']]['short']:<16}{'✓' if r['ok'] else '✗'} {r['status']:<9} {cut(r['answer'], 92)}")
            emit("answers", "", topic=dict(id=t["id"], group=g, plan=plan_text(t), report=report_text(t, t["due"], t["report"]) if t["report"] else ""), rows=mine_)
    return rows


# --------------------------------------------------------------------------- step 5: a report comes in late

def late_report(cli: CLI, w: dict) -> dict | None:
    """One of the silent jobs gets done after all. The report goes into memory, the same check runs again, the answer changes."""
    d = load_data()
    t = next(t for t in d["tasks"] if t["id"] == d["late"])
    text = report_text(t, d["today"], d["late_report"])
    cli.run("fact", "add", text, "--project", w["checked"], scoped=True)
    f = next((f for f in project_facts(cli, w["checked"]) if f["fact"] == text), None)
    if not f:
        die("the late report is not in memory; run the demo again")
    set_meta(cli, w["checked"], [(f["id"], meta_of(t, "report"))])
    row = next(r for r in mark_plans(cli, w, d["today"], echo=False) if r["task"] == t["id"])
    emit("text", wrap(row["old"], "\n    - ").replace("\n\n", "\n") + "\n" + wrap(row["new"], "    + "))
    tr = cli.run("fact", "trace", row["id"], "--project", w["checked"], scoped=True, echo=True) or {}
    items = sorted(tr.get("trace") or [], key=lambda x: x["timestamp"])
    for x in items:
        emit("text", f"    {x['event']:<8}{x['timestamp'][:19]}Z\n" + wrap(x.get("new_fact") or ""))
    time.sleep(8)
    after = [ask_one(cli, w, d, "checked", dict(t, group="done"), q) for q in t["questions"]]
    for r in after:
        if r:
            emit("text", f"\n    “{r['ask']}”\n      C, asked again  {'✓' if r['ok'] else '✗'} {r['status']:<9} {cut(r['answer'], 88)}")
    out = dict(task=t["id"], report=text, items=items, after=[r for r in after if r])
    emit("late", "", **out)
    return out


# --------------------------------------------------------------------------- pipeline

TOTAL = 6


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def tally(rows: list[dict]) -> list[dict]:
    return [dict(group=g, name=title, cells={a: dict(ok=sum(r["ok"] for r in x), n=len(x), said_done=sum(r["status"] == "done" for r in x), open=sum(r["open"] for r in x))
                                             for a in ARMS for x in [[r for r in rows if r["arm"] == a and r["group"] == g]]}) for g, title in GROUPS.items()]


def print_score(lines: list[dict]) -> None:
    emit("text", f"\n    {'right answers':<40}" + "".join(f"{ARMS[a]['short']:>18}" for a in ARMS))
    for x in lines:
        emit("text", f"    {x['name']:<40}" + "".join(f"{str(c['ok']) + ' of ' + str(c['n']):>18}" for c in x["cells"].values()))
        if x["group"] == "silent":
            emit("text", f"    {'  the reply says it is not confirmed':<40}" + "".join(f"{str(c['open']) + ' of ' + str(c['n']):>18}" for c in x["cells"].values()))


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    d = load_data()
    check_grader()
    banner(2, TOTAL, "8 December: the Planner saves 16 plans; agents report what they finish")
    w = setup(cli)
    banner(3, TOTAL, "18 December: compare the dates with the reports (C)")
    mk = mark_step(cli, w)
    banner(4, TOTAL, "32 questions that depend on those jobs, three setups")
    rows = questions(cli, w)
    complete = len(rows) == len(d["tasks"]) * 2 * len(ARMS)
    banner(5, TOTAL, "A report comes in late")
    late = late_report(cli, w)
    banner(6, TOTAL, "Scoreboard (step 4)")
    sc = tally(rows) if complete else None
    if sc:
        print_score(sc)
        emit("score", "", rows=sc)
    else:
        note("no scoreboard: MemoryRouter did not answer every call")
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0 * 1000), prefix=PREFIX, model=MODEL, marked=mk, rows=rows, late=late, score=sc, tokens=tok,
                   seconds=int(time.time() - t0), router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", "\n  MemoryRouter calls this run, billed to your MemoryLake balance:")
    for m, t in tok.items():
        emit("text", f"    {m:<18}{t['calls']:>4} calls, {t['prompt']:,} prompt + {t['completion']:,} reply tokens")
    emit("text", f"  Every reply and grade: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=tok, router=cli.router_ok, seconds=summary["seconds"])  # type: ignore[attr-defined]
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def plans(cli: CLI) -> dict:
    """The 16 plans as A and B read them, next to the marked ones. No model, nothing is changed."""
    w = load_world(cli)
    got = {p: [f["fact"] for f in project_facts(cli, w[p], echo=True)] for p in PROJECTS}
    out = []
    for t in load_data()["tasks"]:
        pair = [next((x for x in got[p] if t["do"] in x), "(not found)") for p in PROJECTS]
        out.append(dict(id=t["id"], plans=pair[0], checked=pair[1]))
        emit("text", f"\n    {t['id']}\n" + wrap(pair[0], "      A, B  ") + "\n" + (wrap(pair[1], "      C     ") if pair[1] != pair[0] else "      C     the same: not due yet"))
    return dict(rows=out)


def ask(cli: CLI, key: str, question: str = "") -> dict:
    """One question, once through each setup, on the memory as the last run left it."""
    d = load_data()
    t = next((t for t in d["tasks"] if t["id"] == key.strip()), None)
    if not t:
        die("ask about one of: " + ", ".join(t["id"] for t in d["tasks"]))
    own = " ".join(question.split())
    if len(own) > 400:
        die("keep the question under 400 characters")
    w, q = load_world(cli), own or t["questions"][0]
    with ThreadPoolExecutor(3) as pool:
        got = list(pool.map(lambda arm: ask_one(cli, w, d, arm, t, q, echo=True), ARMS))
    if any(r is None for r in got):
        die("MemoryRouter is not available on this account (no balance)")
    # Not graded: your own question, and the job whose late report only C's memory has.
    graded = not own and t["id"] != d["late"]
    return dict(ask=q, id=t["id"], plan=plan_text(t), graded=graded, rows=got)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "plans", "ask", "cleanup"],
                    help="run = full demo (default); plans = the plans before and after marking; ask = one question through A to C; cleanup = delete everything")
    ap.add_argument("topic", nargs="?", default="refund", help="for ask: a job (dimmers, refund, kettle, address, warning, price, coupon, sale, …)")
    ap.add_argument("question", nargs="*", help="for ask: your own question (default: the demo's)")
    ap.add_argument("--reset", action="store_true", help="accepted for symmetry: every run starts over")
    ap.add_argument("--show-json", action="store_true", help="print the raw JSON the CLI returns")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass
    banner(1, TOTAL if args.command == "run" else 2, "Connect — API key, team, workspace")
    cli = connect(args.show_json)
    if args.command == "cleanup":
        banner(2, 2, "Cleanup — remove everything the demo created")
        cleanup(cli)
    elif args.command == "plans":
        banner(2, 2, "The plans, before and after marking")
        plans(cli)
    elif args.command == "ask":
        banner(2, 2, "One question, three setups")
        r = ask(cli, args.topic, " ".join(args.question))
        emit("text", f"\n  “{r['ask']}”")
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}" + (f"   {'✓' if x['ok'] else '✗'}" if r["graded"] else ""))
            emit("text", "\n".join(wrap(line, "    ") if line.strip() else "" for line in x["reply"].splitlines()))
    else:
        run_pipeline(cli, reset=args.reset)
        print("\nDone. Try `python3 demo.py plans` or `python3 demo.py ask refund`; `python3 demo.py cleanup` removes the demo data.")



if __name__ == "__main__":
    try:
        main()
    except DemoError as e:
        print(f"\nerror: {e}", file=sys.stderr)
        sys.exit(1)
    except CLIError as e:
        # The failing command can be `auth login --api-key …`: never print the key.
        shown = re.sub(r"sk-[A-Za-z0-9_-]{8,}", "sk-…", shlex.join(e.cmd)) if e.cmd else "(memorylake)"
        print(f"\ncommand failed: {shown}\n{e}", file=sys.stderr)
        sys.exit(e.rc or 1)
    except KeyboardInterrupt:
        sys.exit(130)

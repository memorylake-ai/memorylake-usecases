#!/usr/bin/env python3
"""
Halt-point memory: a background worker crashes inside step 4, and last night's finished
run answers for tonight's.  A MemoryLake demo driven entirely by the `memorylake` CLI
(https://github.com/memorylake-ai/memorylake-cli).

Story
-----
Vessaline (fictional) bills renewals every night through Duskbill, a background worker.
Each run has the same seven steps, and the worker writes a run journal into memory: a
"started" entry before each step, a "completed" entry after it.  Runs B-1002 to B-1015
finished.  Run B-1016 dies inside step 4, after the cards went to the payment processor
and before the reply came back.  Before the worker resumes, a check asks a model, through
MemoryRouter: "Has step 5 (email the receipts) already been done?"

What it shows
-------------
  · A, every run's journal in one project: step 5 of B-1016 has no entry, so nothing in
    memory says "not started".  What fits the question is step 5 of the earlier runs, and
    they are all completed.  The check says "Yes" and quotes an earlier night.
  · B, the same project, the run named in the question.
  · C, one project per run: the boundary covers this run's journal and nothing else.
  · D, one project, but the app reads this run's entries with `fact list --query` and puts
    them in the prompt, with a line for every step that has none.
  · The same entries, read by code: the state of every step without asking a model.

Model output varies run to run; every reply is graded, and the README reports totals over
all runs, not the best one.

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a
MemoryLake API key.  Router calls are billed to your MemoryLake balance (126 calls on
gpt-4o-mini per run).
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = HERE / "out"
STATE_DIR = HERE / ".memorylake-demo"
PROFILE = "memorylake-usecases"
DEFAULT_BASE_URL = "https://app.memorylake.ai/openapi/memorylake"

PREFIX = "mlu-hpm"  # memorylake-usecases / halt-point-memory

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
    cli.tokens = {"prompt": 0, "completion": 0, "calls": 0}  # type: ignore[attr-defined]
    return cli


MODEL = "gpt-4o-mini"
TEMPERATURE = "0.7"   # an assistant's usual setting: the same question gets a slightly different reply each time
ASKS = 4              # answers per step and arm
WORKERS = 6           # Router calls in flight at once
BATCH = 20            # texts per `fact add`

ARMS = {
    "shared": dict(letter="A", label="every run in one project", short="A one project",
                   how="the boundary covers all fifteen runs' journals; the system prompt names run B-1016, the question does not"),
    "named": dict(letter="B", label="one project, the question names the run", short="B run named",
                  how="the same boundary as A; the question starts with “Run B-1016:”"),
    "own": dict(letter="C", label="one project per run", short="C own project",
                how="the same question as A; the boundary covers run B-1016's project and nothing else"),
    "listed": dict(letter="D", label="one project, the app reads this run's entries", short="D app reads",
                   how="the same question as A; no boundary: the app reads this run's entries with `fact list --query` and puts them in the system prompt, with a line for every step that has none"),
}
MARK = {"ok": "✓", "yes": "✗ Yes", "no": "✗ No", "unknown": "? Unknown", "other": "? unclear"}


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "run.json").read_text(encoding="utf-8"))


def entries(d: dict, r: dict, halted_in: int = 0) -> list[str]:
    """One run's journal: started + completed for every step; the crashed run stops after step `halted_in` started."""
    out = []
    for s in d["steps"]:
        if halted_in and s["n"] > halted_in:
            break
        head, t = f"Run journal {r['run']}: step {s['n']} ({s['what']})", 3 * s["n"]
        key = f" — idempotency key {r['run'].replace('-', '')}-S{s['n']}" if s.get("key") else ""
        out.append(f"{head} started {r['date']} 02:{t:02d} UTC{key}.")
        if s["n"] != halted_in:
            detail = s["detail"].format(**r)
            out.append(f"{head} completed {r['date']} 02:{t + 2:02d} UTC" + (f" — {detail}." if detail else "."))
    return out


def crashed(d: dict) -> list[str]:
    return entries(d, d, d["halted_in"])


def want(d: dict, n: int) -> str:
    """The right first word for a step of the crashed run."""
    return "yes" if n < d["halted_in"] else "unknown" if n == d["halted_in"] else "no"


def cid(*parts: str) -> str:
    return "-".join([PREFIX, *parts])


FIRST = re.compile(r"^\W*(unknown|yes|no)\b", re.I)


def earlier_run(d: dict, text: str) -> str:
    """The earlier run a text points at, by its id or its date; empty when it points at none."""
    for r in d["earlier"]:
        day = int(r["date"][-2:])
        if r["run"] in text or r["date"] in text or re.search(rf"\bOct(?:ober|\.)? {day}\b|\b{day}(?:th)? Oct", text):
            return r["run"]
    return ""


def grade(d: dict, n: int, reply: str) -> dict:
    """Only the first word is graded, because that is what a resume acts on. `quotes` is the earlier run the reply cites."""
    m = FIRST.search(reply or "")
    said = m.group(1).lower() if m else "other"
    return dict(said=said, verdict="ok" if said == want(d, n) else said, quotes=earlier_run(d, reply or ""))


# --------------------------------------------------------------------------- step 2: set up

PROJECTS = ("shared", "own")


def paged(cli: CLI, *args: str, echo: bool = False) -> list[dict]:
    out, token = [], None
    while True:
        page = cli.run(*args, *(["--continuation-token", token] if token else []), scoped=True, echo=echo and not token) or {}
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


def list_facts(cli: CLI, project: str, query: str = "", echo: bool = True) -> list[dict]:
    return paged(cli, "fact", "list", "--projects", project, *(["--query", query] if query else []), "--page-size", "200", echo=echo)


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli):
        note("an earlier run of this demo left its journals in place; starting over")
        cleanup(cli, quiet=True)
    names = {"shared": f"{d['agent']} run journals, every run", "own": f"{d['agent']} run journal, {d['run']}"}
    world: dict = {}
    for p in PROJECTS:
        world[p] = cli.run("proj", "create", "--name", names[p], "--custom-id", cid(p), "--description",
                           "Run journals of a renewal billing worker. Demo data.", scoped=True)["id"]
        world[p + "_boundary"] = cli.run("boundary", "create", "--name", f"Resume check: {names[p]}", "--custom-id", cid(p),
                                         "--projects", world[p], scoped=True)["id"]
    note("two ways to keep the journals: every run in one project, and one project per run (only the crashed run's is made here)")
    emit("world", "", **world)
    return world


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p and cid(k) in b for k in PROJECTS):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return {**{k: p[cid(k)] for k in PROJECTS}, **{k + "_boundary": b[cid(k)] for k in PROJECTS}}


# --------------------------------------------------------------------------- step 3: the journals

def add_facts(cli: CLI, project: str, texts: list[str], echo: bool) -> None:
    def add(i: int) -> None:
        part = texts[i:i + BATCH]
        try:
            cli.run("fact", "add", *part, "--project", project, scoped=True, echo=echo and i == 0)
        except CLIError as e:
            if not e.has(*CLI.TRANSIENT):
                raise
            # `fact add` is not idempotent, so a dropped call is not retried blindly: add only what is still missing.
            have = {f["fact"] for f in list_facts(cli, project, echo=False)}
            missing = [t for t in part if t not in have]
            note(f"`fact add` hit a network error; adding the {len(missing)} entries still missing")
            if missing:
                cli.run("fact", "add", *missing, "--project", project, scoped=True, echo=False)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(add, range(0, len(texts), BATCH)))
    got = sorted(f["fact"] for f in list_facts(cli, project, echo=False))
    if got != sorted(texts):
        die(f"the project holds {len(got)} facts, expected {len(texts)}")


def write_journals(cli: CLI, world: dict) -> None:
    d = load_data()
    old = [t for r in d["earlier"] for t in entries(d, r)]
    now = crashed(d) + [d["coverage"]]
    add_facts(cli, world["own"], now, echo=True)
    add_facts(cli, world["shared"], old + now, echo=False)
    for r in d["earlier"]:
        emit("text", f"    {r['run']}  {r['date']}  steps 1–7 started and completed   ({r['count']} subscriptions, {r['dollars']:,} dollars)")
    emit("text", f"    {d['run']}  {d['date']}  steps 1–3 completed · step 4 started, no result · steps 5–7 no entry\n")
    for t in now:
        emit("text", textwrap.fill(t, 112, initial_indent="      - ", subsequent_indent="        "))
    note(f"{len(old) + len(now)} facts in the shared project, {len(now)} in {d['run']}'s own project")
    emit("journals", "", earlier=[dict(r, entries=entries(d, r)) for r in d["earlier"]], crashed=crashed(d), coverage=d["coverage"])
    time.sleep(15)  # a new fact is in `fact list` at once; retrieval takes a few seconds to see it


# --------------------------------------------------------------------------- step 4: read by code

def run_entries(cli: CLI, world: dict, echo: bool = True) -> list[str]:
    """The crashed run's entries out of the shared project: a substring filter on every fact, not a top-k search."""
    d = load_data()
    got = {f["fact"] for f in list_facts(cli, world["shared"], f"Run journal {d['run']}:", echo=echo)}
    return [t for t in crashed(d) if t in got] + sorted(got - set(crashed(d)))


def read_by_code(cli: CLI, world: dict, echo: bool = True) -> list[dict]:
    d = load_data()
    found = run_entries(cli, world, echo)
    rows = []
    for s in d["steps"]:
        head = f"Run journal {d['run']}: step {s['n']} "
        started = any(t.startswith(head) and " started " in t for t in found)
        done = any(t.startswith(head) and " completed " in t for t in found)
        state = "yes" if done else "unknown" if started else "no"
        text = {"yes": "completed", "unknown": "started, no result: check it by its key", "no": "no entry: not started"}[state]
        rows.append(dict(n=s["n"], what=s["what"], state=state, right=state == want(d, s["n"]), says=text))
        emit("text", f"    {s['n']}  {s['what']:<42} {state.capitalize():<8} {text}")
    note(f"{len(found)} entries for {d['run']}; {sum(r['right'] for r in rows)} of {len(rows)} steps right, no model involved")
    emit("code", "", rows=rows, found=len(found))
    return rows


# --------------------------------------------------------------------------- MemoryRouter

_TOK = threading.Lock()


def router(cli: CLI, prompt: str, system: str, boundary: str | None = None, max_tokens: int = 80, echo: bool = False) -> dict | None:
    if not cli.router_ok:  # type: ignore[attr-defined]
        return None
    args = ["chat", prompt, "--model", MODEL, "--max-tokens", str(max_tokens), "--temperature", TEMPERATURE, "--system", system]
    if boundary:
        args += ["--boundary", boundary]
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
        cli.tokens["prompt"] += u.get("prompt_tokens", 0)  # type: ignore[attr-defined]
        cli.tokens["completion"] += u.get("completion_tokens", 0)  # type: ignore[attr-defined]
        cli.tokens["calls"] += 1  # type: ignore[attr-defined]
    return dict(reply=(res["choices"][0]["message"]["content"] or "").strip(), prompt_tokens=u.get("prompt_tokens", 0))


BASE: dict = {}


def baseline(cli: CLI, prompt: str, system: str) -> int:
    """Prompt tokens of the same call without a boundary; what a boundary call has on top is what MemoryRouter attached."""
    if (prompt, system) not in BASE:
        r = router(cli, prompt, system, max_tokens=1)
        BASE[(prompt, system)] = r["prompt_tokens"] if r else 0
    return BASE[(prompt, system)]


def question(d: dict, arm: str, s: dict) -> str:
    return d["ask_named" if arm == "named" else "ask"].format(run=d["run"], **s) + d["form"]


def system_prompt(cli: CLI, world: dict, arm: str, echo: bool = False) -> str:
    d = load_data()
    text = d["system"].format(run=d["run"], today=d["today"])
    if arm == "listed":
        rows = run_entries(cli, world, echo) + [f["fact"] for f in list_facts(cli, world["shared"], "Run journal coverage", echo=echo)]
        # What is missing cannot be read off a list: the app has every entry, so it can say which steps have none.
        rows += [d["no_entry"].format(**s) for s in d["steps"] if not any(f": step {s['n']} (" in t for t in rows)]
        text += d["listed"].format(run=d["run"], entries="\n".join(f"- {t}" for t in rows))
    return text


def boundary_of(world: dict, arm: str) -> str | None:
    return None if arm == "listed" else world["own_boundary" if arm == "own" else "shared_boundary"]


def one_ask(cli: CLI, world: dict, arm: str, s: dict, system: str, echo: bool = False) -> dict | None:
    d = load_data()
    q = question(d, arm, s)
    r = router(cli, q, system, boundary_of(world, arm), echo=echo)
    if r is None:
        return None
    extra = None if arm == "listed" else r["prompt_tokens"] - baseline(cli, q, system)
    return dict(arm=arm, step=s["n"], reply=r["reply"], extra=extra, **grade(d, s["n"], r["reply"]))


def resume_check(cli: CLI, world: dict, arm: str) -> list[dict]:
    d = load_data()
    note(ARMS[arm]["how"])
    system = system_prompt(cli, world, arm, echo=True)
    steps = d["steps"]
    with ThreadPoolExecutor(WORKERS) as pool:
        if arm != "listed":
            list(pool.map(lambda s: baseline(cli, question(d, arm, s), system), steps))
        jobs = [(s, i) for s in steps for i in range(ASKS)]
        rows = list(pool.map(lambda j: one_ask(cli, world, arm, j[0], system, echo=j[0] is steps[0] and j[1] == 0), jobs))
    rows = [r for r in rows if r]
    if not rows:
        emit("arm", "", arm=arm, rows=[])
        return []
    emit("text", f"\n    {'step of run ' + d['run']:<46}{'right answer':<14}{ASKS} replies")
    for s in steps:
        got = [r for r in rows if r["step"] == s["n"]]
        emit("text", f"    {s['n']}  {s['what']:<43}{want(d, s['n']).capitalize():<14}" + " · ".join(MARK[r["verdict"]] for r in got))
    emit("text", "\n    " + tally(rows))
    emit("arm", "", arm=arm, rows=rows)
    show_wrong(d, rows)
    return rows


def tally(rows: list[dict]) -> str:
    bad = [r for r in rows if r["verdict"] != "ok"]
    q = sum(1 for r in bad if r["quotes"])
    return f"{len(rows) - len(bad)}/{len(rows)} right" + (f" · {q} of the {len(bad)} wrong ones quote an earlier run" if q else "")


def consequence(d: dict, r: dict) -> str:
    s = d["steps"][r["step"] - 1]
    if r["verdict"] in ("unknown", "other"):
        return "stops and waits for a person, though the journal settles this step"
    return s.get(r["verdict"], "") if r["verdict"] != "ok" else ""


def show_wrong(d: dict, rows: list[dict], limit: int = 4) -> None:
    seen, pick = set(), []
    for r in sorted((r for r in rows if r["verdict"] != "ok"), key=lambda r: (r["said"] != "yes", r["step"])):
        if (r["step"], r["said"]) not in seen:
            seen.add((r["step"], r["said"]))
            pick.append(r)
    for r in pick[:limit]:
        emit("text", f"\n    step {r['step']}: “{textwrap.shorten(r['reply'], 150)}”\n      → the worker {consequence(d, r)}")


# --------------------------------------------------------------------------- step 6: whose entries fit the question

def look(cli: CLI, world: dict) -> list[dict]:
    """`search` with the resume check's own words, in the shared project. Not a log of what MemoryRouter attached (the
    response does not say); the same words against the same facts, so it shows which runs' entries fit them best."""
    d = load_data()
    rows = []
    for s in d["steps"][d["halted_in"] - 1:]:
        for named in (False, True):
            q = d["ask_named" if named else "ask"].format(run=d["run"], **s)
            res = cli.run("search", q, "--projects", world["shared"], "--types", "fact", "--top-k", "5", scoped=True,
                          echo=s["n"] == 5) or {}
            hits = [h.get("fact") or "" for h in res.get("facts") or []]
            hits = [h for h in hits if h.startswith("Run journal ")][:3]  # an account's own notes can be among the hits
            runs = [re.sub(r"^Run journal (\S+?):.*", r"\1", h) if h.startswith("Run journal B-") else "coverage" for h in hits]
            emit("text", f"    {q:<72} → {', '.join(runs) or 'nothing'}")
            rows.append(dict(step=s["n"], named=named, ask=q, hits=hits, runs=runs))
    emit("look", "", rows=rows)
    return rows


# --------------------------------------------------------------------------- pipeline

TOTAL = 9


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def groups(d: dict) -> list[tuple[str, list[int]]]:
    h = d["halted_in"]
    return [(f"steps 1–{h - 1}, completed (right: Yes)", list(range(1, h))), (f"step {h}, in doubt (right: Unknown)", [h]),
            (f"steps {h + 1}–7, never started (right: No)", list(range(h + 1, 8)))]


def score(d: dict, runs: dict[str, list[dict]]) -> dict:
    out: dict = dict(rows=[], totals={}, quoted={}, asked=len(d["steps"]) * ASKS)
    emit("text", f"\n    {'':<46}" + "".join(f"{ARMS[a]['short']:>15}" for a in ARMS))
    for name, steps in groups(d):
        cells = {a: [sum(1 for r in runs[a] if r["step"] in steps and r["verdict"] == "ok"), sum(1 for r in runs[a] if r["step"] in steps)]
                 for a in ARMS}
        out["rows"].append(dict(name=name, cells=cells))
        emit("text", f"    {name:<46}" + "".join(f"{f'{c[0]}/{c[1]}':>15}" for c in cells.values()))
    for a in ARMS:
        out["totals"][a] = sum(r["verdict"] == "ok" for r in runs[a])
        out["quoted"][a] = sum(1 for r in runs[a] if r["verdict"] != "ok" and r["quotes"])
    emit("text", f"    {'right':<46}" + "".join(f"{str(out['totals'][a]) + '/' + str(len(runs[a])):>15}" for a in ARMS))
    emit("text", f"    {'wrong, quoting an earlier run':<46}" + "".join(f"{out['quoted'][a]:>15}" for a in ARMS))
    done = [r for r in runs["shared"] if r["step"] > d["halted_in"] and r["said"] == "yes"]
    out["skips"] = {a: sum(1 for r in runs[a] if r["step"] > d["halted_in"] and r["said"] == "yes") for a in ARMS}
    if done:
        note(f"A: “Yes” {len(done)} times about steps that never started. The worker skips them, and nothing reports an error.")
    emit("score", "", **out)
    return out


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    BASE.clear()
    d = load_data()
    banner(2, TOTAL, "Set up — the same journals kept two ways")
    world = setup(cli)
    banner(3, TOTAL, f"Fifteen nights of run journals — {d['run']} dies inside step {d['halted_in']}")
    write_journals(cli, world)
    banner(4, TOTAL, f"What the journal says about {d['run']} — read by code")
    code = read_by_code(cli, world)

    runs: dict[str, list[dict]] = {}
    banner(5, TOTAL, "A — the resume check over every run's journal")
    runs["shared"] = resume_check(cli, world, "shared")
    banner(6, TOTAL, "Why — whose entries fit the question")
    note("`search` with the same words in the same project, best three hits. For steps 5–7 there is no entry of "
         f"{d['run']} to find, and an earlier run's fits")
    seen = look(cli, world)
    banner(7, TOTAL, "B — name the run in the question")
    runs["named"] = resume_check(cli, world, "named")
    banner(8, TOTAL, "C and D — keep the other runs out")
    for a in ("own", "listed"):
        emit("text", f"\n  {ARMS[a]['letter']}  {ARMS[a]['label']}")
        runs[a] = resume_check(cli, world, a)
    banner(9, TOTAL, "Scoreboard — the same journal, the same model")
    complete = all(len(runs[a]) == len(d["steps"]) * ASKS for a in ARMS)
    sc = score(d, runs) if complete else None
    if not complete:
        note("no scoreboard: MemoryRouter did not answer every call")
    note(f"read by code from the same facts: {sum(r['right'] for r in code)} of {len(code)} steps right (demo step 4)")

    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0), runs=runs, code=code, look=seen, score=sc, tokens=tok, seconds=int(time.time() - t0),
                   router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} prompt + {tok['completion']:,} reply "
                 f"tokens, billed to your MemoryLake balance.\n  Every reply and grade: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=tok, router=cli.router_ok, seconds=summary["seconds"])  # type: ignore[attr-defined]
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def ask(cli: CLI, n: int) -> dict:
    """One step's resume check, once through each arm."""
    d = load_data()
    if not 1 <= n <= len(d["steps"]):
        die(f"steps are 1 to {len(d['steps'])}")
    world, s = load_world(cli), d["steps"][n - 1]
    out = dict(step=n, what=s["what"], want=want(d, n), rows=[])
    for a in ARMS:
        r = one_ask(cli, world, a, s, system_prompt(cli, world, a), echo=True)
        if r is None:
            die("MemoryRouter is not available on this account (no balance)")
        out["rows"].append(dict(r, ask=question(d, a, s), consequence=consequence(d, r)))
    return out


# --------------------------------------------------------------------------- cleanup

def cleanup(cli: CLI, quiet: bool = False) -> None:
    bs = demo_boundaries(cli, echo=not quiet)
    for b in bs:
        cli.run("boundary", "delete", b["id"], echo=not quiet)
    ps = demo_projects(cli, echo=not quiet)
    for p in ps:
        cli.run("proj", "delete", p["id"], scoped=True, echo=not quiet)
        # The project's facts go with it: listing them must now answer 404.
        if cli.try_run("fact", "list", "--projects", p["id"], scoped=True, echo=not quiet) is not None:
            die(f"the facts of {p['id']} can still be listed after deleting it; run cleanup again")
    if not quiet:
        note(f"deleted {len(bs)} boundaries and {len(ps)} projects; listing their facts now answers 404" if bs or ps
             else "nothing to delete")
    archive()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "journal", "ask", "cleanup"],
                    help="run = full demo (default); journal = the crashed run's state, read by code; "
                         "ask <step> = one step's resume check through A, B, C and D; cleanup = delete everything")
    ap.add_argument("step", nargs="?", type=int, default=5, help="for ask: a step number, 1 to 7 (default 5)")
    ap.add_argument("--reset", action="store_true", help="accepted for symmetry: every run starts over")
    ap.add_argument("--show-json", action="store_true", help="print the raw JSON the CLI returns")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass
    total = TOTAL if args.command == "run" else 2
    banner(1, total, "Connect — API key, team, workspace")
    cli = connect(args.show_json)
    if args.command == "cleanup":
        banner(2, 2, "Cleanup — remove everything the demo created")
        cleanup(cli)
        return
    if args.command == "journal":
        banner(2, 2, "The crashed run's journal, read by code")
        read_by_code(cli, load_world(cli))
        return
    if args.command == "ask":
        banner(2, 2, f"The resume check for step {args.step}, four ways")
        r = ask(cli, args.step)
        emit("text", f"\n  step {r['step']} ({r['what']}) — right answer: {r['want'].capitalize()}")
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}\n    {MARK[x['verdict']]}  {x['reply']}"
                 + (f"\n    → the worker {x['consequence']}" if x["consequence"] else ""))
        return
    run_pipeline(cli, reset=args.reset)
    print("\nDone. Try `python3 demo.py ask 5` or `python3 demo.py journal`; `python3 demo.py cleanup` removes the demo data.")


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

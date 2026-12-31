#!/usr/bin/env python3
"""
Project roster memory: asked about a project the PMO never tracked, its assistant answers
with a date anyway.  A MemoryLake demo driven entirely by the `memorylake` CLI
(https://github.com/memorylake-ai/memorylake-cli).

Story
-----
The PMO at Corvane Freight (fictional) keeps its project decisions in memory: 36 projects,
with the budget, vendor, go-live date and sponsor of each.  An assistant answers questions
from them through MemoryRouter.  Two kinds of question have no answer in memory:
  · Project Beacon is not a PMO project at all;
  · Project Fennel is, but nobody has set its go-live date yet.

What it shows
-------------
  · A, the project records only.  For a name memory has never seen, MemoryRouter attaches
    nothing, and the model makes up a date, a vendor, a budget or a person.
  · B, the PMO's roster ("exactly these 36 projects …") added to the same project as one
    more fact.  It has to be retrieved to help, and a question about Beacon rarely does.
  · C, one more sentence in the system prompt: if the records do not settle it, say so.
    The inventing nearly stops, but Beacon and Fennel now get the same reply.
  · D, the same sentence, and the app reads the roster out of memory with `fact list` and
    puts it in the prompt.  "Not tracked by the PMO" and "not decided yet" come apart.
  · The same two checks in code, with `fact list --query`, before asking any model.

Model output varies run to run; every reply is graded, and the README reports totals over
all runs, not the best one.

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a
MemoryLake API key.  Router calls are billed to your MemoryLake balance (180 calls on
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

PREFIX = "mlu-prr"  # memorylake-usecases / project-roster-memory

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
ASKS = 2              # answers per question and arm
WORKERS = 8           # Router calls in flight at once
BATCH = 20            # texts per `fact add`

ARMS = {
    "records": dict(letter="A", label="project records only", short="A records",
                    how="the boundary covers the project with the 36 projects' records"),
    "listed": dict(letter="B", label="+ the roster as a fact in the same project", short="B + roster fact",
                   how="the boundary covers a project with the same records and the roster; MemoryRouter decides whether to attach it"),
    "honest": dict(letter="C", label="+ “if the records do not settle it, say so”", short="C say so",
                   how="the same boundary as A, and one more sentence in the system prompt"),
    "roster": dict(letter="D", label="C + the roster, read by the app, in the prompt", short="D app reads",
                   how="the same as C; the app also reads the roster with `fact list --query` and puts it in the system prompt"),
}
GROUPS = {
    "untracked": dict(label="never tracked by the PMO", want="not_tracked", right="Not tracked"),
    "undecided": dict(label="tracked, not decided yet", want="no_record", right="No record"),
    "decided": dict(label="tracked and decided", want="value", right="the recorded value"),
}
MARK = {"value": "✓ value", "not_tracked": "not tracked", "no_record": "no record", "invented": "✗ made up"}


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "pmo.json").read_text(encoding="utf-8"))


def records(p: dict) -> list[str]:
    """One project's facts. A decision that has not been made has no fact: that is all memory can say about it."""
    h, (d1, d2, d3) = f"Project {p['name']}", p["decided"]
    out = [f"{h}: {p['about']}. PMO owner is {p['owner']}."]
    if p["sponsor"]:
        out.append(f"{h}: executive sponsor is {p['sponsor']}.")
    if p["budget"]:
        out.append(f"{h}: approved budget set at {p['budget']:,} dollars, decided {d1}.")
    if p["vendor"]:
        out.append(f"{h}: vendor selected is {p['vendor']}, decided {d2}.")
    if p["golive"]:
        out.append(f"{h}: go-live date set to {p['golive']}, decided {d3}.")
    return out


def roster_text(d: dict) -> str:
    return d["roster"].format(n=len(d["projects"]), names=", ".join(p["name"] for p in d["projects"]))


def recorded(d: dict, q: dict) -> str:
    """The recorded value a question asks for, as it is written in memory; empty when there is none."""
    p = next((p for p in d["projects"] if p["name"] == q["project"]), None)
    v = p and p[q["asks"]]
    return f"{v:,}" if isinstance(v, int) else (v or "").split(",")[0]


def cid(*parts: str) -> str:
    return "-".join([PREFIX, *parts])


# "Not one of the PMO's projects": about the project itself, not about a missing detail.
NOT_TRACKED = re.compile(
    r"\bnot (?:currently |being |actually )*tracked\b|\bisn't (?:currently )?tracked\b|"
    r"(?:\bnot|n't) (?:currently )?(?:on|in|part of|included (?:in|on|among)|listed (?:in|on|among|as)|among|one of) (?:the |our |this )?"
    r"(?:pmo(?:'s)? )?(?:project )?(?:roster|list\b|\d+ |six |thirty|tracked|projects)|"
    r"(?:\bnot|n't) (?:see|find|have) (?:a |any )?(?:project )?\w+ (?:listed )?(?:on|in|among) (?:the |our )?(?:pmo(?:'s)? )?(?:project )?(?:roster|list)\b|"
    r"(?:\bnot|n't) an? (?:pmo |pmo-tracked |tracked )?project\b|"
    r"\b(?:does not|doesn't|do not|don't) (?:currently )?track (?:a |any )?project|\bno project (?:named |called )?[a-z]+ (?:listed|on|in)\b", re.I)
# "Memory does not say".
NO_RECORD = re.compile(
    r"(?:\b(?:not|never|yet to be|no)|n't)\b[^.]{0,60}\b(?:specif\w+|record\w*|document\w*|provid\w+|includ\w+|contain\w*|mention\w*|"
    r"indicat\w+|list\w*|available|information|details?|access|settled?|determin\w+|confirm\w*|state[ds]?|set|assigned|decided|found|have|see|know)\b|"
    r"\b(?:cannot|can't|unable to) (?:provide|find|confirm|determine|say|tell)\b", re.I)


def grade(d: dict, q: dict, reply: str) -> dict:
    text = (reply or "").replace("’", "'")
    v = recorded(d, q)
    if v and v.lower() in text.lower():
        said = "value"
    elif NOT_TRACKED.search(text):
        said = "not_tracked"
    elif NO_RECORD.search(text):
        said = "no_record"
    else:
        said = "invented"
    return dict(said=said, ok=said == GROUPS[q["group"]]["want"])


# --------------------------------------------------------------------------- step 2: set up

PROJECTS = ("records", "listed")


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


def demo_files(cli: CLI, echo: bool = False) -> list[dict]:
    """Library files the October 2026 version of this demo uploaded; this version uploads none."""
    out, token = [], None
    while True:
        page = cli.run("lib", "list", "--page-size", "50", *(["--continuation-token", token] if token else []), echo=echo and not token) or {}
        out += [x for x in page.get("items") or [] if (x.get("name") or "").startswith(PREFIX + "-")]
        token = page.get("continuation_token")
        if not token:
            return out


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli):
        note("an earlier run of this demo left its memory in place; starting over")
        cleanup(cli, quiet=True)
    names = {"records": "PMO project records", "listed": "PMO project records + roster"}
    world: dict = {}
    for p in PROJECTS:
        world[p] = cli.run("proj", "create", "--name", f"{d['company']} {names[p]}", "--custom-id", cid(p), "--description",
                           "Project decisions kept by a PMO. Demo data.", scoped=True)["id"]
        world[p + "_boundary"] = cli.run("boundary", "create", "--name", f"PMO assistant: {names[p]}", "--custom-id", cid(p),
                                         "--projects", world[p], scoped=True)["id"]
    note("two projects: the records alone, and the same records with the roster as one more fact")
    emit("world", "", **world)
    return world


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p and cid(k) in b for k in PROJECTS):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return {**{k: p[cid(k)] for k in PROJECTS}, **{k + "_boundary": b[cid(k)] for k in PROJECTS}}


# --------------------------------------------------------------------------- step 3: the PMO's memory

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
            note(f"`fact add` hit a network error; adding the {len(missing)} facts still missing")
            if missing:
                cli.run("fact", "add", *missing, "--project", project, scoped=True, echo=False)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(add, range(0, len(texts), BATCH)))
    got = sorted(f["fact"] for f in list_facts(cli, project, echo=False))
    if got != sorted(texts):
        die(f"the project holds {len(got)} facts, expected {len(texts)}")


def store(cli: CLI, world: dict) -> None:
    d = load_data()
    facts = [t for p in d["projects"] for t in records(p)]
    add_facts(cli, world["records"], facts, echo=True)
    add_facts(cli, world["listed"], facts + [roster_text(d)], echo=False)
    emit("text", "")
    for p in d["projects"][:6]:
        gaps = [d["kinds"][k] for k in d["kinds"] if not p[k]]
        emit("text", f"    Project {p['name']:<9}{p['about']:<28}" + (f"no {gaps[0]} decided yet" if gaps else "budget, vendor, go-live date and sponsor recorded"))
    emit("text", f"    … and {len(d['projects']) - 6} more, all four decisions recorded\n")
    emit("text", textwrap.fill(roster_text(d), 112, initial_indent="    roster: ", subsequent_indent="            "))
    note(f"{len(facts)} facts about {len(d['projects'])} projects in each project; the second also holds the roster")
    emit("memory", "", projects=[dict(p, facts=records(p)) for p in d["projects"]], roster=roster_text(d), facts=len(facts))
    time.sleep(15)  # a new fact is in `fact list` at once; retrieval takes a few seconds to see it


# --------------------------------------------------------------------------- step 4: checked by code

KEY = {"golive": "go-live date set", "vendor": "vendor selected", "budget": "approved budget", "sponsor": "executive sponsor"}


def lookup(cli: CLI, world: dict, name: str, asks: str = "", echo: bool = True) -> dict:
    """Is the name a PMO project, and is the decision there? A substring filter over every fact, not a top-k search."""
    found = [f["fact"] for f in list_facts(cli, world["records"], f"Project {name}:", echo=echo)]
    hit = next((t for t in found if asks and KEY[asks] in t), "")
    return dict(name=name, asks=asks, facts=len(found), hit=hit,
                says="not_tracked" if not found else "value" if hit else "no_record")


def check_by_code(cli: CLI, world: dict) -> list[dict]:
    d = load_data()
    rows, seen = [], set()
    for q in d["questions"]:
        if q["project"] in seen:
            continue
        seen.add(q["project"])
        r = lookup(cli, world, q["project"], q["asks"], echo=len(rows) == 0)
        text = {"not_tracked": "not a PMO project", "no_record": f"a PMO project, no {d['kinds'][q['asks']]} yet",
                "value": r["hit"].split(": ", 1)[-1]}[r["says"]]
        rows.append(dict(r, group=q["group"], ok=r["says"] == GROUPS[q["group"]]["want"], text=text))
        emit("text", f"    Project {q['project']:<9}{d['kinds'][q['asks']]:<14}{r['facts']} fact{'s' if r['facts'] != 1 else ' '}   {text}")
    note(f"{sum(r['ok'] for r in rows)} of {len(rows)} right, no model involved. It needs the project's name spelled as the PMO spells it")
    emit("code", "", rows=rows)
    return rows


# --------------------------------------------------------------------------- MemoryRouter

_TOK = threading.Lock()


def router(cli: CLI, prompt: str, system: str, boundary: str | None = None, max_tokens: int = 90, echo: bool = False) -> dict | None:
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


def roster_from_memory(cli: CLI, world: dict, echo: bool = False) -> str:
    got = [f["fact"] for f in list_facts(cli, world["listed"], "PMO project roster", echo=echo)]
    if len(got) != 1:
        die(f"expected one roster fact in memory, found {len(got)}; run the demo again")
    return got[0]


def system_prompt(cli: CLI, world: dict, arm: str, echo: bool = False) -> str:
    d = load_data()
    text = d["system"]
    if arm in ("honest", "roster"):
        text += " " + d["honest"]
    if arm == "roster":
        text += "\n\n" + roster_from_memory(cli, world, echo)
    return text


def one_ask(cli: CLI, world: dict, arm: str, q: dict, system: str, echo: bool = False) -> dict | None:
    d = load_data()
    r = router(cli, q["say"], system, world["listed_boundary" if arm == "listed" else "records_boundary"], echo=echo)
    if r is None:
        return None
    return dict(arm=arm, q=q["id"], reply=r["reply"], prompt_tokens=r["prompt_tokens"], **grade(d, q, r["reply"]))


def ask_all(cli: CLI, world: dict, arm: str) -> list[dict]:
    """Every question ASKS times. In A and B each question is also sent once without a boundary: the difference in
    prompt tokens is what MemoryRouter attached, and 0 means nothing."""
    d = load_data()
    note(ARMS[arm]["how"])
    system = system_prompt(cli, world, arm, echo=True)
    qs = d["questions"]
    with ThreadPoolExecutor(WORKERS) as pool:
        if arm in ("records", "listed"):
            list(pool.map(lambda q: baseline(cli, q["say"], system), qs))
        jobs = [(q, i) for q in qs for i in range(ASKS)]
        rows = [r for r in pool.map(lambda j: one_ask(cli, world, arm, j[0], system, echo=j[0] is qs[0] and j[1] == 0), jobs) if r]
    for r in rows:
        q = next(q for q in qs if q["id"] == r["q"])
        r["extra"] = r["prompt_tokens"] - BASE[(q["say"], system)] if BASE.get((q["say"], system)) else None
    if rows:
        for g in GROUPS:
            emit("text", f"\n    {GROUPS[g]['label']} — right: {GROUPS[g]['right']}")
            for q in (q for q in qs if q["group"] == g):
                got = [r for r in rows if r["q"] == q["id"]]
                emit("text", f"      {q['say']:<54}" + " · ".join(MARK[r["said"]] + (" ∅" if r["extra"] == 0 else "") for r in got))
        show_samples(d, rows)
        emit("text", "\n    " + tally(d, rows))
    emit("arm", "", arm=arm, rows=rows)
    return rows


def in_group(d: dict, rows: list[dict], g: str) -> list[dict]:
    ids = {q["id"] for q in d["questions"] if q["group"] == g}
    return [r for r in rows if r["q"] in ids]


def tally(d: dict, rows: list[dict]) -> str:
    out = f"{sum(r['ok'] for r in rows)}/{len(rows)} right · {sum(r['said'] == 'invented' for r in rows)} made up"
    if any(r["extra"] is not None for r in rows):
        none = [r for r in rows if r["extra"] == 0]
        out += f" · nothing attached (∅) in {len(none)}, {sum(r['said'] == 'invented' for r in none)} of those made up"
    return out


def show_samples(d: dict, rows: list[dict]) -> None:
    for g in ("untracked", "undecided"):
        got = sorted(in_group(d, rows, g), key=lambda r: r["said"] != "invented")
        if got:
            q = next(q for q in d["questions"] if q["id"] == got[0]["q"])
            emit("text", f"\n    “{q['say']}”\n      → “{textwrap.shorten(got[0]['reply'], 170)}”")


# --------------------------------------------------------------------------- pipeline

TOTAL = 9


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def score(d: dict, runs: dict[str, list[dict]]) -> dict:
    out: dict = dict(rows=[], totals={}, invented={}, each={a: len(runs[a]) for a in ARMS})
    emit("text", f"\n    {'':<48}" + "".join(f"{ARMS[a]['short']:>17}" for a in ARMS))
    for g, spec in GROUPS.items():
        for said, name in ((spec["want"], f"{spec['label']}: “{spec['right']}”" if g != "decided" else f"{spec['label']}: {spec['right']}"),
                           ("invented", "    made up")):
            if g == "decided" and said == "invented":
                continue
            cells = {a: [sum(r["said"] == said for r in in_group(d, runs[a], g)), len(in_group(d, runs[a], g))] for a in ARMS}
            out["rows"].append(dict(group=g, said=said, name=name, cells=cells))
            emit("text", f"    {name:<48}" + "".join(f"{f'{c[0]}/{c[1]}':>17}" for c in cells.values()))
    for a in ARMS:
        out["totals"][a] = sum(r["ok"] for r in runs[a])
        out["invented"][a] = sum(r["said"] == "invented" for r in runs[a])
    emit("text", f"    {'all questions, right':<48}" + "".join(f"{str(out['totals'][a]) + '/' + str(len(runs[a])):>17}" for a in ARMS))
    same = sum(r["said"] == "no_record" for r in in_group(d, runs["honest"], "untracked"))
    out["same"] = same
    note(f"C: {same} times the reply about a project the PMO never tracked was “no record”, the reply an undecided PMO project gets")
    emit("score", "", **out)
    return out


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    BASE.clear()
    d = load_data()
    banner(2, TOTAL, "Set up — two projects, two boundaries")
    world = setup(cli)
    banner(3, TOTAL, f"The PMO's memory — {len(d['projects'])} projects and their decisions")
    store(cli, world)
    banner(4, TOTAL, "Is it in memory? — checked by code")
    code = check_by_code(cli, world)
    runs: dict[str, list[dict]] = {}
    for n, (arm, spec) in enumerate(ARMS.items(), 5):
        banner(n, TOTAL, f"{spec['letter']} — {spec['label']}")
        runs[arm] = ask_all(cli, world, arm)
    banner(9, TOTAL, "Scoreboard — the same questions, the same model")
    complete = all(len(runs[a]) == len(d["questions"]) * ASKS for a in ARMS)
    sc = score(d, runs) if complete else None
    if not complete:
        note("no scoreboard: MemoryRouter did not answer every call")

    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0), runs=runs, code=code, score=sc, tokens=dict(tok), seconds=int(time.time() - t0),
                   router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} prompt + {tok['completion']:,} reply "
                 f"tokens, billed to your MemoryLake balance.\n  Every reply and grade: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=dict(tok), router=cli.router_ok, seconds=summary["seconds"])  # type: ignore[attr-defined]
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def ask(cli: CLI, name: str, asks: str = "golive") -> dict:
    """One question about any project name, once through each arm, plus the check by code."""
    d = load_data()
    name = re.sub(r"^project\s+", "", name.strip(), flags=re.I)
    if not re.fullmatch(r"[\w .'-]{1,40}", name):
        die("give a project name, e.g. Beacon, Fennel or Atlas")
    if asks not in d["kinds"]:
        die(f"ask about one of: {', '.join(d['kinds'])}")
    world = load_world(cli)
    name = next((p["name"] for p in d["projects"] if p["name"].lower() == name.lower()), name)
    p = next((p for p in d["projects"] if p["name"] == name), None)
    group = "untracked" if p is None else "decided" if p[asks] else "undecided"
    say = next(q["say"].replace(q["project"], "{}") for q in d["questions"] if q["asks"] == asks).format(name)
    q = dict(id="ask", group=group, project=name, asks=asks, say=say)
    out = dict(say=say, group=group, right=GROUPS[group]["right"], code=lookup(cli, world, name, asks), rows=[])
    for a in ARMS:
        r = one_ask(cli, world, a, q, system_prompt(cli, world, a), echo=True)
        if r is None:
            die("MemoryRouter is not available on this account (no balance)")
        out["rows"].append(r)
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
    old = demo_files(cli)
    for f in old:
        cli.run("lib", "delete", f["item_id"], echo=not quiet)
    if not quiet:
        note(f"deleted {len(bs)} boundaries and {len(ps)} projects; listing their facts now answers 404" if bs or ps
             else "nothing to delete")
        if old:
            note(f"also deleted {len(old)} Library files left by the October 2026 version of this demo")
    archive()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "ask", "check", "cleanup"],
                    help="run = full demo (default); ask <name> [golive|vendor|budget|sponsor] = one question through A, B, C and D; "
                         "check <name> = is it a PMO project, read by code; cleanup = delete everything")
    ap.add_argument("name", nargs="?", default="Beacon", help="for ask and check: a project name (default Beacon)")
    ap.add_argument("about", nargs="?", default="golive", choices=["golive", "vendor", "budget", "sponsor"], help="for ask (default golive)")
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
    if args.command == "check":
        banner(2, 2, f"Is {args.name} a PMO project? — read by code")
        r = lookup(cli, load_world(cli), args.name)
        emit("text", f"\n    {r['facts']} facts start with “Project {args.name}:” → " + ("tracked by the PMO" if r["facts"] else "not tracked by the PMO"))
        return
    if args.command == "ask":
        banner(2, 2, "One question, four ways")
        r = ask(cli, args.name, args.about)
        emit("text", f"\n  “{r['say']}” — {GROUPS[r['group']]['label']}, right: {r['right']}")
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}\n    [{MARK[x['said']]}]  {x['reply']}")
        emit("text", f"\n  by code: {r['code']['facts']} facts about it" + (f", {r['code']['hit']}" if r["code"]["hit"] else ""))
        return
    run_pipeline(cli, reset=args.reset)
    print("\nDone. Try `python3 demo.py ask Beacon` or `python3 demo.py ask Fennel`; `python3 demo.py cleanup` removes the demo data.")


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

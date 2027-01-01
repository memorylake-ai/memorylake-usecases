#!/usr/bin/env python3
"""filed-note-memory — RAG finds the right help article; memory search does not find the customer note that changes the answer.

Quillstack (a fictional hosting platform) answers support questions with RAG: its assistant, Pilot, gets the right help
article with every question. It also remembers 120 notes about one customer, Orrin Health. Ten of them decide which of
an article's two commands is the right one: "Finance allows $900 a month for hosting" decides how to scale. They share
hardly a word with the question, so a search for notes that resemble the question does not bring them up. Four setups:

  A  the help article only (RAG alone)
  B  A, and the notes in memory; MemoryRouter attaches the ones that fit the question
  C  A, and all 120 notes in the system prompt
  D  when a note is saved, a model checks it against the help articles and files it under those it affects; when a
     question comes in, the app lists the notes filed under the article that RAG found

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (104 answers on gpt-5.4-mini and 120 filing calls on claude-haiku-4-5 per run).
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

PREFIX = "mlu-fnm"  # memorylake-usecases / filed-note-memory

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


MODEL = "gpt-5.4-mini"            # answers the questions
FILE_MODEL = "claude-haiku-4-5"   # files the notes, once per note, when it is saved
TEMPERATURE = "0.7"   # an assistant's usual setting
WORKERS = 6           # answers in flight at once
FILERS = 12           # filing calls in flight at once
TOP_K = 5             # step 5: how many notes a plain memory search returns

ARMS = {
    "rag": dict(letter="A", label="the help article only", short="A article only", how="RAG alone: the right help article is in the system prompt"),
    "memory": dict(letter="B", label="A + notes in memory, found by search", short="B + memory search",
                   how="the 120 notes are in memory; MemoryRouter attaches the ones that fit the question"),
    "all": dict(letter="C", label="A + all 120 notes in the prompt", short="C + all notes", how="the app lists every note and puts all of them in the system prompt"),
    "filed": dict(letter="D", label="A + the notes filed under this article", short="D + filed notes",
                  how="each note was filed under the articles it affects when it was saved; the app lists the ones filed under this article"),
}
PROJECTS = ("notes", "filed")


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "world.json").read_text(encoding="utf-8"))


def all_notes(d: dict) -> list[str]:
    """Ten notes that decide something, 110 that do not, in a fixed mixed order."""
    out, standing = list(d["log"]), [a["note"] for a in d["articles"] if a["note"]]
    for i, n in enumerate(standing):
        out.insert(6 + i * 12, n)
    return out


def label(title: str) -> str:
    return f'Help article "{title}": '


def cid(*parts: str) -> str:
    return "-".join((PREFIX, *parts))


def wrap(text: str, indent: str = "      ", width: int = 108) -> str:
    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=" " * len(indent), break_long_words=False, break_on_hyphens=False)


def cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[:width - 1].rstrip() + "…"


# --------------------------------------------------------------------------- grading (no model)

def read_command(reply: str) -> str:
    """The command on the last RUN: line."""
    m = re.findall(r"RUN:\W*(qs [^`\n*]+)", reply)
    return m[-1].strip().rstrip(".") if m else ""


def grade(a: dict, reply: str) -> dict:
    """Right = the article's other way if a note calls for it, its usual way if none does."""
    cmd = read_command(reply)
    other = a["other"] in cmd
    return dict(cmd=cmd, ok=bool(cmd) and (other if a["note"] else not other and cmd.startswith(a["usual"])))


def read_filing(d: dict, reply: str) -> list[str]:
    return [a["title"] for a in d["articles"] if re.search(r"(?m)^\W*FILE:\W*" + re.escape(a["title"]) + r"\W*$", reply)]


def check_grader(d: dict) -> None:
    by = {a["id"]: a for a in d["articles"]}
    for key, reply, want in (("db", "Use the tunnel.\n\nRUN: `qs db connect --tunnel`", True), ("db", "You could add --tunnel.\nRUN: qs db connect", False),
                             ("upgrade", "**RUN: qs db upgrade --at 02:00**", True), ("ci", "RUN: qs ci link", True), ("ci", "RUN: qs token create", False),
                             ("restart", "RUN: qs restart.", True), ("restart", "RUN: qs restart --all-at-once", False), ("env", "Ask the trial team first.", False)):
        if grade(by[key], reply)["ok"] is not want:
            die(f"grader self-check failed on: {reply}")
    if read_filing(d, "It caps spending.\nFILE: Scale your app\n- **FILE: Turn on backups**") != ["Turn on backups", "Scale your app"] or read_filing(d, "NONE"):
        die("self-check failed: filing lines are not read back correctly")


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


# --------------------------------------------------------------------------- step 2: the notes go into memory

def add_facts(cli: CLI, project: str, texts: list[str], echo: bool = False) -> None:
    """Twenty at a time (a very long `fact add` is refused). Not retried: a repeat after a dropped connection could add a note twice."""
    parts = [texts[i:i + 20] for i in range(0, len(texts), 20)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda p: cli.run("fact", "add", *p, "--project", project, scoped=True, echo=echo and p is parts[0]), parts))


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli):
        note("an earlier run of this demo left its memory in place; starting over")
        cleanup(cli, quiet=True)
    w = {p: cli.run("proj", "create", "--name", f"Orrin Health, {'customer notes' if p == 'notes' else 'notes by help article'}", "--custom-id", cid(p),
                    scoped=True, echo=True)["id"] for p in PROJECTS}
    w["boundary"] = cli.run("boundary", "create", "--name", "Pilot reads Orrin's notes (B)", "--custom-id", cid("notes"), "--projects", w["notes"],
                            scoped=True, echo=True)["id"]
    notes = all_notes(d)
    add_facts(cli, w["notes"], notes, echo=True)
    stored = sorted(f["fact"] for f in project_facts(cli, w["notes"]))
    if stored != sorted(notes):
        die("the notes in memory do not match the ones that were written; run the demo again")
    note(f"{len(notes)} notes in memory. Ten decide an answer, for example:")
    standing = [a["note"] for a in d["articles"] if a["note"]]
    emit("text", "\n".join(wrap(x) for x in standing[4:7]))
    note("the other 110 record things that are over, for example:")
    emit("text", "\n".join(wrap(x) for x in d["log"][:3]))
    emit("world", "", **w)
    emit("notes", "", standing=standing, log=d["log"][:6], total=len(notes))
    return w


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p for k in PROJECTS) or cid("notes") not in b:
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return {**{k: p[cid(k)] for k in PROJECTS}, "boundary": b[cid("notes")]}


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


# --------------------------------------------------------------------------- step 3: file the notes when they are saved

def file_prompt(d: dict) -> str:
    return d["file_intro"] + "\n\n" + "\n\n".join(f"## {a['title']}\n{a['text']}" for a in d["articles"]) + "\n\n" + d["file_task"]


def file_notes(cli: CLI, w: dict) -> dict:
    """One model call per note. The questions are not known here: the model sees the note and the help articles."""
    d = load_data()
    notes = all_notes(d)
    first = next(a["note"] for a in d["articles"] if a["note"])

    def one(text: str):
        r = router(cli, text, file_prompt(d), model=FILE_MODEL, temperature="0", echo=text == first)
        return None if r is None else dict(note=text, titles=read_filing(d, r["reply"]), reply=r["reply"])

    with ThreadPoolExecutor(FILERS) as pool:
        got = [x for x in pool.map(one, notes) if x]
    rows = [x for x in got if x["titles"]]
    own = {a["note"]: a["title"] for a in d["articles"] if a["note"]}
    facts = [label(t) + x["note"] for x in rows for t in x["titles"]]
    if facts:
        add_facts(cli, w["filed"], facts, echo=True)
    emit("text", "")
    for x in rows:
        emit("text", wrap(x["note"], "    ") + "\n" + "\n".join(f"        → {t}" for t in x["titles"]))
    out = dict(rows=rows, notes=len(got), filed=len(facts), standing=sum(own.get(x["note"]) in x["titles"] for x in rows), of=len(own),
               log_filed=sum(x["note"] not in own for x in rows))
    if got:
        note(f"{len(got)} notes checked: {len(rows)} filed, under {len(facts)} article headings; {len(got) - len(rows)} filed nowhere")
        note(f"{out['standing']} of the {out['of']} notes that decide an answer are under the article they decide; {out['log_filed']} of the other {len(d['log'])} were filed")
    emit("filing", "", **out)
    return out


def filed_under(cli: CLI, w: dict, title: str, echo: bool = False) -> list[str]:
    """An exact text match on the heading, not a similarity search. It returns every note filed under it."""
    head = label(title)
    facts = paged(cli, "fact", "list", "--projects", w["filed"], "--query", head.strip(), "--page-size", "100", echo=echo)
    return [f["fact"][len(head):] for f in facts if f["fact"].startswith(head)]


# --------------------------------------------------------------------------- step 4: the questions

def system_prompt(d: dict, a: dict, known: list[str]) -> str:
    s = f"{d['system']}\n\nHelp article found for this question:\n{a['title']}\n{a['text']}"
    return s + ("\n\nWhat you know about this customer:\n" + "\n".join(known) if known else "")


def knowledge(cli: CLI, w: dict, d: dict, arm: str, a: dict, echo: bool = False) -> list[str]:
    """What the app itself puts into the prompt. B's notes are attached by MemoryRouter."""
    if arm == "all":
        return [f["fact"] for f in project_facts(cli, w["notes"], echo=echo)]
    return filed_under(cli, w, a["title"], echo=echo) if arm == "filed" else []


def mark(r: dict) -> str:
    return ("✓ " if r["ok"] else "✗ ") + (r["cmd"] or "no command")


def questions(cli: CLI, w: dict) -> list[dict]:
    d = load_data()
    notes = knowledge(cli, w, d, "all", {}, echo=True)
    with ThreadPoolExecutor(6) as pool:
        filed = dict(pool.map(lambda a: (a["id"], knowledge(cli, w, d, "filed", a, echo=a["id"] == "scale")), d["articles"]))
    time.sleep(8)   # let the last facts reach the index
    jobs = [(arm, a, n) for a in d["articles"] for n in range(2) for arm in ARMS]

    def one(job):
        arm, a, n = job
        known = notes if arm == "all" else filed[a["id"]] if arm == "filed" else []
        r = router(cli, a["questions"][n], system_prompt(d, a, known), boundary=w["boundary"] if arm == "memory" else None,
                   echo=arm == "memory" and a["id"] == "scale" and n == 0)
        return None if r is None else dict(arm=arm, id=a["id"], n=n, ask=a["questions"][n], note=a["note"], known=len(known), **r, **grade(a, r["reply"]))

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = [r for r in pool.map(one, jobs) if r]
    base = {(r["id"], r["n"]): r["prompt_tokens"] for r in rows if r["arm"] == "rag"}
    for r in rows:
        r["attached"] = r["prompt_tokens"] - base.get((r["id"], r["n"]), r["prompt_tokens"])   # tokens of notes on top of A's prompt
    for a in d["articles"]:
        mine_ = [r for r in rows if r["id"] == a["id"]]
        if mine_:
            emit("text", f"\n    {a['title']}" + (f"\n{wrap('note: ' + a['note'], '      ')}" if a["note"] else "\n      no note changes this answer"))
            for arm in ARMS:
                emit("text", f"        {ARMS[arm]['short']:<20}" + "".join(f"{mark(r):<44}" for r in mine_ if r["arm"] == arm).rstrip())
            emit("answers", "", article=a, rows=mine_)
    return rows


# --------------------------------------------------------------------------- step 5: what the search brought back

def evidence(cli: CLI, w: dict, rows: list[dict]) -> dict:
    """B's calls: how much did MemoryRouter attach? And where does the note come in a plain `memorylake search`?"""
    d = load_data()
    jobs = [(a, n) for a in d["articles"] if a["note"] for n in range(2)]

    def one(job):
        a, n = job
        hits = (cli.run("search", a["questions"][n], "--projects", w["notes"], "--top-k", str(TOP_K * 2), scoped=True, echo=a["id"] == "scale" and n == 0) or {}).get("facts") or []
        texts = [t for h in hits if (t := fact_text(h)) in known][:TOP_K]   # your own personal memory can show up too: leave it out
        return dict(id=a["id"], n=n, ask=a["questions"][n], note=a["note"], hits=texts, rank=texts.index(a["note"]) + 1 if a["note"] in texts else None)

    known = set(all_notes(d))
    with ThreadPoolExecutor(5) as pool:
        table = list(pool.map(one, jobs))
    got = {(r["id"], r["n"]): r for r in rows if r["arm"] == "memory"}
    emit("text", f"\n    {'question':<76}{'B: attached':<16}needed note in the top {TOP_K}")
    for t in table:
        r = got.get((t["id"], t["n"]))
        t["attached"] = r["attached"] if r else None
        emit("text", f"    {cut(t['ask'], 74):<76}{'—' if r is None else 'nothing' if r['attached'] <= 0 else str(r['attached']) + ' tokens':<16}{'no' if t['rank'] is None else 'number ' + str(t['rank'])}")
    ex = next((t for t in table if t["rank"] is None and t["id"] == "scale"), None) or next((t for t in table if t["rank"] is None), None)
    if ex:
        emit("text", f"\n    “{ex['ask']}” The {TOP_K} closest notes:\n" + "\n".join(wrap(x, "      - ").replace("\n      - ", "\n        ") for x in ex["hits"]))
        emit("text", f"    The one it needed:\n{wrap(ex['note'], '      - ')}")
    out = dict(table=table, example=ex, found=sum(t["rank"] is not None for t in table), of=len(table), empty=sum(t["attached"] is not None and t["attached"] <= 0 for t in table))
    emit("evidence", "", **out)
    return out


def fact_text(h: dict) -> str:
    return h.get("fact") or h.get("text") or h.get("content") or ""


# --------------------------------------------------------------------------- pipeline

TOTAL = 6


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def score(rows: list[dict]) -> dict:
    lines = []
    for name, want in (("a note decides the answer: right command", True), ("no note decides it: right command", False)):
        cells = {a: [sum(r["ok"] for r in rows if r["arm"] == a and bool(r["note"]) is want), sum(r["arm"] == a and bool(r["note"]) is want for r in rows)] for a in ARMS}
        lines.append(dict(name=name, cells=cells))
    tok = {a: round(sum(r["prompt_tokens"] for r in rows if r["arm"] == a) / max(1, sum(r["arm"] == a for r in rows))) for a in ARMS}
    emit("text", f"\n    {'':<42}" + "".join(f"{ARMS[a]['short']:>20}" for a in ARMS))
    for x in lines:
        emit("text", f"    {x['name']:<42}" + "".join(f"{f'{c[0]}/{c[1]}':>20}" for c in x["cells"].values()))
    emit("text", f"    {'prompt tokens per question, average':<42}" + "".join(f"{tok[a]:>20,}" for a in ARMS))
    out = dict(rows=lines, tokens=tok)
    emit("score", "", **out)
    return out


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    d = load_data()
    check_grader(d)
    banner(2, TOTAL, "Save 120 notes about one customer")
    w = setup(cli)
    banner(3, TOTAL, "File each note under the help articles it affects (D)")
    fl = file_notes(cli, w)
    banner(4, TOTAL, "26 questions, four setups — every setup gets the right article")
    rows = questions(cli, w)
    complete = len(rows) == len(d["articles"]) * 2 * len(ARMS)
    banner(5, TOTAL, "What memory search brought back")
    ev = evidence(cli, w, rows)
    banner(6, TOTAL, "Scoreboard")
    sc = score(rows) if complete else None
    if not complete:
        note("no scoreboard: MemoryRouter did not answer every call")
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0 * 1000), prefix=PREFIX, model=MODEL, file_model=FILE_MODEL, filing=fl, rows=rows, evidence=ev, score=sc, tokens=tok,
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

def notes_by_article(cli: CLI) -> list[dict]:
    """What is filed under each help article. No model."""
    d, w = load_data(), load_world(cli)
    facts = [f["fact"] for f in project_facts(cli, w["filed"], echo=True)]
    out = [dict(title=a["title"], notes=[f[len(label(a["title"])):] for f in facts if f.startswith(label(a["title"]))]) for a in d["articles"]]
    for x in out:
        emit("text", f"\n    {x['title']}" + ("" if x["notes"] else "\n      (nothing filed)"))
        for n in x["notes"]:
            emit("text", wrap(n, "      - ").replace("\n      - ", "\n        "))
    return out


def find_article(d: dict, text: str) -> tuple[dict, str]:
    """An article's id or title, or one of the 26 questions. The demo has no document search of its own."""
    low = text.lower().strip()
    for a in d["articles"]:
        if low in (a["id"], a["title"].lower()):
            return a, a["questions"][0]
        for q in a["questions"]:
            if low == q.lower():
                return a, q
    raise DemoError("ask about one of the help articles: " + ", ".join(a["id"] for a in d["articles"]))


def ask(cli: CLI, text: str, question: str = "") -> dict:
    """One question, once through each setup, on the memory as the last run left it."""
    d = load_data()
    a, q = find_article(d, " ".join(text.split()))
    q = " ".join(question.split()) or q
    if len(q) > 400:
        die("keep the question under 400 characters")
    w = load_world(cli)

    def one(arm: str):
        return router(cli, q, system_prompt(d, a, knowledge(cli, w, d, arm, a, echo=True)), boundary=w["boundary"] if arm == "memory" else None, echo=True)

    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(one, ARMS))
    if any(r is None for r in got):
        die("MemoryRouter is not available on this account (no balance)")
    return dict(ask=q, title=a["title"], note=a["note"], rows=[dict(arm=arm, reply=r["reply"], **grade(a, r["reply"])) for arm, r in zip(ARMS, got)])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "filed", "ask", "cleanup"],
                    help="run = full demo (default); filed = the notes under each help article; ask = one question through A to D; cleanup = delete everything")
    ap.add_argument("article", nargs="?", default="scale", help="for ask: a help article, by id (db, image, backup, ci, scale, logs, upgrade, alert, preview, env, member, rename, restart)")
    ap.add_argument("question", nargs="*", help="for ask: your own wording of the question (default: the demo's)")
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
    elif args.command == "filed":
        banner(2, 2, "The notes under each help article")
        notes_by_article(cli)
    elif args.command == "ask":
        banner(2, 2, "One question, four setups")
        r = ask(cli, args.article, " ".join(args.question))
        emit("text", f"\n  “{r['ask']}” — article: {r['title']}" + (f"\n  The note that decides it: {r['note']}" if r["note"] else "\n  No note decides this one."))
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}   [{'✓' if x['ok'] else '✗'}]")
            emit("text", "\n".join(wrap(line, "    ") if line.strip() else "" for line in x["reply"].splitlines()))
    else:
        run_pipeline(cli, reset=args.reset)
        print("\nDone. Try `python3 demo.py filed` or `python3 demo.py ask logs`; `python3 demo.py cleanup` removes the demo data.")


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

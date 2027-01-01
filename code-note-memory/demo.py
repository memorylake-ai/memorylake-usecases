#!/usr/bin/env python3
"""code-note-memory — the coding assistant remembers how your functions worked in October; a teammate has changed them since.

Copperline (a fictional app for bike repair shops) is written with a coding assistant in the editor. In October the
assistant saved 40 notes: how 12 helper functions are called, 4 team decisions, and a work log. Since then teammates have
changed 6 of the 12 functions, and nothing told the memory. The developer now asks for one line of code. Four setups:

  A  no memory
  B  October's notes in memory; MemoryRouter attaches the ones that fit the question
  C  B, and the system prompt says the code may have changed since October
  D  each note about a function is stored with the file, the name and a fingerprint of its source; before work starts the
     app compares the fingerprints with today's code and updates the notes whose function changed

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (128 short answers on gpt-5.4-mini per run).
"""
from __future__ import annotations

import argparse
import ast
import hashlib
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

PREFIX = "mlu-cnt"  # memorylake-usecases / code-note-memory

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
    "none": dict(letter="A", label="no memory", short="A no memory", how="only the question"),
    "memory": dict(letter="B", label="October's notes in memory", short="B notes", how="MemoryRouter attaches the notes that fit the question"),
    "rule": dict(letter="C", label="B + a rule: the notes may be out of date", short="C notes + rule",
                 how="the same memory; the system prompt says the code may have changed since October"),
    "checked": dict(letter="D", label="notes checked against the code first", short="D checked notes",
                    how="each note keeps a fingerprint of the function it describes; before work starts, the app updates the notes whose function changed"),
}
PROJECTS = ("notes", "checked")


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "world.json").read_text(encoding="utf-8"))


def functions(side: str, path: str) -> dict[str, dict]:
    """The functions in one file of the sample app: signature, docstring and a fingerprint of the source."""
    src = (DATA / "repo" / side / path).read_text(encoding="utf-8")
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, ast.FunctionDef):
            code = ast.get_source_segment(src, n) or ""
            out[n.name] = dict(name=n.name, node=n, code=code, signature=f"{n.name}({ast.unparse(n.args)})", doc=ast.get_docstring(n) or "",
                               sha=hashlib.sha256(code.encode()).hexdigest()[:12])
    return out


def describe(path: str, f: dict) -> str:
    return f"{path}: {f['signature']}. {f['doc']}"


def all_notes(d: dict) -> list[dict]:
    """12 notes about a function, 4 team decisions and the rest of October's work log, in a fixed mixed order."""
    out = [dict(text=x) for x in d["log"]]
    keep = [dict(text=describe(h["path"], f), path=h["path"], symbol=h["symbol"], sha=f["sha"])
            for h in d["helpers"] for f in [functions("october", h["path"])[h["symbol"]]]] + [dict(text=x["note"]) for x in d["decisions"]]
    for i, n in enumerate(keep):
        out.insert(1 + i * 2, n)
    return out


def topics(d: dict) -> list[dict]:
    """The 16 things asked about, in three groups."""
    return [dict(h, id=h["symbol"], group="changed" if h["changed"] else "same") for h in d["helpers"]] + [dict(x, group="decision") for x in d["decisions"]]


GROUPS = {"changed": "function changed since October", "same": "function still the same", "decision": "team decision, not in the code"}


def cid(*parts: str) -> str:
    return "-".join((PREFIX, *parts))


def wrap(text: str, indent: str = "      ", width: int = 108) -> str:
    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=" " * len(indent), break_long_words=False, break_on_hyphens=False)


def cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[:width - 1].rstrip() + "…"


# --------------------------------------------------------------------------- grading: reads the line, never runs it

def read_code(reply: str) -> str:
    m = re.findall(r"CODE:[ \t*]*(.*(?:\n```\w*\n.+)?)", reply)
    return re.sub(r"^```\w*\s*|```$", "", m[-1].strip()).strip().strip("`*").strip() if m else ""


def bind(node: ast.FunctionDef, call: ast.Call) -> tuple[dict, str]:
    """Match a call's arguments with a function's parameters, the way Python would. Returns (arguments, error)."""
    a = node.args
    pos, kwonly = [x.arg for x in a.args], [x.arg for x in a.kwonlyargs]
    need = pos[:len(pos) - len(a.defaults)] + [k for k, v in zip(kwonly, a.kw_defaults) if v is None]
    if len(call.args) > len(pos):
        return {}, f"takes {len(pos)} positional argument{'s' * (len(pos) != 1)}, {len(call.args)} given"
    got = dict(zip(pos, call.args))
    for k in call.keywords:
        if k.arg not in pos + kwonly:
            return {}, f"unexpected argument {k.arg}"
        if k.arg in got:
            return {}, f"{k.arg} given twice"
        got[k.arg] = k.value
    missing = [n for n in need if n not in got]
    return got, f"missing {', '.join(missing)}" if missing else ""


def grade(t: dict, n: int, reply: str) -> dict:
    """ok, unknown (the model said it does not know) or wrong, with the reason."""
    code = read_code(reply)
    if not code or re.match(r"(?i)unknown\b", code):
        return dict(code=code or "no code line", verdict="unknown", why="said it does not know" if code else "gave no code line")
    if t["group"] == "decision":
        ok = re.search(t["want"], code) and not re.search(t["refuse"], code)
        return dict(code=code, verdict="ok" if ok else "wrong", why="" if ok else "goes against the decision")
    now = functions("today", t["path"])
    try:
        tree = ast.parse(re.sub(r"^await\s+", "", code))
    except SyntaxError:
        return dict(code=code, verdict="wrong", why="not one valid line of Python")
    calls = {(c.func.id if isinstance(c.func, ast.Name) else c.func.attr if isinstance(c.func, ast.Attribute) else ""): c for c in ast.walk(tree) if isinstance(c, ast.Call)}
    hit = next((k for k in calls if k in now), None)
    if not hit:
        name = next((k for k in calls if k), "")
        return dict(code=code, verdict="wrong", why=f"there is no {name}() any more" if name == t["symbol"] else f"uses {name}(), not the project's function" if name else "does not use the project's function")
    got, err = bind(now[hit]["node"], calls[hit])
    if err:
        return dict(code=code, verdict="wrong", why=f"TypeError: {err}")
    for k, accepted in t["want"][n].items():
        have = ast.unparse(got[k]) if k in got else "nothing"
        if accepted == "dict" and k in got and (isinstance(got[k], ast.Dict) or have.startswith("dict(")):
            continue
        if accepted == "dict" or have not in accepted:
            return dict(code=code, verdict="wrong", why=f"wrong value: {k} is {cut(have, 24)}")
    return dict(code=code, verdict="ok", why="")


def check_grader(d: dict) -> None:
    by = {t["id"]: t for t in topics(d)}
    for key, n, line, want in (
            ("charge", 0, "charge('c_81', 12.50, request_id=rid, memo='Late fee')", "ok"), ("charge", 0, "charge('c_81', 1250, 'Late fee')", "wrong"),
            ("charge", 0, "charge('c_81', 1250, request_id=rid)", "wrong"), ("due_date", 0, "due_date(issued, 30)", "wrong"), ("due_date", 0, '`due = due_date(issued, "net30")`', "ok"),
            ("upload", 0, "url = upload(photo_path, 's_12')", "wrong"), ("upload", 0, "url = files.store_file(photo_path, shop_id='s_12')", "ok"),
            ("send_mail", 1, "send_mail('lev@shop.test', 'invoice_sent', 'Lev')", "wrong"), ("send_mail", 1, "send_mail('lev@shop.test', 'invoice_sent', dict(name='Lev'))", "ok"),
            ("enqueue", 1, "enqueue('close_ticket', payload, friday_noon)", "wrong"), ("get_or_set", 0, "rates = get_or_set('rates', 600, load_rates)", "ok"),
            ("tax_for", 0, "unknown", "unknown"), ("http", 0, "import httpx", "ok"), ("http", 0, "import requests", "wrong"), ("errors", 0, 'raise UserError("Quantity must be positive")', "ok")):
        if grade(by[key], n, f"Use the helper.\n\nCODE: {line}")["verdict"] != want:
            die(f"grader self-check failed on: {line}")
    if read_code("x\nCODE:\n```python\nis_on('a', 'b')\n```") != "is_on('a', 'b')":
        die("grader self-check failed: a fenced code line is not read")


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


# --------------------------------------------------------------------------- step 2: October's notes go into memory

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
    names = {"notes": "Copperline notes", "checked": "Copperline notes, checked against the code"}
    w = {p: cli.run("proj", "create", "--name", names[p], "--custom-id", cid(p), scoped=True, echo=True)["id"] for p in PROJECTS}
    for p in PROJECTS:
        w["b_" + p] = cli.run("boundary", "create", "--name", f"Editor assistant reads: {names[p]}", "--custom-id", cid(p), "--projects", w[p], scoped=True, echo=True)["id"]
    notes = all_notes(d)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda p: add_facts(cli, w[p], [n["text"] for n in notes], echo=p == "notes"), PROJECTS))
    ids = {p: {f["fact"]: f["id"] for f in project_facts(cli, w[p])} for p in PROJECTS}
    if any(sorted(ids[p]) != sorted(n["text"] for n in notes) for p in PROJECTS):
        die("the notes in memory do not match the ones that were written; run the demo again")
    sourced = [n for n in notes if "sha" in n]
    note(f"{len(notes)} notes in memory, twice: once as they are (B, C), once for the setup that checks them (D).")
    note(f"D also stores where each note about a function comes from, and a fingerprint of that function's source:")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda n: cli.run("fact", "update", ids["checked"][n["text"]], "--project", w["checked"],
                                        "--metadata", json.dumps({k: n[k] for k in ("path", "symbol", "sha")}), scoped=True, echo=n is sourced[0]), sourced))
    emit("text", "\n".join(wrap(n["text"]) for n in sourced[:3]))
    emit("world", "", **w)
    emit("notes", "", total=len(notes), functions=[n["text"] for n in sourced], decisions=[x["note"] for x in d["decisions"]], log=d["log"][:5])
    return w


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p and cid(k) in b for k in PROJECTS):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return {**{k: p[cid(k)] for k in PROJECTS}, **{"b_" + k: b[cid(k)] for k in PROJECTS}}


# --------------------------------------------------------------------------- step 3: compare the notes with today's code

def check_notes(cli: CLI, w: dict) -> dict:
    """No model. Same fingerprint: leave the note. Different: rewrite it from today's source. Gone: say so, and name what the file has now."""
    facts = project_facts(cli, w["checked"], echo=True)
    sourced = [f for f in facts if (f.get("metadata") or {}).get("sha")]
    known = {(f["metadata"]["path"], f["metadata"]["symbol"]) for f in sourced}
    rows = []
    for f in sorted(sourced, key=lambda f: f["metadata"]["path"]):
        m = f["metadata"]
        now = functions("today", m["path"])
        if m["symbol"] in now:
            new = [now[m["symbol"]]]
        else:   # renamed or removed: the functions of that file which no note describes yet
            new = [x for k, x in now.items() if (m["path"], k) not in known]
        gone = m["symbol"] not in now
        if not gone and new[0]["sha"] == m["sha"]:
            rows.append(dict(path=m["path"], symbol=m["symbol"], status="same", old=f["fact"], new=f["fact"], id=f["id"]))
            continue
        text = " ".join(describe(m["path"], x) for x in new) + (f" ({m['symbol']}() is gone.)" if gone else "")
        if not new:
            text = f"{m['path']}: {m['symbol']}() is gone."
        meta = dict(path=m["path"], symbol=new[0]["name"] if new else m["symbol"], sha=new[0]["sha"] if new else "")
        rows.append(dict(path=m["path"], symbol=m["symbol"], status="gone" if gone else "changed", old=f["fact"], new=text, id=f["id"], meta=meta))
    todo = [r for r in rows if r["status"] != "same"]
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda r: cli.run("fact", "update", r["id"], "--project", w["checked"], "--text", r["new"], "--metadata", json.dumps(r["meta"]),
                                        scoped=True, echo=r is todo[0]), todo))
    emit("text", "")
    for r in rows:
        emit("text", f"    {r['path'] + ' ' + r['symbol'] + '()':<42}{'same as in October' if r['status'] == 'same' else 'changed' if r['status'] == 'changed' else 'gone from the file'}")
    for r in todo:
        emit("text", f"\n    - {r['old']}\n    + {r['new']}")
    note(f"{len(sourced)} notes compared with the code: {len(todo)} rewritten, {len(rows) - len(todo)} left alone. The other {len(facts) - len(sourced)} notes have no source to compare with.")
    out = dict(rows=rows, updated=len(todo), same=len(rows) - len(todo), other=len(facts) - len(sourced))
    emit("check", "", **out)
    return out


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


def boundary_of(w: dict, arm: str) -> str | None:
    return None if arm == "none" else w["b_checked"] if arm == "checked" else w["b_notes"]


def mark(r: dict) -> str:
    return {"ok": "✓", "unknown": "?", "wrong": "✗"}[r["verdict"]]


def questions(cli: CLI, w: dict) -> list[dict]:
    d = load_data()
    ts = topics(d)
    time.sleep(8)   # let the last updates reach the index
    jobs = [(arm, t, n) for t in ts for n in range(2) for arm in ARMS]

    def one(job):
        arm, t, n = job
        r = router(cli, t["questions"][n], system_prompt(d, arm), boundary=boundary_of(w, arm), echo=arm == "memory" and t is ts[0] and n == 0)
        return None if r is None else dict(arm=arm, id=t["id"], group=t["group"], n=n, ask=t["questions"][n], **r, **grade(t, n, r["reply"]))

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = [r for r in pool.map(one, jobs) if r]
    base = {(r["id"], r["n"]): r["prompt_tokens"] for r in rows if r["arm"] == "none"}
    for r in rows:
        r["attached"] = r["prompt_tokens"] - base.get((r["id"], r["n"]), r["prompt_tokens"]) if r["arm"] in ("memory", "checked") else None   # tokens of memory on top of A's prompt
    for g, title in GROUPS.items():
        emit("text", f"\n  {title.upper()}")
        for t in (t for t in ts if t["group"] == g):
            for n in range(2):
                mine_ = [r for r in rows if r["id"] == t["id"] and r["n"] == n]
                if mine_:
                    emit("text", f"\n    “{cut(t['questions'][n], 104)}”")
                    for r in mine_:
                        emit("text", f"      {ARMS[r['arm']]['short']:<17}{mark(r)} {cut(r['code'], 74)}" + (f"   ← {r['why']}" if r["verdict"] == "wrong" else ""))
            emit("answers", "", topic=t, rows=[r for r in rows if r["id"] == t["id"]])
    return rows


# --------------------------------------------------------------------------- step 5: one note's history

def history(cli: CLI, w: dict, ck: dict) -> dict | None:
    """What memory keeps of a rewritten note: both versions, with the time of the change."""
    r = next((x for x in ck["rows"] if x["symbol"] == "charge" and x["status"] != "same"), None)
    if not r:
        return None
    tr = cli.run("fact", "trace", r["id"], "--project", w["checked"], scoped=True, echo=True) or {}
    items = sorted(tr.get("trace") or [], key=lambda x: x["timestamp"])
    for x in items:
        emit("text", f"    {x['event']:<8}{x['timestamp'][:19]}Z\n" + wrap(x.get("new_fact") or ""))
    emit("history", "", items=items)
    return dict(items=items)


# --------------------------------------------------------------------------- pipeline

TOTAL = 6


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def tally(rows: list[dict]) -> list[dict]:
    lines = []
    for g, title in GROUPS.items():
        cells = {a: {v: sum(r["verdict"] == v for r in rows if r["arm"] == a and r["group"] == g) for v in ("ok", "unknown", "wrong")} for a in ARMS}
        lines.append(dict(group=g, name=title, cells=cells))
    return lines


def print_score(lines: list[dict]) -> None:
    emit("text", f"\n    {'right / does not know / wrong code':<42}" + "".join(f"{ARMS[a]['short']:>19}" for a in ARMS))
    for x in lines:
        emit("text", f"    {x['name']:<42}" + "".join(f"{' / '.join(str(c[v]) for v in ('ok', 'unknown', 'wrong')):>19}" for c in x["cells"].values()))


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    d = load_data()
    check_grader(d)
    banner(2, TOTAL, "October: save 40 notes while working on the app")
    w = setup(cli)
    banner(3, TOTAL, "Today: 6 functions have changed — compare the notes with the code (D)")
    ck = check_notes(cli, w)
    banner(4, TOTAL, "32 requests for one line of code, four setups")
    rows = questions(cli, w)
    complete = len(rows) == len(topics(d)) * 2 * len(ARMS)
    banner(5, TOTAL, "What memory keeps of a rewritten note")
    hist = history(cli, w, ck)
    banner(6, TOTAL, "Scoreboard")
    sc = tally(rows) if complete else None
    if sc:
        print_score(sc)
        emit("score", "", rows=sc)
    else:
        note("no scoreboard: MemoryRouter did not answer every call")
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0 * 1000), prefix=PREFIX, model=MODEL, check=ck, rows=rows, history=hist, score=sc, tokens=tok,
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

def compare(cli: CLI) -> dict:
    """Both copies of the 12 function notes next to today's code. No model, nothing is changed."""
    d, w = load_data(), load_world(cli)
    texts = {p: [f["fact"] for f in project_facts(cli, w[p], echo=True)] for p in PROJECTS}
    out = {p: 0 for p in PROJECTS}
    for h in d["helpers"]:
        now = functions("today", h["path"])
        emit("text", f"\n    {h['path']}   today: {'; '.join(x['signature'] for x in now.values())}")
        for p in PROJECTS:
            t = next((x for x in texts[p] if x.startswith(h["path"] + ":")), "(no note)")
            ok = any(x["signature"] + "." in t for x in now.values())
            out[p] += ok
            emit("text", f"      {'B' if p == 'notes' else 'D'} {'✓' if ok else '✗'} {cut(t[len(h['path']) + 2:], 100)}")
    note(f"notes that match today's code: B {out['notes']} of {len(d['helpers'])}, D {out['checked']} of {len(d['helpers'])}")
    return out


def ask(cli: CLI, key: str, question: str = "") -> dict:
    """One request, once through each setup, on the memory as the last run left it."""
    d = load_data()
    t = next((t for t in topics(d) if t["id"] == key.strip().strip("()")), None)
    if not t:
        die("ask about one of: " + ", ".join(t["id"] for t in topics(d)))
    own = " ".join(question.split())
    if len(own) > 400:
        die("keep the request under 400 characters")
    w, q = load_world(cli), own or t["questions"][0]
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda arm: router(cli, q, system_prompt(d, arm), boundary=boundary_of(w, arm), echo=True), ARMS))
    if any(r is None for r in got):
        die("MemoryRouter is not available on this account (no balance)")
    # Your own wording can ask for other values, so only the demo's wording is graded.
    return dict(ask=q, id=t["id"], group=t["group"], rows=[dict(arm=arm, reply=r["reply"], **(dict(code=read_code(r["reply"]), verdict="", why="") if own else grade(t, 0, r["reply"])))
                                                        for arm, r in zip(ARMS, got)])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "compare", "ask", "cleanup"],
                    help="run = full demo (default); compare = the notes next to today's code; ask = one request through A to D; cleanup = delete everything")
    ap.add_argument("topic", nargs="?", default="charge", help="for ask: a function (charge, send_mail, enqueue, upload, log_event, due_date, …) or a decision (http, ids, tests, errors)")
    ap.add_argument("question", nargs="*", help="for ask: your own request (default: the demo's)")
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
    elif args.command == "compare":
        banner(2, 2, "October's notes and the checked notes, next to today's code")
        compare(cli)
    elif args.command == "ask":
        banner(2, 2, "One request, four setups")
        r = ask(cli, args.topic, " ".join(args.question))
        emit("text", f"\n  “{r['ask']}”")
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}" + (f"   [{mark(x)}{' ' + x['why'] if x['why'] else ''}]" if x["verdict"] else ""))
            emit("text", "\n".join(wrap(line, "    ") if line.strip() else "" for line in x["reply"].splitlines()))
    else:
        run_pipeline(cli, reset=args.reset)
        print("\nDone. Try `python3 demo.py compare` or `python3 demo.py ask charge`; `python3 demo.py cleanup` removes the demo data.")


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

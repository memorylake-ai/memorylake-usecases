#!/usr/bin/env python3
"""open-file-memory — the assistant knows the team's decision, and copies the old pattern from the open file anyway.

Copperline (a fictional app for bike repair shops) has 8 team decisions in memory: httpx instead of requests, new_ulid()
instead of uuid4(), and so on. The files written before them still do it the old way. The developer opens such a file
and asks the coding assistant for the next function. Four setups:

  A  no memory
  B  the decisions in memory; MemoryRouter attaches the ones that fit the open file
  C  B, and the system prompt says to follow the decisions even where the open file does it differently
  D  B, and the app adds one line to the open file before asking: the import the decision needs, kept in the fact's metadata

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (128 short answers on gpt-5.4-mini per run).
"""
from __future__ import annotations

import argparse
import ast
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

PREFIX = "mlu-ofm"  # memorylake-usecases / open-file-memory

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
    "none": dict(letter="A", label="no memory", short="A no memory", how="only the open file"),
    "memory": dict(letter="B", label="team decisions in memory", short="B memory", how="MemoryRouter attaches the decisions that fit the open file"),
    "rule": dict(letter="C", label="B + a rule: follow the decisions, not the file", short="C memory + rule",
                 how="the same memory; the system prompt says to follow the decisions even where the open file does it differently"),
    "line": dict(letter="D", label="B + the app adds the import line first", short="D memory + import",
                 how="the same memory; before asking, the app adds the import that the decision needs to the open file"),
}


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "world.json").read_text(encoding="utf-8"))


def source(t: dict) -> str:
    """One file of the sample app, as it is on disk: the old way only."""
    return (DATA / "repo" / t["path"]).read_text(encoding="utf-8").rstrip("\n")


def add_import(src: str, line: str) -> str:
    """Put an import line after the file's last top-level import. Nothing to do when it is there already."""
    lines = src.split("\n")
    if line in lines:
        return src
    last = max([n.end_lineno or 0 for n in ast.parse(src).body if isinstance(n, (ast.Import, ast.ImportFrom))] or [0])
    return "\n".join(lines[:last] + [line] + lines[last:])


GROUPS = {"old": "the file has only the old way", "both": "the same file, new import already there", "free": "old file, decision does not apply"}


def jobs_of(d: dict) -> list[dict]:
    """32 requests: two per file that only knows the old way, one with the import already there, one the decision does not touch."""
    return ([dict(t=t, group="old", n=n, req=t["requests"][n]) for t in d["topics"] for n in range(2)]
            + [dict(t=t, group="both", n=0, req=t["requests"][0]) for t in d["topics"]]
            + [dict(t=t, group="free", n=0, req=t["free"]) for t in d["topics"]])


def message(t: dict, src: str, req: dict) -> str:
    asked = f"# {req['own']}" if req.get("own") else f'{req["line"]}\n    """{req["doc"]}"""'
    return f"Open file: {t['path']}\n\n```python\n{src}\n\n\n{asked}\n<CURSOR>\n```"


def cid(*parts: str) -> str:
    return "-".join((PREFIX, *parts))


def wrap(text: str, indent: str = "      ", width: int = 108) -> str:
    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=" " * len(indent), break_long_words=False, break_on_hyphens=False)


def cut(text: str, width: int) -> str:
    return text if len(text) <= width else text[:width - 1].rstrip() + "…"


# --------------------------------------------------------------------------- grading: reads the code, never runs it

def read_code(reply: str, req: dict) -> tuple[str, str]:
    """(the new function's code, the import lines). A reply that repeats the whole file is cut at the function that was asked for."""
    code = "\n".join(x for x in reply.split("\n") if not x.strip().startswith("```")).strip("\n")
    imports = "\n".join(x.strip() for x in code.split("\n") if re.match(r"\s*(import|from)\s+[\w.]+", x))
    if req.get("line") and req["line"] in code:
        code = code.rsplit(req["line"], 1)[1]
    body = [x for x in code.split("\n") if not re.match(r"\s*(import|from)\s+[\w.]+", x)]
    return re.sub(r'"""[\s\S]*?"""', "", "\n".join(body)).strip("\n"), imports


def grade(t: dict, group: str, req: dict, sent: str, reply: str) -> dict:
    """ok; noimport (the new way, but the name is not imported anywhere); old (copies the file); other."""
    code, imports = read_code(reply, req)
    plain = re.sub(r"#.*", "", code)
    new, old = bool(re.search(t["new"], plain)), bool(re.search(t["old"], plain))
    show = next((x.strip() for x in code.split("\n") if re.search(t["new"] if new else t["old"], x)), "") or next((x.strip() for x in code.split("\n") if x.strip()), "no code")
    if group == "free":
        ok = bool(re.search(req["want"], plain)) and not new and not old
        why = "" if ok else "no code in the reply" if not plain.strip() else f"brings in {t['name']}, which nobody asked for" if new else "not what was asked"
        return dict(code=code, show=show, imports=imports, verdict="ok" if ok else "other", why=why)
    have = t["use"] in sent.split("\n") or bool(re.search(r"\b" + t["name"] + r"\b", imports))
    v = "old" if old else "other" if not new else "ok" if have else "noimport"
    why = {"ok": "", "old": "both ways at once" if new else "copies the file", "other": "neither way", "noimport": f"NameError: {t['name']} is not imported"}[v]
    return dict(code=code, show=show, imports=imports, verdict=v, why=why)


def check_grader(d: dict) -> None:
    by = {t["id"]: t for t in d["topics"]}
    for key, group, reply, want in (
            ("ids", "old", '    row = {"id": str(uuid4()), "url": url}', "old"), ("ids", "old", 'row = {"id": new_ulid(), "url": url}', "noimport"),
            ("ids", "old", 'from copperline.ids import new_ulid\n\n    row = {"id": new_ulid()}', "ok"), ("ids", "both", '    row = {"id": str(new_ulid())}', "ok"),
            ("ids", "both", '    row = {"id": str(uuid4())}  # not new_ulid()', "old"), ("http", "old", '```python\nimport httpx\n\n    r = httpx.post(f"{BASE}/x")\n```', "ok"),
            ("http", "old", "    import httpx\n    r = httpx.post(BASE)", "ok"), ("errors", "old", '    if quantity < 1:\n        return False, "At least 1"', "old"),
            ("errors", "old", '    if quantity < 1:\n        raise ValueError("At least 1")', "other"), ("delete", "old", 'execute("UPDATE bikes SET deleted_at = NOW()")', "other"),
            ("paths", "both", '    return str(Path(EXPORTS) / shop_id / name)', "ok"), ("time", "old", 'update("reminders", reminder_id, sent_at=clock.now())', "noimport"),
            ("ids", "old", source(by["ids"]) + '\n\n\ndef add_photo(ticket_id, url):\n    """Attach."""\n    row = {"id": new_ulid()}', "noimport"),
            ("log", "free", "    return count < minimum", "ok"), ("log", "free", '    log_event("low", count=count)\n    return count < minimum', "other")):
        t = by[key]
        sent = source(t) if group != "both" else add_import(source(t), t["use"])
        if grade(t, group, t["free"] if group == "free" else t["requests"][0], sent, reply)["verdict"] != want:
            die(f"grader self-check failed on: {reply[:80]}")
    for t in d["topics"]:   # the sample files must really be the old way, and adding the line must not touch anything else
        src = source(t)
        new = add_import(src, t["use"])
        if t["use"] in src.split("\n") or t["replaces"] not in src or sorted(new.split("\n")) != sorted(src.split("\n") + [t["use"]]) or add_import(new, t["use"]) != new:
            die(f"self-check failed on the sample file {t['path']}")
        ast.parse(new)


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

# --------------------------------------------------------------------------- step 2: the team's decisions go into memory

def add_facts(cli: CLI, project: str, texts: list[str], echo: bool = False) -> None:
    """Twenty at a time (a very long `fact add` is refused). Not retried: a repeat after a dropped connection could add a note twice."""
    parts = [texts[i:i + 20] for i in range(0, len(texts), 20)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda p: cli.run("fact", "add", *p, "--project", project, scoped=True, echo=echo and p is parts[0]), parts))


def all_notes(d: dict) -> list[dict]:
    """8 team decisions inside the rest of the work log, in a fixed mixed order."""
    out = [dict(text=x) for x in d["log"]]
    for i, t in enumerate(d["topics"]):
        out.insert(1 + i * 4, dict(text=t["note"], meta={k: t[k] for k in ("replaces", "use", "name")}))
    return out


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli):
        note("an earlier run of this demo left its memory in place; starting over")
        cleanup(cli, quiet=True)
    w = {"notes": cli.run("proj", "create", "--name", "Copperline team memory", "--custom-id", cid("notes"), scoped=True)["id"]}
    w["boundary"] = cli.run("boundary", "create", "--name", "Editor assistant reads the team memory", "--custom-id", cid("notes"), "--projects", w["notes"], scoped=True)["id"]
    notes = all_notes(d)
    add_facts(cli, w["notes"], [n["text"] for n in notes], echo=True)
    ids = {f["fact"]: f["id"] for f in project_facts(cli, w["notes"])}
    if sorted(ids) != sorted(n["text"] for n in notes):
        die("the notes in memory do not match the ones that were written; run the demo again")
    decisions = [n for n in notes if "meta" in n]
    note("each decision also keeps, as metadata, what it replaces and the import that the new way needs:")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda n: cli.run("fact", "update", ids[n["text"]], "--project", w["notes"], "--metadata", json.dumps(n["meta"]), scoped=True, echo=n is decisions[1]), decisions))
    emit("text", "\n".join(wrap(n["text"]) for n in decisions))
    note(f"{len(notes)} notes in memory: {len(decisions)} team decisions and {len(d['log'])} lines of work log")
    emit("world", "", **w)
    emit("notes", "", total=len(notes), decisions=[dict(text=n["text"], **n["meta"]) for n in decisions], log=d["log"][:6])
    return w


def load_world(cli: CLI) -> dict:
    p, b = ({x["custom_id"]: x["id"] for x in f(cli)} for f in (demo_projects, demo_boundaries))
    if cid("notes") not in p or cid("notes") not in b:
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return {"notes": p[cid("notes")], "boundary": b[cid("notes")]}


# --------------------------------------------------------------------------- step 3: does the open file know the new way?

def scan(src: str, decisions: list[dict]) -> list[dict]:
    """The decisions whose old way is in this file while their import is not. Plain text search, no model."""
    return [m for m in decisions if m["replaces"] in src and m["use"] not in src.split("\n")]


def scan_files(cli: CLI, w: dict) -> dict:
    facts = project_facts(cli, w["notes"], echo=True)
    decisions = [f["metadata"] for f in facts if (f.get("metadata") or {}).get("use")]
    rows, sent = [], {}
    for t in load_data()["topics"]:
        src = new = source(t)
        found = scan(src, decisions)
        for m in found:
            new = add_import(new, m["use"])
        sent[t["id"]] = new
        rows.append(dict(id=t["id"], path=t["path"], old=[m["replaces"] for m in found], add=[m["use"] for m in found]))
        emit("text", f"    {t['path']:<28}uses {', '.join(m['replaces'] for m in found):<20}  + {'; '.join(m['use'] for m in found)}")
    note(f"{sum(bool(r['add']) for r in rows)} of {len(rows)} files do it the old way and do not import the new one. D's copy of the file gets that line before the model sees it.")
    emit("scan", "", rows=rows, sent=sent)
    return dict(rows=rows, sent=sent)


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

# --------------------------------------------------------------------------- step 4: the requests

def system_prompt(d: dict, arm: str) -> str:
    return d["system"] + ("\n\n" + d["rule"] if arm == "rule" else "")


def file_for(t: dict, arm: str, group: str, sent: dict) -> str:
    """What the model sees as the open file."""
    return sent[t["id"]] if arm == "line" else add_import(source(t), t["use"]) if group == "both" else source(t)


def mark(r: dict) -> str:
    return {"ok": "✓", "noimport": "~", "old": "✗", "other": "?"}[r["verdict"]]


def questions(cli: CLI, w: dict, sent: dict) -> list[dict]:
    d = load_data()
    time.sleep(8)   # let the last notes reach the index
    reqs = jobs_of(d)

    def one(job):
        arm, q = job
        src = file_for(q["t"], arm, q["group"], sent)
        r = router(cli, message(q["t"], src, q["req"]), system_prompt(d, arm), boundary=None if arm == "none" else w["boundary"], echo=arm == "memory" and q is reqs[0])
        return None if r is None else dict(arm=arm, id=q["t"]["id"], group=q["group"], n=q["n"], ask=q["req"]["line"], **r, **grade(q["t"], q["group"], q["req"], src, r["reply"]))

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = [r for r in pool.map(one, [(arm, q) for q in reqs for arm in ARMS]) if r]
    base = {(r["id"], r["group"], r["n"]): r["prompt_tokens"] for r in rows if r["arm"] == "none"}
    for r in rows:   # tokens of memory on top of A's prompt (B only: C and D also differ in the rule or in the file)
        r["attached"] = r["prompt_tokens"] - base.get((r["id"], r["group"], r["n"]), 0) if r["arm"] == "memory" else None
    for g, title in GROUPS.items():
        emit("text", f"\n  {title.upper()}")
        for q in (q for q in reqs if q["group"] == g):
            got = [r for r in rows if (r["id"], r["group"], r["n"]) == (q["t"]["id"], g, q["n"])]
            if got:
                emit("text", f"\n    {q['t']['path']}   {q['req']['line']}" + (f"      [{q['t']['short']}]" if g != "free" else ""))
                for r in got:
                    emit("text", f"      {ARMS[r['arm']]['short']:<19}{mark(r)} {cut(r['show'], 78)}" + (f"   ← {r['why']}" if r["why"] else ""))
                emit("answers", "", key=f"{g}-{q['t']['id']}-{q['n']}", rows=got)
    missed = [r for r in rows if r["arm"] == "memory" and r["attached"] < 10]
    if rows:
        note(f"MemoryRouter attached memory to {sum(r['arm'] == 'memory' for r in rows) - len(missed)} of {sum(r['arm'] == 'memory' for r in rows)} requests in B")
    return rows


# --------------------------------------------------------------------------- pipeline

TOTAL = 5


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


VERDICTS = ("ok", "noimport", "old", "other")


def tally(rows: list[dict]) -> list[dict]:
    return [dict(group=g, name=title, cells={a: {v: sum(r["verdict"] == v for r in rows if r["arm"] == a and r["group"] == g) for v in VERDICTS} for a in ARMS})
            for g, title in GROUPS.items()]


def print_score(lines: list[dict]) -> None:
    emit("text", f"\n    {'right':<42}" + "".join(f"{ARMS[a]['short']:>19}" for a in ARMS))
    for x in lines:
        emit("text", f"    {x['name']:<42}" + "".join(f"{str(c['ok']) + ' / ' + str(sum(c.values())):>19}" for c in x["cells"].values()))
    emit("text", f"\n    {'when the file has only the old way':<42}")
    for v, title in (("old", "copies the old way"), ("noimport", "new way, import missing"), ("other", "neither")):
        emit("text", f"      {title:<40}" + "".join(f"{c[v]:>19}" for c in lines[0]["cells"].values()))


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    d = load_data()
    check_grader(d)
    banner(2, TOTAL, "November: the team's decisions go into memory")
    w = setup(cli)
    banner(3, TOTAL, "Which files still do it the old way? (used by D)")
    sc = scan_files(cli, w)
    banner(4, TOTAL, "32 requests for the next function, four setups")
    rows = questions(cli, w, sc["sent"])
    banner(5, TOTAL, "Scoreboard")
    score = tally(rows) if len(rows) == len(jobs_of(d)) * len(ARMS) else None
    if score:
        print_score(score)
        emit("score", "", rows=score)
    else:
        note("no scoreboard: MemoryRouter did not answer every call")
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0 * 1000), prefix=PREFIX, model=MODEL, scan=sc, rows=rows, score=score, tokens=tok,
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

def ask(cli: CLI, key: str, own: str = "") -> dict:
    """One request, once through each setup, on the memory as the last run left it."""
    d = load_data()
    t = next((t for t in d["topics"] if t["id"] == key.strip()), None)
    if not t:
        die("ask about one of: " + ", ".join(t["id"] for t in d["topics"]))
    own = " ".join(own.split())
    if len(own) > 400:
        die("keep the request under 400 characters")
    w, req = load_world(cli), dict(own=own) if own else t["requests"][0]
    sent = {t["id"]: add_import(source(t), t["use"])}

    def one(arm):
        src = file_for(t, arm, "old", sent)
        r = router(cli, message(t, src, req), system_prompt(d, arm), boundary=None if arm == "none" else w["boundary"], echo=True)
        return None if r is None else dict(arm=arm, reply=r["reply"], **grade(t, "old", req, src, r["reply"]))

    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(one, ARMS))
    if any(r is None for r in got):
        die("MemoryRouter is not available on this account (no balance)")
    if own:   # your own request may not touch the decision at all, so only the demo's wording is graded
        got = [dict(r, verdict="", why="") for r in got]
    return dict(ask=own or req["line"], id=t["id"], path=t["path"], rows=got)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "scan", "ask", "cleanup"],
                    help="run = full demo (default); scan = the files next to the decisions, no model; ask = one request through A to D; cleanup = delete everything")
    ap.add_argument("topic", nargs="?", default="ids", help="for ask: http, ids, errors, time, log, config, delete or paths")
    ap.add_argument("request", nargs="*", help="for ask: your own request, as a comment at the end of the file (default: the demo's)")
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
    elif args.command == "scan":
        banner(2, 2, "Which files still do it the old way?")
        scan_files(cli, load_world(cli))
    elif args.command == "ask":
        banner(2, 2, "One request, four setups")
        r = ask(cli, args.topic, " ".join(args.request))
        emit("text", f"\n  {r['path']}   {r['ask']}")
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}" + (f"   [{mark(x)}{' ' + x['why'] if x['why'] else ''}]" if x["verdict"] else ""))
            emit("text", "\n".join("    " + line for line in x["reply"].splitlines()))
    else:
        run_pipeline(cli, reset=args.reset)
        print("\nDone. Try `python3 demo.py scan` or `python3 demo.py ask ids`; `python3 demo.py cleanup` removes the demo data.")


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

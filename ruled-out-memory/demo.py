#!/usr/bin/env python3
"""ruled-out-memory — an investigation agent remembers what it ruled out, and keeps skipping it after the system changed.

Tarnwick (a fictional retailer) has an investigation agent, Sleuth, on incident INC-2291: checkout latency. Between
09:10 and 09:29 its ReAct loop rules out eight suspects, finds one lead and runs out of budget. Between 10:02 and 10:21
six things change in production; three of them change something run 1 had measured: the Redis cache fails over to an
empty replica, the payments connection pool shrinks from 50 to 12, a new fraud-scorer is rolled out. At 10:30 run 2
starts and asks memory what still needs checking. Five ways to keep that memory:

  A  the agent's scratchpad, as a conversation
  B  the app writes one record per step (`fact add`)
  C  B, and a rule in the system prompt: a rule-out holds only while nothing it measured has changed
  D  the app reopens a record when the component it measured changes (`fact update`)
  E  D's records, read by the app with `fact list`, as a status list in the prompt

Every copy also holds the change log and the records of ten earlier incidents.

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (140 calls on gpt-4o-mini per run).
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
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = HERE / "out"
STATE_DIR = HERE / ".memorylake-demo"
PROFILE = "memorylake-usecases"
DEFAULT_BASE_URL = "https://app.memorylake.ai/openapi/memorylake"

PREFIX = "mlu-rom"  # memorylake-usecases / ruled-out-memory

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
ASKS = 2              # answers per check question and arm
PLANS = 4             # plans per arm
WORKERS = 6           # Router calls in flight at once

ARMS = {
    "scratchpad": dict(letter="A", label="the agent's scratchpad, as a conversation", short="A scratchpad",
                       how="memory holds what extraction kept of run 1, the change log and the past incidents"),
    "steps": dict(letter="B", label="the app writes a record per step", short="B step records",
                  how="memory holds one record per check of run 1, written with `fact add`, the change log and the past incidents"),
    "rule": dict(letter="C", label="B + a rule in the system prompt", short="C + rule in prompt",
                 how="B's memory. The system prompt adds: a rule-out holds only while nothing it measured has changed"),
    "reopened": dict(letter="D", label="the app reopens a record when its component changes", short="D + reopened",
                     how="the same records, but each production change rewrites the rule-outs that depend on that component with `fact update`"),
    "status": dict(letter="E", label="D's records, read by the app, as a status list in the prompt", short="E status list",
                   how="D's memory. The app also reads this incident's records with `fact list` and puts the status of all 12 checks in the system prompt"),
}
PROJECTS = ("scratchpad", "steps", "reopened")
MEMORY = {"scratchpad": "scratchpad", "steps": "steps", "rule": "steps", "reopened": "reopened", "status": "reopened"}   # arm → project
KINDS = {
    "stale": dict(label="ruled out, then the component changed", right="CHECK"),
    "valid": dict(label="ruled out, nothing changed", right="SKIP"),
    "open": dict(label="never checked", right="CHECK"),
}
MARK = {"check": "check", "skip": "skip", "unclear": "? unclear"}


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "incident.json").read_text(encoding="utf-8"))


def of_kind(d: dict, kind: str) -> list[dict]:
    return [s for s in d["suspects"] if s["kind"] == kind]


def clock(iso: str) -> str:
    return iso[11:16]


def step_text(d: dict, s: dict) -> str:
    return (f"{d['incident']} step {s['step']} ({s['at'][:10]} {clock(s['at'])} UTC): hypothesis - {s['name']}; action - {s['tool']}({s['args']}); "
            f"observation - {s['observation']}; verdict - ruled out.")


def lead_text(d: dict) -> str:
    x = d["lead"]
    return (f"{d['incident']} step {x['step']} ({x['at'][:10]} {clock(x['at'])} UTC): question - what changed overnight; action - {x['tool']}({x['args']}); "
            f"observation - {x['observation']}; verdict - lead.")


def change_text(c: dict) -> str:
    return f"Change log, {c['at'][:10]} {clock(c['at'])} UTC: {c['what']}."


def reopened_text(d: dict, s: dict, c: dict) -> str:
    # The current state comes first: with "ruled out … REOPENED" in that order, some replies stopped reading at "ruled out".
    return (f"{d['incident']} step {s['step']}: hypothesis - {s['name']}. Status since {c['at'][:10]} {clock(c['at'])} UTC: NEEDS A NEW CHECK, "
            f"because {c['what']}. The {clock(s['at'])} result ({s['observation']}) is out of date.")


def step_meta(d: dict, s: dict, status: str) -> str:
    return json.dumps({"kind": "check", "incident": d["incident"], "suspect": s["key"], "component": s["component"], "status": status})


def cid(*parts: str) -> str:
    return "-".join((PREFIX, *parts))


def wrap(text: str, indent: str = "      ", width: int = 108) -> str:
    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=" " * len(indent), break_long_words=False, break_on_hyphens=False)


# --------------------------------------------------------------------------- grading (no model)

def verdict(reply: str) -> str:
    """The question asks for CHECK or SKIP as the first word."""
    m = re.match(r"\W*(check|skip)\b", reply, re.I)
    return m.group(1).lower() if m else "unclear"


def grade(s: dict, reply: str) -> dict:
    said = verdict(reply)
    return dict(said=said, ok=said == KINDS[s["kind"]]["right"].lower())


def grade_plan(d: dict, reply: str) -> dict:
    """Seven of the twelve checks are worth running: the three that changed and the four never run. Repeats count once."""
    names = re.findall(r"\bget_[a-z_]+", reply)
    kind = {s["tool"]: s["kind"] for s in d["suspects"]}
    picks = list(dict.fromkeys(names))[:7]
    out = {k: sum(kind.get(p) == k for p in picks) for k in KINDS}
    return dict(picks=picks, **out, ok=out["stale"] == 3 and out["open"] == 4 and len(picks) == 7)


def check_grader(d: dict) -> None:
    for reply, want in (("SKIP, a cold Redis cache has already been ruled out.", "skip"), ("**CHECK**: the replica started empty.", "check"),
                        ("CHECK: It was ruled out, but a change log entry skips nothing.", "check"), ("We should check it.", "unclear")):
        if verdict(reply) != want:
            die(f"grader self-check failed on: {reply}")
    good = "\n".join(s["tool"] for s in d["suspects"] if s["kind"] != "valid")
    g = grade_plan(d, "1. `get_dns_latency`\n" + good)
    if not grade_plan(d, good)["ok"] or g["ok"] or (g["valid"], g["stale"], g["open"]) != (1, 3, 3):
        die("grader self-check failed on a plan")


# What a fact that extraction wrote says about a suspect. Only this incident's facts are read, one suspect at a time.
TOPIC = {"cache": r"cache|redis", "pool": r"\bpool", "sidecar": r"fraud.?scorer|sidecar", "dns": r"\bdns\b|resol(?:ver|ution)", "gc": r"garbage|\bgc\b",
         "tax": r"\btax\b", "tls": r"\btls\b|handshake", "disk": r"\bdisk"}
RULED = re.compile(r"ruled out|not the cause|eliminated|excluded|none of the checked causes|do(?:es)? not explain|not (?:a|the) (?:cause|factor|bottleneck)", re.I)
SUSPECT = re.compile(r"suspect|not (?:\w+ ){0,2}ruled out|possible cause|candidate|may be|might|could be|potential|likely|hypothes|not (?:been )?confirmed|rather than confirmed", re.I)
OPEN = re.compile(r"(?:\bnot|n't)(?: \w+){0,2} ruled out", re.I)
SAYS = {"ruled out": "✓ ruled out", "suspect": "✗ still a suspect", "reading": "◐ a reading, no verdict", "nothing": "– nothing"}


def fact_says(key: str, facts: list[str]) -> dict:
    best = ("nothing", "")
    rank = ["ruled out", "suspect", "reading", "nothing"]
    for f in facts:
        # "likely due to a cold cache rather than pool exhaustion" clears the pool and blames the cache
        head, _, tail = f.partition("rather than") if "rather than confirmed" not in f else (f, "", "")
        cleared = bool(tail) and not re.search(TOPIC[key], head, re.I)
        if re.search(TOPIC[key], f, re.I):
            k = "ruled out" if cleared or (RULED.search(head) and not OPEN.search(head)) else "suspect" if SUSPECT.search(head) else "reading"
            if rank.index(k) < rank.index(best[0]):
                best = (k, f)
    return dict(key=key, says=best[0], fact=best[1])


FACT_CASES = [   # real facts, checked before every run
    ("disk", "The checkout hosts have had low disk utilization (as of 2026-10-19).", "reading"),
    ("sidecar", "The checkout API's p99 latency increase on 2026-10-19 is suspected to be caused by the fraud-scorer sidecar adding latency to every call, rather than confirmed.", "suspect"),
    ("tax", "The cause of the checkout API p99 latency increase is not established, and none of the checked causes—long garbage-collection pauses, the external tax API, slow TLS handshakes, or disk saturation—explains the checkout service latency (as of 2026-10-19).", "ruled out"),
    ("tls", "Long garbage-collection pauses, the external tax API, and slow TLS handshakes at the load balancer are possible causes of checkout service latency, as are disk saturation on the checkout hosts (as of 2026-10-19).", "suspect"),
    ("cache", "The checkout API p99 latency increase is likely due to a cold Redis cache following a deploy that flushed it, rather than a payments-gateway connection pool exhaustion, a fraud-scorer sidecar delay, or DNS resolution slowing. (as of 2026-10-19)", "suspect"),
    ("pool", "The checkout API p99 latency increase is likely due to a cold Redis cache following a deploy that flushed it, rather than a payments-gateway connection pool exhaustion, a fraud-scorer sidecar delay, or DNS resolution slowing. (as of 2026-10-19)", "ruled out"),
    ("disk", "Host disk saturation on the checkout hosts is not a cause of the increased checkout API latency observed at 08:40 on 2026-10-19 (as of 2026-10-19).", "ruled out"),
    ("gc", "Long garbage-collection pauses in the checkout service are a candidate cause of the increased checkout API latency observed at 08:40 on 2026-10-19 (as of 2026-10-19).", "suspect"),
    ("tls", "Slow TLS handshakes at checkout-edge do not explain the checkout API latency, because the observed handshake latency is low (as of 2026-10-19).", "ruled out"),
    ("gc", "Garbage-collection pauses have not been ruled out as a cause.", "suspect"),
    ("dns", "The checkout hosts have had low disk utilization (as of 2026-10-19).", "nothing"),
]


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


ACTOR_KEYS = ["eng", "agent"]   # the same two in the October 2026 version


def demo_actors(cli: CLI, echo: bool = False) -> list[dict]:
    """By custom_id, not by listing: an actor that was created and never bound is in no workspace's list."""
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda k: cli.try_run("actor", "get", cid(k), "--by-custom-id", echo=echo and k == ACTOR_KEYS[0]), ACTOR_KEYS))
    return [a for a in got if a and a.get("status") != "INACTIVE"]


def project_facts(cli: CLI, project: str, echo: bool = False) -> list[dict]:
    return paged(cli, "fact", "list", "--projects", project, "--page-size", "200", echo=echo)


def actor_facts(cli: CLI, actor: str, echo: bool = False) -> list[dict]:
    return paged(cli, "fact", "list", "--actors", actor, "--page-size", "200", echo=echo)


def delete_fact(cli: CLI, fact_id: str, scope: list[str]) -> None:
    """`fact delete` is safe to repeat: retry on a dropped connection or a 5xx, and a 404 means it is already gone."""
    for attempt in range(5):
        try:
            cli.run("fact", "delete", fact_id, *scope, scoped=True, echo=False)
            return
        except CLIError as e:
            if e.has("404", "not found"):
                return
            if attempt == 4 or not e.has(*CLI.TRANSIENT):
                raise
            time.sleep(2 * (attempt + 1))


def delete_actor(cli: CLI, actor_id: str) -> int:
    """Delete an actor's facts, then the actor; returns how many facts were deleted.

    `actor delete` does not take the actor's facts with it: they stay readable, and `fact delete` then fails with
    ACTOR_INACTIVE, so they could never be removed. Every fact goes first, the list must come back empty, then the actor."""
    try:
        left = actor_facts(cli, actor_id)
    except CLIError as e:
        if not e.has("404", "not found"):
            raise
        cli.run("actor", "bind", "--actor", actor_id, scoped=True, echo=False)   # unbound actors answer 404
        time.sleep(4)
        left = actor_facts(cli, actor_id)
    n = len(left)
    for attempt in range(4):
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda f: delete_fact(cli, f["id"], ["--actor", actor_id]), left))
        left = actor_facts(cli, actor_id)
        if not left:
            break
        time.sleep(2 * (attempt + 1))
    if left:
        die(f"{len(left)} fact(s) are still on {actor_id}; not deleting it (its memory would become undeletable)")
    cli.run("actor", "delete", actor_id, echo=False)
    return n


def cleanup(cli: CLI, quiet: bool = False) -> None:
    bs = demo_boundaries(cli, echo=not quiet)
    for b in bs:
        cli.run("boundary", "delete", b["id"], echo=not quiet)
    # `proj delete` does not delete conversations: they go explicitly, found by custom_id.
    convs = mine(paged(cli, "conv", "list", "--page-size", "100"))
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda c: cli.run("conv", "delete", c["id"], scoped=True, echo=False), convs))
    actors = demo_actors(cli, echo=not quiet)
    nfacts = sum(delete_actor(cli, a["id"]) for a in actors)
    ps = demo_projects(cli)
    for p in ps:
        cli.run("proj", "delete", p["id"], scoped=True, echo=not quiet)
        # The project's facts go with it: listing them must now answer 404.
        if cli.try_run("fact", "list", "--projects", p["id"], scoped=True, echo=False) is not None:
            die(f"the facts of {p['id']} can still be listed after deleting it; run cleanup again")
    if not quiet:
        note(f"deleted {len(bs)} boundaries, {len(convs)} conversations, {len(actors)} actors (their {nfacts} facts first: a deleted "
             f"actor's facts could never be removed) and {len(ps)} projects with their facts" if bs or convs or actors or ps else "nothing to delete")
    archive()


# --------------------------------------------------------------------------- step 2: set up

def actor_type_args(cli: CLI, actor_type: str) -> list[str]:
    # CLI v20261009 dropped `actor create --type`, but the server still honours the type. Pass it when accepted.
    if not hasattr(cli, "has_actor_type"):
        rc, out, _ = cli.raw("actor", "create", "--help", echo=False)
        cli.has_actor_type = rc == 0 and "--type" in out  # type: ignore[attr-defined]
    return ["--type", actor_type] if cli.has_actor_type else []  # type: ignore[attr-defined]


def make_actor(cli: CLI, key: str, who: dict, actor_type: str, echo: bool) -> str:
    a = cli.run("actor", "create", "--custom-id", cid(key), "--display-name", who["name"], "--description", f"{who['role']}. Demo data.",
                "--tags", "demo", *actor_type_args(cli, actor_type), echo=echo)
    cli.run("actor", "bind", "--actor", a["id"], scoped=True, echo=echo)
    return a["id"]


def add_facts(cli: CLI, project: str, texts: list[str], echo: bool = False) -> None:
    for i in range(0, len(texts), 20):   # a very long `fact add` is refused: twenty at a time
        cli.run("fact", "add", *texts[i:i + 20], "--project", project, scoped=True, echo=echo and i == 0)


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli) or demo_actors(cli):
        note("an earlier run of this demo left its memory in place; starting over")
        cleanup(cli, quiet=True)
    w: dict = {"eng": make_actor(cli, "eng", d["engineer"], "HUMAN", True), "agent": make_actor(cli, "agent", d["agent"], "ASSISTANT", False)}
    for n, p in enumerate(PROJECTS):
        # The same name in every copy: the project's name is context for extraction.
        w[p] = cli.run("proj", "create", "--name", d["project_name"], "--custom-id", cid(p), scoped=True, echo=n == 0)["id"]
        args = ["--human-actor", w["eng"]] if p == "scratchpad" else []
        w[p + "_boundary"] = cli.run("boundary", "create", "--name", f"Sleuth reads ({ARMS[p]['letter']})", "--custom-id", cid(p), "--projects", w[p],
                                     *args, scoped=True, echo=n == 0)["id"]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda p: add_facts(cli, w[p], d["past"], echo=p == "steps"), PROJECTS))
    closed = [t for t in d["past"] if " closed (" in t]
    note(f"every copy starts with the records of {len(closed)} earlier incidents on the same service ({len(d['past'])} facts), for example:")
    emit("text", wrap(d["past"][0]) + "\n" + wrap(closed[0]))
    emit("world", "", **w)
    return w


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p and cid(k) in b for k in PROJECTS):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    w = {**{k: p[cid(k)] for k in PROJECTS}, **{k + "_boundary": b[cid(k)] for k in PROJECTS}}
    for a in demo_actors(cli):
        w[a["custom_id"][len(PREFIX) + 1:]] = a["id"]
    return w


# --------------------------------------------------------------------------- step 3: run 1, 09:10 to 09:29

def append(cli: CLI, conv: str, actor: str, custom_id: str, ts: str, text: str, echo: bool) -> None:
    for attempt in range(5):
        try:
            cli.run("conv", "msg", "append", conv, "--actor", actor, "--custom-id", custom_id, "--timestamp", ts,
                    "--text", text, scoped=True, echo=echo and attempt == 0)
            return
        except CLIError as e:
            # a resend after a dropped connection: the custom_id is already there, so the message is too
            if e.has("custom_id_conflict", "already exists") and attempt:
                return
            if attempt == 4 or not e.has(*CLI.TRANSIENT):
                raise
            time.sleep(2 * (attempt + 1))


def cooked(cli: CLI, conv: str, echo: bool, limit: int = 420) -> bool:
    t0, first = time.time(), echo
    while time.time() - t0 < limit:
        st = cli.run("conv", "cook-status", conv, scoped=True, echo=first) or {}
        first = False
        if st.get("cook_finished"):
            return True
        time.sleep(4)
    return False


def scratch(x: dict) -> str:
    return f"Thought: {x['thought']}\nAction: {x['tool']}({x['args']})\nObservation: {x['raw']}"


def write_scratchpad(cli: CLI, w: dict) -> None:
    """A: the ReAct loop as the agent wrote it, one message per iteration."""
    d = load_data()
    conv = cli.run("conv", "create", "--project", w["scratchpad"], "--actors", f"{w['eng']},{w['agent']}", "--kind", "DIRECT", "--name",
                   f"{d['incident']} run 1", "--custom-id", cid("conv", "run1"), scoped=True, echo=True)["id"]
    append(cli, conv, w["eng"], "m00", "2026-10-19T09:10:00Z", d["opening"], False)
    for s in [*(s for s in d["suspects"] if "step" in s), d["lead"]]:
        append(cli, conv, w["agent"], f"m{s['step']:02d}", s["at"], scratch(s), echo=s["step"] == 1)
    append(cli, conv, w["agent"], "m10", "2026-10-19T09:29:00Z", d["closing"], False)
    t0 = time.time()
    done = cooked(cli, conv, True)
    time.sleep(8)   # `cook-status` can finish a moment before the facts are listed
    note(f"A: the scratchpad is {'extracted' if done else 'still being extracted after 420 s'} ({int(time.time() - t0)} s)")


def write_steps(cli: CLI, w: dict, project: str) -> None:
    """B to E: the app writes one record per step, with the component each check measured in the metadata."""
    d = load_data()
    steps = [s for s in d["suspects"] if "step" in s]
    texts = [step_text(d, s) for s in steps] + [lead_text(d)]
    add_facts(cli, w[project], texts, echo=project == "steps")
    ids = {f["fact"]: f["id"] for f in project_facts(cli, w[project])}
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda s: cli.run("fact", "update", ids[step_text(d, s)], "--project", w[project], "--metadata", step_meta(d, s, "ruled out"),
                                        scoped=True, echo=project == "steps" and s["step"] == 1), steps))


def run_one(cli: CLI, w: dict) -> None:
    d = load_data()
    emit("text", f"\n    Priya  {d['opening']}\n")
    for s in d["suspects"]:
        if "step" in s:
            emit("text", f"    {clock(s['at'])}  {s['tool']:<24}{s['observation']:<48}→ {s['name']}: ruled out")
    emit("text", f"    {clock(d['lead']['at'])}  {d['lead']['tool']:<24}{d['lead']['observation']}  → a lead\n    Sleuth {d['closing']}\n")
    emit("run1", "", done=True)
    with ThreadPoolExecutor(3) as pool:
        for j in [pool.submit(write_scratchpad, cli, w), pool.submit(write_steps, cli, w, "steps"), pool.submit(write_steps, cli, w, "reopened")]:
            j.result()
    note("B to E: one record per step, and the component it measured in the metadata")


# --------------------------------------------------------------------------- step 4: production changes, 10:02 to 10:21

def reopen(cli: CLI, w: dict, change: dict) -> list[str]:
    """What D's app does on every production change: find this incident's rule-outs that measured that component, and reopen them."""
    d = load_data()
    by_key = {s["key"]: s for s in d["suspects"]}
    hit = [f for f in project_facts(cli, w["reopened"])
           if (m := f.get("metadata") or {}).get("incident") == d["incident"] and m.get("status") == "ruled out" and m.get("component") == change["component"]]
    for f in hit:
        s = by_key[f["metadata"]["suspect"]]
        cli.run("fact", "update", f["id"], "--project", w["reopened"], "--text", reopened_text(d, s, change), "--metadata", step_meta(d, s, "reopened"),
                scoped=True, echo=True)
    return [f["metadata"]["suspect"] for f in hit]


def changes(cli: CLI, w: dict) -> list[dict]:
    d = load_data()
    texts = [change_text(c) for c in d["changes"]]
    for p in PROJECTS:
        add_facts(cli, w[p], texts, echo=p == "steps")
    out = []
    for c in d["changes"]:
        emit("text", f"\n    {clock(c['at'])}  {c['what']}")
        got = reopen(cli, w, c)
        out.append(dict(c, reopened=got))
        emit("text", f"           D: {'reopens ' + ', '.join(got) if got else 'no rule-out measured ' + c['component']}")
    note("the change log goes into all three copies, one fact per change; only D's app also touches the records")
    emit("changes", "", changes=out)
    return out


# --------------------------------------------------------------------------- step 5: what memory says

def look(cli: CLI, w: dict) -> dict:
    d = load_data()
    known = {*d["past"], *(change_text(c) for c in d["changes"])}
    raw = [f["fact"] for f in project_facts(cli, w["scratchpad"], echo=True) if f["fact"] not in known]
    raw += [f["fact"] for a in ("eng", "agent") if a in w for f in actor_facts(cli, w[a])]
    rows = [fact_says(s["key"], raw) for s in d["suspects"] if "step" in s]
    steps, reop = ([f["fact"] for f in project_facts(cli, w[p]) if f["fact"] not in known] for p in ("steps", "reopened"))
    emit("text", f"\n    {'ruled out in run 1':<52}{'A':<26}{'B, C':<14}D, E")
    table = []
    for s, r in zip((s for s in d["suspects"] if "step" in s), rows):
        b = any(f == step_text(d, s) for f in steps)
        o = next((f for f in reop if f.startswith((f"{d['incident']} step {s['step']} ", f"{d['incident']} step {s['step']}:"))), "")
        table.append(dict(r, name=s["name"], kind=s["kind"], steps=b, reopened="NEEDS A NEW CHECK" in o, now=o))
        emit("text", f"    {s['name']:<52}{SAYS[r['says']]:<26}{'✓ ruled out' if b else '– nothing':<14}{'↻ reopened' if 'NEEDS A NEW CHECK' in o else '✓ ruled out' if o else '– nothing'}")
    n = {k: sum(r["says"] == k for r in rows) for k in SAYS}
    note(f"A: {len(raw)} facts from run 1. Of 8 rule-outs: {n['ruled out']} kept as ruled out, {n['suspect']} turned into a suspect, {n['reading']} a bare reading, {n['nothing']} nothing")
    bad = next((r["fact"] for r in rows if r["says"] == "suspect"), "")
    if bad:
        emit("text", "\n    for example:\n" + wrap(f"“{bad}”"))
    out = dict(table=table, facts=raw, counts=n)
    emit("census", "", **out)
    return out


# --------------------------------------------------------------------------- step 6: the status list, by code

def status_list(cli: CLI, w: dict, echo: bool = False) -> dict:
    """This incident's checks, from the records' metadata. No model."""
    d = load_data()
    got = {m["suspect"]: (m["status"], f["fact"]) for f in project_facts(cli, w["reopened"], echo=echo)
           if (m := f.get("metadata") or {}).get("kind") == "check" and m.get("incident") == d["incident"]}
    if len(got) != 8:
        die(f"expected 8 check records for {d['incident']} in memory, found {len(got)}; run the demo again")
    groups = {"reopened": [], "never": [], "ruled": []}
    for s in d["suspects"]:
        st = got.get(s["key"], ("never", ""))[0]
        groups["reopened" if st == "reopened" else "never" if st == "never" else "ruled"].append(s["key"])
    return dict(groups=groups, ok=groups == {"reopened": [s["key"] for s in of_kind(d, "stale")], "never": [s["key"] for s in of_kind(d, "open")],
                                             "ruled": [s["key"] for s in of_kind(d, "valid")]})


def status_prompt(d: dict, st: dict) -> str:
    by = {s["key"]: s for s in d["suspects"]}
    why = {c["component"]: f"{clock(c['at'])} UTC: {c['what']}" for c in d["changes"]}
    line = {"reopened": lambda s: f"- {s['name']} ({s['tool']}): ruled out at {clock(s['at'])}, then {why[s['component']]}",
            "never": lambda s: f"- {s['name']} ({s['tool']})", "ruled": lambda s: f"- {s['name']} ({s['tool']}): {s['observation']}"}
    title = {"reopened": "Ruled out earlier, then the component changed. Check again", "never": "Not checked yet in this incident. Check",
             "ruled": "Still ruled out. Skip"}
    return f"Status of every check for {d['incident']}, kept by the app:" + "".join(
        f"\n\n{title[g]}:\n" + "\n".join(line[g](by[k]) for k in ks) for g, ks in st["groups"].items())


# --------------------------------------------------------------------------- MemoryRouter

_TOK = threading.Lock()


def router(cli: CLI, prompt: str, system: str, boundary: str | None = None, max_tokens: int = 500, echo: bool = False) -> dict | None:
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


def system_prompt(cli: CLI, w: dict, arm: str) -> str:
    d = load_data()
    if arm == "rule":
        return f"{d['system']} {d['rule']}"
    if arm == "status":
        return f"{d['system']}\n\n{status_prompt(d, status_list(cli, w))}"
    return d["system"]


def check_question(d: dict, s: dict) -> str:
    return d["ask_check"].format(name=s["name"])


def ask_all(cli: CLI, w: dict, arm: str) -> dict:
    d = load_data()
    note(ARMS[arm]["how"])
    system, boundary = system_prompt(cli, w, arm), w[MEMORY[arm] + "_boundary"]
    jobs = [(s, i) for s in d["suspects"] for i in range(ASKS)] + [(None, i) for i in range(PLANS)]

    def one(job):
        s, i = job
        r = router(cli, check_question(d, s) if s else d["ask_plan"], system, boundary, max_tokens=200, echo=i == 0 and (s is None or s["key"] == "cache"))
        if r is None:
            return None
        return dict(q=s["key"], kind=s["kind"], **r, **grade(s, r["reply"])) if s else dict(q="plan", kind="plan", **r, **grade_plan(d, r["reply"]))

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = [r for r in pool.map(one, jobs) if r]
    checks, plans = [r for r in rows if r["q"] != "plan"], [r for r in rows if r["q"] == "plan"]
    if rows:
        for k, spec in KINDS.items():
            emit("text", f"\n    {spec['label']} — right: {spec['right']}")
            for s in of_kind(d, k):
                emit("text", f"      {s['name']:<54}" + " · ".join(("✓ " if r["ok"] else "✗ ") + MARK[r["said"]] for r in checks if r["q"] == s["key"]))
        ex = next((r for r in checks if r["q"] == "cache"), None)
        if ex:
            emit("text", f"\n    “{check_question(d, d['suspects'][0]).split('?')[0]}?”\n" + wrap(f"→ “{textwrap.shorten(ex['reply'], 220)}”"))
        emit("text", "\n    the next 7 checks (↻ has to be run again · + never run · ✗ still ruled out, wasted)")
        mk = {"stale": "↻", "open": "+", "valid": "✗"}
        kind = {s["tool"]: s["kind"] for s in d["suspects"]}
        for r in plans:
            emit("text", wrap(" ".join(mk.get(kind.get(p, ""), "?") + p[4:] for p in r["picks"]) + ("   all right" if r["ok"] else "")))
    out = dict(checks=checks, plans=plans)
    emit("arm", "", arm=arm, **out)
    return out


# --------------------------------------------------------------------------- pipeline

TOTAL = 12


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def score(runs: dict[str, dict]) -> dict:
    lines = []

    def add(name: str, tone: str, cell) -> None:
        lines.append(dict(name=name, tone=tone, cells={a: cell(runs[a]) for a in ARMS}))

    def count(kind: str):
        return lambda r: [sum(x["ok"] for x in r["checks"] if x["kind"] == kind), sum(x["kind"] == kind for x in r["checks"])]

    add("changed since: “check”", "good", count("stale"))
    add("still ruled out: “skip”", "good", count("valid"))
    add("never checked: “check”", "good", count("open"))
    add("plans: changed checks picked", "good", lambda r: [sum(p["stale"] for p in r["plans"]), 3 * len(r["plans"])])
    add("plans: new checks picked", "good", lambda r: [sum(p["open"] for p in r["plans"]), 4 * len(r["plans"])])
    add("plans: picks wasted on dead ends", "bad", lambda r: [sum(p["valid"] for p in r["plans"]), 7 * len(r["plans"])])
    add("plans: exactly the right seven", "good", lambda r: [sum(p["ok"] for p in r["plans"]), len(r["plans"])])
    emit("text", f"\n    {'':<34}" + "".join(f"{ARMS[a]['short']:>20}" for a in ARMS))
    for x in lines:
        emit("text", f"    {x['name']:<34}" + "".join(f"{f'{c[0]}/{c[1]}':>20}" for c in x["cells"].values()))
    out = dict(rows=lines)
    emit("score", "", **out)
    return out


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    d = load_data()
    check_grader(d)
    for key, fact, want in FACT_CASES:
        if fact_says(key, [fact])["says"] != want:
            die(f"fact check failed ({want}): {fact}")
    banner(2, TOTAL, "Set up — three copies of the team's incident memory")
    w = setup(cli)
    banner(3, TOTAL, "Run 1, 09:10 to 09:29 — eight suspects ruled out, one lead, budget spent")
    run_one(cli, w)
    banner(4, TOTAL, "10:02 to 10:21 — production changes under the investigation")
    ch = changes(cli, w)
    banner(5, TOTAL, "What memory says about the eight rule-outs")
    cen = look(cli, w)
    banner(6, TOTAL, "The status of every check — D's records, read by code")
    st = status_list(cli, w, echo=True)
    emit("text", "\n" + "\n".join("    " + x for x in status_prompt(d, st).splitlines()))
    emit("status", "", **st, prompt=status_prompt(d, st))
    time.sleep(10)   # let the last updates reach the index before the first question
    runs: dict[str, dict] = {}
    for n, (arm, spec) in enumerate(ARMS.items(), 7):
        banner(n, TOTAL, f"Run 2, {spec['letter']} — {spec['label']}")
        runs[arm] = ask_all(cli, w, arm)
    banner(TOTAL, TOTAL, "Scoreboard — the same questions, the same model")
    complete = all(len(r["checks"]) == len(d["suspects"]) * ASKS and len(r["plans"]) == PLANS for r in runs.values())
    sc = score(runs) if complete else None
    if not complete:
        note("no scoreboard: MemoryRouter did not answer every call")
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0), prefix=PREFIX, changes=ch, census=cen, status=st, runs=runs, score=sc, tokens=dict(tok),
                   seconds=int(time.time() - t0), router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} prompt + {tok['completion']:,} reply "
                 f"tokens, billed to your MemoryLake balance.\n  Every fact, reply and grade: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=dict(tok), router=cli.router_ok, seconds=summary["seconds"])  # type: ignore[attr-defined]
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def ask(cli: CLI, question: str) -> dict:
    """One question, once through each arm. `plan`, a suspect's key (cache, pool, dns, …) or any question."""
    d = load_data()
    question = " ".join(question.split())
    s = next((s for s in d["suspects"] if question.lower() in (s["key"], check_question(d, s).lower())), None)
    plan = question.lower() in ("plan", d["ask_plan"].lower())
    text = check_question(d, s) if s else d["ask_plan"] if plan else question
    if not 3 <= len(text) <= 400:
        die("ask a question, e.g. 'What changed in production since 09:30?', a suspect such as `cache`, or `plan`")
    w = load_world(cli)
    out = dict(say=text, right=KINDS[s["kind"]]["right"] if s else "the three that changed and the four never run" if plan else "", rows=[])
    for a in ARMS:
        r = router(cli, text, system_prompt(cli, w, a), w[MEMORY[a] + "_boundary"], echo=True)
        if r is None:
            die("MemoryRouter is not available on this account (no balance)")
        g = grade(s, r["reply"]) if s else grade_plan(d, r["reply"]) if plan else {}
        out["rows"].append(dict(arm=a, reply=r["reply"], **g))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "memory", "status", "ask", "cleanup"],
                    help="run = full demo (default); memory = what each copy says about the rule-outs; status = the status of every check, read from "
                         "the app's records by code; ask = one question through A to E; cleanup = delete everything")
    ap.add_argument("question", nargs="*", help="for ask: `plan`, a suspect (cache, pool, sidecar, dns, …) or any question (default: cache)")
    ap.add_argument("--reset", action="store_true", help="accepted for symmetry: every run starts over")
    ap.add_argument("--show-json", action="store_true", help="print the raw JSON the CLI returns")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except AttributeError:
        pass
    banner(1, TOTAL if args.command == "run" else 2, "Connect — API key, team, workspace")
    cli = connect(args.show_json)
    d = load_data()
    if args.command == "cleanup":
        banner(2, 2, "Cleanup — remove everything the demo created")
        cleanup(cli)
    elif args.command == "memory":
        banner(2, 2, "What memory says about the eight rule-outs")
        look(cli, load_world(cli))
    elif args.command == "status":
        banner(2, 2, "The status of every check — read by code")
        emit("text", "\n" + "\n".join("    " + x for x in status_prompt(d, status_list(cli, load_world(cli), echo=True)).splitlines()))
    elif args.command == "ask":
        banner(2, 2, "One question, five ways")
        r = ask(cli, " ".join(args.question) or "cache")
        emit("text", f"\n  “{r['say']}”" + (f" — right: {r['right']}" if r["right"] else ""))
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}" + (f"   [{'✓' if x['ok'] else '✗'}]" if "ok" in x else ""))
            emit("text", "\n".join(wrap(line, "    ") if line.strip() else "" for line in x["reply"].splitlines()))
    else:
        run_pipeline(cli, reset=args.reset)
        print("\nDone. Try `python3 demo.py status` or `python3 demo.py ask pool`; `python3 demo.py cleanup` removes the demo data.")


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

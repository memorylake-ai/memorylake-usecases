#!/usr/bin/env python3
"""
Response-chain memory: after an SDK upgrade to the Responses API's
`previous_response_id`, MemoryRouter only sees the new message — a MemoryLake demo
driven entirely by the `memorylake` CLI (https://github.com/memorylake-ai/memorylake-cli).

Story
-----
Larkfield Home (fictional) ships furniture.  Its packing assistant, Packbot, reads
customer notes through MemoryRouter: a boundary over one MemoryLake project that
holds six notes for each of six customers.

A packer names the order, then asks something short, the way people do:
  1. "I'm packing Lena Vos's order LK-5403 now."
  2. "Who do I call if nobody answers?"   (or: the gate code, the carrier, …)

Packbot v1 sent the whole conversation on every turn.  Packbot v2 moved to
`previous_response_id`: `store: true`, then only the new message, and the provider
keeps the history.

What it shows
-------------
  · v1, whole conversation in the request: the right customer's answer.
  · v2, `previous_response_id` + boundary: MemoryRouter can only search with what is in the
    request body.  For a short question that is nobody in particular, so it attaches every
    customer's note on that subject, or nothing.  With everyone's notes attached, Packbot
    often answers with another customer's.
  · A checker (the same words, told to copy out the attached memory) shows whose notes came.
  · The control: v2 without the boundary on turn 2.  Turn 1's memory is already in the
    provider's stored chain; the wrong answers come in with the second attachment.
  · The fix that keeps `previous_response_id`: put the customer into the new message.

Model output varies run to run; every reply is graded, and the README reports totals over
all runs, not the best one.

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a
MemoryLake API key.  Router calls are billed to your MemoryLake balance (126 calls on
gpt-4o-mini and 10 on claude-haiku-4-5 per run).  Turn-1 responses are stored on the
provider's side (`store: true`) and cannot be deleted through MemoryLake.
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

PREFIX = "mlu-rcm"  # memorylake-usecases / response-chain-memory

SYSTEM = ("You are Packbot, the packing assistant at Larkfield Home, a furniture shop. Packers tell you which order "
          "they are packing and ask about it. Answer in one or two short sentences using what you remember about our "
          "customers. If you do not know, say so.")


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



MODEL = dict(protocol="responses", model="gpt-4o-mini", label="gpt-4o-mini (OpenAI Responses API)")
CHECKER = dict(protocol="messages", model="claude-haiku-4-5", label="claude-haiku-4-5 (Anthropic Messages)")
WORKERS = 6  # Router calls in flight at once

ARMS = {
    "history": dict(label="v1 · whole conversation in the request", short="v1 history",
                    how="turn 2 sends turn 1 + Packbot's reply + the new message in `input`, with the boundary"),
    "chain": dict(label="v2 · previous_response_id", short="v2 chain",
                  how="turn 2 sends only the new message + `previous_response_id`, with the boundary"),
    "chain_bare": dict(label="v2 · previous_response_id, no boundary on turn 2", short="no boundary",
                       how="the same as v2, but turn 2 goes out without `--boundary`"),
    "chain_named": dict(label="v2 · previous_response_id, customer in the new message", short="named",
                        how="the same as v2, but the app puts the customer's name in front of the packer's words"),
}


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "customers.json").read_text(encoding="utf-8"))


def fact_texts(d: dict) -> list[str]:
    return [t.format(**c) for c in d["customers"] for t in d["fact_templates"]]


def cid(*parts: str) -> str:
    return "-".join([PREFIX, *parts])


def first_name(name: str) -> str:
    return name.split()[0]


def says(reply: str, key: str, value: str) -> bool:
    """Does the reply give this value? Gate codes and phone numbers are matched on the digits, delivery slots on the
    weekday, invoice addresses and carriers on the name itself."""
    text = reply.lower()
    if key in ("gate", "phone"):
        return bool(re.search(r"(?<!\d)" + value.split()[-1] + r"(?!\d)", text))
    if key == "slot":
        return value.split()[0].lower() in text
    return value.lower() in text


def grade(c: dict, d: dict, key: str, reply: str) -> dict:
    """Right = this customer's value and nobody else's. Wrong = another customer's value is in the reply."""
    own = says(reply, key, c[key])
    others = [o["name"] for o in d["customers"] if o["name"] != c["name"] and says(reply, key, o[key])]
    return dict(ok=own and not others, wrong=others, said=own)


# --------------------------------------------------------------------------- step 2: setup

def find_project(cli: CLI, echo: bool = False):
    return cli.try_run("proj", "get", cid("customers"), "--by-custom-id", scoped=True, echo=echo)


def demo_boundaries(cli: CLI, echo: bool = False) -> list[dict]:
    # `boundary get --by-custom-id` is not available: list and match the custom_id prefix.
    items, token = [], None
    while True:
        args = ["boundary", "list", "--page-size", "100"]
        if token:
            args += ["--continuation-token", token]
        page = cli.run(*args, scoped=True, echo=echo and token is None) or {}
        items += page.get("items") or []
        token = page.get("continuation_token")
        if not token:
            break
    return [b for b in items if (b.get("custom_id") or "").startswith(PREFIX + "-")]


def list_facts(cli: CLI, project: str, echo: bool = True) -> list[dict]:
    out, token = [], None
    while True:
        args = ["fact", "list", "--projects", project, "--page-size", "200"]
        if token:
            args += ["--continuation-token", token]
        page = cli.run(*args, scoped=True, echo=echo and token is None) or {}
        out += page.get("items") or []
        token = page.get("continuation_token")
        if not token:
            return out


def setup(cli: CLI) -> dict:
    old = find_project(cli, echo=True)
    if old is not None or demo_boundaries(cli):
        note("an earlier run left the customer notes in place; starting over with a fresh project")
        cleanup(cli, quiet=True)
    proj = cli.run("proj", "create", "--name", "Larkfield Home: customer delivery notes", "--custom-id", cid("customers"),
                   "--description", "Delivery and packing notes a packing assistant reads. Demo data.", scoped=True)
    note(f"created project “{proj['name']}” → {proj['id']}")
    # The one integration point: Packbot passes this boundary to MemoryRouter on every call.
    b = cli.run("boundary", "create", "--name", "Packbot", "--custom-id", cid("boundary"),
                "--projects", proj["id"], scoped=True)
    note(f"created boundary {b['id']} over the project")
    world = dict(project=proj["id"], boundary=b["id"])
    emit("world", "", **world)
    return world


def load_world(cli: CLI) -> dict:
    proj = find_project(cli)
    b = {x["custom_id"]: x for x in demo_boundaries(cli)}.get(cid("boundary"))
    if not (proj and b):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return dict(project=proj["id"], boundary=b["id"])


# --------------------------------------------------------------------------- step 3: what Packbot remembers

def store(cli: CLI, world: dict) -> list[str]:
    d = load_data()
    want = fact_texts(d)
    try:
        cli.run("fact", "add", "--project", world["project"], *want, scoped=True)
    except CLIError as e:
        if not e.has(*CLI.TRANSIENT):
            raise
        # `fact add` is not idempotent, so a dropped call is not retried blindly: add only what is still missing.
        have = {f["fact"] for f in list_facts(cli, world["project"], echo=False)}
        missing = [t for t in want if t not in have]
        note(f"`fact add` hit a network error; adding the {len(missing)} fact(s) still missing")
        if missing:
            cli.run("fact", "add", "--project", world["project"], *missing, scoped=True, echo=False)
    facts = [f["fact"] for f in list_facts(cli, world["project"])]
    if sorted(facts) != sorted(want):
        die(f"the project holds {len(facts)} facts, expected {len(want)}")
    note(f"stored {len(facts)} facts: {len(d['customers'])} customers × {len(d['fact_templates'])} notes each")
    emit("text", "\n" + "\n".join(f"   - {t}" for t in want))
    emit("memory", "", facts=want, customers=[c["name"] for c in d["customers"]])
    time.sleep(10)  # a new fact is in `fact list` at once; retrieval takes a few seconds to see it
    return facts


# --------------------------------------------------------------------------- MemoryRouter calls

_TOK = threading.Lock()


def router(cli: CLI, prompt: str, body: Path, boundary: str | None = None, max_tokens: int = 200,
           echo: bool = True, tool: dict = MODEL) -> dict | None:
    """One MemoryRouter call. For `responses`, `body` holds instructions, earlier input, store and
    previous_response_id; for the checker (`messages`), the system prompt and the earlier messages."""
    if not cli.router_ok:  # type: ignore[attr-defined]
        return None
    args = [tool["protocol"], prompt, "--model", tool["model"], "--max-tokens", str(max_tokens),
            "--temperature", "0", "--body", str(body.relative_to(HERE))]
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
                note("model replies are skipped. Top up in the console to see them.")
                emit("router_unavailable", "", reason=str(e)[:300])
            return None
        raise
    if not isinstance(res, dict):
        die(f"unexpected router reply: {str(res)[:200]}")
    if tool["protocol"] == "messages":
        text = "".join(b.get("text", "") for b in res.get("content") or [] if b.get("type") == "text")
    else:
        text = "".join(c.get("text", "") for o in res.get("output") or [] if o.get("type") == "message"
                       for c in o.get("content") or [] if c.get("type") == "output_text")
    u = res.get("usage") or {}
    with _TOK:
        cli.tokens["prompt"] += u.get("input_tokens", 0)  # type: ignore[attr-defined]
        cli.tokens["completion"] += u.get("output_tokens", 0)  # type: ignore[attr-defined]
        cli.tokens["calls"] += 1  # type: ignore[attr-defined]
    return dict(id=res.get("id"), reply=text.strip(), input_tokens=u.get("input_tokens", 0),
                seconds=round(time.time() - t0, 1))


def write_body(name: str, instructions: str, input_: list[dict], store: bool = False,
               previous: str | None = None) -> Path:
    OUT.mkdir(exist_ok=True)
    path = OUT / f"body-{name}.json"
    body = {"model": MODEL["model"], "instructions": instructions, "input": input_, "store": store}
    if previous:
        body["previous_response_id"] = previous
    path.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def turn1(cli: CLI, world: dict, i: int, c: dict, d: dict) -> dict:
    say = d["turn1"].format(**c)
    body = write_body(f"turn1-{i}", SYSTEM, [], store=True)
    r = router(cli, say, body, boundary=world["boundary"], echo=i == 0)
    return dict(customer=c["name"], say=say, id=r and r["id"], reply=r["reply"] if r else "")


def words(arm: str, c: dict, q: dict, d: dict) -> str:
    return d["named"].format(name=c["name"], ask=q["ask"]) if arm == "chain_named" else q["ask"]


def turn2(cli: CLI, world: dict, arm: str, i: int, c: dict, q: dict, d: dict, first: dict, echo: bool = False) -> dict | None:
    name = f"{arm}-{q['key']}-{i}"
    if arm == "history":
        body = write_body(name, SYSTEM, [{"role": "user", "content": first["say"]},
                                         {"role": "assistant", "content": first["reply"] or "(no reply)"}])
    else:
        body = write_body(name, SYSTEM, [], previous=first["id"])
    return router(cli, words(arm, c, q, d), body, boundary=None if arm == "chain_bare" else world["boundary"], echo=echo)


def cell(g: dict | None) -> str:
    """One cell of the grid: ✓, ✗ and whose value it was, or – when the reply gives nobody's."""
    if g is None:
        return "·"
    if g["ok"]:
        return "✓"
    return "✗ " + "+".join(first_name(w) for w in g["wrong"][:2]) + ("+…" if len(g["wrong"]) > 2 else "") if g["wrong"] else "–"


def second_turns(cli: CLI, world: dict, arm: str, firsts: list[dict], d: dict) -> list[dict]:
    custs, qs = d["customers"], d["questions"]
    jobs = [(q, i) for q in qs for i in range(len(custs))]
    with ThreadPoolExecutor(WORKERS) as pool:
        res = list(pool.map(lambda j: turn2(cli, world, arm, j[1], custs[j[1]], j[0], d, firsts[j[1]],
                                            echo=j[1] == 0 and j[0] is qs[0]), jobs))
    rows = []
    for (q, i), r in zip(jobs, res):
        c = custs[i]
        rows.append(dict(arm=arm, customer=c["name"], order=c["order"], key=q["key"], say=words(arm, c, q, d),
                         reply=r["reply"] if r else "", input_tokens=r and r["input_tokens"],
                         grade=grade(c, d, q["key"], r["reply"]) if r else None))
    emit("text", grid(rows, d))
    emit("turns", "", arm=arm, rows=rows)
    got = [r for r in rows if r["grade"]]
    if got:
        emit("text", f"\n    {tally(rows)}")
    return rows


def tally(rows: list[dict]) -> str:
    got = [r["grade"] for r in rows if r["grade"]]
    wrong, none = sum(bool(g["wrong"]) for g in got), sum(not g["ok"] and not g["wrong"] for g in got)
    return (f"{sum(g['ok'] for g in got)}/{len(got)} right"
            + (f" · {wrong} with another customer's answer" if wrong else "") + (f" · {none} without an answer" if none else ""))


def grid(rows: list[dict], d: dict) -> str:
    at = {(r["customer"], r["key"]): r for r in rows}
    out = [f"\n    {'order':<15}" + "".join(f"{q['short']:<15}" for q in d["questions"])]
    for c in d["customers"]:
        out.append(f"    {c['name']:<15}" + "".join(f"{cell(at[c['name'], q['key']]['grade']):<15}" for q in d["questions"]).rstrip())
    return "\n".join(out)


def show_wrong(rows: list[dict], limit: int = 6) -> None:
    bad = [r for r in rows if r["grade"] and r["grade"]["wrong"]]
    if not bad:
        return
    emit("text", f"\n  Some of the wrong ones, word for word ({min(limit, len(bad))} of {len(bad)}):")
    step = max(1, len(bad) // limit)
    for r in bad[::step][:limit]:
        emit("text", f"    packing {r['customer']}'s order — “{r['say']}”\n      ✗ {textwrap.shorten(r['reply'], 110)}")


# --------------------------------------------------------------------------- step 7: what MemoryRouter attached

CHECK_SYSTEM = ("Before answering, copy out verbatim, inside triple backticks, every remembered entry you were given "
                "(each line that starts with '- '). If you were given none, write NONE. Then answer the question in one sentence.")


def attached_notes(reply: str, d: dict) -> list[str]:
    """The stored notes the checker quoted. Lines that match no stored note are dropped: with nothing attached, a model
    asked to copy its memory sometimes makes entries up."""
    flat = re.sub(r"\s+", " ", reply)
    return [t for t in fact_texts(d) if t in flat]


def whose(notes: list[str], d: dict) -> list[str]:
    return [c["name"] for c in d["customers"] if any(n.startswith(c["name"] + " (") for n in notes)]


def checker_call(cli: CLI, world: dict, name: str, history: list[dict], say: str, echo: bool = False) -> dict | None:
    """Send Claude the words MemoryRouter saw on turn 2, through the same boundary, told (in the system prompt) to copy
    out the memory first. v2's request body holds only the new message (the history lives with the provider, where
    MemoryRouter cannot read it), so the checker gets only the new message too."""
    OUT.mkdir(exist_ok=True)
    path = OUT / f"body-{name}.json"
    path.write_text(json.dumps({"model": CHECKER["model"], "system": CHECK_SYSTEM, "messages": history},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    r = router(cli, say, path, boundary=world["boundary"], max_tokens=2000, echo=echo, tool=CHECKER)
    if r is None:
        return None
    d = load_data()
    notes = attached_notes(r["reply"], d)
    return dict(notes=notes, whose=whose(notes, d))


def check(cli: CLI, world: dict, firsts: list[dict], d: dict) -> list[dict]:
    """v2: one call per question (the body is the same for all six orders). v1: Lena Vos's order, for each question."""
    i = next(n for n, c in enumerate(d["customers"]) if c["name"] == "Lena Vos")
    f, qs = firsts[i], d["questions"]
    hist = [{"role": "user", "content": f["say"]}, {"role": "assistant", "content": f["reply"] or "(no reply)"}]
    jobs = [("chain", q) for q in qs] + [("history", q) for q in qs]

    def go(job):
        arm, q = job
        return checker_call(cli, world, f"check-{arm}-{q['key']}", hist if arm == "history" else [], q["ask"],
                            echo=arm == "chain" and q is qs[0])

    with ThreadPoolExecutor(WORKERS) as pool:
        res = list(pool.map(go, jobs))
    if any(r is None for r in res):
        return []
    return [dict(key=q["key"], ask=q["ask"], order="Lena Vos", chain=res[n], history=res[n + len(qs)]) for n, q in enumerate(qs)]


def show_check(row: dict) -> str:
    def names(x: dict) -> str:
        return (", ".join(first_name(n) for n in x["whose"]) + f" ({len(x['notes'])})") if x["notes"] else "nobody's (0)"
    return f"    {row['ask']:<34} v1: {names(row['history']):<14} v2: {names(row['chain'])}"


# --------------------------------------------------------------------------- pipeline

TOTAL = 9


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def extra_tokens(runs: dict[str, list[dict]]) -> list[int]:
    """v2 with the boundary minus the same call without it: what MemoryRouter added to the prompt, call by call."""
    return [a["input_tokens"] - b["input_tokens"] for a, b in zip(runs["chain"], runs["chain_bare"])
            if a["input_tokens"] and b["input_tokens"]]


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    d = load_data()
    custs, qs = d["customers"], d["questions"]
    banner(2, TOTAL, "Set up — one memory project and one boundary Packbot passes to MemoryRouter")
    world = setup(cli)

    banner(3, TOTAL, "What Packbot remembers — six notes per customer")
    stored = store(cli, world)

    banner(4, TOTAL, "Turn 1 — the packer names the order (stored on the provider's side: store: true)")
    note("the same first turn feeds every version below, so only the second turn differs")
    with ThreadPoolExecutor(WORKERS) as pool:
        firsts = list(pool.map(lambda i: turn1(cli, world, i, custs[i], d), range(len(custs))))
    for f in firsts:
        emit("text", f"    Packer: {f['say']}\n      Packbot: {textwrap.shorten(f['reply'], 90)}")
        emit("first", "", **f)
    if cli.router_ok and not all(f["id"] for f in firsts):  # type: ignore[attr-defined]
        die("turn 1 did not come back with a response id")
    emit("text", "\n  Turn 2 is one of these, for every order:\n" + "\n".join(f"    “{q['ask']}”" for q in qs))

    runs: dict[str, list[dict]] = {}
    for step, arm in ((5, "history"), (6, "chain")):
        a = ARMS[arm]
        banner(step, TOTAL, ("Packbot v1 (before the upgrade) — " if arm == "history" else "Packbot v2 (after the upgrade) — ")
               + a["label"].split(" · ")[1])
        note(a["how"])
        runs[arm] = second_turns(cli, world, arm, firsts, d)
        show_wrong(runs[arm])

    banner(7, TOTAL, "Why — whose notes MemoryRouter attached to turn 2")
    note("Claude gets the request body MemoryRouter saw, through the same boundary, told to copy out its memory first. "
         "v1's body holds Lena Vos's conversation; v2's holds only the packer's new words, the same for every order")
    checks = check(cli, world, firsts, d)
    for row in checks:
        emit("text", show_check(row))
        emit("inspect", "", **row)

    banner(8, TOTAL, "Control and fix — still on previous_response_id")
    for arm in ("chain_bare", "chain_named"):
        emit("text", f"\n  {ARMS[arm]['label']}")
        note(ARMS[arm]["how"])
        runs[arm] = second_turns(cli, world, arm, firsts, d)
        show_wrong(runs[arm], 3)
    extra = extra_tokens(runs)
    added = [x for x in extra if x > 0]
    split = dict(attached=len(added), nothing=len(extra) - len(added), low=min(added, default=0), high=max(added, default=0))
    pairs = list(zip(extra, [r["grade"] for r in runs["chain"]])) if len(extra) == len(runs["chain"]) else []
    split["wrong_attached"] = sum(1 for x, g in pairs if x > 0 and g["wrong"])
    split["wrong_nothing"] = sum(1 for x, g in pairs if x <= 0 and g["wrong"])
    if extra:
        note(f"input_tokens, v2 with the boundary against the same call without it: {split['attached']} of {len(extra)} got "
             f"notes ({split['low']}–{split['high']} tokens more), {split['nothing']} got none. Another customer's answer: "
             f"{split['wrong_attached']} of the {split['attached']} with notes, {split['wrong_nothing']} of the {split['nothing']} without")

    banner(9, TOTAL, "Scoreboard — the same chats, the same model; only how turn 2 is sent differs")
    lines = [f"\n    {'turn 2':<36}" + "".join(f"{ARMS[a]['short']:>13}" for a in ARMS)]
    rows = []
    for q in qs:
        cells = {a: sum(1 for r in runs[a] if r["key"] == q["key"] and r["grade"] and r["grade"]["ok"]) for a in ARMS}
        rows.append(dict(key=q["key"], ask=q["ask"], **cells))
        lines.append(f"    {q['ask']:<36}" + "".join(f"{str(cells[a]) + '/' + str(len(custs)):>13}" for a in ARMS))
    tot = {a: sum(r[a] for r in rows) for a in ARMS}
    wrong = {a: sum(1 for r in runs[a] if r["grade"] and r["grade"]["wrong"]) for a in ARMS}
    n = len(custs) * len(qs)
    lines.append(f"    {'right':<36}" + "".join(f"{str(tot[a]) + '/' + str(n):>13}" for a in ARMS))
    lines.append(f"    {'another customer’s answer':<36}" + "".join(f"{wrong[a]:>13}" for a in ARMS))
    if cli.router_ok:  # type: ignore[attr-defined]
        emit("text", "\n".join(lines))
        emit("scoreboard", "", rows=rows, totals=tot, wrong=wrong, n=n, each=len(custs), split=split)
    else:
        note("no scoreboard: MemoryRouter did not answer every call")

    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(firsts=firsts, runs=runs, checks=checks, totals=tot, wrong=wrong, split=split, tokens=tok, stored=stored,
                   seconds=int(time.time() - t0), router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} input + {tok['completion']:,} "
                 f"output tokens, billed to your MemoryLake balance.\n"
                 f"  Turn-1 responses were stored with the provider (store: true); MemoryLake cannot delete them.\n"
                 f"  Every reply and request body: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=tok, router=cli.router_ok, seconds=summary["seconds"], totals=tot)  # type: ignore[attr-defined]
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def show_facts(cli: CLI) -> None:
    world = load_world(cli)
    facts = sorted(f["fact"] for f in list_facts(cli, world["project"]))
    emit("text", "\n".join(f"   - {t}" for t in facts))
    note(f"{len(facts)} facts behind boundary {world['boundary']}")


def ask_pair(cli: CLI, customer: str, key: str = "phone") -> dict:
    """One customer's two-turn chat, sent the v1 way, the v2 way and the fixed way (the web page's Try view)."""
    d = load_data()
    i = next((n for n, c in enumerate(d["customers"]) if c["name"] == customer), None)
    if i is None:
        die(f"unknown customer {customer!r}; one of: " + ", ".join(c["name"] for c in d["customers"]))
    q = next((q for q in d["questions"] if q["key"] == key), None)
    if q is None:
        die(f"unknown question {key!r}; one of: " + ", ".join(q["key"] for q in d["questions"]))
    world = load_world(cli)
    c = d["customers"][i]
    first = turn1(cli, world, i, c, d)
    out = dict(customer=customer, key=key, ask=q["ask"], want=c[key], first=first)
    for arm in ("history", "chain", "chain_named"):
        r = turn2(cli, world, arm, i, c, q, d, first, echo=True) if first["id"] else None
        out[arm] = dict(say=words(arm, c, q, d), reply=r["reply"] if r else "",
                        grade=grade(c, d, key, r["reply"]) if r else None, input_tokens=r and r["input_tokens"])
    return out


# --------------------------------------------------------------------------- cleanup

def delete_fact(cli: CLI, fact_id: str, project: str) -> None:
    """`fact delete` is safe to repeat: retry on a dropped connection or a 5xx, and a 404 means it is already gone."""
    for attempt in range(5):
        try:
            cli.run("fact", "delete", fact_id, "--project", project, scoped=True, echo=False)
            return
        except CLIError as e:
            if e.has("404", "not found"):
                return
            if attempt == 4 or not e.has(*CLI.TRANSIENT):
                raise
            time.sleep(2 * (attempt + 1))


def cleanup(cli: CLI, quiet: bool = False) -> None:
    for b in demo_boundaries(cli, echo=not quiet):
        cli.run("boundary", "delete", b["id"], echo=not quiet)
        if not quiet:
            note(f"deleted boundary {b['name']}")
    proj = find_project(cli, echo=not quiet)
    if proj:
        facts = list_facts(cli, proj["id"], echo=False)
        left = facts
        for attempt in range(4):  # a list right after many deletes can still show a few: delete those and look again
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(lambda f: delete_fact(cli, f["id"], proj["id"]), left))
            time.sleep(2 * attempt)
            left = list_facts(cli, proj["id"], echo=False)
            if not left:
                break
        if left:
            die(f"{len(left)} fact(s) are still in the project after deleting; run cleanup again")
        cli.run("proj", "delete", proj["id"], scoped=True, echo=not quiet)
        if not quiet:
            note(f"deleted {len(facts)} fact(s) and the project")
    archive()
    for p in OUT.glob("*.json") if OUT.exists() else []:
        p.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "facts", "ask", "cleanup"],
                    help="run = full demo (default); facts = list the stored customer notes; "
                         "ask = one customer's chat, sent the v1 and v2 ways; cleanup = delete everything")
    ap.add_argument("--customer", default="Lena Vos", help="for ask: whose order the packer names")
    ap.add_argument("--question", default="phone", help="for ask: gate, phone, invoice, carrier or slot")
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
    if args.command == "facts":
        banner(2, 2, "What Packbot remembers")
        show_facts(cli)
        return
    if args.command == "ask":
        banner(2, 2, f"{args.customer}'s order — v1, v2, and v2 with the customer named")
        r = ask_pair(cli, args.customer, args.question)
        emit("text", f"\n  on file: {r['want']}")
        for arm in ("history", "chain", "chain_named"):
            x = r[arm]
            emit("text", f"  {ARMS[arm]['label']}\n    “{x['say']}”\n    {cell(x['grade'])}  {x['reply']}")
        return
    run_pipeline(cli, reset=args.reset)
    print('\nDone. Try `python3 demo.py ask --customer "Lena Vos" --question phone` or `python3 demo.py facts`; '
          '`python3 demo.py cleanup` removes the demo data.')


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

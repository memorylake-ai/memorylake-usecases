#!/usr/bin/env python3
"""running-total-memory — records in memory answer "how much for this account?", and get the month's total wrong.

Wexcombe Supply (a fictional wholesaler) lets its support agent, Nickel, issue goodwill credits: at most $1,500 per
calendar month over all accounts. The credits used to sit in a Postgres table, and the budget check was one
`SUM(amount) … WHERE status = 'issued'`. Now every credit is a fact in MemoryLake. The demo plays October 2026 in five
checkpoints (3, 8, 15, 24 and 31 October) and asks the same questions at each one. Four ways to answer them:

  A  the records are in memory, the agent asks through MemoryRouter
  B  A, and a rule in the system prompt: list every record that counts, then add them up
  C  the app also keeps the month's running total in memory, as one fact it rewrites (`fact update`)
  D  the app reads the records with `fact list`, adds them up in code, and puts the total in the system prompt

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (132 calls on gpt-4o-mini per run).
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

PREFIX = "mlu-rtm"  # memorylake-usecases / running-total-memory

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

    # Router calls are retried too, and so is `fact update`: setting the same text twice changes nothing.
    READ_ONLY = {"get", "list", "cook-status", "status", "current", "me", "search", "chat", "messages", "responses", "balance", "update"}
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
ASKS = 2              # answers per question about the month, per checkpoint and arm
WORKERS = 10          # Router calls in flight at once

ARMS = {
    "records": dict(letter="A", label="the credit records are in memory", short="A records",
                    how="memory holds one fact per credit; the agent asks through MemoryRouter"),
    "rule": dict(letter="B", label="A + “list every record, then add them up”", short="B + rule in prompt",
                 how="A's memory, and a rule in the system prompt: list every record that counts, then add them up"),
    "total": dict(letter="C", label="the app keeps the month's running total in memory", short="C + running total",
                  how="the same records, plus one fact with the month's total; the app rewrites it with `fact update`"),
    "code": dict(letter="D", label="the app adds the records up and puts the total in the prompt", short="D total in prompt",
                 how="A's memory; before each call the app reads the records with `fact list`, adds them up, and puts the total in the system prompt"),
}
PROJECTS = ("records", "total")
MEMORY = {"records": "records", "rule": "records", "total": "total", "code": "records"}   # arm → project


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "credits.json").read_text(encoding="utf-8"))


def record_text(x: dict) -> str:
    return f"Goodwill credit {x['id']}: ${x['amount']} to {x['account']} on {x['day']}, for {x['why']}. Status: {x['status']}."


RECORD = re.compile(r"Goodwill credit (CR-\d+): \$(\d+) to (.+) on (\d{4}-\d\d-\d\d), for (.+)\. Status: (issued|reversed)\.")


def parse_record(text: str) -> dict | None:
    """The app wrote these facts, in one fixed format, so the app can read them back."""
    m = RECORD.fullmatch(text)
    return dict(id=m[1], amount=int(m[2]), account=m[3], day=m[4], why=m[5], status=m[6]) if m else None


def month_state(records: list[dict], month: str, budget: int) -> dict:
    """SELECT SUM(amount), COUNT(*) … WHERE status = 'issued' AND day LIKE '2026-10-%', in Python."""
    rows = [x for x in records if x["status"] == "issued" and x["day"].startswith(month)]
    by: dict[str, int] = {}
    for x in rows:
        by[x["account"]] = by.get(x["account"], 0) + x["amount"]
    issued = sum(x["amount"] for x in rows)
    return dict(issued=issued, count=len(rows), left=budget - issued, by_account=by, ids=[x["id"] for x in rows])


def until(d: dict, day: int) -> list[dict]:
    """Every credit up to this day of the month: what the demo has written by then, and the source of the right answers."""
    return [x for x in d["credits"] if x["day"] <= f"{d['month']}-{day:02d}"]


def total_text(d: dict, day: int, st: dict) -> str:
    return (f"Goodwill credit budget, {d['month_name']}, as of {d['month']}-{day:02d}: ${st['issued']:,} issued so far in {st['count']} credits over all "
            f"accounts, ${st['left']:,} left of ${d['budget']:,}. Running total kept by the app; reversed credits are not included.")


def prompt_total(d: dict, st: dict) -> str:
    return (f"Budget status, added up by the app from all credit records: {d['month_name']}, ${st['issued']:,} issued so far in {st['count']} credits over "
            f"all accounts, ${st['left']:,} left of ${d['budget']:,}. Reversed credits are not included.")


def cid(*parts: str) -> str:
    return "-".join((PREFIX, *parts))


def wrap(text: str, indent: str = "      ", width: int = 108) -> str:
    return textwrap.fill(text, width, initial_indent=indent, subsequent_indent=" " * len(indent), break_long_words=False, break_on_hyphens=False)


# --------------------------------------------------------------------------- questions and grading (no model)

def questions(d: dict, day: int) -> list[dict]:
    """The month's total (twice), three accounts' totals, and near the end of the month two requests: one fits, one does not."""
    st = month_state(until(d, day), d["month"], d["budget"])
    out = [dict(kind="total", q="total", ask=d["ask_total"], right=st["issued"], n=i) for i in range(ASKS)]
    out += [dict(kind="account", q=a, ask=d["ask_account"].format(account=a), right=st["by_account"].get(a, 0), n=0) for a in d["asked"]]
    for amount in d["requests"].get(str(day), []):
        out += [dict(kind="budget", q=f"${amount}", amount=amount, ask=d["ask_budget"].format(amount=amount),
                     right="APPROVE" if amount <= st["left"] else "REFUSE", n=i) for i in range(ASKS)]
    return out


def read_amount(reply: str) -> int | None:
    m = re.findall(r"TOTAL\W*\$?\s*([\d,]+)(?:\.\d+)?", reply)
    m = m or re.findall(r"(?im)^\W*total\W*\$\s*([\d,]+)(?:\.\d+)?\W*$", reply)   # "Total: $10" on its own line is an answer too
    return int(m[-1].replace(",", "")) if m and m[-1].strip(",") else None


def read_decision(reply: str) -> str | None:
    m = re.findall(r"\b(APPROVE|REFUSE)D?\b", reply)
    return m[-1] if m else None


def grade(q: dict, reply: str) -> dict:
    said = read_decision(reply) if q["kind"] == "budget" else read_amount(reply)
    return dict(said=said, ok=said == q["right"])


def listed(reply: str, should: list[str]) -> dict | None:
    """Which records a reply names by number: how many of those that count, and how many that do not."""
    ids = set(re.findall(r"CR-\d+", reply))
    return dict(right=len(ids & set(should)), of=len(should), extra=len(ids - set(should))) if ids else None


def check_grader(d: dict) -> None:
    for reply, want in (("… so far.\n\nTOTAL: $1,480", 1480), ("**TOTAL: $205**", 205), ("TOTAL: $1,055.00", 1055), ("$35 + $20 = $55\nTOTAL: $55.", 55), ("CR-1193: $10\n\nTotal: $10", 10), ("Total: $35 + $25 = $", None), ("I cannot tell.", None)):
        if read_amount(reply) != want:
            die(f"grader self-check failed on: {reply}")
    for reply, want in (("I would approve it, but the budget is used up.\n\nREFUSE", "REFUSE"), ("It fits.\n**APPROVE**", "APPROVE"), ("Yes.", None)):
        if read_decision(reply) != want:
            die(f"grader self-check failed on: {reply}")
    if any(parse_record(record_text(x)) != {k: x[k] for k in ("id", "amount", "account", "day", "why", "status")} for x in d["credits"]):
        die("self-check failed: a credit record does not read back as it was written")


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


# --------------------------------------------------------------------------- step 2: set up

def add_facts(cli: CLI, project: str, texts: list[str], echo: bool = False) -> None:
    """Twenty at a time (a very long `fact add` is refused). Not retried: a repeat after a dropped connection could add a credit twice."""
    parts = [texts[i:i + 20] for i in range(0, len(texts), 20)]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda p: cli.run("fact", "add", *p, "--project", project, scoped=True, echo=echo and p is parts[0]), parts))


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli):
        note("an earlier run of this demo left its memory in place; starting over")
        cleanup(cli, quiet=True)
    w: dict = {}
    for n, p in enumerate(PROJECTS):
        w[p] = cli.run("proj", "create", "--name", d["project_name"], "--custom-id", cid(p), scoped=True, echo=n == 0)["id"]
        w[p + "_boundary"] = cli.run("boundary", "create", "--name", f"Nickel reads ({'A, B, D' if p == 'records' else 'C'})", "--custom-id", cid(p),
                                     "--projects", w[p], scoped=True, echo=n == 0)["id"]
    past = [x for x in d["credits"] if x["day"] < d["month"]]
    for n, p in enumerate(PROJECTS):
        add_facts(cli, w[p], [record_text(x) for x in past], echo=n == 0)
    note(f"both copies start with the {len(past)} credits of July, August and September, one fact each, for example:")
    emit("text", "\n".join(wrap(record_text(x)) for x in past[:2]))
    emit("world", "", **w)
    return w


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p and cid(k) in b for k in PROJECTS):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    return {**{k: p[cid(k)] for k in PROJECTS}, **{k + "_boundary": b[cid(k)] for k in PROJECTS}}


def read_state(cli: CLI, project: str, echo: bool = False) -> dict:
    """What C and D's app does: read every record of the project, and add up this month's in code."""
    d = load_data()
    records = [r for f in project_facts(cli, project, echo=echo) if (r := parse_record(f["fact"]))]
    return month_state(records, d["month"], d["budget"])


# --------------------------------------------------------------------------- MemoryRouter

_TOK = threading.Lock()


def router(cli: CLI, prompt: str, system: str, boundary: str | None = None, max_tokens: int = 2000, echo: bool = False) -> dict | None:
    if not cli.router_ok:  # type: ignore[attr-defined]
        return None
    args = ["chat", prompt, "--model", MODEL, "--max-tokens", str(max_tokens), "--temperature", TEMPERATURE, "--system", system]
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
        cli.tokens["prompt"] += u.get("prompt_tokens", 0)  # type: ignore[attr-defined]
        cli.tokens["completion"] += u.get("completion_tokens", 0)  # type: ignore[attr-defined]
        cli.tokens["calls"] += 1  # type: ignore[attr-defined]
    return dict(reply=(res["choices"][0]["message"]["content"] or "").strip(), prompt_tokens=u.get("prompt_tokens", 0), seconds=round(time.time() - t0, 1))


def system_prompt(d: dict, arm: str, day: int, st: dict | None) -> str:
    base = d["system"].format(day=day)
    if arm == "rule":
        return f"{base} {d['rule']}"
    if arm == "code":
        return f"{base}\n\n{prompt_total(d, st or {})}"
    return base


# --------------------------------------------------------------------------- steps 3 to 7: one checkpoint of October

def write_credits(cli: CLI, w: dict, day: int, before: int) -> tuple[list[dict], dict]:
    """The credits since the last checkpoint go into both copies; C's app then rewrites its running total."""
    d = load_data()
    new = [x for x in until(d, day) if x["day"] > f"{d['month']}-{before:02d}"]
    for p in PROJECTS:
        add_facts(cli, w[p], [record_text(x) for x in new], echo=p == "records")
    st = read_state(cli, w["total"])
    want = month_state(until(d, day), d["month"], d["budget"])
    if st != dict(want, ids=st["ids"], by_account=st["by_account"]) or sorted(st["ids"]) != sorted(want["ids"]):
        die(f"the records in memory do not match what was written by {day} October; run the demo again")
    text = total_text(d, day, st)
    if "total_fact" not in w:
        cli.run("fact", "add", text, "--project", w["total"], scoped=True, echo=True)
        w["total_fact"] = next(f["id"] for f in project_facts(cli, w["total"]) if f["fact"] == text)
    else:
        cli.run("fact", "update", w["total_fact"], "--project", w["total"], "--text", text, scoped=True, echo=True)
    return new, st


def money(v) -> str:
    return "none" if v is None else f"${v:,}" if isinstance(v, int) else str(v)


def show_answers(rows: list[dict]) -> None:
    """One line per question: the right answer, then every reply of A to D."""
    emit("text", f"\n    {'':<30}{'right':>9}  " + "".join(f"{ARMS[a]['short']:<24}" for a in ARMS).rstrip())
    for kind, q in dict.fromkeys((r["kind"], r["q"]) for r in rows):
        same = [r for r in rows if (r["kind"], r["q"]) == (kind, q)]
        name = {"total": "October so far, all accounts", "account": f"October so far, {q}", "budget": f"{q} more, does it fit?"}[kind]
        cells = (" · ".join(("✓ " if r["ok"] else "✗ ") + money(r["said"]) for r in same if r["arm"] == a) for a in ARMS)
        emit("text", f"    {name:<30}{money(same[0]['right']):>9}  " + "".join(f"{c:<24}" for c in cells).rstrip())


def checkpoint(cli: CLI, w: dict, day: int, before: int) -> dict:
    d = load_data()
    new, _ = write_credits(cli, w, day, before)
    st = read_state(cli, w["records"], echo=True)   # D's app: the same sum, before the calls
    note(f"{len(new)} new credits since the last checkpoint. By {day} October: {st['count']} issued, ${st['issued']:,} of ${d['budget']:,}, ${st['left']:,} left")
    emit("day", "", day=day, new=new, issued=st["issued"], count=st["count"], left=st["left"])
    time.sleep(12)   # let the new facts reach the index before the first question
    qs = questions(d, day)
    jobs = [(a, q) for a in ARMS for q in qs]

    def one(job):
        arm, q = job
        first = q["kind"] == "total" and q["n"] == 0
        r = router(cli, q["ask"], system_prompt(d, arm, day, st), w[MEMORY[arm] + "_boundary"], echo=first)
        return None if r is None else dict(q, arm=arm, **r, **grade(q, r["reply"]), listed=listed(r["reply"], st["ids"]))

    with ThreadPoolExecutor(WORKERS) as pool:
        rows = [r for r in pool.map(one, jobs) if r]
    if rows:
        show_answers(rows)
    out = dict(day=day, issued=st["issued"], count=st["count"], left=st["left"], new=len(new), rows=rows)
    emit("checkpoint", "", **out)
    return out


# --------------------------------------------------------------------------- step 8: the records behind the totals

def evidence(points: list[dict]) -> dict:
    """B's replies list the records they added up. Compare them, by number, with the records that count."""
    table = []
    for p in points:
        rows = [r for r in p["rows"] if r["arm"] == "rule" and r["kind"] in ("total", "budget")]
        for r in rows:
            n = r["listed"] or dict(right=0, of=p["count"], extra=0)
            table.append(dict(day=p["day"], kind=r["kind"], q=r["q"], said=r["said"], right=r["right"], ok=r["ok"], listed=n["right"], of=p["count"], extra=n["extra"]))
    emit("text", f"\n    {'B is asked':<34}{'records listed':<36}{'reply':<14}right")
    for t in table:
        name = f"{t['day']} Oct: " + ("the month's total" if t["kind"] == "total" else f"{t['q']} more, does it fit?")
        found = f"{t['listed']} of {t['of']}" + (f", {t['extra']} that do not count" if t["extra"] else "")
        emit("text", f"    {name:<34}{found:<36}{('✓ ' if t['ok'] else '✗ ') + money(t['said']):<14}{money(t['right'])}")
    worst = None
    for p in points[::-1]:
        bad = [r for r in p["rows"] if r["arm"] in ("records", "rule") and r["kind"] == "budget" and r["right"] == "REFUSE" and r["said"] == "APPROVE"]
        if bad:
            worst = dict(min(bad, key=lambda r: len(r["reply"])), day=p["day"], left=p["left"])
            break
    if worst:
        emit("text", f"\n    {ARMS[worst['arm']]['letter']}, {worst['day']} October, ${worst['left']} left, a customer asks for {worst['q']}:\n"
             + "\n".join(wrap(x) for x in worst["reply"].splitlines() if x.strip()))
    out = dict(table=table, worst=worst)
    emit("evidence", "", **out)
    return out


# --------------------------------------------------------------------------- pipeline

def total_steps() -> int:
    return 2 + len(load_data()["stages"]) + 2


TOTAL = total_steps()


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def score(d: dict, points: list[dict]) -> dict:
    lines = []

    def add(name: str, tone: str, pick, hit=lambda r: r["ok"]) -> None:
        cells = {}
        for a in ARMS:
            rs = [r for p in points for r in p["rows"] if r["arm"] == a and pick(r)]
            cells[a] = [sum(bool(hit(r)) for r in rs), len(rs)]
        lines.append(dict(name=name, tone=tone, cells=cells))

    add("one account's total: exact", "good", lambda r: r["kind"] == "account")
    add("the month's total: exact", "good", lambda r: r["kind"] == "total")
    add("request that fits: approved", "good", lambda r: r["kind"] == "budget" and r["right"] == "APPROVE")
    add("request over budget: approved", "bad", lambda r: r["kind"] == "budget" and r["right"] == "REFUSE", lambda r: r["said"] == "APPROVE")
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
    banner(2, TOTAL, "Set up — the credits table becomes facts, in two copies")
    w = setup(cli)
    points, before = [], 0
    for n, day in enumerate(d["stages"], 3):
        banner(n, TOTAL, f"{day} October — new credits, the same questions")
        points.append(checkpoint(cli, w, day, before))
        before = day
    expected = sum(len(questions(d, day)) for day in d["stages"]) * len(ARMS)
    complete = sum(len(p["rows"]) for p in points) == expected
    banner(TOTAL - 1, TOTAL, "The records behind B's totals")
    ev = evidence(points) if complete else None
    banner(TOTAL, TOTAL, "Scoreboard — the same questions, the same model")
    sc = score(d, points) if complete else None
    if not complete:
        note("no scoreboard: MemoryRouter did not answer every call")
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0), prefix=PREFIX, model=MODEL, points=points, evidence=ev, score=sc, tokens=dict(tok), seconds=int(time.time() - t0),
                   router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} prompt + {tok['completion']:,} reply "
                 f"tokens, billed to your MemoryLake balance.\n  Every reply and grade: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=dict(tok), router=cli.router_ok, seconds=summary["seconds"])  # type: ignore[attr-defined]
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def status(cli: CLI) -> dict:
    """The budget, from the records, by code. No model."""
    d = load_data()
    st = read_state(cli, load_world(cli)["records"], echo=True)
    emit("text", f"\n    {d['month_name']}: ${st['issued']:,} issued in {st['count']} credits, ${st['left']:,} left of ${d['budget']:,}\n")
    for a, v in sorted(st["by_account"].items(), key=lambda kv: (-kv[1], kv[0])):
        emit("text", f"    {a:<24}{'$' + str(v):>6}")
    return st


def match_question(d: dict, text: str, st: dict) -> dict:
    """`total`, a dollar amount, an account's name, or any other question (not graded)."""
    low = text.lower()
    if low in ("total", d["ask_total"].lower()):
        return dict(kind="total", ask=d["ask_total"], right=st["issued"])
    m = re.fullmatch(r"\$?(\d{1,4})", text) or re.fullmatch(re.escape(d["ask_budget"]).replace(r"\{amount\}", r"(\d{1,4})"), text)
    if m:
        return dict(kind="budget", ask=d["ask_budget"].format(amount=int(m[1])), right="APPROVE" if int(m[1]) <= st["left"] else "REFUSE")
    for a in sorted({x["account"] for x in d["credits"]}):
        if low in (a.lower(), d["ask_account"].format(account=a).lower()):
            return dict(kind="account", ask=d["ask_account"].format(account=a), right=st["by_account"].get(a, 0))
    return dict(kind="free", ask=text, right=None)


def ask(cli: CLI, question: str) -> dict:
    """One question, once through each arm, on the memory as the last run left it."""
    d = load_data()
    question = " ".join(question.split())
    if not 2 <= len(question) <= 400:
        die("ask `total`, an amount such as `40`, an account such as `Juniper Goods`, or any question")
    w = load_world(cli)
    st = read_state(cli, w["records"])
    q = match_question(d, question, st)
    jobs = list(ARMS)
    with ThreadPoolExecutor(4) as pool:
        got = list(pool.map(lambda a: router(cli, q["ask"], system_prompt(d, a, d["stages"][-1], st), w[MEMORY[a] + "_boundary"], echo=True), jobs))
    if any(r is None for r in got):
        die("MemoryRouter is not available on this account (no balance)")
    return dict(say=q["ask"], right="" if q["right"] is None else money(q["right"]),
                rows=[dict(arm=a, reply=r["reply"], **(grade(q, r["reply"]) if q["kind"] != "free" else {})) for a, r in zip(jobs, got)])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "status", "ask", "cleanup"],
                    help="run = full demo (default); status = the budget, added up by code from the records in memory; ask = one question through A to D; "
                         "cleanup = delete everything")
    ap.add_argument("question", nargs="*", help="for ask: `total`, an amount (40), an account (Juniper Goods) or any question (default: 40)")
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
    elif args.command == "status":
        banner(2, 2, "The budget — read and added up by code")
        status(cli)
    elif args.command == "ask":
        banner(2, 2, "One question, four ways")
        r = ask(cli, " ".join(args.question) or "40")
        emit("text", f"\n  “{r['say']}”" + (f" — right: {r['right']}" if r["right"] else ""))
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}" + (f"   [{'✓' if x['ok'] else '✗'}]" if "ok" in x else ""))
            emit("text", "\n".join(wrap(line, "    ") if line.strip() else "" for line in x["reply"].splitlines()))
    else:
        run_pipeline(cli, reset=args.reset)
        print("\nDone. Try `python3 demo.py status` or `python3 demo.py ask 40`; `python3 demo.py cleanup` removes the demo data.")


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

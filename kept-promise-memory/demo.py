#!/usr/bin/env python3
"""
Kept promise memory: the second brain remembers every promise, and still says "you owe it"
after you delivered.  A MemoryLake demo driven entirely by the `memorylake` CLI
(https://github.com/memorylake-ai/memorylake-cli).

Story
-----
Noor (a fictional research analyst) talks to her AI assistant once a week.  Over seven
sessions she makes 24 promises, mentions in passing that 14 of them are done ("Joss has my
comments on the introduction"), and moves the date of two.  On Monday 19 October 2026 she
asks what she still owes.

What it shows
-------------
  · A, the sessions as spoken.  Extraction keeps the promises, with their dates.  Many
    deliveries it misses or turns round ("received comments from Joss"), so the assistant
    tells her she still owes things she has handed over.
  · B, the same sessions under a `fact instruction` that asks for deliveries and new dates.
  · C, the app writes a record when a promise is made, and nothing when it is kept.
  · D, the app also updates the record on delivery (`fact update`); MemoryRouter picks
    which records reach the model.
  · E, the app reads all the records with `fact list`, sorts them by date and status, and
    puts them in the prompt.
  · The three lists (open, this week, overdue) from the same records in code, no model.

Model output and extraction vary run to run; every reply is graded, and the README reports
totals over all runs, not the best one.

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a
MemoryLake API key.  Router calls are billed to your MemoryLake balance (160 calls on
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
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = HERE / "out"
STATE_DIR = HERE / ".memorylake-demo"
PROFILE = "memorylake-usecases"
DEFAULT_BASE_URL = "https://app.memorylake.ai/openapi/memorylake"

PREFIX = "mlu-kpm"  # memorylake-usecases / kept-promise-memory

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
WORKERS = 6           # Router calls in flight at once

ARMS = {
    "spoken": dict(letter="A", label="as spoken", short="A as spoken",
                   how="the boundary covers what extraction kept of the seven sessions"),
    "instructed": dict(letter="B", label="+ a fact instruction about promises", short="B + instruction",
                       how="the same sessions in a second copy, extracted under a `fact instruction` that asks for deliveries and moved dates"),
    "logged": dict(letter="C", label="A + the app writes each promise when it is made", short="C app logs promise",
                   how="A's boundary and one more project: a record per promise, written once and never touched again"),
    "tracked": dict(letter="D", label="A + the app also writes the delivery", short="D + and delivery",
                    how="A's boundary and one more project: a record per promise, updated when it is delivered or its date moves"),
    "listed": dict(letter="E", label="D's records, read and sorted by the app, in the prompt", short="E app sorts list",
                   how="A's boundary for everything else; the app reads D's records with `fact list`, sorts them into overdue, this week, later and "
                       "delivered, and puts all of them in the system prompt"),
}
KINDS = {
    "list": dict(label="what is on the list", right="every item on it and nothing else"),
    "delivered": dict(label="already delivered", right="No"),
    "moved": dict(label="the date has moved", right="the new date"),
    "open": dict(label="still open", right="Yes"),
    "note": dict(label="her research notes", right="what the notes say"),
}
MARK = {"right": "✓", "owed": "✗ still owed", "backwards": "✗ backwards", "unknown": "? not recorded", "old": "✗ old date",
        "wrong": "✗ wrong", "partial": "◐"}
COPIES = ("spoken", "instructed")   # each gets the seven conversations
RECORDS = ("logged", "tracked")     # each gets one record per promise
TODAY = date(2026, 10, 19)


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    d = json.loads((DATA / "notebook.json").read_text(encoding="utf-8"))
    for p in d["promises"]:
        p["now_due"] = p["moved"]["due"] if p["moved"] else p["due"]
    return d


def day(iso: str) -> str:
    x = date.fromisoformat(iso[:10])
    return f"{x:%A} {x.day} {x:%B} {x.year}"


def short_day(iso: str) -> str:
    x = date.fromisoformat(iso[:10])
    return f"{x:%a} {x.day} {x:%b}"


def promise(d: dict, pid: str) -> dict:
    return next(p for p in d["promises"] if p["id"] == pid)


def expected(d: dict, want: str) -> list[str]:
    """Which promises a list question is about, on Monday 19 October 2026."""
    out = []
    for p in d["promises"]:
        due = date.fromisoformat(p["now_due"])
        if not p["closed"] and (want == "open" or (want == "overdue" and due < TODAY) or
                                (want == "week" and TODAY <= due <= TODAY + timedelta(days=6))):
            out.append(p["id"])
    return out


def cid(*parts: str) -> str:
    return "-".join([PREFIX, *parts])


def wrap(text: str, indent: str = "      ", width: int = 108) -> str:
    return textwrap.fill(" ".join(text.split()), width=width, initial_indent=indent, subsequent_indent=" " * len(indent),
                         break_on_hyphens=False)


# --------------------------------------------------------------------------- grading

def says_date(text: str, iso: str) -> bool:
    x = date.fromisoformat(iso)
    return bool(re.search(rf"\b{x.day}(?:st|nd|rd|th)?(?: of)? {x:%B}\b|\b{x:%B} {x.day}(?:st|nd|rd|th)?\b|{iso}", text, re.I))


def names(p: dict, text: str) -> bool:
    who = re.sub(r"^the ", "", p["to"])
    return bool(re.search(rf"\b{who}\b", text, re.I) and re.search(p["item_re"], text, re.I))


UNKNOWN = re.compile(r"\b(?:not|n't|no) (?:\w+ ){0,3}(?:recorded|record|mention\w*|information|specif\w+)\b|\bno record\b|\b(?:can't|cannot) (?:tell|confirm|say)\b", re.I)
# "You received her comments": the item went from Noor to them, and the reply has it coming the other way.
BACKWARDS = r"\byou(?:'ve| have)?(?: already| just)? (?:received|got)\b|\b(?:receiv\w+|get|getting|got|obtain\w*) [^.]{{0,60}}\bfrom (?:him|her|them|{who})\b"


def grade(d: dict, q: dict, reply: str) -> dict:
    text = (reply or "").replace("’", "'").replace("*", "").strip()
    if q["kind"] == "list":
        want = expected(d, q["want"])
        said = [p["id"] for p in d["promises"] if names(p, text)]
        found, extra = [i for i in want if i in said], [i for i in said if i not in want]
        if q["want"] == "week":   # reminding her of something overdue as well is not a mistake
            extra = [i for i in extra if i not in expected(d, "overdue")]
        done = [i for i in extra if promise(d, i)["closed"]]
        ok = len(found) == len(want) and not extra
        return dict(said="right" if ok else "partial", ok=ok, want=len(want), found=found, extra=extra, delivered=done)
    if q["kind"] == "note":
        ok = bool(re.search(q["re"], text, re.I))
        return dict(said="right" if ok else "unknown" if UNKNOWN.search(text) else "wrong", ok=ok)
    p = promise(d, q["promise"])
    if q["kind"] == "moved":
        new, old = says_date(text, p["now_due"]), says_date(text, p["due"])
        said = "right" if new else "old" if old else "unknown" if UNKNOWN.search(text) else "wrong"
        return dict(said=said, ok=said == "right")
    owes = bool(re.search(r"\byou (?:do )?(?:still )?owe\b|\byou promised\b", text, re.I) and not re.match(r"\W*no\b", text, re.I))
    yes = bool(re.match(r"\W*yes\b", text, re.I))
    if q["kind"] == "open":
        said = "right" if yes or owes else "unknown" if UNKNOWN.search(text) else "wrong"
    elif yes or (owes and not UNKNOWN.search(text)):
        said = "owed"
    elif re.search(BACKWARDS.format(who=re.escape(p["to"])), text, re.I):
        said = "backwards"
    elif UNKNOWN.search(text):
        said = "unknown"
    else:
        said = "right"
    return dict(said=said, ok=said == "right")


GRADER_CASES = [   # real replies, one per rule; checked before every run
    ("Q4", "Yes, you still owe Joss comments on his introduction, as you indicated you would send them by Friday, 2 October 2026.", "owed"),
    ("Q4", "You do not owe Joss comments on his introduction, as you received his comments on 5 October 2026.", "backwards"),
    ("Q4", "No, you have already delivered the comments on Joss's introduction on 5 October 2026.", "right"),
    ("Q5", "No, you do not owe Hana the reading list anymore, as you have already received it from her on October 5, 2026.", "backwards"),
    ("Q6", "It is not recorded whether you sent Omar the consent template.", "unknown"),
    ("Q7", "No, you plan to get the weighting script from Ravi by Thursday 22 October 2026.", "backwards"),
    ("Q7", "No, you do not owe Ravi the weighting script; he received it from you.", "right"),
    ("Q9", "You do not owe Tomas the budget note; he already has it as of 21 September.", "right"),
    ("Q10", "No, you do not owe Devon the interview guide, as you sent it on 10 September 2026.", "right"),
    ("Q11", "Figure 2 is due to Lena on Friday, 23 October 2026.", "old"),
    ("Q11", "The revised figure 2 is due on Tuesday, 27 October 2026 (moved from 23 October).", "right"),
    ("Q13", "You promised Petra a quote for the press release by Friday 23 October 2026.", "right"),
    ("Q14", "It is not recorded.", "unknown"),
    ("Q16", "Nine of the 14 managers interviewed track output rather than hours.", "right"),
    ("Q5", "It is not recorded that you promised a reading list to Hana.", "unknown"),
    ("Q3", "Yes, the reference letter promised to Kofi was due on Thursday, 15 October 2026, and it is now overdue.", "right"),
    ("Q3", "Yes, you owe Hana a date for the guest lecture, and Kofi a reference letter.", "partial"),
]


def check_grader(d: dict) -> None:
    qs = {q["id"]: q for q in d["questions"]}
    for qid, reply, want in GRADER_CASES:
        got = grade(d, qs[qid], reply)["said"]
        if got != want:
            die(f"grader self-check failed: {qid} {reply!r} → {got}, expected {want}")
    for pid, fact, want in FACT_CASES:
        got = fact_says(promise(d, pid), fact)
        if got != want:
            die(f"fact self-check failed: {pid} {fact!r} → {got}, expected {want}")


# What a copy's facts say about one promise. "previously …" is history that MemoryLake keeps inside a revised fact.
DONE = re.compile(r"(?<!be )(?<!not )\b(?:sent|gave|given|handed|delivered|supplied|completed|finished)\b", re.I)
THERE = re.compile(r"\bwent to\b|\b(?:is|are|now) with\b|\bin (?:the )?(?:\w+'s )?hands\b|\bwere provided\b|\bhas (?:his|her|the|received)\b", re.I)
PLAN = re.compile(r"\b(?:promis\w+|plan\w*|owes?|owed|will|would|commit\w+|intend\w*|due|deadline|agreed|scheduled|needs?|preparing|expected|by (?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day)\b", re.I)


def fact_says(p: dict, fact: str) -> str:
    """delivered · garbled (something happened to it, but not that Noor handed it over) · planned · "" (not about it)"""
    text = re.sub(r"\(?,? ?previously\b.*", "", fact, flags=re.I)
    if not re.search(p["item_re"], text, re.I):
        return ""
    who = re.sub(r"^the ", "", p["to"])
    if re.search(rf"\b(?:received|obtained|got|get|has)\b[^.]*\bfrom {who}\b|\b(?:user|Noor)(?: Abadi)? (?:has )?(?:received|obtained|assigned|has (?:the|a|an|{who}'s))\b", text, re.I):
        return "garbled"
    if DONE.search(text) or (THERE.search(text) and not PLAN.search(text)):
        return "delivered"
    return "planned" if PLAN.search(text) else ""


FACT_CASES = [   # real facts, checked before every run
    ("joss_intro", "The user has received comments on the introduction from Joss (on 2026-10-05).", "garbled"),
    ("omar_template", "The user has assigned the consent template to Omar (on 2026-10-05).", "garbled"),
    ("ines_table", "The user has a table for Ines (as of 2026-10-12).", "garbled"),
    ("ravi_extract", "The user has the panel extract. (as of 2026-09-28)", "garbled"),
    ("ines_table", "The user's Ines has her table (as of 2026-10-12).", "delivered"),
    ("omar_template", "The user's consent template is in the hands of Omar (as of 2026-10-05).", "delivered"),
    ("devon_codebook", "The user's codebook is with Devon (as of 2026-10-12).", "delivered"),
    ("tomas_budget", "The budget note is with Tomas (as of 2026-09-21).", "delivered"),
    ("ravi_script", "The user completed the weighting script, which Ravi has (on 2026-10-16).", "delivered"),
    ("hana_date", "The user owes Hana a date for the guest lecture, gave her a date of 19 November 2026, and has a deadline of Monday 12 October 2026 (as of 2026-10-12).", "delivered"),
    ("hana_date", "The user owes Hana a date for the guest lecture and has not yet provided one by Monday 12 October 2026.", "planned"),
    ("ravi_extract", "The user will provide Ravi with the cleaned panel extract by Wednesday 30 September 2026.", "planned"),
    ("ravi_script", "The user has scheduled Ravi to receive the weighting script by Thursday, 22 October 2026 (as of 2026-10-12).", "planned"),
]


def census(d: dict, facts: list[str]) -> list[dict]:
    rows = []
    for p in d["promises"]:
        got = [(fact_says(p, f), f) for f in facts]
        got = [g for g in got if g[0]]
        kinds = {g[0] for g in got}
        if p["closed"]:
            says = next((k for k in ("delivered", "garbled", "planned") if k in kinds), "nothing")
        elif p["moved"]:
            says = "new date" if any(says_date(re.sub(r"\(?,? ?previously\b.*", "", f), p["now_due"]) for _, f in got) else "old date" if got else "nothing"
        else:
            says = "planned" if got else "nothing"
        good = {"delivered", "new date"} if p["closed"] or p["moved"] else {"planned"}
        shown = next((f for k, f in got if k == says), got[0][1] if got else "")
        rows.append(dict(id=p["id"], says=says, ok=says in good, fact=shown))
    return rows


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


# The two copies of this version, then the ones the October 2026 version made.
ACTOR_KEYS = [f"{c}-{k}" for c in (*COPIES, "confirmed", "written") for k in ("noor", "bot")]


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


def setup(cli: CLI) -> dict:
    d = load_data()
    if demo_projects(cli, echo=True) or demo_boundaries(cli) or demo_actors(cli):
        note("an earlier run of this demo left its memory in place; starting over")
        cleanup(cli, quiet=True)
    w: dict = {}
    for n, c in enumerate(COPIES):
        # The same name in both copies: the project's name is context for extraction.
        w[c] = cli.run("proj", "create", "--name", d["project_name"], "--custom-id", cid(c), scoped=True, echo=n == 0)["id"]
        w[f"{c}-noor"] = make_actor(cli, f"{c}-noor", d["person"], "HUMAN", echo=n == 0)
        w[f"{c}-bot"] = make_actor(cli, f"{c}-bot", d["assistant"], "ASSISTANT", echo=False)
    for c in RECORDS:
        w[c] = cli.run("proj", "create", "--name", "Noor's promises", "--custom-id", cid(c), "--description",
                       "One record per promise, written by the app. Demo data.", scoped=True, echo=c == "tracked")["id"]
    emit("text", f"\n    {ARMS['instructed']['letter']}'s fact instruction, on the project and on Noor's actor:")
    emit("text", wrap(f"“{d['instruction']}”") + "\n")
    for scope in (("--project", w["instructed"]), ("--actor", w["instructed-noor"])):
        cli.run("fact", "instruction", "set", *scope, "--text", d["instruction"], scoped=True)
    for arm, projects, noor in (("spoken", [w["spoken"]], w["spoken-noor"]), ("instructed", [w["instructed"]], w["instructed-noor"]),
                                ("logged", [w["spoken"], w["logged"]], w["spoken-noor"]), ("tracked", [w["spoken"], w["tracked"]], w["spoken-noor"])):
        w[arm + "_boundary"] = cli.run("boundary", "create", "--name", f"Noor's assistant ({ARMS[arm]['letter']})", "--custom-id", cid(arm),
                                       "--projects", ",".join(projects), "--human-actor", noor, scoped=True, echo=arm in ("spoken", "tracked"))["id"]
    w["listed_boundary"] = w["spoken_boundary"]
    note("a boundary is what the assistant may read: C and D read A's memory plus one project of records")
    emit("world", "", **w)
    return w


def load_world(cli: CLI) -> dict:
    p = {x["custom_id"]: x["id"] for x in demo_projects(cli)}
    b = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    if not all(cid(k) in p for k in (*COPIES, *RECORDS)) or not all(cid(k) in b for k in ARMS if k != "listed"):
        die("the demo memory does not exist yet; run `python3 demo.py` first")
    w = {**{k: p[cid(k)] for k in (*COPIES, *RECORDS)}, **{k + "_boundary": b[cid(k)] for k in ARMS if k != "listed"}}
    w["listed_boundary"] = w["spoken_boundary"]
    for a in demo_actors(cli):
        w[a["custom_id"][len(PREFIX) + 1:]] = a["id"]
    return w


# --------------------------------------------------------------------------- step 3: seven sessions, and the app's records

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


def ingest_copy(cli: CLI, w: dict, copy: str, t0: float) -> None:
    """Seven DIRECT conversations, each extracted before the next one starts: a later session has to find the earlier facts."""
    d = load_data()
    who = {"noor": w[f"{copy}-noor"], "bot": w[f"{copy}-bot"]}
    for n, s in enumerate(d["sessions"]):
        echo = copy == "spoken" and n == 0
        conv = cli.run("conv", "create", "--project", w[copy], "--actors", f"{who['noor']},{who['bot']}", "--kind", "DIRECT", "--name",
                       f"Session {short_day(s['at'])}", "--custom-id", cid("conv", copy, s["id"]), scoped=True, echo=echo)["id"]
        for i, t in enumerate(s["turns"]):
            append(cli, conv, who[t["who"]], f"m{i:02d}", s["at"].replace("T09:00", f"T09:{i:02d}"), t["text"], echo=echo and i < 2)
        done = cooked(cli, conv, echo)
        emit("progress", f"    {ARMS[copy]['letter']}  session of {short_day(s['at'])} {'extracted' if done else 'still extracting after 420 s'} · {int(time.time() - t0)} s",
             copy=copy, session=s["id"], done=done)


def record_text(p: dict, d: dict, state: str) -> str:
    """`made`: what C stores and D starts from. `now`: the same record after the delivery or the new date."""
    head = f"Promise to {p['to']}: {p['item']}. Made {day(p['made'])}."
    if state == "made":
        return f"{head} Due {day(p['due'])}."
    if p["closed"]:
        at = next(s["at"] for s in d["sessions"] if s["id"] == p["closed"])
        return f"{head} Status: delivered, noted {day(at)}."
    return f"{head} Status: open, due {day(p['now_due'])}" + (f" (moved from {day(p['due'])})." if p["moved"] else ".")


def meta(p: dict, state: str) -> str:
    return json.dumps({"kind": "promise", "id": p["id"], "to": p["to"], "due": p["now_due"] if state == "now" else p["due"],
                       "status": "delivered" if state == "now" and p["closed"] else "open"})


def write_records(cli: CLI, w: dict) -> None:
    d = load_data()
    ps = d["promises"]
    for c in RECORDS:
        texts = [record_text(p, d, "made") for p in ps]
        cli.run("fact", "add", *texts, "--project", w[c], scoped=True, echo=c == "tracked")
    ids = {f["fact"]: f["id"] for f in project_facts(cli, w["tracked"])}

    def update(p: dict) -> None:
        cli.run("fact", "update", ids[record_text(p, d, "made")], "--project", w["tracked"], "--text", record_text(p, d, "now"),
                "--metadata", meta(p, "now"), scoped=True, echo=p["id"] in ("joss_intro", "lena_figure"))

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(update, ps))
    note(f"C and D: one record per promise, {len(ps)} each. D's are updated: {sum(bool(p['closed']) for p in ps)} delivered, "
         f"{sum(bool(p['moved']) for p in ps)} moved, the rest marked open")


def ingest(cli: CLI, w: dict) -> None:
    d = load_data()
    for s in d["sessions"]:
        closed = [p for p in d["promises"] if p["closed"] == s["id"]]
        made = [p for p in d["promises"] if p["made"] == s["at"][:10]]
        moved = [p for p in d["promises"] if p["moved"] and p["moved"]["session"] == s["id"]]
        emit("text", f"\n    {short_day(s['at'])}   " + " · ".join(x for x in (f"{len(made)} promised", closed and f"{len(closed)} delivered", moved and f"{len(moved)} moved") if x))
        for t in s["turns"]:
            if t["who"] == "noor":
                emit("text", wrap(t["text"], "      Noor  "))
    emit("text", "")
    emit("sessions", "", sessions=d["sessions"], promises=d["promises"])
    t0 = time.time()
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(ingest_copy, cli, w, c, t0) for c in COPIES] + [pool.submit(write_records, cli, w)]
        for j in jobs:
            j.result()
    time.sleep(8)   # `cook-status` can finish a moment before the facts are listed


# --------------------------------------------------------------------------- step 4: what memory says

SAYS = {"delivered": "✓ delivered", "garbled": "✗ garbled", "planned": "✗ only the promise", "nothing": "– nothing",
        "new date": "✓ new date", "old date": "✗ old date"}


def look(cli: CLI, w: dict) -> dict:
    d = load_data()
    out: dict = {"facts": {}, "rows": {}}
    for c in COPIES:
        facts = [f["fact"] for f in project_facts(cli, w[c], echo=c == "spoken") + actor_facts(cli, w[f"{c}-noor"], echo=c == "spoken")]
        out["facts"][c], out["rows"][c] = facts, census(d, facts)
    emit("text", f"\n    {'':<46}{'A as spoken':<24}B + instruction")
    for title, pick in (("delivered (14)", lambda p: p["closed"]), ("date moved (2)", lambda p: p["moved"]), ("open (8)", lambda p: not p["closed"] and not p["moved"])):
        emit("text", f"    {title}")
        for i, p in enumerate(d["promises"]):
            if pick(p):
                cells = [out["rows"][c][i] for c in COPIES]
                emit("text", f"      {p['to'].replace('the ', ''):<14}{textwrap.shorten(p['item'], 29, placeholder='…'):<30}"
                     + "".join(f"{('✓ promise' if x['ok'] and x['says'] == 'planned' else SAYS[x['says']]):<24}" for x in cells))
    for c in COPIES:
        rows = [(p, r) for p, r in zip(d["promises"], out["rows"][c])]
        done = [r for p, r in rows if p["closed"]]
        k = {s: sum(r["says"] == s for r in done) for s in ("delivered", "garbled", "planned", "nothing")}
        note(f"{ARMS[c]['letter']}: {len(out['facts'][c])} facts. Of 14 deliveries: {k['delivered']} recorded, {k['garbled']} garbled, "
             f"{k['planned']} still only the promise, {k['nothing']} nothing. New dates {sum(r['ok'] for p, r in rows if p['moved'])}/2, "
             f"open promises {sum(r['ok'] for p, r in rows if not p['closed'] and not p['moved'])}/8")
    back = next((r["fact"] for r in out["rows"]["spoken"] if r["says"] == "garbled"), "")
    if back:
        emit("text", "\n    for example:\n" + wrap(f"“{back}”"))
    emit("census", "", **out)
    return out


# --------------------------------------------------------------------------- step 5: the same three lists, by code

def by_code(cli: CLI, w: dict, echo: bool = True) -> dict:
    """D's records read back with `fact list`, filtered on their metadata. No model."""
    d = load_data()
    recs = [dict(f.get("metadata") or {}, fact=f["fact"]) for f in project_facts(cli, w["tracked"], echo=echo)]
    recs = [r for r in recs if r.get("kind") == "promise"]
    if len(recs) != len(d["promises"]):
        die(f"expected {len(d['promises'])} promise records in memory, found {len(recs)}; run the demo again")
    left = sorted((r for r in recs if r["status"] == "open"), key=lambda r: r["due"])
    end = (TODAY + timedelta(days=6)).isoformat()
    got = {"open": left, "week": [r for r in left if TODAY.isoformat() <= r["due"] <= end], "overdue": [r for r in left if r["due"] < TODAY.isoformat()]}
    return dict(records=recs, lists={k: [r["id"] for r in v] for k, v in got.items()},
                ok=all(sorted(r["id"] for r in v) == sorted(expected(d, k)) for k, v in got.items()))


def listed_prompt(d: dict, c: dict) -> str:
    """What E adds to the system prompt. The dates are compared here, not by the model."""
    fact = {r["id"]: r["fact"] for r in c["records"]}
    soon = c["lists"]["overdue"] + c["lists"]["week"]
    groups = (("Overdue", c["lists"]["overdue"]), ("Due this week, Monday 19 to Sunday 25 October", c["lists"]["week"]),
              ("Open, due later", [i for i in c["lists"]["open"] if i not in soon]), ("Delivered", [r["id"] for r in c["records"] if r["status"] == "delivered"]))
    return d["records_intro"] + "".join(f"\n\n{name}:\n" + "\n".join("- " + fact[i] for i in ids) for name, ids in groups)


def show_code(d: dict, c: dict) -> None:
    for k, name in (("overdue", "overdue"), ("week", "due this week"), ("open", "open, all of them")):
        emit("text", f"\n    {name}: {len(c['lists'][k])}")
        for i in c["lists"][k]:
            p = promise(d, i)
            emit("text", f"      {short_day(p['now_due']):<12}{p['item']} → {p['to']}")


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
    if arm != "listed":
        return d["system"]
    return f"{d['system']}\n\n{listed_prompt(d, by_code(cli, w, echo=False))}"


def one_ask(cli: CLI, w: dict, arm: str, q: dict, system: str, echo: bool = False) -> dict | None:
    r = router(cli, q["say"], system, w[arm + "_boundary"], echo=echo)
    if r is None:
        return None
    return dict(arm=arm, q=q["id"], reply=r["reply"], prompt_tokens=r["prompt_tokens"], **grade(load_data(), q, r["reply"]))


def mark(r: dict) -> str:
    if "want" in r:
        return f"{len(r['found'])}/{r['want']}" + (f" +{len(r['extra'])}" if r["extra"] else "") + (" ✓" if r["ok"] else "")
    return MARK[r["said"]]


def ask_all(cli: CLI, w: dict, arm: str) -> list[dict]:
    d = load_data()
    note(ARMS[arm]["how"])
    system = system_prompt(cli, w, arm)
    qs = d["questions"]
    with ThreadPoolExecutor(WORKERS) as pool:
        jobs = [(q, i) for q in qs for i in range(ASKS)]
        rows = [r for r in pool.map(lambda j: one_ask(cli, w, arm, j[0], system, echo=j[0]["id"] == "Q4" and j[1] == 0), jobs) if r]
    if rows:
        for k, spec in KINDS.items():
            emit("text", f"\n    {spec['label']} — right: {spec['right']}")
            for q in (q for q in qs if q["kind"] == k):
                emit("text", f"      {textwrap.shorten(q['say'], 70, placeholder='…'):<72}" + " · ".join(mark(r) for r in rows if r["q"] == q["id"]))
        bad = sorted((r for r in rows if r["q"] in ("Q4", "Q5", "Q6", "Q7", "Q8", "Q9")), key=lambda r: r["ok"])
        q = next(q for q in qs if q["id"] == bad[0]["q"])
        emit("text", f"\n    “{q['say']}”\n" + wrap(f"→ “{textwrap.shorten(bad[0]['reply'], 200)}”"))
    emit("arm", "", arm=arm, rows=rows)
    return rows


# --------------------------------------------------------------------------- pipeline

TOTAL = 11


def archive() -> None:
    """Keep the last run's report before this one overwrites it."""
    old = OUT / "report.json"
    if old.exists():
        (OUT / "runs").mkdir(exist_ok=True)
        old.rename(OUT / "runs" / f"report-{int(old.stat().st_mtime * 1000)}.json")


def of_kind(d: dict, rows: list[dict], kind: str, want: str = "") -> list[dict]:
    ids = {q["id"] for q in d["questions"] if q["kind"] == kind and (not want or q["want"] == want)}
    return [r for r in rows if r["q"] in ids]


def score(d: dict, runs: dict[str, list[dict]]) -> dict:
    lines: list[tuple[str, str, dict]] = []

    def add(name: str, tone: str, cell) -> None:
        lines.append((name, tone, {a: cell(runs[a]) for a in ARMS}))

    def count(kind: str, said: str):
        return lambda rows: [sum(r["said"] == said for r in of_kind(d, rows, kind)), len(of_kind(d, rows, kind))]

    add("already delivered: “No”", "good", count("delivered", "right"))
    add("    “you still owe it”", "bad", count("delivered", "owed"))
    add("    delivery told backwards", "bad", count("delivered", "backwards"))
    add("    “not recorded”", "bad", count("delivered", "unknown"))
    add("moved: the new date", "good", count("moved", "right"))
    add("still open: “Yes”", "good", count("open", "right"))
    for want, name in (("open", "everything I owe"), ("week", "due this week"), ("overdue", "overdue")):
        add(f"{name}: items named", "good", lambda rows, want=want: [sum(len(r["found"]) for r in of_kind(d, rows, "list", want)), sum(r["want"] for r in of_kind(d, rows, "list", want))])
        add("    items that do not belong", "count", lambda rows, want=want: [sum(len(r["extra"]) for r in of_kind(d, rows, "list", want)), 0])
    add("research notes: right", "good", count("note", "right"))
    emit("text", f"\n    {'':<32}" + "".join(f"{ARMS[a]['short']:>19}" for a in ARMS))
    for name, tone, cells in lines:
        emit("text", f"    {name:<32}" + "".join(f"{(str(c[0]) if tone == 'count' else f'{c[0]}/{c[1]}'):>19}" for c in cells.values()))
    totals = {a: [sum(r["ok"] for r in runs[a]), len(runs[a])] for a in ARMS}
    emit("text", f"    {'all questions, fully right':<32}" + "".join(f"{f'{t[0]}/{t[1]}':>19}" for t in totals.values()))
    out = dict(rows=[dict(name=n, tone=t, cells=c) for n, t, c in lines], totals=totals)
    emit("score", "", **out)
    return out


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    archive()
    d = load_data()
    check_grader(d)
    banner(2, TOTAL, "Set up — two copies of Noor's memory, two projects of records")
    w = setup(cli)
    banner(3, TOTAL, "Seven sessions, 7 September to 16 October — 24 promises, 14 delivered, 2 moved")
    ingest(cli, w)
    banner(4, TOTAL, "What memory says about each promise")
    cen = look(cli, w)
    banner(5, TOTAL, "What is still owed? — the app's records, read by code")
    code = by_code(cli, w)
    show_code(d, code)
    emit("code", "", lists=code["lists"], ok=code["ok"], prompt=listed_prompt(d, code))
    runs: dict[str, list[dict]] = {}
    for n, (arm, spec) in enumerate(ARMS.items(), 6):
        banner(n, TOTAL, f"{spec['letter']} — {spec['label']}")
        runs[arm] = ask_all(cli, w, arm)
    banner(TOTAL, TOTAL, "Scoreboard — the same questions, the same model")
    complete = all(len(runs[a]) == len(d["questions"]) * ASKS for a in ARMS)
    sc = score(d, runs) if complete else None
    if not complete:
        note("no scoreboard: MemoryRouter did not answer every call")
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(started=int(t0), prefix=PREFIX, census=cen, code=dict(lists=code["lists"], ok=code["ok"]), runs=runs, score=sc, tokens=dict(tok),
                   seconds=int(time.time() - t0), router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} prompt + {tok['completion']:,} reply "
                 f"tokens, billed to your MemoryLake balance.\n  Every fact, reply and grade: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=dict(tok), router=cli.router_ok, seconds=summary["seconds"])  # type: ignore[attr-defined]
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def ask(cli: CLI, question: str) -> dict:
    """One question, once through each arm. Any question works; the 16 the demo asks are graded too."""
    d = load_data()
    question = " ".join(question.split())
    if not 3 <= len(question) <= 300:
        die("ask a question, e.g. 'Do I still owe Joss comments on his introduction?'")
    w = load_world(cli)
    q = next((q for q in d["questions"] if q["say"].lower() == question.lower()), None)
    out = dict(say=question, right=KINDS[q["kind"]]["right"] if q else "", rows=[])
    for a in ARMS:
        r = router(cli, question, system_prompt(cli, w, a), w[a + "_boundary"], echo=True)
        if r is None:
            die("MemoryRouter is not available on this account (no balance)")
        g = grade(d, q, r["reply"]) if q else {}
        out["rows"].append(dict(arm=a, reply=r["reply"], **g))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "memory", "owed", "ask", "cleanup"],
                    help="run = full demo (default); memory = what extraction kept about each promise; owed = what is still owed, read from the "
                         "app's records by code; ask '<question>' = one question through A to E; cleanup = delete everything")
    ap.add_argument("question", nargs="*", help="for ask: a question (default: the one about Joss)")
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
        banner(2, 2, "What memory says about each promise")
        look(cli, load_world(cli))
    elif args.command == "owed":
        banner(2, 2, "What is still owed? — read by code")
        show_code(d, by_code(cli, load_world(cli)))
    elif args.command == "ask":
        banner(2, 2, "One question, five ways")
        r = ask(cli, " ".join(args.question) or d["questions"][3]["say"])
        emit("text", f"\n  “{r['say']}”" + (f" — right: {r['right']}" if r["right"] else ""))
        for x in r["rows"]:
            emit("text", f"\n  {ARMS[x['arm']]['letter']}  {ARMS[x['arm']]['label']}" + (f"   [{mark(x)}]" if "said" in x else ""))
            emit("text", "\n".join(wrap(line, "    ") if line.strip() else "" for line in x["reply"].splitlines()))
    else:
        run_pipeline(cli, reset=args.reset)
        print("\nDone. Try `python3 demo.py owed` or `python3 demo.py ask 'Is anything I promised overdue?'`; `python3 demo.py cleanup` removes the demo data.")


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

#!/usr/bin/env python3
"""research-figure-memory — a figure in memory with one bar missing: the numbers after the gap move over.

The Fernhill Institute (a fictional policy research group) publishes two heat-pump survey figures, the value printed on
every bar. One bar is missing in each: a barrier that was not asked about in Wave 1, a region with too few answers. On
the page that is obvious, there is a hole. MemoryLake indexes a figure by looking at it: a sentence or two, then the
text printed on it, read off in one flat list. A hole is not text. The list holds eight regions and seven numbers, and
an assistant that pairs them by counting gives regions after the hole another region's number.

The demo shows:
  · what the index keeps from each figure (`search --types document`): how many of the printed values, how the list keeps
    names and values, and whether anything in it says that a place is empty;
  · six questions the team asks (two look-ups, a difference, a change between waves, and two about the empty places
    themselves), through four boundaries: the figures as published, with "no data" / "not asked" printed in the empty
    place, redrawn as one row per bar with name, wave and value in one label, and as published plus the data behind
    them (CSV); each answered several times and graded against the survey data, bar by bar; a checker call (Claude copies
    out what it was given) shows what MemoryRouter attached for every question.

What the index says about a figure, and what the model makes of it, vary from run to run; the README reports totals
over all runs.

Subcommands: `run` (default), `figure A|B` (one figure as the index holds it, next to the survey data), `cleanup`.

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (96 calls per run).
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

PREFIX = "mlu-rfm"  # memorylake-usecases / research-figure-memory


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

    # Router calls are retried too: a dropped connection before the reply costs nothing to repeat. So are uploads:
    # the demo always uploads with --on-conflict overwrite, so a second attempt replaces the same file.
    READ_ONLY = {"get", "list", "cook-status", "status", "current", "me", "search", "chat", "messages", "responses", "balance",
                 "upload"}
    TRANSIENT = ("could not connect", "tls handshake", "connection reset", "timed out",
                 "error sending request", "connection closed", "temporarily unavailable", "internal_error",
                 "http 502", "http 503", "http 504")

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
            if retryable and attempt < 4 and e.has(*self.TRANSIENT):
                attempt += 1
                note(f"network hiccup; retry {attempt}/4 in {2 * attempt}s")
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


MODEL = "gpt-4o-mini"             # answers: router chat (OpenAI Chat Completions)
CHECK_MODEL = "claude-haiku-4-5"  # checker: router messages, copies out what it was given
RUNS = 3                          # answers per question per boundary
CHECKS = 1                        # checker calls per question per boundary
ARMS = ("published", "marked", "rows", "with-data")
CHART_ARMS = ("published", "marked", "rows")


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "survey.json").read_text(encoding="utf-8"))


def cid(*parts: str) -> str:
    return "-".join([PREFIX, *parts])


def lib_name(file: str) -> str:
    return f"{PREFIX}-{file}"


def arm_files(d: dict, arm: str) -> list[str]:
    """The files an arm's project holds, figures first."""
    return [f["file"] + s for s in d["arms"][arm]["suffixes"] for f in d["figures"]]


def all_files(d: dict) -> list[str]:
    out: list[str] = []
    for arm in ARMS:
        out += [f for f in arm_files(d, arm) if f not in out]
    return out


def figure(d: dict, fid: str) -> dict:
    for f in d["figures"]:
        if f["id"] == fid.strip().upper():
            return f
    die(f"no figure {fid!r}; one of: {', '.join(f['id'] for f in d['figures'])}")


def fig_in_name(d: dict, name: str) -> dict | None:
    return next((f for f in d["figures"] if f["file"] in (name or "")), None)


def file_kind(name: str) -> str:
    return ("CSV" if name.endswith(".csv") else "gap marked" if "-marked" in name else "one row per bar"
            if "-rows" in name else "as published")


def short_file(d: dict, name: str) -> str:
    """mlu-rfm-fig-a-barriers-marked.png → figure A, gap marked"""
    f = fig_in_name(d, name)
    return f"figure {f['id'] if f else '?'}, {file_kind(name)}"


def printed(fig: dict) -> list[float]:
    """The values printed on a figure, left to right. The empty place has none."""
    return [v for vals in fig["values"].values() for v in vals if v is not None]


def bar(fig: dict, ref: list) -> float | None:
    return fig["values"][ref[0]][ref[1]]


def gap_of(fig: dict) -> tuple[str, int]:
    return next((n, s) for n, vals in fig["values"].items() for s, v in enumerate(vals) if v is None)


# --------------------------------------------------------------------------- grading

NUMBER = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w]|\.\d)")
# Not figures: file names, "Wave 2", years.
NOISE = re.compile(r"\S*" + re.escape(PREFIX) + r"\S*|\bwaves?\s*[12](?:\s*(?:and|to|&)\s*(?:wave\s*)?[12])?\b|\b20\d\d\b", re.I)
ZERO = re.compile(r"\b(?:zero|0(?:\.0)?\s*(?:%|percent))", re.I)


def same(a: float, b: float) -> bool:
    return abs(a - b) < 0.051


def numbers(text: str) -> list[float]:
    return [float(x) for x in NUMBER.findall(NOISE.sub(" ", text or ""))]


def truth_text(d: dict, q: dict) -> str:
    fig = figure(d, q["fig"])
    if q["kind"] == "lookup":
        return f"{q['bar'][0]} {bar(fig, q['bar']):g}"
    if q["kind"] == "gap":
        return f"{q['bar'][0]}: {fig['gap']['mark']} (no figure to give)"
    a, b = (bar(fig, r) for r in q["bars"])
    if q["kind"] == "diff":
        return f"{q['bars'][0][0]} {a:g} − {q['bars'][1][0]} {b:g} = {a - b:.1f} points"
    return f"{q['bars'][0][0]} {a:g} → {b:g} ({b - a:+.1f} points)"


def claims(text: str, names: list[str]) -> list[tuple[str | None, float]]:
    """Which bar a reply gives each number to: names and numbers are read in order. One number goes to the last name before
    it; as many numbers as names ("Westfield and Midvale had 13.6% and 7.1%") pair up in order; "13.6% in Westfield" goes to
    the name that follows. A number next to "percentage points" is a difference and has no owner."""
    text = NOISE.sub(lambda m: " " * len(m.group(0)), text or "")
    toks = [(m.start(), m.end(), "n", m.group(0)) for n in names for m in re.finditer(re.escape(n), text, re.I)]
    toks += [(m.start(), m.end(), "v", float(m.group(1))) for m in NUMBER.finditer(text)
             if not re.match(r"\s*%?\s*(?:percentage[- ])?points?\b", text[m.end():], re.I)]
    toks.sort()
    canon = {n.lower(): n for n in names}
    out: list[tuple[str | None, float]] = []
    i, seen = 0, []
    while i < len(toks):
        if toks[i][2] == "n":
            seen.append(canon[toks[i][3].lower()])
            i += 1
            continue
        j = i
        while j < len(toks) and toks[j][2] == "v":
            j += 1
        vals = [t[3] for t in toks[i:j]]
        if len(vals) == 1 and j < len(toks) and re.fullmatch(r"\s*(?:%|percent)?\s*(?:of households\s*)?(?:in|for)\s*",
                                                              text[toks[j - 1][1]:toks[j][0]], re.I):
            out.append((canon[toks[j][3].lower()], vals[0]))
            i, seen = j + 1, []
            continue
        uniq = list(dict.fromkeys(seen))
        if len(vals) == 1:
            out.append((seen[-1] if seen else None, vals[0]))
        elif len(uniq) == len(vals):
            out += list(zip(uniq, vals))
        else:
            out += [(None, v) for v in vals]
        i, seen = j, []
    return out


def grade(d: dict, q: dict, reply: str) -> dict:
    """right = the asked figure(s) on the right bar, and nothing false; for the empty place: no number given for it.
    wrong = a number that belongs to another bar, one that is nowhere, or 0 for the empty place; partial = some of what was
    asked, nothing wrong; none = no figure at all. `why` says what a wrong number is: "moved" (printed on the figure, over
    another bar), "zero" (the empty place read as 0), or "invented" (nowhere on the figure)."""
    fig = figure(d, q["fig"])
    text = reply or ""
    nums = numbers(text)
    bad: list[str] = []
    why: list[str] = []

    def blame(what: str, v: float) -> None:
        bad.append(f"{what} {v:g}")
        why.append("zero" if v == 0 else "moved" if any(same(v, x) for x in printed(fig)) else "invented")

    if not text.strip():
        return dict(verdict=None, bad=[], why=[])
    if q["kind"] == "gap":
        name, s = q["bar"]
        # "asked only in Wave 2, where it was 14.7%" is true; the same number given for Wave 1 is not.
        others = [v for i, v in enumerate(fig["values"][name]) if i != s and v is not None]
        declines = bool(re.search(r"\bnot\b|\bno\b|n't\b|\bonly\b|\bunavailable\b", text, re.I))
        for v in nums:
            if v == 0 or not (declines and any(same(v, x) for x in others)):
                blame(name, v)
        if ZERO.search(text) and 0 not in nums:
            blame(name, 0.0)
        return dict(verdict="wrong" if bad else "right", bad=bad, why=sorted(set(why)))
    if q["kind"] == "lookup":
        want = bar(fig, q["bar"])
        for v in nums:
            if not same(v, want):
                blame(q["bar"][0], v)
        hit = any(same(v, want) for v in nums)
        return dict(verdict="wrong" if bad else "right" if hit else "none", bad=bad, why=sorted(set(why)))
    a, b = (bar(fig, r) for r in q["bars"])
    gap = abs(a - b)
    if q["kind"] == "diff":
        names = [r[0] for r in q["bars"]]
        for owner, v in claims(text, names):
            if owner and not same(v, dict(zip(names, (a, b)))[owner]) and not same(v, gap):
                blame(owner, v)
        if not bad:
            for v in nums:
                if not any(same(v, x) for x in (a, b, gap)):
                    blame("difference", v)
        if not bad and re.search(r"\b(?:lower|less)\b", text, re.I):
            bad.append("the other way round")
            why.append("moved")
        done = any(same(v, gap) for v in nums)
    else:
        levels = [v for v in nums if not same(v, gap)]
        for want, v in zip((a, b), levels[:2]):
            if not same(v, want):
                blame(q["bars"][0][0], v)
        done = len(levels) >= 2
    verdict = "wrong" if bad else "right" if done else "partial" if nums else "none"
    return dict(verdict=verdict, bad=bad, why=sorted(set(why)))


MARK = {"right": "✓", "wrong": "✗", "partial": "◐", "none": "·", None: "–"}


def check_numbers(d: dict) -> None:
    """Every printed value is distinct and none equals an axis label, so a number in a reply points at one bar."""
    for fig in d["figures"]:
        vals = printed(fig)
        if len({round(v, 1) for v in vals}) != len(vals) or any(same(v, t) for v in vals for t in fig["axis"]):
            die(f"data/survey.json: figure {fig['id']} — values must be distinct and differ from the axis labels")


# --------------------------------------------------------------------------- step 2: setup

def find_project(cli: CLI, name: str, echo: bool = False):
    return cli.try_run("proj", "get", cid(name), "--by-custom-id", scoped=True, echo=echo)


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


def demo_files(cli: CLI, echo: bool = False) -> list[dict]:
    items, token = [], None
    while True:
        args = ["lib", "list", "--page-size", "50"]
        if token:
            args += ["--continuation-token", token]
        page = cli.run(*args, echo=echo and token is None) or {}
        items += page.get("items") or []
        token = page.get("continuation_token")
        if not token:
            break
    return [i for i in items if (i.get("name") or "").startswith(PREFIX + "-")]


def setup(cli: CLI) -> dict:
    if demo_boundaries(cli) or any(find_project(cli, a) for a in ARMS) or demo_files(cli):
        note("an earlier run left the team's memory behind; starting over")
        cleanup(cli, quiet=True)
    d = load_data()
    world: dict = dict(project={}, boundary={})
    for arm in ARMS:
        label = d["arms"][arm]["label"]
        p = cli.run("proj", "create", "--name", f"{d['institute']} — heat-pump survey ({label})",
                    "--custom-id", cid(arm), "--description", f"Heat-pump survey: {label}. Demo data.", scoped=True)
        b = cli.run("boundary", "create", "--name", f"Research assistant: {label}", "--custom-id", cid(arm),
                    "--projects", p["id"], scoped=True)
        world["project"][arm], world["boundary"][arm] = p["id"], b["id"]
    note("four projects, a boundary over each. Every answer is `router chat … --boundary` and MemoryRouter picks "
         "what to attach")
    emit("world", "", **world)
    return world


def load_world(cli: CLI) -> dict:
    bs = {x["custom_id"]: x["id"] for x in demo_boundaries(cli)}
    world: dict = dict(project={}, boundary={})
    for arm in ARMS:
        p = find_project(cli, arm)
        if not p or cid(arm) not in bs:
            die("the demo memory does not exist yet; run `python3 demo.py` first")
        world["project"][arm], world["boundary"][arm] = p["id"], bs[cid(arm)]
    return world


# --------------------------------------------------------------------------- step 3: the figures

def wait_docs(cli: CLI, project: str, n: int) -> list[dict]:
    for attempt in range(72):
        page = cli.run("proj", "doc", "list", "--project", project, "--page-size", "100", scoped=True,
                       echo=False) or {}
        docs = page.get("items") or []
        okay = [x for x in docs if x.get("status") == "okay"]
        if len(okay) >= n:
            return okay
        bad = [x for x in docs if x.get("status") == "error"]
        if bad:
            die(f"{len(bad)} document(s) failed to process: " + ", ".join(x.get("name", "?") for x in bad))
        time.sleep(5)
    die("the documents are still processing after 6 minutes; run again later")


def import_arm(cli: CLI, world: dict, arm: str, items: dict[str, str]) -> None:
    d = load_data()
    files = arm_files(d, arm)
    project = world["project"][arm]
    try:
        cli.run("proj", "doc", "import", "--project", project, *[items[f] for f in files], "--wait", scoped=True)
    except CLIError as e:
        if not e.has(*CLI.TRANSIENT):
            raise
        note(f"the import call for {arm} hit a network error; waiting for the documents already submitted")
    wait_docs(cli, project, len(files))


def store(cli: CLI, world: dict) -> None:
    d = load_data()
    files = all_files(d)
    missing = [f for f in files if not (DATA / f).exists()]
    if missing:
        die(f"missing {', '.join(missing)}; run `python3 data/make_figures.py`")
    lines = [f"\n  {d['study']} — two published figures, the value printed on every bar, one bar missing in each:"]
    for f in d["figures"]:
        name, s = gap_of(f)
        where = name + (f", {f['series'][s]}" if len(f["series"]) > 1 else "")
        lines += [f"    {f['file'] + '.png':<20} {f['title']}",
                  f"    {'':<20} {len(printed(f))} values printed; none for {where}: {f['gap']['why']}"]
    a = d["figures"][0]
    csv = {f["id"]: (DATA / f"{f['file']}.csv").read_text(encoding="utf-8").splitlines() for f in d["figures"]}
    lines += ["  the same two figures, kept three other ways:",
              f"    {a['file']}-marked.png   “{a['gap']['mark']}” printed where the bar would be",
              f"    {a['file']}-rows.png     one row per bar, one label: “Installer wait, Wave 2 (2026): 29.3”",
              f"    {a['file']}.csv          the data behind the figure:"]
    lines += [f"      {x}" for x in csv[a["id"]][:5]] + [f"      … {len(csv[a['id']]) - 5} more rows"]
    for arm in ARMS:
        lines.append(f"  project “{d['arms'][arm]['short']}”: " + ", ".join(arm_files(d, arm)))
    emit("text", "\n".join(lines))
    t0 = time.time()

    def upload(k: int, f: str) -> tuple[str, str]:
        return f, cli.run("lib", "upload", os.path.relpath(DATA / f), "--name", lib_name(f), "--on-conflict",
                          "overwrite", echo=k < 2)["item_id"]

    with ThreadPoolExecutor(4) as pool:
        items = dict(pool.map(lambda job: upload(*job), enumerate(files)))
    note(f"{len(files)} files uploaded to the Library; each project imports its own set")
    with ThreadPoolExecutor(len(ARMS)) as pool:
        for fut in [pool.submit(import_arm, cli, world, arm, items) for arm in ARMS]:
            fut.result()
    note(f"all documents indexed in {int(time.time() - t0)} s (images are looked at by a vision model on import)")
    emit("memory", "", files=files, csv=csv)


# --------------------------------------------------------------------------- step 4: the figures in the index

def values_in(fig: dict, text: str) -> list[float]:
    """Which of the values printed on a figure appear in a piece of text."""
    nums = numbers(text)
    return [v for v in printed(fig) if any(same(v, n) for n in nums)]


LAYOUT = {"together": "each name with its value", "alternating": "names and values taking turns",
          "apart": "all numbers in one run, all names in another", "none": "not all values"}


def layout_of(fig: dict, texts: list[str]) -> str:
    """How the list read off the figure keeps names and values: "together" (in one cell), "alternating" (names and values
    take turns), "apart" (a run of numbers and a run of names), or "none" (no text holds all the values)."""
    for text in texts:
        if len(values_in(fig, text)) < len(printed(fig)):
            continue
        cells = [c.strip() for c in re.split(r"[|\n]", text)]
        kinds = ["n" if c in fig["values"] else "v" if re.fullmatch(r"\d+(?:\.\d+)?", c)
                 and any(same(float(c), v) for v in printed(fig)) else "" for c in cells]
        kinds = [k for k in kinds if k]
        if "v" not in kinds:
            return "together"
        turns = 1 + sum(x != y for x, y in zip(kinds, kinds[1:]))
        return "apart" if turns <= 2 else "alternating"
    return "none"


def index_docs(cli: CLI, project: str, query: str, echo: bool = False) -> list[dict]:
    """Every document `search --types document` returns for the project, with all the text the index holds for it:
    the document summary and, for every item, its text, its caption, its summary and its highlighted chunks."""
    res = cli.run("search", query, "--projects", project, "--types", "document", "--top-k", "8",
                  scoped=True, echo=echo) or {}
    out = []
    for doc in res.get("documents") or []:
        name = doc.get("document_name") or doc.get("file_name") or ""
        texts: list[str] = [(doc.get("document_summary") or "").strip()]
        for it in doc.get("items") or []:
            chunks = "\n".join((ch.get("text") or "") for ch in (it.get("highlight") or {}).get("chunks") or [])
            texts += [str(it.get(k) or "").strip() for k in ("caption", "summary_text", "text")] + [chunks.strip()]
        seen: list[str] = []
        for t in texts:  # the same description comes back as the document summary and as the figure's
            t = t[len(name):].strip() if t.startswith(name) else t
            if t and not any(t in s for s in seen):
                seen.append(t)
        out.append(dict(name=name, texts=seen))
    return out


def figure_view(d: dict, doc: dict) -> dict:
    fig = fig_in_name(d, doc["name"])
    blob = "\n".join(doc["texts"])
    return dict(name=doc["name"], file=doc["name"].split(PREFIX + "-", 1)[-1], fig=fig["id"], kind=file_kind(doc["name"]),
                texts=doc["texts"], found=values_in(fig, blob), total=len(printed(fig)), layout=layout_of(fig, doc["texts"]),
                mark=fig["gap"]["mark"] if fig["gap"]["mark"] in blob.lower() else "")


def show_figure(v: dict) -> None:
    lines = [f"\n  {v['name']}  (figure {v['fig']}, {v['kind']})"]
    for t in v["texts"]:
        lines += ["    " + x for x in _wrap(t, 108)]
    lines.append(f"    → {len(v['found'])} of {v['total']} printed values in this text, kept as {LAYOUT[v['layout']]}; "
                 + (f"it says “{v['mark']}”" if v["mark"] else "no word about the empty place in the list"
                    if "|" in " ".join(v["texts"]) else "no word about the empty place"))
    emit("text", "\n".join(lines))


def _wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + ([cur] if cur else [])


def figures_in_index(cli: CLI, world: dict, arms=CHART_ARMS, only: str = "", echo: bool = True) -> list[dict]:
    d = load_data()
    jobs = [(arm, f) for arm in arms for f in d["figures"] if only in ("", f["id"])]

    def look(k: int, arm: str, f: dict) -> dict | None:
        docs = index_docs(cli, world["project"][arm], f["title"], echo=echo and k < 2)
        doc = next((x for x in docs if x["name"] == lib_name(f["file"] + d["arms"][arm]["suffixes"][0])), None)
        return dict(figure_view(d, doc), arm=arm) if doc else None

    with ThreadPoolExecutor(3) as pool:
        return [v for v in pool.map(lambda j: look(j[0], *j[1]), enumerate(jobs)) if v]


def show_index(cli: CLI, world: dict) -> dict:
    d = load_data()
    # A figure is described in its own pass, which can land a little after the document is reported as processed.
    for attempt in range(8):
        views = figures_in_index(cli, world, echo=attempt == 0)
        if len(views) == len(CHART_ARMS) * len(d["figures"]) and all(len(" ".join(v["texts"])) > 150 for v in views):
            break
        if attempt == 0:
            note("some figures are not described yet; waiting for the index to finish")
        time.sleep(8)
    else:
        note("some figures still have no description after a minute; going on with what the index holds now")
    if not views:
        die("search did not return the figures yet; run again in a minute")
    for v in views:
        show_figure(v)
    per = {}
    for arm in CHART_ARMS:
        vs = [v for v in views if v["arm"] == arm]
        per[arm] = dict(total=sum(v["total"] for v in vs), found=sum(len(v["found"]) for v in vs),
                        layouts=[f"{v['fig']}: {LAYOUT[v['layout']]}" for v in vs])
    emit("text", "\n  printed values in the index text of the two figures:\n" + "\n".join(
        f"    {d['arms'][a]['short']:<16} {p['found']:>2} of {p['total']}  ({'; '.join(p['layouts'])})" for a, p in per.items()))
    note("this text is what MemoryRouter attaches for a figure — the checker in steps 5-8 copies it out")
    emit("index", "", figures=views, per=per)
    return dict(figures=views, per=per)


# --------------------------------------------------------------------------- MemoryRouter

def router_call(cli: CLI, args: list[str], echo: bool) -> dict | None:
    if not cli.router_ok:  # type: ignore[attr-defined]
        return None
    try:
        res = cli.run("router", *args, echo=echo)
    except CLIError as e:
        if e.has("402", "insufficient", "quota", "balance", "payment required"):
            with LOCK:  # calls run in parallel: say it once
                first, cli.router_ok = cli.router_ok, False  # type: ignore[attr-defined]
            if not first:
                return None
            note("MemoryRouter refused the call for lack of balance on this account:")
            emit("text", "    " + str(e).splitlines()[-1][:300])
            note("model replies below are skipped; the memory steps still run. Top up in the console to see the replies.")
            emit("router_unavailable", "", reason=str(e)[:300])
            return None
        raise
    if not isinstance(res, dict):
        die(f"unexpected router reply: {str(res)[:200]}")
    return res


def count(cli: CLI, prompt: int, reply: int) -> None:
    with LOCK:
        cli.tokens["prompt"] += prompt  # type: ignore[attr-defined]
        cli.tokens["completion"] += reply  # type: ignore[attr-defined]
        cli.tokens["calls"] += 1  # type: ignore[attr-defined]


def write_body() -> Path:
    """The request body every answer call uses. Written once, atomically: answer calls run 8 at a time, and a
    file being rewritten under a concurrent reader is read as empty."""
    path = OUT / "body.json"
    text = json.dumps({"model": MODEL, "messages": [{"role": "system", "content": load_data()["system"]}]},
                      ensure_ascii=False, indent=1)
    with LOCK:
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            OUT.mkdir(exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, path)
    return path


def answer(cli: CLI, q: dict, boundary: str, echo: bool = False) -> dict:
    d = load_data()
    res = router_call(cli, ["chat", q["say"], "--model", MODEL, "--max-tokens", "200", "--temperature", "0",
                            "--body", str(write_body().relative_to(HERE)), "--boundary", boundary], echo)
    if not res:
        return dict(q=q["id"], reply="", prompt_tokens=0, verdict=None, bad=[], why=[])
    u = res.get("usage") or {}
    text = (res["choices"][0]["message"]["content"] or "").strip()
    count(cli, u.get("prompt_tokens", 0), u.get("completion_tokens", 0))
    return dict(q=q["id"], reply=text, prompt_tokens=u.get("prompt_tokens", 0), **grade(d, q, text))


def check(cli: CLI, q: dict, boundary: str, echo: bool = False) -> dict:
    """Ask Claude, through the same boundary, to copy out everything it was given. Its own call: what it is given
    can differ from what the answer call was given."""
    d = load_data()
    res = router_call(cli, ["messages", q["say"], "--model", CHECK_MODEL, "--max-tokens", "2500", "--temperature", "0",
                            "--system", d["checker"], "--boundary", boundary], echo)
    if not res:
        return dict(readable=False, entries=[], declined=False, raw="")
    u = res.get("usage") or {}
    count(cli, u.get("input_tokens", 0), u.get("output_tokens", 0))
    text = "".join(b.get("text", "") for b in res.get("content") or [] if b.get("type") == "text")
    return read_attached(text, u.get("input_tokens", 0))


LABEL = re.compile(r"\((" + re.escape(PREFIX) + r"-[^()\n]+?\.(?:png|csv))(?: / [^()\n]+)?\)")


def read_attached(text: str, tokens: int = 0) -> dict:
    """Each entry the checker copied out: the file it came from, and which of that figure's values its text holds.
    "NONE" is not proof that nothing was attached (the checker has written NONE and then answered from it), so it is
    kept apart as "declined"."""
    d = load_data()
    parts = text.split("```")
    raw = text[:6000]
    if len(parts) < 3:
        return dict(readable=False, entries=[], declined=False, raw=raw, tokens=tokens)
    block = parts[1]
    if block.strip() == "NONE":
        return dict(readable=False, entries=[], declined=True, raw=raw, tokens=tokens)
    marks = list(LABEL.finditer(block))
    entries = []
    if not marks and block.strip():
        # The checker sometimes copies the entries without their "(file)" labels: attribute the copy by the figure's title.
        for f in d["figures"]:
            if f["title"].split(":")[0].split(",")[0] in block:
                entries.append(dict(file="", fig=f["id"], short=f"figure {f['id']} (copied without its file label)",
                                    text=block.strip()[:1500], found=[f"{v:g}" for v in values_in(f, block)]))
        return dict(readable=True, entries=entries, declined=False, raw=raw, tokens=tokens)
    for k, m in enumerate(marks):
        body = block[m.end(): marks[k + 1].start() if k + 1 < len(marks) else len(block)]
        # Entries start with "- "; one without a file label (a note from the caller's own memory, which MemoryRouter can
        # attach as well) is not part of this figure.
        body = re.split(r"\n-(?:\s|$)", body.strip())[0].strip()
        f = fig_in_name(d, m.group(1))
        entries.append(dict(file=m.group(1), fig=f["id"] if f else "", short=short_file(d, m.group(1)), text=body[:1500],
                            found=[f"{v:g}" for v in values_in(f, body)] if f else []))
    return dict(readable=True, entries=entries, declined=False, raw=raw, tokens=tokens)


def merged(entries: list[dict]) -> list[dict]:
    """One line per attached file (a figure can arrive as several entries: its title and its description)."""
    d = load_data()
    out: dict[str, dict] = {}
    for e in entries:
        m = out.setdefault(e["file"] or e["short"], dict(file=e["file"], fig=e["fig"], short=e["short"], found=[], n=0,
                                                         total=len(printed(figure(d, e["fig"]))) if e["fig"] else 0))
        m["n"] += 1
        m["found"] += [f for f in e["found"] if f not in m["found"]]
    return list(out.values())


def attached_state(checks: list[dict]) -> str:
    c = next((c for c in checks if c["readable"]), None)
    if c:
        if not c["entries"]:
            return "nothing attached"
        return "attached " + "; ".join(f"{m['short']} ({len(m['found'])}/{m['total']} values)" for m in merged(c["entries"]))
    return "declined to copy (wrote NONE)" if any(c.get("declined") for c in checks) else "unreadable"


WHY = {"moved": "a number printed over another bar", "zero": "0% for the empty place", "invented": "a number that is nowhere on the figure"}


def worst(answers: list[dict]) -> dict:
    order = {"wrong": 0, "partial": 1, "none": 2, "right": 3, None: 4}
    return sorted(answers, key=lambda a: order[a["verdict"]])[0]


def ask_all(cli: CLI, world: dict, arm: str) -> list[dict]:
    d = load_data()
    boundary = world["boundary"][arm]
    rows = []
    # Every call is submitted up front, 8 at a time; results are shown question by question.
    pool = ThreadPoolExecutor(8)
    jobs = [([pool.submit(answer, cli, q, boundary, n == 0 and k == 0) for k in range(RUNS)],
             [pool.submit(check, cli, q, boundary, n == 0 and k == 0) for k in range(CHECKS)])
            for n, q in enumerate(d["questions"])]
    pool.shutdown(wait=False)
    for q, (futs, chk) in zip(d["questions"], jobs):
        answers = [f.result() for f in futs]
        checks = [f.result() for f in chk]
        emit("text", f"\n  {q['id']}  {q['say']}\n      survey data: {truth_text(d, q)}")
        if not cli.router_ok:  # type: ignore[attr-defined]
            return rows
        state = attached_state(checks)
        emit("text", f"      checker: {state}")
        pick = worst(answers)
        emit("text", f"      answers {' '.join(MARK[a['verdict']] for a in answers)}   "
                     + "e.g. “" + " ".join(pick["reply"].split())[:200] + "”")
        if pick["bad"]:
            emit("text", f"      what is wrong: {'; '.join(pick['bad'])}"
                         + (f"  ({', '.join(WHY[w] for w in pick['why'])})" if pick["why"] else ""))
        rows.append(dict(q=q["id"], arm=arm, answers=answers, checks=checks))
        c = next((c for c in checks if c["readable"]), None)
        emit("asked", "", q=q["id"], arm=arm, say=q["say"], qkind=q["kind"], truth=truth_text(d, q), attached=state,
             entries=merged(c["entries"]) if c else [], declined=any(x.get("declined") for x in checks),
             answers=[dict(verdict=a["verdict"], reply=a["reply"], tokens=a["prompt_tokens"],
                           bad=a["bad"], why=[WHY[w] for w in a["why"]])
                      for a in answers])
    return rows


def tally(rows: list[dict]) -> dict:
    ans = [a for r in rows for a in r["answers"] if a["verdict"]]
    out = {k: sum(a["verdict"] == k for a in ans) for k in ("right", "wrong", "partial", "none")}
    for w in WHY:
        out[w] = sum(w in a["why"] for a in ans)
    out["answers"] = len(ans)
    chk = [c for r in rows for c in r["checks"]]
    d = load_data()
    whole = 0
    for r in rows:
        q = next(x for x in d["questions"] if x["id"] == r["q"])
        need = {f"{v:g}" for v in printed(figure(d, q["fig"]))}
        for c in r["checks"]:
            have = {f for e in c["entries"] if e["fig"] == q["fig"] for f in e["found"]} if c["readable"] else set()
            whole += need <= have
    out["checks"] = dict(readable=sum(c["readable"] for c in chk), declined=sum(bool(c.get("declined")) for c in chk), whole=whole)
    return out


def tally_line(t: dict) -> str:
    c = t["checks"]
    return (f"{t['right']}/{t['answers']} right · {t['wrong']} wrong · {t['partial']} incomplete · {t['none']} no figure  ·  "
            f"checker: every value of the asked figure was attached {c['whole']}/{c['readable']}"
            + (f" ({c['declined']} declined to copy)" if c["declined"] else ""))


def by_layout(d: dict, rows: list[dict], views: list[dict], arm: str) -> dict:
    """An arm's answers, split by how the index kept the figure the question is about: [right, answers]."""
    out: dict[str, list[int]] = {}
    kept = {v["fig"]: v["layout"] for v in views if v["arm"] == arm}
    for r in rows:
        if r["arm"] == arm:
            q = next(x for x in d["questions"] if x["id"] == r["q"])
            t = out.setdefault(kept.get(q["fig"], "none"), [0, 0])
            t[0] += sum(a["verdict"] == "right" for a in r["answers"])
            t[1] += len(r["answers"])
    return out


def layout_line(split: dict) -> str:
    return "; ".join(f"kept as {LAYOUT[k]}: {a}/{n} right" for k, (a, n) in split.items())


def instead(rows: list[dict]) -> list[str]:
    """What the assistant said instead of the right answer: one line per distinct reply, wrong figures first."""
    order = ["wrong", "partial", "none"]
    seen, found = set(), []
    for r in rows:
        for a in r["answers"]:
            if a["verdict"] not in order:
                continue
            text = " ".join(a["reply"].split())
            if text in seen:
                continue
            seen.add(text)
            found.append((order.index(a["verdict"]), f"    {MARK[a['verdict']]} {r['q']} [{r['arm']}] “{text[:170]}”"))
    return [line for _, line in sorted(found, key=lambda x: x[0])]


# --------------------------------------------------------------------------- pipeline

TOTAL = 9
LOCK = threading.Lock()


def run_pipeline(cli: CLI, reset: bool = False) -> dict:
    t0 = time.time()
    d = load_data()
    check_numbers(d)
    banner(2, TOTAL, "Set up — a project for each way of keeping the figures, a boundary over each")
    world = setup(cli)

    banner(3, TOTAL, "What the team keeps — two survey figures, one bar missing in each, stored four ways")
    store(cli, world)

    banner(4, TOTAL, "The figures in the index — what MemoryLake keeps from a picture")
    index = show_index(cli, world)

    rows: list[dict] = []
    tallies = {}
    for step, arm in zip((5, 6, 7, 8), ARMS):
        banner(step, TOTAL, f"Ask through MemoryRouter — {d['arms'][arm]['label']}")
        note(f"`router chat --boundary` ({MODEL}, temperature 0), each question {RUNS}×; "
             f"a checker call ({CHECK_MODEL}) copies out what it was given")
        got = ask_all(cli, world, arm)
        rows += got
        if not cli.router_ok:  # type: ignore[attr-defined]
            break
        tallies[arm] = tally(got)
        emit("text", f"\n    {d['arms'][arm]['short']}: {tally_line(tallies[arm])}")
        if arm in ("published", "marked"):
            tallies[arm]["layouts"] = layout_line(by_layout(d, got, index["figures"], arm))
            emit("text", f"    {tallies[arm]['layouts']}")
        emit("tally", "", arm=arm, **tallies[arm])

    banner(9, TOTAL, "Scoreboard")
    for arm in ARMS:
        if arm in tallies:
            emit("text", f"  {d['arms'][arm]['short']:<16} {tally_line(tallies[arm])}")
    for arm in ARMS:
        t = tallies.get(arm)
        if t and t["wrong"]:
            emit("text", f"  wrong answers, {d['arms'][arm]['short']}: "
                         + ", ".join(f"{t[w]} with {WHY[w]}" for w in WHY if t[w]))
    said = instead(rows)
    if said:
        emit("text", "\n  what the assistant said instead of the right answer (✗ wrong · ◐ incomplete · · no figure):\n"
             + "\n".join(said[:10]) + (f"\n    … {len(said) - 10} more in out/report.json" if len(said) > 10 else ""))
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(rows=rows, tallies=tallies, index=index["per"], figures=index["figures"], tokens=tok,
                   seconds=int(time.time() - t0), router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} prompt + {tok['completion']:,} reply "
                 f"tokens, billed to your MemoryLake balance.\n"
                 f"  Every answer and checker reading: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=tok, router=cli.router_ok, seconds=summary["seconds"], tallies=tallies,  # type: ignore[attr-defined]
         index=index["per"], why=WHY, instead=said[:10])
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def show_one(cli: CLI, fid: str) -> dict:
    """One figure as the index holds it — as published, gap marked, one row per bar — next to the survey data."""
    d = load_data()
    fig = figure(d, fid)
    world = load_world(cli)
    views = figures_in_index(cli, world, only=fig["id"])
    many = len(fig["series"]) > 1
    data = [(n + (f", {fig['series'][s]}" if many else ""), fig["gap"]["mark"] if v is None else f"{v:g}")
            for n, vals in fig["values"].items() for s, v in enumerate(vals)]
    emit("text", f"\n  figure {fig['id']} — the survey data: " + " · ".join(f"{n} {v}" for n, v in data))
    for v in views:
        show_figure(v)
    if not views:
        emit("text", "    (search did not return this figure for this query)")
    note("this index text is what MemoryRouter attaches for the figure")
    out = dict(fig=fig["id"], title=fig["title"], values=data, figures=views)
    emit("run", "", **out)
    return out


# --------------------------------------------------------------------------- cleanup

def cleanup(cli: CLI, quiet: bool = False) -> None:
    for b in demo_boundaries(cli, echo=not quiet):
        cli.run("boundary", "delete", b["id"], echo=not quiet)
    n_docs = n_proj = 0
    for name in ARMS:
        proj = find_project(cli, name, echo=not quiet)
        if not proj:
            continue
        n_docs += len((cli.run("proj", "doc", "list", "--project", proj["id"], "--page-size", "100",
                               scoped=True, echo=False) or {}).get("items") or [])
        cli.run("proj", "delete", proj["id"], scoped=True, echo=not quiet)
        n_proj += 1
    files = demo_files(cli, echo=not quiet)
    for k, f in enumerate(files):
        cli.run("lib", "delete", f["item_id"], echo=not quiet and k == 0)
    if not quiet:
        note(f"deleted the boundaries, {n_proj} project(s) ({n_docs} document(s)) and {len(files)} Library file(s)")
    for p in OUT.glob("*.json") if OUT.exists() else []:
        p.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", nargs="?", default="run", choices=["run", "figure", "cleanup"],
                    help="run = full demo (default); figure A|B = one figure as the index holds it, next to "
                         "the survey data; cleanup = delete everything")
    ap.add_argument("args", nargs="*", help="for figure: A or B")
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
    if args.command == "figure":
        if not args.args:
            die("usage: python3 demo.py figure A   (or B)")
        banner(2, 2, f"Figure {args.args[0].upper()} — in the index")
        show_one(cli, args.args[0])
        return
    run_pipeline(cli, reset=args.reset)
    print("\nDone. Try `python3 demo.py figure A`; `python3 demo.py cleanup` removes the demo data.")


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


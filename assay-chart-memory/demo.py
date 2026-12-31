#!/usr/bin/env python3
"""assay-chart-memory — a chart in memory: the scale read as results, and numbers without their owners.

Larkspur Bio (a fictional biotech) runs the KA-7 kinase inhibition assay every other week. After each plate run the
plate reader's software exports an IC50 bar chart, and the assay team saves the chart into its notebook — and into
MemoryLake, so the lab assistant (an ordinary model call through MemoryRouter with `--boundary`) "has the results".

MemoryLake indexes an image by looking at it: a sentence or two about the chart, then the text printed on it, read off
in one flat list. For a plain bar chart that list is the axis: "250 | 200 | 150 | 100 | 50 | 0 | nM | CMP-101 | …".
No bar has a number there, but numbers there are, and the assistant hands them out as results: "CMP-102 had an IC50 of
100 nM". Print the value on every bar and all eight values arrive, but in some imports as one run of numbers followed
by one run of names; who owns which number is then left to counting, and the assistant miscounts. Two ways of keeping the run hold the pairs together: one
label per bar that says both ("CMP-102: 47.0"), or the plate reader's CSV export next to the chart.

The demo shows:
  · what the index keeps from each chart (`search --types document`): how many of the eight values, whether
    each stands next to its compound, and which axis labels;
  · six questions the team asks about the two runs (two look-ups, a comparison, a threshold list, a ranking, a
    change between runs), through four boundaries: the charts as the lab keeps them, with the value on every bar, with
    compound and value in one label, and with the CSV exports; each answered several times and graded against the
    plate data, compound by compound; a checker call (Claude copies out what it was given) shows what MemoryRouter
    attached for every question.

What the index says about a chart, and what the model makes of it, vary from run to run; the README reports totals
over all runs.

Requirements: Python 3.9+, the memorylake CLI (v20261015 or later) on PATH, and a MemoryLake API key. Router
calls are billed to your MemoryLake balance (72 calls per run, roughly 40,000 tokens).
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

PREFIX = "mlu-asy"  # memorylake-usecases / assay-chart-memory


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
ARMS = ("charts", "labelled", "paired", "exports")
TICKS = (0.0, 50.0, 100.0, 150.0, 200.0, 250.0)  # the axis labels data/make_charts.py prints


# --------------------------------------------------------------------------- data

def load_data() -> dict:
    return json.loads((DATA / "assay.json").read_text(encoding="utf-8"))


def cid(*parts: str) -> str:
    return "-".join([PREFIX, *parts])


def lib_name(file: str) -> str:
    return f"{PREFIX}-{file}"


def stem(d: dict, run: str) -> str:
    return f"{d['assay'].lower().replace('-', '')}-ic50-{run}"


KIND_SUFFIX = {"chart": ".png", "labelled": "-labelled.png", "paired": "-paired.png", "csv": ".csv"}


def arm_files(d: dict, arm: str) -> list[str]:
    """The files an arm's project holds, chart(s) first."""
    return [stem(d, r["run"]) + KIND_SUFFIX[k] for k in d["arms"][arm]["files"] for r in d["runs"]]


def all_files(d: dict) -> list[str]:
    out: list[str] = []
    for arm in ARMS:
        out += [f for f in arm_files(d, arm) if f not in out]
    return out


def run_of(d: dict, date: str) -> dict:
    for r in d["runs"]:
        if r["run"] == date.strip():
            return r
    die(f"no plate run {date!r}; one of: {', '.join(r['run'] for r in d['runs'])}")


def run_in_name(name: str) -> str | None:
    m = re.search(r"(\d{4}-\d{2}-\d{2})", name or "")
    return m.group(1) if m else None


def file_kind(name: str) -> str:
    return "csv" if name.endswith(".csv") else "labelled chart" if "labelled" in name else "name + value chart" if "paired" in name else "chart"


def short_file(name: str) -> str:
    """mlu-asy-ka7-ic50-2026-09-12-labelled.png → labelled chart 09-12"""
    run = run_in_name(name) or "?"
    return f"{file_kind(name)} {run[5:]}"


# --------------------------------------------------------------------------- grading

# An IC50 in a reply: "47.0 nM", or "IC50 (nM): 47.0" the way a CSV row spells it.
VAL = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(?:nM\b|nanomolar)|(?:\(nM\)|\bnM)\s*(?:of|is|was|[:=])\s*(\d+(?:\.\d+)?)(?!\s*nM)", re.I)
NUMBER = re.compile(r"(?<![\w.-])(\d+(?:\.\d+)?)(?![\w-])")
CMP = re.compile(r"\bCMP-?(\d{3})\b")
RANGE = re.compile(r"\bCMP-?(\d{3})\s*(?:to|through|-|–|—)\s*CMP-?(\d{3})\b")
NO_FIGURE = re.compile(r"\b(do not|don't|cannot|can't|unable to|not able to)\b.{0,40}\b(have|provide|determine|see|access|"
                       r"find|rank|list|give|say|tell)\b|\bnot (been )?(given|provided|available|included|specified)\b|"
                       r"\bno (specific )?(data|values|figures|information)\b", re.I)


def same(a: float, b: float) -> bool:
    return abs(a - b) < 0.051


def reply_values(text: str) -> list[float]:
    """IC50s stated in a reply: numbers followed by nM. Dates, compound ids and the 40 nM threshold of the question
    are not values (the threshold is removed by grade())."""
    return [float(m.group(1) or m.group(2)) for m in VAL.finditer(text or "")]


def named(text: str) -> list[str]:
    """Compounds a reply names, in order; "CMP-101 to CMP-107" names all seven."""
    out: list[str] = []
    spans = []
    for m in RANGE.finditer(text or ""):
        a, b = int(m.group(1)), int(m.group(2))
        for n in range(min(a, b), max(a, b) + 1):
            out.append(f"CMP-{n}")
        spans.append(m.span())
    for m in CMP.finditer(text or ""):
        if not any(s <= m.start() < e for s, e in spans):
            out.append(f"CMP-{m.group(1)}")
    seen: list[str] = []
    for c in out:
        if c not in seen:
            seen.append(c)
    return seen


def lookup(d: dict, pairs: list[list[str]]) -> list[float]:
    return [run_of(d, r)["ic50"][c] for r, c in pairs]


def data_values(d: dict) -> list[float]:
    return [v for r in d["runs"] for v in r["ic50"].values()]


def truth_of(d: dict, q: dict) -> dict:
    if q["kind"] == "list":
        run = run_of(d, q["run"])
        names = [c for c in d["compounds"] if run["ic50"][c] < q["below"]]
        return dict(compounds=names, values=[run["ic50"][c] for c in names])
    return dict(compounds=[c for _, c in q["values"]], values=lookup(d, q["values"]))


def truth_text(d: dict, q: dict) -> str:
    t = truth_of(d, q)
    return ", ".join(f"{c} {v:g}" for c, v in zip(t["compounds"], t["values"]))


NEAR = 0.10  # within 10% of the compound's IC50 is an estimate off the bar, not another number


def close(a: float, b: float) -> bool:
    return abs(a - b) <= NEAR * abs(b)


def claims(text: str) -> list[tuple[str | None, float]]:
    """Which compound a reply gives each IC50 to. Names and values are read in order: one value after some names goes
    to the last of them; as many values as names ("CMP-102 and CMP-105 had 47.0 nM and 31.7 nM") pair up in order;
    "47.0 nM for CMP-102" goes to the name that follows. Anything else has no owner (None)."""
    text = text or ""
    toks = sorted([(m.start(), m.end(), "c", f"CMP-{m.group(1)}") for m in CMP.finditer(text)]
                  + [(m.start(), m.end(), "v", float(m.group(1) or m.group(2))) for m in VAL.finditer(text)])
    out: list[tuple[str | None, float]] = []
    i, names = 0, []
    while i < len(toks):
        if toks[i][2] == "c":
            names.append(toks[i][3])
            i += 1
            continue
        j = i
        while j < len(toks) and toks[j][2] == "v":
            j += 1
        vals = [t[3] for t in toks[i:j]]
        if j < len(toks) and re.fullmatch(r"\s*(?:\([^)]*\)\s*)?for\s*", text[toks[j - 1][1]:toks[j][0]]) and len(vals) == 1:
            out.append((toks[j][3], vals[0]))
            i, names = j + 1, []
            continue
        uniq = list(dict.fromkeys(names))
        if len(vals) == 1:
            out.append((names[-1] if names else None, vals[0]))
        elif len(uniq) == len(vals):
            out += list(zip(uniq, vals))
        else:
            out += [(uniq[0] if len(uniq) == 1 else None, v) for v in vals]
        i, names = j, []
    return out


MORE_POTENT = re.compile(r"\bCMP-?(\d{3})\b[^.;]{0,30}?\b(?:is|was)\b[^.;]{0,12}?\bmore potent\b", re.I)


def grade(d: dict, q: dict, reply: str) -> dict:
    """right = every asked figure on its own compound (or the exact list) and nothing else; estimate = the same, but a
    figure is only close (within 10%); wrong = a figure on the wrong compound or run, an invented one, or a compound
    that does not belong; partial = some of what was asked, nothing wrong; none = no figure at all.
    `why` says where a wrong figure comes from: "axis" (a number printed on the chart's axis), "swapped" (another
    compound's or run's IC50), "invented", or "name" (the wrong compound named)."""
    t = truth_of(d, q)
    said = named(reply)
    if q["kind"] == "change":
        cmpd = q["values"][0][1]
        allowed = {cmpd: t["values"]}
        plate = {v for r, _ in q["values"] for v in run_of(d, r)["ic50"].values()}
    else:
        ic50 = run_of(d, q["run"] if q["kind"] == "list" else q["values"][0][0])["ic50"]
        allowed = {c: [v] for c, v in ic50.items()}
        plate = set(ic50.values())
    got: set[float] = set()
    bad: list[str] = []
    why: list[str] = []
    off = 0
    stated = claims(reply)
    if q["kind"] == "change":
        # Read the two values as "first run, second run" (or the other way round when the reply names the later run
        # first); "a decrease of 125.4 nM" is the difference of the two, not a value.
        nums = [v for _, v in stated]
        stated = [(o, v) for i, (o, v) in enumerate(stated)
                  if not (i >= 2 and same(v, abs(nums[0] - nums[1])))]
        runs = [r for r, _ in q["values"]]
        at = [(reply or "").find(r) for r in runs]
        if len(stated) == 2 and all(c in (None, cmpd) for c, _ in stated):
            order = runs[::-1] if min(at) >= 0 and at[1] < at[0] else runs
            stated = [(f"{cmpd} {r}", v) for r, (_, v) in zip(order, stated)]
            allowed.update({f"{cmpd} {r}": [run_of(d, r)["ic50"][cmpd]] for r in runs})
    for owner, v in stated:
        if q["kind"] == "list" and same(v, q["below"]):
            continue
        targets = allowed.get(owner or "", []) if owner else t["values"]
        hit = next((x for x in targets if same(v, x)), None)
        near = next((x for x in targets if close(v, x)), None)
        if hit is None and near is None:
            bad.append(f"{owner or '?'} {v:g}")
            why.append("axis" if v in TICKS else "swapped" if any(same(v, x) for x in plate) else "invented")
            continue
        off += hit is None
        got.add(hit if hit is not None else near)  # type: ignore[arg-type]
    if q["kind"] == "compare":
        m = MORE_POTENT.search(reply or "")
        best = min(zip(t["values"], t["compounds"]))[1]
        if m and f"CMP-{m.group(1)}" != best:
            bad.append(f"CMP-{m.group(1)} more potent")
            why.append("name")
    complete = all(any(same(e, g) for g in got) for e in t["values"])
    if q["kind"] in ("list", "rank"):
        if NO_FIGURE.search(reply or "") and not got and not bad and not CLAIM.search(reply or "") and not RANKED.search(reply or ""):
            said = []  # "I do not have the IC50s for CMP-101 through CMP-108" names compounds without listing them
        listed = said[:3] if q["kind"] == "rank" else said
        extra = [c for c in listed if c not in t["compounds"]]
        bad += [f"{c} listed" for c in extra]
        why += ["name"] * len(extra)
        if q["kind"] == "list":  # the question asks which compounds, not for their values
            complete = len([c for c in said if c in t["compounds"]]) == len(t["compounds"])
        some = bool(said)
    else:
        some = bool(got)
    verdict = "wrong" if bad else "none" if not some else "partial" if not complete else "estimate" if off else "right"
    return dict(verdict=verdict, bad=bad, why=sorted(set(why)), said=said)


CLAIM = re.compile(r"CMP-?\d{3}[^.]{0,80}\b(had|have|were|are|was|is)\b[^.]{0,40}\b(below|under|less than)\b|"
                   r"\bbelow 40 nM\b[^.]{0,60}\b(is|are|were|was)\b[^.]{0,12}CMP", re.I)
RANKED = re.compile(r"\bmost potent compounds\b[^.]{0,60}\b(are|were)\b[^.]{0,12}CMP", re.I)


MARK = {"right": "✓", "estimate": "≈", "wrong": "✗", "partial": "◐", "none": "·", None: "–"}


def check_numbers(d: dict) -> None:
    """Every IC50 in the data is distinct, so a figure in a reply points at exactly one compound and run."""
    vals = data_values(d)
    if len({round(v, 1) for v in vals}) != len(vals):
        die("data/assay.json: every IC50 must be distinct")
    for q in d["questions"]:
        if q["kind"] == "list" and any(abs(v - q["below"]) / q["below"] < 0.15 for v in run_of(d, q["run"])["ic50"].values()):
            die(f"data/assay.json: {q['id']} — keep every value at least 15% away from the threshold")
    if any(same(v, t) for v in vals for t in TICKS):
        die("data/assay.json: no IC50 may equal an axis label")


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
        note("an earlier run left the lab's memory behind; starting over")
        cleanup(cli, quiet=True)
    d = load_data()
    world: dict = dict(project={}, boundary={})
    for arm in ARMS:
        label = d["arms"][arm]["label"]
        p = cli.run("proj", "create", "--name", f"{d['company']} — {d['assay']} plate runs ({label})",
                    "--custom-id", cid(arm), "--description", f"KA-7 plate runs: {label}. Demo data.", scoped=True)
        b = cli.run("boundary", "create", "--name", f"Lab assistant: {label}", "--custom-id", cid(arm),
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


# --------------------------------------------------------------------------- step 3: the plate runs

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
        die(f"missing {', '.join(missing)}; run `python3 data/make_charts.py`")
    lines = [f"\n  {d['assay_name']} — two plate runs, {len(d['compounds'])} compounds each. For every run the plate "
             "reader's software exports:"]
    r0 = d["runs"][0]
    lines.append(f"    {stem(d, r0['run'])}.png            the IC50 bar chart (the lab saves this one)")
    lines.append(f"    {stem(d, r0['run'])}-labelled.png   the same chart, the value printed on every bar")
    lines.append(f"    {stem(d, r0['run'])}-paired.png     the same chart, one label per bar with both: “CMP-102: 47.0”")
    lines.append(f"    {stem(d, r0['run'])}.csv            the numbers behind the chart:")
    csv_lines = (DATA / f"{stem(d, r0['run'])}.csv").read_text(encoding="utf-8").splitlines()
    lines += [f"      {x}" for x in csv_lines[:3]] + [f"      … {len(csv_lines) - 3} more rows"]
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
    emit("memory", "", files=files, runs=d["runs"], compounds=d["compounds"],
         arms={a: dict(label=d["arms"][a]["label"], short=d["arms"][a]["short"], files=arm_files(d, a)) for a in ARMS},
         csv=csv_lines)


# --------------------------------------------------------------------------- step 4: the charts in the index

def values_in(d: dict, run: str | None, text: str) -> list[float]:
    """Which of a run's eight IC50s appear in a piece of text (any number, with or without nM)."""
    if not run:
        return []
    nums = [float(x) for x in NUMBER.findall(text or "")]
    return [v for v in run_of(d, run)["ic50"].values() if any(same(v, n) for n in nums)]


def pairs_in(d: dict, run: str | None, text: str) -> list[str]:
    """Which compounds have their own IC50 written right next to their name ("CMP-102: 47.0", "CMP-107 at 9.8 nM",
    "Compound: CMP-102, IC50 (nM): 47.0"): nothing but a few words in between, no list separator, no other number."""
    if not run:
        return []
    out = []
    for c, v in run_of(d, run)["ic50"].items():
        for m in re.finditer(re.escape(c) + r"\b([^|\n\d]{0,45}?)(\d+(?:\.\d+)?)(?![\w-])", text or ""):
            if same(float(m.group(2)), v):
                out.append(c)
                break
    return out


LAYOUT = {"together": "each compound with its value", "alternating": "name, value, name, value",
          "apart": "all values in one run, all names in another", "none": "no values"}


def layout_of(d: dict, run: str | None, text: str) -> str:
    """How the list read off the chart keeps the eight values: "together" (each in one cell with its compound),
    "alternating" (its own cell, right next to the compound's), "apart" (anything else), or "none" (not all there)."""
    if not run or len(values_in(d, run, text)) < len(d["compounds"]):
        return "none"
    if len(pairs_in(d, run, text)) == len(d["compounds"]):
        return "together"
    ic50 = run_of(d, run)["ic50"]
    cells = [c.strip() for c in re.split(r"[|\n]", text)]
    n = sum(any(cells[i] == c and i + 1 < len(cells) and re.fullmatch(r"\d+(?:\.\d+)?", cells[i + 1])
                and same(float(cells[i + 1]), v) for i in range(len(cells))) for c, v in ic50.items())
    return "alternating" if n == len(ic50) else "apart"


def ticks_in(text: str) -> list[float]:
    """Axis labels in the index text: whole numbers standing alone between list separators."""
    cells = [c.strip() for c in re.split(r"[|\n]", text or "")]
    return [t for t in TICKS if f"{t:g}" in cells]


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


def chart_view(d: dict, doc: dict) -> dict:
    run = run_in_name(doc["name"])
    blob = "\n".join(doc["texts"])
    return dict(name=doc["name"], run=run, kind=file_kind(doc["name"]), texts=doc["texts"],
                found=values_in(d, run, blob), layout=layout_of(d, run, blob), ticks=ticks_in(blob),
                total=len(d["compounds"]))


def show_chart(v: dict) -> None:
    lines = [f"\n  {v['name']}  ({v['kind']}, plate run {v['run']})"]
    for t in v["texts"]:
        lines += ["    " + x for x in _wrap(t, 108)]
    lines.append(f"    → {len(v['found'])} of {v['total']} IC50 values in this text"
                 + (f" ({LAYOUT[v['layout']]})" if v["found"] else "") + (f"; axis labels: {', '.join(f'{x:g}' for x in v['ticks'])}" if v["ticks"] else ""))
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


def charts_in_index(cli: CLI, world: dict, arms=("charts", "labelled", "paired"), echo: bool = True) -> list[dict]:
    d = load_data()
    views = []
    for arm in arms:
        for k, r in enumerate(d["runs"]):
            docs = index_docs(cli, world["project"][arm], f"IC50 by compound {d['assay']} plate run {r['run']}",
                              echo=echo and k == 0)
            want = lib_name(stem(d, r["run"]) + KIND_SUFFIX[arm if arm in KIND_SUFFIX else "chart"])
            doc = next((x for x in docs if x["name"] == want), None)
            if doc:
                views.append(dict(chart_view(d, doc), arm=arm))
    return views


def show_index(cli: CLI, world: dict) -> dict:
    d = load_data()
    # A chart is described in its own pass, which can land a little after the document is reported as processed.
    for attempt in range(8):
        views = charts_in_index(cli, world, echo=attempt == 0)
        if len(views) == 3 * len(d["runs"]) and all(len(" ".join(v["texts"])) > 150 for v in views):
            break
        if attempt == 0:
            note("some charts are not described yet; waiting for the index to finish")
        time.sleep(8)
    else:
        note("some charts still have no description after a minute; going on with what the index holds now")
    if not views:
        die("search did not return the charts yet; run again in a minute")
    for v in views:
        show_chart(v)
    per = {}
    for arm in ("charts", "labelled", "paired"):
        vs = [v for v in views if v["arm"] == arm]
        per[arm] = dict(total=sum(v["total"] for v in vs), found=sum(len(v["found"]) for v in vs),
                        layouts=[LAYOUT[v["layout"]] for v in vs], ticks=sum(len(v["ticks"]) for v in vs))
    emit("text", "\n  IC50 values in the index text of the two charts:\n" + "\n".join(
        f"    {d['arms'][a]['short']:<13} {p['found']:>2} of {p['total']}" + (f"  ({' / '.join(p['layouts'])})" if p["found"] else f"  ({p['ticks']} axis labels)") for a, p in per.items()))
    note("this text is what MemoryRouter attaches for a chart — the checker in steps 5-8 copies it out")
    emit("index", "", charts=views, per=per)
    return dict(charts=views, per=per)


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
        return dict(q=q["id"], reply="", prompt_tokens=0, verdict=None, bad=[], why=[], said=[])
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
    """Each entry the checker copied out: the file it came from, and which of that run's IC50s its text holds.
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
        # The checker sometimes copies the entries without their "(file)" labels: attribute the copy by its run date.
        for run in [x["run"] for x in d["runs"] if x["run"] in block]:
            entries.append(dict(file="", short=f"run {run[5:]} (copied without its file label)", text=block.strip()[:1500],
                                found=[f"{v:g}" for v in values_in(d, run, block)]))
        return dict(readable=True, entries=entries, declined=False, raw=raw, tokens=tokens)
    for k, m in enumerate(marks):
        body = block[m.end(): marks[k + 1].start() if k + 1 < len(marks) else len(block)]
        # Entries start with "- "; one without a file label (a note from the caller's own memory, which MemoryRouter can
        # attach as well) is not part of this chart.
        body = re.split(r"\n-(?:\s|$)", body.strip())[0].strip()
        name = m.group(1)
        entries.append(dict(file=name, short=short_file(name), text=body[:1500],
                            found=[f"{v:g}" for v in values_in(d, run_in_name(name), body)]))
    return dict(readable=True, entries=entries, declined=False, raw=raw, tokens=tokens)


def merged(entries: list[dict]) -> list[dict]:
    """One line per attached file (a chart arrives as two entries: its title and its summary)."""
    out: dict[str, dict] = {}
    for e in entries:
        m = out.setdefault(e["file"] or e["short"], dict(file=e["file"], short=e["short"], found=[], n=0))
        m["n"] += 1
        m["found"] += [f for f in e["found"] if f not in m["found"]]
    return list(out.values())


def attached_state(checks: list[dict]) -> str:
    c = next((c for c in checks if c["readable"]), None)
    if c:
        if not c["entries"]:
            return "nothing attached"
        return "attached " + ", ".join(f"{m['short']} ({len(m['found'])}/8 values)" for m in merged(c["entries"]))
    return "declined to copy (wrote NONE)" if any(c.get("declined") for c in checks) else "unreadable"


WHY = {"axis": "a number off the chart's axis", "swapped": "another compound's or run's IC50", "invented": "a number that is nowhere",
       "name": "the wrong compound named"}


def worst(answers: list[dict]) -> dict:
    order = {"wrong": 0, "partial": 1, "estimate": 2, "none": 3, "right": 4, None: 5}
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
        emit("text", f"\n  {q['id']}  {q['say']}\n      plate data: {truth_text(d, q)}")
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
             answers=[dict(verdict=a["verdict"], reply=a["reply"], tokens=a["prompt_tokens"], bad=a["bad"], why=[WHY[w] for w in a["why"]])
                      for a in answers])
    return rows


def tally(rows: list[dict]) -> dict:
    ans = [a for r in rows for a in r["answers"] if a["verdict"]]
    out = {k: sum(a["verdict"] == k for a in ans) for k in ("right", "estimate", "wrong", "partial", "none")}
    for w in WHY:
        out[w] = sum(w in a["why"] for a in ans)
    out["answers"] = len(ans)
    chk = [c for r in rows for c in r["checks"]]
    d = load_data()
    asked_values = 0
    for r in rows:
        q = next(x for x in d["questions"] if x["id"] == r["q"])
        need = {f"{v:g}" for v in truth_of(d, q)["values"]}
        for c in r["checks"]:
            have = {f for e in c["entries"] for f in e["found"]} if c["readable"] else set()
            asked_values += c["readable"] and need <= have
    out["checks"] = dict(readable=sum(c["readable"] for c in chk), declined=sum(bool(c.get("declined")) for c in chk),
                         asked_values=asked_values)
    return out


def tally_line(t: dict) -> str:
    c = t["checks"]
    return (f"{t['right']}/{t['answers']} right · {t['estimate']} estimate · {t['wrong']} wrong · {t['partial']} incomplete · "
            f"{t['none']} no figure  ·  checker: the asked figures were in what was attached {c['asked_values']}/"
            f"{c['readable']}" + (f" ({c['declined']} declined to copy)" if c["declined"] else ""))


def by_layout(d: dict, rows: list[dict], charts: list[dict]) -> dict:
    """The labelled charts' answers, split by how the index kept the chart(s) the question is about."""
    out: dict[str, list[int]] = {}
    kept = {v["run"]: v["layout"] for v in charts if v["arm"] == "labelled"}
    for r in rows:
        if r["arm"] != "labelled":
            continue
        q = next(x for x in d["questions"] if x["id"] == r["q"])
        ls = {kept.get(run, "none") for run in ([q["run"]] if q["kind"] == "list" else [x for x, _ in q["values"]])}
        key = "none" if "none" in ls else "apart" if "apart" in ls else "alternating"
        t = out.setdefault(key, [0, 0, 0])
        t[0] += sum(a["verdict"] == "right" for a in r["answers"])
        t[1] += len(r["answers"])
        t[2] += sum("swapped" in a["why"] for a in r["answers"])
    return out


def layout_line(split: dict) -> str:
    return "; ".join(f"kept as {LAYOUT[k]}: {a}/{n} right, {x} with another compound's number" for k, (a, n, x) in split.items())


def instead(rows: list[dict]) -> list[str]:
    """What the assistant said instead of the right answer: one line per distinct reply, wrong figures first."""
    order = ["wrong", "partial", "estimate", "none"]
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
    banner(2, TOTAL, "Set up — a project for each way of keeping the plate runs, a boundary over each")
    world = setup(cli)

    banner(3, TOTAL, f"What the lab keeps — two {d['assay']} plate runs, stored four ways")
    store(cli, world)

    banner(4, TOTAL, "The charts in the index — what MemoryLake keeps from a picture")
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
        if arm == "labelled":
            tallies[arm]["layouts"] = layout_line(by_layout(d, got, index["charts"]))
            emit("text", f"    {tallies[arm]['layouts']}")
        emit("tally", "", arm=arm, **tallies[arm])

    banner(9, TOTAL, "Scoreboard")
    for arm in ARMS:
        if arm in tallies:
            emit("text", f"  {d['arms'][arm]['short']:<13} {tally_line(tallies[arm])}")
    for arm in ARMS:
        t = tallies.get(arm)
        if t and t["wrong"]:
            emit("text", f"  wrong answers, {d['arms'][arm]['short']}: "
                         + ", ".join(f"{t[w]} with {WHY[w]}" for w in WHY if t[w]))
        if t and t.get("layouts"):
            emit("text", f"  {d['arms'][arm]['short']}, {t['layouts']}")
    said = instead(rows)
    if said:
        emit("text", "\n  what the assistant said instead of the right answer (✗ wrong · ◐ incomplete · ≈ estimate · · no figure):\n"
             + "\n".join(said[:10]) + (f"\n    … {len(said) - 10} more in out/report.json" if len(said) > 10 else ""))
    tok = cli.tokens  # type: ignore[attr-defined]
    summary = dict(rows=rows, tallies=tallies, index=index["per"], charts=index["charts"], tokens=tok, seconds=int(time.time() - t0),
                   router=cli.router_ok)  # type: ignore[attr-defined]
    OUT.mkdir(exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    emit("text", f"\n  {tok['calls']} MemoryRouter call(s) this run: {tok['prompt']:,} prompt + {tok['completion']:,} reply "
                 f"tokens, billed to your MemoryLake balance.\n"
                 f"  Every answer and checker reading: {(OUT / 'report.json').relative_to(HERE)}")
    emit("summary", "", tokens=tok, router=cli.router_ok, seconds=summary["seconds"], tallies=tallies,  # type: ignore[attr-defined]
         index=index["per"], why=WHY, instead=said[:10])
    return summary


# --------------------------------------------------------------------------- read-only subcommands

def show_run(cli: CLI, date: str) -> dict:
    """One plate run's chart as the index holds it — plain, labelled, name + value — next to the plate data."""
    d = load_data()
    r = run_of(d, date)
    world = load_world(cli)
    views = [v for v in charts_in_index(cli, world) if v["run"] == r["run"]]
    emit("text", f"\n  plate run {r['run']} — the plate data (CSV export): "
         + ", ".join(f"{c} {r['ic50'][c]:g}" for c in d["compounds"]))
    for v in views:
        show_chart(v)
    if not views:
        emit("text", "    (search did not return this run's charts for this query)")
    note("this index text is what MemoryRouter attaches for the chart; what is not in it reaches the model only from "
         "the CSV")
    out = dict(run=r["run"], ic50=r["ic50"], charts=views)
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
    ap.add_argument("command", nargs="?", default="run", choices=["run", "chart", "cleanup"],
                    help="run = full demo (default); chart <run date> = one plate run's chart as the index holds it, "
                         "next to the plate data; cleanup = delete everything")
    ap.add_argument("args", nargs="*", help="for chart: a plate run date (2026-09-12, 2026-09-26)")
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
    if args.command == "chart":
        if not args.args:
            die("usage: python3 demo.py chart <run date>   (2026-09-12 or 2026-09-26)")
        banner(2, 2, f"Plate run {args.args[0]} — the chart in the index")
        show_run(cli, args.args[0])
        return
    run_pipeline(cli, reset=args.reset)
    print("\nDone. Try `python3 demo.py chart 2026-09-12`; `python3 demo.py cleanup` removes the demo data.")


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

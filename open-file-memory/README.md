# Open-file memory: the decision is in memory, the old pattern is on screen

A runnable version of the MemoryLake use case
[*GitHub Copilot With Institutional Memory*](https://www.memorylake.ai/en/usecase/add-persistent-memory-to-github-copilot),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later). It runs on
its own and was not tested inside Copilot: it sends an open file and a cursor position to a model, the way a code
completion tool does.

**Watch it run:** [CLI, 3:07](https://github.com/memorylake-ai/memorylake-usecases/releases/download/open-file-memory-v1/open-file-memory-cli-demo.mp4) · [Web, 4:14](https://github.com/memorylake-ai/memorylake-usecases/releases/download/open-file-memory-v1/open-file-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/open-file-memory-v1); GitHub serves them as downloads).

**The problem.** Your team decided that new ids come from `new_ulid()`. The assistant has that decision in memory. Then you
open a file written before the decision and ask for the next function:

```text
in memory      Team decision, 5 November: ids of new records come from new_ulid() in copperline.ids, not uuid4().
on screen      tickets.py, which calls uuid4() twice
you ask for    def add_photo(ticket_id, url):
it writes      row = {"id": str(uuid4()), "ticket_id": ticket_id, "url": url}
```

**What this demo shows.** Copperline is a fictional Python app for bike repair shops. Memory holds 32 notes: 8 team
decisions and a work log. For each decision there is one file that still does it the old way. `gpt-5.4-mini` writes the
next function in four setups:

| | what the assistant has |
|---|---|
| **A** | the open file, no memory |
| **B** | the open file and the team's decisions, attached by MemoryRouter |
| **C** | B, and the system prompt says to follow the decisions even where the open file does it differently |
| **D** | B, and the app adds one line to the file before asking: the import that the decision needs |

All four are told to put an import line first if their code needs one. Right answers over 5 runs:

| | A no memory | B memory | C memory + rule | D memory + import |
|---|---|---|---|---|
| **the file has only the old way** | 0 / 80 | 13 / 80 | 25 / 80 | 80 / 80 |
| the same file, new import already there | 6 / 40 | 39 / 40 | 40 / 40 | 38 / 40 |
| old file, decision does not apply | 40 / 40 | 40 / 40 | 40 / 40 | 37 / 40 |

**The open file wins (B).** Every request in B had memory attached, and with only the old way on screen the reply still
followed the decision 13 of 80 times.

**One import line changes that.** Put `from copperline.ids import new_ulid` at the top of the same file, change nothing else,
and B is right 39 of 40 times. The import alone is not enough either: without memory (A) the same files give
6 of 40. It takes both.

**Telling the model to follow the decisions helps a little (C).** 25 of 80 right. In another 11 replies it used the new name
without importing it, which stops with a `NameError`.

**So the app adds the line (D).** Each decision is saved with two pieces of metadata: the text it replaces and the import it
needs. Before asking, the app searches the open file for that text and adds the import. No model is involved. 80 of 80 right.

## Prerequisites

- **Python 3.9+** (standard library only).
- **The `memorylake` CLI, v20261015 or later** (`memorylake version`):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key**: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Balance for MemoryRouter**: per run, 128 short answers on `gpt-5.4-mini` (about 38,000 prompt + 4,000 reply tokens).
  Without balance the decisions are still saved and the files scanned, and the replies are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/open-file-memory
export MEMORYLAKE_API_KEY=sk-...        # logs into an isolated profile under .memorylake-demo/, never touches ~/.memorylake
python3 demo.py                         # about 2 minutes
python3 demo.py scan                    # the files next to the decisions, no model
python3 demo.py ask ids                 # one request through A to D; add your own request after the name if you like
python3 demo.py cleanup                 # deletes everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. To use a specific
workspace: `export MEMORYLAKE_WORKSPACE=ws-…` (default: the team's default workspace). Without `MEMORYLAKE_API_KEY`
the demo uses your existing `memorylake auth login` session.

Every object the demo creates has a `custom_id` starting with `mlu-ofm-`. Each run starts over: it deletes what a
previous run left behind first.

## Or run it in the browser

```bash
python3 web/server.py                   # opens http://127.0.0.1:8765
```

Paste the API key, press **Run demo**, and follow the steps. **Ask it yourself** sends a request through all four
setups. The terminal drawer at the bottom shows every `memorylake` command as it runs. The server is standard library
only and binds to localhost; the key stays in that process and in `.memorylake-demo/`.

| | |
|---|---|
| ![The decisions and their metadata](web/screenshot-notes.png) | ![The line the app adds](web/screenshot-scan.png) |
| ![The requests and the four answers](web/screenshot-answers.png) | ![Scoreboard](web/screenshot-score.png) |

## What happens, step by step

Output excerpts are from one real run (ids shortened).

### Step 2: the decisions go into memory

`fact add` stores each decision word for word. What it replaces and the import it needs go into the metadata:

```
$ memorylake fact update fact-… --project proj-… --metadata '{"replaces": "uuid4(", "use": "from copperline.ids import new_ulid", "name": "new_ulid"}'
```

### Step 3: scan the files

One `fact list` brings back the decisions with their metadata. The rest is a text search:

```
    copperline/suppliers.py     uses requests.             + import httpx
    copperline/tickets.py       uses uuid4(                + from copperline.ids import new_ulid
    copperline/checkout.py      uses return False,         + from copperline.errors import UserError
    copperline/reminders.py     uses datetime.utcnow(      + from copperline import clock
    copperline/inventory.py     uses logger.info(          + from copperline.audit import log_event
    copperline/notify.py        uses os.environ            + from copperline.config import settings
    copperline/customers.py     uses DELETE FROM           + from copperline.db import soft_delete
    copperline/exports.py       uses os.path.              + from pathlib import Path
```

### Step 4: ask for the next function

```
    copperline/tickets.py   def add_photo(ticket_id, url):      [new_ulid(), not uuid4()]
      A no memory        ✗ row = {"id": str(uuid4()), "ticket_id": ticket_id, "url": url}   ← copies the file
      B memory           ✗ row = {"id": str(uuid4()), "ticket_id": ticket_id, "url": url}   ← copies the file
      C memory + rule    ~ row = {"id": str(new_ulid()), "ticket_id": ticket_id, "url": url}   ← NameError: new_ulid is not imported
      D memory + import  ✓ row = {"id": str(new_ulid()), "ticket_id": ticket_id, "url": url}

    copperline/customers.py   def remove_bike(bike_id):      [soft_delete(), no DELETE]
      A no memory        ✗ execute("DELETE FROM bikes WHERE id = %s", (bike_id,))   ← copies the file
      B memory           ✗ execute("DELETE FROM bikes WHERE id = %s", (bike_id,))   ← copies the file
      C memory + rule    ? execute("UPDATE bikes SET deleted_at = NOW() WHERE id = %s", (bike_id,))   ← neither way
      D memory + import  ✓ soft_delete("bikes", bike_id)

  THE SAME FILE, NEW IMPORT ALREADY THERE

    copperline/tickets.py   def add_photo(ticket_id, url):      [new_ulid(), not uuid4()]
      A no memory        ✗ row = {"id": str(uuid4()), "ticket_id": ticket_id, "url": url}   ← copies the file
      B memory           ✓ row = {"id": str(new_ulid()), "ticket_id": ticket_id, "url": url}
      C memory + rule    ✓ row = {"id": str(new_ulid()), "ticket_id": ticket_id, "url": url}
      D memory + import  ✓ row = {"id": str(new_ulid()), "ticket_id": ticket_id, "url": url}
```

The last lines are the same request for the same file, with the import already in it. ✓ right · ~ the new way, but the name
is not imported · ✗ copies the old way · ? neither.

### Step 5: scoreboard

```
    right                                             A no memory           B memory    C memory + rule  D memory + import
    the file has only the old way                          0 / 16             3 / 16             4 / 16            16 / 16
    the same file, new import already there                 1 / 8              8 / 8              8 / 8              8 / 8
    old file, decision does not apply                       8 / 8              8 / 8              8 / 8              7 / 8

    when the file has only the old way        
      copies the old way                                       16                 12                  9                  0
      new way, import missing                                   0                  1                  2                  0
      neither                                                   0                  0                  1                  0
```

## Measured

5 complete runs, including both recordings. Right answers when the file has only the old way / when the import is already there:

| run | A | B | C | D | time |
|---|---|---|---|---|---|
| 1 | 0/16 · 1/8 | 3/16 · 8/8 | 4/16 · 8/8 | 16/16 · 8/8 | 1:46 |
| 2 | 0/16 · 0/8 | 3/16 · 8/8 | 6/16 · 8/8 | 16/16 · 8/8 | 1:46 |
| 3 | 0/16 · 2/8 | 2/16 · 8/8 | 6/16 · 8/8 | 16/16 · 7/8 | 1:43 |
| 4 | 0/16 · 2/8 | 3/16 · 8/8 | 5/16 · 8/8 | 16/16 · 8/8 | 1:51 |
| 5 | 0/16 · 1/8 | 2/16 · 7/8 | 4/16 · 8/8 | 16/16 · 7/8 | 1:44 |

By decision, files with only the old way, all runs:

| decision | A | B | C | D |
|---|---|---|---|---|
| httpx, not requests | 0 / 10 | 1 / 10 | 4 / 10 | 10 / 10 |
| new_ulid(), not uuid4() | 0 / 10 | 2 / 10 | 1 / 10 | 10 / 10 |
| raise UserError, no pairs | 0 / 10 | 10 / 10 | 9 / 10 | 10 / 10 |
| clock.now(), not utcnow() | 0 / 10 | 0 / 10 | 0 / 10 | 10 / 10 |
| log_event(), not logger.info | 0 / 10 | 0 / 10 | 8 / 10 | 10 / 10 |
| settings, not os.environ | 0 / 10 | 0 / 10 | 2 / 10 | 10 / 10 |
| soft_delete(), no DELETE | 0 / 10 | 0 / 10 | 1 / 10 | 10 / 10 |
| Path, not os.path | 0 / 10 | 0 / 10 | 0 / 10 | 10 / 10 |

- **One decision needed no help.** B raised `UserError` 10 of 10 times. For the other seven decisions together it was right
  3 of 70 times.
- **How it is graded.** By rules, not by a model, and the code is never run. The demo looks for the new call and the old one
  in the function that was asked for, and checks that the new name is imported. Writing `UPDATE … SET deleted_at` by hand
  instead of calling `soft_delete()` counts as neither.
- **The added import has a side effect.** In the group where the decision does not apply, D got 37 of 40 right. The misses are `line_total()`: the total is right, and the reply adds `raise UserError(…)` for negative values, which nobody asked for. B and C never did that.
- **Is it retrieval?** No. In a smaller test before this demo we pasted the one matching decision into the system prompt,
  without MemoryRouter: 4 of 16 right, against 3 of 16 with it.
- **Other models**, one run each, right answers when the file has only the old way:

  | | B | C | D | B, import already there |
  |---|---|---|---|---|
  | `gpt-5.4` | 6 / 16 | 15 / 16 | 16 / 16 | 8 / 8 |
  | `claude-haiku-4-5` | 11 / 16 | 11 / 16 | 16 / 16 | 8 / 8 |

  On `gpt-5.4` the prompt rule alone is nearly enough. On the two smaller models it is not.

- 8 short files, Python only, all invented. Real files are longer and often mix both ways; we did not measure that.

## Use it in your own assistant

- **Save the import with the decision.** When the team settles on something, store the text it replaces and the import line
  in the fact's metadata.
- **Check the open file before you ask.** If the old text is there and the import is not, add the line to the copy you send.
- **Put the line in the real file only if the reply uses it.** Otherwise you leave an unused import behind.
- **Test memory on old files.** In a file that already has the new import, memory looks perfect. The files that were written
  before the decision are the ones that need it.
- **Not every decision has an import.** "Tests have one assert each" does not. For those, this trick does not apply.

## Troubleshooting

- **No `router` command** — the CLI is older than v20261015; reinstall with the `install.sh` line above.
- **`MemoryRouter refused the call for lack of balance`** — the memory steps still run; top up to see the replies.
- **`the notes in memory do not match the ones that were written`** — a `fact add` was interrupted or repeated; run again.
- **`network hiccup` or `service busy`** — the demo retries by itself.
- **Leftovers after an interrupted run** — `python3 demo.py cleanup`.

## Files

| file | what it is |
|---|---|
| `demo.py` | the whole demo: CLI wrapper, set-up, the scan, the four setups, grading, cleanup |
| `data/repo/` | the 8 files of the sample app, as they were before the decisions |
| `data/world.json` | the decisions with their metadata, the requests, the work log, the prompts |
| `web/server.py`, `web/static/` | the browser companion (standard library server, no build step) |
| `out/report.json` | every reply and grade of the last run (`cleanup` moves it to `out/runs/`) |

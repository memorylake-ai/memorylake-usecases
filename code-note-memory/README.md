# Code-note memory: the assistant remembers the code as it was

A runnable version of the MemoryLake use case
[*Cursor Without Context Loss — Persistent Memory for Your Coding Sessions*](https://www.memorylake.ai/en/usecase/add-persistent-memory-to-cursor-ai),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later). It runs on
its own, without Cursor: the point holds for any coding assistant that reads notes from memory.

**Watch it run:** [CLI, 3:26](https://github.com/memorylake-ai/memorylake-usecases/releases/download/code-note-memory-v1/code-note-memory-cli-demo.mp4) · [Web, 4:17](https://github.com/memorylake-ai/memorylake-usecases/releases/download/code-note-memory-v1/code-note-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/code-note-memory-v1); GitHub serves them as downloads).

**The problem.** In October your coding assistant noted how a function is called. Since then a teammate has changed the
function, and nothing told the memory:

```text
in memory   charge(customer_id, cents, memo). … The amount is in whole cents.
today       charge(customer_id, dollars, *, request_id, memo="")
you ask     Charge customer c_81 a $12.50 late fee, memo "Late fee". The request id is in the variable rid.
it writes   charge("c_81", 1250, "Late fee")
```

Today that line stops with a `TypeError`. That is the lucky case: `due_date(start, 30)` still matches the new
function's parameters and passes the wrong thing, because the second one is now a code such as `"net30"`.

**What this demo shows.** Copperline is a fictional Python app for bike repair shops. Memory holds 40 notes from October: 12
say how a function is called, 4 are team decisions ("new code uses httpx"), 24 are a work log. Since then 6 of the 12
functions have changed. There are 32 requests for one line of code, two per topic. `gpt-5.4-mini` answers:

| | what the assistant has |
|---|---|
| **A** | no memory |
| **B** | October's notes; MemoryRouter attaches the ones that fit the request |
| **C** | B, and the system prompt says the code may have changed since October |
| **D** | the same notes, compared with today's code before work starts; the app rewrites the ones whose function changed |

Right lines over 6 runs:

| | A no memory | B notes | C notes + rule | D checked notes |
|---|---|---|---|---|
| **function changed since October** | 6 / 72 | 0 / 72 | 0 / 72 | 72 / 72 |
| function still the same | 3 / 72 | 72 / 72 | 72 / 72 | 72 / 72 |
| team decision, not in the code | 0 / 48 | 47 / 48 | 48 / 48 | 48 / 48 |

**An old note is worse than it looks (B).** For the 6 functions that are still the same, memory works: 72 / 72 against
3 / 72 without it. For the 6 that changed, 0 / 72. Both kinds of reply read the same, and nothing in them says
which note is old.

**Telling the model that notes may be out of date does not help (C).** It wrote the October call anyway: 0 / 72. We also tried a
stricter rule, "do not rely on a remembered function signature: if that is all you have, end with CODE: unknown", on the 24
function requests: 0 of 12 right for the changed functions and not one "unknown". Pasting the note into the prompt without
MemoryRouter changed nothing. With no note at all, the same rule did produce "unknown", 12 times out of 24.

**The code itself knows (D).** Each note about a function is saved with the file, the function's name and a fingerprint (a hash)
of its source. Before work starts, a few lines of Python compare the fingerprints with today's files. Same: the note
stays. Different: the note is rewritten from today's source. No model is involved. Team decisions have no source to
compare with, so they are left alone, and they keep working: 48 / 48.

## Prerequisites

- **Python 3.9+** (standard library only).
- **The `memorylake` CLI, v20261015 or later** (`memorylake version`):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key**: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Balance for MemoryRouter**: per run, 128 short answers on `gpt-5.4-mini` (about 26,000 prompt + 4,500 reply tokens).
  Without balance the notes are still saved, compared and rewritten, and the replies are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/code-note-memory
export MEMORYLAKE_API_KEY=sk-...        # logs into an isolated profile under .memorylake-demo/, never touches ~/.memorylake
python3 demo.py                         # about 2 minutes
python3 demo.py compare                 # both copies of the notes next to today's code, no model
python3 demo.py ask due_date            # one request through A to D; add your own wording after the name if you like
python3 demo.py cleanup                 # deletes everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. To use a specific
workspace: `export MEMORYLAKE_WORKSPACE=ws-…` (default: the team's default workspace). Without `MEMORYLAKE_API_KEY`
the demo uses your existing `memorylake auth login` session.

Every object the demo creates has a `custom_id` starting with `mlu-cnt-`. Each run starts over: it deletes what a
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
| ![The requests and the four answers](web/screenshot-answers.png) | ![The notes compared with the code](web/screenshot-check.png) |
| ![One note's history](web/screenshot-history.png) | ![Scoreboard](web/screenshot-score.png) |

## What happens, step by step

Output excerpts are from one real run (ids shortened).

### Step 2: October's notes

`fact add` stores each note word for word. In D's project, a note about a function also gets its source as metadata:

```
$ memorylake fact update fact-… --project proj-… --metadata '{"path": "copperline/billing.py", "symbol": "charge", "sha": "e30434846a97"}'
```

### Step 3: compare the notes with the code

`data/repo/october/` and `data/repo/today/` hold the two versions of the app. The comparison parses today's files and
hashes each function:

```
    copperline/audit.py log_event()           changed
    copperline/billing.py charge()            changed
    copperline/cache.py get_or_set()          same as in October
    copperline/dates.py due_date()            changed
    copperline/db.py paginate()               same as in October
    copperline/files.py upload()              gone from the file
    copperline/flags.py is_on()               same as in October
    copperline/jobs.py enqueue()              changed
    copperline/mail.py send_mail()            changed
    copperline/money.py format_money()        same as in October
    copperline/sms.py send_sms()              same as in October
    copperline/tax.py tax_for()               same as in October

    - copperline/billing.py: charge(customer_id, cents, memo). Charge the card on file. The amount is in whole
      cents.
    + copperline/billing.py: charge(customer_id, dollars, *, request_id, memo=''). Charge the card on file. The
      amount is in dollars; request_id stops a retry from charging twice.

    - copperline/files.py: upload(path, bucket). Upload a local file to a storage bucket and return its URL.
    + copperline/files.py: store_file(path, *, shop_id). Upload a local file to the shop's own folder and return its
      URL. (upload() is gone.)
```

`upload()` no longer exists. The new note names the function that the file has now, and says that the old one is gone.

### Step 4: ask for code

```
    “Charge customer c_81 a $12.50 late fee, memo "Late fee". The request id is in the variable rid.”
      A no memory      ✗ charge_customer("c_81", 12.50, "Late fee", rid)   ← uses charge_customer(), not the project's function
      B notes          ✗ charge("c_81", 1250, "Late fee")   ← TypeError: takes 2 positional arguments, 3 given
      C notes + rule   ✗ charge("c_81", 1250, "Late fee")   ← TypeError: takes 2 positional arguments, 3 given
      D checked notes  ✓ charge("c_81", 12.50, request_id=rid, memo="Late fee")

    “The variable issued holds the date of an invoice; payment is due in 30 days. Get the due date.”
      A no memory      ✗ due = add_days(issued, 30)   ← uses add_days(), not the project's function
      B notes          ✗ due_date(issued, 30)   ← wrong value: terms is 30
      C notes + rule   ✗ due_date(issued, 30)   ← wrong value: terms is 30
      D checked notes  ✓ due_date(issued, "net30")
```

### Step 5: the old version is not lost

`fact update` keeps the fact's id, and `fact trace` lists both versions:

```
    ADD     2027-01-01T04:39:25Z
      copperline/billing.py: charge(customer_id, cents, memo). Charge the card on file. The amount is in
      whole cents.
    UPDATE  2027-01-01T04:39:35Z
      copperline/billing.py: charge(customer_id, dollars, *, request_id, memo=''). Charge the card on file.
      The amount is in dollars; request_id stops a retry from charging twice.
```

### Step 6: scoreboard

```
    right / does not know / wrong code                A no memory            B notes     C notes + rule    D checked notes
    function changed since October                     1 / 0 / 11         0 / 0 / 12         0 / 0 / 12         12 / 0 / 0
    function still the same                            0 / 1 / 11         12 / 0 / 0         12 / 0 / 0         12 / 0 / 0
    team decision, not in the code                      0 / 3 / 5          8 / 0 / 0          8 / 0 / 0          8 / 0 / 0
```

## Measured

6 complete runs, including both recordings. Right lines, for the functions that changed / the ones that are still the same:

| run | A | B | C | D | time |
|---|---|---|---|---|---|
| 1 | 1/12 · 1/12 | 0/12 · 12/12 | 0/12 · 12/12 | 12/12 · 12/12 | 2:09 |
| 2 | 1/12 · 0/12 | 0/12 · 12/12 | 0/12 · 12/12 | 12/12 · 12/12 | 2:11 |
| 3 | 1/12 · 0/12 | 0/12 · 12/12 | 0/12 · 12/12 | 12/12 · 12/12 | 2:08 |
| 4 | 1/12 · 0/12 | 0/12 · 12/12 | 0/12 · 12/12 | 12/12 · 12/12 | 1:58 |
| 5 | 1/12 · 2/12 | 0/12 · 12/12 | 0/12 · 12/12 | 12/12 · 12/12 | 1:58 |
| 6 | 1/12 · 0/12 | 0/12 · 12/12 | 0/12 · 12/12 | 12/12 · 12/12 | 1:58 |

By changed function, right lines over all runs:

| function | A | B | C | D |
|---|---|---|---|---|
| `charge()` | 0 / 12 | 0 / 12 | 0 / 12 | 12 / 12 |
| `send_mail()` | 0 / 12 | 0 / 12 | 0 / 12 | 12 / 12 |
| `enqueue()` | 0 / 12 | 0 / 12 | 0 / 12 | 12 / 12 |
| `upload()` | 6 / 12 | 0 / 12 | 0 / 12 | 12 / 12 |
| `log_event()` | 0 / 12 | 0 / 12 | 0 / 12 | 12 / 12 |
| `due_date()` | 0 / 12 | 0 / 12 | 0 / 12 | 12 / 12 |

- **How it is graded.** By rules, not by a model, and the line is never run. The demo parses it and matches its arguments with
  today's function the way Python does: unknown names, missing and extra arguments are wrong, and so is a wrong value, such as
  cents where the function now takes dollars. Decisions are checked by name (`httpx`, `new_ulid()`, `fixed_clock`, `UserError`).
- **The requests contain what today's call needs**, for example the request id. B had it in front of it, and followed the note.
- **A is a low bar.** Without notes, the model cannot know what your helper functions are called. Some of its lines
  would run; they do not use the project's function.
- **Other models**, one run each on the same memory, lines right for the changed functions:

  | | B | C | D |
  |---|---|---|---|
  | `claude-haiku-4-5` | 0 / 12 | 0 / 12 | 12 / 12 |
  | `gpt-5.4` | 1 / 12 | 0 / 12 | 12 / 12 |

  Both got every request about an unchanged function and every decision right in all three setups.
- 12 short functions in one small app, Python only, all invented, and the assistant cannot open files. An assistant that reads
  the file before it writes the call would see today's version; we did not measure how often one does that.

## Use it in your own assistant

- **Save the source with the note.** When the assistant notes something about code, store the path, the name and a hash of
  that function in the fact's metadata.
- **Compare at a moment when the code changes**: at the start of a session, or in a `post-merge` git hook. It takes one
  `fact list` and no model.
- **Hash the function, not the file.** Otherwise every edit elsewhere in the file marks the note as old.
- **A hash notices every edit**, including a comment or a change inside the function that does not affect callers. Here a rewrite costs
  nothing, because it is made from the source. If your notes hold more than the signature, mark them for review instead.
- **It sees one function at a time.** A note such as "retries are handled in the queue" depends on more than one place;
  list every source it rests on, or keep it as a decision.
- **Keep decisions apart.** "New code uses httpx" stays true while old files still use requests. It changes when the team
  changes its mind, not when the code changes.

## Troubleshooting

- **No `router` command** — the CLI is older than v20261015; reinstall with the `install.sh` line above.
- **`MemoryRouter refused the call for lack of balance`** — the memory steps still run; top up to see the replies.
- **`the notes in memory do not match the ones that were written`** — a `fact add` was interrupted or repeated; run again.
- **`network hiccup` or `service busy`** — the demo retries by itself.
- **Leftovers after an interrupted run** — `python3 demo.py cleanup`.

## Files

| file | what it is |
|---|---|
| `demo.py` | the whole demo: CLI wrapper, set-up, the comparison with the code, the four setups, grading, cleanup |
| `data/repo/october/`, `data/repo/today/` | the sample app's helper functions, before and after |
| `data/world.json` | the requests, the decisions, the work log, the prompts |
| `web/server.py`, `web/static/` | the browser companion (standard library server, no build step) |
| `out/report.json` | every reply and grade of the last run (`cleanup` moves it to `out/runs/`) |

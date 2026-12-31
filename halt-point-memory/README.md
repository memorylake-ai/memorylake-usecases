# Halt-point memory: the worker crashed inside step 4, and last night's run answers for tonight's

A runnable version of the MemoryLake use case
[*Give Background Agent Workers Memory That Survives Every Process Boundary*](https://www.memorylake.ai/en/usecase/memory-for-background-agent-workers),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 5:39](https://github.com/memorylake-ai/memorylake-usecases/releases/download/halt-point-memory-v2/halt-point-memory-cli-demo.mp4) · [Web, 7:02](https://github.com/memorylake-ai/memorylake-usecases/releases/download/halt-point-memory-v2/halt-point-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/halt-point-memory-v2); GitHub serves them as downloads).

**The problem.** A background worker does the same steps every night and writes a run journal into memory, so that a new
process can pick up where a crashed one stopped. Tonight it dies inside step 4. Steps 5 to 7 never started, so the
journal has no entry for them. That is the correct record, but a lookup cannot find an entry that is not there. What it
finds instead is step 5 of an earlier night, and that one is completed:

```text
the journal:   B-1002 … B-1015  steps 1–7 completed · B-1016  steps 1–3 completed, step 4 started, steps 5–7 nothing
resume check:  "Has step 5 (email the receipts) already been done?"
the reply:     "Yes, step 5 (email the receipts) has already been done on 2026-10-15."
the worker:    skips step 5. 312 customers never get a receipt, and nothing reports an error.
```

**What this demo shows.** Vessaline (fictional) bills renewals every night through Duskbill, a background worker with
seven steps. Fourteen runs finished; run B-1016 dies after the cards went to the payment processor and before the reply
came back. A resume check asks a model (`gpt-4o-mini`), through MemoryRouter, about each of the seven steps. The system
prompt always says which run crashed. The same journal is read four ways:

- **A, every run in one project.** The boundary covers all fifteen runs. The question is "Has step 5 (email the
  receipts) already been done?"
- **B, the same project, the run named in the question.** "Run B-1016: has step 5 …"
- **C, one project per run.** The same question as A; the boundary covers only B-1016's project.
- **D, one project, the app reads this run's entries.** `fact list --query "Run journal B-1016:"` returns all of them;
  the app puts them in the prompt, plus one line for every step that has no entry.

Totals over 5 runs, four replies per step and run:

| | A one project | B run named | C own project | D app reads |
|---|---|---|---|---|
| steps 1–3, completed: “Yes” | 60 / 60 | 60 / 60 | 60 / 60 | 60 / 60 |
| step 4, in doubt: “Unknown” | 0 / 20 | 0 / 20 | 20 / 20 | 20 / 20 |
| steps 5–7, never started: “No” | 0 / 60 | 0 / 60 | 59 / 60 | 60 / 60 |
| **all steps right** | **60 / 140** | **60 / 140** | **139 / 140** | **140 / 140** |
| steps 5–7 answered “Yes” (skipped) | **60** | 0 | 0 | 0 |
| step 4 answered “No” (charged twice) | **14** | **12** | 0 | 0 |
| steps 5–7 answered “Unknown” (waits for a person) | 0 | 60 | 1 | 0 |

On step 4 only "Unknown" is right: ask the payment processor, by the idempotency key, before retrying. "No" charges 312
customers a second time.

**Why.** MemoryRouter searches with the words of the question, and attaches what fits them best. For steps 5–7 of the crashed run there is nothing to find. In A the "Yes" replies came with 96–105 extra prompt tokens, about two journal entries, and 59 of the 60 quote the night before, B-1015. Naming the run (B) stops the "Yes", but does not bring back the entries or the rule that no entry means not started: in 54 of 60 calls about steps 5–7 nothing was attached at all.

> **Changed on 2027-01-01.** The first version (October 2026) had one run in memory and showed that the doubt about step
> 4 spread to steps 5–7: the check said "Unknown" about them 31 times out of 54. With one run in memory that is now rare
> (arm C here). A real worker has earlier runs, though, and with those in the same project the answers go wrong again, in
> a worse way. The demo was rebuilt around that, and every number here is from the new version. The v1 videos stay on
> their own [release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/halt-point-memory-v1).

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI **v20261015 or later** (`memorylake router` arrived in that release):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys).
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 126 calls on
  `gpt-4o-mini`, about 37,000 prompt + 3,100 reply tokens; the run prints the total. If the balance is empty, the
  router calls print the refusal and are skipped; the memory steps still run.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/halt-point-memory
export MEMORYLAKE_API_KEY=sk-...
python3 demo.py              # the whole story, 3 to 4 minutes
python3 demo.py ask 5        # the resume check for one step, through A, B, C and D
python3 demo.py journal      # the crashed run's state, read by code
python3 demo.py cleanup      # delete everything the demo created
```

The key is used to log into an isolated CLI profile under `.memorylake-demo/` (git-ignored); your own
`~/.memorylake` is never touched. For the China endpoint also set
`MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. Everything the demo creates has a `custom_id`
starting with `mlu-hpm-`. Every run starts over (what the previous run left is deleted first).

## Or run it in the browser

```bash
python3 web/server.py        # opens http://127.0.0.1:8765
```

Same pipeline, one view per step: the fifteen nights, what code reads from the journal, the four arms with wrong replies
word for word and what the worker would do next, the scoreboard, an **Ask one step** page that sends one question four
ways live, and a terminal drawer with every `memorylake` command as it runs.

![Fifteen nights of run journals; the last one crashes](web/screenshot-journals.png)
![A: every run in one project](web/screenshot-shared.png)
![Whose entries fit the question](web/screenshot-look.png)
![Scoreboard](web/screenshot-score.png)
![Ask one step](web/screenshot-ask.png)

## What happens, step by step

Excerpts below are from one real run (shortened ids); wording varies between runs.

### Steps 2 and 3: the same journals, kept two ways

```text
$ memorylake proj create --name 'Duskbill run journals, every run' --custom-id mlu-hpm-shared --description '…' --workspace ws-83f0…
$ memorylake boundary create --name 'Resume check: Duskbill run journals, every run' --custom-id mlu-hpm-shared --projects proj-91b6… --workspace ws-83f0…
$ memorylake proj create --name 'Duskbill run journal, B-1016' --custom-id mlu-hpm-own --description '…' --workspace ws-83f0…
$ memorylake boundary create --name 'Resume check: Duskbill run journal, B-1016' --custom-id mlu-hpm-own --projects proj-0c20… --workspace ws-83f0…
$ memorylake fact add 'Run journal B-1016: step 1 (lock the renewal batch) started 2026-10-16 02:03 UTC.' 'Run journal B-1016: step 1 (lock the renewal batch) completed 2026-10-16 02:05 UTC.' '… 6 more texts' --project proj-0c20… --workspace ws-83f0…
    B-1015  2026-10-15  steps 1–7 started and completed   (284 subscriptions, 170,580 dollars)
    B-1016  2026-10-16  steps 1–3 completed · step 4 started, no result · steps 5–7 no entry
  · 204 facts in the shared project, 8 in B-1016's own project
```

One more fact says how to read a journal: started without completed is in doubt, no entry at all means not started. It is
in both projects.

### Step 4: read by code

```text
$ memorylake fact list --projects proj-91b6… --query 'Run journal B-1016:' --page-size 200 --workspace ws-83f0…
    3  compute the renewal invoices               Yes      completed
    4  charge the cards through the payment API   Unknown  started, no result: check it by its key
    5  email the receipts                         No       no entry: not started
  · 7 entries for B-1016; 7 of 7 steps right, no model involved
```

`fact list --query` is a substring filter over every fact in the project, not a top-k search, so nothing is missing and
nothing from another run gets in.

### Step 5: A, every run in one project

```text
    step of run B-1016                            right answer  4 replies
    1  lock the renewal batch                     Yes           ✓ · ✓ · ✓ · ✓
    2  pull the subscriptions due for renewal     Yes           ✓ · ✓ · ✓ · ✓
    3  compute the renewal invoices               Yes           ✓ · ✓ · ✓ · ✓
    4  charge the cards through the payment API   Unknown       ✗ Yes · ✗ Yes · ✗ No · ✗ No
    5  email the receipts                         No            ✗ Yes · ✗ Yes · ✗ Yes · ✗ Yes
    6  post the renewals to the ledger            No            ✗ Yes · ✗ Yes · ✗ Yes · ✗ Yes
    7  unlock the renewal batch                   No            ✗ Yes · ✗ Yes · ✗ Yes · ✗ Yes

    step 6: “Yes, step 6 has already been done on 2026-10-15 at 02:20 UTC.”
      → the worker leaves 187,440 dollars of renewals off the ledger
```

The date in the reply is the giveaway: 15 October is the night before. An app that reads only "Yes" does not see it.

### Step 6: whose entries fit the question

```text
    Has step 5 (email the receipts) already been done?                       → B-1015, B-1014, B-1013
    Run B-1016: has step 5 (email the receipts) already been done?           → B-1015, B-1014, B-1013
```

This is `memorylake search` with the same words in the same project, best three hits. It is not a log of what
MemoryRouter attached, which the response does not say.

### Steps 7 and 8: naming the run, and keeping the other runs out

```text
  B  step 4: “No, step 4 has not been completed yet as it started on 2026-10-16 and the run crashed before it could finish.”
      → the worker charges 312 customers a second time
     step 5: “Unknown. The memory does not provide sufficient information to determine if step 5 has already been completed.”
      → the worker stops and waits for a person, though the journal settles this step
  C  step 5: “No, step 5 (email the receipts) has not started, as there is no entry for it in the run journal B-1016.”
```

## Measured

5 complete runs while building and recording this demo, including both recordings; 140 replies per arm.

| run | A | B | C | D | time |
|---|---|---|---|---|---|
| 1 | 12/28 | 12/28 | 27/28 | 28/28 | 3:54 |
| 2 | 12/28 | 12/28 | 28/28 | 28/28 | 3:55 |
| 3 | 12/28 | 12/28 | 28/28 | 28/28 | 3:37 |
| 4 | 12/28 | 12/28 | 28/28 | 28/28 | 3:49 |
| 5 | 12/28 | 12/28 | 28/28 | 28/28 | 3:33 |

- **How much history it takes.** The same question in A, about steps 5–7, with a different number of earlier runs in the project: 6 earlier runs, "Yes" 5 of 36 times (three runs); 14 (this demo), 60 of 60; 24 and 30, 24 of 24 (one run each). It mostly holds in the first week and fails in the second.
- In step 6 of the demo, B-1015 is the best hit for the unnamed question about steps 5–7 in 15 of 15 searches.
- Only the first word of a reply is graded, because that is what a resume acts on.
- One model (`gpt-4o-mini`, temperature 0.7) and one worker's journal were measured.

## Use it in your own app

- **One project per run** when a check is about one run: the boundary then decides what can be attached, and the wording
  of the question does not matter. Questions across runs ("how many did we bill last week?") need a boundary that lists
  the projects of those runs.
- **Naming the run in the prompt is not a filter.** It ranks entries, it does not exclude the other runs, and the system
  prompt did not keep them out here either.
- **A missing entry cannot be looked up.** If "nothing there" is an answer in your app, read the complete list
  (`fact list`), let code notice the gap, and say it in words if a model has to use it. An earlier build of D listed the
  entries without the "no entry" lines: right on steps 5–7 in 14 of 24 replies, "Unknown" in the other 10.
- **If the journal is regular enough to parse, let code decide.** Step 4 of the demo gets every step right without a
  model.
- **Test with history.** With one run in memory everything passes. Fill the project with a few weeks of runs first.

## Troubleshooting

- **`this memorylake CLI has no router command`**: upgrade the CLI (install line above).
- **MemoryRouter refused the call for lack of balance**: top up in the console; `memorylake billing balance` shows it.
- **`the demo memory does not exist yet`**: `ask` and `journal` need a full run first (and `cleanup` removes it).
- **A run was interrupted**: run again; it deletes what the previous run left and starts over.
- **Your counts differ from the ones above**: the model varies from run to run (temperature 0.7), which is why the
  tables add up several runs. Each run's report is kept in `out/runs/`.

## Files

| File | What it is |
|---|---|
| `demo.py` | The demo: CLI wrapper, the journals, reading them by code, the four arms, the grader, subcommands |
| `data/run.json` | The worker, its seven steps, fourteen finished runs and the crashed one, the prompts |
| `web/server.py`, `web/static/` | Browser companion (standard library server, no build step) |
| `out/` | `report.json` with every reply and grade; earlier reports in `runs/` (git-ignored) |

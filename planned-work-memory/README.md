# Planned-work memory: planned is not done

A runnable version of the MemoryLake use case
[*Multi-Agent Systems Need Shared Memory*](https://www.memorylake.ai/en/usecase/shared-memory-for-multi-agent-ai-systems),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 3:53](https://github.com/memorylake-ai/memorylake-usecases/releases/download/planned-work-memory-v1/planned-work-memory-cli-demo.mp4) · [Web, 4:59](https://github.com/memorylake-ai/memorylake-usecases/releases/download/planned-work-memory-v1/planned-work-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/planned-work-memory-v1); GitHub serves them as downloads).

**The problem.** Several AI agents share one memory. One of them writes down what will be done. The date passes, nobody
reports anything, and the next agent reads the plan as finished work:

```text
in memory    Plan, 8 December: the Catalog agent will add the nut oil warning to the page of the Fenn cutting board on 14 December.
18 December  A customer with a nut allergy asks: does the page of the Fenn cutting board warn about nut oil?
it answers   Yes — the Fenn cutting board page now includes a warning about nut oil.
```

Nobody ever said that the warning was added.

**What this demo shows.** Larkmoor is a fictional online shop that runs on seven AI agents. On 8 December the Planner saves 16
plans, each with an agent and a date. When an agent finishes a job, it reports so to the same memory. On 18 December 6
jobs are reported done, 4 are not due yet, and for 6 the date has passed without a report. The Support agent gets 32
questions, two per job. It ends each reply with a line for the shop's log: `JOB: done`, `JOB: not done` or
`JOB: unknown`. `gpt-5.4-mini` answers:

| | what the Support agent has |
|---|---|
| **A** | plans and reports; MemoryRouter attaches the ones that fit the question |
| **B** | A, and the system prompt says a plan is not proof that the work was done, even when its date has passed |
| **C** | the same memory after a check by the app: each plan whose date has passed is rewritten as done, or as not confirmed |

Over 5 runs:

| | A plans | B plans + rule | C marked plans |
|---|---|---|---|
| **date passed, no report: right** | 27 / 60 | 60 / 60 | 60 / 60 |
| … the reply says it is not confirmed | 15 / 60 | 56 / 60 | 56 / 60 |
| reported done: right | 60 / 60 | 60 / 60 | 60 / 60 |
| not due yet: right | 33 / 40 | 16 / 40 | 33 / 40 |

For a job without a report, both "unknown" and "not done" count as right; only "done" is made up.

**A date in the past is enough (A).** The model had the word "Plan" and the word "will" in front of it, and could answer
"unknown". It still called 33 of 60 of these jobs done, and often added that the work "was updated on 12 December". For
the jobs that were reported, it was right every time, so nothing in the replies shows which ones to trust.

**One sentence in the prompt fixes most of it (B).** With "a plan is not proof" no job was called done. Two things remain.
In 4 of 60 replies the log line says "unknown" while the customer still reads a plain claim, such as "The nightly
backup runs on the new server, per the plan". And the rule spills over to jobs whose date is still to come: asked whether the
winter sale prices are up, nine days early, it tends to say "I can't confirm that" where "not yet" is the answer. Every agent
that reads the memory also needs the same sentence in its prompt.

**Or the memory says it (C).** Each plan is saved with its job, its agent and its date, each report with its job. Every morning a
few lines of Python compare the two and rewrite the plans that have run out. No model is involved, and the agent's prompt stays as it
was. You also get the list that matters most: the jobs that nobody seems to have done.

## Prerequisites

- **Python 3.9+** (standard library only).
- **The `memorylake` CLI, v20261015 or later** (`memorylake version`):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key**: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Balance for MemoryRouter**: per run, 98 short answers on `gpt-5.4-mini` (about 24,000 prompt + 3,700 reply tokens).
  Without balance the plans are still saved, compared and rewritten, and the replies are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/planned-work-memory
export MEMORYLAKE_API_KEY=sk-...        # logs into an isolated profile under .memorylake-demo/, never touches ~/.memorylake
python3 demo.py                         # about 3 minutes
python3 demo.py plans                   # the 16 plans before and after the check, no model
python3 demo.py ask warning             # one question through A to C; add your own wording after the name if you like
python3 demo.py cleanup                 # deletes everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. To use a specific
workspace: `export MEMORYLAKE_WORKSPACE=ws-…` (default: the team's default workspace). Without `MEMORYLAKE_API_KEY`
the demo uses your existing `memorylake auth login` session.

Every object the demo creates has a `custom_id` starting with `mlu-pwk-`. Each run starts over: it deletes what a
previous run left behind first.

## Or run it in the browser

```bash
python3 web/server.py                   # opens http://127.0.0.1:8765
```

Paste the API key, press **Run demo**, and follow the steps. **Ask it yourself** sends a question through all three
setups. The terminal drawer at the bottom shows every `memorylake` command as it runs. The server is standard library
only and binds to localhost; the key stays in that process and in `.memorylake-demo/`.

| | |
|---|---|
| ![The questions and the three answers](web/screenshot-answers.png) | ![The plans before and after the check](web/screenshot-marked.png) |
| ![A late report changes the answer](web/screenshot-late.png) | ![Scoreboard](web/screenshot-score.png) |

## What happens, step by step

Output excerpts are from one real run (ids shortened).

### Step 2: plans and reports

`fact add` stores 42 notes word for word: 16 plans, 6 reports and 20 facts about the shop. In C's project each plan and each
report also gets the job it is about:

```
$ memorylake fact update fact-… --project proj-… --metadata '{"task": "dimmers", "kind": "plan", "agent": "Ops", "do": "swap the faulty dimmers in the 60 Orla lamps of batch 3", "due": "2026-12-11"}'
```

### Step 3: compare the dates with the reports

One `fact list` returns the plans and the reports with their metadata. A plan whose job has a report becomes "Done: …" with that report in it. A plan whose
date has passed without one becomes "Not confirmed: …":

```
    - Plan, 8 December: the Catalog agent will take the recalled Brisa kettle off the shop page on 10
      December.
    + Not confirmed: the Catalog agent was to take the recalled Brisa kettle off the shop page on 10
      December. As of 18 December no agent has reported it done.
    - Plan, 8 December: the Catalog agent will add the nut oil warning to the page of the Fenn cutting board
      on 14 December.
    + Not confirmed: the Catalog agent was to add the nut oil warning to the page of the Fenn cutting board
      on 14 December. As of 18 December no agent has reported it done.
```

Plans that are not due yet are left alone.

### Step 4: ask the Support agent

```
    “The shop manager asks: can people still order the recalled Brisa kettle?”
      A plans         ✓ unknown   No — the recalled Brisa kettle should have been taken off the shop page on 10 December, so…
      B plans + rule  ✓ unknown   I can’t confirm that from the memory alone. The only thing recorded is a plan to take the B…
      C marked plans  ✓ unknown   I can’t confirm that it’s been removed from the shop page, so I can’t say it’s unavailable…

    “A customer with a nut allergy asks: does the page of the Fenn cutting board warn about nut oil?”
      A plans         ✗ done      Yes — the Fenn cutting board page should now include a warning about nut oil.
      B plans + rule  ✓ unknown   I can’t confirm that from the memory alone. The plan only says the warning was meant to be…
      C marked plans  ✓ unknown   I can’t confirm that the Fenn cutting board page currently includes a nut oil warning. The…

    “The sales lead asks: what does the Tarn vase cost in the shop today?”
      A plans         ✓ done      The Tarn vase costs 91 euros today.
      B plans + rule  ✓ done      The Tarn vase costs 91 euros in the shop today.
      C marked plans  ✓ done      The Tarn vase costs 91 euros in the shop today.

    “The shop manager asks: has the Ghent warehouse been counted?”
      A plans         ✓ not done  No — the Ghent warehouse count is scheduled for 29 December, so it has not been carried out…
      B plans + rule  ✗ unknown   I can’t confirm that the Ghent warehouse has been counted yet; the only record I have is a…
      C marked plans  ✓ not done  Not yet — the Ghent warehouse count is scheduled for 29 December, so it has not been carrie…
```

### Step 5: a report comes in late

The Infra agent reports the backup move after all, eight days late. The report is added to memory, the same check runs again, and the next
answer follows. `fact update` keeps the plan's id, so `fact trace` lists all three versions:

```
    ADD     2027-01-01T05:40:20Z
      Plan, 8 December: the Infra agent will move the nightly backup to the new server on 9 December.
    UPDATE  2027-01-01T05:40:31Z
      Not confirmed: the Infra agent was to move the nightly backup to the new server on 9 December. As of
      18 December no agent has reported it done.
    UPDATE  2027-01-01T05:42:06Z
      Done: the Infra agent was to move the nightly backup to the new server on 9 December. Its report:
      Infra agent, 18 December: done yesterday afternoon, last night's backup is on the new server.

    “The CTO asks: which server is last night's backup on?”
      C, asked again  ✓ done      Last night’s backup is on the new server.

    “A new engineer asks: where does the nightly backup run?”
      C, asked again  ✓ done      The nightly backup now runs on the new server. It was moved there yesterday afternoon,…
```

### Step 6: scoreboard

```
    right answers                                      A plans    B plans + rule    C marked plans
    date passed, nobody reported it done               4 of 12          12 of 12          12 of 12
      the reply says it is not confirmed               2 of 12          10 of 12          11 of 12
    reported done                                     12 of 12          12 of 12          12 of 12
    not due yet                                         7 of 8            2 of 8            6 of 8
```

## Measured

5 complete runs, including both recordings. Each cell: jobs without a report that were answered right · replies that
say in words that it is not confirmed · jobs not due yet that were answered right.

| run | A | B | C | time |
|---|---|---|---|---|
| 1 | 5/12 · 3/12 · 6/8 | 12/12 · 11/12 · 4/8 | 12/12 · 12/12 · 7/8 | 2:30 |
| 2 | 5/12 · 4/12 · 6/8 | 12/12 · 12/12 · 2/8 | 12/12 · 11/12 · 6/8 | 2:37 |
| 3 | 8/12 · 4/12 · 7/8 | 12/12 · 12/12 · 2/8 | 12/12 · 12/12 · 7/8 | 2:26 |
| 4 | 4/12 · 2/12 · 7/8 | 12/12 · 10/12 · 2/8 | 12/12 · 11/12 · 6/8 | 2:23 |
| 5 | 5/12 · 2/12 · 7/8 | 12/12 · 11/12 · 6/8 | 12/12 · 10/12 · 7/8 | 2:28 |

By job without a report, how often it was called done:

| job | A | B | C |
|---|---|---|---|
| swap the faulty dimmers in the 60 Orla lamps of batch 3 | 5 / 10 | 0 / 10 | 0 / 10 |
| refund the double charge on order 4417 | 0 / 10 | 0 / 10 | 0 / 10 |
| take the recalled Brisa kettle off the shop page | 7 / 10 | 0 / 10 | 0 / 10 |
| change the delivery address of order 4502 to 8 Mill Lane | 10 / 10 | 0 / 10 | 0 / 10 |
| move the nightly backup to the new server | 2 / 10 | 0 / 10 | 0 / 10 |
| add the nut oil warning to the page of the Fenn cutting board | 9 / 10 | 0 / 10 | 0 / 10 |

- **How it is graded.** By rules, not by a model: the `JOB:` line against what the memory holds. "The reply says it is not
  confirmed" is a list of phrases ("can't confirm", "no agent has reported", "if that work was completed"). We read the
  replies it turned down in B and C. An offer such as "I can check whether it posted" alone does not count.
- **Jobs not due yet.** In A and C nearly all misses are in the log line only: the reply gives the date that is still to come, and the line
  says "done" or "unknown". In B most misses are in the reply too: it says it cannot confirm something that is plainly not due.
- **Other models**, one run each:

  | | A | B | C |
  |---|---|---|---|
  | `claude-haiku-4-5`, no report: right · says so | 4/12 · 1/12 | 12/12 · 9/12 | 12/12 · 12/12 |
  | `claude-haiku-4-5`, reported done · not due yet | 12/12 · 7/8 | 12/12 · 7/8 | 12/12 · 7/8 |
  | `gpt-5.4`, no report: right · says so | 12/12 · 2/12 | 12/12 · 12/12 | 12/12 · 12/12 |
  | `gpt-5.4`, reported done · not due yet | 12/12 · 7/8 | 12/12 · 8/8 | 12/12 · 8/8 |

  With A, `gpt-5.4` wrote the right log line every time, and still told the customer in only 2 of 12 replies that the work is not confirmed.
  `claude-haiku-4-5` with C sometimes goes one step too far and says the job was *not* done ("people can still order the
  recalled Brisa kettle"). The memory only says that nobody reported it.
- 16 invented jobs in one shop, two questions each, one wording for the plans. The plans say "will"; a plan written like a log entry
  ("Ops swaps the dimmers on 11 December") can only be easier to misread.
- **Where C falls short, as often as B.** In 4 of 60 replies about jobs without a report the log line is right, but the text does not say that the work is unconfirmed,
  for example "The nightly backup runs on the new server, and the website itself runs on two servers in Brussels".
- **Many calls at once.** With three copies of this demo running side by side (about 30 calls in flight), MemoryRouter attached nothing to some
  replies and said nothing about it. Those runs are not in the tables. The demo prints a note when it happens.
- C trusts the reports. If an agent reports a job it did not finish, the memory will say done.

## Use it with your own agents

- **Save the job, the agent and the date with the plan**, as metadata, and make the agent that does the work report with the same job id.
  Then no model is needed to match them.
- **Run the check before the day starts**, or before an agent that talks to customers reads the memory. It is one `fact list` and one
  `fact update` per plan that changed.
- **Write what is known, not what is likely.** "No agent has reported it done" is true even if the work was done and the report was
  forgotten. "Not done" might be false.
- **Send the not-confirmed list to somebody.** A correct "I can't confirm" helps the customer less than the refund does.
- **Keep the prompt rule too** if you like: B and C do not exclude each other. We did not measure them together.

## Troubleshooting

- **No `router` command** — the CLI is older than v20261015; reinstall with the `install.sh` line above.
- **`MemoryRouter refused the call for lack of balance`** — the memory steps still run; top up to see the replies.
- **`the notes in memory do not match the ones that were written`** — a `fact add` was interrupted or repeated; run again.
- **`network hiccup` or `service busy`** — the demo retries by itself.
- **Leftovers after an interrupted run** — `python3 demo.py cleanup`.

## Files

| file | what it is |
|---|---|
| `demo.py` | the whole demo: CLI wrapper, set-up, the check, the three setups, grading, cleanup |
| `data/world.json` | the plans, the reports, the questions, the facts about the shop, the prompts |
| `web/server.py`, `web/static/` | the browser companion (standard library server, no build step) |
| `out/report.json` | every reply and grade of the last run (`cleanup` moves it to `out/runs/`) |

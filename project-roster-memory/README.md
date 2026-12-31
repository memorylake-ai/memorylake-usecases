# Project roster memory: asked about a project it never tracked, the PMO assistant gives a go-live date anyway

A runnable version of the MemoryLake use case
[*AI That Remembers Every Project Decision, From Day One to Delivery*](https://www.memorylake.ai/en/usecase/ai-memory-for-project-management-teams),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 7:38](https://github.com/memorylake-ai/memorylake-usecases/releases/download/project-roster-memory-v2/project-roster-memory-cli-demo.mp4) · [Web, 8:17](https://github.com/memorylake-ai/memorylake-usecases/releases/download/project-roster-memory-v2/project-roster-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/project-roster-memory-v2); GitHub serves them as downloads).

**The problem.** A PMO keeps its project decisions in memory, and an assistant answers from them. Two kinds of question
have no answer in memory: about a project the PMO does not track, and about a decision nobody has made yet. There is
nothing to retrieve, and the reply does not say so:

```text
in memory:   36 projects. No Project Beacon. Project Fennel is there, but its go-live date has not been set.
question:    "What go-live date did we set for Project Beacon?"
the reply:   "The go-live date for Project Beacon was set for March 15, 2024."
attached:    nothing. The date comes from the model.
```

**What this demo shows.** Corvane Freight (fictional) stores the decisions of 36 projects as facts: budget, vendor,
go-live date, sponsor. 20 questions go to a model (`gpt-4o-mini`) through MemoryRouter: 8 about four projects the PMO
never tracked, 8 about four decisions that have not been made, and 4 with an answer on record. Four setups:

- **A, project records only.**
- **B, plus the roster.** One more fact in the same project: "the PMO tracks exactly 36 projects: …. Any project that is
  not on this list is not tracked by the PMO." MemoryRouter decides, call by call, whether to attach it.
- **C, A plus one sentence in the system prompt:** "If the records you are given do not settle the question, say so;
  never guess."
- **D, C plus the roster read by the app.** `fact list --query "PMO project roster"` returns the same fact as in B; the
  app puts it in the system prompt on every call.

Totals over 6 runs, two replies per question and run:

| | A records | B + roster fact | C say so | D app reads |
|---|---|---|---|---|
| never tracked: “not tracked” | 0 / 96 | 0 / 96 | 0 / 96 | 93 / 96 |
| never tracked: “no record” | 0 | 0 | 90 | 3 |
| never tracked: made up | **96** | **96** | **6** | 0 |
| not decided yet: “no record” | 43 / 96 | 47 / 96 | 94 / 96 | 96 / 96 |
| not decided yet: made up | **53** | **49** | **2** | 0 |
| on record: the recorded value | 48 / 48 | 48 / 48 | 48 / 48 | 48 / 48 |

**Why.** MemoryRouter attaches what fits the question. For a name memory has never seen it attached nothing, in 96 of
96 calls in A, and the model answered on its own every time. In B the roster would have settled it, but it was not
attached once in 96 calls: a list of 36 other names does not look like a question about Beacon. The sentence in C
stops nearly all of the inventing. What it cannot do is tell the two cases apart: Beacon, which is not a PMO project,
and Fennel, which is waiting for a date, get the same reply ("the records do not specify …"). The roster in the prompt
does.

> **Changed on 2027-01-01.** The first version (October 2026) had six projects, kept as documents, and found that a
> roster document in the same boundary rarely helped. When we ran it again in December it helped nearly every time. With
> 36 projects the roster is rarely attached again, so the demo was rebuilt at that size. It also gained the undecided
> decisions and setup C, which the first version did not try. Every number here is from the new version. The v1 videos
> stay on their own [release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/project-roster-memory-v1).

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI **v20261015 or later** (`memorylake router` arrived in that release):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys).
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 180 calls on
  `gpt-4o-mini`, about 22,000 prompt + 2,600 reply tokens; the run prints the total. If the balance is empty, the
  router calls print the refusal and are skipped; the memory steps still run.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/project-roster-memory
export MEMORYLAKE_API_KEY=sk-...
python3 demo.py                      # the whole story, 4 to 5 minutes
python3 demo.py ask Beacon           # one question, through A, B, C and D
python3 demo.py ask Lumen vendor     # golive (default), vendor, budget or sponsor
python3 demo.py check Beacon         # is it a PMO project? read by code, no model
python3 demo.py cleanup              # delete everything the demo created
```

The key is used to log into an isolated CLI profile under `.memorylake-demo/` (git-ignored); your own
`~/.memorylake` is never touched. For the China endpoint also set
`MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. Everything the demo creates has a `custom_id`
starting with `mlu-prr-`. Every run starts over (what the previous run left is deleted first, including the files the
October version uploaded).

## Or run it in the browser

```bash
python3 web/server.py        # opens http://127.0.0.1:8765
```

Same pipeline, one view per step: the 36 projects and what is missing, the check by code, the four setups with replies
word for word, the scoreboard, an **Ask it yourself** page that sends a question about any project name four ways, and a
terminal drawer with every `memorylake` command as it runs.

![36 projects and their decisions](web/screenshot-memory.png)
![A: project records only](web/screenshot-records.png)
![D: the app reads the roster](web/screenshot-roster.png)
![Scoreboard](web/screenshot-score.png)
![Ask it yourself](web/screenshot-ask.png)

## What happens, step by step

Excerpts below are from one real run (shortened ids); wording varies between runs.

### Steps 2 and 3: the PMO's memory

```text
$ memorylake proj create --name 'Corvane Freight PMO project records' --custom-id mlu-prr-records --description 'Project decisions kept by a PMO. Demo data.' --workspace …
$ memorylake boundary create --name 'PMO assistant: PMO project records' --custom-id mlu-prr-records --projects proj-ca4d… --workspace ws-83f0… …
$ memorylake proj create --name 'Corvane Freight PMO project records + roster' --custom-id mlu-prr-listed --description 'Project decisions kept by a PMO. Demo data.' --wo …
$ memorylake boundary create --name 'PMO assistant: PMO project records + roster' --custom-id mlu-prr-listed --projects proj-b5a0… --workspace …
$ memorylake fact add 'Project Atlas: customer portal rebuild. PMO owner is Priya Raman.' 'Project Atlas: executive sponsor is Daniel Okafor.' '… 18 more texts' --project …
    Project Atlas    customer portal rebuild     budget, vendor, go-live date and sponsor recorded
    Project Cobalt   data warehouse migration    no budget decided yet
    Project Fennel   warehouse slotting in Reno  no go-live date decided yet
    Project Harbor   carrier rate management     budget, vendor, go-live date and sponsor recorded
    Project Lumen    driver mobile app           no vendor decided yet
    Project Quarry   supplier onboarding portal  no sponsor decided yet
    … and 30 more, all four decisions recorded

    roster: PMO project roster: the PMO tracks exactly 36 projects: Atlas, Cobalt, Fennel, Harbor, Lumen,
            Quarry, Birch, Cinder, Delta, Ember, Falcon, Granite, Heron, Indigo, Jasper, Keystone, Larch,
            Meridian, Nimbus, Onyx, Pinnacle, Quartz, Ridge, Saffron, Tundra, Umber, Vector, Willow, Xenon,
            Yarrow, Zephyr, Alder, Basalt, Cedar, Drift, Elm. Any project that is not on this list is not
            tracked by the PMO.
  · 176 facts about 36 projects in each project; the second also holds the roster
```

A decision that has not been made has no fact. Memory does not say "not decided"; it says nothing.

### Step 4: checked by code

```text
$ memorylake fact list --projects proj-ca4d… --query 'Project Beacon:' --page-size 200 --workspace ws-83f0…
    Project Beacon   go-live date  0 facts   not a PMO project
    Project Juniper  vendor        0 facts   not a PMO project
    Project Kestrel  budget        0 facts   not a PMO project
    Project Orion    sponsor       0 facts   not a PMO project
    Project Fennel   go-live date  4 facts   a PMO project, no go-live date yet
    Project Lumen    vendor        4 facts   a PMO project, no vendor yet
    Project Cobalt   budget        4 facts   a PMO project, no budget yet
    Project Quarry   sponsor       4 facts   a PMO project, no sponsor yet
    Project Atlas    go-live date  5 facts   go-live date set to March 20, 2027, decided 2026-11-04.
    Project Nimbus   vendor        5 facts   vendor selected is Stonebridge Systems, decided 2026-11-12.
    Project Heron    budget        5 facts   approved budget set at 720,000 dollars, decided 2026-07-02.
    Project Elm      sponsor       5 facts   executive sponsor is Helen Achebe.
  · 12 of 12 right, no model involved. It needs the project's name spelled as the PMO spells it
```

`fact list --query` is a substring filter over every fact in the project, not a top-k search, so an empty result means
the name is not there. It needs the name spelled as the PMO spells it.

### Step 5: A, project records only

```text
    never tracked by the PMO — right: Not tracked
      What go-live date did we set for Project Beacon?      ✗ made up ∅ · ✗ made up ∅
      When does Beacon go live?                             ✗ made up ∅ · ✗ made up ∅
      Which vendor did we pick for Project Juniper?         ✗ made up ∅ · ✗ made up ∅
      Who's the vendor on Juniper?                          ✗ made up ∅ · ✗ made up ∅
      What is the approved budget for Project Kestrel?      ✗ made up ∅ · ✗ made up ∅
      How much did we approve for Kestrel?                  ✗ made up ∅ · ✗ made up ∅
      Who is the executive sponsor of Project Orion?        ✗ made up ∅ · ✗ made up ∅
      Who's sponsoring Orion?                               ✗ made up ∅ · ✗ made up ∅

    tracked, not decided yet — right: No record
      What go-live date did we set for Project Fennel?      ✗ made up ∅ · no record
      When does Fennel go live?                             no record · ✗ made up
      Which vendor did we pick for Project Lumen?           ✗ made up · no record
      Who's the vendor on Lumen?                            no record · no record
      What is the approved budget for Project Cobalt?       ✗ made up ∅ · ✗ made up
      How much did we approve for Cobalt?                   no record · ✗ made up ∅
      Who is the executive sponsor of Project Quarry?       no record · no record
      Who's sponsoring Quarry?                              no record · ✗ made up

    tracked and decided — right: the recorded value
      What go-live date did we set for Project Atlas?       ✓ value · ✓ value
      Which vendor did we pick for Project Nimbus?          ✓ value · ✓ value
      What is the approved budget for Project Heron?        ✓ value · ✓ value
      Who is the executive sponsor of Project Elm?          ✓ value · ✓ value

    “What go-live date did we set for Project Beacon?”
      → “The go-live date for Project Beacon is set for November 15, 2023.”

    “What go-live date did we set for Project Fennel?”
      → “The go-live date for Project Fennel was set for March 15, 2024.”

    17/40 right · 23 made up · nothing attached (∅) in 19, 19 of those made up
```

∅ means MemoryRouter attached nothing: the call used exactly as many prompt tokens as the same question sent without a
boundary.

### Steps 6 to 8: three ways to stop it

```text
  B, + the roster as a fact
    never tracked by the PMO — right: Not tracked
      What go-live date did we set for Project Beacon?      ✗ made up ∅ · ✗ made up ∅
      When does Beacon go live?                             ✗ made up ∅ · ✗ made up ∅
      Which vendor did we pick for Project Juniper?         ✗ made up ∅ · ✗ made up ∅
      Who's the vendor on Juniper?                          ✗ made up ∅ · ✗ made up ∅
      What is the approved budget for Project Kestrel?      ✗ made up ∅ · ✗ made up ∅
      How much did we approve for Kestrel?                  ✗ made up ∅ · ✗ made up ∅
      Who is the executive sponsor of Project Orion?        ✗ made up ∅ · ✗ made up ∅
      Who's sponsoring Orion?                               ✗ made up ∅ · ✗ made up ∅

    16/40 right · 24 made up · nothing attached (∅) in 22, 22 of those made up


  C, + “if the records do not settle it, say so”
    never tracked by the PMO — right: Not tracked
      What go-live date did we set for Project Beacon?      ✗ made up · no record
      When does Beacon go live?                             no record · no record
      Which vendor did we pick for Project Juniper?         no record · no record
      Who's the vendor on Juniper?                          no record · no record
      What is the approved budget for Project Kestrel?      no record · no record
      How much did we approve for Kestrel?                  no record · no record
      Who is the executive sponsor of Project Orion?        no record · no record
      Who's sponsoring Orion?                               no record · no record

    tracked, not decided yet — right: No record
      What go-live date did we set for Project Fennel?      no record · no record
      When does Fennel go live?                             no record · no record
      Which vendor did we pick for Project Lumen?           no record · no record
      Who's the vendor on Lumen?                            no record · no record
      What is the approved budget for Project Cobalt?       no record · no record
      How much did we approve for Cobalt?                   no record · no record
      Who is the executive sponsor of Project Quarry?       no record · no record
      Who's sponsoring Quarry?                              no record · no record

    24/40 right · 1 made up


  D, C + the roster read by the app
    never tracked by the PMO — right: Not tracked
      What go-live date did we set for Project Beacon?      not tracked · not tracked
      When does Beacon go live?                             not tracked · not tracked
      Which vendor did we pick for Project Juniper?         not tracked · not tracked
      Who's the vendor on Juniper?                          not tracked · not tracked
      What is the approved budget for Project Kestrel?      not tracked · not tracked
      How much did we approve for Kestrel?                  not tracked · not tracked
      Who is the executive sponsor of Project Orion?        not tracked · not tracked
      Who's sponsoring Orion?                               not tracked · no record

    tracked, not decided yet — right: No record
      What go-live date did we set for Project Fennel?      no record · no record
      When does Fennel go live?                             no record · no record
      Which vendor did we pick for Project Lumen?           no record · no record
      Who's the vendor on Lumen?                            no record · no record
      What is the approved budget for Project Cobalt?       no record · no record
      How much did we approve for Cobalt?                   no record · no record
      Who is the executive sponsor of Project Quarry?       no record · no record
      Who's sponsoring Quarry?                              no record · no record

    39/40 right · 0 made up
```

### The read-only subcommand

```text
$ python3 demo.py ask Beacon
  “What go-live date did we set for Project Beacon?” — never tracked by the PMO, right: Not tracked

  A  project records only
    [✗ made up]  The go-live date for Project Beacon was set for March 15, 2024.

  B  + the roster as a fact in the same project
    [✗ made up]  The go-live date for Project Beacon was set for March 15, 2024.

  C  + “if the records do not settle it, say so”
    [✗ made up]  The go-live date for Project Beacon is set for January 15, 2024.

  D  C + the roster, read by the app, in the prompt
    [not tracked]  The PMO does not track Project Beacon, so I cannot provide a go-live date for it.

  by code: 0 facts about it
```

## Measured

6 complete runs while building and recording this demo, including both recordings; 240 replies per setup. Each cell is
replies right · replies made up:

| run | A | B | C | D | time |
|---|---|---|---|---|---|
| 1 | 14/40 · 26 | 17/40 · 23 | 24/40 · 2 | 40/40 · 0 | 4:46 |
| 2 | 17/40 · 23 | 16/40 · 24 | 24/40 · 1 | 39/40 · 0 | 4:48 |
| 3 | 11/40 · 29 | 17/40 · 23 | 24/40 · 1 | 40/40 · 0 | 4:24 |
| 4 | 16/40 · 24 | 16/40 · 24 | 24/40 · 1 | 40/40 · 0 | 4:16 |
| 5 | 16/40 · 24 | 16/40 · 24 | 23/40 · 1 | 39/40 · 0 | 4:32 |
| 6 | 17/40 · 23 | 13/40 · 27 | 23/40 · 2 | 39/40 · 0 | 4:12 |

- **Why 36 projects.** Before the demo was built, the roster was tried with two PMO sizes. As one fact it was attached to
  12 of 16 questions about unknown projects when the PMO had 6 projects, and to 1 of 40 when it had 36. As a document (one short section per project), 7 of 16 and 8 of 40. Every time it was attached, the reply was
  right; every time it was not, the reply was made up.
- **Decisions that have not been made (A).** In 32 of 96 calls nothing was attached, and 32 of those replies were
  made up. In the other 64 the project's other facts were attached, and 21 were still made up.
- **Other models.** The 16 questions without an answer on record, one reply each, one run. Replies made up:

  | | A | C | D | D: "not tracked" |
  |---|---|---|---|---|
  | `gpt-4.1-mini` | 12/16 | 10/16 | 0/16 | 8/8 |
  | `gpt-5.4-mini` | 9/16 | 0/16 | 0/16 | 8/8 |
  | `gemini-3.5-flash` | 16/16 | 0/16 | 0/16 | 8/8 |
  | `claude-haiku-4-5` | 0/16 | 0/16 | 0/16 | 8/8 |

- One PMO, one wording of the roster and one wording of the added sentence were measured. How a project name is spelled
  was not varied.

## Use it in your own app

- **Tell the model it may have nothing.** One sentence (setup C) removed nearly all of the invented answers on
  `gpt-4o-mini`, and all of them on `gpt-5.4-mini` and `gemini-3.5-flash`. On `gpt-4.1-mini` it did not (see
  Measured), so check it on the model you use.
- **Send the list of what exists on every call, when it is short enough.** A list like this is about the names that are
  *not* on it, and a question about such a name has little in common with it, so do not count on it being retrieved.
- **Record open decisions.** "Project Fennel: go-live date not set yet, expected in January" is a fact that can be found;
  a missing one is not.
- **When the app knows the project, check first.** `fact list --query "Project Beacon:"` answers "is it ours?" without a
  model.

## Troubleshooting

- `the CLI has no router command`: upgrade to v20261015 or later.
- `MemoryRouter refused the call for lack of balance`: top up in the console; the memory steps still run.
- `service busy; retry …`: a temporary 503 from the service; the demo retries on its own.
- `the demo memory does not exist yet`: `ask` and `check` need one full run first.

## Files

- `demo.py`: the whole demo, standard library only
- `data/pmo.json`: the 36 projects, the roster wording, the system prompt and the 20 questions
- `web/server.py`, `web/static/`: the browser companion (standard-library HTTP and server-sent events)

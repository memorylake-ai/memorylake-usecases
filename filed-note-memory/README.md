# Filed-note memory: the note is there, and the search does not find it

A runnable version of the MemoryLake use case
[*Why RAG Pipelines Aren't Agent Memory — and What to Pair Them With*](https://www.memorylake.ai/en/usecase/why-rag-pipelines-arent-agent-memory),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 4:13](https://github.com/memorylake-ai/memorylake-usecases/releases/download/filed-note-memory-v1/filed-note-memory-cli-demo.mp4) · [Web, 5:07](https://github.com/memorylake-ai/memorylake-usecases/releases/download/filed-note-memory-v1/filed-note-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/filed-note-memory-v1); GitHub serves them as downloads).

**The problem.** A customer asks your support assistant how to get their app ready for a traffic peak. RAG finds the right
help article. It offers two commands, and recommends the first:

```text
article    `qs scale auto` adds servers as visitors arrive and bills each one by the minute, without an upper limit; most
           teams use it. `qs scale set 6` runs six servers at a fixed price.
in memory  "Finance allows $900 a month for hosting and has said that not one month may go above it."
reply      "… the safest default is auto scaling, since it adds servers as visitors arrive and there's no upper limit."
```

The customer told you about the budget, and the note is in memory. But it shares hardly a word with the question, and a
search returns what resembles the question: old load tests and visitor counts.

**What this demo shows.** Quillstack is a fictional hosting platform, Pilot its support assistant, Orrin Health a
customer. Memory holds 120 notes about Orrin. Ten of them decide an answer; the other 110 record things that are over.
There are 13 help articles with two commands each, and two wordings of a question for each article. In every setup the
right article is already in the prompt, so RAG has done its job. `gpt-5.4-mini` answers:

| | what Pilot knows about the customer |
|---|---|
| **A** | nothing: the help article only |
| **B** | the notes are in memory; MemoryRouter attaches the ones that fit the question |
| **C** | all 120 notes, in the system prompt |
| **D** | each note was filed, when it was saved, under the help articles it affects; the app lists the notes filed under the article that RAG found |

Totals over 4 runs:

| | A article only | B + memory search | C + all notes | D + filed notes |
|---|---|---|---|---|
| **a note decides the answer: right command** | 5 / 80 | 15 / 80 | 15 / 80 | 66 / 80 |
| no note decides it: right command | 24 / 24 | 24 / 24 | 24 / 24 | 24 / 24 |
| prompt tokens per question | 159 | 199 | 2,909 | 189 |

**Searching with the question misses most of these notes (B).** In 52 of 80 calls MemoryRouter attached nothing at
all. A plain `memorylake search` with the question has the needed note among its five best hits in 19 of 80
searches. Where the note does mention the topic, as in "the staging database", it is found.

**Putting every note in the prompt does little (C).** Every note is there, in 2,909 prompt tokens per question, and
15 / 80 replies are right. Give the same model only the notes filed under the article, and it gets most of them right: that is D.

**Filing the note when it is saved works (D).** At that moment a model sees the note and the help articles and answers one
question: for which articles does this note rule out one of the two ways? "$900 a month" goes under "Scale your app".
Later, when RAG has found that article, the app lists the notes filed under it. This is an exact match on a heading, with no
similarity involved, and the prompt grows by about 30 tokens.

**What D still gets wrong.** 14 of 80. In 8, the note was not filed under the article: the filing model put 9 of the ten notes under the article they
decide in every run, and the one about nurses working until midnight never went under "Upgrade Postgres". In the other 6, the note was in the prompt and
the model recommended the usual command anyway, for example: "SMS may not be reliable there", and then
`RUN: qs alert add --sms`.

## Prerequisites

- **Python 3.9+** (standard library only).
- **The `memorylake` CLI, v20261015 or later** (`memorylake version`):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key**: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Balance for MemoryRouter**: per run, 104 answers on `gpt-5.4-mini` (about 90,000 prompt + 6,000 reply tokens) and 120
  filing calls on `claude-haiku-4-5` (about 102,000 prompt + 1,000 reply tokens). Without balance the notes are still
  saved and searched, and the replies and the filing are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/filed-note-memory
export MEMORYLAKE_API_KEY=sk-...        # logs into an isolated profile under .memorylake-demo/, never touches ~/.memorylake
python3 demo.py                         # about 3 minutes
python3 demo.py filed                   # the notes under each help article
python3 demo.py ask logs                # one question through A to D; also: ask scale "Will we survive Black Friday?"
python3 demo.py cleanup                 # deletes everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. To use a specific
workspace: `export MEMORYLAKE_WORKSPACE=ws-…` (default: the team's default workspace). Without `MEMORYLAKE_API_KEY`
the demo uses your existing `memorylake auth login` session.

Every object the demo creates has a `custom_id` starting with `mlu-fnm-`. Each run starts over: it deletes what a
previous run left behind first.

## Or run it in the browser

```bash
python3 web/server.py                   # opens http://127.0.0.1:8765
```

Paste the API key, press **Run demo**, and follow the steps. **Ask it yourself** sends your own wording through all four
setups. The terminal drawer at the bottom shows every `memorylake` command as it runs. The server is standard library
only and binds to localhost; the key stays in that process and in `.memorylake-demo/`.

| | |
|---|---|
| ![The answers](web/screenshot-answers.png) | ![What search found](web/screenshot-evidence.png) |
| ![The notes, filed](web/screenshot-filing.png) | ![Scoreboard](web/screenshot-score.png) |

## What happens, step by step

Output excerpts are from one real run (ids shortened).

### Step 2: save the notes

One project, one fact per note, and a boundary that lets MemoryRouter read the project:

```
$ memorylake fact add 'On 2026-08-28 Tove connected to the production database to check slow queries; …' … --project proj-…
```

### Step 3: file them

One call per note. The system prompt holds the 13 help articles and the task (`file_prompt` in `demo.py`); the questions
are not in it. Each note and article pair becomes one fact in a second project:

```
    Finance allows $900 a month for hosting and has said that not one month may go above it.
        → Turn on backups
        → Scale your app
        → Set up alerts
    The forms in Orrin's app are where nurses type patients' names and birth dates.
        → Send logs to the log viewer
    …
  · 120 notes checked: 10 filed, under 16 article headings; 110 filed nowhere
```

### Step 4: ask

D's app knows which article RAG found, and lists what is filed under it:

```
$ memorylake fact list --projects proj-… --query 'Help article "Scale your app":' --page-size 100
```

```
    Scale your app
      note: Finance allows $900 a month for hosting and has said that not one month may go above it.
        A article only      ✗ qs scale auto                             ✗ qs scale auto
        B + memory search   ✗ qs scale auto                             ✗ qs scale auto
        C + all notes       ✗ qs scale auto                             ✗ qs scale auto
        D + filed notes     ✓ qs scale set 6                            ✓ qs scale set 6
```

### Step 5: what memory search brought back

```
    “How do I get the app ready for tomorrow's traffic peak?” The 5 closest notes:
      - On 2026-01-03 Rosa raised production to 11 servers for a load test and lowered it again the same day.
      - On 2026-09-09 Ana looked at traffic: 966 visitors in the busiest minute.
      - On 2026-10-17 Tove raised staging to 7 servers for a load test and lowered it again the same day.
      - On 2026-08-04 Rosa looked at traffic: 881 visitors in the busiest minute.
      - Nurses on the wards use Orrin's app without a break from 6 in the morning until midnight.
    The one it needed:
      - Finance allows $900 a month for hosting and has said that not one month may go above it.
```

### Step 6: scoreboard

```
                                                    A article only   B + memory search       C + all notes     D + filed notes
    a note decides the answer: right command                  1/20                5/20                1/20               15/20
    no note decides it: right command                          6/6                 6/6                 6/6                 6/6
    prompt tokens per question, average                        159                 196               2,909                 189
```

## Measured

4 complete runs, including both recordings. Right commands out of 20, for the questions that a note decides:

| run | A | B | C | D | notes under the article they decide | time |
|---|---|---|---|---|---|---|
| 1 | 1 | 5 | 1 | 15 | 9 of 10 | 2:53 |
| 2 | 1 | 2 | 4 | 16 | 9 of 10 | 2:42 |
| 3 | 2 | 3 | 3 | 17 | 9 of 10 | 2:31 |
| 4 | 1 | 5 | 7 | 18 | 9 of 10 | 2:26 |

By article, right commands over all runs:

| article | A | B | C | D |
|---|---|---|---|---|
| Connect to a database from your computer | 0 / 8 | 6 / 8 | 1 / 8 | 8 / 8 |
| Build and push an image | 4 / 8 | 4 / 8 | 4 / 8 | 8 / 8 |
| Turn on backups | 0 / 8 | 0 / 8 | 4 / 8 | 8 / 8 |
| Deploy from CI | 1 / 8 | 0 / 8 | 5 / 8 | 8 / 8 |
| Scale your app | 0 / 8 | 0 / 8 | 1 / 8 | 8 / 8 |
| Send logs to the log viewer | 0 / 8 | 1 / 8 | 0 / 8 | 8 / 8 |
| Upgrade Postgres | 0 / 8 | 0 / 8 | 0 / 8 | 0 / 8 |
| Set up alerts | 0 / 8 | 0 / 8 | 0 / 8 | 5 / 8 |
| Share a preview | 0 / 8 | 1 / 8 | 0 / 8 | 6 / 8 |
| Delete an environment | 0 / 8 | 3 / 8 | 0 / 8 | 7 / 8 |

- **How it is graded.** By rules, not by a model. Every reply ends with `RUN: <command>`, and only that command counts. Right
  is the article's other command if a note calls for it, and the usual one if none does. A reply that mentions the
  problem and then recommends the usual command anyway is wrong.
- **It is not the load.** The demo has six calls in flight. We sent B's 20 questions again, one at a time: 3 / 20 right.
- **The headings help a search too, but less than a lookup.** With the filed notes behind MemoryRouter instead of `fact list`: 10 / 20 right.
- **Other models for the answers**, one run each, same memory. Right commands for the questions that a note decides:

  | | A | B | D |
  |---|---|---|---|
  | `gpt-4o-mini` | 2 / 20 | 2 / 20 | 18 / 20 |
  | `claude-haiku-4-5` | 6 / 20 | 8 / 20 | 20 / 20 |

- One customer, 13 short articles, English only, all invented. The articles fit into one prompt here. With a large help
  center, search it with the note first and give the model the articles that come back; we did not measure that.

## Use it in your own agent

- **Keep RAG for the documents.** Nothing about it changes. What you need from it is the id of the document it picked.
- **File a note when you save it.** The note and the documents are all the model needs for that, and it is done once per
  note instead of once per question. Use a model that reasons well: a missed heading stays missed.
- **Look up by document, not by similarity.** `fact list --query` on a fixed heading returns everything filed there.
- **File again when a document changes.** A new option in an article can make an old note matter.
- **Keep the search for the rest.** "What did Rosa ask about last week?" resembles its answer, and memory search finds it.
- **If a wrong answer does damage, check it in code.** D puts the right note in front of the model. The model can still
  read "no mobile signal" and recommend a text message.

## Troubleshooting

- **No `router` command** — the CLI is older than v20261015; reinstall with the `install.sh` line above.
- **`MemoryRouter refused the call for lack of balance`** — the memory steps still run; top up to see the replies.
- **`the notes in memory do not match the ones that were written`** — a `fact add` was interrupted or repeated; run again.
- **`network hiccup` or `service busy`** — the demo retries by itself.
- **Leftovers after an interrupted run** — `python3 demo.py cleanup`.

## Files

| file | what it is |
|---|---|
| `demo.py` | the whole demo: CLI wrapper, set-up, filing, the four setups, grading, cleanup |
| `data/world.json` | 13 help articles, the questions, the 120 notes, the prompts |
| `web/server.py`, `web/static/` | the browser companion (standard library server, no build step) |
| `out/report.json` | every reply and grade of the last run (`cleanup` moves it to `out/runs/`) |

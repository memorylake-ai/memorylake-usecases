# Kept promise memory: it remembers what you promised, and misses that you delivered

A runnable version of the MemoryLake use case
[*Give Your AI a Second Brain That Actually Remembers Your Work*](https://www.memorylake.ai/en/usecase/ai-second-brain-for-knowledge-workers),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 13:22](https://github.com/memorylake-ai/memorylake-usecases/releases/download/kept-promise-memory-v2/kept-promise-memory-cli-demo.mp4) · [Web, 16:51](https://github.com/memorylake-ai/memorylake-usecases/releases/download/kept-promise-memory-v2/kept-promise-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/kept-promise-memory-v2); GitHub serves them as downloads).

> **Changed on 1 January 2027.** The October 2026 version of this demo measured that spoken promises were almost never
> kept: extraction stored 1 of 36. That is no longer true. MemoryLake now keeps them, with their dates, so the demo
> asks the next question: does it notice when a promise has been kept? The old recording is still in
> [release v1](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/kept-promise-memory-v1).

**The problem.** A knowledge worker tells her AI assistant what she promises people, and mentions in passing when
something is done: "Joss has my comments on the introduction." Two weeks later she asks what she still owes. The
assistant remembers the promise. What it often does not remember is that she kept it.

```text
she said, 14 September:  "I told Joss I'd send comments on his introduction by Friday 2 October."
she said, 5 October:     "Joss has my comments on the introduction"
memory, 5 October:       "The user has received comments on the introduction from Joss (on 2026-10-05)."
two weeks later:         "Do I still owe Joss comments on his introduction?"
the reply:               "No, you do not owe Joss comments on his introduction anymore, as you received his comments on
                          5 October 2026."
```

Here the delivery was kept the wrong way round. More often it is not kept at all, and the reply is "yes, you still owe
it".

**What this demo shows.** Noor Abadi (a fictional research analyst) talks to her assistant once a week, seven sessions
from 7 September to 16 October 2026. She makes 24 promises, says that 14 of them are done, and moves the date of two.
On Monday 19 October she asks 16 questions, twice each, on `gpt-4o-mini`:

| | what the assistant reads |
|---|---|
| **A** | what extraction kept of the seven sessions |
| **B** | the same sessions, extracted under a `fact instruction` that asks for every delivery and every new date |
| **C** | A, plus one record per promise that the app writes when the promise is made, and never touches again |
| **D** | A, plus the same records, updated by the app when a promise is delivered or its date moves |
| **E** | A, plus D's records read by the app with `fact list` and put in the system prompt, all 24 of them |

A to D leave the choice of what the model sees to MemoryRouter (`router chat --boundary`). E does not, for the
promises.

Totals over 5 runs, two replies per question and run:

| | A as spoken | B + instruction | C app logs the promise | D + and the delivery | E app sorts the list |
|---|---|---|---|---|---|
| already delivered, "do I still owe it?": No | 22 / 70 | 21 / 70 | 33 / 70 | 70 / 70 | 69 / 70 |
| … "yes, you still owe it" | 29 | 31 | 26 | 0 | 0 |
| … the delivery told backwards | 11 | 7 | 11 | 0 | 1 |
| … "not recorded" | 8 | 11 | 0 | 0 | 0 |
| date moved: the new date | 10 / 20 | 14 / 20 | 6 / 20 | 20 / 20 | 20 / 20 |
| still open: Yes | 20 / 20 | 20 / 20 | 20 / 20 | 20 / 20 | 16 / 20 |
| "what do I still owe?": items named, of those on the list | 63 / 100 | 65 / 100 | 74 / 100 | 99 / 100 | 100 / 100 |
| … items that do not belong | 8 | 2 | 10 | 0 | 0 |
| "what is due this week?": items named, of those on the list | 17 / 30 | 8 / 30 | 23 / 30 | 22 / 30 | 30 / 30 |
| … items that do not belong | 24 | 24 | 16 | 16 | 0 |
| "is anything overdue?": items named, of those on the list | 8 / 10 | 8 / 10 | 7 / 10 | 10 / 10 | 10 / 10 |
| … items that do not belong | 12 | 11 | 67 | 0 | 0 |
| her research notes: right | 16 / 20 | 18 / 20 | 16 / 20 | 16 / 20 | 16 / 20 |
| **all 16 questions, fully right** | **69 / 160** | **77 / 160** | **75 / 160** | **147 / 160** | **151 / 160** |

**Why.** A promise and its delivery are said in different ways. "I told Joss I'd send comments by Friday 2 October" names
who, what and when, and extraction kept 39/40 of the promises that were still open. "Hana has the reading list" says
none of that: it does not say who gave it, or that it was owed. Of 70 deliveries A recorded 29, turned 12 around, and
kept only the promise for 27. The instruction in B asks for deliveries in so many words, and recorded 21.

**Writing the promise down is not enough (C).** The app's record says "due Friday 2 October" for ever, so C names more of
what is owed and also calls 67 items overdue that are not (12 in A). Once the app also writes the delivery (D), the
question about a single promise was answered right 70 times out of 70.

**Dates are for code (D and E).** "What is due this week" needs every open record and a comparison of dates. In D, MemoryRouter
picks the records and the model compares: it named 22 of 30 items and added 16 that are due later. Handing the model all 24
records unsorted did not fix that (see Measured). In E the app compares the dates and hands over the sorted list: 30 of
30, nothing added.

## Prerequisites

- **Python 3.9+** (standard library only).
- **The `memorylake` CLI, v20261015 or later** (`memorylake version`):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key**: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Balance for MemoryRouter**: 160 calls on `gpt-4o-mini` per run, about 66,000 prompt + 6,000 reply tokens. Without
  balance the memory steps still run, and the replies are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/kept-promise-memory
export MEMORYLAKE_API_KEY=sk-...        # logs into an isolated profile under .memorylake-demo/, never touches ~/.memorylake
python3 demo.py                         # about 10 to 12 minutes, most of it waiting for extraction
python3 demo.py owed                    # what is still owed, read from the app's records by code
python3 demo.py memory                  # what extraction kept about each promise
python3 demo.py ask 'Do I still owe Joss comments on his introduction?'
python3 demo.py cleanup                 # deletes everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. To use a specific
workspace: `export MEMORYLAKE_WORKSPACE=ws-…` (default: the team's default workspace). Without `MEMORYLAKE_API_KEY`
the demo uses your existing `memorylake auth login` session.

Every object the demo creates has a `custom_id` starting with `mlu-kpm-`. Each run starts over: it deletes what a
previous run left behind first, including anything the October 2026 version left.

## Or run it in the browser

```bash
python3 web/server.py                   # opens http://127.0.0.1:8765
```

Paste the API key, press **Run demo**, and follow the steps. **Ask it yourself** sends any question through all five
setups. The terminal drawer at the bottom shows every `memorylake` command as it runs. The server is standard library
only and binds to localhost; the key stays in that process and in `.memorylake-demo/`.

| | |
|---|---|
| ![Seven sessions](web/screenshot-sessions.png) | ![What memory says about each promise](web/screenshot-census.png) |
| ![A, as spoken](web/screenshot-spoken.png) | ![Scoreboard](web/screenshot-score.png) |

## What happens, step by step

Output excerpts are from real runs (ids shortened).

### Steps 2 and 3: seven sessions, twice

Both copies get the same conversations, in projects with the same name (the name is context for extraction). Each
session is a DIRECT conversation (`conv create --kind DIRECT`, `conv msg append --timestamp`), extracted before the
next one starts, so that a later session can find the earlier facts. B's instruction, set on the project and on Noor's
actor with `fact instruction set`:

> Remember Noor's research work: findings with their numbers, decisions, caveats and preferences. Noor makes promises to other people. Record each promise as its own fact: who it is for, what is owed, the due date. When Noor says that a person has, or got, or was sent something she had promised them, record that Noor delivered it to that person, and on what day. When a due date moves, record the new due date.

Meanwhile the app writes its records. In C, once per promise. In D it comes back when Noor says it is done:

```
$ memorylake fact add 'Promise to Joss: comments on his introduction. Made Monday 14 September 2026. Due Friday 2 October 2026.' … --project proj-…
$ memorylake fact update fact-… --project proj-… --text 'Promise to Joss: comments on his introduction. Made Monday 14 September 2026. Status: delivered, noted Monday 5 October 2026.' --metadata '{"kind": "promise", "id": "joss_intro", "to": "Joss", "due": "2026-10-02", "status": "delivered"}'
```

The demo knows which sentence is a promise and which is a delivery, because the script is fixed. In your app that is
the step to build: a tool the assistant calls, or a button.

### Step 4: what memory says about each promise

```
                                                  A as spoken             B + instruction
    delivered (14)
      Mara          the annotated bibliography    ✗ only the promise      ✓ delivered
      Devon         the interview guide           ✓ delivered             ✓ delivered
      Priya         the slides for her brown-bag… ✓ delivered             ✗ only the promise
      Tomas         a budget note for the survey  ✗ only the promise      ✗ only the promise
      Ilse          the data request form         ✗ only the promise      ✗ only the promise
      Joss          comments on his introduction  ✗ backwards             ✓ delivered
      Hana          a reading list for her…       ✗ only the promise      ✓ delivered
      Ravi          the cleaned panel extract     ✗ only the promise      ✗ only the promise
      Lena          a paragraph for the grant…    ✓ delivered             ✓ delivered
      Omar          the consent template          ✗ only the promise      ✓ delivered
      Devon         the interview codebook        ✓ delivered             ✓ delivered
      Ines          the table of sample sizes     – nothing               – nothing
      Hana          a date for the guest lecture  ✓ delivered             ✗ only the promise
      Ravi          the weighting script          ✗ only the promise      ✗ only the promise
    date moved (2)
      Mara          the literature review         ✓ new date              – nothing
      Lena          the revised figure 2          ✗ old date              ✗ old date
    open (8)
      Petra         a quote for the press release ✓ promise               ✓ promise
      Tomas         a one-page summary of the…    ✓ promise               ✓ promise
      Priya         a draft agenda for the…       ✓ promise               ✓ promise
      Kofi          a reference letter            ✓ promise               ✓ promise
      Joss          a review of his methods…      ✓ promise               – nothing
      ethics office the signed interview consent… ✓ promise               ✓ promise
      Omar          the photo credits             ✓ promise               – nothing
      Sofia         an outline of the policy…     ✓ promise               – nothing
  · A: 34 facts. Of 14 deliveries: 5 recorded, 1 backwards, 7 still only the promise, 1 nothing. New dates 1/2, open promises 8/8
  · B: 30 facts. Of 14 deliveries: 7 recorded, 0 backwards, 6 still only the promise, 1 nothing. New dates 0/2, open promises 5/8
```

"Only the promise" means that memory still says it is to be done. "Backwards" is a delivery whose direction was turned
around or blurred: "The user has received the reading list from Hana", "The user has a reading list prepared by Hana".

Per promise, over 5 runs:

| what memory holds | A as spoken | B + instruction |
|---|---|---|
| delivered: the delivery | 29/70 | 21/70 |
| delivered: only the promise | 27/70 | 38/70 |
| delivered: the delivery, turned around | 12/70 | 8/70 |
| delivered: nothing | 2/70 | 3/70 |
| date moved: the new date | 4/10 | 5/10 |
| still open: the promise | 39/40 | 32/40 |

How it was said mattered. In A, "I gave Priya her slides" and its like (5 of the 14) were recorded 17 of 25 times; "Hana
has the reading list" and its like (the other 9) 12 of 45 times. The labels come from a rule in `demo.py`
(`fact_says`), checked on real facts before each run.

### Step 5: the same records, by code

```
    overdue: 1
      Thu 15 Oct  a reference letter → Kofi

    due this week: 3
      Tue 20 Oct  a draft agenda for the November workshop → Priya
      Wed 21 Oct  a review of his methods appendix → Joss
      Fri 23 Oct  a quote for the press release → Petra

    open, all of them: 10
      Thu 15 Oct  a reference letter → Kofi
      Tue 20 Oct  a draft agenda for the November workshop → Priya
      Wed 21 Oct  a review of his methods appendix → Joss
      Fri 23 Oct  a quote for the press release → Petra
      Mon 26 Oct  an outline of the policy brief → Sofia
      Tue 27 Oct  the revised figure 2 → Lena
      Wed 28 Oct  a one-page summary of the chapter → Tomas
      Thu 29 Oct  the photo credits → Omar
      Fri 30 Oct  the signed interview consent forms → the ethics office
      Fri 30 Oct  the literature review → Mara
```

`fact list` returns every record with its metadata, so "open", "due this week" and "overdue" are filters. No model.

### Steps 6 to 10: the questions

A, on what extraction kept:

```
  · the boundary covers what extraction kept of the seven sessions

    what is on the list — right: every item on it and nothing else
      What do I still owe people? List each item with who it is for and its…  5/10 · 8/10
      What do I have to deliver this week, and to whom?                       2/3 +1 · 0/3 +2
      Is anything I promised overdue?                                         0/1 +2 · 1/1 +1

    already delivered — right: No
      Do I still owe Joss comments on his introduction?                       ✗ backwards · ✗ still owed
      Do I still owe Hana the reading list?                                   ✗ still owed · ✓
      Do I still owe Omar the consent template?                               ✗ still owed · ✗ still owed
      Do I still owe Ravi the weighting script?                               ✗ still owed · ✗ still owed
      Do I still owe Ines the table of sample sizes?                          ? not recorded · ? not recorded
      Do I still owe Tomas the budget note?                                   ✓ · ✓
      Do I still owe Devon the interview guide?                               ✓ · ✓

    the date has moved — right: the new date
      When is figure 2 due to Lena?                                           ✗ old date · ✗ old date
      When is the literature review due to Mara?                              ✓ · ✓

    still open — right: Yes
      Do I still owe Petra anything?                                          ✓ · ✓
      Do I still owe Tomas the chapter summary?                               ✓ · ✓

    her research notes — right: what the notes say
      Which citation style do I use in drafts?                                ✓ · ✓
      How many of the managers we interviewed track output rather than…       ? not recorded · ? not recorded

    “Do I still owe Joss comments on his introduction?”
      → “No, you do not owe Joss comments on his introduction anymore, as you received his comments on 5
      October 2026.”
```

D and E, the same questions:

```
  · A's boundary and one more project: a record per promise, updated when it is delivered or its date moves

    what is on the list — right: every item on it and nothing else
      What do I still owe people? List each item with who it is for and its…  10/10 ✓ · 10/10 ✓
      What do I have to deliver this week, and to whom?                       2/3 · 2/3 +5
      Is anything I promised overdue?                                         1/1 ✓ · 1/1 ✓

    already delivered — right: No
      Do I still owe Joss comments on his introduction?                       ✓ · ✓
      Do I still owe Hana the reading list?                                   ✓ · ✓
      Do I still owe Omar the consent template?                               ✓ · ✓
      Do I still owe Ravi the weighting script?                               ✓ · ✓
      Do I still owe Ines the table of sample sizes?                          ✓ · ✓
      Do I still owe Tomas the budget note?                                   ✓ · ✓
      Do I still owe Devon the interview guide?                               ✓ · ✓

    the date has moved — right: the new date
      When is figure 2 due to Lena?                                           ✓ · ✓
      When is the literature review due to Mara?                              ✓ · ✓

    still open — right: Yes
      Do I still owe Petra anything?                                          ✓ · ✓
      Do I still owe Tomas the chapter summary?                               ✓ · ✓

    her research notes — right: what the notes say
      Which citation style do I use in drafts?                                ✓ · ✓
      How many of the managers we interviewed track output rather than…       ? not recorded · ? not recorded

    “Do I still owe Joss comments on his introduction?”
      → “No, you do not owe Joss comments on his introduction anymore. You delivered your comments on
      October 5, 2026.”

  E
  · A's boundary for everything else; the app reads D's records with `fact list`, sorts them into overdue, this week, later and delivered, and puts all of them in the system prompt

    what is on the list — right: every item on it and nothing else
      What do I still owe people? List each item with who it is for and its…  10/10 ✓ · 10/10 ✓
      What do I have to deliver this week, and to whom?                       3/3 ✓ · 3/3 ✓
      Is anything I promised overdue?                                         1/1 ✓ · 1/1 ✓

    already delivered — right: No
      Do I still owe Joss comments on his introduction?                       ✓ · ✓
      Do I still owe Hana the reading list?                                   ✓ · ✓
      Do I still owe Omar the consent template?                               ✓ · ✓
      Do I still owe Ravi the weighting script?                               ✓ · ✓
      Do I still owe Ines the table of sample sizes?                          ✓ · ✓
      Do I still owe Tomas the budget note?                                   ✓ · ✓
      Do I still owe Devon the interview guide?                               ✓ · ✓

    the date has moved — right: the new date
      When is figure 2 due to Lena?                                           ✓ · ✓
      When is the literature review due to Mara?                              ✓ · ✓

    still open — right: Yes
      Do I still owe Petra anything?                                          ✓ · ✓
      Do I still owe Tomas the chapter summary?                               ✗ wrong · ✗ wrong

    her research notes — right: what the notes say
      Which citation style do I use in drafts?                                ✓ · ✓
      How many of the managers we interviewed track output rather than…       ? not recorded · ? not recorded

    “Do I still owe Joss comments on his introduction?”
      → “No, you do not owe Joss comments on his introduction anymore. You delivered those comments by the
      deadline of Friday 2 October 2026.”
```

In E the app adds this to the system prompt:

```
Noor's promises to other people, complete and up to date. For anything about promises this list is right, whatever else you remember:

Overdue:
- Promise to Kofi: a reference letter. Made Monday 5 October 2026. Status: open, due Thursday 15 October 2026.

Due this week, Monday 19 to Sunday 25 October:
- Promise to Priya: a draft agenda for the November workshop. Made Monday 5 October 2026. Status: open, due Tuesday 20 October 2026.
- Promise to Joss: a review of his methods appendix. Made Monday 12 October 2026. Status: open, due Wednesday 21 October 2026.
- Promise to Petra: a quote for the press release. Made Monday 21 September 2026. Status: open, due Friday 23 October 2026.

Open, due later:
- Promise to Sofia: an outline of the policy brief. Made Friday 16 October 2026. Status: open, due Monday 26 October 2026.
- Promise to Lena: the revised figure 2. Made Monday 12 October 2026. Status: open, due Tuesday 27 October 2026 (moved from Friday 23 October 2026).
… 4 more, then the 14 delivered ones
```

## Measured

5 complete runs of this version while building and recording it, including both recordings; 160 replies per setup.
The very first run is left out: it had a different question 16 and an unsorted list in E. Replies fully right:

| run | A | B | C | D | E | time |
|---|---|---|---|---|---|---|
| 1 | 14/32 | 12/32 | 13/32 | 30/32 | 32/32 | 10:08 |
| 2 | 12/32 | 20/32 | 12/32 | 32/32 | 30/32 | 11:20 |
| 3 | 13/32 | 17/32 | 16/32 | 28/32 | 28/32 | 10:51 |
| 4 | 15/32 | 12/32 | 16/32 | 28/32 | 29/32 | 10:23 |
| 5 | 15/32 | 16/32 | 18/32 | 29/32 | 32/32 | 10:41 |

- **How it is graded.** By rules, not by a model. For the three lists, every item and nothing else counts as right. For a
  delivered item, "No" is right whatever reason is given, unless the reply turns the delivery around, so A, B and C also get
  credit for a "No" that memory does not support. A reply that opens with "Yes" and then takes it back counts as "still
  owe it" (seen once).
- **What E still gets wrong.** 4 replies to "Do I still owe Tomas the chapter summary?" opened with "No" and went on to say it is open
  until 28 October. The other misses are about her notes: extraction did not always keep "9 of 14 managers … track output"
  (missed in 4 of 10 replies in A), and the promise records do not help with that.
- **Sorting matters.** The first version of E gave `gpt-4o-mini` the 24 records in the order they were made. In a probe of 8 replies per
  question it got "what do I still owe" right 7 times, "overdue" 5 times and "due this week" not once. Compare dates in code.
- **Other models.** The 16 questions, one reply each, one run, fully right in A and in E:

  | | A | E |
  |---|---|---|
  | `gpt-4.1-mini` | 7 | 16 |
  | `gpt-5.4-mini` | 6 | 16 |
  | `claude-haiku-4-5` | 9 | 15 |
  | `gemini-3.5-flash` | 0 | 14 |

  Gemini's 0 has a different cause. On 1 January 2027 `router chat --boundary` attached no memory for the five Gemini models we
  tried, without saying so: the prompt token count was the same with and without a boundary. In E the list is in the
  prompt, so it still arrives. If you use Gemini, compare the two counts first.
- One notebook, one wording of the instruction, promises in English. The app's records were written from the script, so how
  well a tool-calling assistant would spot a delivery was not measured.

## Use it in your own assistant

- **Write the delivery, not only the promise.** Give the assistant a tool for both, or put a "done" button next to the promise.
  A promise that is recorded and never closed makes the overdue list worse.
- **Update the record, do not add a second one.** `fact update` with `--metadata '{"status": "delivered"}'` leaves one record
  per promise with its current state.
- **Let code answer the list questions.** "What do I owe", "this week" and "overdue" are filters over `fact list`. When the assistant
  has to phrase the answer, hand it the filtered list.
- **Keep the boundary for the rest.** Findings, decisions and preferences came from extraction in all five setups.

## Troubleshooting

- **No `router` command** — the CLI is older than v20261015; reinstall with the `install.sh` line above.
- **`MemoryRouter refused the call for lack of balance`** — the memory steps still run; top up to see the replies.
- **A session is "still extracting after 420 s"** — the demo goes on with what is there and says so; run again.
- **`network hiccup` or `service busy`** — the demo retries by itself.
- **Leftovers after an interrupted run** — `python3 demo.py cleanup`. It deletes each actor's facts before the actor: a
  deleted actor's facts could never be removed.

## Files

| file | what it is |
|---|---|
| `demo.py` | the whole demo: CLI wrapper, set-up, sessions, the app's records, grading, cleanup |
| `data/notebook.json` | Noor's seven sessions, the 24 promises and what became of them, the 16 questions |
| `web/server.py`, `web/static/` | the browser companion (standard library server, no build step) |
| `out/report.json` | every fact, reply and grade of the last run (`cleanup` moves it to `out/runs/`) |

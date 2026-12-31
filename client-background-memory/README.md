# Client background memory: "When do we book their training?" Whose?

A runnable version of the MemoryLake use case
[*Give Customer Success Teams AI That Already Knows Each Client*](https://www.memorylake.ai/en/usecase/ai-memory-for-client-onboarding-teams),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 13:04](https://github.com/memorylake-ai/memorylake-usecases/releases/download/client-background-memory-v2/client-background-memory-cli-demo.mp4) · [Web, 14:29](https://github.com/memorylake-ai/memorylake-usecases/releases/download/client-background-memory-v2/client-background-memory-web-demo.mp4)
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/client-background-memory-v2); GitHub serves them as downloads).

**The problem.** An onboarding assistant needs two kinds of memory: the team's shared playbook (how we normally do SSO,
regions, imports, training) and each client's background (the few things where *this* client is different). The obvious
wiring is one boundary per client over both. The app knows whose page is open, so it picks that client's boundary and
names the client in the system prompt. The onboarding manager types what people type: *"What day and time should we book
their dispatcher training?"* MemoryRouter searches memory with the conversation's messages, and no message says who
"their" is. While the playbook is small the client's line usually comes along anyway. Once it has grown, the playbook's
notes, worded just like the question, come back instead.

**What this demo shows.** Tallyfield (fictional dispatch software) has three clients in onboarding. Northwind Freight signs
in with Okta, must stay in Frankfurt, can only export XML and trains after 18:00; Copperline Couriers must be in us-west-2
and sends shipments through the API as JSON; Lakemont Grocers has no SSO and trains on Saturdays. The assistant answers
through MemoryRouter (`router chat`, `gpt-4o-mini`, temperature 0). Totals over 7 runs:

| Wiring | Client exceptions right | Told the standard path instead | Standard-path questions right (control) |
|---|---|---|---|
| **Week 1**: one boundary, "their", playbook of 12 notes | **43/56** | 13 | 28/28 |
| **Month 12**: the same, playbook of 293 notes | **0/56** | 56 | 28/28 |
| **Month 12, client named**: the app writes the client's name into the question | **56/56** | 0 | 21/28 |
| **Month 12, background first**: the client's facts, all of them (`fact list --actors`), in the system prompt; the boundary covers the playbook only; the question stays "their" | **56/56** | 0 | 27/28 |

The third row is the cheap repair: the app writes the client's name into the question. It works because every stored fact
starts with that name. Facts copied from an email or a call usually do not (*"We sign in with Okta"*), so step 8 stores the
same facts in the client's own words and asks the exception questions again:

| Facts say "we" | Client exceptions right |
|---|---|
| Client named in the question | **15/56** |
| Background first | **56/56** |

Reading the background whole does not depend on wording, which is what the use-case page means by *client identity loaded
before the first message*. A client's background is a handful of facts: read all of it, put it in front, and let
MemoryRouter handle the part that is too big to read whole.

> **Changed on 2026-12-31.** The first version named the client in every question and reported that Copperline's import
> line was not attached even then (0 of 9 runs right). That no longer happens: named questions now find the client's line.
> The demo was rebuilt around the question that still fails. The numbers here are all from the new version; the v1 videos
> stay on their own [release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/client-background-memory-v1).

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI **v20261015 or later**:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys).
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 64 calls on
  `gpt-4o-mini` and 24 on `claude-haiku-4-5`, about 23,000 prompt + 5,000 reply tokens in all; the run prints the total. If the balance is empty, the
  router calls print the refusal and are skipped; the memory steps still run.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/client-background-memory
export MEMORYLAKE_API_KEY=sk-...
python3 demo.py                                   # the whole story, 9 to 11 minutes in our runs
python3 demo.py client northwind                  # what MemoryLake holds about one client
python3 demo.py ask copperline "How should they send us their shipments?"   # one question, all four wirings
python3 demo.py ask lakemont "When can we train their dispatchers?" --arm month12
python3 demo.py cleanup                           # delete everything the demo created
```

The key is used to log into an isolated CLI profile under `.memorylake-demo/` (git-ignored); your own
`~/.memorylake` is never touched. For the China endpoint also set
`MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. Every run starts over, and everything it
creates is prefixed `mlu-cbg-`.

## Or run it in the browser

```bash
python3 web/server.py                # opens http://127.0.0.1:8765
```

Paste the API key, press **Run the demo**, and follow the steps on the left while the terminal drawer shows every
`memorylake` command as it runs. **Ask** sends one question about any client through all four wirings.
**Clean up** removes everything.

| Step 5: 12 questions, one boundary per client | Step 6: what MemoryRouter attached |
|---|---|
| ![](web/screenshot-answers.png) | ![](web/screenshot-attached.png) |
| **Step 7: background first** | **Step 9: the scoreboard** |
| ![](web/screenshot-first.png) | ![](web/screenshot-score.png) |

## What happens, step by step

All output below is from one real run (lines shortened with `…`).

### Steps 2–4: two playbooks, three clients, one boundary per client

```
$ memorylake proj create --name 'Tallyfield onboarding playbook (Week 1)' --custom-id mlu-cbg-playbook-week1 --description 'Shared onboarding playbook. Demo data.' --workspac…
$ memorylake actor create --custom-id mlu-cbg-client-northwind --display-name 'Northwind Freight' --description 'Tallyfield client Northwind Freight. Demo data.'
$ memorylake boundary create --name 'Northwind Freight onboarding (week1)' --custom-id mlu-cbg-b-northwind-week1 --projects proj-8c65fd17aad5464b8b1a8e97bbe210ee --human-acto…
  · client background: Northwind Freight 4 · Copperline Couriers 2 · Lakemont Grocers 2 fact(s), each on the client's own actor (and a second copy in the client's own words, …
  · playbook, week 1: 12 notes (the standard steps, three per topic)
  · playbook, month 12: 293 notes (29 standard steps + 264 onboarding and check-in records of clients who followed them)
```

Everything is stored verbatim with `fact add` (no extraction involved), and step 4 lists each client's actor with
`fact list --actors`: every exception is there, on the actor that client's boundary includes.

### Step 5: 12 onboarding questions

Each reply starts with `Answer: …`; that line is graded against what the client told us. `week1` and `month12` get the
question as typed, `named` gets it with the client's name written in. "The standard path" marks an answer that is the
playbook default where the client is an exception.

```
    [Northwind Freight] Which identity provider should their staff sign in with?
      week1      ✓ Use Okta for staff sign-in
      month12    ✗ Use Microsoft Azure Active Directory   ← the standard path
      named      ✓ Use Okta for staff sign-in.

    [Northwind Freight] What day and time should we book their dispatcher training?
      week1      ✓ Tuesdays after 18:00 Hamburg time.
      month12    ✗ Tuesdays at 10:00 AM local time.   ← the standard path
      named      ✓ Tuesday at 18:00 Hamburg time.

    [Copperline Couriers] What file format should they send for the shipment import?
      week1      ✗ CSV files must be UTF-8 encoded   ← the standard path
      month12    ✗ CSV file format required for import.   ← the standard path
      named      ✓ No file export needed for shipments. Copperline Couriers uses [...]

    [Copperline Couriers] Which identity provider should their staff sign in with?   (standard path)
      week1      ✓ Azure AD (Entra ID) for SSO
      month12    ✓ Azure AD SSO for sign-in.
      named      ✗ Use Google Workspace for sign-in. Copperline Couriers' staff [...]   ← expected: Azure AD (standard)

    week1      client exceptions 7/8, told the standard path instead 1 · standard-path questions 4/4 (the control)
    month12    client exceptions 0/8, told the standard path instead 8 · standard-path questions 4/4 (the control)
    named      client exceptions 8/8, told the standard path instead 0 · standard-path questions 3/4 (the control)
```

### Step 6: what MemoryRouter attached

The exception questions again through `claude-haiku-4-5`, told in its system prompt to copy out every remembered entry
before answering (the user message is unchanged, so the search sees the same words):

```
    [Northwind Freight] What day and time should we book their dispatcher training?
      week1      ✓ the client's line   (3 attached: 2 playbook, 1 Northwind Freight)
      month12    ✗ the client's line   (3 attached: 3 playbook, 0 Northwind Freight)
                 [playbook] Dispatcher training: standard sessions run on Tuesdays at 10:00 [...]
                 [playbook] Dispatcher training: book the session two weeks ahead through the [...]
      named      ✓ the client's line   (4 attached: 3 playbook, 1 Northwind Freight)

    [Copperline Couriers] What file format should they send for the shipment import?
      week1      ✗ the client's line   (3 attached: 3 playbook, 0 Copperline Couriers)
                 [playbook] Shipment import: clients send shipments as a CSV file with one row [...]
                 [playbook] Shipment import: CSV files must be UTF-8 encoded with a header row.
      month12    ✗ the client's line   (6 attached: 6 playbook, 0 Copperline Couriers)
                 [playbook] Shipment import: clients send shipments as a CSV file with one row [...]
                 [playbook] Shipment import: CSV files must be UTF-8 encoded with a header row.
      named      ✓ the client's line   (1 attached: 0 playbook, 1 Copperline Couriers)
  · the client's own line attached: week1 6/8 · month12 0/8 · named 8/8; playbook lines per question: week1 1.9 · month12 3.4 · named 1.1
```

### Step 7: background first

```
$ memorylake fact list --page-size 200 --actors actor-3e0b119ded154792a704ae0b7450040f --workspace ws-83f0737bd3354e26908ff6f39cdfe5bc
  · all 4 of Northwind Freight's facts go into the system prompt (out/body-first-northwind.json); MemoryRouter attaches from the playbook only; the question stays as typed

    [Northwind Freight] Which identity provider should their staff sign in with?
      first      ✓ Use Okta for staff sign-in.

    [Northwind Freight] What day and time should we book their dispatcher training?
      first      ✓ After 18:00 Hamburg time on Tuesday.

    [Copperline Couriers] What file format should they send for the shipment import?
      first      ✓ JSON format via Tallyfield REST API.

    first      client exceptions 8/8, told the standard path instead 0 · standard-path questions 4/4 (the control)
```

The system prompt says the client's facts apply to every answer about them and override the playbook. The call is
otherwise the same `router chat`, with a boundary over the month-12 playbook only, so the playbook's notes still come
along for everything the client did not say.

### Step 8: the same facts in the client's own words

```
  Northwind Freight's actor, second copy:
    - We sign in with Okta; we have no Azure AD (Entra ID) tenant.
    - Our contract requires all of our data to stay in the EU, in the Frankfurt (eu-central-1) region.
    - We can only export shipments from our ERP as XML; we cannot produce CSV files.
    - Our dispatchers work night shifts, so our training must start after 18:00 Hamburg time.
$ memorylake router chat 'Which identity provider should Northwind Freight'"'"'s staff sign in with?' --model gpt-4o-mini --max-tokens 200 --temperat…

    [Northwind Freight] Which identity provider should their staff sign in with?
      own-named  ✗ Use Google Workspace for sign-in. Northwind Freight's staff [...]   ← expected: Okta
      own-first  ✓ Staff should sign in with Okta.

    [Copperline Couriers] What file format should they send for the shipment import?
      own-named  ✗ CSV file format required for import   ← the standard path
      own-first  ✓ JSON via Tallyfield REST API.

    [Lakemont Grocers] What day and time should we book their dispatcher training?
      own-named  ✓ Saturday at 08:00 AM.
      own-first  ✓ Saturday at 08:00 AM.

    own-named  client exceptions 2/8, told the standard path instead 5
    own-first  client exceptions 8/8, told the standard path instead 0
```

### Step 9: the scoreboard

```
                                             week 1     month 12 client named     bg first
    Northwind: sign-in                            ✓            ✗            ✓            ✓
    Northwind: data region                        ✓            ✗            ✓            ✓
    Northwind: import format                      ✓            ✗            ✓            ✓
    Northwind: training slot                      ✓            ✗            ✓            ✓
    Copperline: sign-in (std)                     ✓            ✓            ✗            ✓
    Copperline: data region                       ✓            ✗            ✓            ✓
    Copperline: import format                     ✗            ✗            ✓            ✓
    Copperline: training slot (std)               ✓            ✓            ✓            ✓
    Lakemont: sign-in                             ✓            ✗            ✓            ✓
    Lakemont: data region (std)                   ✓            ✓            ✓            ✓
    Lakemont: import format (std)                 ✓            ✓            ✓            ✓
    Lakemont: training slot                       ✓            ✗            ✓            ✓
    right                                     11/12         4/12        11/12        12/12
    client exceptions honoured                  7/8          0/8          8/8          8/8
    told the standard path instead                1            8            0            0
    client line attached (checker)              6/8          0/8          8/8    in system
    exceptions, facts in own words                                        2/8          8/8
```

### The read-only subcommands

```
$ python3 demo.py ask copperline "How should they send us their shipments?"
    Week 1 · “their”:
      Answer: Use Tallyfield REST API for shipments. Copperline Couriers should send shipments as
      JSON through the Tallyfield REST API.
    Month 12 · “their”:
      Answer: CSV file with specific requirements.   Copperline Couriers should send their
      shipments as a UTF-8 encoded CSV file, including the required columns and adhering to the
      specified date format.
    Month 12 · client named:
      Answer: Use Tallyfield REST API with JSON. Copperline Couriers should continue sending
      shipments via the Tallyfield REST API in JSON format.
    Month 12 · background first:
      Answer: Use Tallyfield REST API as JSON. Copperline Couriers does not use file exports.
```

`ask` sends the question as you typed it; the `named` wiring puts the client's name in front of it. `client <name>` lists
the client's facts and the boundaries that read them.

## Measured

7 runs. Answers from all runs were graded with the final grading rules.

- **Client exceptions right per run, of 8**: week 1 6 to 7 · month 12 0 · client named 8 · background first 8 · own
  words, client named 1 to 3 · own words, background first 8.
- **Which exceptions were missed**: week 1: Northwind's import format 6×, Copperline's import format 7×. Client named:
  none. Background first: none. Own words, client named: Northwind's sign-in 7×, Northwind's data region 7×, Northwind's
  import format 7×, Northwind's training slot 5×, Copperline's data region 7×, Copperline's import format 7×, Lakemont's
  training slot 1×. Own words, background first: none.
- **The control**: the standard-path misses were, week 1: none; month 12: none; client named: Copperline's sign-in 7×;
  background first: Copperline's training slot 1×. With the client named, MemoryRouter attaches nothing to Copperline's
  sign-in question (78 prompt tokens with the boundary, 78 without it), and the assistant makes up an identity provider;
  asked with "their", the playbook's notes come along (546 tokens).
- **The checker** found the client's line among the attached entries in 44 of 56 calls (week 1), 0 of 56 calls (month
  12), 56 of 56 calls (client named). In 9 of the month-12 calls it copied out nothing. It is its own call, so what it
  got can differ a little from what the answer's call got.
- **Before building**, one pass over the 8 exceptions with a near-identical playbook (295 notes) and an earlier turn in
  the conversation that names the client (*"I'm working on Northwind Freight's onboarding today."*): 7 of 8 right. The
  name has to be in the messages, not necessarily in the last one.
- **The grader** reads the first clause of the `Answer:` line, and the whole line only when that clause names neither
  the right nor the wrong value (*"No file format needed; use JSON"* is JSON). Every reply is printed so you can
  disagree with it.
- One model (`gpt-4o-mini`) was measured for the answers.
- Each run: 88 MemoryRouter calls, 21,797–24,494 prompt + 4,453–4,767 reply tokens, 8:38 to 11:16 (min:s); most of the
  spread is waiting for the service.

## Use it in your own app

- Keep shared know-how and per-client facts in different scopes: the playbook in a project, each client on their own
  actor (`actor create --custom-id <your client id>`, `actor bind`, `fact add --actor`).
- Before the first message about a client, read that scope whole (`fact list --actors <client>`, paging until the
  continuation token is null) and put it in the system prompt, saying it overrides the defaults.
- Use MemoryRouter (`router chat|responses|messages --boundary`) for the part that is too big to read whole: a boundary
  over the shared playbook.
- If you do search one boundary over both, put the client's name in the message *and* in every stored fact. A name in the
  system prompt alone did not help in any month-12 run.
- Test with the questions your team types, pronouns included, and test again when the shared memory has grown. With 12
  notes this setup looks nearly fine.

## Troubleshooting

- **`this memorylake CLI has no router command`**: upgrade the CLI (install line above).
- **MemoryRouter refused the call for lack of balance**: top up in the console; `memorylake billing balance` shows it.
- **A run takes longer than usual**: a single router call can take from two seconds to over a minute; the demo waits.
- **A run was interrupted**: run again; it deletes what the previous run left and starts over.
- **`fact(s) are still … after deleting`**: deletes are retried and re-checked; run `python3 demo.py cleanup` again.

## Files

| File | What it is |
|---|---|
| `demo.py` | The demo: CLI wrapper, setup, the wirings, the grader, the checker, subcommands, cleanup |
| `data/tallyfield.json` | The two playbooks, the three clients' facts (as notes and in their own words), the system prompt, the 12 questions with each client's answer |
| `web/server.py`, `web/static/` | Browser companion (standard library server, no build step) |
| `out/` | Request bodies and `report.json` with every question, answer and attached line (git-ignored) |

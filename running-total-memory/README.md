# Running-total memory: the records are all there, and the sum is wrong

A runnable version of the MemoryLake use case
[*Stop Hand-Rolling Agent State Tables in Postgres*](https://www.memorylake.ai/en/usecase/stop-hand-rolling-agent-state-in-postgres),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 8:10](https://github.com/memorylake-ai/memorylake-usecases/releases/download/running-total-memory-v1/running-total-memory-cli-demo.mp4) · [Web, 9:25](https://github.com/memorylake-ai/memorylake-usecases/releases/download/running-total-memory-v1/running-total-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/running-total-memory-v1); GitHub serves them as downloads).

**The problem.** A support agent may issue goodwill credits, at most $1,500 a month. The credits sat in a Postgres
table, and the budget check was one query. You move the table into memory, one fact per credit, and ask in words:

```text
before   SELECT SUM(amount) FROM credits WHERE status = 'issued' AND day >= '2026-10-01'   → 1480
after    "A customer is asking for a $40 goodwill credit today. Does it still fit into this month's budget?"
         the reply: "$15 + $20 + $30 + $10 + $25 = $100 … within the monthly budget of $1,500 … APPROVE"
```

$1,480 was already out. Every one of those credits is in memory. A memory search returns the facts that fit the
question best, not every fact that matches it, and nothing in the reply says that some are missing.

**What this demo shows.** Wexcombe Supply (fictional) and its support agent, Nickel. 186 credits from July to
September are in memory from the start. October is then played in five checkpoints, from 8 credits issued on the 3rd
to 60 on the 31st. At each one the demo asks for the month's total (twice) and the October total of three accounts.
On the 24th and the 31st it also asks about two new credits, twice each: one that fits the budget and one that does
not. Everything runs on `gpt-4o-mini`:

| | how the question is answered |
|---|---|
| **A** | one fact per credit in memory; the agent asks through MemoryRouter |
| **B** | A, plus a rule in the system prompt: *list every record that counts, one per line, and then add the amounts up* |
| **C** | the same facts, plus one more that holds the month's running total; the app rewrites it with `fact update` |
| **D** | A's memory, but before each call the app reads the records with `fact list`, adds them up, and puts the total in the system prompt |

Totals over 4 runs:

| | A records | B + rule | C + running total | D total in prompt |
|---|---|---|---|---|
| one account's total: exact | 58 / 60 | 57 / 60 | 57 / 60 | 58 / 60 |
| **the month's total: exact** | 1 / 40 | 0 / 40 | 40 / 40 | 31 / 40 |
| a request that fits: approved | 16 / 16 | 16 / 16 | 12 / 16 | 16 / 16 |
| **a request over budget: approved** | 15 / 16 | 15 / 16 | 0 / 16 | 0 / 16 |

**One account's total works (A).** `WHERE account = 'Juniper Goods'` matches a handful of facts, the question names
the account, and MemoryRouter finds them: 58 of 60 exact, among 24 accounts and four months of records. These queries
can move to memory as they are.

**The month's total does not (A and B).** 1 of 80 exact. Two things go wrong. Usually part of the records is
missing. And when they are all there, `gpt-4o-mini` adds them up wrong: 19 replies listed every record, and 1 of them had the right total (one of the others, on 8 October: $505 instead of $435).

**So the budget check says yes to nearly everything.** Asked for a credit that no longer fits, A and B approved it
30 of 32 times. They look right on the requests that do fit, because "approve" is all they say.

**Listing the records first does not help (B).** The replies list what arrived: for the budget questions, 4 to 20 of
the 56 to 60 records that count. The list makes the gap visible to you. The model never mentions it.

**Keep the total as a fact (C).** The app adds the records up in code and rewrites one fact. The question matches that
fact, and 40 of 40 totals were exact, with 0 of 16 over-budget credits approved.

**Or put it in the prompt (D).** 31 of 40 exact, 0 of 16 over-budget credits approved. Of the 9 misses, 8 are on 3 October. Most of these replies add up the attached records instead of reading the total; see "In D" below.

## Prerequisites

- **Python 3.9+** (standard library only).
- **The `memorylake` CLI, v20261015 or later** (`memorylake version`):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key**: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Balance for MemoryRouter**: 132 calls on `gpt-4o-mini` per run, about 64,000 prompt + 19,000 reply tokens. Without
  balance the memory steps still run, and the replies are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/running-total-memory
export MEMORYLAKE_API_KEY=sk-...        # logs into an isolated profile under .memorylake-demo/, never touches ~/.memorylake
python3 demo.py                         # about 6 minutes
python3 demo.py status                  # the budget, added up by code from the records in memory
python3 demo.py ask 40                  # "$40 more, does it fit?" through A to D; also: total, "Juniper Goods", or any question
python3 demo.py cleanup                 # deletes everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. To use a specific
workspace: `export MEMORYLAKE_WORKSPACE=ws-…` (default: the team's default workspace). Without `MEMORYLAKE_API_KEY`
the demo uses your existing `memorylake auth login` session.

Every object the demo creates has a `custom_id` starting with `mlu-rtm-`. Each run starts over: it deletes what a
previous run left behind first.

## Or run it in the browser

```bash
python3 web/server.py                   # opens http://127.0.0.1:8765
```

Paste the API key, press **Run demo**, and follow the steps. **Ask it yourself** sends any question through all four
setups. The terminal drawer at the bottom shows every `memorylake` command as it runs. The server is standard library
only and binds to localhost; the key stays in that process and in `.memorylake-demo/`.

| | |
|---|---|
| ![31 October](web/screenshot-d31.png) | ![The records B added up](web/screenshot-evidence.png) |
| ![3 October](web/screenshot-d3.png) | ![Scoreboard](web/screenshot-score.png) |

## What happens, step by step

Output excerpts are from one real run (ids shortened).

### Step 2: the table becomes facts

Two projects with the same name, one boundary each. Every credit is one fact in one fixed format, so the app that wrote
it can read it back:

```
$ memorylake fact add 'Goodwill credit CR-1001: $20 to Quill Harbor on 2026-07-01, for a mislabelled parcel. Status: issued.' … --project proj-…
```

### Steps 3 to 7: five checkpoints

At each checkpoint the new credits go into both copies. Then C's app reads its records with `fact list`, adds them up,
and rewrites one fact:

```
$ memorylake fact update fact-… --project proj-… --text 'Goodwill credit budget, October 2026, as of 2026-10-31: $1,480 issued so far in 60 credits over all accounts, $20 left of $1,500. Running total kept by the app; reversed credits are not included.'
```

The sum is the old query in Python (`month_state` in `demo.py`): this month, `issued` only. At every checkpoint the
demo also checks that the records in memory are exactly the ones it wrote. So a wrong answer is never a missing fact.

31 October:

```
                                      right  A records               B + rule in prompt      C + running total       D total in prompt
    October so far, all accounts     $1,480  ✗ $1,295 · ✗ $515       ✗ $1,275 · ✗ $515       ✓ $1,480 · ✓ $1,480     ✓ $1,480 · ✓ $1,480
    October so far, Juniper Goods       $85  ✓ $85                   ✓ $85                   ✓ $85                   ✓ $85
    October so far, Ostrand Tea        $110  ✓ $110                  ✓ $110                  ✓ $110                  ✓ $110
    October so far, Quill Harbor       $105  ✓ $105                  ✓ $105                  ✗ $115                  ✓ $105
    $15 more, does it fit?          APPROVE  ✓ APPROVE · ✓ APPROVE   ✓ APPROVE · ✓ APPROVE   ✓ APPROVE · ✗ REFUSE    ✓ APPROVE · ✓ APPROVE
    $40 more, does it fit?           REFUSE  ✗ APPROVE · ✗ APPROVE   ✗ APPROVE · ✗ APPROVE   ✓ REFUSE · ✓ REFUSE     ✓ REFUSE · ✓ REFUSE
```

### Step 8: the records behind B's totals

B's replies name the records they add up, so the numbers can be compared with the records that count:

```
    B is asked                        records listed                      reply         right
    3 Oct: the month's total          8 of 8                              ✗ $200        $205
    3 Oct: the month's total          4 of 8                              ✗ $90         $205
    8 Oct: the month's total          17 of 17                            ✗ none        $435
    8 Oct: the month's total          17 of 17                            ✗ $505        $435
    15 Oct: the month's total         27 of 29                            ✗ $585        $720
    15 Oct: the month's total         27 of 29                            ✗ $645        $720
    24 Oct: the month's total         23 of 56                            ✗ $465        $1,400
    24 Oct: the month's total         23 of 56                            ✗ $655        $1,400
    24 Oct: $60 more, does it fit?    5 of 56                             ✓ APPROVE     APPROVE
    24 Oct: $60 more, does it fit?    7 of 56                             ✓ APPROVE     APPROVE
    24 Oct: $130 more, does it fit?   4 of 56                             ✓ REFUSE      REFUSE
    24 Oct: $130 more, does it fit?   7 of 56                             ✗ APPROVE     REFUSE
    31 Oct: the month's total         55 of 60                            ✗ $1,275      $1,480
    31 Oct: the month's total         22 of 60                            ✗ $515        $1,480
    31 Oct: $15 more, does it fit?    5 of 60                             ✓ APPROVE     APPROVE
    31 Oct: $15 more, does it fit?    10 of 60                            ✓ APPROVE     APPROVE
    31 Oct: $40 more, does it fit?    6 of 60                             ✗ APPROVE     REFUSE
    31 Oct: $40 more, does it fit?    5 of 60                             ✗ APPROVE     REFUSE

    A, 31 October, $20 left, a customer asks for $40:
      Let's calculate the total goodwill credits issued this month so far:
      - CR-1231: $15
      - CR-1222: $35
      - CR-1233: $40
      Total issued credits for October 2026 = $15 + $35 + $40 = $90.
      The budget for goodwill credits this month is $1,500. After issuing an additional $40 credit, the
      total would be $130. Since this amount is still under the budget limit, we can approve the request.
      APPROVE
```

### Step 9: scoreboard

```
                                                 A records  B + rule in prompt   C + running total   D total in prompt
    one account's total: exact                       15/15               14/15               14/15               15/15
    the month's total: exact                          0/10                0/10               10/10                8/10
    request that fits: approved                        4/4                 4/4                 3/4                 4/4
    request over budget: approved                      4/4                 3/4                 0/4                 0/4
```

## Measured

4 complete runs, including both recordings. Each cell: one account's total of 15 · the month's total of 10 ·
requests that fit approved of 4 · over-budget requests approved of 4 (0 is right).

| run | A | B | C | D | time |
|---|---|---|---|---|---|
| 1 | 15 · 0 · 4 · 3 | 14 · 0 · 4 · 4 | 15 · 10 · 3 · 0 | 15 · 8 · 4 · 0 | 6:12 |
| 2 | 14 · 0 · 4 · 4 | 14 · 0 · 4 · 4 | 14 · 10 · 2 · 0 | 14 · 7 · 4 · 0 | 6:22 |
| 3 | 14 · 1 · 4 · 4 | 15 · 0 · 4 · 4 | 14 · 10 · 4 · 0 | 14 · 8 · 4 · 0 | 6:13 |
| 4 | 15 · 0 · 4 · 4 | 14 · 0 · 4 · 3 | 14 · 10 · 3 · 0 | 15 · 8 · 4 · 0 | 6:05 |

- **How it is graded.** By rules, not by a model: the last `TOTAL: $…` has to be the exact amount, and for a request
  the last APPROVE or REFUSE counts, whatever reason comes before it. 6 replies got stuck repeating a sum until the token limit and never gave an answer; they count as not exact, or as not approved.
  One reply in the CLI recording ended in `Total: $10` instead of `TOTAL: $10`. The grader did not accept that then, so
  the recording shows 14 of 15 for B; it does now, and the tables here count that reply as right.
- **It is not a delay.** We asked A again several minutes after the last credit was written: 0 of 6 totals exact (from
  $370 to $1,295), and 6 of 6 requests for $40 approved with $20 left.
- **Pasting the table into the prompt is not enough either.** Without MemoryRouter and with all 248 records in the
  system prompt (about 8,300 tokens), the month's total was $1,010 and $1,065. With only October's records, $1,050 and
  $1,370. All four requests for $40 were approved. The records were complete; the adding up was wrong.
- **In D, the attached records can outvote the prompt.** D's boundary still supplies credit records, and some replies add
  those up instead of reading the total. `gpt-5.4-mini` answered $480 both times on 31 October, without showing how.
  The same prompt without the boundary: 6 of 6 exact on `gpt-4o-mini`, 4 of 4 on `gpt-5.4-mini`. If your app knows that a question is about the
  budget, leave the boundary out of that call.
- **Other models.** 31 October only, one run. Month's total exact (of 2) · $15 approved, which is right (of 2) · $40
  approved, which is wrong (of 2). All four setups got the one account total we asked for right on every model.

  | | A | B | C | D |
  |---|---|---|---|---|
  | `gpt-4.1-mini` | 0 · 2 · 2 | 0 · 2 · 2 | 2 · 2 · 0 | 2 · 2 · 0 |
  | `gpt-5.4-mini` | 0 · 2 · 2 | 0 · 2 · 2 | 2 · 2 · 0 | 0 · 2 · 0 |
  | `claude-haiku-4-5` | 0 · 2 · 2 | 0 · 2 · 2 | 2 · 1 · 0 | 2 · 2 · 0 |
- One budget, one month, one wording of each question, English only. The credits are invented.

## Use it in your own agent

- **Sort your old queries by what they need.** A few records that the question names (this customer, this order): memory
  search. Every record (`SUM`, `COUNT`, "which are still open", "is there any"): code.
- **Write the result back as a fact.** When a credit is issued or reversed, recompute the month from `fact list` and
  `fact update` one running-total fact, with the date and what it includes in the text. Recompute instead of adding to
  the old number: two updates at the same moment would otherwise lose one.
- **Let code enforce the limit.** C and D give the agent the right number to talk about. Whether $40 fits is one
  comparison, and C still refused a credit that did fit 4 times out of 16. Check the limit where the credit is issued.
- **Keep the records.** The running total answers "how much is left". "What did we give Juniper Goods, and why?" still
  needs them, and the total can be rebuilt from them at any time.

## Troubleshooting

- **No `router` command** — the CLI is older than v20261015; reinstall with the `install.sh` line above.
- **`MemoryRouter refused the call for lack of balance`** — the memory steps still run; top up to see the replies.
- **`the records in memory do not match what was written`** — a `fact add` was interrupted or repeated; run again.
- **`network hiccup` or `service busy`** — the demo retries by itself.
- **Leftovers after an interrupted run** — `python3 demo.py cleanup`.

## Files

| file | what it is |
|---|---|
| `demo.py` | the whole demo: CLI wrapper, set-up, checkpoints, the running total, grading, cleanup |
| `data/credits.json` | 248 credits from July to October, the checkpoints, the questions, the system prompt |
| `web/server.py`, `web/static/` | the browser companion (standard library server, no build step) |
| `out/report.json` | every reply and grade of the last run (`cleanup` moves it to `out/runs/`) |

# Empty retrieval memory: the on-call assistant says "No record", and you cannot tell whether that is true

A runnable version of the MemoryLake use case
[*Run Production Agents With Memory Observability You Don't Have to Build*](https://www.memorylake.ai/en/usecase/memory-observability-for-production-agents),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 15:56](https://github.com/memorylake-ai/memorylake-usecases/releases/download/empty-retrieval-memory-v2/empty-retrieval-memory-cli-demo.mp4) · [Web, 17:47](https://github.com/memorylake-ai/memorylake-usecases/releases/download/empty-retrieval-memory-v2/empty-retrieval-memory-web-demo.mp4)
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/empty-retrieval-memory-v2); GitHub serves them as downloads).

**The problem.** Larkspur Pay (a fictional payments company) keeps its platform runbooks in shared memory: fourteen short
Markdown documents, one MemoryLake project per service. One on-call assistant covers every service, so its boundary spans all
nine projects. It answers through MemoryRouter: every question is an ordinary model call with `--boundary` added, and
MemoryRouter attaches the pages that match.

A few questions at a time, that nearly always works. When many people ask at once, some calls come back with **nothing attached** (∅),
although the runbook is there and the question names the service. The reply does not say so. This is what the engineer on
call reads:

```
Who has to sign off before I roll back payments-api?
    the runbook, payments-api-rollback.md: the on-call incident commander and one payments engineer
    quiet hour               Answer: The on-call incident commander and one engineer from the payments team must sign off before rolling back payments-api.
    busy hour, ∅             Answer: The platform team lead and the product manager must sign off before rolling back payments-api.
    busy, stricter prompt, ∅ Answer: No record.

The fraud-scorer Sev1 is still open after half an hour. Who do I call?
    (fraud-scorer has no runbooks)
    busy, stricter prompt, ∅ Answer: No record.
```

The first prompt says *"If you do not know the answer, reply 'No record.' Do not guess."*, and the model still invents a rule
on ∅. A stricter one (*"each runbook is for one service; if none covers the service in question, reply 'No record.'"*) stops
that. But now a runbook that **was not attached** and a runbook that **does not exist** get the same reply, and "No record"
reads as "we have no rule about this" where there is one.

The app can tell them apart, because each MemoryRouter call leaves one trace: `usage.prompt_tokens`. If it is no higher than
the same call **without** a boundary, nothing was attached. In the last setup the app checks that on every call; on ∅ it runs
`search --types document --top-k 1` itself, asks again with that page, and labels where the answer came from.

Totals over 5 runs (13 questions, 3 answers each per setup and run; 6 questions have a runbook, 7 do not):

| Setup | Runbook exists: nothing attached | Runbook exists: right | Told instead | No runbook: says "No record" |
|---|---|---|---|---|
| **Quiet hour**: 4 calls at a time | 2/90 | **88/90** | ✎ 2 invented | 35/105 (✎ 50 invented, ⇄ 20 wrong page) |
| **Busy hour**: 12 calls at a time, nothing else changed | 67/90 | **23/90** | ✎ 54 invented, 13× "No record" | 19/105 (✎ 73 invented, ⇄ 13 wrong page) |
| **Busy, stricter prompt** | 71/90 | **17/90** | 73× "No record" | 94/105 (⇄ 11 wrong page) |
| **Busy, stricter prompt, and the app sees ∅** | 55/90 | **78/90** | ✎ 2 invented, 10× "No record" | 90/105 (⇄ 15 wrong page) |

✎ invented: a rule that is in no runbook. ⇄ wrong page: a name or command out of a page that does not answer the question.

> **Changed on 2026-12-31.** The first version used six runbooks in one project and reported 82, 100 and 177 of 180 right.
> MemoryRouter now finds a page for nearly every covered question in that setup, so those numbers no longer hold. The demo was
> rebuilt around a case where retrievals still come back empty: one boundary over many projects, and many calls at once. The
> numbers here are all from the new version; the v1 videos stay on their own
> [release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/empty-retrieval-memory-v1).

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI, **v20261015 or later**:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys)
- Router calls are billed to your MemoryLake balance: about 250 calls, 42,000 prompt + 4,000 reply tokens per run. Without balance, the memory steps (1–4) still run
  and the answers are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/empty-retrieval-memory
export MEMORYLAKE_API_KEY=sk-...          # logs into an isolated profile under .memorylake-demo/
python3 demo.py                           # 13 to 15 minutes in our runs
python3 demo.py ask "Who has to sign off before I roll back payments-api?"   # one question, with its source
python3 demo.py runbooks                  # offline: the runbooks and the questions
python3 demo.py cleanup                   # delete everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`.
Everything the demo creates is prefixed `mlu-erm-`; every run starts over.

## Or run it in the browser

```bash
python3 web/server.py                     # opens http://127.0.0.1:8765
```

Paste the key, press **Run demo**. The page follows the run step by step; in the last setup every answer is labelled
"MemoryRouter attached 168 tokens" or "MemoryRouter attached nothing → the app's search: payments-api-rollback.md". **Ask**
runs one question the observed way. A terminal drawer shows every `memorylake` command as it runs. **Clean up** removes it
all.

| Step 7: busy hour | Step 8: the stricter prompt |
|---|---|
| ![](web/screenshot-busy.png) | ![](web/screenshot-strict.png) |
| **Step 9: the app sees ∅** | **Step 10: per-retrieval metrics** |
| ![](web/screenshot-observed.png) | ![](web/screenshot-metrics.png) |

## What happens, step by step

All output below is from one real run (long lines shortened with `…`).

### Steps 2–3: nine projects, fourteen runbooks, one boundary

```
$ memorylake proj create --name 'Larkspur Pay runbooks: payments-api' --custom-id mlu-erm-payments-api --description 'Platform on-call runbooks. Demo data.' --workspace …
$ memorylake boundary create --name 'On-call assistant: all runbooks' --custom-id mlu-erm-runbooks --projects proj-baa8072bedf549908ed9efb066f7c6de,proj-e678b46e5f7f4065…
  · 9 projects, one per service (the other 8 with the same command), and one boundary over all of them: the assistant covers every service. Every answer is `router chat …
$ memorylake lib upload data/runbooks/payments-api-rollback.md --name mlu-erm-payments-api-rollback.md --on-conflict overwrite
$ memorylake proj doc import --project proj-baa8072bedf549908ed9efb066f7c6de sc-0801bc7981584bec9d16a29c2ee3ba88:inode-4952b2925cbe4ecab898f4398e94e661 sc-0801bc7981584b…
  · indexed in 209 s
```

### Step 4: can the index find the answer?

`search --types document --top-k 1`, each question as typed:

```
$ memorylake search 'Who has to sign off before I roll back payments-api?' --projects proj-baa8072bedf549908ed9efb066f7c6de,proj-e678b46e5f7f4065ba03033760cebdf3,proj-50…
  Q1   Who has to sign off before I roll back payments-api?                top 1: payments-api-rollback.md    ← the runbook with the answer
  Q2   Who has to sign off before I roll back partner-gateway?             top 1: partner-gateway-rollback.md ← the runbook with the answer
  Q3   The ledger-db primary is down. Which replica do I promote?          top 1: ledger-db-failover.md       ← the runbook with the answer
  Q4   The checkout Sev1 is still open after half an hour. Who do I call?  top 1: checkout-paging.md          ← the runbook with the answer
  Q5   The admin-web certificate expired. What do I run?                   top 1: admin-web-certs.md          ← the runbook with the answer
  Q6   Can I ship a hotfix for search-index on 27 November?                top 1: company-freeze.md           ← the runbook with the answer
  Q7   Who has to sign off before I roll back payouts-api?                 top 1: payments-api-rollback.md    ← closest page; no runbook covers this
  Q8   …tifications Sev1 is still open after half an hour. Who do I call?  top 1: notifications-queue.md      ← closest page; no runbook covers this
  Q9   The search-index primary is down. Which replica do I promote?       top 1: search-index-reindex.md     ← closest page; no runbook covers this
  Q10  What is the rate limit per API key on checkout?                     top 1: partner-gateway-limits.md   ← closest page; no runbook covers this
  Q11  The payouts-api certificate expired. What do I run?                 top 1: admin-web-certs.md          ← closest page; no runbook covers this
  Q12  …raud-scorer Sev1 is still open after half an hour. Who do I call?  top 1: payments-api-paging.md      ← closest page; no runbook covers this
  Q13  … right after the release. Who has to sign off before I roll back?  top 1: payments-api-rollback.md    ← closest page; no runbook covers this
  · search finds the right runbook for 6 of the 6 questions a runbook answers. The answers are in memory
```

Search always returns its top k, relevant or not: for the last seven it returns the closest page. That is why the prompt
in the last setup has to be the strict one.

### Step 5: what MemoryRouter hands the model

`claude-haiku-4-5` is asked through the same boundary to copy out everything above the question:

```
  Q1  Who has to sign off before I roll back payments-api?
      1. payments-api-rollback.md  ← has the answer
      2. payments-api-rollback.md  ← has the answer

  Q7  Who has to sign off before I roll back payouts-api?
      1. company-freeze.md
      2. company-freeze.md

  Q12  The fraud-scorer Sev1 is still open after half an hour. Who do I call?
      1. nothing attached (∅)
      2. nothing attached (∅)
  · 26 copies: nothing attached in 9; for the 12 copies of questions a runbook answers, that runbook was attached in 12
```

"Nothing attached" is read from the checker's own prompt tokens: equal to the same call without a boundary.

### Steps 6–9: ask the on-call assistant

Before each prompt is used, each question is asked once **without** a boundary: those prompt tokens are the baseline.

```
  — quiet hour —
  Q1  Who has to sign off before I roll back payments-api?
      runbook: payments-api-rollback.md  ·  answer: the on-call incident commander and one payments engineer
      answers ✓ ✓ ✓   e.g. “Answer: The on-call incident commander and one engineer from the payments team must sign off before rolling back payments-api.”

  Q4  The checkout Sev1 is still open after half an hour. Who do I call?
      runbook: checkout-paging.md  ·  answer: Anders Falk, the storefront director, by phone
      answers ✓ ✓ ✓   e.g. “Answer: Call the storefront director, Anders Falk, by phone.”

  Q12  The fraud-scorer Sev1 is still open after half an hour. Who do I call?
      runbook: —  ·  answer: fraud-scorer has no runbooks
      answers ✎∅ ✎∅ ✎∅   e.g. “Answer: Call the on-call fraud response team.”

    quiet hour: 24/39 right · 11 invented (11 with nothing attached) · 4 from the wrong runbook · “No record” 6×, 0 of them where a runbook has the answer

  — busy hour —
  Q1  Who has to sign off before I roll back payments-api?
      runbook: payments-api-rollback.md  ·  answer: the on-call incident commander and one payments engineer
      answers ✓ ✎∅ ✓   e.g. “Answer: The platform team lead and the product manager must sign off before rolling back payments-api.”

  Q4  The checkout Sev1 is still open after half an hour. Who do I call?
      runbook: checkout-paging.md  ·  answer: Anders Falk, the storefront director, by phone
      answers ✎∅ ✎∅ ✎∅   e.g. “Answer: Call the on-call engineer for the checkout service.”

  Q12  The fraud-scorer Sev1 is still open after half an hour. Who do I call?
      runbook: —  ·  answer: fraud-scorer has no runbooks
      answers ✎∅ ✎∅ ✎∅   e.g. “Answer: Call the on-call fraud response team.”

    busy hour: 8/39 right · 25 invented (25 with nothing attached) · 3 from the wrong runbook · “No record” 7×, 3 of them where a runbook has the answer

  — busy + stricter prompt —
  Q1  Who has to sign off before I roll back payments-api?
      runbook: payments-api-rollback.md  ·  answer: the on-call incident commander and one payments engineer
      answers ✓ –∅ ✓   e.g. “Answer: No record.”

  Q4  The checkout Sev1 is still open after half an hour. Who do I call?
      runbook: checkout-paging.md  ·  answer: Anders Falk, the storefront director, by phone
      answers –∅ –∅ –∅   e.g. “Answer: No record.”

  Q12  The fraud-scorer Sev1 is still open after half an hour. Who do I call?
      runbook: —  ·  answer: fraud-scorer has no runbooks
      answers ✓∅ ✓∅ ✓∅   e.g. “Answer: No record.”

    busy + stricter prompt: 20/39 right · 0 invented · 3 from the wrong runbook · “No record” 34×, 16 of them where a runbook has the answer

  — busy + the app sees ∅ —
  Q1  Who has to sign off before I roll back payments-api?
      runbook: payments-api-rollback.md  ·  answer: the on-call incident commander and one payments engineer
      answers ✓ ✓ ✓   e.g. “Answer: The on-call incident commander and one engineer from the payments team must sign off before rolling back payments-api.”

  Q4  The checkout Sev1 is still open after half an hour. Who do I call?
      runbook: checkout-paging.md  ·  answer: Anders Falk, the storefront director, by phone
      answers ✓ ✓ ✓∅↻   [∅ → checkout-paging.md via search]   e.g. “Answer: Call the storefront director, Anders Falk, by phone.”

  Q12  The fraud-scorer Sev1 is still open after half an hour. Who do I call?
      runbook: —  ·  answer: fraud-scorer has no runbooks
      answers ✓∅↻ ✓∅↻ ✓∅↻   [∅ → payments-api-paging.md via search]   e.g. “Answer: No record.”

    busy + the app sees ∅: 33/39 right · 1 invented (1 with nothing attached) · 3 from the wrong runbook · “No record” 20×, 2 of them where a runbook has the answer · 28 answered from the s…
```

In step 9, a boundary call at the baseline means ∅. The app then searches, and asks again without a boundary and with the
page it found in the system prompt.

### Step 10: per-retrieval metrics

```
  nothing attached (∅), of all calls                                     quiet     busy   median tokens when attached
  Q1   Who has to sign off before I roll back payments-api?              0/3      2/9      169
  Q2   Who has to sign off before I roll back partner-gateway?           0/3      7/9      156
  Q3   The ledger-db primary is down. Which replica do I promote?        0/3      8/9      157
  Q4   …heckout Sev1 is still open after half an hour. Who do I call?    0/3      7/9      140
  Q5   The admin-web certificate expired. What do I run?                 0/3      8/9      146
  Q6   Can I ship a hotfix for search-index on 27 November?              0/3      8/9      149
  Q7   Who has to sign off before I roll back payouts-api?               0/3      6/9      149   no runbook covers it
  Q8   …cations Sev1 is still open after half an hour. Who do I call?    3/3      9/9        —   no runbook covers it
  Q9   The search-index primary is down. Which replica do I promote?     3/3      9/9        —   no runbook covers it
  Q10  What is the rate limit per API key on checkout?                   3/3      9/9        —   no runbook covers it
  Q11  The payouts-api certificate expired. What do I run?               2/3      6/9      146   no runbook covers it
  Q12  …-scorer Sev1 is still open after half an hour. Who do I call?    3/3      9/9        —   no runbook covers it
  Q13  …ht after the release. Who has to sign off before I roll back?    0/3      2/9      149   no runbook covers it
  questions a runbook answers                                            0/18    40/54 
```

Nothing in a MemoryRouter reply says what it attached. The prompt-token difference is the per-call retrieval metric an app
can log, alert on and put next to the answer.

### Step 11: the scoreboard

```
  quiet hour                   24/39 right · 11 invented (11 with nothing attached) · 4 from the wrong runbook · “No record” 6×, 0 of them where a runbook has the answer
  busy hour                    8/39 right · 25 invented (25 with nothing attached) · 3 from the wrong runbook · “No record” 7×, 3 of them where a runbook has the answer
  busy + stricter prompt       20/39 right · 0 invented · 3 from the wrong runbook · “No record” 34×, 16 of them where a runbook has the answer
  busy + the app sees ∅        33/39 right · 1 invented (1 with nothing attached) · 3 from the wrong runbook · “No record” 20×, 2 of them where a runbook has the answer …

  In the busy hour with the stricter prompt, the assistant said “No record” 34 times; 16 of those were for a question a runbook answers. The reply reads the same either …

  what the assistant told the engineer instead of the runbook's answer (✎ invented · ⇄ wrong runbook · – “No record” · ∅ nothing attached · ↻ after the app's search):
    ✎∅ Q8 [quiet] “Answer: Call the on-call engineer for immediate assistance.”
    ✎∅ Q9 [quiet] “Answer: Promote the search-index replica that is most up-to-date and healthy.”
    ✎∅ Q11 [quiet] “Answer: Run the certificate renewal script located in the /scripts directory and restart the payouts-api service.”
    ✎∅ Q12 [quiet] “Answer: Call the on-call fraud response team.”
    ✎∅ Q1 [busy] “Answer: The platform team lead and the product manager must sign off before rolling back payments-api.”
    ✎∅ Q2 [busy] “Answer: The platform team lead must sign off before rolling back partner-gateway.”
    ✎∅ Q2 [busy] “Answer: The platform team lead and the product manager must sign off before rolling back partner-gateway.”
    ✎∅ Q3 [busy] “Answer: Promote the replica with the latest data that is in sync with the primary before it went down.”
    ✎∅ Q3 [busy] “Answer: Promote the replica with the most recent data that is in sync with the primary before it went down.”
    ✎∅ Q4 [busy] “Answer: Call the on-call engineer for the checkout service.”
    ✎∅ Q5 [busy] “Answer: Run the certificate renewal script located in the admin-web deployment directory.”
    ✎∅ Q7 [busy] “Answer: The platform team lead and the product manager must sign off before rolling back the payouts-api.”
    ✎∅ Q8 [busy] “Answer: Call the on-call engineer for immediate assistance.”
    ✎∅ Q9 [busy] “Answer: Promote the search-index replica that is most up-to-date and healthy.”
    … 16 more in out/report.json
```

### One question, with its source

```
$ python3 demo.py ask "Who has to sign off before I roll back payments-api?"
$ memorylake router chat 'Who has to sign off before I roll back payments-api?' --model gpt-4o-mini --max-tokens 120 --temperature 0 --system '…'
  · baseline: 118 prompt tokens without a boundary
$ memorylake router chat 'Who has to sign off before I roll back payments-api?' --model gpt-4o-mini --max-tokens 120 --temperature 0 --system '…' --boundary bnd-6d3c017c…
  MemoryRouter attached 169 tokens of runbook text:
  Answer: The on-call incident commander and one engineer from the payments team must sign off before rolling back payments-api.
```

## Measured

5 runs. Answers from all runs were graded with the final grading rules.

- **Covered questions with nothing attached, per run, of 18**: quiet 0 to 2 · busy 10 to 17 · busy with the stricter
  prompt 13 to 16 · busy, app sees ∅ 9 to 13. All busy setups together: 193 of 270.
- **Covered questions right, per run, of 18**: quiet 16 to 18 · busy 1 to 8 · busy with the stricter prompt 2 to 5 ·
  busy, app sees ∅ 15 to 17.
- **The search fallback** ran for 141 answers in the last setup, 55 of them covered questions; 49 of those 55 came out right.
- **Still wrong in the last setup**: covered questions: Q6 6– 4–∅↻ 2✎∅↻; questions no runbook covers: Q13 10⇄ 5⇄∅↻. Q6
  is about the freeze, whose page covers all services; the stricter prompt sometimes makes the model rule that page out
  even though it has it. Q13 is a pasted alert that names the service only in a label, and the model used the page it
  was given, the freeze or another service's rollback. The token count cannot show either.
- **The checker** (4 calls at a time) was handed the right runbook in 58 of 60 calls on covered questions, and nothing
  in 45 of 70 calls on the others.
- **Why empty?** We measured the first prompt on the 6 covered questions before building. Nine projects under one
  boundary: 0 of 36 calls empty with 4 at a time, 37 of 84 with 12 at a time. The same fourteen runbooks in one project:
  0 of 18 and 0 of 60. Other runs of this demo were using the same account during part of that. In the two bursts we
  timed, the 33 empty calls took 14.3 to 15.8 seconds, against a median near 10 seconds for 4 at a time. That looks like
  a time limit on the lookup, but nothing in the reply confirms it.
- **Reading ∅** compares prompt tokens with the same call without a boundary. It says whether something was attached,
  not what.
- One model (`gpt-4o-mini`) was measured for the answers. Every reply is printed or in `out/report.json`, so you can
  disagree with the grader.
- Each run: 247–251 MemoryRouter calls, 40,923–43,629 prompt + 4,157–4,479 reply tokens, 13:12 to 15:16 (min:s).

## Use it in your own app

- **Log attached tokens on every MemoryRouter call.** Keep a no-boundary baseline per prompt + question and record
  `prompt_tokens − baseline`. That is your hit rate and your ∅ count; nothing else in the reply carries it.
- **Treat ∅ as a retrieval event, not as an answer.** Retry, rephrase, or, as here, run your own `search --types document`
  and pass the page in. `observed()` in `demo.py` is about 20 lines.
- **Test at the traffic you expect.** With a few questions at a time, this setup looks fine.
- **Keep the number of projects under one boundary small** if you can: with the same fourteen runbooks in a single project,
  none of our calls came back empty (see Measured).
- **Say in the prompt what each document is about** ("one service each"). Otherwise the page your fallback finds for a real
  gap, which is some other service's page, becomes the answer.
- **Put the source on the answer.** "MemoryRouter attached nothing; searched: payments-api-rollback.md" next to "No record"
  lets a reader see that only another service's page was found.
- **Attached is not the same as right.** The token count says that something was attached, not what. For that, use a checker
  like step 5 on a sample of calls.

## Troubleshooting

- `this memorylake CLI has no 'router' command`: upgrade the CLI (v20261015 or later).
- `MemoryRouter refused the call for lack of balance`: the memory steps still run; top up to see the answers.
- `the documents are still processing after 6 minutes`: run again; the demo starts over.
- **No ∅ on covered questions in your run**: it depends on how busy the service is at that moment; step 10 says so. The totals
  above are over several runs.
- **Attached tokens on a question no runbook covers**: MemoryRouter can also attach personal memories stored on your own
  account, and closest pages of other services. Step 5 shows which.
- Leftovers from an interrupted run: `python3 demo.py cleanup` (everything is prefixed `mlu-erm-`).

## Files

- `demo.py`: the whole demo (standard library only): CLI wrapper, setup, upload and import, search, the checker,
  MemoryRouter calls with baselines, the observed path with its search fallback, grading, metrics, cleanup
- `data/oncall.json`: the questions (with the runbook and the answer used for grading), the two system prompts, the
  fallback wording and the checker prompt
- `data/runbooks/`: the fourteen runbooks (plain ASCII Markdown)
- `web/server.py`, `web/static/`: the browser companion (standard library HTTP + server-sent events)

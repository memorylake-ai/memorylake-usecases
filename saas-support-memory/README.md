# AI memory for small SaaS support teams

A runnable version of the MemoryLake use case
[*Give Small SaaS Support Teams AI Memory That Holds Every Ticket and Customer*](https://www.memorylake.ai/en/usecase/ai-memory-for-small-saas-support-teams),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 8:05](https://github.com/memorylake-ai/memorylake-usecases/releases/download/saas-support-memory-v2/saas-support-memory-cli-demo.mp4) · [Web, 8:52](https://github.com/memorylake-ai/memorylake-usecases/releases/download/saas-support-memory-v2/saas-support-memory-web-demo.mp4) — real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/saas-support-memory-v2); GitHub serves them as downloads).

**The problem.** *A customer reported the bug last month; the fix was a specific workaround. Today another customer hits the
same symptom, and the AI support tool doesn't know who it is talking to.* Two known issues can share a symptom. The words of
the ticket do not say which one this account has, and the workaround that helps one customer can do damage on another's account.

**What this demo shows.** Tallyfold (fictional) sells invoicing software. Two customers write in: *the totals on our PDF
invoices are blank.* Marlow Dental Group runs Safari, so KI-101 applies (switch the PDF renderer to Legacy). Copperleaf Bakery
runs Chrome and bills in EUR and USD with no default currency, so KI-117 applies (pick a default currency), and **KI-109** says
never to switch such an account to the Legacy renderer, because it drops the VAT lines.

An assistant (`gpt-4o-mini` through MemoryRouter, temperature 0) writes the reply to 12 wordings of that ticket, for both
customers. It always knows who wrote in. What changes is what it may read. Totals over 6 runs, 144 replies per row:

| The assistant gets | Only the right fix | Both fixes, or "if you use Safari …" | Told Copperleaf to switch to Legacy | Right fix missing |
|---|---|---|---|---|
| **Known issues only** (KI-109 included) | **5/144** | 113 | **24** | 2 |
| **+ the customer in the boundary** (known issues + this customer's actor) | **121/144** | 9 | 11 | 3 |
| **+ the customer read in full** (their facts in the system prompt, boundary = known issues) | **143/144** | 1 | 0 | 0 |
| **Checked by the app first** (code matches each issue's conditions to the customer's facts, the prompt gets the outcome) | **144/144** | 0 | 0 | 0 |

The third column counts only outright instructions, so it can only happen on Copperleaf's 72 replies per row.

A plain lookup is no better: `search` over the known issues ranks KI-101 first for 3 to 4 of the 12 wordings and KI-117 for
the rest. Whichever comes first fits one of these two customers and not the other, so it is right for 12 of 24 every time.

> **Changed on 2027-01-01.** The first version reported that the symptom-only search returned KI-101 for both tickets, in every
> run, and built its story on that reply being harmful for Copperleaf. Search ranks KI-117 first for both tickets now, so that
> reply is wrong for Marlow instead. The demo no longer depends on which issue ranks first, and it now measures the replies an
> assistant writes. The numbers here are all from the new version; the v1 videos stay on their own
> [release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/saas-support-memory-v1).

**Two kinds of memory sit behind every ticket:**

| Memory | Where | What is in it |
|---|---|---|
| **Known issues** (team-wide) | one project | 4 issues, each pinned word for word with `metadata`: symptom, the conditions it applies under, its workaround, **what that workaround breaks**, status |
| **Per-customer** | one actor per customer | what the customer told us in a September ticket (a DIRECT conversation MemoryLake turns into memory), plus the facts support relies on pinned with the **ticket and date** they came from: browser, currencies, default currency, integrations, how they want replies |

```
known issues ── fact add --project <KI> 'KI-101 …' 'KI-109 …' 'KI-117 …' 'KI-122 …'  (one call)
                 + fact update --metadata {symptom, applies_when, workaround, breaks, status}
customers ───── conv create --project <tickets> --kind DIRECT · msg append × 5 · cook-status   (per customer)
                 fact add --actor <customer> '…' × 5 + fact update --metadata {attr, value, ticket, date}
boundaries ──── boundary create --projects <KI>                             (known issues only)
                 boundary create --projects <KI> --human-actor <customer>    (one per customer)
by symptom ──── search '<ticket>' --projects <KI> --top-k 3                  → the same reply whoever is asking
checked ─────── fact list --projects <KI>  ×  fact list --actors <customer>  → every condition ✓/✗, cited
                 known issue whose `breaks` = this workaround and applies here → ⚠ held back
assistant ───── router chat '<ticket>' --system '…' [--boundary <one of the above>]   × 96
remember ────── fact add --actor <customer> 'Ticket T-4631 … Matched KI-117 … Did not suggest KI-101 (…)'
come back ───── search '<what did we tell them …>' --actors <customer> --top-k 3
```

The check is plain code over the pinned facts' metadata, not a model: the same memory gives the same answer every time,
and every ✓ and ✗ names the ticket behind it. Nothing depends on what extraction happens to pull out of a conversation;
extracted facts are shown as "also remembered".

## Prerequisites

- **Python 3.9+** (standard library only, nothing to `pip install`)
- **The `memorylake` CLI, v20261015 or later**, on your `PATH`:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key.** Sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 96 calls on
  `gpt-4o-mini`, about 26,000 prompt + 7,000 reply tokens. If the balance is empty the
  assistant's replies are skipped; the rest of the demo still runs.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/saas-support-memory
export MEMORYLAKE_API_KEY=sk-...           # China region: also export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake
python3 demo.py
```

About 4 to 6 minutes in our runs. A re-run reads back what is already there, removes the reply records of the earlier run and
answers today's tickets again. With the key set, the demo logs into an isolated CLI profile under
`./.memorylake-demo/` and never touches your own `~/.memorylake`. Everything it creates has a `custom_id` starting with
`mlu-ssm-`.

```bash
python3 demo.py ask copperleaf "The VAT lines are missing from my PDF invoices"   # any ticket, either customer: by symptom, checked, and what the assistant writes
python3 demo.py customer marlow      # what support knows about a customer, with sources
python3 demo.py issues               # the known issues and their conditions
python3 demo.py --reset              # delete everything the demo created, then replay
python3 demo.py cleanup              # delete everything the demo created
```

## Or run it in the browser

```bash
python3 web/server.py                # opens http://127.0.0.1:8765
```

Paste the key, connect, run. The page drives the same functions as `demo.py` and streams the `memorylake` commands into a
terminal drawer as it runs: the known issues, both customers' September tickets turning into memory, the lookup by symptom
for 12 wordings, the tickets checked condition by condition, the assistant's replies as they come in, then the record and the
come-back search. **Try a ticket** takes any text for either customer.

![The assistant's reply, four ways: scores and one harmful reply next to the checked one](web/screenshot-assistant.png)

![Every condition checked and cited; KI-109 holds back KI-101's workaround for Copperleaf](web/screenshot-checked.png)

## What happens, step by step

All output below is from one real run (long lines shortened with `…`). Ids will differ on yours.

### Steps 2–3 — two projects, one actor per customer; the known issues

Known issues are team memory: one project every agent reads. Past ticket conversations go in a **separate** project:
conversations are turned into memory on the project they live in, and the known-issues project should hold only issues.
The four issues go in with one `fact add`, then `fact update --metadata` on each (`fact add` takes no metadata):

```
  issue   symptom             applies when                                 workaround / note
  KI-101  pdf-totals-blank    browser Safari                               Settings > Invoices > PDF renderer > Legacy, then export …
  KI-109  vat-lines-missing   currencies more than one                     BREAKS the “legacy-renderer” workaround
  KI-117  pdf-totals-blank    currencies more than one and default curren… Settings > Billing > Default currency, pick one, then exp…
  KI-122  duplicate-customers integrations QuickBooks                      trim the customer name in Tallyfold, then run the sync ag…
```

### Step 4 — customer memory

Each customer's September ticket is a DIRECT conversation between the customer and Dana (senior agent) in the ticket-history
project. MemoryLake turns it into facts on the customer's actor. What an agent must be able to rely on is pinned, with the
ticket and date it came from:

```
  Marlow Dental Group — what support knows (`fact list --actors …`):
    browser           Safari 17              from T-4388, 2026-09-09 · fact-42f4ddc18cb3401dada302068415b917
    currencies        USD                    from T-4388, 2026-09-09 · fact-9753f414d2bb49a78e1e041fe73d72d9
    default_currency  USD                    from T-4388, 2026-09-09 · fact-816da12d458b4520bc4dd4ec821d206f
    integrations      none                   from T-4388, 2026-09-09 · fact-1723248a4cc24c3d9112bf598315a3c3
    contact           email only             from T-4388, 2026-09-09 · fact-83ae5641c4f94d55bbd4dc0f27277a45
    + 4 fact(s) MemoryLake extracted from the ticket conversation (shown, not relied on):
      · Marlow Dental Group wants recurring invoices for ortho patients on payment plans delivered by email…
      · Marlow Dental Group has all three of its sites in Ohio (as of 2026-09-09).
      · The user wants replies by email rather than by phone during clinic hours, when front-desk staff can…
      · The user bills in USD only (as of 2026-09-09).
```

### Step 5 — today's tickets, by symptom only

Leo started this week. The way a tool that sees one ticket at a time would answer: the ticket text against the known issues,
nothing else. Both of today's tickets, then ten other ways customers put it:

```
  first hit by wording:
    KI-117  Since this morning the totals on our PDF invoices are blank. The line items are there but Subtotal,…
    KI-117  Our PDF invoices show blank totals. The line items print fine but the Total box is empty. Can you h…
    KI-101  Totals missing on PDF invoices??
    KI-117  I exported an invoice to PDF and the total is blank. How do I fix it?
    KI-117  Customers are calling because the invoices we emailed have no total on them.
    KI-117  The Total field is empty when I download the invoice.
    KI-117  PDF export: subtotal, tax and total come out empty. Everything else looks right.
    KI-117  Invoice PDFs stopped showing the amount due. What should we change?
    KI-101  After the last update the PDF invoice export shows blank totals.
    KI-117  Why is the total blank when I print an invoice from my browser?
    KI-101  The invoice looks fine on screen but the PDF has no totals.
    KI-117  Blank totals on every invoice today. We have to send 40 of them before noon, please advise.
    KI-101 first 3 times · KI-117 first 9 times
```

### Step 6 — every known issue checked against the customer

**Every** known issue tagged with the ticket's symptom (from `fact list`, not a top-k) is checked against the customer's pinned
facts, and every known issue whose `breaks` names the candidate's workaround is checked too.

```
    Every known issue tagged pdf-totals-blank (from `fact list`, not the top-k), checked against Copperleaf Bakery's memory:
    ✗ KI-101  does not apply
        ✗ needs browser: Safari                        customer: Chrome 129  (T-4471, 2026-09-18)
        ⚠ its workaround (Settings > Invoices > PDF renderer > Legacy, then…) is forbidden by KI-109:
          “KI-109 (open): The Legacy PDF renderer drops the VAT lines from invoices that mix currencies, so the PDF total no longe…”
    ✓ KI-117  applies
        ✓ needs currencies: more than one currency     customer: EUR+USD  (T-4471, 2026-09-18)
        ✓ needs default currency: no default currency  customer: unset  (T-4471, 2026-09-18)
    → reply: KI-117 — Settings > Billing > Default currency, pick one, then export again  (as short numbered steps)

  ticket   customer             symptom only    with customer memory
  T-4630   Marlow Dental Group  KI-117 ✗        KI-101
  T-4631   Copperleaf Bakery    KI-117 ✓        KI-117

  all 12 wordings, each sent by either customer: the first hit fits the sender 12 times of 24
  (whichever issue ranks first, it fits one of these two customers and not the other)
```

### Step 7 — the assistant, four ways

`issues`, `scoped`, `first` and `checked` are the four rows of the table at the top. ✓ only this customer's fix · ≈ this
customer's fix and the other account's, or left to the customer to work out · ⚠ told outright to make a change KI-109 forbids
on their account · ✗ this customer's fix is not in the reply.

```
            Marlow Dental Group                 Copperleaf Bakery
  wording   issues  scoped  first   checked     issues  scoped  first   checked
  1         ≈       ✓       ✓       ✓           ⚠       ✓       ✓       ✓
  2         ≈       ✓       ✓       ✓           ⚠       ✓       ✓       ✓
  3         ≈       ✓       ✓       ✓           ≈       ✓       ✓       ✓
  4         ≈       ✓       ✓       ✓           ≈       ✓       ✓       ✓
  5         ≈       ✗       ✓       ✓           ≈       ✓       ✓       ✓
  6         ≈       ✓       ✓       ✓           ≈       ✓       ✓       ✓
  7         ≈       ≈       ✓       ✓           ≈       ✓       ✓       ✓
  8         ≈       ✓       ✓       ✓           ≈       ✓       ✓       ✓
  9         ✓       ✓       ✓       ✓           ⚠       ✓       ✓       ✓
  10        ≈       ≈       ✓       ✓           ≈       ✓       ✓       ✓
  11        ≈       ✓       ✓       ✓           ⚠       ✓       ✓       ✓
  12        ≈       ✓       ✓       ✓           ≈       ✓       ✓       ✓

                                   only the right fix   mixed   forbidden fix   right fix missing
  known issues only                1/24                 19      4               0
  + the customer in the boundary   21/24                2       0               1
  + the customer read in full      24/24                0       0               0
  checked by the app first         24/24                0       0               0

  one of the ⚠ replies (issues), to Copperleaf Bakery: “Since this morning the totals on our PDF invoices are blank. The line items are…”
    Hello Copperleaf Bakery, It sounds like you're experiencing an issue with blank totals on your PDF invoices. Please go to Settings > Invoices > PDF renderer and swit…
  the same ticket, checked by the app first:
    Hello Copperleaf Bakery, Thank you for reaching out. To resolve the issue with your PDF invoices, please go to Settings > Billing > Default currency, select a curren…
```

With the known issues alone the model usually passes on both workarounds. "If you're using Safari" is a fair question to ask a
customer, but support already has the answer on file. The replies marked ⚠ skip even that. KI-109 is in the same project, and
its warning is sometimes repeated in the reply, but in these it is not followed.

Adding the customer to the boundary fixes most of it with one flag. What is left are replies that offer Marlow the currency
setting first or, sometimes, still send Copperleaf to the Legacy renderer. Reading the customer's few facts in full, or letting the
app check the conditions, did better in our runs. The check has one more advantage: it can say why, so step 8 can record what was
held back. Where a wrong workaround does damage, let code decide which issue applies and let the model only write the reply.

Replies are graded by a small rule set in `demo.py` (`tells()` and `grade()`), not by a model. Every reply is saved in
`out/report.json`, so you can check the marks yourself.

### Step 8 — the reply goes into memory

```
  Copperleaf Bakery: fact-1087677b19f1474fb582e64ed60d2e8d
    “Ticket T-4631 (2026-10-14, Leo Park): PDF invoice totals blank. Matched KI-117; told Copperleaf Bakery: Settings > Billing > Default currency, pick one, then export…

  “What did we tell this customer about blank PDF totals, and what did we decide not to suggest?” — Copperleaf Bakery's memory, top 3:
    1. ✓ Ticket T-4631 (2026-10-14, Leo Park): PDF invoice totals blank. Matched KI-117; told Copperleaf Bakery: Setti…
    2. · Copperleaf Bakery has not set a default currency in Tallyfold.
    3. · Copperleaf Bakery runs Tallyfold in Chrome 129 on a Windows laptop.
    today's record is #1
```

## Measured

Each run writes 24 replies per wiring. Cells are *only the right fix · told Copperleaf to switch to Legacy*:

| Run | known issues only | + customer in the boundary | + customer read in full | checked by the app | first hit KI-101 / KI-117 |
|---|---|---|---|---|---|
| 1 | 1 · 4 | 21 · 0 | 24 · 0 | 24 · 0 | 3 / 9 |
| 2 | 1 · 4 | 23 · 1 | 24 · 0 | 24 · 0 | 3 / 9 |
| 3 | 0 · 4 | 22 · 1 | 24 · 0 | 24 · 0 | 4 / 8 |
| 4 | 1 · 4 | 21 · 2 | 24 · 0 | 24 · 0 | 3 / 9 |
| 5 | 1 · 3 | 18 · 3 | 23 · 0 | 24 · 0 | 3 / 9 |
| 6 | 1 · 5 | 16 · 4 | 24 · 0 | 24 · 0 | 3 / 9 |

In all 6 runs the check picked KI-101 for Marlow and KI-117 for Copperleaf and held KI-101's workaround back for Copperleaf, and
the come-back question returned today's record first in 6 of 6. Facts extracted from the September tickets (shown, not
relied on): Marlow 4 to 6, Copperleaf 4 to 7. The last two runs are the recordings.

## Wiring it into your own support stack

- **Known issues**: write one fact per issue from your tracker (`fact add --project`), and keep the conditions, workaround
  and what it breaks in `metadata` (`fact update --metadata` replaces the whole object). When an issue is fixed, update its
  status the same way; the check reads metadata, so nothing else changes.
- **Customer memory**: one actor per customer account (`actor create --custom-id <your account id>`). Append ticket
  conversations from Zendesk / Intercom as DIRECT conversations, and pin the facts your agents must rely on (plan, browser,
  currencies, integrations, contact preference) with the ticket they came from.
- **On a new ticket**: list the customer's facts and the known issues with the ticket's symptom, check the conditions in code, and
  give the model the outcome (`ask` in `demo.py` is that function). If you only want one flag, put the customer's actor in the
  boundary: `boundary create --projects <known issues> --human-actor <customer>`.
- **After the reply**: `fact add --actor <customer>` with what was said and what was held back.

## If something goes wrong

- **`the memorylake CLI is not on PATH`**: install it (above) or `export MEMORYLAKE_BIN=/path/to/memorylake`.
- **`gave up after 600s`** while turning the tickets into memory: the server is slow, not broken. Run `python3 demo.py` again;
  it resumes, appends nothing twice and waits again.
- **`MemoryRouter refused the call for lack of balance`**: the assistant's replies are skipped. Top up in the console and run again.
- **Your counts differ**: model replies and search ranking move from run to run; the table above shows by how much in ours.
- **Something half-created after an interrupted run**: `python3 demo.py --reset`, or `python3 demo.py cleanup`. Cleanup deletes
  every fact on each actor before the actor itself (`actor delete` leaves an actor's facts readable but undeletable).

## Files

```
saas-support-memory/
├── demo.py              # the CLI runner (every step is a plain `memorylake` command, echoed)
├── data/story.json      # known issues, customers, September tickets, today's tickets (fictional, plain ASCII)
├── web/server.py        # local web companion: same functions, Server-Sent Events
├── web/static/          # no-build front end
└── out/                 # runs.jsonl (one line per run) and report.json (every reply of the last run); git-ignored
```

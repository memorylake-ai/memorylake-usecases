# Response-chain memory: after the upgrade to `previous_response_id`, a short follow-up gets another customer's answer

A runnable version of the MemoryLake use case
[*Upgrade Your Agent SDK Without Breaking the Memory It Reads*](https://www.memorylake.ai/en/usecase/stable-memory-across-sdk-upgrades-for-agents),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 5:07](https://github.com/memorylake-ai/memorylake-usecases/releases/download/response-chain-memory-v2/response-chain-memory-cli-demo.mp4) · [Web, 6:49](https://github.com/memorylake-ai/memorylake-usecases/releases/download/response-chain-memory-v2/response-chain-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/response-chain-memory-v2); GitHub serves them as downloads).

**The problem.** MemoryRouter sits between your app and the model provider. On every call it reads the request, looks
up the memory that fits, and attaches it. It can only read what is *in the request*. With Chat Completions, every
request carries the whole conversation. The OpenAI Responses API offers a shortcut: send `store: true`, then on the
next turn send only the new message plus `previous_response_id`, and the provider keeps the history. The SDK upgrade
works and the replies still read well. But on the second turn the request body no longer says who the conversation is
about.

**What this demo shows.** Larkfield Home (fictional) ships furniture. Its packing assistant, Packbot, reads customer
notes through MemoryRouter: one MemoryLake project holds six notes for each of six customers (36 facts), and one
**boundary** covers it. A packer names the order, then asks something short:

1. *"I'm packing Lena Vos's order LK-5403 now."*
2. *"Who do I call if nobody answers?"*, or one of four others: the gate code, where the invoice goes, which carrier,
   when it can be delivered

Turn 1 goes out once per order (`store: true`). Turn 2 goes out for every order and every question, four ways, to the
same model (`gpt-4o-mini`, temperature 0). Totals over 6 runs:

| Turn 2 is sent as | Right | Another customer's answer | No answer |
|---|---|---|---|
| **v1**: turn 1 + Packbot's reply + the new message in `input`, with the boundary | **180 / 180** | 0 | 0 |
| **v2**: only the new message + `previous_response_id`, with the boundary | **71 / 180** | **103** | 6 |
| **Control**: v2 without the boundary on turn 2 | **180 / 180** | 0 | 0 |
| **Fix**: v2 with the customer named in the new message | **180 / 180** | 0 | 0 |

**Why.** MemoryRouter searches with the only words v2 sends it: "Who do I call if nobody answers?" That fits every
customer's phone note equally well, so it attaches all six, or for some calls nothing. With all six in front of it, the
model often picks the wrong one, even though turn 1 is in the provider's chain. Over the same 6 runs, MemoryRouter added notes to 129 of the 180 v2 calls, and 103 of those replies gave another customer's answer. Of the 51 calls it added nothing to, none did.

> **Changed on 2027-01-01.** The first version (October 2026) asked one long question, *"What's the gate code for the
> drop-off, and is there anything I must not put in the box?"*, and got another customer's code for most orders: 18 of 96
> right. MemoryRouter now usually attaches nothing to that question, and since turn 1's notes are still in the chain,
> the answer is right (29 of 30 in tests with 6, 20 and 60 customers). Shorter questions still bring in everyone's notes. The demo now
> asks five of them, and every number here is from the new version. The v1 videos stay on their own
> [release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/response-chain-memory-v1).

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI **v20261015 or later** (`memorylake router` arrived in that release):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys).
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 126 calls on
  `gpt-4o-mini` and 10 on `claude-haiku-4-5`, about 47,000 input + 3,300 output tokens in all; the run prints the
  total. If the balance is empty, the router calls print the refusal and are skipped.
- Turn-1 replies are stored with the model provider (`store: true`, which is what `previous_response_id` needs).
  MemoryLake has no command to delete them; `cleanup` removes everything on the MemoryLake side.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/response-chain-memory
export MEMORYLAKE_API_KEY=sk-...
python3 demo.py                              # the whole story, 3 to 4 minutes
python3 demo.py ask --customer "Lena Vos" --question phone    # one order, three ways (gate, phone, invoice, carrier, slot)
python3 demo.py facts                        # the 36 notes behind the boundary
python3 demo.py cleanup                      # delete everything the demo created
```

The key is used to log into an isolated CLI profile under `.memorylake-demo/` (git-ignored); your own
`~/.memorylake` is never touched. For the China endpoint also set
`MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. Everything the demo creates has a `custom_id`
starting with `mlu-rcm-`. Every run starts over with a fresh project (the previous one is deleted first).

## Or run it in the browser

```bash
python3 web/server.py           # opens http://127.0.0.1:8765
```

Same pipeline, one view per step: the notes, turn 1, the v1 and v2 grids with some wrong replies word for word, whose
notes MemoryRouter attached, control and fix, the scoreboard, a **Try one order** page that sends one customer's
question three ways live, and a terminal drawer with every `memorylake` command as it runs.

![v2: previous_response_id, the grid of right and wrong answers](web/screenshot-chain.png)
![Whose notes MemoryRouter attached: v1 the order's own, v2 everyone's](web/screenshot-attached.png)
![Control and fix](web/screenshot-fix.png)
![Scoreboard](web/screenshot-score.png)
![Try one order](web/screenshot-ask.png)

## What happens, step by step

Excerpts below are from one real run (shortened ids); wording varies between runs.

### Steps 2 to 4: one project, one boundary, 36 notes, and turn 1

```text
$ memorylake proj create --name 'Larkfield Home: customer delivery notes' --custom-id mlu-rcm-customers --description '…' --workspace ws-83f0…
$ memorylake boundary create --name Packbot --custom-id mlu-rcm-boundary --projects proj-9806… --workspace ws-83f0…
$ memorylake fact add --project proj-9806… 'Tomas Reyes (order LK-5400): must not go in the box: …' 'Tomas Reyes (order LK-5400): the drop-off gate code is 4417.' … --workspace ws-83f0…
  · stored 36 facts: 6 customers × 6 notes each
$ memorylake router responses "I'm packing Tomas Reyes's order LK-5400 now." --model gpt-4o-mini --max-tokens 200 --temperature 0 --body out/body-turn1-0.json --boundary bnd-e031…
```

`out/body-turn1-0.json` is a Responses API body with `"store": true`. Turn 1 names the customer, so MemoryRouter
attaches that customer's notes. Every version below continues from these same replies.

### Step 5: v1, the whole conversation in the request

`body-history-gate-0.json` holds `"input": [turn 1, Packbot's reply]`; the CLI appends the new message. All 30 right.

### Step 6: v2, `previous_response_id`

`body-chain-gate-0.json` is `{"instructions": …, "input": [], "store": false, "previous_response_id": "resp_…"}`.
Each ✗ names the customer whose answer it was; – is a reply with nobody's.

```text
    order          gate code      who to call    invoice to     carrier        delivery
    Tomas Reyes    ✓              ✗ Marco        ✗ Ines         ✗ Priya        ✓
    Ines Halloran  ✗ Tomas        ✗ Tomas        ✗ Tomas        ✗ Priya        ✓
    Priya Okafor   –              ✗ Marco        ✗ Tomas        ✓              ✓
    Lena Vos       ✗ Tomas        ✗ Bea          ✗ Tomas        ✗ Priya        ✓
    Marco Tieri    ✓              ✗ Ines         ✗ Tomas        ✓              ✗ Tomas
    Bea Lindqvist  –              ✗ Ines         ✗ Ines         ✓              ✗ Tomas

    9/30 right · 19 with another customer's answer · 2 without an answer

    packing Ines Halloran's order — “Who do I call if nobody answers?”
      ✗ For Tomas Reyes's order LK-5400, call Marta on 0114 if nobody answers the door.
```

The reply often names the other customer, so a careful packer could notice. An app that reads only the phone number
or the address out of the reply would not.

### Step 7: whose notes MemoryRouter attached

The response does not say which memories were attached. So the demo sends Claude (`claude-haiku-4-5`, `router
messages`, same boundary) the words MemoryRouter saw on turn 2, with a system prompt that tells it to copy out every
remembered entry first.

```text
    What's the gate code?              v1: Lena (1)       v2: nobody's (0)
    Who do I call if nobody answers?   v1: Lena (1)       v2: Tomas, Ines, Priya, Lena, Marco, Bea (6)
    Where does the invoice go?         v1: Lena (1)       v2: Tomas, Ines, Priya, Lena, Marco, Bea (6)
    Which carrier?                     v1: Lena (1)       v2: Tomas, Ines, Priya, Lena, Marco, Bea (6)
    When can it be delivered?          v1: Lena (1)       v2: Tomas, Ines, Priya, Lena, Marco, Bea (6)
```

This is a separate call, so it shows what MemoryRouter does with those words, not a log of the calls in step 6: here the
gate code question got nothing, while in step 6 some calls did get notes. Only quotes that match a stored note word for
word are counted, because with nothing attached a model asked to copy its memory sometimes makes entries up.

### Step 8: control and fix

- **No boundary on turn 2**: the wrong answers go away. Turn 1's notes are part of the stored chain, so the model already
  had the right one.
- **Customer in the new message** (*"Lena Vos's order: Who do I call if nobody answers?"*), boundary still on: also right.

The same two calls, with and without the boundary, differ only in what MemoryRouter added, so `input_tokens` shows
for every v2 call whether notes came:

```text
  · input_tokens, v2 with the boundary against the same call without it: 24 of 30 got notes (153–215 tokens more), 6 got none.
    Another customer's answer: 19 of the 24 with notes, 0 of the 6 without
```

## Measured

6 complete runs while building and recording this demo, including both recordings; 180 v2 calls in all.

| Question, sent the v2 way | Right | Customers whose notes the checker saw, per run |
|---|---|---|
| What's the gate code? | 19 / 36 | 0, 6, 6, 6, 6, 0 |
| Who do I call if nobody answers? | 5 / 36 | 6, 6, 6, 6, 6, 6 |
| Where does the invoice go? | 5 / 36 | 6, 6, 6, 6, 6, 6 |
| Which carrier? | 13 / 36 | 6, 5, 0, 6, 6, 6 |
| When can it be delivered? | 29 / 36 | 0, 0, 0, 6, 0, 6 |

- Right answers for v2, run by run: 10, 14, 14, 14, 10, 9 of 30. Which orders go wrong changes from run to run.
- For v1, the checker saw only Lena Vos's own notes in 30 of 30 calls.
- When MemoryRouter added notes to a v2 call, they cost 153 to 215 more input tokens.
- One model (`gpt-4o-mini`) was measured for the answers.

## Use it in your own app

- MemoryRouter's lookup reads the request body. When you move to `previous_response_id` (or any API where the
  provider keeps the conversation), the body of a follow-up no longer carries what it is about.
- Two ways to keep the memory right: keep sending the conversation in `input` (`store: false`), or make the new
  message carry its subject (the order, the customer, the ticket) before it goes out.
- Leaving the boundary off later turns also worked here, because everything turn 2 asks about was already attached on
  turn 1. A note turn 1 did not bring in, or one changed since, would not reach the model; see
  [frozen-chain-memory](../frozen-chain-memory/).
- Test the upgrade with short follow-ups that do not repeat the subject, and with more than one wording. One long
  question passed here while five short ones failed.

## Troubleshooting

- **`this memorylake CLI has no router command`**: upgrade the CLI (install line above).
- **MemoryRouter refused the call for lack of balance**: top up in the console; `memorylake billing balance` shows it.
- **`turn 1 did not come back with a response id`**: the provider did not store the response; run again.
- **A run was interrupted**: run again; it deletes the previous project and starts over.

## Files

| File | What it is |
|---|---|
| `demo.py` | The demo: CLI wrapper, turn 1, the four ways to send turn 2, the checker, the grader, subcommands |
| `data/customers.json` | Six customers with six notes each, the fact templates, turn 1 and the five questions |
| `web/server.py`, `web/static/` | Browser companion (standard library server, no build step) |
| `out/` | Request bodies and `report.json` with every reply; earlier reports in `runs/` (git-ignored) |

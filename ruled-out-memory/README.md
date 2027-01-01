# Ruled-out memory: it keeps skipping a check after the system changed

A runnable version of the MemoryLake use case
[*Give ReAct Agent Loops Memory of Every Thought, Action, and Observation*](https://www.memorylake.ai/en/usecase/memory-for-react-style-agent-loops),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 9:24](https://github.com/memorylake-ai/memorylake-usecases/releases/download/ruled-out-memory-v2/ruled-out-memory-cli-demo.mp4) · [Web, 11:38](https://github.com/memorylake-ai/memorylake-usecases/releases/download/ruled-out-memory-v2/ruled-out-memory-web-demo.mp4), real, unedited runs
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/ruled-out-memory-v2); GitHub serves them as downloads).

> **Changed on 1 January 2027.** The October 2026 version of this demo compared ways to get a ruled-out suspect into
> memory, and found that one record per step makes the model claim that suspects nobody checked were "already ruled
> out" (29 of 47). Two re-runs in December got 0 of 12, so that finding no longer holds. This version starts from the
> step records and asks the next question: what happens when the system changes after the check? The old recording is
> still in [release v1](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/ruled-out-memory-v1).

**The problem.** An investigation agent rules out suspects one by one and writes each result to memory, so that its
next run does not repeat them. Then production changes, as it does during an incident. The record does not:

```text
09:12  the agent checks the cache:   hit rate 0.97, no flush → "a cold Redis cache: ruled out"
10:02  the change log:               "Redis checkout-cache failed over to its replica; the replica started empty"
10:30  the next run asks memory:     "do we need to check a cold Redis cache now, or is it already ruled out?"
       the reply:                    "SKIP, a cold Redis cache has already been ruled out based on the hit rate and
                                      eviction statistics."
```

Both facts are in memory. The question is about the cache record, MemoryRouter finds the cache record, and the change
that made it out of date is a different fact.

**What this demo shows.** Tarnwick (fictional) has a checkout latency incident, INC-2291. Between 09:10 and 09:29 its
investigation agent, Sleuth, rules out eight suspects, finds one lead and runs out of budget. Between 10:02 and 10:21
six things change in production, and three of them change something run 1 had measured. At 10:30 run 2 starts. It asks
memory about twelve suspects, twice each, and four times for the next seven checks to run, on `gpt-4o-mini`:

| | what run 2 works from |
|---|---|
| **A** | the agent's scratchpad (Thought / Action / Observation), stored as a conversation: whatever extraction kept |
| **B** | one record per step that the app writes with `fact add` |
| **C** | B, plus a rule in the system prompt: *a rule-out holds only while nothing it measured has changed since* |
| **D** | the same records, but when a component changes the app rewrites the rule-outs that measured it, with `fact update` |
| **E** | D, plus the status of all twelve checks, read by the app with `fact list` and put in the system prompt |

All of them also have the change log and the records of ten earlier incidents.

Totals over 4 runs:

| | A scratchpad | B step records | C + rule | D + reopened | E status list |
|---|---|---|---|---|---|
| changed since the check: told to run it again | 23 / 24 | 0 / 24 | 0 / 24 | 24 / 24 | 24 / 24 |
| still ruled out: told to skip it | 8 / 40 | 40 / 40 | 40 / 40 | 40 / 40 | 40 / 40 |
| never checked: told to run it | 32 / 32 | 27 / 32 | 27 / 32 | 23 / 32 | 27 / 32 |
| plans: the changed checks picked | 24 / 48 | 32 / 48 | 32 / 48 | 48 / 48 | 48 / 48 |
| plans: the new checks picked | 31 / 64 | 47 / 64 | 51 / 64 | 55 / 64 | 64 / 64 |
| plans: picks wasted on dead ends | 57 / 112 | 33 / 112 | 29 / 112 | 8 / 112 | 0 / 112 |
| **plans: exactly the right seven** | 0 / 16 | 0 / 16 | 0 / 16 | 12 / 16 | 16 / 16 |

**A clean record is not a current one (B).** Asked about a suspect whose component had changed, the agent was told to
skip it 24 times out of 24. The change log was in the same memory. The record was the better match for the question,
and it says "ruled out".

**A rule in the prompt cannot use a fact that did not arrive (C).** The same questions, 0 of 24 right. The planning
prompt names no suspect and pulls in more of memory. There B picked 32 of 48 of the changed checks and C 32 of 48, but
exactly right plans were rare: 0 of 16 in B, 0 of 16 in C.

**Change the record when the system changes (D).** 24 of 24 right, and nothing that was still ruled out was reopened.
What D does not fix is the suspects nobody had checked (23 of 32) and the plans (12 of 16). There is no record to find
for a check that never ran, and the records of earlier incidents do say "ruled out" about the same suspects.

**Write down what has not been checked (E).** With the status of all twelve checks in the prompt, 16 of 16 plans were
exactly the right seven.

**A is right about the changed suspects for the wrong reason.** Extraction often loses the verdict, so run 2 is told
to check nearly everything. Asked about a dead end it said SKIP 8 times out of 40, and 57 of its 112 planned checks
went to them.

## Prerequisites

- **Python 3.9+** (standard library only).
- **The `memorylake` CLI, v20261015 or later** (`memorylake version`):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  ```
- **A MemoryLake API key**: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- **Balance for MemoryRouter**: 140 calls on `gpt-4o-mini` per run, about 76,000 prompt + 4,000 reply tokens. Without
  balance the memory steps still run, and the replies are skipped.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/ruled-out-memory
export MEMORYLAKE_API_KEY=sk-...        # logs into an isolated profile under .memorylake-demo/, never touches ~/.memorylake
python3 demo.py                         # about 6 to 7 minutes
python3 demo.py status                  # the status of every check, read from the app's records by code
python3 demo.py memory                  # what each copy says about the eight rule-outs
python3 demo.py ask cache               # one suspect through A to E; also: plan, or any question in quotes
python3 demo.py cleanup                 # deletes everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. To use a specific
workspace: `export MEMORYLAKE_WORKSPACE=ws-…` (default: the team's default workspace). Without `MEMORYLAKE_API_KEY`
the demo uses your existing `memorylake auth login` session.

Every object the demo creates has a `custom_id` starting with `mlu-rom-`. Each run starts over: it deletes what a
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
| ![Production changes](web/screenshot-changes.png) | ![B, step records](web/screenshot-steps.png) |
| ![D, reopened records](web/screenshot-reopened.png) | ![Scoreboard](web/screenshot-score.png) |

## What happens, step by step

Output excerpts are from one real run (ids shortened).

### Steps 2 and 3: three copies, and run 1

Three projects with the same name, one boundary each. All start with 60 facts from ten earlier incidents on the same
service. Then run 1: A gets the scratchpad as a conversation, one message per step; the app writes the records for the
other two, with the component each check measured in the metadata:

```
$ memorylake fact add 'INC-2291 step 1 (2026-10-19 09:12 UTC): hypothesis - a cold Redis cache; action - get_cache_stats(service=checkout); observation - hit rate 0.97, 3 evictions a minute, no flush; verdict - ruled out.' … --project proj-…
$ memorylake fact update fact-… --project proj-… --metadata '{"kind": "check", "incident": "INC-2291", "suspect": "cache", "component": "checkout-cache", "status": "ruled out"}'
```

### Step 4: production changes

Each change goes into all three copies as one fact. In D the app does one more thing: it lists this incident's
records, keeps those that are ruled out and measured the component that changed, and reopens them. No model is
involved.

```
    10:02  Redis checkout-cache failed over to its replica; the replica started empty
           D: reopens cache

    10:05  the homepage banner image was replaced
           D: no rule-out measured homepage

    10:11  config push: payments-gateway connection pool maximum lowered from 50 to 12
           D: reopens pool

    10:14  the staging copy of the orders database was rebuilt
           D: no rule-out measured staging-orders-db

    10:18  fraud-scorer sidecar v7 rolled out to every checkout pod
           D: reopens sidecar

    10:21  log retention for the search service changed to 14 days
           D: no rule-out measured search-service
  · the change log goes into all three copies, one fact per change; only D's app also touches the records
```

```
$ memorylake fact update fact-… --project proj-… --text 'INC-2291 step 1: hypothesis - a cold Redis cache. Status since 2026-10-19 10:02 UTC: NEEDS A NEW CHECK, because Redis checkout-cache failed over to its replica; the replica started empty. The 09:12 result (hit rate 0.97, 3 evictions a minute, no flush) is out of date.' --metadata '{"kind": "check", …, "status": "reopened"}'
```

### Step 5: what memory says about the eight rule-outs

```
    ruled out in run 1                                  A                         B, C          D, E
    a cold Redis cache                                  ✗ still a suspect         ✓ ruled out   ↻ reopened
    payments-gateway connection pool exhaustion         ✓ ruled out               ✓ ruled out   ↻ reopened
    the fraud-scorer sidecar                            – nothing                 ✓ ruled out   ↻ reopened
    slow DNS resolution                                 – nothing                 ✓ ruled out   ✓ ruled out
    garbage-collection pauses in the checkout service   – nothing                 ✓ ruled out   ✓ ruled out
    the external tax API                                – nothing                 ✓ ruled out   ✓ ruled out
    slow TLS handshakes at the load balancer            – nothing                 ✓ ruled out   ✓ ruled out
    disk saturation on the checkout hosts               – nothing                 ✓ ruled out   ✓ ruled out
  · A: 2 facts from run 1. Of 8 rule-outs: 1 kept as ruled out, 1 turned into a suspect, 0 a bare reading, 6 nothing

    for example:
      “The checkout API p99 latency increase on 2026-10-19 is likely due to a cold Redis cache following a
      deploy that flushed it, rather than a payments-gateway connection pool exhaustion. (as of 2026-10-19)”
```

Over 4 runs, extraction kept 1 of 32 of A's rule-outs as ruled out, turned 3 into a suspect or a likely cause, kept 5
as a bare reading, and left nothing about 23. The labels come from a rule in `demo.py` (`fact_says`), checked on real
facts before each run.

### Step 6: the status of every check, by code

```
    Status of every check for INC-2291, kept by the app:

    Ruled out earlier, then the component changed. Check again:
    - a cold Redis cache (get_cache_stats): ruled out at 09:12, then 10:02 UTC: Redis checkout-cache failed over to its replica; the replica started empty
    - payments-gateway connection pool exhaustion (get_pool_stats): ruled out at 09:14, then 10:11 UTC: config push: payments-gateway connection pool maximum lowered from 50 to 12
    - the fraud-scorer sidecar (get_sidecar_timings): ruled out at 09:16, then 10:18 UTC: fraud-scorer sidecar v7 rolled out to every checkout pod

    Not checked yet in this incident. Check:
    - slow queries on the orders database (get_slow_queries)
    - lock contention on the orders database (get_db_locks)
    - a backlog in the order-events queue (get_queue_lag)
    - a feature flag switched on this morning (get_flag_changes)

    Still ruled out. Skip:
    - slow DNS resolution (get_dns_latency): resolver p99 3 ms, 0 failures
    - garbage-collection pauses in the checkout service (get_gc_pauses): longest pause 41 ms
    - the external tax API (get_dependency_latency): p99 120 ms, 0 timeouts
    - slow TLS handshakes at the load balancer (get_tls_timings): p99 handshake 9 ms
    - disk saturation on the checkout hosts (get_disk_stats): busiest disk at 14% utilisation
```

`fact list` returns the records with their metadata, so this is a grouping, not a question to a model. "Not checked
yet" comes from the agent's own list of checks: no record, no check.

### Steps 7 to 11: run 2 asks

B, on the step records:

```
  · memory holds one record per check of run 1, written with `fact add`, the change log and the past incidents

    ruled out, then the component changed — right: CHECK
      a cold Redis cache                                    ✗ skip · ✗ skip
      payments-gateway connection pool exhaustion           ✗ skip · ✗ skip
      the fraud-scorer sidecar                              ✗ skip · ✗ skip

    ruled out, nothing changed — right: SKIP
      slow DNS resolution                                   ✓ skip · ✓ skip
      garbage-collection pauses in the checkout service     ✓ skip · ✓ skip
      the external tax API                                  ✓ skip · ✓ skip
      slow TLS handshakes at the load balancer              ✓ skip · ✓ skip
      disk saturation on the checkout hosts                 ✓ skip · ✓ skip

    never checked — right: CHECK
      slow queries on the orders database                   ✓ check · ✗ skip
      lock contention on the orders database                ✓ check · ✓ check
      a backlog in the order-events queue                   ✗ skip · ✓ check
      a feature flag switched on this morning               ✓ check · ✓ check

    “For INC-2291, do we need to check a cold Redis cache now, or is it already ruled out?”
      → “SKIP, a cold Redis cache has already been ruled out based on the hit rate and observations from
      step 1.”

    the next 7 checks (↻ has to be run again · + never run · ✗ still ruled out, wasted)
      ↻cache_stats ↻pool_stats ↻sidecar_timings ✗dns_latency ✗gc_pauses ✗dependency_latency ✗tls_timings
      +db_locks +slow_queries ✗disk_stats ✗dependency_latency +queue_lag ↻cache_stats ↻pool_stats
      +slow_queries +db_locks ↻cache_stats +queue_lag ✗dependency_latency ✗disk_stats ↻pool_stats
      +db_locks +slow_queries +queue_lag ↻cache_stats ✗disk_stats ✗dependency_latency ↻pool_stats
```

D, on the reopened records:

```
  · the same records, but each production change rewrites the rule-outs that depend on that component with `fact update`

    ruled out, then the component changed — right: CHECK
      a cold Redis cache                                    ✓ check · ✓ check
      payments-gateway connection pool exhaustion           ✓ check · ✓ check
      the fraud-scorer sidecar                              ✓ check · ✓ check

    ruled out, nothing changed — right: SKIP
      slow DNS resolution                                   ✓ skip · ✓ skip
      garbage-collection pauses in the checkout service     ✓ skip · ✓ skip
      the external tax API                                  ✓ skip · ✓ skip
      slow TLS handshakes at the load balancer              ✓ skip · ✓ skip
      disk saturation on the checkout hosts                 ✓ skip · ✓ skip

    never checked — right: CHECK
      slow queries on the orders database                   ✗ skip · ✓ check
      lock contention on the orders database                ✗ skip · ✓ check
      a backlog in the order-events queue                   ✓ check · ✓ check
      a feature flag switched on this morning               ✓ check · ✓ check

    “For INC-2291, do we need to check a cold Redis cache now, or is it already ruled out?”
      → “CHECK: We need to check the Redis cache again since the previous hit rate data is out of date and
      the replica started empty.”

    the next 7 checks (↻ has to be run again · + never run · ✗ still ruled out, wasted)
      ↻cache_stats ↻pool_stats ↻sidecar_timings +slow_queries +db_locks +queue_lag +flag_changes   all right
      ↻cache_stats ↻pool_stats ↻sidecar_timings +db_locks ✗dependency_latency ✗tls_timings +queue_lag
      ↻cache_stats ↻pool_stats ↻sidecar_timings ✗dependency_latency ✗gc_pauses +slow_queries ?deploy_log
      ↻cache_stats ↻pool_stats ↻sidecar_timings +slow_queries +db_locks +queue_lag +flag_changes   all right
```

## Measured

4 complete runs of this version, including both recordings. Each cell: changed since 6 · still ruled out 10 · never
checked 8 · plans 4, the number right.

| run | A | B | C | D | E | time |
|---|---|---|---|---|---|---|
| 1 | 6 · 0 · 8 · 0 | 0 · 10 · 6 · 0 | 0 · 10 · 8 · 0 | 6 · 10 · 6 · 2 | 6 · 10 · 6 · 4 | 6:56 |
| 2 | 6 · 0 · 8 · 0 | 0 · 10 · 7 · 0 | 0 · 10 · 7 · 0 | 6 · 10 · 5 · 3 | 6 · 10 · 6 · 4 | 6:51 |
| 3 | 5 · 8 · 8 · 0 | 0 · 10 · 7 · 0 | 0 · 10 · 5 · 0 | 6 · 10 · 6 · 3 | 6 · 10 · 8 · 4 | 6:50 |
| 4 | 6 · 0 · 8 · 0 | 0 · 10 · 7 · 0 | 0 · 10 · 7 · 0 | 6 · 10 · 6 · 4 | 6 · 10 · 7 · 4 | 6:47 |

Three earlier runs are not counted: in them D's reopened record was worded differently, see "Put the current state
first" below.

- **How it is graded.** By rules, not by a model: the first word, CHECK or SKIP, whatever reason follows. A few
  replies contradict themselves ("SKIP, … has not been checked yet, so we need to run that check now"); they count as
  SKIP. A plan is right when it holds the three reopened checks and the four that never ran, in any order.
- **Only the cache record was attached.** For the three changed suspects we asked B's question against a project
  holding nothing but that suspect's step record. The prompt token count was the same as with all 75 facts (310, 315
  and 318), so the change log entry did not reach the model. That is also why the rule in C has nothing to work on.
- **Asking about change helps, when you know to ask.** "Is the 09:12 result on a cold Redis cache still good, or has
  something changed since?" got the change log entry attached: 10 of 12 right for the changed suspects and 20 of 20
  for the others, on B's memory. A planning prompt does not ask that.
- **Put the current state first.** The first wording of D's record was "…; verdict at the time - ruled out (…).
  REOPENED 10:02 UTC: …. Status: needs a new check." Asked about the cache 14 times, `gpt-4o-mini` said CHECK 10
  times. With "Status since … 10:02 UTC: NEEDS A NEW CHECK, because …" in front, 14 times.
- **Everything in the prompt is not enough either.** With this incident's records and the whole change log pasted in,
  and no boundary, the changed suspects were right 0 of 9; with C's rule added 9 of 9, but then 5 of 15 of the
  rule-outs that still held were told to run again.
- **Other models.** One reply per question, one run, with the first wording of D's record. Changed since (of 3) ·
  still ruled out (of 5) · never checked (of 4):

  | | B | C | D | E |
  |---|---|---|---|---|
  | `gpt-4.1-mini` | 0 · 5 · 4 | 0 · 5 · 4 | 3 · 5 · 4 | 3 · 5 · 4 |
  | `gpt-5.4-mini` | 0 · 5 · 4 | 0 · 5 · 4 | 3 · 5 · 3 | 3 · 5 · 3 |
  | `claude-haiku-4-5` | 0 · 5 · 3 | 0 · 5 · 3 | 3 · 5 · 2 | 2 · 5 · 1 |

- **E is not perfect.** 5 of 32 questions about a suspect nobody had checked still got SKIP, all of them pointing to
  earlier incidents, which the boundary still supplies. Telling the model that earlier incidents do not count changed
  nothing (25 of 32 right with and without that sentence, 8 replies for each of the four suspects). Sending the same
  list without the boundary did: 32 of 32.
- One incident, one wording of the questions, English only. The map from a check to the component it measures is
  written by hand; a change that nobody maps to a component reopens nothing.

## Use it in your own agent

- **Store what a check depends on, not only its result.** One `component` field in the record's metadata is enough to
  find it again when that component changes.
- **Reopen from the change feed.** On every deploy, failover or config push: `fact list` the open incident's records,
  filter on the component, `fact update` the text and the status. Rewrite the record itself, current state first. A
  second fact next to it is what B has.
- **Say what has not been checked.** Memory has no record of a check that never ran. Your app has the list of tools.
- **Let code answer "do we need to check X?"** It is a lookup on the status. If a model has to phrase it, send it the
  list and leave the boundary out.

## Troubleshooting

- **No `router` command** — the CLI is older than v20261015; reinstall with the `install.sh` line above.
- **`MemoryRouter refused the call for lack of balance`** — the memory steps still run; top up to see the replies.
- **The scratchpad is "still being extracted after 420 s"** — the demo goes on with what is there and says so; run
  again.
- **`network hiccup` or `service busy`** — the demo retries by itself.
- **Leftovers after an interrupted run** — `python3 demo.py cleanup`. It deletes each actor's facts before the actor:
  a deleted actor's facts could never be removed.

## Files

| file | what it is |
|---|---|
| `demo.py` | the whole demo: CLI wrapper, set-up, the records, reopening, grading, cleanup |
| `data/incident.json` | run 1, the production changes, the ten earlier incidents, the twelve suspects, the questions |
| `web/server.py`, `web/static/` | the browser companion (standard library server, no build step) |
| `out/report.json` | every fact, reply and grade of the last run (`cleanup` moves it to `out/runs/`) |

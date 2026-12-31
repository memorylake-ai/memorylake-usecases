# Per-tenant memory for multi-tenant agent platforms

A runnable version of the MemoryLake use case
[*Build Multi-Tenant Agent Platforms on Memory Sharding That Actually Isolates*](https://www.memorylake.ai/en/usecase/memory-sharding-for-multi-tenant-agent-platforms),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli).

**The problem.** *Tenant A's memory must never appear in Tenant B's context*, and when a tenant leaves, everything the agent
learned for them has to go. The page promises **per-tenant namespaces, default-deny across tenants, zero cross-tenant leakage
enforced at the retrieval boundary, and deletion per tenant.** This demo gives each tenant a **workspace** and tests each promise
with a count you can read off the output.

> **Changed on 2027-01-01.** When this demo was first published (October 2026), `workspace delete` left the tenant's project (its
> documents still downloadable) and its boundary behind, and the demo deleted them by hand. That is fixed: they now go with the
> workspace. The demo was rebuilt around what still goes wrong: tenants sharing one workspace, and a deleted scope that is still
> being used.

**What this demo shows.** Relaybench (fictional) hosts one support agent, **Relay**, for three companies: Harbor Dental, Kestrel
Freight and Nimbus Yoga. Each tenant gets its own workspace with its own project, two policy documents, two pinned rules and a
real support conversation. Sam Ortiz is a customer of two of them.

1. **The same question in every tenant, a 3 × 3 leak matrix.** *"What is the refund policy, who handles escalations, and how does
   this customer want to be contacted?"* is asked inside each workspace. Every hit is scanned for every tenant's marker words
   (`whitening`, `front desk` … / `pallet`, `dispatch desk` … / `class credit`, `studio manager` …; the lists are disjoint).
   Diagonal: each tenant finds its own answer. Off the diagonal: **0**.
2. **The shortcut leaks.** The same three tenants as three projects in **one** workspace, with the same rules and preferences.
   Each agent passes only its own project and its own customer, and there are still **2 cross-tenant hits**: Harbor Dental's agent
   is handed Sam's Kestrel Freight preference, and the other way round. A person's memory belongs to the workspace, not to a
   project. And when Nimbus Yoga leaves, `proj delete` removes its rules but **not what was remembered about its customer**.
3. **One person, two tenants, two memories.** With a workspace each, Sam has **one actor id** and two separate memories: SMS only
   inside Harbor Dental, phone calls on weekdays inside Kestrel Freight. Shared fact ids: **0**.
4. **Default-deny.** Code running for Harbor Dental names Kestrel Freight's project id, or a person who is not Harbor's customer:
   **refused, 4 of 4**. A request that mixes Harbor's project with Kestrel's is **refused whole**.
5. **Offboarding is one command, then two leftovers and one trap.** `workspace delete` refuses a wrong `--confirm` name. With the
   exact name, the demo then asks for the workspace, facts, search, project, document download, conversation and boundary **by the
   id each had**: all `404`, and the other two tenants keep the same fact ids. Still there, because they are team-level: the
   **Library folder** with the original files and the customer's **actor**. The trap: a chat widget that keeps sending the deleted
   boundary to the Memory Router **gets no error**. The model answers without memory, and makes something up.

**Watch it run** (real recordings, unedited):
[CLI demo, 8:59](https://github.com/memorylake-ai/memorylake-usecases/releases/download/tenant-memory-v2/tenant-memory-cli-demo.mp4) · [Web companion demo, 9:39](https://github.com/memorylake-ai/memorylake-usecases/releases/download/tenant-memory-v2/tenant-memory-web-demo.mp4)

## Prerequisites

1. **A MemoryLake account and API key.** Sign up at [app.memorylake.ai](https://app.memorylake.ai),
   open **API Keys**, create a key and copy it. Details: [Authentication and API Keys](https://docs.memorylake.ai/authentication).
2. **The `memorylake` CLI, v20261013 or later** (`workspace delete` arrived in that release):

   ```bash
   curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
   ```

   On Windows (PowerShell):

   ```powershell
   irm https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.ps1 | iex
   ```
3. **Python 3.9+** (standard library only).

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/tenant-memory

export MEMORYLAKE_API_KEY=sk-…
python3 demo.py
```

A run takes about 6–8 minutes; most of it is creating the workspaces, importing the documents and turning the three conversations
into memory. It makes three short gpt-4o-mini calls through the Memory Router; without balance for them, that part is skipped.

With `MEMORYLAKE_API_KEY` set, the demo logs into its own CLI profile under `./.memorylake-demo/`
(git-ignored) and leaves `~/.memorylake` alone. Without it, it uses your existing `memorylake auth login`.

**The demo creates four workspaces** (`Harbor Dental (Relaybench demo)` and so on, custom ids `mlu-tnt-harbor` …, plus one for the
shared-workspace comparison, deleted again in the same step) and works only inside them; it never reads or writes your existing workspaces. `cleanup` deletes them.

| | |
|---|---|
| `MEMORYLAKE_BASE_URL` | API endpoint; default global, China is `https://app.memorylake.cn/openapi/memorylake` |
| `python3 demo.py --reset` | Delete everything the demo created first, then run the story |
| `python3 demo.py matrix` | Ask the question again in every tenant that still has a workspace (reads only) |
| `python3 demo.py cleanup` | Delete the demo's workspaces (with everything in them), its Library folders and its actors |
| `--show-json` | Print the raw JSON the CLI returns |

**Re-running picks up where it left off.** Workspaces, projects and conversations are found by `custom_id`, the Library folders by
name, so a second run reuses Harbor Dental and Kestrel Freight as they are. Nimbus Yoga was offboarded at the end of the last run,
so it is provisioned again from scratch and offboarded again.

## Or run it in the browser

```bash
python3 web/server.py        # http://127.0.0.1:8768 — standard library only
```

Paste the key, press **Run demo**, and follow the eight steps: the three tenants, the leak matrix, the same matrix with everybody in
one workspace, Sam's two memories side by side, the refused requests, and the offboarding checklist. **Ask** searches inside one
tenant and marks every hit with the tenant markers it contains. The terminal drawer shows every `memorylake` command as it runs.

![Web companion — all three tenants in one workspace: 2 cross-tenant hits, and a customer's memory left after proj delete](https://github.com/memorylake-ai/memorylake-usecases/raw/main/tenant-memory/web/screenshot-shared.png)

![Web companion — offboarding: every id answers 404, the other tenants unchanged](https://github.com/memorylake-ai/memorylake-usecases/raw/main/tenant-memory/web/screenshot-offboard.png)

[Watch the web companion demo (mp4, 9:39)](https://github.com/memorylake-ai/memorylake-usecases/releases/download/tenant-memory-v2/tenant-memory-web-demo.mp4).

## What happens, step by step

### 1. Connect

`auth login --api-key` into the isolated profile, a check that the CLI has `workspace delete`, and `team get`.

### 2. Provision — one workspace per tenant

```bash
memorylake actor create --custom-id mlu-tnt-sam --display-name 'Sam Ortiz' --description '…' --tags demo
memorylake workspace create --name 'Harbor Dental (Relaybench demo)' --custom-id mlu-tnt-harbor --description '…'
memorylake actor bind --actor <relay> --workspace <harbor ws>        # and Sam
memorylake proj create --name 'Harbor Dental support KB' --custom-id mlu-tnt-harbor-kb --description '…' --workspace <harbor ws>
memorylake lib mkdir mlu-tnt-harbor --parent MY_SPACE --on-conflict deny
memorylake lib upload data/docs/harbor/contact-policy.md --parent <folder> --on-conflict deny     # and refund-policy.md
memorylake proj doc import --project <harbor kb> --wait <item> <item> --workspace <harbor ws>
memorylake boundary create --name 'Relay for Harbor Dental' --custom-id mlu-tnt-harbor-relay --projects <harbor kb> --workspace <harbor ws>
```

Actors are team-wide identities; **binding** one to a workspace lets it hold memory there, separately in each workspace. Relay is
bound to all three, Sam to Harbor and Kestrel, Priya Nair to Nimbus only. The boundary is the tenant's saved scope, the store
identifier its tools and the Memory Router connect with (see [mcp-scope-memory](../mcp-scope-memory/)).

### 3. Write memory

```bash
memorylake fact add --project <harbor kb> 'Harbor Dental refunds unused whitening kits in full within 14 days of purchase.' '…' --workspace <harbor ws>
memorylake conv create --custom-id mlu-tnt-harbor-sam-session --project <harbor kb> --actors <sam>,<relay> --kind DIRECT --name '…' --workspace <harbor ws>
memorylake conv msg append <conv> --actor <sam> --custom-id turn-01 --timestamp 2026-10-06T15:00:45Z --text '…' --workspace <harbor ws>
memorylake fact add --actor <sam> 'Sam Ortiz wants Harbor Dental appointment reminders by SMS only, never phone calls.' --workspace <harbor ws>
memorylake conv cook-status <conv> --workspace <harbor ws>
```

Nothing in these commands names a "tenant": the `--workspace` flag is the whole routing decision.

### 4. Isolation — the leak matrix

```bash
memorylake search '<the question>' --projects <harbor kb> --actors <relay>,<sam> --types fact --top-k 10 --workspace <harbor ws>
memorylake search '<the question>' --projects <harbor kb> --actors <relay>,<sam> --types document --top-k 5 --workspace <harbor ws>
```

```
  hits containing markers of →        Harbor Dental   Kestrel Freight       Nimbus Yoga
  asked inside Harbor Dental                    7 ✓               0 ✓               0 ✓
  asked inside Kestrel Freight                  0 ✓               8 ✓               0 ✓
  asked inside Nimbus Yoga                      0 ✓               0 ✓               9 ✓

  cross-tenant hits: 0   ·   every tenant found its own answer: yes
```

A search has to name its scope (`--projects` / `--actors`); one that names neither returns nothing, not "everything in the
workspace". The diagonal is the positive control: the scan does find markers when they are there.

### 5. The shortcut: everybody in one workspace

```bash
memorylake workspace create --name 'All tenants in one workspace (Relaybench demo)' --custom-id mlu-tnt-shared --description '…'
memorylake proj create --name 'Harbor Dental (shared workspace)' --custom-id mlu-tnt-shared-harbor --workspace <shared ws>   # and two more
memorylake fact add --project <harbor project> '…' '…' --workspace <shared ws>
memorylake fact add --actor <sam> 'Sam Ortiz wants Harbor Dental appointment reminders by SMS only, never phone calls.' --workspace <shared ws>
memorylake search '<the question>' --projects <harbor project> --actors <sam> --types fact --top-k 10 --workspace <shared ws>
memorylake proj delete <nimbus project> --workspace <shared ws>
memorylake fact list --actors <priya> --workspace <shared ws>
```

```
  hits containing markers of →       Harbor Dental   Kestrel Freight       Nimbus Yoga
  asked for Harbor Dental                      3 ✓               1 ✗               0 ✓
  asked for Kestrel Freight                    1 ✗               3 ✓               0 ✓
  asked for Nimbus Yoga                        0 ✓               0 ✓               3 ✓

  cross-tenant hits: 2
    Harbor Dental's agent was handed: Sam Ortiz wants Kestrel Freight shipment updates by phone call, weekdays only.
    Kestrel Freight's agent was handed: Sam Ortiz wants Harbor Dental appointment reminders by SMS only, never phone calls.

  · still stored after `proj delete`: Priya Nair wants Nimbus Yoga messages by email; her home studio is Oakland.
```

This comparison holds only the pinned rules and preferences, no documents or conversations. The leak needs a person who is a
customer of two tenants; giving that person one actor per tenant avoids it, at the cost of getting the actor id right in every
call. With a workspace per tenant, `--workspace` alone decides.

### 6. One person, two tenants

```bash
memorylake fact list --actors <sam> --workspace <harbor ws>
memorylake fact list --actors <sam> --workspace <kestrel ws>
```

```
  inside Harbor Dental's workspace — 3 fact(s) on Sam Ortiz:
    - Sam Ortiz's teeth are sensitive after whitening. (as of 2026-10-06)
    - Sam Ortiz wants Harbor Dental appointment reminders by SMS only, never phone calls.
    …
  inside Kestrel Freight's workspace — 4 fact(s) on Sam Ortiz:
    - The user is from Ortiz Supply. (as of 2026-10-08)
    - Sam Ortiz wants Kestrel Freight shipment updates by phone call, weekdays only.
    …

  shared fact ids between the two views: 0   ·   facts mentioning the other tenant: 0
```

The two preferences contradict each other (SMS only vs. phone calls), and neither tenant's agent ever sees the other one.

### 7. Default-deny

```
  · search Kestrel Freight's project: refused ✓  Project '…' does not belong to workspace '…' [INVALID_ARGUMENT]
  · search Harbor Dental + Kestrel Freight together: refused ✓  Project '…' does not belong to workspace '…' [INVALID_ARGUMENT]
  · list Kestrel Freight's facts: refused ✓  Project not found with id: … [NOT_FOUND]
  · search Priya Nair's memory: refused ✓  Actor '…' is not bound to workspace '…' [INVALID_ARGUMENT]
```

`fact list` answers `NOT_FOUND`, not "forbidden": from inside Harbor Dental, Kestrel's project does not exist.

### 8. Offboard a tenant

```bash
memorylake router chat 'What happens to unused passes at Nimbus Yoga? Answer in one sentence.' --model gpt-4o-mini --boundary <nimbus boundary>
memorylake workspace delete <nimbus ws> --confirm 'Nimbus Yoga'                       # refused: not its exact name
memorylake workspace delete <nimbus ws> --confirm 'Nimbus Yoga (Relaybench demo)'
memorylake workspace get <nimbus ws>                                                  # 404, and so are the next six
memorylake fact list --projects <nimbus kb> --workspace <nimbus ws>
memorylake search 'refund policy' --projects <nimbus kb> --workspace <nimbus ws>
memorylake proj get <nimbus kb> --workspace <nimbus ws>
memorylake proj doc download --project <nimbus kb> <doc> --output - --workspace <nimbus ws>
memorylake conv msg list <conversation>
memorylake boundary get <nimbus boundary>
memorylake router chat 'What happens to unused passes at Nimbus Yoga? Answer in one sentence.' --model gpt-4o-mini --boundary <nimbus boundary>   # no error
memorylake lib delete <folder>
memorylake actor delete <priya>
```

```
  · refused ✓  refusing to delete `ws-…`: --confirm "Nimbus Yoga" does not match its name "Nimbus Yoga (Relaybench demo)"
  · deleted in 2.0s — the help says “its projects, documents and memories go with it”

  Is it gone? Ask for each thing by the id it had:
  · the workspace is gone: ✓ Workspace not found with id: ws-… [NOT_FOUND]
  · its facts are gone: ✓ Workspace not found with id: ws-… [NOT_FOUND]
  · its search is gone: ✓ Workspace not found with id: ws-… [NOT_FOUND]
  · its project is gone: ✓ Project not found with id: proj-… [NOT_FOUND]
  · its document refund-policy.md no longer downloads: ✓ Project not found with id: proj-… [NOT_FOUND]
  · its conversation is gone: ✓ Conversation not found with id: conv-… [NOT_FOUND]
  · its boundary is gone: ✓ Boundary not found with id: bnd-… [NOT_FOUND]
  · Harbor Dental untouched: ✓ 5 fact(s), same ids as before
  · Kestrel Freight untouched: ✓ 7 fact(s), same ids as before
```

Nimbus Yoga's rule says unused passes *become class credits valid for 12 months*. The same question before and after the delete:

```
  with the boundary     104 prompt tokens   Unused passes at Nimbus Yoga convert into class credits that are valid for 12 months.
  deleted boundary       21 prompt tokens   Unused passes at Nimbus Yoga typically expire after a certain period, so it's recommended to use them before their expiration date.
```

21 tokens is what the same call costs with no memory at all. So nothing leaks, but the caller is not told either: switch the
tenant off in your own app, or call `boundary get` first and stop on `404`.

The demo keeps the ids of the workspaces it deletes in `.memorylake-demo/offboarded.json`, so `cleanup` can also remove what
earlier versions of the service left under them. The team's default workspace cannot be deleted at all.

## Measured

7 complete runs on 2027-01-01 with CLI v20261230 (from the CLI, including a resume and a `--reset`; from the web companion; and the
two recordings):

| | every run |
|---|---|
| one workspace per tenant: cross-tenant hits | **0** (7 of 7); each tenant's own hits: Harbor 6–10, Kestrel 7–8, Nimbus 5–9 |
| one shared workspace: cross-tenant hits | **2** (7 of 7) |
| one shared workspace, after `proj delete`: facts left on the departed tenant's customer | **1** of 1 (7 of 7) |
| Sam, one workspace per tenant: shared fact ids | **0** (7 of 7) |
| default-deny | **refused 4 of 4** (7 of 7) |
| `workspace delete` | 1.9–2.5 s; all seven ids answer `404` (7 of 7); the other tenants keep the same fact ids (7 of 7) |
| Memory Router with the deleted boundary | no error (7 of 7), 21 prompt tokens, the same as with no memory; the 12-month rule missing from 7 of 7 answers |

A separate probe repeated the by-id reads 25 seconds after a delete: still `404`. It also reused the deleted project's and
boundary's custom ids in another workspace, which worked.

## What this demo does not show

- **Per-tenant API keys.** Every key a team creates acts as the team owner (`caller_role: tenant_owner`) and can open any
  workspace, so "auth scoped per tenant" is your platform's routing: it picks the `--workspace` for each request. Keep that choice
  in one place in your code.
- **A per-tenant audit trail.** `audit-log list` (new in v20261013) records management events (API keys, members, billing);
  creating or deleting a workspace, and reading or writing memory, did not appear in it.
- **Sharding.** Workspaces are the isolation unit you can see; how the service places them on storage is not visible through
  the API.

## Wiring it into your own platform

- **One workspace per tenant, created at signup** (`workspace create --custom-id <your tenant id>`), and every memory call carries
  `--workspace`. Find it again by `workspace get <tenant id> --by-custom-id`.
- **End users are actors; bind each to the tenants they belong to.** A person who is a customer of two tenants can be one actor
  with two separate memories, or two actors: either way nothing crosses.
- **Offboarding is three deletes.** `workspace delete --confirm <name>`, the tenant's Library files, and the actors that belonged
  only to that tenant. Check each with a read that should now 404 or come back empty.
- **Stop calls for a departed tenant yourself.** The Memory Router does not reject a deleted boundary, so the request must not leave
  your app: turn the tenant off before deleting, and treat a `404` from `boundary get` as "do not answer".
- **Never pick "the first workspace" from `workspace list`.** It is sorted newest first. Look workspaces up by custom id; for the
  team's own default workspace, use custom id `_sys_default_workspace`.

## If something goes wrong

- **`this demo needs memorylake workspace delete`**: the installed CLI is older than v20261013; reinstall with the command above.
- **`DRIVE_ITEM_CONFLICT` on `lib mkdir`**: a folder `mlu-tnt-<tenant>` exists that the demo could not find. Run
  `python3 demo.py cleanup`.
- **Facts in Spanish (or another language)**: the extractor sometimes writes facts in another language. Each tenant's markers
  include its own name (Harbor, Kestrel, Nimbus), which survives translation, so the matrix still counts them.
- **A ✗ in the matrix off the diagonal**: a hit inside one tenant mentions another tenant's marker word. That would be a real
  leak; the demo prints it rather than hiding it. It has not happened in any run so far.
- **`tls handshake eof` / `could not connect`**: a dropped connection. Read-only commands retry four times; creates check whether
  the call went through before retrying. Otherwise run again; it picks up where it left off.

## Files

```
demo.py                  the runner; prints every CLI command it runs (and emits events for the web app)
data/tenants.json        the platform, the three tenants (rules, marker words, people, one conversation each), the question
data/docs/<tenant>/      two policy documents per tenant (Markdown, ASCII)
web/server.py            local web companion (stdlib HTTP server + Server-Sent Events over demo.py)
web/static/              the page — no build step
out/                     result.json of the last run (git-ignored)
```

The platform, its tenants and everyone in them are fictional.

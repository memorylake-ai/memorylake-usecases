# Win rate memory: every number on the chart is in memory — nothing says whose they are

A runnable version of the MemoryLake use case
[*Give Strategy Teams AI That Builds Cumulative Competitor Knowledge*](https://www.memorylake.ai/en/usecase/ai-memory-for-competitive-intelligence),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 6:22](https://github.com/memorylake-ai/memorylake-usecases/releases/download/win-rate-memory-v2/win-rate-memory-cli-demo.mp4) · [Web, 7:00](https://github.com/memorylake-ai/memorylake-usecases/releases/download/win-rate-memory-v2/win-rate-memory-web-demo.mp4)
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/win-rate-memory-v2); GitHub serves them as downloads).

**The problem.** The sales team at Lumen Fieldworks keeps its competitive-intelligence pack in shared memory, so that
a rep's assistant can answer *"what was Halvard's win rate against us in May?"* from it. The pack is six charts
exported from the team's slides — one rival, one year, one line, every point labelled. On the slide, *"Halvard win
rate in head-to-head deals, 2026"* is a text box above the chart. The export saves the chart, and the title stays
behind. The files are called `ci-pack-p1.pdf` … `ci-pack-p6.pdf`.

MemoryLake's index reads every value off every chart. This is what it holds for page 2:

```
chart item, text read off it:  50 ⏎ 40 ⏎ … ⏎ Jan ⏎ Feb ⏎ Mar ⏎ Apr ⏎ May ⏎ Jun ⏎ Jul ⏎ Aug ⏎ 31.4 ⏎ 29.8 ⏎ 33.1 ⏎ 35.6 ⏎ 34.2 ⏎ 37.9 ⏎ 36.5 ⏎ 39.2
chart item, summary:           The line chart shows monthly percentages from January through August, with values fluctuating
                               but trending upward overall. …
```

All 48 numbers of the pack are in memory, and not one of them belongs to anybody. Asked about Halvard in May 2026,
nothing in the project mentions Halvard and MemoryRouter attaches nothing: the prompt is 76 tokens long, the same as
without a boundary. The assistant answers *"I do not have information on Halvard's head-to-head win rate against us in
May 2026."*

**What fixes it.** Give the numbers an owner, in either of two places:

- **The file name.** The same bytes stored as `halvard-win-rate-2026.pdf`. What the index reads off the chart is
  as anonymous as before, but the file name is matched with it and travels with every attached entry.
- **A title inside the chart.** Drawn in the chart instead of on the slide, it is read together with the values. The
  file can then keep its export name.

| over 9 runs | right | wrong | incomplete | no figure |
|---|---|---|---|---|
| as exported (`ci-pack-p2.pdf`, no title in the chart) | 0/162 | 0 | 0 | 162 |
| named files (`halvard-win-rate-2026.pdf`, no title in the chart) | 161/162 | 0 | 0 | 1 |
| titled charts (`ci-pack-v2-p2.pdf`, title in the chart) | 162/162 | 0 | 0 | 0 |

> **Changed on 2026-12-31.** The first version of this demo (October 2026) stored charts that *had* their titles
> inside. At the time the index split one title off into a paragraph and misread the year in another, and the README
> said a file name was needed even then. The index now reads all six titles correctly and those charts are answered
> under any name, so the demo was rebuilt around the case that still fails: a chart with no title in it.

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI, **v20261015 or later** (`memorylake router` is new in that release):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key: sign up at [app.memorylake.ai](https://app.memorylake.ai), open **API Keys**, create one.
- MemoryRouter calls are billed to your MemoryLake balance: 72 calls per run, about 42,000 prompt + 10,000 reply
  tokens. With no balance the demo stops after step 4 and says so.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/win-rate-memory
export MEMORYLAKE_API_KEY=sk-...          # logs into an isolated profile under .memorylake-demo/
python3 demo.py                           # about 5 minutes
python3 demo.py page 2                    # read-only: chart 2 as the index holds it in all three projects
python3 demo.py cleanup                   # delete everything the demo created
```

China region: also `export MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`.
Everything the demo creates is prefixed `mlu-wrm-`; every run starts over.

## Or run it in the browser

```bash
python3 web/server.py                     # opens http://127.0.0.1:8765
```

Paste the key, press **Run demo**. The page follows the run step by step: the six charts without and with their
titles, each one as the index holds it, the questions through each boundary with the checker's copy of what was
attached, and a scoreboard. **Page** looks up one chart in all three projects without a model call. A terminal drawer
shows every `memorylake` command as it runs. **Clean up** removes it all.

| | |
|---|---|
| ![](web/screenshot-index.png) | ![](web/screenshot-exported.png) |
| ![](web/screenshot-named.png) | ![](web/screenshot-score.png) |

## What happens, step by step

### Steps 2–3: three projects, three boundaries, one pack

```
  Competitive intelligence pack, September 2026 — six charts, one rival and one year each, every point labelled:
    page 1  Halvard  2025  Jan 22.4  Feb 23.9  Mar 21.7  Apr 24.8  May 26.1  Jun 25.3  Jul 27.4  Aug 28.0
    page 2  Halvard  2026  Jan 31.4  Feb 29.8  Mar 33.1  Apr 35.6  May 34.2  Jun 37.9  Jul 36.5  Aug 39.2
    …
    on the slide, the rival and the year are in the title, a text box above the chart; the export saves the chart without it

  project “as exported” — the charts without their titles, under the names the slide export gave them:
    ci-pack-p1.pdf, ci-pack-p2.pdf, ci-pack-p3.pdf, ci-pack-p4.pdf, ci-pack-p5.pdf, ci-pack-p6.pdf
  project “named files” — the same files, each named for its rival, metric and year:
    halvard-win-rate-2025.pdf, halvard-win-rate-2026.pdf, brisk-win-rate-2025.pdf, …
  project “titled charts” — the charts with their titles drawn in, under export names again:
    ci-pack-v2-p1.pdf, ci-pack-v2-p2.pdf, …

$ memorylake lib upload data/halvard-win-rate-2025-untitled.pdf --name mlu-wrm-ci-pack-p1.pdf --on-conflict overwrite
$ memorylake proj doc import --project proj-… sc-…:inode-… … --wait --workspace ws-…
```

Every number in the pack is different and none is an axis label, so a number in an answer points at exactly one chart
and month. The charts are generated by `data/make_pages.py` (matplotlib; the demo itself does not need it).

### Step 4: the charts in the index

`search --types document` returns what the index holds for each chart. The same six files give the same reading under
either name; only the charts with a title in them say whose numbers they are:

```
  what the index holds, per project:
    as exported    48 of 48 values read  ·  the chart item names its rival and year on 0 of 6 charts
    named files    48 of 48 values read  ·  the chart item names its rival and year on 0 of 6 charts
    titled charts  48 of 48 values read  ·  the chart item names its rival and year on 6 of 6 charts
```

### Steps 5–7: ask through MemoryRouter

Six questions a rep asks — three single figures, two year-on-year comparisons, which rival is ahead — through each
boundary, each answered three times (`gpt-4o-mini`, temperature 0). A checker call (`claude-haiku-4-5`) copies out
what it was given. As exported:

```
$ memorylake router chat "What was Halvard's head-to-head win rate against us in May 2026?" --model gpt-4o-mini --max-tokens 200 --temperature 0 --body out/body.json --boundary bnd-…

  Q1  What was Halvard's head-to-head win rate against us in May 2026?
      on the pages: Halvard May 2026: 34.2%  (page 2)
      checker: wrote NONE (the prompt sizes below say whether anything was attached)
      answers · · ·   (prompt 76 · 76 · 76 tokens)   e.g. “I do not have information on Halvard's head-to-head win rate against us in May 2026.”
```

76 tokens is the question and the system prompt alone. The other questions about one rival go the same way. The one that names all three rivals gets charts attached, and
it does not help, because none of them says which rival it is. (The checker is a separate call and is not proof on its
own: when it writes NONE, go by the prompt sizes.)

```
  Q5  Which competitor had the highest head-to-head win rate against us in July 2026 (Halvard, Brisk or Ostrava), and what was it?
      on the pages: Jul 2026: Halvard 36.5% · Brisk 24.9% · Ostrava 24.6% → Halvard  (pages 2, 4, 6)
      checker: wrote NONE (the prompt sizes below say whether anything was attached)
      answers · · ·   (prompt 2,019 · 1,994 · 1,674 tokens)   e.g. “I do not have information regarding head-to-head win rates against competitors for July 2026.”
```

Under the named files:

```
  Q1  What was Halvard's head-to-head win rate against us in May 2026?
      on the pages: Halvard May 2026: 34.2%  (page 2)
      checker: attached p2 (Halvard 2026) as “halvard-win-rate-2026.pdf”: 8/8 values, the text names neither
               rival nor year
      answers ✓ ✓ ✓   (prompt 480 · 455 · 480 tokens)   e.g. “Halvard's head-to-head win rate against us in May 2026 was 34.2% (mlu-wrm-halvard-win-rate-2026.pdf).”
```

And with the titles drawn in, under export names:

```
  Q1  What was Halvard's head-to-head win rate against us in May 2026?
      on the pages: Halvard May 2026: 34.2%  (page 2)
      checker: attached p2 (Halvard 2026) as “ci-pack-v2-p2.pdf”: 8/8 values, the text names its rival and year
      answers ✓ ✓ ✓   (prompt 418 · 418 · 443 tokens)   e.g. “Halvard's head-to-head win rate against us in May 2026 was 34.2%.”
```

Grading: a single figure is right if the first figure in the reply is the asked one; a comparison needs both years'
figures (or one and the change) and no other figure; "which rival is ahead" needs the right rival and its figure.
Every wrong figure is traced to the chart and month it came from. A reply that says it was not given the figure is
counted as "no figure" — the honest failure.

### The read-only subcommand

`python3 demo.py page 2` shows one chart as the index holds it in all three projects, next to the numbers on it —
searches only, no model call.

## Measured

Over **9 runs** (including the two recorded for the videos; 162 answers per boundary), CLI v20261230, 2026-12-31. By question:

| | as exported | named files | titled charts |
|---|---|---|---|
| Q1 Halvard May 2026 | 0/27 | 27/27 | 27/27 |
| Q2 Ostrava March 2025 | 0/27 | 26/27 | 27/27 |
| Q3 Brisk June 2026 | 0/27 | 27/27 | 27/27 |
| Q4 Halvard Aug 2025 vs Aug 2026 | 0/27 | 27/27 | 27/27 |
| Q5 who was ahead in July 2026 | 0/27 | 27/27 | 27/27 |
| Q6 Ostrava Jan 2025 vs Jan 2026 | 0/27 | 27/27 | 27/27 |

- **The index** read all 48 values in every import we have a report for. The chart item named the rival and the year on 0 of 6 charts without
  a title and on 6 of 6 with one, every time.
- **Prompt tokens** (8 runs; one run's report was not kept). Q1–Q3, one rival and one month: 76–166 as exported, 387–489 with
  named files, 390–496 with titled charts. The same questions without a boundary are 76. Q5, which names all three
  rivals: 1,442–2,019 as exported, and still no answer.
- **As exported, a question about one rival got no chart** in 120 of 120 answer calls (Q1–Q4 and Q6). The checker is a separate call
  and was given charts in 1 of 40; it said none of them mentions the rival.
- **1 of the 162 answers under the named files** was "no figure"; its prompt was 466 tokens, so the chart had been attached.
- The account these runs used has personal notes of its own, and MemoryRouter attached one of them to 12 of those 120
  calls (*"The user wants each number to be cited with its source file"*). If your account has personal memory, you may see yours.
- What MemoryRouter attaches varies from run to run; these are totals over every run.

## Use it in your own app

- **Look at the file you upload, not the slide it came from.** A title in a slide's text box, a caption in the
  surrounding document, a folder name: none of it is in the exported chart.
- **Name files for what is in them.** `rival-metric-year.pdf` costs nothing and fixes charts you cannot redraw.
- **Or put the title in the chart** when you control how it is drawn. Do both if you can: people also read file names.
- **Check what the index read.** `memorylake search "<what the chart is about>" --projects <p> --types document`
  returns each chart's text and summary. If neither they nor the file name say what the chart is about, questions
  about it will not reach it.
- **Compare prompt tokens with and without the boundary.** The same count means MemoryRouter attached nothing. A
  checker call (`router messages … --system "<copy out everything above my request>"`) shows what it did attach; the
  demo's `read_attached()` parses it.

## Troubleshooting

- `this memorylake CLI has no 'router' command` — upgrade the CLI (v20261015 or later).
- `MemoryRouter refused the call for lack of balance` — the memory steps still run; top up to see the answers.
- `the documents are still processing after 6 minutes` — run again; the demo starts over.
- `search did not return the pages yet` — the index can lag a few seconds behind the import; run again.
- Leftovers from an interrupted run: `python3 demo.py cleanup` (everything is prefixed `mlu-wrm-`).

## Files

- `demo.py` — the whole demo (standard library only): CLI wrapper, setup, index view, MemoryRouter calls, the
  checker parser, grading, cleanup
- `data/pack.json` — the six charts' numbers, the three ways of storing them, the questions, the system prompt and the
  checker instruction
- `data/*-untitled.pdf` — the six charts as exported; `data/<rival>-win-rate-<year>.pdf` — the same charts with their
  titles (vector PDF); `data/*.png` — pictures of them for the web page
- `data/make_pages.py` — regenerates the charts from `pack.json` (needs matplotlib)
- `web/server.py`, `web/static/` — the browser companion (standard library HTTP + server-sent events)

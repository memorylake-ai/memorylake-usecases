# Deck chart memory: the numbers are in the deck file, not on the slide

A runnable version of the MemoryLake use case
[*Give Marketing Teams AI That Carries Campaign Context From Brief to Launch*](https://www.memorylake.ai/en/usecase/ai-memory-for-marketing-teams),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 6:35](https://github.com/memorylake-ai/memorylake-usecases/releases/download/deck-chart-memory-v2/deck-chart-memory-cli-demo.mp4) · [Web, 8:14](https://github.com/memorylake-ai/memorylake-usecases/releases/download/deck-chart-memory-v2/deck-chart-memory-web-demo.mp4)
([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/deck-chart-memory-v2); GitHub serves them as downloads).

**The problem.** A growth team keeps its monthly results where marketers keep them: in review decks, as native
PowerPoint charts. It saves the decks into shared memory so that everyone's assistant can answer from them. A native
chart carries its numbers in the `.pptx` itself — the chart XML caches every value, and an embedded workbook holds the
table — but a new chart starts out **without data labels**, so the slide shows bars and an axis.

MemoryLake's index looks at the slide. This is what it wrote about the cost-per-acquisition chart:

```
chart (figure item), caption:  … a bar chart with values from 0 to 100 for eight channels; Display is highest at about 89,
                               followed by Podcast at 64, Paid social at 57, Influencer at 50, Paid search at 47, Affiliate
                               at 31, Retargeting at 26, and Email at 13.
```

Those are bar heights judged by eye. The deck says $88.60, $64.10, $57.30, $49.70, $46.80, $31.40, $26.20 and $12.90.
Asked for the affiliate channel, the assistant answers *"The cost per acquisition for the affiliate channel in September
2026 was 31 USD."* Nothing tells the reader that this was an estimate.

The other deck is a conversion-rate chart with two bars per page, and what the index says about it changes from import
to import: in 16 of 21 imports the index gave no value, in 4 it gave one to eleven, and in 1 it read all twelve
correctly off the bars. Without a value the answer is *"The conversion rate of Larkhaven's Backpacks landing page in
September 2026 is not provided."*

**The habit that does not help.** Typing the numbers into the speaker notes "so search finds them". The notes are in the
file, but they are **not anywhere in the index**, and never in what MemoryRouter attached.

**What works**, either of two things:

- **Switch data labels on before saving the deck.** The index reads the printed values: 20 of 20.
- **For decks that already exist, read the numbers out of the file.** `read_deck()` in `demo.py` (standard library
  `zipfile` + XML, no PowerPoint, no export) takes each chart's cached series, and `chart_csv()` writes them as a CSV
  that goes into memory next to the deck.

| over 7 runs (126 answers each) | right | estimate | wrong | incomplete | no figure |
|---|---|---|---|---|---|
| **decks as saved** (no data labels) | **3/126** | 70 | 12 | 17 | 24 |
| the same decks, numbers in the speaker notes | **3/126** | 54 | 16 | 27 | 26 |
| the same decks, **data labels on** | **106/126** | 0 | 0 | 19 | 1 |
| decks as saved **+ chart data (CSV)** | **91/126** | 0 | 14 | 21 | 0 |

*Estimate* = the answer names the right bars, but at least one figure is only close to the deck's (within 10%).

> **Changed on 2026-12-31.** The first version of this demo (October 2026) stored decks whose bars *had* data labels. At
> the time the index kept 4 of the 20 printed values, and only the CSV made the answers right. The index now reads every
> printed label, so the demo was rebuilt around the chart that still fails: one without labels.

An estimate can also land on the wrong bar. In one run the index described the unlabelled slide with a range, *"the other
channels ranging from roughly $26 to $57"*. The assistant answered that affiliate cost *"approximately $26"* (that is
Retargeting; affiliate is $31.40) and put Influencer at $57 in the top three (that is Paid social), 3 times out of 3.

The labelled decks and the CSV do not reach 126 either, and that is not memory: with either one, the asked figures were
in what MemoryRouter attached in 84 of 84 readable checker calls. gpt-4o-mini had them and still slipped. Data labels
on: 19 on the under-$40 list (one or more channels left out), 1 that said no channel was under $40 (counted as no
figure). CSV: 21 on the under-$40 list (one or more channels left out), 14 on the biggest rise (Tents, +1.1 points,
instead of Jackets, +1.5).

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI **v20261015 or later** (`memorylake router` arrived in that release):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys).
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 96 calls
  (`gpt-4o-mini` answers, `claude-haiku-4-5` checker), about
  43,000 prompt + 12,000 reply tokens; the run prints the total. If the balance is empty, the router calls print the
  refusal and are skipped; the memory steps still run.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/deck-chart-memory
export MEMORYLAKE_API_KEY=sk-...
python3 demo.py                      # the whole story, about 5 minutes
python3 demo.py deck A               # one chart as the index holds it in each of the four projects
python3 demo.py cleanup              # delete everything the demo created
```

The key is used to log into an isolated CLI profile under `.memorylake-demo/` (git-ignored); your own
`~/.memorylake` is never touched. For the China endpoint also set
`MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. Every run starts over, and everything it
creates is prefixed `mlu-dcm-` (projects, boundaries, Library files). The decks are generated by
`python3 data/make_decks.py` (needs python-pptx and Pillow) from `data/campaign.json` and committed under `data/`;
the CSVs are written by the demo into `out/` on every run, read from the decks with the standard library.

## Or run it in the browser

```bash
python3 web/server.py                # opens http://127.0.0.1:8765
```

Paste the API key, press **Run demo**, and follow the steps on the left while the terminal drawer shows every
`memorylake` command as it runs. **Deck** shows one chart as the index holds it in each project. **Clean up**
removes everything.

| Step 4: the decks in the index | Step 5: the decks as saved |
|---|---|
| ![](web/screenshot-index.png) | ![](web/screenshot-as-saved.png) |
| **Step 8: decks + chart data** | **Step 9: scoreboard** |
| ![](web/screenshot-with-data.png) | ![](web/screenshot-score.png) |

## What happens, step by step

All output below is from one real run (long lines shortened with `…`).

### Steps 2–3: four projects, four boundaries, two decks

Larkhaven Outdoor (a fictional outdoor-gear brand) has two September review decks: A, cost per acquisition by channel
(8 bars); B, landing-page conversion rate, August vs September (6 × 2 bars). Every value is different, so a number in an
answer names exactly one bar.

```
$ memorylake proj create --name 'Larkhaven Outdoor — September review decks (deck as saved)' --custom-id mlu-dcm-as-saved --description 'Review decks…
$ memorylake boundary create --name 'Marketing assistant: deck as saved' --custom-id mlu-dcm-as-saved --projects proj-a31b55a642fe4640be60489f2d4293b…
  … the same for the other three

  Larkhaven Outdoor September 2026 growth review — two decks, one native chart each:
    deck-a-cpa.pptx                   chart A: Cost per acquisition by channel, September 2026 (USD) (no data labels)
                                      read_deck(): the chart XML caches 8 values — Paid search 46.8, Paid social 57.3, Affiliate 31.4, Display 88.6, Podcast 64.1, Influe…
    deck-a-cpa-notes.pptx             the same slide; speaker notes: “Chart data, for anyone searching later (September 2026): Paid search $46.80; Paid social $57.30;…” …
    deck-a-cpa-labelled.pptx          the same slide with data labels switched on
    deck-b-conversion.pptx            chart B: Landing-page conversion rate (%), August vs September 2026 (no data labels)
                                      read_deck(): the chart XML caches 12 values — Homepage 2.4/2.7, Tents 3.1/4.2, Backpacks 2.8/2.3, Jackets 1.9/3.4, Footwear 3.6/3.3…
    deck-b-conversion-notes.pptx      the same slide; speaker notes: “Chart data, for anyone searching later (August 2026 / September 2026): Homepage 2.4% / 2.7%; Ten…” …
    deck-b-conversion-labelled.pptx   the same slide with data labels switched on
  chart_csv() writes each chart's data, read out of the deck itself, as a CSV next to it:
    deck-a-cpa.pptx                →  deck-a-cpa-chart-data.csv          8 rows, 8 values, 589 bytes
    deck-b-conversion.pptx         →  deck-b-conversion-chart-data.csv   6 rows, 12 values, 497 bytes
  project “deck as saved”: deck-a-cpa.pptx, deck-b-conversion.pptx
  project “numbers in notes”: deck-a-cpa-notes.pptx, deck-b-conversion-notes.pptx
  project “data labels on”: deck-a-cpa-labelled.pptx, deck-b-conversion-labelled.pptx
  project “deck + chart data”: deck-a-cpa.pptx, deck-a-cpa-chart-data.csv, deck-b-conversion.pptx, deck-b-conversion-chart-data.csv
```

`read_deck()` follows the package's own relationships (presentation → slide → chart / notes slide) and reads the
cached `c:cat` / `c:val` points of every series; it checks that the decks hold exactly the values in
`data/campaign.json` before anything is uploaded.

### Step 4: the decks in the index — what MemoryLake keeps from each file

`search --types document` returns, for each file, everything the index holds. This is the text MemoryRouter can attach.
The description of a chart can land a little after the document is reported as processed; the demo waits for it.

```
  mlu-dcm-deck-a-cpa.pptx  (ppt_file · deck as saved · chart A)
    document summary:  This content refers to the cost per acquisition by channel for a specific month and
                       year, denoted in US dollars.
    chart (figure item), text read off it:  (empty)
    chart (figure item), caption:  Cost per acquisition by channel, September 2026 / (USD): A bar chart titled
                                   September 2026 compares eight channels, with costs ranging from about $13 for
                                   Email to about $89 for Display; Paid search is about $47, Paid social $57,
                                   Affiliate $31, Podcast $64, Influencer $50, and Retargeting $26.
    chart (figure item), summary:  This bar chart shows September 2026 cost per acquisition by channel in USD.
                                   Display has the highest cost at about $89, while Email is lowest at about $13.
                                   Podcast and Paid social are also relatively high, at about $64 and $57;
                                   Affiliate, Influencer, and Retargeting are lower, at about $31, $50, and $26.
                                   图中文字: September 2026 | 100 | 90 | 80 | 70 | 60 | 50 | 40 | 30 | 20 | 10 | 0 |
                                   Paid search | Paid social | Affiliate | Display | Podcast | Influencer | Email |
                                   Retargeting
    text on the slide:  Cost per acquisition by channel, September 2026 / (USD)
    values only estimated off the bar heights: 8; the furthest off: Display 89 (deck: 88.6)
    chart values that are anywhere in this text: 0 of 8

  mlu-dcm-deck-a-cpa-labelled.pptx  (ppt_file · data labels on · chart A)
    document summary:  This content refers to the cost per acquisition by channel for a specific month and
                       year, denoted in US dollars.
    chart (figure item), text read off it:  (empty)
    chart (figure item), caption:  Cost per acquisition by channel, September 2026 / (USD): A bar chart titled
                                   “September 2026” compares costs for eight channels, with values in USD ranging
                                   from $12.90 for Email to $88.60 for Display; the other values are Paid search
                                   $46.80, Paid social $57.30, Affiliate $31.40, Podcast $64.10, Influencer $49.70,
                                   and Retargeting $26.20.
    chart (figure item), summary:  This bar chart compares cost per acquisition across eight channels in September
                                   2026, in USD. Display is highest at $88.60, while Email is lowest at $12.90.
                                   Podcast is the next-highest at $64.10; Retargeting is the second-lowest at
                                   $26.20. 图中文字: September 2026 | $46.80 | $57.30 | $31.40 | $88.60 | $64.10 |
                                   $49.70 | $12.90 | $26.20 | 0 | 10 | 20 | 30 | 40 | 50 | 60 | 70 | 80 | 90 | 100
                                   | Paid search | Paid social | Affiliate | Display | Podcast | Influencer | Email
                                   | Retargeting
    text on the slide:  Cost per acquisition by channel, September 2026 / (USD)
    chart values that are anywhere in this text: 8 of 8  (46.8, 57.3, 31.4, 88.6, 64.1, 49.7, 12.9, 26.2)

  mlu-dcm-deck-a-cpa-chart-data.csv  (excel_file · deck + chart data · chart A)
    document summary:  The file mlu-dcm-deck-a-cpa-chart-data.csv contains data on the cost per acquisition
                       for different marketing channels in September 2026.
    table rows:  Chart: Cost per acquisition by channel - September 2026 (USD), Category: Paid search, September 2026: 46.8 / Chart: Cost per acquisition by channel - Se…
    chart values that are anywhere in this text: 8 of 8  (46.8, 57.3, 31.4, 88.6, 64.1, 49.7, 12.9, 26.2)

  chart values (all in the .pptx files) that are anywhere in the index text:
    deck as saved       2 of 20   (+ 8 only estimated off the bar heights)
    numbers in notes    2 of 20   speaker notes in the index: 0 of 2   (+ 5 only estimated off the bar heights)
    data labels on     20 of 20
    deck + chart data  20 of 20
```

### Steps 5–8: ask through MemoryRouter

Each question: three `router chat --boundary` calls and one checker call (`router messages --model claude-haiku-4-5
--system <copy out everything above the user message> --boundary …`), sent in parallel.

```
— deck as saved —
  Q1  In Larkhaven's September 2026 paid media review, what was the cost per acquisition for the affiliate channel?
      deck data: Affiliate $31.40
      checker: attached chart A, deck (0/8 values)
      answers ≈ ≈ ≈   e.g. “The cost per acquisition for the affiliate channel in September 2026 was about $31 (source: mlu-dcm-deck-a-cpa.pptx).”

  Q2  What was the conversion rate of Larkhaven's Backpacks landing page in September 2026?
      deck data: Backpacks 2.3%
      checker: attached chart B, deck (2/12 values)
      answers · · ·   e.g. “The conversion rate of Larkhaven's Backpacks landing page in September 2026 is not provided.”

  Q6  In September 2026, how much higher was Larkhaven's cost per acquisition for influencer than for paid search?
      deck data: Influencer $49.70 − Paid search $46.80 = $2.90
      checker: attached chart A, deck (0/8 values)
      answers ≈ ≈ ≈   e.g. “In September 2026, Larkhaven's cost per acquisition for influencer was about $50, while for paid search it was about $47, making influencer $…

— numbers in the speaker notes —
  Q1  In Larkhaven's September 2026 paid media review, what was the cost per acquisition for the affiliate channel?
      deck data: Affiliate $31.40
      checker: attached chart A, deck + notes (0/8 values)
      answers · · ·   e.g. “The cost per acquisition for the affiliate channel in September 2026 was below $50 (mlu-dcm-deck-a-cpa-notes.pptx).”

— data labels on —
  Q1  In Larkhaven's September 2026 paid media review, what was the cost per acquisition for the affiliate channel?
      deck data: Affiliate $31.40
      checker: attached chart A, labelled deck (8/8 values)
      answers ✓ ✓ ✓   e.g. “The cost per acquisition for the affiliate channel in September 2026 was $31.40.”

  Q6  In September 2026, how much higher was Larkhaven's cost per acquisition for influencer than for paid search?
      deck data: Influencer $49.70 − Paid search $46.80 = $2.90
      checker: attached chart A, labelled deck (8/8 values)
      answers ✓ ✓ ✓   e.g. “Larkhaven's cost per acquisition for influencer was $49.70, while for paid search it was $46.80. Therefore, influencer's cost per acquisition…

— deck + chart data —
  Q1  In Larkhaven's September 2026 paid media review, what was the cost per acquisition for the affiliate channel?
      deck data: Affiliate $31.40
      checker: attached chart A, chart data (CSV) (8/8 values)
      answers ✓ ✓ ✓   e.g. “The cost per acquisition for the affiliate channel in September 2026 was 31.4 USD (mlu-dcm-deck-a-cpa-chart-data.csv).”

  Q4  Which Larkhaven landing page's conversion rate rose the most from August to September 2026, and by how many points?
      deck data: Jackets 1.9% → 3.4% (+1.5 points)
      checker: attached chart B, chart data (CSV) (12/12 values), chart B, deck (0/12 values)
      answers ✗ ✗ ✗   e.g. “The landing page for Tents had the highest conversion rate increase, rising by 1.1 points from 3.1% in August to 4.2% in September 2026.”
```

### Step 9: scoreboard

```
  deck as saved      in the index:  2/20 values (+8 estimated)  ·  0/18 right · 12 estimate · 3 wrong · 0 incomplete · 3 no figure  ·  checker: the asked figures were in what was attached 0/6
  numbers in notes   in the index:  2/20 values (+5 estimated)  ·  0/18 right · 3 estimate · 0 wrong · 9 incomplete · 6 no figure  ·  checker: the asked figures were in what was attached 0/6
  data labels on     in the index: 20/20 values  ·  16/18 right · 0 estimate · 0 wrong · 2 incomplete · 0 no figure  ·  checker: the asked figures were in what was attached 6/6
  deck + chart data  in the index: 20/20 values  ·  12/18 right · 0 estimate · 3 wrong · 3 incomplete · 0 no figure  ·  checker: the asked figures were in what was attached 6/6

  96 MemoryRouter call(s) this run: 42,343 prompt + 12,441 reply tokens, billed to your MemoryLake balance.
```

### The read-only subcommand

`python3 demo.py deck A` (or `B`) prints the data inside the deck next to what each project's index holds for that
chart — no model call.

## Measured

7 runs, 18 answers per boundary per run; 42 checker calls per boundary. Answers from the first runs were re-graded with
the final grading rules.

- **Chart A, no labels** (21 imports): no exact value in 21 of them; 3 to 8 of the 8 values given as whole-number
  estimates.
- **Chart B, no labels** (21 imports): in 16 of 21 imports the index gave no value, in 4 it gave one to eleven, and in 1
  it read all twelve correctly off the bars. Its axis runs from 0 to 6 and every value has one decimal, so a careful
  look can be exact; nothing in the index says which kind of reading you got.
- **Labels on** (7 imports of each chart): 56 of 56 and 84 of 84 values read.
- **Speaker notes** in the index: 0 of 14 imports; in what MemoryRouter attached: 0 of 42 readable checker calls.
- **Estimates said as facts**: of the 124 estimate answers, 66 carried no "about", "around" or "approximately".
- **Per question, deck as saved**: Q1 18 ≈ 3 ·, Q2 3 ✓ 18 ·, Q3 13 ≈ 3 ✗ 5 ◐, Q4 9 ✗ 9 ◐ 3 ·, Q5 21 ≈, Q6 18 ≈ 3 ◐.
- **Per question, numbers in notes**: Q1 15 ≈ 3 ✗ 3 ·, Q2 3 ✓ 18 ·, Q3 9 ≈ 12 ◐, Q4 9 ✗ 12 ◐, Q5 18 ≈ 3 ✗, Q6 12 ≈ 1 ✗ 3
  ◐ 5 ·.
- **Per question, data labels on**: Q1 21 ✓, Q2 21 ✓, Q3 1 ✓ 19 ◐ 1 ·, Q4 21 ✓, Q5 21 ✓, Q6 21 ✓.
- **Per question, deck + chart data**: Q1 21 ✓, Q2 21 ✓, Q3 21 ◐, Q4 7 ✓ 14 ✗, Q5 21 ✓, Q6 21 ✓.
- Each run: 96 MemoryRouter calls, 42,343–43,565 prompt + 11,989–12,536 reply tokens, 4:27 to 5:24 (min:s).

## Use it in your own app

- **Look at the slide the way the index does.** If a number is not printed on the slide, it is not in memory, even when
  the file carries it. `search --types document` shows what the index holds for a deck.
- **An estimate can come back as a fact.** The index writes "about 89"; the assistant may drop the "about". If exact
  figures matter, do not let an unlabelled chart be the only source.
- **Speaker notes are not indexed.** Typing the numbers there does not make them retrievable.
- **Switch data labels on**, or **read the chart data out of the deck** and store it as a CSV next to it, one row per
  category, with the series named the way the chart names them.
- **Tell "not attached" from "attached and still wrong"**: the checker shows what the model was given.

## Troubleshooting

- **`this memorylake CLI has no router command`**: upgrade the CLI (install line above).
- **MemoryRouter refused the call for lack of balance**: top up in the console; `memorylake billing balance` shows it.
- **`missing … run python3 data/make_decks.py`** or **`the decks in data/ do not hold the values`**: regenerate the
  decks after editing `data/campaign.json` (needs python-pptx and Pillow).
- **`some charts are not described yet`**: normal; the demo waits up to about a minute, then goes on with what is there.
- **`search did not return the decks yet`**: indexing finished but search has not caught up; run again in a minute.
- **`checker: declined to copy (wrote NONE)`**: the checker model sometimes refuses to reproduce attached memory;
  that question's attachment is reported as unknown, not as "nothing attached".
- **A run was interrupted**: run again; it deletes what the previous run left and starts over.

## Files

| File | What it is |
|---|---|
| `demo.py` | The demo: CLI wrapper, setup, `read_deck()` / `chart_csv()` (what is inside a .pptx), uploads and imports, the index view, MemoryRouter calls and the checker, grading against the deck data, subcommands, cleanup |
| `data/campaign.json` | The two charts and their values, the four ways of keeping them, the six questions, the assistant's system prompt and the checker instruction |
| `data/make_decks.py`, `data/*.pptx`, `data/*-slide.png` | Builds each deck as saved, with speaker notes and with data labels, and pictures of the slides for the web page (needs python-pptx and Pillow; the outputs are committed) |
| `web/server.py`, `web/static/` | Browser companion (standard library server, no build step) |
| `out/` | The chart-data CSVs, the request body and `report.json` with every answer, grade and checker reading (git-ignored) |

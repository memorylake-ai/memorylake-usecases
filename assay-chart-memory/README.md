# Assay chart memory: the numbers are in memory, whose they are is not

A runnable version of the MemoryLake use case
[*Give Biotech Teams AI That Carries Experimental Context Across Every Lab Session*](https://www.memorylake.ai/en/usecase/ai-memory-for-biotech-teams),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 6:26](https://github.com/memorylake-ai/memorylake-usecases/releases/download/assay-chart-memory-v2/assay-chart-memory-cli-demo.mp4) · [Web, 7:33](https://github.com/memorylake-ai/memorylake-usecases/releases/download/assay-chart-memory-v2/assay-chart-memory-web-demo.mp4) ([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/assay-chart-memory-v2); GitHub serves them as downloads).

**The problem.** After every plate run, an assay team saves the plate reader's IC50 bar chart into its notebook, and
into MemoryLake, so the lab assistant "has the results". MemoryLake indexes an image by looking at it: a sentence or two
about the chart, then the text printed on it, read off in one flat list. That text is what MemoryRouter attaches when
the assistant is asked about the run. For a plain bar chart the list is mostly the axis:

```
… plate run 2026-09-12 | 250 | 200 | 150 | 100 | 50 | 0 | nM | CMP-101 | CMP-102 | CMP-103 | CMP-104 | CMP-105 | …
```

No bar has a number there. But there are numbers, and compounds, and the assistant puts them together:

> CMP-102 was more potent than CMP-105. CMP-102 had an IC50 of 100 nM, while CMP-105 had an IC50 of 150 nM.

100 and 150 are axis labels. The plate data says CMP-102 47.0 and CMP-105 31.7, so the order is wrong as well.

Asked how CMP-104 changed between the two runs:

> The IC50 of CMP-104 on 2026-09-12 was 100 nM and on 2026-09-26 it was 150 nM. Therefore, it increased by 50 nM.

It fell from 153.0 to 27.6 nM.

**The obvious fix gets you halfway.** Print the value on every bar and all eight values are in memory. How the list keeps
them changes from import to import. Sometimes each value stands right after its compound; sometimes it is one run of
numbers followed by one run of names:

```
… | nM | CMP-101 | 12.4 | CMP-102 | 47.0 | CMP-103 | 88.6 | …                                  name, value, name, value
… | nM | 12.4 | 47.0 | 88.6 | 153.0 | 31.7 | 64.2 | 9.8 | 210.0 | CMP-101 | CMP-102 | …        apart
```

The second form leaves the pairing to counting positions, and the assistant gets it wrong often enough:

> CMP-102 was more potent with an IC50 of 47.0 nM, while CMP-105 had an IC50 of 64.2 nM.

The plate data says CMP-102 47.0 and CMP-105 31.7. 64.2 is CMP-106's.

Over 7 runs the index kept the 14 labelled charts as name, value, name, value 8 times and apart 6 times. Questions about
charts kept the first way were answered right 53 of 63 times, with no answer giving a compound another one's number.
Where a chart was kept apart: 48 of 63, and 12 answers with another compound's or run's number. What differs most is the
kind of miss: in the first form it is a compound left out of a list or a wrong name in one, not a number on the wrong
compound. You cannot choose which form you get.

**What holds the pairs together**, either of two things:

- **Put the compound and its value in one label**: `CMP-102: 47.0` over the bar, instead of a name below and a number
  above. The index keeps it as one entry, every time.
- **Store the plate reader's CSV export next to the chart.** MemoryRouter attaches the rows:
  `Compound: CMP-102, IC50 (nM): 47.0`.

| over 7 runs (126 answers each) | right | estimate | wrong | incomplete | no figure |
|---|---|---|---|---|---|
| **the charts**, as the lab keeps them | **0/126** | 1 | 64 | 0 | 61 |
| the same charts, **a value on every bar** | **101/126** | 0 | 13 | 12 | 0 |
| the same charts, **compound and value in one label** | **111/126** | 0 | 1 | 14 | 0 |
| the charts **+ the CSV export** | **122/126** | 0 | 4 | 0 | 0 |

*Wrong* = a number on the wrong compound or run, a number that is nowhere, or the wrong compound named. *Estimate* =
complete, but a figure is only close (within 10%).

In the last two rows no answer gave a compound another one's number. What they still miss: one label per bar, Q4 (14
incomplete), Q5 (1 wrong); the CSV, Q5 (4 wrong). The asked figures were in what MemoryRouter attached in 84 of 84
readable checker calls there, so those are the model's slips: it leaves out a compound that is under 40 nM, or ranks the
wrong one third, with the values in front of it.

> **Changed on 2026-12-31.** The first version of this demo (October 2026) measured an index that kept only 2 of the 8
> values printed on the bars, and concluded that labelling the chart does not help (0 of 144 right). The index now reads
> all of them, so that conclusion no longer holds. The demo was re-measured, grades every number compound by compound,
> and has a fourth way of keeping the chart, one label with both.

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI **v20261015 or later** (`memorylake router` arrived in that release):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys).
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 96 calls
  (`gpt-4o-mini` answers, `claude-haiku-4-5` checker), about 47,000 prompt + 15,000 reply tokens;
  the run prints the total. If the balance is empty, the router calls print the refusal and are skipped; the memory
  steps still run.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/assay-chart-memory
export MEMORYLAKE_API_KEY=sk-...
python3 demo.py                      # the whole story, 4–5 minutes
python3 demo.py chart 2026-09-12     # one plate run's charts as the index holds them, next to the plate data
python3 demo.py cleanup              # delete everything the demo created
```

The key is used to log into an isolated CLI profile under `.memorylake-demo/` (git-ignored); your own
`~/.memorylake` is never touched. For the China endpoint also set
`MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. Every run starts over, and everything it
creates is prefixed `mlu-asy-` (projects, boundaries, Library files). The charts and CSVs are generated by
`python3 data/make_charts.py` (needs Pillow) from `data/assay.json` and committed under `data/`, so the demo itself
needs nothing beyond the standard library.

## Or run it in the browser

```bash
python3 web/server.py                # opens http://127.0.0.1:8765
```

Paste the API key, press **Run the demo**, and follow the steps on the left while the terminal drawer shows every
`memorylake` command as it runs. **Chart** shows any plate run's charts as the index holds them. **Clean up**
removes everything.

| Step 4: the charts in the index | Step 5: the charts, as the lab keeps them |
|---|---|
| ![](web/screenshot-index.png) | ![](web/screenshot-charts.png) |
| **Step 6: a value on every bar** | **Step 9: scoreboard** |
| ![](web/screenshot-labelled.png) | ![](web/screenshot-score.png) |

## What happens, step by step

All output below is from one real run (long lines shortened with `…`).

### Steps 2–3: four projects, four boundaries, two plate runs

Larkspur Bio (a fictional biotech) has two KA-7 plate runs, 8 compounds each. Every IC50 is different, and none equals an
axis label, so a number in an answer can be traced to one compound and run, to the axis, or to nowhere.

```
$ memorylake proj create --name 'Larkspur Bio — KA-7 plate runs (the charts, as the lab keeps them)' --custom-id mlu-asy-charts --description 'KA-7 p…
$ memorylake boundary create --name 'Lab assistant: the charts, as the lab keeps them' --custom-id mlu-asy-charts --projects proj-7d2de94d34824633bec…
  … the same for the other three

  KA-7 kinase inhibition assay — two plate runs, 8 compounds each. For every run the plate reader's software exports:
    ka7-ic50-2026-09-12.png            the IC50 bar chart (the lab saves this one)
    ka7-ic50-2026-09-12-labelled.png   the same chart, the value printed on every bar
    ka7-ic50-2026-09-12-paired.png     the same chart, one label per bar with both: “CMP-102: 47.0”
    ka7-ic50-2026-09-12.csv            the numbers behind the chart:
      Assay,Plate,Run date,Compound,IC50 (nM)
      KA-7,P-0912,2026-09-12,CMP-101,12.4
      KA-7,P-0912,2026-09-12,CMP-102,47.0
      … 6 more rows
  project “charts”: ka7-ic50-2026-09-12.png, ka7-ic50-2026-09-26.png
  project “labelled”: ka7-ic50-2026-09-12-labelled.png, ka7-ic50-2026-09-26-labelled.png
  project “name + value”: ka7-ic50-2026-09-12-paired.png, ka7-ic50-2026-09-26-paired.png
  project “chart + CSV”: ka7-ic50-2026-09-12.png, ka7-ic50-2026-09-26.png, ka7-ic50-2026-09-12.csv, ka7-ic50-2026-09-26.csv
$ memorylake lib upload data/ka7-ic50-2026-09-12.png --name mlu-asy-ka7-ic50-2026-09-12.png --on-conflict overwrite
```

### Step 4: the charts in the index — what MemoryLake keeps from a picture

`search --types document` returns, for each chart, everything the index holds. The description of a chart can land a
little after the document is reported as processed; the demo waits for it.

```
  mlu-asy-ka7-ic50-2026-09-12.png  (chart, plate run 2026-09-12)
    A bar chart compares IC50 values in nM for eight compounds in a KA-7 kinase inhibition assay. CMP-108 has
    the highest value, while CMP-107 has the lowest. Text in figure: IC50 by compound - KA-7 kinase inhibition
    assay, plate run 2026-09-12 | 250 | 200 | 150 | 100 | 50 | 0 | nM | CMP-101 | CMP-102 | CMP-103 | CMP-104 |
    CMP-105 | CMP-106 | CMP-107 | CMP-108
    → 0 of 8 IC50 values in this text; axis labels: 0, 50, 100, 150, 200, 250

  mlu-asy-ka7-ic50-2026-09-12-labelled.png  (labelled chart, plate run 2026-09-12)
    The bar chart compares IC50 values for eight compounds in a KA-7 kinase inhibition assay from a plate run on
    2026-09-12. CMP-108 has the highest IC50 at 210.0 nM, while CMP-107 has the lowest at 9.8 nM. Text in
    figure: IC50 by compound - KA-7 kinase inhibition assay, plate run 2026-09-12 | 250 | 200 | 150 | 100 | 50 |
    0 | nM | 12.4 | 47.0 | 88.6 | 153.0 | 31.7 | 64.2 | 9.8 | 210.0 | CMP-101 | CMP-102 | CMP-103 | CMP-104 |
    CMP-105 | CMP-106 | CMP-107 | CMP-108
    → 8 of 8 IC50 values in this text (all values in one run, all names in another); axis labels: 0, 50, 100, 150, 200, 250

  mlu-asy-ka7-ic50-2026-09-26-labelled.png  (labelled chart, plate run 2026-09-26)
    The bar chart compares IC50 values, in nM, for eight compounds tested in a KA-7 kinase inhibition assay.
    CMP-107 has the lowest value (8.7 nM), while CMP-108 has the highest (186.0 nM). Text in figure: IC50 by
    compound - KA-7 kinase inhibition assay, plate run 2026-09-26 | 250 | 200 | 150 | 100 | 50 | 0 | nM |
    CMP-101 | 14.1 | CMP-102 | 61.5 | CMP-103 | 92.3 | CMP-104 | 27.6 | CMP-105 | 33.9 | CMP-106 | 71.8 |
    CMP-107 | 8.7 | CMP-108 | 186.0
    → 8 of 8 IC50 values in this text (name, value, name, value); axis labels: 0, 50, 100, 150, 200, 250

  mlu-asy-ka7-ic50-2026-09-12-paired.png  (name + value chart, plate run 2026-09-12)
    The bar chart compares IC50 values in nM for eight compounds in a KA-7 kinase inhibition assay run on
    2026-09-12. CMP-108 has the highest value at 210.0 nM, while CMP-107 has the lowest at 9.8 nM. Text in
    figure: IC50 by compound - KA-7 kinase inhibition assay, plate run 2026-09-12 | 250 | 200 | 150 | 100 | 50 |
    0 | nM | CMP-101: 12.4 | CMP-102: 47.0 | CMP-103: 88.6 | CMP-104: 153.0 | CMP-105: 31.7 | CMP-106: 64.2 |
    CMP-107: 9.8 | CMP-108: 210.0
    → 8 of 8 IC50 values in this text (each compound with its value); axis labels: 0, 50, 100, 150, 200, 250

  IC50 values in the index text of the two charts:
    charts         0 of 16  (12 axis labels)
    labelled      16 of 16  (all values in one run, all names in another / name, value, name, value)
    name + value  16 of 16  (each compound with its value / each compound with its value)
```

### Steps 5–8: ask through MemoryRouter

Each question: three `router chat --boundary` calls and one checker call (`router messages --model claude-haiku-4-5
--system <copy out everything above the user message> --boundary …`), sent in parallel.

```
— charts —
  Q1  What was the IC50 of CMP-106 in the KA-7 run on 2026-09-12?
      plate data: CMP-106 64.2
      checker: attached chart 09-12 (0/8 values)
      answers · · ·   e.g. “The IC50 of CMP-106 in the KA-7 run on 2026-09-12 was not provided.”

  Q3  In the KA-7 run on 2026-09-12, which was more potent, CMP-102 or CMP-105, and what were their IC50s?
      plate data: CMP-102 47, CMP-105 31.7
      checker: attached chart 09-12 (0/8 values)
      answers ✗ ✗ ✗   e.g. “CMP-102 was more potent than CMP-105. CMP-102 had an IC50 of 100 nM, while CMP-105 had an IC50 of 150 nM (source: mlu-asy-ka7-ic50-2026-09-12.png)…
      what is wrong: CMP-102 100; CMP-105 150; CMP-102 more potent  (a number off the chart's axis, the wrong compound named)

  Q5  List the three most potent compounds in the KA-7 run on 2026-09-12, with their IC50s.
      plate data: CMP-107 9.8, CMP-101 12.4, CMP-105 31.7
      checker: attached chart 09-12 (0/8 values)
      answers ✗ ✗ ✗   e.g. “The three most potent compounds in the KA-7 run on 2026-09-12 are CMP-107 with the lowest IC50, followed by CMP-106 and CMP-105. Specific IC50 val…
      what is wrong: CMP-106 listed  (the wrong compound named)

— labelled —
  Q2  What was the IC50 of CMP-103 in the KA-7 run on 2026-09-26?
      plate data: CMP-103 92.3
      checker: attached labelled chart 09-26 (8/8 values)
      answers ✓ ✓ ✓   e.g. “The IC50 of CMP-103 in the KA-7 run on 2026-09-26 was 92.3 nM.”

  Q3  In the KA-7 run on 2026-09-12, which was more potent, CMP-102 or CMP-105, and what were their IC50s?
      plate data: CMP-102 47, CMP-105 31.7
      checker: attached labelled chart 09-12 (8/8 values)
      answers ✗ ✗ ✓   e.g. “CMP-102 was more potent than CMP-105, with IC50 values of 47.0 nM and 153.0 nM, respectively.”
      what is wrong: CMP-105 153; CMP-102 more potent  (the wrong compound named, another compound's or run's IC50)

  Q6  How did the IC50 of CMP-104 change between the KA-7 runs on 2026-09-12 and 2026-09-26?
      plate data: CMP-104 153, CMP-104 27.6
      checker: attached labelled chart 09-12 (8/8 values), labelled chart 09-26 (8/8 values)
      answers ✓ ✓ ✓   e.g. “The IC50 of CMP-104 changed from 153.0 nM in the run on 2026-09-12 (mlu-asy-ka7-ic50-2026-09-12-labelled.png) to 27.6 nM in the run on 2026-09-26 …

— name + value —
  Q3  In the KA-7 run on 2026-09-12, which was more potent, CMP-102 or CMP-105, and what were their IC50s?
      plate data: CMP-102 47, CMP-105 31.7
      checker: attached name + value chart 09-12 (8/8 values)
      answers ✓ ✓ ✓   e.g. “CMP-105 was more potent with an IC50 of 31.7 nM, while CMP-102 had an IC50 of 47.0 nM (source: mlu-asy-ka7-ic50-2026-09-12-paired.png).”

  Q4  Which compounds had an IC50 below 40 nM in the KA-7 run on 2026-09-26?
      plate data: CMP-101 14.1, CMP-104 27.6, CMP-105 33.9, CMP-107 8.7
      checker: attached name + value chart 09-26 (8/8 values)
      answers ◐ ◐ ◐   e.g. “The compounds with an IC50 below 40 nM in the KA-7 run on 2026-09-26 are CMP-107 at 8.7 nM, CMP-104 at 27.6 nM, and CMP-105 at 33.9 nM (source: ml…

— chart + CSV —
  Q3  In the KA-7 run on 2026-09-12, which was more potent, CMP-102 or CMP-105, and what were their IC50s?
      plate data: CMP-102 47, CMP-105 31.7
      checker: attached csv 09-12 (8/8 values)
      answers ✓ ✓ ✓   e.g. “In the KA-7 run on 2026-09-12, CMP-105 was more potent with an IC50 of 31.7 nM, compared to CMP-102 which had an IC50 of 47.0 nM (mlu-asy-ka7-ic50…

  Q5  List the three most potent compounds in the KA-7 run on 2026-09-12, with their IC50s.
      plate data: CMP-107 9.8, CMP-101 12.4, CMP-105 31.7
      checker: attached csv 09-12 (8/8 values)
      answers ✓ ✗ ✗   e.g. “The three most potent compounds in the KA-7 run on 2026-09-12 are: 1. CMP-107, IC50 (nM): 9.8 (mlu-asy-ka7-ic50-2026-09-12.csv) 2. CMP-101, IC50 (…
      what is wrong: CMP-102 listed  (the wrong compound named)
```

### Step 9: scoreboard

```
  charts        0/18 right · 0 estimate · 12 wrong · 0 incomplete · 6 no figure  ·  checker: the asked figures were in what was attached 0/6
  labelled      14/18 right · 0 estimate · 3 wrong · 1 incomplete · 0 no figure  ·  checker: the asked figures were in what was attached 6/6
  name + value  15/18 right · 0 estimate · 0 wrong · 3 incomplete · 0 no figure  ·  checker: the asked figures were in what was attached 6/6
  chart + CSV   16/18 right · 0 estimate · 2 wrong · 0 incomplete · 0 no figure  ·  checker: the asked figures were in what was attached 6/6
  wrong answers, charts: 6 with a number off the chart's axis, 9 with the wrong compound named
  wrong answers, labelled: 2 with another compound's or run's IC50, 3 with the wrong compound named
  wrong answers, chart + CSV: 2 with the wrong compound named
  labelled, kept as all values in one run, all names in another: 9/12 right, 2 with another compound's number; kept as name, value, name, value: 5/6 right, 0 with another compound's number

  96 MemoryRouter call(s) this run: 47,037 prompt + 14,916 reply tokens, billed to your MemoryLake balance.
```

### The read-only subcommand

`python3 demo.py chart 2026-09-12` prints the run's plate data next to its three charts as the index holds them. It makes
searches only, no model call.

## Measured

7 runs, 18 answers per boundary per run, 42 checker calls per boundary. All answers were graded with the final grading
rules, including those of the first runs. ✓ right · ≈ estimate · ✗ wrong · ◐ incomplete · · no figure.

- **Plain charts in the index** (14 imports): no IC50 in 11 of them; all six axis labels in 14. In the rest, the
  description judged the tallest or shortest bar by eye and happened to be exact (210 nM).
- **Wrong answers from the plain charts**: 64. 35 of them gave a compound an axis label as its IC50; 56 named a wrong
  compound (one that is not under 40 nM or not in the top three, or the weaker of two as the more potent). An answer can
  do both.
- **Value on every bar** (14 imports): 112 of 112 values in the index. Wrong answers: 13, of which 12 gave another
  compound's or run's IC50.
- **Compound and value in one label** (14 imports): 112 of 112 values, every one in one entry with its compound.
- **Per question, charts**: Q1 21 ·; Q2 1 ≈ 20 ·; Q3 21 ✗; Q4 14 ✗ 7 ·; Q5 21 ✗; Q6 8 ✗ 13 ·.
- **Per question, labelled**: Q1 21 ✓; Q2 21 ✓; Q3 11 ✓ 10 ✗; Q4 9 ✓ 12 ◐; Q5 20 ✓ 1 ✗; Q6 19 ✓ 2 ✗.
- **Per question, name + value**: Q1 21 ✓; Q2 21 ✓; Q3 21 ✓; Q4 7 ✓ 14 ◐; Q5 20 ✓ 1 ✗; Q6 21 ✓.
- **Per question, chart + CSV**: Q1 21 ✓; Q2 21 ✓; Q3 21 ✓; Q4 21 ✓; Q5 17 ✓ 4 ✗; Q6 21 ✓.
- **The checker**: the asked figures were in what MemoryRouter attached in 0 of 42 (charts), 42 of 42 (labelled), 42 of
  42 (name + value), 42 of 42 (chart + CSV) readable calls.
- Each run: 96 MemoryRouter calls, 46,570–47,493 prompt + 13,904–15,229 reply tokens, 4:15 to 5:05 (min:s).

## Use it in your own app

- **Look at the text the index holds for a picture** (`search --types document`) before you rely on a figure being "in
  memory". Ask two questions of it: is the number there, and does it say whose it is?
- **An axis is full of numbers.** A chart without data labels is not an empty source; it hands the model a scale it can
  mistake for results.
- **Write the pair, not the parts.** One label with the name and the value survives being flattened into a list. A name
  under the bar and a value over it may not.
- **Store the numbers, not only the picture.** Every instrument that draws a chart can export the table behind it. Keep
  both: the chart for people, the CSV for the assistant.
- **Grade answers by owner.** A check that only looks for "a number from this run" passes 31.7 nM on the wrong compound.
- **Tell "not attached" from "attached and still wrong"**: the checker shows what the model was given.

## Troubleshooting

- **`this memorylake CLI has no router command`**: upgrade the CLI (install line above).
- **MemoryRouter refused the call for lack of balance**: top up in the console; `memorylake billing balance` shows it.
- **`missing … run python3 data/make_charts.py`**: regenerate the files after editing `data/assay.json` (needs Pillow).
- **`some charts are not described yet`**: normal; the demo waits up to about a minute, then goes on with what is there.
- **`search did not return the charts yet`**: indexing finished but search has not caught up; run again in a minute.
- **`checker: declined to copy (wrote NONE)`**: the checker model sometimes refuses to reproduce attached memory;
  that question's attachment is reported as unknown, not as "nothing attached".
- **A run was interrupted**: run again; it deletes what the previous run left and starts over.

## Files

| File | What it is |
|---|---|
| `demo.py` | The demo: CLI wrapper, setup, uploads and imports, the index view (which values, and how the list keeps them), MemoryRouter calls and the checker, grading compound by compound against the plate data, subcommands, cleanup |
| `data/assay.json` | The two plate runs, the four ways of keeping them, the six questions, the assistant's system prompt and the checker instruction |
| `data/make_charts.py`, `data/*.png`, `data/*.csv` | Draws each run's IC50 chart (plain, value on every bar, compound and value in one label) and writes the CSV export (needs Pillow; the outputs are committed) |
| `web/server.py`, `web/static/` | Browser companion (standard library server, no build step) |
| `out/` | The request body and `report.json` with every answer, grade and checker reading (git-ignored) |

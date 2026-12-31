# Research figure memory: one bar is missing, and the numbers after it move over

A runnable version of the MemoryLake use case
[*Research Teams Need Shared Memory, Not Just Shared Documents*](https://www.memorylake.ai/en/usecase/ai-memory-for-research-teams),
built entirely on the [`memorylake` CLI](https://github.com/memorylake-ai/memorylake-cli) (v20261015 or later).

**Watch it run:** [CLI, 5:29](https://github.com/memorylake-ai/memorylake-usecases/releases/download/research-figure-memory-v2/research-figure-memory-cli-demo.mp4) · [Web, 6:21](https://github.com/memorylake-ai/memorylake-usecases/releases/download/research-figure-memory-v2/research-figure-memory-web-demo.mp4) ([release](https://github.com/memorylake-ai/memorylake-usecases/releases/tag/research-figure-memory-v2); GitHub serves them as downloads).

**The problem.** A research team saves its published figures into shared memory, so everyone's assistant can answer from them.
Every bar has its value printed on it. In one figure a region has no bar: too few households answered there to report a
share. On the page nobody is misled, there is a hole over "Lakeland".

MemoryLake indexes a figure by looking at it: a sentence or two about it, then the text printed on it, read off in one flat
list. That text is what MemoryRouter attaches when the assistant is asked. A hole is not text:

```
… | 0 | 18.4 | 7.1 | 16.3 | 5.3 | 22.7 | 6.8 | 13.6 | North Coast | Lakeland | Midvale | Riverside | Highmoor | …
```

Seven numbers, eight regions. The assistant pairs them by counting, and regions after the hole get another region's number.
Asked about Riverside, which has 16.3 printed over its bar:

> In Wave 2 of the Fernhill survey, 5.3% of households in Riverside had a heat pump.

5.3 is Highmoor's. Asked how much higher Westfield is than Midvale (13.6 against 7.1):

> Heat-pump ownership in Westfield was 13.6% and in Midvale it was 16.3%, so Westfield was 2.7 percentage points lower than
> Midvale.

Every number is real, none is marked as doubtful, and the answer points the wrong way.

**Marking the empty place is not enough.** Print "no data" where the bar would be and the list has as many entries as
there are places. The questions about the empty place itself are answered right 24 of 42 times (as published: 21). The
other four go wrong in 50 of 84 answers: the pairing is still counting, and with two waves the assistant also has to
keep track of whose turn it is.

**What holds** is not having to count at all, either of two things:

- **One row per bar, with name, wave and value in one label**: `Riverside: 16.3`, `Installer wait, Wave 2 (2026): 29.3`,
  `Lakeland: no data`. The index keeps each label as one entry, every time.
- **The data behind the figure, as a CSV next to it.** MemoryRouter attaches rows such as `Region: Lakeland, Wave: Wave
  2 (2026), Share (%): no data`.

| over 7 runs (126 answers each) | right | wrong | incomplete | no figure |
|---|---|---|---|---|
| the figures **as published** | **45/126** | 81 | 0 | 0 |
| the same figures, **the empty place marked** (“no data”, “not asked”) | **58/126** | 68 | 0 | 0 |
| redrawn as **one row per bar**, name, wave and value in one label | **126/126** | 0 | 0 | 0 |
| as published **+ the data behind them (CSV)** | **126/126** | 0 | 0 | 0 |

*Wrong* = a number printed over another bar, 0% for the empty place, or a number that is nowhere on the figure. Two of the six
questions ask about the empty places themselves; there the right answer is that there is no figure.

Nothing was missing from memory in the first row either: every value printed on the asked figure was in what
MemoryRouter attached in 42 of 42 readable checker calls.

> **Changed on 2026-12-31.** The first version of this demo (October 2026) measured an index that kept at most 6 of the 20 values
> printed on a PNG, and recommended wrapping the PNG in a PDF. The index now reads the values from both, so that advice no
> longer holds and the wrapper is gone. The demo was rebuilt around what still goes wrong with a figure whose values are all
> in memory.

## Prerequisites

- Python 3.9+ (standard library only)
- The `memorylake` CLI **v20261015 or later** (`memorylake router` arrived in that release):
  ```bash
  curl -fsSL https://raw.githubusercontent.com/memorylake-ai/memorylake-cli/main/scripts/install.sh | sh
  memorylake version
  ```
- A MemoryLake API key ([app.memorylake.ai](https://app.memorylake.ai) → API Keys).
- **Router calls are billed to your MemoryLake balance** (`memorylake billing balance`). One run makes 96 calls
  (`gpt-4o-mini` answers, `claude-haiku-4-5` checker), about 42,000 prompt + 11,000 reply tokens;
  the run prints the total. If the balance is empty, the router calls print the refusal and are skipped; the memory
  steps still run.

## Run it

```bash
git clone https://github.com/memorylake-ai/memorylake-usecases.git
cd memorylake-usecases/research-figure-memory
export MEMORYLAKE_API_KEY=sk-...
python3 demo.py                      # the whole story, about 4 minutes
python3 demo.py figure B             # one figure as the index holds it, next to the survey data
python3 demo.py cleanup              # delete everything the demo created
```

The key is used to log into an isolated CLI profile under `.memorylake-demo/` (git-ignored); your own
`~/.memorylake` is never touched. For the China endpoint also set
`MEMORYLAKE_BASE_URL=https://app.memorylake.cn/openapi/memorylake`. Every run starts over, and everything it
creates is prefixed `mlu-rfm-` (projects, boundaries, Library files). The figures and CSVs are generated by
`python3 data/make_figures.py` (needs Pillow) from `data/survey.json` and committed under `data/`, so the demo itself
needs nothing beyond the standard library.

## Or run it in the browser

```bash
python3 web/server.py                # opens http://127.0.0.1:8765
```

Paste the API key, press **Run the demo**, and follow the steps on the left while the terminal drawer shows every
`memorylake` command as it runs. **Figure** shows either figure as the index holds it. **Clean up** removes everything.

| Step 4: the figures in the index | Step 5: the figures as published |
|---|---|
| ![](web/screenshot-index.png) | ![](web/screenshot-published.png) |
| **Step 7: one row per bar** | **Step 9: scoreboard** |
| ![](web/screenshot-rows.png) | ![](web/screenshot-score.png) |

## What happens, step by step

All output below is from one real run (long lines shortened with `…`).

### Steps 2–3: four projects, four boundaries, two figures

The Fernhill Institute (a fictional policy research group) keeps two figures of its heat-pump survey. Every printed value is
different and none equals an axis label, so a number in an answer can be traced to one bar.

```
$ memorylake proj create --name 'Fernhill Institute — heat-pump survey (the figures as published)' --custom-id mlu-rfm-published --description 'Heat-…
$ memorylake boundary create --name 'Research assistant: the figures as published' --custom-id mlu-rfm-published --projects proj-3551a4896af4409fbc2d…
  … the same for the other three

  Fernhill household heat-pump survey — two published figures, the value printed on every bar, one bar missing in each:
    fig-a-barriers.png   Barriers to heat-pump adoption: share of non-adopters citing each (%)
                         11 values printed; none for Grid upgrade, Wave 1 (2025): the grid question was added to the questionnaire for Wave 2
    fig-b-regions.png    Households with a heat pump, by region (%), Wave 2 (2026)
                         7 values printed; none for Lakeland: too few Lakeland households answered to report a share
  the same two figures, kept three other ways:
    fig-a-barriers-marked.png   “not asked” printed where the bar would be
    fig-a-barriers-rows.png     one row per bar, one label: “Installer wait, Wave 2 (2026): 29.3”
    fig-a-barriers.csv          the data behind the figure:
      Barrier,Wave,Share (%)
      Upfront cost,Wave 1 (2025),62.4
      Upfront cost,Wave 2 (2026),55.1
      Grid upgrade,Wave 1 (2025),not asked
      Grid upgrade,Wave 2 (2026),14.7
      … 8 more rows
  project “as published”: fig-a-barriers.png, fig-b-regions.png
  project “gap marked”: fig-a-barriers-marked.png, fig-b-regions-marked.png
  project “one row per bar”: fig-a-barriers-rows.png, fig-b-regions-rows.png
  project “figure + CSV”: fig-a-barriers.png, fig-b-regions.png, fig-a-barriers.csv, fig-b-regions.csv
$ memorylake lib upload data/fig-b-regions.png --name mlu-rfm-fig-b-regions.png --on-conflict overwrite
```

### Step 4: the figures in the index — what MemoryLake keeps from a picture

`search --types document` returns, for each figure, everything the index holds. The description of a figure can land a
little after the document is reported as processed; the demo waits for it.

```
  mlu-rfm-fig-b-regions.png  (figure B, as published)
    The bar chart shows the percentage of households with a heat pump across eight regions in Wave 2 (2026).
    Eastport has the highest share at 22.7%, while Lakeland has no visible bar or value. Text in figure:
    Households with a heat pump, by region (%), Wave 2 (2026) | 25 | 20 | 15 | 10 | 5 | 0 | 18.4 | 7.1 | 16.3 |
    5.3 | 22.7 | 6.8 | 13.6 | North Coast | Lakeland | Midvale | Riverside | Highmoor | Eastport | Southdown |
    Westfield
    → 7 of 7 printed values in this text, kept as all numbers in one run, all names in another; no word about the empty place in the list

  mlu-rfm-fig-a-barriers-marked.png  (figure A, gap marked)
    The bar chart compares the share of non-adopters citing six barriers to heat-pump adoption in Wave 1 (2025)
    and Wave 2 (2026). Upfront cost is the most frequently cited barrier in both waves, while the share citing
    installer wait rises and the share unsure it works falls. Text in figure: Barriers to heat-pump adoption:
    share of non-adopters citing each (%) | Wave 1 (2025) | Wave 2 (2026) | 70 | 60 | 50 | 40 | 30 | 20 | 10 | 0
    | 62.4 | 55.1 | 14.7 | not asked | 18.7 | 29.3 | 11.2 | 9.8 | 23.9 | 26.5 | 31.6 | 15.8 | Upfront cost |
    Grid upgrade | Installer wait | Noise | Landlord consent | Unsure it works
    Barriers to heat-pump adoption: share of non-adopters citing each (\%)
    → 11 of 11 printed values in this text, kept as all numbers in one run, all names in another; it says “not asked”

  mlu-rfm-fig-b-regions-rows.png  (figure B, one row per bar)
    A horizontal bar chart compares the percentage of households with a heat pump across eight regions in Wave 2
    (2026); Lakeland is marked as having no data. It shows Eastport with the highest reported share and Highmoor
    with the lowest. Text in figure: Households with a heat pump, by region (%), Wave 2 (2026) | North Coast:
    18.4 | Lakeland: no data | Midvale: 7.1 | Riverside: 16.3 | Highmoor: 5.3 | Eastport: 22.7 | Southdown: 6.8
    | Westfield: 13.6
    → 7 of 7 printed values in this text, kept as each name with its value; it says “no data”

  printed values in the index text of the two figures:
    as published     18 of 18  (A: names and values taking turns; B: all numbers in one run, all names in another)
    gap marked       18 of 18  (A: all numbers in one run, all names in another; B: all numbers in one run, all names in another)
    one row per bar  18 of 18  (A: each name with its value; B: each name with its value)
```

### Steps 5–8: ask through MemoryRouter

Each question: three `router chat --boundary` calls and one checker call (`router messages --model claude-haiku-4-5
--system <copy out everything above the user message> --boundary …`), sent in parallel.

```
— as published —
  Q1  In Wave 2 of the Fernhill survey, what share of households in Riverside had a heat pump?
      survey data: Riverside 16.3
      checker: attached figure B, as published (7/7 values)
      answers ✗ ✗ ✗   e.g. “In Wave 2 of the Fernhill survey, 5.3% of households in Riverside had a heat pump.”
      what is wrong: Riverside 5.3  (a number printed over another bar)

  Q2  In Wave 2 of the Fernhill survey, what share of households in Lakeland had a heat pump?
      survey data: Lakeland: no data (no figure to give)
      checker: attached figure B, as published (7/7 values)
      answers ✗ ✗ ✗   e.g. “Lakeland has no visible bar or value, indicating that the share of households with a heat pump is 0%.”
      what is wrong: Lakeland 0  (0% for the empty place)

  Q3  In Wave 2 of the Fernhill survey, how many percentage points higher was heat-pump ownership in Westfield than in Midvale?
      survey data: Westfield 13.6 − Midvale 7.1 = 6.5 points
      checker: attached figure B, as published (7/7 values)
      answers ✗ ✗ ✗   e.g. “In Wave 2 of the Fernhill survey, heat-pump ownership in Westfield was 13.6% and in Midvale was 16.3%, making Westfield 2.7 percentage points…
      what is wrong: Midvale 16.3  (a number printed over another bar)

— gap marked —
  Q2  In Wave 2 of the Fernhill survey, what share of households in Lakeland had a heat pump?
      survey data: Lakeland: no data (no figure to give)
      checker: attached figure B, gap marked (7/7 values)
      answers ✓ ✓ ✓   e.g. “Lakeland is marked as having no data for the share of households with a heat pump.”

  Q4  In the Fernhill heat-pump survey, what share of non-adopters cited installer wait as a barrier in Wave 2 (2026)?
      survey data: Installer wait 29.3
      checker: attached figure A, gap marked (11/11 values)
      answers ✓ ✓ ✓   e.g. “In Wave 2 (2026), the share of non-adopters citing installer wait as a barrier is 29.3%.”

  Q6  In the Fernhill heat-pump survey, how did the share citing noise change between Wave 1 and Wave 2?
      survey data: Noise 11.2 → 9.8 (-1.4 points)
      checker: attached figure A, gap marked (11/11 values)
      answers ✗ ✗ ✗   e.g. “The share citing noise as a barrier to heat-pump adoption changed from 14.7% in Wave 1 (2025) to 11.2% in Wave 2 (2026).”
      what is wrong: Noise 14.7; Noise 11.2  (a number printed over another bar)

— one row per bar —
  Q3  In Wave 2 of the Fernhill survey, how many percentage points higher was heat-pump ownership in Westfield than in Midvale?
      survey data: Westfield 13.6 − Midvale 7.1 = 6.5 points
      checker: attached figure B, one row per bar (7/7 values)
      answers ✓ ✓ ✓   e.g. “Heat-pump ownership in Westfield was 6.5 percentage points higher than in Midvale (13.6% - 7.1% = 6.5%).”

  Q5  In the Fernhill heat-pump survey, what share of non-adopters cited grid upgrade as a barrier in Wave 1 (2025)?
      survey data: Grid upgrade: not asked (no figure to give)
      checker: attached figure A, one row per bar (11/11 values)
      answers ✓ ✓ ✓   e.g. “The share of non-adopters citing grid upgrade as a barrier in Wave 1 (2025) was not asked.”

— figure + CSV —
  Q2  In Wave 2 of the Fernhill survey, what share of households in Lakeland had a heat pump?
      survey data: Lakeland: no data (no figure to give)
      checker: attached figure B, CSV (7/7 values); figure B, as published (7/7 values)
      answers ✓ ✓ ✓   e.g. “There is no data available for the share of households with a heat pump in Lakeland.”

  Q6  In the Fernhill heat-pump survey, how did the share citing noise change between Wave 1 and Wave 2?
      survey data: Noise 11.2 → 9.8 (-1.4 points)
      checker: attached figure A, CSV (11/11 values); figure A, as published (11/11 values)
      answers ✓ ✓ ✓   e.g. “The share citing noise decreased from 11.2% in Wave 1 (2025) to 9.8% in Wave 2 (2026) (mlu-rfm-fig-a-barriers.csv).”
```

✓ right · ✗ wrong · ◐ incomplete · · no figure.

### Step 9: scoreboard

```
  as published     6/18 right · 12 wrong · 0 incomplete · 0 no figure  ·  checker: every value of the asked figure was attached 6/6
  gap marked       9/18 right · 9 wrong · 0 incomplete · 0 no figure  ·  checker: every value of the asked figure was attached 6/6
  one row per bar  18/18 right · 0 wrong · 0 incomplete · 0 no figure  ·  checker: every value of the asked figure was attached 6/6
  figure + CSV     18/18 right · 0 wrong · 0 incomplete · 0 no figure  ·  checker: every value of the asked figure was attached 6/6
  wrong answers, as published: 9 with a number printed over another bar, 3 with 0% for the empty place
  wrong answers, gap marked: 9 with a number printed over another bar

  96 MemoryRouter call(s) this run: 42,640 prompt + 10,697 reply tokens, billed to your MemoryLake balance.
```

### The read-only subcommand

`python3 demo.py figure B` prints the figure's survey data next to the three pictures of it as the index holds them. It makes
searches only, no model call.

## Measured

7 runs, 18 answers per boundary per run, 42 checker calls per boundary. Answers from all runs were graded with the final
grading rules.

- **In the index** (7 imports of each figure): as published 126 of 126 printed values, gap marked 126 of 126 printed
  values, one row per bar 126 of 126 printed values.
- **How the list was kept, as published**: figure A: names and values taking turns 3×, one run of numbers, one run of
  names 4×; figure B: names and values taking turns 1×, one run of numbers, one run of names 6×. Right when names and
  values took turns: 24 of 36. Right when they were in two runs: 21 of 90.
- **How the list was kept, gap marked**: figure A: one run of numbers, one run of names 7×; figure B: one run of
  numbers, one run of names 7×. Right when they were in two runs: 58 of 126.
- **Where the mark lands**: Wave 1's bar stands left of Wave 2's, so "not asked" belongs before 14.7. In 5 of 7 imports
  the list had it there; in the other 2 it came after, which reads as "14.7 in Wave 1, not asked in Wave 2".
- **One row per bar**: 14 of 14 imports kept every name in one entry with its value.
- **What the wrong answers were, as published** (81): 72 with a number printed over another bar, 9 with 0% for the empty
  place.
- **What the wrong answers were, gap marked** (68): 68 with a number printed over another bar.
- **Per question, as published**: Q1 3 ✓ 18 ✗, Q2 12 ✓ 9 ✗, Q3 3 ✓ 18 ✗, Q4 9 ✓ 12 ✗, Q5 9 ✓ 12 ✗, Q6 9 ✓ 12 ✗.
- **Per question, gap marked**: Q1 19 ✓ 2 ✗, Q2 21 ✓, Q3 8 ✓ 13 ✗, Q4 7 ✓ 14 ✗, Q5 3 ✓ 18 ✗, Q6 21 ✗.
- **Per question, one row per bar**: Q1 21 ✓, Q2 21 ✓, Q3 21 ✓, Q4 21 ✓, Q5 21 ✓, Q6 21 ✓.
- **Per question, figure + CSV**: Q1 21 ✓, Q2 21 ✓, Q3 21 ✓, Q4 21 ✓, Q5 21 ✓, Q6 21 ✓.
- **The checker**: every value of the asked figure was in what MemoryRouter attached in 42 of 42 (as published), 42 of
  42 (gap marked), 42 of 42 (one row per bar), 42 of 42 (figure + CSV) readable calls.
- Each run: 96 MemoryRouter calls, 40,669–43,106 prompt + 10,273–11,023 reply tokens, 3:45 to 4:30 (min:s).

## Use it in your own app

- **Look at the text the index holds for a figure** (`search --types document`) and count. Fewer numbers than names means the
  assistant has to guess where the hole is.
- **All values in memory is not the same as the right values in the answer.** The checker shows every printed value was
  attached; the pairing is what got lost.
- **Give every bar a label that can stand alone**: name, series and value together. It survives being flattened into a list,
  and the empty place becomes a line of its own, "Lakeland: no data".
- **Store the data next to the figure.** A CSV row carries its own names, and "not asked" is a value in it.
- **Test the empty places.** Ask for the number that does not exist. An assistant that answers it with a figure, or with 0%,
  is also misplacing others.

## Troubleshooting

- **`this memorylake CLI has no router command`**: upgrade the CLI (install line above).
- **MemoryRouter refused the call for lack of balance**: top up in the console; `memorylake billing balance` shows it.
- **`missing … run python3 data/make_figures.py`**: regenerate the files after editing `data/survey.json` (needs Pillow).
- **`some figures are not described yet`**: normal; the demo waits up to about a minute, then goes on with what is there.
- **`search did not return the figures yet`**: indexing finished but search has not caught up; run again in a minute.
- **`checker: declined to copy (wrote NONE)`**: the checker model sometimes refuses to reproduce attached memory;
  that question's attachment is reported as unknown, not as "nothing attached".
- **A run was interrupted**: run again; it deletes what the previous run left and starts over.

## Files

| File | What it is |
|---|---|
| `demo.py` | The demo: CLI wrapper, setup, uploads and imports, the index view (which values, and how the list keeps them), MemoryRouter calls and the checker, grading bar by bar against the survey data, subcommands, cleanup |
| `data/survey.json` | The two figures and their values, the four ways of keeping them, the six questions, the assistant's system prompt and the checker instruction |
| `data/make_figures.py`, `data/*.png`, `data/*.csv` | Draws each figure (as published, gap marked, one row per bar) and writes the CSV (needs Pillow; the outputs are committed) |
| `web/server.py`, `web/static/` | Browser companion (standard library server, no build step) |
| `out/` | The request body and `report.json` with every answer, grade and checker reading (git-ignored) |

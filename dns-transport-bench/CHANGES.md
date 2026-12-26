# Changes

What changed, file by file, and what I deliberately left alone. Round six is at the top,
then round five, round four, round three, round two and round one. Everything here keeps the
measurements meaning exactly what they meant before.

## Round six (this pass)

Three changes: real domains in the built-in datasets, the files put where they belong,
and every source file rewritten as short commented blocks. No measurement rule changed:
the cold/warm definition, the priming query, the overhead capture and the cleaning rules
are the same code with the same numbers.

### 1. The built-in datasets name real sites

`example.com` was a placeholder, so a demo run measured whatever the resolver does with
a name nobody hosts. Both shipped datasets now name domains that resolve publicly:

- `dashboard/datasets/five-minute-demo.csv` - github.com replaces example.com. Still 20
  rows: five domains across the four transports, 280 runs each, cold and warm.
- `dashboard/datasets/starter.csv` - github.com replaces example.com, so all three names
  are real.
- `tests/test_dataset.py` gains a test that no shipped dataset may carry a placeholder,
  so a future edit cannot quietly bring one back.

Each of the five names was resolved from a public resolver before shipping:
github.com, wikipedia.org, cloudflare.com, mozilla.org, google.com. The shape of the
dataset and the runtime are unchanged, because only one name changed.

The API examples in `dashboard/server.py` and the 404 hint use `google.com` now, which
is the domain the page opens on. `example.com` survives only in the unit tests, where it
is a synthetic input and never a query.

### 2. The files are arranged

| Was | Is | Why |
|---|---|---|
| `dashboard/test_dataset.py` | `tests/test_dataset.py` | tests are not part of the dashboard package; one folder holds them |
| `docs/experiments/one_dot.py` | `experiments/one_dot.py` | a script in a docs folder is the odd one out; evidence scripts have their own folder |
| `results/bench_*_v5.csv`, `results/overhead.csv` | deleted | byte-identical copies of `results/reference/`; the report quotes the reference files |
| `docs/doq-frontend.md` alone in `docs/` | `docs/` with an index | the folder now says what is in it |

New folder READMEs, so each one explains itself: `docs/README.md`, `experiments/README.md`,
`results/README.md`. `tests/__init__.py` makes the test package importable, and
`tests/test_dataset.py` puts the repo root on the path itself, so it runs from anywhere.

Everything that named a moved file was updated with it: the `Makefile` test target,
`.github/workflows/ci.yml`, `CONTRIBUTING.md` (test command and ownership table) and the
`README.md` project layout. `docker-compose.yml` needed no change: the folders it mounts
(`dashboard/`, `harness/`, `datasets/`, `certs/`, `results/`) all keep their paths.

The delivered zip unpacks to `dns-transport-bench/` with no `.git` inside. The history
lives on GitHub; the copy that was in the zip had a dirty index and half-finished moves
in it, which is a scratch artefact rather than part of the project.

### 3. The code reads as commented blocks

Every source file now opens with a short map of its blocks, and every block starts with
one sentence saying what it does. The long functions were split along the seams that were
already commented:

- `dashboard/server.py` - `measure()` became `prime()`, `measure_cold()`, `measure_warm()`;
  `set_netem()` became `clear_netem()`, `netem_commands()`, `set_netem()`; `do_GET` and
  `do_POST` became one small method per endpoint plus `serve_static()` and `read_json()`.
- `dashboard/dataset.py` - `clean_dataset()` became `_read_table()`, `_parse_row()` (with
  `_domain()`, `_runs()`, `_transport()`, `_mode()`) and `_dedupe()` (with
  `_variant_flags()` and `_identity()`).
- `harness/bench.py` - `connect()` dispatches to one opener per transport; `run_one()`
  became `prime_cache()`, `run_cold()`, `run_warm()` and the CSV loop; the summary table
  is `print_summary()`.
- `harness/overhead.py` - `measure()` became `prime()`, `capture_cold()`, `capture_warm()`;
  the loop, the table and the CSV are three functions.
- `dashboard/static/app.js` - the drawing calls are `drawAll()`; the chart is
  `barChart()`; the tables are `fillCompareTable()` and `fillSpreadTable()`; the dot plot
  is `plotFor()` plus `plotRow()`; the dataset run is `buildPlan()`, `renderDatasetResults()`
  and `showRowErrors()`.

The existing explanatory comments are kept, not replaced: the DoT delayed-ACK note, the
DoQ extra-hop note, why netem is filtered to the resolver IPs, why Do53 has no cold
series, and why the overhead is measured once per transport all still sit next to the
code they explain.

One behaviour difference, in a message only: a row shorter than its domain column used to
report `list index out of range` in the import report; it now says `invalid or empty
domain`. Which rows are kept, and how many duplicates are removed, is unchanged - 8000
random files produce identical rows before and after.

### What was checked

- `make test` - 15 tests, all pass (the 14 that existed plus the placeholder-domain test).
- `python3 -m py_compile` on every Python file, `node --check` on `app.js`.
- The page driven in headless Chrome at 1440 px and 390 px, light and dark: chooser,
  Section 1 before and after a run, Section 2 before and after a run, the import guidance
  and its cleaning report, switching away and back, and the switch bar scrolled on a
  phone. 29 checks pass, no console errors.
- The numbers in those screenshots are stubbed: the measurement modules were replaced by
  fixed stand-ins, because this machine has no Docker, no lab resolvers and no tcpdump.
  Nothing that needs the lab (`make up`, `make smoke`, `harness/bench.py`,
  `harness/overhead.py`, the netem path, the DoQ proxy hop) could be run here.

## Round five (this pass)

Six changes to the dashboard. Only the three page files changed - `dashboard/static/index.html`,
`app.js` and `style.css` - plus `README.md`. `dashboard/server.py`, `dashboard/dataset.py`, the
JSON API and the unit tests are untouched, so no request the browser makes and no number it
shows means anything different.

### 1. The grey helper paragraphs are gone

Every descriptive sentence under a heading or a card title has been removed: the line under
the page header, the paragraph under "Choose what to measure", the one under each section
heading, and the ones under the Query, Transports, Comparison, Every measured query and
Answer card titles, plus the paragraph under the latency-spread table. The two chooser cards
keep one short line each, because two cards with only a title are hard to tell apart, and the
"Measure overhead" checkboxes keep a four-word note on what the tick costs.

What stayed on purpose, because it is a legend or a status rather than an explanation: the
chart legend (cold/warm), the one-line definition of cold and warm overhead under the plots,
the DoT stall caveat in the amber note, the fallback tags on the defaults card, the dataset
overhead line ("measured once per transport, sampled from X"), and every status, empty-state
and error message.

### 2. The domain box starts on google.com

`#name` defaults to `google.com` instead of `example.com`. Nothing else about the query
changed; the built-in datasets still contain their own domains.

### 3. The Examples chips are gone

The four example-domain chips and their handler were deleted from the query card, along with
the `.chips`, `.chips-label` and `.chip` styles. The box is typed into or left at google.com.

### 4. A dataset is imported, not edited

The rows box is gone. The Dataset section now shows the loaded dataset as a **read-only
table** (domain, runs, transport, mode, with a dash where a cell is blank, because blank means
"use the defaults"). A dataset arrives in exactly two ways: chosen from the saved and built-in
list, or imported as a file.

Pressing **Choose a file…** now shows one line above the table before the picker opens: *"The
file must have a **domain** column. **runs**, **transport** and **mode** are optional."* It
stays on the page afterwards, so it is still there while the rows come in.

Under the hood: the imported text still goes to `POST /api/datasets/clean`, which keeps every
valid row and reports the bad ones, and the cleaned rows are held in page state
(`state.datasetRows`) instead of in a textarea. Loading another dataset or importing a file
clears the previous dataset's results, its overhead and its error line, because those numbers
belong to rows that are no longer loaded. `#dataset-run` stays disabled until there is
something to run, so a run started during the first fetch cannot report "choose a dataset"
for a list that was still loading.

`POST /api/datasets/clean` is still used and still server-side: the file is untrusted input
and the browser never decides what a valid row is.

### 5. The save actions appear only after a run

**Save dataset** and **Save dataset results** moved out of the two cards they were in and into
one row under the results, hidden until a run completes (`#dataset-actions`). The name to save
under moved with them. Pressing either before a run is now impossible rather than a status
message. Importing a new dataset hides the row again, so the buttons always belong to the run
on screen.

One CSS detail worth knowing: the row is `display: flex`, which beats the `hidden` attribute's
own `display: none`, so `.save-row[hidden]` sets it again. Without that the buttons were
visible while `element.hidden` was true - caught by comparing the computed style in the
browser, not the property.

### 6. No failed or errors columns

- **Dataset results table**: `Cold failed`, `Warm failed` and `Errors` are gone; it is Domain,
  Runs, Transport, Mode, Cold ms, Warm ms.
- **Latency spread table** (Section 1): the `Failed` column is gone.
- **Both CSV exports**: `cold_failed`, `warm_failed` and `errors` are gone from
  `compare_<domain>.csv` and `dataset_results.csv`.

Because the table no longer has an error column, a dataset row that comes back with errors is
named in one line under the table instead ("1 row returned errors. error.example via DoT:
cold: TimeoutError"), so a broken row still cannot hide behind an `n/a`.

### Phone layout

The three dataset tables are the new content, and on a 390 px screen they were cut off at the
card edge. They now fit: a size smaller, tighter cells, headers that may wrap at the slash in
"warm packets/query" (a zero-width space gives the break a place to happen), and the mode cell
reads `Cold`, `Warm` or `Both` in a table - the Defaults card still spells "Cold and warm" out
in full where the choice is made. Measured in the browser: all three tables are 336 px wide
inside a 336 px container, with no sideways scroll.

### What I checked

Headless Chrome at 1280x900 and at 390x844, light and dark: the chooser, both sections with a
run each, switching back and forth (Section 1 keeps its results), the import guidance, an
import with a deliberately broken row, a run with a deliberately failing row, and both CSV
downloads (checked by reading their header line). 33 assertions in the desktop pass and none
failed. Numbers in the screenshots come from a stub backend, not from the lab.

### What I could not check

Docker, so nothing about the real measurements, `tc netem`, or the actual resolvers. The
backend files were not touched, so the only risk there is that the page now sends what it used
to send, one call at a time.

## Round four (this pass)

The page no longer stacks its two sections: it opens on a chooser, and only the chosen
section is on the page. No request the browser makes changed, and `dashboard/server.py`,
`dashboard/dataset.py` and the unit tests were not touched.

### The chooser is the start of the page

**`dashboard/static/index.html`** - the header is followed by one `#chooser` card with two
big options, "One domain, every transport" and "Dataset". Each carries its section number,
a title and one line saying what it does; on a phone they are full-width and about 100 px
tall, so they are comfortable to tap. Under the card there is one empty `#stage`, and the
two sections now live in `<template>` elements (`#tpl-single`, `#tpl-dataset`) that are not
part of the page until one is chosen.

**`dashboard/static/app.js`** - new `sections` registry and a `choose(name)` function:

- the first time a section is chosen it is cloned out of its template and wired once
  (`buildSingle()` / `buildDataset()`);
- the node is then kept in memory, so choosing the other section *removes* it from the page
  rather than destroying it. Its inputs, its results, its tables and its charts are all
  still there when it comes back, which is what makes switching free;
- the two options stay in the card and become a slim switch bar (`#chooser.compact`) that
  is `position: sticky` at the top, so the other section is one tap away at any scroll
  depth, on desktop and on a phone. The section that is showing is marked with `✓` and
  `aria-pressed="true"`, so the state is not carried by colour alone;
- nothing is remembered across a page load: no `localStorage`, no hash, no remembered
  section. Every load opens on the chooser with an empty stage.

Each section's elements are now looked up inside its own node and held in a module object
(`S` for Section 1, `D` for Section 2) instead of by `document.querySelector`. That is what
lets a run that is still going draw into its tables while its section is off the page, and
it keeps the two sections from reaching into each other's controls. The one shared piece of
state is the existing `state.busy` run lock, so a run left going in the section you switched
away from still blocks a second one.

### Network conditions

The card is built once from `#tpl-netem` and moved into whichever section is showing, into
that section's `.netem-slot`, directly under its heading. It is deliberately not duplicated:
there is one `tc netem` setting behind it, so two copies could only disagree. Every time a
section is opened the card re-reads `GET /api/netem`, so what it shows is what the lab is
actually applying, not what the other section left in the boxes. Its hint says so.

### Everything else kept

Import cleaning and its report, the fallback tags, overhead measured once per transport for
a dataset run, both CSV exports, dark mode and the phone layout are unchanged in behaviour;
they only had to be pointed at the section's own element references. The CSV column sets and
file names are identical.

### Smaller things

- The switch bar shrinks the two options to pills on a phone and keeps them side by side, so
  the sticky bar is about 70 px tall instead of two stacked cards.
- Switching section from deep in a long page scrolls the new section's heading into view
  under the bar instead of leaving you in the middle of it.
- The hero line now says the page shows only the section you pick.

### Documentation

`README.md`: the Dashboard section describes the chooser, the switch bar and what survives a
switch, and the status list gains the chooser as item 9.

### What I could not check

Anything that needs Docker: no live DNS, no packet capture, no `make smoke`. The page was
checked in a browser against a stub backend that returns fixed numbers, so the chooser, the
switching, both sections, the import report and both CSV downloads are real, but the timings
in the screenshots are not lab data. The 14 unit tests pass (`python3 -m unittest
dashboard.test_dataset`).

## Round three (this pass)

The page is now two sections instead of a tab bar. Nothing about how a query is measured
changed: `dashboard/server.py`, `dashboard/dataset.py` and the unit tests were not touched,
and every request the browser makes is the same request it made before.

### The page, top to bottom

`dashboard/static/index.html` is rebuilt around two sections that each stand on their own.

**Network conditions** moved out of the Query card and up to its own card above both
sections. It is one `tc netem` setting that both sections measure under, so it could not
sit inside either one without the other silently depending on it. Its hint says so.

**Section 1, "One domain, every transport"** absorbs the old Single transport and Compare
tabs:

- Query card: domain, repeats, test mode, the "Measure overhead" box and the example chips.
- Transports card: the four transport cards are now the selection. Clicking one ticks or
  unticks it (`aria-pressed`), a tick badge shows the state, and the Run / Save CSV row sits
  under them. One transport is enough to run; two or more produce a winner on each measure.
- Results, drawn as each transport lands: the comparison chart with the latency / bytes /
  packets switch and its legend; a **Comparison** table (cold ms, warm ms, cold bytes, warm
  bytes per query, cold packets, warm packets per query); a **Latency spread** table (median,
  mean, min, max and failed, cold and warm on their own row); **Every measured query**, one
  dot plot per transport; and **Answer**, one line per transport.

**Section 2, "Dataset"** is the rows box, its hint and worked example, saved and built-in
datasets, import, Save dataset and its cleaning report, then its own **Defaults for blank
cells** card (repeats, test mode, transport toggles, all tagged "fallback", plus its own
"Measure overhead" box) and its own run with the results table and the dataset-wide
overhead summary. It no longer borrows the repeats, mode or transport selection from
Section 1, which is what lets the two sections be independent.

### What was deleted

- **The Encryption tab**, its markup and its stylesheet block (`.enc`), and the sentence
  that only it used. Nothing else referenced it.
- **The tab bar**: the `.tabs` and `.panel` CSS, the tab-switching code in `app.js`, and the
  `hidden` panel attributes. There is no empty tab and no dead pane.
- **The old single-transport radio picker** (`state.pick`, the `aria-checked` cards). The
  transport cards are the same cards, now multi-select.
- **The Compare toolbar's separate toggle row** (`#c-sel`, `.tog` pills). The cards do that
  job; the pill style survives for the dataset's fallback transports.

### Kept exactly as it was

Import cleaning and its report, the fallback tags (now on the dataset's own defaults), the
overhead measured once per transport for a dataset run, Save dataset results, both CSV
exports, dark mode and the phone layout. `app.js` keeps its structure and comments, with the
two sections as its two halves.

### Smaller things

- The comparison table's byte and packet figures now use the same formatter as the dataset
  overhead table (`fmtCount`), so the same number does not read "2.00" in one table and "2"
  in the other on the same page. Latency keeps its own formatter. The CSV is unchanged.
- On a phone the transport cards go two-up instead of one per row, so the results are not a
  screen and a half below the Run button.
- The "Series" column of the latency table is left-aligned, because it holds words.
- A checkbox's explanation now sits on its own line instead of running on from the label.

### Documentation

`README.md`: the "three tabs" paragraph is now the two sections, the dataset run is
described where it now lives, the fallback sentence points at the Dataset section's
defaults, and the status list no longer claims an encryption view.

### What I could not check

Anything that needs Docker: no live DNS, no packet capture, no `make smoke`. The page was
checked in a browser against a stub backend that returns fixed numbers, so the layout,
every click path, both CSV exports and the import report are real, but the timings in the
screenshots are not lab data. The 14 unit tests pass (`make test`).

## Round two

The three changes you approved after round one. The section below ("Round one") still
describes the previous pass; nothing in it was undone.

### 1. The Rows hint, and a worked example under the box

**`dashboard/static/index.html`** - the line above the rows box said "Rows: Columns:
domain, then optional runs, transport, mode. Headers are optional and one domain per line
also works." It now says "One domain per line. After the domain you can add runs, transport
and mode, in that order; a header row is optional." Under the box (outside it, so it cannot
be edited by accident) there is one worked example: `example.com,5,DoH,cold` for a row with
every cell filled, and `wikipedia.org,,,` for the blank-cell case, naming what each blank
cell falls back to. The paragraph that used to repeat those fallbacks under the Save button
is gone, because the example now says it once.

**`dashboard/static/style.css`** - styles for the hint line, the example line and the inline
`<code>` values.

### 2. Overhead once per transport for the whole dataset

Before: every dataset row called `/api/compare?...&overhead=1`, which cost about 5 s per
transport per row, and `app.js` then discarded `result.overhead`. A 20-row dataset paid for
20 captures per transport and showed none of them.

**`dashboard/server.py`** - new endpoint:

    GET /api/overhead?name=example.com&transports=dot,doh
    -> {"name": ..., "netem": {...},
        "results": [{"transport": "dot", "label": "DoT (TLS 853)",
                     "overhead": {"cold_packets": 17, "cold_bytes": 3304,
                                  "warm_packets": 2.2, "warm_bytes": 277.6}}, ...]}

It runs `overhead.measure()` once per transport, takes the same `RUN_LOCK` as a measurement
(a capture and a timed run would disturb each other), and returns a per-transport error
object instead of failing when a capture cannot run. The name/transport parsing moved into
`parse_name()` and `parse_transports()` so `/api/compare` and `/api/overhead` validate the
same way; `/api/compare` behaves exactly as before.

**`dashboard/static/app.js`** - the dataset run now:
- builds the whole plan (one task per row per transport) before starting, so progress can
  count down and the overhead step knows which transports the run will use;
- calls `/api/overhead` **once** for those transports, sampled from the first valid domain
  (`measureDatasetOverhead()`), unless "Measure overhead" is unticked;
- calls every row with `overhead=0`, so no row pays for a capture;
- draws the figures in a summary table under the results (`renderDatasetOverhead()`), one
  row per transport, captioned with the domain they were sampled from;
- writes them into the saved CSV as `overhead_cold_packets`, `overhead_cold_bytes`,
  `overhead_warm_packets_per_query`, `overhead_warm_bytes_per_query`, plus
  `overhead_sampled_from`. The values repeat on each row so one row is readable on its own.
- `fmtCount()` prints counts and byte totals as whole numbers above 100 and one decimal
  below, so a packet count does not read "2.00".

The Compare and Single tabs are unchanged: one domain over one transport still measures its
own overhead when the box is ticked, which is correct for a single run.

### 3. A five-minute demonstration dataset

**`dashboard/datasets/five-minute-demo.csv`** - 20 rows: five real domains (example.com,
wikipedia.org, cloudflare.com, mozilla.org, google.com) on all four transports, 280 runs
each, cold and warm. It appears in the picker as "five-minute-demo (built-in)".

Where the size comes from (per-query costs used in this project: cold DoT ~44 ms, DoH
~56 ms, DoQ ~100 ms, warm sub-millisecond):

    per row with R = 280 runs, mode = both
      Do53  1 prime (~0.3 ms) + 280 warm x 0.3 ms                    ~  0.1 s
      DoT   1 prime 44 + 280 cold x 44 + warm (44 + 280 x 0.5)       ~ 12.5 s
      DoH   1 prime 56 + 280 cold x 56 + warm (56 + 280 x 1.0)       ~ 16.1 s
      DoQ   1 prime 100 + 280 cold x 100 + warm (100 + 280 x 1.5)    ~ 28.6 s
                                                          per domain ~ 57.3 s
    five domains                                                     ~286.6 s
    overhead, once per transport, 4 x ~5 s                           ~ 20.0 s
                                                              total  ~306.6 s  (~5.1 min)

The priming query and the untimed warm-up query are counted because `measure()` really
performs them. Do53 has no cold series (UDP has no connection), which is why its row costs
almost nothing.

**`dashboard/test_dataset.py`** - one new test pins the shipped file: 20 rows, five domains,
four transports, 280 runs, no errors, no duplicates. 14 tests, all passing.

**`README.md`** - the dataset section explains the once-per-transport overhead and lists the
two built-in datasets; the status list ticks the dataset-wide overhead item.

### Left alone on purpose

- **What the measurements mean.** `measure()`, `bench.run_one()`, `overhead.measure()` and
  the priming/untimed rules are untouched, so no number in the report changes.
- **The results CSVs.** `results/*.csv` and `results/reference/*.csv` are untouched.
- **The Compare tab's own overhead.** A single comparison still measures its own overhead;
  only the dataset path changed.
- **The empty compare table card.** It is an empty box until a comparison has run. Pre-
  existing, cosmetic, and not part of what you approved, so it stayed.
- **`0.0.0.0:8080` and the forwarding resolver.** Still open, as listed in round one.

## What changed (round one)

### Dashboard: the page

**`dashboard/static/index.html`**
- Split into clear sections: a header, a two-card setup row (Query next to Network
  conditions), a full-width Dataset card, then the three tabs.
- The dataset editor is no longer nested inside the Query card, so it has room and its
  own heading.
- The Compare tab's single crowded button row became a toolbar with transports on one
  row and actions on the next, and the dataset run moved into its own "Dataset run" card
  next to the table it fills.
- Added `class="fields"` grids so fields line up instead of wrapping unpredictably, plus
  a `fallback` tag next to the repeat count and mode labels to say what they are.
- Added a cleaning-report container (`#dataset-report`) under the editor.
- Added `<link rel="icon" href="data:,">` so the browser stops requesting a missing
  favicon (it was the only console error on the page).
- The Encryption tab's table became a grid of four cards with the same text.
- Every section now carries a short comment saying what it is for.

**`dashboard/static/style.css`**
- Rewritten, same theme: the light and dark palettes, the four transport colours and the
  `--cold` swatch keep their names, so nothing else had to change.
- Spacing scale, clearer card headings, consistent control heights, a sticky table header,
  hover states on table rows, and a `.push` helper so a secondary button can sit at the far
  end of a row without a special case.
- Two-column setup layout above 900 px; single column below; a phone layout at 520 px.
- Charts keep a readable width under 700 px and their box scrolls sideways, instead of
  shrinking the labels to a few pixels.
- Table wrapper (`.scroll`) everywhere a table can get wide, so it scrolls instead of
  squashing.
- `prefers-reduced-motion` now also cancels the hover transforms.

**`dashboard/static/app.js`**
- **Dataset import now keeps valid rows.** `cleanDatasetText()` used to abandon the whole
  import when the server reported any bad row. It now keeps the good rows, shows a report
  listing every dropped row with its line number and reason, and only gives up when there
  is nothing valid left. It also returns the whole result, so the status line can say
  "3 row(s) imported, 2 dropped".
- **The import replaces the editor contents; a blur, save or run does not.** Rewriting the
  text on blur would delete a half-typed line under the user's cursor, so cleaning on blur
  now only reports.
- **`#dataset-run` no longer demands a global repeat count when every row has its own.**
  The repeat box is a fallback, so it is only required for rows that need it, and the error
  message says exactly that.
- Chart axes round up to a readable maximum, so the grid reads 0 / 5 / 10 instead of
  0 / 3.31 / 6.62, and one axis uses one number format.
- The empty-chart message now matches the chosen metric ("No timings to show" for latency,
  "No overhead data" for bytes/packets) instead of always blaming overhead.
- Comments on every function and every block.

### Dashboard: the backend

**`dashboard/dataset.py`**
- Commented throughout, including why a bad row is skipped instead of failing the file and
  how the duplicate rules work.
- Removed one dead branch (`if mode_text and not transport_text:` assigned both variables
  to their own values). Behaviour is unchanged; the cold/warm-in-the-type-column case is
  still handled by the `elif` below it.
- The header-alias lookup is precomputed once at import instead of rebuilding the alias set
  for every cell of every row.
- The header row is now mapped once per file instead of twice.
- Public behaviour, return shape and messages are unchanged.

**`dashboard/server.py`**
- Commented throughout: what each endpoint is, and why cold, warm and the untimed priming
  query are measured the way they are.
- Reuses `NAME_RE` from `dataset.py` instead of keeping a second copy of the domain regex.
- Static-file serving now compares against the absolute static root with a path separator,
  so a sibling directory such as `/dashboard/static-old` can no longer be served, and a
  relative `STATIC_DIR` works.
- No endpoint, parameter, or response field changed.

**`dashboard/test_dataset.py`**
- Comments on each test.
- Five new tests that pin down the rules the import depends on: a row with no domain is
  dropped whatever else it holds, a bad row in the middle keeps the rows after it, a repeat
  count outside 1-1000 is reported, semicolon files without headers are read, and blank
  lines are ignored. 13 tests, all passing.

### Harness

**`harness/bench.py`**
- Commented: what each transport's `connect()` does, and what the timers do and do not
  include.
- The quick-ack comment now says what the data shows: it reduces the Unbound delayed-ACK
  stall but does not remove it, so some cold DoT queries still include it. (The old comment
  claimed it removed the stall.)
- `check()` now documents that an NXDOMAIN or an empty answer counts as a failed query.
  Behaviour unchanged: that is the rule the report's numbers were produced with.

**`harness/overhead.py`**
- Commented: the capture filter per transport, why the pcap reader skips packet bodies, why
  ten warm queries are averaged.

**`harness/smoke_test.py`**
- Commented, and the module docstring says plainly that this is a wiring check, not a
  benchmark.

**`harness/README.md`** — now describes the three scripts that exist, and that the
dashboard imports `bench.py` and `overhead.py`.

### Housekeeping

- **Deleted `services/` at the repo root.** It was an older copy of
  `dns-transport-bench/services/auth/` that nothing builds: its Dockerfile installs no
  packages, so it could not have started NSD, and Compose builds
  `dns-transport-bench/services/auth`. Recoverable from git history if you want it.
- **Deleted `dns-transport-bench.zip`** at the repo root, a 17 KB snapshot of the repo from
  7 October that nothing references. Also recoverable from git history.
- **Deleted `dns-transport-bench/datasets/starter.csv`**, a byte-identical copy of
  `dashboard/datasets/starter.csv`. It made the starter dataset appear twice in the picker.
  The built-in copy is untouched.
- **Deleted the two `__pycache__` folders.**
- **`scripts/*.sh` are executable again** (they were stored as 100644, so a fresh Linux
  clone would have failed `make up` at `./scripts/gen-certs.sh`).
- **`.gitignore`**: added `!results/reference/` so the runs the report quotes can be
  committed. Everything else about results is still ignored.
- **`Makefile`**: added `make help` and `make test` (the dataset unit tests, no Docker
  needed). `make clean` no longer deletes `results/reference/`.
- **`.github/workflows/ci.yml`**: runs the unit tests first, and every step now sets
  `working-directory: dns-transport-bench` (the project is not at the repo root, so the old
  workflow would have failed on the first command).
- **`docker-compose.yml`**: comments only. Same services, ports, volumes and addresses.
- **`README.md`**: added the project layout, a Dashboard section, the cleaning rules, the
  DoT confound, and a Status section that ticks what is done and lists what is next.
- **`CONTRIBUTING.md`**: added `make test` to the workflow, and a row for the dashboard in
  the ownership table.
- **`docs/experiments/one_dot.py`**: its docstring said to run it from `/harness`, where it
  no longer lives; it now says how to copy it in and run it.

## What I deliberately left alone

- **How anything is measured.** `measure()`, `bench.run_one()` and `overhead.measure()`
  still open, time and close connections exactly as before; cold still stops the timer
  before `close()`; the priming query is still untimed. No number in the report changes.
- **`check()` counting NXDOMAIN as a failure.** Changing it would change what the existing
  results mean. It is documented instead.
- **Do53 having no cold series.** UDP has no connection to open, so the cold column stays
  `n/a`.
- **The dataset run asked for overhead on every row and discarded it.** That was a real
  waste of about 5 s per transport per row. Fixed in round two, above.
- **The dashboard still listens on `0.0.0.0:8080`.** Binding it to `127.0.0.1` is safer but
  would stop you opening it from another device on the network, so that is your call.
- **No local forwarding resolver.** Nothing here encrypts ordinary plain-DNS traffic; the
  DoQ proxy runs the other direction.
- **Your results.** `results/*.csv` and `results/reference/*.csv` are untouched.
- **The zone, the Unbound configs, dnsproxy, the certificates and the client image.**
- **The JSON API.** Same endpoints, same fields, so anything you wrote against it still
  works.

## What is still unfinished, in the order I would do it

1. **Long runs as background jobs.** A dataset of 50 domains at 20 runs holds one HTTP
   request open for minutes; the page cannot show progress or cancel. A job with a poll
   endpoint and a cancel button fixes the worst usability problem left.
2. **Bind the dashboard to `127.0.0.1:8080`.** Anyone on the network can currently reach it,
   and it can change the machine's network settings.
3. **A local forwarding resolver** so ordinary plain-DNS traffic is encrypted on the way
   out. This is the doctor's suggestion made concrete, and it is a new container plus a
   client config, not a change to the existing lab.
4. **The "prove the encryption" button.** Capture one query per transport and show whether
   the domain name appears in the packets. It is the strongest demo you have, it reuses
   `overhead.py`, and it answers the doctor's question directly.
5. **Split `server.py`** into `measure.py`, `datasets.py` and `routes.py` as the chat
   proposed. Worth doing once the job runner exists, not before.
6. **Fix the README's roadmap claims in the report** if the report still says anything is
   unfinished that is now done.

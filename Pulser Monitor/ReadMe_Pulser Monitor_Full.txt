Pulser Monitor — Detailed information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
Verified against source: 2026-11-30
  (main.py ~20 800 lines, pm_library.py, pm_measure.py, scan_share.py 135)
-----------------------------------------------------------------
Short version: ReadMe_Pulser Monitor.txt  ("ReadMe" button)
Code map:      STRUCTURE.md
-----------------------------------------------------------------

PySide6 GUI that scans the diode-array cameras over a chosen time window and counts every **blink** — every time a pulser went out while the array ran at full power — with the pulser, the time to the millisecond, and whether it went out fully or only dimmed. It also reports the diodes that died, whole-array trips (and which pulser most likely caused them), how many times the diodes had to be switched back on, and how long the array spent warming up.

---

## Quick Overview

| Tab | What it does |
|-----|--------------|
| **Pulser Map** | The array's headline numbers as tiles above it (the same as on Statistics). Grid of the array. In **Status** it runs green (never even flickered) through to light red (the worst pulser on the page), with a colour bar under the map from 0 to the most times out; a pulser dead the **whole** window is dark red ("dead whole window"), and a small x marks any that took the whole array down (its legend entry appears only when one is on the map). "Dead the whole window" means never lit at full power — or lit for under 15 minutes in all (2 % of the full-power time in a short window): a pulser lit only while the array warmed up, or for a moment between two dead runs, is red like its strip. Each cell says how many times it blinked and, for a death, from when to when: "† 31.08. 09:11 – 03.09. 14:02", "† start – …" (dead from the start), "… – still dead". On the All page (four arrays side by side) the cells are short — the blink count alone, "† 31.8.–3.9.", "† –3.9.", "† 31.8.–", "(2×)" for two dead runs, nothing on a pulser dead the whole window — and every label shrinks to fit its cell, again when the window is resized; a **time strip** at the bottom of the cell of a **dead** pulser (dead the whole window or part of it) runs from the first day to the last — green lit, red dead, grey not at full power — so when it died or came back is seen at a glance; a pulser that never died has no strip (since 30 Nov 2026). **Rep. rate: Both | 0.2 Hz | 3.3 Hz** above the map recounts the blinks, the colours and the tiles for that rate alone. Names and numbers are black on a white label (no hatching). Hover for a per-pulser readout; click to list that pulser's events (time to the millisecond, `Drop` and `Level` — how deep it went) on a timeline, over its own score with the two lines it is judged by (the score is brightness ÷ the pulser's own normal level, 1 = normal — not an intensity; the lines are "Dark below" and the pulser's own full-blink line, labelled e.g. "blink < 0.80" and "full blink < 0.51"). The event table sorts by any column (click its heading) and filters by `Kind`, `Drop ≥` and `Duration ≥`; ◀ ▶ and the slider walk the rows as shown. Moving the boundary between the maps and the table scrolls them sideways instead of squeezing them. **Click an event row** and the map makes way for that event's images: **Reference (all lit)** (the bundled reference), **Before** (the last image before the event with this pulser lit), **Dark** (the image with the lowest score inside the event) and **After** (the first image after it came back, or "not back in the window"), each with its time and the pulser's score. They show the pulser and its neighbours with the pulser boxed in orange; **Whole array** (or a click on an image) shows the whole array, **Close-up** goes back. All four share one grey scale (from the Before image), so a dark pulser is genuinely darker. Images are read in the background and kept, and the rows either side are read ahead, so stepping through the rows (click, ◀ ▶, slider) is quick. **Close** brings the map back |
| **Statistics** | The headline numbers as tiles (blinks, pulsers that blinked, alive, dead, array outages, restarts, time judged at full power) with every dead pulser as a red badge; a bar of **where the time went** (full power, below full power, warm-up, pulser outage, short stop, long stop, no data, not analysed — the Run Graph's colours) for this array and one for **all four arrays** (all at full power / warming / maintenance with 3, 2, 1 lit / all off); the **array stops** by kind; blinks per pulser **per N shots** (full and partial stacked, over the shots the pulser was alive for); blinks over time per N shots; and **how long a blink lasted** — how many camera frames the pulser stayed dark until it lit again, bars 1…Bypass (7) plus "longer", the seconds under each (0.3 s a frame at 3.3 Hz, 5 s at 0.2 Hz; both rates side by side). Only blinks the array ran through (dropouts and faults — a trip took the array down). The length comes from the first and last dark frame; when the frames either side were not one camera frame away it is drawn as a white bar with a coloured edge, "not exact — at least this long". All pulsers, or one picked on the pulser grid beside it. Text is left only for a failed gate or full-power reading. **Click a row in "Stretches at full power"** and the tiles, bars, charts and the pulser events log show that stretch alone; "Whole window" goes back. The time bar's legend names each colour once, without lengths. Below, eight logs: the **stretches at full power** (what blinked in each), every **pulser event** (blinks included), the **array stops** (pulser trip / dead pulser / restart attempt / short stop / long stop, with the culprit and what became of it — the kind can be changed by hand), **Time** (every category of "where the time went" with its exact length and % of the window, one column per bar), **all four arrays** together (operation / warm-up / maintenance with 1-3 arrays / all off, from the dump buses), **Arrays side by side** (one row per array: full-power time, shots, blinks, blinks per N shots, outages, outages per N shots, full-power time between outages, all stops, "Restart brought the pulser back" — how many culprits lit again after the restart — and dead pulsers), **Downtime by pulser** (each culprit: outages caused, total downtime, longest, kinds; the longest-dark culprit carries the stop) and **Stop lengths** (per kind: count, total, shortest, median, longest). The tile "judged at full power" is the same time as the full-power piece of the time bar (since 30 Nov 2026) |
| **Rates & trends** | How **often** the pulsers blink, always **per N shots at full power** (see *Shots*): nights, weekends, pauses and stops hold no shots, so a week-long window does not dilute a rate, and 0.2 Hz and 3.3 Hz compare. **Rate per [1000] shots** (the number is yours to change, the same box on Statistics and History); **Rep. rate** Both / 0.2 Hz / 3.3 Hz (see *Repetition rate*); **Blinks** all / full / partial — all remembered across arrays for the session. Graphs: the rate over time (a bar per hour up to two days, per day beyond, the window's time classes shaded behind); by hour of day, all days together (count ÷ shots in that clock hour); pulser × day (× hour on a short window, only hours with full power) — the 20 worst pulsers, the rate in each cell, grey = no full power, ▲/▼ after a name whose rate is rising/falling; and **how deep the blinks went** — each blink's level against its own pulser (100 % = its normal level, 0 % = as dark as it reads when dead, never below 0; lines named dead / partial dropout / functioning) in 2 % steps, partial pink and full red, so every pulser can share one graph; with all pulsers shown they are pooled on this scale, with one picked it is that pulser alone. The lines "dead" (0 %), "full" and "dark" are named above the plot (see *How deep a blink went*). Hover any cell or bar for its numbers in words; click a row of the pulser × day map to pick that pulser. Below, the **ranking** (worst rate first, sortable; hover a cell for what it means): full, partial, rate (over the shots the pulser was alive for), the rate at 0.2 Hz and at 3.3 Hz, **shots between blinks** (its shots ÷ its blinks), typical and deepest drop, **level vs dead** (see *How deep a blink went*), **trend** (▲ when the last third of the operating days has at least double the first third's rate, ▼ at most half, — otherwise; empty with < 3 operating days or < 5 blinks). Click a row, or a pulser on the pulser grid on the right (full height), and every graph shows that pulser alone. A bin with fewer than 200 shots gets no rate; the trend counts only days the array ran 15 min or more. On "All", each array's blinks are divided by its own shots and the rates added up; pulsers are named DA1 A7. **Export rates (CSV)** writes the ranking (`pulser_rates_<array>.csv`: shots, blinks_per_<N>_shots, shots_between_blinks, the same per rate, median/max drop, trend) and the picture; the Statistics export and "Export all" write it too. The Statistics tiles gain **blinks per N shots** |
| **History** | Every scanned day added up — see *History: every scanned day* |
| **All Data** | One sortable row per pulser — blinks, partial blinks and the rest — for this array or for all four at once (dates dd.mm. hh:mm); CSV export |
| **Run Graph** | **3D tower** (default): the array's grid on the floor, each cell coloured as on the Pulser Map's Status view, time going up. Every blink is a marker above its pulser (coloured by kind, hollow for partial), a dead pulser a red column from its death until replaced or the end, and pulser outages, short and long stops, warm-up and un-analysed time are bands on the two back walls at their height. Drag to turn; "Angled", "From above" (where the blinks were) and "From the side" (when) set the view; click a marker for the pulser, its kind and the time. **2D rows**: state of every pulser over real time — ON / OFF / no data, with warm-up, below-full-power, long-stop and un-analysed stretches shaded across the full height. Rows are split by thin white lines. Every blink is a circle on its pulser's row, coloured by kind (hollow for a partial one; a hollow black diamond where a dead pulser was replaced; a dead pulser has no marker — its row is red), outage starts are marked, the array's first and last judged frame are labelled, and hovering reads out the Prague time and that pulser's score under the cursor (click to pin it) |

Left panel: coloured groups, each folded or unfolded by a click on its title (**Expand all** / **Collapse all** at the top; which groups are open is remembered in `%APPDATA%\PulserMonitor\sections.json`). From the top:

| Group | What is in it |
|-------|---------------|
| **Time window** | **Time window** opens the *Time window* dialog: a calendar and an `Hour:` box under **Start point** and under **End point** (`Now` sets the end to the current day and hour). The end hour is taken to its last second, so 7 to 21 means 07:00:00-21:59:59. **Detailed time window** opens a graph of the PVs over the time window, to drag out the stretches to scan — see *Windows picked on the PV graph* below. The buttons say how far the choice has got: both **red** until the time window is picked (the scan would use today from midnight); then **Time window** is green and **Detailed time window** **yellow** (optional, nothing picked); both **green** once stretches are picked too. In the dialog's calendars a day already in the data library is **light green** (the whole analysed hours held for every ticked array) or **pale yellow** (part of it); hover a day for the hours per array; the line under the calendars says how much of the picked window is held and which days are missing. **Show from library** (under Scan / Stop) shows the window from the library — enabled when the library holds all of it for the ticked arrays; the line under the window text says what the library holds, with **Open folder**. See *The data library* |
| **Cameras** | A small table, one column per array (**DA1** to **DA4**). **Scan** = read this array in the next scan (unticked arrays are not read at all, and their ROI button is greyed). **View** = show this array's results in the six tabs — one at a time, enabled once a scan has read the array. Switching is instant: after a scan the Statistics and Run Graph of every array are drawn ahead, one page at a time in the background |
| **ROIs** | **DA1** … **DA4** (two by two) open the ROI editor; **Load configuration** loads saved boxes for every array |
| **Detection** | **Calibrate** (enabled after a scan) measures the best values for Detection, Stops and Advanced in the last scan, pooled over every array read, and shows them in a table — *Setting / Now / Suggested / Measured from*, one tick per row. Nothing changes until **Apply ticked**; then scan again. Each value is the middle of the empty stretch between two measured groups: healthy ripple and blinks (Dark below), full and partial blinks (Full blink below), normal frame spacing and the shortest pause (Gap factor), archive hiccups and real stops (Outage from), blank and warm-up frames (No-data level), quick and long stops (Short stop up to — unticked by default, it is the operator's number). Warm-up level is "auto" when every array has its warm-up reference image. Too little data → "keep". The operator's rules (Dropout up to, Culprit dark from, Bypass, Replaced if back after, Dead after, Never lit, Debounce) are never proposed. Then: Dark below, Full blink below, Use reference baselines |
| **Analysed time** | the hour rule, the high-power key, full power |
| **Stops** | the settings that decide what an array stop was: Short stop up to, Outage from, Culprit dark from, Bypass, Replaced if back after, Dropout up to |
| **Advanced** | folded at first — still used, rarely worth changing: Gap factor, No-data level, Dead after (restarts), Never lit dead after, Warm-up level, Debounce |
| **Map** | **Heatmap** picks what the Pulser Map's cell colour means: `Status` (the default), `Blinks`, `Partial blinks`, `Dropouts`, `Faults`, `Trips`, `Caused trips`, `Total outages` or `Uptime %`; **Export map (PNG)**, **Export events (CSV)** |
| **Scan** / **Stop** | always visible, not in a group. When the program runs on its own, a red **Stop Scan** button at the bottom right of the window does the same as **Stop**; both are usable only while a scan runs. Stop ends the reading at once, the measuring processes included, and the results of the last finished scan are never cleared by it |
| **Started** / **Elapsed** / **Data** / **Speed** / **Left** | the one time table, under the progress bar at the top, for every long job — Scan, Show from library, export, import. Updated every second: the clock time it started, how long it has run (reading, analysis and drawing the tabs included — the clock stops after the last tab is drawn), frames or megabytes done of all, frames or MB per second, and a rough estimate of the time left — or the step running now ("analysing", "drawing the tabs"). The figures of the last job stay until the next one; the log's "All done" line gives the total time too |
| **Export / import**, **Log** | the full CSV, *Export all (folder)*, *Export report* / *Import report* (the whole scan to one file and back, with a progress bar and timing figures; one file per month, several opened joined), *Split report by month*, *Export graphs* (picked graphs to PDF / JPG); the scan log |

The arrays are called **DA1 to DA4** everywhere — on screen, inside the CSVs and in the names of exported files. Only PV names keep the archive's `PD<k>M1`, and the saved ROI file keeps its old keys so older configurations still load.

Note the difference between the **time window** (which frames are read off the share) and **Analysed time** (which of them are judged). The window is what you ask for; the gate is what the laser was actually doing.

---

## Files

| File | What it is |
|------|-----------|
| `main.py` | The whole application — measurement, analysis and UI in one file. Run it directly: `python main.py` |
| `pm_library.py` | The data library: every scanned / imported day kept on this PC as numbers (no Qt, no pickle) — see *The data library* |
| `testing\test_library.py` | Test of the data library: days cut at midnight, partial scans merged, a re-scan replacing exactly its time, missing parts, the index, days read only in part (thin) told from days read in full, a scan saved and shown again from the library in a fresh window with the same stops and events, the calendar tint; and the History's new figures (alive shots, Watch, stops, range) |
| `testing\test_ptm1.py` | Test of `pm_ptm1` on made-up shots: Prague time → UTC (the autumn hour that comes twice), dips at one waveplate, source per hour, the clock offset per array, every blink's PTM1 status, unexplained dips with the arrays that had no frame, the archiver reader, the cache; reads the real shot log of 4.8. when the share is there |
| `testing\probe_ptm1_day.py` | PTM1 against the blinks of real library days, as the program logs it (`--list`: every blink) |
| `testing\library_completeness.py` | The library days read only in part, month by month, with each array's share — seconds, no share access |
| `testing\compare_blink_lines.py` | Blinks and stops per pulser on real library days: an older commit's analysis against this one |
| `testing\check_full_reading.py` | Real days read every frame, compared pulser by pulser with the old guided reading (taken from commit a58c4ec) and with the library |
| `testing\run_suite.py` | Runs every `test_*.py` offscreen, each in its own process |
| `C03-*-allgood.png` | Per-camera reference frame with **every pulser lit**. Every measurement is relative to this; without it a pulser that stayed dark for the whole window cannot be flagged at all |
| `C03-*-warmup.png` | Per-camera reference frame taken while the array was **warming up**. Without it warm-up time cannot be measured |
| `testing\test_pulser.py` | Offline test of the analyser: synthesises every dropout / fault / trip / death and every kind of stretch without data out of the real reference frames |
| `testing\test_gui.py` | Headless test of the tabs and every CSV / PNG export |
| `testing\test_real.py` | Same pipeline on genuine running and warm-up frames |
| `testing\test_gate.py` | Test of the active-time gate: span algebra, an overnight window, the panel controls. `--live` adds a real archiver query |
| `testing\test_size_guided.py` | Test that every frame at full power is read (DA2 with file sizes and DA1 with energy dips alike; the guided reading was removed 3 Dec 2026), of the image-archive check on exports, and that listing and measuring a folder of real frames leaves every file exactly as it was |
| `testing\probe_size_dips.py` | Obsolete since 3 Dec 2026 (the file-size reading is gone); kept only for `list_with_sizes`, which `probe_da_sheets.py` uses |
| `testing\test_blinks.py` | Test of blink counting: the full-power stretches from a dump-bus series, the energy dips and the low-power mode, that every frame at full power is read (and old guided frames still analyse right), and a scripted day — one-frame and three-frame blinks, a partial blink, a neighbour dimming through the optical coupling, a whole-array dip, the low-power mode, the ramps, a dead pulser across the lunch-time switch-off, an energy dip with no pulser in it |
| `testing\test_stop_kinds.py` | The array-stop kinds, the operator's corrections of them, and that a corrected kind re-counts the pulser (dead → trip, no outage for a short or long stop), in the window too |
| `testing\test_lookahead.py` | The stop still open at the end of the watched time, judged from what was read past it |
| `testing\test_fleet.py` | Warm-up from the dump bus, and the four-array modes (operation / warm-up / maintenance / off) |
| `testing\test_pv_windows.py` | Windows picked on the PV graph |
| `testing\test_worker_crash.py` | Measuring survives worker processes that die or hang; Stop ends them at once; an hour folder that cannot be listed is reported, not read as empty |
| `testing\test_sidebar_groups.py` | The left panel: groups, time buttons, Cameras table, Culprit dark from / Bypass, Stop outside a scan |
| `testing\bench_day.py` | One real day through the program's own pipeline without the window: times each step, prints the stretches table and writes the exports. Reads the share for minutes — a heavy job |
| `testing\render_tabs.py` | Draws every tab to PNG with the real fonts and nothing on screen, from a scripted day or from a `bench_day.py` result, so the views can be looked at |
| `scan_share.py` | Runs the real pipeline over any window on the share without the GUI, for checking a day quickly. Prints **every** stretch without data with its length, what it was read as and why, plus the full per-pulser fault log — the two tables to look at when a count looks wrong |
| `testing\probe_morning.py` | Prints the per-frame array level across a morning to the console (it opens no window) — handy when a period needs explaining |
| `build_config.json` | Build settings for Dev Tools. It lists the eight reference PNGs so they are copied next to the exe — a build without them cannot flag a pulser that stayed dark, and cannot measure warm-up |
| `STRUCTURE.md` | Developer map of the file: where each block, class and function lives |
| `gui_out\`, `23062026\`, `test01072026\` | Test output and captured sample days. Nothing reads them |

Run all the test files (`testing\test_pulser.py`, `test_gui.py`, `test_real.py`, `test_gate.py`, `test_blinks.py`, `test_fleet.py`, `test_stop_kinds.py`, `test_lookahead.py`, `test_pv_windows.py`, `test_worker_crash.py` and `test_sidebar_groups.py`) before changing the analyser.

`collapsible.py` holds the left panel's foldable groups (a copy of CSS Logger's).

`pm_measure.py` measures the frames. The worker processes load only this file, not the whole program, so they start quickly and take little memory. Each worker reads the next few images from the share while it measures the current one, because waiting for the share, not the measuring, took most of the time. It also keeps the cache of measured frames in `%LOCALAPPDATA%\PulserMonitor\measure_cache\` (at most 3 GB; the oldest hours go first). A second scan of the same time with the same ROI boxes reads the numbers from there instead of the share. Moving a box starts a fresh cache for that camera.

ROI boxes live outside this folder, in `%APPDATA%\PulserMonitor\rois.json`.

`icon.ico` is the program's icon (drawn by `testing\make_icon.py`); the title bar, the taskbar button and the built exe all use it.

---

## Detailed Description

### What a scan does

0. **Work out which time is worth judging** (see *Analysed time* below) — once per scan, before any camera is touched.
1. **Read full power and the energy** from the archiver (see *Full power* below) — the dump bus of all four arrays, the energy of the arrays being scanned (of all four when DA2 is scanned: its own is not archived, so the others' low-power stretches stand in). About a hundred chunked queries for a day, under a minute. The answer is kept until the program is closed, so a re-scan of the same past window does not ask again. When the high-power key could not be read, one short query first checks whether the archiver answers at all, instead of a hundred queries each waiting for their timeout.
2. **Find the frames.** `<share>/<year>/<month>/<day>/<hour>/<camera>/` — folder names are UTC and unpadded, the filename carries a 19-digit Unix-ns timestamp. All scanned cameras are listed at once, each on 12 threads — almost entirely network wait. A finished hour's listing is kept until the program is closed, so a re-scan does not list the share again. A folder that does not exist is an empty hour; one that exists but cannot be listed (the share dropped the connection) is tried once more and then **named in the log and left out of the analysis** like gated-out time, never read as the array being down. Then pick the frames to read: nothing while the dump bus says the diodes are off; **every frame at full power**, on every array (until 3 Dec 2026 only the frames around energy / file-size dips plus one every 5 s were read — blinks fell into the frames never read). A scan of several days runs one Prague day at a time, each saved to the library before the next.
3. **Measure each frame** in a worker process: for every ROI box, `contrast = p75(box) - p10(window reaching 35 % beyond the box)`, plus the plain box mean and a whole-frame mean. Frames measured by an earlier scan with the same ROI boxes come from the local cache instead (the log says how many); what is measured is written to the cache every two minutes, so an interrupted scan is not lost. Frames that cannot be read are counted in the log. One set of worker processes serves all the cameras of a scan.
4. **Analyse** the series — on a background thread ("Analysing…", the bar moving to and fro), so the window stays usable: throw out frames that do not show the array, find warm-up, split the day into stretches at full power, score every pulser against its own level at the start of its stretch, turn the dark runs into blinks and the other events. The ROI boxes, the time window and every setting are the ones the scan was started with, even if they are changed while it runs.

### Analysed time

Two rules decide which parts of the window are judged at all. Both are **exclusions, never detections**: a period failing either one is left out rather than reported as a fault.

| Rule | Default | What it does |
|------|---------|--------------|
| **Only 07:00-21:00 (Prague)** | on | Judge only the working day. Hours are adjustable |
| **Only while high power is enabled** | on | Judge only while `L3-SIS-KEY:HighPowerEnable` reads 1, read from the archiver |

**The high-power rule is the one that changes results.** Measured on 1-17 Aug 2026, the archiver writes **nothing at all** outside roughly 07:00-21:00, and nothing on weekends — so the hour rule removes no real frames and only makes the scan faster by skipping the enumeration of empty hour folders. The key, on the other hand, is switched on well after the cameras start recording: on 10 Aug the frames begin at 07:00 and the key only went on at 12:28, so **five and a half hours of that day are frames of an array that was not supposed to be firing**. Judged, they are dropouts and dead pulsers that never happened.

`L3-SIS-KEY:HighPowerEnable` is an *enum* and only its **transitions** are archived, so the state a window opens in has to be found by looking back before it — the longest gap measured between two samples is 11.6 days. If the archiver cannot be reached the scan still runs, with the hour rule only, and says so in the log and on the Statistics tab; it never gates on a guess.

Excluded time is **accounted for, not deleted**:

- it never produces a dropout, an array trip or downtime;
- it is subtracted from every span, uptime denominator and downtime figure, so the numbers answer "while we were looking", not "of the calendar";
- it acts as a **hard break** — nothing is carried across it. A pulser dark at 20:59 and lit at 07:05 is not credited with a ten-hour outage nobody watched, and one lit at both ends is not credited with a ten-hour clean run it was never observed to complete. An outage still open when the window closes is recorded as ending there, and is never called *dead*: a pulser dark at 21:00 has been shown to be dark, not to be broken;
- a trip still running at the boundary is reported as ending at the boundary, so if it is still down next morning that reads as two honest observations rather than one claim about the night;
- it is drawn on the Run Graph and the map timeline — hatched indigo, distinct from the solid grey of a real trip, which means the opposite thing.

If the gate removes the whole window the scan stops and says so, rather than reporting forty pulsers at 0 % uptime.

#### Windows picked on the PV graph

**Detailed time window** narrows the analysed time further, by hand. It shows, over the time window:

- the dump-bus voltage of each array ticked under **Dump-bus voltage:** (all four by default), with dashed lines at 88 V (full power) and 70 V (lit);
- the energy of each array ticked under **Energy:** (off by default — about three samples a second, so a long window takes a while; DA2's is not archived);
- any other archiver PV found with the search box under **More PVs** (words in any order, e.g. `l3 sbw4`; CPVA, L3BT and FCT channels; the list is asked for afresh each time the window opens). **Show** hides a PV without forgetting it, the cross removes it.

The voltages share one row, the energies another, and every added PV has its own, so no two units share a scale. Channels are read an hour at a time in the background (the line under the graph says how far each one is); one that cannot be read says so in red in its legend, and the others still draw.

**Left-drag** adds a window — it is shaded and numbered, and a second drag adds a second one; nothing replaces an earlier pick. **Right-drag** zooms in, **right-click** steps back out. **Ctrl+Z** / **Undo** takes the last change back, the cross in **Picked windows** removes one, **Clear** removes all (Undo brings them back). **Use these windows** applies them; the left panel then says how many windows and how long.

The scan reads only the picked windows — and only where the hour and high-power rules also allow. Everything else in the window becomes excluded time, exactly like time outside the scan hours (hatched, accounted for, nothing carried across it), and *Analysed time* names the picks. Setting a new time window clears them; with nothing picked the whole window is scanned.

#### How this relates to the *long stops*

Two different mechanisms answer the same question — "were the diodes even meant to be on?" — and they are deliberately not merged:

| | Where it gets its answer | What it does with it |
|---|---|---|
| **Only while high power is enabled** | the archiver, from the operator's key | removes the time from the analysis entirely |
| **long stop** (a kind of array stop) | the dump bus, or the images themselves from their lack of structure | keeps the stop, listed in the array log as *long stop*, never counted as an outage |

**The key wins where it is available**, because it is a direct reading rather than an inference: when the archiver answers, that time is gone before anything is classified, so no *long stop* is produced for it at all. When the archiver cannot be reached the key rule switches itself off, every frame in 07:00-21:00 is read, and the image-based test carries the day on its own — which is why it must stay. Measured on 10 Aug: ungated, the evening reads as one long stop; gated, it is not in the result at all.

So the two are a primary source and a fallback, not a duplicate. Neither one may be removed on the grounds that the other covers it.

### Full power

A blink only counts while the array runs its 520 A script at full intensity. **Only at full power (dump bus)** (on) reads that from two archiver channels per array, measured on 19-23 Oct 2026:

| Channel | What it says |
|---------|--------------|
| `L3-PC<k>-PC<k>:VoltageInternalDumpBus` | 92-106 V at full power (it ripples with the shots), 76-83 V while warming up, near zero when off. At or above 88 V is full power. All four converters switch together |
| `HAPLS-ENER_IN_PD<k>M1_LT7_DIAG2:Energy` | the array's output energy, ~3.3 Hz. A pulser going out takes 3-5 % off it for a shot or two, a partial blink ~0.4 %, against noise of ~0.44 %. Below 80 % of its stretch's usual level is the **low-power mode**, which the voltage does not see (20 Oct 16:44-17:04: all four arrays at ~25 %, voltage still above 88 V) |

- A **stretch** is one unbroken run at full power by the voltage — 5 s or more. Its first 30 s and last 15 s are the ramps and are not judged. A run under a minute is a **quick restart** (full power reached, tripped again): it separates the stops either side of it, nothing in it is judged, and the Stretches log says "quick restart, too short to judge".
- The low-power stretches of **any** array are left out of **every** array, padded by 5 s — the arrays change level together, and this is what covers DA2, whose own energy is not archived (two samples per ten minutes; its energy meter is in fault).
- While the voltage says the diodes are off **or warming up**, no frame is read at all — an hour folder with no full power in it is not even listed. The gap is what the array log reads as the array being down; warm-up length comes from the voltage (lit at 70 V or more, below 88 V, at least 30 s).
- **All four arrays together**: the arrays run together or not at all (one never trips alone while the others carry on; to switch one off by hand all four go off first). From the four dump buses, every moment is **operation** (all four at full power), **warm-up** (all four lit, at least one warming), **maintenance** (one to three lit) or **all off**. The converters' few-second skew is folded into the period before it (pieces under 60 s). Statistics gives total, count and shortest / median / longest of each, plus maintenance time per number of arrays; the log "All four arrays" lists every period. Pulser events in maintenance time count as usual. Needs all four dump buses — with one unreadable this is left out and the log says so.
- **Every frame at full power is read** (since 3 Dec 2026). The former settings "Read only around energy dips", "DA2: read only around file-size dips" and "Frame by frame: read 1 in" are gone: the PTM1 shot log showed laser-energy dips on shots no frame had been read for, and the operator wants to be certain when and which pulser went out.
- If the archiver cannot be reached, every frame is read and full power is judged from the pictures (no warm-up, no outage), and the log and the Statistics tab say so.

### How a blink is found

The operator spots a blink by comparing a frame with how the array looked when the run began: the difference shows which pulser went out. The program does the same with numbers, per stretch:

- **reference** — each pulser's median contrast over the first minute of the stretch;
- **score** — the frame's contrast over that reference, divided by the frame's **array level** (the median of that ratio over the lit pulsers), so the whole array brightening or dimming together cancels and only one pulser moving against the rest remains.

Measured that way a healthy pulser stays within a few percent of 1.00 for hours, which is what makes a partial blink visible at all. A pulser is **dark** in a frame when its score is below `Dark below` (0.80). Full or partial (since 27 Nov 2026) is judged against the pulser's **own off level** — what it reads when known to be fully off, its neighbours' spilled light included (≈ 0.3, more or less by where it sits). Since 3 Dec 2026 that level is **measured**: `off_levels.json` beside the program (made by `testing/measure_off_refs.py` from the photos in `Z:\Diodes_references`, each pulser photographed 100 % off with every other one running; DA1-DA3 on 1 Dec, DA4 on 3 Dec 2026). The zeros run from 0.17 to 0.75 by pulser. DA4 D3 was dead in all its photos, so its zero (0.36) comes from the February all-lit image. The file also holds how much each touching neighbour going out takes off a pulser (`w`, 0.02-0.20). The light model is additive: lit(X|S) = 1 − Σ w and zero(X|S) = off − Σ w, where S is the pulsers out. Scores are divided by lit(X|S), so a pulser dimmed by a dead neighbour reads 1.0, not a partial blink. Its off level is then zero(X|S)/lit(X|S). The "dark from the start of a stretch" test uses each pulser's own line: half way between 1 and its zero, at most 0.85. The old 0.55 line could not catch a pulser whose zero is 0.70: its dark level became its reference and it read 1.0. A dead pulser whose median reading sits above its full-blink line is shown as `dead (partly out)`. The opposite array is not affected by a pulser going out, in the images (within 2 %) or in its energy (within 0.3 %). Without the file, the level is the pulser's own lowest reading in the period (its darkest blink, or its reading while dead), the rule of 30 Nov 2026. A dark run is a **full** blink when its lowest score went at least `Full blink at` (70 %) of the way from 1 down to that level (off 0.30 → below 1 − 0.7 × 0.7 = 0.51), a **partial** one otherwise; its darkest blink is always full. Changing `Full blink at` re-sorts the finished scan at once (only the labels move, never the count). Measured: full blinks 0.25-0.55, partial ones (DA1 A8, DA4 E4/E7) 0.51-0.75. The map's hover box shows each pulser's measured off reading and how much array energy it took when it was switched off alone. Those energy figures exist for DA1, DA3 and DA4; DA2's meter is not archived.

**Per-pulser dark line (3 Dec 2026, `_blink_lines`).** With the measured zeros, a pulser's dark line is `Dark below` (0.80) or half-way between 1 and its zero, whichever is higher, at most 0.90: 14 pulsers with zeros 0.60–0.75 (DA2 E2 0.87, DA1 A1, DA3 E6, DA4 E8 …) — fully out they read just under 0.80, where noise could hide a whole outage. It is used wherever a pulser is called dark (the frame states, the culprit of a stop, the "four dark at once" test). The neighbour correction counts a pulser as out when it is below `Full blink at` of the way to its own zero (DA2 E2: 0.82), not the global 0.55 a high-zero pulser never reaches. On five library days (6.11., 10.11., 22.10., 16.9., 4.8.) the blink and stop counts came out identical to before (`testing\compare_blink_lines.py`). A blink whose lowest score is more than 0.05 **below its own measured zero** is marked `(neighbour out too?)` (`DropoutEvent.below_zero`): alone it cannot read darker than fully out.

Not judged, and drawn light cyan as *below full power*:

- a frame whose array level fell more than 15 % below the level around it, or in which four or more pulsers were dark at once — the array changing, not a pulser blinking;
- the ramps and the low-power mode (above);
- a stretch with fewer than three frames to take a reference from (listed as "not judged").

A pulser already **dark when the stretch began** has no lit level of its own there — its reference would be its dark level and every frame would read 1.00. So a pulser whose reference sits below 0.55 of what the February all-alive reference predicts (relative to the rest of the array) keeps the February score, which is what lets it be called dead. The Stretches log lists these as *Dark from start*.

An **energy dip deeper than 0.7 % with no pulser seen dark** in it is listed as *unexplained*. The same dip on several arrays at the same instant (22 Oct 11:23:15 and 15:43:55 on DA1, DA3 and DA4) is the laser as a whole, not a pulser.

### Why the measurement looks the way it does

The pulsers are **not optically independent** — each one lights its neighbours' tiles as well as its own, so a pulser's apparent brightness depends on how many others are lit. Subtracting a *local* floor cancels that: when one dies its neighbourhood dims too, and the shared dimming drops out of the difference.

The floor is taken from a window reaching well beyond the box rather than from a thin ring hugging it, so it finds the dark separator wherever it actually is. This matters because the ROI boxes are hand-drawn and some of them straddle a separator or are narrower than their tile. With a thin ring those boxes measured a healthy pulser as dead; with the window they do not. Measured over 320 pulser-days against the February reference: dead pulsers score 0.25-0.43, healthy ones 0.87-1.10, with nothing in between. Against the start of their own stretch, healthy pulsers sit far tighter still — which is why blinks are judged that way.

Every threshold is derived **per pulser** from the reference, never set as one global number, for the same reason.

### The three states of a frame

| | whole-frame mean | array level | pattern correlation |
|---|---|---|---|
| running | 0.42 | 0.95 | 0.90 |
| warming up | 0.135 | 0.28 | 0.89 |
| diodes off | **0.36** | 0.22 | **-0.1** |

A frame with the diodes off is **not dark** — the camera's gain lifts sensor noise to a mid-grey brighter than three quarters of a running frame — so no brightness test can find it, and its array level is almost the same as warm-up's. What it lacks is *structure*. Each frame's per-ROI contrasts are correlated against the reference's pattern; that is scale-free, so a dim-but-real frame and a bright-but-empty one separate cleanly.

Frames that fail the correlation test are **removed from the series**, not kept as dark samples. The archiver writes them on a separate, much faster schedule (a 0.30 s noise stream alongside the real 5 s acquisition), so keeping them made the array look like it was tripping and recovering between consecutive frames. The gap they leave behind is what marks the outage.

**"No data"** (grey on the Run Graph) is therefore a stretch with **no usable image**: the next analysed image came more than `Gap factor` (4×) the planned spacing later — either the archive has no image there, or its images show no pulser pattern (dropped as above). Frames read in full have no planned spacing; frames read by the old guided plan (library days and reports from before 3 Dec 2026: 0.3 s bursts with 5 s steps between) are recognised from their own spacing, and the 5 s steps are not "no data" (`_guided_floor_ns`). It is not a brightness level and not stripes in the image. Hovering the 2D rows there reads "no data (archive gap)".

For the same reason, frames are never filtered by **file size**: a PNG of a dim frame compresses better, so size tracks brightness. The old per-camera size gate silently discarded 37.9 % of every day — the whole warm-up stretch and every blank frame written during a trip.

### What a pulser did — every dark run is exactly one of four

Judged **only while the array is running at full power**: never during warm-up, never while the diodes are off, never inside an outage, never outside the analysed time. Severity increases down the table. **Dropout, fault and trip are all blinks** — they say only how long the pulser stayed out and what the array did next; any of them can be *partial*.

| Term | Rule |
|------|------|
| **dropout** | Dark while **the array kept running**, for no more than `Dropout up to` camera frames, then straight back. A flicker. Counted, never discarded — debouncing is off by default so single-frame flickers survive |
| **fault** | Dark for longer while **the array kept running**. Rare: the diodes normally stop when a pulser goes out, so a long dark with the array running happens only under a control script that does not check the pulsers. Either it came back, or it was still dark when the window or the analysed time ended — a pulser nobody tried to restart stays a fault however long it is dark |
| **trip** | It was the **culprit** of an array stop (see below) and lit again afterwards — this pulser took the array with it |
| **dead** | It was the culprit of a stop and never lit again after the restarts, or only after a long pause (replaced). Or, for a pulser that did not take the array down: it stayed dark through `Dead after (recoveries)` restarts, or it **never lit at all** — dark from the first judged frame and still dark after `Never lit, dead after` minutes of array-up time. A pulser that ran, went dark and then simply stayed dark while nobody ever restarted the array is a **fault**, however long it lasts: it was never asked to come back, so nothing was demonstrated about it |

Dark-run lengths (`Dropout up to`, `Culprit dark from`, `Bypass`) are counted in the **camera's** frames — the time dark over the camera's own spacing (0.3 s on the stream, 5 s on the old archive) — not in the frames that happened to be read. So a dark run is the same kind whether every frame of it was read or, on a day read by the old guided plan, only one every 5 s.

The line between a fault and a trip is **whether this pulser took the array down** — whether it went out just before the stop — not whether an outage happens to overlap the dark run somewhere. That older reading counted a pulser which merely sat dark through someone else's outage as if it had caused one, and reported 47 of them on a day with about eight.

**A verdict is reached by looking forward, and is written back onto an event that began earlier.** Neither decision can be made when a dark run starts: whether the array fell is only known a few frames later, and whether the pulser is recoverable only after the operator has finished trying — and several recoveries are routinely fired back to back, so a pulser still dark after the first one is not yet dead.

**Death can end.** A dead pulser gets replaced, which takes an hour or two, and then it lights again. Such a run keeps its `dead` kind and gains a recovery time; the pulser stays among the day's dead, reported as `C5 † 09:11 → 15:40 (replaced)`. The count answers "how many died today", not "how many are broken right now".

There is no *dead-from-start*. A dead pulser is a dead pulser; when it started being dead is a timestamp.

**A death carries across a break.** A dead pulser is still the same death after the lunch-time switch-off: a dark run that opens while its last death is unanswered (it has not lit since) extends that event instead of starting a new one. Judged on their own, the short afternoon stretches made the same dead pulser a fault in each of them.

### What the array did — every stop is one of five

A **stop** runs from the end of one stretch at full power to the start of the next: with the dump bus that is the voltage leaving full power and coming back to it, **warm-up included** — "back" means back at full intensity. A quick restart (full power for a few seconds, then tripped again) is a stretch of its own, so the stops either side of it stay two stops. The operator's rules (26-27 Oct 2026, revised 30 Oct and 18 Nov) decide it first by whether a pulser took the array down, then by how long it lasted.

The **culprit** is the pulser that went out just before the diodes fell: lit earlier in the stretch, then dark right up to the stop for at least `Culprit dark from` (3) and at most `Bypass` (7) camera frames — the operator's 3 to 7 frames. A pulser dark for longer than Bypass before the stop did not take the array down: it is a fault, and the stop has another cause. Going dark for a few frames, lighting for a frame or two (at most `Culprit dark from` frames) and going dark again right before the fall is the **same culprit, one event** starting at its first dark frame; Bypass applies to the last dark run. A pulser dark since the stretch began is never the culprit: one dead since the morning did not take down the afternoon. The frames right before the voltage falls are read frame by frame and scored for this even though they are not judged for blinks.

What became of the culprit is read **forward**: the first time it is seen properly lit again (longer than a flicker). After a pause shorter than `Replaced if back after` (30 min) it **revived** — it sometimes takes the second or third restart. Lit again only after a longer pause (a new pulser takes 40-90 min, or it happened overnight) it was **replaced**, and it died that day. Never lit again although the array was restarted: **dead**. Nothing switched on again in the window: **not restarted**, and nothing was shown about it.

| Kind | Rule |
|------|------|
| **dead pulser** | A culprit that died: never lit again, dark through `Dead after N restarts` restarts (even when it lit days later), or replaced. Takes precedence over the length |
| **pulser trip** | A culprit that revived (or was not restarted), and full power back within `Short stop up to` (8 min) — however short the stop |
| **restart attempt** | No new culprit, but the culprit of the stop before (a pulser trip, a dead pulser or another restart attempt) was never seen properly lit in the stretch in between: the diodes were switched on again to try it, it stayed dark, the array was stopped again. Only a quick try counts: the array ran at most 10 min, and at most 4 tries in a row (the operators try 1–4 times; still dark through `Dead after N restarts` = 3 of them, the pulser is dead) — later stops are judged on their own (before 30 Nov 2026 one dark pulser named every stop of its array for days). Each attempt is its own row and names the pulser, e.g. *restart attempt (C5)* |
| **short stop** | No culprit, back within `Short stop up to` (8 min). A manual stop, wrong references, diodes set wrong and switched off — the pictures cannot tell these apart, so they are not told apart |
| **long stop** | Back only after longer than `Short stop up to`, or never back in the window (the end of the day) — switched off, or a bigger problem. A culprit, if there was one, is still named in the log and its dark run is still a trip, but "Caused array outages" does not count it: a long stop is not an outage |
| **data gap** | Inside a stretch, no data for less than `Outage from`. A hiccup in the archive: it breaks a run but is not a stop and is not listed |
| **restart** | An **outage** after which full power came back, i.e. the diodes had to be switched on again. Switching them on after a short or long stop is not a recovery and is not counted |
| **warm-up** | Dump bus lit (70-88 V) but below full power, at least 30 s. Read from the voltage, so no frame is decoded during it; the warm-up reference image is only used when the archiver cannot be reached. Part of a stop; its own minutes |

Only **pulser trip**, **dead pulser** and **restart attempt** count as the array going down — a pulser is to blame. Short and long stops are not outages, never a restart, never a reason to call a pulser dead; they are still listed, in grey, because the operator needs to see them.

**Correcting a kind.** The program cannot tell a stop of ours from the array going down by itself; the operator often can. In the **Array stops** log the kind is a drop-down: pick another and the stop is counted as that — and the array is analysed again with the corrected kind (in the background, "re-counting…" in the status line), so **the pulsers follow too**: a *dead pulser* stop changed to a *pulser trip* leaves its culprit not dead; changed to a *short* or *long stop*, the culprit took nothing down (no trip event, no "Caused array outages", nobody tried again after it); a *pulser trip* changed to a *dead pulser* makes the culprit dead. The summary, the map, the Run Graph, All Data and the exports show the result. A corrected kind is marked with a pencil (✎), its tooltip says what the program said, and the trip CSV carries both (`kind`, `kind_by_program`, `changed_by_user`). The correction is saved (`%APPDATA%\PulserMonitor\stop_kinds.json`, by array and the stop's start time) and comes back when the same day is scanned again. Picking the program's own kind again undoes it.

A pulser that went dark **without** taking the array down is dead once it has stayed dark through `Dead after (restarts)` array restarts (default 3; every time the diodes come back on after any stop — short, long or outage — counts; the operators: "dead if it does not light on the second or third revival", lit on the third = revived), or never lit at all (`Never lit, dead after`). It is dead from the moment it went out until it lights again.

**One dark run is one event, across stops too** (since 23 Nov 2026). A stop no longer closes an open dark run: still dark when the array comes back, it is the same going-out (before, a pulser dark for three weeks became a new "fault — still down" after every switch-on); lit straight after the stop, it ends there, `back after stop`, dated to the stop rather than to the next morning. The map writes "† 08.09. 10:37 – 11.09. 08:02" (out and lit again), "† start – …" (dead from the start), "… – still dead" or "dead whole window" in a dead pulser's cell (shorter on the All page), and its time strip shows every dead span in red (since 27 Nov 2026 — the old "† 09-08" / "† before" and the hatching were unreadable); only a pulser dead the whole window is painted red, and the 3D tower draws each death as its own red column.

Time the active-time gate left out is nobody's stop: a stop that runs into gated-out time (the night, the key turned off) is reported only for the part that was watched, and not at all if that part was shorter than `Outage from` — unless a pulser took the array down, which is always reported, judged by the next day if the window holds one.

**A stop still open at the end of the watched time** (the diodes stopped at 20:58 of a 07:00-21:00 scan) cannot be judged from the scanned time alone: a short stop and the evening switch-off look the same until the array does — or does not — come back. So for that one stop the program **reads a little past the end**, after the frames are measured and before the analysis: the dump-bus voltage for up to `Replaced if back after` + 5 min (35 min by default), and, if full power came back, up to 40 frames over the three minutes after the 30 s ramp, to see which pulsers lit again. The log says so ("DA2: stop open at the window end — read 21:00–21:06 to judge it: back at full power 21:03, 40 frame(s) checked after the ramp"). What it finds decides only the stop's kind:

- no culprit, back within `Short stop up to` — **short stop**; back later, or not back within the 35 min — **long stop**;
- a culprit lit again in the frames read — **pulser trip** (revived; *replaced* after a pause of 30 min or more, which is a dead pulser); still dark in frames covering at least two minutes of running — **dead pulser**; fewer frames than that (the array tripped again, or few could be read) — "not judged after the window", and the stop is judged by its length; not back within the 35 min — **long stop** with the culprit named.

Nothing after the end is counted: the stop is cut at the end of the watched time, and no blink, uptime or event comes from the frames read past it. In the **Array stops** log the duration reads e.g. "5m 0s (back 21:03, after the window)", and the row's tooltip repeats what was read. A stop that began less than `Outage from` before the end is listed only when the look-ahead shows the array really stopped. Without the dump bus nothing is read past the end and the stop is judged as before (long stop, or pulser trip "not restarted").

The limits that describe the **array** (`Outage from`, `Short stop up to`, `Replaced if back after`, `Never lit, dead after`) are in **seconds and minutes rather than frames**, on purpose. A threshold counted in frames *read* changes meaning by 16x between the 5 s archive cadence and the 3.3 Hz stream: at 0.30 s per frame a 1.2 s stumble in the archive read as an array trip (17 of them in one day, and 17 restarts), and the one-second dimming ramp as the array was switched off for the evening read as eleven pulsers dying at 17:07. The limits that describe a **pulser's dark run** are in camera frames (above), which the program converts from time — so they do not have that problem.

Nothing about a pulser is judged **inside** a warm-up stretch. Warm-up must be found before anything is classified, because while warming the array runs below the OFF threshold and all forty pulsers would read as dropped out at once. Correcting each pulser's score by its own warm ratio instead looks reasonable and is quietly disastrous: the ratio is about 0.28, so the correction multiplies the score by ~3.6 and a genuinely dead pulser comes out looking alive — which is how a day's two real deaths came to be dated to a mid-morning trip instead of to the first frame of the day. Warm-up contributes minutes, and nothing else.

### Uptime

`Uptime %` is a pulser's lit time over the **array's own full-power time**, so all forty share one denominator. The array is switched on as a whole, so they must: the old per-pulser frame ratio handed 100 % both to a pulser that ran 7.5 hours and to one that ran 5.75, because each got its own denominator. Warm-up, outages, deliberate stops and un-analysed time are all outside it.

`Dark time` is the absolute time a pulser was dark while the array was running. It replaces `Avail %`, which measured "(ON+OFF) / all frames" and meant nothing to anyone.

### Repetition rate: 0.2 Hz and 3.3 Hz apart

The laser runs at 0.2 Hz or at 3.3 Hz, and the pulsers blink very differently at the two. The rate is read from `HAPLS-DLY_OUT_TIMING_ER6_TIMING_SYSRATE:SysRate` alongside every scan (one small query; only its changes are archived — 3.333333 or 0.2, days apart — so the value at the window start is the last one before it, looked for as far back as the high-power key's). Below 1 Hz counts as 0.2 Hz, from 1 Hz up as 3.3 Hz, 0 as not running.

**Rep. rate: Both | 0.2 Hz | 3.3 Hz** on the Pulser Map, Statistics, Rates & trends and History tabs (the same pick on every page) shows one rate alone at once, without a new scan: the blinks and stops by when they happened, the hours at full power cut to the time that rate ran — so a rate is always that rate's blinks over that rate's shots. "Both" is the whole result. A result whose rate could not be read shows nothing for one rate alone and says so in red. The "rep. rate" row of *Where the time went* and a thin band along the top of the time graphs (teal 0.2 Hz, purple 3.3 Hz) show which rate ran when; the Rates ranking always lists the rate at 0.2 Hz and at 3.3 Hz side by side.

### Shots: every rate is blinks per N shots

Since 27 Nov 2026 every rate in the program — the Statistics tile and graphs, every Rates & trends graph and table, the History graphs and table, the CSV files — is **blinks per N shots at full power**. N is set in the **Rate per [1000] shots** box (the same box on Statistics, Rates & trends and History; kept in `%APPDATA%\PulserMonitor\stats_prefs.json` for the next start). Shots = the judged time at full power × the repetition rate running then: 12 000 an hour at 3.3 Hz, 720 an hour at 0.2 Hz — so a pulser's rate at 0.2 Hz and at 3.3 Hz compare, which per hour they did not. Time whose rate is not known gives no shots; when the SysRate could not be read at all, the camera's own frame rhythm (0.3 s or 5 s) says which rate it was. A pulser's own rate is over the shots it was alive for (its dead time is not blinking time). "Shots between blinks" replaces MTBF.

### How deep a blink went — and what "went out" is

`Typical drop` / `Deepest drop`: how far the pulser's brightness fell in a blink, in % of its own normal level. **66 % means it fell by 66 %, to 34 % of normal** — not to 66 %.

A pulser that is completely off never reads 100 %: its neighbours' light spills onto its tile, so a dead pulser still reads about 30 % of normal, i.e. a drop of ~70 %. A full blink of 66-70 % can therefore already be the pulser going out completely. The **level** measures each blink against that real floor instead, pulser by pulser: **100 % = the pulser's normal level, 0 % = as dark as it reads when dead**, 50 % = half way. Because a dead pulser reads anything from ~30 % to ~90 % of normal (depending on its neighbours), the raw drop means different things for different pulsers; the level means the same for all of them. It is shown as `Level vs dead` (Rates & trends, History), the `Level` column of the Pulser Map's event table and the *how deep the blinks went* graph. The dead reading is the pulser's **measured zero** (since 3 Dec 2026, `off_levels.json`, see above). It is corrected for the touching pulsers dead in the period shown, and History uses the same. Without the file it is the pulser's own lowest reading in the period shown (rule of 30 Nov 2026). Detection does not use it: it only sorts blinks into full and partial. In the graph the dotted line "dead" sits at 0 %; "full" and "dark" are the two blink lines.

### History: every scanned day

After every scan (and Import report, and a re-count after a changed setting or stop kind) each Prague day × array of the result is written to `%APPDATA%\PulserMonitor\history\<YYYY-MM-DD>_DA<k>.json`: the time it covers, the full-power seconds (also per repetition rate), every blink (pulser, time, lowest score, partial, rate), the dead pulsers with their dark reading, the stops by kind and the images it rests on. The day is saved once the repetition rate is known (or could not be read).

Scanning the same time again **replaces** the saved part — a re-scan never counts a day twice — unless the part already saved is **longer** (an hour re-scanned does not replace the whole day saved earlier).

Since 30 Nov 2026 (History version 3) each saved day also holds every stop with its time, length, kind, culprits, whether it was restarted and whether it counts as an outage (`stop_list`), and for each pulser dead part of that day its shots while **not** dead (`alive_shots`). Older days are read as before.

The **History** tab adds the saved days up, for the rate picked. **Days: from – to** (two date boxes with the house calendar) shows only those days; **All days** goes back to every saved day. **Group by: Day | Week | Month** groups every graph. Graphs: the blink rate per N shots for each array (the pulser × week map was removed on 30 Nov 2026 — the day-by-day map on Rates & trends shows the same per pulser), **Array stops per day** (week, month — bars per array, from every saved day's stop counts; with one repetition rate picked, only the stops at that rate — each stop is saved with the rate running as the array went down since 30 Nov 2026, an older day that ran at one rate only takes that rate). The "Dead pulsers per day" graph was removed (30 Nov 2026). The table of totals per pulser: full, partial, **rate per N shots over the shots it could blink** — its exact dead time left out on days saved since 30 Nov 2026 (as on Statistics and Rates & trends), a whole older day it was dead on left out — shots between blinks, typical drop, level vs dead, on how many days it blinked and on how many it was dead, its last blink, **Trend** (its rate in the array's last 14 operating days ÷ its rate before; "new ▲" = blinked lately, never before; red from 2×) and **Watch**: marked for a living pulser with at least 3 blinks in those 14 days and a trend of at least 2× — or of 0.8 × what the pulsers that later died showed in their own last 14 operating days before dying, when that is higher. The hover says the figures. A hint where to look, not an alarm. The dead-pulser level falls back to the "Full blink below" line the days were saved with, not a fixed 0.55. The day-by-day graph has every calendar day from the first saved to the last: a **grey** day had no array at full power (a weekend, 12.–13.08., 07.09. — checked on the dump bus: 0.1 V all day), or was not scanned (the hover says which); a day without a blink sits visibly on the zero line. Each saved day also holds its `shots` (since 27 Nov 2026, History version 2); an older day gets them from its per-rate seconds. Hover the graphs for the numbers. `Reload` reads the folder again, `Open folder` opens it, `Export history (CSV)` writes `pulser_history_pulsers.csv` (with trend and watch), `pulser_history_days.csv` (with stops and dead pulsers per day) and `pulser_history_downtime.csv` (downtime by culprit pulser, from days saved since 30 Nov 2026) — `_02Hz` / `_33Hz` in the names when one rate is picked.

### The data library

The operator scans month by month, in pieces, and wants to see **any** range later — a week inside a month, or 24.9.–15.11. across months — without importing or scanning again. So every finished scan and every imported report is cut into Prague days and kept in `%LOCALAPPDATA%\PulserMonitor\library\` (`pm_library.py`; `PULSER_MONITOR_LIBRARY_DIR` overrides it; off in the headless tests unless a test sets it):

| File | Holds |
|------|-------|
| `<YYYY-MM-DD>_DA<k>.npz` | one array's measured frames of that day: time, per-pulser brightness and contrast, frame brightness, image path (float32 — the brightness comes from 16-bit images), plus the ROI boxes, the time covered and unreadable hour folders |
| `<YYYY-MM-DD>_head.json` | what the archiver said that day: analysed time, low-power stretches, every array's full-power / lit / warm-up spans and energy dips, the repetition rate, gate notes — each with the time it was read for |
| `library_index.json` | which part of each day is held per array, and how many frames — read by the calendar and the buttons, rebuilt from the files when missing |

Only numbers, text and JSON — no pickle — so a library file can never run code. Files are written to a side file and moved into place. The library keeps the **inputs** of the analysis, not its results: **Show from library** reads the days of the window (on a background thread, with the report progress bar), joins them per array, cuts them to the window and runs the same analysis as at the end of a scan, with the settings in the panel and the stop kinds you corrected. A stop or a blink over midnight is therefore one event. Time of the window the library does not hold is treated like an hour the share would not list: left out, never read as the array down. Full power is used only when it was read for every day held; otherwise full power is judged from the images (the log says so). The repetition rate comes from the library when held for all of it, else it is read.

**Merging.** A day scanned twice keeps both scans' time; a newer scan replaces exactly the time it covered (frames, and the archiver's answers for that time — a newer scan without full power makes that time "not read"). The same frame from two scans is kept once. A day measured with other ROI boxes is replaced by the new scan, and the log says so. A range with days of different boxes uses the newest days' boxes and leaves the others out (logged).

**Scan with part of the window held.** Scan asks: *Yes* scans only the missing pieces — pieces separated only by time outside the analysed hours are one scan — one after another, each kept in the library, then shows the whole window from it; *No* scans the whole window as before; with all of it held it offers to show it from the library. A missing piece is only one inside the analysed hours (07–21 by default), up to five minutes ago, two minutes or longer. Picked PV windows always scan normally. A day counts as scanned (green in the calendar) when it holds the analysed hours for every ticked array. Above about 6 million frames Show from library asks first (memory, minutes).

The Aug–Sep 2026 report goes into the library with one Import report; October 2026 has no report (only CSVs) and needs one scan — the frames already measured on this PC come from the local measure cache.

**Days read only in part ("thin", 3 Dec 2026).** Until 3 Dec 2026 a scan read only the frames around energy / file-size dips plus one every 5 s, and some older 0.2 Hz days hold every other frame. `DayLibrary.completeness(day, cam)` = frames held ÷ (full-power time × repetition rate, from the day's head; without them, the frames' own spacing); 1.0 for time a scan since then marked as read in full (`every` in the day's meta, saved by every scan, never by an import). Below 0.8 the day is **thin**: orange in the calendar (the hover box says how much of each array was read), and Scan offers it again together with the missing time ("Scan missing"). Measured on 3 Dec: full days 0.83–1.0, guided ones 0.12–0.67; 145 of 173 held days were thin. `testing\library_completeness.py` lists them in seconds. Every scan longer than a day runs one Prague day at a time (`_day_pieces`, `_start_day_chain`), each saved before the next — a 3.3 Hz day of four arrays is ~440 000 frames, and the frames are kept as float32 rows as they arrive (`_compact_samples`, ~5× less memory than before).

### PTM1 — the laser energy as a witness (3 Dec 2026)

`pm_ptm1.py` reads PTM1 (the laser output energy per shot) for the days shown, after every scan and Show from library, on a background thread: the shot log `Z:\PythonWorkspace\data\shots\<day>.parquet` (needs pyarrow; naive Prague time) or the archiver `HAPLS-ENER_IN_PTM1_LT7_DIAG2:Energy` + waveplate `L3-PFWP6-MTR03-1:RawPos` (raw, waveplate carried forward from a day before), **per hour whichever holds more shots** — never both. Idle readings (below 20 % of the day's median; the archiver writes ~ −1.7 J while nothing fires) are dropped. Cached per day as `<day>_ptm1.npz` in the library folder.

- **Dip**: PTM1 more than 1 % below the median of its ±6 nearest shots at the same waveplate (within 600 s, the shot itself left out, at least 4). One pulser out ≈ −2 % (−1 … −6.5 %).
- **Clock offset** shot → camera fitted per array and day (the shift putting the most dips and fewest clean shots on dark frames, ±1.5 s, middle of the best run); fewer than 3 blinks on a 0.2 Hz day: DA2 0.42 s, others 0.07 s. A one-frame blink matches only the shot on its dark frame (±0.15 s at 3.3 Hz, ±0.6 s at 0.2 Hz).
- **Per blink** (Map table column "PTM1", events CSV `ptm1_*`): the drop, "weak" (< 1 %: below what PTM1 shows), "no shot" (no PTM1 value on that shot).
- **Per window** (log): how many blinks dipped PTM1, and the dips no blink explains — those with every array's frame of that shot read (the figure that says how certain the blinks are) apart from those where some array had no frame.

Checked 3 Dec 2026 on library days: 10.11. and 6.11. 100 % of the blinks with a shot dipped; 22.10. 86 % (3.3 Hz; 22 unexplained dips with every frame read); 4.8. (read only in part) 1031 dips, 813 of them on shots some array had no frame for — the reason PTM1 counted 33 dropouts per 1000 shots there and Pulser Monitor 7.8.

### Graph changes of 30 Nov 2026

- **Pulser Map**: the time strip only in the cell of a dead pulser (whole window or part of it); the **Rep. rate** switch above the map.
- **Statistics — Time: Totals | Timeline**: *Where the time went* as totals (as before) or on a real time axis, each category from–to; the hover names the category, from–to, its length and what it means. Both switches sit on their own graph since 30 Nov 2026: Totals | Timeline at the top-left corner of *Where the time went* (the timeline names the first and the last day always, the days between where they fit; its "rep. rate" row counts a rate only while the diodes ran, the rest is "diodes off"), **log scale** in the top-right corner of *How long a blink lasted* (its "not exact" bars are filled in a pale tint of the rate's colour). The log scale puts *How long a blink lasted* on a logarithmic count axis, so a few 3- or 4-frame blinks show next to thousands of 1-frame ones. Under each of its bars the frame count, then one line of seconds per rate in the rate's colour (the side-by-side "0.3 s | 5 s" ran into the next label).
- **What the time categories mean**: *short stop* — stopped, no pulser to blame, back at full power within the **Short stop up to** setting (8 min by default); *long stop* — back only after it, or not before the end of the scanned time; *pause* — no voltage on the arrays inside working hours (07–21); *out of operation* — no voltage outside them (night, weekend); *no data* — full power but no usable image. Their colours were made distinct: no data white with grey hatching, long stop dark slate, short stop light blue-grey, out of operation the lightest beige, pause brown. The "Time" log's first column has the same meanings as tooltips.
- **Rates & trends — day-by-day map**: on its own scrolling canvas under the graphs, one row per pulser that blinked ("Pulsers that never blinked" adds every other pulser), each column at its real time, on the same span as *Blinks per N shots*; since 30 Nov 2026 the map takes the left half of the page at its full height, the graphs (two rows) and the ranking the right half. A cell's hover gives the hours the ARRAY was at full power that day — the same for every pulser of it. Cells show **Blink count** or **Per N shots**; **Sort**: Blinks / Name / Trend; **Colour max** (auto = the highest cell; a fixed value keeps pages comparable). The arrows after the names are explained under the map: ▲ the rate over the last third of the operating days is at least double the first third's, ▼ half or less, none = about the same or too few days / blinks. "Export rates (CSV)" also saves this map as `pulser_rates_<page>_by_day.png`.
- **History**: the pulser × week map is gone.
- **End-of-day switch-off not counted** (second round, 30 Nov 2026): a stop with no pulser to blame after which the array was not at full power again that day is the switch-off at the end of the day. It stays in the *Array stops* log (marked "end of day, not counted", greyed) but is left out of the *Array stops* chart (its title says how many were left out), *Arrays side by side*, *Stop lengths*, the History stop counts and the "Short stop up to" suggestion. A stop a pulser caused is counted even at the end of the day. Days saved in the History before this have no mark: there the day's last long stop with no pulser to blame is taken as the switch-off.
- **Stop words**: "outage limit" is the **Short stop up to** setting (8 min by default) — short stop = no pulser to blame, at full power again within it; long stop = only after it. "Not back in the window" now reads "not back before the end of the scanned time".
- **Rates & trends — ▲ ▼**: explained in a line above the day-by-day map: ▲ and a red name = in the last third of its operating days the pulser blinked at least twice as often as in the first third of the period shown; ▼ = half as often or less. It is not a comparison with another scan.
- **How deep the blinks went**: **log scale** tick box in its top-right corner. A click on a bin marks it (light blue band, dark outline) and the table under the graphs then lists the blinks of the marked bins (pulser, time, full / partial, level, lowest reading) instead of the ranking; clicks add bins, a second click on a bin unmarks it, no bin marked = the ranking again. A row of that list shows the blink's images (reference / before / dark / after) in place of the day-by-day map, as on the Pulser Map; **Close** brings the map back.
- **All page, dead pulser cell**: "† since 4.9. (4× dead)" = dead since 4 Sep and still dead, dead four separate times in the window (the cell shows the last); "† until 9.9." = dead from the start until 9 Sep.
- **Run Graph 2D rows and Overview — Show:** tick boxes for below full power, warm-up, long stop, pause, diodes off, no data and not analysed; an unticked one is drawn white (ON / OFF and the blink markers always stay). All start ticked (1 Dec 2026).
- **Period bar (1 Dec 2026):** above the tabs, one period for every tab, by default the result shown. The calendar marks scanned days (green whole, yellow part); a held period is shown from the library, missing days are scanned on request (only the missing part). History follows it.
- **Legend hover (1 Dec 2026):** on every graph, the mouse over a legend entry keeps that category and fades the rest (`_LegendHover`, matched by colour).
- **Dump bus, two names (1 Dec 2026):** `L3-PC<k>-PC<k>:VoltageInternalDumpBus` was disconnected for PC1 16 Feb – 31 Mar 2026; its disconnected stretches are read from `HAPLS-VOLT_DUMPBUS_PC<k>_LT7_PC<k>:VoltageInternalDumpBus`. Days scanned before this fix keep DA1 as off until scanned again.
- **Categories (1 Dec 2026):** "out of operation" is called "diodes off" (same grey as the rep-rate row); "maintenance, 1/2/3 lit" is one "not all four". Map captions on the All page: the last dead run only, wrapped onto more lines before shrinking, never under 6 pt.
- The switches are remembered in `%APPDATA%\PulserMonitor\view_prefs.json`.

### A year on screen (2 Dec 2026)

- **Everything ready after the result is shown.** After Scan or Show from library — any length, a year too — every array's Statistics, Rates & trends and Run Graph, the All page, the Pulser Map and the History are drawn ahead, one after another, with "(preparing the tabs: k of n)" in the note over the tabs. Afterwards a switch of tab or array only puts up a finished page. The History is saved on a background thread and drawn ahead when that is done. What made a year slow: every graph turned the tens of millions of per-frame values into arrays again (the Statistics page three times per array, the Map's dead-pulser cells eighty times); now each is converted once per result and kept.
- **Time axes over months**: a tick on the 1st of a month (every 2nd, 3rd … when they would not fit), the year under the first tick and the first tick of a new year; never more labels than fit.
- **Bars as wide as the time shown allows** (since 3 Dec 2026 only the History and windows of two days or less; Statistics and Rates & trends have **Bars: Day | Week | Month**, see below): both History graphs pick an hour, 3 h, 6 h, a day, a week or a month a bar, so a bar is always a few pixels wide. **Right-drag** on the graph zooms in and the bars get finer (down to 5 min), a **right-click** steps back out. Each bar is the blinks in it over the shots in it — a true rate, not an average of rates. History: **Group by: Auto | Day | Week | Month**, Auto as above; its *Array stops per …* graph names the arrays in a legend.
- **Repetition-rate band**: one bar per run of 0.2 Hz or 3.3 Hz, from when to when — the nights and pauses inside a run do not split it. Nothing is written on it: the colours are named in the graph's legend ("laser at 0.2 Hz", hover the entry to bring it forward), and the mouse over the band gives the run's from–to and length.
- **Where the time went**: the "all four arrays" row is gone (the *All four arrays* log stays). Nothing is written on the bars. The mouse over a legend entry brings that category forward and puts its length right above its piece in every row (a piece too narrow to see is framed); on the timeline, its total and how many pieces. The mouse over a piece gives its length too.

**Review of 3 Dec 2026 (a year from the library):**
- **Bars: Day | Week | Month** on Rates & trends (top row) and above *Blinks per array over time* on Statistics — one choice for both tabs and every array, remembered; **Day** by default. It sets the bars of *Blinks per N shots* and the columns of the *day-by-day map* ("Each pulser day by day"). A window of two days or less keeps hour bars. A **double right-click** on the graph goes back to Day and the whole window; a right-click with nothing zoomed does nothing.
- **Blinks per pulser** (Statistics) and the rows of the **day-by-day map** say the array: "DA1 A8" (DA1 = PC1 … DA4 = PC4), and each array has its colour — blue DA1, orange DA2, brown DA3, magenta DA4. On *Blinks per pulser* full blinks are the array's colour, partial ones the same colour faded; the legend names the arrays. On the map a strip in the array's colour stands left of each name.
- **Blinks per array over time** (Statistics) replaced *Blinks over time*, which was the same graph as *Blinks per N shots* on Rates & trends: one line per array, its blinks over its own shots per day / week / month; a gap where an array had too few shots. The mouse over a point gives every array's figure for that day; over a legend entry, that array alone.
- **How long a blink lasted**: the log scale is on by default.
- **Quicker switches**: Rates & trends keeps one result per repetition rate (Both / 0.2 / 3.3 Hz) — built ahead after the tabs are drawn ("Preparing the rate switch") — and Statistics and History keep theirs, so a switch back and forth only redraws. *Blink count* ↔ *Per N shots* on the map only changes the numbers in the cells.
- **Drawing History** counts its seconds while it draws.
- **Statistics logs follow the picks**: a pulser picked on the grid narrows *Pulser events* to its blinks and dark runs and *Array stops* to the stops it caused; a click on a bar of *How long a blink lasted* marks that length (blue band) and *Pulser events* lists only those blinks; several lengths can be marked. A blue line above the logs says what is narrowed, **Show all** clears it.
- **Event images**: the Reference tile is the all-lit image the ROI editor opens (its file name under it), now on its own brightness scale — on the Before image's scale it came out washed-out white or normal from one event to the next although it is always the same image. Before, Dark and After keep one shared scale. Dark is the darkest *judged* image of the event.
- **A whole array darker than any warm-up is not judged** (`array_dark_level`, 0.15 of the all-lit reference). DA2, 9 Feb 2026 16:24: the whole picture sat at 6 % for half a minute with the dump bus at full power; judged, it made a 9-hour "fault" of D8 with a reading of 0.06, and that 0.06 became D8's 0 % level for the whole year (a drop of 70 % read as level 26 % instead of ~0 %). Checked on other days: nothing else changes.
- **Why the comparison level moves although there is one reference**: each pulser's score is its brightness over its own level in the first minute of the stretch (taken anew after every start of full power), divided by the whole array's level in that frame — so a brighter or dimmer camera, 0.2 Hz against 3.3 Hz, cancels out. The all-lit reference image only says which pulsers were dark from the start of a stretch.

### What the results rest on

**Last scan** in the left panel (under the progress line) and one line under the Statistics tiles say what the results shown rest on: the window, per array the images found on the share, read and measured, the time judged at full power, unreadable hour folders, when the scan finished and how long it took. It stays until the next scan or report — an export no longer replaces it — and it is saved in the report.

### Hover readouts

Every graph on the Statistics, Rates & trends and History tabs shows a box with the exact numbers under the mouse: a bar's time, count, shots and repetition rate; which pulsers a bar of *How long a blink lasted* is made of ("dark 2 camera frames (0.6 s at 3.3 Hz): 7 blinks — DA2 D8 ×3, …"); a piece of *Where the time went* with its length and share; a stop kind with what it means; a pulser × day cell with its blinks, its hours at full power and how much of them was at each rate. The graph is drawn once and the box painted over it, so it follows the mouse without delay.

### The ROI editor

Opened with **DA<n>** in the left panel's ROIs group. Opens on the bundled all-alive reference. Draw, move and resize boxes; `Load latest from share` fetches a current frame to compare against, and `Load image` opens any picture file to check the boxes against. Viewing an image never changes the stored reference levels.

| Button | What it does |
|--------|--------------|
| `Name:` + `Rename` | Type a new name for the selected box and press Rename |
| `Delete` | Removes the selected box (greyed until a box is selected) |
| `Save configuration` / `Load configuration` | Write this camera's boxes and reference levels to a JSON file, or read them back |

`Load configuration` in the left panel, under the per-camera edit buttons, loads a saved file for all cameras at once and replaces the current boxes.

Reference levels are only ever written by **`Capture reference`**, which asks whether the loaded image is the all-alive or the warm-up reference. This is deliberate: the editor used to re-measure them from whatever image was on screen when OK was pressed, which quietly replaced the all-alive reference with a live frame, dead pulsers included. Boxes that were moved during the session are re-measured on OK, but only against a genuine reference.

`Auto-create grid` discards every box and detects a new grid; it asks first, because the stored boxes are hand-tuned per camera and cannot be reproduced automatically.

### Detection settings

In the left panel these sit in four groups: **Analysed time** (the first four rows below), **Detection** (Dark below, Full blink below, Full blink at (% way to off), Use reference baselines), **Stops** (Dropout up to, Culprit dark from, Bypass, Replaced if back after, Outage from, Short stop up to — what decides an array stop) and **Advanced**, folded at first (Gap factor, No-data level, Dead after, Never lit, Warm-up level, Debounce — still used, rarely worth changing). Every number box shows its unit in its name.

| Setting | Default | Meaning |
|---------|---------|---------|
| Only 07:00-21:00 (Prague) | on | Judge only these hours. See *Analysed time* — on the current share this only makes the scan faster |
| Only while high power is enabled | on | Judge only while `L3-SIS-KEY:HighPowerEnable` = 1. Needs the archiver |
| Only at full power (dump bus) | on | Judge only while the dump bus says full power, less the ramps and the low-power mode. See *Full power* |
| Dark below | 0.80 | Score below which a pulser is dark in a frame. One dark run = one blink |
| Full blink below | 0.55 | Only for a pulser with no off level (never blinked, never dead — so in practice unused): a blink whose lowest score went below this is full; otherwise partial. Changes only the split, not the count |
| Full blink at (% way to off) | 70 | A blink is full when it went at least this far of the way from the pulser's normal level to its own off level; otherwise partial. Re-sorts the finished scan at once |
| Use reference baselines | on | Blend the all-alive level into each pulser's learnt level. Needed to flag a pulser that was dark for the entire window |
| Gap factor | 4.0 | A jump in time longer than this many times the planned spacing has no data |
| No-data level | 0.12 | Frame dimmer than this fraction of a normal frame carries no data. Must stay well below the warm-up level (~0.31) |
| Dropout up to (frames) | 5 | Dark while the array kept running for no more than this many camera frames: a dropout; longer: a fault |
| Culprit dark from (frames) | 3 | The fewest camera frames a pulser must be dark right up to a stop to be its culprit |
| Bypass (frames) | 7 | The most camera frames a pulser may have been dark before the diodes fell and still be their culprit. Never below `Culprit dark from` |
| Dead after (restarts) | 3 | Array restarts (after any stop) a pulser may stay dark through before it is called dead — also for the culprit of a stop: lit on this restart or sooner = revived |
| Never lit, dead after (min) | 20 | Applies **only** to a pulser dark from the first judged frame that has never lit since. Minutes of array-up time we must watch before calling that dead rather than "not seen yet". It never applies to a pulser that ran earlier in the window |
| Replaced if back after (min) | 30 | A culprit that lights again only after a pause at least this long was replaced (and died); after a shorter one it revived |
| Outage from (s) | 60 | Inside a stretch, a pause in the data shorter than this is a hiccup in the archive, not a stop. Without the dump bus it is also what splits the day into stretches |
| Short stop up to (min) | 8 | Back within this: a pulser trip (with a culprit) or a short stop (without). Longer: a long stop |
| Warm-up level | auto | Derived from the warm-up reference; set it by hand to override |
| Debounce | 1 | Off by default. Above 1, short flickers are erased before they can be counted |

### Exports

`Export all (folder)` writes, per camera: the full per-frame CSV (brightness, score and state per pulser, plus the frame's own state — `excluded` for a frame the gate left out, `below-full-power` for one not judged), the event log (every blink with its time to the millisecond, whether it was partial, and its lowest score), the stretches table (`pulser_stretches_<camera>.csv`, with the unexplained energy dips under it), the trip log with its suspected cause, the warm-up windows, and PNGs of the map, run graph and statistics — plus one master CSV across all cameras and `pulser_analysed_time.csv`.

That last file is what keeps the rest of the bundle readable months later: every other export is *per observed time*, and a trip log with two entries looks identical whether the window was watched throughout or two thirds of it was excluded. It records the window, the observed and excluded totals, which rules were applied, and every excluded span.

The CSV files are written on a background thread (a day's per-frame CSV is millions of cells), with the export buttons greyed meanwhile; the pictures come from each array's own Statistics and Run Graph pages, so the array shown and what is picked on it stay as they were.

Last, `Export all` also writes `pulser_report.pmreport` into the folder (see below), so the folder can be opened again with **Import report**.

### Export report / Import report

**Export report** saves the whole finished scan as one `.pmreport` file: every scanned array's measured frames and analysis, the ROI boxes the scan used, its settings, the analysed time, the archiver's answers and the scan log. **Import report** opens such a file — weeks later, on any PC with Pulser Monitor — and shows exactly the same in every tab. Nothing is read from the image share or the archiver to do that. The time window, the Scan ticks and the sidebar settings are set to the report's, so **Scan** would make the same report again; a stop kind changed after importing is re-counted as usual.

- In the Import dialog you can pick the `.pmreport` file, or **any file of a folder written by Export all** — the report in that folder is opened.
- A folder exported before Export all wrote a report cannot be turned back into the tabs: its CSVs and pictures do not hold what the tabs are drawn from (the per-tile contrast of every frame, the ROI boxes, the archiver's answers). Import then sets the time window, the arrays and the analysed-time rules from it, and says so; **Scan** makes the result again, with the frames already measured on this PC taken from the local cache rather than the share.
- While a report is saved or opened, the bar under the buttons shows the step (for example "Step 2/2: compressing and writing DA2") and the percentage, and the time table at the top of the left panel: **Started**, **Elapsed**, **Data** (MB done of all), **Speed** (MB/s) and **Left**. The figures stay after the end. Scan and the report buttons are greyed meanwhile.
- A report of a day of all four arrays is some tens of MB (compressed). A file that is not a report, is cut off, or asks for anything a report never contains is refused with a message, and the results on screen stay.

#### Reports by month

A report of several months is big and slow to save and open, so it can be kept as one file per calendar month:

- **Export report** of a window that covers several months asks: **One file per month** or **One file**. One file per month asks for a folder and writes e.g. `Pulser report 2026-10 DA1 DA2 DA3 DA4.pmreport` for each month; a month held only in part is named by its days (`Pulser report 2026-10-07 to 2026-10-31 …`).
- **Split report by month** cuts a report already saved (e.g. the Aug–Sep one) into month files, written next to it. The original stays, and what is shown on screen does not change. A report of one month only says there is nothing to split.
- Files of the same names already in the folder are replaced only after you say so.
- Each month file is an ordinary report: Import report opens it alone. Its results are worked out for that month only, with the settings the report was made with — a stop running over midnight of the 1st is cut there.
- **Import report** with **several files picked** (Ctrl- or Shift-click in the dialog) puts each into the library and then shows them **joined** as one result: the time window becomes the earliest start to the latest end, the arrays all those in the files, the sidebar settings the first report's. A stop across the edge of two months is one event again. Months not picked in between show as time nobody looked at.

### Export graphs (PDF / JPG)

**Export graphs** (under Export report / Import report) opens a window to put graphs on paper.

- **Left: the table.** One row per graph, grouped by tab; one column per scanned array (**DA1–DA4**) and **All**. A dash means that graph does not exist there. Click a row's name to tick or clear the whole row; **Tick all** / **Clear** below.
  - *Pulser Map* — the map with the metric picked in the sidebar now.
  - *Statistics* — the Statistics tab's graphs (the switches over them, e.g. Totals/Timeline, are not part of the picture; the graphs are drawn as the tab shows them).
  - *Rates & trends* — the graphs, and the Pulser × day map.
  - *Run Graph* — the 3D tower **angled**, **from above**, **from the side** and **as turned now** (the turn of the tower on screen when the window was opened), the **2D rows**, and the **Overview of all arrays** (All only).
  - *History* — its graphs (All only: History always covers every array).
  - *Table previews* — Arrays side by side, Downtime by pulser, Stop lengths: the **first 15 rows** only, with a line saying how many more there are. The whole tables stay in the Statistics tab and in Export stats (CSV).
- **Format:** PDF or JPG. **Layout:** *Several on one sheet* — A4, **1, 2, 3, 4 or 6** graphs per sheet (6 is the most that stays readable), **Landscape** or **Portrait**; the graphs are arranged so they come out as big as possible, each with its name above it, the time window at the top and the page number at the bottom. *Each on its own* — PDF: one graph per A4 page; JPG: one file per graph at the graph's own size.
- **Right: the preview** of the real page (Previous / Next), and how many graphs make how many pages or files. Ticking a graph draws it once (the line under the preview says which); after that it is kept while the window is open.
- Print quality: each graph is taken at 300 dpi and the pages are written at 600 dpi. All 33 graphs of two arrays at 4 per sheet make a PDF of about 12 MB; a JPG sheet is 1–3 MB.
- **Save** asks for a file name. Several JPG files get `_p01`, `_p02` … (sheets) or the graph's name (each on its own) after it.
- Drawing the pictures may switch a tab for a moment (the map to another array, the tower to another view); afterwards every tab shows what it showed before — the array, the view, the tower's turn. The picks on the map (a clicked pulser) are cleared when the map had to be drawn for another array, as with Export all.
- The ticks and options are remembered for next time.

Single exports, each for the array ticked in **View** (Cameras table). The buttons stay greyed, or answer "No data to export.", until a scan has run. File names and the `array` / `camera` column use **DA1-DA4**.

| Button | Where | What it writes |
|--------|-------|----------------|
| `Export full CSV` | left panel, Export | the per-frame CSV for this camera |
| `Export map (PNG)` | left panel, Map | a picture of the Pulser Map as shown |
| `Export events (CSV)` | left panel, Map | the event list of the pulser you clicked on the map ("Click a pulser first." otherwise) |
| `Export stats (CSV)` | Statistics | asks for a folder; writes the event log, the stretches table, the trip log, the rates, `pulser_arrays_<page>.csv`, `pulser_downtime_<page>.csv`, `pulser_stop_lengths_<page>.csv` and a PNG of the statistics |
| `Export rates (CSV)` | Rates & trends | the ranking (with `blinks_per_<N>_shots_0.2Hz`, `blinks_per_<N>_shots_3.3Hz`, `median_level_vs_dead_pct`: 100 = normal level, 0 = as dark as dead) and a PNG |
| `Export history (CSV)` | History | every pulser over the days shown, one row per day and array, downtime by pulser |
| `Export this array (CSV)` | All Data | the table for this array |
| `Export all arrays (CSV)` | All Data | the table for every scanned array in one file |
| `Export graph (PNG)` | Run Graph | a picture of the run graph |

---

## Notes

- ROI boxes and their reference levels are stored in `%APPDATA%\PulserMonitor\rois.json`. The file carries a schema version; an older one is backed up next to it and its reference levels are re-measured against the bundled reference images. **Box positions are never touched.**
- All scanned cameras are listed at once, then measured one after another on one shared set of worker processes. Stop drops everything the scan still had running (a generation counter) and ends the worker processes at once; closing the window does the same, and the program then exits rather than staying alive in the background.
- Each year lives in its own share (`cpva-image-<year>`), and the year is swapped inside the share *name* — on a UNC path the share is part of the anchor.

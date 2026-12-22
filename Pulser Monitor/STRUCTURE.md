# Pulser Monitor — STRUCTURE

> Verified against source: 2026-11-30 (data library, History v3, Statistics comparison logs) · `main.py` ~20 800 L (named `pulser_monitor.py` until 2026-10-29). The line ranges below are from 2026-10-27 and run up to ~4000 lines short towards the end — find symbols by name.

Single-file PySide6 application: measurement, analysis and UI in one module. Run it
with `python main.py`.

User-facing documentation: `ReadMe_Pulser Monitor.txt` (short, the Launcher's **ReadMe**
button) and `ReadMe_Pulser Monitor_Full.txt` (detailed, the Launcher's **Details** button).
Shared infrastructure — paths, the build/deploy chain, where settings live:
`../INFRASTRUCTURE.md`.

The detailed ReadMe is the authority on *what the words mean* — dropout / fault /
trip / dead, pulser trip / dead pulser / restart attempt / short stop / long stop,
blink / partial — and this file is the map of *where the code is*.

## Files

| File | Description |
|------|-------------|
| `main.py` | The whole application. |
| `pm_measure.py` | The per-frame measurement (`measure_image`, `tile_floor_contrast`), the light start of the worker processes (`light_workers`) and the cache of measured frames (`MeasureCache`). Imports only numpy and PIL — the workers load this instead of `main.py`. Must never import Qt or `main`. |
| `pm_library.py` | The **data library** (30 Nov 2026): `DayLibrary` keeps every scanned / imported Prague day × array as the analysis inputs (`<day>_DA<k>.npz` frames + `<day>_head.json` archiver answers + `library_index.json`) in `%LOCALAPPDATA%\PulserMonitor\library` (`PULSER_MONITOR_LIBRARY_DIR` overrides). `save` merges by time (a newer scan replaces exactly the time it covered), `load_range` joins the days of any window, `missing` / `covered` / `day_state` / `frames_in` answer what is held. `completeness` / `thin_days` (3 Dec 2026): frames held ÷ shots expected — days read only in part by the old guided reading ("thin", orange); a scan marks its time `every` in the day's meta. 8 Dec 2026: `_held_vs_expected`'s answer is kept in the index entry (`held`, with `_HELD_RULES`), written at most every 5 s and by `flush_held()` (atexit in `main`), dropped by a save for the days it touches — the calendar's first paint reads no day files; the old per-version memo that grew with every save is gone. Span helpers, Prague day bounds. Numbers / text / JSON only — no pickle, no Qt, no `main`. |
| `collapsible.py` | The sidebar's collapsible sections (`CollapsibleSection`) and their saved open/closed state (`%APPDATA%\PulserMonitor\sections.json`; `PULSER_MONITOR_SECTIONS_FILE` overrides it for tests). A copy of `CSS Logger/collapsible.py` — see INFRASTRUCTURE.md §7. |
| `C03-*-allgood.png` | Per-camera reference frame with **every pulser lit**. Every measurement is relative to this. Without it a pulser dark for the whole window cannot be flagged at all. |
| `C03-*-warmup.png` | Per-camera reference frame taken **while warming up**. Without it warm-up cannot be measured. |
| `C03-*-_-IMG_-_*.png` | Captured sample frames. |
| `testing/test_pulser.py` | Offline analyser test: synthesises every dropout / fault / trip / death and every kind of no-data stretch out of the real reference frames. |
| `testing/test_gui.py` | Headless test of the four tabs and every CSV / PNG export (writes to `testing/gui_out/`): a row click that only moves the selected line, the event images (before / dark / after, crop and whole array, Close), tiles, the time bar adding up to the window, a picked stretch narrowing the charts and the event log, both histogram scales, the tower (one marker per blink, a picked marker named) and the switch to 2D rows. |
| `testing/test_real.py` | The same pipeline on genuine running and warm-up frames. |
| `testing/test_fleet.py` | Warm-up from the dump bus, no frames read while warming, and the four-array modes (operation / warm-up / maintenance / off). |
| `testing/test_gate.py` | Active-time gate: span algebra, an overnight window, the panel controls. `--live` adds a real archiver query. |
| `testing/test_size_guided.py` | Every frame at full power is read (DA2 with sizes, DA1 with energy dips alike — the guided reading is gone since 3 Dec 2026), the power note, `_is_on_images_share`, and that listing + measuring a folder of real frames leaves it byte-for-byte unchanged. |
| `testing/test_blinks.py` | Blink counting: dump-bus stretches, energy dips and low power, the reading plan, and a scripted day (1- and 3-frame blinks, a partial, optical coupling, a whole-array dip, low power, ramps, a death carried across a switch-off, an unexplained dip). |
| `testing/test_stop_kinds.py` | The stop kinds of 30 Oct 2026: restart attempts after a culprit (since 30 Nov: at most max(`dead_restarts`, `_RETRY_TRIES_MAX`=4, since 3 Dec), each a run of ≤ `_RETRY_STRETCH_MAX_S`; a culprit dark through them is a dead pulser), short / long with nothing in between, old kind names, a kind changed on the Statistics tab (✎, re-counted, CSV, saved, re-applied, undone); since 18 Nov: a hand-set kind re-classifies the culprit (`kind_overrides`), a long stop's culprit causes no outage, and the window's own flow (analysis worker, re-count after a change). |
| `testing/test_rates.py` | Rates & trends on a hand-made three-day result at 3.3 Hz: full-power hours, shots, rates per 1000 and 500 shots, shots between blinks, the per-rate columns, trend, per-day and clock-hour rates, the Statistics tile, shots from the camera rhythm when SysRate is unread, All page sums, the CSV, and the tab drawing (offscreen). |
| `testing/test_shots_length_outlevel.py` | 27 Nov 2026: blink length in camera frames (trips left out, exact vs not), its graph and hover, 0.2 Hz seconds; each pulser's own full / partial line from its own lowest reading and `Full blink at`; map cell words and the time strip; shots of a saved day. |
| `testing/test_off_references.py` | 3 Dec 2026: the measured off levels (`off_levels.json`) — the file loads (40 zeros per array, DA4 D3 from February), zero / lit with dead neighbours, the neighbour correction in `_stretch_scores`, each pulser's dark-from-start line, Level / full-partial / "partly out" on the measured zero, the fallback without the file. |
| `testing/measure_off_refs.py` | Measures `Z:\Diodes_references` (one pulser off per folder) with the program's ROI boxes, prints each pulser's zero, neighbour and opposite-array effect, draws heat maps into `testing/out/off_refs/`; `--write` writes `off_levels.json`. |
| `reference_epochs.json` | 7 Dec 2026: all-lit reference levels by period. From 1 Dec 2026 on, frames are compared with the December photos instead of the February all-good images (`_apply_ref_epochs` rescales them into February units right after the timeline is built). Pulsers not lit in the photos (DA4 D3, DA1 A1, DA2 A5, DA2 B7) take the camera's median factor; a redrawn box drops its pulser's value. 8 Dec 2026: `ref_brightness` per pulser too (`_epoch_factor_set`), applied to `mean_matrix` for pulsers read by brightness; `_apply_ref_epochs` returns `{note, used, warning}` — the warning (period not usable, boxes redrawn) goes to the analysis warnings, `CameraAnalysis.ref_used` / `ref_warning`, the sidebar's red "not used" (`_update_ref_mark`) and each History segment (`ref_periods`, `ref_used`; `_hist_ref_text`). Tooltip dates from the file (`_ref_period_tip`). Bundled via `build_config.json`. Sidebar tick box "Newer reference from its date" (`AnalysisParams.ref_periods`, default on); off = the February reference for every date. Toggling it and pressing "Apply changes" re-analyses the results on screen (`_apply_settings`). |
| `testing/measure_dec_reference.py` | Measures the December all-lit levels from `Z:\Diodes_references` (each pulser: median of the photos where neither it nor a touching neighbour is off); `--write` writes `reference_epochs.json`. A pulser dimmer than the camera's change keeps its own value when its own off photo shows a drop (`off_levels.json` zero < 0.90) — 10 Dec 2026: DA1 A1, DA2 A5, B7 had been left out, judged on February and read dead for days while lit. |
| `testing/test_reference_epochs.py` | The periods: file loads, factors, before/after 1 Dec Prague midnight, redrawn boxes, a December array reads the February pattern again (skipped without `%APPDATA%\PulserMonitor\rois.json`); made-up periods: brightness pulsers, two periods in a row, no false blink across midnight, the "not used" warning. |
| `testing/measure_ref_drift.py` | Read-only: each pulser's daily brightness vs February over the whole library (heat maps, lines vs the dark-from-start line) into `testing/out/ref_drift/`. `--from` / `--to YYYY-MM-DD`, `--cam`, `--pulser`: only those days / arrays, prints the per-day levels and the lowest medians instead of writing the pictures. |
| `testing/test_weak_level.py` | 17 Dec 2026, weaker vs blink: per-minute level; baselines (best of the 7 earlier days — 3 weak days of 7 do not lower it, only the last 7, none older than 21 days, no day → 1.0, the window's own earlier day); weak runs (11 frames under the dark line → weak, 7 → blink, under the out line → not, 1 frame back above bridged, baseline-only run, two 3-frame blinks, an unjudged frame breaks a run); culprit after a weak run; end to end on frames from the real reference (needs `rois.json`): 0.91 for 10 min → weaker, no blink; 5 frames at 0.92 → 1 blink; 0.97 → nothing; weak from the start → weak vs baseline, not when weak all week; `weak_below` 0.85. |
| `testing/render_weak_level.py [folder]` | Renders the weak views (Map, detail, Statistics, All Data scrolled right, Pulsers lit "Weaker") with the Windows platform and `apply_app_style`, window shown without activating. |
| `testing/check_boxes_vs_refs.py`, `testing/evidence_box_spot.py` | Read-only: the boxes vs the light of each pulser in the one-off photos; overlays and a per-pulser evidence picture into `testing/out/box_check/`. Reflections and saturated tiles pull the centre — judge by the picture. |
| `testing/bench_off_refs_energy.py` | The arrays' energy while those photos were taken: `--fetch --plot` reads the archiver, `--drops` gives each pulser's energy drop (folded into `off_levels.json` by `measure_off_refs.py --write`). |
| `testing/test_graphs_30nov.py` | 30 Nov 2026: the map's time strip only on dead pulsers and its Rep. rate recount; the "Where the time went" timeline adding up to the totals; the blink-length log scale; Run Graph hidden categories drawn white; the Rates day-by-day map's rows (blinked / all) and sort. |
| `testing/test_rate_lit_stops_30nov.py` | 30 Nov 2026 review: the "rep. rate" row counts a rate only while the diodes ran (`_lit_spans`, "diodes off"); the timeline's day ticks (`_DayTickLocator`: both ends always, midnights where they fit, no overlap); each saved stop's rate (`_stop_rr`, `_seg_stop_rr`) and History's stops per day for one rate; filled "not exact" blink-length bars. |
| `testing/render_30nov.py` | Renders the views changed on 30 Nov 2026 (Map, Statistics timeline + log, Rates map, Run Graph 2D filter) to PNG on the minimal platform — real fonts, nothing on screen. |
| `testing/render_review_27nov.py` | Re-analyses a bench day and renders Map / Statistics / Rates / History / the Detection sidebar (minimal platform, reads the operator's History, writes nothing). |
| `testing/test_drop_filter.py` | Every blink's intensity drop in %, and the two blink lines re-counting a finished scan. |
| `testing/test_rep_rate.py` | The repetition rate (24 Nov 2026): `rep_rate_spans` from scripted archiver answers, `_OpTime.restrict`, Statistics / Rates & trends with one rate picked (blinks, stops, hours), the warning without a rate, every `_FigHover` readout and that a mouse move never redraws the figure (ms per move printed), the dead-pulser level and `_level_pct`. |
| `testing/test_map_events_depth.py` | The blink level against each pulser's own dead reading (`_level_open`, `_pulser_out_map`), the Map tab event table: `Level` column, sort, Kind / Drop / Duration filters, ◀ ▶ in the shown order, the scrolling boundary. |
| `testing/test_pulser_tests.py` | 10 Dec 2026: the fixed pulser-test periods (each array's, Prague time, clipped to a window), not listed for a scan (that array only, with and without the hour gate), not judged (a period over made-up frames: no events, gate note, left-out time; a period outside the window changes nothing). |
| `testing/probe_pulser_tests.py` | Read-only, light: every dark run and stop of real library hours, and the counts with the fixed periods left out — to set a new row of `_PULSER_TEST_PERIODS`. |
| `testing/render_9dec.py` | Renders the 9 Dec 2026 changes (All Data, map event marker whole / zoomed, History arrays, export list) to `testing/gui_out/render_9dec/` on the minimal platform — real fonts, nothing on screen. |
| `C:\Dev\scripts\Pulser Monitor\testing\test_levels_year.py` | 21 Dec 2026: Levels numbers (matrix, own-start, change map, neighbours with DA2 mirrored, dead-neighbour effect) and the tab offscreen. `render_levels_year.py` beside it draws the tab on made-up data (minimal platform, real fonts). |
| `C:\Dev\scripts\Pulser Monitor\testing\test_apply_settings.py` | 21 Dec 2026: "Apply changes" states, one re-analysis, gates kept, gate change = new scan, panel width unchanged with a long status; pictures to `%TEMP%\pulser_render`. |
| `testing/test_history.py` | The History: one file per day × array, re-saving replaces, a shorter scan does not replace a longer one, totals / rates / each rate alone, the dead-pulser level from the History, the History tab (table, readouts, rate pick, CSV), and the Rates pulser × day map on a long day (readout, click picks the pulser). Writes only to a temporary folder. |
| `testing/test_library.py` | The data library (temp folder): a result over midnight → two days, two partial scans of a day kept, a re-scan replacing exactly its time (frames and full power), missing parts, day states, a range across days, other ROI boxes replacing a day, the index rebuilt; `_HistModel` alive shots / Watch / stops / culprit downtime / day range; a scan saved via `_maybe_save_history` and shown in a FRESH window by `_show_from_library` with the same frames, stops and events as the original frames; the calendar delegate's cell dates and tint. Offscreen. |
| `testing/test_lookahead.py` | The stop still open at the watched end, judged from what was read past it: short / long stop, pulser trip revived, dead pulser, not back; always cut at the end; `needs_lookahead`, `_watched_end`. |
| `testing/test_sidebar_groups.py` | The sidebar: sections and their saved state, the red / yellow / green time-window buttons, the Cameras table (Scan / View), DA names, Heatmap and map exports in the Map section. |
| `testing/test_pv_windows.py` | Windows picked on the PV graph: the search rule, min/max thinning, reading and drawing (archiver scripted), left-drag picks accumulate, right-drag zooms, Undo / Clear, picks → active spans with and without a gate. |
| `testing/test_pulsers_lit.py` | 11 Dec 2026, the Pulsers lit tab on a made-up week: dark all day, dark a morning then replaced, never lit, an array not running (carried), a day no array ran; counts (dark only when dark > half the day, 21 Dec 2026), dark-hours text, change list (no `½`), both CSVs (rate hours), the tab (Y boxes kept through a zoom, hover, Lit/Dark, shared array pick). |
| `testing/render_pulsers_lit.py` | Renders the Pulsers lit tab (two made-up months) to `testing/gui_out/render_pulsers_lit/` on the minimal platform — real fonts, nothing on screen. |
| `testing/export_pulsers_lit.py` | `<from> <to> [--out]`: the Pulsers lit CSVs for any range of the real library, no window (as Show from library analyses it: pulser tests left out, stop kinds applied). Heavy for a year — ask first. |
| `pm_night.py` | **Night scan** (10 Dec 2026): `--night-scan` options (`parse_args`, `stop_due`), the shared `night\state.json` / `last_run.json` (`load_state`, `save_state`, `load_result`, `result_line`), the Window / NightScan mutexes, `cam_summary`, and `run(m, argv)` that drives the real widget pipeline with no window. See "Night scan" below. |
| `testing/test_night_scan.py` | Night scan: options, stop time, state file round trip, result line, per-array summary, mutex. |
| `testing/render_night_section.py` | Renders the sidebar "Night scan" group to `%TEMP%\pulser_render\night_section.png`. |
| `pm_ptm1.py` | **PTM1 as the reference for blinks** (3 Dec 2026): PTM1 per shot from the shot log `Z:\PythonWorkspace\data\shots\<day>.parquet` (pyarrow) or the archiver (`PTM1_PV`, waveplate carried forward), per hour the denser, idle readings dropped (`shots_for_day`, cached as `<day>_ptm1.npz` in the library folder); `deviation_pct` (±6 shots at one waveplate), `match_day` (clock offset per array and day, `BlinkCheck` per blink, unexplained dips with the arrays that had no frame). No Qt, no `main`. Used by `_ptm1_job` / `_start_ptm1_check`. |
| `testing/test_ptm1.py` | `pm_ptm1` on made-up shots: Prague → UTC incl. the repeated autumn hour, dips, source per hour, offsets, statuses, unexplained dips, archiver reader, cache; the real 4.8. shot log when reachable. |
| `testing/probe_ptm1_day.py` | PTM1 against real library days' blinks, as the program logs it. |
| `testing/library_completeness.py` | Thin library days month by month (index + heads only, seconds). |
| `testing/compare_blink_lines.py` | Blinks / stops per pulser on library days: an older commit's analysis vs this one. |
| `testing/run_suite.py` | Every `test_*.py`, offscreen, one process each. |
| `testing/check_full_reading.py` | Real days read EVERY frame at full power and compared pulser by pulser (+-3 s) with the old guided reading (its `plan_reading` from commit a58c4ec, extracted with `git show`) and with what the data library holds; energy backing of the blinks only every frame found; missed and extra blinks, dead pulsers, stops. Resumable (measure cache); reports and every-frame `.npz` go to `%LOCALAPPDATA%\PulserMonitor\full_reading_check`. Never writes the library or History. Heavy — hours for a 3.3 Hz day. |
| `testing/bench_day.py` | One real day through the program's own pipeline, no window; times each step, prints the stretches, writes exports and pickles. `--hours 10-12` for part of a day. Heavy — ask first. |
| `testing/probe_stop.py` | Every frame of all four cameras for two minutes before one array stop: which pulser (if any) went dark first, and when each array went dark. Light. |
| `testing/render_tabs.py` | Every tab to PNG under `minimal:enable_fonts` (real fonts, nothing on screen), from the scripted day or a bench pickle: Statistics whole and with a stretch picked, both histogram scales, the Run Graph tower and rows. |
| `testing/bench_switch.py` | What switching DA1–DA4 costs: the first array's pages, the others drawn ahead, then each switch — from bench pickles, nothing on screen. |
| `testing/bench_library_freeze.py` | How long the window stops answering during the real Show from library (real library, only read; hidden window, no focus): a 20 ms heartbeat, every late beat with the window thread's sampled stack and the status line, totals by function. `--start --end`. Heavy for a year (~15 min, GBs) — ask first. |
| `testing/test_prebuild_gives_way.py` | Drawing ahead gives way to a waiting click / key (page back to the front of the queue), waits while the operator works, shows "Preparing the tabs k of n" for the whole round, Stop ends it, History cut short redraws in full, no step on a worker thread. Windows input checks stubbed; offscreen. |
| `testing/test_time_pieces_fast.py` | `_time_pieces_now` gives the same categories as the old per-stop masks (overlaps, stops past the window) and is fast on 2 M frames × 4000 stops; `_searchsorted_right`, `_OpTime.secs_in` and `_Shots.by_rate_without` / `total_without` equal the old ways. |
| `testing/probe_blink_counts.py` | Whether a pulser's blink count is real dark runs or one pulser flickering at the threshold: run lengths in frames, lowest score per run, gaps, score spread — from a bench pickle. |
| `testing/test_worker_crash.py` | Workers that die or hang; `_MeasurePool.stop()` ends busy workers at once (also after `close()`); `_FileScanWorker._list_hour` — missing folder empty, unlistable folder reported. |
| `testing/test_report.py` | Export report → Import report into a fresh window gives the same arrays, frames, stops, events, blinks, scores, sidebar settings and window; the progress steps and figures; Export all writes the report and Import finds it from any file of the folder; an old Export-all folder sets window / arrays only; a non-report, a cut-off file and a pickle naming a foreign function are refused. Reports by month: `_report_months` (DST, New Year), Export report of a window over 31 Oct/1 Nov → two month files whose frames add up, Split report by month of a one-file report (original kept, one-month report: nothing to split), both months imported at once → shown joined from a temporary library. `--bench <day>` times a real day. |
| `testing/test_wheel_guard.py`, `testing/make_icon.py` | Wheel guard test; draws `icon.ico`. |
| `scan_share.py` | The real pipeline over any window, no GUI. Prints **every** no-data stretch with its length and how it was read, plus the full per-pulser fault log. |
| `testing/probe_morning.py` | Per-frame array level across a morning, printed to the console (no window). |
| `build_config.json` | Dev Tools build settings. Lists the eight reference PNGs so they are copied next to the exe. |
| `icon.ico` | The program's icon. |
| `gui_out/`, `23062026/`, `test01072026/` | Test output and captured days. Nothing reads them. |

**Run all the test files (`testing/test_pulser.py`, `test_gui.py`, `test_real.py`, `test_gate.py`, `test_blinks.py`, `test_fleet.py`, `test_stop_kinds.py`, `test_lookahead.py`, `test_pv_windows.py`, `test_worker_crash.py`, `test_sidebar_groups.py`, `test_rates.py`, `test_drop_filter.py`, `test_rep_rate.py`, `test_history.py`, `test_shots_length_outlevel.py`, `test_library.py`) before changing the analyser.**

Headless runs (`QT_QPA_PLATFORM` offscreen / minimal) never write the History nor ask the archiver for the repetition rate (`_headless()`), unless the test sets `PULSER_MONITOR_HISTORY_DIR` to its own folder — so the operator's History never gets test data. The data library is off the same way (`_library()`), unless `PULSER_MONITOR_LIBRARY_DIR` is set.

### Data library in `main.py` (30 Nov 2026)

| Symbol | Role |
|--------|------|
| `_LIBRARY`, `_library()` | the `pm_library.DayLibrary`, switched on/off and pointed at its folder per call |
| `_frames_from_samples` / `_samples_from_frames` | `SamplePoint` list ↔ the library's arrays |
| `_cp_to_dict` / `_cp_from_dict`, `_library_head`, `_power_from_head` | `CamPower` / `PowerInfo` / gate / rate ↔ the day head; fleet modes recomputed (`fleet_modes`) |
| `_library_save_job`, `_library_read_job` | the background halves of saving / reading (via `_run_report_thread`) |
| `_TimeWindowDialog(day_state=, describe=)`, `_LibraryDayDelegate`, `_LIB_FULL_CLR` / `_LIB_PART_CLR` | calendar tint (green whole day / yellow part), cell date from the shown month, hover per array, the "In the library…" line |
| `PulserMonitorWidget._maybe_save_library` | called from `_maybe_save_history` once the rate is known; skipped for a result shown from the library (`_from_library`) |
| `_show_from_library` → `_on_library_read` | sets the same fields as `_apply_report`, uncovered window time into `_unreadable_by_camera`, then `_finish_all_scans` → `_on_analysis_done` |
| `_plan_gap_scan`, `_library_saved_next`, `_end_gap_chain`, `_gap_chain` | Scan with part of the window held: scan only the missing pieces one after another (`_on_analysis_done` skips drawing meanwhile), then show the window |
| `_library_needed` / `_library_missing` / `_library_hours` / `_refresh_library_ui` | what must be held (analysed hours, up to now), the **Show from library** button and the Library line |

### Pulsers lit (11 Dec 2026)

| Symbol | Role |
|---|---|
| `_lit_per_day(analyses)` | per Prague day: arrays run (`_op_time(...).in_bins` ≥ `_RATE_MIN_OP_S`), each dead pulser's dark seconds that day (`_dead_spans_of` ∩ day, `_OpTime.secs_in`) → dark when dark > half the day's full-power time, else lit — no part-day class since 21 Dec 2026 (`part_texts` = the dark hours of a counted-dark pulser lit for the rest, for the hover); `weak` = lit pulsers with a `_weak_spans` run that day; `rr_h` = hours per rate (`_rr_table` ∩ `_lit_spans`); an array not running carries its last run day's dark-at-end set (`carried`); `x` = the day's midnight |
| `_lit_changes(rows)` | the days the dark set or the total changed, with `−` / `+` tokens |
| `_write_lit_csv(folder, rows, tag)` | `pulsers_lit_days*.csv`, `pulsers_lit_changes*.csv` |
| `_ARRAYS_PICK`, `_arrays_pick_key`, `_arrays_filter`, `_ArraysRow` | 21 Dec 2026: one shared array pick (any combination of DA1–DA4, none = all) on every All page — Pulser Map (`_map_arrays`), Statistics (`_items`), Rates & trends (`update_all`), Pulsers lit; each page keeps `_drawn_arrays` and redraws when shown with another pick |
| `_LitTab` | the tab: Arrays (`_ArraysRow`) / Show Lit·Dark·Weaker / Y from–to (`_AutoSpin`), rate band along the top (`_rate_strip`), orange dot = some lit pulsers weaker that day, graph (`_XZoom`, `_FigHover`; `_apply_y` also sets day ticks when ≤ 62 days are in view), change table, Export. `set_data` / `is_fresh` / `refresh` |
| widget | `self._tab_lit`, `_feed_lit()` beside every `_tab_all.update_data`, `_on_tab_shown`, prebuild item `("lit", None)` |

### Weaker runs: map vs log (21 Dec 2026)

| Symbol | Role |
|---|---|
| `_WEAK_MAP_MIN_NS`, `_weak_spans_map(a, r)` | `_weak_spans` kept to runs of 2 h or more (each run alone, no joining). Used by the Pulser Map cell (strip, "weaker NN %", legend "weaker 2 h or more"), the map's pulser hover list and the detail timeline's shaded weak runs (since 21 Dec 2026) |
| `_fill_faults` | the "Pulser events" log also lists every weak run (Kind "weaker" / "weaker (2 h+)", Drop = 100 − lowest %, dark-orange ink) within the span / pulser pick |
| `_write_weak_csv(path, cam, a)` | `pulser_weaker_<array>.csv` from the Statistics export: every run, `on_map_2h_plus` |

### Levels tab (21 Dec 2026)

| Symbol | Role |
|---|---|
| `_library_day_level(cam, day, ref_epochs=True)` | `ref_epochs=False` = February reference for every day (Levels) |
| `_lvl_load(cams, first, last, progress, stop)` | per array per day `{pulser: level}`; cached in `ref_level_days.json` under `<array>|feb` (`_lvl_cached_days`, `_lvl_cache_put`) |
| `_lvl_matrix`, `_lvl_relative` | rows × days level + state (`_LVL_NODATA` / `_LVL_LIT` / `_LVL_DEAD`); against own first `_LVL_EDGE_DAYS` (30) days |
| `_lvl_grid`, `_lvl_neighbours` | array grid positions (`_grid_layout_for`, DA2 mirrored) and touching neighbours |
| `_level_change_map`, `_dead_neighbour_effect` | last 30 days − first 30; level with a neighbour dead − all lit (≥ `_LVL_MIN_DAYS` each side) |
| `_LevelsSignals`, `_LevelsTab` | one parented signals object + a plain thread; tab with From/to, arrays, Load/stop, Level mode, sub-tabs "By day" (heat map + picked curves) and "Array maps"; `set_levels(data)` for tests; Export CSVs |
| widget | `self._tab_levels`, added after History |

### Apply changes (21 Dec 2026)

| Symbol | Role |
|---|---|
| `_build_apply_bar` | "Apply changes" + note under the left panel's scroll area (`left_col`, fixed 295 px; content `QSizePolicy.Ignored`, scroll bar always on, status label wraps) |
| `_APPLY_FIELDS` | (param field, label, widget attr, needs_scan); gate fields need a new scan |
| `_schedule_apply_check`, `_apply_diffs`, `_update_apply_btn` | panel vs `_scan_params`; amber `_BTN_APPLY_READY` / grey `_BTN_APPLY_IDLE`; note "Label: a → b" |
| `_apply_settings`, `_applying_end` | re-analysis via `_analysis_job` + `_AnalysisWorker` with progress, then `_on_thresholds_recounted`; only "Full blink at" → `_resort_full_partial`. Replaces the old automatic `_recount_thresholds` |

### Night scan (10 Dec 2026)

`main.py --night-scan [YYYY-MM-DD ...] [--lookback N] [--stop-at HH:MM] [--hours H0-H1] [--cams DA1,DA3]`
scans days into the library with no window. Started each night 02:00–05:00 by Lab Assistant
(`Diagnostic/pulser_night.py`); can be run by hand for a test.

| Symbol | Role |
|--------|------|
| top of `main.py` | with `--night-scan`: `QT_QPA_PLATFORM=offscreen`, `PULSER_MONITOR_HISTORY_DIR` / `PULSER_MONITOR_LIBRARY_DIR` set to the normal folders **before import** (otherwise `_headless()` / `_library()` switch saving off) |
| `night_main()` | dispatch to `pm_night.run`; a crash still writes `last_run.json`; ends with `os._exit` |
| `pm_night.run` | hidden `PulserMonitorWidget`, ticks only arrays with ROIs, plans the days (`_library_needed` + `thin_days`, default: last 7 days), `_start_day_chain(redo)`, watchdog `MAX_RUN_S`, waits for `_hist_saving`, exit 0 ok / 1 error / 2 skipped |
| `widget._night_hook(event, w)` | set only by the night scan; `_library_saved_next` calls `"day"` after each day and `"done"` at the chain end (instead of `_show_from_library`), `_end_gap_chain` calls `"stopped"` |
| `_silence_dialogs` | `QMessageBox` statics, `QDialog.exec`, `_ask_choice` answer without showing anything |
| mutexes | `Local\ELIBeamlines.PulserMonitor.Window` held by the GUI — only logged, the scan runs beside it (11 Dec 2026); `...NightScan` held by the scan — a second scan exits 2 (retried after 15 min), the GUI logs a note; `...LibraryWrite` (`pm_library.cross_process_lock`) — every read-merge-write of a library day, of `library_index.json` and of a History day file (`_HistoryStore._put`) |
| `DayLibrary` index across programs | `_write_index` re-reads the file when its stamp changed and merges (`_merged`: own `_dirty_days` win, own `held` answers kept where the entry matches, other days from the file); `index()` re-reads a changed file every `_RELOAD_CHECK_S` (2 s). Lock order: the mutex, then `_lock` — `_write_index` is never called holding `_lock` |
| `%APPDATA%\PulserMonitor\night\` | `state.json` (enabled, notify, last_night, last_status — shared with Lab Assistant), `last_run.json` (per array: frames, full-power s, stops, pulser stops, blinks, dead, unreadable hours), `last_log.txt` |
| sidebar "Night scan" (`_night_chk`, `_night_notify_chk`, `_night_lbl`) | the two switches into `state.json`, `result_line()` of the last run |

### Any length of window (2 Dec 2026)

01.01.–30.11.2026 (4.3 million frames) ended in MemoryError: every frame was a `SamplePoint`
with Python lists (≈3 KB). Now any range fits — the analysis itself is unchanged
(`testing/compare_analysis.py` compares it with an older main.py frame for frame:
identical over all of October 2026), only how the frames are held:

| Symbol | Role |
|---|---|
| `_FrameBlock`, `_frame_block()` | the frames as arrays (ts int64, contrasts-or-means / means float32, frame mean float64) — what `analyze_camera` and `_augment_timeline` work from, whatever came in (SamplePoint list, library dict, `_LibFrames`) |
| `_LibFrames` | a camera's frames shown from the library: only ts + frame mean in memory; a `SamplePoint` is made on demand from its day file (`path_at`, iteration day by day); `frame_block()` reads the boxes' values when the array is analysed; pickles as a plain list. `_samples_of()` passes it on without copying; `_first_last_ts()` |
| `_LibPathLookup` | `_EvidencePanel`'s `{ts: path}` for a `_LibFrames` |
| `pm_library.load_range(fields=, heads=)`, `read_day(fields=)` | only some frame arrays, cut to the window day by day; `days=[(day, n)]` per array |
| `_spill_result`, `_to_disk`, `_spill_tidy*`, `_SPILL_MIN_FRAMES` | above 300 000 frames an array's `state_matrix` (int8) and `score_matrix` (stored transposed) are memory-mapped files in `%LOCALAPPDATA%\PulserMonitor\work\<pid>`; a run's folder is removed by the next start |
| `_RunGraphTab._regrid_states` | zoomed / panned: the state grid is laid again over the time on screen (full resolution kept in `_rg_full`) |
| `_report_too_big`, `_REPORT_MAX_FRAMES` | Export report of more than 2.5 M frames over several months: one file per month only |

Memory-side changes inside the analysis (same numbers): `state_matrix` int8, no `signal_matrix`
in the result, `_pattern_correlation` / the drift percentile / the warm-up level in row
chunks, the February score divided in place. `testing/bench_long_window.py <from> <to>`
shows a range from the real library without a window and reports time and peak memory.

### A year on screen, review of 2 Dec 2026

| Symbol | Role |
|---|---|
| `_fa(a, name, dtype)`, `_np_cache` | a per-frame list of a result (`times_ns`, `frame_judge`, …) as a read-only numpy array, converted once and kept on the result (identity + length checked); `CameraAnalysis.__getstate__` leaves it out of reports |
| `_memo(a, key, make)`, `_stops_sig` | `_time_pieces`, `_power_classes`, `_op_time`, `_time_use`, `_cadence_rr` kept per (lo, hi) until the result's stops / warm-ups / gate change |
| `_frame_num(a)` | frame times as date numbers, shared by Map, Run Graph, evidence panel |
| `_OpTime.restrict` | (piece, span) pairs by `searchsorted`, not one pass per span (a year: hundreds of rate spans × millions of pieces) |
| `_time_pieces_now`, `_runs_in` | 9 Dec 2026: each stop / warm-up marks its run of pieces by `searchsorted` (was a mask over every piece per stop), the cut points sorted + de-duplicated without `np.unique`'s hashing. On a year this took the window away for 327 s of the 335 s it was frozen after Show from library (`testing/bench_library_freeze.py`); now ~0.5 s per array. Pinned by `testing/test_time_pieces_fast.py` (same categories as the old masks) |
| `_drawing(ahead=True)`, `_DrawYield`, `_user_input_waiting`, `_user_busy_here`, `_prebuild_progress` / `_prebuild_end` / `_prebuild_finish` | 9 Dec 2026, "I cannot move while it draws": a page drawn ahead gives way at its next `_draw_step` when a click / key / wheel waits in the queue (read from Windows), goes back to the front of the queue and is drawn once the operator has left the window alone for `_PREBUILD_QUIET_S` (1.5 s; only counts while our window is in front). `_draw_step` runs only on the window's thread. Extra steps in `_HistoryStore.load`, `_HistModel`, `_RateModel`, `_RatesTab._set_items`; `_HistoryTab.refresh` clears `_drawn` when cut short. "Preparing the tabs k of n" + bar for the whole round; Stop with no scan ends the round (`cancel_scan`). `_show_da_pages` draws only the tab in front (all three when the window is not shown); `_on_tab_shown` draws a page not drawn yet. Pinned by `testing/test_prebuild_gives_way.py` |
| `_searchsorted_right` | `np.searchsorted(a, x, 'right')` for a large sorted `x` by searching the other way (sorted `a` into `x`) and counting forward — ~2× faster on millions of frame times; falls back for small / unsorted `x` |
| `_OpTime.secs_in`, `_Shots.by_rate_without` / `total_without` | open seconds inside spans, computed only on the pieces each span touches (= `restrict(spans).total_s`); a dead pulser's shots without building a whole restricted copy per rate. `without()` kept for the History save |
| `_SidebarDrawingNote.show_step`, `_status_lbl` | the status line is re-laid-out before it is painted and grows downward (top aligned), so "Preparing the tabs k of n" never covers the Library line |
| `_RateModel(base_rr=)`, `_RatesTab._base_rr` | each rate's share of the full-power time (`op_rr`) is cut once per data and rates and reused by the other rate picks' models (`warm_models`) |
| `_HistoryStore.save_result` | blinks / stops grouped by day once; frames per day by search. Run on a thread from `_maybe_save_history` → `_on_history_saved` → `_queue_history_prebuild` |
| `_queue_prebuild` / `_prebuild_next` | no length limit any more: every array's Statistics / Rates / Run Graph, All, the Map and `("hist", None)` (History), one per timer turn, "(preparing the tabs: k of n)" in the drawing note (`_SidebarDrawingNote`: the sidebar's status line and progress bar under Scan, restored afterwards unless a newer status was written meanwhile — no box over the graphs since 8 Dec 2026). While the note shows, Stop is enabled: `_stop_pressed` reads the mouse straight from Windows at each `_draw_step` (the event loop does not run), raises `_DrawStopped` (a BaseException), `_drawing` catches it, leaves the page not fresh, drops `_prebuild` and sets `_draw_cancel` for the rest of that turn. `DayLibrary.completeness` = 1.0 when all full-power time of the day lies in `every` (a re-scanned day with camera gaps is not "thin"); such a day with frames held / expected below `THIN_BELOW` is `images_missing` → `day_state` "nodata", purple in the calendar (`_LIB_NODATA_CLR`): diodes ran, camera images not on the share, nothing to re-scan `_HistoryTab.refresh` no longer lists the folder on every show |
| `_time_ticks` / `_time_labels`, `_TIME_STEPS_MON` | beyond a week a tick: the 1st of every n-th month, never more than fit; day labels carry the year under the first tick and the first of each new year |
| `_adaptive_bin_edges(lo, hi, px)`, `_BIN_STEPS`, `_BIN_MIN_PX`, `_local_week_edges`, `_local_month_edges`, `_bin_text` | bar width for the time in view (5 min … month), never finer than `_blink_bin_edges` |
| `_StatsTab._draw_over_time(ax, view) → top`, `_arrays_hover`, `_on_over_time_zoom`, `_redraw_over_time`, `_bin_box` | "Blinks per array over time" (3 Dec 2026, replaced "Blinks over time"): one `Line2D` per array (`gid="data"`, `CAM_CLR`), blinks over that array's shots per bin; drawn for the time in view, re-binned on every zoom step (`_FigHover.replace`); Day/Week/Month overlay above its right corner (`_place_overlays`) |
| `_BIN_SIZES`, `_BIN_I`, `_bin_pick()`, `_set_bin_pick`, `_picked_bin_edges(lo, hi, px)` | the one "Bars: Day / Week / Month" choice of Rates & trends and Statistics (view pref `rates_bin`, default day); ≤ 2 days keeps `_adaptive_bin_edges` |
| `_RatesTab._bins(m, px)`, `_zoom_key`, `_ov_bins`, `_on_bin`, `_on_view_reset` | Rates over-time bars and the day-by-day map's columns: hours for ≤ 2 days, else the picked size; `_on_zoom` redraws |
| `_XZoom(canvas, on_change, on_reset)`, `reset()` | right-drag zoom; right-click steps out (nothing when not zoomed — no redraw); double right-click (`event.dblclick`) = `reset()`: whole window + `on_reset()` (bar size back to day) |
| `CAM_CLR`, `_cam_clr`, `_cam_clr_light` | one colour per array (DA1 blue, DA2 orange, DA3 brown, DA4 magenta) for graphs that mix arrays: "Blinks per pulser" bars (partial = faded), the map's row strip, "Blinks per array" lines |
| `_RatesTab._models`, `warm_models()`; prebuild item `("rr", cam)` | one `_RateModel` per (rate pick, `_stops_sig` + `rate_spans` id); the other picks built after the tabs are drawn ahead ("Preparing the rate switch") |
| `_RatesTab._heat_cell_texts`, `_heat_switch_sig`, `_heat_title` | Blink count ↔ Per N shots swaps the cells' strings and the title, no redraw |
| `_rate_runs`, `_rate_strip(…) → runs`, `_rate_band_find`, `_RATE_BAND`, `_BAND_HEADROOM` | the repetition rate as one bar per run (joined across nights), nothing written on it (3 Dec 2026), legend entries "laser at …", a readout over the band |
| `_vbands` | full-height bands as one `PolyCollection` (pause / night / not analysed shading) |
| `_USE_SMALL`, `_use_bar_notes`, `_use_timeline_notes`, `ax._legend_notes` | "Where the time went": nothing written on the bars (3 Dec 2026, the ring callouts and inline lengths removed); a legend entry hovered puts that category's length above its piece in every row and frames a piece under 2.5 % of its bar (`_LegendHover` calls `ax._legend_notes(label)`, removes the notes on leaving). `_FigHover` hits may carry a 4th item, an anchor: the readout sits right above the piece. The "all four arrays" row is gone (the log stays) |
| `_RatesTab._marks` {time, clock, depth}, `_toggle_mark`, `_mark_band`, `_marked_blinks`, `_marks_text`, `_mk_combine` | 9 Dec 2026: a click on a bar of the rate over time, the clock-hour or the depth graph marks it; the table under the graphs lists the blinks of the marked bars instead of the ranking. "Combine marks (filter)" (view pref `rates_marks_combine`): off = a click in another graph clears the others' marks; on = all kept, a blink must fall in a marked bar of every graph that has marks |
| `_write_elapsed`, `_stop_chain_clock`, `_update_time_table_day`, `_chain_clock` | a window scanned day by day: "Elapsed" = the whole chain's time / this day's; the chain total freezes when it ends (done, stopped, failed) |
| `_StatsTab._len_bins`, `_event_passes`, `_after_filter`, `_clear_filters`, `_show_filter_line`, `_blink_frames` | a pulser picked on the grid narrows Pulser events to it and Array stops to the stops it caused; blink-length bars clicked narrow Pulser events to those lengths; the blue line + "Show all" above the logs |
| `_HistoryTab` Auto (`_PERIODS[0]`), `_eff`, `_view`, `_zstack`, `_z_press/_z_motion/_z_release` | grouping by the narrower graph's width, right-drag zoom / right-click back on both History graphs; array legend on "Array stops per …" |
| `_EvidencePanel._render`, `_ref_caption`, `_frames_for` | the reference tile on its own grey scale with its file name; Dark = the darkest judged frame |
| `AnalysisParams.array_dark_level` (0.15), `_stretch_scores` | a frame whose whole array reads below 0.15 of the all-lit reference (darker than any warm-up) is `frame_change` — never judged, whatever the dump bus says. Found with the probe: DA2 9 Feb 2026 16:24, the whole picture at 6 % for 30 s at "full power"; judged, D8 read 0.06, a 9-hour "fault" followed, and 0.06 became D8's 0 % level for the year. Checked on 9–10 Feb, 21 Oct (DA1, DA2): only those 12 frames change |
| `testing/test_year_view.py`, `testing/probe_dark_frame.py` | the above; a light library probe of one event's frames (judged, level, score, flags) |

`_HistoryStore.save_result` (History v3) adds `stop_list` and `alive_shots`; `_HistModel(segs, rr, day_from, day_to)` adds `alive_shots()`, `stops`, `stops_per_day`, `dead_per_day`, `downtime_by_culprit`, `full_line`, and per ranking row `trend` / `warn` / `warn_txt`. `_HistoryTab` has the Days from–to boxes (`_style_calendar`), Group by Day / Week / Month (`_periods`), and `_draw_stops` / `_draw_dead` beside `_draw_daily`. `_StatsTab._fill_compare` fills the logs *Arrays side by side*, *Downtime by pulser*, *Stop lengths* (`_write_compare_csv`); with several arrays a last row `_ALL_ARRAYS` whose dark shots come from `_dark_shots_together` (each array's `_dark_shot_times` moved by `pm_ptm1.DEFAULT_OFFSET_S`, dark frames closer than `_SAME_SHOT_NS` = one shot). `_draw_daily` draws a period hollow when its v4 `read_day` / shots < `_COVERAGE_OK`; the readout gives dark shots and frames read per shot.

ROI boxes live **outside** this folder: `%APPDATA%\PulserMonitor\rois.json`. So do the
operator's corrections of stop kinds: `%APPDATA%\PulserMonitor\stop_kinds.json`
(`STOP_KINDS_PATH`, per array by the stop's start time ±5 s), and the History of every
scanned day: `%APPDATA%\PulserMonitor\history\<YYYY-MM-DD>_DA<k>.json` (`HISTORY_DIR`,
`PULSER_MONITOR_HISTORY_DIR` overrides it).

---

## Layout of the module

| Lines (approx.) | Block |
|-----------------|-------|
| 1–240 | imports, colour and camera constants, `MIN_IMAGE_BYTES`, `CAM_COLS`, `_TABLE_CSS`, `_app_dir()`, `_bundled_ref()` |
| 240–325 | `RoiDefinition`, `SamplePoint` |
| 288–595 | **active-time gate**: span algebra, `_SpanSet`, `daytime_spans`, `_cpva_samples`, `high_power_spans`, `active_spans` |
| 596–865 | **full-power gate**: chunked archiver queries, `CamPower`, `PowerInfo`, `full_power_info`, `plan_reading` (every frame at full power) |
| 866–1290 | `AnalysisParams`, `DropoutEvent`, `ArrayTrip`, `PulserStats`, `StretchSummary`, `CameraAnalysis` |
| 1290–2800 | **the analyser** — `_pick_signal_and_ref` … `_stretch_ids`, `_stretch_scores`, `_summarise_stretches`, `analyze_camera`, `_attribute_trips` |
| 2800–3000 | image I/O, timestamp parsing, scale normalisation, matplotlib helpers |
| 2984–3305 | ROI grid auto-detection |
| 3305–3565 | small widgets, `_TimeWindowDialog`, gate and power workers |
| 3564–3840 | frame measurement (aliases into `pm_measure`, `_MeasurePool`) + scan workers |
| 3840–4578 | `_ImageCanvas`, `ROIEditorDialog` |
| 4578–6500 | the four tabs (`_MapTab`, `_RunGraphTab`, `_AllDataTab`, `_StatsTab`) + CSV writers |
| 6504–7990 | `PulserMonitorWidget` — the left panel, the scan pipeline, exports |
| 7990+ | `main()`, `apply_app_style()` (also used by `testing/render_tabs.py`) |

---

## Constants worth knowing

| Symbol | Value / meaning |
|--------|-----------------|
| `IMAGES_ROOT_OPTIONS` | `Lab` / `Office` spellings of `//users-L3.tier0.lcs.local/cpva-image-2026`. |
| `CAMERAS` | internal key → CPVA folder: `PD1M1…PD4M1` → `C03-0NN-PDnM1DF-_-IMG`. The keys stay the internal names (folders, archiver channels, keys of `rois.json` and `stop_kinds.json`). |
| `CAM_LABEL` / `_cam_label(key)` | what the operator sees: `PD1M1…PD4M1` → `DA1…DA4`, everywhere on screen, in CSV contents and in export file names. PV names keep `PD<k>M1`. |
| `CAM_COLS` | column labels per camera. **PD2M1's columns are mirrored.** |
| `MIN_IMAGE_BYTES` | 64 kB — a "was the file written at all" check only. Content is judged from pixels, **never** from file size: a PNG of a dim frame compresses better, so the old per-camera size gate discarded 37.9 % of every day — the entire warm-up stretch and every blank frame written during a trip. |
| `_FULL_SCALE_16` | 65535. The archiver stretches each camera's full scale onto the 16-bit range, so this is the camera-independent absolute scale. |
| `CONFIG_PATH` / `CONFIG_VERSION` | `%APPDATA%\PulserMonitor\rois.json`, schema v3. v1 used the wrong intensity scale, v2 measured contrast against a thin ring; loading either **re-measures the reference levels** from the bundled images. Box positions are never touched. |
| `GATE_HOUR_START` / `GATE_HOUR_END` | 7 / 21 (end exclusive), Prague. |
| `HPE_CHANNEL` | `L3-SIS-KEY:HighPowerEnable`. |
| `DUMPBUS_CHANNEL` / `ENERGY_CHANNEL` | `L3-PC<k>-PC<k>:VoltageInternalDumpBus` / `HAPLS-ENER_IN_PD<k>M1_LT7_DIAG2:Energy`. PC<k> drives PD<k>M1 (`_pc_of`). |
| `FULL_POWER_V` / `LIT_POWER_V` | 88 V (full power; actual 92–106) / 70 V (the diodes fire at all; warm-up 76–83). |
| `_ENERGY_MIN_RATE` | 1 sample/s of full power: below it an array's energy counts as not archived (PD2M1 has ~0.003). |
| `BELOW_FULL_CLR` | light cyan — lit but not at full power: ramps, low power, a whole-array dip. Not judged, not a stop. |
| `EXCLUDED_CLR` | indigo — gated-out time on every graph, deliberately distinct from the solid grey of a real trip, which means the opposite thing. |
| `STATE_ON/OFF/NODATA` | 1 / 0 / −1 per pulser per frame. |
| `KIND_DROPOUT/FAULT/TRIP/DEAD` | the four kinds a dark run can be. |
| `GAP_TRIP/DEAD/RETRY/SHORT/LONG` (`GAP_KINDS`) | what an array stop was: pulser trip / dead pulser / restart attempt / short stop / long stop (`_GAP_LABEL` has the words, `_GAP_MEANING` one line each). Since 30 Oct 2026; the old names `GAP_MANUAL/UNKNOWN/TRIGGER` → `GAP_SHORT` and `GAP_BIGGER/OFF` → `GAP_LONG` are kept as aliases, and `_gap_kind()` maps old stored strings (`manual`, `diodes_off`, …). |
| `_HPE_LOOKBACK_DAYS` | `(2, 14, 45)` — staged look-back for the key's state at the window start. Most scans find a transition within 2 days; the longer stages cover a window opening during a shutdown. |
| `_POWER_MIN_SPAN_S` / `_QUICK_RUN_S` | 5 s / 60 s — full power held 5 s or more is a stretch (it separates the stops either side; operator, 18 Nov 2026); under 60 s it is a quick restart, never judged (`StretchSummary.quick`, no warning). Was 60 s, which merged the stops around a quick restart attempt into one. |
| `_LIST_CACHE` | finished hour folders already listed this session, `{folder: [(ts, Path, size)]}`, at most `_LIST_CACHE_MAX` = 240 folders. The current hour is always listed afresh. |
| `_LOOKAHEAD_DEAD_S` | 120 s — past the end a culprit is "dead" only when the frames read there cover this much running; less → "not judged after the window". |

---

## The active-time gate

Half-open `[start, end)` integer-ns spans throughout.

| Function | Role |
|----------|------|
| `_merge_spans` / `_clip_spans` / `_invert_spans` / `_intersect_spans` | span algebra |
| `_SpanSet` | a merged span list plus `total_ns`, `overlap_ns(a, b)`, containment tests |
| `daytime_spans(start, end, h0, h1)` | the working-day spans in Prague local time, DST included |
| `_cpva_samples(channel, start, end, base=None)` | one archiver query through `_http_json` (`http.client` + `ssl` with verification off, one context for all queries, `_ssl_ctx`); `base` reads a channel from the L3BT / FCT proxy archive instead (`_PROXY_ARCHIVES`, two hosts, the twin only when the first cannot be reached). HTTP ≥ 500 raises `_ArchiverRefused` |
| `high_power_spans(start, end)` | the spans where the key reads 1. Handles three measured facts: the value comes back as a one-element list; **only transitions are archived**, so the opening state is found by looking back up to `_HPE_LOOKBACK_DAYS` (sized against an observed 11.6-day gap); and the `.value` alias other channels need returns HTTP 400 here, so it is never tried |
| `active_spans(start, end, gate_hours=True, gate_high_power=True)` | the intersection, plus the notes describing which rules applied and whether the archiver answered |

Both rules are **exclusions, never detections** — see the full ReadMe for why that
distinction is the whole point. `_GateWorker` runs `active_spans` off the UI thread
once per scan, before any camera is touched; a failure downgrades to the hour rule
and sets `gate_hpe_failed`, which the Statistics tab surfaces.

---

## The full-power gate

| Function | Role |
|----------|------|
| `_cpva_samples_chunked(channel, spans, chunk_s)` | the archiver refuses a day in one query (HTTP 500), so: 1 h chunks for the dump bus, 30 min for the energy, 8 threads; a refused chunk (`_ArchiverRefused` only — never a timeout or an unreachable host) is split in two and retried (`_cpva_chunk`, two levels) |
| `_spans_where(samples, test, merge_ns, min_ns)` | runs of samples passing `test`, merged across gaps ≤ 3 s so one low ripple sample does not split a stretch |
| `_running_dev(v)` | each energy sample against the median of the 31 around it — a blink is a one- or two-sample dip |
| `_energy_low_spans` / `_energy_dips` | the low-power mode (below `low_power_frac` × the stretch median) / dips below `dip_dev` |
| `_cam_power(cam, windows, params, energy=True)` → `CamPower` | one array: `full_spans` (≥ `_POWER_MIN_SPAN_S`), `lit_spans`, `warm_spans` (lit less full, ≥ `_WARM_MIN_SPAN_S` = 30 s), `judged_spans` (full less the ramps), `has_energy`, `low_spans`, `dips`. `energy=False` reads the dump bus only. Never raises; `failed` says why |
| `full_power_info(start, end, params, active, energy_for=None)` → `PowerInfo` | the dump bus of all four arrays in parallel, the energy of `energy_for` (the widget passes the scanned arrays, all four when PD2M1 is among them — it needs the others' low power), `low_all` merged across them, `fleet` = `fleet_modes(...)`. Runs in `_PowerWorker` after the active-time gate; with `probe_first` (the key could not be read) one 10 s query first decides whether the archiver answers at all. The widget keeps finished windows' answers in `_power_cache` |
| `fleet_modes(cams, windows)` → `FleetModes` | the four arrays together, piece by piece: `MODE_RUN` (all four full), `MODE_WARM` (all four lit, one warming), `MODE_MAINT` (1–3 lit, `arrays` names them), `MODE_OFF`. Pieces under `_FLEET_MIN_SPAN_S` (converter skew) take the mode of their neighbour. None unless all four dump buses were read. The operator's rule (29 Oct 2026): the arrays never stop one at a time, so fewer than four is maintenance. Attached to every `CameraAnalysis.fleet`; shown in the Statistics summary and its "All four arrays" log |
| `plan_reading(files, cp, params, sizes=None)` | which listed frames are decoded: every frame inside `full_spans` (ramps included), none while warming or off; all of them without a gate. The guided reading (energy / file-size dips + one per 5 s) was removed 3 Dec 2026 with its settings `energy_guided`, `size_guided`, `sparse_step_s`, `size_dip_dev`, `stop_dense_s`, `full_read_every` and `_size_dips` |
| `_guided_floor_ns(ts)` | `expected_ns` for `_augment_timeline`: 5 s when the frames show the old guided pattern (0.3 s bursts + 5 s steps; library days / reports from before 3 Dec 2026), else 0 — decided from the frames, never from a setting |
| `_blink_lines(cam, names, params)` | per pulser (dark line, clearly-out line): `blink_below` / `full_below`, raised for a measured zero to half-way (dark, ≤ 0.90) / `full_share` of the way (out) — used by the states, `_stretch_scores`, `_find_culprits`, `_array_stops` |
| `_ScanEta` | the scan's "Left" time, weighed by frame size: the best frames/s (computer) and best bytes/s (network) seen so far; a camera not reached yet is expected at `min(frames/s, bytes/s ÷ its average frame size)`, the camera being read at its own rate over the last 30 s. Bytes per camera come from the listing (`_bytes_by_camera`); frames from the local cache (`_ScanSignals.cached`) cost nothing |
| `_is_on_images_share(path)`, `_export_allowed(parent, path)` | the image archive is only ever read: every export refuses a target inside it |

### Timing-change stops (17 Dec 2026)

`timing_inhibits(lo, hi)` reads `TIMING_MODE_CHANNEL` (text or enum) and returns the times it
went to Inhibit. `full_power_info` → `_attach_timing` puts them on every `CamPower`
(`timing_inhibit`, None = not read); for a range shown from the library `_library_read_job`
reads them on its thread into `head["timing_inhibit"]` and `_power_from_head` copies them on.
Both go through `timing_inhibits_kept(lo, hi)`: the switches are kept in
`<library folder>/timing_mode.json` (`{"read": spans, "inhibit": [ns]}`, override
`PULSER_MONITOR_TIMING_FILE`; none when the library is off). It asks the archive in one query
for what the file lacks in the range and in `_TIMING_KEEP_FROM` (1 Jan 2026) … now − 2 min
(back-fill), saves atomically under `_TIMING_LOCK`, and when the archive fails answers from the
file; a range never read returns None plus a note (stops then counted). `analyze_camera` calls `_drop_non_stops` after `_array_stops`
(so the restart-attempt chain is judged first): a stop with no culprit (`is_deliberate`)
starting within `_TIMING_BEFORE_S` after / `_TIMING_AFTER_S` before an Inhibit
(`_mark_timing_stops`), or one the dump bus stayed lit through (`_is_level_change`:
520 A → 200 A → 520 A), is removed from `trips` — not listed, not counted (operator,
17 Dec 2026). The `timing_change` flag, `is_uncounted`, the 9th History stop item and the
"timing change, not counted" text remain as a second guard but no longer reach a list.
Test: `testing/test_day_end_stops.py`.

### Look-ahead past the watched end

A stop still open where the watched time ends (`_watched_end`: the window end, pulled
back over gated-out time it ends in) cannot be judged from the window: a short stop and
the evening switch-off look the same until the array does or does not come back.
`needs_lookahead(cp, cut)` (the array ran, but its last full-power span ended more than
`_LOOKAHEAD_RUNNING_S` before the cut) picks the arrays; `_LookaheadWorker` runs
`read_lookahead` for them (all arrays at once, frames through `MeasureCache`, stopped per
frame by the generation counter) after the last camera is measured and before the analysis
(`_read_lookaheads_then_finish` → `_on_lookaheads` → `_finish_all_scans`). It reads the
dump bus from the cut to `replaced_min` + `LOOKAHEAD_EXTRA_MIN` (35 min by default); if full
power came back, up to `_LOOKAHEAD_MAX_FRAMES` frames over `_LOOKAHEAD_FRAMES_S` after the
ramp (`_list_frames`, `_measure_image`). `analyze_camera(lookahead=…)` scores those frames
like `feb_score` (`_lookahead_lit`) and `_array_stops` uses the result for the last stop
only: its length for short vs long, the culprit's fate (revived / dead / replaced / "not
back after the window" / "restarted after the window" when no frame could be read). The
stop is still cut at the watched end (`end_ns`), and `ArrayTrip.back_after_ns` /
`lookahead_note` say what was found; the Array stops log shows "(back 21:03, after the
window)". A stop beginning less than `trip_min_s` before the end counts only when the
look-ahead shows the array came back later than that. Without the dump bus nothing is read
and the stop is judged as before.

The widget runs: gate → `_PowerWorker` → listing (every scanned camera at once, only the hour folders that overlap its full power) → `plan_reading` per camera → measuring → look-ahead → `_AnalysisWorker` (`analyze_camera(..., power=cp, low_power=info.low_all, kind_overrides=…)` per camera, off the GUI thread; `_analysis_job` builds the arguments from the scan's snapshots `_scan_rois`, `_scan_start_dt/_scan_end_dt`, `_scan_params`) → `_on_analysis_done` shows the results. Hour folders the share would not list (`_FileScanSignals.unreadable`, `_unreadable_by_camera`) are added to that camera's excluded spans. Every signal of a scan carries its generation; a stale one is dropped. With `power`, warm-up is `power.warm_spans` (`warm_level_source = "dump bus"`); `_detect_warmup` from the images only runs as the fallback. `self._scan_params` freezes the settings at Scan so the plan and the analysis agree. No dump bus → `power=None`, `gate_power_failed=True`, every frame read, full power from the images.

---

## Measurement

| Function | Role |
|----------|------|
| `_read_tiff_max_sample(path)` / `_to_unit_scale(arr, max_val)` | put every frame on one absolute 0…1 scale (`_FULL_SCALE_16`), so two frames are comparable |
| `_load_as_float32_gray(path)` | decode to greyscale float |
| `_tile_floor_contrast(arr, x, y, w, h)` | **the core measurement.** `p75(box) − p10(window reaching 35 % beyond the box)`. The local floor cancels the pulsers' optical crosstalk — each one lights its neighbours' tiles, so apparent brightness depends on how many others are lit, and a shared dimming drops out of a difference. The window reaches well beyond the box rather than hugging it because the ROI boxes are hand-drawn and some straddle a separator; with a thin ring those measured a healthy pulser as dead. |
| `pm_measure.measure_image(path, rects)` | one frame: decoded as stored (uint16), every ROI measured on the integers, only the results scaled to 0…1 and rounded to float32 (no whole-frame float copy; percentiles by one `np.partition`, `_pct`). ~40 % less CPU than the float version, same numbers to 1e-7 |
| `pm_measure.measure_chunk(rects, tasks)` | one pool job of `_CHUNK` frames in a worker **process** — decoding is CPU-bound. The ROI boxes travel with every job, so one pool serves every camera. Inside the job the files are read ahead by `_READ_THREADS` (4) threads, each file in one read (`read_bytes`), and measured in order as they arrive: a worker used to spend ~90 of its ~120 ms per frame waiting for the share, one file at a time (19 Nov 2026). Small scans and the look-ahead call it in groups of 8 for the same read-ahead. `_measure_frame(task)` / `_pool_init(roi_rects)` remain for the testing/ scripts with their own pools |
| `pm_measure.light_workers()` | wraps pool creation and `submit()`: workers start with `pm_measure` as their main script (not `main.py`: ~0.4 s / ~28 MB instead of ~1.8 s / ~90 MB) and one BLAS thread (numpy otherwise commits ~370 MB per worker for maths threads). Frozen build: the early `freeze_support()` at the top of `main.py` does the same |
| `_MeasurePool` | the scan's worker processes, shared by its cameras; closed when the last camera is measured; `stop()` on error, Stop and window close terminates every worker at once — also those of an executor already `close()`d (kept in `_closed`: `shutdown()` forgets its own process list) — and refuses to start new ones |
| `pm_measure.MeasureCache` | frames already measured, per camera folder × ROI layout × UTC hour, in `%LOCALAPPDATA%\PulserMonitor\measure_cache\<camera>_<hash>\YYYYMMDD_HH.npz`. A re-scan of the same time reads these instead of the share; unread frames are not kept. Oldest hours dropped beyond 3 GB. `MEASURE_VERSION` invalidates it when the measurement changes |
| `_FileScanWorker` | enumerates `<share>/<year>/<month>/<day>/<hour>/<camera>/` on 12 threads, one worker per camera, all cameras at once. Folder names are UTC and unpadded; the filename carries a 19-digit Unix-ns timestamp (`_NS_19_RE`, `_parse_ts_from_path`). Almost pure network wait, so threads win ~17×. `_list_hour` → (entries, error): `FileNotFoundError` = empty hour; any other failure is retried once, then reported (`unreadable` signal) and its partial list dropped. Finished hours go to `_LIST_CACHE`. Hours are submitted one by one so Stop cancels the rest (`shutdown(cancel_futures=True)`) |
| `_ScanWorker` | drives measurement + `analyze_camera` per camera. At most `_MAX_WORKERS` = 8 processes; jobs of `_CHUNK` = 16 frames (`pm_measure.measure_chunk`), a few per worker in flight; frames found in the cache are handed on without a job. `_run_pool` survives workers that die (BrokenProcessPool) or hang (`_STALL_S` = 60 s with nothing finished): the pool is killed, the lost frames are named in the log and measured again first; a job lost `_MAX_TRIES` = 3× is split into single frames, sent one at a time so only the guilty one is blamed; a pool that breaks inside `submit()` is renewed the same way, and only a single frame lost 3× is left unread (named in the log). Results are handed on in file order. Frames that could not be read at all are counted in the log; the cache is flushed every `_CACHE_SAVE_S` = 120 s, not only at the camera's end. Added 29 Oct 2026, after a scan lost all eleven workers at 9.7 % and waited forever. Test: `testing/test_worker_crash.py` |
| `_images_root_for_year(root, year)` | each year is its own share (`cpva-image-<year>`); the year is swapped inside the **share name**, which on a UNC path is part of the anchor |

---

## The analyser

Order matters here, and every step exists because doing it later produced a wrong
answer.

| Function | Role |
|----------|------|
| `_pattern_correlation(contrast_matrix, ref_contrast)` | per-frame correlation of the ROI contrast pattern against the reference's. **Scale-free**, which is the point: a diodes-off frame is not dark (camera gain lifts sensor noise to a mid-grey brighter than three quarters of a running frame) and its array level is almost warm-up's — what it lacks is *structure*. Measured: noise −0.22…−0.08, warm-up 0.891, running 0.897. |
| — | Frames below `pattern_min` are **removed from the series**, not kept as dark samples: the archiver writes them on a separate, much faster schedule (a 0.30 s noise stream alongside the real 5 s acquisition), and kept as samples they produced 1896 "trips" in one morning. The gap they leave is what marks the outage. |
| `_augment_timeline(..., expected_ns)` | inserts synthetic markers for time gaps and for the stretches dropped at either **end** of the window, and returns the per-frame excluded flags and the cadence. A gap is judged against the larger of the median spacing and `expected_ns` (`_guided_floor_ns`: the old guided reading's 5 s step) — or a day of mostly dense bursts turned every planned 5 s step into "no data" |
| `_detect_nodata(frame_means, synth, nodata_frac, frame_excluded)` | whole-frame darkness → no-data |
| `_pick_signal_and_ref(...)` | choose contrast (preferred) or plain mean per ROI, with the matching reference value |
| `_learn_baselines(...)` | each pulser's own alive level, optionally blended with the reference level (`use_reference` — needed to flag a pulser dark for the **entire** window, which has no learnt level of its own) |
| `_detect_warmup(...)` | the whole array at its second, much lower level (0.27–0.35 of normal, repeatable to better than a percent). **Must run before classification**: while warming, every pulser is below the OFF threshold and all forty would read as dropped out. Correcting each score by the warm ratio (~0.28, i.e. ×3.6) makes a genuinely dead pulser look alive — which is how a day's two real deaths were once dated to a mid-morning trip. Warm-up contributes minutes and nothing else. |
| `_debounce_states(raw, debounce)` | off by default (1), so single-frame flickers survive |
| `_stretch_ids(...)` | stretch index per frame: one stretch per dump-bus `full_spans` span (bounds = the span; frames inside its judged part get the index, so a quick restart is a stretch with none), else runs of judged frames broken by warm-up, gated-out time or a gap longer than `trip_min_s` |
| `_stretch_scores(...)` | **the score the states are decided on.** Per stretch: reference = each pulser's median over the first `ref_len_s`; score = contrast / reference / the frame's array level. A pulser whose reference is below `dead_rel` of the February prediction (*dark from start*) keeps the February score (`feb_score`). Frames whose level falls `array_level_min` below the rolling level around it, or with `array_down_n` pulsers dark, are `frame_change` — not judged. Since 10 Dec 2026 a stretch is scored in **segments** (`_score_segment`): a new segment and reference start where the picture moved for `resettle_s` (120 s) in a row. A segment whose dark-from-start set swaps against the last trusted segment (dead ones lit AND lit ones dark, 3+ in all, `_segment_mismatch`) is not judged unless it lasts `mismatch_max_min` (60 min); inside it any lasting change of the dark set starts the next segment. Found on DA2 31.07.2026: diode test, array dark at full voltage 15:25–16:09 → E2/B2/C3/B4 "dead", A5/B7 "lit"; info per stretch `mismatch` = [(from, to)] |
| `_native_cadence_ns(...)` | the camera's own spacing (10th percentile of the gaps) — 0.3 s on the stream even when most frames read are 5 s apart; decides the culprit time |
| `_find_culprits(..., cadence_ns, min_frames, bypass_frames)` | the pulsers that took the array down at a stop (operator, 18 Nov 2026): lit earlier in the stretch, then dark right up to it for `culprit_min_frames` (3) to `culprit_bypass_frames` ("Bypass", 7) CAMERA frames (time / `_native_cadence_ns`), never one dark since the stretch began. An earlier dark burst separated by a relight of at most `min_frames` frames belongs to the same culprit (`first` = its first dark frame; `_array_stops` forces the relit frames OFF so it is one event). Looks at every scored frame, the unjudged ramp before the voltage falls included. "Right up to it": the last valid frame at most `_CULPRIT_REACH_S` (12 s, or 2 cadences) before the stop — the images fall ~6 s before the archived dump-bus voltage, so the old 1 s reach (until 21 Dec 2026) never found a culprit |
| `_array_stops(..., kind_overrides)` | **every array stop** → `ArrayTrip` with its GAP_* kind, culprits and their fates (revived / dead / replaced / not restarted / "not judged after the window", read forward from the states), plus `frame_trip` / `frame_off` / `frame_restart`, `hints` for the culprit's dark run and `forced` states for its ramp frames. Stops come from the stretch bounds; a stop into gated-out time keeps only its watched part. `pending_dead` carries the last culprit forward: a stop with no culprit of its own while that pulser was never properly lit in the stretch before is a `GAP_RETRY` (`retry_for` names it). `kind_overrides` [(start_ns, kind)] puts the operator's kinds on as each stop is classified, so `hints` / restarts / `pending_dead` follow the corrected kind (short / long by hand = nobody blamed) |
| `ArrayTrip.set_kind` / `kind_auto` / `edited` | the operator's correction of a stop's kind; `_save_stop_kind` / `_load_stop_kinds` keep it in `STOP_KINDS_PATH`; `_stop_kind_overrides(cam)` hands them to `analyze_camera(kind_overrides=…)` on every scan and on the re-count after a change (`_on_stop_kinds_changed` → `_AnalysisWorker` → `_on_reanalysed`). `_apply_stop_kinds` (relabel only) remains for tests |
| `_compute_pulser_stats(..., cadence_ns, pre)` | dark runs → `DropoutEvent`s with their forward-looking verdicts (plus `min_score` and `partial`), then the `PulserStats` summary. A culprit's run takes its kind from `hints` (trip / dead). A death carries across a break (`dead_open` / `ep_carry`): a dark run opened before the pulser lit again extends the open DEAD event. Dropout vs fault by CAMERA frames (`cadence_ns`). Walks runs of equal state, not frames (same results, 3× faster on 40 × 110 000 frames); what is the same for all forty pulsers (`_stats_pre`: break mask, intervals, array-up and restart running sums) is computed once per camera |
| `_ref_level_minutes(...)` | **level vs reference** (17 Dec 2026): per minute and pulser, signal / all-lit reference over the frame's median of that ratio among the lit pulsers, averaged over judged, non-change frames in which the pulser was lit (score ≥ its blink line). Worked in pieces of 65 536 frames. Stored as `CameraAnalysis.ref_level_t` / `ref_level` (minutes × pulsers float32). Exists because `_stretch_scores` judges against each segment's own start, so a pulser weak from the start of a run reads 1.0 (PC3D5 17.12.2026 07:57–09:57 at 0.906). "Lit" = above its out line (`_weak_floor`), so a weaker stretch is in the level and a blink is not |
| `_change_lines(cam, names, params)` | The dark lines as before 17 Dec 2026 (`blink_below` capped at 0.80, raised by the zeros): used by `_stretch_scores` / `_score_segment` (`change_lines=`) to tell "the whole array moved" and for the mismatch count, so a neighbour's blink at the 0.95 line does not make its frame unjudged |
| `_weak_floor(dark_line, params, n)` | Per pulser, the line under which it is OUT, not weaker: half-way to its measured zero, else `full_below` |
| `_day_levels(t, v)`, `_ref_level_by_day`, `_baselines(day_lv, prev, names)` | Day level = median lit minute level; baseline per day = max of the `_REF_LVL_PREV_DAYS` (7) earlier days with data within `_REF_LVL_BACK_DAYS` (21) — the scan's own days and `ref_prev`; none = 1.0 |
| `_below_baseline(...)` | Sparse frames × pulsers under `weak_below` × baseline (lit, judged frames only) |
| `_weak_runs(score, judged, floor, blink_lines, below_base, times, cadence, min_frames)` | Runs longer than `min_frames` (= `culprit_bypass_frames`, 7) camera frames, above the floor and under the dark line or the baseline, bridging `_WEAK_BRIDGE_FRAMES` (1) frame back above; {r: [(i0, i1, lowest, "baseline"/"run start")]}. `analyze_camera` relabels those frames OFF→ON, keeps `weak_runs` {r: [(t0, t1, lowest, why)]} and passes `weak_lit` (extended over the unjudged ramp frames) to `_array_stops` → `_find_culprits`, which does not count them dark |
| `_ref_prev_lookup(cam, first_day, rois)` | Set as `_REF_PREV_SOURCE[0]` by `main()` and `pm_night`; {day: {pulser: level}} for the 7 days with data before the window: library first (`_library_day_level`: period reference, `_pick_signal_and_ref`, full-power frames, lit ≥ 0.80 of the frame median), cached in `%LOCALAPPDATA%\PulserMonitor\ref_level_days.json` keyed by `_ref_days_key` (crc32 of the reference periods); else History (`_history_day_level`). Skipped headless. `analyze_camera` uses it only when given `cam=` |
| `_ref_level_by_day` / `_ref_level_prev` / `_weak_spans` / `_ref_level_summary` | day levels of a result; the median of the last `_REF_LVL_PREV_DAYS` (5) day levels before a day (result days + `a.ref_level_prev` from History, attached by `_attach_ref_level_prev` at the end of `_apply_out_levels`); **weak spans** = runs of lit minutes below `params.weak_below` (0.92) or below previous × (1 − `weak_drop`) lasting ≥ `weak_min_min` (10 min), unlit minutes skipped. Worked out on screen from `a.params` (memoised), so the sidebar's "Weaker below" / "Weaker than previous days by" re-judge without a scan (`_on_weak_changed` → `_apply_weak_lines`; History CSV reads `_WEAK_BELOW_NOW`). Shown: Map strip orange `_STRIP_WEAK` under dead red, map caption + tooltip, `_draw_ref_level` in the detail timeline, All Data columns (`_ALLDATA_C_WEAK`), Statistics `_weak_tile`, Pulsers lit "Weaker" view, History days CSV `weaker_pulsers`. History segments save `ref_level` per pulser |
| `_summarise_stretches(...)` | `StretchSummary` per stretch (blinks full/partial, per pulser, dark from start, low power inside, unexplained energy dips) |
| `analyze_camera(...)` | the whole pipeline → `CameraAnalysis`. With `power`: ramps (`frame_ramp`), low power (`frame_low`) and voltage-overrules-warm-up; the ramps are scored (`score_sid`) but not judged. States: dark when score < `blink_below`, no hysteresis |
| `_attribute_trips(trips, stats, state_matrix, ...)` | per outage, which pulsers lit before it came back after it (`recovered`) and which did not (`died`), per up-period |

### Why a verdict is written backwards

Neither of the two interesting decisions can be made when a dark run *starts*:
whether it took the array down is known only when the stop comes, and whether the
pulser is recoverable only after the operator has stopped trying (several recoveries
are routinely fired back to back). So `_array_stops` and `_compute_pulser_stats` look
forward and write `kind` onto an event that began earlier.

For a pulser that did NOT take the array down, `KIND_DEAD` has two routes, and
`dead_confirm_min` is only half of one of them. `restarts >= dead_restarts` (default 3 since 2026-12-03; was 2): it
stayed dark through that many array restarts. Since 2026-11-23 `_array_stops` sets
`frame_restart` at the first judged frame after EVERY stop the array comes back from (short,
long, outage); `trip.restarted` — the headline "restarts" — still only for outages. And a
break (`brk`: diodes off / gate-excluded) no longer closes an open dark run: it is held
open (`ep_break_at`), continued if the pulser is still dark after the break, closed at the
lit frame otherwise — or, if no dark frame was seen after the break, dated to the break
(`ended_by = "back after stop"`). Before, a pulser dark for three weeks became 21 open
FAULTs, one per stretch. `PulserStats.dead_since_ns` is the CURRENT (last) death,
`death_ns` the first, `dead_spans` every one, `dead_before_window` = dark from the first
judged frame. `testing/test_dead_across_stops.py` pins it. The other is `not ep_lit_before and up_dark >= dead_confirm_min`, i.e. the
pulser never lit in this window at all and we have now watched the array run long
enough to say so — `ever_lit` records a sustained ON stretch (longer than
`dropout_frames`, the same bar a genuine recovery has to clear), and its value is
captured into `ep_lit_before` when the dark run opens. The minutes deliberately do
NOT stand alone: a pulser that ran, went dark and sat there while nobody restarted
the array is a `KIND_FAULT` for as long as that lasts, because the array merely being
up demonstrates nothing about a pulser nobody asked to come back. The operator's own
definition, 2026-09-14; `test_pulser.py` Test 6b pins all three outcomes.

The fault/trip line is **whether the pulser was the culprit of a stop**, not whether
an outage overlaps the dark run somewhere. The older reading counted a pulser merely
sitting dark through somebody else's outage as having caused one, and reported 47 of
them on a day with about eight.

### Wall-clock, not frames

`trip_min_s`, `outage_max_min` (the "Short stop up to" box; `manual_max_min` is gone since
30 Oct 2026), `replaced_min`, `dead_confirm_min` are in seconds/minutes on purpose. The
pulser's dark-run limits (`dropout_frames`, `culprit_min_frames`, `culprit_bypass_frames`)
are in CAMERA frames — converted from time over `_native_cadence_ns` — which is the same
thing in other units, and never frames read. A frame-counted threshold changes meaning by 16× between
the 5 s archive cadence and the 3.3 Hz stream: at 0.30 s/frame a 1.2 s stumble read
as an array trip (17 of them, and 17 restarts, in one day) and the one-second
power-down ramp read as eleven pulsers dying at 17:07.

### The shared denominator

`frame_judge` — array present, at full power (by the dump bus when there is one), not
warming, not below full power (`frame_below_full`: ramps, low power, a whole-array dip),
not tripped, not switched off, not gated out — is the single uptime denominator for all
forty pulsers. They are
switched on as a whole, so they must share it: the old per-pulser frame ratio gave
100 % both to a pulser that ran 7.5 h and to one that ran 5.75 h, because each got
its own denominator. `observed_total_ns` subtracts only the excluded time **inside**
the frame span, or a night beyond the last frame would zero out a result that plainly
described two hours of running.

---

## ROI editing and grid detection

`ROIEditorDialog` + `_ImageCanvas`: draw, move, resize boxes over the bundled
all-alive reference; `Load latest from share` fetches a current frame
(`_RefImageWorker`, `_find_latest_cam_folder`, `_find_ref_image`).

Reference levels are written **only** by `Capture reference`, which asks whether
the loaded image is the all-alive or the warm-up reference. The editor used to
re-measure them from whatever was on screen when OK was pressed, which quietly
replaced the all-alive reference with a live frame, dead pulsers included. Boxes
moved during the session are re-measured on OK, but only against a genuine reference.

`_detect_grid_rois(arr, cam_key)` (with `_smooth1d`, `_detrend`, `_axis_edges`,
`_box_blur2d`, `_cell_centers`, `_neighbor_clamps`, `_cell_bbox`, `_consensus_spans`,
`_sane_span`) is behind **Auto-create grid**, which discards every box and asks first
— the stored boxes are hand-tuned per camera and cannot be reproduced automatically.
See the `project-pulser-monitor-detection` note: the hand-tuned ROI maps must never
be regenerated.

---

## UI

```
PulserMonitorWidget
├── left panel   collapsible sections (collapsible.py, state saved), Expand / Collapse all:
│                Time window (Time window + Detailed time window) · Cameras (table: DA1–DA4
│                × Scan / View) · ROIs (DA<n>, 2×2) · Detection (Calibrate) · Analysed time ·
│                Stops · Advanced (folded) · Map (Heatmap, Export map, Export events) ·
│                Scan / Stop / progress (always visible) · Export · Log
├── _PvWindowDialog   non-modal, one per session: dump bus / energy / any PV, drag picks
└── QTabWidget
    ├── Pulser Map     _MapTab      grid (Status / Blinks / …) + per-pulser events + score
    ├── Statistics     _DaStack of _StatsTab, one page per array: tiles (_StatTiles),
    │                               time-use bars, stops by kind, blinks per pulser / over
    │                               time per N shots, how long a blink lasted (frames),
    │                               and four logs: Stretches at full power,
    │                               Pulser events, Array stops, All four arrays
    ├── Rates & trends _DaStack of _RatesTab, one page per array: blink rates per N shots
    │                               at full power, by hour of day, pulser × day, depth
    │                               of blinks, ranking with shots between blinks and trend
    ├── History        _HistoryTab  every saved day added up (_HistoryStore / _HistModel);
    │                               "Arrays:" DA1–DA4 toggles (_arrays) filter the segments
    ├── All Data       _AllDataTab  one sortable row per pulser, per camera or all
    └── Run Graph      _DaStack of _RunGraphTab, one page per array: 3D tower or 2D rows
```

All Data columns (9 Dec 2026): besides counts, dark time and uptime — Full-power time
(`array_up_ns`), Lit time (`on_time_ns`), Dead time (dark while dead, inside judged time;
Dark time = blinks + dead), Shots, Blinks per N shots, Shots between blinks, Typical drop,
Level vs dead (from the `_RateModel` ranking row; N follows `_shots_n()`), Blinks 0.2 Hz /
3.3 Hz (split by the rate spans; "—" when unknown). Columns size to content with a
horizontal scroll; numbers sort numerically; the CSV carries the same columns.

Pulser tests left out (10 Dec 2026): on 1 Dec (DA1–DA3) and 3 Dec 2026 (DA4) the pulsers
were switched off one by one for the reference photos. The exact periods are a fixed list,
`_PULSER_TEST_PERIODS` (array, from, to in Prague winter time; 30 s before the first pulser
went dark to 30 s after the last one lit again, read off the library frames with
`testing/probe_pulser_tests.py`) → `_LEFT_OUT_SPANS`, `_left_out_spans(cam, lo, hi)`.
Not read: `_listing_spans` (used by `_enumerate_next_camera`) takes them out of the time
whose frames are listed for that array. Not judged: `_analysis_job` adds them to the
array's `excluded` (also for library days and reports that still hold those frames) and
passes them as `tests_out`; `_analyse_leaving_tests(job)` records them on
`CameraAnalysis.tests_out` with the gate note "Left out: pulser test …", and
`_log_tests_out` names them in the log. No automatic finding, no sidebar control: a new
test = a new row in the list. Days already in History keep the test until shown again
from the library.

Rates & trends (23 Nov 2026, the operator: how often per hour / per day, how deep):
- the denominator is ALWAYS the judged full-power time — category 0 of `_time_pieces`
  (the piece-cutting `_time_use` adds up), so a rate and the "where the time went" bar
  never disagree. `_op_time` keeps those pieces (`_OpTime`, `in_bins`);
- `_RateModel(items, multi)` holds the window, per-array full-power seconds per Prague
  day (`_local_day_edges`) and per hour (`_hour_edges`), the shots (below), and every
  blink (`_BlinkRec`, drop % from `_drop_pct`, rate from `_shot_table`).
  On All, each array's count is divided by its own shots and the rates are summed;
- `binned_rate(recs, edges, sh_bins)`, `by_clock_hour`, `trend` (last third of operating
  days — ≥ `_RATE_MIN_OP_S` of full power — vs first, ▲ ≥ 2×, ▼ ≤ ½, needs ≥ 3 days and ≥ 5
  blinks), `ranking(flt)` (`rate`, `shots`, `mtbs` = shots between blinks, `rr_rate`; also
  feeds `_write_rates_csv`);
- the filter is class-wide (`_RatesTab._flt_i`), so every array's page follows;
  `refresh_if_stale` redraws a page shown again (state includes `_shots_n()`);
- the pulser picker grid is shared with Statistics: `_draw_pulser_picker`;
- `_rate_tile([(analysis, shots)], _in)` adds "blinks per N shots" to the Statistics tiles.

Round of 27 Nov 2026 (the operator: per-hour rates do not compare between 0.2 and 3.3 Hz;
the gap histogram was not what was wanted; full vs partial needs each pulser's own "off";
the map did not say when a pulser was dead):
- **Shots** (section SHOTS, beside REPETITION RATE) — `_RR_HZ` {rate: Hz}; one module-wide
  N (`_SHOTS_N`, `_shots_n()`, `_load_shots_n` at widget start, `_save_shots_n` →
  `%APPDATA%\PulserMonitor\stats_prefs.json`, never when `_headless()`); the box is
  `_shots_row(owner, on_change)` on Statistics, Rates & trends and History, kept in step by
  `_SHOTS_BOXES` / `_shots_changed` (pages not shown redraw via `refresh_if_stale`).
  `_shot_table(items)` = the SysRate spans or, unread, the camera rhythm (`_cadence_rr`) over
  the window. `_Shots(op, table, rr)` = per-rate `_OpTime` parts × Hz: `in_bins`, `total`,
  `without(dead spans)` (via `_span_gaps`); `_dead_spans_of(st, end)`. `_RateModel` has
  `shots` / `shots_all` / `sh_day` / `sh_hour`, `total_shots`, `pulser_shots(cam, name, rr)`
  (alive shots). `_rate_per_shots(n, shots)` (NaN under `_RATE_MIN_SHOTS` = 200);
  `_per_shots()` / `_per_shots_short()` / `_fmt_int` for text.
- **History v2** — each segment also has `shots`; `_seg_shots(seg, rr)` (per-rate seconds ×
  Hz, else the saved `shots`); `_HistModel.sh_day`, `sh_total`, `ranking` rate per N shots
  over the shots of the days it was not dead. `_draw_daily`: every calendar day from the
  first saved to the last, a grey band where no array ran ≥ 15 min (checked: 12.–13.08. and
  07.09. had 0.1 V on the dump bus all day), the y axis below 0 so a 0-blink day is seen,
  legend in one row above the plot.
- **How long a blink lasted** replaces the gap histogram — `DropoutEvent.last_dark_ns` /
  `prev_ns` (set in `_compute_pulser_stats._close`; `prev_ns` only when that frame was ON),
  `_blink_len_recs(a, stretches, only, keep, table)` → (frames, s per frame, exact, name,
  rate) for dropouts and faults (trips excluded), exact when both neighbours are within
  `_LEN_SURE_FACTOR` shot periods; `_draw_blink_len` (bars 1…Bypass + "longer", one series
  per rate, not-exact as white bars), `_blink_len_hover`, `_fmt_secs`. The energy / file-size
  dip window already reads every frame around a blink, so `plan_reading` is unchanged. (Since 3 Dec 2026 every frame is read anyway.)
- **Own full / partial line** — `AnalysisParams.full_share` (0.70, sidebar `_full_share_sb`
  "Full blink at (% way to off)"); `_pulser_out_levels(cam, a)` (since 3 Dec 2026: the
  measured zero `_off_zero(cam, name, dead touching neighbours)` from `off_levels.json`;
  without it, as since 30 Nov: the pulser's OWN lowest reading in this result — lowest
  blink `min_score` or its dead-run reading), `_full_line(lvl, params)` =
  1 − share·(1 − lvl), else `full_below`; `_apply_out_levels(cam, a)` re-labels every blink, `partial_blinks`, the
  stretches' counts, and keeps `a.full_lines`. Called in `_on_analysis_done`,
  `_on_thresholds_recounted`, `_on_reanalysed`, `_apply_report` and
  `_resort_full_partial` (the box, debounced). `_draw_depth` draws every blink on the level
  scale (`_level_open`, 100 % normal, 0 % dead) with the picked / typical own lines.
- **Measured off levels** (3 Dec 2026) — `off_levels.json` (`OFF_LEVELS_FILE`, beside the
  exe / `_MEIPASS` / source, `_off_levels_path`, cached `_off_levels`; listed in
  `build_config.json`). Per camera `off` (zero of each pulser alone off), `w` (touching
  neighbour D out takes w[D][X] off X), `energy_drop_pct`. Additive model: lit(X|S) = 1 − Σw,
  zero(X|S) = off − Σw. `_off_w_matrix` → `analyze_camera(cam=…)` → `_stretch_scores(w_mat,
  dark_line)`: scores divided by lit(X|S)/lit(X|S at stretch start) (S = pulsers below
  `full_below` now or dark from start); dark-from-start line per pulser = min(0.85, (1+zero)/2)
  instead of `dead_rel`. `_apply_out_levels` also sets `ev.partly_out` on a dead run whose
  median reading (`_dead_dark_scores`) is at or above its full line → kind text
  "dead (partly out)". `_HistModel` uses the same zeros. Map hover: "Out it reads",
  "Off alone: array energy". Statistics info line names the basis.
- **Map cells** — `_dead_whole_window(st, a)` (the only red cell: the old rule, or dead and
  lit at full power under min(15 min, 2 % of the full-power time) — `_lit_full_and_total`
  via `_judged_ns`), `_dead_runs`, `_dead_cell_text(st, a, compact)` ("† dd.mm. HH:MM –
  dd.mm. HH:MM", "† start – …", "… – still dead"; compact on the All page: "† d.m.–d.m.",
  "(2×)", "" when dead the whole window), `_dead_label` in dd.mm.; Status draws black ink
  on a white label, the count as "N blinks" (All page: "N"), fitted to the cell by
  `_fit_cell_texts` (again on `resize_event`), the trip x small in the corner (legend entry
  only when one is drawn), and
  `_draw_map_strip` (from `_map_strip_base(a)`: `_STRIP_PX` px, lit where judged frames,
  red over `_dead_spans_of`) on a white margin; `_MapTab._analysis_for(cam)`. No hatching on
  the map or the 3D tower floor. The tooltip lists every dead span with times.

Graph round of 30 Nov 2026 (the operator: strip only where it says something, rates on the
map, readable blink lengths, the time categories on a time axis, an aligned and complete
day-by-day map, no week map, a category filter on the Run Graph):
- **View switches** — `_VIEW_PREFS` / `_view_pref(key, default)` / `_set_view_pref` in
  `%APPDATA%\PulserMonitor\view_prefs.json` (`_load_view_prefs` before the tabs are built;
  never read or written headless). Keys: `use_timeline`, `blink_len_log_v2` (default on since
  3 Dec 2026; the old `blink_len_log` is ignored), `heat_per_shots`, `heat_sort`, `heat_all`,
  `run_hidden`, `rates_bin` (0 day / 1 week / 2 month — `_bin_pick()` / `_set_bin_pick`).
- **Map** — `_draw_map_strip` only for `st.is_dead`; the strip legend only when one was
  drawn. `_MapTab` has `_rr_toggle` (`_on_rr`, `_rr_keep`, re-synced in `showEvent`);
  with one rate `_draw_map` wraps each stat in `_RateView(st, keep)` (counts recounted from
  the kept blink events, `dark_time_ns` 0 without one, everything else delegated);
  `_update_summary` passes `keep` to `_headline` / `_all_headline`.
- **Colours** — `NODATA_CLR` near-white + `NODATA_HATCH` / `NODATA_EDGE` (hatched wherever
  a patch is drawn, `_use_patch_kw`), `DIODES_OFF_CLR` (long stop) dark `#263238`,
  `OUT_OF_OP_CLR` `#EFEBE9`. `_USE_MEANING` holds each category's words (timeline hover,
  "Time" log tooltips).
- **Where the time went, timeline** — `_time_use_spans(a, lo, hi)` (the `_time_pieces`
  pieces merged by `_cat_runs`, gated-out time split into pause / out / not analysed as in
  `_time_use`), `_fleet_use_spans`, `_rate_use_spans` → rows of (label, s, e, fill, ink);
  `_draw_use_timeline` (`broken_barh` per category, `_DayTickLocator` / `_DayTickFormatter`:
  both window ends as "dd.mm. / HH:MM", midnights thinned to fit, `_day_lines`),
  `_use_timeline_hover`. The rate rows (`_rate_use`, `_rate_use_spans`, `_rate_strip`) take
  `lit = _lit_spans(items, lo, hi)` — the dump-bus lit time, else the stretches — so a rate
  counts only while the diodes ran ("diodes off" otherwise).
  Switches ON their graphs: `_StatsTab._use_box` (Totals | Timeline) and `_log_chk` are
  children of the canvas, placed by `_place_overlays()` on every `draw_event` from the
  axes' pixel box (`_use_ax` above-left, `_len_ax` inside top-right).
- **Rates & trends layout** — a horizontal `QSplitter`: left = the day-by-day map (two rows
  of switches + `_hscroll`, margins `_HEAT_LEFT_PX` / `_HEAT_RIGHT_PX`), right = the bar,
  the 2×2 figure (rate over time + pulser grid; clock hour + depth) and the ranking.
- **History stops by rate** — each `stop_list` entry's 7th item is `_stop_rr(table, t)`;
  `_HistModel` keeps only the picked rate's stops (`_seg_stop_rr`: own rate, else the day's
  only rate; unknown → `stops_no_rr`). "Dead pulsers per day" removed (30 Nov 2026).
- **Blink length** — `_draw_blink_len(..., log=)`: ticks are the frame count, the seconds
  are one `annotate` line per rate under them in `_RR_CLR`; `log` = log y with plain
  number labels. Switch `_StatsTab._log_chk`.
- **Rates day-by-day map** — its own `_hfig` / `_hcanvas` / `_hhover` in `_hscroll`
  (`QScrollArea`, vertical only). `_redraw_heat` → `_draw_heat` (pcolormesh on
  `_ns_to_num(edges)`, every bin, xlim = `_ov_xlim` of `_draw_over_time`), rows from
  `_heat_order` (blinked, + all with `_h_all_chk`; sort Blinks / Name / Trend),
  `_HEAT_ROW_PX` per row; `_place_heat` sets the axes and the colour-bar axes in pixels
  from `_heat_x_frac()` (the over-time axes' left / right mapped through `mapTo`), so each
  day sits under its bar. Redrawn on resize (`_heat_timer`). Cell text: count or per N
  shots (`_hv_btns`), only when a column is ≥ 16 px. `_h_max` = colour max (0 = auto).
  The upper figure is one row: over time, by hour, depth, picker.
- **History** — `_draw_weeks` removed; `_HistoryTab._draw` draws `_draw_daily` alone.
- **Run Graph filter** — `_RG_CLRS` (code 9 = hidden, white), `_RG_FILTERABLE`,
  `_rg_hidden()` (default `_RG_HIDE_DEFAULT` = nothing hidden, pref key `run_hidden_v2`),
  `_rg_paint` (remaps hidden codes, pcolormesh, hatches no-data runs with `broken_barh`),
  `_rg_state_handles` (legend). Used by `_draw_states` and `_draw_overview`; the "Show:"
  row `_filter_bar` / `_filter_chks` (hidden with the tower); `refresh_if_stale` re-syncs it.

Round of 24 Nov 2026 (the operator: smooth hovers, 0.2 / 3.3 Hz apart, what the results rest
on, a lasting history, what "went out" is):
- **Hover readouts** — `_FigHover(canvas)`: `add(ax, find)` per graph; `find(event)` →
  (key, text, band) or None. `draw_event` keeps the clean figure (`copy_from_bbox`); a mouse
  move restores it and paints only the band (`Rectangle`, added with `add_artist` so an
  autoscaled axis never re-scales) and the text box (figure text, pixel coordinates), then
  `blit`s — ~7 ms instead of a full redraw (~1 s). `reset()` after every `fig.clf()`.
  Finders: `_StatsTab._use_hover/_stop_hover/_time_hover`, `_blink_len_hover` (the bars
  with the pulsers in them, from `_draw_blink_len`'s return; was `_gap_hover` until 27 Nov),
  `_picker_hover`; the Rates and History tabs define theirs inline. The old
  `_on_stats_motion` (`draw_idle` per move) is gone.
- **Repetition rate** — `SYSRATE_CHANNEL`, `rep_rate_spans(start, end)` → ({'0.2 Hz': spans,
  '3.3 Hz': spans}, note), look-back like the high-power key (only changes are archived).
  The widget reads it on a plain thread at Scan (`_start_rate_fetch` → `_RateFetchSignals`
  → `_on_rates_ready`), and for an imported report without it; `_attach_rates` puts it on
  every `CameraAnalysis.rate_spans` (kept through re-counts), `_refresh_rate_pages` redraws
  if it came after the pages. The pick is module-wide `_RR_PICK` (`_rr_pick()`, switch
  `_rr_toggle`); `_rr_spans_for`, `_SpanTest`, `_OpTime.restrict` (pieces cut in proportion,
  `lens` = piece length), `_judged_ns`. Statistics filters blinks / stops / events / lengths
  by time (`keep` into `_headline`, `_all_headline`, `_blink_len_recs`) and takes the hours from
  `_judged_ns`; `_RateModel(items, multi, rr, base_op)` keeps the unrestricted pieces
  (`base_op`, cached by the tab) and `op_rr` per rate; `ranking` adds `rr_rate` and
  `med_level`. `_rate_use` (the "rep. rate" bar), `_rate_strip` (band on time graphs).
- **Dead-pulser level** — `_dead_dark_scores(a)` (median score of each dead pulser while
  dead and judged, from `score_matrix`), `_pulser_out_map` (each pulser's own level from
  `full_lines`; none borrowed). `_level_pct` / `_level_open`: a blink's level, 100 % = the
  pulser's normal level, 0 % = its own lowest reading in the period (`_LEVEL_MIN` = 0) —
  the scale of the depth graph, the Map tab's `Level` column and `Level vs dead` (Rates,
  History). `_HistModel.pout` does the same over the days shown and re-sorts the saved
  full / partial labels with the saved `full_share`.
- **Map tab event table** — `_EV_COLS`, filter row (`Kind`, `Drop ≥`, `Duration ≥`,
  `_ev_kind_ok`), header sorting; rows carry their event index (`_row_event`), `_view()`
  is the shown order that ◀ ▶, the slider and the images follow. The map side sits in a
  `QScrollArea` with a natural width (`_fit_left_natural`), so moving the boundary scrolls.
- **History** — `_HistoryStore` (`_HISTORY`): `save_result(cam, a, counts)` one segment per
  Prague day × array, `_put` replaces overlapping segments unless one already saved is
  longer, `load()` cached by file mtimes. `_HistModel(segs, rr)` adds up;
  `_HistoryTab` (refreshed on `QTabWidget.currentChanged` → `_on_tab_shown`),
  `_write_history_csv`. The widget saves through `_maybe_save_history` after the analysis,
  after the rate arrives, after a re-count (`force`) and after Import report.
- **Scan summary** — `_scan_counts` (listed / read in `_on_files_listed`, measured in
  `_on_finished`), `_build_scan_summary` → `_scan_summary`, `_show_scan_summary` (the
  sidebar's "Last scan" `_summary_lbl`, and `_StatsTab._scan_info` per array for the line
  under the tiles). Saved in the report header (`scan_summary`, `scan_counts`). Scan and
  Stop share one row.

Statistics as pictures (30 Oct 2026, the operator: nobody read the text lines):
- `_headline(a, span)` → the tiles and dead badges, shown by `_StatTiles` on Statistics
  and above the Pulser Map (`_MapTab._update_summary`); `_StatTiles.text()` is for tests;
- `_time_use(a, lo, hi)` cuts the time at every frame and at both ends of every stop and
  warm-up: warm-up beats a stop, a stop beats the frame before it (a stop usually has no
  frames), gated-out time comes off every piece (`_covered_before_vec`). `_fleet_use`
  does the four arrays from `FleetModes`. Both drawn by `_draw_use_bars`;
- `_draw_stop_bars` (kinds that happened only), `_draw_blink_len` (since 27 Nov 2026, in
  place of the gap histogram and its Linear / log switch);
- a row picked in Stretches at full power sets `_StatsTab._span`; `_redraw` and
  `_fill_faults` filter by it; `_fill_stretches` keeps the row picked across a refill;
  `_warnings` is the only text left (gate / full power failed).

Pulser Map event rows (2 Nov 2026):
- `_MapTab._draw_timeline` draws the strip (score, events as one `vlines` per colour, the
  selected event as `_sel_line`) only when a pulser is picked; `_set_event` just moves
  `_sel_line` and calls `draw_idle`. Frame x comes from `_MapTab._frame_x` (vectorised
  `_ns_to_num`, once per analysis) — the old per-frame conversion on every row click was
  what made clicking slow;
- 9 Dec 2026: the picked event is marked by a group of artists (orange `#E65100` band from
  the event's start to its recovery, at least 3 px wide, a ▼ above the axes and a label with
  its time) that `_set_event` moves (`draw_idle`, no full redraw). The **Zoom to event** /
  **Whole period** toggle by the strip shows ±`_EV_ZOOM_S` around the event (re-centred on
  each new pick while on); the time axis re-ticks itself;
- the map's left side is `_left_stack`: page 0 the map, page 1 `_EvidencePanel`. A row
  click (`cellClicked`), ◀ ▶ or the slider show page 1; Close, a new pulser or new data show
  the map again. `update_data(..., samples=)` hands over the analysed samples, whose
  `SamplePoint.path` gives each frame's image;
- `_EvidencePanel._frames_for` picks Before (last image with the pulser ON before the
  start), Dark (lowest score inside the event), After (first image from the recovery on,
  lit if possible) and the bundled `allgood` reference. `_crop_rect` = the pulser's 3×3
  neighbourhood from `_grid_layout_for` (or the whole image); one grey scale for all four
  from the Before crop. `_PixView` paints the image scaled and the box in screen pixels,
  plus the tile's title right above the image and its time/score caption right below it
  (no gap, like Image Tools; a caption too wide is shrunk, not cut). A tile with no image
  gets a grey area of its neighbours' size (`_empty_aspect`) so the row lines up. Test:
  `testing/test_evidence_labels.py`. Captions may have several lines (`\n`); every tile
  reserves the row's most lines (`_cap_lines_min`). `_frames_for` adds lines relative to
  the moment the pulser went out: "5.1s before it went out", "19.9s after it went out",
  "back 2m 45s after it went out" + "last dark image … earlier / just before" (how far
  the return moment can be trusted). The header adds "dark in N images read".
  Images are decoded on a 2-thread `ThreadPoolExecutor`, sent back through
  `_EvidenceSignals` parented to the panel, cached (`_EVID_CACHE_N`); `_wanted` (this row
  and the rows either side) lets a pool thread skip a stale request. `_fit_columns` puts
  the four in a row or two by two, whichever shows them bigger.

Run Graph 2D rows: blinks are circles (hollow = partial), a replaced pulser a hollow
diamond, no marker for a death (the row is red), white `hlines` between rows.

Run Graph tower (`_RunGraphTab._draw_tower`): floor cells from `_grid_layout_for`,
coloured like the map's Status; blinks as `scatter` markers (picker → `_on_pick` names
them in `_hint`); deaths as thick red lines; stops / warm-up / gated spans as
`Poly3DCollection` bands on the two back walls. The view (`_RunGraphTab._view`, 3d / 2d)
is class-wide; the 2D cursor handlers do nothing while the tower is shown. `_frame_x`
uses the vectorised `_ns_to_num`.

One page per array (`_DaStack`): `PulserMonitorWidget._tab_stats` / `_tab_run` are
properties returning the shown page. `_render_all_tabs` → `_show_da_pages` draws a page
only if it is not `is_fresh`; `_finish_all_scans` clears the stacks and `_queue_prebuild`
draws the other arrays' pages one per `QTimer` turn (`_prebuild_next`). A new page is
given its size while hidden by `_settle_hidden`, so its graphs are drawn once, at the
size they are seen at. `refresh_if_stale` redraws a page whose class-wide view setting
changed on another array's page. A changed stop kind `invalidate`s that array's Run
Graph page.

Helpers: `_WeekendDelegate` / `_NoScrollCalendar` / `_NoScrollComboBox` /
`_TimeWindowDialog` (house calendar style, wheel does not change a control the mouse
merely hovers), `_shade_excluded` (the indigo hatch, shared by every plot),
`_decimate_states`, `_grid_layout_for`, `_NumericTableItem` (numeric sort in the
table), `_make_mpl_toolbar` (builds the matplotlib toolbar so its icons are **not**
tinted — under the dark palette a tinted toolbar goes invisible; see
`project-mpl-toolbar-icons`).

Cameras are listed all at once and measured one after another; **Stop** uses a generation
counter (every signal of a scan is checked against it) and `_MeasurePool.stop()`, so a
cancelled scan is dropped and its workers end at once. `cancel_scan` does nothing while no
scan runs (`_scanning`), so the last results stay. The status bar's "Stop Scan" mirrors
`_btn_stop`'s enabled state (`attach_status_stop`). Closing the window (`_MainWindow.closing`
→ `PulserMonitorWidget.shutdown`) stops the scan, the PV dialog's and the event images'
thread pools and waits up to 2 s for the Qt pool; `main()` then ends the process with
`os._exit` so nothing keeps the exe alive in the background.

Exports: `_run_export` writes CSVs on `_ExportWorker` (buttons greyed meanwhile); PNGs come
from each array's own pages (`_fill_da_page`), the map is drawn per array and put back.

Sidebar details (30 Oct 2026):
- the number settings are built by `_num_row` (name left, box right, unit in the name,
  box sized by `_fit_spin_width`) and split into **Stops** (Short stop up to, Outage from,
  Culprit dark from, Bypass — kept min ≤ Bypass by their `valueChanged` — Replaced if back
  after, Dropout up to — the ones that decide array stops) and **Advanced** (Gap factor, No-data level, Dead after, Never lit dead
  after, Warm-up level, Debounce — still read, rarely worth touching);
- the two time buttons are painted by `_sync_time_buttons` with `_PICK_TODO_QSS` (red) /
  `_PICK_PART_QSS` (yellow) / `_PICK_DONE_QSS` (green): nothing picked → both red; the
  time window set (`_tw_picked`) → green + yellow; picks on the PV graph too → both green;
- the shown camera is still `_result_cam_combo`, now hidden: the View ticks
  (`_view_checks`, an exclusive `QButtonGroup`, built in `_build_camera_table`) set it and
  `_sync_view_checks` follows it, so every caller of the old combo works unchanged;
- the Pulser Map's `_metric_combo`, `btn_export_map` and `btn_export_events` belong to
  `_MapTab` but are placed in the sidebar's Map section; the tabs are created before the
  sidebar for that reason. The small graph under the events table uses constrained layout
  and draws no ticks while empty, so its labels never hang below it.

The Array stops log's Kind column is a `_NoScrollComboBox` per row (`_kind_combo`), made
only for the rows in view plus `_COMBO_AHEAD` (40) below (`_ensure_kind_combos`, run again
on scroll / range change) — 9 Dec 2026: thousands of combos made at once froze the window
for tens of seconds after a year from the library; a
change goes through `ArrayTrip.set_kind`, is saved, refills the tab on the next event-loop
turn (the combo is deleted by the refill) and emits `stop_kinds_changed`, on which
`PulserMonitorWidget._on_stop_kinds_changed` refreshes the map, Run Graph and All Data
(the signal is connected per page in `_new_stats_page`).

### Review of 19 Nov 2026: time axes, time categories, All, playback

- **Time axes**: `_time_axis(ax)` installs `_TimeLocator` + `_TimeFormatter` (built on
  `_time_ticks` / `_time_labels`): horizontal labels, 10–20 ticks on round local times
  chosen from the axis' pixel width at draw time (zoom/resize re-tick by themselves), the
  date under each day's first tick, or the first and last inside one day. Never call
  `get_ticklabels()` inside the locator — it asks the locator again (endless recursion).
  `_day_lines` draws the midnights.
- **Whole-window voltage**: `_cam_power(…, whole=)` reads the dump bus over the WHOLE scan
  window into `CamPower.lit_all / full_all / warm_all` (`whole_read`); the gate's spans are
  cut out of the same samples, so the gating is unchanged. `fleet_modes(…, whole=True)`
  then covers nights too.
- **Time categories**: `_power_classes(a, lo, hi)` → full / below full / pause (no voltage
  inside the working hours) / out of operation (no voltage outside them). `_time_use` and
  `_fleet_use` re-label "no data" and gated-out time with them; every row adds up to
  `hi − lo`. Run Graph: `_states_on_time_grid` lays the per-frame image on equal TIME
  columns (worst frame per column, step-hold, nothing past the array's last frame) and
  paints the classes by exact time.
- **All**: key `ALL_KEY`, a fifth View box and combo item when ≥ 2 arrays were scanned.
  `_StatsTab.update_all`, `_MapTab.update_all` (one `_draw_one_map` per array, shared
  scale; a click switches the right-hand side to that array via `_set_context`),
  `_AllDataTab.set_current_camera(ALL_KEY)`, `_RunGraphTab.update_all` (switch Overview |
  DA…; `_draw_overview`). Names on the All page: map cells just `A7` (`_MapTab._map_name`,
  the array is the map's title); lists `_all_pulser_name` → `DA<k> <pulser>` (2026-11-23,
  replaced `PC<k><pulser>`). Statistics "Time" log = `_StatsTab._fill_time_table`, the
  exact lengths behind `_draw_use_bars`, whose legend is one entry per colour.
- **Uptime text**: `_uptime_text` — never "100%" for a pulser with dark time.
- **Playback**: left-drag on the Run Graph (`SpanSelector(button=1)`, a click = press and
  release within `_PVW_DRAG_PX`) emits `play_requested`; `_open_playback` opens
  `_PlaybackWindow` (non-modal, shown without activating): lists the share with
  `_list_frames(progress=, cancelled=)` — a progress bar "hour k of N", then "k of the next
  12 ready" while reading ahead; buttons enabled once listed; closing stops the listing —
  thins with `_plan_playback`, stops at `_event_stops`, moves `set_play_time` on the graph,
  writes a GIF on a pool thread. While the left button is held `_RunGraphTab._on_motion`
  skips the cursor redraw (a full redraw per mouse move threw away the SpanSelector's blit
  background: the jerky drag, 21 Dec 2026). Tests: `testing/test_review_19nov.py`,
  `C:\Dev\scripts\Pulser Monitor\testing\test_21dec_fixes.py`; pictures:
  `testing/render_review.py <bench day folder>`.

### Windows picked on the PV graph

`_PvWindowDialog` (kept in `_pvw_dlg`, opened with `open()`, never `exec()`):
- reading — `_load_pv_series` on a 2-thread pool, each channel an hour per query
  (`_PVW_CHUNK_S`, 4 at a time through `_cpva_chunk`) and thinned to min/max per 5 s
  (`_minmax_bins`) as it arrives; results come back on one `_PvwSignals` parented to the
  dialog (no QRunnable — see the program notes on signals objects). A generation counter
  drops what was read for an older window;
- search — `_fetch_channel_names` (CPVA + L3BT + FCT, asked afresh on every opening; a
  proxy-only name is read from its proxy) and `_search_channels` / `_rank_pv_match`, a
  copy of `cpva_client`'s house rule;
- graph — one row for the voltages, one for the energies, one per added PV; picks are
  numbered `axvspan`s; mouse handling in `_on_press` / `_on_motion` / `_on_release`
  (left = pick, right = zoom, a press-release under `_PVW_DRAG_PX` px is a click), and
  `_zoom` is the stack right-click walks back out along.

The picks land in `PulserMonitorWidget._picked_spans`. `_start_scan` / `_on_gate_ready`
pass them through `_limit_to_picks`: active = picks ∩ gate (picks alone with no gate),
excluded = the rest of the window — so everything downstream (`full_power_info`, the
listing, `analyze_camera(excluded=…)`) needs nothing new. `_open_tw` clears them when the
outer window changes.

### Exports

`_write_alldata_csv`, `_write_events_csv` (every event, ms times, `blink`, `partial`,
`lowest_score`), `_write_stretches_csv`, `_write_trips_csv` (with `kind_by_program` and
`changed_by_user`), `_write_warmup_csv`,
`_write_gate_csv`, `_write_rates_csv` (one row per pulser that blinked: shots,
blinks_per_<N>_shots, shots_between_blinks, drops, trend — from the Statistics and Rates & trends
exports and "Export all"). Times in tables and CSVs go through `_fmt_ms` / `_fmt_ms_in` (no date
when the result lies in one day) and durations under a minute through `_fmt_dur_short`. `Export all (folder)` writes, per camera: the per-frame CSV
(brightness, score and state per pulser, plus the frame's own state — `excluded` for
a gated frame), the event log, the trip log with its suspected cause, the warm-up
windows, and PNGs of the map, run graph and statistics — plus one master CSV across
all cameras and `pulser_analysed_time.csv`.

`Export all` ends by writing `pulser_report.pmreport` into the folder (`_start_report_write`
with a `then`, so its message comes after the report).

### Export graphs (PDF / JPG, 3 Dec 2026)

Sidebar button `_btn_graphs` (enabled with Export report) → `_export_graphs` → non-modal-to-
others, window-modal `_GraphExportDialog`. Rows `_GX_ROWS` (row id, tab, label, columns
"cams" / "all" / "both"); a tick key is `"<row>|<cam>"` (`_gx_key`). Pictures are taken by
`PulserMonitorWidget._gx_capture(key)`: the tab's own figure saved to PNG in memory
(`_gx_fig_picture`, 300 dpi, ≤ 5000 px wide) — Statistics / Rates pages via `_fill_da_page`,
the map via `update_data` / `update_all` + `ensure_drawn` (as Export all), the tower via
`_gx_run` (switches `_RunGraphTab._view`, `view_init` to `_CAM_DEFAULT` / `_CAM_TOP` /
`_CAM_SIDE` / `_gx_turn` read at opening), the All page's Overview via `_on_multi_view`,
History via `refresh()`, table previews via `_gx_table_picture` (first `_GX_TABLE_ROWS`).
Everything changed is noted in `_gx_touch` and put back by `_gx_restore` after each batch.
Pulsers (9 Dec 2026): rows in `_GX_PULSER_ROWS` (stats, rates, rates_day, tbl_dt) can be
drawn for picked pulsers — key `"<row>|<cam>|<cam>:<name>+…"` (`_gx_key` / `_gx_parse`);
the dialog's `_ticked()` expands each ticked cell by the pulser grids (`_pbtns`), *Each on
its own* / *Together* and *Also the whole array of the ticked column*. Since 9 Dec 2026 the
picks decide the array, not the column: *Together* → their array's page, or the All page
(key `<row>|ALL|…`) when the picks come from several arrays (summed); *Each* → each pick on
its own array's page; the whole-array option adds the ticked column's array. A pick is a `(cam, name)` tuple (a tab's click)
or a frozenset of them (export) — `_pick_set` / `_pick_one` / `_pick_names`; `_RateModel.
select/cams`, `_draw_pulser_picker`, `_blink_len_recs(only=set)` and the Statistics filters
take both. Capture sets `_StatsTab._gap_pick` (`_gx_stats_pick`) or `_RatesTab._pick` +
`_heat_only` (Pulser × day: only those rows; `_gx_rates_pick`), restored by `_gx_restore`.
The graph's name goes into its picture as a title above the figure (`_gx_fig_picture(fig,
title)`); the sheet carries nothing else (no header, page number or caption).
Sheets: `_gx_sheets(pics, per_sheet, landscape)` — cells from `_gx_pack`: every split of
the pictures into groups (`_gx_partitions`), groups side by side as stacks or one above
another as rows, scored by Σ area^¼, biggest first, centred; margins `_GX_MARGIN_IN`, gaps
`_GX_GAP_IN`. Preview: `_paper` paints the page with its edge on a grey ground.
`_gx_write` → `PdfPages` (title only in the PDF properties) / JPEG (quality 92, 600 dpi; 33
graphs at 4 per sheet ≈ 12 MB PDF). Options, ticks and pulsers in view pref
`graph_export`. Tests: `testing/test_graph_export.py`; render with fonts:
`testing/render_graph_export_dialog.py`.

9 Dec 2026 additions:
- **Key options** — `_gx_key(row, cam, pick=None, rr=0, arrs=None)` appends `|rr=N`
  (rep. rate, rows in `_GX_RR_ROWS`) and `|arr=PD1M1+PD3M1` (History arrays); `_gx_parse`
  still returns `(row, cam, pick)`, `_gx_opts(key)` the rest. `_gx_capture` sets the module's
  `_RR_PICK` (touch `rr`; the Statistics / Rates pages refreshed via `refresh_if_stale`, the
  map marked stale) and `_HistoryTab._arrays` (touch `hist_arrays`); `_gx_restore` puts
  both back. Dialog row "Rep. rate:" (Both / 0.2 Hz / 3.3 Hz, pref `rr`).
- **History per array** — the History row is available in every column; several DA columns
  + *Together* → one `history|ALL|arr=…`, *Each* → one key per array.
- **The export list** — "Add to the export" puts the current `_ticked()` keys into
  `_entries` (each `{keys, label, new_page}`), shown in "In the export" (`_blist`, columns
  New page / Graphs) under the preview with ↑ ↓ Remove "Clear list" Save Close. Preview and
  Save use `_export_keys()`: the list when it has entries, otherwise the ticks. `_breaks()`
  gives the picture indices where a New page entry starts; `_gx_chunks(n, per, breaks)` /
  `_gx_sheets(…, breaks)` / `_gx_write(…, breaks)` start a new sheet there. Pref `basket`.
- **Graphs per sheet** — 1 2 3 4 6 + "Other" with a number box (`_per_sb`, 1–`_GX_PER_MAX`
  = 16; pref `per_sheet`). Above 6 pictures `_gx_runs` tries only contiguous splits (2^(n−1))
  instead of every partition.

### Report files (Export report / Import report, 23 Nov 2026)

One `.pmreport` = a gzip stream of consecutive pickles: the header (`_report_header`: window,
picks, `_scan_params`, `_power_info`, active / excluded spans, gate notes, unreadable hours,
look-aheads, the log, the array shown) then one `(cam_key, samples, rois, analysis)` per
array. `_write_report` packs every part with `pickle.dumps` first (step 1/2), then
compresses and writes in 1 MB pieces (step 2/2) so the bar moves by the exact amount, to a
`.part` file moved into place at the end. `_read_report` reads each part with its OWN
`_ReportUnpickler` (a shared one carries its memo into the next part and breaks it),
progress from the compressed bytes read (`_CountingFile`), then `_fill_missing_fields`
gives fields added since the report was saved their defaults. `_ReportUnpickler` only
allows this module's own classes (`main` and `__main__` both map here — exe vs tests),
`pm_measure`, numpy, pathlib, datetime, zoneinfo, collections and a few builtins;
`getattr` only through `_report_getattr` (public class attributes and `ZoneInfo._unpickle`).
Both run on a plain thread (`_run_report_thread`, `_ReportSignals`). The widget:
`_export_report` / `_start_report_write` / `_on_report_written`, `_import_report` →
`_on_report_read` → `_apply_report` (state, window, Scan ticks, `_show_params` — after
`_scan_params`, so the blink lines re-count nothing) → `_present_results` (shared with
`_on_analysis_done`). A non-report picked in Import: the folder's `*.pmreport`, else
`_import_export_folder` (an old Export-all folder: window, arrays and gate rules from
`pulser_analysed_time.csv` and the `pulser_DA<k>.csv` names; the tabs cannot be rebuilt).
`_set_report_busy` / `_on_report_progress` / `_update_report_stats` drive the bar, the step
line and Started / Elapsed / Data / Speed / Left (`_report_vals` IS `_time_vals`, the one
time table under the top progress bar since 3 Dec 2026; `_report_box` IS `_time_box`).
Show from library hands the clock on: `_on_library_read` → `_time_table_continue(t0,
"analysing")` → `_on_analysis_done` → "drawing the tabs" → `_prebuild_next` stops it after
the last page (`_time_step`). History's refresh feeds `_draw_step`. Last folder in
`%APPDATA%\PulserMonitor\report_dir.txt`. Test: `testing/test_report.py`.

**Reports by month (1 Dec 2026).** `_report_months(lo, hi)` = the Prague calendar months a
window touches, clipped; `_month_parts(header, cams)` = which frames fall in each (window
widened to every frame, months without a frame dropped, `full` = the whole month held, 60 s
slack for a 23:59:59 end). `_month_report` makes one month a report of its own: the
month's frames, the analysis made anew with `analyze_camera` from the header (the report's
`params`, excluded + unreadable spans, its `CamPower`, `low_all`, `window_ns`=(month),
look-ahead only for the last month, `_stop_kind_overrides`), rate table clipped,
`_apply_out_levels`; scan summary / counts dropped (Import rebuilds them). `_split_job`
writes `Pulser report 2026-10 DA1 ….pmreport` (a partial month: `2026-10-07 to 2026-10-31`)
per month on the report thread. Widget: `_export_report` asks `_ask_month_files` when the
window covers several months (one file per month → folder → `_start_split`);
**Split report by month** (`_split_report` → `_read_report` → `_on_split_read` →
`_start_split`, original kept, what is shown unchanged); `_start_split` asks once before
replacing files of the same names. Import with several `.pmreport` picked →
`_import_joined` → `_multi_import_job` (each read and put into the library via
`_report_library_payload`, shared with `_maybe_save_library`) → `_on_joined_read`
(window = earliest start .. latest end, arrays = union, sidebar = first report's settings
after `_scan_params`) → `_show_from_library`, so a stop across the 1st is one event. The
library switched off → only the first file is opened (`_import_one`).

That last file is what keeps the bundle readable months later: every other export is
*per observed time*, and a trip log with two entries looks identical whether the
window was watched throughout or two thirds of it was excluded. It records the
window, the observed and excluded totals, which rules applied, and every excluded
span.

---

## Dependencies

```
PySide6                     UI
numpy                       all the measurement and analysis maths
Pillow                      frame decoding
matplotlib (QtAgg)          the four tabs' plots
http.client, ssl, urllib    the archiver query for the high-power key
zoneinfo                    Prague time
concurrent.futures          ProcessPool for measuring, ThreadPool for listing
```

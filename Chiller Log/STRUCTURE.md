# Chiller Log — STRUCTURE

> Verified against source: 2026-12-21 · `cpt.py` 3538 L

Single-file tkinter app. Long-term (multi-year) trend log of the six chillers,
built from the CPVA archiver and kept in a plain CSV next to the program.

Not live, not an alarm: three samples per chiller per day. Live values and alerting
are Diagnostic's job; short-window raw samples are CSS Logger's.

User-facing documentation: `ReadMe_Chiller Log.txt` (short, the Launcher's **ReadMe**
button) and `ReadMe_Chiller Log_Full.txt` (detailed, the Launcher's **Details** button).
Shared infrastructure — paths, the build/deploy chain, where settings live:
`../INFRASTRUCTURE.md`.

## Files

| File | Description |
|------|-------------|
| `cpt.py` | The whole program. Run with `python cpt.py`. Class is still called `CPVAExplorerApp` and the module docstring still says "Chiller Explorer" — the window title is `Chiller Log`. |
| `chiller_archive.csv` | **The log.** One row per recorded moment. The file that matters. |
| `historical_chiller_data.xlsx` | Pre-program history from 2018-11-01. Read **only** when the CSV does not exist. |
| `cpva_explorer_config.json` | Remembered display range + HTTP timeout. Not present in the repo copy. |
| `allowed_pvs.json` | 0 bytes, never read. Leftover. |
| `icon.ico` | Window / taskbar icon via `set_app_icon`. |

No `build_config.json` — this program is not set up for a Dev Tools build. The
Launcher's `SCRIPTS` set contains `"Chiller log"`, which normalises to match, so it
would appear under **Scripts** once an exe exists.

---

## Constants

| Symbol | Value / meaning |
|--------|-----------------|
| `CPVA_BASE_URL` | `https://10.78.0.57:8443/api/1.0/cpva`, `+ /samples`. |
| `CPVA_HTTP_TIMEOUT` | 10 s, overridable from the config file. |
| `CHUNK_SIZE_NS` | 1 hour. The default chunk, and the only safe one for the fast channels. |
| `SLOW_CHUNK_SIZE_NS` | 7 days, for low-rate channels — see **Chunk size** below. |
| `MAX_PARALLEL_REQUESTS` | 8. Measured ceiling: the archiver peaks near 160 req/s at 6–8 concurrent requests and gets *slower* above that, so raising this does not help. |
| `_SESSION` | one `requests.Session` with `verify = False` and an `HTTPAdapter` sized to `MAX_PARALLEL_REQUESTS` — the default `pool_maxsize` of 10 made loaded requests drop and re-handshake connections. `_SSL_CONTEXT` is the `urllib` equivalent, left over from before the session existed. |
| `ARCHIVE_COLUMNS` | `datetime, source, ch1_flow…ch6_flow, ch1_temp…ch6_temp`. |
| `ARCHIVE_DT_FORMAT`, `parse_archive_datetime` | Written as `%Y-%m-%d %H:%M:%S`; **read** also in Excel's `%m/%d/%Y %H:%M`. The share's CSV was once saved from Excel, which rewrote every row then present (all history up to 24.9.2026, 683 rows); read strictly as ISO those rows were silently dropped and "All" began in 2026. |
| `GRAPH_VARS`, `GRAPH_BOTH` | Variable box → (CSV column key, Y label); `"Both"` = both on two Y axes. |
| `CHILLER_COLORS` | One colour per chiller number (flow solid, temp dashed in Both). |
| `_time_ticks`, `_time_labels`, `_TimeLocator`, `_TimeFormatter`, `_time_axis` | The house time axis, copied from SPFE Values / Pulser Monitor: Prague time, horizontal, a tick every 2.5–5 % of the axis by measured label width, date under each day's first tick, `dd.mm.` (+ year) for day/month steps. Month steps include 0.5 = the 1st and 16th. Re-evaluated at every draw, so zoom/resize need nothing. Replaces `AutoDateLocator` + `ConciseDateFormatter`, which ran in **UTC** under an axis titled "Time (Prague)". |
| `ALLOWED_PVS` | Generated: `L3-UTIL-CHL03-00n:{Flow_GPM,Temp,PumpON}` for n = 1…6. |
| `GRAPH_GROUPS` | `Flow_GPM` and `Temp`, six PVs each. |
| `CHILLER_NAMES` | 1–4 Diode Array Chiller 1–4, 5 Helium Chiller, 6 Utility Chiller. |
| `TZ_PRAGUE` | Everything user-visible is Prague time; everything on the wire is UTC nanoseconds. |
| `DEFAULT_CONFIG` | `time_from`, `time_to`, `http_timeout`. The Graph tab adds `y_axis` (per variable `{auto, min, max}`) and `show_points`; saved only when `cpva_explorer_config.json` exists or can be written. |

**`save_config` returns early when the file does not exist.** It never creates it,
so on an installation without `cpva_explorer_config.json` the display range is
silently not persisted. Deliberate or not, it is the observed behaviour; an empty
`{}` file switches persistence on.

---

## The sampling rule — `_fetch_scheduled_average_with_pump_samples`

The single most important function in the file, and the reason the log looks the
way it does.

```
DAY_TIMES        = 09:00, 13:30, 18:00   (Prague)
MINUTE_NS        = the averaging window after each of those times
CHECK_BEFORE_NS  = 10 minutes
```

For every day in the requested window, for each of the three times:

1. Skip if the moment is outside the requested window.
2. `pump_is_on_at(t - 10 min) and pump_is_on_at(t)` — **both**, or the sample is
   discarded. A pump switched on five minutes ago has not settled; that reading
   would be a meaningless spike in a multi-year trend.
3. Fetch that one minute of samples, keep the numeric ones, store the mean.

`pump_is_on_at` binary-searches (`bisect_right`) the sorted `PumpON` sample list
and takes the last value at or before the timestamp — a step function, not an
interpolation.

The day-walk runs first and only collects the timestamps that pass the gate; the
one-minute fetches for those are then issued together through a
`ThreadPoolExecutor` (`ex.map`, so the result stays in time order). They used to
go out one at a time, which was ~83 ms of pure waiting each.

Consequence for the docs: **gaps in the log mean the pump was off (or had just come
on)**, not that the fetch failed. The graph is drawn `steps-post` for the same
reason.

---

## Fetching

| Function | Description |
|----------|-------------|
| `_http_get_json(url, timeout)` | `requests` + `orjson`. |
| `cpva_fetch_samples(channel, start_ns, end_ns, timeout)` | One window, one channel. |
| `_chunk_is_night(start, end)` | True when the whole chunk lies in 22:00–06:00 Prague. Such chunks are **never requested** — nothing is recorded then. Two guards: a chunk reaching within 60 s of now is never treated as night, so a late-evening update still catches up; and a window longer than 8 h is never night, because the test compares only the two end hours and a midnight-to-midnight week would otherwise look like night and be skipped entirely. |
| `cpva_fetch_samples_chunked(...)` | Split into `chunk_ns` chunks (default `CHUNK_SIZE_NS`), drop the night ones, fetch up to `max_workers` in a `ThreadPoolExecutor`, reassemble **in chunk order** from `results_map`. A chunk that raises is halved and retried down to `CHUNK_SIZE_NS`, so an unexpectedly busy channel degrades instead of failing. |
| `cpva_decode_value(sample)` | Number, string, single-element list → scalar; a short all-ASCII int list is decoded as text; anything else returned as-is. |
| `cpva_fetch_channels()` | Returns `sorted(ALLOWED_PVS)` — no discovery call, the channel set is fixed. |

### Chunk size

The ≤ 1 h rule is about **how many samples come back, not the span**. Measured
against the archiver:

| Channel | Rate | Result |
|---------|------|--------|
| `Flow_GPM`, `Temp` | ~5000 samples/h | 1 h → 4990 samples ✓ · 6 h → 29 812 ✓ · 24 h → **HTTP 500** |
| `PumpON` | ~1.5 transitions/h | a single 30-day window returns **exactly** the same transitions as 720 consecutive hourly ones |

So `PumpON` is fetched at `SLOW_CHUNK_SIZE_NS`, and the fast channels stay at
`CHUNK_SIZE_NS`. Hourly `PumpON` chunks were the single largest cost in an
update: they re-fetched the same boundary values ~16× a day per chiller (1486
samples over 30 days, of which **46** were distinct).

Do not reach for the `count` query parameter to shrink the fast channels. It
works — but it decimates the samples the one-minute mean is computed from, so
the numbers written to the log would no longer match the ones already there.

---

## Archive I/O

| Method | Description |
|--------|-------------|
| `_ensure_archive_exists()` | CSV missing → build it from the XLSX, `source = historical_xlsx`. Silent no-op when the XLSX is missing too (a log line only). |
| `_load_history_xlsx(path)` | openpyxl; header row lower-cased and de-spaced; `date`/`datum`; comma decimals tolerated; sorted by time. |
| `_load_archive_rows()` | Whole CSV → list of dicts, `datetime` parsed (both forms) and stamped Prague; one row per moment (the last written wins), sorted. |
| `_get_last_archive_datetime()` | max of those — the resume point. |
| `_refresh_archive_view()` | Re-read the CSV, filter to `_dt_from … _dt_to`, de-duplicate per moment, sort (the steps need time order — the file is not), normalise the `datetime` cell to ISO for the table, then `_archive_rows_to_graph_data` + `_populate_archive_table`, and re-plot if the Graph tab is showing. |
| `_archive_rows_to_graph_data(rows)` | CSV columns → `_samples_by_pv` / `_table_rows` keyed by real PV names (`…:Flow_GPM`, `…:Temp`; both sets in Both). |
| `_set_display_range_preset(preset)` | `all` / `1y` / `6m` / `1m` / `1w`, measured **back from the newest row in the log**, not from `now()`. Saves the range to the config and refreshes. |

### `_update_archive_from_cpva` / `_update_archive_worker_impl`

Resume point → now; empty log starts at 2026-01-01. Per chiller: fetch `PumpON`
from **24 h before** the start (so the −10 min test can be answered for the first
scheduled time in the window), then flow and temp through the sampling rule.
Rows are keyed by timestamp in `rows_by_ts`, existing `datetime` cells are read
out of the CSV (normalised to ISO, so an Excel-form row counts) and skipped, and the remainder is **appended** — never rewritten, so
a second press is a no-op. Finishes by switching the display to `1Y`.

Runs on a daemon thread; all UI updates go back through `root.after`.

---

## UI

```
tk.Tk  "Chiller Log"  (zoomed, min 1200×750)
└── ttk.Notebook
    ├── Graph          _build_graph_tab
    ├── Data Archive   _build_table_tab
    └── Log            _build_log_tab
    status label at the bottom (Ready / loaded / updating / failed)
```

### Graph tab controls

Row 1 (period): `📅 Display Range` · `All` `1Y` `6M` `1M` `1W` · From/To labels ·
`🔄 Update archive` · `💾 Save graph` · `↩ Back` · info label (right).
Row 2 (look): `Variable` (`Flow_GPM` / `Temp` / `Both`) · `CH1…CH6` · `Grid` ·
`Legend` · `Points` · `Font __ pt` · `Y: [Flow|Temp] [x] Auto  Min __  Max __`
(the Flow/Temp box only in Both). Two rows because one did not fit 1280 px
(the 1920 px screen at 150 %).

| Method | Description |
|--------|-------------|
| `_plot_graph()` | Full draw from `_samples_by_pv`. One axis, or `twinx()` in Both (Temp right, dashed). Colour from the **chiller number**. Above `MAX_GRAPH_POINTS` (30 000) a series is decimated. `steps-post`; markers when Points is on. Sets `_home_xlim` (data range + 2 %), then `_apply_y_limits`. Legend (handles of both axes) on the top axes. Selectors sit on `axes[-1]` — the top axes gets the mouse events. |
| per-plot state | `_graph_axes`, `_graph_axis_modes` (variable per axis), and per PV `_graph_pvs`, `_graph_lines`, `_graph_raw(_np)`, `_graph_pv_axis`. |
| `_make_y_group`, `_sync_y_group`, `_show_y_values` | The Y row. `_y_cfg[mode] = {auto, min, max}` per variable, saved in config `y_axis`. Auto on → the boxes show the current limits in grey; typed values are black. |
| `_on_y_auto`, `_on_y_entry` | Untick Auto = freeze the shown limits; Enter in a box = manual with those values (empty = that end automatic). |
| `_fit_y(ax)`, `_apply_y_limits()` | Fit = data of that axis inside the current X range **plus the sample just before the left edge** (its step is on screen), 5 % pad. Applied after every plot and zoom. |
| `_on_zoom_select` | Right-button `SpanSelector` → X zoom; history stack of `(xlim, [ylim per axis])`. |
| `_on_graph_scroll` | Wheel: ×0.8 / ×1.25 around the pointer, out never past `_home_xlim`, closest 10 min. Wheel turns within 0.8 s share one history entry. |
| `_on_graph_press` → `_reset_zoom` | Left double-click: `_home_xlim`, history cleared, stats span cleared. |
| `_zoom_back` | Pops the history. |
| `_on_span_select` | Left-button span → stats per plotted PV (a zero-width click is ignored, so a double-click does not overwrite the hint). |
| `_on_graph_mouse_move` / `_process_mouse_move` | Blitted crosshair: one vertical line, per axis a horizontal line and the value at the spine, the time under the axis. |
| `_on_points_toggled`, `_on_graph_mode_changed` | Save/redraw; mode change re-plots, then rebinds the Y row. |
| `_apply_font_size`, `_save_graph`, `_clean_graph`, `_clear_graph` | |
| `_StatsShim` | Keeps the old `lbl_graph_stats.config(text=…, fg=…)` call working while the stats area is really a frame of per-PV coloured labels. |

### Data Archive tab

`ttk.Treeview` over `ARCHIVE_COLUMNS`. `_on_tree_motion` (hover full value),
`_on_tree_right_click` (copy cell / copy row / delete row), `_on_tree_double_click`
(open a path-looking value), `_export_csv` + `_ask_export_pvs`.
**`_delete_selected_row` is effectively dead in this view.** It matches the clicked
row by comparing `values[0]` against `ns_to_local_str(ts_ns)`, which appends
`.mmm`; `_populate_archive_table` fills that column straight from the CSV, i.e.
`%Y-%m-%d %H:%M:%S` with no milliseconds. The strings never compare equal, so
`delete_index` stays `None` and the method returns silently. It also only ever
touched `_table_rows` in memory — the CSV was never rewritten. Either fix the
comparison and add a CSV write, or drop the menu entry; as it stands it promises
something it does not do.

### Time-window dialog

`_open_time_window_dialog` builds two tabs — absolute (two hand-drawn calendars
with hour/minute/second spinners, `Set now`) and relative ("last N hours / days") —
and resolves whichever tab is active through `_resolve_time_window`.
`DatePickerDialog` is the smaller standalone picker used by `_pick_date`.

---

## Dependencies

```
tkinter               UI
requests + orjson     archiver HTTP, fast JSON
matplotlib            the graph (imported lazily by _try_import_matplotlib)
openpyxl              only for the historical XLSX import
csv, zoneinfo         the log file, Prague time
```

`_try_import_matplotlib()` is lazy on purpose: without it the tab shows a red
"matplotlib not installed" message instead of the program failing to start.

---

## Tests (`testing/`)

Run from the program folder: `python -m pytest testing -q -p no:cacheprovider`.

| File | Covers |
|------|--------|
| `conftest.py` | One withdrawn Tk root per session (a second `tk.Tk()` in one process fails at random). |
| `test_wheel_guard.py` | Wheel over a closed combobox/spinbox does not change it. |
| `test_graph_axes.py` | Excel-form dates read and de-duplicated; Prague tick labels with dates; year view dated; 1W; Y Auto/Min/Max per variable; wheel zoom, Back, clamp, double-click reset; auto-Y counts the held sample; Points; Both mode. Uses a synthetic archive in a temp folder, never the real CSV. |

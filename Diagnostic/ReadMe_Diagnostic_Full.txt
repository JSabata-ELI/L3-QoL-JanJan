Diagnostic — Detailed information
Created by Jan Moucka, ELI Laser

Bugs / suggestions: jan.moucka@eli-laser.eu
Verified against source: 2026-10-15
  (main.py 450 lines, monitor_tab.py 10621, okbase_menu.py 3090,
   bot_commands.py 1241, alerting.py 1117, edge_cdp.py 992,
   chart_history.py 890, remote_launcher.py 808, cpva_api.py 770,
   shared_pvs.py 364, okbase_capture.py 250, notify_provision.py 238,
   memstats.py 187, operation_history_logic.py 128,
   secrets_util.py 70; 21216 lines in all)
  Program folder: 5.4 MB in 226 files (without testing/, build output and caches)
-----------------------------------------------------------------
Short version: ReadMe_Diagnostic.txt  ("ReadMe" button)
Code map:      STRUCTURE.md
-----------------------------------------------------------------

PySide6 GUI for live monitoring and alerting on L3 beamline PVs. It reads values
from the CPVA archive, shows them in a table and a graph, compares them against
limits and sends alerts to Teams / Email / Webex.

---

## Quick Overview

| Tab | What it does |
|-----|--------------|
| **PV Monitor** | Live PV table + graph, thresholds, "not updating" check, alerting to Teams / Email / Webex, and a two-way Webex bot |
| **Log** | The PV Monitor's run log (the same widget, shown as its own tab) |

The PV Monitor is the whole program in practice. The repository-building tabs
(Builder / Browser / Suspicious / Diagnostix / Filter Plot) that earlier versions
had were removed on 2026-06-29 together with `builder_logic.py`,
`rampdiag_logic.py`, `detect_suspicious_logic.py` and `pulser_monitor_tab.py`.
What replaced them:

- CPVA fetching and the ramping repository → the **CSS Logger** program
- the pulser image check → the **Pulser Monitor** program

`DataRepository\`, `RampingRepository\`, `builder_config.json` and
`builder_state.json` are leftovers from that era. Nothing in this folder reads
them any more.

The History tab (waveplate drift analysis on `MasterOperations.parquet`) was
removed on 2026-10-07: nothing had produced its input file since 2026-06-29, so
it could only report the file missing.

---

## Files

| File | What it is |
|------|-----------|
| `main.py` | Entry point and window. Builds the tabs, shows a splash, and records that it is running (`run_status.json` in `%APPDATA%\Diagnostic`, plus the legacy `diagnostic.lock`) so `remote_launcher.py` can tell whether the app is already up. matplotlib is imported **lazily** (`monitor_tab` inside `main()` after the splash) — on a cold file cache that import costs tens of seconds, and this way the splash paints first. |
| `monitor_tab.py` | The whole PV Monitor tab: PV table, live graph, threshold/condition editing, Settings, share publishing, alert dispatch, Webex commands. By far the largest module (~10.6 k lines) |
| `alerting.py` | The alert state machine and the notification channels — Teams (`build_messagecard`), SMTP email, and `WebexNotifier` (send + two-way command listening). Also the Qt-free sample-series check `classify_trend` (reminder pacing), and the run-status file (`run_status_path` / `read_run_status` / `write_run_status`) that lets `remote_launcher.py` see from outside whether the app is up and tracking |
| `trips.py` | The trip record: `TripRecorder` turns each poll's verdict into Warning/Alarm episodes, `TripStore` keeps them in `trips.jsonl` / `trips_open.jsonl`, plus the filters, per-PV statistics, trips per day and the CSV text. Qt-free |
| `trips_tab.py` | The **Trips** tab: filters, trip table, Per PV statistics, Trips per day chart, Export CSV |
| `testing\test_trips.py` | Offline tests for the trip record and the per-PV Repeat message interval (`python testing\test_trips.py`); `testing\shot_trips_tab.py` renders the tab and the Edit PV row |
| `system_alerts.py` | Reads `system_alerts.json` (timings and texts of the "Data connection" and "Values not refreshing" messages), re-reading it whenever it is saved, and writes it with the defaults on the first run |
| `cpva_api.py` | Thin CPVA REST client + `get_app_dir()` used to resolve every path |
| `shared_pvs.py` | PV list + shared settings on the scratch share (see below) |
| `secrets_util.py` | Windows DPAPI encrypt/decrypt for stored credentials; `resolve_secret()` also understands `${ENV:NAME}` |
| `notify_provision.py` | Bakes / reads `notify_provision.dat`, the channel settings shipped inside the build |
| `bot_commands.py` | Grammar of the chat commands — `,` between items, `;` before options, and the time/Y-range parsers. Qt-free on purpose so it can be tested alone |
| `memstats.py` | Reads the Windows memory figures with `ctypes` (no extra package): this program's committed memory and working set, and the whole PC's commit charge against its limit. Feeds the status bar, the half-hourly log line and the listener's console — see "Memory on a long uptime" |
| `remote_launcher.py` | Lab Assistant (until Dec 2026 "Diagnostic Webex listener"): the always-on helper that starts the app on `/run` (see below). Built as its own program — `dist\Lab Assistant\` |
| `pulser_night.py` | Lab Assistant's nightly job: starts Pulser Monitor's `--night-scan` between 02:00 and 05:00 and posts the summary; `/pulser` commands. Qt-free |
| `testing\test_alerting.py` | Offline tests for the alerting layer (`python testing\test_alerting.py`) |
| `testing\test_monitor_frozen.py` | Offline tests for the two "this is not live" checks as the PV Monitor uses them: the "not updating" verdict (a new reading arriving is the whole question — a steady number is asserted NOT to be a fault, so the chiller false alarms cannot come back), its one-shot notification and table rendering, plus the refresh watchdog — when a stall is announced, and how `/status`, `/alarms`, the State column and a plotted chart say so instead of reporting "ok" (`python testing\test_monitor_frozen.py`) |
| `testing\test_rule_change_grace.py` | Offline tests for the hold that follows a change of the limits in force: when it opens, what it does to a half-built alert state, what the table and the bot say while it runs, and a regression test reproducing the end-of-shift chiller messages with the hold switched off (`python -m pytest testing\test_rule_change_grace.py`) |
| `testing\test_bot_commands.py` | Offline tests for the chat command grammar (`python testing\test_bot_commands.py`) |
| `edge_cdp.py` | The **Sign in with Edge** button: opens a browser window of its own on the canteen page, waits for the sign-in, and reads it out of that window. No extra library — it carries a small websocket client of its own |
| `testing\test_edge_cdp.py` | Offline tests for that, with no browser and no network (`python -m pytest testing\test_edge_cdp.py`) |
| `build_config.json`, `icon.ico` | Build settings for Dev Tools (`extra_files` carries `notify_provision.dat`; `win32crypt`, `okbase_menu` and `edge_cdp` are forced into the bundle) and the app icon |
| `STRUCTURE.md` | Developer map of every module, class and function |

Leftovers from the removed repository pipeline, kept only so old data is not
thrown away: `DataRepository\`, `RampingRepository\`, `builder_config.json`,
`builder_state.json`.

---

## Detailed Description

### Data flow

```
CPVA archive (REST, https://10.78.0.57:8443)
  │    backup when it cannot be reached at all: the L3 proxy on
  │    10.78.0.64 / .65, same archive; used for a minute, then CPVA again
  │  + the L3 beam transport (L3BT) and facility (FCT) archives on the same
  │    hosts, for channels CPVA does not have; the PV search finds them too
  │
  │  cpva_api.cpva_fetch_samples()
  ▼
monitor_tab._PollWorker          every poll_interval_s, poll_max_workers at a time
  │      _BackfillWorker         fills the graph history from the archive
  │      _LearnWorker            derives thresholds from N days of archive
  ▼
PVRuntime.history (in memory)  ──►  PVTableModel (table)  ──►  GraphPanel (plot)
   every archived reading, not one per poll
  │
  ├─ _check_limits_change        holds alerting after the rule in force changes
  ├─ alerting.AlertEvaluator     thresholds + debounce/settle + re-notify
  ├─ _update_frozen              "not updating"  (no newer reading for this PV)
  ├─ _check_fast_rise            "rising fast"   (well above its set point and
  │                              climbing — the chiller early warning)
  ├─ _check_refresh_health       "not refreshed" (this program stopped reading;
  │                              marks the screen and the replies at once, tells
  │                              the chat only if the stall lasts)
  ▼
alerting.NotificationHub  ──►  Teams webhook / SMTP email / Webex rooms
                                        ▲
                                        └── Webex chat commands come back in
                                            (_CmdPollWorker → bot_commands)

configuration
  monitor_pvs_shared.json (scratch share)  ← the authoritative PV list + settings
  monitor_config.json     (this PC)        ← share location, local mirror, graph view
  notify_provision.dat    (in the build)   ← the notification channels
```

---

### Module descriptions


#### `monitor_tab.py` — PV Monitor
Live monitoring and alerting — in practice the whole program.

- **Table** — one row per PV: On, name, value, updated, state, thresholds,
  conditional rules, valid range, group. Alert state is one of ok / warn / alarm /
  no-data / bad-data (out-of-range sensor reading, painted distinctly from no-data)
  / not-updating (see below). A PV without its own valid range uses the global
  one from Settings → **Sensor-error ranges**: a table with one row per kind
  of PV (Name, Groups, Units, Reject below <, Reject above >; an empty limit
  is no bound). A PV takes the first row naming its **group or subgroup**;
  failing that, the first row listing its **unit**; failing that, the
  "Everything else" pair below the table. So a new kind of PV — humidity in
  %RH, helium pressure in psi — gets its own range by adding a row, with no
  code change. On the first launch of this version the table is built from
  the old fields: "Pressure" (Torr, mTorr, mbar, bar, Pa, kPa, MPa, psi) with
  the old pressure ceiling, "Temperature" (DegC, °C, K, …) with the old
  temperature ceiling. Edit PV says which row a PV is under. Keep a row's
  ceiling above the alarm limits of its PVs: a reading above the ceiling is
  dropped as a sensor fault before the limits ever see it. (One shared ceiling
  of 80 once marked a vented chamber's ~800 Torr as bad data; PSI, unknown as
  a pressure until 20 Oct 2026, fell under the temperature ceiling the same
  way.)
- **Graph** — the recent history of the selected PVs (`graph_window_minutes`).
  Right-click a tick-label area for that axis's range/autoscale (left or any
  right-hand unit axis; Refresh clears all of them, a toolbar zoom pins all
  of them until Home / Reset zoom), or the plot
  itself for the view options: **Grid lines**, **PV list beside graph**,
  **Legend** and **Graphs**.
- **Graphs side by side** — Graphs → "All in one graph" (default: extra units on
  right-hand axes) or "One graph per unit": each unit gets a graph of
  its own, left to right in the usual axis order (temperature first). Each
  unit's row ("Pressure [psi] in" → Graph 1…N) moves it into another graph,
  where it gets a right-hand axis. The graphs share the time axis, so a zoom or
  pan moves all of them; the vertical crosshair line runs through all graphs,
  the cursor boxes show in the graph under the mouse. Fixed Y ranges stay
  with their unit. A single selected PV is always one graph. In-plot legends
  are drawn one per graph. Stored locally: `graph_split`, `graph_unit_slot`.
  Only the window's graph — chat/alert pictures are unchanged.
- **Custom graphs** — Graphs → "Choose graphs and PVs" opens the non-modal
  Graphs window (`_GraphLayoutDialog`): "Number of graphs" (1–8, `GRAPH_MAX`)
  and a table PV | Unit | Graph for every PV with Show on. Every change redraws
  at once. Each PV goes into its chosen graph (default 1; a number above the
  count folds into the last graph); inside a graph the first unit owns the left
  axis and further units get right-hand axes. Axes are keyed `"<graph>:<unit>"`
  in this mode, so a fixed Y range or grid switch belongs to that graph only.
  An empty graph shows "Graph N / no PV chosen". The first switch keeps the
  current picture (each PV starts in the graph it was drawn in). Stored
  locally: `graph_split = "custom"`, `graph_count`, `graph_pv_slot`.
  Gaps between graphs are sized per gap (that graph's right-hand axes + the
  next graph's Y labels), and the time labels are thinned to fit the width.
- **Decimal comma** — every number box (`_NoWheelDoubleSpinBox`,
  `_FitDoubleBox`) works in the C locale and turns a typed or pasted comma into
  the decimal point: "22,500" is 22.5, never 22500, whatever the Windows region.
- **Grid lines** — per unit: one entry per unit in the Grid lines submenu, and
  "Grid lines for this axis" on a value axis's menu. Default: on for a graph's
  left axis, off for a right-hand one (whose lines are dotted). Stored locally:
  `graph_grid_units`.
  An X range that reaches back past what the graph holds (set in the axis
  dialog, by zooming out, or with a Graph window longer than History kept)
  makes the graph read the missing part from the archive — all PVs, up to
  14 days back, whatever History kept says. A blue note over the graph shows
  how far it has got; four days of all PVs takes a few minutes. The curves are
  drawn while it reads (every ~2 s), growing from now back into the past, so
  the graph never sits empty while it waits. Older data is
  kept reduced to each short stretch's lowest and highest reading, so spikes
  and dips stay visible while memory stays small. Past a day the time axis
  shows the date too.
- **Average line + shadow band** — every curve is drawn as each short
  stretch's average, with a light band (and thin edge lines) from its lowest
  to its highest reading behind it, as in CSS Logger. About 500 stretches
  span the Graph window, so the average is smooth; a one-reading spike is a
  stretch's extreme and reaches the band's edge. Raw short histories draw no
  band. The cursor value box reads `average  (min lowest · max highest)`.
  Hovering a PV in the side list fades its band with its line.
- **Graph cursor** (as in CSS Logger) — a vertical and a horizontal dashed
  line through the mouse. Where the vertical line crosses each curve, a box in
  the curve's colour gives that PV's value at that moment; boxes that would
  overlap are stacked, and the set flips to the left of the line near the
  right edge. A box on the X axis gives the exact time (with the date when
  the view is longer than a day or crosses midnight). Every Y axis gets a box
  at its spine with the mouse height in that axis's units. The curve nearest
  the mouse has its value box and its axis box bigger and bold, the others a
  little smaller. Only the graph under the mouse shows the boxes.
- **PV list beside the graph** (default, `graph_pv_panel`) — a fixed, scrollable
  list left of the plot, one row per drawn curve: a sample of its line (colour,
  and dashed for pressure) plus the PV's display name; the tooltip adds the full
  PV name. Hovering a row draws that curve at double width and fades all the
  others to 12 %, so a single trace can be picked out of an overlay without
  reading colours. The highlight is re-applied after each periodic redraw, and
  the rows are only rebuilt when the set of curves actually changes, so hovering
  is not interrupted by the 1 s refresh. This list exists because the in-plot
  legend's default "auto" placement is recomputed on every redraw — the legend
  visibly jumped from corner to corner while data came in.
- **Legend** (the alternative to that list) — auto (matplotlib picks the
  emptiest corner), a fixed corner, outside the plot (extra right margin is
  carved out, so it can never cover data), or hidden. The legend can also be
  dragged with the left button; that position is remembered as "Dragged
  position". Its frame is always opaque, so wherever it lands it hides a trace
  cleanly instead of blending with it. The list and the legend are alternatives:
  picking any placement switches the side list off, and switching the list back
  on suppresses the legend. Both settings are stored locally (`graph_pv_panel`,
  `graph_legend_loc` / `graph_legend_anchor`) and never published to the share.
  The list never shortens a name ("…"): it widens to the longest name, up to
  `_GraphPVList.FIT_MAX_W` (380 px), and scrolls sideways past that.
- **Time window calendar** — right-click the plot → "Set time window" opens the
  suite's `DayTimePicker` (the Image Tools calendar, `daypicker.py`): one day
  with an hour range, or several days. A row "Last:" with 1 h / 8 h / 24 h /
  7 days sits on top for the usual cases. It opens with `open()`, not `exec()`,
  so the live graph keeps running; OK applies the window through the same path
  as the old axis dialog (`_apply_xrange`), which reads anything older than the
  held history from the archive. If the calendar cannot be loaded, the old
  two-box dialog is used instead (`_prompt_xrange_plain`).
- **Alarm strip** — a thin band along the bottom 3.5 % of each graph, coloured
  where any drawn PV was in alarm (red), not updating (teal) or warning
  (orange); the worst state wins. The states are recorded each poll into
  `MonitorWidget._state_log` (in memory only, at most `STATE_LOG_MAX` changes
  per PV), so the strip starts when the program started.
- **Copy / save the graph** — right-click the plot → "Copy graph image" (to the
  clipboard), "Save graph as PNG" (twice the screen dpi, crosshair hidden) and
  "Save shown data as CSV" (`time;pv;value`, every drawn point inside the
  visible time window, UTF-8 with BOM so Excel reads it). The file dialog
  starts on the Desktop with `Diagnostic_graph_YYYYmmdd_HHMM`.
- **Table filter** — the row above the table: "Filter" (part of a PV or display
  name, case ignored), "Warning / Alarm only", "Not updating only", and a count
  of shown rows. Non-matching rows are hidden, not removed; a group heading
  stays while any of its PVs is shown. Re-applied on every model reset, and on
  data changes while a filter is active.
- **Selected rows keep their colour** — the State and Alarm status cells of a
  selected row keep their own background with a 2 px blue frame
  (`_KeepColourWhenSelected`), instead of turning into the plain selection
  blue. The Warning colour is `WARN_CELL_COLOR` (#a65200) with white text.
- **Polling** — every `poll_interval_s` through `_PollWorker`, up to
  `poll_max_workers` PVs concurrently. The archiver call is I/O-bound HTTP, so a
  pass costs about `ceil(N / workers) × per-request time`; too few workers make a
  pass overrun the interval, which skips ticks and makes the table lag.
  `_BackfillWorker` fills the graph history, `_LearnWorker` + `compute_baseline`
  derive thresholds from `learn_days_default` days of archive. Learn reads
  through `cpva_fetch_values_reduced` (each chunk reduced to a float array as
  it arrives, under the memory guard) — a 90-day raw pull used to build
  millions of Python objects — and Cancel stops it between requests. Backfill
  and older-data reads use at most `ARCHIVE_READ_WORKERS` (10) threads.
- **The graph draws every archived reading**, not the one averaged number the
  thresholds use. A chiller that drops to 10 °C for a single reading used to be
  drawn at 19.2 °C, because that is the mean of 23 twenties and two tens — see
  "Every reading, not one per poll" in STRUCTURE.md. Alerting is unchanged: the
  same average, the same settle and cooldown windows, so a sub-second dip shows
  on the graph and still sends no message.
- **Repeat message per PV** (21 Dec 2026) — Edit PV → **Repeat message**:
  how often an ongoing Warning/Alarm of that PV is repeated in the chat.
  **Default** = the global Re-notify cooldown (Settings, now **every hour**);
  or every 15 min … 12 h, once a day, every 2 days, once a week, or **Never**
  (first message only). The "Recovered" message is sent whatever is chosen.
  A PV with its own interval keeps it exactly (no trend speed-up/slow-down).
  Stored on the PV as `repeat_minutes` (None = Default, 0 = Never) and shared
  with the PV list.
- **Trips tab** (21 Dec 2026) — every Warning/Alarm episode of every PV with
  alerting on, from leaving OK to being back on OK, is recorded in
  `trips.jsonl` beside the program (the ones still going in
  `trips_open.jsonl`, so a restart continues them). Recorded whether
  monitoring is started or not, and whatever is held or muted — the record is
  about the value. A trip starts and ends with the same debounce as the alerts;
  back inside the limits for under 2 min and out again is still one trip. One
  row: Start, End (or **ongoing**), Duration, Display name, Group, Level (the
  worst reached), Worst value, Limit, Time in Alarm, Messages (chat messages
  sent about it, the "Recovered" one included), Rule, PV. Filters: Period
  (last 24 h / 7 / 30 / 365 days / everything / **Pick days** with the usual
  calendar), Level, Group, Name (part of a name or PV). Below: the totals line,
  **Per PV** statistics (trips, Alarm / Warning count, total, longest and
  average time, time in Alarm, messages, last trip — double-click a PV to list
  only its trips) and **Trips per day** (stacked Warning / Alarm).
  **Export CSV** saves the listed trips for Excel (`;`, decimal comma).
  Code: `trips.py` (record, filters, statistics — no Qt), `trips_tab.py` (tab).
- **Alerting** — raw thresholds plus `debounce_count` / `settle_minutes` (no
  hysteresis), `renotify_cooldown_minutes` reminders (default 60, or the PV's
  own Repeat message) that speed up or slow down
  with the recent trend (`trend_*` keys), recovery notices, and a data watchdog
  ("Data connection") that alerts once when *every* PV stops returning data
  for `alarm_after_minutes` (10, and at least `fail_polls` polls) and once
  when the flow resumes. Outages close together count as one episode: while
  it lasts the alarm is repeated only every `remind_hours` (12), and the OK is
  sent only after `ok_after_minutes` (15) with no fully-failed poll — a
  failure inside that wait restarts it without a new message. For
  `quiet_after_ok_hours` (2) after an OK, a new outage is only written to the
  Log; if it is still going when that time is up, it alarms. These numbers
  live in `system_alerts.json` (see below); on/off is `/datawatchdog`.
  The ALARM and its reminders also say why reading fails: the kind of each
  failed read (could not connect / no answer in time / HTTP code) and, from a
  quick connection test of the archiver, the two L3 proxies and the domain
  server, whose side it is — nothing answers = this PC is off the network;
  only the archiver is unreachable, or it is reachable but its reads fail =
  archiver side.
- **Log file** — every Log line is also written, with the date, to
  `diagnostic_log.txt` beside the program (when run from source:
  `%LOCALAPPDATA%\Diagnostic\`). Past 5 MB it becomes
  `diagnostic_log.1.txt`, replacing the previous one. Lines are queued and
  written by one background thread ("log-file-writer"), what is still queued
  is written at exit.
- **Background file writes** — `monitor_config.json` and `bot_history.jsonl`
  sit beside the exe, which can be on the share, where one write can stall
  for tens of seconds. They are written by one background thread
  ("file-writer", `_io_submit`), in order, so the newest config always lands
  last; on close the program waits for it up to 5 s (`_io_drain`). The shared
  PV list is published on its own thread as before; its backup now runs there
  too. `system_alerts.json` is looked at at most every 30 s
  (`system_alerts.RECHECK_S`), not on every poll.
- **One copy per PC** — `main.py` takes a named Windows mutex at start; a
  second start shows "Diagnostic is already open on this PC." and exits. Two
  copies used to send every alert twice, and the first one closed deleted the
  run-status file the listener relies on. The lock file also records the
  process start time, so a reused PID is not taken for a running copy.
- **Closing** — sets `_APP_CLOSING`, which every long archive read checks
  between requests, and stops the poll, resume, menu and simulation timers, so
  the process does not run on for minutes after the window is gone.
- **`system_alerts.json`** (beside the program, written with the defaults on
  the first run) — everything about the two messages the program sends about
  itself, "Data connection" and "Values not refreshing": the numbers above,
  the title and the text of each message (words in `{braces}` are filled in;
  each section's `_fields` lists them), the date format, whether the OK is
  sent (`send_ok`), and `show_details` (false = title and one line, no
  PV/Value/State/Time lines). The program only reads this file and re-reads
  it whenever it is saved, so an edit takes effect at the next poll with no
  restart. A text that does not fill in sends the default text instead, a
  file that cannot be read keeps the last good settings, and a value of the
  wrong kind keeps its default — the Log says which. Delete the file to get
  the defaults back.
- **Rule-change grace** — a conditional rule swaps a PV's whole band the instant
  its dependency PVs move, and the measured value cannot follow that fast, so
  alerting for that PV is held for `rule_change_grace_minutes` after every such
  change (`_check_limits_change`, `PVRuntime.grace_until_ns`). See below.
- **"Not updating" check** — a per-PV freshness check: the archiver answers, but
  its newest sample for that PV has stopped advancing (`frozen_*` keys,
  `_update_frozen`). See below.
- **Refresh watchdog** — the program's own pulse: if no pass has landed for
  `refresh_alarm_minutes` (Settings, default 3.5 min), everything on screen and
  every chat answer is marked `not refreshed`; a stall lasting past
  `refresh_alert_minutes` (default 30 min) is also said in the chat, once, with
  one more message when reading resumes. See below.
- **Settings** — everything above, plus the notification channels (or, in a
  provisioned build, a read-only summary of them) and the share location.
  `DEFAULT_SETTINGS` is the single source of truth for keys and defaults;
  `_migrate_settings` upgrades older files.

#### `shared_pvs.py` — shared PV list on the scratch share
Every copy of the app resolves its config relative to its own folder, so the copy
on the share used to start with an empty PV list. This module keeps the list (with
each PV's thresholds, profiles and valid range) plus the shared `settings` block on
the share instead.

Two constraints shape it:

- An unreachable UNC host takes **~48 s** to fail a single `os.path.isdir()`. Every
  entry point is therefore bounded by a timeout and does its blocking work on a
  **daemon** thread — `concurrent.futures` workers are joined at interpreter exit
  and `QThreadPool` waits in its destructor, so a non-daemon thread stuck in that
  call would delay *shutdown* by 48 s.
- Writes are atomic (temp file + `os.replace`): `load_config()` swallows a parse
  error and falls back to an empty PV list, so a half-written shared file would
  silently look like "no PVs configured".

The two share names are probed concurrently but the winner is the **first
reachable entry in a fixed order**, never whichever answered first — a machine
that can reach both legs must always pick the same file. Publishing is debounced
by `SHARED_WRITE_DEBOUNCE_MS` (2 s) because `persist()` fires on every checkbox
click and an SMB write costs tens to hundreds of ms.

---

### Configuration files

**`monitor_config.json`** (per PC)
```
settings   every key of DEFAULT_SETTINGS; the shared subset is a mirror of the
           share, the four shared_pv_list_* / _shared_pv_root_cache keys are
           local-only, and the channel keys are stripped on save (they come
           from notify_provision.dat)
pvs        local mirror of the PV list, used when the share is unreachable
```

**`monitor_pvs_shared.json`** (on the scratch share) — the authoritative PV list +
`settings` block; `.bak.json` next to it keeps the losing copy of a concurrent write.

**`diagnostic.lock`** — the running app's PID, kept only as a fallback for a copy
started by an older build (see `run_status.json` below).

**`%APPDATA%\Diagnostic\run_status.json`** — is the app up (`pid`, `exe`) and is it
tracking (`monitoring`)? Written by `main.py` at startup and by
`monitor_tab.toggle_monitoring`, read by `remote_launcher.py`. It lives in `%APPDATA%`
rather than next to the program precisely because the program has two homes — the
source folder and a build under `C:\Dev\dist` — and only one shared file can answer
for both.

**`builder_config.json`**, **`builder_state.json`** — leftovers from the removed
repository builder. Nothing reads them; they are safe to delete once the old
`DataRepository\` data is no longer wanted.

---

### Notifications — adding a second Webex room, email (Seznam / Outlook), Teams

The app can already send alerts to **several Webex rooms at once** (one bot
broadcasting to N rooms) — no code change is needed, only settings in the GUI.

#### Adding a second Webex room

1. **PV Monitor** tab → **Settings** → **Notification channels** → tick **Webex**,
   then in the **Webex** section set **Mode = bot**.
2. Fill in **Bot token** (the same one for every room — one bot serves all of them).
3. In the **Rooms** table click **Add** and fill in:
   - **Name** — any label
   - **Room ID** — the room's id (how to get it, below)
   - **On** — tick it to send alerts there
   - **/food** — ticked by default. Untick it on the room that listens for
     commands and that room hears nothing about the canteen: `/food` only answers
     "not available in this room", `/help` leaves food out, `/status` drops the
     canteen sign-in line and no morning lunch reminder is posted. The always-on
     listener follows the same box.
   - **Listen for commands** — at most ONE room may have this ticked (the bot reads
     two-way commands from a single room)
4. **Save**.

#### How to get a Room ID

The Webex API only returns rooms the bot is a **member** of, not every room that
exists:

1. **Add the bot to the target room as an ordinary participant**
   - Webex (app or web) → the room → **People** → **Add People**
   - Enter the bot's email (`something@webex.bot`) and confirm
   - The bot's email and its access token (the same value as `webex_bot_token`) are
     at https://developer.webex.com/my-apps → click the bot

2. **List the bot's rooms** — easiest straight from the browser:
   - Open https://developer.webex.com/docs/api/v1/rooms/list-rooms
   - In the **Try It** panel on the right put the bot token in the Authorization field
   - Click **Run** — the JSON lists every room the bot belongs to

   PowerShell alternative:
   ```powershell
   $resp = Invoke-RestMethod -Uri "https://webexapis.com/v1/rooms" -Headers @{Authorization="Bearer <bot_token>"}
   $resp.items | Select-Object title, id
   ```
   or bash:
   ```bash
   curl -H "Authorization: Bearer <bot_token>" https://webexapis.com/v1/rooms
   ```

3. **Find the room and copy its `id`** — the output looks like this (shortened):
   ```json
   {
     "items": [
       { "id": "Y2lzY29zcGFyazovL3VybjpURUFN...", "title": "Diagnostics – second room", "type": "group" },
       { "id": "Y2lzY29zcGFyazovL3VybjpURUFN...", "title": "Main", "type": "group" }
     ]
   }
   ```
   Match on `title` (the room name as you see it in Webex) and copy that entry's
   `id` — that is exactly what goes into the **Room ID** column in Settings.

   Note: a room only shows up here *after* the bot has been added to it.

#### Talking to the bot (chat commands)

In the room marked **Listen for commands** the bot answers one-line commands.
`/help` prints the whole thing in the chat; the grammar itself lives in
`bot_commands.py` and is tested by `testing\test_bot_commands.py`.

**Tag the bot.** As soon as a space has more than two people in it, Webex shows a
bot **only** the messages that @mention it — the Messages API answers `403` for
anything else, and the app then keeps polling with `mentionedPeople=me`. So every
command in a group room has to start with the bot's name:

```
@Diagnostics /status
@Diagnostics /plot Chiller 1; yesterday 7-18
```

Pick the name from the list Webex offers while you type `@`; a name merely typed
out is not a mention and the message stays invisible to the bot. The leading
mention is stripped before the command is parsed (`monitor_tab.py`, `_on_commands`),
so nothing else changes. In a one-to-one chat with the bot the tag is not needed.

An untagged command is not "ignored" — it never reaches the app at all, which from
the room looks exactly like a dead bot or a bad token. The first time the app sees
the 403 it writes one line in the **Log** tab saying so, and the reminder is also in
Settings (next to the command settings, or in the built-in-channels box) and at the
top of `/help`.

Two separators, and only these two are structural (a PV name may contain spaces):

- `,` separates **items**, usually PV names:
  `/plot Chiller 1, Chiller 2, Chiller 3`
- `;` separates **options** that configure the command:
  `/plot Chiller 1, Chiller 2, Chiller 3; 7-18; y 15-35`

PV names are matched loosely — any part of the display name or the PV name,
case-insensitive, and several words all have to appear somewhere in the name
(`plfe vrt`), in any order. A fragment that fits several PVs takes them all, so
`/list plfe`, `/status plfe` and `/alarms plfe` answer about the whole PLFE
group; the reply says how many of the configured PVs that is. Only `/graph`
still needs a single PV, and it lists the candidates when it gets a group. A
name that fits nothing is reported and nothing is sent.

Time windows (Europe/Prague, may be given in any option position):

| Written | Means |
|---|---|
| `12h`, `90m`, `2d`, `12` | the last N hours / minutes / days, ending now (bare number = hours) |
| `7-18`, `7:30-18:00` | that clock window today; if it has not started yet, yesterday's |
| `22-6` | crosses midnight |
| `today`, `yesterday` | that whole day (`today` ends now) |
| `yesterday 7-18` | clock window on that day |
| `15.8. 7-18`, `15.8.2026 7-18`, `2026-08-15 7-18` | clock window on that date |
| `2026-08-15`, `15.8.` | that whole day |
| `1.1. 9:00 - 1.9. 12:00` | a range between two points in time |
| `1.1. - 1.9.` | the same, whole days — 1 September included |
| `15.8. 9:00 - 22:00` | a side without a date takes the other side's date |
| `yesterday 21:00 - now` | `now` is allowed as the right-hand end |

A window running past the current time is cut off at now and the reply says
`(so far)`. A bare `15.8.` with no year means the most recent 15 August — except
at the far end of a range, where it means the day that follows the near end, so
`1.9. - 5.9.` asked on 2 September is the days coming up, not last year's. A
range that ends before it starts is refused rather than quietly moved, and so is
anything longer than three years.

`y 15-35` fixes the Y range of the plot, `y auto` leaves it automatic.

`detail` reads every single reading instead of the fast summary described below.
Right for a close look at a few hours; slow over months.

The commands themselves:

| Command | What it does |
|---|---|
| `/help`, `/?` | this cheat sheet (a bare `help` with no slash works too). One line per command — what it takes and the one condition that catches people out — because it is read on a phone standing at the machine. Everything longer than that lives on the `/help <command>` pages, including the whole of lunch ordering (`/help food`) |
| `/help <command>` | the long version of one command: its syntax, worked examples and **what to watch out for** — the part a list of options cannot carry. `/help plot` is the one worth reading (why the band looks like a thick line, when `SAMPLED` appears, why `; 300` is 300 hours and `; 300dpi` is a resolution). Pages exist for `status`, `alarms`, `list`, `plot`, `time`, `change`, `undo`, `add`, `remove`, `rename`, `rule`, `snooze`, `ack`, `history`, `test`, `channels`, `quiet`, `pacing`, `settings`, `graph`, `stop`, `enable`, `cancel`, `window`, `yaxis`, `datawatchdog`, `run`, `food` and `mention`; the words people reach for are aliased onto them (`/help dpi`, `/help alerts`, `/help abort`, and `plot help` with no slash). An unknown topic is answered with the list instead of the cheat sheet |
| `/status [pv, pv]` | value + state for all PVs, or only the named ones. Always ends with when those values were read; if the program has stopped reading, a warning goes above the list and each line reads `not refreshed` in place of `ok`. The whole-list reply also carries the uptime and memory footer, and — only when the canteen sign-in has actually been refused — one quiet line about that |
| `/alarms [pv, pv]` | only PVs currently in warning/alarm. With a part of a name, only that group (`/alarms chiller`); if alerting is off for every PV in the group it says that instead of "all clear". Refuses to answer "all clear" while the values are out of date |
| `/list [pv, pv]` | the configured PVs. With a part of a name, only the matching ones — `/list plfe` answers with the four PLFE pressures and says "4 of 31" so the reply cannot be mistaken for the whole list |
| `/plot <pv, pv, …>[; window][; y lo-hi][; detail][; 300dpi]` | **one** graph with a curve per PV. `/plot all` takes every PV. A single PV also gets its warning/alarm lines — an overlay does not, since the lines would belong to no visible curve. Without a window option the **Alert plot window** from Settings is used. `; 300dpi` (also `; dpi 300`, 50–1200) draws that one picture at another resolution instead of the **Picture resolution** from Settings, and the reply says which was used. Over a long window see "A plot over weeks or months" below |
| `/cancel`, `/abort` | take back a plot that is still being fetched, or drop an open question of the bot's (a `/change` listing, an `/add` list, a `/remove` confirmation). A year-long window is hundreds of requests to the archiver and minutes of waiting; this stops the requests that have not gone out yet and sends nothing, so the right window can be asked for straight away. Requests already in flight still have to come back, so the reply is not instant. "Nothing is running" means there was nothing to take back |
| `/start` | alerting on (PVs are read and plotted either way) |
| `/stop [hours]` | alerting off; with hours, auto-resume later. This is about **alerting**, not about a running plot — that one is `/cancel`. If a plot is still being fetched, the reply says so and offers `/cancel` |
| `/enable <pv, pv>` / `/disable <pv, pv>` | alerting per PV |
| `/change <pv>` | move a warning or alarm limit without walking to the PC. `/change DA1` prints that PV's limits with a number against each one — the Global four, then four per conditional rule, with the rule in force marked and the current value above them — and the answer is `6 15`. `limit 6 hodnota 15`, `6 = 15`, `6 15, 7 17`, `warn high 25` and `3,3 Hz warn high 14.6` all work, and `6 none` clears a bound. **In a room the answer has to tag the bot too** (`@Diagnostics 6 15`), because Webex delivers nothing else; `/change 6 15` is the form that always gets through, and the whole thing fits on one line as `/change DA1 warn high 25`. One PV at a time: a fragment fitting several is answered with the candidates. Unlike the window's own editor it checks the order — alarm low, warn low, warn high, alarm high, lowest to highest — and refuses a value that would cross another, writing nothing. It takes effect at the next reading and then holds alerting for that PV for the usual rule-change wait. Saved and published like any other change; the question is forgotten after 15 min or on `/cancel`. Only while the app is open |
| `/undo` | put the last change made from the chat back — limits, PVs added/removed/renamed, rules, snoozes, `/enable`/`/disable`, channel mutes, quiet rules, pacing. Send it again for one more step back, up to 20, whoever made them. Only the fields that change touched come back, so a later edit in the window is left alone. In memory only, gone when the program restarts; `/ack` is not undoable |
| `/add <archive name>` | start monitoring a PV. Any part of the name: one match is added at once, several are listed numbered (up to 15, already-monitored ones marked) and the answer is the number (`2`, or `2, 5`; in a room `@Diagnostics 2` or `/add 2`). The new PV is read and plotted straight away (its graph history is fetched), but has **no limits and alerting off** until `/change` and `/enable`. It sits in no group; groups are arranged in the window |
| `/remove <pv>` | stop monitoring one PV. Asks first; `ano` (or `/remove ano`) removes, `ne` or `/cancel` keeps it. Says so when the PV is another PV's dependency (its rules keep reading it). `/undo` brings it back in the same place with its limits and rules |
| `/rename <pv>; <new name>` | the name shown everywhere. Refused if another PV already has it. The archive name and everything keyed on it stay |
| `/rules <pv>` | the PV's dependency PVs (with their current values) and its rules, numbered, with their conditions and limits and the one in force marked |
| `/rule <pv>; <action>` | edit the rules: `gate 1 <archive name>` / `gate 2 none` (dependency PVs; clearing one drops every rule's condition on it), `add <label>; <cond>[; <cond>]`, `cond <n>; <cond>[; <cond>]`, `label <n> <text>`, `move <n> <position>`, `remove <n>`. Conditions: `1`, `0.2-3`, `>=5`, `<=2`, `any`. A new rule has no limits — `/change` gives it some. A refused edit leaves the PV exactly as it was |
| `/snooze <pv, pv>; <how long>` | no alert about these PVs (their data faults included) for `2h`, `30m`, `until 8:00`, `until tomorrow 8:00`, `until 21.10. 8:00` or `forever`; without a `;` the time may stand at the end (`/snooze DA1 2h`). The PV is still read and judged; the Alarm status cell shows `snoozed → 08:00`. Saved with the PV, so a restart does not end it. **If the PV is still out of its limits when the snooze ends, one alert goes out then.** `/snooze` alone lists the snoozed PVs |
| `/unsnooze <pv, pv\|all>` | end a snooze early |
| `/ack [pv, pv]` | acknowledge what is in warning or alarm now (no PV = everything alarming): reminders for that level stop; a worse level or a recovery is announced as usual and ends the acknowledgement. Memory only |
| `/history [pv][; window]` | the last 20 entries: alerts sent (📣), held back by a snooze, acknowledgement, mute or quiet rule (🔇), failed to send (⚠), changes made from the chat with who made them (✏️), tests (🧪). Kept in `bot_history.jsonl` beside the program, the last 2000 lines, so it survives a restart |
| `/test [webex\|email\|teams]` | a test message to every working channel, or the one named; the reply says which arrived. Ignores mutes and quiet hours, and says when real alerts would be held right now |
| `/channels` | each channel: not set up / on / muted until … / in a quiet rule now. `/channels email off 4h` (`off` alone = until switched back on, `until 7:00` works too), `/channels email on`, `/channels all off 1h`. Warns when every channel ends up muted |
| `/quiet …` | regular quiet hours: `/quiet` lists them; `/quiet add <channels>; <days>; <hours>; <what>` in any order — e.g. `email; mon-fri; 22:00-06:00; warnings`, `webex, email; weekend; all day; reminders`, `email; daily; 12:00; 1h; label Lunch`. `warnings` holds warnings and reminders but lets alarms (and an alarm's all-clear) through; `reminders` holds only reminders; `all` (default) holds everything. `/quiet remove 2`, `/quiet off 2` / `on 2`, `/quiet off` / `on` (all of them). The same rules are edited in Settings |
| `/pacing` | shows and sets Re-notify cooldown (`reminder 60`), Notify on recovery (`recovery off`), Hold after a rule change (`hold 20`), Debounce, Settle wait and Stability hold — several at once with commas. Shared with the PV list like the same fields in Settings |
| `/settings` | one message: monitoring on/off, channels and mutes, quiet rules, pacing, snoozed / acknowledged / switched-off PVs, data watchdog, whether the shared list is reachable |
| `/datawatchdog on\|off` | the "no data at all" alert; no argument shows the state |
| `/graph <pv\|all>` | what the app window itself shows (one PV or all) |
| `/window <minutes>` | time window of that live graph |
| `/yaxis <lo-hi>`, `/yaxis auto` | Y range of that live graph |
| `/run` | belongs to the always-on listener, which starts the app when it is closed. While the app is open with its chat commands on, the app answers it and the listener stays silent (one reply, not two) |
| `/ping` | answered **only by the always-on listener**, app open or not: listener uptime, whether the app is running and tracking / running / starting / not running, the memory line, and the last Webex poll error. The app never answers it, so there is exactly one reply; no reply at all means the listener is down |
| `/failed`, `/unsent` | alerts that did not go out: those still waiting to be tried again (with the time of the next try) and those given up on in the last 24 h. See "Failed sends are tried again" below |
| `/digest` | the morning summary (see below), sent now |
| `/food skip [N\|off]` | no morning lunch reminder: `/food skip` = today, `/food skip 5` = today and the next 4 days, `/food skip off` = back on. Saved as `okbase_remind_skip_until` in the per-user `okbase.json`, so the app and the listener both obey it |
| `/food [when][; language]` | the canteen menu from OKbase. No argument = today until 14:30 and the next serving day after that (`/food today` overrides it); `week`, `next week`, `tomorrow`, a weekday name (`friday`), or a date (`27.8.`, `2026-08-27`). `; cz` or `; en` picks one language, otherwise both are shown. Every one of these reads OKbase on the spot (a second or two) and falls back to the saved copy, saying so, if the portal does not answer. `/food refresh` is the same read answered with today; `/food status` says what is saved, what it is doing and whether the sign-in still works. `/menu` and `/lunch` are the same command |
| `/food order <day> [soup N] [main N] pin:<code>` | sign up for that day's lunch, spending one of your one-time codes. The numbers are the ones printed under each course in the menu reply; a bare number means the main course, so `/food order friday 1 pin:bakoli` is the usual form. `/food order friday` with no number prints Friday's list instead of ordering anything, and needs no code. Czech day and course words work too, and the label may be written `pin:`, `pw:`, `heslo:`, `kod:` or `code:` |
| `/food order <day> [soup N] [main N] pin:<code>` on a booked day | re-orders it course by course: what you name is swapped, what you do not name stays. `soup 2` on a day holding soup 1 and main 2 leaves the main alone; `main 0` takes the main off and keeps the soup. Asking for exactly what is already there changes nothing and costs no code. `change`, `instead`, `změnit` and `místo` all mean the same as `order` |
| `/food cancel <day> pin:<code>` | cancel that day's lunch altogether — the whole day, not one course |
| `/food orders` | what is ordered, from today on, out of the saved copy |

The rendered plot goes to **every** enabled channel, not only to the chat: Webex
rooms get the PNG, e-mail gets it as an attachment, Teams gets the text (an
Incoming Webhook cannot carry an image). If no PV had archived data in the
window, the message still goes out and says so.


Failed sends are tried again

An alert whose send failed on a channel (or on some Webex rooms) is put in
`_resend_queue` and tried again after 1, 5 and 15 minutes
(`RESEND_DELAYS_S`), on **only the channels and rooms that failed**, so nobody
gets it twice. Mutes and quiet rules made in the meantime still apply. A newer
alert about the same PV replaces one still waiting (`_drop_resends`) — the room
needs the current state, not both. After the last try a `gave_up` row goes into
`/history`; `/failed` and the morning summary list both kinds.

A broadcast to several Webex rooms is sent room by room: one room timing out no
longer stops the rooms after it (`WebexNotifier` `rooms=` / `failed_out`).

Error texts stored for the Log tab, `bot_history.jsonl` and `/history` pass
through `alerting.redact_urls()` first, so a webhook URL with its secret in it
never lands in a file or the chat.


Morning summary

Settings → **Morning summary** → "Send every day at" + hour (`digest_enabled`,
`digest_hour`; on, 7:00 by default). Once a day after that hour one Webex
message goes out (`_digest_text`); a program started more than 3 h after the
hour skips that day rather than sending a stale "morning" summary at noon. The
message holds: the PVs not OK right now, snoozes and quiet rules in force,
and sends still waiting. The alerts of the last 24 h are not listed (removed
15 Dec 2026 — transitions already over were noise); `/history` shows them. `digest_sent_day` remembers the day so a restart does
not send it twice; changing the hour clears it. `/digest` sends it at any time.


A plot over weeks or months
---------------------------

A chiller writes a reading every second or so, which is about 90 000 readings a
day. Half a year of two of them is 26 million readings — more than there are dots
on the picture, and far more than can be fetched one hour at a time. So a long
window is read and drawn differently.

**What you get.** The line is the *average* of each point on the picture, and
around it is a shaded band from the *lowest* to the *highest* reading that point
covers, with a thin line along each edge. That band is the important part: a
single reading that jumped to 41 °C for two seconds three months ago is one dot
wide, but it is drawn at full height, so it is still visible. An average alone
would have hidden it completely. With more than three curves on one picture the
bands are left out — they would overlap into mud — and the caption says so.

**Do not expect to SEE the band as shading.** Measured on the Helium Chiller over
90 days (16.9.2026): 7.28 million readings condensed into 762 points, 9 760
readings behind each, and the band is **0.40 °C tall at the median — 1 % of the
picture's height**, because a chiller moves very little in the 2.4 hours one
point covers. It is doing its job exactly where it matters: the vertical spikes
to 0, 30 and 58 °C on that picture are band edges, not the average line, and they
are the one-off excursions the whole feature exists for. So a long plot that
looks like a single line is not "still in detail" — it is condensed, and the
proof is in the subtitle (`line = average, band = lowest…highest`), which only
appears on a condensed picture.

**How the picture is drawn.** 8 × 4 inches at **Picture resolution** (Settings →
Notification channels, 600 dpi by default) — 4800 × 2400 px, about 300 kB and a
quarter of a second to draw (110 dpi and 880 × 440 until 16.9.2026, which broke
up as soon as anybody zoomed in on a phone). One picture can be asked for
differently: `/plot Chiller 1; 12h; 300dpi`, anything from 50 to 1200 dpi, and
the reply repeats which resolution it used. Nothing but the pixel count changes
with the dpi: every size in the picture is in points, so the text and the lines
keep the same proportions. Measured (`testing/bench_chart_dpi.py`):

    dpi    pixels        PNG      drawing   scratch bitmap
    110     880 x 440     44 kB    0.06 s      1 MB
    220    1760 x 880     95 kB    0.08 s      6 MB
    600    4800 x 2400   299 kB    0.25 s     44 MB
    900    7200 x 3600   476 kB    0.48 s     99 MB
   1200    9600 x 4800   720 kB    0.83 s    176 MB

The last column is **not** the file: it is the bitmap matplotlib paints into
before compressing it to PNG, freed as soon as the picture is made. 1200 dpi is
there for printing rather than for reading in a chat.

The date and time along the bottom are **horizontal**, 6 to 10 ticks
(`AutoDateLocator(minticks=6, maxticks=10)`); they used to be tilted 30° because
that is what matplotlib does by itself with labels that do not fit. One
formatter, `_TimeTickFormatter`, serves both this picture and the live graph:
`HH:MM` under each tick, with `dd.mm.` underneath on the first tick, the last
tick and the first tick of each new day; when every tick is a midnight, only
`dd.mm.`.

**Alert pictures come from memory when they can.** An alert's picture covers
the last hours of one PV. When the program's own in-memory history
(`_alert_memory`) covers that whole window — it starts no later than
max(2 × poll, 120 s) after the window start and has no gap longer than twice the
sample-age limit, edges included — it is drawn from memory (`render_pv_png(...,
memory=)`) and the archiver is not asked at all. Otherwise it is read from the
archiver as before. `testing/shot_chart_axis.py` draws
the axis at 2 h, 12 h, 3 d, 30 d and 90 d without touching the archiver, so a
change to it can be looked at.

**How long it takes.** The program first measures how densely each PV is written
and then asks the archiver for as much at a time as it will answer without
choking. A chiller over 180 days costs 360 requests instead of 4320, and two of
them come back in about four minutes rather than forty. The reply tells you the
plan (`600 requests, roughly 4 min`) as soon as it is known, then reports
progress, and `/cancel` stops it at any time.

**Why it can no longer take the computer down.** On 2.9.2026 a 180-day graph
filled the entire memory of the laptop — the screen went black and the machine
had to be switched off by holding the power button. One reading out of the
archive is not just a number and a time: it carries its status, quality and
units too, about 1.7 kB of memory each. The program had asked for whole days at
a time of a channel written many times a second, ten such requests at once, and
that is tens of gigabytes.

Three things changed. The program now **refuses an answer bigger than 32 MB**
while it is still arriving and asks for a shorter stretch instead; it **works
through a long stretch piece by piece** rather than holding all the pieces; and
it tells apart *"I measured this channel and it is quiet"* from *"I could not
measure it at all"* — the second one used to be planned as if it were the first,
which is what asked for those whole days. Reading 180 days now takes about
270 MB of memory whether the window is a week or half a year.

As a last resort it also watches its own memory while reading. If it ever gets
tight anyway, it stops, draws what it managed to read and stamps the picture
`STOPPED EARLY - not enough memory to read it all`, with the reason in the
reply. A partial graph that says so is always better than a frozen PC.

**When it samples** — later than the wording above suggests. The budget is 600
requests, and the request size follows the measured write rate, so sampling only
starts past that. Measured 16.9.2026: one chiller over 90 days is a 12-hour
request, 180 requests, and **everything is read (100 %, no stamp)**; four
chillers over 90 days needs 720 and is sampled to 83 %; one pressure over a year
needs 1095 and is sampled to 55 %. In other words a single PV over three months
is never sampled — to see the stamp, ask for several PVs or a whole year.

If reading every stretch would take too many requests, the program reads an
evenly spread part instead — say one hour out of every four, across the whole
window — and then the picture is stamped `SAMPLED - 24 % of the window read` and
the message says the same. The
shape and every peak *inside* a read stretch are real; a spike falling *between*
two read stretches would not show. Add `; detail` to read all of it however long
it takes.

**Blank patches mean three different things**, and the reply always says which:

- *the archiver holds no readings there* — it was read, and there was nothing;
- *it could not be read* — the request failed. The message says
  "4 % of the window could not be read", and those stretches are blank on the
  plot, **not** zero;
- *it was not asked for* — either because the plot is sampled, or because the
  reading was stopped early to save the computer's memory. Both stamp the
  picture and say so in the reply.

A PV that cannot be read no longer takes the other curves with it: the ones that
worked are drawn, and the message names the one that did not.

#### The canteen menu (`/food`)

The meals come from the OKbase portal
(`elieric.okbase.cz` → Stravování → Objednávka jídel). That is an Angular page
over a JSON interface, so `okbase_menu.py` is an API client and not a scraper;
there is no HTML parsing and no extra library in the build.

**Which day a plain `/food` means.** Today, until **14:30**. After that lunch
has been served and the useful answer is the next day there is something to eat,
so a bare `/food` moves on by itself. It does not simply add a day: it walks
forward to the next day the saved menu actually offers meals, so a Friday
afternoon lands on Monday rather than on an empty Saturday, and a holiday is
stepped over the same way. Nothing about this is silent — the heading names the
day it is showing — and any day asked for by name (`/food today`, `/food 27.8.`,
`/food week`) is left exactly where it was asked for. The cut-off is
`okbase_menu.LUNCH_OVER_AT`.

**How the answer is laid out.** Meals are grouped by course with a heading each
(`🥣 Soups`, `🍛 Main courses`, …) and numbered inside the group. The course used
to be a label at the end of every line, which put the word "soup" exactly where
the eye looks for the price.

**What you have ordered is marked** with a ✅ in front of the name, so `/food`
on its own already answers "and what am I having". In front rather than after
the price, because the number and the mark then sit together at the start of the
line where the eye already is — after the price it ends up in the middle of the
line as soon as a phone wraps it. The mark follows the meal's own number in the
portal and not its name, so a dish that appears on two days is never marked on
the wrong one, and a day already collected is marked like any other: it is what
was ordered. If the saved copy is too old to carry those numbers, or holds an
order for a meal that is not on it, a line underneath says so — that is never
allowed to read as "nothing ordered".

The canteen puts the Czech and the English name into a **single field**,
separated by a slash — sometimes, in either order, and often with one of them
missing. `split_languages()` therefore decides which half is which by Czech
diacritics rather than by position, and leaves the name whole when both halves
look Czech ("Řízek vepřový/kuřecí" is one dish, not two languages). The Czech
name is shown with the English one on its own indented line under it; `; cz` and
`; en` narrow it to one. A meal that only has one language is shown either way —
a blank line where lunch should be would be worse than the wrong language.

**Signing up for lunch, and off it.** `/food order friday 1` signs you up for
main course 1 of Friday's list, `/food order friday soup 2 main 1` adds a soup,
and `/food cancel friday` clears that day. The numbers are the ones printed
under each course, so the sequence is: read the menu, then pick out of it. A
number on its own means the main course, because that is what nearly every
order is. `/food order friday` with no number prints Friday's list rather than
guessing. `/food orders` lists what is ordered from today on.

Three things about it are deliberate, and each of them is the answer to a way
this could go wrong:

*Ordering needs a one-time code, and by default nothing else.* Settings →
Canteen menu → **Ordering codes** hands you a hundred; until then no order is
accepted at all, and reading the menu is unaffected. Which account the order
arrives from does not matter, so a shared mailbox works as well as a personal
address — **Restrict ordering to** is there if you do want it tied to
particular senders, and empty (the default) means anybody with a valid code.
That is a deliberate trade: a list of addresses to keep in step with the way
lunch actually gets ordered is a lock that mostly locks its owner out, and it
buys little, because a code is good once and only ever appears in the chat
inside the very message that spends it — there is no moment at which a
bystander could read one and still use it.

*An order already placed is re-ordered course by course, not replaced.* A
command names the courses it means and says nothing about the others, so
`soup 2` on a day holding soup 1 and main 2 moves the soup and leaves the main
where it is. Replacing the whole day instead would drop a meal the person never
mentioned — which is why `0` exists: `main 0` is how you say "and no main
course", and `cancel` drops the day altogether.

The one command still turned away is the one that asks for exactly what is
already there. Nothing is sent, no code is spent, and the reply names what is
on the day plus that day's menu — because a save would be a no-op and a spent
code would be a real loss.

*A code plus a meal is an order however it is worded.* `/food friday main 1
pin:bakoli` — no `order` in it — used to come back as the menu, which looks
exactly like success and ordered nothing. Nobody types a one-time code to read
a menu, so a code together with a named meal is now read as an order. A code
with no meal, or a meal with no code, is still just the menu.

*Why one-time codes and not a password.* A chat keeps every message for ever, so
a password typed into one stays readable to everybody who can see it — and after
its first use it protects nothing at all. A one-time code has no such problem:
each works once, is then struck off the list, and the code left behind in the
chat is already spent. The words are made up out of syllables (`bakoli`,
`severu`) rather than taken from a dictionary, because there are only a few
thousand common words and a hundred of them being live would make guessing far
too easy; and they still read and type like a word, which a string of digits
does not.

The list is shown once. Copy it out or save it to a file and keep it where you
will have it when you want lunch. Only fingerprints are stored, so it can never
be displayed again and cannot be recovered from the settings file. Making a new
list replaces the old one; neither that nor losing the list ever touches orders
already placed.

*A mistake costs no code.* A code is used up only at the moment the portal is
really being asked to change something — so a day that turns out to be closed, a
meal number that does not exist, or a day with no menu all cost nothing. From
ten codes down, every successful order says how many are left.

*Looking is not changing.* `/food order friday` with no meal named prints that
day's list and asks for nothing — `/food friday` shows the same thing to anybody
anyway, so putting a password in front of it would be theatre.

*The closing time is never worked out from the clock.* The canteen closes a day
around 10:00 that morning, but in practice sometimes earlier. So the portal is
asked whether the day is still open, at the moment of ordering, and a refusal
from it is passed on in its own words rather than translated into a guess.

*The reply names what the portal ended up holding*, not what was asked for: the
day is read back after saving. The portal's save takes the whole displayed week
at once, so this is also how the program proves it did not disturb the other
days — which is the one mistake here that would cost somebody their lunch, and
the reason the offline test asserts it on every path.

**Setting it up: one button.** For a Microsoft single-sign-on account no program
can pass the authenticator prompt — that is the whole point of it — so the
feature borrows a sign-in a person has already completed. Settings → Canteen
menu has two buttons for that, and neither needs a shell or DevTools.

**Sign in with Edge** opens a browser window of its own on the canteen page and
does the whole walk itself: it steps past OKbase's own sign-in page (the one with
the *company account* button) and, when Microsoft asks which account to use, it
picks the one named in **Work account**. Measured on the office PC: about five
seconds from the button to a saved sign-in, with nothing to click. Fill the
**Work account** field in first — with two work accounts on a PC, Microsoft
always asks, and only one of them is the account the canteen knows. Leave it
empty and the window simply stops on "Pick an account" and waits.

Anything the portal still asks for — a password, a confirmation in the
authenticator — is answered in that window, which is brought to the front so it
cannot hide behind the Settings window. It closes itself the moment it has the
sign-in. The everyday Edge is never touched, closed or restarted, because this
uses a profile of its own under `%LOCALAPPDATA%\Diagnostic\edge-profile`, which
also remembers the account for next time.

While it waits it says where the window currently is, so a page it cannot get
past by itself is visible instead of looking like a program doing nothing. If it
does time out, the message names the page the window was left on — that is
nearly always a prompt nobody answered, not a broken program.

If a sign-in window from an earlier attempt is still open, the new one cannot
start: Windows gives the address to the window that is already there and nothing
new appears. That is noticed within about two seconds now, the old window is
closed and the sign-in starts again on its own — the everyday Edge is still not
touched, because only this program's own profile is ever closed. The two other
endings say plainly which they are: **the window was closed before the sign-in
finished**, or it ran out of time on a named page.

**The window keeps the sign-in from last time, and that is checked before it is
used.** The sign-in window has a browser profile of its own, so the company
sign-on from the day before is still in it every morning. It is worth a great
deal when it still works — that is what makes the button finish in seconds with
nothing to click — and worth nothing at all once the portal has forgotten it. So
OKbase is asked about it, and the window stays open until there is an answer:
while it is being asked, the note under the buttons says *"checking the saved
sign-in with OKbase"*. If the portal disowns it, the old sign-in is thrown out
(only OKbase's cookies — the Microsoft ones are kept, which is what makes the
new sign-in silent) and a fresh one is started in the same window. If OKbase
cannot be reached at all, the old sign-in is kept and used: a portal having a bad
minute is not a reason to make anybody sign in again.

Until 2026-09-16 that check was made from inside the window one second after
opening it — before its page had loaded, when the browser will not let the
question be asked at all. "Cannot ask" was read as "it still works", so the
button put up a window with nothing in it, closed it again in a blink, and left
*"Could not read the menu: the saved OKbase session has expired — sign in
again"* behind it, every single press. If a window ever flashes past like that
again, this is the place to look.

**Paste sign-in from clipboard** is the fallback, for a PC where the first cannot
be used. In the browser: F12 → Network → open Stravování → Objednávka jídel →
right-click the `nacti-vse` row → Copy → "Copy as cURL", then press the button. A
plain `Cookie` line is accepted too, and either flavour of cURL (bash or cmd). A
copied cURL is worth more than a bare cookie: it also carries `okbase_user_id`,
which canteen, and the exact request body the portal accepts, all of which are
saved.

Either button then reads the menu to prove it worked. Cookie **values** are never
shown — only names and lengths — so a live sign-in cannot end up in a screenshot.

From a shell, when the app will not start (in the `Diagnostic` folder):

| Command | What it does |
|---|---|
| `python okbase_capture.py --edge` | the same browser window, without the app |
| `python okbase_capture.py` | from a copied cURL on the clipboard. `--dry` tests without saving, `--file <path>` reads the command from a file |
| `python okbase_menu.py --check` | **is the saved sign-in still good?** Says alive / signed out / portal unreachable, and what the saved menu covers |

`--check` exists because the question kept being answered by guessing.
**A sign-in that works is kept straight away.** "Read the menu now" tests
whatever is in the fields, not what is saved — that is the point of it, so a
sign-in can be checked before being kept. But once the answer comes back
*"The sign-in works"*, it is written to the settings file there and then, and
the note beside the button says **"The sign-in works. Saved."** Until 2026-09-10
it was only in the text box until the whole dialog was confirmed with **Save**,
and that produced the one fault nobody can work out from the outside: this
window saying the sign-in works while the bot — and the always-on listener,
which never sees this window — went on insisting it had expired. Everything else
in the dialog still waits for Save as before.

**Rebuilding Diagnostic does not lose the sign-in** — it is kept for the Windows
account, not inside the program, so every build reads the same one.

Settings → **Canteen menu (/food)**:

| Field | Meaning |
|---|---|
| Read the canteen menu from OKbase | off by default. Off = `/food` only says it has no menu |
| User name / Password | for the sign-in form on the portal itself. The password is DPAPI-encrypted on **Save**, for this Windows account only. Leave both empty for a Microsoft account — the sign-in below is what works |
| Browser session | the borrowed sign-in itself. Filled in by the two buttons; it is kept as a field because typing a `Cookie` line in by hand is the one route that always works. All of it, not just `JSESSIONID`: the company sign-on cookie in there is what lets the portal mint a new session on its own, which is the difference between signing in once and signing in daily |
| Sign in with Edge / Paste sign-in from clipboard | the two routes above |
| Work account | the work address the canteen portal knows you by, e.g. `name@company.com`. Used only by **Sign in with Edge**, to answer Microsoft's "Pick an account" for you. With two work accounts on one PC that question is always asked and only one answer works, so this is what turns the button into a five-second, no-click sign-in. Empty = the window waits for you to pick |
| Restrict ordering to | **Optional.** Chat addresses allowed to use `/food order` and `/food cancel`; **empty (the default) means anybody with a valid ordering code**, so lunch can be ordered from a shared mailbox as well as from your own. Fill it in — several, comma-separated — only if you want ordering pinned to particular senders. A sender turned away is told which address was seen, so it can be copied in from there |
| Ordering codes | the button hands you **100 one-time codes**, shown that once only, and says how many are still unused. Every order or cancellation has to carry one, written on the command as `pin:bakoli`; it then stops working. **No codes = no order is accepted at all.** Only fingerprints are stored, so the list can never be shown again or recovered from the file — copy it out or save it to a file and keep it on your phone. A new list replaces the old one, and neither that nor losing the list affects orders already placed |
| Read after (hour) | the menu is read at most once a day, past this hour |
| Keep sign-in alive (min) | how often the sign-in is touched so it does not expire from disuse — default 10 min. One tiny request each time. **This is what makes it last:** a web session dies of being unused, so without it the borrowed sign-in would be good for one server-side timeout (often half an hour) and would have to be redone every morning |
| Lunch not ordered | on working days from this hour (default 08:00): if today has a menu, ordering is still open and nothing is ordered, the bot posts one message in the listen room that mentions you. Nothing on days without a menu or once ordering has closed; at most one message a day, whether the app or the listener is the one running |
| Mention | the Webex address that message mentions — empty = the Work account |
| OKbase address | leave empty for the default |
| Read the menu now | signs in and reads with the fields as typed, without saving them |

None of these three buttons runs in the window itself — one of them waits on a
person at a Microsoft prompt and the others on a portal that may be slow, so they
run beside it and grey themselves out while they work.

These settings never go on the share (`SHARE_LOCAL_ONLY_KEYS`) and are never put
in the build (`notify_provision`): the sign-in belongs to one person on one
Windows account. They are not kept next to the program either, but in
`%APPDATA%\Diagnostic\okbase.json` — the program has several homes (the source
folder and every version under `C:\Dev\dist`), and a file beside the exe would be
a *different* file for each, so **every rebuild would arrive with no sign-in**.
One file, read by every build, by a source run, and by the always-on listener.

What travels to the share is the menu itself, as `menu_cache.json` — written next
to the shared PV list, and also to `%APPDATA%\Diagnostic\`.

**Every reading `/food` asks the portal first** (`_freshen_then_reply` in the
app, `_fresh_cache` in the listener) and answers from what comes back. It costs
a second or two, and it is worth it: the menu is still being edited during the
morning, an order placed on it is resolved against the portal's own numbering,
and the day can close at no fixed time. If that read fails — portal down,
sign-in expired, credentials that do not decrypt on this Windows account — the
saved copy answers instead and **says so**: when it was read, and why it could
not get newer.

That cache is the other half. The menu is fetched once a calendar day on its
own and written to disk, so the **always-on listener** can answer `/food` with
the app closed even when the live read is not possible. The listener stays
quiet while the app is running, so a question never gets two answers.

Every reply says when the menu was read. If the copy is more than about a day
old, or if it simply does not cover the day asked about, the reply says so —
it never shows another day's food instead. `/food refresh` is the same live
read, answered with today.

One timer does three jobs, one per tick and in this order: the **lunch
reminder** check (once a working day, see below), then the **menu** fetch (at
most once a calendar day), and otherwise a plain touch of the **sign-in** (every
tick, **Keep sign-in alive (min)**). The reminder goes first because it is the
one with a deadline; the menu read simply waits for the next tick. Each of the
three is a request on the same session, so each counts as a keepalive. A session
that is used never times out, so the paste survives until the portal itself
restarts. A rotated session id — and a brand new session minted by remember-me —
is saved back over the stored one, so the next keepalive touches the session that
is actually alive.

**The morning lunch reminder.** On a working day (Monday–Friday), once the clock
is past the hour set in **Lunch not ordered** (default 08:00), the next tick
reads the current week live from OKbase — never the saved copy, so a lunch
ordered in the browser five minutes ago is not nagged about — and decides
today:

- **no menu** for today (holiday, shutdown) — nothing is sent;
- today **no longer takes orders** — nothing is sent;
- today **is already ordered** — nothing is sent;
- today is open and **nothing is ordered** — one message goes to the room with
  **Listen for commands**, mentioning the **Mention** address (or the **Work
  account** when that is empty):

      🍽 @Jan you have no lunch ordered for today (Monday 5 Oct).
      Ordering usually closes at 10:00 — send /food to see the menu.

Whatever the verdict, the day is then recorded as decided in
`%APPDATA%\Diagnostic\okbase.json`, so there is at most one message a day. It
is kept on disk rather than in memory because the app and the always-on listener
take turns and either may restart: whichever of them is running does the check,
and the date in that file stops the other from sending a second message the same
morning. A read that **fails** (portal down, sign-in refused, orders not
reported) decides nothing — no message, the day is not recorded, and the next
tick tries again. Nothing is checked at all when **Read the canteen menu from
OKbase** is off, when **Lunch not ordered** is unticked, or when the listen room
has its **/food** box unticked.

**A dead session repairs itself.** Measured against the portal: with `JSESSIONID`
deleted, and again with a dead one, a single GET of
`/rest/authentication/sso` returns a brand new session — HTTP 200, no redirect to
Microsoft, no authenticator prompt — on the strength of the `_shibsession_…`
cookie that came along in the same paste. That cookie is the real company
sign-on; the session cookie is disposable. So `session_from_cookie` walks
`REVIVE_PATHS` before it ever reports an expiry, and the new session id is saved
back over the old one. This is what makes one paste last: it holds until the
company sign-on itself lapses, not until the next half-hour timeout.

**When the company sign-on lapses too, `/food` signs in again by itself.** That
happens after about a day. When somebody asks for the menu (or orders) and the
portal refuses the saved sign-in, the program does what **Sign in with Edge**
does — in a browser window placed off the screen that never takes the keyboard
— saves the new sign-in, and reads again. It takes 5–20 s and needs no clicks,
because Microsoft still remembers the account. The reply then ends with *"The
OKbase sign-in had expired — I signed in again by myself."* If Microsoft wants a
person (a password or an authenticator prompt), it gives up after about 20 s and
the reply says to press **Sign in with Edge** in Settings → Canteen menu. It
tries at most once every 5 minutes, and never while a sign-in window is already
open. The ten-minute keepalive and the morning reminder do not sign in this way;
only a question in the chat does.

**And even then, nothing is sent to the chat about it.** The lunch menu is a
convenience; a message saying it is not working is not worth interrupting a room
that exists for laser alarms. So an expired sign-in is mentioned only where
somebody has asked for it:

- `/status` (the whole list, not a single PV) ends with one quiet line — "Canteen
  sign-in expired — /food still shows the menu read earlier";
- every `/food` reply carries a line saying *why* the menu cannot get any newer;
- `/food status` reports the whole picture — what is saved, when it was read, what
  the last contact did, and whether the sign-in itself was refused.

The PV Monitor window's own log still records each change of outcome, and so does
the console of the always-on listener.

**"Expired" and "could not reach it" are two different things, and they used to
share a message.** Any failure at all — a 502 from the proxy, a dropped VPN, a
read that timed out — was reported as an expired sign-in, which sent a person off
to the browser to replace a sign-in that was working perfectly. Now only an
actual refusal by the portal (HTTP 401 or 403) counts as expired. Anything else
says the portal could not be reached, asks nobody to do anything, and does not
even attempt the repair above — those addresses are on the host that just failed
to answer, so trying them is three more timeouts for a certain nothing.

Two smaller consequences of the same clean-up: a renewed session is now merged
over the stored one instead of replacing it, so a portal that deletes a cookie
can no longer take the company sign-on with it; and the borrowed sign-in is tried
**before** the user-name-and-password form, which on this site cannot work at all
and was costing up to 160 seconds of waiting at the front of every attempt.

`/food status` is the "what worked and what did not" answer: how many days are
saved and how old they are, what the program is doing at that moment, whether the
last contact with OKbase worked (and the reason if not), **whether the sign-in
itself is known to work** — a portal that did not answer settles nothing, and
that line says so — the keepalive rate, and when the next read of the menu is
due. The log gets the same information — every fetch, but a keepalive **only when
its outcome changes**, since one every ten minutes would otherwise bury
everything else.

The always-on listener now notices a sign-in renewed while it is running: it
re-reads the file once per keepalive and again just before answering a `/food`,
so it no longer has to be restarted. It also keeps a session it renewed itself,
which it previously saved to disk and then ignored.

The request the portal wants is not documented, so `okbase_menu.py` tries a
short list of plausible ones and remembers the one that worked in
`okbase_filter`. The answer is read the same tolerant way: field names are
matched loosely, so a vendor upgrade that renames something costs a menu, not
the bot.

#### Email (SMTP) — Seznam.cz and Outlook.com

Settings → Notification channels → tick **Email**, then in **Email (SMTP)**:

| Provider | SMTP host | Port | Security | Note |
|---|---|---|---|---|
| Seznam.cz | `smtp.seznam.cz` | 587 | starttls | The normal mailbox password works as long as 2FA is off |
| Outlook.com / Microsoft 365 | `smtp-mail.outlook.com` (or `smtp.office365.com` for corporate M365) | 587 | starttls | With 2FA on you need an app password; the normal one is rejected |

**Username** = the full email address, **From address** = the sending address (may
be the same), **Recipients** = the table of alert recipients (tick **On** for
everyone who should get mail).

Where to create an app password:
- **Seznam.cz**: email.seznam.cz → Settings → Security → "App passwords" → create a
  new one and paste it into **Password**.
- **Outlook.com / Microsoft 365**: https://account.microsoft.com/security →
  Security → Advanced security options → App passwords (only available with
  two-factor authentication enabled).

On **Save** the password/token is encrypted automatically (Windows DPAPI, valid for
the current Windows account only) — see `secrets_util.py`. A readable password is
never written to git; the alternative is to store `${ENV:NAME}` and keep the secret
in an environment variable.

#### Microsoft Teams

Alerts go through the classic **Incoming Webhook** connector (the "MessageCard"
format), not through the newer Power Automate Workflows.

1. In Teams open the target channel → **...** (More options) → **Connectors** (or
   Manage channel → Connectors).
2. Find **Incoming Webhook** → **Configure** (or Add).
3. Give it a name (e.g. "PV Monitor alerts"), optionally upload an icon → **Create**.
4. Copy the generated webhook URL.
5. In the app: Settings → Notification channels → tick **Teams** → paste the URL
   into **Incoming Webhook URL** → **Save**.
6. Verify with **Send test to Teams**.

**Note:** Microsoft is retiring the old "Office 365 Connectors" (classic Incoming
Webhooks) in favour of Workflows. If a team/channel has no **Connectors** entry,
that tenant has already been migrated and you have to use the Workflows template
"Post to a channel when a webhook request is received". That one expects a
different payload (Adaptive Card, not MessageCard), so it would need a change in
`alerting.py` (`build_messagecard`) for the messages to look right.

#### Remote start over Webex (`remote_launcher.py`)

`main.py`'s own Webex listener only runs while the app is open, so a separate,
always-on watcher — **Lab Assistant**, called "Diagnostic Webex listener" until
Dec 2026 — can start it on request (and every night starts Pulser Monitor's night
scan, `pulser_night.py`; see `ReadMe_Lab Assistant_Full.txt`):

- **It is built as its own program.** `build_config.json` lists `remote_launcher.py`
  under `extra_exes`, so Dev Tools' Builder shows it as an expandable line under
  **Diagnostic** with its own tick box: ticking Diagnostic ticks the listener too, and
  unticking it afterwards is how you rebuild only one of the two. It lands in its
  **own** `dist\Lab Assistant\vX.Y.Z\` with its own version — it can be
  built without the app, and a version folder of Diagnostic holding only the listener
  would be a version of the app that is not the app. ~13 MB, one self-contained file
  (`--onefile`), with a copy of `notify_provision.dat` beside it because in its own
  folder it cannot borrow the app's. It has a console window on purpose: that window
  is the only sign the listener is alive, and closing it is how you stop it.
- From source it is `pythonw.exe remote_launcher.py` — it is deliberately Qt-free and
  imports only `alerting.WebexNotifier`, so it stays a lightweight background process.
- **Paths when frozen**: `APP_DIR` comes from `cpva_api.get_app_dir()` (the exe's
  folder, not the temporary folder Windows unpacks a one-file bundle into), so
  `monitor_config.json` and `notify_provision.dat` are found beside the exe where the
  build puts them. Without that the listener would report "not configured" on a PC
  where it is configured perfectly well.
- It reuses the bot token, the room marked **Listen for commands** and the command
  allowlist from `monitor_config.json` / `notify_provision.dat`, so there is only
  one bot identity to manage.
- Command: **`/run`** in that room — tagged, like every other command in a room with
  other people in it: `@Diagnostics /run`. (`/rundiagnostic`, the older spelling, is
  still accepted.) The sender must be in `webex_command_allowlist` (when the
  allowlist is non-empty), otherwise the bot replies that they are not allowed.
  (Fixed 2026-08-19: this listener used to compare the whole message with
  `/rundiagnostic`, so the tag Webex writes into the text made it never match — the
  command looked ignored in exactly the kind of room where the tag is compulsory.
  The mention is now stripped first, as `monitor_tab` already did for its own
  commands, and only the first word has to be the command.)
- **What `/run` starts**: the newest built version under `C:\Dev\dist\Diagnostic`
  (`v1.0.7`, `v1.0.8`, …) — those folders carry their own libraries in `_internal`,
  so nothing needs installing for one to run. Version folders are ordered as numbers,
  not as text, so `v1.0.10` correctly beats `v1.0.9`. A folder with no `.exe` in it is
  skipped rather than shadowing the working version below it. Only when there is no
  build at all does it fall back to the app's own `.py` beside the listener, run with
  `pythonw` — either `main.py` in the source folder or the entry copy the builder
  leaves in a version folder (`Diagnostic v1.0.7.py`, matched by the version in the
  name; every other module of the app sits there too and must not be picked instead).
  Frozen, that fallback needs a real Python on `PATH`: `sys.executable` is then the
  listener itself, and starting the app with it would only relaunch the listener.
- **It also arms monitoring** for that launch, by setting
  `DIAGNOSTIC_START_MONITORING=1` for the process it starts. This is per-launch only:
  the **Start monitoring on launch** setting is left alone, so opening the app by hand
  still behaves the way that checkbox says.
- **The "done" message waits for the truth.** The bot answers `▶️ Spouštím…` at once
  and then, on a background thread, watches for the app to report that it is actually
  tracking before it says `✅ Hotovo — Diagnostika běží a trackuje`. If the app comes
  up but monitoring does not arm, it says so and asks for the button; if nothing comes
  up within 240 s it reports the failure. The poll loop keeps answering meanwhile — a
  bot that goes deaf during a cold start looks exactly like a bot that has died.
- **Is it already running?** Answered from `%APPDATA%\Diagnostic\run_status.json`
  (`alerting.run_status_path`), written by `main.py` at startup and updated by
  `monitor_tab.toggle_monitoring`. That file, and not `diagnostic.lock`, is the meeting
  point: the app now starts either from the source folder or from a build under
  `C:\Dev\dist`, and a lock file beside the program would be a *different* file for
  each of them — so the watcher would miss a copy started the other way and open a
  second one. `diagnostic.lock` is still written and still read as a fallback, for a
  copy started by an older build.
- **It also sends the morning lunch reminder** while the app is closed (see "The
  morning lunch reminder" above). The check is the first job on its canteen timer;
  once today is decided it writes the date into `%APPDATA%\Diagnostic\okbase.json`,
  the same file the app reads, so if the app is started later that morning it
  does not send the message a second time — and the other way round. Each
  decision is one line in the listener's console ("lunch check for today: …").
- On the first successful poll it only takes a baseline of the room, so an old
  backlog is never answered; a failed poll does not reset that baseline.
- For autostart: `pythonw.exe "<path>\remote_launcher.py" --install-startup` drops a
  shortcut in the current user's Startup folder — per-user, so no administrator rights
  are needed. `--uninstall-startup` removes it. Nothing is installed unless asked.

---

### Reading vs. monitoring

Polling is independent of the **Start monitoring** button. PVs are read at the
configured poll interval from launch, so the table, the Value/Updated columns and
the graph always show live data. The button only arms the alerting side:
threshold evaluation, alert dispatch and the data watchdog.

While alerting is disarmed, the **State** cell keeps the real severity of the
reading but is painted dark red and prefixed with `⏸` (e.g. `⏸ ok`), and the
status bar reads `stopped (reading only)` — the value is true, nobody is watching
it. A row whose **On** box is unchecked still shows `off` as before.

### Edits take effect at once; the mouse wheel never changes a field by accident

- Saving new limits (double-click a limit cell), saving the PV editor, or picking
  a rule in a **Depends on** dropdown updates that PV's **State** cell, its limit
  cells and the graph's limit lines immediately — not at the next poll. Only that
  PV's row is redrawn; the rest of the table stays as it is. A new dependency PV's
  own value still arrives with the next poll.
- Number boxes, dropdowns and sliders react to the mouse wheel only after you
  have **clicked** them, and only while the pointer is over them. Moving the
  pointer away does not unselect the field: back over it, the wheel works again.
  Clicking another control ends it. Scrolling over a field you have not clicked
  scrolls the table or the page instead. This applies to every window of the
  program, the Settings dialog and the PV editor included.
- The Settings **Send test** buttons run in the background: the dialog stays
  usable while a test waits on a slow server, and the result appears below.
- The program's own startup splash never takes the keyboard focus and does not
  sit on top of other programs.

### Conditional limits, and the grace after they change

A PV may carry several sets of limits, each with a rule naming the dependency PVs
and the values they must have — `L3-SIS-KEY:HighPowerStatus = 1` and
`L3-TIMING-TIMING:SysRate = 0.2`, for instance. Every poll re-picks the set in
force (`_match_profile`): the first rule whose conditions all match, otherwise the
Global set. The **Depends on** dropdown shows which one won (`Automatic (0,2 Hz)`)
and can pin one — or Global — unconditionally.

The trap is what happens the instant a rule changes hands. The band is swapped
immediately; the measured value is still where the previous band left it and needs
minutes to arrive. A chiller switched on in the morning is the plainest example:
DA4's water sits at ~20 °C, `PumpON` goes to 1, the band that applies while it
runs asks for 10.8–12.0, and it takes ten minutes of perfectly correct cooling to
get there. Without a hold that start-up alarms every single day.

What set this off was the opposite end of the same day — 31.08.2026, and worth
writing down because the messages looked like the rule switch and were not. The
archive for DA4: the rate was 0.2 Hz and high power on all afternoon, so the
tight band was in force and 11.2–11.5 °C sat comfortably inside it. At 19:01:40
the setpoint was let go (11.4 → 15.0) and at 19:05:08 the chiller was switched
off (`PumpON` 1 → 0, `ProcessStatus` "Digital StartStop switched. 0(off)"). The
temperature rose past 12.0 with the running band **still in force**, the settle
window expired, and an ALARM went out at 19:10:35. Twelve seconds earlier high
power had gone off, so the rule stopped matching, the Global 7–24 band took over,
14.1 was fine again and `[OK] Recovered` followed at 19:13:05.

So there were two faults, and they needed two different fixes. Nothing had changed
hands before that alarm — the grace below cannot help with it. The band has to stop
applying when the chiller stops running, so on 01.09.2026 every chiller rule gained
`L3-UTIL-CHL03-00N:PumpON = 1`: on DA1–DA4 in place of the hall state, which the
shot-rate condition already covers, and on Helium and Utility beside it, since there
the hall state was the only dependency and dropping it would have let the tight
running band apply all night whenever the pump happens to run. The same pass gave all
four DA rules the same shot-rate window, 3.0–3.5 — DA1 asked for exactly 2.3 and
DA2–DA4 for 2.0–3.0, so at the real 3.3 Hz none of them had ever matched, and every
chiller quietly ran on the global limits whenever the machine ran fast.

And with `PumpON` in the rule, the band now changes hands twice a day at exactly the
moments the temperature is furthest from it, which is what the grace is for.

The review of 18.11.2026 found that none of this was actually in force. The shared
list still had the old rules (no `PumpON`, 2.3 and 2.0–3.0 Hz) and was corrected that
day — the archive reports the rates as exactly 0.2 and 3.333333, so the windows are
now 0.1–0.3 and 3.0–3.5. Worse, the program itself never saw `HighPowerStatus`,
`LowPowerStatus` or `PumpON`: they are written only when they change, the poll took
the average of the last minute, and a minute with no reading gave "no value", so
every rule on them failed and the Global limits applied nearly all the time. A
dependency PV now keeps its newest reading, however old, until a new one arrives.

The limits editor also refuses a set whose four numbers are out of order (alarm
low ≤ warn low ≤ warn high ≤ alarm high), naming the row — the same check `/change`
makes. Source pressure had warn high 0.09 above alarm high 0.01, so its warning
could never fire; it is now 0.009.

So `_check_limits_change()` runs on every poll, right after the set in force is
picked and before the evaluator is called:

- the set is reduced to a **key made of the four bounds**, not of the rule's
  position in the list, so a second rule with the same numbers, or an edit to an
  unrelated rule, is not a change — while an edit that really moves a bound is;
- when the key differs from last pass, `grace_until_ns` is set to now +
  `rule_change_grace_minutes` (Settings → **Hold after a rule change (min)**,
  default 20, 0 = off) and the change is logged with the time the hold expires;
- while `rt.in_grace()`, `_on_poll` does not call the evaluator at all for that
  PV — no debounce, no settle window, no reminders, no recovery;
- if **nothing had been announced yet** for the current episode
  (`alert.first_notified_ns == 0`), the alert state is reset to OK as well.
  Without that, a settle window opened under the old band would resolve against
  the new one after the hold and produce an "all clear" for an alarm nobody ever
  saw — the same noise from the other end;
- an episode that **was** announced is left alone, so its recovery still goes out
  once the hold expires. Somebody was told; they have to be told it ended.
- the first poll after launch never opens a hold (there is nothing to have
  changed from), and a PV with no conditional rules never opens one at all.

What that must not do is hide where the value actually sits. So during the hold
`PVRuntime.display_level()` reports the **raw severity** rather than the held
alert state — the State cell paints amber/red exactly as it would otherwise — and
the **Alarm status** cell reads `new limits → HH:MM` with a tooltip saying which
set took over and until when nothing will be raised. `/status` and `/alarms` add
`— limits just changed, held until HH:MM` to the line for the same reason.

It is a delay, not an amnesty: a value still outside the new band when the hold
expires goes through the ordinary debounce and settle and alerts then — a chiller
switched on and still at 14.5 °C three quarters of an hour later is not cooling,
and that is worth a message. `testing\test_rule_change_grace.py` covers all of it,
including the morning start-up with the hold off (so the reason for the feature
cannot be quietly removed) and the 31.08. evening, which it asserts still alarms,
because that one is the missing `PumpON` dependency and not this.

### "Not updating" — a PV that answers but is not live

The data watchdog only fires when *every* PV goes silent. A single PV can fail in
a much quieter way: the archiver keeps answering, but it has no newer reading to
give, so the number on screen is minutes or hours old. Nothing else in the
monitor notices: it sits inside its limits and looks like a beautifully steady
reading, or sits outside them and alarms every 30 minutes on data that is days
old.

Each poll therefore also asks one question: **is a new reading arriving?** The
answer is the timestamp of the newest archived sample. Older than the limit
(derived from the poll pacing — two sample windows or three poll intervals,
whichever is longer, never under 5 minutes — so it needs no setting of its own)
and the PV counts as not updating.

**A value that simply does not change is not a fault.** There used to be a
second half to this check: a PV serving *exactly* the same number for longer
than `frozen_after_minutes` (2 h) was taken for a dead sensor, on the reasoning
that a working sensor's noise always moves the last digit. Measured on the DA1
chiller (`L3-UTIL-CHL03-001:Temp`, 13 Sep 2026) that reasoning is simply wrong:
a sample arrives every ~0.7 s, the sensor reports whole tenths of a degree, and
the chiller is regulated well enough to stay on one tenth for 40–125 minutes at
a time. The result was `[WARNING] DA1 Chiller — PV NOT UPDATING, value unchanged
for 2 h 0 min` on a perfectly healthy chiller, followed by an `[OK] Recovered`
once it drifted a tenth, several times a night. That half was removed on
16 Sep 2026 together with its setting, its extra history pre-fill and
`alerting.detect_frozen()`. While readings keep arriving, the PV is live —
however steady the number is.

What it looks like:

- **State** cell reads `not updating` on its own dark-teal background — it
  outranks ok/warn/alarm, because a limit verdict on an old reading means
  nothing. It is shown for PVs with **On** unchecked too, since a PV that has
  stopped being archived is worth seeing whether or not it may raise alerts.
- **Value** and **Updated** turn italic: still the last known reading, no longer
  a live one. Their tooltips say how old it is.
- The status bar gains `⚠ N not updating`.
- `/status` and `/alarms` list it with the reason; such a PV is reported in
  `/alarms` as the data fault it is, not as whatever its old reading scores
  against the limits.
- With **`frozen_alert_enabled`** on, one notification goes out when a PV stops
  updating and one when readings start arriving again — never repeated, because
  this is a data fault, not a value excursion. Losing the data entirely does
  *not* count as recovery (that is the ordinary no-data state).
- A threshold alert raised on such a PV carries `⚠ but this PV is NOT UPDATING
  (…)` in its reason, so a Warning/Alarm message can no longer read as a fresh
  measurement.

A PV that is archived only now and then on purpose would be flagged for ever, so
**Edit PV** has *"Report this PV as not updating when no new readings arrive"* to
opt out per PV (`frozen_check`), and Settings has the global switch
(*"Flag PVs whose readings stop arriving"*) and the alert switch.

### "Rising fast" — the chiller early warning

The limit alerts react to *where* a value is, after a settle window (7 min) and
a stability hold (120 s). For a chiller losing its cooling that is far too late.
On 4 Nov 2026 DA3 Chiller (`L3-UTIL-CHL03-003:Temp`) left its 11.6 °C set point
at ~12:25 and climbed ~1.4 °C per 5 min to 25 °C by ~13:15; the first message
came at 25 °C. Its normal drift that day was ~0.02 °C per 5 min.

So a PV with a **set point PV** (`PVConfig.setpoint_pv`, Edit PV → *"Set point
PV"*) is also judged on *how fast* it moves away from that set point. Each poll,
from the raw readings in `PVRuntime.history`, `alerting.fast_rise_check` takes
the median of the last 60 s ("now") and the median of the 60 s ending 5 min
earlier ("then") — medians, so a single stray reading (the Utility Chiller's
one-sample 29.9 or 10.0) moves neither. It fires when

- now ≥ set point + **`rise_above_sp_c`** (1.0 °C), and
- now − then ≥ **`rise_per_5min_c`** (0.3 °C, ~15× the natural drift, ~5× below
  the 4 Nov ramp),

on two polls in a row (`RISE_CONFIRM_POLLS`). One WARNING goes out at once — no
settle, no stability hold — reading e.g. *"RISING FAST — 12.7 DegC is 1.1 DegC
above the set point 11.6 DegC and rose 0.8 DegC in the last 5 min. Cooling may
be lost. Alarm limit: 25.0 DegC."* After 5 min without the rule holding
(`RISE_QUIET_S`) one OK message *"Rise stopped — now …"* follows. Never repeats.
Replayed on the 4 Nov shape it fires at 12:29:30, at 12.7 °C.

Silent by design:

- **a fall**, however fast (08:55 on 4 Nov: 17.2 → 11.6 °C) — only a rise means
  lost cooling;
- **a set point move** (3.3 Hz → 0.2 Hz, 9 → 11.6 °C): the value moves *toward*
  the set point, never above it;
- **the evening shutdown**: it always starts with TempSP = 15 °C, then the
  chiller is switched off around 13–15 °C. While the set point is at
  **`rise_shutdown_sp_c`** (15 °C) or higher (`RISE_SHUTDOWN_TOL` 0.25 °C below
  counts too), nothing is judged.
- **the morning switch-on** (11 Dec 2026): pump on at 12:15, 18.5 → 13.8 °C,
  bounce back to 15 °C, set point 15 → 11.7 at 12:23, down to 10.6 and settled
  at ~11.6. The old rule said "RISING FAST — 14.8 is 3.1 above 11.7" at 12:23:47:
  the bounce (measured while the set point was still 15) got compared with the
  new set point. Two holds now:
  - nothing is judged for `RISE_WINDOW_S + RISE_AVG_S` (6 min) after the set
    point changes by more than `RISE_SP_CHANGE_TOL` (0.05 °C) — the 5-min-old
    reading belongs to the old set point;
  - nothing fires while the value is still below where it was within the last
    `RISE_COOLING_S` (15 min) — a 1-min median that much higher (by
    `rise_per_5min_c` or more) means it is still cooling down from a warm start
    (`fast_rise_check(..., cooling_s)`).
  Replayed on the real archive at 40 poll timings: old rule 35 messages, new 0;
  the 4 Nov failure is still announced at ~12:29.
- an unknown set point (never read yet).

The set point is fetched with the poll like a gate PV (`_gate_pv_names`). It is
archived only on change, so the poll window usually holds none of it; the
archiver's extra sample from before the window lands in the graph pairs, and
`_note_setpoint` keeps the newest of them, held forward in `_setpoint_values`.

The PV list lives on the share, so the six chillers (`L3-UTIL-CHL03-001…006:Temp`)
get their `…:TempSP` from `PVConfig._read_setpoint_pv` when their stored entry
has no `setpoint_pv` key yet. Once saved the key is present, so an emptied box
stays empty. Settings has the switch (*"Warn when a value rises fast above its
set point"*, `rise_alert_enabled`) and the three numbers. Snoozed PVs hold it
like every other alert; its send result is tagged `rise:<pv>` so it never
overwrites the PV's **Alarm status** cell.

### "Not refreshed" — the program itself stopped reading

Everything above is about a *value* being wrong or dead. This is about the
program being stuck. A poll that goes out and never comes back leaves the table,
the graph and every chat answer exactly as they were at the last pass that
worked — and nothing about a screen full of last-known values says they are
last-known. Asked `/status` from a phone, it would keep replying `ok` for hours.
The wedge that produced this (an in-flight flag that a lost pass leaves True for
ever) is self-healed in `_start_poll`, but self-healing silently is not enough:
while the cure is running, what is on the screen is still out of date and has to
say so.

`_check_refresh_health()` is that heartbeat. It runs on the poll tick *and* on
the Webex listener tick — two independent clocks, so whichever is still running
notices the other being stuck — and compares now against `_last_poll_ok_ns`, set
only where a pass actually lands (`_on_poll`). The limit (`_refresh_limit_s`) is
Settings → **Mark as not refreshed after (min)** (`refresh_alarm_minutes`,
default 3.5 min), so whoever is on call decides how patient the marking is. What
Settings cannot do is ask for less than the program needs to unstick itself: the
wedge watchdog writes a lost pass off after five intervals and starts a fresh
one, so a shorter limit would flag every stall that is already curing itself.
Anything below five poll intervals plus half a minute is therefore raised to it.

When it trips:

- the status bar leads with `⚠ NOT REFRESHED (last read HH:MM:SS)`, ahead of the
  frozen count and the memory figures — while it is true, none of them mean
  anything;
- a red band appears above the graph (a plain label, not text drawn into the
  figure, so it survives every redraw and cannot upset the blitted crosshair);
- every **State** cell reads `not refreshed`, with a tooltip naming the time the
  values actually come from;
- **nothing is sent to the chat yet.** It used to announce the stall the moment
  it saw it and then its recovery, once each. In practice the wedge watchdog
  cures the stall seconds later, so the pair arrived together and told nobody
  anything — the screenshot that ended that version had them one second apart.
  For a short stall, what the fault is worth is the marking, not the message.

A stall that *lasts*, though, is the opposite case: it is not curing itself, no
limit is being watched while it runs, and somebody reading a phone has no way to
know the numbers are frozen. So a second, much longer wait —
Settings → **Say it in the chat after (min)** (`refresh_alert_minutes`, default
30 min, 0 = never) — sends exactly one message when it passes, and one more when
reading resumes (`_send_refresh_alert`, tagged `refresh`, no plot: the picture
would be exactly as out of date as the numbers, which is the thing being
reported). The wait is floored at the marking limit, since the chat cannot be
told about a stall the program does not yet consider one, and like every other
alert it is only sent while monitoring is armed. `_refresh_alert_sent` keeps it
to one message however often the check runs — and it is measured from the last
completed read, not from when the marking went on, so "30 min" means half an
hour of no data.

And every reply the bot gives carries it:

- `/status` opens with one short line — `⚠ NOT REFRESHED — last read HH:MM:SS,
  N ago` (`_refresh_note_short()`) — *above* the values, because the first line
  is the one that gets read on a phone, and ends with `Values read at HH:MM:SS
  (N ago)`, which it carries even when all is well so "when was this read" is
  never a guess;
- each PV line reads `[not refreshed — …]` in place of `[ok]`;
- `/alarms` will not answer "✅ No PVs currently in warning/alarm" while the
  values are old — that is a claim about the present, and it says instead that it
  cannot tell;
- a PV whose *own* newest reading has aged out is caught the same way, judged at
  the moment of asking rather than trusted from the last poll — when the poll is
  what stopped, the stored verdict is stale too. This respects the same per-PV
  opt-out as the "not updating" check.

Plotted graphs are checked as well. `render_chart_png()` compares the newest
point drawn against the end of the requested window and, past the limit, stamps
`NOT CURRENT — newest data …` into the corner of the picture and repeats it in
the covering message (a chat client may show the text before the image loads).
Only windows that were asked to run up to now are judged: a curve ending at the
right-hand edge of `yesterday 7-18` is what was asked for, not a fault. Alert
plots, whose window always ends now, are stamped by the same rule.

### Memory on a long uptime

This program is meant to be left open for weeks, and so is Lab Assistant. The
resource that runs out on a Windows PC kept up that long is not RAM but the
**commit limit**: RAM plus page file, promised across every running program. When
that promise is used up nothing new can start — programs fail to launch, dialogs
open empty — while Task Manager still shows free RAM. So both processes report it.

**In the window.** The right-hand end of the status bar carries, for example:

    mem 441 MB (RAM 116 MB)  ·  PC 27.2 GB/30.6 GB (89%)

- `mem` — the memory Windows has promised *this program* (its commit size), with
  the part actually resident in RAM in brackets.
- `PC` — how much of the whole computer's commit limit is promised, out of the
  limit. Past 90 % a `⚠` is appended; the answer is to close what is not needed or
  restart the PC. The status bar's tooltip says the same in one paragraph.

`/status` (whole list, not a named PV) ends with the same line plus the uptime, so
the health of the PC running the monitor can be checked from a phone.

**In the log.** Every 30 minutes the Log tab gets:

    Memory: this app 441 MB committed (116 MB in RAM), +23 MB since start.
    Whole PC 27.2 GB of 30.6 GB committed (89%), RAM 14.7 GB of 15.7 GB.
    Running for 6 d 4 h.

The series of those lines is the point: memory that rises and then settles is
simply what the program needs; memory that keeps climbing is a leak. The line is
also a heartbeat — half-hourly proof the program is alive through a day with no
alerts. The Log tab keeps its newest 20 000 lines and drops the rest, so the log
itself can no longer be the thing that grows.

Lab Assistant prints the same figures to its console at start and once an
hour. It is the process that accumulates the longest uptime, and that console
window is the only place it can report anything.

The figures come from Windows itself (`memstats.py`, via `ctypes` — no extra
package to install), so they match Task Manager's *Commit size* and *Memory*
columns for the process.

### What is shared and what is per-PC

Nothing has to be configured twice. Where each piece of configuration lives:

| Configuration | Lives in | Notes |
|---|---|---|
| PV list, thresholds, conditional rules, valid ranges, groups | scratch share, `Diagnostic\monitor_pvs_shared.json` | published on every change (2 s debounce), last writer wins, `.bak.json` keeps the loser |
| Poll pacing, debounce/settle, re-notify + trend behaviour, learn defaults, valid-range defaults, watchdog, "not updating" check, graph and alert-plot windows, picture resolution | same shared file, `settings` block | see `shared_settings_subset()` |
| Teams / Email / Webex incl. credentials | the build itself, `notify_provision.dat` | see below |
| Share location + timeout, resolved-root cache | this PC only, `monitor_config.json` | this is what points the PC at the share |
| Graph PV-list / legend placement | this PC only, `monitor_config.json` | a personal view preference; sharing it would reshuffle everyone's graph |

The shared file also keeps a full local mirror in `monitor_config.json`, so a PC
that cannot reach the share still starts with the last known list and settings
(read-only for the session — it will not publish, so it cannot overwrite the
group's config with a stale copy).

A shared file written by an older version has no `settings` block; the first
upgraded copy publishes its own settings once as the baseline and says so in the
Log tab.

### Muting channels and quiet hours

The channels' on/off ticks come from the build and are never saved, so a mute
written into them would be gone at the next restart. Mutes therefore live in
three settings of their own, kept on this PC only (not on the share, because the
channels are this PC's):

- `channel_off_until` — `/channels email off 4h`: channel → end time, or
  "forever". Holds every alert on that channel until then.
- `quiet_rules` — regular windows: channels, weekdays, a start with an end or a
  length, and what is held (`all`, `warnings` = warnings and reminders but not
  alarms, `reminders`). A window past midnight belongs to the day it starts on.
  Edited with `/quiet` in the chat or in Settings → Notification channels →
  **Quiet hours** (a row that cannot be read keeps the dialog open and says
  which).
- `quiet_rules_enabled` — **Apply the quiet hours below** in Settings, and
  `/quiet on|off` in the chat: off suspends every rule without losing them.

Every alert the monitor raises (limits, "not updating", "not refreshing", the
data watchdog) goes through one gate before it is sent; each channel that is
muted or in quiet hours is left out, and an alert with no channel left is not
sent at all. Each one is still logged, and written to `/history` as "held"
with the reason. Replies to chat commands, **Send plot now** and `/test` are
never held.

A snoozed PV (`/snooze`) is held the same way for all its alerts; the snooze is
saved with the PV and ends by itself. If the PV is still out of its limits when
it ends, one alert goes out then. `/ack` is memory-only and holds only the
reminders of the level that was acknowledged.

### Notification channels baked into the build

A freshly built .exe used to open with empty Teams/Email/Webex settings: the
credentials in `monitor_config.json` are DPAPI blobs tied to one Windows account,
so they are worthless to any other user or PC.

The channel settings therefore ship inside the build, in `notify_provision.dat`
(see `notify_provision.py`):

- `load_config()` applies the blob **over** the local config, so every copy
  alerts through the same accounts with no per-PC setup.
- `save_config()` strips those keys again, so the credentials never sit in a
  readable JSON next to the exe.
- Settings shows a read-only summary instead of the three channel sections; the
  **Send test** buttons still work, so the field can verify connectivity.
- `build_config.json` lists the blob in `extra_files`, so the builder copies it
  next to the exe (and forces `win32crypt` into the bundle). The Copy Manager
  then takes it along automatically: it deploys the exe, every `*.py`, and every
  other loose file in the version folder — subfolders are the one thing it does
  not copy.

To change a channel or rotate a credential: edit it in a source run (`python
main.py`), then re-bake and rebuild:

```
python notify_provision.py bake     # reads monitor_config.json, writes the blob
python notify_provision.py show     # what the blob currently carries
```

The blob is obfuscated, not encrypted — the program has to read it unattended, so
the key is in the code. It keeps credentials out of the UI and out of plain
config files; treat them as shared within the group and rotate them if a build
leaves the group.

---

### Dependencies

```
PySide6      GUI framework
numpy        numerical operations
matplotlib   plots
requests     CPVA API calls
urllib3      HTTP (SSL verification disabled for internal API)
pywin32      win32crypt — DPAPI encryption of stored credentials
```

`win32crypt` is imported lazily by `secrets_util.py`, so PyInstaller does not see
it on its own. It is forced into the bundle via `build_config.json` — check that it
is present in every build, because without it a stored secret silently decrypts to
an empty string and alerting stops working with no error.

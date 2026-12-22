# Diagnostic — STRUCTURE

> Verified against source: 2026-09-16 · `monitor_tab.py` 9132 L · `okbase_menu.py` 2948 L ·
> `alerting.py` 1117 L · `edge_cdp.py` 992 L · `chart_history.py` 888 L ·
> `remote_launcher.py` 765 L · `cpva_api.py` 585 L · `bot_commands.py` 567 L ·
> `main.py` 485 L · `shared_pvs.py` 364 L · `okbase_capture.py` 248 L ·
> `notify_provision.py` 238 L · `memstats.py` 187 L ·
> `secrets_util.py` 70 L ·
> tests: `testing/test_okbase_menu.py` 895 L · `testing/test_okbase_orders.py` 790 L ·
> `testing/test_monitor_frozen.py` 639 L · `testing/test_alerting.py` 490 L ·
> `testing/test_edge_cdp.py` 340 L · `testing/test_rule_change_grace.py` 332 L ·
> `testing/test_bot_commands.py` 243 L · `testing/test_stale_sso_cookie.py` 241 L ·
> `testing/test_signin_undecided.py` 196 L ·
> `testing/` 16 test files + `bench_long_plot.py`

PySide6 app: live PV monitoring and alerting off the CPVA archive, with a two-way
Webex bot. The **PV Monitor** tab is the program in practice.

User-facing documentation: `ReadMe_Diagnostic.txt` (short, the Launcher's **ReadMe**
button) and `ReadMe_Diagnostic_Full.txt` (detailed, the Launcher's **Details** button).
Shared infrastructure — paths, the build/deploy chain, where settings live:
`../INFRASTRUCTURE.md`.

## Modules

| Module | Role |
|--------|------|
| `main.py` | Entry point, window, splash, tabs, the run-status/lock files. **matplotlib is imported lazily** (`monitor_tab` inside `main()` after the splash) — on a cold file cache that import costs tens of seconds, and this way the splash paints first. |
| `monitor_tab.py` | The whole PV Monitor: table, graph, threshold/condition editing, Settings, share publishing, alert dispatch, Webex commands. |
| `alerting.py` | Alert state machine + the three notification channels; the Qt-free series check `classify_trend`; the run-status file. |
| `cpva_api.py` | Thin CPVA REST client, and `get_app_dir()` — every path in the program resolves through it. Also the shared request scheduler (`cpva_run_chunks`), the halve-on-refusal fetch (`cpva_fetch_samples_piecewise`, which hands each piece over rather than collecting it) and the 32 MB ceiling on a single answer. **No numpy in here**: `remote_launcher.py` imports `get_app_dir` from it and is built as its own always-on exe. |
| `chart_history.py` | Reading a long stretch of archive for a plot: measure how densely a channel is written, size the requests to match, condense every answer into per-point min/max/average as it arrives, and put into words what could not be read. Qt-free and matplotlib-free so it can be tested alone. See below. |
| `shared_pvs.py` | The PV list + shared settings on the scratch share. |
| `secrets_util.py` | Windows DPAPI encrypt/decrypt; `resolve_secret()` also understands `${ENV:NAME}`. |
| `notify_provision.py` | Bakes / reads `notify_provision.dat`, the channel settings shipped inside the build. |
| `bot_commands.py` | Grammar of the chat commands. Qt-free on purpose so it can be tested alone. |
| `okbase_menu.py` | The canteen menu behind `/food`: OKbase REST client, the `menu_cache.json` on the share, the `/food` word parser and the markdown it returns. Also the one owner of *reading a paste* (`read_paste`, `parse_curl`, `parse_cookies`, `describe_cookies`), so the script, the Settings dialog and the field all understand the same things. Qt-free and runnable alone (`python okbase_menu.py --check`, `--week`). |
| `edge_cdp.py` | The **Sign in with Edge** button: opens a visible Edge window on the OKbase page with a debug port and a profile of its own, waits for the person to sign in, and reads the cookies out of that window over the DevTools protocol. Includes a ~90-line websocket client because the stdlib has none. No new dependency, Qt-free, testable offline (`testing/test_edge_cdp.py`). See below. |
| `okbase_capture.py` | The same job as the Settings buttons, from a shell: reads a "Copy as cURL" (or `--edge`) and saves the sign-in, ids and request template. A script, not part of the app — the fallback for when the app will not start. Its parsing now lives in `okbase_menu`. |
| `memstats.py` | Windows memory figures via `ctypes` (no psutil): this process's **commit** and working set, and the PC's commit charge/limit. Used by the status line, the half-hourly log line and the listener's console. |
| `remote_launcher.py` | **Lab Assistant** (until Dec 2026 "Diagnostic Webex listener"): the always-on helper that starts the app on `/run`, answers `/ping`, `/pulser`, and `/food` while the app is closed. Built as its own exe (`extra_exes` in `build_config.json`). |
| `pulser_night.py` | Lab Assistant's nightly job: Pulser Monitor's `--night-scan` between 02:00 and 05:00, the Webex summary, `/pulser`. Qt-free. |
| `daypicker.py` | **Verbatim copy** of `Image Tools/daypicker.py` (the suite's calendar), used by the graph's "Set time window". Never edit it here: copy the master over it. `CSS Logger/testing/test_daypicker_sync.py` fails the moment the two differ. Loaded **by path** (`monitor_tab._import_daypicker`: frozen import first, then `spec_from_file_location` over the source folder, `_MEIPASS` and the exe folder) — a plain `import daypicker` would make the builder see one module name in several program folders. `build_config.json` lists it in `hidden_imports`. |
| `system_alerts.py` | `system_alerts.json`: the numbers and texts of the program's own two messages. Looked at at most every `RECHECK_S` (30 s). |
| `trips.py` | The trip record (21 Dec 2026). Qt-free: `Trip`, `TripRecorder` (episode start/end with debounce, merge of a quick return, worst value, time in Alarm, messages sent), `TripStore` (`trips.jsonl` append-only + `trips_open.jsonl` rewritten atomically, both beside the program, written through the monitor's writer thread), filters, per-PV statistics, per-day counts, CSV. See below. |
| `trips_tab.py` | The **Trips** tab: filter row (period / picked days / level / group / name), trips table, "Per PV" statistics table, per-day bar chart, CSV export. Reads only `MonitorWidget.all_trips()` and `_trips_version`. |

### Review of 8 Dec 2026 — what changed

Bugs:
- `okbase_capture.py` saved the sign-in through an undefined name (NameError on every save) — fixed.
- `/run` was answered by both the app and the listener; the listener is silent while the app has its commands on (`run_reply`). Two quick `/run`s started two copies — the launch is kept with a deadline (`launch_in_progress`).
- No single-instance guard — named mutex in `main.py`; the lock file carries `pid_start`, compared through `alerting.process_start_time` / `status_pid_alive`, so a reused PID is not "running".
- Webhook secrets in error texts — `alerting.redact_urls` before anything is stored; `*_webhook_url` keys added to `notify_provision.SECRET_KEYS`.
- A Webex broadcast stopped at the first failing room — per-room send, failed rooms reported in `failed_out`.
- `first_notified_ns` was cleared by an unannounced OK, losing a later "[OK] Recovered" — cleared only when an OK is announced.
- Spending a food code was read-merge-write without a lock — `okbase_menu` thread lock + lock file, re-read inside it.
- The listener marked the lunch reminder before sending it — marked after `post_text` returns True.
- Quiet Edge sign-in could leave an off-screen window that blocked the next one — `close_profile_edges()` in the `finally`; `--remote-allow-origins=*` dropped.
- `/food` in the listener ran on the poll loop (up to ~90 s) — own thread (`start_food_job`).
- `write_run_status` is atomic; pywin32 missing is logged instead of silently storing plain text.

Speed / stability:
- Learn reads through `cpva_fetch_values_reduced` with `cancel_fn`.
- `cpva_api` splits a request only on 500 / too large; after a timeout at most once. Whole-response deadline on the streamed read (`DOWNLOAD_DEADLINE_FACTOR` × the request timeout: a server trickling bytes could otherwise hold a pool slot for ever).
- Channel name lists (`_load_lists`): only the first load holds `_LOAD_LOCK` so the first polls wait for it; a later retry of a failed list (`_LIST_RETRY_S`, 600 s) runs on a daemon thread ("cpva-list-retry", one at a time via `_retry_running`) — with a proxy host down it took ~30 s and every poll sat on the lock for all of it.
- Log lines → `_LOG_QUEUE` + "log-file-writer" thread (`_log_flush` for tests); config and history writes → `_io_submit` "file-writer" thread (`_io_drain` on close and in tests); share backup inside the publish thread.
- `ARCHIVE_READ_WORKERS = 10` for backfill/older reads; `_older_sig` / `_backfill_sig` guards so a written-off read cannot clear the new read's in-flight flag.
- `_APP_CLOSING` event checked by long reads; `shutdown()` stops every timer.
- Alert pictures from memory: `_alert_memory` → `render_pv_png(memory=)` → `render_chart_png(datas=)`.
- `chart_history.probe_rate` runs in one pool.

Look:
- `_FitSpinBox` / `_FitDoubleBox` / `_FitIntBox` for every Settings number, the Learn row and the valid-range box; each such row ends in `addStretch`.
- `_GraphPVList.fit_names`: no elided names.
- `_TimeTickFormatter` shared by the live graph and the chat picture. `_fit_time_ticks` asks for at least half the ticks that fit (`minticks = maxticks // 2`): with 2, a two-day window on a narrow graph got only its two midnights.
- The PV table never leaves an empty strip at its right edge: `_fill_table_width` gives the leftover width to "Depends on" (never below its contents, `_dep_base_w`), re-run on a viewport resize (`_OnResize`) and whenever another column changes width (the filter hiding rows does that).
- `APP_STYLESHEET` QPushButton rule (light, dark ink).
- `_KeepColourWhenSelected` on State / Alarm status; `WARN_CELL_COLOR`.
- `_LightNavToolbar._icon` paints the artwork dark through `CompositionMode_SourceIn` for every QIcon mode.
- No "…" on buttons and menu entries; the X / Y range dialogs open with `open()`.

New:
- Listener: "Diagnostic is no longer running" once per crashed copy (`check_stopped`, `stop_reported`); `/ping` (`ping_text`); `/food skip [N|off]` (`okbase_menu.answer_food_skip`, `okbase_remind_skip_until`).
- App: resend queue (`RESEND_DELAYS_S` 60/300/900 s, failed channels and rooms only, `gave_up` history rows); `/failed`; morning summary (`digest_enabled`, `digest_hour`, `digest_sent_day`, `_digest_text`) and `/digest`.
- Graph: calendar time window (`_prompt_xrange` + `_picker_init`, quick 1 h / 8 h / 24 h / 7 days); alarm strip (`_note_states` → `_state_log` → `state_spans` → `GraphPanel._draw_state_strips`); copy / save PNG / save CSV (`_graph_png`, `csv_text`).
- Table filter row (`_apply_table_filter`, `_row_passes`).
- Tests: `testing/test_review_dec8.py`, `testing/test_listener_commands.py`.

### Dormant / leftover

- The History tab (`operation_history_logic.py`, waveplate drift on
  `MasterOperations.parquet`) was removed on 2026-10-07 — its input file had not
  been produced since 2026-06-29.
- `DataRepository/`, `RampingRepository/`, `builder_config.json`,
  `builder_state.json` — leftovers of the removed repository pipeline. Nothing in
  this folder reads them. The CPVA fetching and the ramping repository moved to **CSS
  Logger**; the pulser image check became **Pulser Monitor**.

---

## Data flow

```
CPVA archive (REST, https://10.78.0.57:8443)
  │    backup: L3 proxy .64/.65 via cpva_api._get_json_or_backup — only when
  │    CPVA cannot be reached (ConnectionError, 502/503/504), then CPVA skipped
  │    for CPVA_DOWN_S = 60 s; never on read timeout or 500 (the splitter's).
  │    Both gone → ArchiveUnreachable (not split). testing/test_cpva_backup.py
  │  + EXTRA_ARCHIVES (L3BT, FCT proxies): archive_of reads a channel there
  │    when that proxy lists it and CPVA does not; cpva_fetch_channels adds
  │    their names to the picker list
  │  cpva_api.cpva_fetch_samples()
  ▼
monitor_tab._PollWorker       every poll_interval_s, poll_max_workers at a time
       _BackfillWorker        fills the graph history from the archive
       _LearnWorker           derives thresholds from N days of archive
  ▼
PVRuntime.history ──► PVTableModel ──► GraphPanel
   (_SampleHistory: every archived reading, in numpy arrays)
  ├─ _check_limits_change        holds alerting after the rule in force changes
  ├─ alerting.AlertEvaluator     thresholds + debounce/settle + re-notify
  ├─ _update_frozen              "not updating"  (no newer reading for this PV)
  ├─ _check_fast_rise            "rising fast"   (well above its set point and
  │                              climbing — the chiller early warning)
  ├─ _check_refresh_health       "not refreshed" (this program stopped reading;
  │                              marks at once, notifies only if it lasts)
  ▼
alerting.NotificationHub ──► Teams webhook / SMTP / Webex rooms
                                    ▲
                                    └── _CmdPollWorker → bot_commands
```

---

## Configuration — three homes, on purpose

| What | Where | Why there |
|------|-------|-----------|
| PV list (thresholds, conditional rules, valid range, groups) + the `settings` block | scratch share, `Diagnostic\monitor_pvs_shared.json` | one authoritative copy; every machine agrees |
| Teams / Email / Webex incl. credentials | inside the build, `notify_provision.dat` | a DPAPI blob in a local JSON is worthless to any other account or PC |
| Share location + timeout, resolved-root cache, graph PV-list / legend placement | this PC, `monitor_config.json` | the first points the PC at the share; the last is a personal view preference — sharing it would reshuffle everyone's graph |
| Is the app up / is it tracking | `%APPDATA%\Diagnostic\run_status.json` | the app has two homes (source folder and a build under `C:\Dev\dist`); a file beside the program would be a *different* file for each, so the watcher would miss a copy started the other way |
| Legacy PID file | `diagnostic.lock` | fallback for a copy started by an older build |
| Canteen sign-in (`okbase_*`) | `%APPDATA%\Diagnostic\okbase.json` | one person's credentials on one Windows account, so neither the share (a DPAPI blob decrypts nowhere else) nor the build (it is not everyone's) will do. **Not** `monitor_config.json` either: that sits beside the program, and the program has several homes — every rebuild would arrive with no sign-in. Overlaid by `load_config()` and stripped by `save_config()`, exactly like the provisioned channels |
| The canteen menu itself | `%APPDATA%\Diagnostic\menu_cache.json` **and** `Diagnostic\menu_cache.json` on the share | the menu is not a secret, and the always-on listener — possibly on another PC — answers `/food` from it while the app is closed |

`monitor_config.json` also keeps a **full local mirror** of the shared list, so a PC
that cannot reach the share still starts with the last known configuration —
read-only for that session, so it cannot publish a stale copy over the group's.

`shared_settings_subset()` is the filter: everything the Settings dialog configures,
minus `SHARE_LOCAL_ONLY_KEYS` and minus `notify_provision.PROVISIONED_KEYS`. Unknown
keys are dropped, so a hand-edited or stale shared file cannot inject settings this
version does not understand. `DEFAULT_SETTINGS` is the single source of truth for keys
and defaults; `_migrate_settings` upgrades the old single-email / single-room schema.

`load_config()` applies the provisioned channels **over** the local settings;
`save_config()` strips them again (atomically, via `shared_pvs.write_json_atomic`), so
the credentials never sit in a readable JSON next to the exe.

---

## shared_pvs.py — the two constraints that shape it

| Function | Role |
|----------|------|
| `candidate_roots(override)` / `shared_file_for(root)` | the two share spellings, in a **fixed order** |
| `_first_reachable(roots, timeout_s)` | probes them **concurrently** but returns the first reachable entry **in that fixed order**, never whichever answered first — a machine that can reach both legs must always pick the same file |
| `resolve_root(override, cached_root, timeout_s)` | with the cache |
| `read_shared(path)` / `load_shared(...)` / `_load_shared_blocking(...)` | read + the bounded, threaded entry point |
| `write_json_atomic(path, obj)` | temp file + `os.replace` |
| `backup_once(path)` | `.bak.json` keeps the losing copy of a concurrent write |
| `write_shared(path, pv_dicts, settings, expect_mtime)` | publish, with a last-writer-wins mtime check |
| `SharedResult` | what was loaded, from where, and whether publishing is allowed |

1. **An unreachable UNC host takes ~48 s to fail a single `os.path.isdir()`.** Every
   entry point is bounded by a timeout and does its blocking work on a **daemon**
   thread: `concurrent.futures` workers are joined at interpreter exit and
   `QThreadPool` waits in its destructor, so a non-daemon thread stuck in that call
   would delay *shutdown* by 48 s.
2. **Writes are atomic**, because `load_config()` degrades a parse error to an empty
   PV list — a half-written shared file would silently look like "no PVs configured".

Publishing is debounced by `SHARED_WRITE_DEBOUNCE_MS` (2 s): `persist()` fires on
every checkbox click and an SMB write costs tens to hundreds of ms. The local
`monitor_config.json` is debounced too, by `LOCAL_WRITE_DEBOUNCE_MS` (400 ms,
`_flush_local_write`); `shutdown()` flushes it synchronously. `save_config` decodes
the provisioning blob once per session (`_PROVISIONED_KEYS`).

---

## alerting.py

| Symbol | Role |
|--------|------|
| `AlertLevel` (IntEnum) | ok / warn / alarm ordering |
| `Thresholds`, `AlertState`, `Notification`, `EvalConfig` | the state machine's data |
| `_raw_severity(value, thr)` | the bare verdict — **no hysteresis**, deliberately |
| `AlertEvaluator` | debounce count, settle minutes, re-notify cooldown, recovery notices, and the trend-paced reminders |
| `classify_trend(samples, now_ns, lookback_s, …)` | which way the value is heading → reminders speed up or slow down |
| `fast_rise_check(samples, now_ns, setpoint, above_c, rise_c, …)` | the chiller early warning: last-minute median ≥ set point + above_c and risen ≥ rise_c against the median 5 min earlier |
| `describe_reason`, `fmt_value`, `fmt_duration` | message text |
| `build_messagecard`, `build_textcard` | the Teams MessageCard payloads |
| `TeamsClient`, `EmailNotifier`, `WebexNotifier`, `NotificationHub` | the channels and the fan-out |
| `run_status_path` / `read_run_status` / `write_run_status` / `clear_run_status` | the file `remote_launcher.py` reads to know whether the app is up and tracking |
| `_resolve_secret(value)` | DPAPI / `${ENV:NAME}` indirection |

`WebexNotifier` both sends (text and PNG) and listens for commands.

### "Not updating" — is a new reading arriving?

`_update_frozen` asks one thing: how old is the newest archived sample for this PV?
Older than the limit (two sample windows or three poll intervals, whichever is
longer, never under 5 minutes — derived from the poll pacing, so it needs no setting
of its own) and the PV counts as not updating.

**A steady value is not a fault.** A second check used to sit here: a PV serving
*exactly* the same number for longer than `frozen_after_minutes` (2 h) was taken for
a stuck sensor, since "a working sensor's noise always moves the last digit".
Measured on `L3-UTIL-CHL03-001:Temp` (DA1 Chiller, 13 Sep 2026): a sample every
~0.7 s, whole tenths of a degree, one tenth held for 40–125 min — so a healthy
chiller was announced as `PV NOT UPDATING — value unchanged for 2 h 0 min` and
"recovered" a couple of hours later, all night long. Removed on 16 Sep 2026 with
`alerting.detect_frozen`, the `frozen_after_minutes` / `frozen_min_points` settings
and the extra history pre-fill that armed it. `testing/test_monitor_frozen.py` now asserts
the opposite (`test_a_steady_value_is_not_reported`).

The graph's history is therefore pre-filled to the visible window only
(`graph_window_minutes`), which is why the graph draws in ~2 s; nothing needs more
than that any more. Older data is fetched only on request (`extend_backfill`) — the
archiver caps a request at 1 h, so a wide pre-fill costs one request per hour per PV.

### "Rising fast" — the chiller early warning

Built on DA3 Chiller, 4 Nov 2026: 11.6 °C set point left at ~12:25, ~1.4 °C per
5 min up to 25 °C; the limit alerts (settle 7 min + stable 120 s, limit 25 °C) spoke
an hour late. `_check_fast_rise` (called after `_check_frozen_alerts` in `_on_poll`)
runs `alerting.fast_rise_check` on `PVRuntime.history` for every PV with
`PVConfig.setpoint_pv`: fires on `RISE_CONFIRM_POLLS` (2) polls in a row, one WARNING
via `_send_rise_alert` (tag `rise:<pv>`, snooze holds it), one OK "Rise stopped"
after `RISE_QUIET_S` (300 s) without it. Outside the limit state machine, like
"not updating" — no settle, no hold, no repeats.

- Settings: `rise_alert_enabled`, `rise_above_sp_c` (1.0), `rise_per_5min_c` (0.3),
  `rise_shutdown_sp_c` (15). A set point ≥ shutdown − `RISE_SHUTDOWN_TOL` = the
  evening switch-off (always TempSP 15 °C first) → nothing judged.
- Morning switch-on (11 Dec 2026 false alarm): nothing judged for 6 min after the
  set point changes (`PVRuntime.rise_sp_seen` / `rise_sp_changed_ns`,
  `RISE_SP_CHANGE_TOL`), and `fast_rise_check(cooling_s=RISE_COOLING_S)` (900 s)
  stays quiet while any 1-min median in that span is higher than now by the rise
  threshold — still cooling down after the switch-on.
- The set point PV is polled as a gate PV (`_gate_pv_names`). It is archived on
  change only; `_note_setpoint` takes the newest of the graph pairs (the archiver's
  sample from before the window) and holds it forward in `_setpoint_values`.
- `PVConfig._read_setpoint_pv`: a stored chiller (`L3-UTIL-CHL03-00[1-6]:Temp`)
  without the key gets its `:TempSP` — the list lives on the share, so this is how
  every copy gets it. A present key (even "") is kept.
- `testing/test_fast_rise.py` replays the 4 Nov shape (fires 12:29:30 at 12.7 °C) and
  the silent cases: slow drift, fast fall, shutdown, set point raise, unknown set
  point, one-sample spike. `testing/shot_fast_rise_settings.py` renders the controls.

### Conditional limits and the rule-change hold

`_match_profile(pv)` re-picks the threshold set in force on every poll: the first
profile whose `conds` all match the current dependency values, else the Global set;
`PVRuntime.dep_view` pins one by hand (`-1` = Global forced).

`_check_limits_change(pv, rt, now)` runs straight after, before the evaluator.
`_limits_key()` reduces the set in force to its four bounds — keyed on the numbers,
not the profile's index, so a duplicate rule or an edit elsewhere is not a change —
and a differing key opens a hold of `rule_change_grace_minutes` (Settings → "Hold
after a rule change (min)", default 20, 0 = off). While `rt.in_grace()`, `_on_poll`
skips the evaluator for that PV entirely; if the episode had announced nothing
(`alert.first_notified_ns == 0`) the `AlertState` is reset too, so the hold cannot be
followed by a recovery for an alarm nobody saw. An announced episode is kept, so its
recovery still goes out afterwards.

Why it exists: a chiller switched on in the morning. `PumpON` 1 puts the running band
(DA4: 10.8–12.0) in force while the water is at ~20 °C, and ten minutes of correct
cooling look like an alarm — every day.

**Not** what the 31.08.2026 19:10 messages were, though they looked like it. The
archive: rate 0.2 Hz and high power on all afternoon, tight band in force, Temp
11.2–11.5 — quiet. 19:01:40 `TempSP` 11.4 → 15.0; 19:05:08 `PumpON` 1 → 0 (chiller
off); Temp rises past 12.0 **with the running band still in force** → settle window
expires → ALARM 19:10:35. 19:10:17 `HighPowerStatus` 1 → 0 → rule stops matching →
Global 7–24 → `[OK] Recovered` 19:13:05. Nothing changed hands before that alarm, so
the grace cannot fix it: the band has to stop applying when the chiller stops running.
Done on 01.09.2026 — `L3-UTIL-CHL03-00N:PumpON = 1` is now a dependency of every
chiller rule (it is a change-only channel, but the archiver carries the last value
into an empty window, exactly as it does for `HighPowerStatus`, so it gates
reliably). On DA1–DA4 it *replaced* the hall state, which the shot-rate condition
already covers; on Helium and Utility, where the hall state was the only dependency,
it was *added* beside it — dropping it there would have let the tight running band
apply all night whenever the pump happens to run. The same pass widened the `3,3 Hz`
rate window to 3.0–3.5 on all four: DA1 asked for exactly 2.3 and DA2–DA4 for
2.0–3.0, so at the real 3.3 Hz none of them had ever matched.
`testing/test_rule_change_grace.py` holds both: the start-up with the hold off, and that
evening still alarming.

**Dependency PVs are held forward (18.11.2026).** The archiver does carry the last
value into an empty window — but as a sample *before* the window, which
`_avg_recent_numeric` keeps in the graph pairs and leaves out of the average. Until
18 Nov the gate value was that average, i.e. `None` for HighPowerStatus /
LowPowerStatus / PumpON nearly all the time, so every rule on them failed to match
and the Global limits were in force (plus a 20-min hold each time the key moved).
`_note_gate` now takes the **newest** reading of each gate PV from the pairs (same
rule as `_note_setpoint`), keeps the last known value when a pass brings nothing,
and runs for monitored gate PVs too, before any PV is judged. `_reevaluate_pv`
keeps the rule in force while a dependency is still unknown, so "not read yet" is
never a rule change. The shared list was corrected the same day: the archive
reports the shot rate as exactly `0.2` / `3.333333`, so the rules ask 0.1–0.3 and
3.0–3.5 (DA1 had 2.3–2.3, DA2–4 2.0–3.0 — the 01.09. widening never reached the
share), and PumpON = 1 is on every chiller rule (DA1–DA4 in place of HighPowerStatus:
the editor has two dependency slots). `testing/test_gate_hold_forward.py`.

**Limit order.** `ThresholdsEditor.order_problem()` runs `bot_commands.check_limit_order`
on every row before `ThresholdsPopup` / `PVEditDialog` save; out of order is refused
with the row named. (Source pressure had warn high 0.09 above alarm high 0.01, so
its warning could never fire.)

The hold must not hide the reading: `PVRuntime.display_level()` reports the raw
severity while it runs (State cell still paints amber/red), `_alarm_status_text()`
shows `new limits → HH:MM` with `_grace_tooltip()` behind it, and `_status_line()` /
`_cmd_alarms()` add `— limits just changed, held until HH:MM`.

### "Not refreshed" — the program's own pulse

`_check_refresh_health()`, run from both the poll tick and the Webex listener tick
(two independent clocks), compares now against `_last_poll_ok_ns` — set only in
`_on_poll`, where a pass actually lands. Past `_refresh_limit_s()`
(`refresh_alarm_minutes`, Settings → "Mark as not refreshed after (min)", default
3.5 min, raised to the floor of five poll intervals + 30 s when set below it —
the floor keeps the marking longer than the wedge write-off in `_start_poll`, so
a stall that self-heals never shows) the program is not reading:

| Where | What it shows |
|---|---|
| status bar | leads with `⚠ NOT REFRESHED (last read HH:MM:SS)` |
| graph | red banner above it (`GraphPanel.set_stale_note`) — a QLabel, not figure text, so redraws and the blitted crosshair are untouched |
| State column | `not refreshed` for every row (`PVTableModel.stale`) |
| chat | **nothing for the first half hour.** It used to announce the stall the moment it saw it and then its recovery; the wedge watchdog cures most stalls seconds later, so the pair arrived together and said nothing. For a short stall the marking is the point. Past `refresh_alert_minutes` (Settings → "Say it in the chat after (min)", default 30, 0 = off, floored at `_refresh_limit_s()`) `_send_refresh_alert()` sends one message — measured from the last completed read, once only (`_refresh_alert_sent`), monitoring-armed only, no plot — and one more when reading resumes |
| `/status` | one short line above the list (`_refresh_note_short()`), `[not refreshed — …]` in place of `[ok]`, and `Values read at …` in the footer (present even when healthy) |
| `/alarms` | will not say "all clear" on out-of-date values |
| plots | `render_chart_png(stale_after_s=…)` stamps `NOT CURRENT` on the picture and repeats it in the message; only for windows that end at now |

`_pv_stale_note()` does the same for one PV, judged **at reply time** rather than
trusted from the last poll — when the poll is what stopped, the stored verdict is
stale too. It honours the same `frozen_check` opt-out.

---

## monitor_tab.py

### Data model

| Class | Role |
|-------|------|
| `PVConfig` | one configured PV: name, display name, thresholds, conditional rule profiles, valid range, group, `frozen_check`, on/off |
| `PVRuntime` | its live state: kept readings (`history`, a `_SampleHistory`), last value, alert state, frozen info, and the rule-change hold (`limits_key`, `grace_until_ns`, `in_grace()`) |
| `_SampleHistory` | one PV's archived readings as two numpy arrays. Deque-compatible on the surface (`append`, `len`, `[0]`, iteration) so the tests that hand in a plain `deque` keep working; `arrays()` gives the graph a no-copy view. Bounded by time (`history_minutes`) and by a per-PV count (`HISTORY_ASSUMED_MAX_HZ`, `HISTORY_HARD_CAP`) |
| `PVTableModel(QAbstractTableModel)` | the table. `_alarm_status_text` / `_alarm_status_tooltip` / `_frozen_tooltip` produce the State cell, including the `⏸`-prefixed dark-red form used while alerting is disarmed |
| `PVListChoice` / `load_shared_pv_list(settings, local_pvs)` | share vs local mirror, and whether publishing is allowed |

### Workers (all `QRunnable` on a `QThreadPool`)

| Worker | Role |
|--------|------|
| `_PollWorker` | one poll pass: up to `poll_max_workers` PVs concurrently. The archiver call is I/O-bound HTTP, so a pass costs ~`ceil(N / workers) × per-request time`; too few workers make a pass overrun the interval, which skips ticks and makes the table lag. `_poll_done` drops a result of an older generation **without** touching `_poll_inflight` — clearing it there let a written-off pass un-flag the running one, and the next tick then threw that one away in turn |
| start-up order | the graph-window pre-fill (`_backfill_history`) is requested by `_request_backfill` and started from the end of the **first** `_on_poll`, once per session (`_history_seeded`): started alongside the first poll, its ~4 requests per PV queued in front of it and the table waited. Start monitoring no longer re-reads it |
| alert pictures | `_AlertWorker` renders under `_ALERT_PLOT_LOCK`, one at a time — several PVs alerting together each read 12 h and drew at 600 dpi side by side. A failed picture is logged (`plot_err`), the alert still goes as text |
| `_PollResult`, `_error_kind`, `_probe_network`, `_describe_cause` | a poll's result map also carries `kinds` (failure kind counts) and, when every PV failed, `probe` (TCP connect to archiver, L3 proxies, `LOGONSERVER`:389). `_check_data_watchdog` turns them into `_watchdog_cause`, appended to the Data connection ALARM/reminder |
| `_write_log_file` | every `_log` line also goes to `LOG_FILE` (`diagnostic_log.txt` beside the exe; `%LOCALAPPDATA%\Diagnostic` from source), rolled to `.1.txt` past 5 MB |
| `_BackfillWorker` | fills the graph history from the archive: `graph_window_minutes` at launch, up to `history_minutes` on "Load older data". Streams through `cpva_api.cpva_run_chunks`, reducing each answer with `_envelope` in the thread that received it and under `chart_history._MemoryGuard` — see *Every reading, not one per poll*. Also reads **older data** for a far-back X range (`full=True`: every hour, never sampled stretches, which would draw gaps that are not there) — see below. With `preview_s` > 0 (older data: `OLDER_PREVIEW_S`) it reads newest hour first (`plan_tasks(newest_first=True)`) and emits `partial` snapshots (`_assemble`) that `_on_older_partial` puts in `_older_preview`; the graph draws that in place of `_older` until `_on_older` lands and clears it |
| `ensure_view_loaded` / `_on_older` | when the graph's X range is set (axis dialog, toolbar zoom/pan) or `graph_window_minutes` exceeds `history_minutes`, the part older than the live history is read regardless of "History kept", up to `OLDER_MAX_DAYS` back, one missing stretch at a time. Held apart in `MonitorWidget._older` (≤ `OLDER_MAX_POINTS` per PV, reduced as read; four days of 31 PVs ≈ 20 MB) because the live history keeps pruning to its own span. `GraphPanel._series` puts it in front of the history, sharing the point budget by time; a blue note over the graph shows the progress. A read that brings nothing is not retried by itself (setting the range again retries) |
| `_LearnWorker` + `compute_baseline(v, warn_k, alarm_k)` | derive thresholds from `learn_days_default` days of archive; `_BatchLearnController` drives it for many PVs |
| `_ChannelsWorker` | the archiver's channel list for the PV browser |
| `_AlertWorker` | dispatch, off the UI thread |
| `_ChartWorker` + `render_chart_png` / `render_pv_png` / `_fetch_chart_data` | the PNG a chat `/plot` returns — 8 × 4 in at the `chart_dpi` setting (Settings → "Picture resolution (dpi)", default `CHART_DPI` = 600, so 4800 × 2400 px, ~300 kB, 0.25 s to draw; it was 110 until 16 Sep 2026 and broke up as soon as anybody zoomed in on a phone). One picture at a time overrides it with `/plot …; 300dpi`. `_chart_dpi(dpi)` resolves and **clamps** the figure — it arrives from a chat command or a hand-edited settings file, and 0 or 20000 dpi must never reach matplotlib. `testing/bench_chart_dpi.py` has the measured cost of every dpi from 110 to 1200; `testing/test_plot_dpi.py` checks the option, the resulting pixel size and the clamping. X labels are **horizontal**, date over time, at most 8 ticks (`AutoDateLocator(maxticks=8)`) — `fig.autofmt_xdate()` used to tilt them 30°, and the time line is dropped when every tick lands on midnight. The archiver half lives in `chart_history.py`; `_fetch_chart_data` is the seam the tests replace (`testing/shot_chart_axis.py` renders the axis at five window lengths from canned readings) |
| `_CancelToken` | the switch behind `/cancel`. Set on the UI thread, read in the worker and inside `cpva_fetch_samples_chunked(cancel_fn=…)`, so the chunks not yet fetched are skipped. `MonitorWidget._chart_jobs` holds the tokens of the plots still running; a cancelled worker dispatches **nothing**, and `render_chart_png` sets `out_info["cancelled"]` so "no data in that window" and "you took it back" stay different answers |
| `_MeIdWorker`, `_CmdPollWorker`, `_TextReplyWorker` | the Webex bot loop |
| `_SharedWriteSignals` / `_shared_write_job` | the debounced share publish |
| `_MenuSignals` / `_menu_job(sig, settings, mode)` | the canteen menu, `mode` = `load` (saved copy) / `fetch` (read OKbase) / `ping` (keepalive). **A plain daemon thread, not the pool** — it writes the share, and a pool job stuck on a dead host would move the 48 s stall to app shutdown |

### Dialogs and editors

`ThresholdsEditor` / `ThresholdsPopup`, `PVBrowserDialog`, `PVEditDialog`,
`GroupsDialog`, `_LearnParamsDialog`, `EmailContactsWidget`, `WebexRoomsWidget`,
`SettingsDialog`, `_AxisRangeDialog`, `_AxisDateRangeDialog`.

`_webex_mention_hint()` is not decoration: it is written on screen in **both** places
the Webex settings can appear — the editable group box (source run) and the read-only
provisioned-channels summary (deployed build) — because in a provisioned build the
editable box is hidden, and that summary is the only place a deployed user can read
the mention rule.

`_NoWheelMixin` + `_NoWheelSpinBox` / `_NoWheelDoubleSpinBox` / `_NoWheelComboBox`:
the wheel must not change a control the pointer merely hovers over. The real gate
is the app-wide `_WheelGuard` in `main.py` (`install_wheel_guard`, same rule as
the other programs): a spin box / combo / slider answers the wheel only after a
CLICK (or Tab) and only while the pointer is over it. Moving the pointer away
does not disarm it; losing focus to another control does (focus going to its
own popup list or to another window does not). Otherwise the notch goes to the
scroll area behind. Scroll bars are left out.
`hasFocus()` alone was not enough — a combo keeps focus after a pick, and a dialog
hands its first field focus on opening.

**Edits apply in place.** `_reevaluate_pv` (limits in force + State verdict, shared
with `_on_poll`) runs at once after a limit edit, a PV edit or a "Depends on" pick;
`_apply_pv_edit` then repaints only that PV's rows (`PVTableModel.refresh_pvs`),
rebuilds only its dropdown (`_rebuild_dep_combo`) and calls `graph.refresh_data()`.
`model.reset()` is kept for structural changes (name/group/subgroup, add, remove,
collapse). `_refresh_dep_combos` only restyles a dropdown whose pinned state changed.
`PVTableModel.data()` uses pre-resolved role/flag constants (`_R_*`, `_F_*`): PySide's
short names (`Qt.DisplayRole`) cost ~2.5 µs per lookup, which made a whole-table
repaint ~280 ms; now ~45 ms for 31 PVs.

### GraphPanel

| Piece | Role |
|-------|------|
| `_GraphPVList(QListWidget)` | the fixed, scrollable list of drawn curves left of the plot: a `_swatch_icon` (colour, dashed for pressure) + the display name, full PV name in the tooltip. `mouseMoveEvent` / `leaveEvent` / `_pv_at` drive the hover |
| `_on_pv_hover` → `_apply_hover` → `_apply_highlight` | hovered curve at double width, the rest faded to 12 %. The repaint is deferred until the pointer settles — dragging down the list crosses every row, and one full canvas redraw per row is what made the highlight feel sticky. `_pointer_on_list()` guards it: a missed leave event or a PV that dropped out of the plot would otherwise leave **every** curve faded, i.e. an apparently empty graph |
| `_panel_sig` | last list contents; a redraw that changed nothing does not rebuild (and so does not drop) the rows, so hovering survives the 1 s refresh |
| view signature | the shape of the last full redraw (curves, units, axes, placement). `refresh_data()` compares it: unchanged means the existing lines only need their new samples pushed in, which skips rebuilding axes, legend, side list and layout on every poll |
| legend | auto / a fixed corner / outside the plot (extra right margin carved out, so it can never cover data) / hidden / a dragged position. The frame is always opaque. **The list and the legend are alternatives**: picking a placement switches the list off, switching the list on suppresses the legend. `graph_pv_panel`, `graph_legend_loc`, `graph_legend_anchor` — local-only |
| graphs side by side | `_unit_groups` splits the units on screen into graphs (one row, `sharex=True`, so a time zoom moves all of them); `_ensure_graphs` keeps the axes while the count is unchanged. `self._graphs` = [{ax, extra twins, units}], `self.ax` = the first graph's left axis (chat `/yaxis`, pinned view). One crosshair line per graph, value box only in the graph under the mouse. Single-PV view is always one graph. `graph_split` ("one"/"units"), `graph_unit_slot` {unit key: graph number} — local-only |
| Y ranges / pinned zoom | keyed by **unit** (`_extra_yaxis`, `_user_view[2]`), not by axis position, so a range stays with its unit when the graphs are rearranged |
| grid lines per unit | `_grid_wanted`: the unit's own switch (`graph_grid_units`), default on for a graph's left axis, off for a right-hand one; right-hand axes draw dotted horizontal lines only. Switched on the drawn figure without a rebuild |
| `_fit_layout` | room tight_layout() does not see: right-hand axes pushed outward (width measured off the drawn tick labels), the gap between graphs, an "outside" legend |
| `_LightNavToolbar(NavToolbar)` | the matplotlib toolbar |

The side list exists because matplotlib re-picks a "best" legend corner on every
redraw — the legend visibly jumped from corner to corner while data came in.

### Every reading, not one per poll

Until 23 Sep 2026 the graph held **one number per poll**: the mean of the last
`avg_last_n` readings. An operator reported the Utility Chiller dropping to 10 °C in
CS Studio while Diagnostic drew 19.2 °C at the same minute. Both were right about
their own data:

- `L3-UTIL-CHL03-006:Temp` is written ~1.09×/s and took **five** values all that
  morning — 10.0, 19.9, 20.0, 20.1, 29.9. There is no 19.2 in the archive.
- It dropped to 10.0 three times, for **one reading** each: 09:09:51, 11:47:18 and
  11:54:20 (that last one twice in the same second).
- 24 twenties and one ten over 25 is 19.6; 23 twenties and two tens over 25 is 19.2.
  Replaying the poll over the real archive reproduced the drawn curve exactly:
  19.544, 19.560, 19.200.

So the number on screen was an artefact of the averaging, and no setting could have
recovered the dip — it had already been averaged away before the graph saw it.

Three things had to change together, because any one alone still loses the dip:

1. **The poll keeps what it fetches.** `_avg_recent_numeric` already downloaded the
   whole `sample_window_s` and threw all but `avg_last_n` readings away; it now also
   returns the in-range `(times, values)`. No extra network traffic — the readings
   were always being paid for.
2. **The history can hold them.** `_SampleHistory` (two numpy arrays) replaced the
   `deque` of tuples: ~16 bytes a reading instead of ~120, i.e. ~32 MB rather than
   ~235 MB for twelve hours of the PVs monitored today.
3. **The drawing keeps the extremes.** `_envelope` splits the series into equal-count
   columns and emits each column's minimum and maximum in the order they happened,
   rather than keeping every n-th reading. At 1 Hz over 12 h a column is ~55 readings
   wide, so even thinning kept one of 55 and the dips fell in the other 54. A
   one-reading dip is its column's minimum by definition, so it cannot be lost.
4. **The live graph draws average + band (16.11.2026).** `GraphPanel._series_bands`
   reduces with `_envelope_bands` to (time, mean, lo, hi) columns —
   `GRAPH_BAND_COLUMNS` (500) per Graph window, up to `GRAPH_BAND_MAX_COLUMNS` for
   longer histories. `_plot_one` draws the mean as the curve and `_draw_band` a
   `fill_between` band plus two thin edge lines (the edges keep a one-column spike
   visible and make `relim` include it — autoscale ignores filled areas).
   `_curve_bands` / `_snap_range` run parallel to `_curve_rows` / `_snap_series`;
   `refresh_data` updates them in place via `_update_band`. The dips are now on
   the band's lower edge, not on the line; `_envelope` still reduces older data.
   Tests: `testing/test_graph_bands.py`.

Rendering the real 23 Sep data through both paths is the proof, and both pictures are
kept: the envelope draws all three dips at 10.0, the old stride thinning draws a flat
band whose minimum is 18.8.

```
python testing/capture_chiller_dips.py      re-capture the fixture from the archive
                                            (already committed; needs the network)
python testing/shot_graph_spike.py          graph_spike_envelope.png  — the dips
python testing/shot_graph_spike.py --stride graph_spike_stride.png    — the control
```

Both runs assert before they save — the drawn minimum, the cursor readout at the dip's
timestamp, the last x value, and that the tick labels still read as wall-clock times.
That last one is the guard worth keeping: `_series` hands matplotlib plain floats now,
so without `ax.xaxis_date(...)` the ticks would silently come out as bare numbers on an
otherwise perfectly plausible picture.

**Alerting was deliberately not touched.** The thresholds still see the same
`avg_last_n` average, on the same rhythm, with the same settle / stability / cooldown /
grace windows. A sub-second dip is therefore visible on the graph and still sends no
message — the 7-minute settle window is there precisely so transients do not wake
anybody, and the operator chose to keep it.

Two consequences worth knowing:

- `classify_trend` is fed from `history`, so it now sees raw readings rather than
  per-poll averages. It re-averages inside its own overlapping windows and only scales
  the re-notify reminder rhythm — no state machine, no debounce, no settle. It is
  handed `_history_since(...)` rather than the whole buffer, or it would walk 12 h of
  readings on every poll of every alarming PV.
- A skipped poll pass used to cost one graph point; with raw readings it would cost a
  hole nothing ever fills. The next pass therefore reaches back to the last stored
  reading, capped at `POLL_GAP_MAX_WINDOWS`. The widened stretch reaches the graph
  only: `avg_from_ns` keeps the average, `n_rejected`, `last_ts` and `last_raw` on the
  configured window, because `n_rejected` feeds the error string and the bad-data flag
  and widening it silently would have changed alerting.

### Reading vs monitoring

Polling is independent of **Start monitoring**. PVs are read from launch, so the
table and the graph are always live; the button arms only threshold evaluation, alert
dispatch and the data watchdog. `toggle_monitoring` also updates `run_status.json`, so
`remote_launcher.py` can answer "is it tracking".

The data watchdog (`_check_data_watchdog`) works in episodes, so a flapping
archiver does not post an ALARM/OK pair every few minutes: ALARM after
`alarm_after_minutes` of unbroken failure (and at least `fail_polls`
fully-failed polls), a reminder every `remind_hours` while still failing, and
the OK only after `ok_after_minutes` with no fully-failed poll (a failure
inside that wait restarts it silently). For `quiet_after_ok_hours` after an
OK a new outage is only logged; one outlasting that window alarms.

Those numbers, and the title and text of both self-messages ("Data
connection", "Values not refreshing"), come from `system_alerts.py` /
`system_alerts.json` beside the program — not from monitor_config.json, which
the program rewrites on every save and so cannot be hand-edited while it
runs. `system_alerts.current()` re-reads the file when its mtime changes;
`ensure_file()` writes the defaults on the first run, seeded with any old
`data_watchdog_*` numbers from monitor_config.json. Both messages go through
`_send_system_alert`, which builds a `brief` AlertPayload (title + reason
only) unless `show_details` is on. Pinned by
`testing/test_data_watchdog_episode.py`.

### Staying up for weeks

This app and `remote_launcher.py` are meant to be left running, so anything that
grows per poll is a leak with a deadline. What the OS runs out of first is not RAM
but the **commit limit** (RAM + page file, promised across all processes): at 100 %
Windows can no longer start anything, with free RAM still showing in Task Manager.

- **Shown**: `_update_status` appends `memstats.short_line()` — this process's commit
  size, its working set, and the PC's commit charge/limit — with a `⚠` at
  `MEM_WARN_PCT`. The tooltip explains both figures; `/status` carries the same line.
- **Recorded**: `_log_memory` writes the fuller wording plus the growth since launch
  every `MEM_LOG_INTERVAL_MS` (30 min). That series is the evidence — memory that
  settles is normal, memory that climbs is a leak. It is also a heartbeat: a line
  every half hour through a quiet spell.
- **Bounded per plot**: the one thing that ever emptied this machine's memory was not a
  slow leak but a single `/plot` — see *The 24 GB plot* under `chart_history.py`. The
  half-hourly log line could not have caught it: `MEM_WARN_PCT` watches the **PC's**
  percentage, and 24 GB inside one process was still only ~75 % of the limit.
- **Bounded**: `LogWidget.MAX_LINES` (20 000) caps the Log tab, which otherwise grew
  for as long as the window stayed open. `PVRuntime.history` is bounded twice — by
  time (`history_minutes`) and by a per-PV sample cap — and `_log_memory` prints what
  it actually comes to every half hour, with a one-off warning above
  `HISTORY_TOTAL_WARN_BYTES` (256 MB). Measured 23 Sep 2026: the 31 monitored PVs are
  written 45.4 readings/s between them, so 12 h is ~2.0 M readings — **~32 MB** as
  two numpy arrays, against ~235 MB had they stayed Python tuples in a deque.
- **Fixed leak**: every worker dispatch makes a `_*Signals` object parented to the
  widget, and a parented `QObject` is only destroyed with its parent — so all of them
  stayed alive. Measured at **~3 KB each**, i.e. ~0.5 GB of commit per week at a 10 s
  poll plus the 5 s Webex poll. Each dispatch site now does
  `sig.done.connect(sig.deleteLater)` **before** connecting the result handler:
  `deleteLater` is queued, so the handler still receives its payload and the object
  goes away afterwards. New worker dispatches must keep doing this.

### Repeat message per PV and the trip record (21 Dec 2026)

- `PVConfig.repeat_minutes` (None = the Settings reminder interval, now 60 min by
  default; 0 = never). Set in the Edit PV dialog, "Repeat message" row; choices are
  `alerting.REPEAT_CHOICES`, worded by `alerting.repeat_text`. Passed to
  `AlertEvaluator.evaluate(..., cooldown_minutes=)`. A PV with its own interval
  gets it exactly (no trend speed-up / slow-down); recovery messages are unchanged.
- Trips are recorded **always**, armed or not, from `PVRuntime.live_level` in
  `_on_poll` → `_note_trip` (before the monitoring gate). Frozen readings and
  the rule-change grace are skipped; a PV that is disabled or loses its limits
  closes its trip. A poll with no reading (`level`/`value` None) changes nothing,
  so a PV that stops answering keeps its trip open. A trip back on OK is not
  written at once: `_trips_tick` hands it over only after `KEEP_OPEN_S` (15 min),
  so the "Recovered" message is still counted (and a quick return within
  `MERGE_S`, 2 min, re-opens the same trip). `_trips_save` appends finished ones
  and rewrites the open list when it changed or every `TRIPS_OPEN_SAVE_NS` (5 min).
  `shutdown` saves with force.
- At start `_trips_init` restores open trips; one older than `RESUME_MAX_GAP_S`
  (30 min) is closed with the note "program was not running".
- A message really sent (`_launch_alert_worker`) bumps the trip's message count
  via `trip_rec.note_message(tag)`.
- `_trips_version` changes whenever the recorder reports a change (`dirty`: a trip
  started, ended, got worse or got a message); the Trips tab
  rebuilds only then, otherwise it just refreshes the ongoing durations (5 s, only
  while visible).

---

## bot_commands.py — the grammar

Two structural separators, and only two, because a PV name may contain spaces:
`,` between **items** (PV names), `;` before **options**.

| Function | Role |
|----------|------|
| `parse_command(text)` → `ParsedCommand` | verb, items, options. Raises `CommandError` with a human message |
| `parse_time_spec(spec, now_ns, tz)` → `TimeRange` | `12h` / `90m` / `2d` / bare hours, `7-18`, `22-6` (crosses midnight), `today`, `yesterday`, `yesterday 7-18`, `15.8. 7-18`, `2026-08-15`, **and a range between two points: `1.1. 9:00 - 1.9. 12:00`, `1.1. - 1.9.`, `yesterday 21:00 - now`**. A window running past now is cut off and the reply says `(so far)`; a bare `15.8.` means the most recent 15 August |
| `parse_yaxis_spec(spec)` | `y 15-35` / `y auto` |
| `parse_plot_options(options, now_ns, …)` → `PlotOptions` | the `/plot` option list, including `detail` and `dpi` |
| `parse_dpi_spec(spec)` → `int | None` | `300dpi` / `300 dpi` / `dpi 300`, range `DPI_MIN…DPI_MAX` (50–1200). Tried **before** the time parser: a bare number there is a window in hours, so `300dpi` must not reach it |
| `split_query` / `rank_pv_match` / `search_pvs(pvs, q)` | PV name matching — tokens, AND, any order, ranked; a fragment is a filter, not an error (see below) |
| `LIMIT_FIELDS` / `limit_rows(pv)` / `parse_limit_field` / `parse_change_answer` / `looks_like_answer` / `check_limit_order` | the `/change` listing and its answers — see below |
| `parse_until` / `until_text` / `mute_live` / `FOREVER` | how long a `/snooze` or `/channels … off` lasts: `2h`, `until 8:00`, `until tomorrow 8:00`, `forever` |
| `parse_quiet_rule` / `quiet_rule_active` / `hold_applies` / `quiet_rule_text` / `channel_hold_reason` | quiet hours and channel mutes — whether an alert may go out over one channel now |
| `parse_channels` / `parse_days` / `days_text` / `parse_pacing` / `PACING` / `is_yes` | the smaller pieces of the same commands |
| `bot_tag(bot_name)` / `mention_help(bot_name)` / `mention_help_full(bot_name)` | the two-sentence tag reminder at the top of `/help`, and the `/help mention` page. Built rather than constant, because they have to carry the bot's real name |
| `COMMAND_HELP` + `help_topic(name)` / `command_help(name)` / `help_topics()` / `is_mention_topic(name)` | the long help for one command, behind `/help plot`. Aliases (`dpi`, `alerts`, `abort`, `y`, `watchdog`, `limits`, `times`, …) map onto the fifteen pages; `/food` and `mention` are deliberately absent from the dict, the first so `okbase_menu.FOOD_HELP` stays the single copy, the second because its page needs the bot name. `monitor_tab._cmd_help_topic` is the seam that hands both over and answers an unknown topic with the list |

### The two-endpoint range

`parse_time_spec` tries the single-window forms first (`_parse_single_window`) and only
offers text they refuse to `_parse_range`; if that fails too, the **first** message is
the one raised. That ordering is what makes the addition safe: `7-18`, `22-6`,
`15.8. 7-18` and `2026-08-15 7-18` never reach the new code, and the `-` inside an ISO
date never has to be told apart from the `-` between two endpoints.

`_parse_range` tries every `-` in the text as a split point and takes the first one
where both sides parse as `[date] [time]` **and at least one side carries a date**. That
last condition is the whole safety net: without a date on either side the text is an
ordinary clock window, which the older parser already owns.

Three rules worth knowing:

- a side with no date takes the other side's date (`15.8. 9:00 - 22:00`);
- a side with a date but **no time** means the whole of that day, so `1.1. - 1.9.` ends
  at midnight after 1 September — the label still says `1 September, to the end of the
  day`, because nobody types `1.9.` expecting to read `2. 9. 00:00` back;
- a bare `5.9.` normally means the *most recent* 5 September, which for the far end of a
  range would land a year before the near end; when that happens the year is moved
  forward (`1.9. - 5.9.` typed on 2 September means the days that follow).

Refused: a range that ends before it starts (never silently rolled forward a day the way
a clock window is), one entirely in the future, and anything over three years.

### PV name matching — a fragment is a filter

`split_query` / `rank_pv_match` / `search_pvs` are the house PV
search rules (the Image Slider's `cpva_client` is the reference, copied here because
Diagnostic does not import it): words separated by spaces, commas or `*` are tokens,
AND-matched anywhere in the display name or the PV name, in any order, ranked
exact → field → prefix → inside-field → anywhere. The typed word order changes
neither the hits nor their ranking. The "Add PV — browse channels" dialog
(`_apply_filter`) ranks with the same `rank_pv_match`.

`monitor_tab._find_pvs` wraps it (an exact name still wins alone) and
`_resolve_pvs(items, expand=True)` turns each comma-separated item into **every** PV
it matches, order kept, duplicates dropped. So `/list plfe`, `/status plfe` and
`/alarms plfe` answer about the whole PLFE group and say how many of the configured
PVs that is; before 16 Sep 2026 `/list` ignored its argument and answered with all
31 PVs, and `/status plfe` answered `'plfe' is ambiguous`. Only a fragment matching
**nothing** is an error. `_find_pv` (single) is kept for `/graph`, which can show one
PV or all of them, and it lists the candidates when it is handed a group.

The mention Webex writes into the text is stripped in `monitor_tab._on_commands`
before parsing — by slicing at the first `/` for a command, and by
`_strip_mention` for a `/change` answer, which has no slash to slice at.

### /help is one line per command

The cheat sheet is read on a phone standing at the machine, so `_cmd_help` gives each
command **one line**: what it takes, and the single condition that would otherwise
catch somebody out. It had grown to several screens twice — the full catalogue of time
windows, six lines on `/plot`, and forty on ordering lunch — and both times the fix was
the same: move it to the `/help <command>` page that already exists for it. The time
windows are now `/help time` (`_HELP_TIME`), tagging is `/help mention`, and ordering
lunch is `okbase_menu.ORDER_HELP` reached through `/help food`, which `FOOD_HELP`
already ends with. `testing/test_help_topics.py` holds the ceiling as a test
(`HELP_MAX_CHARS`) and fails if `pin:` reappears in the cheat sheet.

### Changing a limit from the chat — /change and /undo

`/change` is the only command that asks a question and waits, and the only one that
writes a monitoring rule.

- **The listing.** `limit_rows(pv)` numbers the Global four (`alarm_low`, `warn_low`,
  `warn_high`, `alarm_high`, in number-line order, the same order the Thresholds editor
  shows its columns in) and then four per entry of `pv.profiles`. So a chiller with a
  rule per shot rate has twelve. `monitor_tab._change_listing` renders them, marking the
  one in force with `_match_profile` / `_limits_label` and printing the current value
  above, so a wrong number is visible before it is typed.
- **The session.** `MonitorWidget._change_pending` maps sender e-mail → `_ChangeSession`
  (PV name, the rows **as printed**, when). The rows are kept rather than recomputed so
  an edit made in the window meanwhile cannot silently retarget a number. No timer, no
  thread, nothing on disk; it expires after `CHANGE_SESSION_TTL_S` (15 min), is dropped
  by `/cancel` and replaced by the next `/change`. Deliberately **not** dropped by other
  commands — looking the value up with `/status` before answering is normal.
- **The mention trap.** A bare `6 15` in a room never reaches the bot at all, so the
  listing spells the tag out and offers `/change 6 15`, which is an ordinary command and
  always arrives. `_on_commands` resolves the sender and the allowlist **before** it
  decides what a slash-less line is, then asks `_is_change_answer`; that needs both a
  live question from that sender and a line `parse_change_answer` accepts, which is what
  keeps ordinary conversation out of the limits.
- **Validation the window does not do.** `check_limit_order` refuses a value that would
  put the four bounds out of order, judging the whole answer at once so a two-bound line
  is legal together or not at all; nothing is written on a refusal. A bound outside
  `valid_min…valid_max`, one the value is already the wrong side of, and a cleared bound
  are said out loud but applied — the operator may well mean them.
- **Writing.** `_limit_set` puts the one number straight onto the `PVConfig` or the
  profile dict, deliberately **not** through `ThresholdsEditor.apply_to`, which rebuilds
  the whole profile list out of table cells. Then `model.refresh_all()` and `persist()`,
  like `/enable`. Everything runs on the GUI thread, so there is nothing to lock.
- **Alerting.** Nothing touches `PVRuntime`: `_check_limits_change` keys the grace on the
  four numbers, so a chat edit gets the same 20-minute hold a rule switch does, and an
  alarm nobody was told about is cleared, for free.
- **`/undo`** — see the undo stack below.

Not answered by `remote_launcher.py`: the standalone listener never reads the PV list,
so `/change` and every command in the next section only work while the app is open.

### Running notifying from the chat (20 Oct 2026)

Everything about *who is told what* can be done from the chat; grouping stays
window-only. The parsing is all in `bot_commands` (Qt-free), the commands are
`MonitorWidget._cmd_*` methods dispatched from `_handle_command`.

| Command | Method | Writes |
|---|---|---|
| `/add <name>` | `_cmd_add` → `_add_named` | new `PVConfig` (alerting off, no limits, no group) + `PVRuntime`, `_backfill_one` fetches its graph span |
| `/remove <pv>` | `_cmd_remove` → `_answer_remove` | `_drop_pv` (runtime, `_gate_values`, open questions about it) |
| `/rename <pv>; <name>` | `_cmd_rename` | `display_name`; `graph.refresh_combo` now restores the selection by `currentData` (the archive name), so a rename keeps it |
| `/rules`, `/rule <pv>; …` | `_cmd_rules`, `_cmd_rule` → `_rule_edit` | `gate_pvs`, `profiles`; conditions through the window's own `_parse_cond`; a refusal restores the snapshot, then `_apply_pv_edit` |
| `/snooze`, `/unsnooze` | `_cmd_snooze`, `_cmd_unsnooze` | `PVConfig.snoozed_until` (ns or `bot_commands.FOREVER`) + `snoozed_by` — saved and shared with the PV |
| `/ack` | `_cmd_ack` | `PVRuntime.acked_level/_by/_ns` — memory only |
| `/channels`, `/quiet` | `_cmd_channels`, `_cmd_quiet` | settings `channel_off_until`, `quiet_rules`, `quiet_rules_enabled` — `SHARE_LOCAL_ONLY_KEYS` |
| `/pacing` | `_cmd_pacing` | the `bot_commands.PACING` settings; `_settings_changed` rebuilds the evaluator |
| `/history`, `/test`, `/settings` | `_cmd_history`, `_cmd_test` (`_TestWorker`), `_cmd_settings` | — |

**Questions.** `_ChangeSession` now carries a `kind`: `limits` (the `/change` listing),
`add` (numbered archive names in `choices`), `remove` (waits for `ano`/`ne`,
`bot_commands.is_yes`, which deliberately does not take `ok`). `_is_change_answer`
and `_answer_change` dispatch on it, so a bare line, a tagged line and `/add 2` /
`/remove ano` / `/change 6 15` all reach the right question; `kinds=` keeps
`/change` from answering an `/add` question.

**The undo stack.** `_undo_stack` holds up to `UNDO_DEPTH` (20) `_UndoStep`s. A step
keeps only what its change touched — `pv_fields` {PV name: {field: value before}},
`settings` {key: value before}, `added` names, `removed` (index, `to_dict()`) — so
undoing a limit change does not roll back an unrelated edit made in the window since.
`_LIMIT_KEYS` / `_RULE_KEYS` are the field sets; `gate_pvs` in a step is what tells
`_cmd_undo` to redo the dependency dropdown. `/ack` is not a step.

**The alert gate.** In `_on_poll` the evaluator still runs every pass; only the
note is filtered. `_pv_hold_reason` holds everything while snoozed and the
reminders of an acknowledged level; `_hold_alert` logs it and records a snooze
debt (`PVRuntime.snooze_owed`), which `_settle_snooze` pays with one alert when the
snooze has ended and the PV is still not OK. `_expire_snooze` clears a finished
snooze. An acknowledgement is cleared the moment `rt.alert.level` differs from it.
Then `_launch_alert_worker` — the single path of every automatic alert, frozen,
refresh and watchdog ones included — asks `_channel_plan`, which runs
`bot_commands.channel_hold_reason` per active channel (manual mute first, then the
quiet rules if `quiet_rules_enabled`). The worker gets `only=` and
`NotificationHub.dispatch(…, only=)` skips the rest; with nothing left it is not
started and the PV's Alarm status reads `held (quiet)`. Tag `manual` (Send plot
now) bypasses the gate; bot replies never go through it.

**Quiet rules** are dicts (see `parse_quiet_rule`). `quiet_rule_active` anchors a
window to the day it starts on and looks back as many days as the window is long,
so `fri 22:00-06:00` covers Saturday 03:00 and a `2d` window reaches Sunday.
`hold_applies` judges a recovery by the level it recovers from, so `warnings` lets
an alarm's all-clear through. Settings → Notification channels has
`QuietRulesWidget`, plain text cells read back through the same
`parse_quiet_rule`; a row that does not parse keeps the dialog open.

**History.** `_history_add` appends a JSON line to `HISTORY_FILE`
(`bot_history.jsonl` beside the program) and to the `_history` deque; past
`HISTORY_TRIM_AT` lines the file is rewritten from the deque (`HISTORY_KEEP`).
Kinds: `alert`, `held`, `failed`, `change` (with `who`), `test`.

---

## chart_history.py — reading months of archive for one picture

The archiver has **no server-side averaging** (`count=` is accepted and ignored on this
server), so the only way to know what a channel did over six months is to read it. What
it refuses is a *response that carries too many readings* — measured somewhere above
~110 000 — not a long time range. A channel written once every ten seconds answers a
whole day in one request; a shot-energy channel does not manage two hours.

Asking for it an hour at a time, one channel after another, took **40 minutes for two
channels over 180 days**. The same question now takes about four.

| Step | What it does |
|------|--------------|
| `probe_rate(pv, start, end, …)` | up to **five** one-hour slices spread across the window (both ends included), run together, highest rate taken. Returns a `RateProbe`, not a bare number, because *how* it failed matters — see below. One probe is a coin flip on a facility that runs in shifts: a window starting at 03:00 on a Sunday would measure a rate a hundred times below the Tuesday-afternoon one, and every weekday request would then be refused. Never more than a quarter of the window is spent probing, the slices never overlap, and below a 6 h window it is skipped entirely |
| `plan_chunk_span(rate, …)` | how long one request should cover, aiming at 60 000 readings and snapped to a round span (1 min … 24 h). A chiller at ~3 700 readings/h gets 12 h, so 180 days costs **360 requests instead of 4320** |
| `plan_span_for(probe, …)` | the same, but from a `RateProbe`, so **"measured zero" and "could not measure" are told apart**. A quiet channel that answered still gets whole-day requests; a channel nothing could be learned about gets the 1 h span that is safe for anything |
| `_MemoryGuard` | asked before every request whether the read may go on: the caller's own cancel switch, plus this program's committed memory against `MEM_OWN_CEILING_BYTES` (4 GB) and the PC's against `MEM_PC_CEILING_PCT` (92 %). Latches — a read abandoned for memory never resumes — and sets `report.stopped_low_memory`, which `describe_fetch` turns into words |
| `plan_tasks(…)` | full coverage when it fits the request budget (600), everything when `detail` is set, otherwise one span-long stretch out of each of ~300 evenly spread buckets. The stretch touching the end of the window is always asked for **first** — the freshness stamp reads the newest reading, and a channel that is perfectly up to date must not be stamped `NOT CURRENT` because its last request happened to be scheduled last |
| `_BinReducer` | folds each answer into ~900 points along the curve (kept at 900 when the picture went to 220 dpi) — count, sum, min, max, and the summed reading time — **in the thread that received it**, then drops it. A 60 000-reading answer is ~20 MB of dictionaries; collecting them all first is what runs the machine out of memory. `numpy` throughout: 98 000 readings condense in 0.03 s |
| `describe_fetch(…)` | the words for the chat reply and the stamp for the picture |

### The 24 GB plot, and the three limits that came out of it

On **2026-09-02** a 180-day plot froze the laptop: Windows' `Resource-Exhaustion-
Detector` (System log, **event 2004**, one every 5 minutes) names the process, and it
named `Diagnostic v1.1.2.exe` at 18.9 GB climbing to 23.9 GB of a 31.3 GB commit limit.
Three separate things had to be wrong at once, and all three are worth remembering
because each looked reasonable on its own:

1. **A rate of zero meant two different things.** Every probe hour of that window came
   back empty, `plan_chunk_span(0)` returned the *largest* span it had, and whole days
   were then asked for of a channel that is anything but quiet. Ignorance was planned
   as if it were a measurement. `plan_span_for` is that one line.
2. **Splitting made each answer smaller, not the result.** `cpva_fetch_samples_split`
   returns `left + right`: an oversized request is refused, halved, and every piece is
   *kept*, so a day of a busy channel costs the same memory however finely it is cut.
   With ten requests in flight that is where the gigabytes came from.
   `cpva_fetch_samples_piecewise` hands each piece to `on_piece(start, end, samples)`
   and forgets it, so a range now costs what its **largest piece** costs.
   `cpva_run_chunks` re-cuts the `ChunkTask` to each piece's own bounds, so the
   read-coverage bookkeeping stays right; anything collecting results must key them by
   `(index, start_ns)`, since one planned request can arrive as many pieces.
3. **Nothing capped an answer.** `resp.content` held whatever the archiver agreed to
   send. `_http_get_json` now streams and abandons the download past
   `MAX_RESPONSE_BYTES` (32 MB), raising `ResponseTooLarge` — which
   `cpva_is_splittable_error` treats exactly like the archiver's own refusal, so the
   existing halving and `span_hint` machinery corrects the plan by itself.

Why 32 MB: a reading is not a number and a timestamp. It carries severity, status,
quality and a `metaData` block — measured **345 B on the wire and ~1.7 KB in RAM once
parsed**, a five-fold expansion. 32 MB is ~93 000 readings (~160 MB parsed), above the
60 000 a request is planned for and just above the archiver's own ~110 000 refusal, so
an ordinary plot never trips it and a wrong plan cannot cost more than ~1.6 GB across
ten workers. `SPLIT_MAX_DEPTH` is 8, not 4: four halvings only get a whole-day request
down to 1.5 h, which a busy channel still cannot answer, and the chunk was then given
up on and left a hole in the picture.

`_MemoryGuard` is the backstop behind all three, not the fix — if a plan is wrong in
some way nobody foresaw, the plot abandons itself, draws what it read, and says so.

### Three kinds of blank, and why they are worded differently

A gap in the curve can mean three things, and they look identical on the picture:

- **read, and the archiver holds nothing** — `bin_read_ns > 0`, `bin_count == 0`;
- **could not be read** — the request failed; `bin_read_ns` stays 0 and `failed_ns` grows;
- **never asked for** — sampling skipped that stretch; also `bin_read_ns == 0`, but
  `n_chunks_failed` is 0.

Reporting the second as the first is the failure this module exists to prevent: the old
code answered all three, and a crash, with `No archived data in that window`.

### Numbers that were measured, not guessed

Against `L3-UTIL-CHL03-001:Temp` on 2026-09-02:

| | |
|---|---|
| one request, 12 h ≈ 49 k readings | 1.3 s HTTP, 0.64 s JSON, **0.03 s** to condense |
| one request, 24 h ≈ 99 k readings | **9.3 s** HTTP — the server falls off a cliff, which is why the target is 60 k |
| 6 / 10 / 16 / 24 requests in flight | 66 / 91 / 99 / 87 k readings per second — it saturates, so `plot_max_workers` is 10 and more would not help |
| 180 days, 2 chillers | 255 s, 26 M readings, 83 % of the window |
| one reading | **345 B** on the wire, **~1.7 KB** in RAM once parsed |
| 180 days, 1 chiller, after the size ceiling | 360 requests, 186 s, 16 M readings, 100 % of the window, **+269 MB** peak memory |
| the same read over 7 days | +178 MB peak — memory follows the request size, not the window |

`plot_max_workers` is also kept well below `poll_max_workers` on purpose: a plot can now
run for minutes and shares both the archiver and the 64-connection pool with the live
poll. Let it take too many and a poll pass overruns its interval, which posts a
*"not refreshed"* alert to everyone — an alarm caused by drawing a graph.

### What the picture looks like

A window short enough to hold every reading (≤ 20 000) is drawn exactly as it always
was: one step curve through the readings. A longer one is drawn as the average of each
point, with a shaded band and thin edge lines from its lowest to its highest reading.
The edge lines matter: a one-off excursion lands in a single point, and a single point of
pale fill is one invisible pixel — which is exactly the reading somebody is looking for
in a six-month plot. Above three curves the bands are left out (they turn to mud) and the
caption says so.

---

## okbase_menu.py — the canteen menu behind `/food`

Qt-free, `requests` only, and **nothing in it raises**: every function that touches
the network or the disk returns a value plus an error string, the same discipline
`alerting.WebexNotifier.send` follows. A broken portal must cost a menu, not the bot.

| Symbol | Role |
|--------|------|
| `parse_menu(payload)` | `{'2026-08-27': [Meal, …]}` out of whatever the portal returned |
| `session_from_password(user, pwd, …)` / `session_from_cookie(cookies, …)` | the two ways in; `is_signed_in()` probes `/rest/app-info/serverovy-cas`, which answers 401 while signed out |
| `parse_cookies(text)` | a whole browser `Cookie:` line, one `JSESSIONID=…` pair, or a bare id. Keeps **every** cookie: a remember-me cookie among them is what lets `/rest/authentication/remember-me` mint a new session, so the paste outlives many session timeouts |
| `filter_candidates(...)` / `retarget_filter(...)` / `fetch_menu(...)` | the request bodies to try, the stored one re-pointed at today's dates, and the POST that keeps whichever worked |
| `fetch_weeks(session, first_monday, weeks)` | **the one to call**: the portal returns a single week per request, so this asks per week and merges |
| `open_session(settings)` | sign in however this PC can — password first, then the pasted cookie. The one place the stored secrets are resolved |
| `refresh(settings, session_out=…)` | the whole job: sign in, fetch two weeks, write the cache. `session_out` hands back the cookie line so the caller can save a rotated session |
| `keepalive(settings)` / `cookie_header(session)` | one cheap request that stops a borrowed session idling out, and the cookie line to store afterwards |
| `render_status(cache)` | the `/food status` answer the listener can give without the app |
| `local_cache_path()` / `shared_cache_path(...)` / `read_cache` / `write_cache` / `load_cache(settings)` | `menu_cache.json` in `%APPDATA%\Diagnostic` **and** next to the shared PV list; the newer of the two wins |
| `OKBASE_KEYS` / `user_settings_path()` / `load_user_settings()` / `save_user_settings(values)` | the sign-in, in `%APPDATA%\Diagnostic\okbase.json` — the one file every build, the source run and the listener all read, so a rebuild inherits it instead of arriving blank. `save_user_settings` **merges**: the Settings dialog and a background session renewal are two writers |
| `ORDER_HELP` | the ordering commands as one block, so `/help` (`monitor_tab._cmd_help`) and `/food help` (`FOOD_HELP`) cannot drift apart. **Last** in both, and a section of its own rather than one bullet among twenty: it is the only command in this program that writes to somebody's HR portal, and while it was a bullet the words got typed wrong twice |
| `parse_food_args(args)` / `answer_food(args, cache)` | the `/food` words, and the markdown reply. `;` and `,` are treated as spacing, and a language word (`cz` / `en`) may sit anywhere in the line |
| `next_food_day(cache, now)` / `LUNCH_OVER_AT` | which day a **bare** `/food` means: today until 14:30, then the next day the saved menu has meals on — Friday afternoon lands on Monday, not on an empty Saturday. `FoodRequest.default_day` is what marks the request as free to move; a named day never is |
| `split_languages(name)` | the Czech and English halves of one field. Decided by **diacritics, not position** — the order is not reliable — and left whole when both halves look Czech, because `"Řízek vepřový/kuřecí"` is one dish |
| `render_meals` / `render_day` / `render_week` | grouped by course under a heading each, numbered within the group. The course used to be a trailing label, which put the word "soup" where the eye looks for the price |

**The portal.** `elieric.okbase.cz` is an Angular front end over a JSON REST API, so
this is an API client and **not** a scraper — no HTML parsing, no new dependency.
Verified endpoints (base `…/okbase/service`):

```
POST /rest/stravovani/objednavky/nacti-vse      the meal list
GET  /rest/app-info/serverovy-cas               401 unless signed in
POST /rest/authentication/manual                username + password
GET  /rest/authentication/web-login-config      which sign-ins are enabled
```

`web-login-config` on this instance answers `ssoEnabled: "SAML", ssoDefault: true,
loginFormVisible: true` — single sign-on through Microsoft Entra ID is the normal
way in, and the local form is still offered.

**The sign-in is the hard part, and no code will fix it.** This site's SSO asks for
a confirmation in the authenticator, so there is no unattended way in at all: a
second factor exists precisely to stop one. Hence `session_from_cookie` — the
operator pastes the browser's own `Cookie` line into Settings, and the program
borrows a sign-in a human already completed. `parse_cookies` therefore keeps every
cookie, not just `JSESSIONID`, and an expired session is retried through
`/rest/authentication/remember-me` before being given up on.

**How the borrowing is done, and what was rejected.** The copying by hand is now
the fallback, not the route: Settings → Canteen menu has **Sign in with Edge**
(`edge_cdp.py`) and **Paste sign-in from clipboard**. The rejected alternatives
are worth keeping written down, because each of them looks cheaper than it is:

| Rejected | Why |
|---|---|
| a **headless** browser | ~150 MB into the build and it still stops at the authenticator prompt — a second factor exists precisely to stop an unattended sign-in |
| an **embedded** browser window (Qt WebEngine) — which *would* clear the prompt, because a human is looking at it | measured on PySide6 6.11.1: `Qt6WebEngineCore.dll` alone is **195.3 MiB**, and with resources and locales it is +237-280 MiB on a 302 MiB **shared** `_internal` that is copied next to every program in the repo. And it is a bare Chromium with no Edge account plumbing, so every renewal would be a full Microsoft login *with* the phone tap — worse than driving Edge, which on this PC may need no prompt at all |
| reading **Edge's own cookie store** | cannot work. Edge here is 152, long past the 127 cutoff where App-Bound Encryption tied the cookie key to the browser's own identity; getting past it means injecting into Edge, which is the technique infostealer malware uses, breaks on Edge's four-week cadence, and would be the worst thing an audit could find in this repository |
| a **bookmarklet** posting the cookie to a small local listener | dead twice over. Shibboleth sets `_shibsession_` `HttpOnly` and Tomcat sets it on `JSESSIONID`, so `document.cookie` returns neither cookie that matters — that is what `HttpOnly` is *for*. And Edge policy on this PC allows a page to fetch `127.0.0.1` only from two SharePoint origins |
| a browser **extension** (which can read HttpOnly cookies) | kept as the designated fallback if the DevTools route is ever locked down. Not first: an unpacked, per-profile, unversioned manual install, plus a permanently listening socket inside Diagnostic |
| **MSAL** / a silent Windows token exchanged for a portal session | a Shibboleth SP does not accept tokens. It accepts a signed SAML Response delivered by a browser POST and validates it against request state it planted in the browser — the dozen `_opensaml_req_ss…` cookies in a real capture *are* that state. There is no supported OIDC→SAML2 exchange, SAML ECP has never been implemented by Entra as an IdP, and it would need an app registration and admin consent: a ticket, not a code change |
| an **OKbase-local password** or a service account | asked for and refused. `session_from_password` stays as documented dead code, and is no longer tried first (see below) |
| putting a cookie **through Webex**, in or out | a room is a shared place with permanent history, and a `_shibsession_` value is not a hint about a credential — it *is* one, good for the whole HR portal. Webex may carry the request to act, never the secret. That rules out a `/food signin <cookie>` command, a DM flow, and echoing a cookie in `/food status` |

### Sign in with Edge — `edge_cdp.py`

Opens a **visible** Edge window on `MENU_PAGE_DEFAULT`, waits for the person to
sign in, and reads the cookies out of that window over the DevTools protocol.
What it hands back is a plain `Cookie:` line — the exact text
`parse_cookies` has always eaten — which is why nothing downstream changed.

Four details that are load-bearing, and each of which silently breaks the whole
thing if it is "tidied up":

- **A profile of its own** (`--user-data-dir`, under `LOCALAPPDATA`). Not a
  nicety: since Chrome/Edge 136 the debug port is **ignored** without a
  non-default one. It is also what keeps the operator's real Edge untouched,
  unrestarted and unclosed. LOCALAPPDATA rather than the `%APPDATA%\Diagnostic`
  the rest of this program uses, because a browser profile is hundreds of
  megabytes of cache and must not roam.
- **Never headless.** The window IS the feature. `launch_args` is its own
  function so a test can assert this.
- **A random port**, and the window closed the moment `_shibsession_…` appears.
  While it is open, that port will hand its cookies to anything running as this
  Windows account, so it is open for seconds rather than hours.
- **A hand-written websocket client** (~90 lines), because the stdlib has none
  and one DevTools command is not worth a dependency in the shared bundle. It
  handles fragmented messages and pings on purpose: a cookie list is big enough
  to arrive in pieces, and Chromium does ping. `Storage.getCookies` is the
  method that answers on the browser target — measured 2026-09-02;
  `Network.getAllCookies` answers *"wasn't found"* there and is kept only as a
  fallback for another build.

**Signing in again by itself (`quiet_renew`, 2026-10-29).** The company
sign-on lapses after about a day whatever the keepalive does (seen: signed in
21.10. 08:33, menu read 22.10. 06:03, dead by 23.10. — a week of stale menus
until somebody pressed the button). The second sign-in is silent, so the
program presses it itself — but only when somebody **asks** in the chat:
`retry_signed_in(settings, attempt)` runs the read (or the order), and on an
`is_expired()` answer calls `quiet_renew` and runs it once more. Used by the
app's `"ask"` menu job (`_freshen_then_reply`, `/food refresh`), `_order_job`,
and the listener's `_fresh_cache` / `_food_order`. Keepalive ticks and the
morning reminder do **not** renew. `renewal_note` is the line under the reply
("signed in again by myself" / "tried, but … press Sign in with Edge").

The quiet window (`renew(quiet=True)`): `--window-position=-32000,-32000`,
`STARTUPINFO` `SW_SHOWNOACTIVATE`, the three "do not background" flags (an
off-screen window counts as occluded and Chromium would throttle the page
doing the walk), never `bring_to_front`. It gives up with `NEEDS_PERSON` after
`QUIET_PROMPT_S` on one Microsoft page (silent pages flash by; a page that sits
is a prompt), after `QUIET_TIMEOUT_S` overall, and on `HANDED_OFF` it does
**not** close the other browser (it may be a person's sign-in). `quiet_renew`
also skips when any Edge runs on the profile, and tries at most once per
`QUIET_RETRY_S`. Measured live 2026-10-29 with `testing/probe_quiet_signin.py`:
17 s, the foreground window never went to Edge. Offline:
`testing/test_quiet_signin.py`.

Verified end to end on 2026-09-02: the debug port answered, `Storage.getCookies`
returned the profile's cookies, and the line it produced round-tripped through
`parse_cookies`. `testing/test_edge_cdp.py` covers the framing, the domain filter and the
flags offline — no browser, no network.

#### The two pages it walks past by itself (2026-09-03)

As first written, opening the window was all it did — and measured against the
real portal it never finished on its own. It stalled twice, both times on a page
that only looks like progress:

1. **The portal's own sign-in page.** A caller with no session asking for the
   menu page is bounced to `web-client/login?…`, which shows a form this account
   cannot use plus a *company account* button that has to be clicked. So the tab
   is walked to the address that button leads to — `sso_start_url()`,
   `…/web-client/web?sso=yes&dataSource=defaultDataSource&organization=1` — which
   is the portal's own route and not a guess. That starts the SAML redirect.
2. **Microsoft's "Pick an account".** With two work accounts signed in on the PC
   — the normal case here — this is asked *every* time, and only one of the two
   is the account the portal knows; the other signs in to a tenant that has never
   heard of the canteen. `pick_account()` clicks the tile carrying the address
   from the new **Work account** setting (`okbase_account`). It clicks the
   tightest element whose text holds that address and lets the click bubble to
   the row's own handler, so Microsoft's markup does not have to be guessed at.

Each is done once per landing, so a page that ignores it is not hammered, and
`progress` now says which of the two is happening. Anything after that — a
password, an authenticator prompt — is still the person's to answer, which is why
the window is visible and is brought to the front (`bring_to_front`) when the
walk cannot go further. Timed on this PC 2026-09-03: **5 s from button to saved
sign-in, no clicks at all**; before the walk it timed out at 300 s on step 1.

`renew()`'s timeout error now names the page the window was left on. "The
sign-in was not completed in time" on its own reads as a broken program, when
almost always it is a prompt sitting unanswered in a window nobody looked at.
`testing/probe_edge_signin.py` prints the same walk with a stopwatch, and
`testing/probe_edge_page_text.py` prints the words on the page it is stuck on —
that is what identified both stalls.

Every *other* page now names itself too — `progress` says "the window is on
&lt;site&gt;" whenever the tab moves. Those two pages are the only ones a program can
walk past; on anything else the window is simply waiting for the person, and
saying nothing about it is exactly what "it does not know where it is supposed
to sign in" looks like from the outside.

#### The window itself, and the three ways it fails (2026-09-04)

The walk above assumes there IS a window. Measured against the live portal, all
three of these came back within seconds and two of them said the wrong thing:

- **A browser was already open on this profile.** Then a second Edge is not a
  second browser: Windows hands it the address and the new process exits inside
  two seconds, so the debug port on the *new* random port never opens. That was
  read as "could not talk to the browser" — after the full 30 s port wait, for a
  situation nothing about the browser was wrong with. `browser_socket_url` now
  watches the process it started, ends the wait the moment it quits, and
  `renew()` **repairs it**: `close_profile_edges()` closes the leftover and the
  launch is done again. Measured: detected at 2.2 s, signing in again by 12 s.
  Safe by construction — the profile belongs to this feature alone, so no window
  of the operator's can be closed by it.
- **The window was closed by the person.** A real, ordinary ending, and the only
  one of the three that deserves "the sign-in was not completed".
- **Edge moved its own work to a fresh process.** A browser is allowed to do
  that; the port stays open and the window stays on screen. `renew()` used to
  test `proc.poll()` FIRST, so the pid going away was read as a closed window
  and the sign-in ended instantly — with the window still sitting there. **The
  port is the test for "is the window still there", never the process id**
  (`browser_is_up`). The pid is now watched for one thing only: ending the
  port wait early in the first case above.

`testing/probe_edge_launch.py` is what these were measured with — it prints,
twice a second, whether the launched process is alive, whether the port answers
and where the tab is, for the first seconds of a launch.

#### Yesterday's sign-on cookie is not a sign-in (2026-09-11)

The morning after an overnight restart, **Sign in with Edge** came back in a few
seconds saying it had signed in, and the check that runs straight after it said
*"the saved OKbase session has expired — sign in again"*. Every retry did the
same, so the one button meant to repair a lapsed sign-in could not repair
anything, and neither could the operator.

The walk accepted the sign-on cookie **because of its name**. The window keeps a
browser profile of its own, so `_shibsession_…` from the day before is still in
it every morning — measured on this PC: the cookie in the profile was made
2026-09-10 14:25 and the morning's attempts never touched it — while the portal
had long forgotten the session behind it.

So presence is no longer read as liveness:

- `session_alive(port)` asks the portal from **inside the window**
  (`Runtime.evaluate` → `fetch(okbase_menu.ALIVE_PATH)`, `redirect: 'manual'` so
  a bounce to the sign-on service is not mistaken for a cheerful 200). It
  answers **alive / dead / unknown**, and, exactly as everywhere else in this
  program, only a plain refusal — 401, 403, a redirect — counts as dead. A 502
  or a page the request cannot be made from is `unknown` and is taken as a yes;
  the caller verifies anyway, and throwing away a good sign-in costs an
  authenticator prompt.
- Only the cookies **already in the profile at the first look** are put to that
  question. A cookie that appears later was minted by the sign-in happening in
  this window, and asking about it races the portal's own redirect — losing that
  race would discard the sign-in the person had just completed.
- A refused cookie is remembered, `forget_site()` clears **the portal's cookies
  only**, and the tab is sent back to `sso_start_url()`. Microsoft's cookies are
  deliberately kept: they are what makes the second sign-in silent.

`testing/test_stale_sso_cookie.py` holds all of it offline — no browser, no
network.

#### "Don't know" is not "yes" — the blank window (2026-09-16)

The fix above was right about *what* to ask and wrong about *where* to ask it,
and the wrong half produced a worse symptom than the bug it replaced: the button
put up a window with **nothing in it**, the window vanished in a blink, and
behind it came *"Could not read the menu: the saved OKbase session has expired —
sign in again"*. Every press, with Edge open and with Edge closed.

The chain, end to end:

1. the profile still holds yesterday's `_shibsession_…`, so the first cookie
   look — one second after the window opens — finds a sign-on cookie;
2. it is put to `session_alive`, which asks **from inside the window**. At one
   second old that window is on `about:blank`: the browser refuses a request to
   the portal from a blank page before it ever leaves the PC;
3. a refusal reads as `error:TypeError`, which is `unknown`, and `unknown` was
   **taken as a yes**;
4. so yesterday's cookie was handed back as a completed sign-in and the window
   was closed — before it had painted anything, which is the "blank window";
5. the menu read that follows did the real thing, the portal refused, and the
   operator got "expired — sign in again" from the very button that exists to
   fix that. No number of presses could get out of it, because every press
   repeated step 2 at the same one second.

Three changes, all in `edge_cdp.py`:

- **`cookie_state(line)` asks the portal from HERE**, through
  `okbase_menu.session_from_cookie` — same cookies, same revive attempt, same
  verdict the canteen menu itself will reach minutes later. It does not depend
  on what page the window is on, and it fixes a second flaw of the in-page
  check: the page asks one address, while `okbase_menu` uses the sign-on cookie
  to mint a NEW session when the session id has merely timed out
  (`REVIVE_PATHS`). A good sign-on with a stale session id looked *dead* from
  the page, which cost a Microsoft prompt for nothing.
- **`unknown` no longer means yes.** While nothing can decide, the window stays
  open and the walk carries on (`inherited_state`, `CHECK_EVERY_S`). The
  operator sees "checking the saved sign-in with OKbase…" instead of a window
  that flashes past. `session_alive` is kept as the second opinion and is asked
  **only while the tab is actually on the portal**, where the question means
  something — the browser may have a route this program has not.
- **`UNDECIDED_GRACE_S` (15 s) bounds that wait.** When nothing at all can
  decide, it is the *portal* that is not answering, and that is no reason to put
  a person through a fresh prompt — so the old cookie is handed back, and the
  read that follows says "the portal did not answer", which the Settings dialog
  already reports as a verdict on nothing. `CHECK_TIMEOUT_S` is 8 s rather than
  the portal's usual 20: this runs with a window on screen.

`testing/test_signin_undecided.py` holds the whole story offline, including the
one line that matters most — an undecided check must not close the window.

Measured against the live portal on 2026-09-16, and worth knowing before anyone
optimises the inherited-cookie path again: **the profile never keeps the sign-on
cookie the walk mints.** Three runs in a row all started from the *same*
long-dead cookie (fingerprinted, never printed) and each ended with a different
fresh one — `_shibsession_…` is a session cookie and the browser is killed with
`Browser.close`, so it is never written out, while the stale one from whichever
day it was persisted survives every `forget_site`. So in practice every press
pays the ~1.5 s check, says "the saved sign-in is no longer valid", and does a
real sign-in — which is silent and takes about five seconds, because Microsoft's
cookies ARE kept. End to end on the same day: window to menu on screen, five
days read, no clicks. The inherited-cookie path is therefore nearly dead code on
this PC; it is kept because it costs one cheap question and it is the thing that
made the two earlier faults, so it must stay correct.

### Two kinds of failure, and why they must never share a message

`session_state()` answers **alive / signed-out / unreachable**, and only 401 and
403 mean signed out. Everything else that goes wrong — a 502 from the proxy, a
dropped VPN, a read that timed out — is `PORTAL_UNREACHABLE`, never
`SESSION_EXPIRED`.

This is not tidiness. It was the actual bug: `is_signed_in` returned a bare
`False` for all of them, `session_from_cookie` then walked `REVIVE_PATHS`, every
GET raised, and the operator was told **"the canteen sign-in has expired"** — so
they went to the browser and pasted in a sign-in that was working perfectly. On
2026-09-02 the app was saying exactly that while the same saved cookie read the
menu on the first try. Classify through `is_expired()` / `is_unreachable()`; never
compare the strings, and never test for the word "expired" (the listener used to,
and the unreachable message carries its reason on the end).

Three consequences worth knowing:

- an unreachable answer does **not** attempt a revive — those paths live on the
  host that just failed to answer, so it is three more timeouts for a certain
  nothing;
- `_menu_last_decisive` in the tab is the last verdict that actually settled the
  question, and it is what `/food status` and the status line quote. An
  unreachable tick records only that it could not tell;
- `open_session` now tries the **cookie first**. On this site the password form
  cannot work at all, so trying it first spent up to four POSTs and four probes —
  160 s at the default timeout — at the front of every attempt, before touching
  the sign-in that does work.

### The program must not destroy its own sign-in

`merged_cookie_header(session, previous)` replaced a plain `cookie_header` at
every point where a renewed session is written back. `requests` drops a cookie
the instant the server sends a deleting `Set-Cookie`, and a Shibboleth SP does
exactly that when it decides a session is invalid — so the shortened line was
being saved straight over the stored one, **without `_shibsession_…`**, throwing
away the one thing that can mint a new session and the one thing a re-paste
exists to supply. New and changed values win; a name that vanished is kept.

### Answering "do I have to paste it in again?" in five seconds

`python okbase_menu.py --check` opens the stored sign-in and says alive,
signed-out or unreachable, plus what the saved menu covers. Cookie names and
lengths only, never values, so the answer can be screenshot.

It exists because the question kept being answered by guessing, and the guess was
always "I had better paste it again". **A rebuild does not lose the sign-in**: the
canteen keys live in `%APPDATA%\Diagnostic\okbase.json` (`OKBASE_KEYS`) and every
build, the source run and the listener read that same file. `_cli_settings` now
overlays it too — without that, the shell commands were reading a stale copy out
of `monitor_config.json` and could report "no sign-in" while the app was signed
in perfectly well.

**The session cookie is disposable; the SSO cookie is the asset.** Measured
against the live portal on 2026-08-26: with `JSESSIONID` deleted — and again with
a deliberately dead one — a GET of `/rest/authentication/sso` returned **200 and
a brand new JSESSIONID**, with no redirect to Microsoft and no authenticator
prompt, purely on the strength of the `_shibsession_…` cookie that came with the
paste. `session_from_cookie` therefore walks `REVIVE_PATHS` before ever reporting
an expiry. This is what turns "paste it in every morning" into "paste it in when
the Shibboleth session finally lapses", and it is why `parse_cookies` must keep
every cookie rather than picking out `JSESSIONID`.

The keepalive still earns its place: one cheap `serverovy-cas` request every
`okbase_keepalive_min` (10 min) keeps both sessions from lapsing through disuse
in the first place, so the revive path stays a fallback rather than the norm.
`_menu_tick` runs at the keepalive rate while still fetching the menu only once a
calendar day. Whatever cookies the portal last handed out are saved back over the
stored ones (`_remember_session` in the app, `_save_okbase_cookies` in the
listener) — a revived session has a NEW id, and without saving it the next
keepalive would keep poking a session that no longer exists.

**Morning lunch reminder.** On a keepalive tick from `okbase_remind_hour`
(default 8) on Mon–Fri, `okbase_menu.lunch_reminder_due` decides whether today
still needs checking; if so, that tick runs `check_lunch_today` (a LIVE read of
the current week, never the cache — a lunch ordered from the browser a minute
ago must not be nagged about) instead of the fetch/ping. `lunch_verdict` says
`send` only when today has a menu, its `stav` is open and the orders half was
reported with nothing on today; `no_menu`, `closed` and `ordered` say nothing.
A decided day is written to `okbase_remind_sent_day` in okbase.json — the app
(`_menu_tick` → mode `"remind"` → `_on_lunch_verdict` → `_reply`) and the
listener (`_menu_upkeep`, `webex.post_text`) both read it from disk, so a
hand-over or a restart cannot send twice. A failed read marks nothing and the
next tick retries. The message mentions `okbase_remind_email`, falling back to
`okbase_account` (`<@personEmail:addr|Name>`; a mention only highlights in a
group space). Covered by `testing/test_lunch_reminder.py`.

**Canteen off per room.** Each `webex_rooms` row carries `food` (default True;
the "/food" column of `WebexRoomsWidget`). `okbase_menu.food_in_listen_room`
reads it from the listen row, and when it is False: `/food` answers
`FOOD_OFF_HERE` (app `_handle_command`, listener main loop), `_cmd_help` and
`_cmd_help_topic` leave food out, `_menu_signin_note` says nothing and
`lunch_reminder_due` returns False — one check for both processes. The menu
read itself still follows `okbase_enabled`. `webex_rooms` is provisioned, so a
changed box needs a re-bake and rebuild. Covered by `testing/test_help_topics.py`.

When the browser session finally lapses past the point the revive path can
recover, a person re-pastes it (Settings, or `okbase_capture.py`) into the
Windows account's own file. A long-running app held its own copy from launch, so
that paste used to need an app restart to take effect. `_reload_okbase_sign_in`
removes that: `_menu_tick` re-reads the file before every keepalive, and
`/food refresh` before its on-demand fetch, so a fresh paste heals the running
app within one keepalive interval — no restart. It is announced once ("picked up
a renewed OKbase sign-in") and re-arms the expired-once notice.

Saving the Settings dialog does not wait for that interval: it clears the old
verdict (`_menu_error`), re-arms the clock with `_arm_menu_timer()` and fetches
at once. It deliberately does **not** call `_start_menu_watch()` — that queues a
"load" job, and since only one menu job runs at a time the fetch that is the
whole point of having just typed the credentials in would be dropped silently.
That single job slot has a watchdog for the same reason: the thread cannot be
cancelled, so a job that never answers would leave `_menu_busy` set for the rest
of the run and every later attempt — including a freshly pasted sign-in — would
be refused without a word, with `/food` repeating the last verdict for ever.
After `MENU_JOB_WEDGE_S` the missing job is written off, in the log, and a new
one starts.

**The always-on listener needed the same treatment, and it was worse off.**
`remote_launcher.main()` read its settings **once** and handed that same dict to
`_menu_upkeep` and `_food_answer`, so a re-paste was invisible to it until the
listener was restarted. And `_save_okbase_cookies` wrote a renewed session to
`okbase.json` without updating the dict, so the process renewed a session, saved
it, and then went straight back to using the original paste on the next tick — it
limped along only because the revive path works, and died the moment that
stopped. `_reload_okbase_settings(settings)` fixes both: it updates the dict **in
place** (never a rebinding — `main()` holds that exact object), runs once per
keepalive behind the interval gate, and again just before answering a `/food` so
a sign-in pasted a minute ago is used at once. Only `okbase.json` is re-read: the
bot token and the room do not change under a running listener.

**Nothing about the canteen is ever announced in the chat** (changed
2026-09-03). It used to post "the canteen sign-in has expired" once per
breakage, from the tab *and* from the listener. The menu is a convenience nobody
is waiting on, so an unprompted warning about it is noise in a room that exists
for laser alarms. An expired session is now said only where somebody asked:
`_menu_signin_note()` adds one italic footer line to a whole-list `/status`,
`/food` marks it under the menu, and `/food status` reports the whole picture.
All three read `_menu_error` through `is_expired()`, so a portal that merely did
not answer says nothing — see the two-kinds-of-failure section above. Keepalive
results still reach the window log **only when the outcome changes**, or one
line every ten minutes would bury it.

**The Settings buttons never run on the UI thread.** Both canteen sign-in buttons
and "Read the menu now" go through `_OkbaseSignInSignals` + a plain daemon thread
(`_okbase_signin_job`, `_okbase_verify_job`). One of them waits minutes on a
person at a Microsoft prompt and the other on a portal that may be slow; the
dialog is modal, and a modal window that stops repainting is what Windows draws
as "Not Responding". A plain thread rather than `QThreadPool` for the same reason
`_menu_job` uses one — the pool waits for its runnables when it is destroyed,
which would move that wait to closing the program. The verify job passes
`write=False`: it runs on details the operator may still cancel, so it must not
overwrite the saved menu, the saved sign-in or the remembered request template.

**With one exception, added 2026-09-10: a sign-in that has just been PROVED to
work is saved immediately** (`_keep_working_signin`, called from
`_on_okbase_verified`). The two sign-in buttons used to only fill the text box,
so nothing reached the disk until the whole dialog was confirmed with Save —
which produced the one state nobody can debug from the outside: the dialog
saying *"The sign-in works"* while the bot, the background jobs and the
always-on listener all went on using the expired cookie still on disk. The
listener never sees this dialog at all, so nothing could have healed it there.
Only the sign-in and the three things a paste carries with it are written;
everything else still waits for Save, which is what `write=False` was
protecting. A working sign-in is not in that category — it is a fact the
program just established, and there is no version of "the operator might not
have meant it". A failed write is reported and **not** called saved.

`_menu_signin_recovered()` is the other half: it clears every field that quotes
the verdict — `_menu_error`, which `/food` appends its sentence from, and
`_menu_last_ok` / `_menu_last_decisive` / `_menu_last_check`, which `/food
status` and the status line read — and re-reads the week. Leaving any one of
them behind is what had the operator told to renew a sign-in they had just
renewed. Pinned by `testing/test_signin_is_kept.py`.

`/service/v3/api-docs` is compiled in but **broken on this instance**, and there
are no public OKbase API docs. The request was therefore **captured from the
portal's own front end** (2026-08-26, DevTools → Network → `nacti-vse` → Copy as
cURL), which settled two things guessing never would have:

```
x-okbase-datasource: defaultDataSource      ── all three are REQUIRED. One OKbase
x-okbase-language:   cs                        server hosts several organisations
x-okbase-org-id:     1                         and data sources, so a call without
                                               them asks a different question.
{"datumOd":"2026-07-27T00:00:00.000+02:00",   ── the body. datumOd/datumDo is a
 "datumDo":"2026-09-06T00:00:00.000+02:00",      ~6-week range; weekStart/weekEnd
 "weekStart":"2026-08-24T00:00:00.000+02:00",    is the week being DISPLAYED
 "weekEnd":"2026-08-30T00:00:00.000+02:00",      inside it — hence `week_of`,
 "userId":6507822,"jidelnaId":1,                 which is not day_from.
 "objednavky":{}}
```

`filter_candidates()` leads with that exact shape and keeps looser fallbacks
behind it. A body captured on a particular PC is stored in `okbase_filter` as a
**template** and always passed through `retarget_filter()` before being sent —
replaying it verbatim would ask for the week it was captured in for ever, which
is the one failure mode where a working capture still returns the wrong menu.
`FETCH_DAYS_BACK/AHEAD` (28/13) mirror the browser's own range on purpose:
asking narrower than the front end ever asks risks getting only the displayed
week back. `userId` and `jidelnaId` live in settings, never in the code.

**One request returns ONE week** — the `weekStart`/`weekEnd` one, regardless of
how wide `datumOd`/`datumDo` is. Measured, after a wide single request cheerfully
returned the menu for a month earlier. Hence `fetch_weeks()`, which asks per week
(`FETCH_WEEKS` = 2: this week so `/food` works, next week so `/food next week`
does) and merges. This is the failure mode to remember: it looks like success.

The answer's real shape, confirmed live:

```
{"listky":     {"2026-08-26": {stav, jidelnaId, svatek, polozky: [
                    {id, poradi, jidlo: {nazev, typ:"POLEVKA", popis:"9",
                                         aktualniCenaPlna, aktualniCenaDotovana,
                                         kategorie:[{textCs, organizace:{nazev}}]}}]}},
 "objednavky": {"2026-08-26": [ …the person's own orders, every nazev null… ]}}
```

Three traps in that one object, each covered by a test:

* the price is **`aktualniCenaDotovana`**, the subsidised one people actually pay
  — `aktualniCenaPlna` is nearly three times as much on some days;
* `popis` is the **allergen numbers** ("9"), not a description, so it is not a
  name key — otherwise a meal missing its `nazev` would be listed as "9";
* `kategorie[].organizace.nazev` is "ELI ERIC", so one careless recursion serves
  the institute for lunch. `kategorie` is in `_KIND_KEYS`, and every kind / price
  / date key is in `_NO_RECURSE` — they are values, never containers.

Around those, the answer is read as a **tolerant walk** rather than against a
fixed schema: field names are matched case- and underscore-blind, dates are
accepted in four spellings plus epoch millis, and `typ` codes go through
`_pretty_kind` so an added course reads as words rather than SHOUTED_SNAKE_CASE.

Cookies seen in a real capture: `JSESSIONID`, a `_shibsession_…` **Shibboleth**
SP session (so the SSO is Shibboleth/OpenSAML, not Spring SAML), and a dozen
transient `_opensaml_req_ss…` request-state cookies. There is **no** remember-me
cookie here — the Shibboleth session is what can outlive `JSESSIONID`, and it is
kept because `parse_cookies` keeps everything.

### Signing up for lunch, and off it — `/food order` / `/food cancel`

Added 2026-09-09, captured live the same day. The portal has one save endpoint
and it is **not** "add this meal":

```
POST /rest/stravovani/objednavky/uloz
{…the same body nacti-vse takes…,
 "objednavky": {
   "2026-09-07": [{"zadna": true}],                      ← nothing ordered
   "2026-09-08": [{"polozkyIdMap": {"POLEVKA": 572619,
                                    "HLAVNI_JIDLO": 572622},
                   "zadna": false}],                     ← an existing order
   "2026-09-11": [{"polozkyIdMap": {"HLAVNI_JIDLO": 572642},
                   "objednavkaId": 0}]}}                 ← a NEW order
```

Four things in that, each of which breaks the feature if it is "tidied up":

* **it takes the whole displayed week, not the changed day.** So the current
  state has to be read first and sent back with the one change applied
  (`desired_week`). A body built from the changed day alone would cancel every
  other day of that week — the one bug here that costs somebody their lunch,
  and the reason `test_okbase_orders.py` asserts "Thursday's order was NOT
  wiped" on every path;
* **a new order carries `objednavkaId: 0` and no `zadna`; an existing one
  carries `zadna: false` and no `objednavkaId`.** Both shapes are what the page
  itself sends; `_order_entry` reproduces them exactly rather than sending one
  shape for both cases;
* **the meal is addressed by `listky[day].polozky[].id`**, filed under its
  course code (`POLEVKA` / `HLAVNI_JIDLO`) — one meal per course. That is why
  `Meal` now carries `item_id` and `code`, and why a current order holding a
  meal whose course the answer does not explain **aborts the whole save**: with
  no key to file it under, the day would read as "that meal is gone";
* **`uloz` answering 200 is not proof.** `change_order` reads the week back and
  compares, because the portal validates the whole week and a day it declines
  comes back unchanged.

Measured live on 2026-09-09, and worth knowing before it looks like a bug: a
save **re-creates the order rows of every still-open day in the week**, changed
or not — the `objednavky[day].id` of an untouched day comes back different
afterwards (575186 → 575281), and its `datumObjednani` moves to now. The
*contents* are identical, which is what everything here compares on. Never
treat that id as stable, and never use it to tell "did my change land".

**The cutoff is not a clock.** `listky[day].stav` is `ZVEREJNENY` while a day
takes orders and `UZAVRENY` once it has closed (`parse_day_states` →
`DAY_OPEN` / `DAY_CLOSED`). Nominally that happens at 10:00 on the day itself,
but the operator reports it sometimes comes earlier — so the state, read from
the portal *at the moment of ordering*, is the only thing allowed to decide, and
a refusal from `uloz` is quoted to the person rather than interpreted. Never
compute this from the time of day.

**Everything reads live; the cache is the fallback.** `/food`, `/food week`,
`/food orders` and the "pick a number" list all fetch from OKbase first —
`MonitorWidget._freshen_then_reply` (async: `_menu_reply_pending` +
`_menu_reply_args` + `_menu_reply_suffix`, answered in `_on_menu_done`) and
`remote_launcher._fresh_cache` (blocking, on the poll loop, same as an order).
`change_order` has always read live and resolves the typed numbers against
*that* menu, which is why the list a person picks from must be live too:
ordering "meal 2" of a list nobody is looking at any more is worse than saying
the menu moved.

A failed read needs **no branch**: nothing is written over `_menu_cache`, so
the reply is the saved copy carrying its own age note (`_stale_note`,
`_food_reply`'s expired/unreachable lines, the listener's "Could not read
OKbase again"). Asked for on 2026-09-10 — `/food` at 13:43 answered with a menu
read at 13:38, which is exactly the "old values shown as current" the house
rule forbids. The app falls back without fetching when the menu is switched
off or a menu job is already running; `/food status` and `/food help` never
fetch at all.

**Who may order.** This is the only Webex command that writes to somebody's HR
portal, and **the one-time code is the protection — by default the only one**
(`may_order()`).

`okbase_order_codes` (Settings → *Ordering codes*) is what is required: one of
them on the command as `pin:yourcode`, and with none stored no order is
accepted at all.

`okbase_order_emails` (Settings → *Restrict ordering to*) is **optional and
empty by default**, which means any sender with a valid code. That was the
operator's decision on 2026-09-10, and the reasoning is sound: lunch gets
ordered from more than one account — a shared `l3hapls_…` mailbox as well as a
personal address — so a list of addresses to keep in step with that is a lock
that mostly locks its owner out. It gives up little, because a code is good
once **and only ever appears in the chat inside the very message that spends
it**: there is no window in which a bystander could read one and use it. Fill
the field in only to pin ordering to particular senders; a sender turned away
is told which address was seen, since "you are not allowed" is unhelpable when
the truth is "that is your other address" (this operator holds
`…@eli-laser.eu` and `…@eli-beams.eu` — see
[[reference-sharepoint-identity-split]]).

**An order already there is merged into, not replaced.** `order` on a booked
day re-orders it course by course: `change_order` builds the day from what is
booked (course code → item id, taken from the menu read in the same request)
and then applies the picks over the top, so a course nobody named keeps its
meal. `resolve_picks` returns a `{course: item id or None}` map for that, and
`0` (`DROP_NUMBER`) is the number that resolves to `None` — the only way to
take one course off without touching the other. Replacing the whole day
instead would silently drop a meal the person never mentioned, which is the
failure this shape exists to avoid.

The one thing still turned away is a command asking for **exactly** what is
already booked: `OrderOutcome.already`, `render_already_ordered`, checked
before the `authorise` hook so no code is spent on a save that would be a
no-op. `change` / `instead` / `změnit` (`REPLACE_WORDS`) are now plain synonyms
of `order` and gate nothing; they stay because they are what people type.
Decided 2026-09-10, replacing the earlier rule that a booked day had to be
unlocked with the word `change` — in practice that turned away the ordinary
"I changed my mind" and taught nobody anything.

**A code plus a meal is an order, verb or not.** `/food friday main 1
pin:bakoli` was typed at the live bot and came back as the *menu*, because the
line carried no `order`. Nobody types a one-time code to read a menu, so a
`pin:` together with a named meal is now read as an order however it was
worded. A code with no meal, or a meal with no code, is still just the menu.

### The one-time codes

A **fixed** password is the wrong instrument here, and this is the reasoning to
keep: a chat message is permanent, so a password typed into a room stays
readable to everyone who can see that room, for ever — after its first use it
protects nothing. A one-time code does not have that problem, because what
stays visible has already been spent.

`new_order_codes()` makes a hundred pronounceable made-up words (`bakoli`,
`severu`), three consonant-vowel syllables of plain ASCII. Why not real words
and why not digits:

* a **dictionary word** would be far too easy to guess — a few thousand common
  words, a hundred of them live, so one guess in a few dozen would land. From
  syllables there are ~1.06 million;
* **plain ASCII** because these get typed on a phone keyboard, where a
  diacritic is awkward and one more thing that can arrive differently encoded;
* they still read and type **like a word**, which a string of digits does not.

Stored as **one salt plus a fingerprint per code**, not a DPAPI blob:

```json
"okbase_order_codes": {"salt": "<b64>", "rounds": 200000, "hashes": ["<b64>", …]}
```

* **hashed, not encrypted**, because nothing ever needs a code back — only a
  yes/no on one just typed. Every other secret here is DPAPI-encrypted for the
  opposite reason: the portal wants the actual cookie;
* **one salt for the whole list**, so checking a typed code costs one
  derivation and a set lookup instead of up to a hundred derivations. That is
  the difference between telling somebody their code is wrong at once and going
  to the portal first to find out. Sharing the salt costs nothing real: what
  the hashing defends against is somebody *reading* the file, and anyone who can
  read it can already decrypt the sign-in beside it and order with no code;
* a spent code is **deleted**, not flagged — nothing to un-flag, no flag to get
  wrong. `spend_order_code` re-reads the file, strikes one off and writes it
  back, so it is correct even though the app's worker thread is always holding a
  copy made minutes earlier. If the write fails it **refuses**: a code that
  could not be struck off is a code that would work twice.

**When a code is spent is a design decision, not an accident.** `may_order`
checks the code but does not spend it; `change_order` calls its `authorise`
hook at the last possible moment — the day read and found open, the body built,
the save next — and that is where the code is struck off. So a closed day, a
meal number that does not exist and a day with no menu all cost nothing. Both
halves are pinned by tests.

`_take_password` runs on the **raw** command text, before the parser lowercases
anything, and the code is a **labelled** word (`pin:`, `pw:`, `heslo:`, `kod:`,
`code:`). Both matter: a code is compared case- and punctuation-blind through
`normalise_code`, but it may read like anything — including a day or a number —
so it has to be taken out by its label before any other word is looked at.
Nothing typed is ever rendered, logged, or quoted back, not even in a refusal.

`CODES_LOW_AT` (10): from there down, a successful order says how many are left.
A count under every reply would be noise; finding out the list is empty at the
moment you want lunch would not.

**Tests must never reach the real file.** Spending writes
`%APPDATA%\Diagnostic\okbase.json`, so both ordering tests stub
`load_user_settings` / `save_user_settings` **at the top of the file**, not just
around the part that spends. Learned the hard way: the first run of
`test_order_wiring.py` put a list of test codes into the operator's own
settings. Same for `testing/shot_order_codes.py`.

**Looking is not changing.** `/food order friday` with no meal named prints the
day's list and is answered *before* both gates: `/food friday` already shows
that to anybody, so asking for a code to see it would be theatre.

**The menu marks what is ordered** — `ORDERED_MARK` in front of the name, so
the number and the mark sit together at the start of the line where the eye
already is (after the price it would land mid-line once a phone wraps it).
Matched on `item_id`, never on the name: the same dish appears on more than one
day and a name is not what the portal ordered. A day already collected is
marked like any other — it *is* what was ordered.

The marks alone cannot cover two cases, and `_order_note` says so rather than
letting either read as "nothing ordered": a saved copy written before item ids
were kept (`/food refresh` fixes it), and an order for a meal that is not on
the menu that copy holds.

`testing/live_order.py` goes straight to `change_order` and asks for no code,
on purpose: it runs as this Windows account, where the DPAPI sign-in decrypts —
already a stronger claim than a word typed into a chat room.

The words are parsed by `_parse_order_words`: a day anywhere in the line, and
numbers per course, because that is how `render_meals` numbers them — soups 1, 2
and mains 1, 2, 3. A bare number means the main course. Both languages'
weekday, verb and course words are accepted (the replies stay English; what is
*typed* at the bot is typed by Czech speakers).

**`order` / `cancel` are looked for anywhere in the line, not only first.**
Fixed 2026-09-10 after `/food friday cancel pin:…` was typed at the live bot
and **printed the menu** — the mode was decided by `words[0]`, so a day in front
won and the verb was never seen. That is the worst shape a bug can take here: it
looks like the command was understood and the day was simply not cancelled. Same
house rule as the day and the meal — two independent things may be said in
either order.

Run in two places, as `/food` is: `monitor_tab._cmd_food_order` while the app is
open (a daemon thread, `_order_job`, guarded by a **timestamp** rather than a
busy flag so a job that dies cannot refuse every later order until restart), and
`remote_launcher._food_order` while it is closed. Both re-read the sign-in first,
and both trigger a menu re-read afterwards so the saved copy agrees with what
was just done.

**Why the cache is still the point.** Both `/food` handlers now try `refresh()`
first, but `refresh()` needs credentials, and those are DPAPI blobs belonging
to one Windows account on one PC. On any other PC, and whenever the portal is
down or the pasted session has expired, the live read returns nothing and
`menu_cache.json` — written by the app's daily fetch and by `_menu_upkeep`
while the app is closed — is what answers. It is the reason `/food` never
comes back empty-handed.

**Freshness is judged when answering, not when fetching** (the house rule): a cache
older than `STALE_AFTER_HOURS` gets a bold warning above the menu, and a day outside
the fetched span is reported as unknown — never replaced by another day's food.

---

## remote_launcher.py — the always-on listener

Qt-free, imports only `alerting.WebexNotifier`, so it stays a lightweight background
process. Built `--onefile` as its own exe (see the Dev Tools STRUCTURE for why).

| Function | Role |
|----------|------|
| `_split_command(raw)` | strips the mention, then returns `(first word, the rest)` — only the **first word** has to be the command, and `/food week` needs its argument. (Fixed 2026-08-19: it used to compare the whole message with `/rundiagnostic`, so the tag Webex writes made it never match — the command looked ignored in exactly the kind of room where the tag is compulsory.) |
| `_fresh_cache(om, settings)` | one door for every reading reply: `refresh()` first, `load_cache()` if that comes back with nothing, and the reason handed back for the caller to print under the menu |
| `_food_answer(args, settings)` | the `/food` reply, through `_fresh_cache`. `okbase_menu` is imported **inside** the function, so a problem there can never stop this listener doing its main job. Answered only while the app is **closed** — `is_app_running()` gates it, or every menu would be posted twice |
| `_menu_upkeep(settings, state)` / `_save_okbase_cookies(cookies)` | keeps the OKbase sign-in alive and reads the menu once a day **while the app is closed**. This is what stops a pasted browser session expiring overnight: this is the process that is always up. Gated on `is_app_running()` for the same reason `/food` is, plus one more — both writing `okbase_session_cookie` would let the app's older in-memory copy overwrite a renewed one |
| `is_app_running()` / `is_tracking()` / `_pid_alive(pid)` | from `run_status.json`, with `diagnostic.lock` as the legacy fallback |
| `_version_key(name)` / `newest_build()` | version folders under `C:\Dev\dist\Diagnostic` ordered **as numbers**, so `v1.0.10` beats `v1.0.9`; a folder with no exe is skipped rather than shadowing the working version below it |
| `_source_script()` / `_python_runner()` | the fallback when there is no build: the app's own `.py`, run with a **real** `pythonw` — frozen, `sys.executable` is the listener itself and starting the app with it would only relaunch the listener |
| `launch_diagnostic()` | starts it, with `DIAGNOSTIC_START_MONITORING=1` for that process only, so the **Start monitoring on launch** setting is left alone |
| `_wait_and_report(webex, proc, what)` | answers "starting…" at once, then watches on a background thread for the app to report that it is actually tracking (240 s limit). The poll loop keeps answering meanwhile — a bot that goes deaf during a cold start looks exactly like a bot that has died |
| `load_webex_settings()` / `build_webex(settings)` | reuses the bot token, the listening room and the allowlist from `monitor_config.json` / `notify_provision.dat` — one bot identity to manage |
| `install_startup()` / `uninstall_startup()` / `_startup_shortcut()` | `--install-startup` drops a per-user Startup shortcut; nothing is installed unless asked |

On the first successful poll it only takes a baseline of the room, so an old backlog
is never answered; a failed poll does not reset that baseline.

`/run` is answered by **both** processes on purpose. The listener starts the app
when it is closed; the app's own `_handle_command` also has a `/run` branch that
replies "already running (and tracking / not tracking)". Without that branch the
app fell through to `Unknown command /run`, which was the ONLY reply /run got
whenever the listener was not running — an app that was up and tracking looked
broken. With both up the room simply sees the same answer twice.

`/food` is the **opposite** case and is deliberately answered by only one of them.
Both processes can render it from the same `menu_cache.json`, so the listener checks
`is_app_running()` and stays silent while the app is up — a menu posted twice is
noise, where a duplicated `/run` answer is merely redundant.

Its console prints one `memstats` line at start and one every `MEM_LOG_INTERVAL_S`
(1 h): its own committed memory with the growth since start, plus the PC's commit
charge. This is the process that really accumulates weeks of uptime, and the console
window is the only place it can say so.

Its **own two user documents** live here, named after the deployed program and not
after this folder: `ReadMe_Lab Assistant.txt` and `ReadMe_Lab Assistant_Full.txt`
(the program was "Diagnostic Webex listener" until Dec 2026). The Launcher builds its
ReadMe/Details targets from the program folder name, which for this helper is
`Lab Assistant`, so `ReadMe_Diagnostic.txt` would never be found for it;
`Dev Tools/dt_core.py::build_one_helper` copies both into `dist\Lab Assistant\vX.Y.Z\`.
Its icon is `lab_assistant.ico` (`"icon"` in its `extra_exes` entry); without that file
the builder falls back to Diagnostic's `icon.ico`.

**Pulser night scan** (`pulser_night.py`, Dec 2026). `NightJob.upkeep()` runs on every
pass of the poll loop: between 02:00 and 05:00, once per night, switched on, it starts
the newest `C:\Dev\dist\Pulser Monitor\vX\*.exe --night-scan` on its own thread
(no console, below-normal priority, never takes the focus), waits for it, reads
`%APPDATA%\PulserMonitor\night\last_run.json` and posts `summary_text()`. The switches
and the done-date are in `night\state.json`, shared with Pulser Monitor's "Night scan"
section. `last_night` is written only when the scan has ENDED (a PC restarted half-way
tries again the same night); a run Pulser Monitor skipped (another night scan still
running) is tried again after `RETRY_S`. An open Pulser Monitor window does not stop it
(11 Dec 2026): the library and History take turns at writing
(`pm_library.cross_process_lock`). `/pulser [on|off|notify on|off|now [days]|help]` is
answered here even while Diagnostic is open (the app stays silent on it). The summary
goes to the room named by `pulser_night_room` (default `DEFAULT_REPORT_ROOM` = "TEST",
the testing room; never the alert room by default, even when that one listens), a name
no room has → the listen room. The setting is a drop-down in Settings → Webex
(`_RoomPickCombo`) and is in `notify_provision.PROVISIONED_KEYS`. `cam_line()` counts
trips only (`pulser_stops`: pulser trip / dead pulser / restart attempt); stops with no
culprit are left out (17 Dec 2026: a 2–3 min stop of all four arrays nearly every day).
Tests: `testing/test_pulser_night.py`.

Fixed 2026-08-20: the startup banner printed an undefined `COMMAND` (the constant is
`COMMANDS`), so `main()` raised `NameError` immediately after the configuration check
— the window opened and closed again and no command was ever answered.

---

## notify_provision.py — channels baked into the build

A freshly built exe used to open with empty Teams/Email/Webex settings, because the
credentials in `monitor_config.json` are DPAPI blobs tied to one Windows account.

| Function | Role |
|----------|------|
| `bake(settings, out_path)` | write the blob from a source run's config |
| `load()` / `_decode(text)` / `blob_path()` / `_search_dirs()` | read it next to the exe |
| `is_active()` / `describe(prov)` | the read-only summary shown in Settings |
| `_keystream(salt, n)` / `_xor(data, salt)` | the obfuscation |

**Obfuscated, not encrypted** — the program has to read it unattended, so the key is
in the code. It keeps credentials out of the UI and out of plain config files; treat
them as shared within the group and rotate them if a build leaves the group.

CLI: `python notify_provision.py bake` / `show`.

`build_config.json` lists the blob under `extra_files` and forces `win32crypt` as a
hidden import. **Check `win32crypt` is in every build**: `secrets_util.py` imports it
lazily, so PyInstaller does not see it on its own, and without it a stored secret
silently decrypts to an empty string and alerting stops working with no error.

---

## Tests (offline, no network)

```
python testing/test_alerting.py         the alerting layer
python testing/test_monitor_frozen.py   the two "not live" checks as the tab uses them:
                                "not updating" (verdict, one-shot notification,
                                table rendering) and the refresh watchdog
                                (/status, /alarms, State column, chart stamp,
                                and when a lasting stall reaches the chat)
python -m pytest testing/test_rule_change_grace.py
                                the hold after the limits in force change: when
                                it opens, what it does to a half-built alert
                                state, what the table and the bot say meanwhile,
                                and the 31.08. chiller evening as a regression
python -m pytest testing/test_history_buffer.py
                                `_SampleHistory`: the 60 s/30 s overlap dropped,
                                an out-of-order batch sorted, both bounds (time
                                and the per-PV cap) cutting the OLDEST, `arrays()`
                                returning views rather than copies, growth by
                                doubling, and `prepend_samples` reducing the older
                                block while the live tail is untouched. Also that
                                a plain `deque` — including the newest-first shape
                                two fixtures use — still works
python -m pytest testing/test_history_envelope.py
                                `_envelope` over `fixture_chiller_dips.json`
                                (seven real hours of the Utility Chiller): all
                                three one-reading dips to 10 °C survive, the times
                                stay ordered, the series ends on the newest
                                reading. The last test is the control — the same
                                data through the thinning this replaced, showing
                                the dips are simply absent
python -m pytest testing/test_poll_raw_samples.py
                                the poll's two halves: the average handed to the
                                thresholds is bit-for-bit what it always was
                                (including the 19.2 the operator saw), while every
                                in-range reading now also reaches the graph. Plus
                                the widened window after a skipped pass, which may
                                change nothing the thresholds see
python -m pytest testing/test_backfill_memory.py
                                `_BackfillWorker` over 12 h × 31 PVs (~2.5 M
                                readings) through a stand-in archiver: every
                                answer weak-referenced and proved released, the
                                per-PV cap held, a dip surviving, and the three
                                awkward asks — a refused plan, a tripped memory
                                guard and one unreadable PV — each reporting back
                                instead of wedging the caller's in-flight flag
python testing/test_bot_commands.py     the chat command grammar
python testing/test_help_topics.py
                                `/help plot`: that EVERY command has a page (a
                                new command without one fails here), that the
                                /plot page still carries its traps, that the
                                words people type reach the right page, and that
                                an unknown topic answers with the list. Also
                                that the cheat sheet itself stays under its
                                length ceiling, keeps one line per command, and
                                never grows the lunch-ordering section back
python testing/test_change_limits.py
                                moving a limit from the chat: the numbered
                                listing (Global then every rule, the one in
                                force marked), every spelling of an answer
                                ("6 15", "limit 6 hodnota 15", "warn high 25",
                                "3,3 Hz warn high 14.6" - the comma in the rule
                                name must not split the line), that ordinary
                                conversation is never taken for an answer, the
                                order check the window's own editor lacks,
                                two people changing different PVs at once, the
                                question going stale, the /undo stack, and that
                                the change opens the same alerting hold a rule
                                switch does
python testing/test_bot_control.py
                                the rest of running notifying from the chat:
                                /add (exact name, numbered pick), /remove (asks,
                                `ok` is not a yes), /rename, /rule edits and
                                their refusals, /snooze and the one alert owed
                                when it ends, /ack spent when the level moves,
                                /channels, /quiet, /pacing, /settings, undo
                                across different commands, /history on disk
python testing/test_quiet_rules.py
                                the pure half: quiet-rule spellings, a window
                                past midnight belonging to its first day,
                                "warnings" letting alarms and their all-clear
                                through, the master switch, mute lengths
                                (`2h`, `until 8:00`, `forever`)
python testing/test_plot_dpi.py
                                the `; 300dpi` option, that a bare number there
                                is still a window in hours, the PNG really
                                coming out at that pixel size, and 0 / 20000 dpi
                                being clamped before matplotlib sees them
python testing/test_pv_filter.py
                                asking about a GROUP of PVs: the matcher
                                (tokens, AND, any order, the PV name counts
                                too) and the replies — /list plfe is the four
                                PLFE pressures and says "4 of 9", /status plfe
                                is no longer an "ambiguous" complaint, /alarms
                                plfe is scoped to that group and says so when
                                alerting is off for all of it, and /graph still
                                insists on one PV
python testing/test_okbase_menu.py      the canteen menu, pinned against a live
                                capture: the real payload and its three
                                traps, splitting the two languages out of
                                one field, grouping by course, reviving a
                                dead session through single sign-on, the
                                /food words, that a bare /food moves to the
                                next serving day after 14:30, that an
                                unreachable portal is never called an
                                expired sign-in, that a renewed cookie line
                                never loses the company sign-on, reading a
                                pasted cURL in both flavours, and that a day
                                the cache cannot answer for says so instead
                                of showing another day's food
python testing/test_okbase_orders.py
                                ordering lunch, offline: the words (a day
                                anywhere in the line, numbers per course, both
                                languages), numbers to item ids, and the save
                                body against a made-up portal — that a change
                                to one day never wipes the rest of the week,
                                that a new order and an existing one get the
                                two different shapes the page sends, that a
                                closed day and a number past the end never
                                reach the portal at all, that the portal's own
                                refusal is quoted, and that a save which is
                                accepted but not kept is caught
python testing/test_order_wiring.py
                                that ordering is actually WIRED UP, in the app
                                and in the listener: the command reaches the
                                worker with the sender's address, every refusal
                                (wrong sender, no password, wrong password,
                                nobody allowed, switched off, a closed day)
                                happens before the portal is touched, a wrong
                                password is never echoed back, showing a day
                                needs no password at all, reading still answers
                                everybody, and the busy guard is a stamp — a
                                job that dies does not refuse every later order
python testing/test_signin_is_kept.py
                                that a sign-in proved to work is SAVED there
                                and then, that what a paste carried with it is
                                kept too, that nothing else the operator typed
                                is written, that a failed write is not called
                                saved, and that every field quoting the old
                                "expired" verdict is cleared — the bug where
                                the dialog said "the sign-in works" and the
                                bot went on saying the opposite
python -m pytest testing/test_edge_cdp.py
                                the Sign in with Edge plumbing, offline: the
                                hand-written websocket framing (masking, the
                                three length forms, fragments, pings, a
                                message arriving in dribbles, an event that
                                is not the answer), that only the portal's
                                own cookies come through, that the line it
                                builds round-trips through parse_cookies,
                                and that the launch flags never go headless
                                and never lose --user-data-dir
python -m pytest testing/test_stale_sso_cookie.py
                                that the window never hands back a sign-on
                                cookie the portal has forgotten: the stale one
                                is put to the portal and thrown out, the tab is
                                sent back to the company sign-on, the sign-in
                                that follows is the one returned, a live cookie
                                is returned at once, an unreachable portal costs
                                nothing, a cookie minted during the walk is not
                                second-guessed, and Microsoft's cookies survive
                                the clear-out
python -m pytest testing/test_signin_undecided.py
                                that a check which has not ANSWERED yet is
                                never read as a sign-in (the blank window that
                                closed itself and left "the session has
                                expired" behind it): the portal is asked from
                                here through okbase_menu, so the revive counts
                                and the window's page does not matter; a late
                                answer is still used; the page is asked only
                                while it is on the portal; and a portal nothing
                                can reach hands the old cookie back rather than
                                demanding a new prompt
python testing/test_cancel_plot.py
                                /cancel: the chunks still queued are never
                                fetched, a cancelled fetch answers with
                                nothing rather than a part of the window,
                                the renderer says WHY it came back empty,
                                and a cancelled job sends no message
python testing/test_time_ranges.py
                                the time-window language, starting with a
                                regression table of every form that already
                                worked, then the two-point range, the year
                                inference, and the two daylight-saving days
python testing/test_fetch_isolation.py
                                a refused request is halved until it fits, a
                                404 is not, one bad chunk no longer costs the
                                whole channel, and one bad channel no longer
                                costs the other curve
python testing/test_chunk_plan.py
                                request sizing from the measured rate, full
                                coverage without holes or overlaps, the even
                                spread when it samples, and the refusal when
                                the question cannot be answered well
python testing/test_bucket_reduce.py
                                condensing: min/max/average per point, a spike
                                surviving it, out-of-range readings dropped,
                                read-but-empty told apart from never-read, and
                                nanosecond precision over half a year
python testing/test_plot_message.py
                                the words: a failure is never reported as an
                                empty archive, and an empty archive is never
                                reported as a failure
python testing/test_chart_render.py
                                the picture itself: it comes out, one dead PV
                                does not take the other curve with it, and the
                                SAMPLED / INCOMPLETE stamps appear
python testing/test_response_ceiling.py
                                the 24 GB plot, both halves: an oversized
                                answer is abandoned mid-download (and one that
                                announces its size is never started), and a
                                split range arrives piece by piece instead of
                                as one pile — with its pieces covering the
                                range exactly once, one unreadable piece not
                                costing the others, and no readings lost when
                                several pieces share a chunk index
python testing/test_probe_honesty.py
                                "measured zero" against "could not measure":
                                a quiet channel still gets whole-day requests,
                                an unmeasurable one gets an hour, a probe too
                                big to read counts as dense, and measuring
                                never eats a short window
python testing/test_memory_guard.py
                                the backstop: what trips it (this program's
                                own commit, and the PC's), that it latches,
                                that giving up is not reported as a memory
                                problem, that the figures are not read on
                                every request, and that a runaway plot stops
                                itself, keeps what it read, and says so
```

Not a test — a measurement against the live archiver:

```
python testing/bench_long_plot.py --days 180
                                reads a real window and prints the plan, the
                                requests actually made, the biggest answer
                                held and the peak memory. `--force-span-h 24`
                                reproduces the plan that froze the laptop.
                                A peak that does not grow with --days is the
                                size ceiling working
```

---

## Dependencies

```
PySide6      GUI
numpy        threshold learning, series maths
matplotlib   the graph and the chat PNGs (lazy import)
requests     CPVA + the three notification channels
urllib3      HTTP (SSL verification off for the internal API)
pywin32      win32crypt / DPAPI (lazy; must be forced into the bundle)
```

"""
pm_night.py — Pulser Monitor's night scan: the days the library still lacks, scanned without
a window and saved exactly as a Scan on screen saves them.

Started by Lab Assistant (Diagnostic/pulser_night.py) at night:

    "Pulser Monitor v1.0.3.exe" --night-scan                 the last 7 days, up to yesterday
    "Pulser Monitor v1.0.3.exe" --night-scan 2026-12-09 …    these days
    options:  --lookback N   days back to look for gaps (default 7)
              --stop-at HH:MM  start no new day after this local time (default 06:00)
              --hours H0-H1  test only: scan these hours of the first day
              --cams DA1,DA3 test only: these arrays

Nothing of the scan is new here. The program's own widget is made (never shown) and its
own day-by-day library scan is started (`_start_day_chain`, the "Scan missing" path), so
the gates, the reading, the analysis, the library and the History are exactly the ones a
Scan on screen uses. This file only decides what is missing, watches the scan, and writes
what came of it to %APPDATA%\\PulserMonitor\\night\\last_run.json for Lab Assistant.

The switches (night scan on/off, Webex summary on/off) live in night\\state.json, which
Lab Assistant and the "Night scan" section of the program both read and write.

Qt-free on import: main.py imports this only for --night-scan and for its Night scan
section; the widget comes in through the `m` argument (the running main module).
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

NIGHT_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "PulserMonitor" / "night"
STATE_FILE = NIGHT_DIR / "state.json"
RESULT_FILE = NIGHT_DIR / "last_run.json"
LOG_FILE = NIGHT_DIR / "last_log.txt"

# Named mutexes: the open program holds WINDOW_MUTEX (only logged — the scan runs beside the
# window), a night scan NIGHT_MUTEX (one at a time). Windows drops a mutex with its process,
# so a crash never leaves a stale "running" behind.
WINDOW_MUTEX = "Local\\ELIBeamlines.PulserMonitor.Window"
NIGHT_MUTEX = "Local\\ELIBeamlines.PulserMonitor.NightScan"

LOOKBACK_DAYS = 7
STOP_AT = "06:00"
MAX_RUN_S = 10 * 3600          # a scan still running after this is stopped
HIST_WAIT_S = 600              # the last day's History file is still being written

STATE_DEFAULTS = {"enabled": True, "notify": True}


# ── the shared state file ───────────────────────────────────────────────────────────────

def load_state() -> dict:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    out = dict(STATE_DEFAULTS)
    out.update(data)
    return out


def save_state(**changes) -> dict:
    """Read, change, write: the file has two writers (this program and Lab Assistant)."""
    st = load_state()
    st.update(changes)
    try:
        NIGHT_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, indent=2), encoding="utf-8")
        os.replace(tmp, STATE_FILE)
    except OSError:
        pass
    return st


def load_result() -> dict:
    try:
        data = json.loads(RESULT_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def result_line(res: "dict | None" = None) -> str:
    """'Last night scan: 11.12. 02:00, 10.12. scanned — OK' for the program's Night scan
    section; '' when there has been none."""
    res = load_result() if res is None else res
    if not res.get("started"):
        return ""
    try:
        when = datetime.fromisoformat(res["started"]).strftime("%d.%m. %H:%M")
    except (TypeError, ValueError):
        when = str(res.get("started"))
    days = [d.get("day", "") for d in res.get("days") or []]
    what = ", ".join(_short_day(d) for d in days) + " scanned" if days else ""
    status = {"ok": "OK", "nothing": "nothing missing", "skipped": "skipped",
              "error": "failed", "partial": "not finished"}.get(res.get("status", ""),
                                                               res.get("status", ""))
    parts = [p for p in (what, status) if p]
    note = res.get("note") or ""
    return f"Last night scan: {when}, " + " — ".join(parts) + (f" ({note})" if note else "")


def _short_day(day: str) -> str:
    try:
        return datetime.strptime(day, "%Y-%m-%d").strftime("%d.%m.")
    except (TypeError, ValueError):
        return str(day)


# ── mutexes ─────────────────────────────────────────────────────────────────────────────

_held: list = []


def hold_mutex(name: str) -> bool:
    """Create and keep `name` for the life of this process. False when it already exists
    (another process holds it)."""
    try:
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.restype = ctypes.c_void_p
        h = k32.CreateMutexW(None, False, name)
        if not h:
            return True
        if k32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
            k32.CloseHandle(ctypes.c_void_p(h))
            return False
        _held.append(h)
        return True
    except Exception:
        return True


def mutex_exists(name: str) -> bool:
    try:
        k32 = ctypes.windll.kernel32
        k32.OpenMutexW.restype = ctypes.c_void_p
        h = k32.OpenMutexW(0x00100000, False, name)      # SYNCHRONIZE
        if h:
            k32.CloseHandle(ctypes.c_void_p(h))
            return True
    except Exception:
        pass
    return False


# ── the command line ────────────────────────────────────────────────────────────────────

def parse_args(argv: list) -> dict:
    """{'days': [...], 'lookback': n, 'stop_at': 'HH:MM', 'hours': (h0, h1) | None,
    'cams': [...] | None}. Raises ValueError on a malformed value."""
    out = {"days": [], "lookback": LOOKBACK_DAYS, "stop_at": STOP_AT, "hours": None,
           "cams": None}
    args = list(argv)
    if "--night-scan" in args:
        args = args[args.index("--night-scan") + 1:]
    i = 0
    while i < len(args):
        a = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else ""
        if a == "--lookback":
            out["lookback"] = max(1, int(nxt))
            i += 2
        elif a == "--stop-at":
            datetime.strptime(nxt, "%H:%M")
            out["stop_at"] = nxt
            i += 2
        elif a == "--hours":
            h0, h1 = (int(x) for x in nxt.split("-"))
            if not 0 <= h0 < h1 <= 24:
                raise ValueError(f"--hours {nxt}")
            out["hours"] = (h0, h1)
            i += 2
        elif a == "--cams":
            out["cams"] = [c.strip().upper() for c in nxt.split(",") if c.strip()]
            i += 2
        else:
            datetime.strptime(a, "%Y-%m-%d")
            out["days"].append(a)
            i += 1
    return out


def stop_due(now: datetime, stop_at: str, started: datetime) -> bool:
    """Past the hour after which no new day is begun. A run started in the evening
    (22:00) has the stop on the NEXT morning."""
    hh, mm = (int(x) for x in stop_at.split(":"))
    stop = started.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if stop <= started:
        stop += timedelta(days=1)
    return now >= stop


# ── one array's result in a few numbers ─────────────────────────────────────────────────

def cam_summary(m, cam: str, analysis, counts: "dict | None", unreadable) -> dict:
    """What the Webex summary says of one array for one day."""
    out = {"frames": int((counts or {}).get("measured", 0) or 0),
           "full_power_s": 0, "stops": 0, "pulser_stops": 0, "blinks": 0, "dead": [],
           "unreadable_hours": len(unreadable or [])}
    if analysis is None:
        return out
    out["full_power_s"] = int(getattr(analysis, "array_up_ns", 0) // 1_000_000_000)
    stops = m._counted_stops(analysis.trips)
    out["stops"] = len(stops)
    out["pulser_stops"] = sum(1 for t in stops if t.is_outage)
    out["blinks"] = int(sum(int(s.blinks) for s in analysis.stats))
    out["dead"] = [m._all_pulser_name(cam, s.name) for s in analysis.stats
                   if s.is_dead and not s.was_replaced]
    return out


# ── the run ─────────────────────────────────────────────────────────────────────────────

class _Run:
    def __init__(self, m, opts: dict):
        self.m = m
        self.opts = opts
        self.t0 = time.monotonic()
        self.started = datetime.now()
        self.res = {"started": self.started.isoformat(timespec="seconds"), "finished": "",
                    "status": "", "note": "", "days": [], "errors": [], "remaining": [],
                    "planned": []}
        self.errors: list = []
        self.w = None
        self.done = False
        self.day_t0 = time.monotonic()
        try:
            NIGHT_DIR.mkdir(parents=True, exist_ok=True)
            self.log_fh = open(LOG_FILE, "w", encoding="utf-8")
        except OSError:
            self.log_fh = None

    def log(self, msg: str) -> None:
        line = f"{datetime.now():%H:%M:%S}  {msg}"
        if self.log_fh:
            try:
                self.log_fh.write(line + "\n")
                self.log_fh.flush()
            except OSError:
                pass
        if msg.startswith("ERROR") or "could not be saved" in msg:
            self.errors.append(msg)

    def write_result(self) -> None:
        self.res["finished"] = datetime.now().isoformat(timespec="seconds")
        self.res["took_s"] = int(time.monotonic() - self.t0)
        self.res["errors"] = self.errors[-20:]
        try:
            NIGHT_DIR.mkdir(parents=True, exist_ok=True)
            tmp = RESULT_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.res, indent=2), encoding="utf-8")
            os.replace(tmp, RESULT_FILE)
        except OSError:
            pass


def _silence_dialogs(m, run: _Run) -> None:
    """No window may wait for a click at night: every message box and question is logged
    and answered 'Cancel' / 'No'."""
    QMessageBox, QDialog = m.QMessageBox, m.QDialog
    SB = QMessageBox.StandardButton

    def _static(kind):
        def fn(*a, **_k):
            text = " ".join(str(x) for x in a[1:3] if isinstance(x, str))
            run.log(f"(dialog {kind} answered automatically) {text}")
            return SB.Cancel if kind == "question" else SB.Ok
        return staticmethod(fn)

    for kind in ("information", "warning", "critical", "question"):
        setattr(QMessageBox, kind, _static(kind))

    def _exec(self, *_a):
        run.log(f"(dialog '{self.windowTitle()}' closed automatically)")
        return 0

    QDialog.exec = _exec
    QMessageBox.exec = _exec
    m._ask_choice = lambda _p, title, text, _c: (run.log(f"(question '{title}' "
                                                          f"cancelled) {text[:200]}"), -1)[1]


def _plan(m, w, opts: dict, run: _Run) -> list:
    """The pieces still to scan, as `_plan_gap_scan` finds them: missing from the library,
    or held only in part (thin)."""
    lib = m._library()
    cams = w._selected_cam_keys()
    tz = m.TZ_PRAGUE or m.timezone.utc
    today = datetime.now(tz).date()
    if opts["days"]:
        days = sorted(set(opts["days"]))
    else:
        days = [(today - timedelta(days=k)).isoformat()
                for k in range(opts["lookback"], 0, -1)]
    days = [d for d in days if d < today.isoformat()]
    if not days:
        return []
    d0 = datetime.strptime(days[0], "%Y-%m-%d").replace(tzinfo=tz)
    d1 = datetime.strptime(days[-1], "%Y-%m-%d").replace(tzinfo=tz) + timedelta(days=1)
    if opts["hours"]:
        h0, h1 = opts["hours"]
        d0 = d0.replace(hour=h0)
        d1 = d0.replace(hour=0) + timedelta(hours=h1)
    w._start_dt, w._end_dt = d0, d1
    w._tw_picked = True
    lo, hi = w._window_ns()
    need = w._library_needed(lo, hi)
    if not need:
        return []
    want = set(days)
    miss = [s for s in w._library_missing(cams, lo, hi)
            if m.pm_library.day_of(s[0]) in want]
    thin_days = sorted({d for d, _c, _r in lib.thin_days(cams, lo, hi, need) if d in want})
    thin_sp: list = []
    for d in thin_days:
        thin_sp += m.pm_library.intersect(need, [list(m.pm_library.day_bounds(d))])
    redo = m.pm_library.merge(miss + thin_sp)
    if thin_days:
        run.log("Read only in part before, scanned again: " + ", ".join(thin_days))
    return redo


def run(m, argv: list) -> int:
    """The whole night scan. Returns the exit code (0 done or nothing to do, 1 failed,
    2 skipped)."""
    try:
        opts = parse_args(argv)
    except ValueError as exc:
        print(f"night scan: bad argument ({exc})", file=sys.stderr)
        return 1
    run_ = _Run(m, opts)
    run_.log("Night scan: " + " ".join(argv[1:]))

    # Since 11 Dec 2026 the scan runs beside an open window: the library and History take
    # turns at writing (`pm_library.cross_process_lock`) and the window reads the night's
    # days back. Only a second night scan is refused.
    if mutex_exists(WINDOW_MUTEX):
        run_.log("The Pulser Monitor window is open — scanning beside it")
    if not hold_mutex(NIGHT_MUTEX):
        run_.res["status"] = "skipped"
        run_.res["note"] = "another night scan was running"
        run_.write_result()
        return 2

    from PySide6.QtCore import QTimer
    app = m.QApplication.instance() or m.QApplication(sys.argv)
    m.apply_app_style(app)
    _silence_dialogs(m, run_)
    # Baselines of the weaker check from the days before (History, library), as in the window.
    m._REF_PREV_SOURCE[0] = m._ref_prev_lookup

    w = m.PulserMonitorWidget()          # never shown
    run_.w = w
    orig_log = w._log_msg

    def _log(msg: str):
        run_.log(msg)
        try:
            orig_log(msg)
        except Exception:
            pass
    w._log_msg = _log

    if opts["cams"]:
        wanted = {k for k in m.CAMERAS if m._cam_label(k).upper() in opts["cams"]
                  or k.upper() in opts["cams"]}
        for k, chk in w._cam_checks.items():
            chk.setChecked(k in wanted)
    for k, chk in w._cam_checks.items():
        if not w._rois_by_camera.get(k):
            chk.setChecked(False)
            run_.log(f"{m._cam_label(k)}: no pulser boxes — left out")
    if not w._selected_cam_keys():
        run_.res["status"] = "error"
        run_.res["note"] = "no array has pulser boxes"
        run_.write_result()
        return 1

    if not m._library().enabled:
        run_.res["status"] = "error"
        run_.res["note"] = "the data library is switched off"
        run_.write_result()
        return 1

    redo = _plan(m, w, opts, run_)
    lo, hi = w._window_ns()
    # The same cut `_start_day_chain` makes — here only to say what will be scanned.
    pieces = w._day_pieces(redo, w._library_needed(lo, hi) or redo) if redo else []
    run_.res["planned"] = sorted({m.pm_library.day_of(a) for a, _b in pieces})
    if not pieces:
        run_.res["status"] = "nothing"
        run_.log("Nothing missing — every day is in the library")
        run_.write_result()
        return 0
    run_.log("To scan: " + ", ".join(m._span_text(a, b) for a, b in pieces))

    def _finish(status: str, note: str = "") -> None:
        if run_.done:
            return
        run_.done = True
        chain = getattr(w, "_gap_chain", None)
        left = [m.pm_library.day_of(a) for a, _b in (chain or {}).get("gaps", [])]
        scanned = {d["day"] for d in run_.res["days"]}
        run_.res["remaining"] = sorted(set(left) | (set(run_.res["planned"]) - scanned))
        if status == "ok" and run_.res["remaining"]:
            status = "partial"
        if status == "ok" and run_.errors:
            status = "error"
        run_.res["status"] = status
        run_.res["note"] = note
        waited = time.monotonic()

        def _wait_history():
            if getattr(w, "_hist_saving", False) and time.monotonic() - waited < HIST_WAIT_S:
                QTimer.singleShot(1000, _wait_history)
                return
            run_.write_result()
            run_.log(f"Night scan finished: {run_.res['status']}")
            try:
                w.shutdown()
            except Exception:
                pass
            app.exit(0 if run_.res["status"] in ("ok", "nothing") else 1)
        _wait_history()

    def _hook(event: str, widget) -> None:
        if event == "day":
            lo, hi = widget._scan_window_ns()
            day = m.pm_library.day_of(lo)
            cams = {}
            for cam, a in widget._analysis_by_camera.items():
                cams[m._cam_label(cam)] = cam_summary(
                    m, cam, a, widget._scan_counts.get(cam),
                    widget._unreadable_by_camera.get(cam))
            now = time.monotonic()
            run_.res["days"].append({
                "day": day, "from": m._ns_to_dt(lo).strftime("%H:%M"),
                "to": ("24:00" if m._ns_to_dt(hi).date() != m._ns_to_dt(lo).date()
                       else m._ns_to_dt(hi).strftime("%H:%M")),
                "took_s": int(now - run_.day_t0), "cams": cams})
            run_.day_t0 = now
            run_.write_result()
            chain = getattr(widget, "_gap_chain", None)
            if chain and chain.get("gaps") and stop_due(datetime.now(), opts["stop_at"],
                                                        run_.started):
                run_.log(f"Past {opts['stop_at']}: the days left wait for the next night")
                run_.res["remaining"] = [m.pm_library.day_of(a) for a, _b in chain["gaps"]]
                chain["gaps"] = []
        elif event == "done":
            QTimer.singleShot(0, lambda: _finish("ok"))
        elif event == "stopped":
            # The error line is logged right after this: read it on the next turn.
            QTimer.singleShot(0, lambda: _finish("error", (run_.errors or [""])[-1][:300]))

    w._night_hook = _hook

    def _watchdog():
        if run_.done:
            return
        if time.monotonic() - run_.t0 > MAX_RUN_S:
            run_.log("Night scan took too long — stopped")
            w.cancel_scan()
            _finish("error", "stopped after 10 hours")
            return
        QTimer.singleShot(30_000, _watchdog)

    def _start():
        try:
            if not w._start_day_chain(redo):
                _finish("nothing")
        except Exception as exc:              # noqa: BLE001 — reported, never a hang
            run_.log(f"ERROR starting the scan: {exc}")
            _finish("error", str(exc)[:300])

    QTimer.singleShot(0, _start)
    QTimer.singleShot(30_000, _watchdog)
    code = app.exec()
    if not run_.done:
        run_.res["status"] = "error"
        run_.res["note"] = run_.res["note"] or "ended unexpectedly"
        run_.write_result()
        code = 1
    return code

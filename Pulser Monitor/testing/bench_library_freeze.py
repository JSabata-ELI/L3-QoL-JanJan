"""How long the window stops answering during "Show from library" (operator, 9 Dec 2026:
a year shown from the library left the window stuck for ~20 minutes).

Runs the real `_show_from_library` on the real library (%LOCALAPPDATA%\\PulserMonitor\\
library, only read) in a hidden window (QT_QPA_PLATFORM=minimal:enable_fonts: nothing on
screen, the keyboard focus is never taken), until everything is drawn ahead and quiet.

A 20 ms heartbeat timer runs on the window's thread; a watcher thread notes every time it
was late by more than --gap seconds, with what the window's thread was doing meanwhile
(its stack, sampled) and the status line shown. When the window's thread sat idle in the
event loop and still missed the beat, another thread held the Python lock: those samples
name the busy thread instead.

    python testing/bench_library_freeze.py --start 2026-11-01 --end 2026-12-01

Nothing is written to the library or the History (both stay off for a headless run, the
library is only read here).
"""
import argparse
import collections
import os
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import pm_library  # noqa: E402

os.environ.setdefault("PULSER_MONITOR_LIBRARY_DIR", str(pm_library.default_folder()))

import main as pm  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

_OURS = ("main.py", "pm_library.py", "pm_measure.py", "pm_ptm1.py")


def _where(frame, depth: int = 4) -> str:
    """The innermost few frames of our own files, innermost first ('fn:line < …')."""
    out = []
    for fs in reversed(traceback.extract_stack(frame)):
        if os.path.basename(fs.filename) in _OURS and fs.name != "_beat":
            out.append(f"{fs.name}:{fs.lineno}")
            if len(out) >= depth:
                break
    if not out:
        fs = traceback.extract_stack(frame)[-1]
        out.append(f"{os.path.basename(fs.filename)}:{fs.name}:{fs.lineno}")
    return " < ".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True, help="YYYY-MM-DD[ HH:MM]")
    ap.add_argument("--end", required=True, help="YYYY-MM-DD[ HH:MM] (not included)")
    ap.add_argument("--cams", default="", help="e.g. PD1M1,PD2M1 (default: all ticked)")
    ap.add_argument("--gap", type=float, default=0.3, help="report beats late by this (s)")
    ap.add_argument("--max-min", type=float, default=45.0, help="give up after (min)")
    args = ap.parse_args()

    def _dt(s):
        return datetime.strptime(s, "%Y-%m-%d %H:%M" if " " in s else "%Y-%m-%d")

    app = QApplication.instance() or QApplication([])
    pm.apply_app_style(app)
    # No dialog may open: "Go on?" is answered yes, notes are printed.
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
    QMessageBox.information = staticmethod(lambda *a, **k: print("INFO:", a[2] if len(a) > 2 else a))
    QMessageBox.warning = staticmethod(lambda *a, **k: print("WARNING:", a[2] if len(a) > 2 else a))

    w = pm.PulserMonitorWidget()
    w.resize(1600, 950)
    w.show()
    app.processEvents()
    w._start_dt, w._end_dt = _dt(args.start), _dt(args.end)
    if args.cams:
        want = set(args.cams.split(","))
        for k, chk in w._cam_checks.items():
            chk.setChecked(k in want)

    main_id = threading.get_ident()
    t0 = time.perf_counter()
    st = dict(beat=t0, status="", phase_log=[], done=False)
    gaps: list = []            # (start s, length s, status, Counter of stacks, other)

    def _beat():
        now = time.perf_counter()
        st["beat"] = now
        txt = (w._status_lbl.text() or "").split("\n")[0]
        rep = (w._report_lbl.text() or "").split("\n")[0] if w._report_lbl.isVisible() else ""
        s = f"{txt} | {rep}" if rep else txt
        if s != st["status"]:
            st["status"] = s
            st["phase_log"].append((now - t0, s))

    hb = QTimer()
    hb.setInterval(20)
    hb.timeout.connect(_beat)
    hb.start()

    def _watch():
        cur = None
        while not st["done"]:
            time.sleep(0.05)
            now = time.perf_counter()
            late = now - st["beat"]
            if late > args.gap:
                if cur is None:
                    cur = dict(start=st["beat"] - t0, status=st["status"],
                               stacks=collections.Counter(), other=collections.Counter(),
                               last=0.0)
                if now - cur["last"] >= 0.2:
                    cur["last"] = now
                    frames = sys._current_frames()
                    f = frames.get(main_id)
                    if f is not None:
                        cur["stacks"][_where(f)] += 1
                    # What the other threads running our code are doing meanwhile.
                    for tid, fr in frames.items():
                        if tid in (main_id, threading.get_ident()):
                            continue
                        if any(os.path.basename(fs.filename) in _OURS
                               for fs in traceback.extract_stack(fr)):
                            cur["other"][_where(fr, 2)] += 1
            elif cur is not None:
                gaps.append((cur["start"], st["beat"] - t0 - cur["start"], cur["status"],
                             cur["stacks"], cur["other"]))
                cur = None

    threading.Thread(target=_watch, daemon=True).start()

    quiet = dict(since=None)

    def _check_done():
        busy = (getattr(w, "_scanning", False) or getattr(w, "_report_busy", False)
                or bool(getattr(w, "_prebuild", None))
                or getattr(w, "_prebuild_ticking", False)
                or getattr(w, "_hist_saving", False))
        now = time.perf_counter()
        if busy:
            quiet["since"] = None
        elif quiet["since"] is None:
            quiet["since"] = now
        elif now - quiet["since"] > 3.0:
            app.quit()
        if now - t0 > args.max_min * 60:
            print("GAVE UP: still busy after", args.max_min, "min")
            app.quit()

    done_t = QTimer()
    done_t.setInterval(250)
    done_t.timeout.connect(_check_done)
    QTimer.singleShot(200, w._show_from_library)
    QTimer.singleShot(1500, done_t.start)
    app.exec()
    st["done"] = True
    total = time.perf_counter() - t0

    print(f"\nWindow {args.start} – {args.end}: whole job {total:.0f} s")
    print("\nStatus line over time (day-by-day reading lines: one per 10 s):")
    shown_t, shown_head = -1e9, None
    for t, s in st["phase_log"]:
        head = " ".join(s.split()[:2])
        if head == shown_head and t - shown_t < 10:
            continue
        shown_t, shown_head = t, head
        print(f"  {t:7.1f} s  {s[:110]}")
    frozen = sum(g[1] for g in gaps)
    print(f"\nWindow not answering (beats late > {args.gap} s): {len(gaps)} times, "
          f"{frozen:.0f} s in all, longest {max((g[1] for g in gaps), default=0):.1f} s")
    print("\nLongest 25:")
    for start, dur, status, stacks, other in sorted(gaps, key=lambda g: -g[1])[:25]:
        print(f"  at {start:7.1f} s  {dur:6.1f} s  [{status[:70]}]")
        for wh, n in stacks.most_common(3):
            print(f"        window thread x{n}: {wh}")
        for wh, n in other.most_common(2):
            print(f"        other thread  x{n}: {wh}")
    # The same, summed by what the window's thread was doing.
    by = collections.Counter()
    for start, dur, status, stacks, other in gaps:
        if stacks:
            top = stacks.most_common(1)[0][0].split(" < ")[-1]
            by[top] += dur
    print("\nFrozen time by the outermost of our functions on the window's thread:")
    for k, v in by.most_common(15):
        print(f"  {v:7.1f} s  {k}")
    try:
        import psutil
        print(f"\nPeak memory of this process: "
              f"{psutil.Process().memory_info().peak_wset / 2**30:.1f} GB")
    except Exception:
        pass


if __name__ == "__main__":
    main()

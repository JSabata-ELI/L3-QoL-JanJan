"""Drawing the tabs ahead gives way to the operator (9 Dec 2026: "I cannot move in Pulser
Monitor while it draws or loads" — a year's pages took 5-45 s each, back to back).

  - a page drawn AHEAD stops at its next step when a click / key waits (`_DrawYield`), the
    page goes back to the front of the queue, and nothing after the step runs;
  - a page the operator is looking at (not ahead) is never cut short that way;
  - while the operator works in the window, the round waits and says so in the status line;
  - the status line and the bar show "Preparing the tabs k of n" for the whole round;
  - Stop with no scan running ends the round;
  - History cut short is drawn in full next time (its "drawn" mark is cleared);
  - a step on a worker thread does nothing.

No window is shown (offscreen); the Windows input checks are replaced by stubs.
    python testing/test_prebuild_gives_way.py
"""
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import main as pm  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
failures = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: got {got!r}, want {want!r}")
    if not ok:
        failures.append(label)


def main():
    w = pm.PulserMonitorWidget()
    waiting = [False]
    busy = [False]
    pm._user_input_waiting = lambda: waiting[0]
    pm._user_busy_here = lambda quiet_s=1.5: busy[0]

    print("A page drawn ahead gives way at its next step")
    reached = []
    waiting[0] = True
    with w._drawing("Drawing test", ahead=True):
        time.sleep(0.15)
        pm._draw_step("second", 0.5)
        reached.append("after")
    check("given way", w._draw_yielded, True)
    check("nothing after the step ran", reached, [])

    print("A page in front is not cut short")
    reached = []
    with w._drawing("Drawing test"):
        time.sleep(0.15)
        pm._draw_step("second", 0.5)
        reached.append("after")
    check("drawn to the end", (w._draw_yielded, reached), (False, ["after"]))
    waiting[0] = False

    print("The round: back to the front of the queue, the bar for the whole round")
    calls = []

    def fake_refresh(force=False):
        calls.append("hist")
        time.sleep(0.15)
        pm._draw_step("reading", 0.1)
        calls.append("hist done")

    w._tab_hist.refresh = fake_refresh
    w._status_lbl.setText("Done — test")
    w._prebuild = [("hist", None)]
    w._prebuild_total = 1
    w._prebuild_done = 0
    w._prebuild_ticking = True
    waiting[0] = True
    w._prebuild_next()
    check("History gave way", calls, ["hist"])
    check("...and is first in the queue again", w._prebuild, [("hist", None)])
    check("...not counted as done", w._prebuild_done, 0)
    check("the line says it waits", "waits while you work" in w._status_lbl.text(), True)
    check("the bar shows", w._prog.isVisibleTo(w), True)
    check("Stop is on for the round", w._btn_stop.isEnabled(), True)

    print("The operator works in the window: the round waits")
    waiting[0] = False
    busy[0] = True
    calls.clear()
    w._prebuild_next()
    check("nothing drawn while busy", (calls, w._prebuild), ([], [("hist", None)]))
    busy[0] = False
    w._prebuild_next()
    check("drawn once quiet", calls, ["hist", "hist done"])
    check("round over", w._prebuild, [])
    w._prebuild_next()                      # the timer's last tick
    check("the line as before", w._status_lbl.text(), "Done — test")
    check("the bar gone", w._prog.isVisibleTo(w), False)
    check("Stop off again", w._btn_stop.isEnabled(), False)

    print("Stop with no scan ends the round")
    w._prebuild = [("hist", None), ("hist", None)]
    w._prebuild_total = 2
    w._prebuild_done = 0
    w._prebuild_progress()
    w.cancel_scan()
    check("queue emptied", w._prebuild, [])
    check("the line as before", w._status_lbl.text(), "Done — test")

    print("History cut short is drawn in full next time")
    h = pm._HistoryTab.__dict__.get("refresh")
    tab = type(w._tab_hist)()
    tab._drawn = ("old",)
    orig = tab._refresh_now

    def raising(state):
        raise pm._DrawYield()
    tab._refresh_now = raising
    try:
        tab.refresh(force=True)
    except pm._DrawYield:
        pass
    check("drawn mark cleared", tab._drawn, None)
    tab._refresh_now = orig
    check("(refresh is the History's own)", h is not None, True)

    print("A step on a worker thread does nothing")
    seen = []
    pm._DRAW_PROGRESS[0] = lambda text, frac: seen.append(text)
    th = threading.Thread(target=lambda: pm._draw_step("worker", 0.5))
    th.start()
    th.join()
    pm._draw_step("window", 0.5)
    pm._DRAW_PROGRESS[0] = None
    check("only the window's step", seen, ["window"])

    w.deleteLater()
    print("")
    print("ALL PASS" if not failures else f"{len(failures)} FAILED: {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())

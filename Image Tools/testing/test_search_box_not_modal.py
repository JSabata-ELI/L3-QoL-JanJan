"""The "Searching…" box must not lock Image Tools.

The user (02.11.2026): during a 23-day search nothing in the program could be
clicked — the progress box was application-modal for minutes. Pinned here:

  * `_exec_progress` returns at once (the caller is not stuck in a local loop);
  * the box, once shown, is non-modal and comes up without taking the keyboard;
  * a result emitted from the worker thread AFTER the caller returned still
    arrives (the signal carrier is kept alive), closes the box and frees it;
  * `_take_search_slot` cancels the older search when a newer one starts.

Offscreen, no share and no archiver.
"""
import sys
import threading
import time

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QDialog

FAILURES: "list[str]" = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILURES.append(msg)


def pump(app, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


class _Sig(QObject):
    done = Signal(dict)


def run_box(m, app):
    dlg = QDialog()
    sig = _Sig()
    got = {}

    def on_signal(data):
        got.update(data)
        dlg.accept()
    sig.done.connect(on_signal)

    def worker(s=sig):
        time.sleep(1.0)
        s.done.emit({"_final": 1})

    threading.Thread(target=worker, daemon=True).start()
    t0 = time.time()
    m._exec_progress(dlg, delay_ms=200, keep=(sig,))
    check(time.time() - t0 < 0.1, "_exec_progress returns at once")
    del sig     # only _exec_progress and the worker hold the carrier now
    pump(app, 0.5)
    check(dlg.isVisible(), "box shown while the work runs")
    check(dlg.windowModality() == Qt.WindowModality.NonModal, "box is non-modal")
    check(dlg.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating),
          "box does not take the keyboard")
    check(QApplication.activeModalWidget() is None, "no modal widget blocks input")
    pump(app, 1.5)
    check(got.get("_final") == 1, "result from the worker arrives after return")
    check(not m._LIVE_PROGRESS, "box and carrier released once closed")


def run_slot(m):
    owner = type("Owner", (), {})()
    first, second = threading.Event(), threading.Event()
    take = None
    for name in dir(m):
        cls = getattr(m, name)
        if isinstance(cls, type) and hasattr(cls, "_take_search_slot"):
            take = cls._take_search_slot
            break
    check(take is not None, "_take_search_slot exists")
    if take is None:
        return
    take(owner, first)
    take(owner, second)
    check(first.is_set() and not second.is_set(), "newer search cancels the older")
    check(owner._search_cancel is second, "newer search owns the slot")


def main():
    m = load_finder()
    app = QApplication.instance() or QApplication(sys.argv)
    run_box(m, app)
    run_slot(m)
    print("\n" + ("ALL OK" if not FAILURES else f"{len(FAILURES)} FAILED"))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())

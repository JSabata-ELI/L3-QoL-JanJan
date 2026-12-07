"""Stop loading, then a new load: the progress bar starts from 0 (30.10.2026).

The stopped load's worker still runs to its end and reports "96 %" and
"100 %" on its way out. Those used to land on the next load's bar, which never
goes backwards — so a preset picked after Stop loading showed 100 % at once.

    python testing/test_progress_after_stop.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import test_smoke as smoke          # noqa: E402  (mocks, temp files, QApplication)

FAILURES = []


def check(name, cond, detail=""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def main() -> int:
    smoke._install_network_mock()
    smoke._install_dialog_mocks()
    w = smoke._new_widget()
    smoke._set_pvs(w, ("L3-TEST-A:Energy", "L3-TEST-B:Energy"))

    w._on_load_clicked()
    old_sig = w._load_sig
    w._stop_loading()
    check("Stop loading clears the bar", w._progress_bar.value() == 0,
          str(w._progress_bar.value()))

    # The next load (a preset change) starts; then the stopped worker's
    # last reports arrive.
    w._on_load_clicked()
    old_sig.pct.emit(96)
    old_sig.pct.emit(100)
    old_sig.progress.emit("stale text from the stopped load")
    smoke._app.processEvents()
    check("the stopped load's 100 % does not reach the new bar",
          w._progress_bar.value() < 96, str(w._progress_bar.value()))
    check("…nor its status text",
          "stale" not in w._lbl_status.text(), w._lbl_status.text())

    w._load_sig.pct.emit(40)
    smoke._app.processEvents()
    check("the running load still moves the bar", w._progress_bar.value() >= 40,
          str(w._progress_bar.value()))
    smoke._pump_until(lambda: not w._load_in_flight)

    if FAILURES:
        print(f"\n{len(FAILURES)} check(s) FAILED")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

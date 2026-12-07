"""The Workshop computes on a worker, with progress and Stop — the window keeps going.

Checked:

  * Median, blur, sharpen and edges computed in strips give exactly what one call
    over the whole frame gives (grey and colour, 8-bit and 16-bit counts).
  * While a heavy median runs, the GUI event loop keeps turning: a 20 ms timer still
    fires on time (the longest gap is measured), and the progress bar moves.
  * Stop: the job ends, the image is unchanged, and the bar goes away.
  * Finished: the image is filtered and Undo brings the original back.
  * An image changed while its filter was computing is not overwritten.

The window is never shown (no focus is taken).

Not shipped: the builder keeps test_* out of the bundle.

    python testing/test_workshop_background_jobs.py
"""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_TMP = Path(tempfile.mkdtemp(prefix="eli_wk_jobs_test_"))
os.environ["APPDATA"] = str(_TMP)

import numpy as np                                              # noqa: E402
import wk_t                                                     # noqa: E402
from PySide6.QtCore import QTimer                               # noqa: E402
from PySide6.QtWidgets import QApplication                      # noqa: E402

FAILURES: list = []


def check(ok: bool, what: str, detail: str = ""):
    print(("  ok   " if ok else "  FAIL ") + what + (("  -- " + detail) if detail else ""))
    if not ok:
        FAILURES.append(what)


def strips_match():
    print("Strips give the same answer")
    rng = np.random.default_rng(1)
    grey = rng.integers(0, 255, (203, 157), dtype=np.uint8)
    deep = rng.integers(0, 4095, (203, 157)).astype(np.uint16)
    colour = rng.integers(0, 255, (131, 97, 3), dtype=np.uint8)
    cases = [("median r=1", lambda a: wk_t.median(a, 1), wk_t.filter_halo("median", 1)),
             ("median r=4", lambda a: wk_t.median(a, 4), wk_t.filter_halo("median", 4)),
             ("blur s=2.5", lambda a: wk_t.gaussian(a, 2.5),
              wk_t.filter_halo("gaussian", 2.5)),
             ("sharpen", lambda a: wk_t.sharpen(a, 1.5), wk_t.filter_halo("sharpen", 1)),
             ("edges", wk_t.edges, wk_t.filter_halo("edges", 0))]
    for name, fn, halo in cases:
        for kind, a in (("grey", grey), ("16-bit", deep), ("colour", colour)):
            whole = fn(a)
            parts = wk_t.by_strips(fn, a, halo, strips=9)
            same = whole.dtype == parts.dtype and np.array_equal(whole, parts)
            check(same, f"{name}, {kind}",
                  "" if same else f"max diff {np.abs(whole.astype(float) - parts).max()}")


def wait(panel, timeout=60.0):
    end = time.monotonic() + timeout
    while panel._jobs.busy() and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    QApplication.processEvents()


def responsive(panel):
    print("The window keeps answering")
    rng = np.random.default_rng(2)
    big = rng.integers(0, 255, (2400, 3000), dtype=np.uint8)
    panel.receive_image(big, "big", read_counts=False)
    QApplication.processEvents()
    slot = panel._slot()
    before = slot.base

    ticks = []
    t = QTimer()
    t.setInterval(20)
    t.timeout.connect(lambda: ticks.append(time.perf_counter()))
    t.start()
    seen = []
    bar = panel._job_bar
    panel._apply_to_both(lambda a: wk_t.median(a, 4), "Median done.",
                         caption="Median filter", halo=wk_t.filter_halo("median", 4))
    check(panel._jobs.busy(), "the median runs in the background")
    check(not bar.isHidden(), "the progress bar is up")
    t0 = time.perf_counter()
    while panel._jobs.busy() and time.perf_counter() - t0 < 120:
        QApplication.processEvents()
        seen.append(bar._bar.value())
        time.sleep(0.005)
    QApplication.processEvents()
    t.stop()
    took = time.perf_counter() - t0
    gaps = np.diff(ticks) if len(ticks) > 1 else np.array([took])
    check(len(ticks) > 5 and float(gaps.max()) < 0.5,
          "a 20 ms timer kept firing while it computed",
          f"{len(ticks)} ticks in {took:.1f} s, longest gap {gaps.max() * 1000:.0f} ms")
    check(len(set(v for v in seen if v > 0)) >= 3, "the bar moved",
          f"{sorted(set(seen))[:6]}…")
    check(bar.isHidden(), "the bar goes away when done")
    check(slot.base is not before and np.array_equal(slot.base, wk_t.median(before, 4)),
          "the image is filtered")
    panel._undo() if hasattr(panel, "_undo") else slot.undo()
    QApplication.processEvents()
    check(np.array_equal(panel._slot().base, before), "Undo brings the original back")


def stop(panel):
    print("Stop")
    slot = panel._slot()
    before = slot.base
    panel._apply_to_both(lambda a: wk_t.median(a, 6), "Median done.",
                         caption="Median filter", halo=wk_t.filter_halo("median", 6))
    for _ in range(3):
        QApplication.processEvents()
        time.sleep(0.02)
    panel._job_bar._stop.click()
    wait(panel)
    check(not panel._jobs.busy(), "the job ends")
    check(slot.base is before, "the image is unchanged")
    check(panel._job_bar.isHidden(), "the bar goes away")
    check("stopped" in panel._message, "the status line says so", panel._message)


def changed_meanwhile(panel):
    print("Changed while computing")
    slot = panel._slot()
    panel._apply_to_both(lambda a: wk_t.median(a, 4), "Median done.",
                         caption="Median filter", halo=wk_t.filter_halo("median", 4))
    edited = np.zeros_like(slot.base)
    slot.base = edited                               # e.g. an Undo meanwhile
    wait(panel)
    check(slot.base is edited, "the result is not written over the changed image")
    check("not applied" in panel._message, "and the status line says why",
          panel._message)


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    strips_match()
    panel = wk_t.WorkshopWidget()
    panel.resize(1400, 900)
    responsive(panel)
    stop(panel)
    changed_meanwhile(panel)
    print("FAILED: " + ", ".join(FAILURES) if FAILURES else "all ok")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())

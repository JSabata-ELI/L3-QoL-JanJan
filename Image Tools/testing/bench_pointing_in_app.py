"""Pointing analysis inside the real Viewer vs the bare task, on the same frames.

    python testing/bench_pointing_in_app.py --folder DIR [--n 300]

Offscreen. If the in-app run takes much longer than the bare task, something in the
program around the analysis (GUI thread, timers, other workers) slows it down.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench_common as B                                             # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", required=True)
    ap.add_argument("--n", type=int, default=300)
    a = ap.parse_args()

    m = B.load_slider()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)

    paths = sorted(Path(a.folder).glob("*.png"))[:a.n]
    items = []
    for p in paths:
        try:
            items.append(m.Item(p, int(p.stem.rsplit("_", 1)[-1])))
        except ValueError:
            pass
    items.sort(key=lambda it: it.ts_ns)
    print(f"{len(items)} frames")

    # 1. Bare task, no GUI around it.
    sig = m.PointingAnalysisSignals()
    box = {}
    sig.finished.connect(lambda r: box.setdefault("bare", r))
    task = m.PointingAnalysisTask(items, 90.0, 1.0, sig, method="peak")
    t = time.perf_counter()
    task.run()
    app.processEvents()
    t_bare = time.perf_counter() - t
    print(f"  bare task:  {t_bare:6.1f} s  ({t_bare / len(items) * 1000:.0f} ms/frame)")

    # 2. The same frames through the Viewer's Run Analysis.
    v = m.Viewer()
    v.resize(1400, 900)
    v.show()
    app.processEvents()
    v.items = list(items)
    v._cam_names = [Path(a.folder).name]
    progress = []
    orig = v._set_pointing_progress

    def note(done):
        progress.append((time.perf_counter(), done))
        orig(done)
    v._set_pointing_progress = note
    t = time.perf_counter()
    v.run_pointing_analysis()
    ok = B.wait_for(lambda: not v.pointing_progress.isVisible(), timeout_s=900, tick_ms=5)
    t_app = time.perf_counter() - t
    print(f"  in the app: {t_app:6.1f} s  ({t_app / len(items) * 1000:.0f} ms/frame)"
          f"  finished={ok}  ratio {t_app / t_bare:.1f}x")
    if progress:
        print(f"  progress updates: {len(progress)}, last at "
              f"{progress[-1][0] - t:.1f} s (done={progress[-1][1]})")


if __name__ == "__main__":
    main()

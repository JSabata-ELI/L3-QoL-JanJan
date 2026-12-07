"""Dragging the pointing graph's shot slider: how long does the GUI freeze?

    python testing/bench_pointing_drag.py --hour "\\\\users-L3...\\2026\\12\\02\\10"
    python testing/bench_pointing_drag.py --hour ... --old     (the 120 ms click path)

Offscreen, real share. Opens C310 + C076 for one hour, runs Pointing Analysis, then
drags the knob of the "X, Y over shots" slider across the graph through the panel's
real mouse handling, the way a hand does (a move every ~16 ms). Prints the longest
GUI-thread gap (a frozen window) and how many tile paints reached the screen.

--old switches the drag back to the pre-3.12.2026 behaviour: every 120 ms the full
exact-frame display of every camera (point_clicked), no scrub mode.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench_common as B                                             # noqa: E402

CAMS = ("L3-OM1FF-C310-_-IMG", "C03-076-SBM5FF-_-IMG")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hour", required=True, action="append",
                    help="an hour folder holding both cameras; repeat for a longer window")
    ap.add_argument("--fake-analysis", action="store_true",
                    help="skip reading frames for the analysis (random points, real "
                         "plumbing) — the drag does not depend on the measured values")
    ap.add_argument("--old", action="store_true")
    ap.add_argument("--drag-s", type=float, default=6.0)
    ap.add_argument("--profile", action="store_true", help="print where the drag's time goes")
    ap.add_argument("--wait-prox", type=float, default=1.0,
                    help="preview fraction to reach before dragging (0 = drag cold)")
    a = ap.parse_args()

    m = B.load_slider()
    from PySide6.QtCore import QEvent, QPointF, Qt, QCoreApplication
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    hours = [Path(h) for h in a.hour]
    names = [c for c in CAMS if (hours[0] / c).is_dir()]
    v = m.Viewer()
    try:
        v._diag_timer.stop()
    except Exception:
        pass
    v.resize(1600, 1000)
    v.show()
    v._start_multi_cam_scan(names, [[h / c for h in hours if (h / c).is_dir()]
                                    for c in names], None, False, None)
    if not B.wait_for(lambda: v._cam_ts and all(len(c) for c in v._cam_ts), 600):
        print("scan found no frames"); return 1
    print(f"cameras {names}: {[len(c) for c in v._cam_ts]} frames")

    if a.fake_analysis:
        import random
        m.PointingAnalysisTask._process_one = staticmethod(
            lambda item, *_a, **_k: (item.ts_ns, random.gauss(0, 3), random.gauss(0, 3),
                                     1000, 1000, 1000.0, False))
        # The graph of the first camera only, as when one tile is selected.
        full = v._pointing_target_cams
        v._pointing_target_cams = lambda: full()[:1]
    v.run_pointing_analysis()
    B.wait_for(lambda: not v.pointing_progress.isVisible(), 900)
    panel = v.pointing_panel
    if panel._ts_int is None:
        print("no pointing result"); return 1
    panel.set_view("time")
    B.wait_for(lambda: False, 1.0)
    print(f"pointing: {len(panel._ts_int)} shots")
    if a.old:
        panel._begin_drag_nav = lambda: None       # pre-fix: click path every 120 ms

    c = panel._canvas

    def mouse(kind, x, y):
        p = QPointF(x, y)
        ev = QMouseEvent(kind, p, QPointF(c.mapToGlobal(p.toPoint())),
                         Qt.MouseButton.LeftButton,
                         Qt.MouseButton.LeftButton if kind != QEvent.Type.MouseButtonRelease
                         else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        panel.eventFilter(c, ev)

    if a.wait_prox > 0:
        B.wait_for(lambda: B.proxy_fraction(v) >= a.wait_prox, 600)
    else:
        # A long window (33k frames a camera): the preview sweep is nowhere near done
        # when the user drags. Throw the previews away and let the sweep start over.
        v._proxy_cancel(drop=True)
        v.cache = m.PixCache(m.CACHE_SIZE)
        v._proxy_kick(300)
    print(f"preview at {B.proxy_fraction(v) * 100:.0f} % when the drag starts")
    x0, yt, x1, yb = panel._hs_rect_px(panel._hs_ax)
    ym = (yt + yb) / 2
    v._bench.clear()
    prof = None
    if a.profile:
        import cProfile
        prof = cProfile.Profile()
        prof.enable()
    gaps = []
    t0 = time.monotonic()
    mouse(QEvent.Type.MouseButtonPress, x0 + 3, ym)
    last = time.monotonic()
    while True:
        frac = (time.monotonic() - t0) / a.drag_s
        if frac >= 1.0:
            break
        mouse(QEvent.Type.MouseMove, x0 + 3 + frac * (x1 - x0 - 6), ym)
        QCoreApplication.processEvents()
        now = time.monotonic()
        gaps.append(now - last)
        last = now
        time.sleep(0.016)
        last += 0.016
    mouse(QEvent.Type.MouseButtonRelease, x1 - 3, ym)
    t_rel = time.monotonic()
    if prof is not None:
        prof.disable()
        import pstats
        st = pstats.Stats(prof)
        st.sort_stats("tottime").print_stats(25)
        st.print_callees("backend_qtagg.py.*paintEvent")
        st.print_callers("draw_idle|_draw_idle|\\(draw\\)")
    B.wait_for(lambda: False, 2.0)
    elapsed = time.monotonic() - t0
    gaps.sort()
    print(f"\n{'OLD' if a.old else 'NEW'} drag over {a.drag_s:.0f} s:")
    print(f"  GUI gaps: median {gaps[len(gaps) // 2] * 1000:.0f} ms, "
          f"95 % {gaps[int(len(gaps) * 0.95)] * 1000:.0f} ms, "
          f"longest {gaps[-1] * 1000:.0f} ms  ({len(gaps)} mouse moves handled)")
    print(f"  drag took {t_rel - t0:.1f} s of wall time for {a.drag_s:.0f} s of hand motion")
    B.report(v, names, elapsed, "paints during the drag")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""What one mouse-wheel notch costs on the Day-by-day wall with 8 cameras x 8 days.

The user (29.10.2026): "after a wheel step in Day by day (8 cameras) it sticks for
half a second". This puts a real wall in its real scroll pane, sends real wheel
events and times everything that runs on the GUI thread for each notch:

  * the scroll + repaint of what came into view,
  * the sharp copy of the tile now under the (unmoved) mouse, which fires 150 ms
    after every notch because the tiles slide under the pointer.

Offscreen, synthetic 1280 x 1024 frames, no share:

    python testing/bench_day_wall_wheel.py
    python testing/bench_day_wall_wheel.py --quality fast
"""
import argparse
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_day_wall import load_finder

N_CAMS, N_DAYS = 8, 8
PANE_W, PANE_H = 1500, 850


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--quality", default=None, help="fast | normal | full")
    ap.add_argument("--notches", type=int, default=6)
    args = ap.parse_args()
    import numpy as np
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QPoint, QPointF
    from PySide6.QtGui import QWheelEvent
    app = QApplication.instance() or QApplication(sys.argv)
    rng = np.random.default_rng(0)

    worst_all = 0.0
    for mode in ("cols", "rows"):
        shared = m._WallShared()
        if args.quality and hasattr(shared, "quality"):
            shared.quality = args.quality
        wall = m._DayWall(shared=shared)
        wall.set_layout_mode(mode)
        cells = []
        for d in range(N_DAYS):
            for c in range(N_CAMS):
                p = Path(f"wheel_{d}_{c}.png")
                arr = (rng.random((1024, 1280), dtype=np.float32) * 4000)
                if hasattr(m._DayWall, "_store_raw"):
                    m._DayWall._store_raw(shared, p, (arr, 4095.0))
                else:
                    shared.raw[p] = (arr, 4095.0)
                cells.append({"day": date(2026, 9, 1) + timedelta(days=d),
                              "cam": f"CAM{c}", "cam_folder": f"CAM{c}", "path": p,
                              "ts_ns": 1, "status": "found", "meta": {}})
        sc = m._WallScroll()
        sc.setWidgetResizable(True)
        sc.setWidget(wall)
        wall._scroll_host = sc
        sc.resize(PANE_W, PANE_H)
        sc.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        sc.show()
        wall.set_cells(cells)
        wall.set_display("Gradient", 0, None, 0, 0)
        t_end = time.monotonic() + 3
        while time.monotonic() < t_end:
            app.processEvents()
        sc.viewport().repaint()
        app.processEvents()

        vp = sc.viewport()
        mid = QPointF(vp.width() / 2, vp.height() / 2)
        worst = 0.0
        print(f"\n{mode}: {N_CAMS} cameras x {N_DAYS} days, pane {PANE_W}x{PANE_H}")
        for n in range(args.notches):
            ev = QWheelEvent(mid, vp.mapToGlobal(mid), QPoint(0, 0), QPoint(0, -120),
                             Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                             Qt.ScrollPhase.NoScrollPhase, False)
            t0 = time.perf_counter()
            sc.wheelEvent(ev)
            app.processEvents()
            vp.repaint()
            t_paint = time.perf_counter() - t0
            # The tile now under the unmoved mouse gets its sharp copy.
            wpos = wall.mapFrom(vp, mid.toPoint())
            wall._hover = wall._hit(wpos)
            t1 = time.perf_counter()
            if wall._hover >= 0:
                wall._make_hq()
                app.processEvents()
            t_hq = time.perf_counter() - t1
            # Idle time between notches, as a hand gives it (lets idle work run).
            t_end = time.monotonic() + 0.3
            while time.monotonic() < t_end:
                app.processEvents()
            worst = max(worst, t_paint + t_hq)
            print(f"  notch {n + 1}: scroll+paint {t_paint * 1000:6.0f} ms   "
                  f"sharp copy {t_hq * 1000:6.0f} ms")
        print(f"  worst notch: {worst * 1000:.0f} ms")
        worst_all = max(worst_all, worst)
        sc.hide()
    print(f"\nWORST over both layouts: {worst_all * 1000:.0f} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())

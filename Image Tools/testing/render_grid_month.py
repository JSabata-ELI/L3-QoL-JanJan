"""Render a month of days on a camera tab (2.11.2026: 33 square frames, PV strip on,
16 pt labels). The fitted grid had squeezed the pictures to ~55 px under their
captions; they must now fill the tile width and the wall scroll.

    python testing/render_grid_month.py [output folder]

Runs on the `minimal` platform with real fonts — nothing takes the keyboard focus.
"""
import os
import sys
from datetime import timedelta
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"

from test_finder_moment import load_finder                    # noqa: E402
from render_day_wall_vertical import DAY0, ns_at, frame       # noqa: E402

PANE_W, PANE_H = 1980, 1130
N_DAYS = 33


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")

    shared = m._WallShared()
    shared.cap_pt = 16.0
    shared.pv_on = True
    shared.pv_text = lambda p: "PTM1: 81.29 J   |   compressed SBW4: 11.98"
    wall = m._DayWall(shared=shared)
    wall.set_layout_mode("grid")
    cells = []
    for d in range(N_DAYS):
        day = DAY0 + timedelta(days=d)
        p = Path(f"month_{d}.png")
        arr, full = frame(d)[:2]
        s = min(arr.shape[:2])
        shared.raw[p] = (arr[:s, :s].copy(), full)
        cells.append({"day": day, "cam": "C03-035-PTM11wNF",
                      "cam_folder": "C03-035-PTM11wNF-_-IMG", "path": p,
                      "ts_ns": ns_at(day, 9, 17 * d % 60),
                      "status": "found", "meta": {"source": "pv"}})
    wall.set_cells(cells)
    sc = m._WallScroll()
    sc.setWidgetResizable(True)
    sc.setWidget(wall)
    wall._scroll_host = sc
    sc.resize(PANE_W, PANE_H)
    sc.show()
    app.processEvents()
    wall._relayout()
    app.processEvents()

    r = wall._rects[0]
    print(f"tile {r.width()} x {r.height()} px, caption+PV {wall._CAPTION_H} px, "
          f"picture height {r.height() - wall._CAPTION_H - 2 * wall._GAP} px, "
          f"wall {wall.minimumHeight()} px tall in a {PANE_H} px pane")
    out = out_dir / "grid_month.png"
    sc.grab().save(str(out))
    print("written:", out)
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())

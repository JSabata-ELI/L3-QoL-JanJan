"""Render the 09.11.2026 Day-by-day wall work so it can be LOOKED at and measured.

Runs on the `minimal` platform with real fonts — nothing appears on screen and no
window takes the keyboard focus:

    python testing/render_finder_2026_11_09.py [output folder]

For 4, 6 and 8 cameras over 5 days, in both layouts, at Fit and at every
"Image size" step, it prints the picture width and the caption height, and writes
one PNG per layout / camera count at Fit (and wrapped, when the wall can wrap):
  <mode>_<n>cams_fit.png, <mode>_<n>cams_wrap3.png
"""
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "minimal:enable_fonts"

from test_finder_moment import load_finder            # noqa: E402

PANE_W, PANE_H = 1240, 720
CAMS = ["C03-035-PTM11wNF", "C03-039-PAM10NF", "C03-040-PFM13NF",
        "C03-041-PASF1NF", "C03-051-WRT2DPNF", "C03-052-WRT3NF",
        "C03-053-OM1FF", "C03-054-SBW4NF"]
DAY0 = date(2026, 9, 1)


def ns_at(day, hour: int, minute: int = 0) -> int:
    from zoneinfo import ZoneInfo
    return int(datetime(day.year, day.month, day.day, hour, minute,
                        tzinfo=ZoneInfo("Europe/Prague")).timestamp() * 1e9)


def frame(seed: int):
    import numpy as np
    h, w = 1024, 1280
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot((yy - h / 2) / (h * 0.33), (xx - w / 2) / (h * 0.33))
    arr = np.exp(-(r ** 6)) * (3200 + 400 * np.sin(r * 9 + seed))
    return arr.astype("float32"), 4095.0


def build(m, app, n_cams: int, n_days: int, mode: str, wrap: int = 0):
    wall = m._DayWall()
    wall._shared.cap_pt = 11.0
    wall._shared.pv_on = True
    wall._shared.pv_text = lambda p: "SBW4 12.3 J   PTM1 0.81 J"
    wall.set_layout_mode(mode)
    if wrap and hasattr(wall, "set_wrap"):
        wall.set_wrap(wrap)
    cells = []
    for d in range(n_days):
        day = DAY0 + timedelta(days=d)
        for c, cam in enumerate(CAMS[:n_cams]):
            p = Path(f"vw_{mode}_{n_cams}_{d}_{c}.png")
            wall._shared.raw[p] = frame(d * 5 + c)
            cells.append({"day": day, "cam": cam, "cam_folder": cam + "-_-IMG",
                          "path": p, "ts_ns": ns_at(day, 9 + c, 17 * d % 60),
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
    return wall, sc


def measure(wall) -> str:
    r = wall._rects[0]
    return (f"tile {r.width()}x{r.height()}  caption {wall._CAPTION_H}px  "
            f"picture ~{r.width() - 2 * wall._GAP}px wide")


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    for mode in ("rows", "cols"):
        for n in (4, 6, 8):
            wall, sc = build(m, app, n, 5, mode)
            print(f"{mode} {n} cams Fit: {measure(wall)}")
            sc.grab().save(str(out_dir / f"{mode}_{n}cams_fit.png"))
            steps = wall.dd_steps()
            for i in range(len(steps)):
                wall.set_dd_index(i)
                app.processEvents()
                c, r, pw = steps[i][:3]
                print(f"   step {i}: {c} across x {r} down, picture {pw:.0f}px "
                      f"| {measure(wall)}")
            sc.hide()
            if hasattr(wall, "set_wrap"):
                wall, sc = build(m, app, n, 5, mode, wrap=3)
                print(f"{mode} {n} cams wrap 3: {measure(wall)}")
                sc.grab().save(str(out_dir / f"{mode}_{n}cams_wrap3.png"))
                sc.hide()
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())

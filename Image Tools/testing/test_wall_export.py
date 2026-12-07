"""The whole wall as one picture: `composite_image` renders the rows below the fold.

Pinned here: a rows wall taller than its pane composites to the full height (so
nothing below the fold is lost). The Save view button that used it is gone since
29.10.2026 — saving is the one Save window, pinned in test_save_frames.py.

Offscreen, no share and no archiver — the frames are generated PNGs in a temp
folder.
"""
import sys
import tempfile
import types
from datetime import date
from pathlib import Path

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_finder_moment import load_finder

FAILURES: "list[str]" = []
DAY = date(2026, 9, 1)


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def make_frame(path: Path, w=160, h=120):
    from PySide6.QtGui import QImage, QColor
    img = QImage(w, h, QImage.Format.Format_Grayscale8)
    img.fill(QColor(120, 120, 120))
    img.save(str(path), "PNG")


def build_cells(tmp: Path, n_days: int, cams=("PTM11WNF", "PAM1FF")) -> list:
    """`n_days` days × the cameras, each day carrying one marked region.

    A ROW ON THE DAY-BY-DAY WALL IS A CAMERA, so it is the number of CAMERAS that
    makes a wall taller than its pane; the days run across it."""
    from datetime import timedelta
    cells = []
    for i in range(n_days):
        day = DAY + timedelta(days=i)
        for cam in cams:
            p = tmp / f"{cam}_{i}.png"
            if not p.exists():
                make_frame(p)
            cells.append({
                "day": day, "cam": cam, "cam_folder": cam + "-_-IMG",
                "meta": {"source": "pv"}, "path": p, "ts_ns": None,
                "status": "found", "pick": None,
                "region": {"index": 1, "count": 1, "color": "#C62828",
                           "label": "08:00:00–09:00:00",
                           "t_start_ns": 1, "t_end_ns": 2},
                "row_key": (day, 1),
            })
    return cells


class _FakeTabs:
    """Just enough QTabWidget for the export: names, the current page, and a
    viewport size to state on a wall that was never shown."""

    def __init__(self, pages):
        self._pages = pages          # [(name, widget)]
        self._cur = 0

    def tabText(self, i):
        return self._pages[i][0]

    def currentIndex(self):
        return self._cur

    def currentWidget(self):
        return self._pages[self._cur][1]


class _FakePage:
    def __init__(self, w, h):
        self._w, self._h = w, h

    def viewport(self):
        return types.SimpleNamespace(width=lambda: self._w,
                                     height=lambda: self._h)


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    tmp = Path(tempfile.mkdtemp(prefix="wall_export_"))

    # A rows wall with four CAMERAS — four rows — in a pane that holds about three.
    rows_wall = m._DayWall()
    rows_wall.set_layout_mode("rows")
    rows_wall.resize(900, 300)
    rows_wall.set_canvas(900, 300)
    rows_wall.set_cells(build_cells(
        tmp, 2, cams=("PTM11WNF", "PAM1FF", "PAM2FF", "PFM13NF")))
    rows_wall._relayout()
    B.wait_for(lambda: bool(rows_wall._raw), timeout_s=10.0)
    rows_wall._relayout()

    print("=== nothing below the fold is lost ===")
    img = rows_wall.composite_image(scale=1.0)
    check("the wall composites", img is not None)
    need = 4 * rows_wall.row_pitch()
    check("the picture is as tall as all four rows, not as the pane",
          img is not None and img.height() >= need,
          f"{img.height() if img else 0} px, needs ≥ {need}, pane 300")

    # "Save view" (a picture of each tab, PNG or PDF) went into the one Save on
    # 29.10.2026 — its splits, formats and the frames below the fold are pinned in
    # test_save_frames.py.

    print(f"\n(files in {tmp})")
    if FAILURES:
        print(f"\nFAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  - " + f)
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

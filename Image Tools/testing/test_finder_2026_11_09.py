"""Image Finder, the user's follow-up of 09.11.2026.

  * Vertical Day by day at Fit: four cameras across, like the horizontal wall
    (six made its pictures a third smaller).
  * "Image size" never makes a picture narrower than its label (caption + PV line).
  * "Images per row" on the wall: horizontal — the days go in blocks, every
    camera's line of a block before the next block (22.12.2026); vertical — the next block of days stands to the right under its own
    camera plates. "Image size" keeps stepping the broken wall.
  * The read frames have a memory budget; frames on the new walls are never let go.

Offscreen, no share and no archiver:

    python testing/test_finder_2026_11_09.py
"""
import sys

import bench_common as B      # sets the offscreen platform before Qt is imported  # noqa: F401
from test_finder_moment import load_finder
from test_finder_2026_11_03 import PANE_W, make_wall

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def check_vertical_fit(m):
    print("\n=== vertical Fit: four across, like horizontal ===")
    col = make_wall(m, 6, 5, "cols")
    row = make_wall(m, 6, 5, "rows")
    check("vertical column = a quarter of the pane",
          abs(col.cols_col_width() - PANE_W / 4) <= 1, f"{col.cols_col_width():.1f}")
    check("as wide as the horizontal wall's",
          abs(col.cols_col_width() - row.row_col_width()) <= 1,
          f"{col.cols_col_width():.1f} vs {row.row_col_width():.1f}")


def check_label_floor(m):
    # Since 10.11.2026 the floor is gone: smaller steps shrink the label instead
    # (see test_finder_2026_11_10.py). A step narrower than the label must carry a
    # label scale below 1.
    print("\n=== a picture under its label wears a smaller label ===")
    for mode in ("rows", "cols"):
        wall = make_wall(m, 8, 8, mode)
        wall._shared.pv_on = True
        wall._shared.pv_text = lambda p: "SBW4 12.3 J   PTM1 0.81 J   PFM13 4.50 J"
        wall.refresh_pv_strips()
        need = wall._label_need_w()
        steps = wall.dd_steps()
        check(f"{mode}: the label needs room", need > 100, f"{need:.0f}")
        check(f"{mode}: full-size labels only where the picture is as wide",
              all(s[2] >= need or s[3] < 1.0 for s in steps),
              str([(round(s[2]), round(s[3], 2)) for s in steps]))
        check(f"{mode}: still several steps", len(steps) >= 3, str(len(steps)))
        wall._shared.cap_pt = 18.0
        wall.refresh_captions()
        check(f"{mode}: a bigger label raises the floor",
              wall._label_need_w() > need, f"{wall._label_need_w():.0f}")


def check_wrap_rows(m, app):
    print("\n=== horizontal: Images per row ===")
    wall = make_wall(m, 2, 7, "rows")
    check("set_wrap(3) takes", wall.set_wrap(3))
    wall._relayout()
    rows, cols = wall._row_order()
    check("three places in a line", cols == [0, 1, 2], str(cols))
    check("each camera takes three lines: 6 rows", len(rows) == 6, str(rows))
    check("6 row edges for the wheel", len(wall.row_tops()) == 6)
    r = wall._rects
    cw = wall.row_col_width()
    check("three columns fill the pane", abs(cw - PANE_W / 3) <= 1, f"{cw:.1f}")
    # Day 4 of camera 0 (index 3*2 + 0) starts the second line at the left.
    d3 = r[3 * 2]
    d0 = r[0]
    check("day 4 starts the next line, at the left", d3.x() == d0.x()
          and d3.y() > d0.y(), f"{d0} {d3}")
    # Grouped by days (22.12.2026): camera 1's first line sits right under camera
    # 0's first line, and camera 0's second line comes after both.
    check("camera 1's first line is right under camera 0's first",
          r[1].y() > r[0].y() and r[1].y() < r[3 * 2].y(), f"{r[0]} {r[1]} {r[6]}")
    check("camera 0's second line follows camera 1's first",
          r[3 * 2].y() > r[1].y(), f"{r[1]} {r[6]}")
    check("no sideways scroll", wall.minimumWidth() == 0, str(wall.minimumWidth()))
    check("a name per line", len(wall._row_heads) == 6, str(len(wall._row_heads)))
    steps = wall.dd_steps()
    check("Image size still steps", len(steps) >= 2, str(steps))
    wall.set_dd_index(len(steps) - 1)
    check("smaller step: more lines on screen",
          wall.dd_on_screen()[1] >= 2, str(wall.dd_on_screen()))
    check("set_wrap(0) undoes it", wall.set_wrap(0) and len(wall._row_order()[0]) == 2)
    check("a count above the line breaks nothing",
          wall.set_wrap(20) and len(wall._row_order()[0]) == 2)


def check_wrap_cols(m, app):
    print("\n=== vertical: Images per column ===")
    wall = make_wall(m, 2, 5, "cols", shape=(480, 640))
    wall.set_wrap(2)
    wall._relayout()
    cams, blocks = wall._col_blocks()
    check("three blocks of days", [len(b) for b in blocks] == [2, 2, 1],
          str([len(b) for b in blocks]))
    check("a plate per camera per block: 6", len(wall._row_heads) == 6,
          str(len(wall._row_heads)))
    plates = [hr for hr, _t in wall._row_heads]
    check("plates side by side, no overlap",
          all(plates[i].right() < plates[i + 1].left() + 1 for i in range(5)))
    r = wall._rects
    # Newest day on top of block 0; day index 2 (third newest) tops block 1.
    newest = r[4 * 2]
    third = r[2 * 2]
    check("block 2 stands to the right, same height",
          third.x() > newest.x() and third.y() == newest.y(), f"{newest} {third}")
    check("each plate as wide as its column",
          all(abs(p.width() - wall.cols_col_width()) <= 1 for p in plates))
    bands = wall._day_bands
    check("day bands per block", len(bands) == 5, str(len(bands)))
    check("Image size still steps", len(wall.dd_steps()) >= 2)


def check_raw_budget(m):
    print("\n=== read frames have a memory budget ===")
    import numpy as np
    from pathlib import Path
    sh = m._WallShared()
    for i in range(10):
        sh.raw[Path(f"f{i}.png")] = (np.zeros((100, 100), np.float32), 4095.0)
    one = 100 * 100 * 4
    keep = {Path("f0.png"), Path("f1.png")}
    gone = sh.trim_raw(keep, budget=4 * one)
    check("down to the budget", sh.raw_bytes() <= 4 * one, str(sh.raw_bytes()))
    check("six let go", gone == 6, str(gone))
    check("the kept ones stay", all(p in sh.raw for p in keep))
    check("the newest others stay",
          Path("f9.png") in sh.raw and Path("f8.png") in sh.raw)
    check("under the budget nothing goes", sh.trim_raw(set(), budget=10 * one) == 0)


def main() -> int:
    m = load_finder()
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    check_vertical_fit(m)
    check_label_floor(m)
    check_wrap_rows(m, app)
    check_wrap_cols(m, app)
    check_raw_budget(m)
    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print("  -", f)
        return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

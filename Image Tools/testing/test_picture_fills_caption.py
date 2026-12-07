"""Assert every picture on the wall is as wide as the caption strip under it.

User, 03.11.2026: "the pictures are still small for how big the label is". A tile
fitted to the pane came out wide and short, so its picture was held by the height
and sat narrower than its caption. Now the tile is as tall as filling its width
needs and the wall scrolls; only a frame too tall for the pane is held to the pane.
Smaller pictures are what "Image size" (zoom) is for.

Checked in the grid, in Day by day across (rows) and down (cols), at 100 % and
zoomed in and out. Runs offscreen, no images, no share:

    python testing/test_picture_fills_caption.py
"""
import sys

import test_wall_grid as T

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def narrow_tiles(wall) -> list:
    """(tile, picture width, strip width) for every picture narrower than the
    strip under it, unless its height is the one held to the pane."""
    _W, H = wall._avail()
    bad = []
    for i, r in enumerate(wall._rects):
        if r.width() <= 0:
            continue
        pm = wall._tile_pixmap(i, r)
        if pm is None:
            continue
        strip = r.width() - 2 * wall._GAP
        room_h = r.height() - wall._CAPTION_H - 2 * wall._GAP
        # A frame too tall for the pane is held to it — the pane times the zoom,
        # since "Image size" scales that cap with everything else.
        held_by_pane = (pm.height() >= room_h - 1
                        and r.height() >= H * min(1.0, wall.zoom()) * 0.9)
        if pm.width() < strip - 1 and not held_by_pane:
            bad.append((i, pm.width(), strip))
    return bad


def run(m, mode: str, n: int, aspect: float, notches: int):
    wall = T.make_wall(m, n, aspect=aspect)
    if mode != "grid":
        cells = wall.cells()
        for k, c in enumerate(cells):
            # Several cameras over several days, as a Day by day search gives.
            c["cam"] = c["cam_folder"] = f"CAM{k % 3}"
            c["day"] = cells[0]["day"]
            c["ts_ns"] = k
        wall.set_cells(cells)
        wall.set_layout_mode(mode)
    if notches:
        wall.zoom_by_notches(notches)
    wall._rects = []
    wall._relayout()
    bad = narrow_tiles(wall)
    check(f"{mode:4} {n:>2} frames, aspect {aspect:.2f}, zoom {notches:+d}: "
          "picture as wide as its strip", not bad, str(bad[:3]))


def main():
    m = T.load_finder()
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication(sys.argv)
    for mode in ("grid", "rows", "cols"):
        for n in (1, 5, 9, 24):
            for aspect in (4 / 3.0, 2.5, 0.6):
                for notches in (0, 3, -3):
                    run(m, mode, n, aspect, notches)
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

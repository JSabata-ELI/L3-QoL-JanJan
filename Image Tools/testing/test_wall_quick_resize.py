"""Image Finder: "Image size" moves on quick stand-ins, sharp after a second.

User, 03.11.2026: moving the Image size slider was slow — every step re-rendered
every tile from its full frame. Now, while the size keeps changing, a tile is its
last picture stretched (or a coarse render when it had none), and one second after
the last change the wall renders sharp again.

Pinned here:
  * a size step renders nothing from the full frame for a tile that had a picture
  * a tile that had no picture gets a coarse render (a bigger stride than usual)
  * the stand-ins fit the new tile size
  * after the rest the tile is the normal sharp render again
  * a saved sheet (`composite_image`) is sharp even in the middle of a move
  * timing: a size step with stand-ins against a full re-render, printed

Offscreen, no share:

    python testing/test_wall_quick_resize.py
"""
import sys
import time

import bench_common as B      # sets the offscreen platform before Qt is imported
from test_day_wall import load_finder
from test_day_wall_vertical import make_wall

from PySide6.QtGui import QImage, QPainter   # noqa: E402

FAILURES: "list[str]" = []


def check(name: str, cond: bool, detail: str = ""):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}" + (f"   {detail}" if detail else ""))
    if not cond:
        FAILURES.append(f"{name} {detail}".strip())


def paint(wall):
    img = QImage(max(1, wall.width()), max(1, wall.height()), QImage.Format.Format_RGB888)
    p = QPainter(img)
    t0 = time.perf_counter()
    wall._paint_into(p, wall._rects)
    ms = (time.perf_counter() - t0) * 1000
    p.end()
    return ms


from PySide6.QtWidgets import QApplication   # noqa: E402

app = QApplication.instance() or QApplication([])
m = load_finder()
wall = make_wall(m, 4, 6, mode="grid")
wall._settle_sizes()
full_first = paint(wall)                      # every tile rendered sharp, cached
check("sharp tiles cached", len(wall._pix) == len(wall._cells),
      f"{len(wall._pix)} of {len(wall._cells)}")

calls: list = []
real = m._render_u8


def spy(arr, *a, **k):
    calls.append(arr.shape)
    return real(arr, *a, **k)


m._render_u8 = spy
try:
    wall.zoom_by_notches(-1)
    check("a size step starts the quiet period", wall._settling
          and wall._settle_timer.isActive())
    quick_ms = paint(wall)
    check("no tile is rendered from its frame while moving", not calls,
          f"{len(calls)} renders")
    r = wall._rects[0]
    pm = wall._tile_pixmap(0, r)
    room = wall._tile_room(r)
    check("the stand-in fits the new tile", pm is not None
          and pm.width() <= room[0] + 1 and pm.height() <= room[1] + 1
          and (abs(pm.width() - room[0]) <= 1 or abs(pm.height() - room[1]) <= 1),
          f"{pm.width()}x{pm.height()} in {room}")

    # A tile with no earlier picture: coarse render, a bigger stride than usual.
    calls.clear()
    path0 = wall._cells[0]["path"]
    wall._pix_stale.pop(path0, None)
    wall._pix_quick.pop(path0, None)
    wall._tile_pixmap(0, r)
    normal = wall._thin_step((1024, 1280), r, 0)
    check("no earlier picture: one coarse render", len(calls) == 1
          and calls[0][0] < 1024 // max(1, normal), f"{calls} (normal step {normal})")

    # A saved sheet in the middle of a move is still sharp.
    calls.clear()
    wall.composite_image(scale=1.0)
    check("a saved sheet renders every tile from its frame",
          len(calls) >= len(wall._cells), f"{len(calls)} renders")
    check("…and the move goes on after it", wall._settling)

    # The rest: sharp again.
    calls.clear()
    wall._settle_sizes()
    full_ms = paint(wall)
    check("after the rest every tile is rendered sharp",
          len(calls) == len(wall._cells) and not wall._settling,
          f"{len(calls)} renders")
finally:
    m._render_u8 = real

print(f"\n  timing ({len(wall._cells)} tiles): full re-render {full_ms:.0f} ms, "
      f"size step with stand-ins {quick_ms:.0f} ms")
check("a size step is faster than a full re-render", quick_ms < full_ms,
      f"{quick_ms:.0f} vs {full_ms:.0f} ms")

print()
if FAILURES:
    print(f"{len(FAILURES)} FAILED:")
    for f in FAILURES:
        print("  -", f)
    sys.exit(1)
print("All checks passed.")
